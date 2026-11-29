"""SDK <-> host <-> (fake) extension, using the real host process."""

import json
import os
import socket
import threading
import time

import pytest

import humanbrowser as hb
from conftest import ExtError


TAB = {"id": 42, "windowId": 1, "index": 0, "url": "https://example.com/", "title": "Example", "active": True, "status": "complete"}


def connect(host, **kw):
    return hb.Browser.connect(host.socket_path, connect_timeout=3, **kw)


def test_connect_requires_extension(host):
    with pytest.raises(hb.BrowserUnavailableError, match="extension"):
        hb.Browser.connect(host.socket_path, connect_timeout=0.4)


def test_no_host_running(hb_home):
    with pytest.raises(hb.BrowserUnavailableError, match="Cannot reach"):
        hb.Browser.connect(os.path.join(hb_home, "missing.sock"))


def test_status_and_disconnect(host):
    host.ready()
    b = connect(host)
    assert b.connected
    st = b.status()
    assert st["extensionConnected"] is True and st["extensionVersion"] == "test"
    b.disconnect()
    assert not b.connected
    with pytest.raises(hb.ConnectionError):
        b.status()


def test_tabs_list_get_open_close(host):
    host.ready()
    host.handlers["tabs.list"] = lambda m: [TAB, {**TAB, "id": 43, "active": False}]
    host.handlers["tabs.get"] = lambda m: {**TAB, "id": m["target"]["tabId"]}
    host.handlers["tabs.open"] = lambda m: {**TAB, "id": 99, "url": m["args"]["url"]}
    host.handlers["tabs.close"] = lambda m: {"closed": m["target"]["tabId"]}
    b = connect(host)
    pages = b.tabs.list()
    assert [p.tab_id for p in pages] == [42, 43]
    assert b.tabs.get(42) is pages[0]  # same tab, same Page object
    page = b.tabs.open("https://example.org")
    assert page.tab_id == 99
    assert host.received[-1]["args"]["url"] == "https://example.org"
    b.tabs.close(page)
    assert page.closed
    with pytest.raises(hb.TabNotFoundError):
        page.title()


def test_error_codes_map_to_exceptions(host):
    host.ready()
    cases = {
        "ELEMENT_NOT_FOUND": hb.ElementNotFoundError,
        "ELEMENT_NOT_VISIBLE": hb.ElementNotVisibleError,
        "TIMEOUT": hb.TimeoutError,
        "PERMISSION_DENIED": hb.PermissionDeniedError,
        "TAB_NOT_FOUND": hb.TabNotFoundError,
        "EXECUTION_ERROR": hb.ExecutionError,
        "SOMETHING_NEW": hb.ExecutionError,
    }
    b = connect(host)
    page = b.tabs.get(42) if False else hb.Page(b, 42)
    b._pages[42] = page
    for code, cls in cases.items():
        def boom(m, code=code):
            raise ExtError(code, f"msg {code}")
        host.handlers["locator.click"] = boom
        with pytest.raises(cls) as e:
            page.locator("#x").click()
        assert e.value.code == code and code in str(e.value)
        page._closed = False  # TAB_NOT_FOUND marks it closed


def test_args_are_forwarded_with_chain_and_timeout(host):
    host.ready()
    host.handlers["locator.fill"] = lambda m: {"filled": True}
    b = connect(host)
    page = hb.Page(b, 7)
    page.locator("form").locator("input").nth(1).fill("hello", timeout=2)
    sent = host.received[-1]
    assert sent["command"] == "locator.fill"
    assert sent["target"] == {"tabId": 7}
    assert sent["args"] == {"chain": [{"sel": "form", "nth": None}, {"sel": "input", "nth": 1}], "text": "hello", "timeout": 2000}


def test_request_timeout(host):
    host.ready()
    gate = threading.Event()
    host.handlers["dom.text"] = lambda m: (gate.wait(5), "late")[1]
    b = connect(host)
    t0 = time.monotonic()
    with pytest.raises(hb.TimeoutError):
        b._request("dom.text", {"tabId": 1}, timeout=0.3)
    assert time.monotonic() - t0 < 2
    gate.set()
    time.sleep(0.2)
    # the late response must not break later calls
    host.handlers["dom.text"] = lambda m: "ok"
    assert b._request("dom.text", {"tabId": 1}) == "ok"


