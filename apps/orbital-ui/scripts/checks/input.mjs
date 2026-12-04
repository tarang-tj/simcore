// Real input and real time: a pointer on the day strip, the mouse wheel, the clock's pace when frames are
// slow, the picture and the panels at the same moment while it plays, and the tag at the Earth's horizon.
import { check } from "../browser.mjs";
import { DRAWN } from "./drawn.mjs";
import { click, drag, text, wheel } from "./expect.mjs";
import { IDLE } from "./scene.mjs";
import { steer, tagsPlaced } from "./tags.mjs";

const DISTANCE = `Math.hypot(...${DRAWN}.camera)`;
const PLAY = (label) => `document.querySelector(".play").getAttribute("aria-label") === "${label} the clock"`;

/** The clock is paused when this starts and when it ends. */
export async function inputChecks(page, view) {
  const { run, until, sleep, send } = page;
  // A real click and a real drag on the day strip. The strip is a range control: its middle is the middle of
  // the day to within one stored frame, and three quarters along is three quarters of the day.
  const last = view.frame_times.length - 1;
  const lands = async (share, what) => {
    const want = [Math.floor(share * last), Math.ceil(share * last)].map((frame) => view.frame_times[frame].slice(11));
    await until(`${JSON.stringify(want)}.includes(${text(".clock")})`, `${what} to move the clock to ${want.join(" or ")}`);
    check(true, `${what} moves the clock to ${await run(text(".clock"))} (${Math.round(share * 100)}% of the day)`);
  };
  await click(send, run, ".day", [0.5, 0.5]);
  await lands(0.5, "a real click in the middle of the day strip");
  const width = (await run(`document.querySelector(".day").getBoundingClientRect().width`));
  await drag(send, run, ".day", width * 0.25, 0, [0.5, 0.5]);
  await lands(0.75, "a real drag along the day strip to three quarters");

  // the wheel brings the camera closer and takes it away again
  await until(IDLE, "the scene to rest before the wheel", 240000);
  const before = await run(DISTANCE);
  await wheel(send, run, "canvas.scene", -300);
  await until(`${DISTANCE} < ${before - 0.2}`, "the wheel to bring the camera closer", 30000);
  const closer = await run(DISTANCE);
  await wheel(send, run, "canvas.scene", 300);
  await until(`${DISTANCE} > ${closer + 0.2}`, "the wheel to take the camera away", 30000);
  check(true, `the mouse wheel changes the camera distance (${before.toFixed(2)} to ${closer.toFixed(2)} and back to ${(await run(DISTANCE)).toFixed(2)})`);

  // The tag at the horizon. From further out the gap between "the station is in sight" and a rule that hides
  // the tag too early is wide enough to stand in: the station is put there and the tag must still be shown.
  await wheel(send, run, "canvas.scene", 640);
  await until(`${DISTANCE} > 4.2 && ${IDLE}`, "the camera to move out", 240000);
  const degrees = (seen) => 180 / seen.height; // one pixel of drag turns the Earth this many degrees
  const inStrip = (s, seen) => s.x > seen.left + 30 && s.x < seen.right - 30;
  const middle = (seen) => (seen.left + seen.right) / 2;
  await steer(page, view, (seen) => Math.abs(seen.stations[0].x - middle(seen)) < 60 || seen.stations[0].angle > seen.stations[0].horizon,
              (seen) => [(middle(seen) - seen.stations[0].x) / 1.2, 0], "the station is in the middle of the clear strip");
  const gap = (s) => [s.old + 0.5, s.horizon - 0.5];
  await steer(page, view, (seen) => { const s = seen.stations[0]; return s.angle > gap(s)[0] && s.angle < gap(s)[1] && inStrip(s, seen) && s.y > 15; },
              (seen) => { const s = seen.stations[0]; return [(middle(seen) - s.x) / 1.2, -((gap(s)[0] + gap(s)[1]) / 2 - s.angle) / degrees(seen)]; },
              "the station is just inside the horizon");
  const edge = await tagsPlaced(run, view, "just inside the horizon");
  check(edge.tags[0].shown, `a station ${edge.stations[0].angle.toFixed(1)} degrees from the centre of view, inside the horizon at ${edge.stations[0].horizon.toFixed(1)}, keeps its tag`);
  await steer(page, view, (seen) => seen.stations[0].angle > seen.stations[0].horizon + 1.5,
              (seen) => [0, -(seen.stations[0].horizon + 3 - seen.stations[0].angle) / degrees(seen)], "the station is behind the horizon");
  const gone = await tagsPlaced(run, view, "behind the horizon");
  check(!gone.tags[0].shown, "a station that has gone round the back of the Earth loses its tag");
  await steer(page, view, (seen) => seen.stations[0].angle < 40, (seen) => [0, (seen.stations[0].angle - 25) / degrees(seen)], "the station is back in view");
  await wheel(send, run, "canvas.scene", -640);
  await until(`${DISTANCE} < 3.6 && ${IDLE}`, "the camera to come back", 240000);

  // The clock keeps real time when frames are slow. Every animation frame is held up for 300 ms, which is
  // slower than software drawing at its worst; the clock must still cover 1.5 stored frames a second.
  const station = view.stations[0];
  // start just before a frame where the number of satellites the station sees changes, so the looks below cross it
  const change = view.frame_times.findIndex((_, f) => f > 2 && f < last - 8 && station.visible[f].length !== station.visible[f + 1].length);
  await run(`setControl(document.querySelector(".day input"), "${Math.max(change - 1, 0)}")`);
  await run(`window.slow = true; (function hold() { const end = performance.now() + 300; while (performance.now() < end); if (window.slow) requestAnimationFrame(hold); })()`);
  await run(`document.querySelector(".play").click()`);
  await until(PLAY("Pause"), "the clock to play");
  // The pace is judged against the animation frames the browser really gave, not against the wall clock: on a
  // loaded machine a frame can take longer than the half second the clock will carry, and the clock is then
  // right to fall behind. Each animation frame notes its time stamp and where the playhead stands.
  await run(`window.paced = []; requestAnimationFrame(function note(now) { window.paced.push([now, parseFloat(document.querySelector(".day .head").style.left) / 100 * ${view.frame_times.length}]);
    if (window.slow) requestAnimationFrame(note); })`);
  await sleep(6700);
  await run(`window.slow = false`);
  const paced = (await run(`window.paced`)).slice(2); // the first frames after the start are left out
  let owed = 0;
  for (let k = 1; k < paced.length; k++) owed += Math.min((paced[k][0] - paced[k - 1][0]) / 1000, 0.5) * 1.5;
  const went = paced.length ? paced[paced.length - 1][1] - paced[0][1] : 0;
  const between = paced.length > 1 ? (paced[paced.length - 1][0] - paced[0][0]) / (paced.length - 1) : 0;
  check(paced.length >= 6 && between >= 250 && owed > 3 && Math.abs(went / owed - 1) < 0.15,
        `with every animation frame held up (${Math.round(between)} ms apart) the clock still covers 1.5 stored frames a second of the time those frames carried (${went.toFixed(2)} stored frames against ${owed.toFixed(2)} owed, over ${paced.length} frames)`);

  // While it plays, the picture and the panels are the same moment: at every look the frame the scene drew,
  // its sight lines and its teal posts agree with the clock, the tag and the count. The camera is set
  // gliding first, so the scene already has a frame on order when the clock starts.
  await run(`document.querySelector(".play").click()`);
  await until(PLAY("Play"), "the clock to pause");
  await drag(send, run, "canvas.scene", 40);
  await run(`document.querySelector(".play").click()`);
  const looks = [];
  for (let k = 0; k < 60; k++) {
    looks.push(await run(`(() => { const d = ${DRAWN}; return { drawn: d.frame, t: d.t, lines: d.links.length, teal: d.posts["5ee6c8"] ?? 0,
      clock: Number(document.querySelector(".day input").value), tag: document.querySelector(".tag").textContent, seen: document.querySelector('[data-figure="seen"]').textContent }; })()`));
    await sleep(60);
  }
  await run(`document.querySelector(".play").click()`);
  await until(PLAY("Play"), "the clock to pause");
  // from the middle of a step on, a satellite the next stored frame no longer lists has lost its line
  const linesAt = (look) => station.visible[look.clock].filter((index) => look.t - look.clock < 0.5 || (station.visible[look.clock + 1] ?? station.visible[look.clock]).includes(index)).length;
  const apart = looks.filter((look) => look.drawn !== look.clock || look.lines !== linesAt(look) || look.teal !== view.grid_seen[look.clock] ||
    !look.seen.startsWith(`${view.grid_seen[look.clock]} of `) || !look.tag.endsWith(station.count[look.clock] > 0 ? `${station.count[look.clock]} in view` : station.out[look.clock] === "1" ? "out of service" : "waiting"));
  const crossed = new Set(looks.map((look) => look.clock)).size - 1;
  check(crossed >= 2 && apart.length === 0, `while the clock plays, the scene's frame, lines and posts agree with the clock, the tag and the count at all 60 looks across ${crossed} frame changes (${apart.length} disagree${apart.length ? `: the scene drew frame ${apart[0].drawn} while the clock showed ${apart[0].clock}` : ""})`);
  await until(IDLE, "the scene to rest", 240000);
}
