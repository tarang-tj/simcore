# Phase 3 review: risk cases, close-approach screen, tables, compare

Reviewer: code-reviewer, 2026-12-02. Adversarial, read-only. Nothing fixed, nothing committed.

## Scope

- Reviewed the frozen snapshot only: `<scratch>/snapshot/` (called `<snap>` below). The live tree was not read for code and not written to, apart from this file.
- Files: `core/src/simcore/{tables,compare,engine,montecarlo,model,store,cli,charts}.py`, `orbital/src/simorbital/{risk,screen,approach_model,constellation,details,model,schema,coverage}.py`, the three new test files, `scripts/mutate.py`, the risk and close-approach examples, README sections "The risk set", "Close approaches", "What this is not", orbital limits, and the two core lines about `check` and `compare`.
- Method: 11 probe scripts plus 67 reviewer mutants run on scratch copies. Every probe asserts that `simcore` and `simorbital` were imported from the snapshot.
- Snapshot baseline before mutating: orbital 91 passed, core 223 passed.

Probe folder: `<scratch>/review-probes/` (called `<probes>`).

How to run any probe:

```
cd <snap> && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<snap>/core/src:<snap>/orbital/src \
  <repo>/.venv/bin/python -B <probes>/NAME.py
```

Mutants: `python -B <probes>/review_mutants.py <a copy of the snapshot whose path contains "review-copy"> orbital|core`. The copies I used were deleted afterwards (disk). Recreate with `cp -R <snap> <scratchpad>/review-copy`.

## Overall

The core of the screen is sound. Away from the window edges I could not make it miss, double count or misplace a pass: 1,321 brute-force passes over five seeds, zero missed. The margin rule holds.

The wrong numbers are around it: the last step of every window is never searched, the catalog filter can silently drop a real threat, the risk set's outage row is about 28 times too large for the year it is labelled with, and a failure study on a TLE fleet with ordinary satellite names cannot finish run 0 even though `validate` passes. The new tests check the rules well but leave most of the reporting code unchecked: 54 of my 67 mutants survive.

## High

### H1. A catalog object that shares a catalog number with a constellation member is dropped, silently

- Where: `<snap>/orbital/src/simorbital/approach_model.py:30-35`.
- Input: TLE constellation whose two members carry number 00000 (pre-launch elements). Catalog holds one unrelated object, also numbered 00000, on a head-on orbit.
- Got: `closest_approach_km 13853.97, pairs_under_threshold 0`. The stranger never appears in the table. No message.
- Same catalog object renumbered 77777: `closest_approach_km 2.33, pairs_under_threshold 1, approaches_under_threshold 8`.
- Should: a 2.3 km pass must not vanish because of a number. At least name every object left out on the report, and match on more than the number (elements too), or refuse.
- Why it is likely in practice: home-made fleet files use placeholder numbers. The shipped debris sample uses 90001 to 90060 and the tests' own helper numbers fleets from 90001, so a user who copies that pattern and screens against the shipped sample loses catalog objects.
- Probe: `probe_model2.py`, section P12.

### H2. The last step of every window is never searched

- Where: `<snap>/orbital/src/simorbital/screen.py:164` (refinement clipped to `seconds[-1]`), with the half-open window in `engine.py:123-128`.
- The last sample sits one step before the window end. A closest point between that sample and the end is inside the window but outside the search.
- Input: the tests' HEAD_ON pair, window [0, 8460 s), step 30 s. True closest point 17.901 km at 8452.95 s.
- Got: closest 21.665 km (a different pass at 5583.93 s), 2 passes under 50 km. Same at step 120 and with a window ending 1 s after the pass.
- Should: 17.901 km, 3 passes. Either search to the window end or say in the README that the last step is blind.
- Also seen in the random probe: 23 cases where the dense minimum lies in the last step and the screen reports a larger closest distance.
- Probe: `probe_screen_edges.py`, section A.

### H3. A failure study on a TLE fleet with ordinary names fails in run 0 after `validate` passes

