// Browserly page engine: synthetic mouse input (DOM events).
// Events are untrusted (isTrusted === false). Trusted input would need the optional native helper.
(() => {
  const bl = window.__browserly;
  if (bl.ready) return;
  const { BrowserlyError } = bl;

  const BUTTON = { left: 0, middle: 1, right: 2 };
  const MASK = { left: 1, middle: 4, right: 2 };
  const state = { x: 0, y: 0, hover: null };

  const fire = (el, type, x, y, init = {}) => {
    const base = {
      bubbles: true,
      cancelable: true,
      composed: true,
      view: window,
      clientX: x,
      clientY: y,
      screenX: x + window.screenX,
      screenY: y + window.screenY,
      button: 0,
      buttons: 0,
      detail: 0,
      ...init,
    };
    const ev = type.startsWith("pointer")
      ? new PointerEvent(type, { ...base, pointerId: 1, pointerType: "mouse", isPrimary: true })
      : new MouseEvent(type, base);
    return el.dispatchEvent(ev);
  };

  const moveTo = (x, y, target) => {
    const el = target || document.elementFromPoint(x, y) || document.body;
    if (state.hover && state.hover !== el && state.hover.isConnected) {
      fire(state.hover, "pointerout", x, y);
      fire(state.hover, "mouseout", x, y);
    }
    if (state.hover !== el) {
      fire(el, "pointerover", x, y);
      fire(el, "mouseover", x, y);
    }
    fire(el, "pointermove", x, y);
    fire(el, "mousemove", x, y);
    state.x = x;
    state.y = y;
    state.hover = el;
    return el;
  };

  const FOCUSABLE = 'a[href],button,input,select,textarea,summary,[tabindex],[contenteditable=""],[contenteditable="true"]';

  const clickAt = async (el, x, y, { button = "left", clicks = 1 } = {}) => {
    if (!(button in BUTTON)) throw new BrowserlyError("INVALID_ARGUMENT", `Unknown mouse button: ${button}`);
    moveTo(x, y, el);
    const b = BUTTON[button];
    for (let i = 1; i <= clicks; i++) {
      fire(el, "pointerdown", x, y, { button: b, buttons: MASK[button], detail: i });
      const notPrevented = fire(el, "mousedown", x, y, { button: b, buttons: MASK[button], detail: i });
      if (notPrevented) {
        const f = el.closest(FOCUSABLE);
        if (f) f.focus();
        else if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
      }
      fire(el, "pointerup", x, y, { button: b, detail: i });
      fire(el, "mouseup", x, y, { button: b, detail: i });
      if (button === "left") fire(el, "click", x, y, { button: 0, detail: i });
      else if (button === "right") fire(el, "contextmenu", x, y, { button: 2, detail: i });
      else fire(el, "auxclick", x, y, { button: b, detail: i });
    }
    if (clicks === 2 && button === "left") fire(el, "dblclick", x, y, { button: 0, detail: 2 });
  };

  bl.mouse = { fire, moveTo, clickAt, state };

  const C = bl.commands;
  C["mouse.move"] = async (a) => {
    moveTo(a.x, a.y);
    return { x: a.x, y: a.y };
  };
  C["mouse.click"] = async (a) => {
    const x = a.x ?? state.x;
    const y = a.y ?? state.y;
    const el = document.elementFromPoint(x, y);
    if (!el) throw new BrowserlyError("ELEMENT_NOT_FOUND", `No element at (${x}, ${y})`);
    await clickAt(el, x, y, { button: a.button || "left", clicks: a.clicks || 1 });
    return { x, y, target: bl.cssPath(el) };
  };
  C["mouse.wheel"] = async (a) => {
    const x = a.x ?? state.x;
    const y = a.y ?? state.y;
    const dx = a.dx || 0;
    const dy = a.dy || 0;
    const el = document.elementFromPoint(x, y) || document.body;
    const ev = new WheelEvent("wheel", {
      bubbles: true,
      cancelable: true,
      composed: true,
      view: window,
      clientX: x,
      clientY: y,
      deltaX: dx,
      deltaY: dy,
      deltaMode: 0,
    });
    const notPrevented = el.dispatchEvent(ev);
    let scrolled = false;
    if (notPrevented) {
      // Emulate the default action: scroll the nearest scrollable ancestor.
      const scroller = bl.scroll.nearestScrollable(el, dx, dy);
      const before = scroller.metrics();
      scroller.by(dx, dy);
      await bl.nextFrame();
      const after = scroller.metrics();
      scrolled = before.scrollX !== after.scrollX || before.scrollY !== after.scrollY;
    }
    return { scrolled, defaultPrevented: !notPrevented };
  };
})();
