from __future__ import annotations

import base64
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Union

from . import exceptions as exc
from .keyboard import Keyboard
from .locator import Locator
from .mouse import Mouse
from .observer import Observer
from .scroll import Scroll

if TYPE_CHECKING:
    from .browser import Browser

Selector = Union[str, Locator]


class Page:
    """One browser tab."""

    default_timeout: float = 10.0  # seconds, for element actions and waits
    navigation_timeout: float = 30.0

    def __init__(self, browser: "Browser", tab_id: int, info: dict | None = None):
        self._browser = browser
        self.tab_id = tab_id
        self._info = info or {}
        self._closed = False
        self._observer = Observer(self)
        self.scroll = Scroll(self)
        self.mouse = Mouse(self)
        self.keyboard = Keyboard(self)

    def __repr__(self) -> str:
        state = "closed" if self._closed else self._info.get("url", "")
        return f"<Page tab_id={self.tab_id} {state}>"

    # -- plumbing ----------------------------------------------------------------------------

    def _call(self, command: str, args: dict | None = None, timeout: float | None = None) -> Any:
        if self._closed:
            raise exc.TabNotFoundError(f"Tab {self.tab_id} is closed")
        try:
            return self._browser._request(command, {"tabId": self.tab_id}, args, timeout)
        except exc.TabNotFoundError:
            self._closed = True
            self._browser._pages.pop(self.tab_id, None)
            raise

    def _op(self, command: str, args: dict, timeout: float | None = None) -> Any:
        """Call a command that takes an operation ``timeout`` (ms) inside the browser."""
        t = self.default_timeout if timeout is None else timeout
        args = {**args, "timeout": int(t * 1000)}
        return self._call(command, args, t + 5)

    def _chain(self, selector: Selector) -> list[dict]:
        if isinstance(selector, Locator):
            return selector._chain
        if not isinstance(selector, str) or not selector.strip():
            raise exc.HumanBrowserError(f"Invalid selector: {selector!r}", code="INVALID_SELECTOR")
        return [{"sel": selector, "nth": None}]

    def _observers_reset(self) -> None:
        self._observer.reset()

    # -- identity -------------------------------------------------------------------------------

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def url(self) -> str:
        return self._call("dom.url")

    def title(self) -> str:
        return self._call("dom.title")

    def info(self) -> dict:
        info = self._call("tabs.get")
        self._info = info
        return info

    # -- tab operations -------------------------------------------------------------------------

    def activate(self, *, focus_window: bool = False) -> "Page":
        self._call("tabs.activate", {"focusWindow": focus_window})
        return self

    def close(self) -> None:
        self._browser.tabs.close(self)

    # -- navigation -------------------------------------------------------------------------------

    def goto(self, url: str, *, wait_until: str = "load", timeout: float | None = None) -> "Page":
        """Navigate. ``wait_until`` is ``"load"`` (default) or ``"none"``."""
        t = self.navigation_timeout if timeout is None else timeout
        self._call("nav.goto", {"url": url, "wait_until": wait_until, "timeout": int(t * 1000)}, t + 5)
        return self

    def reload(self, *, bypass_cache: bool = False, timeout: float | None = None) -> "Page":
        t = self.navigation_timeout if timeout is None else timeout
        self._call("nav.reload", {"bypassCache": bypass_cache, "timeout": int(t * 1000)}, t + 5)
        return self

    def back(self, *, timeout: float | None = None) -> "Page":
        t = self.navigation_timeout if timeout is None else timeout
        self._call("nav.back", {"timeout": int(t * 1000)}, t + 5)
        return self

    def forward(self, *, timeout: float | None = None) -> "Page":
        t = self.navigation_timeout if timeout is None else timeout
        self._call("nav.forward", {"timeout": int(t * 1000)}, t + 5)
        return self

    # -- content ------------------------------------------------------------------------------------

    def text(self) -> str:
        """Visible text of the page (``document.body.innerText``)."""
        return self._call("dom.text")

    def html(self) -> str:
        return self._call("dom.html")

    def query(self, selector: Selector, *, limit: int = 100) -> dict:
        """Describe matching elements: ``{"count": n, "elements": [{tag, id, text, attributes, rect, visible, path}]}``."""
        return self._call("dom.query", {"chain": self._chain(selector), "limit": limit})

    def evaluate(self, expression: str) -> Any:
        """Evaluate a JavaScript expression in the page and return its JSON-serialisable result.

        Disabled by default; the browser's owner must enable it on the extension options page.
        Pages with a strict Content-Security-Policy may refuse evaluation.
        """
        return self._call("dom.evaluate", {"expression": expression})

    def locator(self, selector: str) -> Locator:
        return Locator(self, [{"sel": selector, "nth": None}])

    # -- waiting --------------------------------------------------------------------------------------

    def wait_for_load(self, *, timeout: float | None = None) -> "Page":
        t = self.navigation_timeout if timeout is None else timeout
        self._call("observer.wait_for_load", {"timeout": int(t * 1000)}, t + 5)
        return self

    def wait_for_selector(self, selector: Selector, *, state: str = "visible", timeout: float | None = None) -> None:
        """Wait for an element to become ``attached``, ``detached``, ``visible`` or ``hidden``."""
        self._op("observer.wait_for_selector", {"chain": self._chain(selector), "state": state}, timeout)

    def wait_for_text(self, text: str, *, selector: Selector | None = None, regex: bool = False, timeout: float | None = None) -> None:
        args: dict[str, Any] = {"text": text, "regex": regex}
        if selector is not None:
            args["chain"] = self._chain(selector)
        self._op("observer.wait_for_text", args, timeout)

    def wait_for_function(self, expression: str, *, timeout: float | None = None, interval: float = 0.1) -> Any:
        """Poll a JavaScript expression until it is truthy. Requires the ``evaluate`` permission."""
        t = self.default_timeout if timeout is None else timeout
        return self._call(
            "observer.wait_for_function",
            {"expression": expression, "timeout": int(t * 1000), "interval": int(interval * 1000)},
            t + 5,
        )["value"]

    # -- events ---------------------------------------------------------------------------------------

    def on(self, event: str, handler: Callable[[dict], None]) -> None:
        """Subscribe to ``navigation``, ``content_changed``, ``scroll`` or ``tab_closed``."""
        self._observer.on(event, handler)

    def off(self, event: str, handler: Callable[[dict], None] | None = None) -> None:
        self._observer.off(event, handler)

    # -- visual -----------------------------------------------------------------------------------------

    def screenshot(self, path: str | Path | None = None, *, format: str | None = None, quality: int = 90) -> bytes:
        """Capture the visible viewport. Returns the image bytes and writes them to ``path`` if given.

        Chrome can only capture the active tab, so the tab is briefly activated and the previous tab restored.
        """
        if format is None:
            format = "jpeg" if path and str(path).lower().endswith((".jpg", ".jpeg")) else "png"
        res = self._call("visual.screenshot", {"format": format, "quality": quality}, 30)
        data = base64.b64decode(res["dataUrl"].split(",", 1)[1])
        if path is not None:
            Path(path).write_bytes(data)
        return data
