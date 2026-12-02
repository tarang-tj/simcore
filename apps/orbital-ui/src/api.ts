// What the local API returns. The page displays these; it computes no results of its own.

export interface RunRow {
  id: string;
  name: string;
  model: string;
  seed: string;
  runs: number;
  created_at: string;
  results_sha256: string;
  viewable: boolean;
  damaged?: boolean;
}

export interface Satellite {
  name: string;
  plane: number;
  lat: number[];
  lon: number[];
  height: number;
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
  count: number[];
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

export const listRuns = (): Promise<RunRow[]> => get<RunRow[]>("/api/runs");
export const loadView = (id: string): Promise<View> => get<View>(`/api/runs/${encodeURIComponent(id)}/view`);
export const compareUrl = (a: string, b: string): string =>
  `/api/compare?run=${encodeURIComponent(a)}&run=${encodeURIComponent(b)}`;
