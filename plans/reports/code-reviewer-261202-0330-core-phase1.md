Gate as observed: `bash scripts/gate.sh` printed 4 PASS (ruff check, ruff format --check, mypy, pytest -q) and exited 0, on two runs (before any probe, and again after the mutation work was restored). The script prints no test count; `pytest -q` run directly gave `104 passed`, and mypy reported no issues in 18 source files.

# Code review: simcore core, Phase 1

Date: 2026-12-02. Reviewer: code-reviewer agent. Scope: `core/src/simcore/` (18 files, 1,756 lines), `core/tests/` (8 files, 1,143 lines), `core/pyproject.toml`, `scripts/gate.sh`, `DEPENDENCIES.md`, `README.md`, `core/examples/help-desk.yaml`. Nothing under `core/src` or `core/tests` was left changed (proof in section 6).

## 1. Verdict on "Phase 1 is verified"

Not yet. The code does what it says on the main path: I found no wrong number in a normal run, and the reproducibility design holds up. Three things stand between the code and the word "verified":

1. A scenario file with an impossible date (for example 30 February) ends in "internal error", exit code 3. That is acceptance criterion 3 failing on an ordinary typo.
2. The test suite does not check the wiring between the parts. I made 18 source mutations aimed at the weakest tests. All 18 survived the whole gate (ruff, format, mypy, pytest). They include "varied inputs never reach the model", "every run simulates twice the window", "the report prints the mean in the Median column" and "every seed changes, so no stored run replays".
3. `simcore replay` and `run.json` cover less than the README, the report footer and the `store.py` docstring say. An edited `report.html` or `replications.csv` still replays as "identical".

## 2. The author's four claims

| # | Claim | Result |
|---|---|---|
| 1 | Gate gives 4 PASS, 104 passed, exit 0 | Confirmed (see line 1). |
| 2 | 36 deliberate mutations were each caught | Cannot be checked: no list or log of those mutations exists in the repository. My own 18 targeted mutations were all missed (section 5), so the claim says little about how much of the code the tests protect. |
| 3 | Streams are stable across Python versions; values matched on 3.9.6 and 3.12.7 | Confirmed on this machine. I loaded `rng.py` alone under `/usr/bin/python3` (3.9.6) and the project's 3.12.7: all pinned values, plus `choice`, `uniform(-5, 5)` and a SHA-256 over 200,000 mixed draws, were identical. `Stream` calls only `random.Random.random()`. Both interpreters share one maths library here, so this says nothing about other machines; the README already limits the claim to one platform. |
| 4 | Queue matches M/M/1 within tolerances set in advance; hand-worked schedules match | Hand-worked answers: I re-derived all five and agree (section 4, attack line 11). M/M/1: correct theory, the wait tolerance is fair, the utilization tolerance is about five times looser than it needs to be. "Set in advance" cannot be checked. |

## 3. Findings, most severe first

### High

**H1. An impossible date or time in a scenario file gives "internal error", exit 3, not a validation error.**
`core/src/simcore/scenario.py:183-186` catches only `yaml.YAMLError`. PyYAML builds dates, integers and floats itself and raises plain `ValueError` when it cannot.
Input: the valid test scenario with `window: {start: 2027-02-30T08:00:00Z, days: 1}` (unquoted, the form the example file uses).
Observed: `internal error: ValueError: day is out of range for month` / `Run again with --debug for the full trace.`, exit code 3. Through the Python API, `load_scenario` raises a raw `ValueError`, not `ScenarioError`.
Same result for month 13, hour 24, a date-only `2027-06-31`, offset `+25:00`, an impossible date anywhere in the file (for example one item of `assumptions`), `seed: !!int abc`, `seed: 0x_`, and a 5,000-digit seed. Nesting 3,000 lists deep gives `internal error: RecursionError`. The same date in quotes is handled properly (exit 2, "is not a date and time"), which shows the intent.
Fix: in `_UniqueKeyLoader`, wrap `construct_object` and turn `ValueError` into a `ConstructorError` carrying the node's line and column; catch `RecursionError` in `parse_scenario` and report "nested too deeply". Add the Feb 30 case to the `BROKEN` table.

