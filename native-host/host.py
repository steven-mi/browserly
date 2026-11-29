#!/usr/bin/env python3
"""HumanBrowser native messaging host.

Chrome starts this process when the extension calls chrome.runtime.connectNative().
It bridges the extension (stdin/stdout, native messaging framing) to local SDK clients
through a private Unix domain socket (mode 0600 inside a 0700 directory). No TCP listener is opened.

Environment:
  HUMANBROWSER_HOME    state directory (default ~/.humanbrowser)
  HUMANBROWSER_SOCKET  socket path (default $HUMANBROWSER_HOME/host.sock)
  HUMANBROWSER_DEV=1   allow running without Chrome's origin argument (tests)
"""

from __future__ import annotations

import json
import logging
import os
import socket
import stat
import sys
import threading
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import protocol  # noqa: E402
from router import Router  # noqa: E402

DEFAULT_EXTENSION_IDS = {"kolnbghimjimjdckimcjklcpohocbajd"}

HOME = Path(os.environ.get("HUMANBROWSER_HOME") or Path.home() / ".humanbrowser")
SOCKET_PATH = Path(os.environ.get("HUMANBROWSER_SOCKET") or HOME / "host.sock")
CONFIG_PATH = HOME / "config.json"
LOG_PATH = HOME / "host.log"

log = logging.getLogger("humanbrowser.host")


def load_config() -> dict[str, Any]:
    try:
        return json.loads(CONFIG_PATH.read_text())
    except (OSError, ValueError):
        return {}


class SocketClient:
    """One connected SDK process."""

    _next_id = 0
    _id_lock = threading.Lock()

    def __init__(self, conn: socket.socket):
        with SocketClient._id_lock:
            SocketClient._next_id += 1
            self.cid = SocketClient._next_id
        self.conn = conn
        self._send_lock = threading.Lock()
        self.alive = True

    def send(self, msg: dict[str, Any]) -> bool:
        if not self.alive:
            return False
        data = protocol.encode(msg) + b"\n"
        try:
            with self._send_lock:
                self.conn.sendall(data)
            return True
        except OSError:
            self.alive = False
            return False

    def close(self) -> None:
        self.alive = False
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.conn.close()


class Host:
    def __init__(self, stdin, stdout):
        self.stdin = stdin
        self.stdout = stdout
        self._out_lock = threading.Lock()
        config = load_config()
        self.router = Router(
            self._send_to_extension,
            denied_commands=set(config.get("denied_commands", [])),
            allowed_commands=set(config["allowed_commands"]) if config.get("allowed_commands") else None,
        )
        self.server: socket.socket | None = None
        self._socket_inode: int | None = None
        self._stopping = threading.Event()

    # -- Chrome side ---------------------------------------------------------------

    def _send_to_extension(self, msg: dict[str, Any]) -> None:
        with self._out_lock:
            protocol.write_native_message(self.stdout, msg)

    def run(self) -> None:
        self._start_server()
        try:
            while True:
                try:
                    msg = protocol.read_native_message(self.stdin)
                except (protocol.ProtocolError, ValueError) as e:
                    log.error("bad message from Chrome: %s", e)
                    continue
                if msg is None:
                    log.info("Chrome closed the pipe; shutting down")
                    break
                self.router.on_extension_message(msg)
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        if self._stopping.is_set():
            return
        self._stopping.set()
        self.router.extension_ready = False
        self.router.fail_all_pending("BROWSER_UNAVAILABLE", "The browser extension disconnected")
        if self.server:
            try:
                self.server.close()
            except OSError:
                pass
        # Only remove the socket if it is still ours: a newer host may have replaced it.
        try:
            if self._socket_inode is not None and SOCKET_PATH.stat().st_ino == self._socket_inode:
                SOCKET_PATH.unlink()
        except OSError:
            pass

    # -- SDK side --------------------------------------------------------------------

    def _start_server(self) -> None:
        SOCKET_PATH.parent.mkdir(parents=True, exist_ok=True, mode=stat.S_IRWXU)
        try:
            SOCKET_PATH.unlink()  # stale socket, or one from an older host that is exiting
        except FileNotFoundError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old_umask = os.umask(0o177)
        try:
            srv.bind(str(SOCKET_PATH))
        finally:
            os.umask(old_umask)
        os.chmod(SOCKET_PATH, 0o600)
        self._socket_inode = SOCKET_PATH.stat().st_ino
        srv.listen(16)
        self.server = srv
        threading.Thread(target=self._accept_loop, name="accept", daemon=True).start()
        log.info("listening on %s", SOCKET_PATH)

    def _accept_loop(self) -> None:
        assert self.server is not None
        while not self._stopping.is_set():
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            client = SocketClient(conn)
            threading.Thread(target=self._client_loop, args=(client,), name=f"client-{client.cid}", daemon=True).start()

    def _client_loop(self, client: SocketClient) -> None:
        self.router.add_client(client)
        limit = protocol.MAX_REQUEST_BYTES + 1
        try:
            with client.conn.makefile("rb") as f:
                while True:
                    line = f.readline(limit)
                    if not line:
                        break
                    if len(line) >= limit and not line.endswith(b"\n"):
                        client.send(protocol.error_response(None, "MESSAGE_TOO_LARGE", "Request exceeds the 1 MiB limit"))
                        # Discard the rest of the oversized line and keep the connection usable.
                        while True:
                            rest = f.readline(65536)
                            if not rest or rest.endswith(b"\n"):
                                break
                        if not rest:
                            break
                        continue
                    try:
                        raw = json.loads(line)
                    except ValueError:
                        client.send(protocol.error_response(None, "PROTOCOL_ERROR", "Invalid JSON"))
                        continue
                    self.router.on_client_request(client, raw)
        except OSError:
            pass
        finally:
            self.router.remove_client(client)
            client.close()


def check_origin(argv: list[str]) -> None:
    """Chrome passes the calling extension's origin as the first argument."""
    allowed = DEFAULT_EXTENSION_IDS | set(load_config().get("extension_ids", []))
    origin = argv[1] if len(argv) > 1 else ""
    if origin.startswith("chrome-extension://"):
        ext_id = origin[len("chrome-extension://"):].strip("/")
        if ext_id in allowed:
            return
        log.error("rejected caller origin %s", origin)
        sys.exit(2)
    if os.environ.get("HUMANBROWSER_DEV") == "1":
        return
    log.error("no extension origin argument; refusing to run outside Chrome")
    sys.exit(2)


def main() -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(HOME, 0o700)
    except OSError:
        pass
    logging.basicConfig(
        filename=str(LOG_PATH),
        level=logging.DEBUG if os.environ.get("HUMANBROWSER_DEBUG") else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    check_origin(sys.argv)

    # fd 1 is the protocol channel: keep a private handle and point stray prints at stderr.
    stdout = os.fdopen(os.dup(1), "wb")  # buffered: write_native_message flushes after every frame
    os.dup2(2, 1)
    stdin = sys.stdin.buffer

    log.info("host started pid=%s argv=%s", os.getpid(), sys.argv[1:])
    Host(stdin, stdout).run()


if __name__ == "__main__":
    main()
