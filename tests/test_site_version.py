"""The "try it" screen says when a newer release exists than the one it was made from. Pre-releases ("0.2.0b1") have to be understood:
a beta comes before the release it leads to, and a screen made from a beta must not crash or go quiet when the release arrives."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

SCRIPT = """
const z = require(process.argv[1]);
const pairs = JSON.parse(process.argv[2]);
process.stdout.write(JSON.stringify(pairs.map(([a, b]) => z.isNewer(a, b))));
"""

#              a            b          a is newer than b?
CASES = [
    ("0.1.2", "0.1.1", True), ("0.1.1", "0.1.2", False), ("0.1.2", "0.1.2", False),
    ("0.10.0", "0.9.0", True), ("1.0", "0.9.9", True), ("0.1", "0.1.0", False),                # more digits do not matter when they are zero
    ("0.2.0", "0.2.0b1", True),                                                              # the release is newer than its own beta
    ("0.2.0b1", "0.2.0", False),
    ("0.2.0b2", "0.2.0b1", True), ("0.2.0b1", "0.2.0b2", False), ("0.2.0b10", "0.2.0b9", True),
    ("0.2.0b1", "0.2.0a5", True), ("0.2.0a5", "0.2.0b1", False),
    ("0.2.0rc1", "0.2.0b9", True), ("0.2.0b9", "0.2.0rc1", False), ("0.2.0rc2", "0.2.0rc2", False),
    ("0.2.0b1", "0.1.2", True), ("0.1.3", "0.2.0b1", False),                                 # a number beats the pre-release label
    ("0.2.1", "0.2.0b1", True), ("0.2.0a1", "0.1.9", True),
    ("v0.2.0", "0.1.0", False), ("0.2.0-beta.1", "0.1.0", False), ("", "0.1.0", False), ("0.2.0", "", False),
    ("1.2.3.4.5", "1.0", False), ("0.2.0b", "0.1.0", False), ("0.2.0dev1", "0.1.0", False), (None, "0.1.0", False), ("0.2.0", None, False),
]


def run(pairs):
    out = subprocess.run(["node", "-e", SCRIPT, str(ROOT / "docs" / "sim.js"), json.dumps(pairs)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_versions_are_compared_the_way_python_orders_them():
    got = run([[a, b] for a, b, _ in CASES])
    wrong = [f"isNewer({a!r}, {b!r}) is {g}, should be {want}" for (a, b, want), g in zip(CASES, got) if g != want]
    assert not wrong, "\n".join(wrong)


def test_the_table_has_both_kinds_of_answer_for_every_part_of_the_rule():
    assert sum(1 for *_, w in CASES if w) >= 10 and sum(1 for *_, w in CASES if not w) >= 10      # a table of only yes or only no would pass a broken rule


def test_the_version_the_screen_was_made_from_is_one_the_comparison_understands():
    shown = json.loads((ROOT / "docs" / "data" / "tui.json").read_text(encoding="utf-8"))["version"]
    assert run([["99.0.0", shown], [shown, shown]]) == [True, False], f"a screen made from {shown!r} would never announce a newer release"
