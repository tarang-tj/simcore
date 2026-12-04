import { compareUrl, type RunRow } from "../api";

export type Tab = "globe" | "region" | "report";
const TABS: [Tab, string][] = [
  ["globe", "Globe"],
  ["region", "Region"],
  ["report", "Report"],
];

interface Props {
  runs: RunRow[]; // the stored coverage runs
  first: string;
  second: string;
  showSecond: boolean; // the second run is the one on screen
  canToggle: boolean; // the second run is loaded and shares the timeline
  tab: Tab;
  onFirst: (id: string) => void;
  onSecond: (id: string) => void;
  onShowSecond: (value: boolean) => void;
  onTab: (tab: Tab) => void;
}

const label = (row: RunRow) => `${row.name} (seed ${row.seed}, ${row.runs} runs, ${row.created_at.slice(0, 16)})`;

/** The run picker, the second run beside it, the link that compares their numbers, and the three views. */
export function Header(props: Props) {
  const { runs, first, second } = props;
  return (
    <header className="head-row">
      <span className="brand">simcore orbital</span>
      <label>
        <span className="lab">Run</span>
        <select id="run" value={first} onChange={(event) => props.onFirst(event.target.value)}>
          {runs.map((row) => (
            <option key={row.id} value={row.id}>
              {label(row)}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span className="lab">Beside it</span>
        <select id="beside" value={second} onChange={(event) => props.onSecond(event.target.value)}>
          <option value="">(nothing)</option>
          {runs
            .filter((row) => row.id !== first)
            .map((row) => (
              <option key={row.id} value={row.id}>
                {label(row)}
              </option>
            ))}
        </select>
      </label>
      {props.canToggle && (
        <div className="seg" role="group" aria-label="Which of the two runs is on screen">
          <button type="button" aria-pressed={!props.showSecond} onClick={() => props.onShowSecond(false)}>
            First run
          </button>
          <button type="button" aria-pressed={props.showSecond} onClick={() => props.onShowSecond(true)}>
            Second run
          </button>
        </div>
      )}
      {first && second && (
        <a className="button" href={compareUrl(first, second)} target="_blank" rel="noreferrer">
          Compare the numbers
        </a>
      )}
      <div className="tabs" role="tablist" aria-label="Views of this run">
        {TABS.map(([tab, name]) => (
          <button
            key={tab}
            type="button"
            role="tab"
            id={`tab-${tab}`}
            aria-selected={props.tab === tab}
            aria-controls="view"
            onClick={() => props.onTab(tab)}
          >
            {name}
          </button>
        ))}
      </div>
    </header>
  );
}
