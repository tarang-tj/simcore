import { useEffect, useRef } from "react";
import { drawChart, WIDTH, type Picture, type Turn } from "./chart-draw";
import { maskWords } from "./panels/masks";

export type { Turn };

interface Props extends Picture {
  onTurn: (turn: Turn) => void;
}

/** The flat picture of one run at one moment, as a map or as a globe that can be turned by dragging. */
export function Chart(props: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const height = props.kind === "map" ? 380 : 420;
  const { view, frame, kind } = props;

  useEffect(() => {
    const g = ref.current?.getContext("2d");
    if (g) drawChart(g, props, height);
  });

  const dragFrom = useRef<[number, number] | null>(null);
  const label = `${kind === "map" ? "Map" : "Globe"} of ${view.name} at ${view.frame_times[frame]} UTC`;
  return (
    <figure>
      <canvas
        ref={ref}
        width={WIDTH}
        height={height}
        role="img"
        aria-label={label}
        style={{ cursor: kind === "globe" ? "grab" : "default" }}
        onPointerDown={(event) => {
          if (kind !== "globe") return;
          dragFrom.current = [event.clientX, event.clientY];
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerUp={() => {
          dragFrom.current = null;
        }}
        onPointerMove={(event) => {
          const from = dragFrom.current;
          if (!from) return;
          dragFrom.current = [event.clientX, event.clientY];
          props.onTurn({
            lon: props.turn.lon - (event.clientX - from[0]) * 0.4,
            lat: Math.max(-89, Math.min(89, props.turn.lat + (event.clientY - from[1]) * 0.4)),
          });
        }}
      />
      <figcaption>
        {view.name}, seed {view.seed}, run 0, {view.elements}, {maskWords(view).both}, {view.frame_times[frame]} UTC
      </figcaption>
    </figure>
  );
}
