# simcore: re-review of the Phase 3 findings and of what is new since

Reviewer: code-reviewer, 2026-12-02. Read-only on the live tree at commit 39ce9d9 (working tree clean). Nothing fixed or committed; this file is the only write inside the repository.

## Scope and method

- Earlier review: `plans/reports/code-reviewer-261202-1045-phase3-risk-compare.md`. Its probe scripts were copied to `<probes>/old/`, pointed at the live tree, and adjusted only where a signature changed (`closest_approaches` gained `end_seconds`) or where a refusal now stops the script.
- New code read: `orbital/src/simorbital/{coverage,frames,fetch,cli,view,details,model,approach_model,constellation,risk}.py`, `viewer.html`, `LIMITATIONS.md`, the README sections on limits and checks.
- `<probes>` is `<scratch>/review2-probes/`. Run with
  `cd <repo> && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B <probes>/NAME.py`
- New probes: `s1_inview.py`, `s1b_inview.py`, `s2_fetch.py` (loopback server only), `s3_view.py`, `domstub.js` (runs the viewer script under node with a stand-in DOM), `mut_orb.py` (25 mutants on a scratch copy, since deleted).
- Baseline: core 232 passed, orbital 112 passed. SHA-256 of every source, test, example and script file is the same before and after (`<probes>/hash-before.txt`, `hash-after.txt`).
- I could not run a browser. The viewer script was parsed (`node --check`) and executed in node against a minimal DOM stub: every frame drawn, zoom changed, play and drag fired. That shows no exception and no non-finite canvas coordinate; it does not show what the page looks like.

## Earlier findings

| Id | Status | Evidence |
|---|---|---|
| H1 catalog object dropped by number | FIXED | `old/probe_model2.py` P12: with the shared number 00000 the stranger is now listed, `closest_approach_km 2.329, pairs_under_threshold 1, approaches 8`, identical to the renumbered case. `approach_model.py:34-37` compares the whole element set |
| H2 last step never searched | FIXED | `old/probe_screen_edges.py` A: all four windows now give 17.901 km at 8452.94 s and 3 passes under 50 km (was 21.665 km, 2 passes) |
| H3 failure study with ordinary names fails in run 0 | FIXED | `old/probe_model2.py` P1 and P1b: `validate` 0, `run` 0 for 14 dead of 40 with 14-character names and for 12 dead with 15-character names. `details.py:40` now cuts the cell |
| H4 outage row about 28 times too large | FIXED | An outage with `sample_every_days` is refused at load (`schema.py:104`), the `risk/outage.yaml` case is gone, and the README shows a one-day pair. Rerun of `pnw-walker.yaml` and `pnw-walker-outage.yaml`: contact 800.8 to 400.2, longest wait 9 to 722.8. README line 139 says 400.3: the last digit is off by one |
| M1 outage that cannot bite | FIXED | `old/probe_model.py` P5: start after the window is refused at `validate` (exit 2); any outage with day sampling is refused |
| M2 `validate` passes, every run fails | PARTLY | Decay inside the window: `validate` now exits 2 for both models (P3, P13). Long station name: refused by the schema. H3 fixed. Still only at run time: more than 200,000 candidates (README line 259-260 now says so; not probed). The decay check has no test: see N4 |
| M3 `check` refuses what `run` accepts | FIXED | P4: 50 satellites, 1 s step, 10 percent failed: `validate` 0 and the run completes. `model.py:68-69` counts survivors in both places |
| M4 same object twice gives 0 km | FIXED | P11: exit 2, "lists the same element set twice (X and X (later set))" |
| M5 "the N closest passes" | FIXED by wording | Behaviour unchanged (`old/probe_screen_table_rank.py` still omits the 1,100.1 km pass at 911 s). The title is now "Closest passes, nearest first (N of the M near enough to be refined)" and README line 159 matches. Rows under the threshold remain complete |
| M6 compare silent on a changed input file | FIXED | `old/probe_core.py` C1: caution "read a different input file 'others' from the baseline's"; the page no longer says the scenario files are the same |
| M8 contact minutes above 1,440 | FIXED | P7: 864 s window, 600 s step now gives 1440.0 (was 2000.0) |
| M9 pass list drops the late plane | FIXED | P9: the list now holds `P1-S1` and `P2-S1`, 25 rows |

