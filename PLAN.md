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
2. ~~MIT or Apache-2.0?~~ MIT, the default named in the build prompt. `LICENSE` added 2026-12-02 after TJ said to finish the open items. Changing it before the repo goes public is one file.
3. ~~Orbital or factory first?~~ Orbital, the master prompt's order (default taken 2026-12-02).
4. For the Pacific Northwest worked example: what is being imaged and how often does it need a revisit? Not answered; closed on the default 2026-12-02. The example stays a stand-in I chose (Walker 24/4/1, 550 km, 53 degrees, 25 degree mask over Washington and Oregon) and says so in the file. Change `orbital/examples/pnw-walker.yaml` when you have the real question.
5. Do you have, or expect to get, any real production logs? If not, the factory twin's replay accuracy stays unproven.
6. ~~Docker from the start, or after Phase 1?~~ A Dockerfile for the core was added 2026-12-02. It has not been built: Docker is not installed here and the disk has about 5 GB free. Compose and the API come with the UI.

## 10. Phases (from the master prompt, unchanged)

Status on 2026-12-02: Phases 1, 2 and 3 are built (sections 11, 12 and 13). TJ said "finish residuals" over the list of open decisions, which I read as: take the defaults and go on to Phase 3. Phase 4 was then built too, on his "/goal finish all residuals including phase 4" (section 14). Phase 5 and the Phase 6 fresh-clone test were then done as well, when the stop check listed them as open (section 15). Earlier status, kept for the record: Phase 1 and Phase 2 are built (sections 11 and 12). TJ said "handle all residuals", which I read as approval of Phase 1 and the go-ahead for Phase 2 on the defaults in section 9. Phase 3 has not started and waits for approval of the Pacific Northwest example.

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

## 13. Phase 3 as built (risk module, comparison, public README)

Decisions taken on "finish residuals" (2026-12-02), each reversible: MIT license; numpy accepted (note in DEPENDENCIES.md); the two earlier review reports stay in the repo (checked: no home path, name, e-mail or key in them); the Pacific Northwest example stays a labeled illustration.

| Piece | Where | What it does |
|---|---|---|
| Failures, late plane, outage, day sampling | `orbital/src/simorbital/risk.py`, `model.py`, `schema.py` | The `risk` block and `sample_every_days` of the coverage model; a `satellites_failed` metric |
| Close approaches | `screen.py`, `approach_model.py` | Model `orbital.close_approach`: closest distance, pairs and passes under a threshold, against members and a catalog TLE file |
| Run-0 tables | core `tables.py`, orbital `details.py` | What was broken, grid points, satellites in view by hour, pass list, closest passes. Closes design point 1 of section 11 as tables; there is still no time-series output |
| Check before run 0 | core `Model.check`, `check_model` | Closes the "validate does not run the model" limit of section 11 for what a model can know in advance |
| Comparison | core `compare.py`, `simcore compare` | Stored runs side by side, text and HTML, with what differs between scenarios and cautions |
| Examples | `orbital/examples/risk/`, `pnw-walker-outage.yaml`, `pnw-close-approach.yaml`, `scripts/risk_report.sh` | The year risk set (baseline and six cases), the one-day outage pair, the close-approach example on a labeled synthetic debris sample |
| Docs | `README.md`, `CONTRIBUTING.md`, `LICENSE` | Worked example with a failure case, how to read the report, what the tool is not |

How it was checked:

- `bash scripts/gate.sh`: 8 PASS (core 232 tests, orbital 103).
- `.venv/bin/python scripts/mutate.py`: core 135 of 135 caught. Orbital 87 of 88 on the full run; the miss (pass list for a plane not yet launched) was a test that could not fail, the test was rewritten, and that mutation was rerun alone and caught. The full orbital run was not repeated after that one test change.
- Independent review, `plans/reports/code-reviewer-261202-1045-phase3-risk-compare.md`: four High findings, all fixed (a catalog object dropped because it shared a number with a member; the last step of a window never searched; a TLE-fleet failure study that crashed in run 0; an outage on a sampled day overstated about 28 times, now refused and run on one unsampled day instead). Mediums fixed: M1 to M6, M8, M9. M7 answered by wording on the metric, not by changing its direction. The review ran against a frozen copy; its fixes have not had a second review.
- The virtual environment was deleted mid-session by a disk clean-up outside this work. It was rebuilt from the two lock files and the gate passed, which is a real run of the setup instructions.

Risk set, seed 20261202, 30 runs each, a year as 13 sampled days (medians; `runs/risk/compare.html`):

