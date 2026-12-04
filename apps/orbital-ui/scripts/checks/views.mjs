// The three views and everything the old page could do: the region map, the report, the assumptions,
// the second run beside the first, the comparison of their numbers, and the flat view of the globe.
import { check } from "../browser.mjs";
import { sceneShows } from "./drawn.mjs";
import { drag, figures, FRAMES, PICTURE, text } from "./expect.mjs";
import { flatShows } from "./flat.mjs";
import { IDLE } from "./scene.mjs";

const drawnAgain = (until) => until(`document.querySelector("canvas.scene") && ${FRAMES} > 0 && ${IDLE}`, "the scene to be drawn", 240000);

const tab = (name) => `document.querySelector("#tab-${name}").click()`;
const selected = (name) => `document.querySelector("#tab-${name}").getAttribute("aria-selected") === "true"`;
const inHtml = (value) => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

/** `second` is a stored run on the same timeline whose numbers and sky differ from the first run's. */
export async function viewChecks({ run, until, sleep, send }, { runs, views }, first, second) {
  const view = views[first];
  const base = await run("location.origin");

  // Region: the flat map, captioned, at the region or the world. Leaving the Globe releases the scene.
  const scenes = await run(`window.orbitalScenes()`);
  await run(tab("region"));
  await until(`${selected("region")} && document.querySelectorAll("figure canvas").length === 1`, "the region map");
  check(!(await run(`Boolean(document.querySelector("canvas.scene"))`)), "the Region tab shows the flat map in place of the scene");
  const left = await run(`window.orbitalScenes()`);
  check(left.released === scenes.released + 1 && left.released === left.made && left.geometries === 0 && left.textures === 0,
        `leaving the Globe releases the scene: the renderer is left holding no shapes and no pictures (${left.released} of ${left.made} scenes released, ${left.geometries} geometries, ${left.textures} textures)`);
  const caption = await run(text("figcaption"));
  check(caption.includes(view.name) && /seed \d+, run 0/.test(caption) && caption.includes(`grid mask ${view.mask_deg} degrees, station mask ${view.stations[0].mask_deg} degrees`),
        "the map is captioned with its scenario, seed and both masks");
  check(/designed orbits|TLE dates/.test(caption), "the caption says where the elements come from");
  const region = await run(PICTURE("figure canvas"));
  await run(`setControl(document.querySelector(".day input"), "40")`);
  await until(`${PICTURE("figure canvas")} !== ${JSON.stringify(region)}`, "the map to follow the clock");
  check((await run(text("figcaption"))).includes(view.frame_times[40]), "moving the day strip redraws the map and its caption follows the time");
  const at40 = await run(PICTURE("figure canvas"));
  await run(`setControl(document.querySelector("#zoom"), "world")`);
  await until(`${PICTURE("figure canvas")} !== ${JSON.stringify(at40)}`, "the world map");
  await run(`setControl(document.querySelector("#zoom"), "region")`);
  await until(`${PICTURE("figure canvas")} === ${JSON.stringify(at40)}`, "the region map to come back");
  check(true, "switching to the world map and back redraws the same region map");

  // Report: the stored report, the run's identity and the assumptions
  await run(tab("report"));
  await until(`${selected("report")} && document.querySelector(".report")`, "the report view");
  const report = await run(`document.querySelector(".report a.button").href`);
  check(report === `${base}/api/runs/${encodeURIComponent(first)}/report`, "the Report tab links to this run's stored report");
  check((await (await fetch(report)).text()).includes("How to trace this report"), "the report link opens the stored report");
  check((await run(`document.querySelector("iframe.stored").getAttribute("src")`)) === view.report, "the stored report is also shown in the page");
  const identity = await run(text(".report .mono"));
  check(identity.includes(view.run_id) && identity.includes(view.results_sha256), "the run id and the results hash are shown");
  const listed = await run(`[...document.querySelectorAll(".assumptions li")].map((li) => li.textContent)`);
  check(listed.length > 0 && JSON.stringify(listed) === JSON.stringify(view.assumptions), `all ${listed.length} assumptions are listed as stored`);
  await run(tab("globe"));
  await until(`${selected("globe")} && document.querySelector("canvas.scene")`, "the scene to come back");
  await run(`document.querySelector(".trust button").click()`);
  await until(`${selected("report")} && document.activeElement?.id === "assumptions"`, "the assumptions link to land on the list");
  check(true, "the assumptions link in the trust line opens the list of assumptions");

  // the flat view on request, and back
  await run(tab("globe"));
  await until(`document.querySelector("canvas.scene")`, "the scene");
  await run(`[...document.querySelectorAll(".hint button")].find((b) => b.textContent === "Show the flat view").click()`);
  await until(`document.querySelector(".flat figure canvas") && !document.querySelector("canvas.scene")`, "the flat globe");
  check((await run(text(".hint"))).includes("You asked for the flat view."), "asking for the flat view shows the flat globe and says why");
  await figures(run, view, runs, "flat view");
  await flatShows({ run, until, sleep }, view, "flat view");
  const flat = await run(PICTURE(".flat canvas"));
  await drag(send, run, ".flat canvas", 120);
  await until(`${PICTURE(".flat canvas")} !== ${JSON.stringify(flat)}`, "the flat globe to turn");
  check(true, "dragging the flat globe turns it");
  await run(`[...document.querySelectorAll(".hint button")].find((b) => b.textContent === "Show the 3D globe").click()`);
  await until(`document.querySelector("canvas.scene")`, "the scene to return");
  check(true, "the 3D globe can be brought back");

  // a second run beside the first, on the same clock
  await run(`setControl(document.querySelector("#beside"), ${JSON.stringify(second)})`);
  await until(`document.querySelector(".seg")`, "the choice between the two runs");
  const compare = await run(`[...document.querySelectorAll("a.button")].find((a) => a.textContent.includes("Compare"))?.href`);
  check(compare && compare.includes("/api/compare?run="), "the comparison link appears when two runs are picked");
  const page = await (await fetch(compare)).text();
  check(page.includes("Results side by side") && [view.name, views[second].name].every((name) => page.includes(inHtml(name))),
        "the comparison link opens a comparison that names both runs in full");
  await run(tab("region"));
  await until(`document.querySelectorAll("figure canvas").length === 2`, "both maps");
  const names = await run(`[...document.querySelectorAll(".run h2")].map((h) => h.textContent)`);
  check(names[0] === view.name && names[1] === views[second].name, `the Region tab shows the two runs side by side on one clock (${names.join(" | ")})`);
  await run(tab("globe"));
  // at a moment when the second run's station has a satellite in view, so its sight lines are checked too
  const lines = views[second].stations[0].visible.findIndex((rows, f) => f > 0 && rows.length > 0);
  await run(`setControl(document.querySelector(".day input"), "${Math.max(lines, 1)}")`);
  await run(`[...document.querySelectorAll(".seg button")].find((b) => b.textContent === "Second run").click()`);
  await until(`document.querySelector("canvas.scene")?.getAttribute("aria-label").includes(${JSON.stringify(views[second].name)})`, "the scene to show the second run");
  await figures(run, views[second], runs, "second run");
  await drawnAgain(until);
  await sceneShows(run, views[second], "second run");
  // this run has two stations of one name: each has its own tag and its own entry on the day strip
  const twins = views[second].stations;
  const [tags, options] = await run(`[document.querySelectorAll(".sky .tag").length, document.querySelectorAll('select[aria-label="Station on the day strip"] option').length]`);
  check(twins.length === 2 && twins[0].name === twins[1].name && tags === 2 && options === 2,
        `two stations that share a name each get a tag and an entry on the day strip (${tags} tags, ${options} entries for ${twins.length} stations)`);
  await run(`[...document.querySelectorAll(".seg button")].find((b) => b.textContent === "First run").click()`);
  await until(`document.querySelector("canvas.scene")?.getAttribute("aria-label").includes(${JSON.stringify(view.name)})`, "the scene to show the first run again");
  await drawnAgain(until);
  await sceneShows(run, view, "first run again");
  await run(`[...document.querySelectorAll(".seg button")].find((b) => b.textContent === "Second run").click()`);
  await until(`document.querySelector("canvas.scene")?.getAttribute("aria-label").includes(${JSON.stringify(views[second].name)})`, "the scene to show the second run");
  check((await run(`document.querySelectorAll(".warn").length`)) === 0, "no warning is shown");

  // picking as the first run the one shown beside it must not show it twice
  await run(`setControl(document.querySelector("#run"), ${JSON.stringify(second)})`);
  await until(`document.querySelector("canvas.scene")?.getAttribute("aria-label").includes(${JSON.stringify(views[second].name)}) && !document.querySelector(".seg")`, "the chosen run alone");
  await sleep(1000);
  check((await run(`document.querySelector("#beside").value`)) === "" && !(await run(`Boolean(document.querySelector(".seg"))`)),
        "choosing the second run as the first leaves one run, not the same run twice");
  await figures(run, views[second], runs, "after the switch");
  await drawnAgain(until);
  await sceneShows(run, views[second], "after the switch");
}
