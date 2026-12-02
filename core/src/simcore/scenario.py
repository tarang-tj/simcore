"""Scenario files: one YAML file that fully describes a run.

Loading never lets a broken file through and never shows a stack trace. Every problem
found is collected and reported in plain words with the path of the field it is about.
"""

from __future__ import annotations

import copy
import hashlib
import re
from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from .errors import ModelError, ScenarioError
from .model import ModelType, get_model
from .schema import ChoiceVary, NormalVary, Scenario, UniformVary


@dataclass(frozen=True)
class InputFile:
    name: str
    path: Path
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class LoadedScenario:
    """A scenario that passed every check, with its model and file hashes resolved."""

    scenario: Scenario
    text: str
    sha256: str
    source: Path
    base_dir: Path
    model: ModelType
    inputs: BaseModel
    files: tuple[InputFile, ...]

    @property
    def inputs_sha256(self) -> str:
        """One hash over the scenario text and every input file: it changes if any of them does."""
        digest = hashlib.sha256(self.sha256.encode("ascii"))
        for item in self.files:
            digest.update(f"\n{item.name}\0{item.sha256}".encode())
        return digest.hexdigest()

    def file_paths(self) -> dict[str, Path]:
        return {item.name: item.path for item in self.files}

    def inputs_for(self, overrides: Mapping[str, Any], *, where: str) -> BaseModel:
        """The model inputs with some values replaced, checked against the model's schema again."""
        data = copy.deepcopy(self.scenario.inputs)  # a fresh copy per run: one run can never change another's inputs
        for path, value in overrides.items():
            _assign(data, path, value)
        try:
            return self.model.inputs_model.model_validate(data)
        except ValidationError as exc:
            raise ScenarioError(format_errors(exc, prefix="inputs"), source=f"{self.source.name}, {where}") from None


# YAML 1.1 reads 010 as eight and 1:30 as ninety. Nobody means that in a scenario file.
_PLAIN_INT = re.compile(r"^[-+]?(0|[1-9][0-9]*)$")
_PLAIN_FLOAT = re.compile(
    r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)([eE][-+]?[0-9]+)?$|^[-+]?\.(inf|Inf|INF)$|^\.(nan|NaN|NAN)$"
)
_INT_TAG = "tag:yaml.org,2002:int"
_FLOAT_TAG = "tag:yaml.org,2002:float"
_MERGE_TAG = "tag:yaml.org,2002:merge"


class _UniqueKeyLoader(yaml.SafeLoader):
    """A safe YAML loader that refuses what plain YAML accepts silently.

    A key written twice (YAML keeps the last), a number in a form that different tools read
    differently (010, 0x10, 1_000, 1:30), and a value that cannot be built at all (a date such
    as February 30) each become an error with a line number instead of a wrong value or a crash.
    Aliases and merge keys are refused: a scenario file is short enough to write values out,
    and a few lines of nested aliases can expand into billions of items.
    """

    def compose_node(self, parent: yaml.Node | None, index: Any) -> yaml.Node | None:
        if self.check_event(yaml.AliasEvent):
            event = self.peek_event()  # type: ignore[no-untyped-call]
            raise yaml.constructor.ConstructorError(
                None, None, "aliases (*name) are not allowed in a scenario file; write the value out", event.start_mark
            )
        return super().compose_node(parent, index)

    def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
        plain = (
            {_INT_TAG: _PLAIN_INT, _FLOAT_TAG: _PLAIN_FLOAT}.get(node.tag)
            if isinstance(node, yaml.ScalarNode)
            else None
        )
        if plain is not None and not plain.match(node.value):
            raise yaml.constructor.ConstructorError(
                None,
                None,
                f"'{node.value}' is read as a different number by different YAML tools; "
                "write a plain whole number, or put it in quotes if it is text",
                node.start_mark,
            )
        try:
            return super().construct_object(node, deep=deep)
        except (yaml.YAMLError, RecursionError):
            raise
        except Exception as exc:  # whatever a constructor trips over, the user gets a line number, not a trace
            shown = node.value if isinstance(node, yaml.ScalarNode) else "this value"
            reason = str(exc) if isinstance(exc, ValueError | OverflowError) else "it does not fit its type"
            raise yaml.constructor.ConstructorError(
                None, None, f"'{shown}' cannot be read ({reason})", node.start_mark
            ) from None

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[Hashable] = set()
        for key_node, _ in node.value:
            if key_node.tag == _MERGE_TAG:
                raise yaml.constructor.ConstructorError(
                    None,
                    None,
                    "merge keys (<<) are not allowed in a scenario file; write the fields out",
                    key_node.start_mark,
                )
            key = self.construct_object(key_node, deep=True)
            if isinstance(key, Hashable):
                if key in seen:
                    raise yaml.constructor.ConstructorError(
                        None, None, f"the key '{key}' is written twice", key_node.start_mark
                    )
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


