"""The run store: one folder per run, holding everything needed to trace and repeat it.

    scenario.yaml      the scenario exactly as it was run
    results.json       every run's numbers and the ranges; identical for identical runs
    replications.csv   the same numbers, one row per run
    report.html        the one-page summary
    run.json           when, on what code and platform, and the SHA-256 of each file above

``replay`` checks that none of the four files was edited since the run, reruns the stored
scenario, and compares the results hash. It does not protect against someone who edits a
file and run.json together; it catches accidents and honest mistakes, not forgery.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import platform
import re
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from .errors import StoreError
from .montecarlo import MonteCarloResult, results_bytes, results_dict, results_sha256, run_monte_carlo
from .report import render_html, replications_csv
from .scenario import LoadedScenario, hash_file, parse_scenario

SCENARIO_FILE = "scenario.yaml"
RESULTS_FILE = "results.json"
CSV_FILE = "replications.csv"
REPORT_FILE = "report.html"
META_FILE = "run.json"
HASHED_FILES = (SCENARIO_FILE, RESULTS_FILE, CSV_FILE, REPORT_FILE)
_DEPENDENCIES = ("pydantic", "PyYAML")


def source_hash(module_name: str) -> str | None:
    """SHA-256 of the code behind a module: every .py file of a package, or the one file of a plain module.

    None when the code is not in a file (a model typed into a notebook or ``python -c``).
    """
    module = importlib.import_module(module_name)
    file = getattr(module, "__file__", None)
    if file is None:
        return None
    digest = hashlib.sha256()
    if hasattr(module, "__path__"):
        root = Path(file).parent
        for path in sorted(root.rglob("*.py")):
            digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
            digest.update(path.read_bytes() + b"\0")
    else:
        digest.update(Path(file).read_bytes())
    return digest.hexdigest()


def _git_state(directory: Path) -> tuple[str | None, bool | None]:
    """(commit, has uncommitted changes) for the repository holding ``directory``, or (None, None)."""

    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", "-C", str(directory), *args], capture_output=True, text=True, timeout=10, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    commit = git("rev-parse", "HEAD")
    if commit is None:
        return None, None
    status = git("status", "--porcelain")
    return commit, (None if status is None else bool(status))


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "run"


def _installed(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError:
        return "unknown"


def code_record(loaded: LoadedScenario) -> dict[str, Any]:
    """What code produced a run: simcore, the model's own package, and the libraries under them."""
    model_package = loaded.model.__module__.split(".")[0]
    source = getattr(importlib.import_module(model_package), "__file__", None)
    commit, dirty = _git_state(Path(source).parent) if source else (None, None)
    return {
        "simcore_version": _installed("simcore"),
        "simcore_sha256": source_hash("simcore"),
        "model": loaded.model.name,
        "model_package": model_package,
        "model_package_sha256": source_hash(model_package),
        "dependencies": {name: _installed(name) for name in _DEPENDENCIES},
        "git_commit": commit,
        "git_dirty": dirty,
    }


def prepare_store(root: Path) -> None:
    """Make sure runs can be saved under ``root`` before spending time on a study."""
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=root):  # its own name each time, so two studies can share a folder
            pass
    except OSError as exc:
        raise StoreError(f"cannot save runs under {root}: {exc.strerror or exc}") from None


def _new_run_folder(root: Path, run_id: str) -> Path:
    """Create a folder nobody else has. Two saves in the same second get different names."""
    for attempt in range(1, 1000):
        directory = root / (run_id if attempt == 1 else f"{run_id}-{attempt}")
        try:
            directory.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            continue
        return directory
    raise StoreError(f"could not find a free folder name for {run_id} under {root}")


def save_run(result: MonteCarloResult, root: Path, *, created_at: datetime | None = None) -> Path:
    """Write a run folder under ``root`` and return its path."""
    loaded = result.loaded
    for item in loaded.files:  # the recorded hash must describe the bytes the model actually read
        try:
            now_sha, _ = hash_file(item.path)
        except OSError:
            now_sha = ""
        if now_sha != item.sha256:
            raise StoreError(
                f"input file '{item.name}' changed while the study was running, so the run cannot be traced; "
                "run it again without touching the file"
            )

    created = created_at or datetime.now(UTC)
    results = results_dict(result)
    body = results_bytes(results)
    digest = hashlib.sha256(body).hexdigest()
    try:
        directory = _new_run_folder(root, f"{created:%Y%m%dT%H%M%SZ}-{_slug(loaded.scenario.name)}-{digest[:8]}")
        meta: dict[str, Any] = {
            "run_id": directory.name,
            "created_at": created.isoformat(),
            "scenario_name": loaded.scenario.name,
            "scenario_dir": str(loaded.base_dir.resolve()),
            "scenario_sha256": loaded.sha256,
            "inputs_sha256": loaded.inputs_sha256,
            "input_files": [
                {"name": item.name, "path": str(item.path), "sha256": item.sha256, "size_bytes": item.size_bytes}
                for item in loaded.files
            ],
            "results_sha256": digest,
            "runs": len(result.replications),
            "seed": loaded.scenario.seed,
            "code": code_record(loaded),
            "python_version": platform.python_version(),
            "platform": platform.platform(),
        }
        contents = {
            SCENARIO_FILE: loaded.text.encode("utf-8"),
            RESULTS_FILE: body,
            CSV_FILE: replications_csv(results).encode("utf-8"),
            REPORT_FILE: render_html(results, loaded.scenario, meta).encode("utf-8"),
        }
        meta["files"] = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
        for name, data in contents.items():
            (directory / name).write_bytes(data)
        (directory / META_FILE).write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except OSError as exc:
        raise StoreError(f"could not save the run under {root}: {exc.strerror or exc}") from None
    return directory


