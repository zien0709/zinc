"""A release tag must name the version the package says it is (tools/ci_plan.py: check_tag, tag_for, read_version, main).

Why this exists: the release workflow builds the wheel and uploads to PyPI with the version from zinc/__init__.py, and it names the
GitHub release after the tag. Nothing compared the two, so tagging v0.2.0 while __version__ still said 0.1.2 would have built
0.1.2 files, put them on a release called v0.2.0 and, with PUBLISH_PYPI on, sent them to PyPI, where a version number can never be
used again. The planner is the first job of a release run, so the check lives there and stops everything else.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import ci_plan  # noqa: E402

NOT_A_TAG = "is not a release tag"

# (tag, __version__, None when it is fine, otherwise a phrase the message must contain)
CASES = [
    ("v0.2.0", "0.2.0", None),
    ("v10.20.30", "10.20.30", None),
    ("v0.2.0-rc.1", "0.2.0rc1", None),
    ("v0.2.0-beta.2", "0.2.0b2", None),
    ("v0.2.0-alpha.3", "0.2.0a3", None),
    ("v0.2.0", "0.1.2", "means version 0.2.0"),                    # the mistake this file is about
    ("v0.1.2", "0.2.0", "means version 0.1.2"),
    ("v0.2.0-rc.1", "0.2.0", "means version 0.2.0rc1"),            # a release candidate tag on a final version
    ("v0.2.0", "0.2.0rc1", "means version 0.2.0"),                 # a final tag on a release candidate version
    ("v0.2.0-rc.2", "0.2.0rc1", "means version 0.2.0rc2"),
    ("v0.2.0-beta.1", "0.2.0rc1", "means version 0.2.0b1"),
    ("v0.2.0-rc.1", "0.2.0b1", "means version 0.2.0rc1"),
    ("v0.2.0rc1", "0.2.0rc1", NOT_A_TAG),                          # no dash: GitHub would publish it as a final release
    ("v0.2.0-rc1", "0.2.0rc1", NOT_A_TAG),
    ("v0.2.0-rc", "0.2.0rc0", NOT_A_TAG),
    ("v0.2.0-final", "0.2.0", NOT_A_TAG),
    ("v0.2", "0.2", NOT_A_TAG),
    ("v1.2.3.4", "1.2.3.4", NOT_A_TAG),
    ("v0.2.0-rc.1-extra", "0.2.0rc1", NOT_A_TAG),
    ("0.2.0", "0.2.0", NOT_A_TAG),                                 # the workflow only runs for tags that start with v
    ("vNext", "0.2.0", NOT_A_TAG),
    ("v", "0.2.0", NOT_A_TAG),
]


@pytest.mark.parametrize("tag, version, problem", CASES, ids=[f"{t}|{v}" for t, v, _ in CASES])
def test_a_tag_is_accepted_only_when_it_names_the_version(tag, version, problem):
    got = ci_plan.check_tag(tag, version)
    if problem is None:
        assert got is None
    else:
        assert got and problem in got, got
        if problem != NOT_A_TAG:
            assert "__version__" in got and repr(version) in got and tag in got      # the message names both sides


def test_the_message_says_which_tag_the_version_wants():
    assert "the tag for that is v0.1.2" in ci_plan.check_tag("v0.2.0", "0.1.2")
    assert "the tag for that is v0.2.0-rc.1" in ci_plan.check_tag("v0.2.0", "0.2.0rc1")
    assert "the tag for that" not in ci_plan.check_tag("v0.2.0", "0.1.2.dev3")        # a version the scheme has no tag for: no guess


def test_tag_for_is_the_inverse_of_check_tag():
    for version in ("0.2.0", "0.2.0rc1", "0.2.0b2", "0.2.0a3", "1.20.300rc12"):
        tag = ci_plan.tag_for(version)
        assert tag and ci_plan.check_tag(tag, version) is None, (version, tag)
    assert ci_plan.tag_for("0.2.0.dev1") is None and ci_plan.tag_for("0.2") is None and ci_plan.tag_for("") is None


def test_a_dash_in_the_tag_is_exactly_what_the_workflow_calls_a_pre_release():
    """The release job passes --prerelease when the tag contains a dash. If either side changes, a release candidate would go out as a final release."""
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert re.search(r'if \[\[ "\$TAG" == \*-\* \]\]; then flags\+=\(--prerelease\); fi', workflow), "the pre-release rule of ci.yml changed"
    for version in ("0.2.0", "0.2.0rc1", "0.2.0b2", "0.2.0a3"):
        tag = ci_plan.tag_for(version)
        assert ("-" in tag) == bool(re.search(r"[a-z]", version)), (version, tag)


# ---- the planner ---------------------------------------------------------------------------------------------------
def release(tag):
    return {"EVENT": "push", "REF": f"refs/tags/{tag}"}


def test_a_release_run_stops_before_planning_anything_when_the_tag_and_the_version_disagree():
    with pytest.raises(SystemExit) as stopped:
        ci_plan.plan(release("v0.2.0"), version="0.1.2")
    assert "v0.2.0" in str(stopped.value) and "0.1.2" in str(stopped.value)
    assert ci_plan.plan(release("v0.2.0"), version="0.2.0")["run_release"] is True
    assert ci_plan.plan(release("v0.2.0-rc.1"), version="0.2.0rc1")["run_release"] is True
    with pytest.raises(SystemExit):
        ci_plan.plan(release("v0.2.0rc1"), version="0.2.0rc1")          # right number, wrong spelling


def test_only_a_release_run_is_checked():
    for env in ({"EVENT": "push", "REF": "refs/heads/main"}, {"EVENT": "pull_request", "REF": "refs/pull/7/merge"},
                {"EVENT": "workflow_dispatch", "REF": "refs/heads/main"}, {"EVENT": "push", "REF": "refs/tags/nightly"}):
        assert ci_plan.plan(env, version="not even a version")["run_release"] is False, env


# ---- main(): what the workflow really runs ------------------------------------------------------------------------------
@pytest.fixture
def run_env(monkeypatch, tmp_path):
    for key in ("PLAN_JSON", "SKIP", "PLATFORMS", "TESTS", "NUITKA", "PYINSTALLER", "MUTATION", "LIVE", "EXTRA_ARM"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("EVENT", "push")
    out = tmp_path / "github_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    return monkeypatch, out


def test_main_reads_the_version_from_the_package_itself_and_writes_nothing_when_the_tag_is_wrong(run_env):
    monkeypatch, out = run_env
    version = ci_plan.read_version()
    monkeypatch.setenv("REF", "refs/tags/v99.0.0")
    with pytest.raises(SystemExit) as stopped:
        ci_plan.main()
    assert repr(version) in str(stopped.value) and "v99.0.0" in str(stopped.value)
    assert not out.exists(), "a refused tag must not leave a plan behind for the other jobs to follow"
    monkeypatch.setenv("REF", f"refs/tags/{ci_plan.tag_for(version)}")
    ci_plan.main()
    assert "run_release=true" in out.read_text(encoding="utf-8")


def test_main_does_not_need_a_version_for_an_ordinary_push(run_env):
    monkeypatch, out = run_env
    monkeypatch.setenv("REF", "refs/heads/main")
    ci_plan.main()
    assert "run_release=false" in out.read_text(encoding="utf-8")


def test_read_version_is_what_the_package_says_and_complains_loudly_when_it_cannot_find_it(tmp_path):
    import zinc
    assert ci_plan.read_version() == zinc.__version__
    (tmp_path / "zinc").mkdir()
    (tmp_path / "zinc" / "__init__.py").write_text('"""doc"""\n__version__ = "3.4.5"\nOTHER = 1\n', encoding="utf-8")
    assert ci_plan.read_version(tmp_path) == "3.4.5"
    (tmp_path / "zinc" / "__init__.py").write_text("__version__ = '3.4.5'\n", encoding="utf-8")       # single quotes: not read, so not guessed
    with pytest.raises(SystemExit, match="no __version__"):
        ci_plan.read_version(tmp_path)


# ---- by hand: python tools/ci_plan.py --check-tag vX.Y.Z -------------------------------------------------------------------
def by_hand(*args, cwd):
    return subprocess.run([sys.executable, str(ROOT / "tools" / "ci_plan.py"), *args], capture_output=True, text=True,
                          encoding="utf-8", cwd=str(cwd), timeout=60)


def test_the_check_can_be_run_by_hand_before_pushing_a_tag(tmp_path):
    version = ci_plan.read_version()
    good = by_hand("--check-tag", ci_plan.tag_for(version), cwd=tmp_path)          # from any folder: it finds the package by its own location
    assert good.returncode == 0 and f"matches __version__ {version}" in good.stdout, (good.stdout, good.stderr)
    bad = by_hand("--check-tag", "v99.0.0", cwd=tmp_path)
    assert bad.returncode == 1 and "means version 99.0.0" in bad.stderr and bad.stdout == "", (bad.stdout, bad.stderr)
    spelled_wrong = by_hand("--check-tag", f"v{version}rc1", cwd=tmp_path)
    assert spelled_wrong.returncode == 1 and NOT_A_TAG in spelled_wrong.stderr
    usage = by_hand("--check-tag", cwd=tmp_path)
    assert usage.returncode == 1 and "usage" in usage.stderr



# ---- the Debian package version: a pre-release must sort BEFORE the release it leads to, or apt never upgrades from it ----------------

def _order(ch: str) -> int:
    """dpkg's character order inside a version: `~` before everything, even the end; then letters; then everything else."""
    if ch == "~":
        return -1
    if ch.isalpha():
        return ord(ch)
    return ord(ch) + 256


