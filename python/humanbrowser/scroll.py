from __future__ import annotations

from typing import TYPE_CHECKING, Any, Sequence, Union

if TYPE_CHECKING:
    from .locator import Locator
    from .page import Page

Selector = Union[str, "Locator"]


class Scroll:
    """Scrolling for one page.

    Unless told otherwise the scroll target is picked automatically: the window if it scrolls,
    otherwise the largest scrollable container. Pass ``container="window"`` to force the window or
    ``selector=...`` to scroll a specific element.
    """

    def __init__(self, page: "Page"):
        self._page = page

    def _args(self, selector: Selector | None, container: str, extra: dict) -> dict:
        args = dict(extra)
        args["container"] = container
        if selector is not None:
            args["chain"] = self._page._chain(selector)
        return args

    # -- simple scrolling -------------------------------------------------------------------

    def down(self, amount: int | None = None, *, selector: Selector | None = None, container: str = "auto") -> dict:
        """Scroll down by ``amount`` px (default: 80% of the viewport). Returns scroll metrics."""
        return self._by("down", amount, selector, container)

    def up(self, amount: int | None = None, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._by("up", amount, selector, container)

    def left(self, amount: int | None = None, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._by("left", amount, selector, container)

    def right(self, amount: int | None = None, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._by("right", amount, selector, container)

    def element(self, selector: Selector, direction: str = "down", amount: int | None = None) -> dict:
        """Scroll inside a specific element, e.g. ``page.scroll.element(".results", "down", 600)``."""
        return self._by(direction, amount, selector, "auto")

    def _by(self, direction: str, amount: int | None, selector: Selector | None, container: str) -> dict:
        extra: dict[str, Any] = {"direction": direction}
        if amount is not None:
            extra["amount"] = amount
        return self._page._op("scroll.by", self._args(selector, container, extra), 15)

    def to_bottom(self, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._page._op("scroll.to", self._args(selector, container, {"position": "bottom"}), 15)

    def to_top(self, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._page._op("scroll.to", self._args(selector, container, {"position": "top"}), 15)

    def to(self, x: int | None = None, y: int | None = None, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._page._op("scroll.to", self._args(selector, container, {"position": {"x": x, "y": y}}), 15)

    def into_view(self, selector: Selector) -> dict:
        return self._page._op("scroll.into_view", {"chain": self._page._chain(selector)}, 10)

    def metrics(self, *, selector: Selector | None = None, container: str = "auto") -> dict:
        return self._page._op("scroll.metrics", self._args(selector, container, {}), 10)

    def containers(self) -> list[dict]:
        """Scrollable containers on the page, largest first."""
        return self._page._op("scroll.containers", {}, 10)

    # -- infinite scrolling / lazy loading -------------------------------------------------------

    def collect(
        self,
        selector: Selector,
        *,
        max_iterations: int = 30,
        stop_when_unchanged: int = 3,
        max_items: int | None = None,
        fields: Sequence[str] = ("text", "href", "attrs"),
        key_attr: str | None = None,
        amount: int | None = None,
        container: str = "auto",
        scroll_selector: Selector | None = None,
        quiet_ms: int = 250,
        wait_ms: int = 2000,
        timeout: float = 120.0,
        activate: bool = True,
        from_top: bool = False,
    ) -> list[dict]:
        """Scroll step by step and collect every element matching ``selector``.

        Items are de-duplicated by content (or by ``key_attr``, e.g. ``"data-id"``), so virtualised lists
        that drop old nodes are handled. Stops after ``stop_when_unchanged`` consecutive iterations at the
        bottom that produced nothing new, or at ``max_iterations`` / ``max_items`` / ``timeout``.
        ``fields`` chooses what is extracted per element: text, href, attrs, html, path.
        Collection starts at the current scroll position; pass ``from_top=True`` to rewind first.
        The tab is activated while collecting (background tabs do not render, so lazy loading stalls).
        Use :meth:`collect_result` to also get the stop reason.
        """
        return self.collect_result(
            selector,
            max_iterations=max_iterations,
            stop_when_unchanged=stop_when_unchanged,
            max_items=max_items,
            fields=fields,
            key_attr=key_attr,
            amount=amount,
            container=container,
            scroll_selector=scroll_selector,
            quiet_ms=quiet_ms,
            wait_ms=wait_ms,
            timeout=timeout,
            activate=activate,
            from_top=from_top,
        )["items"]

    def collect_result(
        self,
        selector: Selector,
        *,
        max_iterations: int = 30,
        stop_when_unchanged: int = 3,
        max_items: int | None = None,
        fields: Sequence[str] = ("text", "href", "attrs"),
        key_attr: str | None = None,
        amount: int | None = None,
        container: str = "auto",
        scroll_selector: Selector | None = None,
        quiet_ms: int = 250,
        wait_ms: int = 2000,
        timeout: float = 120.0,
        activate: bool = True,
        from_top: bool = False,
    ) -> dict:
        """Like :meth:`collect` but returns ``{items, count, iterations, reason, finished, scroll}``."""
        args = self._loop_args(selector, scroll_selector, container, max_iterations, stop_when_unchanged, quiet_ms, wait_ms, timeout, activate)
        args.update(fields=list(fields), key_attr=key_attr, max_items=max_items, amount=amount, from_top=from_top)
        return self._page._op("scroll.collect", args, timeout)

    def until_loaded(
        self,
        selector: Selector,
        min_count: int,
        *,
        max_iterations: int = 50,
        stop_when_unchanged: int = 3,
        key_attr: str | None = None,
        amount: int | None = None,
        container: str = "auto",
        scroll_selector: Selector | None = None,
        quiet_ms: int = 250,
        wait_ms: int = 2000,
        timeout: float = 120.0,
        activate: bool = True,
    ) -> dict:
        """Scroll until at least ``min_count`` distinct matches have been seen. Returns a result dict
        with ``success`` (target reached), ``count``, ``reason`` and ``iterations``."""
        args = self._loop_args(selector, scroll_selector, container, max_iterations, stop_when_unchanged, quiet_ms, wait_ms, timeout, activate)
        args.update(min_count=min_count, key_attr=key_attr, amount=amount)
        return self._page._op("scroll.until_loaded", args, timeout)

    def _loop_args(self, selector, scroll_selector, container, max_iterations, stop_when_unchanged, quiet_ms, wait_ms, timeout, activate) -> dict:
        args: dict[str, Any] = {
            "chain": self._page._chain(selector),
            "container": container,
            "max_iterations": max_iterations,
            "stop_when_unchanged": stop_when_unchanged,
            "quiet_ms": quiet_ms,
            "wait_ms": wait_ms,
            "activate": activate,
        }
        if scroll_selector is not None:
            # `chain` selects the items; the scroller is addressed separately.
            args["scroller_chain"] = self._page._chain(scroll_selector)
        return args
