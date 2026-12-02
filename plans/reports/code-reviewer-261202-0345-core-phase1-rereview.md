# Re-review: simcore core, Phase 1 (after fixes)

Date 2026-12-02, 03:28 to 03:49 PST. Second, independent reviewer. Scope: `core/src/simcore`, `core/tests`, `scripts/`, `README.md`, `PLAN.md` s11, `DEPENDENCIES.md`, first report `plans/reports/code-reviewer-261202-0330-core-phase1.md`.

Verdict: H2 and H3 are fixed as claimed. H1 is fixed for the listed inputs but the claim "never exit 3" is false: three more scenario inputs give exit 3, and one 627-byte scenario never returns. 23 of my 43 new mutants pass the test suite.

Paths below are repo-relative. `<tmp>` replaces a temp folder in observed output.

## 0. Read this first: the tree moved during the review

Another session edited the repo while I worked. Seen on disk:

- `scripts/gate.sh`: three different SHA-256 between 03:27 and 03:38 (now loops over `core` and `orbital`).
- `scripts/mutate.py`: rewritten at 03:40 (adds `M_ORBITAL`, `SUITES`). Same pass/fail logic.
- New: `Dockerfile`, `.dockerignore`, `orbital/`, `core/src/simcore/py.typed`; `core/pyproject.toml`, `README.md`, `PLAN.md` changed. `numpy`, `sgp4`, `simcore-orbital` appeared in the shared `.venv`.
- My first gate run hit the script mid-edit: `scripts/gate.sh: line 15: eck: command not found`, then 2 repeated PASS lines.

Effect: line numbers for `scripts/` and docs are as read at the time stated. `core/src/**/*.py`, `core/tests/**/*.py`, `core/examples` did not change (hash proof in s8). `PLAN.md:159` "Phase 2 has not started" no longer matches the disk.

## 1. Claims

| # | Claim | Result |
|---|---|---|
| 1 | gate prints four PASS, 154 tests | TRUE at 03:28 (4 PASS, exit 0; `pytest -q` direct: `154 passed in 6.33s`). At 03:48 the edited gate prints 8 PASS (core + orbital), exit 0. Gate still prints no test count. |
| 2 | mutate.py: 65 of 65 caught, 0 stale, green before and after | TRUE. Ran twice (real tree, then an isolated copy): `baseline before: 154 passed`, `65 of 65 caught, 0 stale`, `baseline after: 154 passed`, exit 0. All 65 lines name a FAILED test. Script weakness in M4. |
| 3 | H1 fixed, never exit 3 | PARTLY FALSE. The seven listed inputs give exit 2. Exit 3 or a hang from four others (H1, H2). |
| 4 | H3 fixed: replay refuses an edit to any of 4 files; plain message for damaged or missing run.json | Edits: TRUE (all 4, plus empty, missing, directory, CRLF). run.json: PARTLY FALSE, three damaged forms give exit 3 (M2). |
| 5 | 18 review mutants now caught | TRUE (R-M1 to R-M18 all CAUGHT, each by a wiring test). New mutants: 20 caught, 23 missed of 43 (s5). |
| 6 | README and PLAN s11 say nothing false | FALSE in 3 places (M1, M6, L1), loose in 2 (L2, L3). |
| 7 | No fake data, every number traceable | Holds on the clean code: example source is labelled SYNTHETIC, cells equal `results.json`. But four trace fields on the report are not protected by any test (N9, N11, N42, N47). |

## 2. High

**H1. A 627-byte scenario makes `validate` and `run` never return (alias expansion in an error message).**
`core/src/simcore/scenario.py:184`: `f"... (inputs.{path} is {value!r})"`. YAML aliases share one object; `repr` expands them. `_vary_problems` runs even when the inputs are already invalid (`scenario.py:268`).
Input (valid head, then):
```
monte_carlo: {runs: 2, vary: {k: {dist: uniform, low: 0, high: 1}}}
inputs:
  a: &a [x,x,x,x,x,x,x,x,x]
  b: &b [*a,*a,*a,*a,*a,*a,*a,*a,*a]
  ... (each level 9 aliases of the one before, down to k)
```
Command: `simcore validate s.yaml`. Observed, by depth of the chain:

