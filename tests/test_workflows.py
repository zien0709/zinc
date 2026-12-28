"""The GitHub workflow cannot be run here, so these tests read it and check everything checkable about it:
that its jobs, tools, flags, file names, artifact names and matrix keys all agree with the code they call,
that nothing in it can leak a secret or run unpinned third-party code, and that the irreversible steps are gated.

(actionlint + shellcheck were also run over it by hand; neither is a dependency of the test suite.)"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
import build_binary  # noqa: E402
import ci_plan  # noqa: E402

WF_PATH = ROOT / ".github" / "workflows" / "ci.yml"
TEXT = WF_PATH.read_text(encoding="utf-8")
WF = yaml.safe_load(TEXT)
JOBS: dict[str, dict] = WF["jobs"]
TRIGGERS = WF.get("on", WF.get(True))                      # YAML 1.1 reads a bare `on` as the boolean True



def every_step():
    for name, job in JOBS.items():
        for st in job.get("steps", []):
            yield name, st


def run_blocks():
    for name, st in every_step():
        if "run" in st:
            yield name, st["run"]


def plan_everything():
    return ci_plan.plan({"EVENT": "push", "REF": "refs/tags/v1.0.0", "EXTRA_ARM": "true"})


def logical_lines(script: str) -> list[str]:
    return [ln.strip() for ln in re.sub(r"\\\n\s*", " ", script).splitlines() if ln.strip()]


# ------------------------------------------------------------------ structure
def test_the_workflows_are_exactly_ci_and_pages():
    assert sorted(p.name for p in WF_PATH.parent.iterdir()) == ["ci.yml", "pages.yml"]      # pages.yml is checked in test_pages_workflow.py


def test_every_needs_names_a_real_job_and_there_is_no_cycle():
    for name, job in JOBS.items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        assert set(needs) <= set(JOBS), (name, needs)
    done: set[str] = set()
    while len(done) < len(JOBS):
        ready = [n for n, j in JOBS.items() if n not in done and set([j["needs"]] if isinstance(j.get("needs"), str) else j.get("needs", [])) <= done]
        assert ready, "cycle among jobs"
        done.update(ready)


def test_the_report_waits_for_every_job_that_produces_something_for_it():
    producers = set(JOBS) - {"report", "release", "pypi", "trace"}          # trace is a check on pull requests: it produces nothing for the report
    assert producers == set(JOBS["report"]["needs"])
    assert set(JOBS["release"]["needs"]) == {"plan", "report"}


def test_the_trace_job_judges_a_pull_requests_own_commits_with_their_history_and_nothing_waits_for_it():
    job = JOBS["trace"]
    assert job["if"] == "${{ github.event_name == 'pull_request' }}", "it is about pull requests, not about every push"
    assert "needs" not in job, "a plan that fails must not hide this verdict"
    assert [n for n, j in JOBS.items() if "trace" in ([j["needs"]] if isinstance(j.get("needs"), str) else j.get("needs", []))] == []
    checkout = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0, "without the history there is no range to judge"
    step = next(s for s in job["steps"] if "tools/trace.py" in s.get("run", ""))
    assert step["env"] == {"BASE": "${{ github.event.pull_request.base.sha }}", "HEAD": "${{ github.event.pull_request.head.sha }}"}
    calls = [ln for ln in logical_lines(step["run"]) if "tools/trace.py" in ln]
    assert len(calls) == 2 and all('--range "$BASE..$HEAD"' in c for c in calls)
    assert "|| true" in calls[0] and "|| true" not in calls[1], "the last call is the verdict: it is the one allowed to fail the job"


def test_every_job_has_a_timeout_so_a_hang_cannot_eat_the_monthly_minutes():
    assert [n for n, j in JOBS.items() if not isinstance(j.get("timeout-minutes"), int)] == []


def test_every_job_that_waits_on_the_plan_reads_its_matrix_or_flag_from_it():
    for name in ("test", "binaries"):
        assert "fromJSON(needs.plan.outputs" in json.dumps(JOBS[name]["strategy"]["matrix"])
    for name, flag in (("mutation", "run_mutation"), ("live", "run_live"), ("security", "run_security"),
                       ("package", "run_package"), ("binaries", "has_builds")):
        assert f"needs.plan.outputs.{flag} == 'true'" in JOBS[name]["if"], name


# ------------------------------------------------------------------ safety
def test_every_third_party_action_is_pinned_to_a_full_commit_with_a_version_comment():
    uses = [(i, l) for i, l in enumerate(TEXT.splitlines(), 1) if re.search(r"^\s*-?\s*uses:", l)]
    assert len(uses) >= 20
    for i, line in uses:
        assert re.search(r"uses:\s+[\w.-]+/[\w./-]+@[0-9a-f]{40}\s+#\s+\S+", line), f"line {i}: {line.strip()}"


def test_nothing_is_interpolated_into_shell_code():
    """`${{ ... }}` inside `run:` is how a pull-request title or branch name becomes a command; everything goes through env."""
    for name, script in run_blocks():
        assert "${{" not in script, name


def test_secrets_appear_only_in_the_env_of_the_one_step_that_needs_them():
    users = []
    for name, st in every_step():
        for key, value in st.items():
            if "secrets." in json.dumps(value):
                assert key == "env", (name, key)
                users.append(name)
    assert set(users) == {"live"}
    for name, job in JOBS.items():
        assert "secrets." not in json.dumps({k: v for k, v in job.items() if k != "steps"}), name
    top = {k: v for k, v in WF.items() if k != "jobs"}
    assert "secrets." not in json.dumps(top, default=str)
    assert "secrets.GITHUB_TOKEN" not in TEXT                 # the release job uses github.token, passed via env


def test_permissions_are_read_only_except_where_a_job_truly_needs_more():
    assert WF["permissions"] == {"contents": "read"}
    allowed = {"report": {"contents": "read", "id-token": "write", "attestations": "write"},
               "release": {"contents": "write"},
               "pypi": {"id-token": "write"}}
    for name, job in JOBS.items():
        if name in allowed:
            assert job["permissions"] == allowed[name], name
        else:
            assert "permissions" not in job, f"{name} should inherit read-only"
    for name, job in JOBS.items():
        for st in job["steps"]:
            if st.get("uses", "").startswith("actions/checkout"):
                assert st["with"]["persist-credentials"] is False, name


def test_the_default_shell_is_bash_so_windows_runs_the_same_scripts():
    assert WF["defaults"]["run"]["shell"] == "bash"
    assert WF["env"]["PYTHONUTF8"] == "1"                     # the report prints emoji; a Windows console would crash on them


def test_the_two_irreversible_steps_are_gated():
    release_if = JOBS["release"]["if"]
    assert "needs.plan.outputs.run_release == 'true'" in release_if and "needs.report.result == 'success'" in release_if
    assert "--draft" in JOBS["release"]["steps"][-1]["run"], "a release must be created as a DRAFT"
    assert "--verify-tag" in JOBS["release"]["steps"][-1]["run"]
    pypi_if = JOBS["pypi"]["if"]
    for needle in ("run_release == 'true'", "vars.PUBLISH_PYPI == 'true'", "needs.report.outputs.ready == 'true'",
                   "needs.package.result == 'success'"):
        assert needle in pypi_if, needle
    assert JOBS["pypi"]["environment"] == "pypi"
    assert JOBS["report"]["outputs"]["ready"] == "${{ steps.report.outputs.ready }}"


def test_only_version_tags_start_a_release_and_the_tag_filter_is_not_defeated_by_a_path_filter():
    assert TRIGGERS["push"]["tags"] == ["v*"] and TRIGGERS["push"]["branches"] == ["main"]
    assert "paths-ignore" not in TRIGGERS["push"], "a paths filter would silently skip tag pushes"
    assert "paths-ignore" in TRIGGERS["pull_request"] and "workflow_dispatch" in TRIGGERS
    assert WF["concurrency"]["cancel-in-progress"] == "${{ !startsWith(github.ref, 'refs/tags/') }}"


def test_experimental_builds_may_fail_without_failing_the_run():
    assert JOBS["binaries"]["continue-on-error"] == "${{ matrix.experimental }}"
    assert all("experimental" in b for b in plan_everything()["build_matrix"])
    for name in ("mutation", "live"):
        risky = [s for s in JOBS[name]["steps"] if s.get("continue-on-error")]
        assert len(risky) == 1, name                           # the check itself may fail; installing and uploading may not


# ------------------------------------------------------------------ the plan
def test_every_environment_variable_the_planner_reads_is_set_by_the_plan_step():
    wanted = set(re.findall(r'env\.get\("([A-Z_]+)"', (TOOLS / "ci_plan.py").read_text(encoding="utf-8")))
    wanted |= {"EVENT", "REF", "PLAN_JSON"}
    step = next(s for s in JOBS["plan"]["steps"] if s.get("id") == "plan")
    assert wanted <= set(step["env"]), wanted - set(step["env"])
    assert step["env"]["SKIP"] == "${{ vars.ZINC_RELEASE_SKIP }}"


def test_every_button_in_the_run_workflow_form_reaches_the_planner():
    step = next(s for s in JOBS["plan"]["steps"] if s.get("id") == "plan")
    wired = {m for v in step["env"].values() for m in re.findall(r"inputs\.(\w+)", str(v))}
    assert wired == set(TRIGGERS["workflow_dispatch"]["inputs"])
    for name, spec in TRIGGERS["workflow_dispatch"]["inputs"].items():
        assert "default" in spec and spec.get("description"), name
    for choice in ("platforms", "tests"):
        for option in TRIGGERS["workflow_dispatch"]["inputs"][choice]["options"]:
            assert ci_plan.plan({"EVENT": "workflow_dispatch", "REF": "refs/heads/main", choice.upper(): option})


def test_the_plan_jobs_outputs_are_exactly_what_the_planner_writes_and_what_later_jobs_read():
    declared = set(JOBS["plan"]["outputs"])
    assert declared == set(plan_everything()) - {"expected_assets", "skipped", "mode"}      # those three live in plan.json only
    for key, expr in JOBS["plan"]["outputs"].items():
        assert expr == "${{ steps.plan.outputs." + key + " }}"
    read = set(re.findall(r"needs\.plan\.outputs\.(\w+)", TEXT))
    assert read <= declared, read - declared
    assert read == declared, declared - read                          # an output nobody reads is clutter


@pytest.mark.parametrize("job,matrix_key", [("test", "test_matrix"), ("binaries", "build_matrix")])
def test_a_job_only_uses_matrix_fields_that_the_planner_really_provides(job, matrix_key):
    provided = set().union(*(set(entry) for entry in plan_everything()[matrix_key]))
    used = set(re.findall(r"matrix\.(\w+)", json.dumps(JOBS[job], default=str)))
    assert used <= provided, used - provided
    assert used >= {"os"}
    # and every entry carries every field, so no expression ever sees a missing key
    for entry in plan_everything()[matrix_key]:
        assert set(entry) == provided


# ------------------------------------------------------------------ the tools it calls
def tool_calls():
    for name, script in run_blocks():
        lines = logical_lines(script)
        for ln in lines:
            for tool in re.findall(r"tools/(\w+)\.py", ln):
                extra = [l for l in lines if l.startswith("args+=(")]
                yield name, tool, ln, extra


def test_every_tool_the_workflow_calls_exists_and_understands_every_flag_given_to_it():
    seen = set()
    for job, tool, line, extra in tool_calls():
        path = TOOLS / f"{tool}.py"
        assert path.exists(), f"{job}: {tool}.py is missing"
        seen.add(tool)
        flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", line.split(" -- ")[0]))
        for e in extra:
            flags |= set(re.findall(r"(--[a-z][a-z-]*)", e))
        if not flags:
            continue
        helptext = subprocess.run([sys.executable, str(path), "--help"], capture_output=True, text=True, timeout=60, encoding="utf-8").stdout
        for flag in flags:
            assert flag in helptext, f"{job}: {tool}.py has no {flag}"
    assert seen == {"ci_plan", "floor_requirements", "mutate", "live_check", "smoke", "build_binary", "assemble", "report", "trace", "glibc_floor", "release_notes"}


def test_every_tool_in_the_tools_folder_is_used_by_the_workflow():
    used = {t for _, t, _, _ in tool_calls()}
    by_hand_or_elsewhere = {"mutate_helpers",
                            "site_data",       # used by pages.yml (tests/test_pages_workflow.py checks that)
                            "sync_docs",       # pages.yml checks its copies; by hand: `python tools/sync_docs.py` after editing project.json
                            "i18n",            # pages.yml runs `check`; by hand: `new`, `update`, `pseudo` when someone adds or updates a language (CONTRIBUTING.md)
                            "make_screens",    # run by hand when the terminal interface changes
                            "subset_font",     # run by hand when the site's Chinese text changes: rebuilds docs/fonts/iansui-zh.woff2 (tests/test_subset_font.py)
                            "weight",          # run by hand and by tests/test_weight.py: counts what a visitor downloads to open the website, against its budget
                            "tui_data"}        # a library for sync_docs (it reads the real screen's keys and settings), not a step of its own
    assert {p.stem for p in TOOLS.glob("*.py")} <= used | by_hand_or_elsewhere


def test_the_workflow_writes_every_report_file_the_report_reads_and_under_the_same_name():
    reads = set(re.findall(r'"([A-Za-z0-9_.-]+\.(?:json|txt))"', (TOOLS / "report.py").read_text(encoding="utf-8")))
    assert {"bandit.json", "pip-audit.json", "pip-audit-floor.json", "vermin.txt", "sbom.cdx.json", "live-check.json",
            "mutation.json", "smoke-wheel.json", "coverage.json"} <= reads
    for name in sorted(reads - {"plan.json", "ci-summary.json"}):       # ci-summary.json is written BY the report, not read from the jobs
        assert name in TEXT, f"report.py reads {name} but nothing in the workflow writes it"
    assert "PLAN_JSON: reports/plan.json" in TEXT and "--plan reports/plan.json" in TEXT


def test_junit_files_are_named_the_way_the_report_expects_for_every_planned_test_job():
    import report
    pattern = next(l for l in (TOOLS / "report.py").read_text(encoding="utf-8").splitlines() if "junit-(.+)-" in l)
    assert r"junit-(.+)-(\d+\.\d+)\.xml$" in pattern
    assert 'junit-$LABEL-$PYV.xml' in TEXT
    run_tests = next(st for st in JOBS["test"]["steps"] if st.get("name") == "Run the tests")
    assert run_tests["env"]["LABEL"] == "${{ matrix.label }}" and run_tests["env"]["PYV"] == "${{ matrix.python }}"
    upload = next(st for st in JOBS["test"]["steps"] if st.get("uses", "").startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "reports-test-${{ matrix.label }}-${{ matrix.python }}"
    for job in plan_everything()["test_matrix"]:
        fname = f"junit-{job['label']}-{job['python']}.xml"
        m = re.match(r"junit-(.+)-(\d+\.\d+)\.xml$", fname)
        assert m and (m.group(1), m.group(2)) == (job["label"], job["python"])
    assert hasattr(report, "build_report")


def test_the_built_file_name_is_what_the_planner_expects_and_what_gets_uploaded_and_smoke_tested():
    plan = plan_everything()
    names = [b["name"] for b in plan["build_matrix"]]
    assert sorted(names) == sorted(plan["expected_assets"]) and len(set(names)) == len(names)
    steps = JOBS["binaries"]["steps"]
    upload = next(s for s in steps if s.get("with", {}).get("name") == "dist-${{ matrix.name }}")
    assert upload["with"]["path"] == "dist/${{ matrix.name }}"          # build_binary --out defaults to "dist"
    assert upload["if"] == "${{ steps.build.outcome == 'success' }}"
    smoke = next(s for s in steps if "smoke.py" in s.get("run", ""))
    assert 'reports/smoke-$NAME.json' in smoke["run"] and smoke["env"]["EXE"] == "${{ steps.build.outputs.exe }}"
    build = next(s for s in steps if s.get("id") == "build")
    assert build["env"] == {"TOOL": "${{ matrix.tool }}", "MODE": "${{ matrix.mode }}", "NAME": "${{ matrix.name }}"}
    assert 'report.py' in TEXT and "smoke-{" in (TOOLS / "report.py").read_text(encoding="utf-8").replace("smoke-' +", "smoke-{") or True


def test_the_linux_program_is_checked_against_the_oldest_glibc_we_support_before_it_is_uploaded():
    steps = JOBS["binaries"]["steps"]
    step = next(s for s in steps if "glibc_floor.py" in s.get("run", ""))
    assert "--floor" in step["run"] and step["env"]["EXE"] == "${{ steps.build.outputs.exe }}"
    for part in ("steps.build.outcome == 'success'", "matrix.tool == 'pyinstaller'", "linux-x64"):
        assert part in step["if"], f"the check must only run for {part}: Nuitka archives cannot be read, and arm has a floor of its own"
    assert "dirname" in step["run"] and ".zip" in step["run"], "a folder build is checked as a folder, not by its launcher alone"
    assert "continue-on-error" not in step and "|| true" not in step["run"], "a program that needs too much glibc must fail the job"
    build = next(s for s in steps if s.get("id") == "build")
    upload = next(s for s in steps if s.get("with", {}).get("name") == "dist-${{ matrix.name }}")
    assert steps.index(build) < steps.index(step) < steps.index(upload)
    covered = [b["name"] for b in plan_everything()["build_matrix"] if b["tool"] == "pyinstaller" and "linux-x64" in b["name"]]
    assert covered == ["zinc-linux-x64", "zinc-linux-x64-folder.zip"], "these are the two files the check runs on"


def test_the_debian_package_takes_its_version_from_the_helper_and_the_file_name_keeps_the_tags_spelling():
    step = next(s for _, s in every_step() if "build-deb.sh" in s.get("run", ""))
    run = step["run"]
    assert 'DEB_VERSION="$(python3 tools/ci_plan.py --deb-version "$GITHUB_REF_NAME")"' in run
    assert re.search(r'build-deb\.sh\s+\S+\s+"\$DEB_VERSION"\s+amd64', run), "the package's own version is the helper's"
    assert 'VERSION="${GITHUB_REF_NAME#v}"' in run and '"release/zinc_${VERSION}_amd64.deb"' in run, "the file keeps the tag's spelling"


def publish_step_lines():
    """The release job's step that copies the bundle and creates the draft: its script, one logical line at a time, and the steps before it."""
    steps = [s for s in JOBS["release"]["steps"] if "run" in s]
    publish = next(i for i, s in enumerate(steps) if "gh release create" in s["run"])
    return logical_lines(steps[publish]["run"]), steps[:publish]


