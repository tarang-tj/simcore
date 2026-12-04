import { Color, PerspectiveCamera, Scene, Vector3 } from "three";
import type { View } from "../api";
import type { Clock } from "../clock";
import { makeEarth } from "./earth";
import { at, opening } from "./geo";
import { makeGround, type Ground } from "./ground";
import { sceneMade, sceneReleased, type Drawn, type Probed } from "./probe";
import { makeRig, type Rig } from "./rig";
import { makeSats, type Sats } from "./sats";
import { clearStrip, placeTags } from "./tags";

const FLY_MS = 4200;
const FAR = 5.2, NEAR = 3.25; // camera distance in Earth radii at the two ends of the opening move

export interface StageOptions {
  canvas: HTMLCanvasElement;
  clock: Clock;
  still: boolean; // the visitor asked for less motion: no opening move
  start: number[] | null; // where the camera was left earlier in this visit, if it was
  tags: () => (HTMLElement | null)[]; // one name tag for each station, in the order of the view
  onLost: () => void; // the graphics context went away
}

/**
 * The three-dimensional scene. It draws a frame only when something changed (the clock moved, the camera
 * moved, a picture arrived, the size changed), so a paused scene with a still camera does no work at all.
 */
export class Stage {
  private scene = new Scene();
  private camera = new PerspectiveCamera(38, 1, 0.01, 100);
  private rig: Rig;
  private earth = makeEarth(() => this.invalidate());
  private sats: Sats | null = null;
  private ground: Ground | null = null;
  private view: View | null = null;
  private raf = 0;
  private drawn = 0;
  private fly: { start: number; far: Vector3; near: Vector3 } | null = null;
  private flown = false;
  private disposed = false;
  private observer: ResizeObserver;
  private unsubscribe: () => void;
  private scratch = new Vector3();
  private noon = new Vector3();
  private size = { width: 1, height: 1 };
  private clear: [number, number] = [0, 1]; // the strip of the canvas no panel covers, for the name tags
  private shown = { t: 0, first: 0 }; // for the browser checks: the time last drawn and the first camera distance

  constructor(private options: StageOptions) {
    const { canvas } = options;
    this.scene.background = new Color(0x060a1c);
    this.scene.add(this.earth.group);
    this.camera.position.set(NEAR, 0, 0);
    this.rig = makeRig(canvas, this.scene, this.camera);
    this.rig.controls.addEventListener("change", this.invalidate);
    this.observer = new ResizeObserver(this.resize);
    this.observer.observe(canvas);
    this.unsubscribe = options.clock.subscribe(this.invalidate);
    canvas.addEventListener("pointerdown", this.take);
    canvas.addEventListener("wheel", this.take, { passive: true });
    canvas.addEventListener("webglcontextlost", this.lost);
    document.addEventListener("visibilitychange", this.invalidate);
    (canvas as Probed).drawn = this.account; // for the browser checks only: see probe.ts
    sceneMade();
    this.resize();
  }

  /** Draw this run from now on. The camera stays where the visitor left it. */
  setView(view: View): void {
    this.clearRun();
    this.view = view;
    this.sats = makeSats(view);
    this.ground = makeGround(view, this.sats);
    this.scene.add(this.sats.group, this.ground.group);
    if (!this.flown) {
      // The opening move: from far out to low over the study region. After it, the camera is the visitor's.
      const ends = opening(view.points, FAR, NEAR);
      this.flown = true;
      if (this.options.start) this.camera.position.fromArray(this.options.start);
      else if (this.options.still) this.camera.position.copy(ends.near);
      else {
        this.camera.position.copy(ends.far);
        this.fly = { start: -1, ...ends }; // timed from the first frame drawn, so a slow start does not skip part of it
      }
      this.shown.first = 0;
    }
    this.clear = clearStrip(this.options.canvas); // the panels arrive with the run, so the clear strip is measured again
    this.invalidate();
  }

  /** Where the camera is, once the opening move is over; null before that, so the move is not skipped by mistake. */
  pose(): number[] | null {
    return this.flown && !this.fly ? this.camera.position.toArray() : null;
  }

