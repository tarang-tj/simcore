import { type PerspectiveCamera, type Scene, Vector2, WebGLRenderer } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";

export const MAX_PIXEL_RATIO = 2; // a phone with a ratio of 3 would draw more than twice the pixels for no visible gain

export interface Rig {
  renderer: WebGLRenderer;
  controls: OrbitControls;
  composer: EffectComposer;
  /** Release everything. `before` is called when all but the renderer is released (the browser check counts what is left). */
  dispose(before: (renderer: WebGLRenderer) => void): void;
}

/** What draws the scene and lets the visitor move the camera: the renderer, the orbit controls and the glow. */
export function makeRig(canvas: HTMLCanvasElement, scene: Scene, camera: PerspectiveCamera): Rig {
  // preserveDrawingBuffer lets the browser check read back what was drawn; the frame rate in LIMITATIONS.md includes its cost.
  const renderer = new WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, MAX_PIXEL_RATIO));
  const controls = new OrbitControls(camera, canvas);
  controls.enablePan = false;
  controls.minDistance = 1.35;
  controls.maxDistance = 6;
  controls.enableDamping = true;
  controls.dampingFactor = 0.12; // the glide after a drag dies out in about forty frames, then drawing stops
  controls.rotateSpeed = 0.5;
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new Vector2(1, 1), 0.5, 0.45, 0.82));
  composer.addPass(new OutputPass());
  return {
    renderer,
    controls,
    composer,
    dispose(before) {
      controls.dispose();
      for (const pass of composer.passes) pass.dispose(); // each pass holds its own targets and materials
      composer.dispose();
      before(renderer); // the renderer's own dispose frees whatever is still held, so the count is taken first
      renderer.dispose();
    },
  };
}