# This YAML reader only takes an exponent with a dot and a sign (1.0e+3). Accept 1e3 and 1.0e3 as well.
_UniqueKeyLoader.add_implicit_resolver(
    _FLOAT_TAG, re.compile(r"^[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)[eE][-+]?[0-9]+$"), list("-+0123456789.")
)


def _yaml_problem(exc: yaml.YAMLError) -> str:
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or str(exc)
    if mark is not None:
        return f"line {mark.line + 1}, column {mark.column + 1}: {problem} (the file is not valid YAML)"
    return f"the file is not valid YAML: {problem}"


def _shown(given: object) -> str:
    """The value the user wrote, the way they would write it, for the end of an error line."""
    if isinstance(given, dict | list):
        return ""
    if isinstance(given, date):  # datetime is a date too
        return f" (got {given.isoformat()})"
    return f" (got {given!r})"


def format_errors(exc: ValidationError, prefix: str = "") -> list[str]:
    """Schema errors as one plain line each: field path, what is wrong, and the value given."""
    lines: list[str] = []
    for error in exc.errors(include_url=False):
        parts = ([prefix] if prefix else []) + [str(part) for part in error["loc"]]
        where = ".".join(parts) or "scenario"
        kind = error["type"]
        if kind in ("union_tag_invalid", "union_tag_not_found"):
            choices = error.get("ctx", {}).get("expected_tags", "the supported kinds")
            lines.append(f"{where}: needs dist set to one of {choices}")
        elif kind == "missing":
            lines.append(f"{where}: is required but missing")
        elif kind == "extra_forbidden":
            lines.append(f"{where}: is not a known field (check the spelling)")
        else:
            message = error["msg"].removeprefix("Value error, ").replace("Input should be", "must be", 1)
            lines.append(f"{where}: {message}{_shown(error.get('input'))}")
    return lines


def _lookup(data: Mapping[str, Any], path: str) -> tuple[bool, Any]:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def _assign(data: dict[str, Any], path: str, value: Any) -> None:
    *parents, last = path.split(".")
    current = data
    for part in parents:
        current = current[part]
    current[last] = value


def _brief(value: object) -> str:
    """A value for an error line, never longer than a line: containers are named, not printed."""
    if isinstance(value, dict | list):
        return f"a {'group of fields' if isinstance(value, dict) else 'list'}, not a number"
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "..."


def _vary_problems(scenario: Scenario) -> list[str]:
    problems: list[str] = []
    for path, spec in scenario.monte_carlo.vary.items():
        found, value = _lookup(scenario.inputs, path)
        if not found:
            problems.append(f"monte_carlo.vary.{path}: there is no '{path}' in inputs to vary")
            continue
        is_number = isinstance(value, int | float) and not isinstance(value, bool)
        if not isinstance(spec, ChoiceVary) and not is_number:
            problems.append(
                f"monte_carlo.vary.{path}: only a number can be varied with '{spec.dist}' "
                f"(inputs.{path} is {_brief(value)})"
            )
    return problems


NORMAL_TAIL_SDS = 4.0  # an unlimited normal is checked this far out; about 1 draw in 16,000 lands beyond


