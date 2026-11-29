// Browserly page engine: shared helpers + DOM read commands.
// Injected into pages as a plain script (isolated world). All engines share window.__browserly.
(() => {
  const bl = (window.__browserly = window.__browserly || {});
  if (bl.ready) return;
  bl.commands = {};

  class BrowserlyError extends Error {
    constructor(code, message) {
      super(message);
      this.code = code;
    }
  }
  bl.BrowserlyError = BrowserlyError;

  bl.norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  bl.sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  bl.nextFrame = () =>
    new Promise((r) => {
      let done = false;
      const fin = () => !done && ((done = true), r());
      requestAnimationFrame(fin);
      setTimeout(fin, 50); // rAF is paused in background tabs
    });

  bl.isVisible = (el) => {
    if (!el || !el.isConnected) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.visibility === "collapse" || cs.display === "none") return false;
    const rects = el.getClientRects();
    if (!rects.length) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };

  // Polls `pred` on DOM mutations and on a timer. Resolves with pred's truthy value.
  bl.waitUntil = (pred, timeout, what) =>
    new Promise((resolve, reject) => {
      let finished = false;
      let mo = null;
      let timer = null;
      let tick = null;
      const finish = (err, val) => {
        if (finished) return;
        finished = true;
        if (mo) mo.disconnect();
        clearTimeout(timer);
        clearInterval(tick);
        err ? reject(err) : resolve(val);
      };
      const check = () => {
        try {
          const v = pred();
          if (v) finish(null, v);
        } catch (e) {
          finish(e);
        }
      };
      check();
      if (finished) return;
      mo = new MutationObserver(check);
      mo.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
      tick = setInterval(check, 100);
      timer = setTimeout(
        () => finish(new BrowserlyError("TIMEOUT", `Timed out after ${timeout}ms waiting for ${what || "condition"}`)),
        timeout
      );
    });

  bl.cssPath = (el) => {
    if (!(el instanceof Element)) return "";
    if (el.id && document.querySelectorAll(`#${CSS.escape(el.id)}`).length === 1) return `#${CSS.escape(el.id)}`;
    const parts = [];
    let cur = el;
    while (cur && cur.nodeType === 1 && cur !== document.documentElement) {
      let part = cur.tagName.toLowerCase();
      if (cur.id) {
        parts.unshift(`${part}#${CSS.escape(cur.id)}`);
        break;
      }
      const parent = cur.parentElement;
      if (parent) {
        const same = Array.from(parent.children).filter((c) => c.tagName === cur.tagName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(cur) + 1})`;
      }
      parts.unshift(part);
      cur = parent;
    }
    return parts.join(" > ");
  };

  const describe = (el) => {
    const r = el.getBoundingClientRect();
    const attrs = {};
    for (const a of el.attributes) attrs[a.name] = a.value;
    return {
      tag: el.tagName.toLowerCase(),
      id: el.id || null,
      text: bl.norm(el.innerText ?? el.textContent).slice(0, 500),
      attributes: attrs,
      rect: { x: r.x, y: r.y, width: r.width, height: r.height },
      visible: bl.isVisible(el),
      path: bl.cssPath(el),
    };
  };
  bl.describe = describe;

  bl.commands["dom.text"] = async () => (document.body ? document.body.innerText : "");
  bl.commands["dom.html"] = async () => document.documentElement.outerHTML;
  bl.commands["dom.query"] = async (a) => {
    const els = bl.locator.resolveAll(a.chain);
    const limit = a.limit ?? 100;
    return { count: els.length, elements: els.slice(0, limit).map(describe) };
  };
})();