- Where: `<snap>/orbital/src/simorbital/details.py:31-37` builds one cell from up to 12 names; `<snap>/core/src/simcore/tables.py:21,36` refuses text over 200 characters.
- Input: 40 TLE satellites named `STARLINK-30000` and up (14 characters), `failure_fraction: 0.35` (14 dead).
- Got: `validate` exit 0. `run` exit 2: `detail table 'What was broken in this run': row 1 must have 2 values, each a short text or a finite number`. Same with 15-character names and exactly 12 dead.
- Should: the study runs. The cell is 12 x 14 + separators + "14: " + " and 2 more" = 205 characters.
- The message is also wrong: the row has 2 values, one is too long.
- Probe: `probe_model2.py`, sections P1 and P1b.

### H4. The risk set's outage row overstates the outage about 28 times for the year it names

- Where: `<snap>/orbital/src/simorbital/model.py:113,128`, `<snap>/orbital/examples/risk/outage.yaml`, README lines 113-125.
- The case is named "PNW year, Bothell station out for 12 hours". With `sample_every_days: 30` the 12 hours land on day 0, which is 1 of 13 simulated days, so the outage is weighted 1/13 instead of 1/365.
- Measured on the shipped files (6 runs each): baseline 800.08 min/day, outage 769.19 min/day, a fall of 30.88 min/day (3.86 percent). The same 12 hours over 365 days is about 1.10 min/day (0.137 percent).
- Cross-check with a small study: 60-day window, 12 h outage. Sampled every 30 days: 476.00 to 358.00. All 60 days simulated: 476.75 to 472.82.
- Should: the README must not present the outage row beside the year. Either say the figure is per simulated day and the outage sits on one of 13, or scale it, or do not sample that case.
- The delay rows do not have this problem to the same degree (1/13 against 30/365), but the delay is rounded to whole sampled days: any delay from just over 0 to 30 days gives the same study.
- Probes: `probe_examples.py` (last line), `probe_model.py` section P5.

## Medium

### M1. An outage that cannot bite is accepted and reported as if it happened

- Where: `<snap>/orbital/src/simorbital/schema.py:76-77` (no upper limit), `risk.py:52-59`, `details.py:42-48`.
- Input A: 24 h window, outage starting at hour 1000. Input B: 60-day window sampled every 30 days, 12 h outage at hour 30.
- Got: `validate` exit 0, metrics identical to no outage, and for A the run-0 table still says "Station out of service: Equator: 5 hours, starting 1000 hours into the window".
- Should: refuse, or warn on the report that the outage fell outside the simulated times. The README rule "a named station sees nothing for the stated hours" is not true here. "Anything that happens between sampled days is not seen" is the only hint.
- Probe: `probe_model.py` section P5.

### M2. `validate` passes and run 0 fails for reasons that are the same in every run

README line 266-268 and the `Model.check` docstring say check covers what every run would refuse. It does not cover:

- An element set that comes down inside the window (`propagate.py:40-48`). Input: one TLE with a 75 km perigee. `validate` exit 0, `run` exit 2 "LOW: is 72 km above the surface, so it has re-entered". Same for a catalog object in the close-approach model. Probe: `probe_model2.py` P3 and P13.
- A station name of 185 characters (`schema.py:58` has no maximum). `validate` exit 0, `run` exit 2 "the title must be a short text". Probe: `probe_model.py` P2.
- H3 above.
- More than 200,000 candidates in the screen (`screen.py:158`). UNVERIFIED by probe, read from the code: no check before run 0.

### M3. `check` refuses a study that `run` would accept

- Where: `<snap>/orbital/src/simorbital/model.py:61` counts all satellites, line 88 counts the survivors.
- Input: 50 satellites, 1 s step, 1 day, `failure_fraction: 0.1`.
- Got: `validate` exit 2 "50 satellites x 86,400 time steps". Calling the run directly completes in 2 s with 45 satellites (3,888,000 satellite-steps, under the limit).
- Should: one rule in both places. Counting all satellites in both is the simpler one.
- Probe: `probe_model.py` P4.

### M4. The same object twice in the constellation file is reported as a 0 km approach

