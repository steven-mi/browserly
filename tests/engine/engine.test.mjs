// Page-engine tests: the real extension/engines/*.js running in headless Chrome against fixture pages.
//   node --test tests/engine/
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { start, findChrome, C } from "./harness.mjs";

const skip = findChrome() ? false : "no Chrome binary found (set CHROME_BIN)";
let h;
before(async () => {
  if (!skip) h = await start();
});
after(async () => h && (await h.close()));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const val = (expr) => h.evaluate(expr);

// ---------------------------------------------------------------- locators

test("selector engines: css, xpath, text, role, testid", { skip }, async () => {
  await h.open("form.html");
  const count = (sel) => h.ok("locator.count", { chain: [C(sel)] });
  assert.equal(await count("li.row"), 3);
  assert.equal(await count("//li[@class='row']"), 3);
  assert.equal(await count("xpath=//ul[@id='list']/li"), 3);
  assert.equal(await count("text=beta"), 1);
  assert.equal(await h.ok("locator.text", { chain: [C("text=beta")] }), "beta"); // deepest element, not <li>/<ul>
  assert.equal(await h.ok("locator.html", { chain: [C('text="alpha"')], outer: true }), '<span class="n">alpha</span>');
  assert.equal(await count('role=button[name="Create account"]'), 1);
  assert.equal(await count('role=link[name="pricing"]'), 1); // case-insensitive substring
  assert.equal(await count("role=link"), 3); // Home, Pricing, "A link"
  assert.equal(await count('role=textbox[name="Notes"]'), 1);
  assert.equal(await count("role=checkbox"), 1);
  assert.equal(await count("testid=name-input"), 1);
  assert.equal(await count("input[type=radio]"), 2);
});

test("chains, nth and negative nth", { skip }, async () => {
  await h.open("form.html");
  assert.equal(await h.ok("locator.text", { chain: [C("#list"), C("span.n", -1)] }), "gamma");
  assert.equal(await h.ok("locator.text", { chain: [C("li.row", 1), C(".n")] }), "beta");
  assert.equal(await h.ok("locator.count", { chain: [C("li.row", 7)] }), 0);
  assert.deepEqual(await h.ok("locator.all_texts", { chain: [C("li.row")] }), ["alpha", "beta", "gamma"]);
  assert.equal(await h.ok("locator.count", { chain: [C("#outer"), C("//p")] }), 1); // xpath relative to previous step
  assert.equal(await h.ok("locator.attribute", { chain: [C("#link")], name: "href" }).then((x) => x.endsWith("#clicked")), true);
});

test("existence, visibility and error codes", { skip }, async () => {
  await h.open("form.html");
  assert.equal(await h.ok("locator.exists", { chain: [C("#hid")] }), true);
  assert.equal(await h.ok("locator.is_visible", { chain: [C("#hid")] }), false);
  assert.equal(await h.ok("locator.is_visible", { chain: [C("#btn")] }), true);
  assert.equal((await h.fail("locator.click", { chain: [C("#nope")], timeout: 200 })).code, "ELEMENT_NOT_FOUND");
  assert.equal((await h.fail("locator.click", { chain: [C("#hid")], timeout: 200 })).code, "ELEMENT_NOT_VISIBLE");
  assert.equal((await h.fail("locator.count", { chain: [C("((")] })).code, "INVALID_SELECTOR");
  assert.equal((await h.fail("locator.count", { chain: [C("role=!!")] })).code, "INVALID_SELECTOR");
  assert.equal((await h.fail("no.such.command", {})).code, "UNKNOWN_COMMAND");
});

