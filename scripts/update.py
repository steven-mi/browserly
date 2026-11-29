#!/usr/bin/env python3
"""Update a Browserly installation after the code changed.

    python3 scripts/update.py              # refresh native host + reload the extension
    python3 scripts/update.py --pull       # git pull --ff-only first
    python3 scripts/update.py --browser chrome --extension-id <id>   # extra args go to install.py

What it does:
  1. (--pull) fast-forwards the repository.
  2. Re-runs scripts/install.py: rewrites the launcher and native-messaging manifest.
  3. If Chrome is reachable, tells the extension to reload itself (chrome.runtime.reload), which also restarts the
     native host on the new code, and waits for it to come back.

If the extension is not connected there is nothing to reload remotely: use the reload icon on chrome://extensions.
(An extension that was never loaded must be loaded once via "Load unpacked"; Chrome cannot be scripted to do that.)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from browserly import Browser, BrowserlyError, BrowserUnavailableError  # noqa: E402


def run(cmd: list[str]) -> int:
    return subprocess.run(cmd, cwd=ROOT).returncode


def connect(timeout: float):
    """Connect, retrying until the host socket exists and the extension has reported in."""
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return Browser.connect(connect_timeout=3)
        except BrowserUnavailableError as e:
            last = e
            time.sleep(0.5)
    raise last or BrowserUnavailableError("timed out")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pull", action="store_true", help="git pull --ff-only before updating")
    ap.add_argument("--no-reload", action="store_true", help="do not reload the extension")
    args, install_args = ap.parse_known_args()

    if args.pull and run(["git", "pull", "--ff-only"]) != 0:
        print("git pull failed; not updating.", file=sys.stderr)
        return 1

    if run([sys.executable, str(ROOT / "scripts" / "install.py"), *install_args]) != 0:
        return 1

    if args.no_reload:
        return 0

    try:
        browser = connect(timeout=5)
    except BrowserUnavailableError:
        print(
            "\nBrowser not connected, so the extension was not reloaded.\n"
            "Open chrome://extensions and click the reload icon on Browserly "
            "(or load it once with 'Load unpacked' if you have not yet)."
        )
        return 0

    before = browser.status()
    print(f"\nreloading extension (host pid {before['hostPid']}, extension {before['extensionVersion']}) ...")
    try:
        browser.reload_extension()
    except BrowserlyError as e:
        if getattr(e, "code", "") == "UNKNOWN_COMMAND":
            print(
                "\nThe running extension/host predate the reload command, so this one update must be done by hand:\n"
                "open chrome://extensions and click the reload icon on Browserly. After that, this script can do it.",
                file=sys.stderr,
            )
        else:
            print(f"reload failed: {e}", file=sys.stderr)
        return 1
    browser.disconnect()

    time.sleep(1.0)  # let the old host exit before looking for the new one
    try:
        after = connect(timeout=30).status()
    except BrowserUnavailableError:
        print(
            "The extension did not come back within 30s. Check chrome://extensions for errors "
            "(click 'service worker' on the Browserly card).",
            file=sys.stderr,
        )
        return 1
    if after["hostPid"] == before["hostPid"]:
        print("Warning: same host process as before; the reload may not have happened.", file=sys.stderr)
        return 1
    print(f"ok: extension {after['extensionVersion']}, host pid {before['hostPid']} -> {after['hostPid']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
