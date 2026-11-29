// Browserly page engine: synthetic keyboard input (DOM events + emulated default actions).
(() => {
  const bl = window.__browserly;
  if (bl.ready) return;
  const { BrowserlyError } = bl;

  const NAMED = {
    Enter: { code: "Enter", keyCode: 13 },
    Tab: { code: "Tab", keyCode: 9 },
    Escape: { code: "Escape", keyCode: 27 },
    Backspace: { code: "Backspace", keyCode: 8 },
    Delete: { code: "Delete", keyCode: 46 },
    ArrowUp: { code: "ArrowUp", keyCode: 38 },
    ArrowDown: { code: "ArrowDown", keyCode: 40 },
    ArrowLeft: { code: "ArrowLeft", keyCode: 37 },
    ArrowRight: { code: "ArrowRight", keyCode: 39 },
    Home: { code: "Home", keyCode: 36 },
    End: { code: "End", keyCode: 35 },
    PageUp: { code: "PageUp", keyCode: 33 },
    PageDown: { code: "PageDown", keyCode: 34 },
    " ": { code: "Space", keyCode: 32 },
  };
  const ALIASES = { Space: " ", Esc: "Escape", Return: "Enter", Del: "Delete", Up: "ArrowUp", Down: "ArrowDown", Left: "ArrowLeft", Right: "ArrowRight" };
  const MODS = { Control: "ctrlKey", Ctrl: "ctrlKey", Shift: "shiftKey", Alt: "altKey", Meta: "metaKey", Cmd: "metaKey", Command: "metaKey" };

  const parse = (combo) => {
    const parts = combo.length > 1 ? combo.split("+") : [combo];
    // "+" itself as the key: "Control++"
    if (combo.endsWith("++")) parts.splice(-2, 2, "+");
    const key0 = parts.pop();
    const mods = {};
    for (const p of parts) {
      if (!(p in MODS)) throw new BrowserlyError("INVALID_ARGUMENT", `Unknown modifier "${p}" in "${combo}"`);
      mods[MODS[p]] = true;
    }
    const key = ALIASES[key0] ?? key0;
    let info = NAMED[key];
    if (!info) {
      if (key.length !== 1) throw new BrowserlyError("INVALID_ARGUMENT", `Unknown key "${key0}"`);
      const up = key.toUpperCase();
      const code = /[a-z]/i.test(key) ? `Key${up}` : /\d/.test(key) ? `Digit${key}` : "";
      info = { code, keyCode: up.charCodeAt(0) };
    }
    return { key, ...info, mods };
  };

  const isEditable = (el) =>
    el instanceof HTMLTextAreaElement ||
    el instanceof HTMLInputElement ||
    (el instanceof HTMLElement && el.isContentEditable);

  const insertText = (el, text) => {
    if (document.activeElement !== el) el.focus();
    if (document.execCommand("insertText", false, text)) return;
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      const s = el.selectionStart ?? el.value.length;
      const e = el.selectionEnd ?? el.value.length;
      const v = el.value.slice(0, s) + text + el.value.slice(e);
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
      try {
        el.setSelectionRange(s + text.length, s + text.length);
      } catch (_) {}
      el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: text }));
    }
  };

  const FOCUSABLE =
    'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"]),[contenteditable=""],[contenteditable="true"]';

  const moveFocus = (from, backwards) => {
    const list = Array.from(document.querySelectorAll(FOCUSABLE)).filter(bl.isVisible);
    if (!list.length) return;
    const i = list.indexOf(from);
    const next = backwards ? list[(i <= 0 ? list.length : i) - 1] : list[(i + 1) % list.length];
    next.focus();
  };

  const submitForm = (el) => {
    const form = el.form;
    if (!form) return;
    const btn = form.querySelector('button:not([type]),button[type=submit],input[type=submit]');
    if (btn) btn.click();
    else if (form.querySelectorAll("input:not([type=hidden])").length <= 1) form.requestSubmit();
  };

  const press = async (combo, target) => {
    const k = parse(combo);
    const el = target || document.activeElement || document.body;
    const init = (extra = {}) => ({
      key: k.key,
      code: k.code,
      keyCode: k.keyCode,
      which: k.keyCode,
      bubbles: true,
      cancelable: true,
      composed: true,
      view: window,
      ...k.mods,
      ...extra,
    });
    const printable = k.key.length === 1 && !k.mods.ctrlKey && !k.mods.metaKey && !k.mods.altKey;
    const notPrevented = el.dispatchEvent(new KeyboardEvent("keydown", init()));
    if (notPrevented) {
      if (printable) {
        const pressNotPrevented = el.dispatchEvent(new KeyboardEvent("keypress", init({ charCode: k.key.charCodeAt(0) })));
        if (pressNotPrevented && isEditable(el)) insertText(el, k.key);
      } else if ((k.mods.ctrlKey || k.mods.metaKey) && k.key.toLowerCase() === "a" && isEditable(el)) {
        if (el.select) el.select();
        else document.execCommand("selectAll");
      } else if (k.key === "Enter") {
        el.dispatchEvent(new KeyboardEvent("keypress", init({ charCode: 13 })));
        if (el instanceof HTMLTextAreaElement || (el instanceof HTMLElement && el.isContentEditable)) {
          insertText(el, "\n");
        } else if (el instanceof HTMLInputElement && !["button", "submit", "reset", "checkbox", "radio"].includes(el.type)) {
          submitForm(el);
        } else if (el instanceof HTMLButtonElement || el instanceof HTMLAnchorElement || el instanceof HTMLInputElement) {
          el.click();
        }
      } else if (k.key === " " && (el instanceof HTMLButtonElement || (el instanceof HTMLInputElement && ["checkbox", "radio", "button", "submit"].includes(el.type)))) {
        el.click();
      } else if (k.key === "Backspace" && isEditable(el)) {
        document.execCommand("delete");
      } else if (k.key === "Delete" && isEditable(el)) {
        document.execCommand("forwardDelete");
      } else if (k.key === "Tab") {
        moveFocus(el, !!k.mods.shiftKey);
      } else if (isEditable(el) && el.setSelectionRange && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(k.key)) {
        const pos = el.selectionStart ?? 0;
        const np = k.key === "ArrowLeft" ? pos - 1 : k.key === "ArrowRight" ? pos + 1 : k.key === "Home" ? 0 : el.value.length;
        const clamped = Math.max(0, Math.min(el.value.length, np));
        el.setSelectionRange(clamped, clamped);
      }
    }
    el.dispatchEvent(new KeyboardEvent("keyup", init()));
  };

  const type = async (text, delay = 0) => {
    for (const ch of text) {
      await press(ch === "\n" ? "Enter" : ch);
      if (delay > 0) await bl.sleep(delay);
    }
  };

  bl.keyboard = { press, type };

  const C = bl.commands;
  C["keyboard.press"] = async (a) => {
    await press(a.key);
    return { pressed: a.key };
  };
  C["keyboard.type"] = async (a) => {
    await type(String(a.text ?? ""), a.delay || 0);
    return { typed: String(a.text ?? "").length };
  };
})();
