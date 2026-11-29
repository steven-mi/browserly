// Minimal CDP harness: runs the real page engines in a real (headless) Chrome against fixture pages.
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { mkdtempSync, readFileSync, rmSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const ENGINE_DIR = join(here, "..", "..", "extension", "engines");
const FIXTURES = join(here, "fixtures");
const ENGINE_FILES = ["dom.js", "locator.js", "observer.js", "mouse.js", "keyboard.js", "scroll.js", "content.js"];

export const CHROME_CANDIDATES = [
  process.env.CHROME_BIN,
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Chromium.app/Contents/MacOS/Chromium",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean);

export const findChrome = () => CHROME_CANDIDATES.find((p) => existsSync(p));

class CDP {
  constructor(ws) {
    this.ws = ws;
    this.id = 0;
    this.pending = new Map();
    this.listeners = [];
    ws.addEventListener("message", (m) => {
      const msg = JSON.parse(m.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
      } else if (msg.method) this.listeners.forEach((l) => l(msg));
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }
  once(method) {
    return new Promise((resolve) => {
      const l = (m) => {
        if (m.method === method) {
          this.listeners = this.listeners.filter((x) => x !== l);
          resolve(m.params);
        }
      };
      this.listeners.push(l);
    });
  }
}

export async function start() {
  const chrome = findChrome();
  if (!chrome) throw new Error("no Chrome found (set CHROME_BIN)");
  const server = createServer((req, res) => {
    const name = req.url.split("?")[0].slice(1) || "form.html";
    try {
      res.setHeader("content-type", "text/html");
      res.end(readFileSync(join(FIXTURES, name)));
    } catch {
      res.statusCode = 404;
      res.end("nope");
    }
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;

  const profile = mkdtempSync(join(tmpdir(), "browserly-chrome-"));
  const port = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(
    chrome,
    [
      "--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
      "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--window-size=1000,800", "about:blank",
    ],
    { stdio: "ignore" }
  );
  let targets;
  for (let i = 0; i < 100; i++) {
    try {
      targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
      if (targets.some((t) => t.type === "page")) break;
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  const target = targets.find((t) => t.type === "page");
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  const cdp = new CDP(ws);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Emulation.setFocusEmulationEnabled", { enabled: true });
  await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1000, height: 800, deviceScaleFactor: 1, mobile: false });

  const engineSource = ENGINE_FILES.map((f) => readFileSync(join(ENGINE_DIR, f), "utf8"));

  const evaluate = async (expression, awaitPromise = true) => {
    const call = cdp.send("Runtime.evaluate", { expression, awaitPromise, returnByValue: true });
    let timer;
    const limit = new Promise((_, rej) => (timer = setTimeout(() => rej(new Error("evaluate timed out after 90s: " + expression.slice(0, 120))), 90000)));
    const r = await Promise.race([call, limit]).finally(() => clearTimeout(timer));
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };

  const api = {
    base,
    evaluate,
    async open(name) {
      const loaded = cdp.once("Page.loadEventFired");
      await cdp.send("Page.navigate", { url: `${base}/${name}` });
      let t;
      await Promise.race([
        loaded,
        new Promise((_, rej) => (t = setTimeout(() => rej(new Error(`load event for ${name} not seen within 30s`)), 30000))),
      ]).finally(() => clearTimeout(t));
      // The extension injects these as content scripts; chrome.runtime is stubbed to capture events.
      await evaluate(`window.__events = []; window.chrome = { runtime: { sendMessage: (m) => window.__events.push(m) } }; true`);
      for (const src of engineSource) await evaluate(src, false);
    },
    // Runs a page-engine command exactly like router.js does: window.__browserly.run(command, args).
    async run(command, args = {}) {
      const r = await evaluate(`window.__browserly.run(${JSON.stringify(command)}, ${JSON.stringify(args)})`);
      return r;
    },
    // Convenience: result or throw {code,message}.
    async ok(command, args = {}) {
      const r = await api.run(command, args);
      if (!r.ok) throw Object.assign(new Error(r.error.message), { code: r.error.code });
      return r.result;
    },
    async fail(command, args = {}) {
      const r = await api.run(command, args);
      if (r.ok) throw new Error(`expected ${command} to fail but got ${JSON.stringify(r.result)}`);
      return r.error;
    },
    async close() {
      try { ws.close(); } catch {}
      proc.kill("SIGKILL");
      server.close();
      try { rmSync(profile, { recursive: true, force: true }); } catch {}
    },
  };
  return api;
}

export const C = (sel, nth = null) => ({ sel, nth });
