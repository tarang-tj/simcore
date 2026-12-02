# PLAN.md: shared simulation core, orbital simulator, factory digital twin

Phase 0 only. Nothing is installed and no code is written. Waiting for TJ's approval.

Written 2026-12-02 from the master prompt (Part 1 of the simulator prompts).

## 1. What gets built

| Package | What it is | Who sees it |
|---|---|---|
| `core` | Clock, event queue, seeded randomness, scenario files, run store, Monte Carlo runner, report builder | Public |
| `orbital` | Constellation design and risk: TLE ingest, SGP4, Walker builder, coverage, gaps, passes, failure and delay cases | Public |
| `factory` | A line model built from production logs, replay validation, what-if compare, bullwhip view | Private |
| `apps/orbital-ui`, `apps/factory-ui` | React front ends | Same as their package |

Out of scope for all phases: accounts, hosting, payments, real customer factory data, any flight-safety or operational conjunction claim.

## 2. Decided 2026-12-02: two repos

TJ chose two repos ("2 repos build"). The reasoning that led there is kept below.

The master prompt asks for one monorepo and also says the factory package must never appear in a public repo, release or git history. Those two do not fit together: publishing any part of a monorepo publishes its whole history.

**Proposed default: two repos.**
- `simcore` (public later): `core`, `orbital`, `apps/orbital-ui`.
- `factory-twin` (private, never pushed to a public remote): `factory`, `apps/factory-ui`, and `core` installed from the first repo as a pinned dependency.

The alternative is one private monorepo plus a scripted export of the public packages into a clean repo at release time. It works, but one mistake in the export leaks the private code.

This folder (`~/dev/simcore`) is the first repo. The private `factory-twin` repo does not exist yet; it is created in Phase 4.

## 3. Architecture

```
scenario file (YAML) --validate--> Scenario (Pydantic)
        |
        v
   core.Runner --seeded RNG--> model.step / model.handle(event)
        |                              ^
        |                 orbital model | factory model
        v
   run store (scenario + code version + inputs hash + results)
        |
        v
   Monte Carlo summary (median, p10, p90, worst) --> CSV / JSON / one-page HTML
```

- **Two time styles in one core.** Orbital uses fixed time steps (propagate every N seconds). Factory uses discrete events (job arrives, machine fails). The core offers both a stepped clock and an event queue; a model picks one.
- **Reproducibility.** One root seed per run. Each random stream (failures, downtime, demand) gets its own child generator derived from the root seed and a stream name, so adding a new random draw to one stream does not change the others.
- **Run store.** SQLite file plus a results folder per run. A run id maps to: scenario text, git commit of the code, SHA-256 of every input file, results.
- **API between UI and Python.** A small local HTTP API (FastAPI) started by Docker Compose. The UI never computes results itself; it only displays what a stored run contains.

## 4. Data schemas (proposed; fix these before I code)

### 4.1 Scenario file (core)

```yaml
name: pnw-imaging-baseline
model: orbital            # orbital | factory
seed: 20261202
window: { start: 2027-01-01T00:00:00Z, days: 90 }
monte_carlo: { runs: 200, vary: [failures] }
inputs: { ... model specific ... }
assumptions:              # free text, printed on every report
  - "Minimum elevation 20 degrees"
```

Validation errors name the field and the fix ("window.days must be 1 to 3650, got 0"), never a stack trace.

### 4.2 Orbital inputs

| Object | Fields |
|---|---|
| `TleSet` | source (file path or URL), fetched_at, list of (name, line1, line2) |
| `Walker` | planes, sats_per_plane, altitude_km, inclination_deg, phasing (F), raan_spread_deg (360 = delta, 180 = star) |
| `GroundStation` | name, lat, lon, alt_m, min_elevation_deg |
| `Grid` | lat/lon bounds, resolution_deg |
| `Sensor` | min_elevation_deg or swath half-angle |
| `Risk` | failure_fractions [0.01, 0.05, 0.10], plane_delays_days [30, 90, 180], station_outages |

### 4.3 Factory inputs (three log types)

