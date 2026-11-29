# Testing

```bash
pip install -e '.[dev]'
pytest                                   # everything (~100 s)
pytest tests/test_protocol.py tests/test_browser.py tests/test_cli.py   # fast, no browser needed (~4 s)
pytest -m browser                        # only the tests that launch Chrome
pytest -k reload tests/test_e2e_chrome.py   # one test
```

There are four layers. Each catches a different class of bug.

| Layer | Files | Needs | What it proves |
|---|---|---|---|
| Protocol + host + SDK | `tests/test_protocol.py`, `tests/test_browser.py` | Python only | Framing, validation, schema sync, request routing, errors, timeouts, events, socket permissions. Runs the **real host process** with a fake extension on its stdio. |
| CLI + packaging | `tests/test_cli.py`, `tests/test_packaging.py`, `tests/test_release.py` | Python (packaging needs `setuptools>=77`) | `browserly install/update/uninstall/doctor` against temp directories, the launcher starting the host from a bare environment, and a built wheel: its metadata, that it contains the SDK, host and every file the extension manifest references, and that the unpacked wheel installs itself; plus the version-bump script the release workflow uses. |
| Page engines | `tests/engine/engine.test.mjs` (run from `tests/test_engines.py`) | Node 22+, Chrome | The real `extension/engines/*.js` against fixture pages in headless Chrome over CDP. |
| End to end | `tests/test_e2e_chrome.py` | Chrome for Testing or Chromium, Node | Real browser + the real extension + native messaging + host + SDK. |

## 1. Protocol, host and SDK

`tests/conftest.py` starts the host (`python -m browserly.host`) in a temp `BROWSERLY_HOME` with `BROWSERLY_DEV=1` (lets it run without
Chrome's origin argument) and plays the extension: it reads framed requests from the host's stdout and answers on its
stdin. Tests register handlers per command, e.g. `host.handlers["tabs.list"] = lambda m: [...]`.

Covered: native framing, truncated frames, request validation (bad ids, versions, commands, targets), the 1 MiB limit
(SDK-side and host-side), two clients with colliding ids, parallel requests, late responses after a timeout, event
delivery to the right page, `content_changed` subscribe/unsubscribe, host config denials, socket and directory modes,
the extension disconnecting mid-request, and a replaced socket not being deleted by the old host.

`test_protocol.py` also checks that `protocol/schema.json` equals `scripts/gen_schema.py` output and that every command in
`protocol.py` has a handler in `extension/router.js` (and vice versa).

## 2. Page engines

`tests/engine/harness.mjs` starts a local HTTP server for `tests/engine/fixtures/`, launches headless Chrome with a
throwaway profile, connects over CDP, injects the engine files, and calls `window.__browserly.run(command, args)` exactly as the
extension does. `chrome.runtime.sendMessage` is stubbed to capture events.

Fixtures: `form.html` (inputs, select, checkbox, contenteditable, an overlay, a delayed element, a React-style controlled
input), `infinite_window.html` (IntersectionObserver sentinel with simulated latency), `nested.html` (scrolling inner
container, window can't scroll), `virtual.html` (a virtualised list that recycles DOM nodes).

```bash
node --test tests/engine/engine.test.mjs                       # all
node --test --test-name-pattern="virtualised" tests/engine/engine.test.mjs
CHROME_BIN="/path/to/chrome" node --test tests/engine/engine.test.mjs
```

The scroll tests take 5–10 s each on purpose: they wait for real DOM quiescence. `harness.mjs` fails a hung call after
90 s with the command that stalled.

## 3. End to end

`tests/test_e2e_chrome.py` launches Chrome for Testing/Chromium with `--load-extension`, a throwaway `--user-data-dir`,
and the native-messaging manifest installed **into that profile only** (never your own browser), then drives it through
the Python SDK: tabs and navigation, forms, permission gating, infinite scroll in a background tab, nested containers,
virtualised lists, events, multi-tab concurrency, same-tab ordering, screenshots, protected pages, and
`extension.reload`.

Notes:

- It needs a binary that honours `--load-extension`. **Branded Chrome 137+ does not**, so use Chrome for Testing or
  Chromium. The test looks in the Playwright cache (`~/Library/Caches/ms-playwright/chromium-*`), common Linux paths, or
  `BROWSERLY_TEST_CHROME=/path/to/binary`. Without one the tests are skipped. Install one with
  `npx playwright install chromium`.
- The test copy of the extension gets `host_permissions` up front, because granting the real optional permission needs a
  human click.
- `tests/e2e/sw_eval.mjs` evaluates code inside the extension's service worker (used to flip the `evaluate` permission).
- Chrome's output goes to `chrome.log` in the temp directory; on a startup failure the test prints its tail.

## Trying it against your own Chrome

Install and load the extension ([installing.md](installing.md)), then run an example, or:

```bash
python3 - <<'PY'
from browserly import Browser
with Browser.connect() as b:
    p = b.tabs.open("https://example.com", active=True)
    print(p.title()); p.screenshot("screenshots/example.png"); p.close()
PY
```

`screenshots/` is git-ignored.

## Writing tests

- Host/SDK behaviour: add a handler to the `host` fixture and assert on `host.received` (what the extension would see).
- Page behaviour: add a fixture page and a `test(...)` in `engine.test.mjs`; use `h.ok(cmd, args)` / `h.fail(cmd, args)`.
- Anything involving Chrome APIs (tabs, navigation, screenshots, permissions): add to `test_e2e_chrome.py`.
- Don't assert on timing windows tighter than the scroll settle times (250 ms quiet period by default).
