import type { View } from "../api";
import type { Clock } from "../clock";
import { hm, percent, span } from "../format";
import { usePlaying } from "../hooks";
import { maskWords } from "./masks";

interface Props {
  view: View;
  frame: number;
  clock: Clock;
  onAssumptions: () => void;
}

/** The question this run answers, the headline figure and the figures that support it. Every number is stored. */
export function Answer({ view, frame, clock, onAssumptions }: Props) {
  const { summary } = view;
  const playing = usePlaying(clock);
  const station = view.stations.length === 1 ? view.stations[0].name : "A station";
  const count = view.assumptions.length;
  const masks = maskWords(view);
  const part = view.shown_seconds < view.study_seconds; // the picture is the start of a longer study
  return (
    <section className="answer panel" aria-label="What this run says">
      <p className="q">How long can a point in the region go without a satellite overhead?</p>
      <h1>
        <span data-figure="gap">{hm(summary.longest_gap_minutes)}</span>
        <small>the longest gap at any grid point, median of {view.runs} runs</small>
      </h1>
      <dl className="figs">
        <div className="fig">
          <dt>Grid in view, on average</dt>
          <dd data-figure="coverage">{percent(summary.grid_coverage_fraction)}</dd>
        </div>
        <div className="fig">
          <dt>{station} in contact, per day{view.stations.length > 1 ? ", on average" : ""}</dt>
          <dd data-figure="contact">{hm(summary.station_contact_minutes_per_day)}</dd>
        </div>
        {/* announced when the visitor moves the clock; while it plays it changes every second and stays quiet */}
        <div className="fig" role={playing ? undefined : "status"}>
          <dt>Grid points in view right now</dt>
          <dd data-figure="seen">
            {view.grid_seen[frame]} of {view.points.length}
          </dd>
        </div>
        <div className="fig">
          <dt>Satellites in orbit right now</dt>
          <dd data-figure="up">{view.sats_up[frame]}</dd>
        </div>
      </dl>
      {view.failed.length > 0 && (
        <details className="dead">
          <summary>
            {view.failed.length} {view.failed.length === 1 ? "satellite is" : "satellites are"} dead in this run and not drawn
          </summary>
          <p>{view.failed.join(", ")}</p>
        </details>
      )}
      <p className="trust">
        <span data-trust="picture">
          {part
            ? `The picture is the first ${span(view.shown_seconds)} of run 0 of ${view.runs}. The study covers ${span(view.study_seconds)}, and the figures above are for all of it.`
            : `The picture is run 0 of ${view.runs} and covers the whole study, ${span(view.study_seconds)}.`}
        </span>{" "}
        {view.not_shown.length > 0 && <span data-trust="not-shown">Not in the picture: {view.not_shown.join("; ")}. </span>}
        It is redrawn from the stored scenario and checked against its stored numbers. Day and night are approximate.
        Seed {view.seed}, {view.elements}, {masks.both}.{" "}
        {masks.why && <span data-trust="masks">{masks.why} </span>}
        <button type="button" className="link" onClick={onAssumptions}>
          {count} {count === 1 ? "assumption" : "assumptions"}
        </button>
      </p>
    </section>
  );
}
