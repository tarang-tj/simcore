"""The deliberate breakages break-check.py makes, one at a time.

Each entry is (what is broken, [(file under src, exact text, replacement), ...]). The first 21 are the ones
the review of 2026-12-03 made by hand, 17 of which the browser check then let through; the rest cover what
was fixed or added after it, and a few of the first author's proofs that the changed checks must still give.
"""

STAGE, SATS, GROUND, TAGS, RIG = "scene/stage.ts", "scene/sats.ts", "scene/ground.ts", "scene/tags.ts", "scene/rig.ts"
ANSWER, STRIP, COMPARE, HINT = "panels/Answer.tsx", "panels/DayStrip.tsx", "panels/Compare.tsx", "panels/Hint.tsx"
DRAW = "chart-draw.ts"
TICK = "    if (this.playing && !document.hidden) this.raf = requestAnimationFrame(this.tick);\n    this.sync(now);\n"
SYNC = "    clock.sync(now);\n    if (clock.isPlaying()) this.invalidate();\n"
ROLE = 'role={playing ? undefined : "status"}'

REVIEW = [
    ("the scene has no satellites", [(STAGE, "this.scene.add(this.sats.group, this.ground.group);", "this.scene.add(this.ground.group);")]),
    ("no cones and no ground rings", [(SATS, "for (const item of [dots, cones, rings, trails]) {\n    item.frustumCulled", "for (const item of [dots, trails]) {\n    item.frustumCulled")]),
    ("station lines go to the wrong satellite", [(GROUND, "!sats.position(index, f, v)", "!sats.position((index + 7) % view.sats.length, f, v)")]),
    ("station lines start off the Earth", [(GROUND, "homes[k].toArray(linkPositions, lines * 6);", "homes[k].clone().multiplyScalar(1.3).toArray(linkPositions, lines * 6);")]),
    ("station lines go to every satellite", [(GROUND, "for (const index of station.visible[frame] ?? []) {", "for (const index of view.sats.keys()) {")]),
    ("grid posts are all teal", [(GROUND, 'posts.setColorAt(k, point.seen[frame] === "1" ? TEAL : AMBER)', "posts.setColorAt(k, TEAL)")]),
    ("no opening camera move", [(STAGE, "        this.camera.position.copy(ends.far);\n        this.fly = { start: -1, ...ends };", "        this.camera.position.copy(ends.near);")]),
    ("the pixel ratio is not capped", [(RIG, "renderer.setPixelRatio(Math.min(window.devicePixelRatio, MAX_PIXEL_RATIO));", "renderer.setPixelRatio(window.devicePixelRatio);")]),
    ("nothing is released on unmount", [("scene/Globe.tsx", "      made.dispose(); // frees every shape, picture and buffer the scene made\n", "")]),
    ("the day strip ignores the pointer", [("styles.css", ".day input { position: absolute;", ".day input { pointer-events: none; position: absolute;")]),
    ("the clock shows the next frame's time", [(STRIP, 'const stamp = view.frame_times[frame] ?? "";', 'const stamp = view.frame_times[frame + 1] ?? "";')]),
    ("the headline figure is sixty times too big", [(ANSWER, "{hm(summary.longest_gap_minutes)}", "{hm(summary.longest_gap_minutes * 60)}")]),
    ("the comparison shows the next run's number", [(COMPARE, "{rows.map(({ row, gap }) => (", "{rows.map(({ row }, k) => ({ row, gap: rows[(k + 1) % rows.length].gap })).map(({ row, gap }) => (")]),
    ("the comparison shows another figure", [(COMPARE, "gap: row.medians.longest_gap_minutes as number", "gap: row.medians.station_contact_minutes_per_day as number")]),
    ("the flat globe draws land only", [(DRAW, "  g.strokeStyle = RULE;\n  g.stroke();\n", '  g.strokeStyle = RULE;\n  g.stroke();\n  if (kind === "globe") {\n    g.restore();\n    return;\n  }\n')]),
    ("the scene keeps the first run's sky under the second run's name", [("scene/Globe.tsx", "stage.current?.setView(view);", "stage.current?.setView(((window as unknown as { kept?: View }).kept ??= view));")]),
    ("the figures stay on the first run", [("App.tsx", "<Answer view={view} frame", "<Answer view={a.view ?? view} frame")]),
    ("the station tag is never displayed", [(TAGS, 'tag.style.display = shown ? "block" : "none";', 'tag.style.display = "none";')]),
    ("the sun is fixed at 0N 0E", [(STAGE, "at(view.sun.lat[i], view.sun.lon[i], 1, this.earth.sun);", "at(0, 0, 1, this.earth.sun);"), (STAGE, "at(view.sun.lat[j], view.sun.lon[j], 1, this.noon)", "at(0, 0, 1, this.noon)")]),
    ("the wheel does not zoom", [(RIG, "  controls.enablePan = false;\n", "  controls.enablePan = false;\n  controls.enableZoom = false;\n")]),
    ("satellites are frozen at frame 0", [(STAGE, "this.sats?.update(f);", "this.sats?.update(0);")]),
]

