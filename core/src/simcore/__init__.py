"""simcore: a small seeded simulation core (scenarios, runs, Monte Carlo ranges, reports)."""

from . import reference as reference  # importing it registers the built-in reference models
from .engine import Simulation
from .errors import ModelError, ScenarioError, SimcoreError, SimulationError, StoreError
from .model import MetricSpec, Model, get_model, known_models, register
from .montecarlo import MonteCarloResult, results_dict, run_monte_carlo
from .rng import Stream, derive_seed
from .scenario import LoadedScenario, load_scenario
from .schema import Scenario
from .store import replay, save_run

__version__ = "0.1.0"

__all__ = [
    "LoadedScenario",
    "MetricSpec",
    "Model",
    "ModelError",
    "MonteCarloResult",
    "Scenario",
    "ScenarioError",
    "SimcoreError",
    "Simulation",
    "SimulationError",
    "StoreError",
    "Stream",
    "__version__",
    "derive_seed",
    "get_model",
    "known_models",
    "load_scenario",
    "register",
    "replay",
    "results_dict",
    "run_monte_carlo",
    "save_run",
]
