"""Register the native messaging host and place the extension files.

This is the logic behind ``browserly install``, ``uninstall`` and ``doctor``. It touches only:

* ``$BROWSERLY_HOME`` (default ``~/.browserly``): the launcher script and, for pip installs, a copy of the extension;
* each browser's ``NativeMessagingHosts`` directory: one small JSON manifest.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import stat
import site
import subprocess
import sys
import sysconfig
from dataclasses import dataclass, field
from pathlib import Path

HOST_NAME = "com.browserly.host"
# Pinned by the "key" in the extension's manifest.json.
DEFAULT_EXTENSION_ID = "kolnbghimjimjdckimcjklcpohocbajd"

_PKG = Path(__file__).resolve().parent


class InstallError(Exception):
    """A problem the user can act on; the CLI prints the message without a traceback."""


def home() -> Path:
    return Path(os.environ.get("BROWSERLY_HOME") or Path.home() / ".browserly")


def browser_dirs() -> dict[str, Path]:
    """Per-browser profile roots that contain ``NativeMessagingHosts``. Empty on unsupported platforms."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
        return {
            "chrome": base / "Google" / "Chrome",
            "chromium": base / "Chromium",
            "brave": base / "BraveSoftware" / "Brave-Browser",
            "edge": base / "Microsoft Edge",
        }
    if sys.platform.startswith("linux"):
        base = Path.home() / ".config"
        return {
            "chrome": base / "google-chrome",
            "chromium": base / "chromium",
            "brave": base / "BraveSoftware" / "Brave-Browser",
            "edge": base / "microsoft-edge",
        }
    return {}


# -- extension files ----------------------------------------------------------------------


def extension_source() -> tuple[Path, bool]:
    """Where the extension files are, and whether they are the copy bundled in the installed package.

    A wheel carries them in ``browserly/_extension``. In a source checkout (including ``pip install -e .``) they are
    the repository's ``extension/`` folder, which can be loaded in place so edits show up after a reload.
    """
    bundled = _PKG / "_extension"
    if (bundled / "manifest.json").is_file():
        return bundled, True
    checkout = _PKG.parent.parent / "extension"
    if (checkout / "manifest.json").is_file():
        return checkout, False
    raise InstallError("The extension files are missing from this installation. Reinstall the package.")


def repo_root() -> Path | None:
    """The git checkout this package was imported from, if any."""
    root = _PKG.parent.parent
    if (root / "extension" / "manifest.json").is_file() and (root / ".git").exists():
        return root
    return None


def extension_version() -> str | None:
    try:
        return json.loads((extension_source()[0] / "manifest.json").read_text())["version"]
    except (InstallError, OSError, ValueError, KeyError):
        return None


def place_extension() -> Path:
    """Return the folder to pass to "Load unpacked", copying the bundled files to a stable path if needed."""
    src, bundled = extension_source()
    if not bundled:
        return src
    dst = home() / "extension"
    tmp = home() / "extension.new"
    old = home() / "extension.old"
    for d in (tmp, old):
        shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(".DS_Store", "__pycache__"))
    if dst.exists():
        dst.rename(old)
    tmp.rename(dst)
    shutil.rmtree(old, ignore_errors=True)
    return dst


# -- native host --------------------------------------------------------------------------