| Levels | File size | Time | Error message size |
|---|---|---|---|
| 5 (`a` to `e`) | 405 bytes | 0.16 s | 310,495 chars |
| 6 | 442 bytes | 0.07 s | 2,790,611 chars |
| 7 | 479 bytes | 0.69 s | 25,111,192 chars |
| 8 | 516 bytes | 6.29 s | 225,995,948 chars |
| 11 (`a` to `k`) | 627 bytes | no result in 20 s (stopped by my alarm); 9^11 items | n/a |

Fix: do not print the value (`type(value).__name__`), or cut `repr` with `reprlib`. Also cap every `(got ...)`: `seed: <5000 digits>` and a 100,000-char name are printed whole (`scenario.py:96`, `:134`).

**H2. Three scenario inputs still end in "internal error", exit 3.**
`scenario.py:93` catches only `ValueError` and `OverflowError`; PyYAML raises other types. `scenario.py:229` `resolve()` is outside the `try`.

| Input | Observed |
|---|---|
| `seed: !!bool maybe` | `internal error: KeyError: 'maybe'`, exit 3 |
| `window: {start: !!timestamp nope, days: 2}` | `internal error: AttributeError: 'NoneType' object has no attribute 'groupdict'`, exit 3 |
| `input_files: {d: "a\0b"}` | `internal error: ValueError: lstat: embedded null character in path`, exit 3 |

Fix: catch `(ValueError, OverflowError, KeyError, AttributeError, TypeError)` at `scenario.py:93`; move `resolve()` inside the `try` at `:230` and catch `ValueError`. Add the three to the parametrised test at `core/tests/test_wiring.py:423`.

## 3. Medium

**M1. README claim false: a varied input can still fail part-way through a study.**
`README.md:52-53`: "A varied input is checked against the model at load, so a bad range fails before the first run, not in run 137." `scenario.py:193-194` checks only mean, min and max of a normal; without `min` the tail is unchecked.
Input: queue, `vary: {service.mean_seconds: {dist: normal, mean: 300, sd: 100}}`, `runs: 2000`.
Observed: `validate` -> `valid (2000 runs ...)`. `run` -> `s.yaml, run 745: 1 problem found - inputs.service.mean_seconds: must be greater than 0 (got -9.705738458295173)`, exit 2.
Fix: require `min`/`max` on a normal when the model field has a bound, or reword the README sentence to "uniform ranges, choice lists and clip limits".

**M2. A damaged `run.json` still gives exit 3 in three forms.**
`core/src/simcore/store.py:205-207` catches `JSONDecodeError` and `UnicodeDecodeError` only; `store.py:241` builds a dict keyed by an unchecked value.

| run.json content | Observed on `simcore replay` |
|---|---|
| `[[[[...` 200,000 deep | `internal error: RecursionError: maximum recursion depth exceeded while decoding a JSON array`, exit 3 |
| `{"a": 9999...}` (5,000 digits) | `internal error: ValueError: Exceeds the limit (4300 digits) for integer string conversion`, exit 3 |
| valid, with `"input_files": [{"name": []}]` | `internal error: TypeError: unhashable type: 'list'`, exit 3 |

Fix: catch `(ValueError, RecursionError)` at `:206`; check each `input_files` item has string `name` and `sha256` in `read_meta`.

**M3. New bug from the M1 fix: `prepare_store` fails when two runs share `--out`.**
`store.py:113-115` writes and deletes one fixed file name, `.simcore-write-check`. Two callers race: the second `unlink` finds nothing.
Repro: 8 threads x 300 calls of `prepare_store(same_folder)`. Observed: 336 of 2,400 raised `StoreError: cannot save runs under <tmp>/shared: No such file or directory`.
Fix: `tempfile.NamedTemporaryFile(dir=root)`, or `unlink(missing_ok=True)` plus a per-process name. No test covers the write probe at all (mutant N52).