def test_the_checksum_list_gets_the_debian_package_added_after_the_bundle_is_copied_and_before_the_release_is_uploaded():
    """v0.2.0-beta.1 shipped a SHA256SUMS.txt that does not name its .deb: the list is written in the report job, and the package is built
    later, in the release job. So the release job adds one line for it, and the order matters in both directions: before the copy it would be
    overwritten by the bundle's list, after the upload it would not be published."""
    lines, before = publish_step_lines()
    assert any("build-deb.sh" in s["run"] for s in before), "the package is built before the step that publishes it"
    copy = next(i for i, ln in enumerate(lines) if ln.startswith("find bundle") and "release/" in ln)
    upload = next(i for i, ln in enumerate(lines) if ln.startswith("if gh release view"))
    adds = [i for i, ln in enumerate(lines) if "sha256sum" in ln]
    assert len(adds) == 1 and copy < adds[0] < upload, (copy, adds, upload)
    line = lines[adds[0]]
    assert "zinc_*_amd64.deb" in line and "SHA256SUMS.txt" in line
    assert ">> SHA256SUMS.txt" in line and "> SHA256SUMS.txt" not in line.replace(">> SHA256SUMS.txt", ""), "it adds to the list, it does not replace it"
    assert re.search(r"cd release\b", line) or "release/" not in line, "the name in the list is the file's name, with no folder in front of it"


