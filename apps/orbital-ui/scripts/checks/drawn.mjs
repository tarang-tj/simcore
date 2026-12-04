// What the scene drew against what the API says. The scene publishes what it last wrote to its buffers
// (src/scene/probe.ts); here the same things are worked out a second time from the API's answer, with the
// geometry written again on purpose, and the two are compared. A check that borrowed the page's code
// could not catch the page drawing the wrong thing.
import { check } from "../browser.mjs";

const RAD = Math.PI / 180;
const TEAL = "5ee6c8", AMBER = "ffb547", DIM = "8e99c4"; // the design tokens for in view, waiting and out of service
export const DRAWN = `document.querySelector("canvas.scene").drawn()`;
export const FOV = 38; // the scene camera's vertical field of view, in degrees
export const TAG_HEIGHT = 1.17; // a name tag is anchored this many Earth radii from the centre

/** Latitude and longitude to a point: north is +y, 0E is +x, east is -z. */
export const at = (lat, lon, r = 1) => [r * Math.cos(lat * RAD) * Math.cos(lon * RAD), r * Math.sin(lat * RAD), -r * Math.cos(lat * RAD) * Math.sin(lon * RAD)];
export const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const apart = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const unit = (a) => a.map((v) => v / Math.hypot(...a));
/** Part way from one unit direction to the next, along the arc: the only thing the page is allowed to work out. */
const between = (a, b, k) => unit(a.map((v, n) => v + (b[n] - v) * k));

/** Where the API puts satellite `index` at clock time t, or null when it does not exist then. */
function satelliteAt(view, index, t) {
  const sat = view.sats[index], last = view.frame_times.length - 1;
  const i = Math.min(Math.max(Math.floor(t), 0), last), j = Math.min(i + 1, last);
  if (sat.present[i] !== "1") return null;
  return between(at(sat.lat[i], sat.lon[i]), at(sat.lat[j], sat.lon[j]), Math.min(Math.max(t - i, 0), 1)).map((v) => v * sat.height);
}

/** Where a point lands on a canvas of this size, for a camera at `camera` looking at the Earth's centre. */
export function project(camera, point, width, height) {
  const forward = unit(camera.map((v) => -v));
  const right = unit([-forward[2], 0, forward[0]]);
  const up = [right[1] * forward[2] - right[2] * forward[1], right[2] * forward[0] - right[0] * forward[2], right[0] * forward[1] - right[1] * forward[0]];
  const p = point.map((v, n) => v - camera[n]), depth = dot(p, forward), half = Math.tan((FOV * RAD) / 2);
  return [((dot(p, right) / (depth * half * (width / height)) + 1) / 2) * width, ((1 - dot(p, up) / (depth * half)) / 2) * height];
}

/**
 * The picture the scene last drew is the API's picture of this run at the moment the clock shows:
 * the same satellites in the same places, their cones and rings, the grid posts in the API's colours,
 * a sight line from each station to exactly the satellites the API lists, and the API's sun.
 */
export async function sceneShows(run, view, where) {
  const frame = Number(await run(`document.querySelector(".day input").value`));
  const d = await run(DRAWN);
  check(d.frame === frame, `${where}: the scene drew stored frame ${frame}, the one the clock shows (it drew ${d.frame})`);
  const wanted = view.sats.map((_, index) => satelliteAt(view, index, d.t));
  const placed = d.sats.length === wanted.length && wanted.every((want, s) => (want === null ? d.sats[s] === null : d.sats[s] !== null && apart(want, d.sats[s]) < 1e-4));
  const up = d.sats.filter(Boolean).length;
  check(placed && up === view.sats_up[frame], `${where}: the scene draws the ${view.sats_up[frame]} satellites the API says are in orbit, each where the API puts it (it draws ${up} of ${d.sats.length})`);
  check(d.cones === view.sats_up[frame] && d.rings === view.sats_up[frame], `${where}: every drawn satellite has its cone and its ground ring (${d.cones} cones, ${d.rings} rings)`);
  const seen = view.grid_seen[frame], waiting = view.points.length - seen;
  check((d.posts[TEAL] ?? 0) === seen && (d.posts[AMBER] ?? 0) === waiting && Object.keys(d.posts).every((hex) => hex === TEAL || hex === AMBER),
        `${where}: ${seen} grid posts are teal and ${waiting} amber, as the API counts them (the scene has ${JSON.stringify(d.posts)})`);
  const beams = {};
  for (const station of view.stations) {
    const hex = station.out[frame] === "1" ? DIM : station.count[frame] > 0 ? TEAL : AMBER;
    beams[hex] = (beams[hex] ?? 0) + 1;
  }
  check(JSON.stringify(Object.entries(beams).sort()) === JSON.stringify(Object.entries(d.beams).sort()), `${where}: each station's beam has the colour of its state in the API (${JSON.stringify(d.beams)})`);

  // the sight lines: every one starts at a station and ends at a satellite, and the pairs are the API's
  const homes = view.stations.map((station) => at(station.lat, station.lon));
  const pairs = d.links.map((line) => {
    const station = homes.findIndex((home) => apart(home, line.slice(0, 3)) < 1e-4);
    const satellite = wanted.findIndex((want) => want !== null && apart(want, line.slice(3)) < 1e-4);
    return `${station}>${satellite}`;
  });
  // from the middle of a step on, a satellite the next stored frame no longer lists has lost its line
  const next = d.t - frame >= 0.5 ? frame + 1 : frame;
  const listed = view.stations.flatMap((station, k) =>
    station.visible[frame].filter((index) => (station.visible[next] ?? station.visible[frame]).includes(index)).map((index) => `${k}>${index}`));
  check(pairs.every((pair) => !pair.includes("-1")), `${where}: every sight line starts at a station and ends at a satellite (${pairs.join(" ") || "no lines"})`);
  check(JSON.stringify([...pairs].sort()) === JSON.stringify([...listed].sort()), `${where}: the sight lines join each station to exactly the satellites the API lists for it (${listed.join(" ") || "none"}; the scene has ${pairs.join(" ") || "none"})`);

  const i = frame, j = Math.min(i + 1, view.sun.lat.length - 1);
  const sun = between(at(view.sun.lat[i], view.sun.lon[i]), at(view.sun.lat[j], view.sun.lon[j]), Math.min(Math.max(d.t - i, 0), 1));
  check(apart(sun, d.sun) < 1e-4, `${where}: day and night are lit from the API's sun (${view.sun.lat[i]} N, ${view.sun.lon[i]} E)`);
  return d;
}