FIXES = [
    ("M1 the station mask is given as the grid mask", [("panels/masks.ts", "const low = Math.min(...masks), high = Math.max(...masks);", "const low = view.mask_deg, high = view.mask_deg;")]),
    ("M1 the day strip does not say which mask", [(STRIP, "<em>a satellite is above the station mask ({station.mask_deg} degrees)</em>", "<em>a satellite is above {station.mask_deg} degrees</em>")]),
    ("M1 no word on why a line and a cone can disagree", [(ANSWER, "{masks.why && <span", "{false && <span")]),
    ("M2 the picture is not said to be the first day", [(ANSWER, "const part = view.shown_seconds < view.study_seconds;", "const part = false;")]),
    ("M2 the study is said to be as long as the picture", [(ANSWER, "The study covers ${span(view.study_seconds)}", "The study covers ${span(view.shown_seconds)}")]),
    ("M2 what falls after the day shown is not said", [(ANSWER, "{view.not_shown.length > 0 && <span", "{view.not_shown.length < 0 && <span")]),
    ("M4 nothing is said while a run is read", [("App.tsx", "{a.loading && (", "{a.loading && a.error && (")]),
    ("M4 nothing is said while the second run is read", [("App.tsx", "{b.loading && (", "{b.loading && b.error && (")]),
    ("M4 a run read before is asked for again", [("hooks.ts", "if (!id || seen.has(key)) return;", "if (!id) return;")]),
    ("M5 a browser drawing in software gets the scene", [("scene/webgl.ts", 'return fast && !SOFTWARE.test(renderer) ? "card" : "software";', 'return "card";')]),
    ("M5 no way to try the scene anyway", [(HINT, '  software: "Try the 3D scene anyway",\n', "")]),
    ("M5 the address flag is ignored", [("scene/webgl.ts", '.get("scene") === "3d"', '.get("scene") === "never"')]),
    ("M5 the clock slows when frames are slow", [("clock.ts", "static readonly LONGEST_STEP = 0.5;", "static readonly LONGEST_STEP = 0.1;")]),
    ("L1 the scene is a tick behind the panels, as it was", [("clock.ts", TICK, "    this.sync(now);\n    if (this.playing && !document.hidden) this.raf = requestAnimationFrame(this.tick);\n"), (STAGE, SYNC, "")]),
    ("L1 the scene does not bring the clock up before it draws", [(STAGE, "    clock.sync(now);\n", "")]),
    ("L3 the tag hides before the horizon, as it did", [(TAGS, "const near = camera.position.dot(home) > 1;", "const near = scratch.copy(tagPoints[k]).sub(camera.position).dot(tagPoints[k]) < 0;")]),
    ("L3 the tag never hides", [(TAGS, "const near = camera.position.dot(home) > 1;", "const near = true;")]),
    ("L6 the clock is announced while it plays", [(STRIP, ROLE, 'role="status"')]),
    ("L6 the count is announced while it plays", [(ANSWER, ROLE, 'role="status"')]),
    ("L7 no way back after a lost context", [(HINT, '  lost: "Try the 3D globe again",\n', "")]),
    ("tag: not kept clear of the panel", [(TAGS, "const left = Math.max(Math.min(x + 10, clear[1] - TAG_WIDTH), clear[0]);", "const left = x + 10;")]),
    ("tag: shown for a station under a panel", [(TAGS, "const shown = near && x >= clear[0] && x <= clear[1] && y >= 0 && y <= size.height;", "const shown = near;")]),
    ("tag: a long name on one line", [("styles.css", ".tag { position: absolute; left: 0; top: 0; width: 170px;", ".tag { position: absolute; left: 0; top: 0; white-space: nowrap;")]),
    ("tag: the full long name", [("scene/Globe.tsx", "{shortName(station.name)}:", "{station.name}:")]),
    ("shapes are not released on unmount", [(SATS, "        item.geometry.dispose();\n", "")]),
    ("the Earth pictures are not released on unmount", [("scene/earth.ts", "      dayMap.dispose();\n", "")]),
    ("each satellite is drawn where its neighbour is", [(SATS, "      along(tracks[s], f, dir);\n", "      along(tracks[(s + 1) % n], f, dir);\n")]),
    ("a satellite not launched yet is drawn", [(SATS, "      if (!present(s, f)) {", "      if (false) {")]),
    ("the flat globe draws no satellites", [(DRAW, 'if (sat.present[frame] !== "1") continue;', 'if (sat.present[frame] !== "0") continue;')]),
    ("the flat globe draws no station", [(DRAW, "for (const station of view.stations) {", "for (const station of view.stations.slice(view.stations.length)) {")]),
    ("the flat globe fills every grid point", [(DRAW, 'if (point.seen[frame] === "1") g.fillRect', 'if (point.seen[frame] !== "x") g.fillRect')]),
]

