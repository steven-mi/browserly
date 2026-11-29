from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .page import Page


class Mouse:
    """Coordinate-based mouse input (viewport pixels). Events are dispatched in the page's DOM, not by the OS."""

    def __init__(self, page: "Page"):
        self._page = page

    def move(self, x: float, y: float) -> None:
        self._page._call("mouse.move", {"x": x, "y": y}, 10)

    def click(self, x: float | None = None, y: float | None = None, *, button: str = "left", click_count: int = 1) -> dict:
        """Click at (x, y), or at the last mouse position. Returns the CSS path of the element hit."""
        args: dict = {"button": button, "clicks": click_count}
        if x is not None:
            args["x"] = x
        if y is not None:
            args["y"] = y
        return self._page._call("mouse.click", args, 10)

    def wheel(self, dx: float = 0, dy: float = 0, *, x: float | None = None, y: float | None = None) -> dict:
        """Wheel event at (x, y); if the page does not cancel it, the nearest scrollable ancestor scrolls."""
        args: dict = {"dx": dx, "dy": dy}
        if x is not None:
            args["x"] = x
        if y is not None:
            args["y"] = y
        return self._page._call("mouse.wheel", args, 10)