**H2. The tests do not protect the paths the acceptance claims rest on: 18 of 18 targeted mutants pass the full gate.**
Table in section 5. The suite compares the code with itself (run twice, replay, round trip) and checks that labels are present on the report. No test asserts:
- that a varied input changes what the model computes (M1: drawn service times 129.5, 194.8, 107.7 s were recorded while the model reported utilization 0.7448 for every run);
- that the scenario window reaches the model (M3: 287 jobs instead of 143, gate green);
- that an input file reaches a model (M2; no Phase 1 model reads a file);
- any number on `report.html` or in the terminal summary (M4, M5, M8, M12, M17);
- that the seed labels stay fixed (M15, M16: the help-desk results hash changed from `8046eb67...` to `f7ad11ea...` and `51e5c1e7...`, gate green). `test_known_values_never_change` promises "If this fails, old runs can no longer be repeated", but it builds its seed by hand and never goes through `Simulation.stream`, `replication_seed` or the vary stream;
- that the code hash depends on the code (M9: the test checks only that it is 64 characters long).
Fix (about ten small tests): a scenario with fixed arrivals and a varied fixed service time, asserting utilization equals drawn service time / 600; a 2-day fixed scenario asserting the hand-computed job count; a test model that reads its file; parse the report rows and compare each cell with `format_number` of the values in `results.json` (my probe does this and the clean code agrees on all four rows of the help-desk example); one pinned end-to-end results hash for a scenario that uses only uniform, integer and fixed draws (so the maths library cannot move it); `package_hash` on a temp package before and after an edit; negative numbers and boundaries for `format_number`.

**H3. Replay and `run.json` do not cover the report or the CSV, but the documentation says they do.**
`core/src/simcore/store.py:107-124` stores hashes for the scenario, the combined inputs and `results.json` only. `replay` (`store.py:160-186`) never reads `report.html` or `replications.csv`.
Sequence: save a run; in `report.html` change the first median cell from `5.423` to `0.0001`; change a seed in `replications.csv`; run `simcore replay <folder>`. Observed: `identical: the rerun gave the same results`, exit 0.
The claims this contradicts: `store.py:7` and the README table say `run.json` holds "the hashes of the files above"; the report footer (`report.py:175-176`) says "To check this report, run simcore replay on its run folder"; the README says "Every figure can be traced".
Fix: record SHA-256 of `report.html` and `replications.csv` in `run.json`; in `replay`, rebuild both from the stored results and stored meta and compare, and say which file differs. Until then, correct the three sentences.

### Medium

**M1. A save problem is found only after the whole study has run, and the results are lost with exit 3.**
`cli.py:47-48` runs everything, then calls `save_run`; `store.py:99-105` and `store.py:74-88` can fail in several ordinary ways:
- `simcore run s.yaml --out <an existing file>`: `internal error: NotADirectoryError: [Errno 20]`, exit 3.
- `--out` under a read-only folder: `internal error: PermissionError: [Errno 13]`, exit 3.
- Eight `save_run` calls at the same moment for the same result: 1 folder written, 7 failed with `FileExistsError` (first round of the probe). The `exists()` then `mkdir()` pair at `store.py:102-105` is a race.
- A model defined in a notebook, a REPL or `python -c`: `AttributeError: module '__main__' has no attribute '__file__'` at `store.py:78`, after "study finished". An empty run folder is left behind.
- A model in a namespace package (top folder without `__init__.py`): `StoreError: cannot find the source of package 'acme'`, also after the study.
With a 90-day, 500-satellite study this costs hours. Fix: build the code record and create the output folder before the first run; loop on `mkdir(exist_ok=False)` catching `FileExistsError`; convert `OSError` to `StoreError`; write `results.json` first.

**M2. The recorded input-file hash can describe bytes the model never read.**
`scenario.py:164-178` hashes each file at load time; `montecarlo.py:97` hands the model a path, and the model opens it later.
Sequence: `load_scenario` while `data.txt` holds `5`; the file becomes `5000`; `run_monte_carlo`; `save_run`. Observed: `run.json` and `results.json` carry the hash of `5\n` (`f0b5c2c2...`), the metrics are 5000.36 to 5000.80. A later replay does say "DIFFERENT", but the stored run itself claims inputs it did not use. A factory log that is still being written is exactly this case.
Fix: read each input file once and hand the model the bytes or a snapshot copied into the run folder; at minimum hash again after the last run and refuse to save if anything changed. The run store also keeps no copy of the input files, so a replay needs the original folder (`scenario_dir`) untouched.

