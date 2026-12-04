// Layout at two widths: 1440 pixels, where the panels lie over the edges of the scene, and 390 pixels, where
// they stack under it. At both, a station's tag must never lie over a panel or be cut off by the scene's edge.
import { check } from "../browser.mjs";
import { wheel } from "./expect.mjs";
import { IDLE } from "./scene.mjs";
import { steer, tagsPlaced } from "./tags.mjs";

async function resized({ until, send }, width, height) {
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  await until(`window.innerWidth === ${width}`, `the window to be ${width} pixels wide`);
  await until(IDLE, "the scene to be redrawn at the new size", 240000);
}

// How far to drag for the station to land at x: a point on the Earth follows the pointer, a little faster.
const toX = (want) => (seen) => [(want(seen) - seen.stations[0].x) / 1.3, seen.stations[0].y < 60 ? 80 : seen.stations[0].y > seen.height - 60 ? -80 : 0];
const inSight = (s) => s.angle < s.horizon - 2;

/** At 1440 pixels the long station name is beside the right panel, then under it. */
export async function wideChecks(page, view) {
  await resized(page, 1440, 900);
  const beside = await steer(page, view, (seen) => { const s = seen.stations[0]; return inSight(s) && s.x > seen.right - 150 && s.x < seen.right - 20 && s.y > 30 && s.y < seen.height - 30; },
                             toX((seen) => seen.right - 85), "the station is just left of the right panel");
  const near = await tagsPlaced(page.run, view, "at 1440 pixels, station beside the right panel");
  check(near.tags[0].shown && near.tags[0].box.right <= beside.canvas.left + beside.right + 1,
        `at 1440 pixels a station ${Math.round(beside.right - beside.stations[0].x)} px from the right panel keeps its tag, which stops at the panel's edge (tag ends at ${Math.round(near.tags[0].box.right)}, panel starts at ${Math.round(beside.canvas.left + beside.right)})`);
  // from closer in, the Earth reaches well under the panels
  await wheel(page.send, page.run, "canvas.scene", -600);
  await page.until(`Math.hypot(...document.querySelector("canvas.scene").drawn().camera) < 2.6 && ${IDLE}`, "the camera to come closer", 240000);
  await steer(page, view, (seen) => { const s = seen.stations[0]; return inSight(s) && s.x > seen.right + 25 && s.x < seen.width - 20; },
              toX((seen) => seen.right + 90), "the station is under the right panel");
  const under = await tagsPlaced(page.run, view, "at 1440 pixels, station under the right panel");
  check(!under.tags[0].shown, "at 1440 pixels a station under the right panel has no tag lying over the panel");
  await wheel(page.send, page.run, "canvas.scene", 600);
  await page.until(`Math.hypot(...document.querySelector("canvas.scene").drawn().camera) > 3.1 && ${IDLE}`, "the camera to go back", 240000);
  await steer(page, view, (seen) => Math.abs(seen.stations[0].x - (seen.left + seen.right) / 2) < 80 && inSight(seen.stations[0]),
              toX((seen) => (seen.left + seen.right) / 2), "the station is back in the middle");
  await page.send("Emulation.clearDeviceMetricsOverride");
}

/** At 390 pixels wide nothing spills sideways, the panels sit under the scene, and the tag stays inside the scene. */
export async function narrowChecks(page, view) {
  const { run, send } = page;
  await resized(page, 390, 844);
  const layout = await run(`(() => { const box = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return { top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
    return { wide: document.documentElement.scrollWidth, inner: document.documentElement.clientWidth, scene: box("canvas.scene"), strip: box(".strip"), answer: box(".answer"), compare: box(".compare") }; })()`);
  check(layout.wide <= 390, `at 390 pixels wide nothing spills sideways (the page is ${layout.wide} wide)`);
  // a scroll bar may take a few pixels of the 390, so the scene is measured against what is left
  check(layout.scene.width >= layout.inner - 1 && layout.inner >= 370 && layout.scene.height >= 300, `at 390 pixels the scene keeps the full width (${Math.round(layout.scene.width)} of ${layout.inner}, ${Math.round(layout.scene.height)} high)`);
  check(layout.strip.top >= layout.scene.bottom - 1 && layout.answer.top >= layout.strip.bottom - 1 && layout.compare.top >= layout.answer.bottom - 1,
        "at 390 pixels the day strip and the panels stack under the scene");
  await steer(page, view, (seen) => { const s = seen.stations[0]; return inSight(s) && s.x > seen.width - 130 && s.x < seen.width - 20 && s.y > 30 && s.y < seen.height - 30; },
              toX((seen) => seen.width - 70), "the station is near the right edge of the narrow scene");
  const edge = await tagsPlaced(run, view, "at 390 pixels, station near the right edge");
  check(edge.tags[0].shown && edge.tags[0].box.right <= edge.canvas.right + 1, `at 390 pixels the tag of a station near the right edge stays whole inside the scene (it ends at ${Math.round(edge.tags[0].box.right)} of ${Math.round(edge.canvas.right)})`);
  await steer(page, view, (seen) => Math.abs(seen.stations[0].x - seen.width / 2) < 70 && inSight(seen.stations[0]), toX((seen) => seen.width / 2), "the station is back in the middle");
  await send("Emulation.clearDeviceMetricsOverride");
}
