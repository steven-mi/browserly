"""Routes messages between SDK clients (Unix socket) and the Chrome extension (native messaging)."""

from __future__ import annotations

import itertools
import logging
import os
import threading
from typing import Any, Callable, Protocol

from . import protocol

log = logging.getLogger("browserly.host")

MAX_PENDING_PER_CLIENT = 256


class Client(Protocol):
    cid: int

    def send(self, msg: dict[str, Any]) -> bool: ...


class Router:
    def __init__(
        self,
        send_to_extension: Callable[[dict[str, Any]], None],
        denied_commands: set[str] | None = None,
        allowed_commands: set[str] | None = None,
    ):
        self._send_ext = send_to_extension
        self._lock = threading.Lock()
        self._clients: dict[int, Client] = {}
        self._pending: dict[str, tuple[Client, str, str]] = {}  # host id -> (client, original id, command)
        self._seq = itertools.count(1)
        self.denied = denied_commands or set()
        self.allowed = allowed_commands  # None = everything not denied
        self.extension_ready = False
        self.extension_info: dict[str, Any] = {}

    # -- client lifecycle --------------------------------------------------------

    def add_client(self, client: Client) -> None:
        with self._lock:
            self._clients[client.cid] = client
        log.info("client %s connected", client.cid)

    def remove_client(self, client: Client) -> None:
        with self._lock:
            self._clients.pop(client.cid, None)
            for hid in [h for h, (c, _, _) in self._pending.items() if c.cid == client.cid]:
                del self._pending[hid]
        log.info("client %s disconnected", client.cid)

    # -- SDK -> extension ------------------------------------------------------

    def on_client_request(self, client: Client, raw: Any) -> None:
        try:
            req = protocol.validate_request(raw)
        except protocol.ProtocolError as e:
            rid = e.request_id or (raw.get("id") if isinstance(raw, dict) and isinstance(raw.get("id"), str) else None)
            client.send(protocol.error_response(rid, e.code, e.message))
            return

        rid, command = req["id"], req["command"]

        if command in self.denied or (self.allowed is not None and command not in self.allowed and command not in protocol.HOST_COMMANDS):
            log.warning("client %s denied command %s", client.cid, command)
            client.send(protocol.error_response(rid, "PERMISSION_DENIED", f"Command {command} is disabled by host configuration"))
            return

        if command == "browser.status":
            client.send(self._status_response(rid))
            return

        if not self.extension_ready:
            client.send(protocol.error_response(rid, "BROWSER_UNAVAILABLE", "The browser extension is not connected"))
            return

        if command in protocol.AUDITED:
            log.info("audit client=%s command=%s tab=%s", client.cid, command, req["target"].get("tabId"))

        with self._lock:
            if sum(1 for c, _, _ in self._pending.values() if c.cid == client.cid) >= MAX_PENDING_PER_CLIENT:
                client.send(protocol.error_response(rid, "TOO_MANY_REQUESTS", "Too many requests in flight"))
                return
            # Re-key so ids from different clients can never collide.
            host_id = f"{client.cid}-{next(self._seq)}"
            self._pending[host_id] = (client, rid, command)

        forwarded = {
            "protocolVersion": protocol.PROTOCOL_VERSION,
            "id": host_id,
            "command": command,
            "target": req["target"],
            "args": req["args"],
        }
        try:
            self._send_ext(forwarded)
        except protocol.ProtocolError as e:
            self._pop(host_id)
            client.send(protocol.error_response(rid, e.code, e.message))
        except Exception as e:  # broken pipe etc.
            self._pop(host_id)
            client.send(protocol.error_response(rid, "BROWSER_UNAVAILABLE", f"Could not reach the extension: {e}"))

    # -- extension -> SDK ------------------------------------------------------

    def on_extension_message(self, msg: dict[str, Any]) -> None:
        if not isinstance(msg, dict):
            return
        if "event" in msg:
            if msg["event"] == "extension.ready":
                self.extension_ready = True
                self.extension_info = msg.get("data", {}) or {}
                log.info("extension ready: %s", self.extension_info.get("extensionVersion"))
                return
            self._broadcast(msg)
            return
        host_id = msg.get("id")
        entry = self._pop(host_id) if isinstance(host_id, str) else None
        if entry is None:
            log.debug("response for unknown id %r dropped", host_id)
            return
        client, original_id, _command = entry
        out = dict(msg)
        out["id"] = original_id
        out["protocolVersion"] = protocol.PROTOCOL_VERSION
        client.send(out)

    def fail_all_pending(self, code: str, message: str) -> None:
        with self._lock:
            items = list(self._pending.values())
            self._pending.clear()
        for client, rid, _ in items:
            client.send(protocol.error_response(rid, code, message))

    # -- helpers -------------------------------------------------------------------

    def _pop(self, host_id: str):
        with self._lock:
            return self._pending.pop(host_id, None)

    def _broadcast(self, msg: dict[str, Any]) -> None:
        with self._lock:
            clients = list(self._clients.values())
        for c in clients:
            c.send(msg)

    def _status_response(self, rid: str) -> dict[str, Any]:
        with self._lock:
            n_clients = len(self._clients)
            n_pending = len(self._pending)
        return {
            "protocolVersion": protocol.PROTOCOL_VERSION,
            "id": rid,
            "success": True,
            "result": {
                "protocolVersion": protocol.PROTOCOL_VERSION,
                "hostPid": os.getpid(),
                "extensionConnected": self.extension_ready,
                "extensionVersion": self.extension_info.get("extensionVersion"),
                "userAgent": self.extension_info.get("userAgent"),
                "clients": n_clients,
                "pending": n_pending,
            },
        }