**M3. `simcore validate` passes scenarios that cannot run, or that fail part-way through.**
`scenario.py:139-151` checks only that a varied path exists and is a number.
- `vary: {service.mean_seconds: {dist: uniform, low: -100, high: 600}}`, 40 runs: validate says valid; the run stops at run 2 with "must be greater than 0 (got -46.24...)". Which run fails depends on the seed.
- `vary: {arrival.mean_seconds: {dist: choice, values: [fast]}}` and `vary: {arrival: {dist: choice, values: [5]}}`: valid, then fail at run 0.
- `low: -.inf, high: .inf` is accepted by the schema (`schema.py:54-63`); so is `normal` with `mean: .nan` or `sd: .inf`.
- Inventory model with `demand: {dist: uniform_int, low: 0, high: 5000000000}`: valid, then `internal error: ValueError: the range is too wide for an even draw`, exit 3 (`reference/inventory.py:28-42` allows what `rng.py:74` refuses).
- A model that needs an input file the scenario does not name: valid, then `internal error: KeyError: 'data'`, exit 3. A model has no way to declare the files it needs.
Fix: at load time validate the model inputs once per choice value and once per bound (uniform low and high, normal min and max); forbid non-finite numbers in the vary specs; bound the inventory demand span; let `Model` declare required input-file names and check them in `parse_scenario`.

**M4. The report states "This run used no outside data. Every value comes from the scenario file." while listing input files.**
`report.py:134-144`. Input: `data_sources: []` with `input_files: {data: data.txt}`. The sentence is printed directly above the Input files table. Input files are also never tied to a data source, so the REAL or SYNTHETIC label is free text unconnected to the bytes read. Fix: require a data source for every input file (name it in the `input_files` entry), and drop the sentence when any file is present.

**M5. The "code version" is narrower than it reads.**
`store.py:38-88`.
- It hashes `.py` files under the top-level package of the model's module only. Other packages the model imports, non-Python files (constants, tables, compiled extensions) and the versions of dependencies are not recorded. `run.json` has no dependency versions at all, so a numpy upgrade in Phase 2 will change results with no note on replay.
- A model in a single-file module makes `package_hash` hash every `.py` file in that module's folder: adding an unrelated file next to my stand-in module changed its "model code" hash, so replay would report "the model code has changed" falsely. For a module sitting directly in site-packages this walks the whole environment.
- `_git_state` asks whatever repository encloses the installed package. With a copy under `<repo>/venv/lib/site-packages/simcore` inside an unrelated repository whose only tracked file was `analysis-notes.txt`, it returned that repository's commit. The planned private factory repository with its own `.venv` is this layout for the reference models.
- Only the model package's repository is asked; the core's own commit is not recorded when the model lives elsewhere.
- The hash is taken at save time from disk, not when the code was imported.
Fix: record the installed distribution name and version of the model's package and of every installed distribution (`importlib.metadata`); hash the distribution's file list (RECORD) or the model's own module tree; only report a git commit when `git ls-files` shows the package's files are tracked there.

**M6. A window written in fractional days lets a step or event at exactly the end time inside the run.**
`schema.py:49-51` computes `days * 86400.0`; `engine.py:76` and `engine.py:97` then compare against it. `days: 1.1` gives 95040.00000000001 s, so `steps(60)` yields 1,585 steps where the half-open rule gives 1,584. Of the 900 windows from 0.1 to 90.0 days, 117 are affected (2.2, 2.7, 4.4, 4.9, 5.4, ...). Whole days are exact. Fix: hold the window as whole seconds (or round the product to the microsecond), and say so in the schema.

**M7. `steps()` and scheduled events cannot be combined, and nothing says so.**
`engine.py:92-101` sets the clock directly and ignores the queue. An event queued for t = 5 did not fire during `steps(4.0)` over 10 s; calling `run()` afterwards fired it with the clock moved back from 10 to 5. `steps()` after `run()` resets the clock to 0; a loop that breaks out of `steps()` leaves the clock mid-window; `run()` called from inside a handler drains the queue and later scheduling is silently dropped. An orbital model that steps and also wants failure events will hit this at once. Fix: make `steps()` fire due events before each step, or raise `SimulationError` when the two styles are mixed, when a second pass starts, or when `run()` is re-entered.