- Where: `<snap>/orbital/src/simorbital/approach_model.py:67,76` (no check inside the fleet).
- Input: fleet file with X, X again under another name (same number 90001), and Y.
- Got: `closest_approach_km 0.0, pairs_under_threshold 1`, table row `X, X (later set), constellation, 0.0`.
- Should: refuse a repeated catalog number in one file, or drop the repeat and say so. History files with several element sets per object are common.
- Probe: `probe_model2.py` P11.

### M5. "The N closest passes" is not the N closest above the threshold

- Where: `<snap>/orbital/src/simorbital/screen.py:147,156`, title at `approach_model.py:106`, README line 147.
- The candidate rule keeps samples up to limit + margin. A fast pass just above the threshold can be dropped while a slow, farther one is kept.
- Input: one member, an object 5 km ahead, an object 1,280 km ahead in the same orbit, and an object 1,100 km higher going the other way. Step 120 s, threshold 10 km.
- Got: rows at 1,278 km and 1,113 km are listed. The pass at 1,100.1 km (911 s) is not.
- Should: either list only passes under the threshold plus the single closest, or title the table honestly ("passes refined", not "closest"). Rows under the threshold and the first row are complete; I found no counter-example there.
- Probe: `probe_screen_table_rank.py`.

### M6. `compare` says nothing when an input file changed

- Where: `<snap>/core/src/simcore/compare.py:109-123` (cautions), line 192, module docstring line 4-5, README line 292-293.
- Input: one scenario file run twice, the catalog TLE file changed in between.
- Got: no caution, "The scenario files are the same.", and the result line `+150.7 (+6470.2%), better`. `inputs_sha256` differs between the two runs but is not shown or compared.
- Should: a caution when `inputs_sha256` or any input file hash differs, and the file listed under "What differs".
- Probe: `probe_core.py` section C1.

### M7. The comparison calls a larger miss distance "better" with no warning on the page

- Where: `compare.py:90-97` with the metric declared `better: higher` at `approach_model.py:54`.
- The compare page and text print "better" or "worse" for `closest_approach_km` and carry none of the scenario's assumptions and no "not a collision probability" line. A reader can take "better" as a safety verdict. Seen in the C1 output above.
- Should: carry the model summary line onto the compare page, or declare the metric neutral.
- Probe: `probe_core.py` C1 (text output).

### M8. Contact minutes per day can exceed 1,440

- Where: `<snap>/orbital/src/simorbital/model.py:128`. Unsampled runs divide by the window length, but contact is counted in whole steps. Sampled runs divide by samples x step. The two rules differ.
- Input: window 0.01 days (864 s), step 600 s, a ring of 40 equatorial satellites.
- Got: `station_contact_minutes_per_day 2000.0`.
- Should: at most 1,440. Use samples x step in both cases. This predates Phase 3 but the line was rewritten in it.
- Probe: `probe_model.py` P7.

### M9. The pass list leaves out a plane for the whole first day when it launches part-way through

- Where: `<snap>/orbital/src/simorbital/model.py:124-125`.
- Input: two planes, plane 2 delayed 0.25 days.
- Got: the "Passes over Equator in the first 24 hours" table lists only `P1-S1` (14 rows). The in-view table shows the station served through the day.
- Also: the list still shows passes during a station outage (said only in a docstring, `details.py:74`), and failed satellites are missing from it without a note.
- Probe: `probe_model.py` P9.

### M10. What "approaches under threshold" counts

- Where: `screen.py:142-145`, metric text at `approach_model.py:57-61`.
- The first and last samples count as passes. Input: window opening 5 s after a 17.9 km pass, pair already separating. Got: one "approach" at 0.0 s, 49.03 km, counted under a 200 km threshold. The true closest point was before the window.
- Two neighbours in one plane, 217.39 to 217.77 km apart all day: 31 "separate close passes" in a day at every step from 10 to 120 s. The metric text does say a pair that stays close is counted at each closest point, so this is disclosed, but the count measures orbit wobble, not encounters.
- Should: say in the README that edge samples are counted, or mark them in the table.
- Probe: `probe_screen_edges.py` sections B and D.

