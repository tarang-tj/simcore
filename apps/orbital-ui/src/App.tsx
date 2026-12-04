import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EXPORTED_ON, listRuns, PUBLISHED, type RunRow } from "./api";
import { Clock } from "./clock";
import { useFrame, useReducedMotion, useView } from "./hooks";
import { Answer } from "./panels/Answer";
import { Compare } from "./panels/Compare";
import { DayStrip } from "./panels/DayStrip";
import { FlatGlobe, Region } from "./panels/Flat";
import { Header, type Tab } from "./panels/Header";
import { Hint, startFlat, type Flat } from "./panels/Hint";
import { Report } from "./panels/Report";
import { Globe } from "./scene/Globe";
import { sceneAsked } from "./scene/webgl";

// What the page says while the API works on a picture: it is not instant, and for a large fleet it is slow.
const READING =
  "The API is redrawing run 0 from the stored scenario and checking it against the stored numbers. A large fleet can take half a minute.";

export function App() {
  const [runs, setRuns] = useState<RunRow[] | null>(null);
  const [listError, setListError] = useState("");
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const [showSecond, setShowSecond] = useState(false);
  const [tab, setTab] = useState<Tab>("globe");
  const [toAssumptions, setToAssumptions] = useState(false);
  const [flat, setFlat] = useState<Flat | null>(() => startFlat(sceneAsked()));
  const clock = useMemo(() => new Clock(), []);
  const still = useReducedMotion();
  const frame = useFrame(clock);
  const started = useRef(false);
  const pose = useRef<number[] | null>(null); // where the visitor left the camera, kept while another view is open
  const hash = (id: string) => runs?.find((row) => row.id === id)?.results_sha256 ?? "";
  const a = useView(first, hash(first));
  const b = useView(second, hash(second));

  useEffect(() => {
    listRuns()
      .then((rows) => {
        setRuns(rows);
        const drawable = rows.find((row) => row.viewable);
        if (drawable) setFirst(drawable.id);
      })
      .catch((error: Error) => setListError(error.message));
  }, []);
  useEffect(() => clock.attach(), [clock]);

  const sameTimeline = !a.view || !b.view || a.view.frame_times.join() === b.view.frame_times.join();
  const beside = b.view && sameTimeline ? b.view : null;
  const view = showSecond && beside ? beside : a.view;
  const frames = view?.frame_times.length ?? 0;
  useEffect(() => {
    clock.setFrames(frames);
    // The scene is already moving when the page opens, unless the visitor asked the system for less motion.
    if (frames > 1 && !started.current) {
      started.current = true;
      if (!still) clock.play();
    }
  }, [clock, frames, still]);

  const drawable = useMemo(() => (runs ?? []).filter((row) => row.viewable), [runs]);
  const damaged = (runs ?? []).filter((row) => row.damaged).length;
  const onLost = useCallback(() => setFlat("lost"), []);
  const go = (next: Tab, assumptions = false) => {
    setTab(next);
    setToAssumptions(assumptions);
  };

  return (
    <main className={`app tab-${tab}`}>
      <Header
        runs={drawable}
        first={first}
        second={second}
        showSecond={showSecond && beside !== null}
        canToggle={beside !== null}
        tab={tab}
        onFirst={(id) => {
          setFirst(id);
          setShowSecond(false);
          if (id === second) setSecond(""); // never the same run in both places
        }}
        onSecond={(id) => {
          setSecond(id);
          if (!id) setShowSecond(false);
        }}
        onShowSecond={setShowSecond}
        onTab={go}
      />
      <div className="notes">
        {listError && <p className="warn">The API could not be reached: {listError}</p>}
        {!listError && runs !== null && drawable.length === 0 && (
          <p className="warn">No stored coverage run was found. Run an orbital coverage scenario first.</p>
        )}
        {damaged > 0 && (
          <p className="warn">
            {damaged} stored {damaged === 1 ? "run is" : "runs are"} damaged and cannot be read, so {damaged === 1 ? "it is" : "they are"} not listed.
          </p>
        )}
        {a.loading && (
          <p className="reading" role="status" data-reading="first">
            Reading this run. {READING}
          </p>
        )}
        {b.loading && (
          <p className="reading" role="status" data-reading="second">
            Reading the second run. {READING}
          </p>
        )}
        {a.error && <p className="warn">This run cannot be drawn: {a.error}</p>}
        {b.error && <p className="warn">The second run cannot be drawn: {b.error}</p>}
        {!sameTimeline && (
          <p className="warn">
            The two runs do not share a timeline (different window or step), so they are not shown side by side.
          </p>
        )}
      </div>
      {view && (
        <>
          <div id="view" className="centre" role="tabpanel" aria-labelledby={`tab-${tab}`}>
            {tab === "globe" && flat === null && <Globe view={view} clock={clock} still={still} pose={pose} onLost={onLost} />}
            {tab === "globe" && flat !== null && (
              <div className="flat">
                <FlatGlobe key={view.run_id} view={view} frame={frame} />
              </div>
            )}
            {tab === "globe" && <Hint flat={flat} onFlat={setFlat} />}
            {tab === "region" && <Region views={beside && a.view ? [view, view === beside ? a.view : beside] : [view]} frame={frame} />}
            {tab === "report" && <Report key={view.run_id} view={view} focusAssumptions={toAssumptions} />}
          </div>
          <DayStrip key={view.run_id} view={view} clock={clock} />
          <Answer view={view} frame={frame} clock={clock} onAssumptions={() => go("report", true)} />
          <Compare runs={drawable} shown={view.run_id} />
        </>
      )}
      <p className="foot">
        Earth pictures: NASA Blue Marble and Black Marble.{" "}
        {PUBLISHED
          ? `This copy shows the stored runs as the API answered for them on ${EXPORTED_ON}; each run was checked against its stored numbers then.`
          : "This page talks only to the API on this machine."}
      </p>
    </main>
  );
}