**M8. One faulty plugin breaks every command.**
`model.py:74-83`: `register(loaded)` sits outside the `try`. A plugin class with no `metrics` gave `internal error: AttributeError`, exit 3, when validating an unrelated, valid queue scenario; a plugin that reuses a taken name gave "model: a different model is already registered", exit 2, for that same unrelated scenario. Because `_plugins_loaded` is set first, a second call in the same process succeeds with the remaining plugins never loaded and no problem recorded. The comment on line 77 promises the opposite. Fix: put `register` inside the `try`, catch `Exception`, keep going. Every command also imports every installed plugin, whichever model the scenario names.

**M9. The same inputs object is handed to every run.**
`scenario.py:59-60` returns `self.inputs` when nothing is varied. With a stand-in model that pops from a list held in a frozen inputs model, run 2 alone returned 10.0 and run 2 inside the study returned 30.0. That breaks "run i is the same whatever the number of runs" for any model that touches a nested list or dict. Fix: validate afresh (or `model_copy(deep=True)`) for every run.

**M10. A model failure is reported with no run number and no seed.**
A stand-in model that divides by zero in its third run produced only `internal error: ZeroDivisionError: float division by zero`. A metric returned as `Decimal('0.5')` is refused as "every metric must be a finite number"; `numpy.float32` and `numpy.int64` are not subclasses of `float` or `int` either, so they will take the same branch at `montecarlo.py:79` (reasoned, numpy is not installed here). Returning `None` gives `TypeError`; an integer of 10**400 gives `OverflowError`. Fix: wrap the model call in `run_replication`, raise `ModelError` naming run index and seed (keep the cause for `--debug`); accept any `numbers.Real` and convert with `float()`.

**M11. The loader reads YAML 1.1 numbers, which contradicts "no silent type coercion".**
`seed: 010` validates and is read as 8; `seed: 1:30` as 90; `12:30:00` anywhere as 45000. `schema_version: true` and `schema_version: 1.0` both validate (`schema.py:116`: strict mode does not stop a `Literal[1]` from accepting them). In the other direction `mean_seconds: 1e3` and `1.0e3` are refused with "must be a valid number (got '1e3')", because PyYAML only reads an exponent with a dot and a sign. Fix: give the loader explicit resolvers (YAML 1.2 core forms for int and float, no octal, no base 60), and check `type(value) is int` for `schema_version`.

**M12. A damaged `run.json` gives exit 3 on replay.**
`store.py:150-157` checks two keys. Without `scenario_dir`: `internal error: KeyError: 'scenario_dir'`. Without `code`: `KeyError: 'code'`. `code` or `input_files` of the wrong shape: `TypeError`. Fix: validate `run.json` with a small Pydantic model and raise `StoreError`.

### Low