def dpkg_compare(a: str, b: str) -> int:
    """Debian's version comparison (deb-version(7)), for versions without an epoch: <0, 0, >0. The revision after the LAST hyphen is compared second."""
    def split(v: str) -> tuple[str, str]:
        return (v.rsplit("-", 1) if "-" in v else (v, "0"))[0], (v.rsplit("-", 1)[1] if "-" in v else "0")

    def part(x: str, y: str) -> int:
        while x or y:
            nx = ny = ""
            while x and not x[0].isdigit() or y and not y[0].isdigit():
                cx = _order(x[0]) if x and not x[0].isdigit() else 0
                cy = _order(y[0]) if y and not y[0].isdigit() else 0
                if cx != cy:
                    return cx - cy
                x, y = x[1:] if x and not x[0].isdigit() else x, y[1:] if y and not y[0].isdigit() else y
            while x and x[0] == "0":
                x = x[1:]
            while y and y[0] == "0":
                y = y[1:]
            while x and x[0].isdigit():
                nx, x = nx + x[0], x[1:]
            while y and y[0].isdigit():
                ny, y = ny + y[0], y[1:]
            if int(nx or 0) != int(ny or 0):
                return int(nx or 0) - int(ny or 0)
        return 0

    (ua, ra), (ub, rb) = split(a), split(b)
    return part(ua, ub) or part(ra, rb)