| Log | Required columns | Rejected when |
|---|---|---|
| Orders / jobs | job_id, release_time, due_time, quantity, routing (ordered station list) | missing routing, due before release, quantity <= 0 |
| Machine events | station_id, job_id (blank for downtime), event_type (run, setup, down), start, end, down_reason | end before start, two jobs overlapping on one single-capacity station |
| Station list | station_id, capacity, cycle_time_s, shift_calendar | cycle time <= 0, station in a routing but not listed |

Every value in the inferred model carries a tag: `observed`, `inferred`, or `user`.

## 5. Validation cases (the part that decides whether the model is right)

### Orbital
1. **SGP4 against published reference cases.** The standard verification set is the one published with "Revisiting Spacetrack Report #3" (Vallado et al.). I will fetch it in Phase 2, pick at least three cases (one low orbit, one high-eccentricity, one deep-space), and record position error in the tests. I have not fetched or checked that file in this session.
2. **One satellite, one station, one pass, checked by hand.** Rise, peak elevation and set times computed independently and compared.
3. **Walker counts and geometry.** T satellites in P planes: plane spacing and in-plane phasing match the formula.
4. **Coverage sanity.** A single equatorial satellite never covers the poles; coverage percent rises as satellites are added.

### Factory
1. **Tiny factory with a known answer.** 3 stations, 20 jobs, deterministic times: throughput and bottleneck computable by hand.
2. **Replay on synthetic logs with known ground truth.** Generate logs from a known line, build the twin from the logs only, and check the inferred line and the replayed week against the truth.
3. **Bad logs are rejected** with the specific reason, one test per rejection rule.
4. **Queue theory check.** A single station with random arrivals and service should match the textbook M/M/1 average wait within sampling error.

## 6. Dependencies (to confirm before any install)

The master prompt requires `DEPENDENCIES.md` with every license before installing. Candidates, with licenses to be verified from each project's own license file in Phase 1, not from memory:

| Need | Candidate |
|---|---|
| Schemas | pydantic |
| Tests | pytest |
| SGP4 propagation | sgp4 (Python port of the reference implementation) |
| Time and frame conversions, passes | skyfield |
| Arrays | numpy |
| Factory logs | pandas, openpyxl |
| Local API | fastapi, uvicorn |
| Reports | jinja2, a plotting library that writes static SVG |
| UI | react, a map library, a globe library |

## 7. Risks

| Risk | Why it matters | What I propose |
|---|---|---|
| Scope | Two products, a shared core and two UIs is months of part-time work | Finish Phase 1 and Phase 2 before starting the factory side at all |
| 500 satellites over 90 days on a laptop | A fine grid at short time steps is billions of visibility checks | Coarse grid plus sampled time windows; state the accuracy cost in the README |
| TLE age | A TLE is only accurate for days; a 365-day run on real TLEs is not a prediction | Long runs use Walker-generated ideal orbits; real TLEs are for short windows; the UI says which is in use |
| Close-approach screening | Screening against the full catalog is a different class of problem, and TLE accuracy is too coarse for real risk | Screen within the constellation and against a small sample only, report "closest distance seen", never a collision probability |
| Factory twin without a factory | No real logs means replay validation only ever runs on synthetic data | Say so in the UI and in LIMITATIONS.md; treat real-log validation as unproven until a real partner exists |
| Inferring a line from logs | Real logs are messy: missing setups, rework loops, parallel machines | First version supports serial routings with optional parallel capacity; rework loops are a stated non-goal |
| Disk on this laptop | About 5 GB free today; Docker images plus node and Python environments can use several GB | Clear space before Phase 1, or build Phase 1 without Docker and add Compose later |

## 8. Assumptions I am making (each needs a yes or a correction)

| # | Assumption |
|---|---|
| A1 | Two repos as in section 2 |
| A2 | Scenario files are YAML |
| A3 | Python 3.12 (3.12.7 is installed here) |
| A4 | The public repo's license is MIT unless you pick Apache-2.0 |
| A5 | The TLE source is user-configured; I will not hard-code a provider or fetch on a schedule |
| A6 | "Debris or catalog sample" means a small user-supplied TLE file, not a live full-catalog pull |
| A7 | Coverage means line-of-sight above a minimum elevation, not sensor image quality or lighting |
| A8 | The factory twin targets discrete parts on a routed line, not continuous process plants |
| A9 | Cost per unit is computed only when the user supplies cost inputs; no default costs |
| A10 | Nothing is committed or pushed until you say so |