- **L1. `Stream.uniform` can return its upper bound.** `rng.py:51-54`. With the largest value `random()` can give (1 - 2**-53), `uniform(2.0, 3.0)` returns exactly 3.0 and `uniform(100.0, 200.0)` returns 200.0. Two tests assert `< high`. Also: `exponential` returns -0.0 at u = 0; `normal(0, nan)` is accepted; `uniform(-1e308, 1e308)` returns inf.
- **L2. `derive_seed` treats the number 1 and the text "1" as the same name**, so "can never collide" (`rng.py:27`) is too strong; `Stream(-7)` equals `Stream(7)`; a negative `Simulation` seed raises `ValueError` only at the first `stream()` call.
- **L3. All varied inputs share one stream** (`montecarlo.py:48`). Varying `a` as well as `b` changed every draw for `b` (0.2947, 0.9477, ... became 0.4867, 0.8281, ...). Use one stream per path so adding a varied input does not move the others.
- **L4. CSV cells can start a spreadsheet formula.** A free-text model input varied with `choice` wrote `=HYPERLINK("http://x","y")`, `+1+1` and `@SUM(A1)` into `replications.csv` unchanged (`report.py:47-54`). Not reachable with the two reference models (their text fields are fixed lists).
- **L5. Number formatting hides differences.** `format_number(0.99996)` is "1", so a 99.996 percent fill rate or coverage reads as perfect; 0.50001 and 0.50002 both print "0.5", giving a chart axis of "0.5 ... 0.5" and a range "0.5 to 0.5"; `days: 1.0000001` prints "1 days"; a real source dated after the run prints "(-180.6 days before this run)".
- **L6. Extreme values.** Two metric values of 1e308 give `OverflowError` in `fsum` (`stats.py:53`); -1e308 and 1e308 give a median of inf; the histogram raises `ValueError` for that range and writes `x="nan"` for a range of 5e-324 (`charts.py:36-44`).
- **L7. Small engine points.** After the event cap trips, `events_processed` is one more than the handlers that ran (4 against 3); `events.py:59` counts live events in O(n); cancelled events below the top of the heap are kept until they surface.
- **L8. Error wording.** "Unable to extract tag using discriminator 'dist'", "List should have at least 1 item after validation, not 0", "String should have at most 120 characters (got '<the whole value>')"; `days: .nan` says "must be less than or equal to 3650 (got nan)"; keys `1` and `true` together say "the key 'True' is written twice".
- **L9. Input files may be absolute or use `..`** (`input_files: {pw: /etc/hosts}` validates), so a scenario is not portable and any readable file's size and hash go on the report. A device such as `/dev/zero` would hash forever (read from the code, not run).
- **L10. Reference inventory.** `demand: {dist: fixed, units: 5, low: 900, high: 1}` validates and the stray fields are ignored; a half-day window is simulated as one full day.
- **L11. Replay notes a different Python version but not a different platform**, although the README says the platform matters.
- **L12. Documentation.** `rng.py:7` cites `tests/test_rng.py`; the file is `tests/test_rng_events_engine.py`.
- **L13. Ctrl-C during a run prints a Python traceback** (`cli.py:88` catches `Exception` only; read from the code, not run).
- **L14. `scripts/gate.sh` does not print or pin the number of tests**, so a collection problem that drops tests still shows PASS.

## 4. Attack lines: checked and found sound

1. **Reproducibility of `results.json`.** The same scenario bytes run from two folders, under two file names, with different `TZ`, locale, `PYTHONHASHSEED` and working directory gave byte-identical `results.json`, `replications.csv` and `scenario.yaml`. `results.json` holds no path, time, user or host name. Set iteration is used only for error messages and is sorted; the vary draws are made in sorted path order; means use `fsum`.
2. **Seed derivation.** 100,000 (root, index) pairs gave 100,000 distinct seeds. The vary stream, the model streams and the replication seeds use different labels; a model stream named "vary" does not collide with the vary stream. First draws of the vary, arrivals and services streams across 20,000 runs are uncorrelated (0.007, -0.005); run-to-run correlation across 60,000 runs for four roots is within noise. Run i does not depend on the number of runs.
3. **`Stream`.** Only `random()` is used. `integer` cannot leave its range (largest draw gives the top value, for a span of 2**32 as well). Chi-square tests on 240,000 draws: `shuffled` on 4 items 17.1 (23 degrees of freedom), `sample(5, 2)` 14.6 (19), `choice` of 7 11.6 (6), `integer(-3, 3)` 0.9 (6). Normal: 68.35 and 95.47 percent within one and two sd, kurtosis 3.003. Exponential: mean 0.997, variance 0.994.
4. **Engine, for a model that uses one style.** The half-open window holds for exact times; events at the same time fire by priority then by order added, including ones scheduled from inside a handler; `after(0)` loops stop at the cap; scheduling in the past, at nan or inf is refused with `SimulationError`; a second `run()` fires nothing; a cancelled event does not fire or count.
5. **Scenario loading.** `!!python` tags, tabs, two documents, an empty file, a comment-only file, non-string keys, a lone surrogate, `days` of `.inf`, `.nan`, `1e400`, booleans and floats for integers, a directory as scenario or input file, duplicate keys (nested too), a recursive alias: all refused with exit 2 and a readable line. A byte-order mark, CRLF line ends, anchors with merge keys, unicode names and `seed: 0` load correctly. A vary path through a non-dictionary is refused at load.
6. **Statistics.** `percentile` matches `statistics.quantiles(method="inclusive")`; "worst" follows the metric direction; NaN, inf and booleans from a model are refused.
7. **`inputs_sha256`.** Not ambiguous: file names are part of the scenario text, whose hash comes first, and the per-file hashes are fixed-length and in sorted order. `report.html` holds no local path (checked with input files and hostile names); `run.json` holds `scenario_dir` and absolute input paths by design.
8. **HTML injection.** With `<img src=x onerror=alert(1)>"'&` placed in the scenario name, an assumption, every data-source field, an input-file name, a third-party model's name, metric unit and description, the page contained no raw `<img` and 13 escaped copies. The page still loads nothing from outside.
9. **Report numbers on the clean code.** For the help-desk example, every Median, range and Worst cell equals an independent calculation from `results.json` (4 of 4 rows), and the run replays as identical.
10. **Model registry.** A scenario file can only pick a name from classes that installed entry points or imports have registered; it cannot make the core import a module.
11. **Reference models.** I re-derived the five hand-worked cases and agree with every number: queue 2 s / 3 s / 12 s (mean wait 1.5, 3 done, longest line 2, busy 10 of 12); 4 s / 3 s / 20 s (0, 4, 0, 0.6); 3 s / 3 s / 15 s (0, 3, 0, 0.8, and this is the case that pins the tie rule; the first case gives a longest line of 2 under either order); inventory lead 2 (270 over 10 days, 27.0, never short) and lead 4 (160, 16.0, 90 of 100 supplied, one short day). M/M/1 with lambda 0.5 and mu 1: wait in line 1.0 s and utilization 0.5 are the right theory values. The test's own sample gives 0.9971 (0.29 percent low) with a standard error of 0.69 percent, so the 3 percent tolerance is 4.3 standard errors: fair. Utilization is 0.4991 with a standard error of 0.18 percent of 0.5, so 2 percent is 10.9 standard errors: loose. With the test's seeds, a service time 1 percent slow passes both checks, 2 percent slow fails the wait check only, and fixed service times (a different queue) pass the utilization check and fail the wait check by half. A tolerance of 0.6 percent on utilization would be honest.
12. **README figure.** The reference queue ran 665,678 events per second here (README: about 650,000).

