"""Page event subscriptions (``page.on``).

Events: ``navigation`` (status/url/title), ``tab_closed``, ``content_changed`` (DOM mutations, debounced),
``scroll`` (window scroll metrics, debounced). Handlers run on a background thread.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from .page import Page

log = logging.getLogger("humanbrowser")

# Events that need an observer installed inside the page; the rest are always emitted.
PAGE_SIDE_EVENTS = {"content_changed", "scroll"}


class Observer:
    def __init__(self, page: "Page"):
        self._page = page
        self._handlers: dict[str, list[Callable[[dict], None]]] = defaultdict(list)

    def on(self, event: str, handler: Callable[[dict], None]) -> None:
        self._handlers[event].append(handler)
        if event in PAGE_SIDE_EVENTS:
            self._sync()

    def off(self, event: str, handler: Callable[[dict], None] | None = None) -> None:
        if handler is None:
            self._handlers.pop(event, None)
        elif handler in self._handlers.get(event, []):
            self._handlers[event].remove(handler)
        if event in PAGE_SIDE_EVENTS:
            self._sync()

    def dispatch(self, event: str, data: dict) -> None:
        for fn in list(self._handlers.get(event, [])):
            try:
                fn(data)
            except Exception:  # noqa: BLE001
                log.exception("handler for %r failed", event)

    def reset(self) -> None:
        if any(self._handlers.get(e) for e in PAGE_SIDE_EVENTS):
            self._sync()

    def _sync(self) -> None:
        wanted = [e for e in PAGE_SIDE_EVENTS if self._handlers.get(e)]
        if wanted:
            self._page._call("observer.subscribe", {"events": sorted(wanted)})
        else:
            self._page._call("observer.unsubscribe", {})
