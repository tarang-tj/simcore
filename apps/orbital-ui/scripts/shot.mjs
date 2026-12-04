// Save a picture of the running interface as a person would see it.
//   node scripts/shot.mjs <address> <file.png> [width] [height] [seconds to wait] [flat | in-view] [part of a run's name]
// "flat" starts a browser with no WebGL. "in-view" asks for the scene (the address gets ?scene=3d, because
// headless Chrome draws in software), waits for the opening move, pauses the clock and goes to the first
// stored frame at which the first station has two satellites in view. A run is picked by part of its name.
import { writeFileSync } from "node:fs";
import { withPage } from "./browser.mjs";

const [address, file, width = "1440", height = "900", wait = "7", mode = "", name = ""] = process.argv.slice(2);
if (!address || !file) {
  console.error("usage: node scripts/shot.mjs <address> <file.png> [width] [height] [seconds to wait] [flat | in-view] [part of a run's name]");
  process.exit(2);
}
const url = mode === "flat" ? address : `${address}?scene=3d`;
const DRAWN = `document.querySelector("canvas.scene").drawn()`;
await withPage(
  url,
  async ({ until, sleep, send, run }) => {
    await send("Emulation.setDeviceMetricsOverride", { width: Number(width), height: Number(height), deviceScaleFactor: 1, mobile: false });
    await until(`document.querySelector(".answer h1")`, "the headline figure", 120000);
    if (name) {
      const id = await run(`[...document.querySelector("#run").options].find((o) => o.textContent.includes(${JSON.stringify(name)}))?.value ?? ""`);
      if (!id) throw new Error(`no stored run is named like "${name}"`);
      await run(`setControl(document.querySelector("#run"), ${JSON.stringify(id)})`);
      await until(`document.querySelector("#run").value === ${JSON.stringify(id)} && document.querySelector(".answer h1")`, "the chosen run", 120000);
    }
    if (mode === "in-view") {
      const id = await run(`document.querySelector("#run").value`);
      const view = await (await fetch(new URL(`/api/runs/${encodeURIComponent(id)}/view`, address))).json();
      const frame = view.stations[0].count.findIndex((count, f) => f > 5 && count >= 2);
      if (frame < 0) throw new Error("the first station never has two satellites in view in this run");
      await until(`${DRAWN}.first > 0 && Math.hypot(...${DRAWN}.camera) < 3.2501`, "the opening move to end", 120000);
      await run(`document.querySelector(".play").click()`);
      await run(`setControl(document.querySelector(".day input"), "${frame}")`);
      await until(`${DRAWN}.frame === ${frame} && document.querySelector("canvas.scene").dataset.idle === "1"`, `the scene to rest on frame ${frame}`, 120000);
      console.log(`paused on ${view.frame_times[frame]} UTC: ${view.stations[0].name} has ${view.stations[0].count[frame]} in view`);
    }
    await sleep(Number(wait) * 1000);
    const shot = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(file, Buffer.from(shot.result.data, "base64"));
    console.log(`${file}: ${await run("document.querySelector('canvas.scene')?.dataset.frames ?? 'flat'")} frames drawn`);
  },
  { webgl: mode !== "flat", width: Number(width), height: Number(height) },
);