## 9. Open questions

1. ~~One repo or two?~~ Two repos, decided 2026-12-02.
2. MIT or Apache-2.0 for the public repo? Still open. No LICENSE file exists yet; the repo is not public.
3. ~~Orbital or factory first?~~ Orbital, the master prompt's order (default taken 2026-12-02).
4. For the Pacific Northwest worked example: what is being imaged and how often does it need a revisit? Still open. The example uses a stand-in I chose (Walker 24/4/1, 550 km, 53 degrees, 25 degree mask over Washington and Oregon) and says so in the file. Change `orbital/examples/pnw-walker.yaml` when you have the real question.
5. Do you have, or expect to get, any real production logs? If not, the factory twin's replay accuracy stays unproven.
6. ~~Docker from the start, or after Phase 1?~~ A Dockerfile for the core was added 2026-12-02. It has not been built: Docker is not installed here and the disk has about 5 GB free. Compose and the API come with the UI.

## 10. Phases (from the master prompt, unchanged)

Status on 2026-12-02: Phase 1 and Phase 2 are built (sections 11 and 12). TJ said "handle all residuals", which I read as approval of Phase 1 and the go-ahead for Phase 2 on the defaults in section 9. Phase 3 has not started and waits for approval of the Pacific Northwest example.

| Phase | Deliverable | Stop and show |
|---|---|---|
| 0 | This plan | Approval of sections 2, 4, 5, 8, 9 |
| 1 | Core with tests | A sample Monte Carlo report |
| 2 | Orbital minimum path | The Pacific Northwest worked example |
| 3 | Orbital risk module, compare view, public README | Risk report |
| 4 | Factory minimum path | Data quality report, replay error on the synthetic factory |
| 5 | Factory what-if tools and bullwhip view | Baseline vs what-if report |
| 6 | Hardening | Fresh-clone test, LIMITATIONS.md for both |

## 11. Phase 1 as built, and what it leaves for Phase 2

How it was checked (all runnable from the repo root):

- `bash scripts/gate.sh`: ruff, format check, strict mypy, 204 core tests.
- `.venv/bin/python scripts/mutate.py core`: 99 small breakages of the source (most one line, a few two or three), each caught by a failing test. A syntax or import error does not count as caught. The list includes the 18 from the first independent review and 20 from the second. Two reviews were run; the second report is `plans/reports/code-reviewer-261202-0345-core-phase1-rereview.md`, and its High and Medium findings are fixed (aliases and merge keys refused, bad tags and odd number forms refused with a line number, damaged run records explained, oversized model output refused, the save check safe for parallel use). Original wording, kept for the record: 65 breakages, with the 18 from the independent review that the first test suite missed.
- The README setup commands were followed in a clean copy with a new virtual environment: run, replay, validate, models and the gate all worked.
- Review report: `plans/reports/code-reviewer-261202-0330-core-phase1.md`. Its three High findings are fixed (an impossible date now gives a plain error, replay checks all four stored files, the wiring tests exist).

Known limits that were left as they are, on purpose:

- The code record trusts git and file hashes of simcore and the model's top-level package. A change in a third package the model imports is not noticed. Dependency versions are recorded, not hashed.
- Replay catches accidental edits. Someone who edits a file and `run.json` together is not caught.
- Results are repeatable on the same platform and Python. Cross-platform replay was reasoned about, not run.
- One vary stream is shared by all varied inputs, so adding a varied input changes the values drawn for inputs that sort after it.
- An input file path may be absolute or contain `..`; the hash is recorded, the location is not restricted.
- Numbers of a million or more, and below a thousandth, are printed in exponent form (`1.000e+06`). Rounding at the edges is plain: 999.96 prints as 1000 without a comma and 0.99996 as 1. Extreme values were not tested in the chart.
- The pinned end-to-end results hash is checked only on macOS arm64, the platform it was recorded on; other platforms skip that one test.
- A normal varied input without limits is checked 4 standard deviations out at load, so a rare draw beyond that can still stop a study mid-way (the run is named).
- Not fixed from the second review: `validate` does not run the model, so an input that is valid by the schema but fails inside the model is found in run 0, not at load.
- The gate does not pin the number of tests, so deleting a test file would still pass it. The mutation script is the guard for that.

