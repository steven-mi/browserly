"""Build the wheel and check what a pip user would actually get."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

from conftest import ROOT

setuptools = pytest.importorskip("setuptools")
if int(setuptools.__version__.split(".")[0]) < 77:
    pytest.skip("setuptools >= 77 is needed to build", allow_module_level=True)


@pytest.fixture(scope="module")
def wheel(tmp_path_factory) -> Path:
    work = tmp_path_factory.mktemp("build")
    src = work / "src"
    # Build from a clean copy so build/ and *.egg-info never land in the working tree.
    shutil.copytree(
        ROOT, src,
        ignore=shutil.ignore_patterns(".git", "node_modules", "build", "dist", "*.egg-info", "__pycache__", ".pytest_cache", "screenshots"),
    )
    out = work / "dist"
    r = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "--no-build-isolation", "-q", "-w", str(out)],
        cwd=src, capture_output=True, text=True, timeout=300,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    (whl,) = out.glob("*.whl")
    return whl


def test_wheel_name_and_metadata(wheel):
    import browserly

    assert wheel.name.startswith(f"browserly_py-{browserly.__version__}-")
    assert wheel.name.endswith("-py3-none-any.whl")
    with zipfile.ZipFile(wheel) as z:
        dist_info = next(n.split("/")[0] for n in z.namelist() if n.endswith(".dist-info/METADATA"))
        meta = z.read(f"{dist_info}/METADATA").decode()
        assert "Name: browserly-py" in meta
        assert "License-Expression: Apache-2.0" in meta
        assert "Requires-Python: >=3.9" in meta
        assert f"{dist_info}/licenses/LICENSE" in z.namelist()
        assert "browserly = browserly.cli:main" in z.read(f"{dist_info}/entry_points.txt").decode()


def test_wheel_contains_sdk_host_and_extension(wheel):
    with zipfile.ZipFile(wheel) as z:
        names = set(z.namelist())
        for must in [
            "browserly/__init__.py",
            "browserly/cli.py",
            "browserly/host/__main__.py",
            "browserly/host/server.py",
            "browserly/_extension/manifest.json",
            "browserly/_extension/background.js",
            "browserly/_extension/options.html",
            "browserly/_extension/icons/icon-128.png",
            "browserly/_extension/icons/icon-16.png",
            "browserly/_extension/fonts/Manrope-latin.woff2",
            "browserly/_extension/engines/scroll.js",
        ]:
            assert must in names, f"{must} missing from the wheel"
        assert not any(n.startswith("tests/") or "node_modules" in n or n.endswith(".DS_Store") for n in names)
        # Every file the manifest points at has to be shipped, or Chrome refuses to load the extension.
        manifest = json.loads(z.read("browserly/_extension/manifest.json"))
        referenced = [manifest["background"]["service_worker"], manifest["options_ui"]["page"], *manifest["icons"].values()]
        for rel in referenced:
            assert f"browserly/_extension/{rel}" in names, rel


def test_installed_wheel_sets_itself_up(wheel, tmp_path):
    """Unpack the wheel like pip would and run the installer from it, with no checkout on the path."""
    site = tmp_path / "site-packages"
    with zipfile.ZipFile(wheel) as z:
        z.extractall(site)
    home = Path(tempfile.mkdtemp(prefix="blh", dir="/tmp")) / "home"
    nm = tmp_path / "nm"
    env = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(site),
        "BROWSERLY_HOME": str(home),
    }
    r = subprocess.run(
        [sys.executable, "-m", "browserly", "install", "--manifest-dir", str(nm)],
        capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert f"choose: {home / 'extension'}" in r.stdout
    manifest = json.loads((home / "extension" / "manifest.json").read_text())
    assert manifest["manifest_version"] == 3
    assert (home / "extension" / "icons" / "icon-48.png").is_file()

    # The launcher must find the package that was installed (not the repository).
    proc = subprocess.run(
        [str(home / "browserly-host")], stdin=subprocess.DEVNULL, capture_output=True,
        env={"PATH": os.environ["PATH"], "BROWSERLY_HOME": str(home), "BROWSERLY_DEV": "1"}, cwd="/", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    shutil.rmtree(home.parent, ignore_errors=True)
