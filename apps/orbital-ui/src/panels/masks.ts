import type { View } from "../api";

/**
 * The two elevation masks of a run, named. The grid mask decides which grid points are in view and how wide
 * the cone under a satellite is; each station has its own mask, which decides its sight lines and its day
 * strip. Both come from the API. `why` says what a reader would otherwise take for a mistake in the picture.
 */
export function maskWords(view: View): { both: string; why: string } {
  const masks = view.stations.map((station) => station.mask_deg);
  const low = Math.min(...masks), high = Math.max(...masks);
  const station = low === high ? `station mask ${low} degrees` : `station masks ${low} to ${high} degrees`;
  const lower =
    "A sight line can reach a satellite whose cone does not cover the station: cones use the grid mask, and the station sees lower.";
  const higher =
    "A cone can cover a station with no sight line to its satellite: cones use the grid mask, and the station needs it higher.";
  return {
    both: `grid mask ${view.mask_deg} degrees, ${station}`,
    why: [low < view.mask_deg ? lower : "", high > view.mask_deg ? higher : ""].filter(Boolean).join(" "),
  };
}
