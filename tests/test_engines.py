"""Runs the page-engine suite (tests/engine/*.mjs) under Node against headless Chrome."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.browser


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_page_engines_in_headless_chrome():
    r = subprocess.run(
        ["node", "--test", str(ROOT / "tests" / "engine" / "engine.test.mjs")],
        capture_output=True, text=True, timeout=600,
    )
    out = r.stdout + r.stderr
    if "no Chrome binary found" in out:
        pytest.skip("no Chrome binary (set CHROME_BIN)")
    assert r.returncode == 0, out[-6000:]
