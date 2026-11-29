// Browserly command router (runs in the extension service worker).
// Chrome-API commands are handled here; DOM commands are forwarded to the injected page engine.

export const PROTOCOL_VERSION = "1.0";

export class BrowserlyError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

const PAGE_FILES = [
  "engines/dom.js",
  "engines/locator.js",
  "engines/observer.js",
  "engines/mouse.js",
  "engines/keyboard.js",
  "engines/scroll.js",
  "engines/content.js",
];

let emitter = () => {};
export const setEmitter = (fn) => (emitter = fn);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- permissions (owner-controlled, see options page) -----------------------

const DEFAULT_PERMISSIONS = { evaluate: false };
let permissions = { ...DEFAULT_PERMISSIONS };
const loadPermissions = async () => {
  const { permissions: p } = await chrome.storage.local.get({ permissions: DEFAULT_PERMISSIONS });
  permissions = { ...DEFAULT_PERMISSIONS, ...p };
};
loadPermissions();
chrome.storage.onChanged.addListener((changes) => {
  if (changes.permissions) permissions = { ...DEFAULT_PERMISSIONS, ...changes.permissions.newValue };
});
const requirePermission = async (name) => {
  if (!permissions[name]) {
    throw new BrowserlyError(
      "PERMISSION_DENIED",
      `The "${name}" permission is disabled. Enable it on the Browserly extension options page.`
    );
  }
};

// ---- error mapping ---------------------------------------------------------------

export const mapChromeError = (e) => {
  if (e instanceof BrowserlyError) return e;
  const msg = String((e && e.message) || e);
  if (/No tab with id|tab was closed|Tabs cannot be edited|Invalid tab ID/i.test(msg)) return new BrowserlyError("TAB_NOT_FOUND", msg);
  if (/Cannot access|extensions gallery|must request permission|chrome-extension:|Missing host permission/i.test(msg)) {
    return new BrowserlyError(
      "PERMISSION_DENIED",
      `${msg} — grant this site access on the Browserly options page (browsers also block chrome:// and Web Store pages).`
    );
  }
  if (/Frame with ID .* (was )?removed|frame was removed|context (was )?invalidated/i.test(msg))
    return new BrowserlyError("NAVIGATED", "The page navigated while the command was running");
  return new BrowserlyError("EXECUTION_ERROR", msg);
};

// ---- helpers -------------------------------------------------------------------

export const tabInfo = (t) => ({
  id: t.id,
  windowId: t.windowId,
  index: t.index,
  url: t.url || t.pendingUrl || "",
  title: t.title || "",
  active: !!t.active,
  status: t.status || null,
  pinned: !!t.pinned,
  audible: !!t.audible,
  openerTabId: t.openerTabId ?? null,
});

const getTab = async (tabId) => {
  try {
    return await chrome.tabs.get(tabId);
  } catch (e) {
    throw new BrowserlyError("TAB_NOT_FOUND", `No tab with id ${tabId}`);
  }
};

const SAFE_URL = /^(https?:|file:|about:blank$)/i;
const checkUrl = (url) => {
  if (typeof url !== "string" || !SAFE_URL.test(url.trim()))
    throw new BrowserlyError("INVALID_ARGUMENT", `Refusing to navigate to "${url}" (only http:, https:, file: and about:blank are allowed)`);
};

// Resolves when the tab finishes a load that started after this call.
const waitForLoad = (tabId, timeout) =>
  new Promise((resolve, reject) => {
    let seenLoading = false;
    let finished = false;
    const finish = (err, tab) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      clearTimeout(grace);
      chrome.tabs.onUpdated.removeListener(onUpdated);
      chrome.tabs.onRemoved.removeListener(onRemoved);
      err ? reject(err) : resolve(tab);
    };
    const onUpdated = (id, info, tab) => {
      if (id !== tabId) return;
      if (info.status === "loading") seenLoading = true;
      if (info.status === "complete" && seenLoading) finish(null, tab);
    };
    const onRemoved = (id) => id === tabId && finish(new BrowserlyError("TAB_NOT_FOUND", "Tab was closed during navigation"));
    chrome.tabs.onUpdated.addListener(onUpdated);
    chrome.tabs.onRemoved.addListener(onRemoved);
    const timer = setTimeout(() => finish(new BrowserlyError("TIMEOUT", `Page did not finish loading within ${timeout}ms`)), timeout);
    // Same-document navigations never enter "loading"; accept an already-complete tab after a short grace period.
    const grace = setTimeout(async () => {
      if (seenLoading) return;
      try {
        const t = await chrome.tabs.get(tabId);
        if (t.status === "complete") finish(null, t);
      } catch (e) {
        finish(mapChromeError(e));
      }
    }, 700);
  });

