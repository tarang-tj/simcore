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
- **Speed at other sizes.** `scripts/perf.py` runs that same made-up pattern with different numbers
  of satellites (9 sampled days, 120-second step, 80 grid points, two runs, each case in its own
  process). On the same Apple M3 laptop (macOS 26.5.1, Python 3.12.7) on 2026-12-02:

  | Satellites | Satellite positions in each run | Seconds for two runs | Peak memory (MB) |
  |---|---|---|---|
  | 66 | 427,680 | 2.9 | 100 |
  | 200 | 1,296,000 | 8.5 | 213 |
  | 500 | 3,240,000 | 21.5 | 448 |
  | 600 | 3,888,000 | 25.8 | 525 |
  | 1,000 | 6,480,000 | refused before starting (over the 4,000,000 limit) | |

  One timing each, on one machine, with other programs running; treat them as rough. Time and
  memory grow about in step with the number of positions. Only the coverage model was timed; the
  close-approach model was not.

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
  FastAPI program. It draws one run as a three-dimensional scene (three.js): the Earth with day and
  night, each satellite with the cone of ground that can see it, the study grid as posts, each station
  with lines to the satellites it sees. **Two masks are on screen.** The cones and the posts use the
  grid mask (25 degrees in the stored runs); the station lines and the day strip use the station's
  own mask (10 degrees there). So a line can reach a satellite whose cone does not cover the station.
  The page names both and says this in one line. Beside it are the stored figures, a comparison with the other
  coverage runs in the same runs folder, and the day as a strip. A second run can be put on the same
  clock. It is not hosted, has no accounts, and listens on 127.0.0.1 only.
- The API only reads. It answers only when called as 127.0.0.1 or localhost, so a web page on another
  site that points its own name at this machine is refused; that was tested with forged requests, not
  with a real attack from a browser. A stored report or comparison is sent as a document that can run
  no script, because a run folder may have come from someone else.
- The API recomputes the picture of a run on every request (0.7 seconds for the 24-satellite
  example, about 25 seconds for 600 satellites, by one reviewer's measurement) and keeps nothing. The
  page says "Reading this run" while it waits and keeps the last 8 pictures it read in memory, by run
  id and results hash, so going back to a run in the same visit is immediate; a reload reads again.
- `bash scripts/gate-ui.sh` type-checks it, bundles it, scans its package licenses and drives it in
  headless Chrome (`scripts/browser-check.sh`, 287 checks over four launches). The scene
  publishes what it last wrote to its buffers through a small read-only hook that exists for this
  check (`src/scene/probe.ts`), and the check compares that with the API: which stored frame was
  drawn, every satellite's position, the cones and rings, the colour of every grid post, each sight
  line's station and satellite, the sun, the camera distance and the pixel ratio. It also checks
  every figure on screen against the API, a real click and drag on the day strip, the wheel, the
  opening move by camera distance, the clock's pace when frames are slow, that the picture and the
  panels show the same moment while playing, the station tag at the horizon and beside a panel at
  1440 and 390 pixels, the loading line and the in-memory store of pictures, the flat view pixel by
  pixel for satellites, grid points and the station, the flat default in a browser that draws in
  software, a lost graphics context and the way back, reduced motion, a device pixel ratio of 3,
  that leaving the Globe releases every shape and picture, and a runs folder with one run.
  `apps/orbital-ui/scripts/break-check.py` makes 64 deliberate breakages one at a time in a
  scratch copy and confirms the browser check fails for each; that takes over an hour and is not
  part of the gate. What the hook cannot see: it reads buffers, not pixels, so a material that
  ignored its instance colours, or a shader that ignored the sun it was handed, would pass. Headless
  Chrome draws the scene in software and is asked for it with `?scene=3d`. The check runs in Chrome
  only; no person has used the page by hand, no other browser and no phone has been tried, and no
  screen reader was run. Without Chrome the gate prints SKIP and the page is unverified.
- **Frame rate at 600 satellites** (the largest fleet in the table above), measured 2026-12-03 on one
  machine: a Walker fleet of 24 planes of 25, 80 grid points, one station, clock playing, window
  1440 by 813. Counted as frames the scene reported drawing over three 10 second spells in headless
  Chrome. With the graphics card (Apple M3, Metal): 55 to 60 frames a second at pixel ratio 1 and 52
  to 57 at pixel ratio 2, against a display limit of 60. Drawn in software (SwiftShader, what a
  browser falls back to with no usable graphics card): about 3 frames a second at 600 satellites and
  6 to 8 at 24, which is not usable. So a browser that draws in software is given the flat view
  first, with the reason and a "Try the 3D scene anyway" control; it is recognised by the renderer's
  name (SwiftShader, llvmpipe, a software or basic renderer), which a browser may hide or word
  differently, in which case the scene is shown and "Show the flat view" is the way out. The clock
  keeps real time down to two drawn frames a second and runs slow below that. No other graphics
  card, no phone and no fleet above 600 was measured. The satellites, cones, rings and posts are each
  one instanced draw call. Opening that 600 satellite run took the API about 20 seconds.
- **What the page works out for itself.** Where to draw between two stored frames, the order of the
  comparison rows (by the medians the API sent), how many things a list holds (runs, grid points,
  failed satellites, assumptions, damaged runs) and the lowest and highest station mask named in the
  trust text. Every other figure is the API's. Satellites
  glide along the arc between stored positions; the posts, the station lines, the tags and the
  figures change only when the clock reaches the next stored frame (every five minutes for a one-day
  run), so for a few minutes a post can be teal with no cone over it. A sight line is drawn to a
  satellite the stored frame lists; from the middle of a step on it is dropped if the next stored frame
  no longer lists that satellite, so a line can still lead to a satellite that has just dropped below
  the mask for up to half a step (two and a half minutes on a one-day run), and the tag's count
  changes only at the stored frame. Between the last stored frame and the first, the
  scene holds still and then jumps. The cone is the ground circle on a round Earth from the mean
  orbit radius; the model's own test uses the WGS-84 position of the point.
- **Day and night are approximate.** The sun's position is a low-precision almanac formula (about
  0.01 degrees) with UTC used for UT1. The dark side shows NASA's 2016 city lights and the lit side a
  March 2004 cloud-free composite, neither of which is the weather or the lights of the simulated
  day. There are no clouds, no seasons in the ground cover and no twilight model beyond a soft edge.
  Stars are decoration.
- The comparison panel lists every coverage run in the runs folder, whatever its scenario, so it is a
  fair comparison only when those runs are variations of one study. It shows the median longest gap
  and nothing about spread; "Compare the numbers" has the full table.
- The picture is the first day of run 0 in sampled moments (at most 288 frames), while the figures
  are for the whole study. When the study is longer the page says so, with the study's length, and
  lists a late plane or a station outage that falls after the day shown, in words the API writes.
  It does not list anything else that differs after the first day. The flat views draw satellites at
  the point below them. Their coastlines are coarse and carry no borders, cities or imagery.
- A station's name tag is shown without a closing note in brackets (the panels and the day strip
  carry the full name), wraps at 170 pixels, stops at the edge of a side panel and is hidden while
  its station is under one. Two stations close together can still have tags that overlap each other.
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
