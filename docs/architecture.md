# Architecture

Browserly lets a local program drive your **existing** browser session. Four layers, each replaceable:

```
 Your script / agent
        │  Python API: Browser, Tabs, Page, Locator, Scroll, Mouse, Keyboard
        ▼
 ┌─────────────┐   newline-delimited JSON, Unix socket (0600)
 │  Python SDK │───────────────────────────────┐
 └─────────────┘                               ▼
                                     ┌──────────────────┐
                                     │   Native host    │  validates, routes, audits
                                     └──────────────────┘
                                               │  Chrome native messaging (stdio, length-prefixed JSON)
                                               ▼
                                     ┌──────────────────┐
                                     │ Extension (MV3)  │  service worker: router, tab manager, permissions
                                     └──────────────────┘
                                               │  chrome.tabs / chrome.scripting
                                               ▼
                                     ┌──────────────────┐
                                     │   Page engines   │  injected scripts: locator, scroll, input, observers
                                     └──────────────────┘
```

The extension and the SDK only share a versioned JSON protocol (`protocol/schema.json`). Another SDK (Node, an MCP
server) can be written without touching the extension.

## Why a socket between the SDK and the host

Chrome *starts* the native host and owns its stdin/stdout, so a separate program cannot attach to it. The host therefore
also listens on a Unix socket, `~/.browserly/host.sock` (directory `0700`, socket `0600`). No TCP port is opened, so
nothing on the network can reach it. Any process running as your user can, so treat the socket like your browser profile.

## Components

### SDK (`python/browserly/`)

| File | Role |
|---|---|
| `transport.py` | Socket connection, a reader thread, request/response correlation by id (futures), per-request timeouts, one reconnect attempt, an event-dispatch thread so slow handlers never block responses. |
| `browser.py` | `Browser.connect()`, `status()`, page registry (one `Page` per tab id), event routing, `reload_extension()`. |
| `tabs.py`, `page.py`, `locator.py`, `scroll.py`, `mouse.py`, `keyboard.py`, `observer.py` | The public API. Each call becomes one protocol request. |
| `exceptions.py` | Error hierarchy; protocol error `code`s map to exception classes. |

### Native host (`python/browserly/host/`, run with `python -m browserly.host`)

| File | Role |
|---|---|
| `server.py` | Chrome stdio loop, socket server, one thread per client. Checks the caller's origin (the pinned extension ID), keeps fd 1 private to the protocol, removes only *its own* socket on exit. |
| `protocol.py` | Framing, envelope validation, the command allowlist, size limits. |
| `router.py` | Re-keys request ids per client (no collisions between SDK processes), forwards, correlates responses, broadcasts events, applies `denied_commands` / `allowed_commands`, audit logging. |

### Extension (`extension/`)

| File | Role |
|---|---|
| `background.js` | Service worker. Holds the native port, reconnects with backoff, and an alarm revives a sleeping worker. |
| `router.js` | Command table. Chrome-API commands (tabs, navigation, screenshots, evaluate) run here; DOM commands are forwarded to the page. Per-tab queues. Error mapping. Browser events → SDK. |
| `engines/*.js` | Injected into the page's *isolated world* (pages cannot see or alter them). `dom.js` helpers, `locator.js` selectors and actions, `scroll.js`, `mouse.js` / `keyboard.js` (synthetic DOM events), `observer.js` (waits, subscriptions), `content.js` (dispatcher). |
| `options.html/js` | Where the browser's owner grants site access and the `evaluate` permission. |

## A request, end to end

`page.locator("#go").click()`:

1. SDK builds `{protocolVersion, id, command: "locator.click", target: {tabId}, args: {chain, timeout, …}}` and sends one line.
2. The host validates it (shape, version, command in allowlist, size), swaps the id for a host-unique one, and writes a
   native-messaging frame to Chrome.
3. The service worker looks up the handler, queues it behind any running command **for that tab**, injects the engines if
   the page doesn't have them yet, and runs `window.__browserly.run("locator.click", args)` via `chrome.scripting.executeScript`.
4. The page engine re-resolves the selector, scrolls the element into view, checks it is actually the hit target at its
   centre, dispatches the pointer/mouse/click event sequence, and returns `{ok, result}`.
5. The response travels back; the host restores the original id and writes it to the right client; the SDK completes the
   future or raises the mapped exception.

## Design decisions worth knowing

- **Locators are lazy.** Elements are resolved at execution time from a selector chain, so there are no stale references.
- **Same-tab ordering, cross-tab concurrency.** Commands for one tab run in order; tabs run in parallel. Tab-management
  commands (`tabs.*`, `extension.*`) bypass the queue, so a stuck wait can always be inspected or closed.
- **Message sizes.** Chrome rejects host→browser messages over 1 MiB, which is the request direction; the SDK and host
  enforce it. Responses (screenshots, collected items) may be up to 64 MiB.
- **Events.** `navigation`, `tab_created`, `tab_closed` are always emitted. `content_changed` and `scroll` need an observer
  inside the page, installed on subscription and re-installed after navigation.
- **Background tabs don't render**, so IntersectionObserver, rAF and timers stall. Commands that depend on rendering
  (`scroll.collect`, `until_loaded`, screenshots) bring the tab to the front.
- **Back/forward** go through the page's Navigation API, because `chrome.tabs.goBack` skips history entries created
  without user interaction.
- **Scrolling** (`scroll.js`): window if it scrolls, otherwise the largest scrollable container. `collect` de-duplicates
  items by content so virtualised lists work, treats "at the bottom" as unfinished until nothing new appears for N
  iterations (nudging to retrigger sentinels), and always reports `newElements` / `finished`.
- **Reload.** `extension.reload` lets the extension reload itself; the old host exits with the old worker and Chrome starts a
  new one. `browserly update` is built on it.

## Security model

- The browser's **owner** decides, via the options page: which sites the extension may touch, and whether JavaScript
  evaluation is allowed (off by default). The SDK caller cannot change either.
- Navigation is limited to `http:`, `https:`, `file:`, `about:blank`.
- The host runs only for the pinned extension origin, validates every request, caps size, and logs sensitive commands
  (`dom.evaluate`, `nav.goto`, `visual.screenshot`, `extension.reload`, …) to `~/.browserly/host.log`.
  `~/.browserly/config.json` can set `denied_commands` / `allowed_commands`.
- Input is synthetic (`isTrusted === false`), and automation is not undetectable.
- Not implemented: per-operation authorisation for form submission, purchases or downloads.

## The protocol

Request: `{protocolVersion, id, command, target?: {tabId}, args?}`. Response: `{protocolVersion, id, success, result | error: {code, message}}`.
Event: `{protocolVersion, event, tabId, data}`. Commands are `category.action` (`tabs.open`, `locator.click`,
`scroll.collect`, …); the full list and error codes are in `protocol/schema.json`, generated from `python/browserly/host/protocol.py`
by `scripts/gen_schema.py` (a test fails if they drift).

## Adding a command

1. Page-side logic: add a `C["category.name"]` handler in the right `extension/engines/*.js` (or an `H[...]` handler in
   `router.js` if it needs Chrome APIs). For page-engine commands, also list it in `PAGE_COMMANDS`.
2. Add the name to `EXTENSION_COMMANDS` in `python/browserly/host/protocol.py`, then run `python3 scripts/gen_schema.py`.
3. Add the SDK method.
4. Test it (see [testing.md](testing.md)). `test_protocol.py` fails if steps 1 and 2 disagree.
