# simcore

A small simulation core for runs you can repeat and trace. A scenario file goes in; a
range of outcomes comes out, with the assumptions, the data sources and the hashes
needed to check where every number came from.

This repository holds the shared core (`core/`) and the orbital simulator built on it
(`orbital/`, see "Orbital coverage" below). The factory digital twin lives in a separate,
private repository and uses this core as a dependency.

## Try it

Needs Python 3.12.

```
python3 -m venv .venv
.venv/bin/python -m pip install -e "core[dev]" -e orbital
.venv/bin/simcore run core/examples/help-desk.yaml
```

That runs a one-day help desk 200 times and prints, for each measure, the median, the
10th to 90th percentile and the worst run. It also writes a run folder under `runs/`:

| File | What it is |
|---|---|
| `scenario.yaml` | The scenario exactly as it was run |
| `results.json` | Every run's numbers and the ranges. Identical runs give an identical file |
| `replications.csv` | The same numbers, one row per run |
| `report.html` | A one-page summary. It loads nothing from outside |
| `run.json` | When it ran, on what code and platform, and the SHA-256 of each of the four files above |

Other commands:

```
.venv/bin/simcore validate core/examples/help-desk.yaml   # check a file without running it
.venv/bin/simcore replay runs/<run folder>                # check the stored files, rerun, compare
.venv/bin/simcore models                                  # list the models a scenario can name
bash scripts/gate.sh                                      # lint, format check, strict types, tests
.venv/bin/python scripts/mutate.py                        # break the code 136 ways; every one must fail a test
```

## What the core guarantees

- **Same file, same results.** One seed in the scenario file drives everything random.
  Run number i uses the same seed whatever the total number of runs.
- **A range, never one number.** A scenario needs at least two runs. Every measure is
  reported as median, 10th to 90th percentile and the worst run seen. "Worst" means the
  worst of the runs made, not a guaranteed limit.
- **A broken scenario is refused in plain words.** Every problem is listed with the field
  it is about. Unknown fields, quoted numbers and a start time without a time zone are
  errors, not guesses. So are an impossible date, a repeated key, a number YAML tools read
  differently from how it looks (`010`, `0x10`, `1_000`, `1:30`), and YAML aliases and
  merge keys (a few lines of nested aliases can expand into billions of items). Varied
  inputs are checked against the model at load: both ends of a uniform range, every
  choice, and the limits of a normal, or 4 standard deviations out where it has no limit.
  A normal without a limit can still draw beyond that about once in 16,000 draws; the
  study then stops and names the run.
- **Every figure can be traced.** The report prints the seed, the scenario hash, the
  input-file hashes and the hash of the code that ran. `simcore replay` first checks that
  the stored scenario, results, CSV and report still match their recorded hashes, then
  reruns the scenario and says whether the results are identical. It also notes if the
  code, an input file, the Python version or the machine has changed since the run.
- **Data is labelled.** Each data source is marked real (with its fetch date, so its age
  is shown) or synthetic (with its generator and seed).

## Orbital coverage

```
.venv/bin/simcore run orbital/examples/pnw-walker.yaml
```

The model `orbital.constellation_coverage` answers one question: over a window, how much of
the time does a grid of ground points, and each ground station, have at least one satellite
above a minimum elevation, and how long are the gaps? The constellation is either a Walker
pattern (planes, satellites per plane, altitude, inclination, phasing) or a file of two-line
elements (TLEs). Positions come from SGP4.

The example is an illustration, not a real system: 24 satellites in 4 planes at 550 km and
53 degrees, watched from a grid over Washington and Oregon and from one station near
Bothell. Where the constellation is when the window opens is unknown, so each of the 30 runs
turns it by a random angle; that is the only thing that differs between runs.

How it was checked (all in `orbital/tests/test_validation.py`):

- **SGP4 against the published verification set** (Vallado et al., "Revisiting Spacetrack
  Report #3"): five cases, a low orbit, a drag case, a 12-hour Molniya, a GPS orbit and a
  geostationary orbit. Positions agree to under 1e-8 km over one to two days, which is the
  last digit the reference prints. The reference files are the copies shipped inside the
  `sgp4` package; they were not fetched separately.
- **One pass by hand.** A circular equatorial orbit over a station on the equator: pass
  length from the viewing geometry and the oblateness-corrected orbit rate is 508.22 s, the
  code gives 508.21 s; time between passes 6,139.46 s by hand, 6,139.42 s from the code.
- **Walker geometry** measured from where SGP4 puts the satellites, not from the inputs:
  plane spacing within 0.05 degrees and in-plane position within 0.3 degrees of the formula.
- **Published constants**: the sidereal angle at J2000 and the WGS-84 polar radius.
- **Two code paths, one answer**: the model samples every step; a separate pass finder
  refines rise and set to a millisecond. Their contact times agree to within the step.

Orbital limits:

- **Line of sight only.** No lighting, weather, sensor quality, link budget or data volume.
- **Sampled in time.** Every duration is good to about one `step_seconds`, and a pass
  shorter than one step can be missed.
- **A Walker orbit comes out about 3 km lower than the altitude asked for** (546.8 km for
  550 km), because SGP4 reads mean motion in its own convention. Walker orbits have no drag.
- **Real elements age.** SGP4 positions from a TLE are good to roughly a kilometre near the
  element date and get worse with time, so a window more than 14 days from the element date
  is refused unless `max_element_age_days` is raised. A TLE constellation has nothing random
  in it, so its runs are identical and the range collapses to one value.
- **SGP4 does not always say when an object has come down**, so positions are also checked
  to be above 80 km and within a million km; a run that fails this stops with a message.
- **Frames.** UTC is used where UT1 belongs and polar motion is ignored: up to about 0.4 km
  on the ground. Fine for coverage, not for pointing an antenna.
- **Window edges.** A gap cut off by the start or end of the window is counted at the length
  seen, so the longest gap can be understated on a short window.
- **One number per metric.** The report has no map of the grid and no pass list yet. The
  pass list for one satellite and one station is available in Python (`simorbital.passes`).
- **No real constellation is shipped.** The TLE path is tested with published verification
  elements; bring your own TLE file for a real system.
- **Not for conjunction screening or any operational or flight-safety use.**

## Writing a model

A model is a class with a name, an input schema, a list of metrics (each with a unit and
whether higher or lower is better) and a `run` method that returns one number per metric.
`core/src/simcore/reference/queue.py` is an event-driven example and
`core/src/simcore/reference/inventory.py` is a stepped one. A model in another package is
declared through the `simcore.models` entry-point group; a scenario file can only name a
model that an installed package has declared.

## Limits

- **Repeatable on the same platform and Python version.** Uniform draws are the same on
  any Python. The exponential and normal draws use the platform maths library, so the
  last digit can differ between machines. `run.json` records the Python version and the
  platform for that reason.
- **Replay catches accidents, not forgery.** Someone who edits a stored file and `run.json`
  together is not caught. The code hash covers simcore and the model's own package, not
  other packages a model imports.
- **One process.** Runs happen one after another. The reference queue handles about
  600,000 events per second on the laptop this was written on (measured 2026-12-02).
- **One number per metric per run.** A model cannot yet return a time series.
- **The reference models are for testing the core.** Their data is synthetic and says so.
- **The Dockerfile has never been built.** Docker was not installed on the laptop this was
  written on. The file is short and follows the three setup commands above, but until
  `docker build -t simcore .` succeeds once it is unverified.
- Dependencies and their licenses are in `DEPENDENCIES.md`.