def python_has_browserly(python: str) -> bool:
    try:
        r = subprocess.run([python, "-c", "import browserly.host"], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def _source_path_if_needed(python: str) -> str | None:
    """The directory holding this package when it is imported from outside site-packages (a checkout or an
    editable install). Chrome starts the host without our PYTHONPATH, so the launcher has to set it."""
    if python != sys.executable:
        return None
    parent = _PKG.parent.resolve()
    sites = {sysconfig.get_path("purelib"), sysconfig.get_path("platlib")}
    try:
        sites.add(site.getusersitepackages())
    except Exception:
        pass
    if any(s and Path(s).resolve() == parent for s in sites):
        return None
    return str(parent)


def write_launcher(python: str) -> Path:
    """Chrome starts the host with a minimal environment and an arbitrary working directory, so pin both."""
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    os.chmod(h, 0o700)
    launcher = h / "browserly-host"
    lines = ["#!/bin/sh", f"cd {shlex.quote(str(h))} || exit 1"]
    src = _source_path_if_needed(python)
    if src:
        lines.append(f"export PYTHONPATH={shlex.quote(src)}${{PYTHONPATH:+:$PYTHONPATH}}")
    lines.append(f'exec {shlex.quote(python)} -m browserly.host "$@"')
    launcher.write_text("\n".join(lines) + "\n")
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    return launcher


def manifest_for(launcher: Path, extension_ids: list[str]) -> dict:
    return {
        "name": HOST_NAME,
        "description": "Browserly native messaging host",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{i}/" for i in extension_ids],
    }


def manifest_dirs(browsers: list[str] | None, manifest_dir: Path | None, *, existing_only: bool) -> list[Path]:
    """Directories to write (or remove) the native messaging manifest in."""
    if manifest_dir is not None:
        return [manifest_dir]
    known = browser_dirs()
    if not known:
        raise InstallError("Automatic installation is only implemented for macOS and Linux.")
    unknown = [b for b in browsers or [] if b not in known]
    if unknown:
        raise InstallError(f"Unknown browser {unknown[0]!r}; choose from: {', '.join(sorted(known))}.")
    names = browsers or [n for n, p in known.items() if p.exists()]
    dirs = [known[n] / "NativeMessagingHosts" for n in names]
    if not dirs and not existing_only:
        raise InstallError("No supported browser profile directory found; use --browser to force one.")
    return dirs


@dataclass
class InstallResult:
    manifests: list[Path] = field(default_factory=list)
    launcher: Path | None = None
    extension_dir: Path | None = None


def install(
    *,
    browsers: list[str] | None = None,
    extension_ids: list[str] | None = None,
    python: str | None = None,
    manifest_dir: Path | None = None,
) -> InstallResult:
    python = python or sys.executable
    extra = [i for i in extension_ids or [] if i != DEFAULT_EXTENSION_ID]
    targets = manifest_dirs(browsers, manifest_dir, existing_only=False)
    result = InstallResult()
    if python != sys.executable and not python_has_browserly(python):
        raise InstallError(f"{python} cannot import browserly. Install the package into that interpreter first.")

    result.extension_dir = place_extension()
    result.launcher = write_launcher(python)
    if extra:
        cfg = home() / "config.json"
        try:
            data = json.loads(cfg.read_text())
        except (OSError, ValueError):
            data = {}
        data["extension_ids"] = sorted(set(data.get("extension_ids", [])) | set(extra))
        cfg.write_text(json.dumps(data, indent=2) + "\n")
    manifest = manifest_for(result.launcher, [DEFAULT_EXTENSION_ID, *extra])
    for d in targets:
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{HOST_NAME}.json"
        f.write_text(json.dumps(manifest, indent=2) + "\n")
        result.manifests.append(f)
    return result


def uninstall(*, browsers: list[str] | None = None, manifest_dir: Path | None = None) -> list[Path]:
    """Remove the manifests, the launcher and the copied extension. Config and logs in the home directory stay."""
    removed: list[Path] = []
    for d in manifest_dirs(browsers, manifest_dir, existing_only=True):
        f = d / f"{HOST_NAME}.json"
        if f.exists():
            f.unlink()
            removed.append(f)
    launcher = home() / "browserly-host"
    if launcher.exists():
        launcher.unlink()
        removed.append(launcher)
    copied = home() / "extension"
    if copied.exists():
        shutil.rmtree(copied)
        removed.append(copied)
    return removed


# -- doctor -------------------------------------------------------------------------------


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


def doctor() -> list[Check]:
    """Inspect an installation and say what is missing, in the order a user would fix it."""
    from . import __version__
    from .browser import Browser
    from .exceptions import BrowserlyError

    checks = [Check("package", True, f"browserly {__version__} ({_PKG})")]

    launcher = home() / "browserly-host"
    if not launcher.exists():
        checks.append(Check("launcher", False, f"{launcher} not found. Run: browserly install"))
    else:
        try:
            tokens = shlex.split(launcher.read_text().splitlines()[-1])
            python = tokens[1]
        except (OSError, ValueError, IndexError):
            checks.append(Check("launcher", False, f"{launcher} is unreadable. Run: browserly install"))
        else:
            ok = Path(python).exists() and python_has_browserly(python)
            checks.append(Check(
                "launcher",
                ok,
                f"runs {python}" if ok else f"{python} is missing or cannot import browserly. Run: browserly install",
            ))

    found = False
    for name, base in browser_dirs().items():
        if not base.exists():
            continue
        found = True
        f = base / "NativeMessagingHosts" / f"{HOST_NAME}.json"
        if not f.exists():
            checks.append(Check(f"manifest ({name})", False, f"{f} not found. Run: browserly install"))
            continue
        try:
            m = json.loads(f.read_text())
        except (OSError, ValueError):
            checks.append(Check(f"manifest ({name})", False, f"{f} is not valid JSON. Run: browserly install"))
            continue
        ok = m.get("path") == str(launcher) and f"chrome-extension://{DEFAULT_EXTENSION_ID}/" in m.get("allowed_origins", [])
        checks.append(Check(f"manifest ({name})", ok, str(f) if ok else f"{f} points elsewhere. Run: browserly install"))
    if not found and browser_dirs():
        checks.append(Check("browser", False, "no supported browser profile directory found"))

    try:
        src, bundled = extension_source()
        shown = home() / "extension" if bundled else src
        if shown.exists():
            checks.append(Check("extension files", True, f"load unpacked from {shown}"))
        else:
            checks.append(Check("extension files", False, f"{shown} not found. Run: browserly install"))
    except InstallError as e:
        checks.append(Check("extension files", False, str(e)))

    try:
        browser = Browser.connect(connect_timeout=3)
    except BrowserlyError as e:
        checks.append(Check("connection", False, f"{e}. Load the extension in chrome://extensions and keep the browser open."))
    else:
        try:
            st = browser.status()
            checks.append(Check("connection", True, f"extension {st.get('extensionVersion')}, host pid {st.get('hostPid')}"))
        finally:
            browser.disconnect()
    return checks
