import { Vector3 } from "three";

const RAD = Math.PI / 180;

/** Latitude and longitude to a point on a sphere that carries a standard world picture (north is +y, 0E is +x). */
export function at(lat: number, lon: number, r = 1, out = new Vector3()): Vector3 {
  const c = Math.cos(lat * RAD);
  return out.set(r * c * Math.cos(lon * RAD), r * Math.sin(lat * RAD), -r * c * Math.sin(lon * RAD));
}

/** Unit directions for a whole track, three numbers a frame, so the work each drawn frame is one blend. */
export function track(lat: number[], lon: number[]): Float32Array {
  const out = new Float32Array(lat.length * 3);
  const v = new Vector3();
  for (let k = 0; k < lat.length; k++) at(lat[k], lon[k], 1, v).toArray(out, k * 3);
  return out;
}

/**
 * The direction part way between two stored frames, along the arc between them (not a straight line in
 * latitude and longitude). This is the only thing the page works out: where to draw between two stored positions.
 */
export function along(directions: Float32Array, f: number, out: Vector3): Vector3 {
  const last = directions.length / 3 - 1;
  const i = Math.min(Math.max(Math.floor(f), 0), last);
  const j = Math.min(i + 1, last);
  const k = Math.min(Math.max(f - i, 0), 1);
  out.set(
    directions[i * 3] + (directions[j * 3] - directions[i * 3]) * k,
    directions[i * 3 + 1] + (directions[j * 3 + 1] - directions[i * 3 + 1]) * k,
    directions[i * 3 + 2] + (directions[j * 3 + 2] - directions[i * 3 + 2]) * k,
  );
  return out.normalize();
}

/** The middle of the study grid, where the opening move ends and the flat globe starts. */
export function centreOf(points: { lat: number; lon: number }[]): { lat: number; lon: number } {
  let south = 90, north = -90, west = 180, east = -180;
  for (const p of points) {
    south = Math.min(south, p.lat);
    north = Math.max(north, p.lat);
    west = Math.min(west, p.lon);
    east = Math.max(east, p.lon);
  }
  return points.length ? { lat: (south + north) / 2, lon: (west + east) / 2 } : { lat: 0, lon: 0 };
}

/** The two ends of the opening camera move: far out to the south-west, then low over the study region. */
export function opening(points: { lat: number; lon: number }[], far: number, near: number): { far: Vector3; near: Vector3 } {
  const centre = centreOf(points);
  const lat = (offset: number) => Math.max(-80, Math.min(80, centre.lat + offset));
  return { far: at(lat(-40), centre.lon - 28, far), near: at(lat(-21), centre.lon - 7, near) };
}
