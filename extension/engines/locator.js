// Browserly page engine: locator resolution and element actions.
// Elements are always re-resolved from the selector chain at execution time (no stale references).
(() => {
  const bl = window.__browserly;
  if (bl.ready) return;
  const { BrowserlyError, norm } = bl;
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "HEAD", "META", "LINK", "TITLE"]);

  // ---- selector engines -------------------------------------------------

  const IMPLICIT_ROLES = {
    a: (el) => (el.hasAttribute("href") ? "link" : null),
    area: (el) => (el.hasAttribute("href") ? "link" : null),
    article: () => "article",
    aside: () => "complementary",
    button: () => "button",
    dialog: () => "dialog",
    footer: () => "contentinfo",
    form: () => "form",
    h1: () => "heading",
    h2: () => "heading",
    h3: () => "heading",
    h4: () => "heading",
    h5: () => "heading",
    h6: () => "heading",
    header: () => "banner",
    hr: () => "separator",
    img: (el) => (el.getAttribute("alt") === "" ? "presentation" : "img"),
    input: (el) => {
      const t = (el.getAttribute("type") || "text").toLowerCase();
      if (["button", "submit", "reset", "image"].includes(t)) return "button";
      if (t === "checkbox") return "checkbox";
      if (t === "radio") return "radio";
      if (t === "range") return "slider";
      if (t === "number") return "spinbutton";
      if (t === "search") return "searchbox";
      if (t === "hidden") return null;
      return "textbox";
    },
    li: () => "listitem",
    main: () => "main",
    nav: () => "navigation",
    ol: () => "list",
    option: () => "option",
    progress: () => "progressbar",
    section: (el) => (el.hasAttribute("aria-label") || el.hasAttribute("aria-labelledby") ? "region" : null),
    select: (el) => (el.multiple || el.size > 1 ? "listbox" : "combobox"),
    table: () => "table",
    tbody: () => "rowgroup",
    td: () => "cell",
    textarea: () => "textbox",
    th: () => "columnheader",
    tr: () => "row",
    ul: () => "list",
  };

  const roleOf = (el) => {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit.trim().split(/\s+/)[0].toLowerCase();
    const f = IMPLICIT_ROLES[el.tagName.toLowerCase()];
    return f ? f(el) : null;
  };

  const accessibleName = (el) => {
    const labelledby = el.getAttribute("aria-labelledby");
    if (labelledby) {
      const t = labelledby
        .split(/\s+/)
        .map((id) => document.getElementById(id))
        .filter(Boolean)
        .map((n) => n.textContent)
        .join(" ");
      if (norm(t)) return norm(t);
    }
    const aria = el.getAttribute("aria-label");
    if (aria && norm(aria)) return norm(aria);
    if (el.labels && el.labels.length) {
      const t = Array.from(el.labels).map((l) => l.textContent).join(" ");
      if (norm(t)) return norm(t);
    }
    const tag = el.tagName.toLowerCase();
    if (tag === "img" || (tag === "input" && el.type === "image")) return norm(el.getAttribute("alt"));
    if (tag === "input" && ["button", "submit", "reset"].includes(el.type)) return norm(el.value || el.type);
    const text = norm(el.textContent);
    if (text) return text;
    return norm(el.getAttribute("title") || el.getAttribute("placeholder"));
  };

  const matchText = (root, body) => {
    let exact = false;
    let needle = body;
    const m = body.match(/^"([\s\S]*)"$/) || body.match(/^'([\s\S]*)'$/);
    if (m) {
      exact = true;
      needle = m[1];
    }
    needle = norm(needle).toLowerCase();
    const test = (el) => {
      const t = norm(el.textContent).toLowerCase();
      return exact ? t === needle : t.includes(needle);
    };
    const out = [];
    for (const el of root.querySelectorAll("*")) {
      if (SKIP.has(el.tagName) || !test(el)) continue;
      let childMatches = false;
      for (const c of el.children) {
        if (!SKIP.has(c.tagName) && test(c)) {
          childMatches = true;
          break;
        }
      }
      if (!childMatches) out.push(el); // deepest element containing the text
    }
    return out;
  };

  const matchRole = (root, body) => {
    const m = body.match(/^([\w-]+)\s*(?:\[\s*name\s*=\s*(?:"([^"]*)"|'([^']*)')\s*\])?$/);
    if (!m) throw new BrowserlyError("INVALID_SELECTOR", `Invalid role selector: role=${body}`);
    const role = m[1].toLowerCase();
    const name = (m[2] ?? m[3] ?? null);
    const needle = name === null ? null : norm(name).toLowerCase();
    return Array.from(root.querySelectorAll("*")).filter((el) => {
      if (roleOf(el) !== role) return false;
      return needle === null || accessibleName(el).toLowerCase().includes(needle);
    });
  };

  const matchXPath = (root, body) => {
    const expr = root !== document && body.startsWith("/") ? "." + body : body;
    let snap;
    try {
      snap = document.evaluate(expr, root, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    } catch (e) {
      throw new BrowserlyError("INVALID_SELECTOR", `Invalid XPath: ${body}`);
    }
    const out = [];
    for (let i = 0; i < snap.snapshotLength; i++) {
      const n = snap.snapshotItem(i);
      if (n.nodeType === 1) out.push(n);
    }
    return out;
  };

  const queryOne = (sel, root) => {
    sel = sel.trim();
    const m = sel.match(/^(css|xpath|text|role|testid)=([\s\S]*)$/);
    let engine = "css";
    let body = sel;
    if (m) {
      engine = m[1];
      body = m[2];
    } else if (sel.startsWith("//") || sel.startsWith("(//") || sel.startsWith("./")) {
      engine = "xpath";
    }
    switch (engine) {
      case "css":
        try {
          return Array.from(root.querySelectorAll(body));
        } catch (e) {
          throw new BrowserlyError("INVALID_SELECTOR", `Invalid CSS selector: ${body}`);
        }
      case "xpath":
        return matchXPath(root, body);
      case "text":
        return matchText(root, body);
      case "role":
        return matchRole(root, body);
      case "testid":
        return Array.from(root.querySelectorAll(`[data-testid="${CSS.escape(body)}"]`));
    }
    return [];
  };

  // chain: [{sel: string, nth?: number|null}, ...]; each step searches inside the previous step's matches.
  const resolveAll = (chain) => {
    let current = [document];
    for (const step of chain) {
      let found = [];
      const seen = new Set();
      for (const root of current) {
        for (const el of queryOne(step.sel, root)) {
          if (!seen.has(el)) {
            seen.add(el);
            found.push(el);
          }
        }
      }
      if (step.nth !== null && step.nth !== undefined) {
        const i = step.nth < 0 ? found.length + step.nth : step.nth;
        found = found[i] ? [found[i]] : [];
      }
      current = found;
    }
    return current;
  };

  bl.locator = { resolveAll, roleOf, accessibleName };

  // ---- element picking & actionability ---------------------------------

  const DEFAULT_TIMEOUT = 10000;

  const pick = async (a, needVisible) => {
    const timeout = a.timeout ?? DEFAULT_TIMEOUT;
    let el = null;
    let reason = "not found";
    try {
      await bl.waitUntil(
        () => {
          const els = resolveAll(a.chain);
          if (!els.length) return (reason = "not found"), false;
          el = els[0];
          if (needVisible && !bl.isVisible(el)) return (reason = "not visible"), false;
          return true;
        },
        timeout,
        "element " + describeChain(a.chain)
      );
    } catch (e) {
      if (e.code !== "TIMEOUT") throw e;
      if (reason === "not found")
        throw new BrowserlyError("ELEMENT_NOT_FOUND", `Element not found: ${describeChain(a.chain)} (waited ${timeout}ms)`);
      throw new BrowserlyError("ELEMENT_NOT_VISIBLE", `Element not visible: ${describeChain(a.chain)} (waited ${timeout}ms)`);
    }
    return el;
  };

  const describeChain = (chain) => chain.map((s) => s.sel + (s.nth != null ? ` [nth=${s.nth}]` : "")).join(" >> ");

  // Scrolls the element into view and waits until it is the hit target at its centre.
  const actionable = async (a) => {
    const el = await pick(a, true);
    if (a.force) return { el, ...centre(el) };
    const timeout = a.timeout ?? DEFAULT_TIMEOUT;
    let blocker = null;
    let pos = null;
    try {
      await bl.waitUntil(
        () => {
          if (!el.isConnected) throw new BrowserlyError("ELEMENT_NOT_FOUND", "Element was removed from the page");
          el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
          pos = centre(el);
          const top = document.elementFromPoint(pos.x, pos.y);
          if (top && (top === el || el.contains(top) || top.contains(el))) return true;
          blocker = top;
          return false;
        },
        timeout,
        "element to be clickable"
      );
    } catch (e) {
      if (e.code !== "TIMEOUT") throw e;
      const what = blocker ? `<${blocker.tagName.toLowerCase()}${blocker.id ? "#" + blocker.id : ""}>` : "another element";
      throw new BrowserlyError("ELEMENT_NOT_VISIBLE", `Element ${describeChain(a.chain)} is covered by ${what}`);
    }
    return { el, ...pos };
  };

  const centre = (el) => {
    const r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  };

  const isTextInput = (el) =>
    el instanceof HTMLTextAreaElement ||
    (el instanceof HTMLInputElement &&
      !["checkbox", "radio", "button", "submit", "reset", "file", "image", "hidden"].includes(el.type));

  const setNativeValue = (el, value) => {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: value }));
  };

  bl.fillElement = (el, text) => {
    el.focus();
    if (el.isContentEditable) {
      const sel = getSelection();
      sel.selectAllChildren(el);
      if (text === "") document.execCommand("delete");
      else if (!document.execCommand("insertText", false, text)) el.textContent = text;
      return;
    }
    if (!isTextInput(el) && !(el instanceof HTMLInputElement)) {
      throw new BrowserlyError("INVALID_ELEMENT", `Cannot fill <${el.tagName.toLowerCase()}>; use select() for <select>`);
    }
    // execCommand produces real beforeinput/input events, which frameworks like React rely on.
    try {
      el.select();
    } catch (e) {
      /* inputs such as type=number do not support select() on all versions */
    }
    let ok = false;
    if (isTextInput(el)) {
      ok = text === "" ? document.execCommand("delete") : document.execCommand("insertText", false, text);
    }
    if (!ok || el.value !== text) setNativeValue(el, text);
    el.dispatchEvent(new Event("change", { bubbles: true }));
  };

  // ---- commands ---------------------------------------------------------

  const C = bl.commands;

  C["locator.click"] = async (a) => {
    const { el, x, y } = await actionable(a);
    await bl.mouse.clickAt(el, x, y, { button: a.button || "left", clicks: a.clicks || 1 });
    return { clicked: true };
  };
  C["locator.dblclick"] = async (a) => C["locator.click"]({ ...a, clicks: 2 });
  C["locator.hover"] = async (a) => {
    const { el, x, y } = await actionable(a);
    bl.mouse.moveTo(x, y, el);
    return { hovered: true };
  };
  C["locator.focus"] = async (a) => {
    const el = await pick(a, false);
    el.focus();
    return { focused: document.activeElement === el };
  };
  C["locator.fill"] = async (a) => {
    const el = await pick(a, true);
    bl.fillElement(el, String(a.text ?? ""));
    return { filled: true };
  };
  C["locator.clear"] = async (a) => C["locator.fill"]({ ...a, text: "" });
  C["locator.type"] = async (a) => {
    const el = await pick(a, true);
    el.focus();
    await bl.keyboard.type(String(a.text ?? ""), a.delay || 0);
    return { typed: true };
  };
  C["locator.press"] = async (a) => {
    const el = await pick(a, true);
    el.focus();
    await bl.keyboard.press(a.key, el);
    return { pressed: true };
  };
  C["locator.select"] = async (a) => {
    const el = await pick(a, true);
    if (!(el instanceof HTMLSelectElement))
      throw new BrowserlyError("INVALID_ELEMENT", `Element is <${el.tagName.toLowerCase()}>, not <select>`);
    const wanted = Array.isArray(a.values) ? a.values : [a.values];
    const opts = Array.from(el.options);
    const chosen = [];
    for (const w of wanted) {
      let o = null;
      if (typeof w === "object" && w !== null) {
        if ("index" in w) o = opts[w.index];
        else if ("label" in w) o = opts.find((x) => norm(x.label) === norm(w.label));
        else if ("value" in w) o = opts.find((x) => x.value === String(w.value));
      } else {
        o = opts.find((x) => x.value === String(w)) || opts.find((x) => norm(x.label) === norm(String(w)));
      }
      if (!o) throw new BrowserlyError("ELEMENT_NOT_FOUND", `No <option> matches ${JSON.stringify(w)}`);
      chosen.push(o);
    }
    if (!el.multiple && chosen.length > 1) throw new BrowserlyError("INVALID_ARGUMENT", "Multiple values for a single <select>");
    for (const o of opts) o.selected = chosen.includes(o);
    el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return { selected: chosen.map((o) => o.value) };
  };
  const setChecked = async (a, want) => {
    const el = await pick(a, true);
    if (!(el instanceof HTMLInputElement) || !["checkbox", "radio"].includes(el.type))
      throw new BrowserlyError("INVALID_ELEMENT", "Element is not a checkbox or radio button");
    if (el.checked !== want) await C["locator.click"](a);
    return { checked: el.checked };
  };
  C["locator.check"] = (a) => setChecked(a, true);
  C["locator.uncheck"] = (a) => setChecked(a, false);

  const textOf = (el) => (el instanceof HTMLElement ? el.innerText : el.textContent) ?? "";
  C["locator.text"] = async (a) => textOf(await pick(a, false));
  C["locator.html"] = async (a) => {
    const el = await pick(a, false);
    return a.outer ? el.outerHTML : el.innerHTML;
  };
  C["locator.attribute"] = async (a) => {
    const el = await pick(a, false);
    return el.getAttribute(a.name);
  };
  C["locator.value"] = async (a) => {
    const el = await pick(a, false);
    return "value" in el ? el.value : null;
  };
  C["locator.count"] = async (a) => resolveAll(a.chain).length;
  C["locator.exists"] = async (a) => resolveAll(a.chain).length > 0;
  C["locator.is_visible"] = async (a) => {
    const els = resolveAll(a.chain);
    return els.length > 0 && bl.isVisible(els[0]);
  };
  C["locator.all_texts"] = async (a) => resolveAll(a.chain).map(textOf);
  C["locator.bounding_box"] = async (a) => {
    const r = (await pick(a, false)).getBoundingClientRect();
    return { x: r.x, y: r.y, width: r.width, height: r.height };
  };
  C["locator.scroll_into_view"] = async (a) => {
    const el = await pick(a, false);
    el.scrollIntoView({ block: a.block || "center", inline: "nearest", behavior: "instant" });
    return { scrolled: true };
  };
  C["locator.wait"] = async (a) => {
    const state = a.state || "visible";
    const timeout = a.timeout ?? DEFAULT_TIMEOUT;
    const preds = {
      attached: () => resolveAll(a.chain).length > 0,
      detached: () => resolveAll(a.chain).length === 0,
      visible: () => {
        const e = resolveAll(a.chain);
        return e.length > 0 && bl.isVisible(e[0]);
      },
      hidden: () => {
        const e = resolveAll(a.chain);
        return e.length === 0 || !bl.isVisible(e[0]);
      },
    };
    if (!preds[state]) throw new BrowserlyError("INVALID_ARGUMENT", `Unknown state: ${state}`);
    await bl.waitUntil(preds[state], timeout, `${describeChain(a.chain)} to be ${state}`);
    return { state, count: resolveAll(a.chain).length };
  };
})();