def _vary_candidates(spec: Any) -> list[tuple[Any, str]]:
    """The values that decide whether draws will be accepted: the ends of a range, or each choice.

    Each comes with advice to add to the error. A normal with no min or max has no end, so it is
    checked 4 standard deviations out; a draw beyond that still stops the study, with the run named.
    """
    if isinstance(spec, UniformVary):
        return [(spec.low, ""), (spec.high, "")]
    if isinstance(spec, NormalVary):
        tail = "; that is 4 standard deviations from the mean, so add {} to keep every draw in range"
        low = (spec.min, "") if spec.min is not None else (spec.mean - NORMAL_TAIL_SDS * spec.sd, tail.format("min"))
        high = (spec.max, "") if spec.max is not None else (spec.mean + NORMAL_TAIL_SDS * spec.sd, tail.format("max"))
        return [(spec.mean, ""), low, high]
    return [(value, "") for value in spec.values]


def _vary_value_problems(scenario: Scenario, model: ModelType) -> list[str]:
    """Check varied values against the model now, so a study cannot fail on run 37 of 40."""
    problems: list[str] = []
    for path, spec in scenario.monte_carlo.vary.items():
        for value, advice in _vary_candidates(spec):
            data = copy.deepcopy(scenario.inputs)
            _assign(data, path, value)
            try:
                model.inputs_model.model_validate(data)
            except ValidationError as exc:
                reason = format_errors(exc, prefix="inputs")[0]
                shown = value if isinstance(value, int | float | str | bool) else type(value).__name__
                problems.append(
                    f"monte_carlo.vary.{path}: the model does not accept the value {shown!r} ({reason}){advice}"
                )
                break
    return problems


def hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def hash_files(scenario: Scenario, base_dir: Path) -> tuple[tuple[InputFile, ...], list[str]]:
    files: list[InputFile] = []
    problems: list[str] = []
    for name in sorted(scenario.input_files):
        written = scenario.input_files[name]
        try:
            path = (base_dir / written).resolve()
            sha, size = hash_file(path)
        except ValueError:  # for example a NUL character in the name
            problems.append(f"input_files.{name}: {written!r} is not a usable file name")
        except FileNotFoundError:
            problems.append(f"input_files.{name}: the file does not exist: {written}")
        except OSError as exc:
            problems.append(f"input_files.{name}: the file could not be read: {written} ({exc.strerror})")
        else:
            files.append(InputFile(name, path, sha, size))
    return tuple(files), problems


def parse_scenario(text: str, *, source: Path, base_dir: Path) -> LoadedScenario:
    label = source.name
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - a SafeLoader subclass
    except yaml.YAMLError as exc:
        raise ScenarioError([_yaml_problem(exc)], source=label) from None
    except RecursionError:
        raise ScenarioError(["the file is nested too deeply to read"], source=label) from None
    if not isinstance(data, dict):
        raise ScenarioError(["the file must hold named fields (name, model, seed, ...) at the top level"], label)
    try:
        scenario = Scenario.model_validate(data)
    except ValidationError as exc:
        raise ScenarioError(format_errors(exc), source=label) from None

    problems: list[str] = []
    model: ModelType | None = None
    inputs: BaseModel | None = None
    try:
        model = get_model(scenario.model)
    except ModelError as exc:
        problems.append(f"model: {exc}")
    if model is not None:
        try:
            inputs = model.inputs_model.model_validate(scenario.inputs)
        except ValidationError as exc:
            problems.extend(format_errors(exc, prefix="inputs"))
    problems.extend(_vary_problems(scenario))
    if model is not None and inputs is not None and not problems:
        problems.extend(_vary_value_problems(scenario, model))
    files, file_problems = hash_files(scenario, base_dir)
    problems.extend(file_problems)
    if problems or model is None or inputs is None:
        raise ScenarioError(problems, source=label)
    return LoadedScenario(
        scenario=scenario,
        text=text,
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source=source,
        base_dir=base_dir,
        model=model,
        inputs=inputs,
        files=files,
    )


def load_scenario(path: Path, *, base_dir: Path | None = None) -> LoadedScenario:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise ScenarioError([f"the file does not exist: {path}"], source=path.name) from None
    except OSError as exc:
        raise ScenarioError([f"the file could not be read ({exc.strerror})"], source=path.name) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ScenarioError(["the file is not UTF-8 text"], source=path.name) from None
    return parse_scenario(text, source=path, base_dir=base_dir or path.parent)
