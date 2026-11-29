"""End-to-end: real Chrome + the real extension + native messaging + the real host + the Python SDK.

Runs a throwaway Chrome for Testing / Chromium profile (never your own browser). The native-messaging manifest
is installed into that profile only. Skipped when no suitable Chromium binary is available
(set BROWSERLY_TEST_CHROME to a Chromium/Chrome-for-Testing binary).
"""

from __future__ import annotations

import glob
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

import browserly as bl

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "engine" / "fixtures"


def find_chromium() -> str | None:
    cands = [os.environ.get("BROWSERLY_TEST_CHROME")]
    cands += glob.glob(os.path.expanduser("~/Library/Caches/ms-playwright/chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"))
    cands += glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"))
    cands += ["/usr/bin/chromium", "/usr/bin/chromium-browser"]
    return next((c for c in cands if c and os.path.exists(c)), None)


CHROMIUM = find_chromium()
pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(CHROMIUM is None or shutil.which("node") is None, reason="needs Chromium (BROWSERLY_TEST_CHROME) and node"),
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Env:
    pass


@pytest.fixture(scope="module")
def env():
    e = Env()
    base = Path(tempfile.mkdtemp(prefix="ble2e", dir="/tmp"))
    e.base = base
    home = base / "home"
    profile = base / "profile"
    ext = base / "ext"
    shutil.copytree(ROOT / "extension", ext)

    # Test-only copy: grant host access up front (the real extension asks the user, which needs a click).
    manifest = json.loads((ext / "manifest.json").read_text())
    manifest["host_permissions"] = manifest.pop("optional_host_permissions")
    (ext / "manifest.json").write_text(json.dumps(manifest))

    # Native messaging manifest goes into the throwaway profile only.
    nm_dir = profile / "NativeMessagingHosts"
    sub_env = dict(os.environ, BROWSERLY_HOME=str(home), PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT / "python"), os.environ.get("PYTHONPATH")])))
    subprocess.run(
        [sys.executable, "-m", "browserly", "install", "--manifest-dir", str(nm_dir)],
        env=sub_env, check=True, capture_output=True,
    )

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(FIXTURES), **kw)

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    e.url = f"http://127.0.0.1:{httpd.server_address[1]}"

    e.debug_port = free_port()
    log = open(base / "chrome.log", "wb")
    e.proc = subprocess.Popen(
        [
            CHROMIUM, "--headless=new", f"--user-data-dir={profile}", f"--load-extension={ext}",
            f"--remote-debugging-port={e.debug_port}", "--no-first-run", "--no-default-browser-check",
            "--use-mock-keychain", "--password-store=basic", "--window-size=1000,800",
            "--disable-features=DisableLoadExtensionCommandLineSwitch", "--enable-unsafe-extension-debugging",
            "about:blank",
        ],
        env=sub_env, stdout=log, stderr=log,
    )
    sock = home / "host.sock"
    e.socket = str(sock)
    deadline = time.time() + 30
    while time.time() < deadline and not sock.exists():
        time.sleep(0.2)
    if not sock.exists():
        e.proc.kill()
        pytest.fail("native host never started; chrome.log:\n" + (base / "chrome.log").read_text(errors="replace")[-3000:])
    e.sw_eval = lambda expr: subprocess.run(
        ["node", str(ROOT / "tests" / "e2e" / "sw_eval.mjs"), str(e.debug_port), expr],
        capture_output=True, text=True, timeout=30,
    )
    yield e
    e.proc.terminate()
    try:
        e.proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        e.proc.kill()
    httpd.shutdown()
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def browser(env):
    b = bl.Browser.connect(env.socket, connect_timeout=20)
    yield b
    for p in list(b.tabs.list()):
        if p.url.startswith("http://127.0.0.1"):
            try:
                p.close()
            except bl.BrowserlyError:
                pass
    b.disconnect()


def test_connects_to_running_chrome(browser):
    st = browser.status()
    assert st["extensionConnected"] and st["extensionVersion"] == "0.1.0"
    assert "Chrome" in st["userAgent"]
    assert browser.connected


def test_tab_lifecycle_and_navigation(browser, env):
    before = {p.tab_id for p in browser.tabs.list()}
    page = browser.tabs.open(f"{env.url}/form.html")
    assert page.tab_id not in before
    assert page.title() == "Form fixture"
    assert page.url.endswith("/form.html")
    assert any(p.tab_id == page.tab_id for p in browser.tabs.list())
    assert browser.tabs.get(page.tab_id) is page

    page.goto(f"{env.url}/infinite_window.html")
    assert page.title() == "Infinite window"
    page.back()
    assert page.title() == "Form fixture"
    page.forward()
    assert page.title() == "Infinite window"
    page.reload()
    assert page.url.endswith("infinite_window.html")

    dup = browser.tabs.duplicate(page)
    assert dup.tab_id != page.tab_id and dup.url == page.url
    dup.activate()
    assert browser.tabs.get(dup.tab_id).info()["active"]

    page.close()
    assert page.closed
    with pytest.raises(bl.TabNotFoundError):
        page.title()
    dup.close()


