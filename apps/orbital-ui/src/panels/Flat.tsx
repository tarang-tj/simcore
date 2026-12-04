import { useState } from "react";
import type { View } from "../api";
import { Chart, type Turn } from "../Chart";
import { centreOf } from "../scene/geo";

/** The flat globe: what the Globe view shows when the three-dimensional scene cannot be used or is not wanted. */
export function FlatGlobe({ view, frame }: { view: View; frame: number }) {
  const [turn, setTurn] = useState<Turn>(() => centreOf(view.points));
  return <Chart kind="globe" view={view} frame={frame} zoom="region" turn={turn} onTurn={setTurn} />;
}

interface RegionProps {
  views: View[]; // the run on screen first, then the one beside it if there is one
  frame: number;
}

/** The flat map of the study region, or of the world, for one run or for two side by side on one clock. */
export function Region({ views, frame }: RegionProps) {
  const [zoom, setZoom] = useState<"region" | "world">("region");
  const still = { lat: 0, lon: 0 }; // a flat map does not turn
  return (
    <div className="region">
      <label>
        <span className="lab">Map</span>
        <select id="zoom" value={zoom} onChange={(event) => setZoom(event.target.value as "region" | "world")}>
          <option value="region">Region</option>
          <option value="world">World</option>
        </select>
      </label>
      <div className="maps">
        {views.map((view) => (
          <section key={view.run_id} className="run" aria-label={view.name}>
            <h2>{view.name}</h2>
            <Chart kind="map" view={view} frame={frame} zoom={zoom} turn={still} onTurn={() => {}} />
          </section>
        ))}
      </div>
      <p className="key">
        Filled squares are grid points with a satellite above the grid mask at this moment; hollow squares have none.
        A filled triangle is a ground station with a satellite above its own mask. Coastlines are Natural Earth 1:110m.
      </p>
    </div>
  );
}