| Case | Grid coverage | Longest gap (min) | Bothell contact (min/day) | Bothell longest wait (min) | Results SHA-256 starts |
|---|---|---|---|---|---|
| As designed | 0.2615 | 200 | 800.5 | 9 | 9f6084dee634 |
| 1 percent failed (1 satellite) | 0.2508 | 223 | 775.5 | 26 | 8872163a59cd |
| 5 percent failed (1 satellite) | 0.2508 | 223 | 775.5 | 26 | f88d23abbfba |
| 10 percent failed (2 satellites) | 0.2400 | 223 | 750.5 | 26 | ee04e324767c |
| Plane 2 late 30 days | 0.2565 | 307.5 | 789.0 | 175 | 4612676751fc |
| Plane 2 late 90 days | 0.2467 | 308 | 765.3 | 175 | e90d2fd64393 |
| Plane 2 late 180 days | 0.2318 | 308 | 730.5 | 175 | cedb8fc25660 |

One-day outage pair: Bothell contact 800.75 to 400.25 minutes, longest wait 9 to 722.75 minutes, grid unchanged. Close approaches against the synthetic sample, one day: closest median 3.58 km (10th to 90th 1.33 to 5.45, worst run 0.94), 21 pairs and 32 passes inside 25 km. These describe made-up debris only. The reports were made while README.md had uncommitted edits, so they are marked "with uncommitted changes".

Not done, against the build prompt:

- **Web interface** (2D map, 3D globe, timeline, side-by-side view in a browser) and the local API. The comparison is a static page. Nothing of the UI exists.
- **TLE download from a public source with a cache and fetch date.** Elements are read from a user file only.
- **500 satellites over 90 days** has not been timed. The risk set (24 satellites, 13 sampled days, 30 runs) takes about 50 seconds a case; elevation geometry is the cost and has an obvious faster form. Phase 6.
- **LIMITATIONS.md** and the fresh-clone test. Phase 6. The README carries the limits for now.
- **Docker**: the Dockerfile is still unbuilt. Docker is not installed here.

Left as they are from the review, on purpose: first and last samples count as passes, and a pair that stays close is counted once per orbit (said in the README and on the metric); `better: higher` on closest distance (the worst run is the informative one); a dotted key in a scenario can hide a difference on the comparison page; 20 of the reviewer's own mutants were not individually rerun after the tests were strengthened.

## 14. Residuals closed and Phase 4 (2026-12-02, on "finish all residuals including phase 4")

| Residual from section 13 | State |
|---|---|
| Phase 4, factory twin minimum path | Built in the private repo `~/dev/factory-twin` (no remote; its gate fails if one is added). Log ingest from CSV and Excel, data quality report, line built from logs with a source on every value, replay validation on two synthetic factories. Details and results in that repo's README and LIMITATIONS |
| TLE download with fetch date | `simorbital fetch-tle <https URL> --out file`; writes the file and a source record. Reports list every element set read from a file with its age |
| Web interface | `simorbital view`: one self-contained page with a map, a globe, a timeline and two runs side by side. **Not** the React, TypeScript and FastAPI application the build prompt names: no build step, no server, no coastlines. It was checked by rendering in headless Chrome once and by tests on its data; nobody has clicked through it |
| 500 satellites over 90 days | Timed: 39 seconds for 5 runs with 9 sampled days and a 120-second step, after the elevation test was rewritten (stored results unchanged, about twice as fast). The reviewer reran it at 39.1 seconds |
| LIMITATIONS.md | Written for the orbital side and the core; the factory repo has its own |
| Second review of the Phase 3 fixes | Done: `plans/reports/code-reviewer-261202-1215-residuals-rereview.md`. All twelve earlier findings fixed (M2 partly: the 200,000 close-pass limit is still found during a run, not at validate). Four new Medium findings, all fixed: times labelled UTC that were in the window's own zone, download failures and redirects, a stale README, and an untested pre-run check |
| Docker | **Not done.** Docker is not installed and installing it is a download and a system change that needs TJ. The Dockerfile is unverified and does not yet copy LIMITATIONS.md or install the factory twin (which must never go in a public image) |

How it was checked at the end: `bash scripts/gate.sh` 8 PASS (core 232 tests, orbital 116); `scripts/mutate.py` core 135 of 135, orbital 112 of 112; factory-twin gate 5 PASS (71 tests), 49 of 49 breakages caught.

