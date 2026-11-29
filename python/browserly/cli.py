"""The ``browserly`` command: set up and maintain the native host and the Chrome extension."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from . import __version__, installer
from .browser import Browser
from .exceptions import BrowserlyError, BrowserUnavailableError


def _add_target_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--browser", action="append", choices=sorted(installer.browser_dirs()) or None, metavar="NAME",
        help="chrome, chromium, brave or edge; repeatable. Default: every detected browser",
    )
    p.add_argument("--manifest-dir", type=Path, help="write the manifest into this directory instead (testing)")


def _add_install_args(p: argparse.ArgumentParser) -> None:
    _add_target_args(p)
    p.add_argument("--extension-id", action="append", help=f"extra extension ID to allow (default: {installer.DEFAULT_EXTENSION_ID})")
    p.add_argument("--python", help="interpreter that runs the host (default: the one running this command)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="browserly", description=__doc__)
    ap.add_argument("--version", action="version", version=f"browserly {__version__}")
    sub = ap.add_subparsers(dest="command", metavar="command")

    p = sub.add_parser("install", help="register the native host and show where the extension is")
    _add_install_args(p)

    p = sub.add_parser("update", help="refresh the installation and reload the extension (run after upgrading)")
    _add_install_args(p)
    p.add_argument("--pull", action="store_true", help="git pull --ff-only first (source checkouts only)")
    p.add_argument("--no-reload", action="store_true", help="do not reload the extension")

    p = sub.add_parser("uninstall", help="remove the native host registration and the copied extension")
    _add_target_args(p)

    sub.add_parser("doctor", help="check the installation and the connection to the browser")
    return ap


def _print_install(result: installer.InstallResult) -> None:
    for f in result.manifests:
        print(f"installed {f}")
    print(f"launcher:  {result.launcher}")


def cmd_install(args: argparse.Namespace) -> int:
    result = installer.install(
        browsers=args.browser, extension_ids=args.extension_id, python=args.python, manifest_dir=args.manifest_dir
    )
    _print_install(result)
    print(
        "\nNext:\n"
        "  1. Open chrome://extensions and turn on Developer mode.\n"
        f"  2. Click 'Load unpacked' and choose: {result.extension_dir}\n"
        "  3. On the options page that opens, grant site access.\n"
        "  4. Check everything with: browserly doctor"
    )
    return 0


def _connect(timeout: float) -> Browser:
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


def cmd_update(args: argparse.Namespace) -> int:
    if args.pull:
        root = installer.repo_root()
        if root is None:
            print("--pull only works in a source checkout. Upgrade with: pip install -U browserly-py", file=sys.stderr)
            return 1
        if subprocess.run(["git", "pull", "--ff-only"], cwd=root).returncode != 0:
            print("git pull failed; not updating.", file=sys.stderr)
            return 1

    result = installer.install(
        browsers=args.browser, extension_ids=args.extension_id, python=args.python, manifest_dir=args.manifest_dir
    )
    _print_install(result)
    if args.no_reload:
        return 0

    try:
        browser = _connect(timeout=5)
    except BrowserUnavailableError:
        print(
            "\nBrowser not connected, so the extension was not reloaded.\n"
            "Open chrome://extensions and click the reload icon on Browserly "
            f"(or choose 'Load unpacked' once: {result.extension_dir})."
        )
        return 0

    before = browser.status()
    print(f"\nreloading extension (host pid {before['hostPid']}, extension {before['extensionVersion']}) ...")
    try:
        browser.reload_extension()
    except BrowserlyError as e:
        if getattr(e, "code", "") == "UNKNOWN_COMMAND":
            print(
                "\nThe running extension predates the reload command, so this one update must be done by hand:\n"
                "open chrome://extensions and click the reload icon on Browserly. After that, this command can do it.",
                file=sys.stderr,
            )
        else:
            print(f"reload failed: {e}", file=sys.stderr)
        return 1
    browser.disconnect()

    time.sleep(1.0)  # let the old host exit before looking for the new one
    try:
        after = _connect(timeout=30)
        status = after.status()
        after.disconnect()
    except BrowserUnavailableError:
        print(
            "The extension did not come back within 30s. Check chrome://extensions for errors "
            "(click 'service worker' on the Browserly card).",
            file=sys.stderr,
        )
        return 1
    if status["hostPid"] == before["hostPid"]:
        print("Warning: same host process as before; the reload may not have happened.", file=sys.stderr)
        return 1
    print(f"ok: extension {status['extensionVersion']}, host pid {before['hostPid']} -> {status['hostPid']}")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    removed = installer.uninstall(browsers=args.browser, manifest_dir=args.manifest_dir)
    for f in removed:
        print(f"removed {f}")
    if not removed:
        print("nothing to remove")
    else:
        print("\nRemove the extension itself on chrome://extensions. Settings and logs stay in " + str(installer.home()))
    return 0


def cmd_doctor(_args: argparse.Namespace) -> int:
    checks = installer.doctor()
    for c in checks:
        print(f"{'ok  ' if c.ok else 'FAIL'} {c.name}: {c.detail}")
    return 0 if all(c.ok for c in checks) else 1


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    handler = {
        "install": cmd_install,
        "update": cmd_update,
        "uninstall": cmd_uninstall,
        "doctor": cmd_doctor,
    }.get(args.command)
    if handler is None:
        ap.print_help()
        return 0
    try:
        return handler(args)
    except installer.InstallError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