Design points Phase 2 has to settle before orbital code is written:

1. A model returns one number per metric per run. Orbital coverage needs a time series or a table (gaps, passes). The results format needs a second, optional block for that.
2. A model does not declare which input files it needs, and a file is not linked to a data source entry. TLE files make this matter.
3. No checkpointing: a long study that stops loses everything.
4. The window is given in days. Orbital work will want an end time or seconds.
5. Metrics must be Python numbers. numpy scalars pass as real numbers but were not tested; numpy is not a dependency yet.
6. Runs are sequential in one process.

## 12. Phase 2 as built (orbital minimum path)

Package `orbital/` (import name `simorbital`), registered with the core as the model `orbital.constellation_coverage`.

| Piece | File | What it does |
|---|---|---|
| TLE ingest | `tle.py` | Two-line and three-line files; length, line number, checksum and object number checked; errors name the line |
| Walker builder | `walker.py` | T satellites in P planes with phasing F; delta or star; handed to SGP4 as drag-free mean elements |
| Propagation | `propagate.py` | SGP4 for many satellites and times; SGP4 error codes and a physical-position check |
| Frames | `frames.py` | Julian date, sidereal angle (IAU 1982), TEME to Earth-fixed, WGS-84 ground points, elevation |
| Passes | `passes.py` | Rise, peak and set for one satellite and one station, refined to a millisecond |
| Coverage | `coverage.py` | Covered or not at each step, gap lengths, grid points |
| Model | `model.py`, `schema.py` | Six metrics for a grid and stations; inputs checked at load |

How it was checked:

- `bash scripts/gate.sh`: both packages, ruff, format, strict mypy, tests (core 204, orbital 49).
- `.venv/bin/python scripts/mutate.py orbital`: 37 of 37 small breakages caught.
- Validation cases from section 5: see README, "Orbital coverage". Case 1 used the reference files shipped inside the `sgp4` package (I wrote in section 5 that I would fetch them; they were already on disk with the library, so nothing was downloaded). Case 4 (queue theory) is a core test from Phase 1.

Worked example, `orbital/examples/pnw-walker.yaml`, seed 20261202, 30 runs, one day:

| Measure | Median | 10th to 90th percentile | Worst of 30 runs |
|---|---|---|---|
| Grid coverage (share of time) | 0.2614 | 0.2596 to 0.2659 | 0.2591 |
| Worst grid point coverage | 0.201 | 0.1986 to 0.2074 | 0.1983 |
| Longest gap at any grid point (min) | 199.5 | 199.4 to 199.5 | 199.5 |
| Mean gap (min) | 12.2 | 12.14 to 12.32 | 12.34 |
| Station contact (min per day) | 800.8 | 797.5 to 804.6 | 795.5 |
| Station longest wait (min) | 9 | 9 to 9 | 9 |

The ranges are narrow because the only random thing is where the constellation starts, and over a full day the ground sees nearly the same pattern whatever the start. The longest gap of about 200 minutes is the time between two of the four planes passing over; it is set by the design, not by chance. Phase 3 (failures, launch delays) is where the ranges will widen.

Dependency change from the plan: `skyfield` was dropped because it requires `certifi` (MPL-2.0). See DEPENDENCIES.md, including the note on what numpy's Linux wheels bundle.

What Phase 2 did with the design points in section 11: point 2 (input files) is handled inside the model, which names the file it needs and refuses a missing or stale one at run time, not at load. Points 1, 3, 4 and 6 are unchanged and carried to Phase 3: the report still has no grid map or pass list, there is no checkpointing, the window is in days, and runs are sequential (the example takes about 9 seconds). Point 5: the model converts numpy values to Python numbers before returning them.
