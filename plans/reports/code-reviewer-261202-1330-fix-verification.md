# simcore: check of the fixes for N1 to N5

Reviewer: code-reviewer, 2026-12-02. Read-only on the live tree at commit c58c44a (working tree clean). Nothing edited or committed; this file is the only write inside the repository.

## Scope and method

- Reran the previous review's probes `s2_fetch.py` and `s3_view.py` unchanged against the live tree, then two new ones.
- Read: `orbital/src/simorbital/fetch.py`, the changed parts of `details.py`, `view.py`, `approach_model.py`, `cli.py`, and the README and LIMITATIONS lines the last review named.
- `<probes>` is `<scratch>/review3-probes/`. Run with
  `cd <repo> && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B <probes>/NAME.py`
- Files: `old/s2_fetch.py`, `old/s3_view.py` (the earlier probes), `s4_fetch.py` (loopback server only), `s5_view.py`, `mut_orb3.py` (11 mutants on a scratch copy at `<probes>/orbcopy`; baseline 116 passed), output in `mut_orb3.out`.
- No network beyond 127.0.0.1. No browser.

## The previous findings

| Id | Status | Evidence |
|---|---|---|
| N1 times labelled UTC | FIXED | `old/s3_view.py`: with `window.start: 2027-03-01T00:00:00-08:00` the viewer's first frame is `2027-03-01 08:00` and the pass table's first rise is `08:28:17`. `details.py:30-32` (`utc_text`) is used by the pass table and the approach table. Both mutants that drop the conversion are caught. The approach table was read, not run with an offset |
| N2 fetch: traces, redirects, short download | PARTLY | Fixed: bad port, bracket host, a space, a non-HTTP answer all exit 2; a redirect to `http://127.1` or `ftp://` is refused before any second request; a body shorter than its Content-Length is refused ("stopped early (152 of 5,000 bytes)"); the query string is left out of `origin`. Still open: see M1 and L1 to L3 below |
| N3 README against the code | PARTLY | README no longer says there is no map or no download; it says 247 breakages and `scripts/mutate.py` holds 135 + 112 = 247 rows (counted, not run); the outage numbers now read 800.75 to 400.25. LIMITATIONS line 74 still calls the viewer "a page served on this machine only"; nothing is served |
| N4 decay check has no test | PARTLY | "coverage check does not propagate" is now caught (`test_an_object_that_comes_down_in_the_window_is_refused_by_validate`). "approach check does not propagate" (`approach_model.py:84`) still survives all 116 tests |
| N5 two windows on one timeline | FIXED, untested | Jan 1 against Jul 1 is refused. The check compares the frame labels (`view.py:150`). Replacing it with the old length-only comparison leaves all tests green |

Also seen: N6 (absolute path in the page) is fixed. The link is relative, resolves from a page beside the runs, in a sub folder and outside the tree, and no absolute path or user name is in the page (`s5_view.py`). A mutant that restores the absolute path is caught.

## New findings

### High

None.

### Medium

#### M1. A Content-Length the server chooses can crash `fetch-tle` with a stack trace

- Where: `fetch.py:79-80`. The check is outside the `try`, and `str.isdigit()` is true for characters `int()` rejects and for more than 4,300 digits.
- Input: a server that answers `Content-Length: ²` (byte 0xB2), or `Content-Length:` followed by 5,000 nines, with a valid TLE body.
- Got: uncaught `ValueError: invalid literal for int() with base 10: '²'` and `ValueError: Exceeds the limit (4300 digits)`. The command dies with a trace; nothing is written.
- Should: exit 2 with a plain message. `expected.isascii() and expected.isdigit() and len(expected) < 19`, or wrap the comparison.
- This is damage from the fix: the line is new.
- Probe: `s4_fetch.py`, first two lines.

### Low

- **L1. The record names the address asked for, not where the bytes came from.** `/redir-rel?apikey=...` answering 302 to `/tle?token=FROMREDIRECT`: saved, exit 0, `origin: http://127.0.0.1:PORT/redir-rel`. The note says a query string was dropped; it does not say a redirect happened. `response.geturl()` (query removed) would say it. `fetch.py:89`.
- **L2. A key in the query string is still printed in error text.** `/html?apikey=SECRET123`: "error: http://127.0.0.1:PORT/html?apikey=SECRET123, line 1: ..."; a 404 and the size and short-download messages print the full address too (`fetch.py:75, 78, 80, 85`). Only the record is cleaned. A key in the path is recorded as part of the address, which cannot be helped; the README sentence on line 200 covers the query string only.
- **L3. `Content-Length: +N` skips the short-download check.** `"+202".isdigit()` is false, `http.client` accepts the value, and a body 50 bytes shorter is saved with exit 0. An odd header; noted for completeness.
- **L4. Timeline equality is to the minute.** Two runs starting 20 seconds apart are accepted on one timeline because the labels are cut to the minute (`view.py:127, 150`). Harmless at this scale. Runs with steps of 60 and 30 seconds and the same start are accepted too, which is right: the frames are the same instants.
- **L5. `os.path.relpath` across drives.** On Windows it raises `ValueError` when the page and the run are on different drives, and `view.py:155` does not catch it. UNVERIFIED: read from the code, this machine has no drives.
- **L6. Tests.** Besides N4 and N5 above, "only OSError caught" survives (no test sends a non-HTTP answer through the blanket `except`), and "bad port not caught early" survives because the later `http.client` error is caught anyway (near-equivalent).
- Unchanged from the last review and still true: an existing `--out` file is overwritten without a word; if `source.yaml` cannot be written the `.tle` stays behind without its record.

## Checked and found correct

- Redirect rule: a local http address may redirect to `http://localhost` by name (followed), to https (tried), not to `127.1`, `ftp://` or an address with user info (name lookup fails, exit 2); `file://` is refused by urllib; a redirect loop exits 2 after five requests.
- Query and fragment: `?apikey=...#frag=...` records `origin` with neither; a fragment alone is never sent and never recorded. User name or password in the address is refused before any request.
- Port: `:0` and `:99999` exit 2. Upper-case `LOCALHOST` is treated as local. A tab in the address exits 2; a trailing newline is stripped by `urlsplit` and the fetch proceeds.
- A gzip body is refused as not plain text; CRLF line ends parse; a missing output folder exits 2.
- A declared length shorter than the body: `http.client` stops at the declared length; a cut inside an element set is refused by the parser, a cut on a set boundary saves the first set. That is the protocol, not a bug.
- Viewer link with spaces, `#` and `?` in the folder name is percent-quoted; a relative `--out` works from another working folder.
- The same instant written `-08:00` and `Z` is accepted as one timeline.

Not covered: an https to http redirect over a real network; the approach table with an offset start; the look of the viewer in a browser; `scripts/mutate.py` was not run.

## Unresolved questions

1. Should the source record carry the final address after redirects?
2. Should error text strip the query string as the record does?
3. Is the "served on this machine" sentence in LIMITATIONS meant to stay?
