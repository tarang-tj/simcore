import { useEffect, useRef } from "react";
import { reportUrl, type View } from "../api";

/** The way to the stored report of the run on screen, what identifies the run, and its assumptions in full. */
export function Report({ view, focusAssumptions }: { view: View; focusAssumptions: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (focusAssumptions) heading.current?.focus(); // arriving from the assumptions link lands on the list
  }, [focusAssumptions]);
  return (
    <div className="report">
      <h2>{view.name}</h2>
      <p>
        <a className="button" href={reportUrl(view)} target="_blank" rel="noreferrer">
          Open this run's report
        </a>
      </p>
      <p className="mono">
        Run {view.run_id}, results SHA-256 {view.results_sha256}
      </p>
      <h3 ref={heading} tabIndex={-1} id="assumptions">
        Assumptions
      </h3>
      <ol className="assumptions">
        {view.assumptions.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
      {view.failed.length > 0 && <p>Dead in this run: {view.failed.join(", ")}</p>}
      <h3>The stored report</h3>
      <iframe className="stored" title={`Stored report of ${view.name}`} src={reportUrl(view)} />
    </div>
  );
}
