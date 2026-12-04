import type { RunRow } from "../api";

interface Props {
  runs: RunRow[]; // every stored coverage run in the runs folder
  shown: string; // the id of the run on screen
}

/**
 * The longest gap of every stored coverage run in the same runs folder, shortest first. The medians come
 * from the run list as stored; the page only puts them in order and draws a bar for each.
 */
export function Compare({ runs, shown }: Props) {
  const rows = runs
    .filter((row) => typeof row.medians.longest_gap_minutes === "number")
    .map((row) => ({ row, gap: row.medians.longest_gap_minutes as number }))
    .sort((a, b) => a.gap - b.gap || a.row.name.localeCompare(b.row.name));
  const worst = Math.max(...rows.map((item) => item.gap), 1);
  return (
    <aside className="compare panel" aria-label="Comparison with the other stored runs">
      <h2>What makes the gap worse</h2>
      {rows.length < 2 ? (
        <p data-compare="empty">
          There is nothing to compare yet: this is the only coverage run in the runs folder. Make a second one with{" "}
          <code>python -m simcore run another-scenario.yaml --out</code> and the same runs folder, then reload this page.
        </p>
      ) : (
        <>
          <p>
            Longest gap in minutes, median of all runs, for each of the {rows.length} coverage runs stored in this runs
            folder. The run on screen is marked.
          </p>
          <ol className="cases">
            {rows.map(({ row, gap }) => (
              <li key={row.id} className={row.id === shown ? "case base" : "case"} data-run={row.id} title={row.id}>
                <span>
                  {row.name}
                  {row.id === shown ? " (on screen)" : ""}
                </span>
                <b>{Math.round(gap)}</b>
                <i style={{ width: `${(gap / worst) * 100}%` }} />
              </li>
            ))}
          </ol>
        </>
      )}
    </aside>
  );
}
