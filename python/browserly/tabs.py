from __future__ import annotations

from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from .browser import Browser
    from .page import Page

PageOrId = Union["Page", int]


def _id(p: PageOrId) -> int:
    return p if isinstance(p, int) else p.tab_id


class Tabs:
    """Tab management for one Browser."""

    def __init__(self, browser: "Browser"):
        self._b = browser

    def list(self, *, active: bool | None = None, current_window: bool | None = None, url: str | None = None) -> list["Page"]:
        """All open tabs. ``url`` is a Chrome match pattern such as ``https://*.example.com/*``."""
        args: dict = {}
        if active is not None:
            args["active"] = active
        if current_window is not None:
            args["currentWindow"] = current_window
        if url:
            args["url"] = url
        return [self._b._page(info) for info in self._b._request("tabs.list", args=args)]

    def get(self, tab_id: int) -> "Page":
        return self._b._page(self._b._request("tabs.get", {"tabId": tab_id}))

    def active(self) -> "Page | None":
        tabs = self.list(active=True, current_window=True)
        return tabs[0] if tabs else None

    def open(self, url: str = "about:blank", *, active: bool = False, wait: bool = True, timeout: float = 30.0) -> "Page":
        """Open a new tab. By default it opens in the background and waits for the page to load."""
        info = self._b._request(
            "tabs.open",
            args={"url": url, "active": active, "wait": wait, "timeout": int(timeout * 1000)},
            timeout=timeout + 5,
        )
        return self._b._page(info)

    def close(self, page: PageOrId) -> None:
        tab_id = _id(page)
        self._b._request("tabs.close", {"tabId": tab_id})
        existing = self._b._pages.pop(tab_id, None)
        if existing is not None:
            existing._closed = True

    def activate(self, page: PageOrId, *, focus_window: bool = False) -> "Page":
        info = self._b._request("tabs.activate", {"tabId": _id(page)}, {"focusWindow": focus_window})
        return self._b._page(info)

    def duplicate(self, page: PageOrId) -> "Page":
        return self._b._page(self._b._request("tabs.duplicate", {"tabId": _id(page)}))
