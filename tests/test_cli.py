"""The `browserly` command and the installer behind it. Nothing here needs a browser."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import browserly
from browserly import cli, installer
from conftest import ROOT, host_env


@pytest.fixture
def home(monkeypatch):
    # Short path: Unix socket paths are limited to about 100 characters on macOS.
    h = Path(tempfile.mkdtemp(prefix="blh", dir="/tmp")) / "home"
    monkeypatch.setenv("BROWSERLY_HOME", str(h))
    monkeypatch.delenv("BROWSERLY_SOCKET", raising=False)
    yield h
    shutil.rmtree(h.parent, ignore_errors=True)


def run_cli(*args: str) -> int:
    return cli.main(list(args))


def test_versions_agree():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text())
    assert manifest["version"] == browserly.__version__, "bump browserly.__version__ and extension/manifest.json together"


def test_install_writes_manifest_and_launcher(home, tmp_path, capsys):
    nm = tmp_path / "nm"
    assert run_cli("install", "--manifest-dir", str(nm)) == 0

    manifest = json.loads((nm / f"{installer.HOST_NAME}.json").read_text())
    launcher = home / "browserly-host"
    assert manifest["name"] == installer.HOST_NAME
    assert manifest["type"] == "stdio"
    assert manifest["path"] == str(launcher)
    assert manifest["allowed_origins"] == [f"chrome-extension://{installer.DEFAULT_EXTENSION_ID}/"]
    assert launcher.stat().st_mode & stat.S_IXUSR
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    assert "Load unpacked" in capsys.readouterr().out


def test_install_extra_extension_id_is_allowed_and_remembered(home, tmp_path):
    nm = tmp_path / "nm"
    assert run_cli("install", "--manifest-dir", str(nm), "--extension-id", "abcdefabcdefabcdefabcdefabcdefab") == 0
    manifest = json.loads((nm / f"{installer.HOST_NAME}.json").read_text())
    assert "chrome-extension://abcdefabcdefabcdefabcdefabcdefab/" in manifest["allowed_origins"]
    assert json.loads((home / "config.json").read_text())["extension_ids"] == ["abcdefabcdefabcdefabcdefabcdefab"]


def test_launcher_starts_the_host_without_help_from_the_environment(home, tmp_path):
    """Chrome gives the host a bare environment and an arbitrary cwd; the launcher must cope."""
    assert run_cli("install", "--manifest-dir", str(tmp_path / "nm")) == 0
    env = {"PATH": os.environ["PATH"], "BROWSERLY_HOME": str(home), "BROWSERLY_DEV": "1"}
    proc = subprocess.run(
        [str(home / "browserly-host")], stdin=subprocess.DEVNULL, capture_output=True, env=env, cwd="/", timeout=30
    )
    assert proc.returncode == 0, proc.stderr.decode()


def test_launcher_refuses_to_run_outside_chrome(home, tmp_path):
    assert run_cli("install", "--manifest-dir", str(tmp_path / "nm")) == 0
    env = {"PATH": os.environ["PATH"], "BROWSERLY_HOME": str(home)}
    proc = subprocess.run([str(home / "browserly-host")], stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=30)
    assert proc.returncode == 2


def test_install_rejects_interpreter_without_browserly(home, tmp_path, capsys):
    # /bin/sh is not a Python, so importing browserly there must fail.
    assert run_cli("install", "--manifest-dir", str(tmp_path / "nm"), "--python", "/bin/sh") == 1
    assert "cannot import browserly" in capsys.readouterr().err


def test_install_unknown_browser(home, capsys):
    if not installer.browser_dirs():
        pytest.skip("no automatic install on this platform")
    with pytest.raises(SystemExit):  # argparse rejects it before we get there
        run_cli("install", "--browser", "netscape")


def test_bundled_extension_is_copied_and_replaced(home, tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    (bundle / "icons").mkdir(parents=True)
    (bundle / "manifest.json").write_text('{"version": "1"}')
    (bundle / "icons" / "a.png").write_bytes(b"a")
    monkeypatch.setattr(installer, "extension_source", lambda: (bundle, True))

    dst = installer.place_extension()
    assert dst == home / "extension"
    assert (dst / "icons" / "a.png").read_bytes() == b"a"

    # An upgrade replaces the folder, including removing files that no longer exist.
    (bundle / "icons" / "a.png").unlink()
    (bundle / "manifest.json").write_text('{"version": "2"}')
    installer.place_extension()
    assert json.loads((dst / "manifest.json").read_text())["version"] == "2"
    assert not (dst / "icons" / "a.png").exists()
    assert not (home / "extension.new").exists() and not (home / "extension.old").exists()


def test_checkout_extension_is_used_in_place(home):
    src, bundled = installer.extension_source()
    assert not bundled and src == ROOT / "extension"
    assert installer.place_extension() == src


def test_uninstall_removes_what_install_created(home, tmp_path, capsys):
    nm = tmp_path / "nm"
    assert run_cli("install", "--manifest-dir", str(nm)) == 0
    (home / "config.json").write_text("{}")
    capsys.readouterr()
    assert run_cli("uninstall", "--manifest-dir", str(nm)) == 0
    assert not (nm / f"{installer.HOST_NAME}.json").exists()
    assert not (home / "browserly-host").exists()
    assert (home / "config.json").exists()  # user settings stay
    assert run_cli("uninstall", "--manifest-dir", str(nm)) == 0
    assert "nothing to remove" in capsys.readouterr().out


def test_doctor_reports_a_missing_installation(home, capsys):
    assert run_cli("doctor") == 1
    out = capsys.readouterr().out
    assert "FAIL launcher" in out and "browserly install" in out
    assert "FAIL connection" in out


def test_doctor_connects_to_a_running_host(host, monkeypatch, capsys):
    monkeypatch.setenv("BROWSERLY_HOME", host.home)
    host.handlers["browser.status"] = lambda m: {}
    host.ready()
    run_cli("doctor")
    assert "ok   connection" in capsys.readouterr().out


def test_module_entry_point_runs():
    out = subprocess.run(
        [sys.executable, "-m", "browserly", "--version"], capture_output=True, text=True, env=host_env(), timeout=30
    )
    assert out.returncode == 0 and out.stdout.strip() == f"browserly {browserly.__version__}"


def test_no_command_prints_help(capsys):
    assert run_cli() == 0
    assert "install" in capsys.readouterr().out
