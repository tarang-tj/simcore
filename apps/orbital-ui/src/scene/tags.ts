import type { PerspectiveCamera, Vector3 } from "three";

export const TAG_WIDTH = 170; // pixels; the same width is set in styles.css, so a tag can be kept clear of a panel

/**
 * A name tag follows its station. It is hidden when the station goes below the camera's horizon, and when the
 * station itself is under a side panel; near a panel it stops at the panel's edge and does not run under it.
 * `clear` is the strip of the canvas, left to right in pixels, that no panel covers.
 */
export function placeTags(
  camera: PerspectiveCamera, homes: Vector3[], tagPoints: Vector3[], tags: (HTMLElement | null)[],
  size: { width: number; height: number }, clear: [number, number], scratch: Vector3,
): void {
  homes.forEach((home, k) => {
    const tag = tags[k];
    if (!tag) return;
    // A point on a sphere of radius 1 is in sight exactly while the camera is above its horizon plane.
    const near = camera.position.dot(home) > 1;
    scratch.copy(tagPoints[k]).project(camera);
    const x = ((scratch.x + 1) / 2) * size.width, y = ((1 - scratch.y) / 2) * size.height;
    const shown = near && x >= clear[0] && x <= clear[1] && y >= 0 && y <= size.height;
    tag.style.display = shown ? "block" : "none";
    const left = Math.max(Math.min(x + 10, clear[1] - TAG_WIDTH), clear[0]);
    tag.style.transform = `translate(${left.toFixed(1)}px, ${(y - 10).toFixed(1)}px)`;
  });
}

/** The strip of the scene, in its own pixels, that the side panels leave clear. */
export function clearStrip(canvas: HTMLElement): [number, number] {
  const sky = canvas.getBoundingClientRect();
  let left = 0, right = sky.width;
  for (const panel of document.querySelectorAll(".panel")) {
    const box = panel.getBoundingClientRect();
    if (box.bottom <= sky.top || box.top >= sky.bottom || box.right <= sky.left || box.left >= sky.right) continue;
    if (box.left + box.width / 2 < sky.left + sky.width / 2) left = Math.max(left, box.right - sky.left + 8);
    else right = Math.min(right, box.left - sky.left - 8);
  }
  return [left, right];
}
