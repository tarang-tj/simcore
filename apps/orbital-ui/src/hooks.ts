import { useEffect, useState, useSyncExternalStore } from "react";
import { loadView, type View } from "./api";
import type { Clock } from "./clock";

// Pictures already read in this visit. The API redraws and re-checks a run on every request, which takes half
// a minute for a large fleet, so going back to a run does not ask again. The key holds the results hash, so a
// run stored again under the same name is read afresh. Nothing is kept beyond the page.
const KEPT = 8;
const seen = new Map<string, View>();

export interface Loaded {
  view: View | null;
  error: string;
  loading: boolean;
}

/** The stored picture of one run, or why it cannot be drawn, or that it is still being read. */
export function useView(id: string, sha: string): Loaded {
  const key = `${id} ${sha}`;
  const [got, setGot] = useState({ key: "", error: "" }); // the last answer that arrived, and for which run
  useEffect(() => {
    if (!id || seen.has(key)) return;
    let current = true;
    setGot((was) => (was.key === key ? { key: "", error: "" } : was)); // asking again: the old answer no longer stands
    loadView(id)
      .then((view) => {
        if (seen.size >= KEPT) seen.delete(seen.keys().next().value as string);
        seen.set(key, view);
        if (current) setGot({ key, error: "" });
      })
      .catch((error: Error) => current && setGot({ key, error: error.message }));
    return () => {
      current = false;
    };
  }, [id, key]);
  const view = id ? (seen.get(key) ?? null) : null;
  const error = !view && got.key === key ? got.error : "";
  return { view, error, loading: id !== "" && !view && !error };
}

/** The stored frame the clock has reached. A component using this redraws once a frame, not once a tick. */
export const useFrame = (clock: Clock): number => useSyncExternalStore(clock.subscribe, clock.frame);
export const usePlaying = (clock: Clock): boolean => useSyncExternalStore(clock.subscribe, clock.isPlaying);

/** True when the visitor has asked the system for less motion: nothing then plays or flies by itself. */
export function useReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setReduced(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return reduced;
}
