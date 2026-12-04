import {
  AdditiveBlending, BufferAttribute, BufferGeometry, ConeGeometry, DoubleSide, Group, InstancedMesh,
  LineBasicMaterial, LineSegments, Matrix4, MeshBasicMaterial, type Object3D, Quaternion, RingGeometry, SphereGeometry,
  Vector3,
} from "three";
import type { View } from "../api";
import { along, track } from "./geo";
import { instances } from "./probe";

const RAD = Math.PI / 180;
const UP = new Vector3(0, 1, 0);
const ONE = new Vector3(1, 1, 1);
const TEAL = 0x5ee6c8;
const TRAIL = 20; // points in each trail
const TRAIL_STEP = 0.24; // stored frames between them: the trail covers about 24 minutes of a five-minute run
const PRESENT = "1".charCodeAt(0);

export interface Sats {
  group: Group;
  /** Where satellite `index` is at time f, in Earth radii; false when it does not exist then. */
  position(index: number, f: number, out: Vector3): boolean;
  update(f: number): void;
  /** For the browser checks (probe.ts): where each point is and how many cones and rings have a size. */
  drawn(scene: Object3D): { sats: (number[] | null)[]; cones: number; rings: number };
  dispose(): void;
}

/**
 * Every satellite as one instance of four shared shapes: a bright point, the cone of ground it can be seen
 * from, the ring where that cone lands, and a short trail. Instancing keeps 600 satellites to four draw calls.
 */
export function makeSats(view: View): Sats {
  const n = view.sats.length;
  const tracks = view.sats.map((sat) => track(sat.lat, sat.lon));
  const last = Math.max((view.frame_times.length || 1) - 1, 0);
  const present = (index: number, f: number): boolean =>
    view.sats[index].present.charCodeAt(Math.min(Math.max(Math.floor(f), 0), last)) === PRESENT;
  // A crowded sky would add up to a white blur, so the cones, rings and trails fade and the points shrink as the fleet grows.
  const crowd = Math.min(1, Math.sqrt(24 / Math.max(n, 1)));
  const dots = new InstancedMesh(new SphereGeometry(0.011 * (0.55 + 0.45 * crowd), 10, 8), new MeshBasicMaterial({ color: 0xffffff }), n);
  const coneShape = new ConeGeometry(1, 1, 32, 1, true).translate(0, 0.5, 0); // base at the ground, point at y = 1
  const cones = new InstancedMesh(
    coneShape,
    new MeshBasicMaterial({
      color: TEAL, transparent: true, opacity: 0.085 * crowd, side: DoubleSide, depthWrite: false, blending: AdditiveBlending,
    }),
    n,
  );
  const ringShape = new RingGeometry(0.97, 1, 64).rotateX(-Math.PI / 2); // flat on the ground, facing up
  const rings = new InstancedMesh(
    ringShape,
    new MeshBasicMaterial({ color: TEAL, transparent: true, opacity: 0.25 + 0.55 * crowd, side: DoubleSide, depthWrite: false }),
    n,
  );
  const segments = TRAIL - 1;
  const trailPositions = new Float32Array(n * segments * 6);
  const trailColours = new Float32Array(n * segments * 6);
  for (let s = 0; s < n; s++) {
    for (let k = 0; k < segments; k++) {
      const base = (s * segments + k) * 6;
      trailColours.fill((1 - k / TRAIL) * 0.6 * (0.3 + 0.7 * crowd), base, base + 3);
      trailColours.fill((1 - (k + 1) / TRAIL) * 0.6 * (0.3 + 0.7 * crowd), base + 3, base + 6);
    }
  }
  // Trails are tinted toward the page's dim blue so that one passing a station is not taken for a sight line, which is white.
  for (let k = 0; k < trailColours.length; k += 3) {
    trailColours[k] *= 0.5;
    trailColours[k + 1] *= 0.62;
  }
  const trailGeometry = new BufferGeometry();
  trailGeometry.setAttribute("position", new BufferAttribute(trailPositions, 3));
  trailGeometry.setAttribute("color", new BufferAttribute(trailColours, 3));
  const trails = new LineSegments(
    trailGeometry,
    new LineBasicMaterial({ vertexColors: true, transparent: true, blending: AdditiveBlending, depthWrite: false }),
  );
  const group = new Group();
  for (const item of [dots, cones, rings, trails]) {
    item.frustumCulled = false; // the shapes are placed by instance, so the shared shape's own bounds mean nothing
    group.add(item);
  }

  const dir = new Vector3(), place = new Vector3(), size = new Vector3(), prev = new Vector3(), cur = new Vector3();
  const turn = new Quaternion(), matrix = new Matrix4(), nothing = new Matrix4().makeScale(0, 0, 0);

  function position(index: number, f: number, out: Vector3): boolean {
    if (!present(index, f)) return false;
    along(tracks[index], f, out).multiplyScalar(view.sats[index].height);
    return true;
  }

  function update(f: number): void {
    for (let s = 0; s < n; s++) {
      const sat = view.sats[s];
      const from = s * segments * 6;
      if (!present(s, f)) {
        // a failed plane or a late launch: nothing is drawn until the stored run says the satellite exists
        dots.setMatrixAt(s, nothing);
        cones.setMatrixAt(s, nothing);
        rings.setMatrixAt(s, nothing);
        trailPositions.fill(0, from, from + segments * 6);
        continue;
      }
      along(tracks[s], f, dir);
      turn.setFromUnitVectors(UP, dir);
      const reach = sat.footprint_deg * RAD, ground = Math.cos(reach), radius = Math.sin(reach);
      dots.setMatrixAt(s, matrix.compose(place.copy(dir).multiplyScalar(sat.height), turn, ONE));
      cones.setMatrixAt(s, matrix.compose(place.copy(dir).multiplyScalar(ground), turn, size.set(radius, sat.height - ground, radius)));
      rings.setMatrixAt(s, matrix.compose(place.copy(dir).multiplyScalar(ground * 1.003), turn, size.set(radius, 1, radius)));
      prev.copy(dir).multiplyScalar(sat.height);
      for (let k = 0; k < segments; k++) {
        const then = f - (k + 1) * TRAIL_STEP;
        if (then >= 0 && present(s, then)) along(tracks[s], then, cur).multiplyScalar(sat.height);
        else cur.copy(prev); // the trail does not reach back before the day starts or before the launch
        prev.toArray(trailPositions, from + k * 6);
        cur.toArray(trailPositions, from + k * 6 + 3);
        prev.copy(cur);
      }
    }
    dots.instanceMatrix.needsUpdate = cones.instanceMatrix.needsUpdate = rings.instanceMatrix.needsUpdate = true;
    trailGeometry.attributes.position.needsUpdate = true;
  }

  return {
    group,
    position,
    update,
    drawn: (scene) => ({
      sats: instances(dots, scene),
      cones: instances(cones, scene).filter(Boolean).length,
      rings: instances(rings, scene).filter(Boolean).length,
    }),
    dispose() {
      for (const item of [dots, cones, rings, trails]) {
        item.geometry.dispose();
        item.material.dispose();
      }
      dots.dispose();
      cones.dispose();
      rings.dispose();
    },
  };
}
