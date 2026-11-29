"""Shared fixtures: a real host process driven by a fake extension over native-messaging stdio."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))


def host_env(**extra: str) -> dict:
    """Environment for a host subprocess: the in-tree package must be importable there too."""
    pp = os.pathsep.join(filter(None, [str(ROOT / "python"), os.environ.get("PYTHONPATH")]))
    return dict(os.environ, PYTHONPATH=pp, **extra)


class FakeExtension:
    """Plays the Chrome side of native messaging: reads requests from the host's stdout, answers on its stdin."""

    def __init__(self, proc: subprocess.Popen):
        self.proc = proc
        self.handlers: dict = {}
        self.received: list[dict] = []
        self.block = threading.Event()  # set to hold responses back
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def send(self, msg: dict) -> None:
        data = json.dumps(msg).encode()
        with self._lock:
            try:
                self.proc.stdin.write(struct.pack("=I", len(data)) + data)
                self.proc.stdin.flush()
            except (ValueError, OSError):
                pass  # host already gone (test tore it down)

    def ready(self) -> None:
        self.send({"protocolVersion": "1.0", "event": "extension.ready", "data": {"extensionVersion": "test", "userAgent": "fake"}})

    def event(self, name: str, tab_id: int, data: dict | None = None) -> None:
        self.send({"protocolVersion": "1.0", "event": name, "tabId": tab_id, "data": data or {}})

    def _loop(self) -> None:
        out = self.proc.stdout
        while True:
            hdr = out.read(4)
            if len(hdr) < 4:
                return
            (n,) = struct.unpack("=I", hdr)
            msg = json.loads(out.read(n))
            self.received.append(msg)
            threading.Thread(target=self._answer, args=(msg,), daemon=True).start()

    def _answer(self, msg: dict) -> None:
        base = {"protocolVersion": "1.0", "id": msg["id"]}
        h = self.handlers.get(msg["command"])
        try:
            if h is None:
                raise_error = {"code": "UNKNOWN_COMMAND", "message": msg["command"]}
                self.send({**base, "success": False, "error": raise_error})
                return
            result = h(msg)
            if isinstance(result, Exception):
                raise result
            self.send({**base, "success": True, "result": result})
        except ExtError as e:
            self.send({**base, "success": False, "error": {"code": e.code, "message": e.message}})


class ExtError(Exception):
    def __init__(self, code: str, message: str):
        self.code, self.message = code, message


@pytest.fixture
def bl_home():
    d = tempfile.mkdtemp(prefix="bl", dir="/tmp")
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def host(bl_home, monkeypatch):
    env = host_env(BROWSERLY_HOME=bl_home, BROWSERLY_DEV="1")
    proc = subprocess.Popen(
        [sys.executable, "-m", "browserly.host"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    sock = Path(bl_home) / "host.sock"
    for _ in range(100):
        if sock.exists():
            break
        if proc.poll() is not None:
            raise RuntimeError("host exited: " + proc.stderr.read().decode())
        time.sleep(0.05)
    ext = FakeExtension(proc)
    ext.socket_path = str(sock)
    ext.proc = proc
    ext.home = bl_home
    yield ext
    try:
        proc.stdin.close()
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