def test_the_comparison_used_here_agrees_with_dpkg_where_dpkg_is_installed():
    import shutil
    if not shutil.which("dpkg"):
        pytest.skip("dpkg is not installed here; the comparison above is checked against known orders instead")
    pairs = [("0.2.0-beta.1", "0.2.0"), ("0.2.0~beta.1", "0.2.0"), ("0.2.0~beta.1", "0.2.0~rc.1"), ("0.2.0~rc.2", "0.2.0~rc.10"), ("0.1.2", "0.2.0~alpha.1")]
    for a, b in pairs:
        real = subprocess.run(["dpkg", "--compare-versions", a, "lt", b]).returncode == 0
        assert real == (dpkg_compare(a, b) < 0), (a, b)


@pytest.mark.parametrize("tag, deb", [("v0.2.0", "0.2.0"), ("v0.2.0-beta.1", "0.2.0~beta.1"), ("v0.2.0-rc.12", "0.2.0~rc.12"),
                                      ("v0.3.0-alpha.2", "0.3.0~alpha.2"), ("v10.20.30", "10.20.30")])
def test_the_debian_version_names_the_tag_and_turns_a_pre_release_dash_into_a_tilde(tag, deb):
    assert ci_plan.deb_version(tag) == deb


def test_a_pre_release_package_sorts_before_its_release_and_after_the_one_before_it():
    order = [ci_plan.deb_version(t) for t in ("v0.1.2", "v0.2.0-alpha.1", "v0.2.0-beta.1", "v0.2.0-beta.2", "v0.2.0-rc.1", "v0.2.0-rc.2", "v0.2.0", "v0.2.1-beta.1", "v0.2.1")]
    for older, newer in zip(order, order[1:]):
        assert dpkg_compare(older, newer) < 0 < dpkg_compare(newer, older), f"{older} must sort before {newer}"


def test_the_plain_dash_would_have_been_wrong_and_this_is_why_the_helper_exists():
    assert dpkg_compare("0.2.0-beta.1", "0.2.0") > 0, "a hyphen makes the beta NEWER than the release: apt would never upgrade from it"
    assert dpkg_compare("0.2.0+beta.1", "0.2.0") > 0


def test_a_tag_that_is_not_a_release_tag_gets_no_package_version():
    for bad in ("0.2.0", "v0.2", "v0.2.0-final", "v0.2.0-rc1", ""):
        with pytest.raises(SystemExit, match="not a release tag"):
            ci_plan.deb_version(bad)


def test_the_command_line_prints_the_debian_version_for_the_release_job():
    ok = subprocess.run([sys.executable, str(ROOT / "tools" / "ci_plan.py"), "--deb-version", "v0.2.0-beta.1"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert ok.returncode == 0 and ok.stdout.strip() == "0.2.0~beta.1"
    bad = subprocess.run([sys.executable, str(ROOT / "tools" / "ci_plan.py"), "--deb-version", "main"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert bad.returncode != 0 and "not a release tag" in bad.stderr
    assert subprocess.run([sys.executable, str(ROOT / "tools" / "ci_plan.py"), "--deb-version"], capture_output=True, text=True, encoding="utf-8", timeout=30).returncode != 0


def test_help_lists_what_the_command_line_understands_and_does_not_plan_a_run():
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "ci_plan.py"), "--help"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0 and "--check-tag" in out.stdout and "--deb-version" in out.stdout
    assert "test_matrix" not in out.stdout, "--help must not run the planner"
