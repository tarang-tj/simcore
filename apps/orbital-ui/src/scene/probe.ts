// For the browser checks only: a read-only account of what the scene last wrote to its buffers.
// The page never reads any of this. scripts/checks/drawn.mjs compares it with the API's values, so a scene
// that draws the wrong satellites, lines, colours or sun fails the gate even while the panels are right.
// Everything is read from the buffers when a check asks, so a drawn frame pays nothing for it.
import { Color, type InstancedMesh, type LineSegments, type Object3D, type WebGLRenderer } from "three";

export interface Drawn {
  frame: number; // the stored frame the last drawn picture was made for
  t: number; // the clock time it was made for, in stored frames
  first: number; // camera distance when this scene drew its first picture of a run
  camera: number[]; // where the camera is, in Earth radii
  sun: number[]; // the direction to the sun handed to the Earth's shader
  ratio: number; // the renderer's pixel ratio
  sats: (number[] | null)[]; // where each satellite's point is, null for one not drawn
  cones: number; // how many cones and ground rings have a size
  rings: number;
  posts: Record<string, number>; // how many grid posts carry each colour, by hex colour
  beams: Record<string, number>; // the same for the station beams
  links: number[][]; // each sight line inside the draw range: start x, y, z then end x, y, z
}

export type Probed = HTMLCanvasElement & { drawn?: () => Drawn };

/** True when the object is part of the scene and nothing above it is hidden. */
function inScene(object: Object3D, scene: Object3D): boolean {
  for (let o: Object3D | null = object; o; o = o.parent) {
    if (!o.visible) return false;
    if (o === scene) return true;
  }
  return false;
}

/** Where each instance sits, or null for one scaled to nothing or not in the scene. */
export function instances(mesh: InstancedMesh, scene: Object3D): (number[] | null)[] {
  const m = mesh.instanceMatrix.array, live = inScene(mesh, scene);
  return Array.from({ length: mesh.count }, (_, k) => {
    const o = k * 16;
    return live && (m[o] || m[o + 1] || m[o + 2]) ? [m[o + 12], m[o + 13], m[o + 14]] : null;
  });
}

/** How many instances carry each colour. */
export function colours(mesh: InstancedMesh, scene: Object3D): Record<string, number> {
  const out: Record<string, number> = {}, colour = new Color(), held = mesh.instanceColor;
  if (!held || !inScene(mesh, scene)) return out;
  for (let k = 0; k < mesh.count; k++) {
    const hex = colour.fromArray(held.array, k * 3).getHexString();
    out[hex] = (out[hex] ?? 0) + 1;
  }
  return out;
}

/** The line segments inside the draw range, six numbers each. */
export function segments(lines: LineSegments, scene: Object3D): number[][] {
  const held = lines.geometry.attributes.position, range = lines.geometry.drawRange;
  const count = inScene(lines, scene) ? Math.min(range.count, held.count) / 2 : 0;
  return Array.from({ length: count }, (_, k) => Array.from(held.array.slice(k * 6, k * 6 + 6)));
}

// How many scenes were made and released in this visit, and what the last released one left on the graphics card.
const tally = { made: 0, released: 0, geometries: -1, textures: -1 };
(window as unknown as { orbitalScenes: () => typeof tally }).orbitalScenes = () => ({ ...tally });
export const sceneMade = (): void => void tally.made++;
export function sceneReleased(renderer: WebGLRenderer): void {
  tally.released++;
  tally.geometries = renderer.info.memory.geometries;
  tally.textures = renderer.info.memory.textures;
}
