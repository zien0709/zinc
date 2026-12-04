"""The website's workflow (.github/workflows/pages.yml) cannot be run here, so these tests read it and check what is checkable:
it only publishes after the tests pass, a release does not try to deploy from a tag, nothing runs unpinned, permissions are
minimal, and every file and flag it names exists. (actionlint + shellcheck were also run over it by hand.)"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / ".github" / "workflows" / "pages.yml"
TEXT = PATH.read_text(encoding="utf-8")
WF = yaml.safe_load(TEXT)
JOBS = WF["jobs"]
ON = WF.get("on", WF.get(True))


def steps(job):
    return JOBS[job]["steps"]


def runs(job):
    return [s["run"] for s in steps(job) if "run" in s]


def test_it_starts_on_the_events_a_site_needs():
    assert set(ON) == {"push", "release", "schedule", "workflow_dispatch"}
    assert ON["push"]["branches"] == ["main"]
    assert {"docs/**", "tools/site_data.py", ".github/workflows/pages.yml"} <= set(ON["push"]["paths"])
    assert ON["release"]["types"] == ["published"], "a draft release must not rebuild the site"
    assert len(ON["schedule"]) == 1 and re.fullmatch(r"\d+ \d+ \* \* [0-6]", ON["schedule"][0]["cron"]), "once a week, not more"


def test_every_path_the_trigger_watches_matches_something_in_the_repository():
    """A typo in a watched path means the site silently stops rebuilding when that file changes."""
    for pattern in ON["push"]["paths"]:
        assert list(ROOT.glob(pattern)), f"nothing matches {pattern}"


def test_nothing_is_granted_by_default_and_each_job_gets_the_least_it_needs():
    assert WF["permissions"] == {}
    assert JOBS["relay"]["permissions"] == {"actions": "write"}
    assert JOBS["build"]["permissions"] == {"contents": "read"}
    assert JOBS["deploy"]["permissions"] == {"pages": "write", "id-token": "write"}


def test_a_release_only_asks_main_to_rebuild_it_never_deploys_from_the_tag():
    """The github-pages environment accepts deployments from the default branch only; a release run belongs to the tag."""
    assert "github.event_name == 'release'" in JOBS["relay"]["if"]
    assert "github.event_name != 'release'" in JOBS["build"]["if"]
    assert "needs" not in JOBS["relay"] and JOBS["deploy"]["needs"] == "build"
    (step,) = steps("relay")
    assert step["run"] == 'gh workflow run pages.yml --ref "$DEFAULT_BRANCH"'
    assert step["env"]["DEFAULT_BRANCH"] == "${{ github.event.repository.default_branch }}"
    assert (ROOT / ".github" / "workflows" / "pages.yml").is_file()
    assert "uses" not in step and not [s for s in steps("relay") if "uses" in s], "the relay runs no third-party code"


def test_only_one_run_publishes_at_a_time_and_none_is_cancelled_midway():
    assert WF["concurrency"] == {"group": "pages", "cancel-in-progress": False}


def test_publishing_needs_the_build_and_uses_the_pages_environment():
    deploy = JOBS["deploy"]
    assert deploy["environment"]["name"] == "github-pages"
    assert deploy["environment"]["url"] == "${{ steps.deployment.outputs.page_url }}"
    (step,) = deploy["steps"]
    assert step["id"] == "deployment" and step["uses"].startswith("actions/deploy-pages@")


def test_third_party_actions_are_pinned_to_a_full_commit_with_a_version_comment():
    uses = [(line.strip(), re.search(r"uses:\s*(\S+)", line)) for line in TEXT.splitlines() if "uses:" in line]
    assert len(uses) == 4
    for line, m in uses:
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", m.group(1)), line
        assert re.search(r"#\s*v\d+", line), f"missing the version comment: {line}"
    assert {m.group(1).split("@")[0] for _, m in uses} == {"actions/checkout", "actions/setup-python", "actions/upload-pages-artifact",
                                                           "actions/deploy-pages"}


def test_the_pinned_commits_match_the_ones_the_release_workflow_already_uses():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for action in ("actions/checkout", "actions/setup-python"):
        mine = re.search(rf"{action}@([0-9a-f]{{40}})", TEXT).group(1)
        assert f"{action}@{mine}" in ci, f"{action} is pinned to a different commit than ci.yml"


def test_no_expression_is_pasted_into_a_shell_script():
    """`${{ }}` inside a `run:` block is how workflow injection happens; values travel through env: instead."""
    for job in JOBS:
        for block in runs(job):
            assert "${{" not in block, block


def test_the_build_checks_then_tests_then_fetches_then_uploads_in_that_order():
    labels = [s.get("name") or s.get("uses", "").split("@")[0] for s in steps("build")]
    assert labels == ["actions/checkout", "actions/setup-python", "Check the install channels file", "Check the copied feature list is in step",
                      "Check the translations", "Test the site", "Test the site in a real browser", "Fetch release, checksums, PyPI version and probes",
                      "actions/upload-pages-artifact"]
    assert steps("build")[0]["with"] == {"persist-credentials": False}
    assert steps("build")[-1]["with"] == {"path": "docs"}


def test_the_tests_run_before_the_data_is_fetched_so_they_see_the_committed_files():
    check, sync, translations, test, _browser, fetch = (s for s in steps("build") if "run" in s)
    assert check["run"] == "python tools/site_data.py --check"
    assert sync["run"] == "python tools/sync_docs.py --check"
    assert translations["run"] == "python tools/i18n.py check", "a broken translation file keeps the live site as it is"
    for f in re.findall(r"tests/[\w]+\.py", test["run"]):
        assert (ROOT / f).is_file(), f
    assert {"tests/test_site.py", "tests/test_site_data.py", "tests/test_sync_docs.py", "tests/test_i18n.py", "tests/test_pages_workflow.py"} <= set(re.findall(r"tests/\w+\.py", test["run"]))
    assert fetch["run"] == "python tools/site_data.py --out docs/data/site.json"


def test_the_token_reaches_only_the_step_that_fetches():
    holders = [s["name"] for j in JOBS for s in steps(j) if "token" in str(s.get("env", {})).lower() or "secrets." in str(s)]
    assert holders == ["Fetch release, checksums, PyPI version and probes"] or holders == ["Start the Pages workflow on the default branch",
                                                                                           "Fetch release, checksums, PyPI version and probes"]
    fetch = next(s for s in steps("build") if s.get("name", "").startswith("Fetch"))
    assert fetch["env"] == {"GITHUB_TOKEN": "${{ github.token }}", "GITHUB_REPOSITORY": "${{ github.repository }}"}
    assert "secrets." not in TEXT, "this workflow needs no secrets of its own"


def test_the_flags_the_workflow_passes_exist_in_the_tool():
    """Each `python tools/X.py --flag` line is checked against X's own --help, so a flag that only another tool has does not pass."""
    seen = 0
    for line in "\n".join(runs("build")).splitlines():
        m = re.match(r"python (tools/\w+\.py)(.*)", line.strip())
        if not m:
            continue
        helptext = subprocess.run([sys.executable, str(ROOT / m.group(1)), "--help"], capture_output=True, text=True, timeout=60, encoding="utf-8").stdout
        for flag in re.findall(r"(--[a-z][a-z-]*)", m.group(2)):
            assert flag in helptext, f"{flag} is not an option of {m.group(1)}"
            seen += 1
    assert seen >= 3                      # --check twice and --out: the loop really looked at them