Not in the list I was given but seen while rerunning: L1 fixed (no half case rounds down), L2 fixed (exit 2), L6 fixed (same folder twice refused), L3: 10^5000 is now refused at the table check; a lone surrogate is refused in `old/probe_core2.py`, while `old/probe_core.py` T1 prints it as accepted for an escaped form of the text, so I leave the surrogate half as not re-verified. M10 is unchanged in behaviour and is now stated in the README (lines 172-175) and LIMITATIONS (53-54).

No fix broke another probe: the random screen cases in `probe_screen_edges.py` C still list every true closest pass (0 missing in 6 trials), and both suites pass.

## New findings

### High

None.

### Medium

#### N1. Times labelled UTC are in the window's own offset

- Where: `view.py:124-126` with `viewer.html:209` (`... + " UTC"`), `details.py:106-107` ("Rise (UTC)", "Set (UTC)"), `approach_model.py:114` ("Time (UTC)"). `core/src/simcore/schema.py:43-47` keeps `window.start` in the offset it was written with.
- Input: `window.start: 2027-03-01T00:00:00-08:00`.
- Got: viewer `frame_times[0]` is `2027-03-01 00:00` and the page prints "2027-03-01 00:00 UTC". The report's pass table, column "Rise (UTC)", first row `2027-03-01 00:28:17`. Both are eight hours off UTC. The element-age table on the same report prints true UTC (`epoch_of`), so two tables on one page disagree.
- Should: convert with `.astimezone(UTC)` before formatting, in all three places.
- The pass table predates this round; the viewer clock is new. The approach table is read from the code, same pattern, not probed.
- Probe: `s3_view.py`, line "window.start 00:00-08:00".

#### N2. `fetch-tle`: stack traces, redirects outside the stated rule, and a short download saved as complete

- Where: `fetch.py:37-48`, `cli.py:37-47`.
- Uncaught, so the command dies with a trace instead of exit 2:
  - `https://example.invalid:abc/x` gives `http.client.InvalidURL: nonnumeric port`.
  - a URL with a space gives `InvalidURL: URL can't contain control characters`.
  - `https://[bad/x` gives `ValueError: Invalid IPv6 URL` from `urlsplit` (line 37, outside any `try`).
  - a server that answers with something that is not HTTP gives `http.client.BadStatusLine`.
  `http.client.HTTPException` is not an `OSError`. Catch it, and `ValueError` round `urlsplit`.
- Redirects are followed by urllib's default handler and the target is not checked against the rule on line 39:
  - `http://127.0.0.1:PORT/redir` answering 302 to `http://127.1:PORT/tle` (a host not on `LOCAL_HOSTS`, plain http): fetched and saved, exit 0. The same handler lets an https address redirect to plain http on any host; I could not show that case without a network.
  - 302 to `ftp://127.0.0.1:1/x.tle`: urllib tried the FTP connection ("Connection refused").
  - 302 to `file:///etc/hosts`: refused by urllib itself. Good.
  The source record keeps the address asked for, not the one the bytes came from. Should: a redirect handler that applies the same scheme rule, and record `response.geturl()`.
- A body shorter than its `Content-Length` (5,000 declared, 166 sent, connection closed) is saved with exit 0. `response.read(n)` does not raise for a short body. If the cut falls on a set boundary the file parses and the record's hash describes a partial file. Should: compare the length read with the header when one is present.
- Lower: a token in the query string is written to `source.yaml` (`origin: ...?apikey=SECRET123`) and into error text; only user name and password are refused. An existing `--out` file is overwritten without a word. If `source.yaml` cannot be written the `.tle` is left behind without its record. The 30-second timeout is per socket read, not for the whole transfer.
- Correct: `http` to a non-local host, `ftp`, `file` and user-info addresses are refused before any request; `localhost.example.invalid` is not treated as local; the size cap works; an empty or HTML body is refused and nothing is written; the request carries only `User-Agent: simcore-orbital`, `Host`, `Accept-Encoding: identity` and `Connection: close`.
- Probe: `s2_fetch.py`.