Factory review (`~/dev/factory-twin/plans/reports/code-reviewer-261202-1215-factory-phase4.md`): five High findings, all fixed with tests (a routing cut short by unquoted commas gave a wrong replay with 0 percent error; odd numerals crashed with exit 3; shift hours followed a timestamp's zone offset; jobs already on the line were ignored; utilization could be 3,600). The review also showed the synthetic validation is narrower than the first README said, and that README now says so: generator and twin share every structural assumption, the recovered cycle times are trivially exact, and the week's 7.9 percent lead time error is a bias. **No real factory log has been replayed.**

Still open, and whose move it is:

- TJ: install Docker if a container matters; give the real Pacific Northwest question; say whether MIT stands; approve Phase 5 (what-if tools, bullwhip view) and Phase 6 (fresh-clone test).
- Not built: the React application and local API, coastlines on the map, the factory screens (editable table, flow diagram, Gantt, delete-all-data), what-if tools.
- Not re-reviewed: the fixes made after the second review, in either repo. The reviewers' own extra breakages (52 in the factory twin, 11 in the viewer and download code) were not all rerun; the ones tied to a finding have tests.

## 15. Phase 5, the fresh-clone test and a third review (2026-12-02, later)

Done after section 14, because the goal's stop check listed them as still open:

| Item | State |
|---|---|
| Fresh-clone test (Phase 6) | Both repos cloned into an empty folder and set up from their READMEs alone. simcore: gate 8 PASS, the example gave the same results hash (a1793d0d...), replay identical, the viewer page written. factory-twin (cloned beside it): lint, types and tests pass; the no-remote step fails in a clone, as it should, because a clone has a remote |
| Phase 5, what-if tools | Model `factory.line_what_if` in the private repo: add or remove a machine, change shift hours, rush order, take a station down, lot size, due-date sequencing, and cost per unit when cost inputs are given. Baseline against what-if through `simcore compare`. Each tool has a test against a number worked out by hand |
| Phase 5, bullwhip view | `factorytwin bullwhip` and a table in every what-if report: variance of units started at each station over variance of units released to it, whole time buckets only |
| Third review | `plans/reports/code-reviewer-261202-1330-fix-verification.md` here and `code-reviewer-261202-1330-phase5-and-fixes.md` in the factory repo. It confirmed every number in the what-if table and found five more High problems in the factory twin and one Medium here (a server-chosen header that crashed the download). All fixed with tests |

What the third review corrected in the claims: the factory README had said the synthetic line smooths order variability (ratio 0.80). That was an artifact of counting a 1.5-hour last bucket as a whole one. With whole buckets the welder amplifies (1.12 to 1.22 across three bucket lengths). The paint what-if had shown a higher cost per unit only because the window cut jobs off; cost now covers finished jobs only and that row equals the baseline.

Final checks: simcore gate 8 PASS (core 232 tests, orbital 119), mutation core 135 of 135 (run before the last orbital-only changes), orbital 114 of 114 (the full run caught 114 of 115; the one miss was a redundant line, which was removed with its entry). factory-twin gate 5 PASS (97 tests), 78 of 78 breakages caught.

Still not done, and why:

- **Docker.** Not installed; installing is a download and a system change that needs TJ.
- **The React, TypeScript and FastAPI application, and coastlines on the map.** Each needs packages or map data downloaded, which needs TJ's yes. The static viewer stands in.
- **The factory screens** (editable table, flow diagram, Gantt, compare screen, delete-all-data). Commands and static reports cover the function; no screen exists.
- **A real factory log.** None has been replayed; every factory result is on synthetic data.
- **Review of the third-round fixes.** Three review rounds each found real problems, and the last round's fixes are unreviewed. Open partly-fixed items are listed in the factory LIMITATIONS and in the two third-review reports.



## 16. Docker verified, a fourth review, and TJ's three answers (2026-12-02, afternoon)

Asked directly, TJ chose: install Colima and the docker CLI; build the React and FastAPI application; look for a public production-log dataset (shown to him before any download).

- **Docker: done.** `docker build` succeeded (image about 526 MB), both examples ran, and `scripts/gate.sh` passed all eight steps inside the container. The first attempt failed two core tests that assumed a non-root user and an installed git; the tests now skip those conditions honestly. Results hashes differ between macOS and Linux (a1793d0d... against a7387ba5... for the Pacific Northwest example), which the README had warned of and now records as observed.
- **Factory screens and delete-data: done** in the private repo (`factorytwin view`, `factorytwin delete-data`), and a fourth review of them and of the third round's fixes: `~/dev/factory-twin/plans/reports/code-reviewer-261202-1445-screens-and-round3-fixes.md`. It found that the page drew the wrong run when a scenario varies an input and that delete-data could empty a `data` folder anywhere; both fixed with tests (factory gate 5 PASS, 109 tests, 97 of 97 breakages caught).
- **React and FastAPI application (orbital): done.** `api/` (FastAPI, 127.0.0.1 only: list runs, view, report, compare) and `apps/orbital-ui/` (React, TypeScript, Vite, d3-geo, Natural Earth coastlines). API: 12 tests over real HTTP, 5 of 5 breakages caught, in the main gate (now 12 steps). Interface: `scripts/gate-ui.sh` (types, bundle, license scan) passes. The scan caught an MPL-2.0 package under Vite 8, so Vite is pinned to 7.3.8. Looked at once in headless Chrome; no browser test.
- **Public dataset: tried.** Levy (2014) workshop log from 4TU.ResearchData, licence non-commercial with attribution, kept under the factory repo's ignored `data/` folder. The twin refused 183 of its 225 cases (they loop back to a machine) and was 80.8 percent low on lead time for the 42 it could replay. Recorded in the factory README and LIMITATIONS.
- **React and FastAPI application (factory): done** in the private repo: `factorytwin serve` (FastAPI on 127.0.0.1: runs, one run as flow, Gantt bars and line table, report, compare, delete-data that needs the confirming words) and `apps/factory-ui/` (React, TypeScript). Its gate passes with 112 tests and 104 of 104 breakages caught; the interface gate (types, bundle, 21 packages all permissive) passes. Looked at once in headless Chrome; no browser test.

State at the end of 2026-12-02: simcore `bash scripts/gate.sh` 12 PASS (core 232 tests, orbital 119, api 12) and `bash scripts/gate-ui.sh` 3 PASS; factory-twin gate 5 PASS and interface gate 3 PASS. Neither repo has a remote.

What was still not done at that point (kept for the record; section 17 closes all four):

- No automated browser test of either web interface, and nobody has clicked through them.
- The fixes for the fourth review, the two APIs and both React pages have not been independently reviewed. Every one of the four reviews so far found real problems.
- The one real log tried went badly (see the factory README): the twin cannot model routings that loop back, which most of that plant's work does.
- The Pacific Northwest example is still a stand-in. Phase 6 "performance check" exists only as the one timed 500-satellite scenario.

## 17. The remaining residuals, closed (2026-12-02, evening)

TJ's instruction was to finish every residual, the factory twin included. Two decisions were his: the Pacific Northwest example stays a labeled illustration for good (it is no longer listed as open), and routings that return to a station were added to the factory twin.

What was done after section 16:

- **Browser checks for both web interfaces.** `scripts/browser-check.sh` drives the bundled page in headless Chrome over the DevTools protocol, with nothing installed for it (Node's own fetch and WebSocket). It is the fourth step of `scripts/gate-ui.sh`: 18 checks here. Each gate was shown to fail: pause broken on purpose, and the same-run fix removed. Without Chrome the gate prints SKIP and says the page is unverified. No person has used either page by hand, and only Chrome was tried.
- **Speed table.** `scripts/perf.py` times the coverage model at 66 to 1,000 satellites; the table and its caveats are in LIMITATIONS.md. 1,000 satellites at that step is refused by the memory limit, as designed.
- **A fifth independent review** (`plans/reports/code-reviewer-261202-1700-fifth-review.md`) of the API, the React page, the browser check and the last round of fixes. Nothing above Medium here. Fixed with tests: the API answered under any host name (a web page that points its own name at 127.0.0.1 could read stored runs); the same run could be drawn in both panels; stored reports were sent with no content policy; refusals carried the runs folder path; two crafted run folders gave a bare 500; a copied run folder was shown under the id in its own record; two `fetch-tle` messages printed the query string; the browser check never confirmed it was talking to its own server, and three of its checks were weaker than their labels. Left as a documented limit: the picture of a run is recomputed on every request.
- **The private factory project** had three High findings in the same review (its API reachable under any host name, its browser check able to delete a project served on the same port, and a wrong count for return visits in one table). All are fixed with tests in that repository; its gates and its full mutation check pass.

State at the end: `bash scripts/gate.sh` 12 PASS (core 232 tests, orbital 119, api 14); `bash scripts/gate-ui.sh` 4 PASS with 18 browser checks; `scripts/mutate.py` api 11 of 11 and orbital 116 of 116 caught after these changes. Core was not touched and its 135 were not rerun.

What is still open, and whose it is:

- The fixes for the fifth review have not been reviewed. Every one of the five reviews found real problems, so a sixth would probably find more.
- No real plant log has been tried in the factory twin beyond the one public log, on which the twin's lead time was about 75 percent low.
- Publishing: the repository has no remote and nothing has been pushed. That, the name on the copyright line and any announcement are TJ's to decide.

