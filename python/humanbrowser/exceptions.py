"""Exception hierarchy. Every error carries the protocol ``code`` it was created from."""

from __future__ import annotations


class HumanBrowserError(Exception):
    code = "ERROR"

    def __init__(self, message: str = "", code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ConnectionError(HumanBrowserError):  # noqa: A001 - name mandated by the design
    code = "CONNECTION_ERROR"


class BrowserUnavailableError(HumanBrowserError):
    code = "BROWSER_UNAVAILABLE"


class TabNotFoundError(HumanBrowserError):
    code = "TAB_NOT_FOUND"


class NavigationError(HumanBrowserError):
    code = "NAVIGATION_ERROR"


class ElementNotFoundError(HumanBrowserError):
    code = "ELEMENT_NOT_FOUND"


class ElementNotVisibleError(HumanBrowserError):
    code = "ELEMENT_NOT_VISIBLE"


class TimeoutError(HumanBrowserError):  # noqa: A001
    code = "TIMEOUT"


class PermissionDeniedError(HumanBrowserError):
    code = "PERMISSION_DENIED"


class ProtocolError(HumanBrowserError):
    code = "PROTOCOL_ERROR"


class ExecutionError(HumanBrowserError):
    code = "EXECUTION_ERROR"


_BY_CODE: dict[str, type[HumanBrowserError]] = {
    "BROWSER_UNAVAILABLE": BrowserUnavailableError,
    "TAB_NOT_FOUND": TabNotFoundError,
    "NAVIGATION_ERROR": NavigationError,
    "NAVIGATED": NavigationError,
    "ELEMENT_NOT_FOUND": ElementNotFoundError,
    "ELEMENT_NOT_VISIBLE": ElementNotVisibleError,
    "TIMEOUT": TimeoutError,
    "PERMISSION_DENIED": PermissionDeniedError,
    "PROTOCOL_ERROR": ProtocolError,
    "UNKNOWN_COMMAND": ProtocolError,
    "MESSAGE_TOO_LARGE": ProtocolError,
}


def from_response(error: dict) -> HumanBrowserError:
    code = str(error.get("code") or "EXECUTION_ERROR")
    cls = _BY_CODE.get(code, ExecutionError)
    return cls(str(error.get("message") or code), code=code)
