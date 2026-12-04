// Reading a run: the page says so while the API works, and a run already read in this visit is not asked for again.
import { check } from "../browser.mjs";
import { text } from "./expect.mjs";

// Every request for a picture is counted and held back for a second and a half, so the wait can be seen.
const SLOW = `(() => { window.pictures = 0; const real = window.fetch; window.realFetch = real;
  window.fetch = async (...args) => { if (String(args[0]).endsWith("/view")) { window.pictures++; await new Promise((done) => setTimeout(done, 1500)); } return real(...args); }; })()`;
const label = (name) => `document.querySelector("canvas.scene")?.getAttribute("aria-label").includes(${JSON.stringify(name)})`;

/** Starts and ends on the first run, with nothing beside it. `other` and `third` have not been opened yet. */
export async function loadingChecks({ run, until, sleep }, { views }, first, other, third) {
  await run(SLOW);
  await run(`setControl(document.querySelector("#run"), ${JSON.stringify(other)})`);
  await until(`document.querySelector('[data-reading="first"]')`, "the page to say it is reading the run", 1400);
  const reading = await run(text('[data-reading="first"]'));
  check(reading.startsWith("Reading this run.") && reading.includes("checking it against the stored numbers") && !(await run(`Boolean(document.querySelector(".answer"))`)),
        "while a run is being read the page says so and says what the API is doing, and shows no figures of another run");
  await until(label(views[other].name), "the run to arrive", 30000);
  check((await run("window.pictures")) === 1 && !(await run(`Boolean(document.querySelector("[data-reading]"))`)), "when the run arrives the reading line goes away");
  // back to the run the page opened with: it is drawn at once, from memory
  const back = await run(`(() => { setControl(document.querySelector("#run"), ${JSON.stringify(first)});
    return [Boolean(document.querySelector("[data-reading]")), Boolean(document.querySelector(".answer")), document.querySelector('[data-figure="gap"]')?.textContent]; })()`);
  await sleep(2000);
  check((await run("window.pictures")) === 1 && back[0] === false && back[1] === true && (await run(label(views[first].name))),
        `a run already read in this visit is shown again at once, without asking the API for it again (${await run("window.pictures")} picture asked for)`);
  // the second run says it is being read too
  await run(`setControl(document.querySelector("#beside"), ${JSON.stringify(third)})`);
  await until(`document.querySelector('[data-reading="second"]')`, "the page to say it is reading the second run", 1400);
  check((await run(text('[data-reading="second"]'))).startsWith("Reading the second run.") && (await run(`Boolean(document.querySelector(".answer"))`)), "while the second run is being read the page says so and keeps the first on screen");
  await until(`document.querySelector(".seg")`, "the second run to arrive", 30000);
  await run(`setControl(document.querySelector("#beside"), "")`);
  await run(`window.fetch = window.realFetch`);
}
