// Drive the interface in a real Chrome and check that what a person does has the effect it should, and that
// what the scene draws is what the API says.
//   node scripts/browser-check.mjs http://127.0.0.1:<port>/ http://127.0.0.1:<other port>/
// The first address must serve at least three stored coverage runs on the same timeline, one of them with a
// different longest gap and a different sky from the others; the second address exactly one run.
import { withPage } from "./browser.mjs";
import { stored } from "./checks/expect.mjs";
import { lostContext, noWebGL, oneRun, reducedMotion, softwareDrawing } from "./checks/fallback.mjs";
import { inputChecks } from "./checks/input.mjs";
import { narrowChecks, wideChecks } from "./checks/layout.mjs";
import { loadingChecks } from "./checks/loading.mjs";
import { sceneChecks } from "./checks/scene.mjs";
import { viewChecks } from "./checks/views.mjs";

const [url, single] = process.argv.slice(2);
if (!url || !single) {
  console.error("usage: node scripts/browser-check.mjs <address with three runs> <address with one run>");
  process.exit(2);
}
const data = await stored(url);
// Headless Chrome draws in software, and the page gives such a browser the flat view unless the address asks
// for the scene. `?scene=3d` is that request (src/scene/webgl.ts).
const scene = `${url}?scene=3d`;

await withPage(scene, async (page) => {
  const first = await sceneChecks(page, data);
  const view = data.views[first];
  // the run to put beside it: one whose numbers and sky differ, so a swap between the two cannot pass
  const differs = (row) => row.id !== first && row.medians.longest_gap_minutes !== view.summary.longest_gap_minutes &&
    data.views[row.id].sats.length !== view.sats.length && data.views[row.id].frame_times.join() === view.frame_times.join();
  const second = data.runs.find(differs)?.id;
  const third = data.runs.find((row) => row.id !== first && row.id !== second)?.id;
  if (!second || !third) throw new Error("check failed: the runs served do not include one that differs from the first and a third");
  await inputChecks(page, view);
  await wideChecks(page, view);
  await narrowChecks(page, view);
  await loadingChecks(page, data, first, third, second);
  await viewChecks(page, data, first, second);
  await lostContext(page, data);
  await reducedMotion(page, scene);
}, { width: 1100, height: 760 });
// The same page in a software-drawing browser with nothing in the address: the flat view by default.
await withPage(url, softwareDrawing, { width: 900, height: 700 });
// The same page in a browser that cannot draw in 3D at all.
await withPage(url, noWebGL, { webgl: false });
// A runs folder that holds one coverage run.
await withPage(single, oneRun, { webgl: false });
console.log("browser check passed");
