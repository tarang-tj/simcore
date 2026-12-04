from __future__ import annotations

import json
import random
import statistics
from collections.abc import Mapping
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from simcore import model as model_module
from simcore.engine import Simulation
from simcore.errors import ModelError, ScenarioError
from simcore.model import MetricSpec, Model, get_model, known_models, register
from simcore.montecarlo import results_bytes, results_dict, run_monte_carlo
from simcore.scenario import load_scenario
from simcore.stats import percentile, summarize

from .conftest import ScenarioWriter


def test_percentiles_worked_by_hand() -> None:
    """Five values 1..5: rank = q * 4, so the 10th percentile sits 0.4 of the way from 1 to 2."""
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert percentile(values, 0.1) == pytest.approx(1.4)
    assert percentile(values, 0.5) == 3.0
    assert percentile(values, 0.9) == pytest.approx(4.6)
    assert percentile(values, 0.0) == 1.0 and percentile(values, 1.0) == 5.0
    assert percentile([10.0, 20.0], 0.5) == 15.0
    assert percentile([7.0], 0.9) == 7.0
    with pytest.raises(ValueError):
        percentile([], 0.5)
    with pytest.raises(ValueError):
        percentile(values, 1.5)


def test_worst_case_follows_the_metric_direction() -> None:
    values = [3.0, 9.0, 1.0, 5.0]
    assert summarize(values, "higher").worst == 1.0  # more is better, so the lowest run is the worst
    assert summarize(values, "lower").worst == 9.0
    assert summarize(values, "neutral").worst is None
    summary = summarize(values, "lower")
    assert (summary.n, summary.minimum, summary.maximum, summary.mean, summary.median) == (4, 1.0, 9.0, 4.5, 4.0)


def test_percentiles_agree_with_the_standard_library() -> None:
    """An independent implementation of the same method: statistics.quantiles(..., method="inclusive")."""
    source = random.Random(4)
    for size in (2, 3, 7, 10, 11, 50, 200):
        values = sorted(source.uniform(-50, 50) for _ in range(size))
        deciles = statistics.quantiles(values, n=10, method="inclusive")
        assert percentile(values, 0.1) == pytest.approx(deciles[0], abs=1e-9)
        assert percentile(values, 0.9) == pytest.approx(deciles[8], abs=1e-9)
        assert percentile(values, 0.5) == pytest.approx(statistics.median(values), abs=1e-9)


def test_the_saved_summary_matches_an_independent_calculation(write_scenario: ScenarioWriter) -> None:
    """Recompute every range from the per-run numbers in the results, without using simcore's own statistics."""
    results = results_dict(run_monte_carlo(load_scenario(write_scenario({"monte_carlo": {"runs": 40}}))))
    better = {metric["name"]: metric["better"] for metric in results["metrics"]}
    for name, saved in results["summary"].items():
        values = sorted(rep["metrics"][name] for rep in results["replications"])
        deciles = statistics.quantiles(values, n=10, method="inclusive")
        assert saved["n"] == 40
        assert saved["p10"] == pytest.approx(deciles[0], abs=1e-9)
        assert saved["p90"] == pytest.approx(deciles[8], abs=1e-9)
        assert saved["median"] == pytest.approx(statistics.median(values), abs=1e-9)
        assert saved["mean"] == pytest.approx(statistics.fmean(values), rel=1e-12)
        assert (saved["min"], saved["max"]) == (values[0], values[-1])
        assert saved["min"] <= saved["p10"] <= saved["median"] <= saved["p90"] <= saved["max"]
        expected_worst = {"higher": values[0], "lower": values[-1], "neutral": None}[better[name]]
        assert saved["worst"] == expected_worst
    waits = [rep["metrics"]["mean_wait_seconds"] for rep in results["replications"]]
    assert len(set(waits)) == 40  # each run has its own randomness


def test_one_value_is_never_summarised() -> None:
    with pytest.raises(ValueError, match="at least two runs"):
        summarize([4.2], "lower")


def test_run_i_is_the_same_whatever_the_number_of_runs(write_scenario: ScenarioWriter) -> None:
    short = run_monte_carlo(load_scenario(write_scenario({"monte_carlo": {"runs": 5}}, name="short.yaml")))
    long = run_monte_carlo(load_scenario(write_scenario({"monte_carlo": {"runs": 12}}, name="long.yaml")))
    assert [rep.seed for rep in long.replications[:5]] == [rep.seed for rep in short.replications]
    assert [rep.metrics for rep in long.replications[:5]] == [rep.metrics for rep in short.replications]
    assert len({rep.seed for rep in long.replications}) == 12


