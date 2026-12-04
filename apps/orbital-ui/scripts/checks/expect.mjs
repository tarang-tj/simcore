// What the page should show, worked out here from the API's own answers and written the way the page writes it.
// The formatting is written a second time on purpose: a check that borrowed the page's code could not catch it.
import { check } from "../browser.mjs";

export const hm = (minutes) => {
  const total = Math.round(minutes);
  return total >= 60 ? `${Math.floor(total / 60)} h ${total % 60} min` : `${total} min`;
};
export const percent = (fraction) => `${(fraction * 100).toFixed(1)}%`;
/** A length of time the way the page writes it: whole days when it is whole days, hours otherwise. */
export const span = (seconds) => {
  const [value, unit] = seconds % 86400 === 0 ? [seconds / 86400, "day"] : [Math.round(seconds / 360) / 10, "hour"];
  return `${value} ${unit}${value === 1 ? "" : "s"}`;
};
export const get = async (base, path) => (await fetch(new URL(path, base))).json();
export const text = (selector) => `(document.querySelector(${JSON.stringify(selector)})?.textContent ?? null)`;
export const FRAMES = `Number(document.querySelector("canvas.scene")?.dataset.frames ?? -1)`;
export const PICTURE = (selector) => `document.querySelector(${JSON.stringify(selector)}).toDataURL()`;

/** The stored runs the page can draw, and the picture of each, straight from the API. */
export async function stored(base) {
  const runs = (await get(base, "/api/runs")).filter((row) => row.viewable);
  const views = {};
  for (const row of runs) views[row.id] = await get(base, `/api/runs/${encodeURIComponent(row.id)}/view`);
  return { runs, views };
}

/** Every figure in the panels equals the API's value for this run at the frame the clock shows. */
export async function figures(run, view, runs, where) {
  const frame = Number(await run(`document.querySelector(".day input").value`));
  const stamp = view.frame_times[frame];
  check((await run(`document.querySelector(".day input").getAttribute("aria-valuetext")`)) === `${stamp} UTC`,
        `${where}: the time control names the stored frame it is on (${stamp} UTC)`);
  check((await run(text(".clock"))) === stamp.slice(11), `${where}: the clock reads ${stamp.slice(11)}`);
  const want = {
    gap: hm(view.summary.longest_gap_minutes),
    coverage: percent(view.summary.grid_coverage_fraction),
    contact: hm(view.summary.station_contact_minutes_per_day),
    seen: `${view.grid_seen[frame]} of ${view.points.length}`,
    up: String(view.sats_up[frame]),
  };
  for (const [name, value] of Object.entries(want)) {
    const shown = await run(text(`[data-figure="${name}"]`));
    check(shown === value, `${where}: the figure "${name}" is the API's value (${value}; the page shows ${shown})`);
  }
  const headline = await run(text(".answer h1 small"));
  check(headline === `the longest gap at any grid point, median of ${view.runs} runs`, `${where}: the headline says it is the median of ${view.runs} runs`);
  const trust = await run(text(".trust"));
  check(trust.includes(`run 0 of ${view.runs}`) && trust.includes(`Seed ${view.seed}`) &&
        trust.includes(view.elements) && trust.includes("approximate") && trust.includes(`${view.assumptions.length} assumption`),
        `${where}: the trust line gives run 0 of ${view.runs}, the seed, the elements and the assumptions, and calls day and night approximate`);
  // both masks, each by name, and why a sight line and a cone can disagree
  const masks = view.stations.map((station) => station.mask_deg), low = Math.min(...masks), high = Math.max(...masks);
  const stationMask = low === high ? `station mask ${low} degrees` : `station masks ${low} to ${high} degrees`;
  check(trust.includes(`grid mask ${view.mask_deg} degrees, ${stationMask}`), `${where}: the trust line names both masks (grid mask ${view.mask_deg} degrees, ${stationMask})`);
  const why = await run(text('[data-trust="masks"]'));
  check(low < view.mask_deg ? why !== null && why.includes("A sight line can reach a satellite whose cone does not cover the station") : !(why ?? "").includes("sight line can reach"),
        `${where}: the trust line ${low < view.mask_deg ? "explains why a sight line can reach a satellite whose cone does not cover the station" : "does not claim the station sees lower than the grid"}`);
  const legend = await run(text(".legend em"));
  const onStrip = view.stations.length === 1 ? view.stations[0].mask_deg : null; // with several stations the strip shows the one chosen
  check(legend.startsWith("a satellite is above the station mask (") && (onStrip === null || legend === `a satellite is above the station mask (${onStrip} degrees)`), `${where}: the day strip's legend names the station mask (${legend})`);
  // how much of the study the picture covers, and what falls after it
  const picture = await run(text('[data-trust="picture"]'));
  const part = view.shown_seconds < view.study_seconds;
  check(part ? picture.includes(`the first ${span(view.shown_seconds)} of run 0 of ${view.runs}`) && picture.includes(`The study covers ${span(view.study_seconds)}`)
             : picture.includes(`covers the whole study, ${span(view.study_seconds)}`),
        `${where}: the trust line says the picture covers ${part ? `the first ${span(view.shown_seconds)} of a study of ${span(view.study_seconds)}` : `the whole study, ${span(view.study_seconds)}`}`);
  const after = await run(text('[data-trust="not-shown"]'));
  check(view.not_shown.length === 0 ? after === null : after !== null && after.startsWith("Not in the picture: ") && view.not_shown.every((line) => after.includes(line)),
        `${where}: ${view.not_shown.length === 0 ? "nothing is said to be missing from the picture" : `the trust line says what is not in the picture (${view.not_shown.join("; ")})`}`);
  const rows = await run(`[...document.querySelectorAll(".case")].map((li) => [li.dataset.run, li.querySelector("b").textContent, li.classList.contains("base"), li.querySelector("span").textContent])`);
  const medians = Object.fromEntries(runs.map((row) => [row.id, String(Math.round(row.medians.longest_gap_minutes))]));
  const byName = Object.fromEntries(runs.map((row) => [row.id, row.name]));
  check(rows.length === runs.length && rows.every(([id, shown]) => medians[id] === shown),
        `${where}: the comparison lists all ${runs.length} stored coverage runs with the API's median gap for each`);
  check(rows.every(([id, shown, , name]) => name.replace(/ \(on screen\)$/, "") === byName[id] && medians[id] === shown) && new Set(Object.values(medians)).size > 1,
        `${where}: each number in the comparison stands beside the name of the run it belongs to (${rows.map((row) => `${row[1]} for ${row[3].slice(0, 24)}`).join("; ")})`);
  check(rows.filter((row) => row[2]).length === 1 && rows.find((row) => row[2])[0] === view.run_id, `${where}: the comparison marks the run on screen`);
  return frame;
}