test("covered element is reported, force bypasses", { skip }, async () => {
  await h.open("form.html");
  const e = await h.fail("locator.click", { chain: [C("#covered")], timeout: 300 });
  assert.equal(e.code, "ELEMENT_NOT_VISIBLE");
  assert.match(e.message, /covered by <div#cover>/);
  assert.ok(!(await val("window.log")).includes("covered-clicked"));
  await h.ok("locator.click", { chain: [C("#covered")], force: true });
  assert.ok((await val("window.log")).includes("covered-clicked"));
});

test("wait states", { skip }, async () => {
  await h.open("form.html");
  await h.ok("locator.wait", { chain: [C("#late")], state: "attached", timeout: 3000 });
  assert.equal(await h.ok("locator.text", { chain: [C("#late")] }), "Late button");
  await h.ok("locator.wait", { chain: [C("#hid")], state: "hidden", timeout: 500 });
  await h.ok("locator.wait", { chain: [C("#nothing")], state: "detached", timeout: 500 });
  assert.equal((await h.fail("locator.wait", { chain: [C("#hid")], state: "visible", timeout: 300 })).code, "TIMEOUT");
  // appears later: wait must notice it through mutation observation
  await val(`setTimeout(() => { const d = document.createElement('div'); d.id = 'popup'; d.textContent = 'Saved!'; document.body.append(d); }, 250); true`);
  await h.ok("observer.wait_for_selector", { chain: [C("#popup")], state: "visible", timeout: 3000 });
  await h.ok("observer.wait_for_text", { text: "saved!", timeout: 1000 });
  await h.ok("observer.wait_for_text", { text: "^Sav.d!$", regex: true, chain: [C("#popup")], timeout: 1000 });
  assert.equal((await h.fail("observer.wait_for_text", { text: "never here", timeout: 200 })).code, "TIMEOUT");
});

// ---------------------------------------------------------------- actions

test("click: full pointer sequence, dblclick, right click, link activation", { skip }, async () => {
  await h.open("form.html");
  await h.ok("locator.click", { chain: [C("#btn")] });
  const log = (await val("window.log")).filter((x) => x.startsWith("btn.") || x === "onclick");
  const order = ["btn.pointerdown", "btn.mousedown:0", "btn.pointerup", "btn.mouseup:0", "onclick", "btn.click"];
  const idx = order.map((x) => log.indexOf(x));
  assert.ok(idx.every((i) => i >= 0), JSON.stringify(log));
  assert.deepEqual([...idx].sort((a, b) => a - b), idx, "events out of order");
  await h.ok("locator.dblclick", { chain: [C("#btn")] });
  assert.equal(await val("window.clicks"), 3);
  assert.ok((await val("window.log")).includes("btn.dblclick"));
  await h.ok("locator.click", { chain: [C("#rbtn")], button: "right" });
  assert.ok((await val("window.log")).includes("rbtn.contextmenu"));
  await h.ok("locator.click", { chain: [C("#link")] });
  assert.equal(await val("location.hash"), "#clicked");
});

test("click scrolls offscreen elements into view", { skip }, async () => {
  await h.open("form.html");
  await val(`document.body.insertAdjacentHTML('beforeend', '<div style="height:3000px"></div><button id="far" onclick="window.far=1">far</button>'); true`);
  await h.ok("locator.click", { chain: [C("#far")] });
  assert.equal(await val("window.far"), 1);
  assert.ok((await val("window.scrollY")) > 1000);
});

test("fill: inputs, number, textarea, contenteditable, clear, errors", { skip }, async () => {
  await h.open("form.html");
  await h.ok("locator.fill", { chain: [C("#name")], text: "Ada Lovelace" });
  assert.equal(await val("document.getElementById('name').value"), "Ada Lovelace");
  const log = await val("window.log");
  assert.ok(log.includes("name:input") && log.includes("name:change"), JSON.stringify(log));
  await h.ok("locator.fill", { chain: [C("#name")], text: "Grace" }); // replaces, not appends
  assert.equal(await h.ok("locator.value", { chain: [C("#name")] }), "Grace");
  await h.ok("locator.fill", { chain: [C("#email")], text: "a@b.co" });
  assert.equal(await h.ok("locator.value", { chain: [C("#email")] }), "a@b.co");
  await h.ok("locator.fill", { chain: [C("#age")], text: "42" });
  assert.equal(await h.ok("locator.value", { chain: [C("#age")] }), "42");
  await h.ok("locator.fill", { chain: [C("#bio")], text: "line1\nline2" });
  assert.equal(await h.ok("locator.value", { chain: [C("#bio")] }), "line1\nline2");
  await h.ok("locator.fill", { chain: [C("#ce")], text: "rich text" });
  assert.equal(await val("document.getElementById('ce').textContent"), "rich text");
  await h.ok("locator.clear", { chain: [C("#name")] });
  assert.equal(await h.ok("locator.value", { chain: [C("#name")] }), "");
  assert.equal((await h.fail("locator.fill", { chain: [C("#btn")], text: "x" })).code, "INVALID_ELEMENT");
  assert.equal((await h.fail("locator.fill", { chain: [C("#color")], text: "x" })).code, "INVALID_ELEMENT");
});

test("fill triggers real input events (framework-controlled inputs)", { skip }, async () => {
  await h.open("form.html");
  await h.ok("locator.fill", { chain: [C("#controlled")], text: "hello" });
  assert.equal(await val("document.getElementById('mirror').textContent"), "hello");
  await h.ok("locator.fill", { chain: [C("#controlled")], text: "bye" });
  assert.equal(await val("document.getElementById('mirror').textContent"), "bye");
});

test("type and keyboard", { skip }, async () => {
  await h.open("form.html");
  await h.ok("locator.type", { chain: [C("#name")], text: "abc" });
  assert.equal(await h.ok("locator.value", { chain: [C("#name")] }), "abc");
  await h.ok("locator.type", { chain: [C("#name")], text: "def" });
  assert.equal(await h.ok("locator.value", { chain: [C("#name")] }), "abcdef"); // appends
  assert.ok((await val("window.log")).includes("name:keydown:a"));

  await h.ok("locator.focus", { chain: [C("#bio")] });
  await h.ok("keyboard.type", { text: "hi\nthere" });
  assert.equal(await h.ok("locator.value", { chain: [C("#bio")] }), "hi\nthere");

  await h.ok("locator.press", { chain: [C("#name")], key: "Control+a" });
  await h.ok("keyboard.press", { key: "Backspace" });
  assert.equal(await h.ok("locator.value", { chain: [C("#name")] }), "");
  assert.equal((await h.fail("keyboard.press", { key: "Hyper+x" })).code, "INVALID_ARGUMENT");
  assert.equal((await h.fail("keyboard.press", { key: "NoSuchKey" })).code, "INVALID_ARGUMENT");
});

test("Enter submits the form, Tab moves focus", { skip }, async () => {
  await h.open("form.html");
  await h.ok("locator.fill", { chain: [C("#name")], text: "Ada" });
  await h.ok("locator.press", { chain: [C("#name")], key: "Enter" });
  assert.equal((await val("window.submitted")).name, "Ada");
  await h.ok("locator.focus", { chain: [C("#name")] });
  await h.ok("keyboard.press", { key: "Tab" });
  assert.equal(await val("document.activeElement.id"), "email");
  await h.ok("keyboard.press", { key: "Shift+Tab" });
  assert.equal(await val("document.activeElement.id"), "name");
});

test("select, check, uncheck, hover", { skip }, async () => {
  await h.open("form.html");
  assert.deepEqual((await h.ok("locator.select", { chain: [C("#color")], values: ["g"] })).selected, ["g"]);
  assert.equal(await h.ok("locator.value", { chain: [C("#color")] }), "g");
  await h.ok("locator.select", { chain: [C("#color")], values: [{ label: "Blue" }] });
  assert.equal(await h.ok("locator.value", { chain: [C("#color")] }), "b");
  await h.ok("locator.select", { chain: [C("#color")], values: ["Red"] }); // by label text
  assert.equal(await h.ok("locator.value", { chain: [C("#color")] }), "r");
  await h.ok("locator.select", { chain: [C("#color")], values: [{ index: 1 }] });
  assert.equal(await h.ok("locator.value", { chain: [C("#color")] }), "g");
  assert.deepEqual((await h.ok("locator.select", { chain: [C("#multi")], values: ["1", "3"] })).selected, ["1", "3"]);
  assert.equal((await h.fail("locator.select", { chain: [C("#color")], values: ["purple"] })).code, "ELEMENT_NOT_FOUND");
  assert.equal((await h.fail("locator.select", { chain: [C("#name")], values: ["x"] })).code, "INVALID_ELEMENT");
  assert.ok((await val("window.log")).includes("color:change"));

  await h.ok("locator.check", { chain: [C("#agree")] });
  assert.equal(await val("document.getElementById('agree').checked"), true);
  await h.ok("locator.check", { chain: [C("#agree")] }); // idempotent
  assert.equal(await val("document.getElementById('agree').checked"), true);
  await h.ok("locator.uncheck", { chain: [C("#agree")] });
  assert.equal(await val("document.getElementById('agree').checked"), false);
  await h.ok("locator.check", { chain: [C("#r2")] });
  assert.equal(await val("document.getElementById('r2').checked"), true);

  await h.ok("locator.hover", { chain: [C("#hover")] });
  assert.ok((await val("window.log")).includes("hover"));
});

test("mouse: coordinates click and move", { skip }, async () => {
  await h.open("form.html");
  const box = await h.ok("locator.bounding_box", { chain: [C("#btn")] });
  const r = await h.ok("mouse.click", { x: box.x + box.width / 2, y: box.y + box.height / 2 });
  assert.equal(r.target, "#btn");
  assert.equal(await val("window.clicks"), 1);
  assert.equal((await h.fail("mouse.click", { x: -50, y: -50 })).code, "ELEMENT_NOT_FOUND");
});

// ---------------------------------------------------------------- scrolling

test("window scrolling and metrics", { skip }, async () => {
  await h.open("infinite_window.html");
  await sleep(400);
  let m = await h.ok("scroll.metrics", { container: "auto" });
  assert.equal(m.container, "window");
  assert.equal(m.viewportHeight, 800);
  assert.ok(m.scrollHeight > 2000 && m.atTop && !m.atBottom);
  m = await h.ok("scroll.by", { direction: "down", amount: 500, container: "auto" });
  assert.equal(m.scrollY, 500);
  assert.equal(m.moved.y, 500);
  assert.equal(m.finished, false);
  m = await h.ok("scroll.by", { direction: "up", amount: 200 });
  assert.equal(m.scrollY, 300);
  m = await h.ok("scroll.by", { direction: "down" }); // default: 80% of viewport
  assert.equal(m.moved.y, 640);
  m = await h.ok("scroll.to", { position: "top" });
  assert.equal(m.scrollY, 0);
  assert.equal(m.atTop, true);
  // Jumping to the bottom triggers the sentinel, which loads more cards: the bottom moved, so we are NOT finished.
  m = await h.ok("scroll.to", { position: "bottom", wait_ms: 800, quiet_ms: 400 });
  assert.ok(m.scrollY > 1500);
  assert.ok(m.newElements >= 20, `expected new cards, got ${m.newElements}`);
  assert.equal(m.finished, false);
  assert.equal((await h.fail("scroll.by", { direction: "sideways" })).code, "INVALID_ARGUMENT");
  assert.equal((await h.fail("scroll.to", { position: "middle" })).code, "INVALID_ARGUMENT");
  m = await h.ok("scroll.into_view", { chain: [C(".card", 0)] });
  assert.equal(m.scrollY < 100, true);
});

test("infinite scroll (IntersectionObserver sentinel): collect gets everything", { skip }, async () => {
  await h.open("infinite_window.html");
  const r = await h.ok("scroll.collect", { chain: [C(".card")], max_iterations: 60, fields: ["text", "href"] });
  assert.equal(r.count, 100);
  assert.equal(r.items.length, 100);
  assert.equal(new Set(r.items.map((i) => i.href)).size, 100);
  assert.equal(r.items[0].text, "Item 1");
  assert.equal(r.items[99].text, "Item 100");
  assert.equal(r.reason, "unchanged");
  assert.equal(r.finished, true);
  assert.equal(r.scroll.atBottom, true);
  // reaching the bottom after everything loaded reports finished
  const m = await h.ok("scroll.by", { direction: "down" });
  assert.equal(m.finished, true);
  assert.equal(m.newElements, 0);
});

test("collect honours max_items, max_iterations, key_attr, fields", { skip }, async () => {
  await h.open("infinite_window.html");
  let r = await h.ok("scroll.collect", { chain: [C(".card")], max_items: 30 });
  assert.equal(r.items.length, 30);
  assert.equal(r.reason, "max_items");

  await h.open("infinite_window.html");
  r = await h.ok("scroll.collect", { chain: [C(".card")], max_iterations: 2 });
  assert.equal(r.reason, "max_iterations");
  assert.equal(r.finished, false);
  assert.ok(r.count < 100 && r.iterations === 2);

  await h.open("infinite_window.html");
  r = await h.ok("scroll.collect", { chain: [C(".card")], max_iterations: 60, key_attr: "data-id", fields: ["attrs", "path"] });
  assert.equal(r.count, 100);
  assert.equal(r.items[5].attrs["data-id"], "id-6");
  assert.equal(r.items[5].text, undefined);
  assert.ok(r.items[5].path.includes(".card") || r.items[5].path.includes("div"));
});

test("until_loaded reaches the target or reports why not", { skip }, async () => {
  await h.open("infinite_window.html");
  let r = await h.ok("scroll.until_loaded", { chain: [C(".card")], min_count: 50, max_iterations: 60 });
  assert.equal(r.success, true);
  assert.equal(r.reason, "reached");
  assert.ok(r.count >= 50 && r.count < 100);
  assert.equal(r.items, undefined);
  r = await h.ok("scroll.until_loaded", { chain: [C(".card")], min_count: 500, max_iterations: 60 });
  assert.equal(r.success, false);
  assert.equal(r.reason, "unchanged");
  assert.equal(r.count, 100);
  assert.equal((await h.fail("scroll.until_loaded", { chain: [C(".card")] })).code, "INVALID_ARGUMENT");
});

test("nested scroll container: discovery, auto-pick, collect, wheel", { skip }, async () => {
  await h.open("nested.html");
  await sleep(400); // first batch of posts loads after 120ms
  const containers = await h.ok("scroll.containers");
  assert.deepEqual(containers.map((c) => c.id), ["feed", "sidebar"]); // largest first
  assert.equal(containers[0].axis, "y");
  assert.ok(containers[0].scrollHeight > containers[0].clientHeight);

  let m = await h.ok("scroll.metrics", { container: "auto" });
  assert.equal(m.container, "#feed"); // window cannot scroll, so the feed is chosen
  m = await h.ok("scroll.by", { direction: "down", amount: 300, chain: [C("#sidebar")] });
  assert.equal(m.container, "#sidebar");
  assert.equal(m.scrollY, 300);
  assert.equal(await val("window.scrollY"), 0);

  await h.open("nested.html");
  const r = await h.ok("scroll.collect", { chain: [C(".post")], max_iterations: 40, fields: ["text"] });
  assert.equal(r.count, 60);
  assert.equal(r.items.at(-1).text, "Post #60");
  assert.equal(r.reason, "unchanged");

  await h.open("nested.html");
  await sleep(400);
  const w = await h.ok("mouse.wheel", { x: 300, y: 300, dy: 250 });
  assert.equal(w.scrolled, true);
  assert.equal(await val("document.getElementById('feed').scrollTop"), 250);
  assert.deepEqual(await val("window.wheelSeen"), [250]);
});

test("explicit scroller via scroller_chain", { skip }, async () => {
  await h.open("nested.html");
  const r = await h.ok("scroll.collect", {
    chain: [C(".post")], scroller_chain: [C("#feed")], max_iterations: 40, fields: ["text"],
  });
  assert.equal(r.count, 60);
  assert.equal(r.scroll.container, "#feed");
  assert.equal((await h.fail("scroll.collect", { chain: [C(".post")], scroller_chain: [C("#missing")] })).code, "ELEMENT_NOT_FOUND");
});

test("virtualised list: nodes are recycled, collect still returns every row once", { skip }, async () => {
  await h.open("virtual.html");
  const r = await h.ok("scroll.collect", { chain: [C(".vrow")], max_iterations: 60, fields: ["text"] });
  assert.equal(r.count, 200);
  const texts = new Set(r.items.map((i) => i.text));
  for (let i = 0; i < 200; i++) assert.ok(texts.has(`Row ${i}`), `missing Row ${i}`);
  assert.ok((await val("document.querySelectorAll('.vrow').length")) < 30, "list really is virtualised");
});

// ---------------------------------------------------------------- observation

test("content_changed and scroll events are emitted and can be unsubscribed", { skip }, async () => {
  await h.open("infinite_window.html");
  await h.ok("observer.subscribe", { events: ["content_changed", "scroll"], debounce: 100 });
  await val(`document.body.append(document.createElement('div')); document.body.append(document.createElement('div')); true`);
  await sleep(500);
  const ev = await val("window.__events");
  const cc = ev.filter((e) => e.event === "content_changed");
  assert.ok(cc.length >= 1 && cc[0].data.added >= 2, JSON.stringify(ev));
  assert.equal(cc[0].type, "browserly_event");
  await h.ok("scroll.by", { direction: "down", amount: 100 });
  await sleep(500);
  assert.ok((await val("window.__events")).some((e) => e.event === "scroll" && e.data.scrollY === 100));

  await h.ok("observer.unsubscribe");
  const before = (await val("window.__events")).length;
  await val(`document.body.append(document.createElement('div')); window.scrollBy(0, 50); true`);
  await sleep(600);
  assert.equal((await val("window.__events")).length, before);
});

test("dom.query describes elements", { skip }, async () => {
  await h.open("form.html");
  const q = await h.ok("dom.query", { chain: [C("li.row")] });
  assert.equal(q.count, 3);
  assert.equal(q.elements[1].text, "beta");
  assert.equal(q.elements[1].tag, "li");
  assert.equal(q.elements[1].visible, true);
  assert.match(await h.ok("dom.text"), /Sign up/);
  assert.match(await h.ok("dom.html"), /<title>Form fixture<\/title>/);
});