def test_varied_inputs_stay_in_range_and_are_recorded(write_scenario: ScenarioWriter) -> None:
    vary = {"service.mean_seconds": {"dist": "uniform", "low": 100.0, "high": 200.0}}
    result = run_monte_carlo(load_scenario(write_scenario({"monte_carlo": {"runs": 20, "vary": vary}})))
    drawn = [rep.varied["service.mean_seconds"] for rep in result.replications]
    assert all(100.0 <= value < 200.0 for value in drawn)
    assert len(set(drawn)) == 20
    assert result.loaded.scenario.inputs["service"]["mean_seconds"] == 300.0  # the scenario itself is untouched


def test_the_order_varied_inputs_are_written_in_does_not_matter(write_scenario: ScenarioWriter) -> None:
    first = {"dist": "uniform", "low": 100.0, "high": 200.0}
    second = {"dist": "uniform", "low": 500.0, "high": 700.0}
    one = {"monte_carlo": {"runs": 4, "vary": {"arrival.mean_seconds": second, "service.mean_seconds": first}}}
    two = {"monte_carlo": {"runs": 4, "vary": {"service.mean_seconds": first, "arrival.mean_seconds": second}}}
    a = run_monte_carlo(load_scenario(write_scenario(replace=one | {"seed": 3}, name="one.yaml")))
    b = run_monte_carlo(load_scenario(write_scenario(replace=two | {"seed": 3}, name="two.yaml")))
    assert a.loaded.sha256 != b.loaded.sha256  # the files really are written differently
    assert [rep.varied for rep in a.replications] == [rep.varied for rep in b.replications]
    assert [rep.metrics for rep in a.replications] == [rep.metrics for rep in b.replications]


def test_a_clipped_normal_respects_its_limits(write_scenario: ScenarioWriter) -> None:
    vary = {"service.mean_seconds": {"dist": "normal", "mean": 300.0, "sd": 200.0, "min": 250.0, "max": 350.0}}
    result = run_monte_carlo(load_scenario(write_scenario({"monte_carlo": {"runs": 30, "vary": vary}})))
    drawn = [rep.varied["service.mean_seconds"] for rep in result.replications]
    assert all(250.0 <= value <= 350.0 for value in drawn)
    assert 250.0 in drawn and 350.0 in drawn  # with sd 200 some draws must hit each limit


INVENTORY_INPUTS = {
    "start_on_hand": 50,
    "reorder_point": 20,
    "order_quantity": 40,
    "lead_time_days": 2,
    "demand": {"dist": "uniform_int", "low": 0, "high": 20},
}


def inventory_scenario(write_scenario: ScenarioWriter, vary: dict[str, object]) -> Path:
    return write_scenario(
        {"model": "reference.reorder_point_inventory", "window": {"days": 30}},
        replace={"inputs": INVENTORY_INPUTS, "monte_carlo": {"runs": 6, "vary": vary}},
    )


def test_a_whole_number_input_is_varied_with_choice(write_scenario: ScenarioWriter) -> None:
    path = inventory_scenario(write_scenario, {"lead_time_days": {"dist": "choice", "values": [1, 2, 4]}})
    result = run_monte_carlo(load_scenario(path))
    assert {rep.varied["lead_time_days"] for rep in result.replications} <= {1, 2, 4}
    assert set(result.summary) == {"fill_rate", "stockout_days", "mean_on_hand"}


def test_a_range_the_model_cannot_accept_is_refused_before_any_run(write_scenario: ScenarioWriter) -> None:
    """A whole-number input cannot take a draw from a continuous range: say so at load, not at run 37."""
    path = inventory_scenario(write_scenario, {"reorder_point": {"dist": "uniform", "low": 10, "high": 30}})
    with pytest.raises(ScenarioError) as caught:
        load_scenario(path)
    problem = caught.value.problems[0]
    assert problem.startswith("monte_carlo.vary.reorder_point: the model does not accept the value 10.0")
    assert "inputs.reorder_point" in problem and "valid integer" in problem


class _NoInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")


_ONE_METRIC = (MetricSpec(name="x", unit="", better="lower", description="A test value"),)


