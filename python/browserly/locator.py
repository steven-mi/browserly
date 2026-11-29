from __future__ import annotations

from typing import TYPE_CHECKING, Any, Sequence, Union

if TYPE_CHECKING:
    from .page import Page

SelectValue = Union[str, int, dict]


class Locator:
    """A lazily-resolved reference to element(s) on a page.

    The selector is re-evaluated on every operation, so a Locator never holds a stale DOM node.
    Selector syntax: CSS (default), ``xpath=//a`` or a bare ``//a``, ``text=Sign in`` (substring,
    case-insensitive; ``text="Sign in"`` for exact), ``role=button[name="Save"]``, ``testid=submit``.
    An operation acts on the first match; use ``nth()``/``first``/``last`` to be explicit.
    """

    def __init__(self, page: "Page", chain: list[dict]):
        self._page = page
        self._chain = chain

    def __repr__(self) -> str:
        return "<Locator " + " >> ".join(s["sel"] + (f"[{s['nth']}]" if s["nth"] is not None else "") for s in self._chain) + ">"

    # -- composition ---------------------------------------------------------------------

    def locator(self, selector: str) -> "Locator":
        return Locator(self._page, self._chain + [{"sel": selector, "nth": None}])

    def nth(self, index: int) -> "Locator":
        chain = [dict(s) for s in self._chain]
        chain[-1]["nth"] = index
        return Locator(self._page, chain)

    @property
    def first(self) -> "Locator":
        return self.nth(0)

    @property
    def last(self) -> "Locator":
        return self.nth(-1)

    def _op(self, command: str, timeout: float | None = None, **args: Any) -> Any:
        return self._page._op(command, {"chain": self._chain, **args}, timeout)

    # -- actions ---------------------------------------------------------------------------

    def click(self, *, button: str = "left", click_count: int = 1, force: bool = False, timeout: float | None = None) -> None:
        self._op("locator.click", timeout, button=button, clicks=click_count, force=force)

    def dblclick(self, *, force: bool = False, timeout: float | None = None) -> None:
        self._op("locator.dblclick", timeout, force=force)

    def hover(self, *, timeout: float | None = None) -> None:
        self._op("locator.hover", timeout)

    def focus(self, *, timeout: float | None = None) -> None:
        self._op("locator.focus", timeout)

    def fill(self, text: str, *, timeout: float | None = None) -> None:
        """Replace the value of an input, textarea or contenteditable element."""
        self._op("locator.fill", timeout, text=text)

    def clear(self, *, timeout: float | None = None) -> None:
        self._op("locator.clear", timeout)

    def type(self, text: str, *, delay: float = 0.0, timeout: float | None = None) -> None:
        """Type key by key (appends at the caret). ``delay`` is seconds between keys."""
        self._op("locator.type", timeout, text=text, delay=int(delay * 1000))

    def press(self, key: str, *, timeout: float | None = None) -> None:
        """Press a key or combination such as ``Enter`` or ``Control+a`` on this element."""
        self._op("locator.press", timeout, key=key)

    def select(self, values: Union[SelectValue, Sequence[SelectValue]], *, timeout: float | None = None) -> list[str]:
        """Select <option>s by value or label; use ``{"index": 2}`` / ``{"label": "..."}`` to be explicit."""
        if isinstance(values, (str, int, dict)):
            values = [values]
        return self._op("locator.select", timeout, values=list(values))["selected"]

    def check(self, *, timeout: float | None = None) -> None:
        self._op("locator.check", timeout)

    def uncheck(self, *, timeout: float | None = None) -> None:
        self._op("locator.uncheck", timeout)

    def scroll_into_view(self, *, timeout: float | None = None) -> None:
        self._op("locator.scroll_into_view", timeout)

    # -- queries ---------------------------------------------------------------------------

    def text(self, *, timeout: float | None = None) -> str:
        return self._op("locator.text", timeout)

    def all_texts(self) -> list[str]:
        return self._op("locator.all_texts", 5)

    def html(self, *, outer: bool = False, timeout: float | None = None) -> str:
        return self._op("locator.html", timeout, outer=outer)

    def attribute(self, name: str, *, timeout: float | None = None) -> str | None:
        return self._op("locator.attribute", timeout, name=name)

    def value(self, *, timeout: float | None = None) -> str | None:
        return self._op("locator.value", timeout)

    def count(self) -> int:
        return self._op("locator.count", 5)

    def exists(self) -> bool:
        return self._op("locator.exists", 5)

    def is_visible(self) -> bool:
        return self._op("locator.is_visible", 5)

    def bounding_box(self, *, timeout: float | None = None) -> dict:
        return self._op("locator.bounding_box", timeout)

    def wait_for(self, state: str = "visible", *, timeout: float | None = None) -> None:
        """Wait until the element is ``attached``, ``detached``, ``visible`` or ``hidden``."""
        self._op("locator.wait", timeout, state=state)