**M4. `scripts/mutate.py` counts any non-zero pytest exit as CAUGHT.**
`ok = result.returncode != 0` (line 113 in the version first read, 161 now). A mutation that breaks import or syntax is counted as caught although no test ran.
Repro in an isolated copy, three probe entries: unclosed bracket in `stats.py`; `import maths_does_not_exist as math`; a comment-only change.
Observed: `CAUGHT  SYNTAX ERROR ...`, `CAUGHT  IMPORT ERROR ...` (no `-> test` suffix), `MISSED  NO-OP`, `2 of 3 caught, 0 stale`.
So: a no-op cannot pass falsely (good), a stale pattern cannot pass (good), a broken-import mutation can. Today's 65 are not affected: every line carries a FAILED test, and the 7 I re-ran by hand failed on the intended assertion (s4).
Also: no timeout (a looping mutant hangs the script); it rewrites files in the working tree and restores from memory, so an edit made by another session to that file during the 7 s window is silently overwritten (two sessions were active today); a kill -9 leaves the mutant in place.
Fix: require a `FAILED` line (`caught` only if `failed`), add `timeout=` to `subprocess.run`, refuse to start if the file changes under it (compare bytes before restore).

**M5. Test gaps: 23 of 43 new mutants pass the suite.** Table in s5. The ones that matter:
- report trace fields: seed (N9), input-file size (N11), data-source seed (N42), "scenario plus input files" hash (N47), Python/platform line (N51);
- git state: dirty flag inverted (N7), "with uncommitted changes" removed (N8). No test runs inside a git repository;
- `read_meta` field checks (N5, N6) and the results-hash self-check (N1);
- load-time checks: normal `min >= max` (N28), normal `max` against the model (N34), duplicate metric names (N39), merge keys (N30);
- CSV guard for a leading `-` (N12); histogram bar heights (N13); the run-and-seed prefix on an engine error (N21).

**M6. "A number YAML would read differently from how it looks" is still accepted in other forms; `1.0e3` is still refused.**
`scenario.py:70` covers whole numbers only. `README.md:51-52` names `010`, `1:30`.

| Written | Read as | Observed |
|---|---|---|
| `mean_seconds: 1:30.5` | 90.5 | `valid` |
| `days: 1:30.5` | 90.5 days | `valid` |
| `seed: 0x10` | 16 | `valid`; run prints `seed 16` |
| `seed: 0b11` | 3 | `valid` |
| `seed: 1_000`, `mean_seconds: 1_0.5` | 1000, 10.5 | `valid` |
| `mean_seconds: 1.0e3`, `1.5e3`, `.5e1` | text | `must be a valid number (got '1.0e3')`, exit 2 |
| `mean_seconds: 1e3`, `1.0e+3` | 1000.0 | `valid` |

The comment at `scenario.py:114` says plain YAML reads `1.0e3`; it does not (PyYAML needs the sign). The added resolver at `:115-117` fixes `1e3` and leaves `1.0e3` broken.
Fix: extend the ambiguous check to the float tag (reject `:` and `_`), reject `0x`/`0b` or document them; widen the resolver to `^[-+]?(\d+\.?\d*|\.\d+)[eE][-+]?\d+$`.

**M7. The gate now depends on the machine.**
`core/tests/test_wiring.py:163-171` pins the example results hash, commented "macOS arm64, Python 3.12". The example uses exponential draws, which `README.md:73-76` says can differ by platform. The `Dockerfile` comment advertises `scripts/gate.sh` inside `python:3.12-slim` (Linux). Not run (no Docker here): UNVERIFIED either way.
Two of my mutants are caught only by this one test: N41 (queue `longest_line`) and N48 (the `"vary"` seed label, which `test_seed_labels_are_pinned` does not pin). If the test is skipped or re-pinned elsewhere, both go unprotected.
Fix: pin a scenario with only fixed and uniform draws (first review asked for this), pin `derive_seed(seed, "vary")`, and add a hand-worked queue case where the line shrinks then grows.

**M8. A model's return value can still give exit 3 (first review M10, half fixed).**
`core/src/simcore/montecarlo.py:70-86` runs outside the `try` at `:99-106`.

| Model returns | Observed |
|---|---|
| `{"x": 10**400}` | `internal error: OverflowError: int too large to convert to float`, exit 3 |
| `{"x": Fraction(10**400)}` | `internal error: OverflowError: integer division result too large for a float`, exit 3 |
| `5` (not a mapping) | `internal error: TypeError: 'int' object is not iterable`, exit 3 |
| `{"x": 1e308}` each run | `internal error: OverflowError: intermediate overflow in fsum`, exit 3 (`stats.py:53`, first review L6) |