def test_concurrent_requests_from_two_clients_do_not_mix(host):
    host.ready()
    host.handlers["dom.title"] = lambda m: (time.sleep(0.05), f"title-{m['target']['tabId']}")[1]
    b1, b2 = connect(host), connect(host)
    results = {}

    def run(name, b, tab):
        results[name] = [b._request("dom.title", {"tabId": tab}) for _ in range(5)]

    ts = [threading.Thread(target=run, args=("a", b1, 1)), threading.Thread(target=run, args=("b", b2, 2))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results["a"] == ["title-1"] * 5 and results["b"] == ["title-2"] * 5
    # ids from different clients were re-keyed by the host
    ids = [m["id"] for m in host.received]
    assert len(set(ids)) == len(ids)


def test_parallel_requests_one_client(host):
    host.ready()
    host.handlers["dom.title"] = lambda m: (time.sleep(0.3), f"t{m['target']['tabId']}")[1]
    b = connect(host)
    out = {}
    t0 = time.monotonic()
    ts = [threading.Thread(target=lambda i=i: out.__setitem__(i, b._request("dom.title", {"tabId": i}))) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == {i: f"t{i}" for i in range(6)}
    assert time.monotonic() - t0 < 1.2  # overlapped, not serialised


def test_events_reach_page_handlers(host):
    host.ready()
    b = connect(host)
    page = hb.Page(b, 5)
    b._pages[5] = page
    got = []
    done = threading.Event()
    page.on("navigation", lambda d: (got.append(d), done.set()))
    host.event("navigation", 5, {"status": "complete", "url": "https://x/"})
    host.event("navigation", 6, {"status": "complete", "url": "https://other/"})  # other tab: ignored
    assert done.wait(2)
    assert got == [{"status": "complete", "url": "https://x/"}]
    host.event("tab_closed", 5)
    for _ in range(40):
        if page.closed:
            break
        time.sleep(0.05)
    assert page.closed


def test_page_side_event_subscription(host):
    host.ready()
    host.handlers["observer.subscribe"] = lambda m: {"subscribed": m["args"]["events"]}
    host.handlers["observer.unsubscribe"] = lambda m: {"subscribed": []}
    b = connect(host)
    page = hb.Page(b, 5)
    b._pages[5] = page
    seen = threading.Event()
    handler = lambda d: seen.set()
    page.on("content_changed", handler)
    assert host.received[-1]["command"] == "observer.subscribe"
    assert host.received[-1]["args"]["events"] == ["content_changed"]
    host.event("content_changed", 5, {"added": 3})
    assert seen.wait(2)
    page.off("content_changed", handler)
    assert host.received[-1]["command"] == "observer.unsubscribe"


def test_host_rejects_bad_requests(host):
    host.ready()
    s = socket.socket(socket.AF_UNIX)
    s.connect(host.socket_path)
    f = s.makefile("rwb")

    def ask(obj):
        f.write((obj if isinstance(obj, bytes) else json.dumps(obj).encode()) + b"\n")
        f.flush()
        return json.loads(f.readline())

    r = ask(b"{not json")
    assert r["error"]["code"] == "PROTOCOL_ERROR" and r["id"] is None
    r = ask({"protocolVersion": "1.0", "id": "a", "command": "shell.exec"})
    assert r["error"]["code"] == "UNKNOWN_COMMAND" and r["id"] == "a"
    r = ask({"protocolVersion": "9.0", "id": "b", "command": "tabs.list"})
    assert r["error"]["code"] == "PROTOCOL_ERROR" and r["id"] == "b"
    assert not any(m["command"] == "shell.exec" for m in host.received)  # never forwarded
    s.close()


def test_oversized_request_is_refused(host):
    host.ready()
    b = connect(host)
    with pytest.raises(hb.ProtocolError) as e:
        b._request("dom.evaluate", {"tabId": 1}, {"expression": "x" * (1100 * 1024)})
    assert e.value.code == "MESSAGE_TOO_LARGE"
    assert b.status()["extensionConnected"]  # connection still usable


def test_host_survives_oversized_line_from_raw_client(host):
    host.ready()
    s = socket.socket(socket.AF_UNIX)
    s.connect(host.socket_path)
    f = s.makefile("rwb")
    f.write(b'{"id":"big","pad":"' + b"x" * (3 * 1024 * 1024) + b'"}\n')
    f.flush()
    assert json.loads(f.readline())["error"]["code"] == "MESSAGE_TOO_LARGE"
    f.write(json.dumps({"protocolVersion": "1.0", "id": "ok", "command": "browser.status"}).encode() + b"\n")
    f.flush()
    r = json.loads(f.readline())
    assert r["id"] == "ok" and r["success"]
    s.close()


def test_socket_is_private(host):
    mode = os.stat(host.socket_path).st_mode & 0o777
    assert mode == 0o600
    assert os.stat(host.home).st_mode & 0o777 == 0o700


def test_denied_commands_from_config(hb_home):
    import subprocess, sys
    from conftest import ROOT, FakeExtension
    with open(os.path.join(hb_home, "config.json"), "w") as f:
        json.dump({"denied_commands": ["dom.evaluate"]}, f)
    env = dict(os.environ, HUMANBROWSER_HOME=hb_home, HUMANBROWSER_DEV="1")
    proc = subprocess.Popen([sys.executable, str(ROOT / "native-host" / "host.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
    try:
        sock = os.path.join(hb_home, "host.sock")
        for _ in range(100):
            if os.path.exists(sock):
                break
            time.sleep(0.05)
        ext = FakeExtension(proc)
        ext.handlers["dom.evaluate"] = lambda m: 1
        ext.ready()
        b = hb.Browser.connect(sock, connect_timeout=3)
        with pytest.raises(hb.PermissionDeniedError, match="disabled by host"):
            b._request("dom.evaluate", {"tabId": 1}, {"expression": "1"})
        assert not ext.received
    finally:
        proc.stdin.close()
        proc.wait(timeout=5)


def test_extension_disconnect_fails_inflight_and_removes_socket(host):
    host.ready()
    gate = threading.Event()
    host.handlers["dom.text"] = lambda m: gate.wait(10)
    b = connect(host)
    err = []
    t = threading.Thread(target=lambda: err.append(_catch(lambda: b._request("dom.text", {"tabId": 1}))))
    t.start()
    time.sleep(0.2)
    host.proc.stdin.close()  # Chrome goes away
    t.join(5)
    assert isinstance(err[0], (hb.BrowserUnavailableError, hb.ConnectionError))
    host.proc.wait(timeout=5)
    assert not os.path.exists(host.socket_path)
    gate.set()


def test_old_host_does_not_delete_new_hosts_socket(host, hb_home):
    """When the extension reconnects, a new host takes over the socket path before the old one exits."""
    host.ready()
    os.unlink(host.socket_path)
    replacement = socket.socket(socket.AF_UNIX)
    replacement.bind(host.socket_path)
    host.proc.stdin.close()
    host.proc.wait(timeout=5)
    assert os.path.exists(host.socket_path)
    replacement.close()


def _catch(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return e
