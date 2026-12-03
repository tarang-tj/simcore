# simcore: fifth review (local API, web interface, browser check, speed table)

Reviewer: code-reviewer, 2026-12-02. Read-only on the live tree at commit edfbd66 plus the uncommitted
work (`scripts/browser-check.sh`, `scripts/perf.py`, `apps/orbital-ui/scripts/browser*.mjs`, the edits to
`scripts/gate-ui.sh`, `api/src/simapi/cli.py`, `README.md`, `LIMITATIONS.md`). Nothing was edited or
committed; this file is the only write inside the repository. No network beyond 127.0.0.1.

## Scope and method

- Read: `api/src/simapi/app.py`, `cli.py`, `api/tests/test_api.py`; `apps/orbital-ui/src/*`,
  `index.html`, `vite.config.ts`, `scripts/licenses.mjs`, `scripts/browser.mjs`,
  `scripts/browser-check.mjs`; `scripts/browser-check.sh`, `scripts/gate-ui.sh`, `scripts/perf.py`;
  `orbital/src/simorbital/view.py` (the API calls it) and the diff of `fetch.py` in commit 47801c2.
- Of the six orbital files named for this round, only `fetch.py` changed after the last reviewed
  commit (c58c44a). `screen.py`, `details.py`, `view.py`, `coverage.py` and `risk.py` are byte for byte
  what the previous review checked, so they were not reviewed again.
- Ran: `bash scripts/gate.sh`, `bash scripts/gate-ui.sh`, `scripts/perf.py`, and the probes below.
- Probes are in `<scratch>/review5/` (the session scratch folder, outside the repository):
  `a1_api.sh` (the API over curl, on three scratch runs plus crafted folders), `harness/a2_ui.mjs`
  (the page in headless Chrome through the repository's own `browser.mjs`), `a3_mut.sh` (the real
  `browser-check.mjs` against a patched copy of the bundle), `a4_fetch.py` (loopback server),
  `harness/h.mjs` (what the harness can see). The scratch runs were deleted afterwards.

## Findings

### Critical

None.

### High

None.

### Medium

#### M1. The API answers under any host name, so a web page can read every stored run (DNS rebinding)

