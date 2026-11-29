"""Exception hierarchy. Every error carries the protocol ``code`` it was created from."""

from __future__ import annotations


class BrowserlyError(Exception):
    code = "ERROR"

    def __init__(self, message: str = "", code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ConnectionError(BrowserlyError):  # noqa: A001 - name mandated by the design
    code = "CONNECTION_ERROR"


class BrowserUnavailableError(BrowserlyError):
    code = "BROWSER_UNAVAILABLE"


class TabNotFoundError(BrowserlyError):
    code = "TAB_NOT_FOUND"


class NavigationError(BrowserlyError):
    code = "NAVIGATION_ERROR"


class ElementNotFoundError(BrowserlyError):
    code = "ELEMENT_NOT_FOUND"


class ElementNotVisibleError(BrowserlyError):
    code = "ELEMENT_NOT_VISIBLE"


class TimeoutError(BrowserlyError):  # noqa: A001
    code = "TIMEOUT"


class PermissionDeniedError(BrowserlyError):
    code = "PERMISSION_DENIED"


class ProtocolError(BrowserlyError):
    code = "PROTOCOL_ERROR"


class ExecutionError(BrowserlyError):
    code = "EXECUTION_ERROR"


_BY_CODE: dict[str, type[BrowserlyError]] = {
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


def from_response(error: dict) -> BrowserlyError:
    code = str(error.get("code") or "EXECUTION_ERROR")
    cls = _BY_CODE.get(code, ExecutionError)
    return cls(str(error.get("message") or code), code=code)
