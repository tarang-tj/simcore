import {
  BoxGeometry, BufferAttribute, BufferGeometry, Color, CylinderGeometry, Group, InstancedMesh, LineBasicMaterial,
  LineSegments, Matrix4, MeshBasicMaterial, type Object3D, Quaternion, Vector3,
} from "three";
import type { View } from "../api";
import { at } from "./geo";
import { colours, segments } from "./probe";
import type { Sats } from "./sats";

const UP = new Vector3(0, 1, 0);
const ONE = new Vector3(1, 1, 1);
const TEAL = new Color(0x5ee6c8);
const AMBER = new Color(0xffb547);
const DIM = new Color(0x8e99c4);

export interface Ground {
  group: Group;
  /** Where each station stands on the unit sphere, and where its name tag belongs, a little above its beam. */
  homes: Vector3[];
  tagPoints: Vector3[];
  update(f: number): void;
  /** For the browser checks (probe.ts): post and beam colours and the sight lines, read from the buffers. */
  drawn(scene: Object3D): { posts: Record<string, number>; beams: Record<string, number>; links: number[][] };
  dispose(): void;
}

/**
 * What stands on the ground: the study grid as short posts (teal while a satellite is above the point, amber
 * while it waits) and each station as a beam with a line to every satellite the stored run says it sees.
 */
export function makeGround(view: View, sats: Sats): Ground {
  const matrix = new Matrix4(), turn = new Quaternion(), v = new Vector3();
  const posts = new InstancedMesh(new BoxGeometry(0.005, 0.02, 0.005), new MeshBasicMaterial(), view.points.length);
  view.points.forEach((point, k) => {
    at(point.lat, point.lon, 1.01, v);
    posts.setMatrixAt(k, matrix.compose(v, turn.setFromUnitVectors(UP, v.clone().normalize()), ONE));
    posts.setColorAt(k, AMBER);
  });
  const homes = view.stations.map((station) => at(station.lat, station.lon));
  const beams = new InstancedMesh(new CylinderGeometry(0.0022, 0.0022, 0.16, 8), new MeshBasicMaterial(), homes.length);
  homes.forEach((home, k) => {
    beams.setMatrixAt(k, matrix.compose(v.copy(home).multiplyScalar(1.08), turn.setFromUnitVectors(UP, home), ONE));
    beams.setColorAt(k, AMBER);
  });
  // Room for the busiest frame: every line any station draws at once.
  let most = 0;
  for (let f = 0; f < view.frame_times.length; f++) {
    most = Math.max(most, view.stations.reduce((sum, station) => sum + station.visible[f].length, 0));
  }
  const linkPositions = new Float32Array(Math.max(most, 1) * 6);
  const linkGeometry = new BufferGeometry();
  linkGeometry.setAttribute("position", new BufferAttribute(linkPositions, 3));
  const links = new LineSegments(linkGeometry, new LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.9 }));
  const group = new Group();
  for (const item of [posts, beams, links]) {
    item.frustumCulled = false;
    group.add(item);
  }
  let coloured = -1;

  function update(f: number): void {
    const frame = Math.min(Math.max(Math.floor(f), 0), view.frame_times.length - 1);
    if (frame !== coloured) {
      // colours follow the stored frame, so they change only when the clock reaches the next one
      view.points.forEach((point, k) => posts.setColorAt(k, point.seen[frame] === "1" ? TEAL : AMBER));
      view.stations.forEach((station, k) =>
        beams.setColorAt(k, station.out[frame] === "1" ? DIM : station.count[frame] > 0 ? TEAL : AMBER),
      );
      if (posts.instanceColor) posts.instanceColor.needsUpdate = true;
      if (beams.instanceColor) beams.instanceColor.needsUpdate = true;
      coloured = frame;
    }
    let lines = 0;
    // From the middle of a step on, a line to a satellite the next stored frame no longer lists is dropped,
    // so a line does not follow a satellite down under the mask for the whole step.
    const late = f - frame >= 0.5;
    view.stations.forEach((station, k) => {
      // The lines come from the stored lists of satellites in view, never from a test made here.
      const next = late ? station.visible[frame + 1] : undefined;
      for (const index of station.visible[frame] ?? []) {
        if (next && !next.includes(index)) continue;
        if (lines >= most || !sats.position(index, f, v)) continue;
        homes[k].toArray(linkPositions, lines * 6);
        v.toArray(linkPositions, lines * 6 + 3);
        lines++;
      }
    });
    linkGeometry.attributes.position.needsUpdate = true;
    linkGeometry.setDrawRange(0, lines * 2);
  }

  return {
    group,
    homes,
    tagPoints: homes.map((home) => home.clone().multiplyScalar(1.17)),
    update,
    drawn: (scene) => ({ posts: colours(posts, scene), beams: colours(beams, scene), links: segments(links, scene) }),
    dispose() {
      for (const item of [posts, beams, links]) {
        item.geometry.dispose();
        item.material.dispose();
      }
      posts.dispose();
      beams.dispose();
    },
  };
}