# Proofs the first author gave by hand, made again because the checks around them were rewritten.
EARLIER = [
    ("nothing is drawn", [(STAGE, "    this.rig.composer.render();\n", "")]),
    ("the day strip does not move the clock", [(STRIP, "onChange={(event) => clock.seek(Number(event.target.value))}", "onChange={() => {}}")]),
    ("pause does not hold the clock", [("clock.ts", "    this.playing = false;\n    this.stop();\n", "")]),
    ("the scene never rests", [(STAGE, "    if (clock.isPlaying()) this.invalidate();\n", "    this.invalidate();\n")]),
    ("the play button's label does not change", [(STRIP, 'aria-label={playing ? "Pause the clock" : "Play the clock"}', 'aria-label="Pause the clock"')]),
    ("a lost context is ignored", [(STAGE, "    this.options.onLost();\n  };", "  };")]),
    ("no flat view without WebGL", [(HINT, 'return how === "none" ? "none" :', 'return how === "gone" ? "none" :')]),
    ("the clock starts by itself under reduced motion", [("App.tsx", "if (!still) clock.play();", "clock.play();")]),
    ("the opening move is made under reduced motion", [(STAGE, "else if (this.options.still) this.camera.position.copy(ends.near);", "else if (!this.options) this.camera.position.copy(ends.near);")]),
    ("one run is compared with nothing", [(COMPARE, "{rows.length < 2 ? (", "{rows.length < 1 ? (")]),
    ("the second run cannot be put on screen", [("App.tsx", "const view = showSecond && beside ? beside : a.view;", "const view = a.view;")]),
]

LATER = [
    ("L2 a line follows a leaving satellite to the end of the step", [(GROUND, "if (next && !next.includes(index)) continue;", "void next;")]),
]
# Not here, on purpose: keying the station tags by name instead of position. Tried on 2026-12-03 with a run
# that has two stations of one name; the bundled page still drew both tags and all 287 checks passed, so no
# check can tell the two apart. The check that such a run gets both its tags stays in checks/views.mjs.

BREAKAGES = REVIEW + FIXES + EARLIER + LATER