/** The box of an element on the page: left, top, width, height. */
export const boxOf = (run, selector) =>
  run(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return { left: r.left, top: r.top, width: r.width, height: r.height }; })()`);

/** A real mouse drag, as a person would make it: from the middle of an element, or from a point given as shares of its box. */
export async function drag(send, run, selector, dx, dy = 0, from = [0.5, 0.5]) {
  const box = await boxOf(run, selector);
  const x = box.left + box.width * from[0], y = box.top + box.height * from[1];
  const at = (type, k, buttons) => send("Input.dispatchMouseEvent", { type, x: x + dx * k, y: y + dy * k, button: "left", buttons, clickCount: 1 });
  await at("mousePressed", 0, 1);
  for (let step = 1; step <= 6; step++) await at("mouseMoved", step / 6, 1);
  await at("mouseReleased", 1, 0);
}

/** A real mouse click on an element, at a point given as shares of its box. */
export async function click(send, run, selector, share = [0.5, 0.5]) {
  await drag(send, run, selector, 0, 0, share);
}

/** A real turn of the mouse wheel over the middle of an element. */
export async function wheel(send, run, selector, deltaY) {
  const box = await boxOf(run, selector);
  await send("Input.dispatchMouseEvent", { type: "mouseWheel", x: box.left + box.width / 2, y: box.top + box.height / 2, deltaX: 0, deltaY });
}

/** A real key press on whatever has the focus. */
export async function press(send, key, code, keyCode) {
  const event = { key, code, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode, text: key === " " ? " " : undefined };
  await send("Input.dispatchKeyEvent", { type: "keyDown", ...event });
  await send("Input.dispatchKeyEvent", { type: "keyUp", ...event });
}