## 5. Test quality and my mutation table

Tests that cannot fail, or assert less than their name says:

- `test_results_are_plain_json_with_seeds_as_text`: the "no paths" check looks for the home folder, but pytest's temp folder on macOS is under `/private/var/folders`, so a leaked scenario path would not trip it.
- `test_varied_inputs_stay_in_range_and_are_recorded`, `test_a_clipped_normal_respects_its_limits`, `test_a_whole_number_input_is_varied_with_choice`, `test_the_order_varied_inputs_are_written_in_does_not_matter`: all look at the drawn values, none at what the model did with them (M1).
- `test_the_report_shows_ranges_assumptions_sources_and_trace`, `test_validate_and_run_and_replay`: labels and hashes only, no figure; the charts are checked by counting `<svg` (M4, M5, M8, M12).
- `test_text_from_the_scenario_is_escaped`: name and assumptions only (M6).
- `test_numbers_are_written_plainly`: no negative number, no boundary (M7).
- `test_a_run_folder_holds_everything_needed_to_trace_it`: code hashes are checked for length 64 only; `inputs_sha256` and the git fields are not checked (M9, M10).
- `test_steps_do_not_drift`: never reads the clock during stepping (M11).
- `test_real_data_shows_its_age_and_empty_lists_say_so`: looks for the words "days before this run", not the number (M17).
- `test_known_values_never_change`: does not pin the labels used by the engine and the Monte Carlo runner (M15, M16).
- `test_a_model_that_returns_nonsense_stops_the_study`: NaN and wrong names; not a boolean (M14).
- Replay tests: nothing covers the "code has changed" or "Python is ... now" notes (M18), and nothing covers a real source without a zone (M13).
- `test_shuffle_and_sample_keep_every_item_once`: a shuffle that returns its input unchanged passes it.
- `test_inventory_with_random_demand_stays_in_bounds_and_follows_its_seed`: the bounds cannot be broken by construction.
- `test_distributions_have_the_right_shape` asserts `uniform(2, 3) < 3.0`, which the code does not guarantee (L1).

Mutation method: one change at a time; bytecode folders under `core/src` and `core/tests` deleted before every run; `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest -q -p no:cacheprovider`; original bytes and mtime restored in a `finally`; SHA-256 of the tree compared with a pre-review list after every batch. For each survivor I also ran `ruff check`, `ruff format --check` and `mypy` on the mutant: all three passed every time.

