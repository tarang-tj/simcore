// The three-dimensional scene and the clock: it draws, it moves by itself, the strip moves it, pause holds it,
// and it stops working when nothing changes or the tab is hidden.
import { check } from "../browser.mjs";
import { DRAWN, sceneShows } from "./drawn.mjs";
import { drag, figures, FRAMES, PICTURE, press, text } from "./expect.mjs";
import { tagsPlaced } from "./tags.mjs";

export const IDLE = `document.querySelector("canvas.scene").dataset.idle === "1"`;
const DISTANCE = `Math.hypot(...${DRAWN}.camera)`;

/**
 * Wait until the scene has no frame on order, then check that none is drawn after that either. Software
 * drawing on a busy machine can take seconds a frame, so the wait is long; a scene that never rests fails it.
 */
export async function settles(run, until, sleep, what) {
  await until(IDLE, `the scene to come to rest (${what})`, 240000);
  const before = await run(FRAMES);
  await sleep(3000);
  check((await run(IDLE)) && (await run(FRAMES)) === before, what);
}

export async function sceneChecks({ run, until, sleep, send }, { runs, views }) {
  await until(`document.querySelector("canvas.scene")`, "the three-dimensional scene");
  check((await run(text(".brand"))) === "simcore orbital", "the page is the orbital night pass");
  const first = await run(`document.querySelector("#run").value`);
  const view = views[first];
  check(runs.length >= 2 && view, `the run picker offers ${runs.length} stored coverage runs and starts on one of them`);

  // it is already moving when the page opens: the camera starts far out and comes in, measured, not flagged
  await until(`${FRAMES} > 0 && ${DRAWN}.first > 0`, "the first picture of the run", 60000);
  const far = (await run(DRAWN)).first;
  await until(`${FRAMES} > 3`, "the scene to draw frames", 60000);
  const colours = await run(`(() => { const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d"); g.drawImage(document.querySelector("canvas.scene"), 0, 0, 64, 64);
    const d = g.getImageData(0, 0, 64, 64).data, seen = new Set();
    for (let k = 0; k < d.length; k += 4) seen.add((d[k] >> 3) + "," + (d[k + 1] >> 3) + "," + (d[k + 2] >> 3)); return seen.size; })()`);
  await until(`${DISTANCE} < 3.2501`, "the opening camera move to arrive", 60000);
  const arrived = await run(DISTANCE);
  check(far > 5 && Math.abs(arrived - 3.25) < 0.001, `the page opens with the camera move from far to near (camera distance ${far.toFixed(2)} at the first picture, ${arrived.toFixed(2)} at the end)`);
  check(colours > 40, `the scene canvas holds a picture, not a blank (${colours} distinct colours in a small sample)`);
  check((await run(`document.querySelector(".play").getAttribute("aria-label")`)) === "Pause the clock", "the clock is playing when the page opens, and the button offers to pause it");
  const opening = await run(text(".clock"));
  await until(`${text(".clock")} !== ${JSON.stringify(opening)}`, "the clock to advance by itself", 30000);
  check(true, "time advances by itself after the page opens");
  check((await run(`document.querySelector(".clock").getAttribute("role")`)) === null && (await run(`document.querySelector('[data-figure="seen"]').parentElement.getAttribute("role")`)) === null,
        "while the clock plays, the clock and the count that change with it are not announced as status messages");

  // pause holds the clock, and a paused scene with a still camera draws nothing
  await run(`document.querySelector(".play").click()`);
  await until(`document.querySelector(".play").getAttribute("aria-label") === "Play the clock"`, "the button to offer to play");
  check((await run(`document.querySelector(".play").getAttribute("aria-pressed")`)) === "false", "the play button says it is not pressed while paused");
  const held = await run(text(".clock"));
  await settles(run, until, sleep, "paused with a still camera, the scene stops drawing frames");
  check((await run(text(".clock"))) === held, `pause holds the clock (${held})`);
  check((await run(`document.querySelector(".clock").getAttribute("role")`)) === "status" && (await run(`document.querySelector('[data-figure="seen"]').parentElement.getAttribute("role")`)) === "status",
        "while the clock is paused, a change of the time or the count is announced");
  await figures(run, view, runs, "first run");
  await sceneShows(run, view, "first run");
  await tagsPlaced(run, view, "first run");

  // the day strip moves the clock, by script here and by key; a real pointer is used on it in input.mjs.
  // The frame gone to is one where the station sees satellites, and the next one too, so the lines are checked.
  const station = view.stations[0];
  const busy = view.frame_times.findIndex((_, f) => f > 30 && f < view.frame_times.length - 2 && station.visible[f].length > 0 && station.visible[f + 1].length > 0);
  if (busy < 0) throw new Error("check failed: the first run has no two frames in a row with a satellite in view of the station");
  const before = await run(PICTURE("canvas.scene"));
  await run(`setControl(document.querySelector(".day input"), "${busy}")`);
  await until(`${text(".clock")} === ${JSON.stringify(view.frame_times[busy].slice(11))}`, `the clock to jump to frame ${busy}`);
  check(true, `moving the day strip moves the clock to ${view.frame_times[busy]}`);
  await until(`${PICTURE("canvas.scene")} !== ${JSON.stringify(before)}`, "the scene to be redrawn at the new time", 30000);
  check(true, "moving the day strip redraws the scene");
  await figures(run, view, runs, `at frame ${busy}`);
  await until(`${DRAWN}.frame === ${busy} && ${IDLE}`, `the scene to draw frame ${busy}`, 60000);
  const here = await sceneShows(run, view, `at frame ${busy}`);
  await run(`document.querySelector(".day input").focus()`);
  await press(send, "ArrowRight", "ArrowRight", 39);
  await until(`${text(".clock")} === ${JSON.stringify(view.frame_times[busy + 1].slice(11))}`, "the arrow key to step the clock");
  check(true, "the right arrow key steps the day strip one stored frame");
  await until(`${DRAWN}.frame === ${busy + 1} && ${IDLE}`, `the scene to draw frame ${busy + 1}`, 60000);
  const next = await sceneShows(run, view, `at frame ${busy + 1}`);
  const moved = here.sats.filter((was, s) => was && next.sats[s] && Math.hypot(...was.map((v, n) => v - next.sats[s][n])) > 0.01).length;
  check(moved === view.sats_up[busy + 1], `from one stored frame to the next every satellite in orbit moves (${moved} of ${view.sats_up[busy + 1]} moved)`);
  // Late in a step a satellite about to leave has no line. The clock is run from a frame where one leaves and
  // stopped in the page, in the animation frame that first draws the second half of the step.
  const leaving = view.frame_times.findIndex((_, f) => f < view.frame_times.length - 1 && station.visible[f].some((index) => !station.visible[f + 1].includes(index)));
  if (leaving < 0) throw new Error("check failed: the first run has no frame after which a satellite leaves the station's view");
  let late = null;
  for (let attempt = 0; attempt < 12 && !late; attempt++) {
    await run(`setControl(document.querySelector(".day input"), "${leaving}")`);
    await until(`${DRAWN}.frame === ${leaving} && ${DRAWN}.t === ${leaving} && ${IDLE}`, `the scene to draw frame ${leaving}`, 60000);
    await run(`new Promise((done) => { const scene = document.querySelector("canvas.scene"), play = document.querySelector(".play"); play.click();
      const look = () => { if (scene.drawn().t - ${leaving} >= 0.5) { play.click(); done(true); } else requestAnimationFrame(look); }; requestAnimationFrame(look); })`);
    await until(IDLE, "the scene to rest after the clock is stopped", 60000);
    const drawn = await run(DRAWN);
    if (drawn.frame === leaving && drawn.t - leaving >= 0.5) late = drawn;
  }
  if (!late) throw new Error("check failed: the clock could not be stopped in the second half of a step in 12 tries");
  const kept = station.visible[leaving].filter((index) => station.visible[leaving + 1].includes(index)).length;
  const shown = await sceneShows(run, view, `late in frame ${leaving}`);
  check(shown.links.length < view.stations.reduce((sum, each) => sum + each.visible[leaving].length, 0) && kept < station.visible[leaving].length,
        `late in a step a satellite the next stored frame no longer lists has lost its sight line (${shown.links.length} lines at ${shown.t.toFixed(2)}, ${station.visible[leaving].length} listed at frame ${leaving})`);
  await run(`setControl(document.querySelector(".day input"), "${busy + 1}")`);
  await until(`${DRAWN}.frame === ${busy + 1} && ${IDLE}`, `the scene to draw frame ${busy + 1} again`, 60000);
  await run(`document.querySelector(".play").focus()`);
  await press(send, " ", "Space", 32);
  await until(`document.querySelector(".play").getAttribute("aria-label") === "Pause the clock"`, "the space key to start the clock");
  await press(send, " ", "Space", 32);
  await until(`document.querySelector(".play").getAttribute("aria-label") === "Play the clock"`, "the space key to stop the clock");
  check(true, "the play button works from the keyboard, and its label changes with its state");

  // the camera belongs to the visitor: a drag turns the Earth and draws frames even while paused
  await settles(run, until, sleep, "the scene is at rest again after the keys");
  const still = await run(PICTURE("canvas.scene"));
  const drawn = await run(FRAMES);
  await drag(send, run, "canvas.scene", 160);
  await until(`${FRAMES} > ${drawn}`, "the drag to draw frames", 30000);
  await until(`${PICTURE("canvas.scene")} !== ${JSON.stringify(still)}`, "the Earth to turn", 30000);
  check(true, "dragging the scene turns the Earth");
  await settles(run, until, sleep, "after the drag glides to a stop, the scene stops drawing again");
  await tagsPlaced(run, view, "after the drag");

  // a hidden tab does no work: the page is told it is hidden the way the browser tells it
  await run(`document.querySelector(".play").click()`);
  await until(`document.querySelector(".play").getAttribute("aria-label") === "Pause the clock"`, "the clock to play again");
  await run(`Object.defineProperty(document, "hidden", { configurable: true, get: () => true }); document.dispatchEvent(new Event("visibilitychange"))`);
  await sleep(1000); // the page stops at once; this lets a text update already under way land
  const hiddenClock = await run(text(".clock")), hiddenFrames = await run(FRAMES);
  await drag(send, run, "canvas.scene", -60); // even a nudge of the camera must not make a hidden page draw
  await sleep(2500);
  check((await run(text(".clock"))) === hiddenClock, "while the tab is hidden the clock stops, though it is set to play");
  check((await run(FRAMES)) === hiddenFrames, "while the tab is hidden the scene draws nothing, even when the camera is moved");
  await run(`delete document.hidden; document.dispatchEvent(new Event("visibilitychange"))`);
  await until(`${FRAMES} > ${hiddenFrames} && ${text(".clock")} !== ${JSON.stringify(hiddenClock)}`, "the scene and clock to resume", 30000);
  check(true, "when the tab is shown again the clock and the scene carry on");
  await run(`document.querySelector(".play").click()`);
  await until(`document.querySelector(".play").getAttribute("aria-label") === "Play the clock"`, "the clock to pause");
  return first;
}