def test_unsafe_urls_refused(browser, env):
    page = browser.tabs.open(f"{env.url}/form.html")
    for url in ["javascript:alert(1)", "data:text/html,hi", "chrome://settings", "ftp://x/"]:
        with pytest.raises(bl.BrowserlyError) as e:
            page.goto(url)
        assert e.value.code == "INVALID_ARGUMENT", url
    with pytest.raises(bl.BrowserlyError):
        browser.tabs.open("javascript:alert(1)")


def test_forms_and_locators_through_the_whole_stack(browser, env):
    page = browser.tabs.open(f"{env.url}/form.html")
    assert "Sign up" in page.text()
    assert "<title>Form fixture</title>" in page.html()
    page.locator("#name").fill("Ada Lovelace")
    page.locator("label:has(#email) input").fill("ada@example.com")
    assert page.locator("#name").value() == "Ada Lovelace"
    page.locator("#color").select("Blue")
    page.locator("#agree").check()
    page.locator('role=button[name="Create account"]').click()
    # the fixture records the submitted form; read it back through a locator on a log we render
    page.locator("#btn").click()
    assert page.locator("text=Click me").count() == 1
    assert page.locator("li.row").all_texts() == ["alpha", "beta", "gamma"]
    assert page.locator("li.row").nth(1).text() == "beta"
    assert page.locator("#hid").is_visible() is False
    page.wait_for_selector("#late", state="attached", timeout=5)
    page.wait_for_text("late button", timeout=5)
    info = page.query("li.row")
    assert info["count"] == 3 and info["elements"][0]["text"] == "alpha"

    with pytest.raises(bl.ElementNotFoundError):
        page.locator("#nope").click(timeout=0.3)
    with pytest.raises(bl.ElementNotVisibleError):
        page.locator("#hid").click(timeout=0.3)
    with pytest.raises(bl.ElementNotVisibleError, match="covered"):
        page.locator("#covered").click(timeout=0.3)
    with pytest.raises(bl.TimeoutError):
        page.wait_for_selector("#never", timeout=0.3)


def test_evaluate_is_permission_gated(browser, env):
    page = browser.tabs.open(f"{env.url}/form.html")
    with pytest.raises(bl.PermissionDeniedError, match="evaluate"):
        page.evaluate("1+1")
    with pytest.raises(bl.PermissionDeniedError):
        page.wait_for_function("true")
    try:
        r = env.sw_eval("chrome.storage.local.set({permissions: {evaluate: true}}).then(() => true)")
        assert r.returncode == 0, r.stderr
        time.sleep(0.3)
        assert page.evaluate("1+1") == 2
        assert page.evaluate("document.title") == "Form fixture"
        assert page.evaluate("Promise.resolve({a: [1, 2]})") == {"a": [1, 2]}
        with pytest.raises(bl.ExecutionError, match="ReferenceError"):
            page.evaluate("nope.nope")
        page.evaluate("setTimeout(() => document.body.dataset.ready = '1', 300)")
        assert page.wait_for_function("document.body.dataset.ready === '1'", timeout=5) is True
        with pytest.raises(bl.TimeoutError):
            page.wait_for_function("false", timeout=0.4)
    finally:
        env.sw_eval("chrome.storage.local.set({permissions: {evaluate: false}}).then(() => true)")
        time.sleep(0.3)


def test_infinite_scroll_in_a_background_tab(browser, env):
    """Background tabs do not render; collect() must bring the tab forward on its own."""
    page = browser.tabs.open(f"{env.url}/infinite_window.html")  # active=False by default
    other = browser.tabs.open(f"{env.url}/form.html", active=True)
    assert not page.info()["active"]
    items = page.scroll.collect(".card", max_iterations=60, fields=["text", "href"])
    assert len(items) == 100
    assert items[0]["text"] == "Item 1" and items[-1]["text"] == "Item 100"
    assert len({i["href"] for i in items}) == 100
    other.close()


