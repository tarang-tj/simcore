import { useEffect, useRef, useState } from "react";
import type { View } from "../api";
import type { Clock } from "../clock";
import { dateOf, timeOf } from "../format";
import { useFrame, usePlaying } from "../hooks";

const SEEN = "#5EE6C8";
const WAITING = "#FFB547";
const DIM = "#8E99C4";

/** The day as a strip: teal while the chosen station has a satellite in view, amber while it waits. */
export function DayStrip({ view, clock }: { view: View; clock: Clock }) {
  const frame = useFrame(clock);
  const playing = usePlaying(clock);
  const [chosen, setChosen] = useState(0);
  const strip = useRef<HTMLCanvasElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const frames = view.frame_times.length;
  const station = view.stations[Math.min(chosen, view.stations.length - 1)];

  // The bars are drawn once for a run and a station; only the thin playhead moves with the clock.
  useEffect(() => {
    const canvas = strip.current;
    if (!canvas) return;
    const draw = () => {
      const width = canvas.clientWidth, ratio = Math.min(window.devicePixelRatio, 2);
      canvas.width = Math.max(1, Math.round(width * ratio));
      canvas.height = Math.round(28 * ratio);
      const g = canvas.getContext("2d");
      if (!g) return;
      g.scale(ratio, ratio);
      for (let from = 0; from < frames; ) {
        const state = station.out[from] === "1" ? "out" : station.count[from] > 0 ? "seen" : "waiting";
        let to = from + 1;
        while (to < frames && (station.out[to] === "1" ? "out" : station.count[to] > 0 ? "seen" : "waiting") === state) to++;
        g.fillStyle = state === "seen" ? SEEN : state === "waiting" ? WAITING : DIM;
        g.globalAlpha = state === "seen" ? 0.9 : state === "waiting" ? 0.55 : 0.3;
        const x = (from / frames) * width, w = ((to - from) / frames) * width;
        g.beginPath();
        g.roundRect(x + 0.5, 4, Math.max(w - 1, 1), 20, 3);
        g.fill();
        from = to;
      }
    };
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [station, frames]);
  useEffect(() => {
    const place = () => {
      if (head.current) head.current.style.left = `${(clock.t / Math.max(frames, 1)) * 100}%`;
    };
    place();
    return clock.subscribe(place);
  }, [clock, frames]);

  const stamp = view.frame_times[frame] ?? "";
  return (
    <footer className="strip">
      <div className="bar">
        <button
          type="button"
          className="play"
          aria-label={playing ? "Pause the clock" : "Play the clock"}
          aria-pressed={playing}
          onClick={() => (playing ? clock.pause() : clock.play())}
        >
          <span aria-hidden="true" className={playing ? "icon pause" : "icon go"} />
        </button>
        {/* announced when the visitor moves the clock; while it plays it changes every second and stays quiet */}
        <div className="clock" role={playing ? undefined : "status"}>
          {timeOf(stamp)}
        </div>
        <span className="when">
          UTC, {dateOf(stamp)}, over{" "}
          {view.stations.length > 1 ? (
            <select aria-label="Station on the day strip" value={chosen} onChange={(event) => setChosen(Number(event.target.value))}>
              {view.stations.map((item, k) => (
                <option key={k} value={k}>
                  {item.name}
                </option>
              ))}
            </select>
          ) : (
            station.name
          )}
        </span>
        <span className="legend">
          <em>a satellite is above the station mask ({station.mask_deg} degrees)</em>
          <em className="g">nothing in view</em>
          {station.out.includes("1") && <em className="o">out of service</em>}
        </span>
      </div>
      <div className="day">
        <canvas ref={strip} aria-hidden="true" />
        <div ref={head} className="head" />
        <input
          type="range"
          aria-label="Time of day"
          aria-valuetext={`${stamp} UTC`}
          min={0}
          max={Math.max(frames - 1, 0)}
          value={frame}
          onChange={(event) => clock.seek(Number(event.target.value))}
        />
      </div>
      <div className="hours" aria-hidden="true">
        {view.frame_times.filter((_, k) => k % Math.max(1, Math.round(frames / 8)) === 0).map((label) => (
          <span key={label}>{timeOf(label)}</span>
        ))}
      </div>
    </footer>
  );
}