@dataclass(frozen=True)
class ReplayOutcome:
    identical: bool
    stored_sha256: str
    replayed_sha256: str
    notes: tuple[str, ...]


def _read(directory: Path, name: str) -> bytes:
    try:
        return (directory / name).read_bytes()
    except FileNotFoundError:
        raise StoreError(f"{directory} is not a complete run folder: {name} is missing") from None
    except OSError as exc:
        raise StoreError(f"{name} in {directory} could not be read ({exc.strerror})") from None


def read_meta(directory: Path) -> dict[str, Any]:
    """run.json, checked for the fields replay relies on, so damage shows as a clear message."""
    try:
        meta = json.loads(_read(directory, META_FILE))
    except (ValueError, RecursionError):  # not JSON, not UTF-8, nested too deeply, or a number too long to read
        raise StoreError(f"{META_FILE} in {directory} is not valid JSON") from None
    files = meta.get("files") if isinstance(meta, dict) else None
    code = meta.get("code") if isinstance(meta, dict) else None
    complete = (
        isinstance(files, dict)
        and all(isinstance(files.get(name), str) for name in HASHED_FILES)
        and isinstance(code, dict)
        and all(key in code for key in ("simcore_sha256", "model_package_sha256"))
        and isinstance(meta.get("scenario_dir"), str)
        and isinstance(meta.get("results_sha256"), str)
        and isinstance(meta.get("input_files"), list)
        and all(
            isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("sha256"), str)
            for item in meta["input_files"]
        )
    )
    if not complete:
        raise StoreError(f"{META_FILE} in {directory} is damaged or was written by another version: fields are missing")
    return {str(key): value for key, value in meta.items()}


def read_run(directory: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    """(run.json, the four stored files) of a run folder, after checking no file was edited since the run."""
    meta = read_meta(directory)
    stored = {name: _read(directory, name) for name in HASHED_FILES}
    for name, data in stored.items():
        if hashlib.sha256(data).hexdigest() != meta["files"][name]:
            raise StoreError(f"{name} was changed after the run (its hash no longer matches {META_FILE})")
    if meta["files"][RESULTS_FILE] != meta["results_sha256"]:
        raise StoreError(f"{META_FILE} disagrees with itself about the results hash")
    return meta, stored


def replay(directory: Path) -> ReplayOutcome:
    """Check a stored run's files, rerun its scenario, and say whether the results are identical."""
    meta, stored = read_run(directory)

    try:
        text = stored[SCENARIO_FILE].decode("utf-8")
    except UnicodeDecodeError:
        raise StoreError(f"{SCENARIO_FILE} is not UTF-8 text") from None
    loaded = parse_scenario(text, source=directory / SCENARIO_FILE, base_dir=Path(meta["scenario_dir"]))

    notes: list[str] = []
    stored_files = {item["name"]: item["sha256"] for item in meta["input_files"]}
    for item in loaded.files:
        if stored_files.get(item.name) != item.sha256:
            notes.append(f"input file '{item.name}' has changed since the run")
    code = code_record(loaded)
    if code["simcore_sha256"] != meta["code"]["simcore_sha256"]:
        notes.append("the simcore code has changed since the run")
    if code["model_package_sha256"] != meta["code"]["model_package_sha256"]:
        notes.append(f"the model code ({code['model_package']}) has changed since the run")
    if platform.python_version() != meta.get("python_version"):
        notes.append(f"Python is {platform.python_version()} now, and was {meta.get('python_version')} for the run")
    if platform.platform() != meta.get("platform"):
        notes.append(f"this machine is {platform.platform()}, and the run was made on {meta.get('platform')}")

    replayed = results_sha256(results_dict(run_monte_carlo(loaded)))
    return ReplayOutcome(replayed == meta["results_sha256"], meta["results_sha256"], replayed, tuple(notes))