def test_nested_container_and_virtual_list(browser, env):
    nested = browser.tabs.open(f"{env.url}/nested.html")
    nested.wait_for_selector(".post")
    containers = nested.scroll.containers()
    assert containers[0]["id"] == "feed"
    m = nested.scroll.down(300)
    assert m["container"] == "#feed" and m["scrollY"] == 300
    assert nested.scroll.element("#sidebar", "down", 200)["scrollY"] == 200
    res = nested.scroll.collect_result(".post", max_iterations=40, fields=["text"])
    assert res["count"] == 60 and res["reason"] == "unchanged" and res["finished"]

    virt = browser.tabs.open(f"{env.url}/virtual.html")
    r = virt.scroll.until_loaded(".vrow", 120, max_iterations=60)
    assert r["success"] and r["count"] >= 120
    rows = virt.scroll.collect(".vrow", max_iterations=60, fields=["text"], from_top=True)
    assert {x["text"] for x in rows} == {f"Row {i}" for i in range(200)}
    nested.mouse.wheel(dy=100, x=300, y=300)  # emulated wheel scrolls the feed
    assert nested.scroll.metrics()["scrollY"] >= 100


def test_events_and_external_close(browser, env):
    page = browser.tabs.open(f"{env.url}/form.html")
    navs, changes = [], []
    done = threading.Event()
    page.on("navigation", lambda d: navs.append(d) or (d.get("status") == "complete" and done.set()))
    page.on("content_changed", changes.append)
    page.goto(f"{env.url}/infinite_window.html")
    assert done.wait(10)
    assert navs[-1]["url"].endswith("infinite_window.html")
    page.locator("body").wait_for("attached")
    page.scroll.to_bottom()
    deadline = time.time() + 5
    while not changes and time.time() < deadline:
        time.sleep(0.1)
    assert changes, "no content_changed events (observer should survive navigation)"

    other = bl.Browser.connect(env.socket)  # a second SDK process closes the tab
    other.tabs.get(page.tab_id).close()
    deadline = time.time() + 5
    while not page.closed and time.time() < deadline:
        time.sleep(0.05)
    assert page.closed
    other.disconnect()


def test_multiple_tabs_concurrently(browser, env):
    pages = [browser.tabs.open(f"{env.url}/form.html") for _ in range(4)]
    errors, out = [], {}

    def work(i, p):
        try:
            p.locator("#name").fill(f"user-{i}")
            for _ in range(5):
                p.locator("#name").type("!")
            out[i] = p.locator("#name").value()
        except Exception as ex:  # noqa: BLE001
            errors.append(ex)

    ts = [threading.Thread(target=work, args=(i, p)) for i, p in enumerate(pages)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert not errors, errors
    assert out == {i: f"user-{i}!!!!!" for i in range(4)}


def test_same_tab_commands_are_serialised(browser, env):
    """A blocked command holds its tab's queue; other tabs and tab management stay responsive."""
    a = browser.tabs.open(f"{env.url}/form.html")
    b = browser.tabs.open(f"{env.url}/form.html")
    done: dict[str, float] = {}

    def blocked():
        with pytest.raises(bl.TimeoutError):
            a.wait_for_selector("#never", timeout=1.5)  # holds tab A's queue for ~1.5s
        done["wait"] = time.monotonic()

    def queued():
        a.text()  # same tab: must run only after the wait finished
        done["queued_text"] = time.monotonic()

    t1 = threading.Thread(target=blocked)
    t1.start()
    time.sleep(0.3)
    t2 = threading.Thread(target=queued)
    t2.start()
    time.sleep(0.2)

    t0 = time.monotonic()
    b.text()  # other tab: immediate
    assert any(p.tab_id == a.tab_id for p in browser.tabs.list())  # tab management: unqueued
    assert time.monotonic() - t0 < 1.0
    assert "queued_text" not in done

    t1.join(10)
    t2.join(10)
    assert done["queued_text"] >= done["wait"]


def test_screenshot(browser, env, tmp_path):
    page = browser.tabs.open(f"{env.url}/form.html")
    data = page.screenshot(tmp_path / "shot.png")
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 2000
    assert (tmp_path / "shot.png").read_bytes() == data
    jpg = page.screenshot(tmp_path / "shot.jpg")
    assert jpg[:2] == b"\xff\xd8"


def test_pages_the_extension_may_not_touch(browser, env):
    blank = browser.tabs.open("about:blank")
    try:
        with pytest.raises(bl.PermissionDeniedError):
            blank.text()
    finally:
        blank.close()


def test_extension_reload_restarts_the_host(env):
    """What `browserly update` relies on: extension.reload -> new service worker -> new host process."""
    own = bl.Browser.connect(env.socket, connect_timeout=20)
    before = own.status()["hostPid"]
    own.reload_extension()
    own.disconnect()
    deadline = time.time() + 30
    after = None
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            b = bl.Browser.connect(env.socket, connect_timeout=3)
            after = b.status()["hostPid"]
            b.disconnect()
            if after != before:
                break
        except bl.BrowserUnavailableError:
            continue
    assert after is not None and after != before, "extension did not come back with a new host"
