"""Break the page one thing at a time and confirm the browser check notices.

    .venv/bin/python apps/orbital-ui/scripts/break-check.py [name ...]

The working tree is never changed. The interface's source, its check scripts and the example scenarios are
copied to a scratch folder (the installed packages are reused through a link), and every breakage is made
there: change the copy, bundle it, run the copy's scripts/browser-check.sh, put the copy back. So a run that
is interrupted leaves nothing broken; the scratch folder is removed on the way out, and one left behind by a
killed run is removed at the start of the next.

A breakage counts as caught only when the browser check fails (exit 1); the first failing line is printed.
Before the first breakage and after the last, the unbroken copy is bundled and must pass. Exit 0 only when
every breakage is caught, none is stale (its text no longer found exactly once) and both unbroken runs pass.
It takes one to three minutes for each breakage. Do not edit the interface while it runs: the copy is taken
once, at the start.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from breakages import BREAKAGES  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[3]
UI = pathlib.Path("apps") / "orbital-ui"
PACKAGES = "node_" + "modules"
PREFIX = "orbital-break-"


def scratch_copy() -> pathlib.Path:
    """A copy of what the browser check needs, with the installed packages linked in, not copied."""
    for old in pathlib.Path(tempfile.gettempdir()).glob(PREFIX + "*"):
        shutil.rmtree(old, ignore_errors=True)
        print(f"removed {old.name}, left by a run that did not finish", flush=True)
    work = pathlib.Path(tempfile.mkdtemp(prefix=PREFIX))
    shutil.copytree(ROOT / UI, work / UI, ignore=shutil.ignore_patterns(PACKAGES, "site", "*.pyc", "__pycache__"))
    (work / UI / PACKAGES).symlink_to(ROOT / UI / PACKAGES, target_is_directory=True)
    (work / "scripts").mkdir()
    shutil.copy2(ROOT / "scripts" / "browser-check.sh", work / "scripts" / "browser-check.sh")
    (work / "orbital" / "examples").mkdir(parents=True)
    for scenario in (ROOT / "orbital" / "examples").glob("*.yaml"):
        shutil.copy2(scenario, work / "orbital" / "examples" / scenario.name)
    return work


def check(work: pathlib.Path) -> tuple[int, str]:
    """Bundle the copy and run its browser check: (exit status, the first failing line or the count of checks)."""
    bundle = subprocess.run(["npm", "run", "bundle"], cwd=work / UI, capture_output=True, text=True)
    if bundle.returncode != 0:
        return -1, "the bundle failed: " + (bundle.stdout + bundle.stderr)[-300:].replace("\n", " ")
    env = {**os.environ, "SIMCORE_PY": str(ROOT / ".venv" / "bin" / "python")}
    done = subprocess.run(["bash", str(work / "scripts" / "browser-check.sh")], capture_output=True, text=True, env=env)
    lines = (done.stdout + done.stderr).splitlines()
    failed = [line.strip() for line in lines if line.startswith("Error:")][:1]
    passed = sum(1 for line in lines if line.startswith("  ok "))
    return done.returncode, (failed[0] if failed else f"{passed} checks passed")


def main() -> int:
    wanted = set(sys.argv[1:])
    unknown = wanted - {name for name, _ in BREAKAGES}
    if unknown:
        print(f"no breakage is named: {', '.join(sorted(unknown))}")
        return 2
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so the scratch folder is removed when stopped
    work = scratch_copy()
    try:
        code, what = check(work)
        print(f"unbroken, before: exit {code}, {what}", flush=True)
        if code != 0:
            return 1
        caught = total = 0
        for name, changes in BREAKAGES:
            if wanted and name not in wanted:
                continue
            total += 1
            sources = {file: (work / UI / "src" / file).read_text(encoding="utf-8") for file, _, _ in changes}
            broken = dict(sources)
            stale = False
            for file, find, replacement in changes:
                stale = stale or broken[file].count(find) != 1
                broken[file] = broken[file].replace(find, replacement)
            if stale:
                print(f"STALE   {name}", flush=True)
                continue
            try:
                for file, text in broken.items():
                    (work / UI / "src" / file).write_text(text, encoding="utf-8")
                code, what = check(work)
            finally:
                for file, text in sources.items():
                    (work / UI / "src" / file).write_text(text, encoding="utf-8")
            caught += code == 1
            print(("CAUGHT  " if code == 1 else "MISSED  " if code == 0 else "BROKEN  ") + f"{name} -> {what}", flush=True)
        code, what = check(work)
        print(f"{caught} of {total} caught", flush=True)
        print(f"unbroken, after: exit {code}, {what}", flush=True)
        return 0 if caught == total and code == 0 else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