const ensureInjected = async (tabId, frameId) => {
  const target = { tabId, frameIds: [frameId] };
  const [probe] = await chrome.scripting.executeScript({ target, func: () => !!(window.__browserly && window.__browserly.ready) });
  if (!probe || !probe.result) await chrome.scripting.executeScript({ target, files: PAGE_FILES });
};

const runInPage = async (tabId, command, args = {}, frameId = 0) => {
  try {
    await ensureInjected(tabId, frameId);
    const [res] = await chrome.scripting.executeScript({
      target: { tabId, frameIds: [frameId] },
      func: (c, a) => window.__browserly.run(c, a),
      args: [command, args],
    });
    const r = res && res.result;
    if (!r) throw new BrowserlyError("NAVIGATED", "The page navigated while the command was running");
    if (!r.ok) throw new BrowserlyError(r.error.code, r.error.message);
    return r.result;
  } catch (e) {
    const err = mapChromeError(e);
    // Actions such as click/press frequently trigger a navigation; report that instead of failing.
    if (err.code === "NAVIGATED" && /^(locator\.(click|dblclick|press|check|uncheck|fill)|mouse\.click|keyboard\.press)/.test(command)) {
      return { navigated: true };
    }
    throw err;
  }
};

const activateForCommand = async (tabId, args) => {
  // Background tabs do not render: IntersectionObserver, rAF and timers are throttled or paused.
  if (args.activate === false) return;
  const t = await getTab(tabId);
  if (!t.active) {
    await chrome.tabs.update(tabId, { active: true });
    await sleep(150);
  }
};

// ---- handlers: (tabId, args) => result --------------------------------------------------

const H = {};

// Reloads the extension (picks up new code). The native host exits with the old worker and Chrome starts a fresh one.
H["extension.reload"] = async () => {
  setTimeout(() => chrome.runtime.reload(), 200); // let the response reach the host first
  return { reloading: true, version: chrome.runtime.getManifest().version };
};

H["tabs.list"] = async (_t, a) => {
  const q = {};
  if (a.active !== undefined) q.active = a.active;
  if (a.currentWindow !== undefined) q.currentWindow = a.currentWindow;
  if (a.url) q.url = a.url;
  return (await chrome.tabs.query(q)).map(tabInfo);
};
H["tabs.get"] = async (tabId) => tabInfo(await getTab(tabId));
H["tabs.open"] = async (_t, a) => {
  const url = a.url || "about:blank";
  checkUrl(url);
  const props = { url, active: !!a.active };
  if (a.windowId) props.windowId = a.windowId;
  const tab = await chrome.tabs.create(props);
  if (a.wait !== false && url !== "about:blank") {
    return tabInfo(await waitForLoad(tab.id, a.timeout ?? 30000));
  }
  return tabInfo(tab);
};
H["tabs.close"] = async (tabId) => {
  await getTab(tabId);
  await chrome.tabs.remove(tabId);
  return { closed: tabId };
};
H["tabs.activate"] = async (tabId, a) => {
  const t = await chrome.tabs.update(tabId, { active: true });
  if (a.focusWindow) await chrome.windows.update(t.windowId, { focused: true });
  return tabInfo(t);
};
H["tabs.duplicate"] = async (tabId) => {
  await getTab(tabId);
  return tabInfo(await chrome.tabs.duplicate(tabId));
};