Fix: move `_checked_metrics` inside the `try`; catch `OverflowError` around `math.isfinite`/`float`.

## 4. Hand spot checks of the author's mutations (7, isolated copy, full suite, no `-x`)

| Mutation | Failed test | Failure text |
|---|---|---|
| R-M1 varied inputs dropped | `test_a_varied_value_changes_what_the_model_computes` (+ example hash) | `assert 0.7447916666666666 == 0.2482638888888889 +- 1.0e-12` |
| R-M9 code hash ignores content | `test_the_code_hash_reads_file_contents` | `assert 'ed3e372b...' != 'ed3e372b...'` |
| runs share one inputs object | `test_varied_inputs_stay_in_range_and_are_recorded`, `test_one_run_cannot_change_the_inputs_of_the_next` | `assert 174.98391430696506 == 300.0` |
| debug flag ignored | `test_an_unexpected_error_is_still_not_a_stack_trace` | `Failed: DID NOT RAISE RuntimeError` |
| damaged run.json not detected | `test_replay_explains_a_damaged_run_record[files, code, scenario_dir, input_files]` | `KeyError: 'files'` (test wants `StoreError`) |
| R-M11 clock not advanced | `test_now_follows_each_step` | `assert [0.0] == [0.0, 900.0, 1800.0, 2700.0]` |
| keyboard stop as internal error | `test_stopping_with_the_keyboard_is_not_a_stack_trace` | `assert 3 == 130` |

All seven fail for the intended reason. `0 errors` (no collection or import error) in each run.

## 5. New mutants (43, one at a time, isolated copy, bytecode off, full suite)

Baseline `154 passed` before and after; source tree hash equal before and after. Result: 20 CAUGHT, 23 MISSED.

MISSED:

| ID | File:line | Exact change | Note |
|---|---|---|---|
| N1 | `store.py:231` | `if meta["files"][RESULTS_FILE] != meta["results_sha256"]:` -> `if False:` | |
| N3 | `store.py:55` | `digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")` -> `pass` | renamed file not noticed |
| N5 | `store.py:216` | removed `and isinstance(meta.get("results_sha256"), str)` | then `KeyError`, exit 3 |
| N6 | `store.py:214` | removed `and all(key in code for key in (...))` | then `KeyError`, exit 3 |
| N7 | `store.py:78` | `bool(status)` -> `not bool(status)` | clean tree reported dirty |
| N8 | `report.py:124` | `if code["git_commit"] and code["git_dirty"]:` -> `if False:` | |
| N9 | `report.py:161` | `("Seed", scenario.seed)` -> `("Seed", 0)` | report prints seed 0 |
| N11 | `report.py:153` | `{item["size_bytes"]:,}` -> `{item["size_bytes"] * 2:,}` | |
| N12 | `report.py:41` | `("=", "+", "-", "@")` -> `("=", "+", "@")` | |
| N13 | `charts.py:36` | `counts[min(int(...), bins - 1)] += 1` -> `counts[0] += 1` | every run in the first bar |
| N16 | `cli.py:49` | removed `code_record(loaded)` | dead code: it cannot fail any more |
| N21 | `montecarlo.py:102` | `raise ModelError(f"run {index} (seed {seed}): {exc}") from None` -> `raise` | |
| N28 | `schema.py:77` | `if self.min is not None and ... not self.min < self.max:` -> `if False:` | |
| N29 | `schema.py:127` | removed `max_length=120` | |
| N30 | `scenario.py:102-103` | removed the merge-key `continue` | `<<` stops working |
| N33 | `scenario.py:227` | `sorted(scenario.input_files)` -> `scenario.input_files` | near-equivalent |
| N34 | `scenario.py:194` | `(spec.mean, spec.min, spec.max)` -> `(spec.mean, spec.min)` | |
| N39 | `model.py:60` | `if len(set(names)) != len(names):` -> `if False:` | |
| N42 | `report.py:101` | `with seed {source.seed}` -> `with seed {scenario.seed}` | fixtures use 11 for both seeds |
| N47 | `report.py:163` | `results["scenario"]["inputs_sha256"]` -> `["sha256"]` | |
| N51 | `report.py:169` | `f"{meta['python_version']} on {meta['platform']}"` -> `f"{meta['platform']}"` | |
| N52 | `store.py:114-115` | removed `probe.write_bytes(b"")` and `probe.unlink()` | |
| N53 | `store.py:160` | `"size_bytes": item.size_bytes` -> `"size_bytes": 0` | |

