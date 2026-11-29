"""Wire protocol shared by the native host (see also protocol/schema.json).

Two framings are used:
  * Chrome <-> host: native messaging (4-byte native-endian length prefix + UTF-8 JSON).
  * SDK <-> host:    newline-delimited JSON over a private Unix domain socket.
"""

from __future__ import annotations

import json
import struct
import sys
from typing import Any, BinaryIO

PROTOCOL_VERSION = "1.0"

# Chrome rejects host->Chrome messages larger than 1 MiB. Requests travel in that direction.
MAX_REQUEST_BYTES = 1024 * 1024 - 1024
# Chrome->host messages (responses, screenshots, collected items) may be much larger.
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
MAX_ID_LENGTH = 128

HOST_COMMANDS = {"browser.status"}

EXTENSION_COMMANDS = {
    # extension lifecycle
    "extension.reload",
    # tabs
    "tabs.list", "tabs.get", "tabs.open", "tabs.close", "tabs.activate", "tabs.duplicate",
    # navigation
    "nav.goto", "nav.reload", "nav.back", "nav.forward",
    # dom
    "dom.text", "dom.html", "dom.title", "dom.url", "dom.evaluate", "dom.query",
    # locator
    "locator.click", "locator.dblclick", "locator.hover", "locator.focus", "locator.fill", "locator.clear",
    "locator.type", "locator.press", "locator.select", "locator.check", "locator.uncheck", "locator.text",
    "locator.html", "locator.attribute", "locator.value", "locator.count", "locator.exists",
    "locator.is_visible", "locator.all_texts", "locator.bounding_box", "locator.scroll_into_view", "locator.wait",
    # scroll
    "scroll.by", "scroll.to", "scroll.into_view", "scroll.containers", "scroll.metrics",
    "scroll.collect", "scroll.until_loaded",
    # input
    "keyboard.press", "keyboard.type", "mouse.move", "mouse.click", "mouse.wheel",
    # visual
    "visual.screenshot",
    # observer
    "observer.wait_for_load", "observer.wait_for_selector", "observer.wait_for_text",
    "observer.wait_for_function", "observer.subscribe", "observer.unsubscribe",
}

ALL_COMMANDS = HOST_COMMANDS | EXTENSION_COMMANDS

# Commands recorded in the audit log: they read or act inside the user's authenticated sessions.
AUDITED = {
    "extension.reload", "dom.evaluate", "observer.wait_for_function", "nav.goto", "tabs.open", "tabs.close",
    "visual.screenshot", "dom.html", "dom.text",
}


class ProtocolError(Exception):
    def __init__(self, code: str, message: str, request_id: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.request_id = request_id


def error_response(request_id: str | None, code: str, message: str) -> dict[str, Any]:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "id": request_id,
        "success": False,
        "error": {"code": code, "message": message},
    }


def validate_request(msg: Any) -> dict[str, Any]:
    """Validate an SDK request envelope; returns it or raises ProtocolError."""
    if not isinstance(msg, dict):
        raise ProtocolError("PROTOCOL_ERROR", "Request must be a JSON object")
    rid = msg.get("id")
    if not isinstance(rid, str) or not rid or len(rid) > MAX_ID_LENGTH:
        raise ProtocolError("PROTOCOL_ERROR", f"'id' must be a non-empty string of at most {MAX_ID_LENGTH} characters")
    version = msg.get("protocolVersion")
    if not isinstance(version, str) or version.split(".")[0] != PROTOCOL_VERSION.split(".")[0]:
        raise ProtocolError(
            "PROTOCOL_ERROR",
            f"Unsupported protocolVersion {version!r}; host speaks {PROTOCOL_VERSION}",
            rid,
        )
    command = msg.get("command")
    if not isinstance(command, str) or command not in ALL_COMMANDS:
        raise ProtocolError("UNKNOWN_COMMAND", f"Unknown command: {command!r}", rid)
    target = msg.get("target", {})
    if target is None:
        target = {}
    if not isinstance(target, dict):
        raise ProtocolError("PROTOCOL_ERROR", "'target' must be an object", rid)
    tab_id = target.get("tabId")
    if tab_id is not None and (not isinstance(tab_id, int) or isinstance(tab_id, bool)):
        raise ProtocolError("PROTOCOL_ERROR", "'target.tabId' must be an integer", rid)
    args = msg.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ProtocolError("PROTOCOL_ERROR", "'args' must be an object", rid)
    return {"id": rid, "command": command, "target": target, "args": args}


def encode(msg: dict[str, Any]) -> bytes:
    return json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def read_native_message(stream: BinaryIO) -> dict[str, Any] | None:
    """Read one native-messaging frame. Returns None on clean EOF."""
    header = _read_exact(stream, 4)
    if header is None:
        return None
    (length,) = struct.unpack("=I", header)
    if length > MAX_RESPONSE_BYTES:
        raise ProtocolError("PROTOCOL_ERROR", f"Message from Chrome too large ({length} bytes)")
    body = _read_exact(stream, length)
    if body is None:
        return None
    return json.loads(body.decode("utf-8"))


def write_native_message(stream: BinaryIO, msg: dict[str, Any]) -> None:
    data = encode(msg)
    if len(data) > MAX_REQUEST_BYTES:
        raise ProtocolError("MESSAGE_TOO_LARGE", f"Request is {len(data)} bytes; Chrome allows at most 1 MiB per message")
    stream.write(struct.pack("=I", len(data)) + data)
    stream.flush()


def _read_exact(stream: BinaryIO, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


if __name__ == "__main__":  # pragma: no cover
    sys.exit("protocol.py is a library module")