H["nav.goto"] = async (tabId, a) => {
  checkUrl(a.url);
  await getTab(tabId);
  const loaded = a.wait_until === "none" ? null : waitForLoad(tabId, a.timeout ?? 30000);
  if (loaded) loaded.catch(() => {}); // avoid unhandled rejection if update() throws first
  await chrome.tabs.update(tabId, { url: a.url });
  return tabInfo(loaded ? await loaded : await getTab(tabId));
};
H["nav.reload"] = async (tabId, a) => {
  const loaded = waitForLoad(tabId, a.timeout ?? 30000);
  loaded.catch(() => {});
  await chrome.tabs.reload(tabId, { bypassCache: !!a.bypassCache });
  return tabInfo(await loaded);
};
// Prefer in-page traversal (Navigation API): chrome.tabs.goBack applies Chrome's history-manipulation
// intervention and skips entries created without user interaction, which is every entry we create.
const traverse = (direction) => async (tabId, a) => {
  await getTab(tabId);
  const loaded = waitForLoad(tabId, a.timeout ?? 30000);
  loaded.catch(() => {});
  let outcome = null;
  try {
    const [res] = await chrome.scripting.executeScript({
      target: { tabId },
      func: (dir) => {
        const nav = window.navigation;
        if (!nav) return "unsupported";
        if (dir < 0 ? !nav.canGoBack : !nav.canGoForward) return "none";
        const t = dir < 0 ? nav.back() : nav.forward();
        t.committed.catch(() => {});
        t.finished.catch(() => {});
        return "ok";
      },
      args: [direction],
    });
    outcome = res && res.result;
  } catch (e) {
    outcome = "unscriptable"; // e.g. a page we have no host access to
  }
  if (outcome === "none") {
    loaded.catch(() => {});
    throw new BrowserlyError("NAVIGATION_ERROR", `No page to go ${direction < 0 ? "back" : "forward"} to`);
  }
  if (outcome !== "ok") {
    try {
      await (direction < 0 ? chrome.tabs.goBack(tabId) : chrome.tabs.goForward(tabId));
    } catch (e) {
      throw new BrowserlyError("NAVIGATION_ERROR", `Cannot go ${direction < 0 ? "back" : "forward"}: ${(e && e.message) || e}`);
    }
  }
  return tabInfo(await loaded);
};
H["nav.back"] = traverse(-1);
H["nav.forward"] = traverse(1);

H["dom.title"] = async (tabId) => (await getTab(tabId)).title || "";
H["dom.url"] = async (tabId) => (await getTab(tabId)).url || "";

// Page JavaScript runs in the page's own (MAIN) world, so strict page CSPs may block eval.
const evalInMain = async (tabId, expression, frameId = 0) => {
  const [res] = await chrome.scripting.executeScript({
    target: { tabId, frameIds: [frameId] },
    world: "MAIN",
    func: async (expr) => {
      try {
        const v = await (0, eval)(expr);
        return { ok: true, value: v === undefined ? null : JSON.parse(JSON.stringify(v)) };
      } catch (e) {
        return { ok: false, name: (e && e.name) || "Error", message: String((e && e.message) || e) };
      }
    },
    args: [expression],
  });
  const r = res && res.result;
  if (!r) throw new BrowserlyError("NAVIGATED", "The page navigated while the script was running");
  if (!r.ok) {
    const csp = /Content Security Policy|unsafe-eval/i.test(r.message) ? " (blocked by the page's Content Security Policy)" : "";
    throw new BrowserlyError("EXECUTION_ERROR", `${r.name}: ${r.message}${csp}`);
  }
  return r.value;
};

H["dom.evaluate"] = async (tabId, a) => {
  await requirePermission("evaluate");
  try {
    return await evalInMain(tabId, String(a.expression), a.frameId ?? 0);
  } catch (e) {
    throw mapChromeError(e);
  }
};

H["observer.wait_for_load"] = async (tabId, a) => {
  const t = await getTab(tabId);
  if (t.status === "complete") return tabInfo(t);
  return tabInfo(await waitForLoad(tabId, a.timeout ?? 30000));
};

H["observer.wait_for_function"] = async (tabId, a) => {
  await requirePermission("evaluate");
  const timeout = a.timeout ?? 10000;
  const interval = a.interval ?? 100;
  const start = Date.now();
  let lastErr = null;
  while (Date.now() - start < timeout) {
    try {
      const v = await evalInMain(tabId, String(a.expression), a.frameId ?? 0);
      if (v) return { value: v };
      lastErr = null;
    } catch (e) {
      if (e.code === "EXECUTION_ERROR" && /Content Security Policy/.test(e.message)) throw e;
      lastErr = e;
      if (e.code === "TAB_NOT_FOUND" || e.code === "PERMISSION_DENIED") throw e;
    }
    await sleep(interval);
  }
  throw new BrowserlyError("TIMEOUT", `Timed out after ${timeout}ms waiting for function${lastErr ? ` (last error: ${lastErr.message})` : ""}`);
};

H["visual.screenshot"] = async (tabId, a) => {
  const tab = await getTab(tabId);
  const [previous] = await chrome.tabs.query({ active: true, windowId: tab.windowId });
  if (!tab.active) {
    await chrome.tabs.update(tabId, { active: true });
    await sleep(300); // let the tab paint
  }
  try {
    const format = a.format === "jpeg" ? "jpeg" : "png";
    const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format, quality: a.quality ?? 90 });
    return { dataUrl, format };
  } catch (e) {
    throw mapChromeError(e);
  } finally {
    if (previous && previous.id !== tabId && a.restore !== false) {
      chrome.tabs.update(previous.id, { active: true }).catch(() => {});
    }
  }
};