## Low

- **L1. Failure count at half.** `risk.py:29`. `failed_count(0.29, 50)` gives 14; the exact product is 14.5 and the stated rule rounds it to 15. Six such cases for whole-percent fractions and totals up to 400 (also 0.35 x 90, 0.41 x 150). `0.15 x 20` gives 3 and `0.35 x 10` gives 4, both right. Probe: `probe_model.py` P8.
- **L2. Compare exits 3 on a run folder from another version.** `store.py:210-222` does not require `run_id`; `compare.py:118,197` read it and `window` unguarded. `run.json` without `run_id`: "internal error: KeyError: 'run_id'". Results without `window` and consistent hashes: "internal error: KeyError: 'window'". `schema_version` is never checked. Probe: `probe_core.py` C4.
- **L3. Table cells that pass the check and break the save.** `tables.py:39-40` has no size limit on whole numbers: `10**5000` is accepted, then `ValueError: Exceeds the limit (4300 digits)` when results are written, after the whole study. A lone surrogate in text is accepted, then `UnicodeEncodeError` when the report is encoded. Probes: `probe_core.py` T1, `probe_core2.py`.
- **L4. Wrong refusal text.** `tables.py:60`: rows given as a generator or a numpy array are refused with "it can hold at most 500 rows". Probe: `probe_core.py` T1.
- **L5. `differences()` compares text.** `compare.py:35-43`. `None` against `""`, `"1"` against `1`, `True` against `"True"`, `[]` against `{}` show no difference; `1.0` against `1` shows one. A key containing a dot collides with a nested key and hides a change. Probe: `probe_core.py` C3.
- **L6. One folder passed twice** gives two rows with the same label and "same as the baseline". No refusal. Probe: `probe_core.py` C2.
- **L7. `_change` with a tiny baseline** prints `(+inf%)`. Probe: `probe_core.py` C3.
- **L8. Refusal for a changed metric description** names the same model twice: "different models or model versions (orbital.close_approach and orbital.close_approach)". Probe: `probe_misc.py`.
- **L9. README line 122-124**, "any day without plane 2 is equally bad": not true per run. delay-030 longest gaps over 6 runs were 308, 293, 308, 308, 216, 308; delay-180 gave 308 six times. The medians agree, so the headline sentence may hold once the table is filled, but the explanation is wrong. Probe: `probe_examples.py`.

## README: claims the code does not back

| Line | Claim | Problem |
|---|---|---|
| 113-125 | outage row in the risk table | H4: about 28 times the yearly effect |
| 136 | "A named station sees nothing for the stated hours" | M1: not when the hours fall on a skipped day or past the window |
| 147 | "The first run's 25 closest passes are listed" | M5: complete only under the threshold |
| 155-158 | how the screen works | True for interior passes. Leaves out H2 (last step) and M10 (edge samples) |
| 163-164, 215 | TLE positions "good to about a kilometre at the element date" | Stated flat. It is a typical low-orbit figure, worse for eccentric and high orbits, and the default `max_element_age_days: 14` allows elements whose error is far above the 10 km default threshold. No number is given for the growth. UNVERIFIED offline (no data here); soften or cite. |
| 203-206 | "every close pass found by the screen ... matches ... two metres and two milliseconds" | The test compares the three closest passes per case, away from the edges. My wider probe saw 0.03 m but up to 2.9 ms on slow passes. Say "the three closest". |
| 232-235 | close-approach limits | Missing: H1 (objects dropped by number), H2, M4, M10 |
| 266-268 | check covers "what every run would refuse" | M2 and H3. Say "three things", not all |
| 292-293 | compare "warns when seeds, run counts, windows or code differ" | True as listed, but silent on input files (M6). The code caution has no test (mutant c4 survives) |

Flight-safety reading: the "What this is not" text is clear and strong. The weak spot is the compare output (M7), which can print "better" for a miss distance with none of that text near it.

## Tests that cannot fail, or cannot see the feature