@register
class _NotANumber(Model[_NoInputs]):
    name = "test.not_a_number"
    summary = "Returns a value that is not a number."
    inputs_model = _NoInputs
    metrics = _ONE_METRIC

    def run(self, sim: Simulation, inputs: _NoInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        return {"x": float("nan")}


@register
class _WrongNames(Model[_NoInputs]):
    name = "test.wrong_names"
    summary = "Returns a metric it never declared."
    inputs_model = _NoInputs
    metrics = _ONE_METRIC

    def run(self, sim: Simulation, inputs: _NoInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
        return {"y": 1.0}


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("test.not_a_number", "every metric must be a finite number"),
        ("test.wrong_names", "missing ['x'], not declared ['y']"),
    ],
)
def test_a_model_that_returns_nonsense_stops_the_study(
    write_scenario: ScenarioWriter, model: str, expected: str
) -> None:
    path = write_scenario({"model": model}, replace={"inputs": {}})
    with pytest.raises(ModelError) as caught:
        run_monte_carlo(load_scenario(path))
    assert expected in str(caught.value) and "run 0" in str(caught.value)


def test_registering_a_second_model_under_a_taken_name_is_refused() -> None:
    with pytest.raises(ModelError, match="already registered"):

        @register
        class _Clash(Model[_NoInputs]):
            name = "test.wrong_names"
            summary = "Clashes."
            inputs_model = _NoInputs
            metrics = _ONE_METRIC

            def run(self, sim: Simulation, inputs: _NoInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
                return {"x": 0.0}


def test_results_are_plain_json_with_seeds_as_text(write_scenario: ScenarioWriter) -> None:
    result = run_monte_carlo(load_scenario(write_scenario()))
    results = results_dict(result)
    assert json.loads(results_bytes(results)) == results
    assert results["runs"] == 5 and len(results["replications"]) == 5
    assert all(isinstance(rep["seed"], str) and rep["seed"].isdigit() for rep in results["replications"])
    assert set(results["summary"]["mean_wait_seconds"]) == {"n", "median", "p10", "p90", "min", "max", "mean", "worst"}
    text = json.dumps(results)
    assert "created" not in text and "/" not in text.replace("reference.", "")  # no clock, no path of any kind


def test_models_from_other_packages_load_through_entry_points(monkeypatch: pytest.MonkeyPatch) -> None:
    """One good plugin, one that fails to import, one that is not a model: the good one still works."""

    class Good(Model[_NoInputs]):
        name = "plugin.good"
        summary = "A model declared by another package."
        inputs_model = _NoInputs
        metrics = _ONE_METRIC

        def run(self, sim: Simulation, inputs: _NoInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
            return {"x": 1.0}

    class Entry:
        def __init__(self, name: str, target: object) -> None:
            self.name = name
            self._target = target

        def load(self) -> object:
            if isinstance(self._target, Exception):
                raise self._target
            return self._target

    entries = [Entry("good", Good), Entry("broken", ImportError("no module named orbital")), Entry("wrong", object)]
    monkeypatch.setattr(model_module, "entry_points", lambda group: entries if group == "simcore.models" else [])
    monkeypatch.setattr(model_module, "_plugins_loaded", False)
    monkeypatch.setattr(model_module, "_PLUGIN_PROBLEMS", [])
    assert "plugin.good" in known_models()
    assert get_model("plugin.good") is Good
    with pytest.raises(ModelError) as caught:
        get_model("nope")
    message = str(caught.value)
    assert "unknown model 'nope'" in message and "plugin.good" in message
    assert "plugin 'broken' could not be loaded (ImportError: no module named orbital)" in message
    assert "plugin 'wrong' is not a simcore Model class" in message


def test_a_second_thread_waits_for_plugins_still_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    """While one thread is loading plugins, another asking for a model waits; it is not told the model is unknown."""
    import threading

    class Slow(Model[_NoInputs]):
        name = "plugin.slow"
        summary = "A model whose package takes a while to import."
        inputs_model = _NoInputs
        metrics = _ONE_METRIC

        def run(self, sim: Simulation, inputs: _NoInputs, files: Mapping[str, Path]) -> Mapping[str, float]:
            return {"x": 1.0}

    loading = threading.Event()
    release = threading.Event()

    class Entry:
        name = "slow"

        def load(self) -> object:
            loading.set()
            assert release.wait(5)
            return Slow

    monkeypatch.setattr(model_module, "entry_points", lambda group: [Entry()] if group == "simcore.models" else [])
    monkeypatch.setattr(model_module, "_plugins_loaded", False)
    monkeypatch.setattr(model_module, "_PLUGIN_PROBLEMS", [])
    found: list[object] = []

    def ask() -> None:
        try:
            found.append(get_model("plugin.slow"))
        except ModelError as error:
            found.append(error)

    first = threading.Thread(target=known_models)
    first.start()
    assert loading.wait(5)
    second = threading.Thread(target=ask)
    second.start()
    second.join(0.3)  # the plugin is still loading: the second thread must be waiting, not answered
    answered_early = list(found)
    release.set()
    first.join(5)
    second.join(5)
    assert answered_early == []
    assert found == [Slow]
