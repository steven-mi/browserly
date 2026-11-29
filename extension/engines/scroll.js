// Browserly page engine: scrolling, container discovery, infinite-scroll collection.
(() => {
  const bl = window.__browserly;
  if (bl.ready) return;
  const { BrowserlyError, norm } = bl;
  const C = bl.commands;

  // ---- scroller abstraction ----------------------------------------------

  const windowScroller = () => {
    const se = () => document.scrollingElement || document.documentElement;
    return {
      kind: "window",
      el: null,
      metrics() {
        const e = se();
        const vh = window.innerHeight;
        const vw = window.innerWidth;
        return {
          scrollX: Math.round(window.scrollX),
          scrollY: Math.round(window.scrollY),
          scrollWidth: e.scrollWidth,
          scrollHeight: e.scrollHeight,
          viewportWidth: vw,
          viewportHeight: vh,
          atTop: window.scrollY <= 1,
          atBottom: window.scrollY + vh >= e.scrollHeight - 2,
          atLeft: window.scrollX <= 1,
          atRight: window.scrollX + vw >= e.scrollWidth - 2,
        };
      },
      by(dx, dy) {
        window.scrollBy({ left: dx, top: dy, behavior: "instant" });
      },
      to(x, y) {
        window.scrollTo({ left: x ?? window.scrollX, top: y ?? window.scrollY, behavior: "instant" });
      },
    };
  };

  const elementScroller = (el) => ({
    kind: "element",
    el,
    metrics() {
      return {
        scrollX: Math.round(el.scrollLeft),
        scrollY: Math.round(el.scrollTop),
        scrollWidth: el.scrollWidth,
        scrollHeight: el.scrollHeight,
        viewportWidth: el.clientWidth,
        viewportHeight: el.clientHeight,
        atTop: el.scrollTop <= 1,
        atBottom: el.scrollTop + el.clientHeight >= el.scrollHeight - 2,
        atLeft: el.scrollLeft <= 1,
        atRight: el.scrollLeft + el.clientWidth >= el.scrollWidth - 2,
      };
    },
    by(dx, dy) {
      el.scrollBy({ left: dx, top: dy, behavior: "instant" });
    },
    to(x, y) {
      el.scrollTo({ left: x ?? el.scrollLeft, top: y ?? el.scrollTop, behavior: "instant" });
    },
  });

  const scrollableAxes = (el) => {
    const cs = getComputedStyle(el);
    const re = /(auto|scroll|overlay)/;
    return {
      y: re.test(cs.overflowY) && el.scrollHeight > el.clientHeight + 1,
      x: re.test(cs.overflowX) && el.scrollWidth > el.clientWidth + 1,
    };
  };

  // Strategy C: discover scrollable containers, largest visible area first.
  const findContainers = () => {
    const out = [];
    for (const el of document.body ? document.body.querySelectorAll("*") : []) {
      if (el.clientHeight < 50 || el.clientWidth < 50) continue;
      const axes = scrollableAxes(el);
      if (!axes.x && !axes.y) continue;
      if (!bl.isVisible(el)) continue;
      out.push({
        el,
        area: el.clientWidth * el.clientHeight,
        info: {
          path: bl.cssPath(el),
          tag: el.tagName.toLowerCase(),
          id: el.id || null,
          className: typeof el.className === "string" ? el.className : null,
          axis: axes.y && axes.x ? "both" : axes.y ? "y" : "x",
          scrollTop: Math.round(el.scrollTop),
          scrollLeft: Math.round(el.scrollLeft),
          scrollHeight: el.scrollHeight,
          clientHeight: el.clientHeight,
          scrollWidth: el.scrollWidth,
          clientWidth: el.clientWidth,
        },
      });
    }
    return out.sort((a, b) => b.area - a.area);
  };

  const nearestScrollable = (start, dx, dy) => {
    for (let n = start; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
      const axes = scrollableAxes(n);
      const canY = axes.y && (dy > 0 ? n.scrollTop + n.clientHeight < n.scrollHeight - 1 : dy < 0 ? n.scrollTop > 0 : false);
      const canX = axes.x && (dx > 0 ? n.scrollLeft + n.clientWidth < n.scrollWidth - 1 : dx < 0 ? n.scrollLeft > 0 : false);
      if (canY || canX) return elementScroller(n);
    }
    return windowScroller();
  };

  // Window if it scrolls meaningfully; otherwise the biggest scrollable container; otherwise window.
  const pickScroller = (a) => {
    if (a.chain && a.chain.length) {
      const els = bl.locator.resolveAll(a.chain);
      if (!els.length) throw new BrowserlyError("ELEMENT_NOT_FOUND", `Scroll container not found: ${a.chain.map((s) => s.sel).join(" >> ")}`);
      return elementScroller(els[0]);
    }
    const w = windowScroller();
    if (a.container === "window") return w;
    const m = w.metrics();
    if (m.scrollHeight - m.viewportHeight > 50 || m.scrollWidth - m.viewportWidth > 50) return w;
    const best = findContainers()[0];
    return best ? elementScroller(best.el) : w;
  };

  bl.scroll = { windowScroller, elementScroller, nearestScrollable, findContainers, pickScroller };

  // Resolves once the DOM has been quiet for `quietMs` (or `maxMs` elapsed). Reports added elements.
  const settle = (quietMs, maxMs) =>
    new Promise((resolve) => {
      let added = 0;
      let removed = 0;
      let q = null;
      let cap = null;
      const done = () => {
        mo.disconnect();
        clearTimeout(q);
        clearTimeout(cap);
        resolve({ added, removed });
      };
      const arm = () => {
        clearTimeout(q);
        q = setTimeout(done, quietMs);
      };
      const mo = new MutationObserver((muts) => {
        for (const m of muts) {
          for (const n of m.addedNodes) if (n.nodeType === 1) added++;
          for (const n of m.removedNodes) if (n.nodeType === 1) removed++;
        }
        arm();
      });
      mo.observe(document, { subtree: true, childList: true });
      cap = setTimeout(done, maxMs);
      arm();
    });

  const result = (scroller, extra = {}) => {
    const m = scroller.metrics();
    return {
      success: true,
      container: scroller.kind === "window" ? "window" : bl.cssPath(scroller.el),
      ...m,
      ...extra,
    };
  };

  // ---- commands ------------------------------------------------------------

  C["scroll.metrics"] = async (a) => result(pickScroller(a));
  C["scroll.containers"] = async () => findContainers().map((c) => c.info);

  C["scroll.by"] = async (a) => {
    const scroller = pickScroller(a);
    const before = scroller.metrics();
    const horizontal = a.direction === "left" || a.direction === "right";
    const amount = a.amount ?? Math.round((horizontal ? before.viewportWidth : before.viewportHeight) * 0.8);
    const sign = a.direction === "up" || a.direction === "left" ? -1 : 1;
    if (!["up", "down", "left", "right"].includes(a.direction))
      throw new BrowserlyError("INVALID_ARGUMENT", `Unknown direction: ${a.direction}`);
    scroller.by(horizontal ? sign * amount : 0, horizontal ? 0 : sign * amount);
    const s = await settle(a.quiet_ms ?? 100, a.wait_ms ?? 1000);
    const after = scroller.metrics();
    const atEdge =
      a.direction === "down" ? after.atBottom : a.direction === "up" ? after.atTop : a.direction === "right" ? after.atRight : after.atLeft;
    const grew = after.scrollHeight > before.scrollHeight + 1 || after.scrollWidth > before.scrollWidth + 1;
    return result(scroller, {
      moved: { x: after.scrollX - before.scrollX, y: after.scrollY - before.scrollY },
      newElements: s.added,
      // "finished" = at the edge and nothing new appeared; reaching the current bottom is not proof of completeness.
      finished: atEdge && !grew && s.added === 0,
    });
  };

  C["scroll.to"] = async (a) => {
    const scroller = pickScroller(a);
    const m = scroller.metrics();
    const pos = a.position;
    if (pos === "top") scroller.to(null, 0);
    else if (pos === "bottom") scroller.to(null, m.scrollHeight);
    else if (pos === "left") scroller.to(0, null);
    else if (pos === "right") scroller.to(m.scrollWidth, null);
    else if (pos && typeof pos === "object") scroller.to(pos.x ?? null, pos.y ?? null);
    else throw new BrowserlyError("INVALID_ARGUMENT", `Unknown scroll position: ${JSON.stringify(pos)}`);
    const s = await settle(a.quiet_ms ?? 100, a.wait_ms ?? 1000);
    const after = scroller.metrics();
    return result(scroller, {
      newElements: s.added,
      finished: (pos === "bottom" ? after.atBottom : true) && s.added === 0 && after.scrollHeight <= m.scrollHeight + 1,
    });
  };

  C["scroll.into_view"] = async (a) => {
    const els = bl.locator.resolveAll(a.chain);
    if (!els.length) throw new BrowserlyError("ELEMENT_NOT_FOUND", `Element not found: ${a.chain.map((s) => s.sel).join(" >> ")}`);
    els[0].scrollIntoView({ block: a.block || "center", inline: "nearest", behavior: "instant" });
    await bl.nextFrame();
    return result(windowScroller(), { scrolledTo: bl.cssPath(els[0]) });
  };

  // ---- infinite scroll / lazy loading ----------------------------------------

  const hashStr = (s) => {
    let h = 5381;
    for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0;
    return (h >>> 0).toString(36) + ":" + s.length;
  };

  const extract = (el, fields) => {
    const o = {};
    if (fields.includes("text")) o.text = norm(el.innerText ?? el.textContent);
    if (fields.includes("href")) {
      const link = el.matches("a[href]") ? el : el.querySelector("a[href]") || el.closest("a[href]");
      o.href = link ? link.href : null;
    }
    if (fields.includes("attrs")) {
      o.attrs = {};
      for (const at of el.attributes) o.attrs[at.name] = at.value;
    }
    if (fields.includes("html")) o.html = el.outerHTML;
    if (fields.includes("path")) o.path = bl.cssPath(el);
    return o;
  };

  // Shared loop for scroll.collect and scroll.until_loaded.
  //  - scrolls in steps, waiting for DOM quiescence after each step;
  //  - dedupes items by content key, so virtualised lists (that remove old nodes) are handled;
  //  - stops after `stop_when_unchanged` consecutive iterations at the bottom with nothing new,
  //    on `max_iterations`, `max_items`, `min_count` or the deadline.
  const scrollLoop = async (a, { minCount = null } = {}) => {
    const deadline = Date.now() + (a.timeout ?? 120000);
    const maxIter = a.max_iterations ?? 30;
    const stopUnchanged = a.stop_when_unchanged ?? 3;
    const quiet = a.quiet_ms ?? 250;
    const maxWait = a.wait_ms ?? 2000;
    const fields = a.fields || ["text", "href", "attrs"];
    const seen = new Set();
    const items = [];
    const keyCache = new WeakMap();

    const keyOf = (el) => {
      if (a.key_attr && el.hasAttribute(a.key_attr)) return "attr:" + el.getAttribute(a.key_attr);
      let k = keyCache.get(el);
      if (k === undefined) {
        const text = norm(el.textContent);
        const link = el.matches("a[href]") ? el : el.querySelector("a[href]");
        k = text ? hashStr(text + "|" + (link ? link.getAttribute("href") : "") + "|" + el.id) : hashStr(el.outerHTML);
        keyCache.set(el, k);
      }
      return k;
    };

    const harvest = () => {
      let n = 0;
      for (const el of bl.locator.resolveAll(a.chain)) {
        const k = keyOf(el);
        if (seen.has(k)) continue;
        seen.add(k);
        if (!a.count_only) items.push(extract(el, fields));
        n++;
        if (a.max_items && seen.size >= a.max_items) break;
      }
      return n;
    };

    const done = () =>
      (minCount !== null && seen.size >= minCount) || (a.max_items && seen.size >= a.max_items);

    let unchanged = 0;
    let iterations = 0;
    let reason = "max_iterations";
    // `a.chain` selects the items; the scroller is addressed separately (default: auto-detect).
    const scrollerArgs = { chain: a.scroller_chain, container: a.container };
    let scroller = pickScroller(scrollerArgs);
    if (a.from_top) {
      scroller.to(null, 0);
      await settle(quiet, maxWait);
    }
    harvest();

    while (iterations < maxIter) {
      if (done()) {
        reason = minCount !== null && seen.size >= minCount ? "reached" : "max_items";
        break;
      }
      if (Date.now() > deadline) {
        reason = "timeout";
        break;
      }
      iterations++;
      scroller = pickScroller(scrollerArgs); // re-evaluate: containers may mount later
      const before = scroller.metrics();
      scroller.by(0, a.amount ?? Math.max(200, Math.round(before.viewportHeight * 0.8)));
      await settle(quiet, maxWait);
      let n = harvest();
      let after = scroller.metrics();

      if (n === 0 && after.atBottom) {
        // Nudge up and back down to re-trigger IntersectionObserver sentinels, then wait longer for late content.
        scroller.by(0, -Math.round(after.viewportHeight * 0.3));
        await bl.nextFrame();
        scroller.to(null, scroller.metrics().scrollHeight);
        await settle(quiet * 2, maxWait);
        n = harvest();
        after = scroller.metrics();
      }

      if (n > 0) unchanged = 0;
      else if (after.atBottom) unchanged++;

      if (unchanged >= stopUnchanged) {
        reason = "unchanged";
        break;
      }
    }
    if (reason === "max_iterations" && done()) reason = minCount !== null && seen.size >= minCount ? "reached" : "max_items";

    return {
      items,
      count: seen.size,
      iterations,
      reason,
      finished: reason !== "max_iterations" && reason !== "timeout",
      reached: minCount === null ? null : seen.size >= minCount,
      scroll: result(scroller),
    };
  };

  C["scroll.collect"] = async (a) => {
    const r = await scrollLoop(a);
    delete r.reached;
    return { success: true, ...r };
  };

  C["scroll.until_loaded"] = async (a) => {
    if (!a.min_count) throw new BrowserlyError("INVALID_ARGUMENT", "min_count is required");
    const r = await scrollLoop({ ...a, count_only: true }, { minCount: a.min_count });
    delete r.items;
    return { success: r.reached, ...r };
  };
})();
