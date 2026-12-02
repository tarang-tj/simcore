import { geoEquirectangular, geoGraticule10, geoOrthographic, geoPath, type GeoProjection } from "d3-geo";
import type { FeatureCollection } from "geojson";
import { useEffect, useRef } from "react";
import { feature } from "topojson-client";
import type { Topology } from "topojson-specification";
import landTopology from "world-atlas/land-110m.json";
import type { View } from "./api";

// Coastlines at 1:110m from Natural Earth (public domain), packaged by world-atlas.
const topology = landTopology as unknown as Topology;
const LAND = feature(topology, topology.objects.land) as unknown as FeatureCollection;
const INK = "#111";
const RED = "#b00020";
const WIDTH = 720;

export interface Turn {
  lon: number;
  lat: number;
}

interface Props {
  kind: "map" | "globe";
  view: View;
  frame: number;
  zoom: "region" | "world";
  turn: Turn;
  onTurn: (turn: Turn) => void;
}

function regionBox(view: View): [[number, number], [number, number]] {
  const lats = [...view.points.map((p) => p.lat), ...view.stations.map((s) => s.lat)];
  const lons = [...view.points.map((p) => p.lon), ...view.stations.map((s) => s.lon)];
  const pad = 12;
  return [
    [Math.max(Math.min(...lons) - pad, -180), Math.max(Math.min(...lats) - pad, -85)],
    [Math.min(Math.max(...lons) + pad, 180), Math.min(Math.max(...lats) + pad, 85)],
  ];
}

function projectionFor(props: Props, height: number): GeoProjection {
  if (props.kind === "globe") {
    return geoOrthographic()
      .rotate([-props.turn.lon, -props.turn.lat])
      .translate([WIDTH / 2, height / 2])
      .scale(height * 0.44)
      .clipAngle(90);
  }
  if (props.zoom === "world") return geoEquirectangular().fitSize([WIDTH, height], { type: "Sphere" });
  const [[west, south], [east, north]] = regionBox(props.view);
  return geoEquirectangular().fitExtent(
    [
      [10, 10],
      [WIDTH - 10, height - 10],
    ],
    {
      type: "Polygon",
      coordinates: [
        [
          [west, south],
          [west, north],
          [east, north],
          [east, south],
          [west, south],
        ],
      ],
    },
  );
}

/** One picture of one run at one moment: coastlines, the grid, the stations and the satellites. */
export function Chart(props: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const height = props.kind === "map" ? 380 : 420;
  const { view, frame, kind } = props;

  useEffect(() => {
    const canvas = ref.current;
    const g = canvas?.getContext("2d");
    if (!canvas || !g) return;
    const projection = projectionFor(props, height);
    const path = geoPath(projection, g);
    g.clearRect(0, 0, WIDTH, height);
    g.save();
    g.beginPath();
    g.rect(0, 0, WIDTH, height);
    g.clip();
    if (kind === "globe") {
      g.beginPath();
      path({ type: "Sphere" });
      g.fillStyle = "#fafafa";
      g.fill();
      g.strokeStyle = "#999";
      g.stroke();
    }
    g.beginPath();
    path(geoGraticule10());
    g.strokeStyle = "#e4e4e4";
    g.lineWidth = 1;
    g.stroke();
    g.beginPath();
    path(LAND);
    g.fillStyle = "#eeece4";
    g.fill();
    g.strokeStyle = "#8a8a8a";
    g.stroke();

    // A point on the far side of the globe projects to null with clipAngle set, so it is skipped.
    const at = (lon: number, lat: number): [number, number] | null => {
      if (kind === "globe") {
        const centre: [number, number] = [props.turn.lon, props.turn.lat];
        const rad = Math.PI / 180;
        const cos =
          Math.sin(lat * rad) * Math.sin(centre[1] * rad) +
          Math.cos(lat * rad) * Math.cos(centre[1] * rad) * Math.cos((lon - centre[0]) * rad);
        if (cos < 0) return null;
      }
      return projection([lon, lat]);
    };
    const size = kind === "globe" || props.zoom === "world" ? 3 : 7;
    for (const point of view.points) {
      const xy = at(point.lon, point.lat);
      if (!xy) continue;
      g.fillStyle = INK;
      g.strokeStyle = "#777";
      if (point.seen[frame] === "1") g.fillRect(xy[0] - size / 2, xy[1] - size / 2, size, size);
      else g.strokeRect(xy[0] - size / 2, xy[1] - size / 2, size, size);
    }
    for (const sat of view.sats) {
      if (sat.present[frame] !== "1") continue;
      g.strokeStyle = "#b5b5b5";
      g.beginPath();
      let pen = false;
      for (let k = Math.max(0, frame - 8); k <= frame; k++) {
        const xy = at(sat.lon[k], sat.lat[k]);
        const jump = k > 0 && Math.abs(sat.lon[k] - sat.lon[k - 1]) > 180 && kind === "map";
        if (!xy || jump) {
          pen = false;
          if (!xy) continue;
        }
        if (pen) g.lineTo(xy[0], xy[1]);
        else g.moveTo(xy[0], xy[1]);
        pen = true;
      }
      g.stroke();
      const xy = at(sat.lon[frame], sat.lat[frame]);
      if (!xy) continue;
      g.fillStyle = INK;
      g.beginPath();
      g.arc(xy[0], xy[1], 4, 0, 2 * Math.PI);
      g.fill();
    }
    for (const station of view.stations) {
      const xy = at(station.lon, station.lat);
      if (!xy) continue;
      g.fillStyle = RED;
      g.strokeStyle = RED;
      g.beginPath();
      g.moveTo(xy[0], xy[1] - 7);
      g.lineTo(xy[0] + 6, xy[1] + 5);
      g.lineTo(xy[0] - 6, xy[1] + 5);
      g.closePath();
      if (station.count[frame] > 0) g.fill();
      else g.stroke();
    }
    g.restore();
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
        {view.name} · seed {view.seed}, run 0 · {view.elements} · mask {view.mask_deg} degrees ·{" "}
        {view.frame_times[frame]} UTC
      </figcaption>
    </figure>
  );
}