// Page-engine commands: forwarded unchanged.
const PAGE_COMMANDS = [
  "dom.text", "dom.html", "dom.query",
  "locator.click", "locator.dblclick", "locator.hover", "locator.focus", "locator.fill", "locator.clear",
  "locator.type", "locator.press", "locator.select", "locator.check", "locator.uncheck", "locator.text",
  "locator.html", "locator.attribute", "locator.value", "locator.count", "locator.exists", "locator.is_visible",
  "locator.all_texts", "locator.bounding_box", "locator.scroll_into_view", "locator.wait",
  "scroll.by", "scroll.to", "scroll.into_view", "scroll.containers", "scroll.metrics", "scroll.collect", "scroll.until_loaded",
  "keyboard.press", "keyboard.type",
  "mouse.move", "mouse.click", "mouse.wheel",
  "observer.wait_for_selector", "observer.wait_for_text", "observer.subscribe", "observer.unsubscribe",
];
const FOREGROUND = new Set(["scroll.collect", "scroll.until_loaded"]);
const subscriptions = new Map(); // tabId -> subscribe args

for (const cmd of PAGE_COMMANDS) {
  H[cmd] = async (tabId, a) => {
    if (FOREGROUND.has(cmd)) await activateForCommand(tabId, a);
    const out = await runInPage(tabId, cmd, a, a.frameId ?? 0);
    if (cmd === "observer.subscribe") subscriptions.set(tabId, a);
    if (cmd === "observer.unsubscribe") subscriptions.delete(tabId);
    return out;
  };
}

export const supportedCommands = () => Object.keys(H);

// ---- per-tab serialisation -------------------------------------------------------

// Commands for the same tab run one after another; different tabs run concurrently.
// Tab-management commands bypass the queue so a stuck wait can always be closed or inspected.
const queues = new Map();
const UNQUEUED = /^(tabs|extension)\./;
const enqueue = (tabId, fn) => {
  const prev = queues.get(tabId) || Promise.resolve();
  const next = prev.catch(() => {}).then(fn);
  queues.set(tabId, next);
  next.catch(() => {}).finally(() => queues.get(tabId) === next && queues.delete(tabId));
  return next;
};

const NEEDS_TAB = /^(nav|dom|locator|scroll|keyboard|mouse|visual|observer)\./;

export const handleCommand = async (msg) => {
  const base = { protocolVersion: PROTOCOL_VERSION, id: msg.id };
  try {
    const handler = H[msg.command];
    if (!handler) throw new BrowserlyError("UNKNOWN_COMMAND", `Unknown command: ${msg.command}`);
    const args = msg.args || {};
    const tabId = msg.target && msg.target.tabId;
    if (msg.command === "tabs.list" || msg.command === "tabs.open") return { ...base, success: true, result: await handler(null, args) };
    if (typeof tabId !== "number") {
      if (NEEDS_TAB.test(msg.command) || /^tabs\./.test(msg.command))
        throw new BrowserlyError("INVALID_ARGUMENT", `Command ${msg.command} requires target.tabId`);
    }
    const run = () => handler(tabId, args);
    const result = UNQUEUED.test(msg.command) ? await run() : await enqueue(tabId, run);
    return { ...base, success: true, result };
  } catch (e) {
    const err = mapChromeError(e);
    return { ...base, success: false, error: { code: err.code, message: err.message } };
  }
};

// ---- browser events -> SDK ---------------------------------------------------------

chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  if (info.status || info.url) {
    emitter("navigation", tabId, { status: info.status || tab.status, url: tab.url, title: tab.title });
  }
  if (info.status === "complete" && subscriptions.has(tabId)) {
    // Page observers do not survive navigation; re-install them.
    runInPage(tabId, "observer.subscribe", subscriptions.get(tabId)).catch(() => {});
  }
});
chrome.tabs.onRemoved.addListener((tabId) => {
  subscriptions.delete(tabId);
  queues.delete(tabId);
  emitter("tab_closed", tabId, {});
});
chrome.tabs.onCreated.addListener((tab) => emitter("tab_created", tab.id, tabInfo(tab)));
chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === "browserly_event" && sender.tab) emitter(msg.event, sender.tab.id, msg.data || {});
});