| ID | File | Exact change | Result |
|---|---|---|---|
| C1 (control) | `stats.py:45` | `ordered[0] if better == "higher" else ordered[-1]` to `ordered[-1] if better == "higher" else ordered[0]` | CAUGHT (2 tests) |
| C2 (control) | `rng.py:54` | `return low + (high - low) * self._unit()` to `return high - (high - low) * self._unit()` | CAUGHT (1 test) |
| M1 | `scenario.py:65` | `return self.model.inputs_model.model_validate(data)` to the same call without `return`, followed by `return self.inputs` (model gets un-varied inputs) | MISSED |
| M2 | `montecarlo.py:97` | `run(sim, inputs, loaded.file_paths())` to `run(sim, inputs, {})` | MISSED |
| M3 | `montecarlo.py:94` | `duration_seconds=loaded.scenario.window.duration_seconds,` to `... .duration_seconds * 2,` | MISSED |
| M4 | `report.py:72` | `format_number(summary['worst'])` to `format_number(summary['max'])` | MISSED |
| M5 | `report.py:77` | `summary["median"]` to `summary["mean"]` in the Median cell | MISSED |
| M6 | `report.py:98` | `{esc(source.origin)}` to `{source.origin}` | MISSED |
| M7 | `charts.py:18` | `size = abs(value)` to `size = value` | MISSED |
| M8 | `charts.py:57` | `median_x = x(summary["median"])` to `x(summary["p10"])` | MISSED |
| M9 | `store.py:47` | `digest.update(path.read_bytes() + b"\0")` to `digest.update(b"\0")` | MISSED |
| M10 | `store.py:113` | `"inputs_sha256": loaded.inputs_sha256,` to `"inputs_sha256": loaded.sha256,` | MISSED |
| M11 | `engine.py:98` | removed `self._now = time` inside `steps()` | MISSED |
| M12 | `cli.py:28` | `format_number(s.worst)` to `format_number(s.maximum)` | MISSED |
| M13 | `schema.py:109` | `_require_zone(self.fetched_at)` to `pass` | MISSED |
| M14 | `montecarlo.py:79` | removed `isinstance(value, bool) or` from the metric check | MISSED |
| M15 | `engine.py:54` | `derive_seed(self.seed, "stream", name)` to `derive_seed(self.seed, "streams", name)` | MISSED |
| M16 | `montecarlo.py:43` | `derive_seed(root_seed, "replication", index)` to `derive_seed(root_seed, "rep", index)` | MISSED |
| M17 | `report.py:90` | `.total_seconds() / 86400` to `.total_seconds() / 3600` | MISSED |
| M18 | `store.py:182` | `if platform.python_version() != meta.get("python_version"):` to `if False:` | MISSED |

Result: 2 of 2 controls caught, 18 of 18 targeted mutations missed. To show the survivors are real changes, I ran one script on the clean tree and under M1, M3, M15 and M16: clean utilization 0.2143, 0.3224, 0.1782 against 0.7448 three times under M1; 143 jobs against 287 under M3; three different help-desk results hashes under M15 and M16.

## 6. State of the tree after the review

- SHA-256 of every `.py` and `.yaml` under `core/src`, `core/tests` and `core/examples` equals the list taken before the first probe; a byte and mtime comparison with a `cp -Rp` copy of `core/src` and `core/tests` shows all equal; no file was added there.
- `git status --short` shows only untracked top-level entries (`.gitignore`, `DEPENDENCIES.md`, `PLAN.md`, `README.md`, `core/`, `scripts/`, and now `plans/`). Nothing is committed in this repository, so git cannot confirm a byte-for-byte restore here; the checksum comparison is the proof.
- Clean run after restore: `104 passed`; full gate after that: 4 PASS, exit 0.
- Added by this review: this report, and three small notes under `core/.claude/agent-memory/code-reviewer/`. Probe scripts are in the session scratch folder and are not durable.
- Not committed, pushed or branched.

## 7. Dependencies (task D)

`.venv/bin/python -m pip list --format=freeze` shows 17 packages.