Named assertions:

- `test_screen.py:119` `all(one.first < 2 ...)`: `first` comes from `range(members)`, it cannot be 2 or more. Line 120 is the real check.
- `test_screen.py:171` `approaches_under_threshold >= 1.0`: passes for any count, so double counting is invisible.
- `test_screen.py:76-81`: the edge filter removes every edge row, so nothing tests the first sample, the last sample, clipping or the `even` rule (mutants o3 to o6 survive).
- `test_screen.py:226-233` and `test_risk.py:367-404`: these read the example files, not the code.
- `test_risk.py:315` `row[1] <= row[2] <= row[3] <= 1`: passes with the average column replaced by the minimum (o46 survives).
- `test_risk.py:311`: the fourth cell is compared with itself (line 312 covers it).
- `test_risk.py:229` `after >= before` on longest gap: passes if failures change nothing in the gap.
- `test_tables_compare.py:225-247` and `250-260`: every compared run has zero spread or is checked only through the median, so median, mean, p10, p90 and worst are the same number. Swapping any of them survives (c11, c12, c13, c24, c25).
- `test_tables_compare.py:238`: only the baseline name carries markup, so escaping of the other run's label, of setting paths and values, and of metric descriptions is untested (c6, c6b, c7, c8 survive). The code does escape all of them today (`probe_core2.py`).

Reviewer mutants not in `scripts/mutate.py`, run on scratch copies with the full package suite (`review_mutants.py`). Orbital: 29 of 35 survive. Core: 25 of 32 survive.

Survivors, orbital:

| Id | File | Breakage |
|---|---|---|
| o3, o4 | screen.py | first / last sample never a candidate |
| o5 | screen.py | refinement not clipped to the window |
| o6 | screen.py | parabola through clipped, uneven points |
| o9 | screen.py | first refinement covers half a step each side |
| o8 | screen.py | no limit on candidates |
| o2, o7 | screen.py | tie on both samples; second candidate filter removed (near-equivalent) |
| o13, o14 | approach_model.py | size limit skipped in check / in run |
| o15 | approach_model.py | table not cut to 25 rows |
| o17 | approach_model.py | catalog filtered against Walker numbers 1 to N |
| o23 | model.py | pass list includes the plane that is not there |
| o24 | model.py | no risk table for delay-only or outage-only cases |
| o25 | model.py | check skips the grid size limit |
| o26 | model.py | failures drawn from the start-angle stream |
| o29 | model.py | in-view table uses the last station's counts |
| o33, o35, o36, o38 | details.py | pass list not limited to 24 h; not sorted; cut flag inverted; set column shows rise time |
| o34, o37, o46 | details.py | "and N more" never shown; wrong plane number in the risk table; hourly average shows the minimum |
| o39, o42, o45 | schema.py | two stations with one name accepted; outage length zero or negative; outage starting before the window |
| o43, o44 | schema.py | no upper limit on the screening step; default threshold 100 km |

Survivors, core:

| Id | File | Breakage |
|---|---|---|
| c4 | compare.py | no caution when code differs |
| c6, c6b, c7, c8 | compare.py | setting values, paths, metric description, run label in the differences heading not escaped |
| c10, c22 | compare.py | range bars not on one axis; median drawn at p10 |
| c11, c12, c13 | compare.py | worst column shows the median; p10 and p90 swapped on the page / in the text |
| c24, c25 | compare.py | change computed from the mean, text / page |
| c17, c18 | compare.py | scenario hash column shows another hash; runs column shows the seed |
| c14 | cli.py | unwritable compare page becomes an internal error |
| c15 | compare.py | unreadable stored files not refused (hard to reach) |
| t2, t4, t5, t6 | tables.py | column names not escaped; title, column names, column count not checked |
| t3 | tables.py | a 200-character cell refused (limit off by one) |
| t7, t8 | tables.py | empty table not marked; numpy and other real numbers refused |
| t9, m3 | tables.py, montecarlo.py | near-equivalent: run number hard-coded; check error not rewrapped |

