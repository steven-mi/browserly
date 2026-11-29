from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from . import exceptions as exc
from .tabs import Tabs
from .transport import Transport

if TYPE_CHECKING:
    from .page import Page


class Browser:
    """Connection to the user's running Chrome (through the Browserly extension)."""

    def __init__(self, transport: Transport):
        self._transport = transport
        self._pages: dict[int, "Page"] = {}
        self.tabs = Tabs(self)
        transport.add_listener(self._on_event)
        transport.on_reconnect = self._check_extension

    @classmethod
    def connect(
        cls,
        socket_path: str | None = None,
        *,
        timeout: float = 30.0,
        connect_timeout: float = 5.0,
        auto_reconnect: bool = True,
    ) -> "Browser":
        """Connect to the running browser.

        ``timeout`` is the default per-request timeout in seconds.
        Raises BrowserUnavailableError if Chrome, the extension or the native host is not running.
        """
        transport = Transport(socket_path, connect_timeout=connect_timeout, default_timeout=timeout, auto_reconnect=auto_reconnect)
        transport.connect()
        browser = cls(transport)
        try:
            browser._wait_for_extension(connect_timeout)
        except Exception:
            transport.close()
            raise
        return browser

    # -- state --------------------------------------------------------------------------

    @property
    def connected(self) -> bool:
        return self._transport.connected

    def status(self) -> dict[str, Any]:
        return self._transport.request("browser.status")

    def reload_extension(self) -> None:
        """Reload the extension so it picks up new code. The connection drops; reconnect with ``Browser.connect()``."""
        self._transport.request("extension.reload", timeout=10)

    def disconnect(self) -> None:
        self._transport.close()
        for page in list(self._pages.values()):
            page._closed = True
        self._pages.clear()

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *_exc) -> None:
        self.disconnect()

    def __repr__(self) -> str:
        return f"<Browser connected={self.connected}>"

    # -- internals ------------------------------------------------------------------------

    def _wait_for_extension(self, wait: float) -> None:
        deadline = time.monotonic() + wait
        while True:
            st = self.status()
            if st.get("extensionConnected"):
                return
            if time.monotonic() >= deadline:
                raise exc.BrowserUnavailableError("The native host is running but the browser extension has not connected")
            time.sleep(0.1)

    def _check_extension(self) -> None:
        self._wait_for_extension(5.0)
        # Old tab state may be stale after the host restarted.
        for page in list(self._pages.values()):
            page._observers_reset()

    def _page(self, info: dict) -> "Page":
        from .page import Page

        page = self._pages.get(info["id"])
        if page is None or page._closed:
            page = Page(self, info["id"], info)
            self._pages[info["id"]] = page
        else:
            page._info = info
        return page

    def _request(self, command: str, target: dict | None = None, args: dict | None = None, timeout: float | None = None) -> Any:
        return self._transport.request(command, target, args, timeout)

    def _on_event(self, ev: dict) -> None:
        name = ev.get("event")
        tab_id = ev.get("tabId")
        page = self._pages.get(tab_id) if isinstance(tab_id, int) else None
        if name == "tab_closed" and page is not None:
            page._closed = True
            self._pages.pop(tab_id, None)
        if page is not None:
            page._observer.dispatch(name, ev.get("data") or {})