- 15 of them are in `DEPENDENCIES.md` with the same version, and the licence each wheel declares in its own metadata matches the "Declared license" column (read offline with `importlib.metadata`).
- Installed and not listed: `pip 24.2` (MIT, placed there by `python -m venv`). The file's own rule is that every package is listed before it is installed, so add a row. `simcore 0.1.0` is the project itself.
- Listed and not installed: `setuptools 84.2.1`. The file says so itself.
- `core/pyproject.toml` runtime dependencies are `pydantic>=2.7,<3` and `PyYAML>=6.0,<7`. The four other runtime rows are exactly what pydantic pulls in, and the source imports only `pydantic` and `yaml`. No listed runtime dependency is missing from `pyproject.toml`.
- `mypy 1.15.0` requires `mypy-extensions`, `typing-extensions` and (below Python 3.11) `tomli`; no `pathspec`. The pin below 1.16 is in `pyproject.toml`.
- `core/requirements-dev.lock` matches the installed set, but the README's install command (`pip install -e "core[dev]"`) does not use it, so a fresh install can resolve newer versions that are not in `DEPENDENCIES.md`.

## 8. Design fitness for Phase 2 (attack line 12)

1. **One float per metric per run** (`model.py:44`). Coverage maps, gap lists, pass tables and time series have nowhere to go. A model would write its own files, outside the run store, unhashed. Decide on a stored and hashed "artifacts" return before the orbital work starts. The README lists the limit.
2. **Input files reach a model as paths** hashed earlier (M2), with no declaration of which files a model needs (M3) and no link to a data source (M4). The factory model is built on log files, so this is the first thing it will lean on, and Phase 1 has no model and no test that reads a file (mutant M2).
3. **Everything is held in memory and saved once at the end** (`cli.py:47-48`). A crash or Ctrl-C at run 199 of 200 loses the study. Write each run as it finishes; then a resume is possible because run i has its own seed.
4. **Single process.** The seed design already allows parallel runs; nothing else does yet. The README lists the limit.
5. **Window in float days** (M6), with no way to give seconds or an end time.
6. **`steps()` and events are separate worlds** (M7).
7. **`vary` reaches only dictionary keys by dotted path**: no list items (`risk.failure_fractions.0`), no keys that contain a dot, no whole-number range (only `choice`), no linked inputs, and one shared stream (L3). There is no notion of a fixed set of cases (1, 5, 10 percent failures) crossed with random runs, which the Phase 3 compare view needs.
8. **Code version** covers one package and no dependency versions (M5).
9. **Metric values must be Python `int` or `float`** (M10), which numpy scalars are mostly not.
10. **PLAN.md section 3 describes the run store as a SQLite file plus folders.** The implementation is folders only. Fine for Phase 1, but the planned local API will need a way to list runs.

## 9. Metrics

- Type checking: `mypy --strict` clean on 18 source files (tests are not type-checked).
- Lint: 0 issues from `ruff check` and `ruff format --check`.
- Test coverage: not measured; no coverage tool is installed and installing was out of bounds. The mutation result above is the better measure.

## 10. Unresolved questions

1. Where is the list of the author's 36 mutations? Without it claim 2 cannot be checked.
2. Should a run folder hold a copy of each input file (size limit?), or is hashing again after the run enough?
3. Is an identical replay on another machine a goal? If yes, `exponential` and `normal` need a log and cosine that do not come from the platform library. If no, replay should say when the platform differs.
4. Are YAML 1.1 number forms (octal `010`, base-60 `1:30`, `1e3` read as text) acceptable in scenario files?
5. Are fractional-day windows meant to be supported?
6. Is `core/.claude/agent-memory/` meant to be committed to a repository that will be made public?

**Status:** DONE_WITH_CONCERNS
**Summary:** The gate is green and the main path is correct, but an impossible date in a scenario file ends in "internal error" (exit 3), replay does not check the report it is advertised to check, and 18 of 18 targeted mutations (including "varied inputs never reach the model") pass the whole gate.
**Concerns/Blockers:** H1, H2 and H3 should be fixed before Phase 1 is called verified. Claim 2 (36 mutations caught) is unverifiable from the repository. Cross-platform replay and numpy metric types were reasoned, not run.

Residual: unverified = claim 2, cross-platform behaviour, L9 device file, L13 Ctrl-C; undone = line coverage figure; out of scope = fixing any finding.