Caught: o1 (margin quartered), o19, o20, o21, o22, o28, c1, c2, c3, c9, c16, c23, t10.

Highest value tests to add: a pass in the last step and at the first sample; a compare fixture with real spread (so median, mean, p10, p90, worst differ); markup in a non-baseline name, a setting and a column name; a delay-only run asserting the risk table and the pass list; a TLE fleet failure case with long names.

## Checked and found correct

- **Screen, interior passes.** `probe_screen_random.py`, seeds 1, 2, 3, 11, 12: low orbits, eccentric and deep-space objects against low orbits, co-orbital pairs with slow drift, near head-on pairs, crossing planes, steps 30 and 120 s. 1,321 true passes under the threshold: 0 missed, 0 found twice, 0 extra. Worst error 0.03 m and 2.9 ms. The only closest-distance mismatches were H2.
- **Margin rule.** By argument and by probe: the lower of the two samples around a true minimum is a sampled low point and lies within escape speed x step of it. A quartered margin is caught by the existing tests.
- **`found[0]`.** The lowest sample over all pairs always passes the candidate rule (ties resolve to the last sample), so the list is never empty once a pair exists. `_refuse_if_no_pairs` guards the rest.
- **Refinement.** Parabola formulas are right; the grids stay aligned to the window start so clipping only produces repeated edge times; `even` then switches the fit off; `lexsort` sorts by distance first.
- **Walker numbering.** The catalog filter is skipped for a Walker constellation, so a catalog object numbered 5 stays (`probe_misc.py`). Alpha-5 numbers parse and stay distinct (A0001 gives 100001, B0001 gives 110001).
- **Failures.** The failure draw uses its own stream; start angles and the failed set are the same whichever is drawn first (`probe_streams.py`). `fail-01` and `fail-05` give identical runs. A station outage leaves the four grid measures unchanged.
- **Delay.** A delay exactly at a sample time counts as launched (`>=`). delay-180 longest gap is never below delay-030.
- **Day sampling.** Windows of 2.5 and 0.5 days and a step that does not divide a day give sane blocks; "days" is samples x step (1.50006 for a 7 s step, harmless).
- **Tables.** numpy float and int accepted and stored as plain numbers; numpy bool, Decimal, nested lists refused; zero rows render "No rows."; titles, columns and cells are escaped on the report.
- **Compare.** Hostile markup in both scenario names, a station name and an assumption: the page contains only the tags the code writes. Baseline median 0 prints no percent. Lists of different length flatten correctly. Different models and edited files are refused.

Not covered: `store.read_run` beyond its use by compare, `scripts/risk_report.sh` (not run, it writes into the repo), `scripts/mutate.py` logic, README above line 100, whether tables can differ between identical runs on another platform, TLE accuracy figures (no data offline).

Snapshot integrity: every file in the snapshot has inode change time 10:25:03 and no directory changed after that, so nothing was written to it during the review. My first before/after hash used an unsorted file list and is not stable between calls, so I do not rely on it. Sorted hash at the end: `find . -type f -not -name '*.pyc' | sort | xargs shasum | shasum` gives `d610ae038f0fc0b30ebb59e38a48457da2a297cd`.

## Unresolved questions

1. Is the half-open window meant to leave the last step unsearched, or should the screen sample one point at the window end?
2. Should the catalog filter exist at all for objects that are not byte-identical element sets? Dropping by number alone is the risk in H1.
3. For the risk set, do you want the outage scaled to the year, or the row relabelled as "per simulated day, outage on 1 of 13"?
4. Should an outage or delay that touches no simulated time be an error or a report warning?
5. Is `closest_approach_km` meant to be `better: higher`? It drives the "better" wording in compare.
6. What accuracy source backs "about a kilometre at the element date"? It needs a citation or softer wording, and the 14-day default needs a reason.
7. `approaches_under_threshold` counts wobble minima and edge samples. Is that the measure you want in the README sentence that quotes it?

Residual: TLE accuracy claim unverified offline; candidate-limit refusal read from code only; agent memory not updated because writes inside the repo were limited to this file.
