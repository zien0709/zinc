"""A test that skips itself when a package is missing must not be able to do that on GitHub, where nobody is watching.

Why this file exists: tests/test_site.py and tests/test_subset_font.py begin with pytest.importorskip("fontTools") and
("brotli"), and neither package was in the `dev` extras that every CI job installs. So on GitHub those ten tests, among them
"the handwriting font has a glyph for every Chinese character the site uses", were skipped on every run. They only ran on a PC
that happened to have both packages, and a missing glyph (a blank box on the page) could be merged with a green build.
The author's Windows PC showed it: fontTools there, brotli not, and a count that came out 8 short.

The rule: every package a test may skip on is installed by `pip install -e ".[dev]"`, or is named below with the reason
it is somewhere else.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ELSEWHERE = {
    "playwright": "the Pages workflow installs it and runs the browser tests (.github/workflows/pages.yml)",
    "tomllib": "standard library from Python 3.11; the test that skips on it says so",
}
DISTRIBUTION = {"fontTools": "fonttools", "yaml": "pyyaml", "PIL": "pillow"}       # the import name differs from the name pip knows


def skipped_on(source: str) -> list[str]:
    """The top-level package of every pytest.importorskip("...") call in this source."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "importorskip"
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            found.append(node.args[0].value.split(".")[0])
    return found


def dev_extras() -> set[str]:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("dev = ["))
    return {m.group(1).lower() for m in re.finditer(r'"([A-Za-z0-9_.-]+)', line.split("#")[0])}


def test_every_package_a_test_may_skip_on_is_installed_by_the_dev_extras_or_has_a_stated_reason():
    have = dev_extras()
    offenders = []
    for path in sorted((ROOT / "tests").glob("*.py")):
        for name in skipped_on(path.read_text(encoding="utf-8")):
            if name not in ELSEWHERE and DISTRIBUTION.get(name, name.lower()) not in have:
                offenders.append(f"{path.name} skips when {name} is missing, but `pip install -e .[dev]` does not install it")
    assert not offenders, "\n".join(offenders)


def test_the_scan_really_finds_the_skips_and_the_extras():
    names = {n for p in (ROOT / "tests").glob("*.py") for n in skipped_on(p.read_text(encoding="utf-8"))}
    assert {"fontTools", "brotli", "playwright"} <= names          # spelled out: a scan that found nothing would pass for ever
    assert {"pytest", "fonttools", "brotli"} <= dev_extras()


def test_what_is_said_to_be_installed_elsewhere_really_is():
    pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert re.search(r"pip install[^\n]*\bplaywright\b", pages)


def test_the_pages_workflow_installs_everything_the_browser_tests_it_runs_may_skip_on():
    """tests/test_referrer_browser.py reaches an https target with a throw-away certificate made by `cryptography`. The Pages workflow does
    not install the dev extras, so unless it names the package itself the five referrer tests are skipped on every run, which is the
    failure this whole file is about."""
    pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    line = next(ln for ln in pages.splitlines() if re.search(r"pip install[^\n]*\bplaywright\b", ln))
    browser_tests = re.findall(r"tests/(test_\w*browser\w*|test_sim_parity)\.py", pages)
    assert "test_referrer_browser" in browser_tests, "the Pages workflow no longer runs the referrer browser test"
    for name in skipped_on((ROOT / "tests" / "test_referrer_browser.py").read_text(encoding="utf-8")):
        if name != "playwright":
            assert re.search(rf"\b{re.escape(DISTRIBUTION.get(name, name.lower()))}\b", line), f"{name} is not installed by: {line.strip()}"


def test_the_scan_reads_both_spellings_and_ignores_everything_else():
    assert skipped_on('x = pytest.importorskip("fontTools")') == ["fontTools"]
    assert skipped_on('sync_api = pytest.importorskip("playwright.sync_api")') == ["playwright"]
    assert skipped_on('import os\nname = "importorskip"\nother.importorskip(a_variable)') == []
