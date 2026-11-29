from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .page import Page


class Keyboard:
    """Keyboard input to the focused element (events are dispatched in the page's DOM)."""

    def __init__(self, page: "Page"):
        self._page = page

    def press(self, key: str) -> None:
        """Press a key or combination: ``"Enter"``, ``"Tab"``, ``"Control+a"``, ``"Shift+Tab"``."""
        self._page._call("keyboard.press", {"key": key}, 10)

    def type(self, text: str, *, delay: float = 0.0) -> None:
        """Type text key by key into the focused element. ``delay`` is seconds between keys."""
        self._page._call("keyboard.type", {"text": text, "delay": int(delay * 1000)}, 10 + len(text) * (delay + 0.05))
