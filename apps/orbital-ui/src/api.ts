// What the local API returns. The page displays these; it computes no results of its own.

export type SummaryKey = "longest_gap_minutes" | "grid_coverage_fraction" | "station_contact_minutes_per_day";

export interface RunRow {
  id: string;
  name: string;
  model: string;
  seed: string;
  runs: number;
  created_at: string;
  results_sha256: string;
  viewable: boolean;
  medians: Partial<Record<SummaryKey, number>>; // the stored medians of a coverage run; empty for any other run
  damaged?: boolean;
}

export interface Satellite {
  name: string;
  plane: number;
  lat: number[];
  lon: number[];
  height: number; // orbit radius in Earth radii
  footprint_deg: number; // the ground circle that sees it above the mask, as an angle at the Earth's centre
  present: string; // one character a frame: "1" when the satellite exists
}

export interface GridPoint {
  lat: number;
  lon: number;
  seen: string; // one character a frame: "1" when a satellite is above the mask
}

export interface Station {
  name: string;
  lat: number;
  lon: number;
  mask_deg: number;
  count: number[];
  visible: number[][]; // a frame at a time: which entries of sats are above the station's mask
  out: string; // one character a frame: "1" when the station is out of service
}

export interface View {
  name: string;
  run_id: string;
  seed: string;
  run_seed: string;
  results_sha256: string;
  elements: string;
  frame_times: string[];
  sun: { lat: number[]; lon: number[] }; // where the sun is overhead, a frame at a time (approximate)
  grid_seen: number[]; // how many grid points have a satellite in view, a frame at a time
  sats_up: number[]; // how many satellites exist, a frame at a time
  runs: number;
  summary: Record<SummaryKey, number>; // medians of all runs
  study_seconds: number; // the whole window the figures are for
  shown_seconds: number; // the part of it the picture covers: the first day at most
  not_shown: string[]; // what goes wrong in the study only after the time shown, in the API's words
  mask_deg: number;
  failed: string[];
  sats: Satellite[];
  points: GridPoint[];
  stations: Station[];
  assumptions: string[];
  medians: Record<string, number>;
  report: string;
}

async function get<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // the body was not JSON; the status line is all there is
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

/**
 * A published copy has no API beside it. It reads the API's own answers, saved to files next to the page by
 * scripts/publish-pages.sh, which asks a local API for every one of them. The page computes nothing either way.
 */
export const PUBLISHED = import.meta.env.VITE_PUBLISHED === "1";
export const EXPORTED_ON: string = import.meta.env.VITE_EXPORTED ?? "";
const saved = (file: string): string => `${import.meta.env.BASE_URL}api/${file}`;

export const listRuns = (): Promise<RunRow[]> => get<RunRow[]>(PUBLISHED ? saved("runs.json") : "/api/runs");
export const loadView = (id: string): Promise<View> =>
  get<View>(PUBLISHED ? saved(`views/${encodeURIComponent(id)}.json`) : `/api/runs/${encodeURIComponent(id)}/view`);
/** Where the run's stored one-page report is: the API's address, or the saved copy in a published page. */
export const reportUrl = (view: View): string =>
  PUBLISHED ? saved(`reports/${encodeURIComponent(view.run_id)}.html`) : view.report;
export const compareUrl = (a: string, b: string): string =>
  PUBLISHED
    ? saved(`compare/${encodeURIComponent(a)}--${encodeURIComponent(b)}.html`)
    : `/api/compare?run=${encodeURIComponent(a)}&run=${encodeURIComponent(b)}`;
