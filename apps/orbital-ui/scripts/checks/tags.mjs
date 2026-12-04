// The name tag of each station: shown while the station is on the near side and not under a panel, never
// laid over a panel or cut off by the edge of the scene. Where the station is on screen is worked out here
// from the camera the scene reports and the API's latitude and longitude, not taken from the page.
import { check } from "../browser.mjs";
import { at, dot, DRAWN, project, TAG_HEIGHT } from "./drawn.mjs";
import { drag } from "./expect.mjs";

const RAD = Math.PI / 180;
const TAG_WIDTH = 170; // pixels, as the page's style sheet and scene/tags.ts both have it
const LOOK = `(() => { const box = (e) => { const r = e.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; };
  const canvas = document.querySelector("canvas.scene");
  return { canvas: box(canvas), panels: [...document.querySelectorAll(".panel")].map(box), camera: canvas.drawn().camera,
    tags: [...document.querySelectorAll(".tag")].map((t) => ({ text: t.textContent, shown: getComputedStyle(t).display !== "none", box: box(t) })) }; })()`;
export const short = (name) => name.replace(/\s*\([^)]*\)\s*$/, "") || name;
const state = (station, frame) => (station.out[frame] === "1" ? "out of service" : station.count[frame] > 0 ? `${station.count[frame]} in view` : "waiting");

/** Where things are now: the page's boxes, and for each station whether it is in sight and where it lands. */
export async function look(run, view) {
  const seen = await run(LOOK);
  const { canvas, camera } = seen, width = canvas.right - canvas.left, height = canvas.bottom - canvas.top;
  // the strip of the scene no panel covers, measured again here
  let left = 0, right = width;
  for (const panel of seen.panels) {
    if (panel.bottom <= canvas.top || panel.top >= canvas.bottom || panel.right <= canvas.left || panel.left >= canvas.right) continue;
    if ((panel.left + panel.right) / 2 < (canvas.left + canvas.right) / 2) left = Math.max(left, panel.right - canvas.left);
    else right = Math.min(right, panel.left - canvas.left);
  }
  const stations = view.stations.map((station) => {
    const home = at(station.lat, station.lon), distance = Math.hypot(...camera);
    const [x, y] = project(camera, home.map((v) => v * TAG_HEIGHT), width, height);
    const angle = Math.acos(dot(home, camera) / distance) / RAD; // from the point under the camera to the station
    return { x, y, angle, horizon: Math.acos(1 / distance) / RAD, old: Math.acos(TAG_HEIGHT / distance) / RAD };
  });
  return { ...seen, width, height, left, right, stations, distance: Math.hypot(...camera) };
}

/**
 * Every tag says what the API says, is shown exactly when its station is in sight and clear of the panels,
 * and when shown lies inside the scene and over no panel. Returns what was seen, for the caller to steer by.
 */
export async function tagsPlaced(run, view, where) {
  const frame = Number(await run(`document.querySelector(".day input").value`));
  const seen = await look(run, view);
  check(seen.tags.length === view.stations.length && seen.tags.every((tag, k) => tag.text === `${short(view.stations[k].name)}: ${state(view.stations[k], frame)}`),
        `${where}: each station's tag says what the API says for this frame (${seen.tags.map((tag) => tag.text).join(" | ")})`);
  const margin = 12; // pixels: nearer than this to an edge, either answer is right
  seen.stations.forEach((station, k) => {
    const tag = seen.tags[k], name = short(view.stations[k].name);
    const edges = [station.x - seen.left, seen.right - station.x, station.y, seen.height - station.y];
    const inSight = station.angle < station.horizon, clear = edges.every((gap) => gap > 0);
    if (Math.abs(station.angle - station.horizon) > 0.3 && edges.every((gap) => Math.abs(gap) > margin)) {
      check(tag.shown === (inSight && clear), `${where}: the tag of ${name} is ${inSight && clear ? "shown" : "hidden"} (station ${station.angle.toFixed(1)} degrees from the centre of view, horizon at ${station.horizon.toFixed(1)}, ${Math.round(station.x)} px across a clear strip from ${Math.round(seen.left)} to ${Math.round(seen.right)})`);
    }
    if (!tag.shown) return;
    const over = seen.panels.some((panel) => tag.box.left < panel.right && tag.box.right > panel.left && tag.box.top < panel.bottom && tag.box.bottom > panel.top);
    check(!over && tag.box.left >= seen.canvas.left - 1 && tag.box.right <= seen.canvas.right + 1,
          `${where}: the tag of ${name} lies over no panel and inside the scene (${Math.round(tag.box.left)} to ${Math.round(tag.box.right)} px; the scene is ${Math.round(seen.canvas.left)} to ${Math.round(seen.canvas.right)})`);
    const wide = tag.box.right - tag.box.left; // the scene keeps a box this wide clear of the panels, so the tag must be that box
    check(Math.abs(wide - TAG_WIDTH) < 1, `${where}: the tag of ${name} is a box ${TAG_WIDTH} pixels wide in which a long name wraps (${Math.round(wide)} px)`);
  });
  return seen;
}

/**
 * Turn the Earth with real drags until `good(what is seen)` holds; `aim` says how far off it is, in pixels of
 * drag along x and y. The glide after each drag is waited out. Fails if six drags do not get there.
 */
export async function steer({ run, until, send }, view, good, aim, what) {
  for (let attempt = 0; attempt < 7; attempt++) {
    const seen = await look(run, view);
    if (good(seen)) return seen;
    const [dx, dy] = aim(seen);
    await drag(send, run, "canvas.scene", Math.round(dx), Math.round(dy));
    await until(`document.querySelector("canvas.scene").dataset.idle === "1"`, `the scene to come to rest while ${what}`, 240000);
  }
  throw new Error(`check failed: could not turn the Earth so that ${what}`);
}
export { DRAWN };
