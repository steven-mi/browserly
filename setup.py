"""Build hook: bundle the Chrome extension into the wheel.

The extension lives in ``extension/`` at the repository root so it can be loaded unpacked straight from a checkout.
Installed packages need it too (``browserly install`` copies it to ``~/.browserly/extension``), so the wheel gets
a copy at ``browserly/_extension``. Everything else is configured in pyproject.toml.
"""

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent


class BuildPy(build_py):
    def run(self):
        super().run()
        src = ROOT / "extension"
        if not (src / "manifest.json").is_file():
            raise SystemExit("extension/manifest.json not found: build from the repository root or an sdist")
        dst = Path(self.build_lib) / "browserly" / "_extension"
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc"))


setup(cmdclass={"build_py": BuildPy})
