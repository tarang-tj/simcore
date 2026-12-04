import { drawing } from "../scene/webgl";

// Why the Globe view is flat, in the words shown on the page.
const WHY_FLAT = {
  none: "This browser cannot draw the three-dimensional scene (no WebGL), so the globe is shown flat.",
  software:
    "This browser draws 3D in software, with no graphics card, which gives a few frames a second, so the globe is shown flat.",
  lost: "The three-dimensional scene stopped (the graphics context was lost), so the globe is shown flat.",
  asked: "You asked for the flat view.",
};
// The way back to the scene from each of them. There is none when the browser cannot draw it at all.
const BACK: Partial<Record<Flat, string>> = {
  software: "Try the 3D scene anyway",
  lost: "Try the 3D globe again",
  asked: "Show the 3D globe",
};

export type Flat = keyof typeof WHY_FLAT;

/** The first reason to start flat, if there is one. `asked` is the address flag that asks for the scene anyway. */
export function startFlat(asked: boolean): Flat | null {
  const how = drawing();
  return how === "none" ? "none" : how === "software" && !asked ? "software" : null;
}

/** The line under the globe: how to move it, why it is flat if it is, and the way to the other view. */
export function Hint({ flat, onFlat }: { flat: Flat | null; onFlat: (next: Flat | null) => void }) {
  const back = flat === null ? undefined : BACK[flat];
  return (
    <p className="hint">
      {flat === null
        ? "Drag to turn the Earth. Scroll to come closer. Use the day strip to jump in time. "
        : `${WHY_FLAT[flat]} Drag to turn it. `}
      {flat === null && (
        <button type="button" className="link" onClick={() => onFlat("asked")}>
          Show the flat view
        </button>
      )}
      {back && (
        // After a lost context the browser may or may not give a new one, so it is asked again first.
        <button type="button" className="link" onClick={() => onFlat(drawing() === "none" ? "none" : null)}>
          {back}
        </button>
      )}
    </p>
  );
}
