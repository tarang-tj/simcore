import { useEffect, useRef } from "react";
import type { View } from "../api";
import type { Clock } from "../clock";
import { timeOf } from "../format";
import { useFrame } from "../hooks";
import { Stage } from "./stage";

interface Props {
  view: View;
  clock: Clock;
  still: boolean;
  pose: { current: number[] | null };
  onLost: () => void;
}

/** A station's name without a closing note in brackets, which the panels and the day strip carry in full. */
const shortName = (name: string): string => name.replace(/\s*\([^)]*\)\s*$/, "") || name;

/** The three-dimensional scene of one run, with a name tag that follows each station. */
export function Globe({ view, clock, still, pose, onLost }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const tags = useRef<(HTMLDivElement | null)[]>([]);
  const stage = useRef<Stage | null>(null);
  const frame = useFrame(clock);

  useEffect(() => {
    if (!canvas.current) return;
    let made: Stage;
    try {
      made = new Stage({ canvas: canvas.current, clock, still, start: pose.current, onLost, tags: () => tags.current });
    } catch {
      onLost(); // the browser would not give a drawing surface after all: the flat view takes over
      return;
    }
    stage.current = made;
    return () => {
      pose.current = made.pose() ?? pose.current;
      made.dispose(); // frees every shape, picture and buffer the scene made
      stage.current = null;
    };
  }, [clock, still, pose, onLost]);
  useEffect(() => {
    stage.current?.setView(view);
  }, [view, clock, still, pose, onLost]);

  return (
    <div className="sky">
      <canvas
        ref={canvas}
        className="scene"
        role="img"
        aria-label={`Globe of ${view.name} at ${timeOf(view.frame_times[frame])} UTC. The figures beside it say what it shows.`}
      />
      {view.stations.map((station, k) => (
        <div
          key={k} // by position: two stations may share a name
          className="tag"
          ref={(element) => {
            tags.current[k] = element;
          }}
        >
          {shortName(station.name)}:{" "}
          <span>{station.out[frame] === "1" ? "out of service" : station.count[frame] > 0 ? `${station.count[frame]} in view` : "waiting"}</span>
        </div>
      ))}
    </div>
  );
}