def test_every_job_has_a_timeout_and_runs_on_a_hosted_runner():
    for name, job in JOBS.items():
        assert isinstance(job["timeout-minutes"], int) and job["timeout-minutes"] <= 15, name
        assert job["runs-on"] == "ubuntu-latest", name


def test_the_setup_notes_in_the_file_say_how_to_turn_pages_on():
    assert "Settings -> Pages" in TEXT and "GitHub Actions" in TEXT.split("name: pages")[0]


@pytest.mark.parametrize("must", ["docs", ".github/workflows/pages.yml", "tools/site_data.py"])
def test_what_it_publishes_and_runs_is_in_the_repository(must):
    assert (ROOT / must).exists()


def test_the_browser_tests_run_in_a_real_chromium_before_anything_is_published_and_not_on_the_weekly_refresh():
    step = next(s for s in steps("build") if s.get("name") == "Test the site in a real browser")
    assert step["if"] == "${{ github.event_name != 'schedule' }}"              # the weekly run changes no code: do not spend minutes on it
    cmds = step["run"].splitlines()
    assert any(c.strip().startswith("python -m pip install") and "playwright" in c and "-e ." in c for c in cmds), "needs playwright and the program's own dependencies"
    assert any("playwright install --with-deps chromium" in c for c in cmds), "the browser itself"
    ran = set(re.findall(r"tests/\w+\.py", step["run"]))
    assert ran == {"tests/test_site_browser.py", "tests/test_i18n_browser.py", "tests/test_sim_parity.py", "tests/test_referrer_browser.py"}
    for f in ran:
        assert (ROOT / f).is_file(), f
    names = [s.get("name") for s in steps("build")]
    assert names.index("Test the site in a real browser") < names.index("Fetch release, checksums, PyPI version and probes") < len(names)
    assert "deploy" in JOBS and JOBS["deploy"]["needs"] == "build"               # so a failure here keeps the live site as it is


def test_every_test_file_the_browser_step_runs_is_also_a_reason_to_rebuild_when_it_changes():
    watched = ON["push"]["paths"]
    for f in ("tests/test_sim_parity.py", "tests/test_referrer_browser.py", "tests/sim_parity.js", "tests/site_pure.js"):
        assert f in watched, f
    assert "tests/test_site*.py" in watched                                      # test_site_browser.py is matched by this glob
    assert "tests/test_i18n*.py" in watched and "tools/i18n.py" in watched       # test_i18n.py and test_i18n_browser.py, and the tool they test