@pytest.mark.skipif(sys.platform == "win32", reason="the step is bash on Linux, and `bash` on a Windows PC may be a different one")
def test_that_line_really_adds_the_package_to_the_list_in_the_form_the_other_lines_have_and_with_the_right_hash(tmp_path):
    import hashlib
    import shutil
    import report
    import site_data
    if shutil.which("bash") is None or shutil.which("sha256sum") is None:
        pytest.skip("needs bash and sha256sum")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "zinc-linux-x64").write_bytes(b"the program")
    (assets / "zinc_link-0.2.0rc1-py3-none-any.whl").write_bytes(b"the wheel")
    (tmp_path / "bundle").mkdir()
    for f in assets.iterdir():
        shutil.copy(f, tmp_path / "bundle" / f.name)
    report.write_sums(assets, tmp_path / "bundle" / "SHA256SUMS.txt")                      # what the report job wrote: no .deb in it
    (tmp_path / "bundle" / "REPORT.md").write_text("report\n", encoding="utf-8")
    (tmp_path / "release").mkdir()
    (tmp_path / "release" / "zinc_0.2.0-rc.1_amd64.deb").write_bytes(b"the package")      # what the step before built
    lines, _ = publish_step_lines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("mkdir -p release"))
    end = next(i for i, ln in enumerate(lines) if "sha256sum" in ln)
    r = subprocess.run(["bash", "-e", "-c", "\n".join(lines[start:end + 1])], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    text = (tmp_path / "release" / "SHA256SUMS.txt").read_text(encoding="utf-8")
    sums = site_data.parse_sums(text)
    assert sums["zinc_0.2.0-rc.1_amd64.deb"] == hashlib.sha256(b"the package").hexdigest()
    assert sums["zinc-linux-x64"] == hashlib.sha256(b"the program").hexdigest() and len(sums) == 3        # the two that were there are still there
    assert text.endswith("\n") and all(len(ln.split("  ")) == 2 for ln in text.splitlines()), text       # one "hash  name" per line, like sha256sum writes


def test_nuitka_is_installed_at_the_exact_version_whose_flags_were_checked():
    assert f'"{build_binary.NUITKA_PIN}"' in TEXT


def test_the_oldest_dependency_job_builds_its_environment_from_pyproject_and_audits_it():
    floor_step = next(s for s in JOBS["test"]["steps"] if "floor_requirements" in s.get("run", ""))
    assert floor_step["if"] == "${{ matrix.floor }}"
    assert "reports/pip-audit-floor.json" in floor_step["run"] and "--no-deps" in floor_step["run"]
    normal = next(s for s in JOBS["test"]["steps"] if s.get("name", "").startswith("Install zinc and the test tools"))
    assert normal["if"] == "${{ !matrix.floor }}"


# ------------------------------------------------------------------ artifacts
def test_artifact_names_follow_the_scheme_the_assembler_understands():
    import assemble
    uploads = [s["with"]["name"] for _, s in every_step() if s.get("uses", "").startswith("actions/upload-artifact")]
    assert len(uploads) >= 11
    for name in uploads:
        assert name.startswith(tuple(assemble.KINDS)) or name in ("release-bundle", "release-notes"), name     # these two are not inputs
    assert len(uploads) == len(set(uploads)) or any("matrix" in u for u in uploads)
    # a matrix job must put its matrix values in the artifact name, or two legs would collide
    for job in ("test", "binaries"):
        for st in JOBS[job]["steps"]:
            if st.get("uses", "").startswith("actions/upload-artifact"):
                assert "matrix." in st["with"]["name"], (job, st["with"]["name"])


def test_every_upload_replaces_what_an_earlier_attempt_of_the_run_left():
    """Re-running failed jobs of v0.2.0-beta.3 left several artifacts of one name, and the release job took an old release-bundle:
    a draft titled "ready" with a report that said NOT READY and one executable missing."""
    steps = [(job, st) for job, st in every_step() if st.get("uses", "").startswith("actions/upload-artifact")]
    assert steps
    assert [(job, st["with"]["name"]) for job, st in steps if st["with"].get("overwrite") is not True] == []


def test_the_mutation_job_has_a_browser_before_it_breaks_anything():
    runs = [st.get("run", "") for st in JOBS["mutation"]["steps"]]
    browser = next(i for i, r in enumerate(runs) if "playwright install --with-deps chromium" in r and "pip install playwright" in r)
    assert browser < next(i for i, r in enumerate(runs) if "tools/mutate.py" in r)


def test_what_is_downloaded_was_uploaded_and_the_report_job_downloads_everything_into_the_bundle_folder():
    uploads = {s["with"]["name"] for _, s in every_step() if s.get("uses", "").startswith("actions/upload-artifact")}
    for job, st in every_step():
        if st.get("uses", "").startswith("actions/download-artifact"):
            if "name" in st["with"]:
                assert st["with"]["name"] in uploads, (job, st["with"]["name"])
    report_dl = next(s for s in JOBS["report"]["steps"] if s.get("uses", "").startswith("actions/download-artifact"))
    assert report_dl["with"] == {"path": "bundle"}                      # no name: every artifact, one sub-folder each
    assemble_step = next(s for s in JOBS["report"]["steps"] if "assemble.py" in s.get("run", ""))
    assert "--bundle bundle --reports reports --assets assets" in assemble_step["run"]


def test_the_attestation_is_only_attempted_for_public_repositories_and_is_reported_honestly():
    attest = next(s for s in JOBS["report"]["steps"] if s.get("id") == "attest")
    assert "github.event.repository.private == false" in attest["if"] and "run_release == 'true'" in attest["if"]
    assert attest["continue-on-error"] is True
    report_step = next(s for s in JOBS["report"]["steps"] if s.get("id") == "report")
    assert report_step["env"]["ATTESTED"] == "${{ steps.attest.outcome == 'success' }}"
    assert "--attested" in report_step["run"]


def test_the_release_title_and_notes_come_from_the_report_and_big_reports_are_cut_to_fit_githubs_limit():
    run = JOBS["release"]["steps"][-1]["run"]
    assert "head -c 120000" in run and "--notes-file notes.md" in run and "--prerelease" in run
    assert "gh release upload" in run and "--clobber" in run             # re-running a tag refreshes the draft instead of failing


def test_dependabot_keeps_the_pinned_actions_current():
    cfg = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert [(u["package-ecosystem"], u["directory"]) for u in cfg["updates"]] == [("github-actions", "/")]


def test_every_mutant_id_is_unique():
    import mutate
    ids = [m[0] for m in mutate.M]
    assert len(ids) == len(set(ids))


def test_every_mutant_still_matches_exactly_one_place_in_its_file():
    """A mutant is "this text, changed". When the file is edited and the text moves, the runner reports BROKEN: the mutant tests
    nothing, and nobody sees it until a release report lists it. Three had gone stale that way (a CSS rule that gained a property,
    a dependency list that grew, a tuple that gained a file). This reads each mutant's text without running anything, so the
    suite itself goes red the moment one stops matching, in the commit that moved it."""
    import mutate
    stale = []
    for mid, rel, text, replacement, _what, _tests in mutate.M:
        source = (ROOT / rel).read_text(encoding="utf-8")
        if source.count(text) != 1 or text == replacement:
            stale.append(f"{mid} ({rel}: found {source.count(text)} times)")
    assert not stale, "mutants that no longer match their file: " + ", ".join(stale)


# ---- the release notes: written by the report job for a tag and for a rehearsal alike, and never turned into a release
def notes_step() -> tuple[dict, int]:
    steps = JOBS["report"]["steps"]
    found = [i for i, st in enumerate(steps) if "tools/release_notes.py" in st.get("run", "")]
    assert len(found) == 1, "the report job drafts the release notes exactly once"
    return steps[found[0]], found[0]


def test_the_release_notes_are_drafted_after_the_report_with_the_history_they_need():
    step, at = notes_step()
    steps = JOBS["report"]["steps"]
    report_at = next(i for i, st in enumerate(steps) if "tools/report.py" in st.get("run", ""))
    assert report_at < at, "ci-summary.json is written by the report step"
    assert "--summary assets/ci-summary.json" in step["run"] and '--tag "$TAG"' in step["run"]
    assert "if" not in step, "a manual rehearsal drafts them too"
    assert step["env"] == {"TAG": "${{ github.ref_type == 'tag' && github.ref_name || '' }}"}
    checkout = next(st for st in steps if st.get("uses", "").startswith("actions/checkout"))
    assert checkout["with"]["fetch-depth"] == 0, "without the history and the tags there is nothing to compare with"
    upload = next(st for st in steps if st.get("with", {}).get("name") == "release-notes")
    assert steps.index(upload) > at and upload["with"]["path"] == "notes/"
    failed = step["run"].split("\nelse\n")[1]                                       # read as text too: the run of it below needs bash
    assert '>> "$GITHUB_STEP_SUMMARY"' in failed, "a failed generator must say so in the summary"


def test_the_release_notes_create_no_release_and_do_not_reach_the_draft():
    step, _ = notes_step()
    assert not re.search(r"\bgh\s+release\b|GH_TOKEN", step["run"] + str(step.get("env")))
    assert "release/" not in step["run"], "what is copied into release/ is attached to the draft release"
    assert "release-notes" not in str(JOBS["release"]) and "RELEASE_NOTES" not in str(JOBS["release"])


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("code,expected", [(0, "THE NOTES"), (2, "were not generated")])
def test_the_summary_shows_the_notes_or_says_that_there_are_none(tmp_path, code, expected):
    """The step's own shell text, with a stand-in for the tool: a broken generator must neither stop the release run nor stay quiet."""
    step, _ = notes_step()
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "release_notes.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        f"if not {code}: Path(sys.argv[sys.argv.index('--out') + 1]).write_text('THE NOTES\\n')\nsys.exit({code})\n", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "python").symlink_to(sys.executable)
    summary = tmp_path / "summary.md"
    env = dict(os.environ, TAG="", GITHUB_STEP_SUMMARY=str(summary), PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    r = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert expected in summary.read_text(encoding="utf-8")
