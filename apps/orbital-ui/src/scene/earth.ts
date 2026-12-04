import {
  AdditiveBlending, BackSide, BufferAttribute, BufferGeometry, Group, Mesh, Points, PointsMaterial, ShaderMaterial,
  SphereGeometry, SRGBColorSpace, TextureLoader, Vector3,
} from "three";
// NASA Blue Marble Next Generation (March 2004) and Black Marble 2016, both scaled to 2048 by 1024.
// Sources and usage terms are recorded in DEPENDENCIES.md.
import dayUrl from "../assets/earth-day.jpg";
import nightUrl from "../assets/earth-night.jpg";

const VERTEX = `varying vec2 u; varying vec3 n; varying vec3 w;
  void main(){ u = uv; n = normalize(mat3(modelMatrix) * normal); w = (modelMatrix * vec4(position, 1.)).xyz;
    gl_Position = projectionMatrix * viewMatrix * vec4(w, 1.); }`;
// The day picture on the lit side and city lights on the dark side, graded toward the page's night blue.
const SURFACE = `uniform sampler2D dayMap, nightMap; uniform vec3 sun; varying vec2 u; varying vec3 n; varying vec3 w;
  void main(){ float d = dot(normalize(n), sun), lit = smoothstep(-0.12, 0.22, d);
    vec3 dc = texture2D(dayMap, u).rgb; float g = dot(dc, vec3(.3, .59, .11));
    dc = mix(vec3(g), dc, .7) * vec3(.74, .84, 1.08) * (.42 + .95 * max(d, 0.));
    dc += vec3(.03, .08, .17) * smoothstep(0., .5, d);
    vec3 nc = vec3(.03, .045, .11) + texture2D(nightMap, u).r * vec3(1., .72, .36) * 1.25;
    float rim = pow(1. - max(dot(normalize(cameraPosition - w), normalize(n)), 0.), 3.);
    gl_FragColor = vec4(mix(nc, dc, lit) + rim * vec3(.12, .36, .42) * (.25 + .6 * lit), 1.); }`;
// The thin shell of air, seen edge on.
const AIR = `uniform vec3 sun; varying vec3 n; varying vec3 w;
  void main(){ float f = pow(clamp(dot(normalize(w - cameraPosition), normalize(n)) / .3, 0., 1.), 2.2) * .8;
    float lit = .35 + .65 * smoothstep(-.3, .4, dot(normalize(w), sun));
    gl_FragColor = vec4(vec3(.37, .9, .78) * f * lit * 1.3, f); }`;

export interface Earth {
  group: Group;
  sun: Vector3; // unit direction to the sun; the stage sets it from the stored subsolar point
  sunDrawn(): number[]; // for the browser checks (probe.ts): the direction the surface shader was handed
  dispose(): void;
}

/** The Earth with day and night, its rim of air and a field of stars. `loaded` is called when a picture arrives. */
export function makeEarth(loaded: () => void): Earth {
  const sun = new Vector3(1, 0, 0);
  const loader = new TextureLoader();
  const dayMap = loader.load(dayUrl, loaded);
  const nightMap = loader.load(nightUrl, loaded);
  dayMap.colorSpace = SRGBColorSpace;
  dayMap.anisotropy = 8;
  const surface = new Mesh(
    new SphereGeometry(1, 128, 96),
    new ShaderMaterial({
      uniforms: { dayMap: { value: dayMap }, nightMap: { value: nightMap }, sun: { value: sun } },
      vertexShader: VERTEX,
      fragmentShader: SURFACE,
    }),
  );
  const air = new Mesh(
    new SphereGeometry(1.045, 96, 64),
    new ShaderMaterial({
      transparent: true, side: BackSide, depthWrite: false, blending: AdditiveBlending,
      uniforms: { sun: { value: sun } },
      vertexShader: VERTEX,
      fragmentShader: AIR,
    }),
  );
  // Stars are decoration: fixed pseudo-random directions, the same on every visit, and they stand for nothing.
  const positions = new Float32Array(2000 * 3);
  const v = new Vector3();
  let seed = 20261202;
  const next = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  for (let k = 0; k < 2000; k++) {
    v.set(next() - 0.5, next() - 0.5, next() - 0.5).normalize().multiplyScalar(40 + next() * 20).toArray(positions, k * 3);
  }
  const starGeometry = new BufferGeometry();
  starGeometry.setAttribute("position", new BufferAttribute(positions, 3));
  const stars = new Points(starGeometry, new PointsMaterial({ color: 0xaab4e8, size: 0.09, transparent: true, opacity: 0.8 }));
  const group = new Group();
  group.add(stars, surface, air);
  return {
    group,
    sun,
    sunDrawn: () => (surface.material.uniforms.sun.value as Vector3).toArray(),
    dispose() {
      for (const item of [surface, air, stars]) {
        item.geometry.dispose();
        item.material.dispose();
      }
      dayMap.dispose();
      nightMap.dispose();
    },
  };
}
