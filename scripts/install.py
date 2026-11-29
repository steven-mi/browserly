#!/usr/bin/env python3
"""Install (or remove) the HumanBrowser native messaging host manifest for Chromium-based browsers.

    python3 scripts/install.py                 # all detected browsers
    python3 scripts/install.py --browser chrome
    python3 scripts/install.py --uninstall
    python3 scripts/install.py --manifest-dir /tmp/x   # write somewhere else (testing)

Then load the unpacked extension from ./extension in chrome://extensions (Developer mode).
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST_NAME = "com.humanbrowser.host"
DEFAULT_EXTENSION_ID = "kolnbghimjimjdckimcjklcpohocbajd"
HOME = Path(os.environ.get("HUMANBROWSER_HOME") or Path.home() / ".humanbrowser")

if sys.platform == "darwin":
    _base = Path.home() / "Library" / "Application Support"
    BROWSERS = {
        "chrome": _base / "Google" / "Chrome",
        "chromium": _base / "Chromium",
        "brave": _base / "BraveSoftware" / "Brave-Browser",
        "edge": _base / "Microsoft Edge",
    }
elif sys.platform.startswith("linux"):
    _base = Path.home() / ".config"
    BROWSERS = {
        "chrome": _base / "google-chrome",
        "chromium": _base / "chromium",
        "brave": _base / "BraveSoftware" / "Brave-Browser",
        "edge": _base / "microsoft-edge",
    }
else:
    BROWSERS = {}


def write_launcher(python: str) -> Path:
    """Chrome starts the host with a minimal environment, so use a launcher that pins the interpreter."""
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    launcher = HOME / "humanbrowser-host"
    host = ROOT / "native-host" / "host.py"
    launcher.write_text(f"#!/bin/sh\nexec {shlex.quote(python)} {shlex.quote(str(host))} \"$@\"\n")
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    return launcher


def manifest_for(launcher: Path, extension_ids: list[str]) -> dict:
    return {
        "name": HOST_NAME,
        "description": "HumanBrowser native messaging host",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{i}/" for i in extension_ids],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--browser", choices=sorted(BROWSERS) or None, action="append", help="repeatable; default: every detected browser")
    ap.add_argument("--extension-id", action="append", help=f"extra extension ID to allow (default: {DEFAULT_EXTENSION_ID})")
    ap.add_argument("--python", default=sys.executable, help="interpreter used to run the host (default: this one)")
    ap.add_argument("--manifest-dir", type=Path, help="write the manifest into this directory instead of the browsers' own")
    ap.add_argument("--uninstall", action="store_true")
    args = ap.parse_args()

    if not BROWSERS and not args.manifest_dir:
        print("Automatic installation is only implemented for macOS and Linux.", file=sys.stderr)
        return 1

    ids = [DEFAULT_EXTENSION_ID] + (args.extension_id or [])
    if args.manifest_dir:
        targets = [args.manifest_dir]
    else:
        names = args.browser or [n for n, p in BROWSERS.items() if p.exists()]
        targets = [BROWSERS[n] / "NativeMessagingHosts" for n in names]
        if not targets:
            print("No supported browser profile directory found; use --browser to force one.", file=sys.stderr)
            return 1

    if args.uninstall:
        for d in targets:
            f = d / f"{HOST_NAME}.json"
            if f.exists():
                f.unlink()
                print(f"removed {f}")
        return 0

    launcher = write_launcher(args.python)
    if len(ids) > 1:
        cfg = HOME / "config.json"
        data = json.loads(cfg.read_text()) if cfg.exists() else {}
        data["extension_ids"] = sorted(set(data.get("extension_ids", [])) | set(ids[1:]))
        cfg.write_text(json.dumps(data, indent=2) + "\n")
    manifest = manifest_for(launcher, ids)
    for d in targets:
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{HOST_NAME}.json"
        f.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"installed {f}")
    print(f"launcher:  {launcher}")
    print("Next: open chrome://extensions, enable Developer mode, 'Load unpacked' -> " + str(ROOT / "extension"))
    print("Then grant site access on the extension's options page (it opens on first install).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
