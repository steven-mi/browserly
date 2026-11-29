#!/usr/bin/env python3
"""Set the release version everywhere it lives (the Python package and the extension manifest).

    python scripts/bump_version.py 0.2.0           # write the new version
    python scripts/bump_version.py 0.2.0 --check   # only validate it

The release workflow runs this; you can run it locally too. Versions are plain X.Y.Z because Chrome's manifest
format does not allow pre-release suffixes.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INIT = Path("python/browserly/__init__.py")
MANIFEST = Path("extension/manifest.json")

VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
INIT_RE = re.compile(r'(__version__ = ")([^"]+)(")')
MANIFEST_RE = re.compile(r'("version":\s*")([^"]+)(")')


def parse(version: str) -> tuple[int, int, int]:
    m = VERSION_RE.match(version)
    if not m:
        raise ValueError(f"{version!r} is not a version like 1.2.3")
    return tuple(int(g) for g in m.groups())  # type: ignore[return-value]


def current(root: Path = ROOT) -> str:
    """The version in the package; refuses to continue if the manifest disagrees."""
    pkg = INIT_RE.search((root / INIT).read_text()).group(2)
    ext = MANIFEST_RE.search((root / MANIFEST).read_text()).group(2)
    if pkg != ext:
        raise ValueError(f"{INIT} says {pkg} but {MANIFEST} says {ext}; fix that first")
    return pkg


def validate(version: str, root: Path = ROOT) -> str:
    """Return the current version, or raise ValueError if `version` is not a valid next release."""
    new = parse(version)
    cur = current(root)
    if new <= parse(cur):
        raise ValueError(f"{version} must be greater than the current version {cur}")
    return cur


def bump(version: str, root: Path = ROOT) -> str:
    cur = validate(version, root)
    for rel, rx in ((INIT, INIT_RE), (MANIFEST, MANIFEST_RE)):
        p = root / rel
        text, n = rx.subn(lambda m: f"{m.group(1)}{version}{m.group(3)}", p.read_text(), count=1)
        assert n == 1, f"no version found in {rel}"
        p.write_text(text)
    return cur


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--check", action="store_true", help="validate only; change nothing")
    args = ap.parse_args()
    try:
        cur = validate(args.version) if args.check else bump(args.version)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"{cur} -> {args.version}" + (" (checked only)" if args.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
