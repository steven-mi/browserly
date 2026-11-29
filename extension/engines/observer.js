// Browserly page engine: waiting and observation.
(() => {
  const bl = window.__browserly;
  if (bl.ready) return;
  const { BrowserlyError, norm } = bl;
  const C = bl.commands;

  C["observer.wait_for_selector"] = async (a) => bl.commands["locator.wait"](a);

  C["observer.wait_for_text"] = async (a) => {
    const timeout = a.timeout ?? 10000;
    const re = a.regex ? new RegExp(a.text, a.flags || "i") : null;
    const needle = norm(a.text).toLowerCase();
    const read = () => {
      let root = document.body;
      if (a.chain && a.chain.length) {
        const els = bl.locator.resolveAll(a.chain);
        if (!els.length) return null;
        root = els[0];
      }
      return root ? root.innerText || root.textContent || "" : "";
    };
    await bl.waitUntil(
      () => {
        const t = read();
        if (t === null) return false;
        return re ? re.test(t) : norm(t).toLowerCase().includes(needle);
      },
      timeout,
      `text ${JSON.stringify(a.text)}`
    );
    return { found: true };
  };

  // ---- event subscriptions (content_changed, scroll) ---------------------

  const subs = (bl.subs = bl.subs || { observers: [], listeners: [] });

  const emit = (event, data) => {
    try {
      chrome.runtime.sendMessage({ type: "browserly_event", event, data });
    } catch (_) {
      /* extension context gone (reloaded); nothing to do */
    }
  };

  const stop = () => {
    subs.observers.forEach((o) => o.disconnect());
    subs.listeners.forEach(([t, f, o]) => t.removeEventListener(f.type, f.fn, o));
    subs.observers = [];
    subs.listeners = [];
  };

  C["observer.subscribe"] = async (a) => {
    stop();
    const events = a.events || ["content_changed"];
    if (events.includes("content_changed")) {
      let added = 0;
      let removed = 0;
      let timer = null;
      const mo = new MutationObserver((muts) => {
        for (const m of muts) {
          added += Array.from(m.addedNodes).filter((n) => n.nodeType === 1).length;
          removed += Array.from(m.removedNodes).filter((n) => n.nodeType === 1).length;
        }
        clearTimeout(timer);
        timer = setTimeout(() => {
          emit("content_changed", { added, removed, url: location.href });
          added = removed = 0;
        }, a.debounce ?? 300);
      });
      mo.observe(document, { subtree: true, childList: true, characterData: true });
      subs.observers.push(mo);
    }
    if (events.includes("scroll")) {
      let timer = null;
      const fn = () => {
        clearTimeout(timer);
        timer = setTimeout(() => emit("scroll", bl.scroll.windowScroller().metrics()), 200);
      };
      window.addEventListener("scroll", fn, { passive: true });
      subs.listeners.push([window, { type: "scroll", fn }, { passive: true }]);
    }
    return { subscribed: events };
  };

  C["observer.unsubscribe"] = async () => {
    stop();
    return { subscribed: [] };
  };
})();
