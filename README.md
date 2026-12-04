# simcore

A small simulator for satellite constellations, and the core it runs on. You describe a
constellation in a scenario file; it tells you how much of the time a region and your ground
stations are covered, how long the gaps are, how near the satellites come to each other and to
other objects, and how all of that gets worse when satellites fail, a launch slips or a station
goes down. Every answer is a range across seeded runs, and every number on a report can be
traced back to the scenario file, the seed and the data that produced it.

It is for students, hobbyists and small teams doing early design work on a laptop. It is not a
flight-safety tool. Read "What this is not" before you rely on any number here.

The repository holds three Python packages: the shared core (`core/`: scenario files, seeded
runs, ranges, reports, replay, comparison), the orbital models built on it (`orbital/`) and a
small local API for the web interface (`api/`).

## Try it

Needs Python 3.12.

```
python3 -m venv .venv
.venv/bin/python -m pip install -e "core[dev]" -e orbital
.venv/bin/simcore run orbital/examples/pnw-walker.yaml
```

That runs a one-day coverage study 30 times and prints, for each measure, the median, the
10th to 90th percentile and the worst run. It also writes a run folder under `runs/`:

| File | What it is |
|---|---|
| `scenario.yaml` | The scenario exactly as it was run |
| `results.json` | Every run's numbers and the ranges. Identical runs give an identical file |
| `replications.csv` | The same numbers, one row per run |
| `report.html` | A one-page report: ranges, detail tables from the first run, assumptions, data sources, hashes. It loads nothing from outside |
| `run.json` | When it ran, on what code and platform, and the SHA-256 of each of the four files above |

Other commands:

```
.venv/bin/simcore validate <scenario.yaml>                # check a file without running it
.venv/bin/simcore replay runs/<run folder>                # check the stored files, rerun, compare
.venv/bin/simcore compare runs/<baseline> runs/<other>    # put stored runs side by side
.venv/bin/simcore models                                  # list the models a scenario can name
.venv/bin/simorbital view runs/<run> [runs/<other>] --open  # map, globe and timeline; two runs side by side
.venv/bin/simorbital fetch-tle <https URL> --out sats.tle   # download elements and record where and when
bash scripts/risk_report.sh                               # the risk set below
bash scripts/gate.sh                                      # lint, format check, strict types, tests
.venv/bin/python scripts/mutate.py                        # break the code 262 ways; every one must fail a test
```


## Published copy