#### N3. The README contradicts the code and LIMITATIONS.md on what exists

- README line 253-254: "There is no map, globe or timeline yet, and no web interface." `simorbital view` draws all three (LIMITATIONS line 71-74).
- README line 261-263: "There is no built-in download of TLEs from a public source; fetch the file yourself". `simorbital fetch-tle` exists (LIMITATIONS line 60-63).
- README line 46: "break the code 223 ways". `scripts/mutate.py` now holds 99 core rows and 141 orbital rows, 240 in all. I counted rows; I did not run the script, because it rewrites the live tree.
- README line 139: 400.3 against a rerun of 400.2 (see H4 above).
- LIMITATIONS line 74 calls the viewer "a page served on this machine only". Nothing is served: it is a file written to disk and opened from disk.
- The README was not touched in the last commit (`git diff 1b2a246 HEAD --stat`).

#### N4. The decay check added for M2 has no test

- Where: `model.py:72-75`, `approach_model.py:83-84`.
- Replacing either propagation loop with `pass` leaves all 112 orbital tests green (`mut_orb.py`: "coverage check does not propagate", "approach check does not propagate"). `scripts/mutate.py` has no row for either. The fix works today (P3, P13) and nothing will notice if it stops working.

### Low

- **N5. Two runs with different windows are shown on one timeline** when their frame counts match. `view.py:147` compares counts only. Runs starting 2027-01-01 00:00 and 2027-07-01 12:00 were accepted; the clock shows the first run's times for both (`viewer.html:209`). The message promises "different window or step" is refused. Compare start and frame spacing. Probe: `s3_view.py`.
- **N6. The viewer page embeds an absolute path**: `"report":"file:///.../runs/<id>/report.html"` (`view.py:138`), so a page sent to someone else carries the user name and a dead link.
- **N7. The globe does not show a station outage.** `viewer.html:195-198` always fills the station dot; only the map (`:170`) and the status line show it.
- **N8. Viewer and fetch mutants that survive** (`mut_orb.py`, 14 of 25 caught): grid squares ignore the late plane; stations drawn with the grid's mask instead of their own; longitude computed with the axes swapped; viewer not limited to the first day; stride rounded down; size cap not enforced; whole body read whatever its size; the recorded SHA-256 is not the file's; "oldest element date" shows the newest. The picture's geometry is checked only through latitude range and one coverage share.
- **N9. Frame labels drift for steps that do not divide five minutes.** Step 7 s gives a stride of 43 (301 s) with labels truncated to the minute; step 299 s gives 145 frames labelled 00:00, 00:09, 00:19. Harmless, but the comment "one frame every five minutes" (`view.py:34`) is only true for some steps.

## `in_view`: is the rewritten elevation test the same as the old one?

Yes, to rounding, for every mask the schema allows (`ge=0.0, lt=90.0`).

- Argument: elevation and mask both lie in [-90, 90] where sine is increasing, so `elevation >= mask` is `upward / distance >= sin(mask)`. With `sin(mask) >= 0` that holds exactly when `upward >= 0` and `upward^2 >= sin^2(mask) * distance^2`. `upward` is `(sat - site) . up`, the same quantity `elevation_deg` uses, so the site-altitude term is the same in both. Below the horizon `upward < 0` and the first clause rejects it. At mask 0 the test reduces to `upward >= 0`.
- Numbers (`s1b_inview.py`, 200,000 samples for each mask and offset, placed on the cone of the mask and moved off it by a set angle): for masks 0, 5 and 10 degrees the two never disagree, even 1e-13 rad from the boundary. For 45, 80 and 89 degrees they disagree only at 1e-13 rad (32, 554 and 2,932 samples) and never at 1e-10 rad. At 89.999999 degrees both lose precision and disagree with each other and with the truth out to 1e-7 rad; no real study uses such a mask.
- Random geometry away from the boundary, masks 0 to 89.9, site heights -400 to 9,000 m: 0 differing time columns in 2.4 million samples (`s1_inview.py`).
- Only real difference: a satellite exactly at the site, or exactly on the horizon plane, counts as in view at mask 0 in the new test and not in the old one (the old test divides by zero or lands a rounding step below 0). Not reachable by an orbit.
- The expanded form of `distance^2` (`coverage.py:37`) loses about 2e-14 relative precision at 500 km range, which is the source of the 1e-13 rad band.

