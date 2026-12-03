import { useEffect, useMemo, useState } from "react";
import { compareUrl, listRuns, loadView, type RunRow, type View } from "./api";
import { Chart, type Turn } from "./Chart";

function centre(view: View): Turn {
  const lats = view.points.map((p) => p.lat);
  const lons = view.points.map((p) => p.lon);
  return { lat: (Math.min(...lats) + Math.max(...lats)) / 2, lon: (Math.min(...lons) + Math.max(...lons)) / 2 };
}

function useView(id: string): { view: View | null; error: string } {
  const [state, setState] = useState<{ view: View | null; error: string }>({ view: null, error: "" });
  useEffect(() => {
    let current = true;
    setState({ view: null, error: "" });
    if (!id) return;
    loadView(id)
      .then((view) => current && setState({ view, error: "" }))
      .catch((error: Error) => current && setState({ view: null, error: error.message }));
    return () => {
      current = false;
    };
  }, [id]);
  return state;
}

function RunPanel(props: { view: View; frame: number; zoom: "region" | "world" }) {
  const { view, frame } = props;
  const [turn, setTurn] = useState<Turn>(() => centre(view));
  const seen = view.points.filter((p) => p.seen[frame] === "1").length;
  const up = view.sats.filter((s) => s.present[frame] === "1").length;
  return (
    <section className="run" aria-label={view.name}>
      <h2>{view.name}</h2>
      <Chart kind="map" view={view} frame={frame} zoom={props.zoom} turn={turn} onTurn={setTurn} />
      <Chart kind="globe" view={view} frame={frame} zoom={props.zoom} turn={turn} onTurn={setTurn} />
      <p className="now" role="status">
        {seen} of {view.points.length} grid points in view · {up} satellites in orbit
        {view.stations.map((s) => ` · ${s.name}: ${s.out[frame] === "1" ? "out of service" : `${s.count[frame]} in view`}`)}
      </p>
      {view.failed.length > 0 && <p className="sub">Dead in this run: {view.failed.join(", ")}</p>}
      <table>
        <tbody>
          {Object.entries(view.medians).map(([label, value]) => (
            <tr key={label}>
              <td>{label}</td>
              <td className="num">{Number(value).toPrecision(4)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        <a className="button" href={view.report} target="_blank" rel="noreferrer">
          Open this run's report
        </a>
      </p>
      <p className="mono">
        Run {view.run_id} · results SHA-256 {view.results_sha256}
      </p>
      <h3>Assumptions</h3>
      <ol className="sub">
        {view.assumptions.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
    </section>
  );
}

export function App() {
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [listError, setListError] = useState("");
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [zoom, setZoom] = useState<"region" | "world">("region");
  const a = useView(first);
  const b = useView(second);

  useEffect(() => {
    listRuns()
      .then((rows) => {
        setRuns(rows);
        const drawable = rows.find((row) => row.viewable);
        if (drawable) setFirst(drawable.id);
      })
      .catch((error: Error) => setListError(error.message));
  }, []);

  const frames = a.view?.frame_times.length ?? 0;
  const sameTimeline = !a.view || !b.view || a.view.frame_times.join() === b.view.frame_times.join();
  useEffect(() => {
    setFrame((value) => Math.min(value, Math.max(frames - 1, 0)));
  }, [frames]);
  useEffect(() => {
    if (!playing || frames < 2) return;
    const timer = window.setInterval(() => setFrame((value) => (value + 1) % frames), 120);
    return () => window.clearInterval(timer);
  }, [playing, frames]);

  const drawable = useMemo(() => runs.filter((row) => row.viewable), [runs]);
  const label = (row: RunRow) => `${row.name} (seed ${row.seed}, ${row.runs} runs, ${row.created_at.slice(0, 16)})`;

  return (
    <main>
      <h1>Constellation viewer</h1>
      <p className="sub">
        Stored runs, read through the local API. The picture is run 0 of a study, redrawn from its stored scenario and
        checked against its stored numbers before it is sent. The numbers that count are in each run's report.
      </p>
      {listError && <p className="warn">The API could not be reached: {listError}</p>}
      {!listError && runs.length > 0 && drawable.length === 0 && (
        <p className="warn">No stored coverage run was found. Run an orbital coverage scenario first.</p>
      )}
      <div className="bar">
        <label>
          Run
          <select
            value={first}
            onChange={(event) => {
              setFirst(event.target.value);
              if (event.target.value === second) setSecond(""); // never the same run in both panels
            }}
          >
            {drawable.map((row) => (
              <option key={row.id} value={row.id}>
                {label(row)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Beside it
          <select value={second} onChange={(event) => setSecond(event.target.value)}>
            <option value="">(nothing)</option>
            {drawable
              .filter((row) => row.id !== first)
              .map((row) => (
                <option key={row.id} value={row.id}>
                  {label(row)}
                </option>
              ))}
          </select>
        </label>
        {first && second && (
          <a className="button" href={compareUrl(first, second)} target="_blank" rel="noreferrer">
            Compare the numbers
          </a>
        )}
      </div>
      <div className="bar">
        <button type="button" aria-pressed={playing} onClick={() => setPlaying((value) => !value)}>
          {playing ? "Pause" : "Play"}
        </button>
        <label className="grow">
          Time
          <input
            type="range"
            min={0}
            max={Math.max(frames - 1, 0)}
            value={frame}
            onChange={(event) => setFrame(Number(event.target.value))}
          />
        </label>
        <span className="clock" role="status">
          {a.view ? `${a.view.frame_times[frame]} UTC` : ""}
        </span>
        <label>
          Map
          <select value={zoom} onChange={(event) => setZoom(event.target.value as "region" | "world")}>
            <option value="region">Region</option>
            <option value="world">World</option>
          </select>
        </label>
      </div>
      {a.error && <p className="warn">This run cannot be drawn: {a.error}</p>}
      {b.error && <p className="warn">The second run cannot be drawn: {b.error}</p>}
      {!sameTimeline && (
        <p className="warn">
          The two runs do not share a timeline (different window or step), so they are not shown side by side.
        </p>
      )}
      <div className="runs">
        {a.view && <RunPanel key={a.view.run_id} view={a.view} frame={frame} zoom={zoom} />}
        {b.view && sameTimeline && <RunPanel key={b.view.run_id} view={b.view} frame={frame} zoom={zoom} />}
      </div>
      <footer>
        Drag a globe to turn it. Filled squares are grid points with a satellite above the elevation mask at this
        moment; hollow squares have none. A filled triangle is a ground station in contact. Coastlines are Natural
        Earth 1:110m. This page talks only to the API on this machine.
      </footer>
    </main>
  );
}
