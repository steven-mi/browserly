"""scripts/bump_version.py, which the release workflow relies on."""

from __future__ import annotations

import json
import shutil
import sys

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import bump_version  # noqa: E402


@pytest.fixture
def tree(tmp_path):
    """A minimal copy of the two files the script edits."""
    for rel in (bump_version.INIT, bump_version.MANIFEST):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    return tmp_path


def test_bump_updates_both_files_and_keeps_formatting(tree):
    before = (tree / bump_version.MANIFEST).read_text()
    old = bump_version.bump("9.8.7", tree)
    assert old == bump_version.current(ROOT)
    assert bump_version.current(tree) == "9.8.7"
    assert json.loads((tree / bump_version.MANIFEST).read_text())["version"] == "9.8.7"
    after = (tree / bump_version.MANIFEST).read_text()
    assert after.replace("9.8.7", old) == before, "only the version may change"


@pytest.mark.parametrize("bad", ["1.0", "v1.2.3", "1.2.3rc1", "1.2.3.4", "latest", ""])
def test_rejects_malformed_versions(tree, bad):
    with pytest.raises(ValueError, match="not a version"):
        bump_version.validate(bad, tree)


def test_rejects_versions_that_do_not_increase(tree):
    cur = bump_version.current(tree)
    with pytest.raises(ValueError, match="must be greater"):
        bump_version.validate(cur, tree)
    with pytest.raises(ValueError, match="must be greater"):
        bump_version.validate("0.0.1", tree)


def test_numeric_not_lexical_comparison(tree):
    bump_version.bump("0.9.0", tree)
    bump_version.validate("0.10.0", tree)  # 0.10.0 > 0.9.0 even though "0.10.0" < "0.9.0" as text


def test_refuses_when_files_disagree(tree):
    p = tree / bump_version.MANIFEST
    p.write_text(p.read_text().replace(bump_version.current(tree), "0.0.1"))
    with pytest.raises(ValueError, match="fix that first"):
        bump_version.current(tree)