  dispose(): void {
    const { canvas } = this.options;
    this.disposed = true; // a picture that arrives late must not ask a scene that is gone for a frame
    if (this.raf) cancelAnimationFrame(this.raf);
    this.unsubscribe();
    this.observer.disconnect();
    canvas.removeEventListener("pointerdown", this.take);
    canvas.removeEventListener("wheel", this.take);
    canvas.removeEventListener("webglcontextlost", this.lost);
    document.removeEventListener("visibilitychange", this.invalidate);
    this.rig.controls.removeEventListener("change", this.invalidate);
    this.clearRun();
    this.earth.dispose();
    this.rig.dispose(sceneReleased);
  }

  private clearRun(): void {
    for (const part of [this.sats, this.ground]) {
      if (!part) continue;
      this.scene.remove(part.group);
      part.dispose();
    }
    this.sats = this.ground = null;
  }

  /** Ask for one frame. Asking twice before it is drawn still draws one. Nothing is drawn in a hidden tab. */
  private invalidate = (): void => {
    if (this.raf || this.disposed || document.hidden) return;
    this.raf = requestAnimationFrame(this.frame);
    this.options.canvas.dataset.idle = "0";
  };

  private take = (): void => {
    this.fly = null; // the visitor took the camera
  };

  private lost = (event: Event): void => {
    event.preventDefault();
    if (this.raf) cancelAnimationFrame(this.raf);
    this.options.onLost();
  };

  private resize = (): void => {
    const { canvas } = this.options;
    const width = Math.max(canvas.clientWidth, 1), height = Math.max(canvas.clientHeight, 1);
    this.size = { width, height };
    this.clear = clearStrip(canvas);
    this.rig.renderer.setSize(width, height, false);
    this.rig.composer.setSize(width, height);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.invalidate();
  };

  private frame = (now: number): void => {
    this.raf = 0;
    const { clock, canvas } = this.options;
    if (document.hidden) return; // asked for while visible, due while hidden: wait until the tab is shown again
    // The clock is brought up to this frame before anything is drawn, so the picture and the panels show the
    // same moment. While it plays, every frame is drawn.
    clock.sync(now);
    if (clock.isPlaying()) this.invalidate();
    if (this.fly) {
      if (this.fly.start < 0) this.fly.start = now;
      const k = Math.min((now - this.fly.start) / FLY_MS, 1), ease = 1 - Math.pow(1 - k, 3);
      this.camera.position.lerpVectors(this.fly.far, this.fly.near, ease).normalize().multiplyScalar(FAR + (NEAR - FAR) * ease);
      if (k === 1) this.fly = null;
      else this.invalidate();
    }
    const view = this.view;
    if (view) {
      const f = clock.t, i = clock.frame(), j = Math.min(i + 1, view.sun.lat.length - 1);
      // the sun, from the stored subsolar point of this frame and the next
      at(view.sun.lat[i], view.sun.lon[i], 1, this.earth.sun);
      this.earth.sun.lerp(at(view.sun.lat[j], view.sun.lon[j], 1, this.noon), Math.min(Math.max(f - i, 0), 1)).normalize();
      this.sats?.update(f);
      this.ground?.update(f);
      this.shown.t = f;
      this.shown.first ||= this.camera.position.length();
    }
    this.rig.controls.update(); // while the camera is still gliding this reports a change, which asks for the next frame
    this.rig.composer.render();
    if (this.ground) placeTags(this.camera, this.ground.homes, this.ground.tagPoints, this.options.tags(), this.size, this.clear, this.scratch);
    // For the browser check: how many frames were drawn, and whether another one has been asked for.
    canvas.dataset.frames = String(++this.drawn);
    if (!this.raf) canvas.dataset.idle = "1";
  };

  // For the browser checks only (probe.ts): what the last drawn frame put in the buffers, read when asked.
  private account = (): Drawn => ({
    frame: Math.max(0, Math.min(Math.floor(this.shown.t), (this.view?.frame_times.length ?? 1) - 1)),
    ...this.shown,
    camera: this.camera.position.toArray(),
    sun: this.earth.sunDrawn(),
    ratio: this.rig.renderer.getPixelRatio(),
    ...(this.sats?.drawn(this.scene) ?? { sats: [], cones: 0, rings: 0 }),
    ...(this.ground?.drawn(this.scene) ?? { posts: {}, beams: {}, links: [] }),
  });
}
