# Limitations

What the orbital simulator and the core do not do, how accurate the results are, and where the
data stops. Read this before relying on a number. The factory twin is a separate, private
project with its own limitations file.

## What this is not

- **Not a flight-safety or conjunction-assessment tool, and not a substitute for operational
  screening.** It never reports a collision probability. Do not plan a manoeuvre, or decide
  not to, from its output.
- **Not validated against a flown constellation.** Orbit mechanics are checked against
  published cases. Coverage and risk numbers are checked against hand calculations and slower
  independent code, not against operational data.
- **Not an image-quality, link-budget or data-volume model.** Coverage means line of sight
  above an elevation mask.
- **Not a lifetime model.** No drag on designed orbits, no fuel, no decay, no station keeping.

## Accuracy

| Quantity | How good | Why |
|---|---|---|
| SGP4 positions against the published verification set | Under 1e-8 km over one to two days, five cases | This checks the library and how it is called, not the real sky |
| Positions of real objects from a TLE | Usually quoted as about a kilometre at the element date for a low orbit, growing by a kilometre or more a day; worse for eccentric and high orbits. Not measured here | SGP4 is an analytic model fitted to tracking data |
| A designed (Walker) orbit | About 3 km lower than the altitude asked for (546.8 km for 550 km) | SGP4 reads mean motion in its own convention |
| Durations: coverage share, gaps, contact time | Good to about one `step_seconds` | Time is sampled; a pass shorter than one step can be missed |
| Ground positions | Up to about 0.4 km | UTC is used where UT1 belongs and polar motion is ignored |
| Closest-approach distance | Within metres of what the SGP4 positions give | The search is refined to a fraction of a second; the positions themselves carry the kilometre-scale error above |
| Ranges across runs | 10th to 90th percentile and the worst run seen | "Worst" is the worst of the runs made, not a bound. Under 30 runs the percentiles are rough |

## Sampling, and what it costs

- **Time step.** Everything is computed at sample times `step_seconds` apart.
- **Grid.** Coverage is computed at grid points only. A one-degree grid is about 111 km north
  to south; anything smaller than the spacing can be missed.
- **Day sampling** (`sample_every_days: N`). One whole day in every N is simulated. Nothing
  between sampled days is seen, a gap is measured inside one day, "per day" means per simulated
  day, and station outages are refused because an outage of hours cannot be represented.
- **Size.** A study is refused above 4,000,000 satellite-steps (satellites x time steps) and
  5,000 grid points. 500 satellites over 90 days therefore needs sampling: the shipped check
  (`orbital/examples/perf-500-sats-90-days.yaml`: 9 sampled days, 120-second step, 80 grid
  points) took 39 seconds for 5 runs on an Apple M3 laptop on 2026-12-02. At that step every
  duration is good to about two minutes.

## Risk cases

- **Failures:** the stated share of satellites, rounded to the nearest whole number and never
  fewer than one, picked at random, dead for the whole window. No failures part-way through,
  no clustering in one plane, no partial degradation.
- **Launch delay:** one named Walker plane is absent until the delay has passed. No partial
  deployment and no drift to slots. Not available for a constellation read from a TLE file.
- **Station outage:** the station sees nothing for the stated hours. No degraded service.
- **Close approaches:** a pair still closing at the edge of the window is reported at the
  edge. A pair that stays close has a closest point every orbit and each is counted as a pass.
  Objects in the catalog file are not screened against each other. The example's debris is
  synthetic.

## Data

- **Elements come from a file you supply or fetch.** `simorbital fetch-tle <https URL> --out
  <file>` downloads one from an address you give and records the URL and fetch time; no
  provider is built in and nothing is fetched on its own. The report lists every element set
  read from a file with its date and its age when the window opens.
- **Old elements are refused.** A window more than 14 days from an element date is refused
  unless `max_element_age_days` is raised, and raising it does not make the positions better.
- **No real constellation is shipped.** The TLE path is tested with published verification
  elements and with element sets written by the tests.

## The interface

- **Web interface** (`apps/orbital-ui`, served by `simcore-api`): React and TypeScript over a local
  FastAPI program. It draws one run, or two side by side, on a map and a globe with 1:110m coastlines
  and a shared timeline. It is not hosted, has no accounts, and listens on 127.0.0.1 only.
- It was type-checked, bundled and looked at once in headless Chrome. It has no automated browser
  test, and nobody has clicked through it: dragging the globe, the play button and the second-run
  picker are unverified in a real browser.
- The picture is the first day of run 0 in sampled moments (at most 288 frames). Satellites are drawn
  at the point below them. The coastlines are coarse and carry no borders, cities or imagery.
- The static page from `simorbital view` shows the same data with no server and no coastlines.
- Reports and comparisons are static pages. Nothing loads from outside.

## The core

- **Repeatable on the same platform and Python version.** This was observed, not only expected: the
  Pacific Northwest example gives one results hash on macOS and another in the Linux container,
  because the maths libraries differ in the last digits. `run.json` records the platform and Python.
- **Replay catches accidents, not forgery.** Editing a stored file and `run.json` together is
  not caught. The code hash covers simcore and the model's own package only.
- **One process, one run after another.** No checkpointing: a study that stops loses its runs.
- **One number per metric per run**, plus tables for the first run. No time-series output.
- **The container image was built and its gate passed once** (2026-12-02, Colima, linux/arm64). It has not
  been tried on x86 or on another container runtime, and it runs as root.

## Non-goals

Accounts, hosting, payments, telemetry, real customer data, and any operational or
flight-safety claim.
