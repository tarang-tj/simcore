/** How this browser can draw the scene: with a graphics card, in software only, or not at all. */
export type Drawing = "card" | "software" | "none";

const SOFTWARE = /swiftshader|llvmpipe|software|basic render/i;

/**
 * Asked before anything is built. A browser that draws WebGL in software manages a few frames a second
 * (LIMITATIONS.md), so it is told apart from one with a graphics card: first by asking for a context that
 * must not carry a major performance caveat, then by the renderer's own name.
 */
export function drawing(): Drawing {
  try {
    const probe = (strict: boolean) =>
      document.createElement("canvas").getContext("webgl2", { failIfMajorPerformanceCaveat: strict });
    const gl = probe(true) ?? probe(false);
    if (!gl) return "none";
    const fast = gl.getContextAttributes()?.failIfMajorPerformanceCaveat === true;
    const names = gl.getExtension("WEBGL_debug_renderer_info");
    const renderer = String(names ? gl.getParameter(names.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext(); // hand the probe's context straight back
    return fast && !SOFTWARE.test(renderer) ? "card" : "software";
  } catch {
    return "none";
  }
}

/**
 * True when the address asks for the three-dimensional scene whatever the browser draws it with:
 * `?scene=3d`. The browser check uses it, because headless Chrome draws in software; a visitor can use it
 * too, or press "Try the 3D scene anyway".
 */
export const sceneAsked = (): boolean => new URLSearchParams(window.location.search).get("scene") === "3d";