CAUGHT (change -> failing test): N2 `store.py:243` input-file note off -> `test_replay_reports_an_input_file_that_changed`; N4 `store.py:165` seed 0 in run.json -> `test_a_run_folder_holds_everything_needed_to_trace_it`; N10 `report.py:164` results hash swapped -> `test_the_report_shows_ranges_assumptions_sources_and_trace`; N15 `cli.py:33` small-study note off -> `test_validate_and_run_and_replay`; N18 `montecarlo.py:152` mean = median, N19 `:150` min = p10 -> `test_the_saved_summary_matches_an_independent_calculation`; N20 `montecarlo.py:59-60` upper clip removed -> `test_a_clipped_normal_respects_its_limits`; N22 `engine.py:121` clock not set after steps -> `test_steps_do_not_drift`; N23 `engine.py:73` past event allowed -> `test_impossible_requests_are_refused`; N25 `schema.py:44` no `le=3650`, N26 `:91` no `le=100_000`, N27 `:112` synthetic check off -> `test_a_broken_scenario_is_refused_in_plain_words`; N36 `rng.py:97` shuffle keeps order, N37 `rng.py:106` `j = i` -> `test_known_values_never_change`; N40 `inventory.py:78` removed `on_order -= arriving` -> hand-worked inventory test; N41 `queue.py:108` `longest_line = len(waiting)` -> example hash only; N48 `montecarlo.py:49` label `"varies"` -> example hash only; N49 `scenario.py:70` regex loosened -> `[octal]`; N50 `montecarlo.py:132` inputs hash swapped -> `test_replay_reports_an_input_file_that_changed`; N54 `stats.py:45` `ordered[-2]` -> `test_worst_case_follows_the_metric_direction`.

## 6. Low

- **L1. `PLAN.md:187` is wrong.** "Very large or very small values (beyond about 1e15) are printed in exponent form". `charts.py:19` switches at 1e6 and below 1e-3: `format_number(1000000.0)` -> `'1.000e+06'`, `format_number(0.00099)` -> `'9.900e-04'`. Also `format_number(999.96)` -> `'1000'` and `1000.4` -> `'1,000'` (comma appears only from 1000 up); `0.99996` -> `'1'` (first review L5, open).
- **L2. `PLAN.md:176` "65 single-line breakages".** 8 of the 65 patterns span more than one line. `README.md:39` "break the code 65 ways" matched the script at 03:28.
- **L3. `validate` passes scenarios that fail in run 0.** `mean_seconds: .inf` -> `valid`, then `error: run 0 (seed 1779...): an event needs a finite time` (`reference/queue.py:31` has no `allow_inf_nan=False`). `days: 1e-300` -> `valid`, then `error: the run length must be a number greater than 0`, no field named (`schema.py:52` rounds it to 0).
- **L4. Edits to `run.json` alone are not noticed** when they touch `scenario_sha256`, `inputs_sha256`, `seed`, `runs`, `created_at`, `code.git_commit`: replay prints `identical`, exit 0. Changing `python_version` or `code.simcore_sha256` only produces a note. Covered by the stated "accidents, not forgery" limit, but `scenario_sha256` could be checked against `files["scenario.yaml"]` for free.
- **L5. CSV guard misses a leading tab or carriage return** (`report.py:41`): `_csv_cell("\t=1+1")` -> `'\t=1+1'`. Spreadsheets strip these and run the formula.
- **L6. Ctrl-C message can be untrue** (`cli.py:82-84`): "nothing was saved" is printed for `replay` too, and for a stop during `save_run` after the folder and some files exist. The module docstring (`cli.py:3-4`) does not list exit code 130.
- **L7. YAML leftovers.** Two `<<` keys in one map are accepted (`scenario.py:102` skips the repeat check for merges); `choice` `values: [yes, no]` loads as `True`/`False` and runs; a merged key silently overrides (standard YAML).
- **L8. Input-file check has a window** (`store.py:135-144`): one re-hash at save. A file changed and restored during the study passes. Hashing once and handing the model the bytes closes it.
- **L9. `core/tests/test_wiring.py:220-222`**: `saved()` passes `created_at` through to `write_scenario` before popping it, so using that parameter raises `TypeError`. Unused today.
- **L10. Still unable to fail (first review, unchanged):** `test_rng_events_engine.py:69` asserts `uniform(2, 3) < 3.0`, not guaranteed by `rng.py:55`; `test_reference_models.py:118-119` bounds hold by construction.
- **L11. `DEPENDENCIES.md` still omits `pip 24.2`** (first review s7), against the file's own rule.

