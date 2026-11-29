"""HumanBrowser: control your existing Chrome session from Python."""

from .browser import Browser
from .exceptions import (
    BrowserUnavailableError,
    ConnectionError,
    ElementNotFoundError,
    ElementNotVisibleError,
    ExecutionError,
    HumanBrowserError,
    NavigationError,
    PermissionDeniedError,
    ProtocolError,
    TabNotFoundError,
    TimeoutError,
)
from .keyboard import Keyboard
from .locator import Locator
from .mouse import Mouse
from .page import Page
from .scroll import Scroll
from .tabs import Tabs

__version__ = "0.1.0"

__all__ = [
    "Browser", "Page", "Locator", "Scroll", "Tabs", "Mouse", "Keyboard",
    "HumanBrowserError", "ConnectionError", "BrowserUnavailableError", "TabNotFoundError",
    "NavigationError", "ElementNotFoundError", "ElementNotVisibleError", "TimeoutError",
    "PermissionDeniedError", "ProtocolError", "ExecutionError",
]