A copy of the orbital page is on GitHub Pages: https://tarang-tj.github.io/simcore/. It has no API behind it.
`scripts/publish-pages.sh <runs folder> <out folder>` starts a local API on the runs, saves its answers (the run
list, each run's picture data and every comparison) with `scripts/export-static.py`, and builds the page to read
those files. A run the API refuses to draw is left out. The copy says on the page which day it was saved.

## Worked example: a small constellation over the Pacific Northwest

The design is an illustration made up for this example, not a real or planned system:
24 satellites in 4 planes (a Walker 24/4/1 pattern) at 550 km and 53 degrees. The question is
how well it sees Washington and Oregon. "Sees" means at least one satellite is more than 25
degrees above the horizon of a grid point; a ground station near Bothell uses 10 degrees.
The grid has a point every degree, 80 in all. Nothing about lighting, weather or the camera is
modelled.

**1. Run the design as planned, over a year.**

```
.venv/bin/simcore run orbital/examples/risk/baseline.yaml
```

A full year at one-minute steps would be slow, so the scenario simulates 13 single days, 30
days apart, and says so in its assumptions. Each of the 30 runs turns the whole constellation
by a random angle, because nobody knows where it will be when the window opens. Baseline
result: a grid point has a satellite in view 26 percent of the time, the longest gap at any
point is 200 minutes, and Bothell gets about 800 minutes of contact a day and never waits more
than 9 minutes.

**2. Run a failure case.**

```
.venv/bin/simcore run orbital/examples/risk/fail-10.yaml
```

This is the same file with one block added: `risk: {failure_fraction: 0.1}`. Ten percent of 24
rounds to two, so in each run two satellites picked at random are dead for the whole year.

**3. Put the two side by side.**

```
.venv/bin/simcore compare runs/<baseline folder> runs/<fail-10 folder>
```

It prints each measure for both runs and writes `compare.html`. With two satellites lost, grid
coverage falls from 0.2615 to 0.2400 (8.2 percent worse), the longest gap grows from 200 to
223 minutes, and Bothell's longest wait goes from 9 to 26 minutes.

**4. Read the report.** Open `report.html` in the failure run's folder. From the top:

- **Results.** One row per measure: median, 10th to 90th percentile, the worst of the 30 runs,
  and a small chart of how the runs spread. A narrow range here means the answer barely depends
  on where the constellation starts or which satellites died.
- **Details from run 0.** What was broken in that run (which two satellites), every grid point
  with its share of time covered and longest gap, the number of satellites in view of Bothell
  hour by hour, and every pass over Bothell in the first 24 hours. These rows are one run, and
  the page says so.
- **Assumptions and data sources.** Copied from the scenario file. If a number surprises you,
  this is where to look first.
- **How to trace this report.** The seed, the hash of the scenario file and of every input
  file, the hash of the code, and the results hash that `simcore replay` checks.

## The risk set

```
bash scripts/risk_report.sh
```

Runs the year baseline and six broken versions of it, then compares the seven (about ten
minutes in all). Medians of 30 runs each, seed 20261202:

| Case | Grid coverage | Longest gap (min) | Bothell contact (min/day) | Bothell longest wait (min) |
|---|---|---|---|---|
| As designed | 0.2615 | 200 | 800.5 | 9 |
| 1 percent failed (1 satellite) | 0.2508 (4.1% worse) | 223 | 775.5 | 26 |
| 5 percent failed (1 satellite) | 0.2508 (4.1% worse) | 223 | 775.5 | 26 |
| 10 percent failed (2 satellites) | 0.2400 (8.2% worse) | 223 | 750.5 | 26 |
| Plane 2 launched 30 days late | 0.2565 (1.9% worse) | 307.5 | 789.0 | 175 |
| Plane 2 launched 90 days late | 0.2467 (5.7% worse) | 308 | 765.3 | 175 |
| Plane 2 launched 180 days late | 0.2318 (11.3% worse) | 308 | 730.5 | 175 |

How to read it:

- **1 and 5 percent give the same row.** One percent of 24 satellites is less than one, and
  the rule is that a failure case never kills fewer than one. Five percent rounds to one as
  well. The two cases are the same study, and the report says how many satellites died.
- **A late plane hurts the longest gap about as much at 30 days as at 180.** The longest gap is
  the worst over the simulated days, and in most runs one day without plane 2 is as bad as
  several. How long the delay lasts shows in the coverage share and in contact per day.
- **The ranges are narrow.** With nothing else random, a run differs only in where the
  constellation starts and which satellites fail, and over whole days the ground sees nearly
  the same pattern either way.

**A station outage is run separately.** An outage lasts hours, so it cannot be mixed with a
year that is represented by 13 sampled days: it would land on one of them and be counted 28
times too heavily. The scenario loader refuses that combination. The script instead runs the
one-day example with and without a 12-hour outage at Bothell (`pnw-walker.yaml` and
`pnw-walker-outage.yaml`) and writes `compare-outage.html`: contact on that day falls from 800.75 to 400.25 minutes and the longest wait rises from 9 to 722.75 minutes. Grid coverage
is unchanged, because it does not depend on a ground station.

The rules behind the three kinds of case:

| Case | Rule | What it leaves out |
|---|---|---|
| Failure | `failure_fraction` of the satellites, rounded to the nearest whole number and never fewer than one, picked at random in each run, are dead for the whole window | Failures part-way through the window; failures that cluster in one plane |
| Launch delay | Every satellite of one named Walker plane is absent from the start of the window until the delay has passed | Partial deployments; satellites drifting to their slots; needs a Walker constellation |
| Station outage | A named station sees nothing for the stated hours. Refused with day sampling, and refused if it starts after the window ends | Degraded service; the cause of the outage |

## Close approaches

```
.venv/bin/simcore run orbital/examples/pnw-close-approach.yaml
```

The model `orbital.close_approach` screens the constellation's satellites against each other
and against a sample of other objects from a TLE file, and reports the closest distance seen,
how many pairs came nearer than a threshold, and how many separate close passes there were.
The report lists the first run's closest passes (up to 25 of those near enough to be refined)
with both object names and the time.

The example's "debris" is **synthetic**: 60 made-up objects between 500 and 600 km, written by
`orbital/examples/make_debris_sample.py` from a fixed seed and labelled synthetic in the
scenario and on the report. Against that sample the closest approach in a day had a median of
3.58 km across 30 runs (10th to 90th percentile 1.33 to 5.45 km), with a median of
21 pairs inside 25 km. Those numbers describe the made-up sample and nothing else.

How the screen works: distances are sampled every step; every low point that could hide a pass
under the limit is refined on two finer grids and finished with a parabola through the three
lowest squared distances. A sample is only skipped when it is too far above the limit for two
objects to close the difference in half a step at twice escape speed. The search runs from
the first sample to the end of the window. A pair that is still closing at either edge of the
window is reported at the edge, since the true closest point lies outside it. A pair that stays
close (two satellites in one plane, say) has a closest point every orbit, and each one is
counted as a separate pass; the count of pairs does not have that problem.

## See it, and bring real elements

```
.venv/bin/simorbital view runs/<baseline folder> runs/<fail-10 folder> --out view.html --open
```

writes one page that needs nothing else: a map and a globe for each run, one timeline for both,
play and pause, the grid points lit when a satellite is above the mask, the ground station, and
a link to each run's report. Before the page is written, run 0 of each stored study is
recomputed and compared with the stored numbers; if they differ the page is refused, so the
picture cannot disagree with the report. Every heading carries the scenario name, the seed and
the element date ("designed orbits, no element date" for a Walker pattern).

```
.venv/bin/simorbital fetch-tle https://<a source you choose>/<group>.tle --out sats.tle
```

downloads a TLE file and writes `sats.tle.source.yaml` beside it with the address, the fetch
time, the file's hash and the element dates. Paste its `data_sources` entry into your scenario
and the report shows where the elements came from and how old they were. Only https addresses
are fetched, a redirect to anything else is refused, the file is saved only if it parses as
TLEs, and a query string (often a key) is left out of the record. Whenever a study reads a TLE
file, its report lists every element set with its date and its age when the window opens, and
a window more than 14 days from an element date is refused unless you raise the limit.

A 500-satellite, 90-day study (`orbital/examples/perf-500-sats-90-days.yaml`: 9 sampled days at
a two-minute step) took 39 seconds for 5 runs on an Apple M3 laptop on 2026-12-02.
`LIMITATIONS.md` says what that sampling costs.

## The web interface

```
.venv/bin/python -m pip install -r api/requirements.lock && .venv/bin/python -m pip install --no-deps -e api
cd apps/orbital-ui && npm install && npm run bundle && cd ../..
.venv/bin/simcore-api --runs runs        # then open http://127.0.0.1:8750/
```

A React and TypeScript page served by a small FastAPI program on this machine only (127.0.0.1).
Pick a stored coverage run. The Globe tab shows it as a three-dimensional scene: the Earth with day
and night (approximate), every satellite with the cone of ground that can see it above the grid
mask, the study grid as posts (teal while a satellite is above the point, amber while it waits) and
each ground station with a line to every satellite above its own, usually lower, mask. The picture
is the first day of run 0; for a longer study the page says so and says what falls after that day.
Around it are the question the run answers,
the longest gap (median of all runs), the supporting figures, the seed and assumptions, a comparison
of the longest gap across the other coverage runs in the same runs folder, and the day as a strip
with play, pause and a clock. Drag to turn the Earth, scroll to come closer. The Region tab is the
flat map with coastlines, at the region or the world; the Report tab has the stored report, the run
id and hash and the assumptions. A second run can be picked beside the first: the two share the
clock, a switch chooses which one the scene and figures show, the Region tab shows both maps, and
"Compare the numbers" opens the side-by-side comparison.

The page computes no results. The API reads stored runs, recomputes run 0 for the picture and
refuses to send it if it no longer matches the stored numbers; which satellites a station sees, the
sun's position and the medians all come from the API and are tested in Python. What the page does
itself is small: it places a satellite between two stored frames so that it moves smoothly, orders
the comparison rows by their medians, counts what a list holds (runs, grid points, assumptions) and
names the lowest and highest station mask. Nothing is loaded from outside:
three.js, the Barlow fonts and the two NASA Earth pictures are bundled (see DEPENDENCIES.md). If the
browser has no WebGL, if it draws WebGL in software with no graphics card (a few frames a second),
if the graphics context is lost, or if you ask, the globe is drawn flat with the same panels, and
the page says which and offers the way back where there is one. Adding `?scene=3d` to the address
asks for the scene whatever the browser draws it with; the browser check uses that, because headless
Chrome draws in software. While a run is being read the page says so, and a run already read in the
same visit is not asked for again. With "reduce motion" set in the system, nothing plays or flies by
itself. A run id is a folder name directly under the runs folder and nothing else.

`bash scripts/gate-ui.sh` type-checks the page, bundles it, scans the license of every
installed package and then drives the page in headless Chrome (`scripts/browser-check.sh`, 287
checks: what the scene drew against the API, every figure against the API, real clicks, drags and
wheel turns, play and pause, the tabs, a second run, the flat views, reduced motion, 1440 and 390
pixels wide). `apps/orbital-ui/scripts/break-check.py` breaks the page 64 ways in a scratch copy and
confirms the browser check fails each time. It needs
Chrome; without it the gate prints SKIP and the page is unverified. No person has used the page by
hand. The frame rate at 600 satellites and what is approximate are in LIMITATIONS.md. The static
`simorbital view` page needs none of this and shows the same picture without coastlines.

## What this is not

- **Not a flight-safety or conjunction-assessment tool, and not a substitute for operational
  screening.** Positions come from SGP4 and two-line elements. The usual figure quoted for a
  low orbit is an error of about a kilometre at the element date, growing by a kilometre or
  more each day; eccentric and high orbits are worse. Those figures were not measured here.
  They are already larger than the distances that matter in a real conjunction. The close-approach model
  reports the closest distance those elements give. It never reports a collision probability,
  because nothing here knows how uncertain each position is. Do not plan a manoeuvre, or
  decide not to, from this output. Operators get conjunction warnings from their space
  surveillance provider.
- **Not an image-quality or link model.** Coverage is line of sight above an elevation mask.
- **Not a lifetime model.** Walker orbits have no drag and satellites do not decay, run out of
  fuel or drift out of their slots.
- **Not validated against a flown constellation.** The orbit mechanics are checked against
  published cases (below). The coverage and risk numbers are checked against hand calculations
  and slower independent code, not against operational data.

## The coverage model

The model `orbital.constellation_coverage` answers one question: over a window, how much of
the time does a grid of ground points, and each ground station, have at least one satellite
above a minimum elevation, and how long are the gaps? The constellation is either a Walker
pattern (planes, satellites per plane, altitude, inclination, phasing) or a file of two-line
elements (TLEs). Positions come from SGP4. `orbital/examples/pnw-walker.yaml` is the one-day
version of the worked example above.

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
- **Risk rules against the positions.** For a failure, a late plane, an outage and day
  sampling, the model's contact time is compared with the same quantity worked out in the test
  from each satellite's own positions (`orbital/tests/test_risk.py`).
- **Close approaches against brute force.** For a head-on pair (about 15 km/s closing speed)
  and a crossing pair, the three closest passes found by the screen at 30, 60 and 120 second
  steps match a brute-force search at quarter-second then millisecond spacing to within two
  metres and two milliseconds, including a pass after the last sample of the window
  (`orbital/tests/test_screen.py`). The independent review ran 1,321 passes over five seeds
  and saw none missed or doubled away from the window edges.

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
- **Day sampling.** With `sample_every_days: N` one whole day in every N is simulated and the
  rest is not. Anything that happens between sampled days is not seen, a gap is measured
  inside one day, and "per day" means per simulated day.
- **Grid resolution.** Coverage is computed at the grid points only. The example's one-degree
  grid is about 111 km north to south; a feature smaller than the spacing can be missed.
- **A constellation read from a TLE file with a failure case** lists at most 12 dead
  satellites by name in the report; the count is always exact.
- **The pictures are one run.** Both the web interface and the static `simorbital view` page draw
  the first day of run 0. The flat views draw satellites at the point below them; the
  three-dimensional scene draws them at their mean orbit radius. The numbers that count are the
  ones in the report.
- **Close-approach limits.** One satellite pair is assumed to have at most one closest point
  within two steps, which holds when the step (120 s at most) is far below the orbit period.
  Objects in the catalog file are not screened against each other. A catalog entry that is
  an exact copy of a member's element set is left out; a file that lists one element set twice
  is refused. A study is refused above 4,000,000 satellite-steps at `validate`, and above
  200,000 close passes to refine during a run.
- **Elements come from a file you supply or fetch.** No provider is built in and nothing is
  downloaded on its own. `simorbital fetch-tle` saves a file from an https address you give
  and writes the `data_sources` entry for it; you still list the file under `input_files`.
- **No real constellation is shipped.** The TLE path is tested with published verification
  elements; bring your own TLE file for a real system.
- **Not for operational or flight-safety use.** See "What this is not".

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
- **A model can refuse a study before the first run.** `validate` and `run` both ask the model
  to check the things it can know in advance. The orbital models check for a study too large
  for memory, a stale or repeated element set, an object that comes down inside the window, a
  failure case that leaves no satellite and an outage that starts after the window. A problem
  that depends on a run's random draws can still stop a study part-way; the run is named.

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
- **One number per metric per run, plus tables for the first run.** A model can add detail
  tables with `sim.table(...)`; only run 0's are kept. There is no time-series output.
- **A comparison reads stored runs.** `simcore compare` recomputes nothing, refuses runs from
  different models, and warns when seeds, run counts, windows, code or input files differ.
- **The reference models are for testing the core.** Their data is synthetic and says so.
- **The container image was built and checked once**, on 2026-12-02 with Colima on an Apple M3
  (linux/arm64): about 526 MB, both examples run and the gate passes inside it. It runs as root.
- **Results differ between macOS and Linux in the last digits.** The same scenario and seed gave
  results hash a1793d0d... on macOS and a7387ba5... in the Linux container for the Pacific
  Northwest example. A run replays identically only on the platform it was made on.
- Dependencies and their licenses are in `DEPENDENCIES.md`.

## Contributing and license

See `CONTRIBUTING.md`, and `LIMITATIONS.md` for accuracy, data limits and non-goals. Released under the MIT License (`LICENSE`).