- Where: `api/src/simapi/app.py:41` (no host check anywhere), `api/src/simapi/cli.py:5` ("nothing on
  the network can reach it").
- What is wrong: binding to 127.0.0.1 stops other machines. It does not stop a page in the user's own
  browser. A site whose name is re-pointed at 127.0.0.1 after it loads is, to the browser, the same
  origin as the API, and the API serves it: run list, pictures, reports, comparisons. Cross-origin
  reads without rebinding are blocked (no CORS header is sent, checked), so this is the one way in.
- Reproduction (`a1_api.sh`):
  ```
  --- foreign Host, runs      (curl -H "Host: attacker.example:8871" .../api/runs)
  200 application/json
  [{"id":"20261203T005410Z-help-desk-one-agent-one-day-8046eb67","name":"Help desk, one agent, one day", ...
  --- foreign Host, view      (also with Origin: http://attacker.example:8871)
  200 application/json
  {"name":"Pacific Northwest coverage, station out for 12 hours","run_id":"20261203T005409Z-...
  ```
- Impact: read only. Run folders hold scenario text, results and the absolute path of each input
  file (`run.json`), which the reports show.
- Fix: `app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])` and a
  test that a request with another Host gets 400. Then the sentence in `cli.py` is true.

#### M2. Picking as the first run the one already shown beside it draws the same run twice, with the second picker reading "(nothing)"

- Where: `apps/orbital-ui/src/App.tsx:119` (the first picker sets `first` and leaves `second` alone),
  `:131-132` (the second picker filters out `first`, so its stale value has no option to show),
  `:140-144`, `:179-180`.
- Reproduction (`harness/a2_ui.mjs`, headless Chrome, two coverage runs): choose run B beside run A,
  then choose B in the first picker.
  ```
  second picker shows: (nothing)
  panels: ["Pacific Northwest coverage, Walker 24/4/1 at 550 km","Pacific Northwest coverage, Walker 24/4/1 at 550 km"]
  compare link: /api/compare?run=OTHER&run=OTHER
  opening it: 400 {"detail":"the same run folder was given twice; a run cannot be compared with itself"}
  warnings on the page: 0
  ```
  Both panels also get the same React key (`a.view.run_id`).
- Fix: in the first picker's `onChange`, clear `second` when it equals the new value
  (`setFirst(v); if (v === second) setSecond("")`), and add a browser check for it.

### Low

- **L1. A stored report is sent as it is, from the API's own origin, with no content policy.**
  `app.py:98-104`. `read_run` checks the report against the hash in `run.json`, but both files sit
  in the same folder, so a run folder received from someone else can carry any HTML.
  Reproduction (`a1_api.sh`, a copy of a run with `report.html` replaced and its hash updated):
  `--- report hostile` gives `200 text/html` and the body
  `<!doctype html><script>document.title='SCRIPT RAN on '+location.origin</script><p>hostile</p>`;
  the response has no `Content-Security-Policy`, `X-Content-Type-Options` or frame header. Here the
  API only reads, so the script can do no more than read the other runs. Fix: send
  `Content-Security-Policy: sandbox` (or `default-src 'none'; style-src 'unsafe-inline'; img-src data:`)
  with `/report` and `/compare`.
- **L2. Refusals carry the runs folder path.** `app.py:49-50` passes the error text through, and
  `view.py:46` and the store messages start with the run folder. With `--runs` given as an absolute
  path the page is sent that path:
  `{"detail":"<scratch>/review5/simA/runs/2026...-help-desk-... is a run of reference.single_server_queue; the viewer draws orbital.constellation_coverage runs only"}`.
  The comment at `app.py:94` and the assertion at `test_api.py:125` ("no path on this machine is sent
  to the page") cover the success body only. Fix: build the message from `run_dir.name`, or replace
  the folder with the run id in `refuse`.
- **L3. Two crafted folders give a bare 500 and a stack trace in the server log.** A run whose
  `results.json` is valid JSON with matching hashes but lacks `replications`:
  `--- view hostile2` gives `500 text/plain Internal Server Error` (`KeyError: 'replications'`,
  `view.py:51`). A report that is not UTF-8 with a matching hash: `--- report hostile3` gives 500
  (`UnicodeDecodeError`, `app.py:104`). The run list marks the first one damaged correctly. Fix: catch
  `KeyError, TypeError, ValueError` in `view` and `report` and answer 400 "the stored files could
  not be read as a run", as `/api/compare` already does.
- **L4. The page reports a copied folder under the original's id.** `view.py:120` takes `run_id`
  from `run.json`, not from the folder asked for. A copy named `hostile` answered
  `"run_id":"20261203T005409Z-pacific-northwest-coverage-station-out-f-d0678fc6"`, which the page
  prints as "Run ..." and uses as the panel key (`App.tsx:179-180`). Fix: set
  `data["run_id"] = run_id` in `app.py` beside the report link.
- **L5. The browser harness cannot see `console.error`.** `apps/orbital-ui/scripts/browser.mjs:59-63`
  listens for `Runtime.exceptionThrown` and `Log.entryAdded` only. `harness/h.mjs`:
  ```
  NOT SEEN by the harness: console.error (how React reports duplicate keys and failed renders)
  seen by the harness: uncaught exception -> the page reported errors: /   Error: boom
  seen by the harness: unhandled promise rejection -> the page reported errors: /   Error: rejected
  ```
  Fix: also collect `Runtime.consoleAPICalled` with `type === "error"`.
- **L6. Three checks are weaker than their labels.**
  - `browser-check.mjs:76`: "the comparison link opens the stored comparison" looks for the first 12
    characters of the second run's name. Both example runs start "Pacific Nort", so the check cannot
    tell which runs are in the comparison. Compare on the whole name of each run.
  - `browser-check.mjs:42`: the map is set back to "region" and nothing is checked. A patched bundle
    in which the map stays on the world view once chosen passed all 16 checks
    (`a3_mut.sh "region never restored after world"`: `16 ok; browser check passed`).
  - `browser-check.mjs:76`: `replace("&", "&amp;")` replaces the first ampersand only, and `<` is not
    handled; a run name with either would fail the check for the wrong reason.
- **L7. `scripts/browser-check.sh` never confirms it is talking to its own server.** Line 9 picks a
  port from 8800 to 8899 at random, line 15 starts the API in the background, line 17 waits for
  anything to answer on that port. If another program already holds the port, the new server exits,
  the wait succeeds against the other program, and the page of that other program is checked. Read
  from the script, not run here: UNVERIFIED by a run.
  Nothing can be damaged because this API only reads. Fix: after the wait, `kill -0 "$SERVER"` or
  fail, and compare the ids from `/api/runs` with `ls "$WORK/runs"`.
- **L8. Two messages of `fetch-tle` still print the query string.** The fix in 47801c2 says messages
  show the address without it (`fetch.py:65`). `a4_fetch.py`:
  ```
  LEAKS the query: FetchError: the address must start with https:// (got 'http://127.0.0.1:PORT/a b?apikey=SECRET123')
  LEAKS the query: FetchError: could not fetch http://127.0.0.1:PORT/ab: URL can't contain control characters. '/a\tb?apikey=SECRET123' (found at least '\t')
  clean: FetchError: could not fetch http://127.0.0.1:PORT/missing: Not Found
  ```
  The first is `fetch.py:62` (it prints `url`, and it is the message a person gets for typing `http`
  instead of `https`). The second is the text of the library's own error. Fix: compute `shown` before
  the scheme check and use it there; for the second, drop the library text when it contains
  `parts.query`.
- **L9. Every picture is recomputed on every request, and the run list reads every `results.json`.**
  `app.py:58`, `:91`. Measured: `/view` of the 24-satellite example takes 0.70 s each time (two
  requests, `0.700128s`, `0.703688s`, 132,748 bytes). A 500-satellite run was not requested through
  the API; from the speed table one run of it is about 10 s, so a panel for such a run would take
  about that long on every selection (estimate, not measured). Nothing is wrong with the numbers;
  a small cache keyed on run id and `results_sha256` would remove the wait.
- **L10. README line 13 says the repository holds two Python packages.** `scripts/gate.sh:11` runs
  three (`core`, `orbital`, `api`), and the gate printed 12 PASS lines, four for each.
- **L11. No test covers the host name, the response headers of `/report`, or a 500.** The API tests
  would stay green if M1, L1 and L3 were fixed or made worse.

## Checked and found sound

- `bash scripts/gate.sh`: 12 PASS lines (ruff check, ruff format, mypy, pytest for core, orbital, api).
- `bash scripts/gate-ui.sh`: four lines, all PASS; the last is
  `PASS  ui: browser check (16 checks in headless Chrome)`. The log holds 16 `ok` lines, which matches
  the 16 in README and LIMITATIONS, and each `ok` line is a real `check(...)` with a condition.
- "That check was shown to fail when pause was broken on purpose" (LIMITATIONS): true. With the
  timer no longer cleared in a patched copy of the bundle:
  `pause does not stop the timer => 10 ok; Error: check failed: pausing stops the clock`.
  With the world view disabled everywhere: `8 ok; Error: check failed: switching to the world map redraws it`.
- Run ids: `..`, `%2e%2e`, `..%2f..%2ffile`, `id%2f..%2fid`, `%2e`, `id%00`, `%5c..%5c`, `....//`
  all give 404 on `/view` (curl with `--path-as-is`). `/assets/../index.html` and the encoded form
  give 404. A folder whose `run.json` is a directory is not listed. A run folder whose `report.html`
  is a link to a file outside the runs folder is refused (hash mismatch), so the outside file is not
  sent. A link in place of a run folder is covered by the repository's own test, which passes.
- Other origins: no `Access-Control-*` header on any answer, so a page on another site cannot read a
  reply; `POST` to `/view` is 405; there is no route that changes anything.
- Damaged folders: `results.json` missing and a `run.json` without its fields both give a plain 400,
  and the run list marks them `damaged`.
- The page: all text goes through React; there is no `dangerouslySetInnerHTML` and no `innerHTML`;
  the two links are built by the API or by `encodeURIComponent`. The largest grid the model allows is
  5,000 points, so the `Math.min(...array)` calls in `App.tsx:8` and `Chart.tsx:35-36` cannot overflow
  the argument list.
- Speed table in LIMITATIONS: the position counts are exact (66, 200, 500, 600, 1,000 satellites x
  6,480). A rerun of `scripts/perf.py` on the same kind of machine gave
  `66: 2.9 s, 87 MB`, `200: 8.5 s, 185 MB`, `500: 25.5 s, 381 MB`, `600: 26.8 s, 521 MB`,
  `1000: refused before starting`. Published: 2.9/100, 8.5/213, 21.5/448, 25.8/525. Times agree within
  20 percent and memory within 15 percent, which the "one timing each ... treat them as rough"
  sentence covers. The limit quoted (4,000,000) is `MAX_SATELLITE_STEPS` in `model.py:23`.
- License scan: `node scripts/licenses.mjs` prints 31 packages (MIT 22, ISC 6, Apache-2.0 2,
  BSD-3-Clause 1), all on the list. An object-form or missing license is treated as not permissive,
  which errs the safe way.
- `fetch.py` after 47801c2, by reading: a Content-Length that is not plain ASCII digits or is longer
  than 12 characters no longer reaches `int()`; the record's `origin` is the final address with the
  query removed and a note when a redirect happened. One redirect case ran in `a4_fetch.py` and its
  message was clean.
- `gate-ui.sh` prints SKIP, not PASS, when the browser check exits 2, and the documents say so.

## Not checked

- A real rebinding attack with real DNS, and what current browsers' local-network rules do to it.
  The server side was shown with a forged Host header only.
- Any browser other than Chrome; the page by eye; a narrow window.
- `/view` on a large run through the API (L9 is an estimate).
- `scripts/mutate.py` was not run. Only three patched-bundle mutants of the browser check were run.
- `os.path.relpath` across drives (Windows), carried over from the last review.
- `screen.py`, `details.py`, `view.py`, `coverage.py`, `risk.py`: unchanged since the last review, not
  re-read except `view.py`.
- The container image.

## Unresolved questions

1. Is a run folder received from someone else a case this tool means to handle? L1, L3 and L4 only
   matter if it is.
2. Should `gate-ui.sh` exit nonzero on SKIP when run in a place that is expected to have Chrome?
