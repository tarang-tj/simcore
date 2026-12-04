// The flat fallback and the quiet start: what the page does when the scene cannot be drawn, when the
// graphics context is lost, when the visitor asked for less motion, and when there is one run only.
import { check } from "../browser.mjs";
import { DRAWN, sceneShows } from "./drawn.mjs";
import { figures, FRAMES, stored, text } from "./expect.mjs";
import { flatShows } from "./flat.mjs";
import { IDLE } from "./scene.mjs";

const button = (words) => `[...document.querySelectorAll(".hint button")].find((b) => b.textContent === ${JSON.stringify(words)})`;

/** The graphics context is taken away while the scene is on screen. */
export async function lostContext({ run, until }, { runs, views }) {
  await until(`document.querySelector("canvas.scene")`, "the scene");
  const shown = await run(`document.querySelector("#run").value`);
  await run(`document.querySelector("canvas.scene").getContext("webgl2").getExtension("WEBGL_lose_context").loseContext()`);
  await until(`document.querySelector(".flat figure canvas") && !document.querySelector("canvas.scene")`, "the flat globe after the context is lost");
  check((await run(text(".hint"))).includes("the graphics context was lost"), "when the graphics context is lost the flat globe appears and the page says why");
  await figures(run, views[shown], runs, "after the context was lost");
  // a new drawing surface can be asked for: the page offers the scene again and it draws the run again
  check(await run(`Boolean(${button("Try the 3D globe again")})`), "after a lost context the page offers to try the 3D globe again");
  await run(`${button("Try the 3D globe again")}.click()`);
  await until(`document.querySelector("canvas.scene") && ${FRAMES} > 0 && ${IDLE}`, "the scene to come back after a lost context", 240000);
  await sceneShows(run, views[shown], "after the 3D globe is tried again");
}

/** A browser that draws WebGL in software, with nothing in the address asking for the scene: the flat view, and why. */
export async function softwareDrawing({ run, until }) {
  await until(`document.querySelector(".flat figure canvas")`, "the flat globe in a browser that draws in software", 60000);
  const hint = await run(text(".hint"));
  check(!(await run(`Boolean(document.querySelector("canvas.scene"))`)) && hint.includes("draws 3D in software") && hint.includes("a few frames a second"),
        "a browser that draws 3D in software starts on the flat globe and the page says why");
  check(await run(`Boolean(${button("Try the 3D scene anyway")})`), "the page offers to try the 3D scene anyway");
  await run(`${button("Try the 3D scene anyway")}.click()`);
  await until(`document.querySelector("canvas.scene") && ${FRAMES} > 0`, "the scene when it is asked for anyway", 60000);
  check(true, "asking for the 3D scene anyway draws it");
}

/**
 * The page opened afresh by a visitor who asked the system for less motion, on a screen with three device
 * pixels to a CSS pixel: the scene is drawn at twice the CSS size and no more, and nothing plays or flies by itself.
 */
export async function reducedMotion({ run, until, sleep, send }, url) {
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await send("Emulation.setDeviceMetricsOverride", { width: 480, height: 400, deviceScaleFactor: 3, mobile: false });
  await send("Page.navigate", { url });
  await until(`document.querySelector("canvas.scene") && ${FRAMES} > 0 && ${DRAWN}.first > 0`, "the scene under reduced motion", 120000);
  const size = await run(`(() => { const c = document.querySelector("canvas.scene"); return [window.devicePixelRatio, c.width, c.clientWidth, c.height, c.clientHeight, c.drawn().ratio]; })()`);
  check(size[0] === 3 && size[5] === 2 && Math.abs(size[1] - 2 * size[2]) <= 1 && Math.abs(size[3] - 2 * size[4]) <= 1,
        `at a device pixel ratio of 3 the scene is drawn at twice its CSS size, not three times (${size[1]} by ${size[3]} for ${size[2]} by ${size[4]})`);
  const first = (await run(DRAWN)).first;
  check(Math.abs(first - 3.25) < 0.01, `with reduced motion there is no opening camera move (the first picture is already from ${first.toFixed(2)} Earth radii)`);
  check((await run(`document.querySelector(".play").getAttribute("aria-label")`)) === "Play the clock", "with reduced motion the clock does not start by itself");
  await until(`document.querySelector("canvas.scene").dataset.idle === "1"`, "the scene to come to rest under reduced motion", 240000);
  const clock = await run(text(".clock"));
  const drawn = await run(FRAMES);
  await sleep(3000);
  check((await run(text(".clock"))) === clock && (await run(FRAMES)) === drawn,
        `with reduced motion the scene is drawn (${drawn} frames) and then stays still`);
  await run(`document.querySelector(".play").click()`);
  await until(`${text(".clock")} !== ${JSON.stringify(clock)}`, "the clock to play when asked", 30000);
  check(true, "with reduced motion the clock still plays when the visitor asks");
  await send("Emulation.setEmulatedMedia", { features: [] });
  await send("Emulation.clearDeviceMetricsOverride");
}

/** A browser with no 3D drawing at all: the same page, flat, with the same figures. */
export async function noWebGL({ run, until, sleep }) {
  await until(`document.querySelector(".flat figure canvas")`, "the flat globe without WebGL", 60000);
  const { runs, views } = await stored(await run("location.origin"));
  check(!(await run(`Boolean(document.querySelector("canvas.scene"))`)), "without WebGL the flat globe is shown in place of the scene");
  const hint = await run(text(".hint"));
  check(hint.includes("no WebGL") && !(await run(`Boolean(document.querySelector(".hint button"))`)), "without WebGL the page says why it is flat and does not offer a scene it cannot draw");
  await run(`document.querySelector(".play").click()`);
  await until(`document.querySelector(".play").getAttribute("aria-label") === "Play the clock"`, "the clock to pause");
  await figures(run, views[await run(`document.querySelector("#run").value`)], runs, "without WebGL");
  check((await run(`document.querySelectorAll(".warn").length`)) === 0, "without WebGL no warning is shown");
  await flatShows({ run, until, sleep }, views[await run(`document.querySelector("#run").value`)], "without WebGL");
}

/** A runs folder with one coverage run: the comparison says so and says how to make a second. */
export async function oneRun({ run, until }) {
  await until(`document.querySelector(".compare")`, "the comparison panel", 60000);
  const empty = await run(text('[data-compare="empty"]'));
  check(empty !== null && empty.includes("nothing to compare yet") && empty.includes("simcore run"),
        "with one stored run the comparison says there is nothing to compare yet and how to make a second run");
  check((await run(`document.querySelectorAll(".case").length`)) === 0 && (await run(`document.querySelector("#beside").options.length`)) === 1,
        "with one stored run no comparison row and no second run is offered");
}