## 7. Checked and sound

- H1 list: Feb 30, month 13, `010`, `-010`, `00`, `1:30`, `schema_version: true` / `1.0`, 3,000 / 900 / 500 nested lists, hour 24, second 60, offset +25:00, year 0, bad date as a key or inside `assumptions`, `!!int abc`, `!!float abc`, 5,000-digit seed: all exit 2 with line and column.
- Also exit 2 with a plain line: `!!python/object/apply:os.system`, `!!python/name`, unknown tag, `!!int` on a map, `!!omap`/`!!pairs` misuse, tab indent, empty file, comment only, `~`, top-level list or scalar, two documents, NUL and control bytes, undefined alias, repeated anchor, complex key, null and integer keys, duplicate keys (top, nested, inside a list), `.inf`/`.nan` days, date without zone, date only, unclosed bracket, bad `%YAML` directive, input file that is a folder, 5,000-char file name, recursive alias. BOM, CRLF and `%YAML 1.2` load.
- Alias bombs outside `inputs` + `vary` return at once (11 to 20 problems listed).
- The added float resolver does not leak: `yaml.safe_load("1e3")` is still `'1e3'`.
- Replay: every edit to the four files refused with the file named; missing, empty, directory, non-JSON, `null`, non-dict run.json and nine wrong-shape cases give exit 2.
- No absolute home path, user name, e-mail, key or token in `README.md`, `PLAN.md`, `DEPENDENCIES.md`, `Dockerfile`, `scripts/`, `core/` sources, tests, examples or `plans/reports/` (grep). `runs/` and `.claude/` are ignored by `.gitignore`; `plans/` is not ignored, so reports will be published. `run.json` holds an absolute `scenario_dir` by design and is under `runs/`.
- Report numbers: the example's data source is labelled SYNTHETIC with generator and seed; nothing on the page is typed in by hand.

## 8. State of the tree

- SHA-256 of every `.py` and `.yaml` under `core/src`, `core/tests`, `core/examples` after the review equals the list taken before it. I added no file there (`py.typed` is the other session's).
- `scripts/mutate.py` ran once on the real tree as asked (it restores each file; hashes confirm). My 43 mutants and all probes ran in a scratch copy with `PYTHONPATH` pointed at it; the copy is deleted.
- `git status --short`: only untracked top-level entries; the repository has no commit. Nothing committed, nothing installed, no agent spawned.
- Final gate (03:48): 8 PASS (4 core, 4 orbital), exit 0.

## 9. Unresolved questions

1. Is a hostile scenario file in scope (shared files, the planned local API)? If yes, H1 is a must-fix; if scenario files are always the user's own, it drops to Medium.
2. Should a normal vary without `min`/`max` be refused, or is a mid-study stop acceptable with the README reworded?
3. Is the gate meant to pass on Linux (Docker, CI)? M7 decides how the example hash is pinned.
4. Two sessions edited this repository at once today. Was that intended? `mutate.py` rewrites source files in place and can overwrite the other session's edits.

Residual: unverified = Docker/Linux gate (M7), cross-platform replay, the README "clean copy" install claim (no new venv allowed); undone = line coverage figure, orbital package review; out of scope = fixing any finding.