## Viewer: injection, agreement with the stored run, script

- Injection: a scenario name, station name and assumption containing `</script><script>alert(1)</script><!-- <img src=x onerror=...>` produce a page with exactly one `<script` and one `</script`, no raw `<img`. Every string reaches the DOM through `textContent`; the one `innerHTML` (`viewer.html:92`) is a constant. The report link is a `file://` URI built by `Path.as_uri()`. Run ids come from the stored `run.json`, which `read_run` hash-checks.
- Agreement: `view.py:48-53` reruns run 0 and compares all seven metrics for exact equality before drawing. The redraw uses the same seed, the same `fleet_for_run`, the same failure stream and the same `in_view`, `in_outage` and delay rule as the model. Late plane: first present frame 144 for a 0.5-day delay at 288 frames. Outage 2 h to 5 h: frames 24 to 59, count 0 throughout. Dead satellites are left out and named. A change to an input file that leaves all seven metrics unchanged (names only) would not be caught; not probed.
- Stride: frames are every `stride` model steps from 0, so every frame is a real sample; 288 frames for 60 s and 7 s steps, 144 for 600 s.
- Geocentric latitude for satellites against geodetic latitude for stations and grid points: at most about 0.19 degrees, below one pixel on the world map. The comment is accurate.
- Script: `node --check` passes; under the DOM stub all 288 frames, both zoom levels, play, slider and drag ran with no exception and no non-finite coordinate, for the plain and the hostile page.

## `element_age_table` and the pre-run propagation

- `details.py:121-133`: sorts by age, oldest first, cuts to 200 rows and says so in the title. Epochs are true UTC. An element set dated after the window start gets a negative age, which is correct and unexplained on the report. One mutant that reverses the order is caught; one that flips the sign is caught.
- `check` cost: `simcore validate` on the 500-satellite example takes 1.8 s wall in total. `check` propagates all satellites (including ones a run will mark failed) at the sampled times only, one at a time, so memory is one satellite's positions.
- Correctness: `fleet_for_check` uses a Walker fleet with no random turn. Decay does not depend on the turn, so that is sound. For a TLE fleet the same file and the same age rule are used as in a run.
- Performance claim: `simcore run orbital/examples/perf-500-sats-90-days.yaml` took 39.1 s wall (34.6 s user) for 5 runs here. LIMITATIONS says 39 seconds. Confirmed.

## Checked and found correct

- All twelve listed earlier findings rerun with their original inputs (table above).
- `in_view` against `elevation_deg` (section above).
- Fetch scheme rules, size cap, nothing written on a refused body, request headers.
- Viewer escaping, late-plane and outage flags, frame stride, first-day limit by reading, refusal of a close-approach run (exit 2) and of a folder that is not a run (exit 2).
- LIMITATIONS lines on day sampling, size limits, risk cases and close-approach edges match the code and the probes.

Not covered: `scripts/mutate.py` was not run (it edits the live tree; only its rows were counted); `scripts/risk_report.sh`; the Dockerfile; TLE accuracy figures (no data offline); an https to http redirect over a real network; the look of the viewer in a browser.

## Unresolved questions

1. Should `window.start` be normalised to UTC when a scenario is loaded? That fixes N1 everywhere at once, and it would also change how the factory twin reads shift hours (see that repository's report, H3).
2. For `fetch-tle`, do you want redirects refused outright or followed under the same https rule?
3. Should a URL with a query string be refused, or stored with the query removed?
4. Is the 200,000-candidate limit meant to stay a run-time refusal? For a Walker fleet the count depends on the random turn, so `check` cannot know it exactly.
5. Should the viewer refuse two runs whose windows differ, or show two clocks?
