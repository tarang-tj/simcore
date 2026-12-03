// Drive the interface in a real Chrome and check that what a person does has the effect it should.
//   node scripts/browser-check.mjs http://127.0.0.1:<port>/
// The API must be running and must hold at least two stored coverage runs on the same timeline.
import { check, withPage } from "./browser.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage: node scripts/browser-check.mjs <address of the running interface>");
  process.exit(2);
}

const PICTURE = (index) => `document.querySelectorAll("canvas")[${index}].toDataURL()`;

await withPage(url, async ({ run, until, sleep }) => {
  await until(`document.querySelectorAll("canvas").length === 2`, "the first run's map and globe");
  check((await run(`document.querySelector("h1").textContent`)) === "Constellation viewer", "the page title is shown");
  const options = await run(`document.querySelectorAll("select")[0].options.length`);
  check(options >= 2, `the run list offers ${options} stored runs`);
  const name = await run(`document.querySelector(".run h2").textContent`);
  const caption = await run(`document.querySelector("figcaption").textContent`);
  check(caption.includes(name) && /seed \d+, run 0/.test(caption) && caption.includes("mask"),
        "each chart is captioned with its scenario, seed and mask");
  check(/designed orbits|TLE dates/.test(caption), "the caption says where the elements come from");

  // the timeline
  const frames = Number(await run(`document.querySelector('input[type="range"]').max`)) + 1;
  check(frames > 100, `the timeline has ${frames} frames`);
  const clock0 = await run(`document.querySelector(".clock").textContent`);
  const map0 = await run(PICTURE(0));
  await run(`setControl(document.querySelector('input[type="range"]'), "100")`);
  await until(`document.querySelector(".clock").textContent !== ${JSON.stringify(clock0)}`, "the clock to move");
  const clock100 = await run(`document.querySelector(".clock").textContent`);
  check(clock100.endsWith("UTC") && clock100 !== clock0, `moving the slider changes the time (${clock0} to ${clock100})`);
  check((await run(PICTURE(0))) !== map0, "moving the slider redraws the map");
  check((await run(`document.querySelector("figcaption").textContent`)).includes(clock100), "the caption follows the time");

  // world and region
  const region = await run(PICTURE(0));
  await run(`setControl(document.querySelectorAll("select")[2], "world")`);
  await sleep(300);
  check((await run(PICTURE(0))) !== region, "switching to the world map redraws it");
  await run(`setControl(document.querySelectorAll("select")[2], "region")`);
  await until(`${PICTURE(0)} === ${JSON.stringify(region)}`, "the region map to come back");
  check((await run(PICTURE(0))) === region, "switching back to the region redraws the same map as before");

  // dragging the globe
  const globe = await run(PICTURE(1));
  await run(`(() => {
    const canvas = document.querySelectorAll("canvas")[1];
    const box = canvas.getBoundingClientRect();
    const at = (type, dx) => canvas.dispatchEvent(new PointerEvent(type, {
      bubbles: true, pointerId: 1, clientX: box.left + box.width / 2 + dx, clientY: box.top + box.height / 2 }));
    canvas.setPointerCapture = () => {};
    at("pointerdown", 0); at("pointermove", 120); at("pointerup", 120);
  })()`);
  await sleep(300);
  check((await run(PICTURE(1))) !== globe, "dragging the globe turns it");

  // play and pause
  await run(`document.querySelector("button").click()`);
  await until(`document.querySelector("button").textContent === "Pause"`, "the button to say Pause");
  await until(`document.querySelector(".clock").textContent !== ${JSON.stringify(clock100)}`, "time to advance while playing");
  await run(`document.querySelector("button").click()`);
  await until(`document.querySelector("button").textContent === "Play"`, "the button to say Play");
  const stopped = await run(`document.querySelector(".clock").textContent`);
  await sleep(500);
  check((await run(`document.querySelector(".clock").textContent`)) === stopped, "pausing stops the clock");

  // a second run beside the first
  const second = await run(`document.querySelectorAll("select")[1].options[1].value`);
  await run(`setControl(document.querySelectorAll("select")[1], ${JSON.stringify(second)})`);
  await until(`document.querySelectorAll("canvas").length === 4`, "the second run's map and globe");
  const names = await run(`[...document.querySelectorAll(".run h2")].map((h) => h.textContent)`);
  check(names.length === 2 && names[0] !== names[1], `two runs are shown side by side (${names.join(" | ")})`);
  const compare = await run(`[...document.querySelectorAll("a.button")].find((a) => a.textContent.includes("Compare"))?.href`);
  check(compare && compare.includes("/api/compare?run="), "the comparison link appears when two runs are picked");
  const page = await (await fetch(compare)).text();
  const inHtml = (text) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  check(page.includes("Results side by side") && names.every((one) => page.includes(inHtml(one))),
        "the comparison link opens a comparison that names both runs in full");
  const report = await run(`document.querySelector(".run a.button").href`);
  const reportPage = await (await fetch(report)).text();
  check(reportPage.includes("How to trace this report"), "the report link opens the stored report");
  check((await run(`document.querySelectorAll(".warn").length`)) === 0, "no warning is shown");

  // picking as the first run the one shown beside it must not draw it twice
  await run(`setControl(document.querySelectorAll("select")[0], ${JSON.stringify(second)})`);
  await until(`document.querySelector(".run h2")?.textContent === ${JSON.stringify(names[1])}`, "the chosen run to be drawn");
  await sleep(1500); // long enough for a second copy of the run to be loaded and drawn, if the page would draw one
  check((await run(`document.querySelectorAll(".run").length`)) === 1 &&
        (await run(`document.querySelectorAll("select")[1].value`)) === "" &&
        (await run(`document.querySelector(".run h2").textContent`)) === names[1],
        "choosing the second run as the first leaves one panel, not the same run twice");
});
console.log("browser check passed");
