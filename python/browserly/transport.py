"""Connection to the native host over its private Unix socket (newline-delimited JSON)."""

from __future__ import annotations

import json
import logging
import os
import queue
import socket
import threading
import uuid
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, Callable

from . import exceptions as exc

PROTOCOL_VERSION = "1.0"
MAX_REQUEST_BYTES = 1024 * 1024 - 1024  # Chrome's 1 MiB host->browser limit, minus headroom
log =logging.getLogger("browserly")


def default_socket_path() -> str:
    explicit = os.environ.get("BROWSERLY_SOCKET")
    if explicit:
        return explicit
    home = os.environ.get("BROWSERLY_HOME") or str(Path.home() / ".browserly")
    return str(Path(home) / "host.sock")


class Transport:
    def __init__(
        self,
        socket_path: str | None = None,
        connect_timeout: float = 5.0,
        default_timeout: float = 30.0,
        auto_reconnect: bool = True,
    ):
        self.socket_path = socket_path or default_socket_path()
        self.connect_timeout = connect_timeout
        self.default_timeout = default_timeout
        self.auto_reconnect = auto_reconnect
        self._sock: socket.socket | None = None
        self._send_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._pending: dict[str, Future] = {}
        self._listeners: list[Callable[[dict], None]] = []
        self._events: "queue.Queue[dict | None]" = queue.Queue()
        self._reader: threading.Thread | None = None
        self._dispatcher: threading.Thread | None = None
        self._closed = False
        self.on_reconnect: Callable[[], None] | None = None

    # -- lifecycle ----------------------------------------------------------------

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def connect(self) -> None:
        with self._state_lock:
            if self._sock is not None:
                return
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(self.connect_timeout)
            try:
                s.connect(self.socket_path)
            except (FileNotFoundError, ConnectionRefusedError) as e:
                s.close()
                raise exc.BrowserUnavailableError(
                    f"Cannot reach the Browserly host at {self.socket_path}. Is Chrome running with the "
                    "Browserly extension enabled and the native host installed (run `browserly doctor`)?"
                ) from e
            except OSError as e:
                s.close()
                raise exc.ConnectionError(f"Cannot connect to {self.socket_path}: {e}") from e
            s.settimeout(None)
            self._sock = s
            self._closed = False
            self._reader = threading.Thread(target=self._read_loop, args=(s,), name="browserly-reader", daemon=True)
            self._reader.start()
            if self._dispatcher is None or not self._dispatcher.is_alive():
                self._dispatcher = threading.Thread(target=self._dispatch_loop, name="browserly-events", daemon=True)
                self._dispatcher.start()

    def close(self) -> None:
        self._closed = True
        with self._state_lock:
            s, self._sock = self._sock, None
        if s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()
        self._fail_pending(exc.ConnectionError("Connection closed"))
        self._events.put(None)

    # -- requests -----------------------------------------------------------------------

    def request(
        self,
        command: str,
        target: dict | None = None,
        args: dict | None = None,
        timeout: float | None = None,
    ) -> Any:
        if self._sock is None:
            if self._closed or not self.auto_reconnect:
                raise exc.ConnectionError("Not connected")
            self.connect()  # one reconnect attempt
            if self.on_reconnect:
                self.on_reconnect()
        timeout = self.default_timeout if timeout is None else timeout
        rid = uuid.uuid4().hex[:16]
        msg = {
            "protocolVersion": PROTOCOL_VERSION,
            "id": rid,
            "command": command,
            "target": target or {},
            "args": args or {},
        }
        data = json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"
        if len(data) > MAX_REQUEST_BYTES:
            raise exc.ProtocolError(
                f"Request is {len(data)} bytes; Chrome limits native messages to 1 MiB. Send less data.",
                code="MESSAGE_TOO_LARGE",
            )
        fut: Future = Future()
        self._pending[rid] = fut
        try:
            with self._send_lock:
                sock = self._sock
                if sock is None:
                    raise exc.ConnectionError("Connection to the host was lost")
                try:
                    sock.sendall(data)
                except OSError as e:
                    raise exc.ConnectionError(f"Connection to the host was lost: {e}") from e
            try:
                response = fut.result(timeout=timeout)
            except FutureTimeout:
                raise exc.TimeoutError(f"No response to {command} within {timeout:g}s") from None
        finally:
            self._pending.pop(rid, None)
        if response.get("success"):
            return response.get("result")
        raise exc.from_response(response.get("error") or {})

    # -- events -------------------------------------------------------------------------

    def add_listener(self, fn: Callable[[dict], None]) -> None:
        self._listeners.append(fn)

    # -- internals ----------------------------------------------------------------------

    def _read_loop(self, sock: socket.socket) -> None:
        try:
            with sock.makefile("rb") as f:
                for line in f:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        log.warning("dropping malformed line from host")
                        continue
                    if "event" in msg:
                        self._events.put(msg)
                        continue
                    fut = self._pending.get(msg.get("id"))
                    if fut is not None and not fut.done():
                        fut.set_result(msg)
        except OSError:
            pass
        finally:
            with self._state_lock:
                if self._sock is sock:
                    self._sock = None
            self._fail_pending(exc.ConnectionError("Connection to the host was lost"))

    def _dispatch_loop(self) -> None:
        # Separate thread so slow event handlers never block response delivery.
        while True:
            ev = self._events.get()
            if ev is None:
                if self._closed:
                    return
                continue
            for fn in list(self._listeners):
                try:
                    fn(ev)
                except Exception:  # noqa: BLE001
                    log.exception("event listener failed")

    def _fail_pending(self, error: Exception) -> None:
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(error)
