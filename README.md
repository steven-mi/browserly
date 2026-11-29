<p align="center">
  <img src="https://raw.githubusercontent.com/steven-mi/browserly/main/docs/assets/logo.svg" alt="Browserly" width="96" height="96">
</p>

<h1 align="center">Browserly</h1>

**Programmatically give access to your browser, for agents, automations and anything else that needs it.**

Browserly lets a program use the Chrome you already have open: your tabs, your logins, your cookies. Agents, scripts and
automations get a clean API (`Browser` / `Tabs` / `Page` / `Locator` / `Scroll`) instead of a separate, logged-out
automated browser. Under the hood a Manifest V3 extension runs the commands, a native-messaging host connects it to local
programs over a private socket, and nothing listens on the network. You decide which sites the program may touch.

```python
from browserly import Browser

with Browser.connect() as browser:
    page = browser.tabs.open("https://example.com")
    page.locator("#search").fill("example query")
    page.locator("button.search").click()
    page.wait_for_selector(".result")
    results = page.scroll.collect(".result", max_iterations=20)   # infinite scroll
    page.screenshot("results.png")
```

**Docs:** [Installing](https://github.com/steven-mi/browserly/blob/main/docs/installing.md) · [Architecture](https://github.com/steven-mi/browserly/blob/main/docs/architecture.md) · [Testing](https://github.com/steven-mi/browserly/blob/main/docs/testing.md)

## Status

Phases 1–3 of the design are implemented and tested, plus the DOM-level parts of phase 4.

| | |
|---|---|
| Tabs: list / open / close / activate / duplicate, navigation (goto, reload, back, forward) | done |
| Locators: CSS, XPath, text, role+name, testid; chaining, `nth`; click, fill, type, press, select, check, hover, waits | done |
| Scrolling: window, nested containers (auto-discovery), infinite scroll, virtualised lists, lazy loading, completion info | done |
| Observation: `wait_for_*`, `page.on("navigation" \| "content_changed" \| "scroll" \| "tab_closed")` | done |
| Screenshots (visible viewport), mouse / keyboard (DOM events) | done |
| Multi-tab: concurrent across tabs, ordered within a tab | done |
| Trusted OS-level input (the "native helper"), full-page / element screenshots, iframe targeting from the SDK | **not built** |
| Cancellation, retry policies, Windows installer, Chrome Web Store listing, Node SDK, MCP server | **not built** |

## Install

```bash
pip install browserly-py      # the distribution is browserly-py; you import `browserly`
browserly install             # registers the native host with your Chromium browsers
```

1. Open `chrome://extensions`, enable **Developer mode**, **Load unpacked** and choose the folder `browserly install`
   printed (`~/.browserly/extension`).
2. The options page opens on first load. **Grant site access** (all sites, or specific origins). Without it the
   extension can list and open tabs but cannot read or act on pages.
3. `browserly doctor` checks every step and the live connection.

To upgrade: `pip install -U browserly-py && browserly update`. It refreshes the host and asks the running extension to
reload itself (if Chrome is not connected, use the reload icon on `chrome://extensions`). Loading the extension the first
time still needs "Load unpacked" once.

From a clone: `pip install -e .`, then the same steps; Load unpacked uses `./extension`, and `browserly update --pull`
pulls first. Not released yet? `pip install git+https://github.com/steven-mi/browserly.git` works too.

The extension ID is pinned by the `key` in `manifest.json` (`kolnbghimjimjdckimcjklcpohocbajd`). If you publish under
another ID: `browserly install --extension-id <id>`. `browserly uninstall` removes the host registration. macOS and
Linux only for now. Details and troubleshooting: [docs/installing.md](https://github.com/steven-mi/browserly/blob/main/docs/installing.md).

## How it fits together

```
Python SDK ──(newline JSON, Unix socket 0600)──> native host ──(native messaging stdio)──> extension ──> page
```

Chrome starts the host and owns its stdin/stdout, so a separate SDK process cannot talk to it directly. The host
therefore also listens on a private Unix socket (`~/.browserly/host.sock`, directory `0700`, socket `0600`). No TCP
port is opened. The wire format is documented in `protocol/schema.json` (generated from `python/browserly/host/protocol.py` by
`scripts/gen_schema.py`; a test fails if they drift).

Things the design document did not mention but the implementation had to decide:

- **1 MiB limit.** Chrome rejects host→browser messages over 1 MiB, which is the *request* direction. Requests are
  size-checked in the SDK and the host (`MESSAGE_TOO_LARGE`); responses may be up to 64 MiB (screenshots, collected items).
- **Extra permissions:** `nativeMessaging` (required), `storage` (owner-controlled settings), `alarms` (reconnect after
  the service worker sleeps). Host access is `optional_host_permissions`, granted by the user on the options page.
- **Background tabs don't render.** IntersectionObserver, rAF and timers stall in a hidden tab, which breaks lazy
  loading. `scroll.collect()` / `until_loaded()` therefore activate the tab first (`activate=False` to opt out).
  Screenshots do the same and restore the previously active tab. Foreground-dependent commands on several tabs at the same
  time will compete for the active tab: run those one tab at a time.
- **Back/forward** use the page's Navigation API, because `chrome.tabs.goBack` skips history entries created without
  user interaction (which all automated navigations are) and often reports nothing to go back to.
- **Page world:** engines run in the extension's isolated world, so pages cannot see or tamper with them.

## Locators

`page.locator(sel)` is lazy and re-resolved on every call (no stale elements). Operations act on the first match; use
`.nth(i)`, `.first`, `.last`, or `.locator(sub)` to be explicit.

| Syntax | Meaning |
|---|---|
| `button.submit` | CSS (default) |
| `//a[@href]` or `xpath=…` | XPath, relative to the previous step when chained |
| `text=Sign in` / `text="Sign in"` | substring, case-insensitive / exact; matches the deepest element |
| `role=button[name="Save"]` | implicit or explicit ARIA role, name = substring of the accessible name (simplified algorithm) |
| `testid=submit` | `data-testid` |

Clicks scroll the element into view and wait until it is the hit target at its centre, so overlays are reported as
`ElementNotVisibleError: … covered by <div#cover>` instead of silently clicking the wrong thing (`force=True` skips this).
Shadow DOM and cross-origin iframes are not pierced.

## Scrolling

```python
page.scroll.down(700); page.scroll.to_bottom(); page.scroll.into_view("#checkout")
page.scroll.element(".results", "down", 600)
page.scroll.containers()                      # scrollable containers, largest first

items = page.scroll.collect(".card", max_iterations=30, stop_when_unchanged=3, from_top=True)
res = page.scroll.collect_result(".card")     # + count, iterations, reason, finished, scroll metrics
page.scroll.until_loaded(".card", min_count=50)
```

The target is auto-selected: the window if it scrolls, otherwise the largest scrollable container; pass `selector=` /
`scroll_selector=` to choose one. `collect` de-duplicates by content (or `key_attr="data-id"`), so virtualised lists that
recycle nodes still yield every item once. It stops after `stop_when_unchanged` consecutive iterations *at the bottom*
that yielded nothing new (it nudges up and down first to retrigger sentinels), or at `max_iterations` / `max_items` /
`timeout`. Reaching the current bottom is never treated as "done": every scroll result reports `newElements` and
`finished`.

## Security model

- The browser's owner decides what is possible, not the SDK caller: site access and `evaluate` live on the extension's
  options page. `page.evaluate()` / `wait_for_function()` are **off by default** (`PermissionDeniedError`).
- Navigation is limited to `http:`, `https:`, `file:` and `about:blank` (no `javascript:` / `data:` / `chrome:`).
- The native host only runs for the pinned extension origin, validates every request against a command allowlist and
  the protocol schema, re-keys request IDs per client, limits message size, and logs sensitive commands to
  `~/.browserly/host.log`. `~/.browserly/config.json` can set `denied_commands` / `allowed_commands`.
- Any process running as your user can connect to the socket. Treat it like your browser profile.
- Not implemented: per-operation authorisation prompts for form submission, purchases or downloads. Do not assume
  automation is undetectable; synthetic events have `isTrusted === false`.
- Input is dispatched as DOM events. Pages that require trusted input (some payment or captcha widgets) won't accept it.

## Errors

`BrowserlyError` → `ConnectionError`, `BrowserUnavailableError`, `TabNotFoundError`, `NavigationError`,
`ElementNotFoundError`, `ElementNotVisibleError`, `TimeoutError`, `PermissionDeniedError`, `ProtocolError`,
`ExecutionError`. Each carries the protocol `.code`. Nothing is retried automatically.

## Tests

```bash
pip install -e '.[dev]'
pytest                      # everything below
pytest tests/test_protocol.py tests/test_browser.py     # no browser needed
```

- `test_protocol.py`, `test_browser.py`: framing, validation, schema sync, and the real host process driven by a fake extension.
- `tests/engine/`: the real page engines in headless Chrome against fixture pages (forms, infinite scroll with an
  IntersectionObserver sentinel, nested containers, a virtualised list). Needs Node 22+ and Chrome (`CHROME_BIN`).
- `test_e2e_chrome.py`: real Chromium + the real extension + native messaging + host + SDK, in a throwaway profile. Needs
  Chrome for Testing or Chromium (`BROWSERLY_TEST_CHROME`; branded Chrome ≥137 ignores `--load-extension`). The test copy of
  the extension gets `host_permissions` up front, because granting optional permissions requires a user click.
