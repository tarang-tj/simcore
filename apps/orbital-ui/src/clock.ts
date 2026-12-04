// The one clock that every picture and panel reads. Time is a frame number with a fraction, so the scene
// can move smoothly between two stored frames while the panels show the stored frame it has reached.

type Listener = () => void;

export class Clock {
  /** Stored frames a second while playing: a day of five-minute frames takes a little over three minutes. */
  static readonly SPEED = 1.5;
  static readonly LONGEST_STEP = 0.5; // seconds of clock one animation frame may carry
  t = 0;
  frames = 1;
  playing = false;
  private listeners = new Set<Listener>();
  private raf = 0;
  private last = 0;
  private stamp = -1; // the animation frame the clock last moved in

  /** Start listening for the tab being hidden or shown. The function returned undoes it and stops the clock's work. */
  attach(): () => void {
    document.addEventListener("visibilitychange", this.onVisibility);
    this.run();
    return () => {
      this.stop();
      document.removeEventListener("visibilitychange", this.onVisibility);
    };
  }

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** The stored frame the clock has reached. */
  frame = (): number => Math.max(0, Math.min(Math.floor(this.t), this.frames - 1));
  isPlaying = (): boolean => this.playing;

  setFrames(frames: number): void {
    this.frames = Math.max(frames, 1);
    if (this.t >= this.frames) this.t = 0;
    this.emit();
  }

  seek(t: number): void {
    this.t = Math.min(Math.max(t, 0), this.frames - 1);
    this.emit();
  }

  play(): void {
    this.playing = true;
    this.run();
    this.emit();
  }

  pause(): void {
    this.playing = false;
    this.stop();
    this.emit();
  }

  private emit(): void {
    for (const listener of this.listeners) listener();
  }

  // Animation frames are asked for only while playing in a visible tab, so a paused or hidden page does no work.
  private run(): void {
    if (this.raf || !this.playing || document.hidden || this.frames < 2) return;
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.tick);
  }

  private stop(): void {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
  }

  private tick = (now: number): void => {
    this.raf = 0;
    if (this.playing && !document.hidden) this.raf = requestAnimationFrame(this.tick);
    this.sync(now);
  };

  /**
   * Bring the clock up to this animation frame. The scene calls this before it draws, so the picture and the
   * panels are never a tick apart; every callback of one animation frame is given the same time stamp, so a
   * second call in the same frame does nothing.
   */
  sync(now: number): void {
    if (!this.playing || document.hidden || this.frames < 2 || now === this.stamp) return;
    this.stamp = now;
    // The clock keeps real time down to two drawn frames a second; a longer stall (a sleeping laptop) moves it
    // by half a second at most. The first frame after a start can carry a time stamp from just before the
    // start, which must not move the clock backwards.
    const seconds = Math.min(Math.max((now - this.last) / 1000, 0), Clock.LONGEST_STEP);
    this.last = now;
    this.t = (this.t + seconds * Clock.SPEED) % this.frames;
    this.emit();
  }

  private onVisibility = (): void => {
    if (document.hidden) this.stop();
    else this.run();
  };
}
