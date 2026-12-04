// A very small driver for a real Chrome, using only what Node 22 ships with (fetch and WebSocket).
// It starts headless Chrome with remote debugging, opens one page and lets a check script run
// JavaScript in it. No test framework and no package is installed for this.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CANDIDATES = [
  process.env.CHROME_BIN,
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean);

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const ANSWER_MS = Number(process.env.UI_CHECK_ANSWER_MS ?? 60000); // how long Chrome gets to answer one command

// Headless Chrome has no graphics card to draw the three-dimensional scene with, so it is told to draw it in
// software. With webgl: false it is told it has no 3D drawing at all, which is how the flat fallback is checked.
// With webgl: "hardware" it is left to use the graphics card, if the machine lets a headless browser have it.
const SOFTWARE_3D = ["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist"];

export async function withPage(url, body, { webgl = true, width = 1300, height = 1400, flags = [] } = {}) {
  const chrome = CANDIDATES.find((path) => existsSync(path));
  if (!chrome) {
    console.log("SKIPPED: no Chrome was found (set CHROME_BIN). The interface was NOT checked in a browser.");
    process.exit(2);
  }
  const profile = mkdtempSync(join(tmpdir(), "ui-check-"));
  const port = 9300 + Math.floor(Math.random() * 500);
  const child = spawn(
    chrome,
    ["--headless=new", ...(webgl === "hardware" ? [] : webgl ? SOFTWARE_3D : ["--disable-gpu", "--disable-3d-apis"]), ...flags,
     `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
     "--no-first-run", `--window-size=${width},${height}`, "about:blank"],
    { stdio: "ignore" },
  );
  let socket;
  try {
    let target;
    for (let attempt = 0; attempt < 100 && !target; attempt++) {
      await sleep(100);
      try {
        const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
        target = list.find((item) => item.type === "page");
      } catch {
        // Chrome is still starting
      }
    }
    if (!target) throw new Error("Chrome did not open a page to drive");
    socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      socket.addEventListener("open", resolve, { once: true });
      socket.addEventListener("error", () => reject(new Error("could not connect to Chrome")), { once: true });
    });
    let next = 0;
    const waiting = new Map();
    const errors = [];
    socket.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (message.id && waiting.has(message.id)) {
        waiting.get(message.id)(message);
        waiting.delete(message.id);
      } else if (message.method === "Runtime.exceptionThrown") {
        errors.push(message.params.exceptionDetails.exception?.description ?? message.params.exceptionDetails.text);
      } else if (message.method === "Log.entryAdded" && message.params.entry.level === "error") {
        errors.push(message.params.entry.text);
      } else if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") {
        // console.error is how React reports a failed render or a duplicate key
        errors.push(message.params.args.map((arg) => arg.value ?? arg.description ?? "").join(" "));
      }
    });
    // A page that stops answering (a frozen render loop, a crashed tab) fails the check; it must not hang it.
    const send = (method, params = {}) =>
      new Promise((resolve, reject) => {
        const id = ++next;
        const timer = setTimeout(() => {
          waiting.delete(id);
          reject(new Error(`check failed: Chrome did not answer ${method} within ${ANSWER_MS / 1000} seconds`));
        }, ANSWER_MS);
        waiting.set(id, (message) => {
          clearTimeout(timer);
          resolve(message);
        });
        socket.send(JSON.stringify({ id, method, params }));
      });
    await send("Runtime.enable");
    await send("Log.enable");
    await send("Page.enable");
    await send("Page.navigate", { url });

    // Run an expression in the page and return its value; a thrown error fails the check.
    const run = async (expression) => {
      const reply = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
      if (reply.result?.exceptionDetails) {
        throw new Error(`in the page: ${reply.result.exceptionDetails.exception?.description ?? "error"}`);
      }
      return reply.result?.result?.value;
    };
    // Wait until an expression is true in the page, or fail with what was being waited for.
    const until = async (expression, what, ms = 15000) => {
      const start = Date.now();
      while (Date.now() - start < ms) {
        if (await run(`Boolean(${expression})`)) return;
        await sleep(100);
      }
      throw new Error(`timed out waiting for: ${what}`);
    };
    // Change a form control the way a person would, so React sees it.
    const SET = `window.setControl = (el, value) => {
      const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype
        : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
      el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
    };`;
    await until("document.readyState === 'complete'", "the page to load");
    await run(SET);
    await body({ run, until, sleep, errors, send });
    if (errors.length) throw new Error(`the page reported errors:\n  ${errors.join("\n  ")}`);
  } finally {
    socket?.close();
    child.kill();
    await sleep(200);
    rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); // Chrome can still be writing as it exits
  }
}

export function check(condition, what) {
  if (!condition) throw new Error(`check failed: ${what}`);
  console.log(`  ok  ${what}`);
}
