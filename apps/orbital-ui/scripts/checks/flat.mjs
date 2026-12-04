// The flat globe draws the run, not only the land: satellites, grid posts and the station are looked for
// pixel by pixel, at the places the API puts them. The flat globe starts centred on the middle of the grid
// and is 720 by 420 with the Earth's radius at 44% of the height; that projection is written again here.
import { check } from "../browser.mjs";
import { text } from "./expect.mjs";

const RAD = Math.PI / 180, WIDTH = 720, HEIGHT = 420, SCALE = HEIGHT * 0.44;
const INK = [233, 237, 251], TEAL = [94, 230, 200];

function place(lat, lon, centre) {
  const dl = (lon - centre.lon) * RAD, p = lat * RAD, p0 = centre.lat * RAD;
  const facing = Math.sin(p) * Math.sin(p0) + Math.cos(p) * Math.cos(p0) * Math.cos(dl);
  return { x: WIDTH / 2 + SCALE * Math.cos(p) * Math.sin(dl), y: HEIGHT / 2 - SCALE * (Math.cos(p0) * Math.sin(p) - Math.sin(p0) * Math.cos(p) * Math.cos(dl)), facing };
}
const is = (pixel, colour) => pixel.every((v, k) => Math.abs(v - colour[k]) <= 14);

/**
 * Call on a flat globe that has not been turned, with the clock paused. Moves the clock to a frame where the
 * station sees a satellite while no grid point near it does, so the station's mark can be told from the posts.
 */
export async function flatShows({ run, until }, view, where) {
  const lats = view.points.map((p) => p.lat), lons = view.points.map((p) => p.lon);
  const centre = { lat: (Math.min(...lats) + Math.max(...lats)) / 2, lon: (Math.min(...lons) + Math.max(...lons)) / 2 };
  const station = view.stations[0];
  const close = view.points.filter((p) => Math.abs(p.lat - station.lat) < 1.6 && Math.abs(p.lon - station.lon) < 2.4);
  const frame = view.frame_times.findIndex((_, f) => station.count[f] > 0 && close.every((p) => p.seen[f] !== "1") && view.grid_seen[f] >= 12 && view.grid_seen[f] <= view.points.length - 12);
  if (frame < 0) throw new Error("check failed: this run has no frame where the station sees a satellite and the grid around it does not");
  await run(`setControl(document.querySelector(".day input"), "${frame}")`);
  await until(`${text(".clock")} === ${JSON.stringify(view.frame_times[frame].slice(11))} && document.querySelector(".flat canvas").getAttribute("aria-label").includes(${JSON.stringify(view.frame_times[frame])})`, `the flat globe to show frame ${frame}`);
  const spots = [];
  const ask = (kind, lat, lon, dx = 0, dy = 0) => { const at = place(lat, lon, centre); if (at.facing > 0.05) spots.push({ kind, x: Math.floor(at.x + dx), y: Math.floor(at.y + dy) }); };
  view.sats.forEach((sat) => sat.present[frame] === "1" && ask("sat", sat.lat[frame], sat.lon[frame]));
  // Grid squares are three pixels wide and can stand closer than that, so a square is looked at only when the
  // points beside it are in the same state: then its middle is its own colour whatever is drawn over its edge.
  const beside = (p) => view.points.filter((q) => q !== p && Math.abs(q.lat - p.lat) < 1.6 && Math.abs(q.lon - p.lon) < 2.4);
  // A station's mark is twelve pixels across and covers the squares under it, so those are left out too.
  const marks = view.stations.map((item) => place(item.lat, item.lon, centre));
  const covered = (p) => { const at = place(p.lat, p.lon, centre); return marks.some((mark) => Math.abs(mark.x - at.x) < 9 && Math.abs(mark.y - at.y) < 10); };
  view.points.forEach((p) => !covered(p) && beside(p).every((q) => q.seen[frame] === p.seen[frame]) && ask(p.seen[frame] === "1" ? "seen" : "waiting", p.lat, p.lon));
  for (const [dx, dy] of [[0, 2], [-2, 3], [2, 3]]) ask("station", station.lat, station.lon, dx, dy); // inside the filled triangle
  const pixels = await run(`(() => { const g = document.querySelector(".flat canvas").getContext("2d");
    return ${JSON.stringify(spots)}.map((s) => [...g.getImageData(s.x, s.y, 1, 1).data.slice(0, 3)]); })()`);
  const count = (kind, colour) => spots.filter((spot, k) => spot.kind === kind && is(pixels[k], colour)).length;
  const of = (kind) => spots.filter((spot) => spot.kind === kind).length;
  // a trail or a neighbour can cross a mark, so one or two may be covered; a view with none drawn has none at all
  check(of("sat") >= 2 && count("sat", INK) >= of("sat") - 2, `${where}: the flat globe draws the satellites on the near side where the API puts them (${count("sat", INK)} of ${of("sat")} found, frame ${frame})`);
  check(of("seen") >= 3 && of("waiting") >= 3 && count("seen", TEAL) >= of("seen") - 2 && count("waiting", TEAL) === 0,
        `${where}: the flat globe fills the grid points the API says are in view and leaves the waiting ones hollow (${count("seen", TEAL)} of ${of("seen")} filled, ${count("waiting", TEAL)} of ${of("waiting")} waiting points filled; points beside one in the other state or under a station's mark are not looked at)`);
  check(count("station", TEAL) === 3, `${where}: the flat globe draws the station as in contact, filled, while the grid points around it wait (${count("station", TEAL)} of 3 points inside its mark)`);
}
