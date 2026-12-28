"""The release tooling (tools/*.py) is code too: it gets tests, because a broken CI run costs real minutes."""
import asyncio
import functools
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import assemble              # noqa: E402
import build_binary          # noqa: E402
import ci_plan               # noqa: E402
import floor_requirements    # noqa: E402
import live_check            # noqa: E402
import mutate                # noqa: E402
import report                # noqa: E402
import smoke                 # noqa: E402

FAKE_ZINC = [sys.executable, str(ROOT / "tests" / "fake_zinc.py")]
FAKE_CF = ROOT / "tests" / "fake_cloudflared.py"


# ======================================== ci_plan ========================================
def plan(**env):
    return ci_plan.plan({k.upper(): v for k, v in env.items()})


def test_a_version_tag_turns_everything_on_whatever_the_inputs_say():
    p = plan(event="push", ref="refs/tags/v1.2.3", platforms="linux", nuitka="false", mutation="false", live="false")
    assert p["mode"] == "release" and p["run_release"] and p["run_mutation"] and p["run_live"]
    assert [j["os"] for j in p["test_matrix"]].count("ubuntu-latest") == 5            # 4 Pythons + the oldest-dependencies job
    assert {"windows-latest", "macos-latest"} <= {j["os"] for j in p["test_matrix"]}
    assert len(p["build_matrix"]) == 12 and len(set(p["expected_assets"])) == 12
    assert {b["tool"] for b in p["build_matrix"]} == {"pyinstaller", "nuitka"}


def test_only_v_tags_are_releases_and_exactly_one_test_job_measures_coverage():
    assert not plan(event="push", ref="refs/tags/nightly")["run_release"]
    assert plan(event="push", ref="refs/tags/v0")["run_release"]
    for ref in ("refs/tags/v1.0.0", "refs/heads/main"):
        jobs = plan(event="push", ref=ref)["test_matrix"]
        assert [(j["os"], j["python"]) for j in jobs if j["cov"]] == [("ubuntu-latest", "3.13")]


def test_the_oldest_dependencies_are_tested_only_on_full_runs_and_have_their_own_report_name():
    full = plan(event="push", ref="refs/tags/v1.0.0")["test_matrix"]
    floors = [j for j in full if j["floor"]]
    assert len(floors) == 1 and floors[0]["label"] == "ubuntu-floor" and not floors[0]["cov"]
    assert all(j["label"] == j["os"] and not j["floor"] for j in full if not j["floor"])
    for ref, kw in (("refs/heads/main", {}), ("refs/heads/main", {"tests": "min"})):
        assert not any(j["floor"] for j in plan(event="push", ref=ref, **kw)["test_matrix"])
    manual = plan(event="workflow_dispatch", ref="refs/heads/main", tests="full")["test_matrix"]
    assert sum(j["floor"] for j in manual) == 1


def test_the_pythons_named_in_ci_plan_are_the_ones_the_matrix_really_uses():
    """The docs quote these names (CHEAP_PYTHONS, FLOOR_PYTHON, OS_PYTHON), so each must be what the plan does, not a second opinion."""
    cheap = plan(event="push", ref="refs/heads/main")["test_matrix"]
    assert sorted(j["python"] for j in cheap if j["os"] == "ubuntu-latest") == sorted(ci_plan.CHEAP_PYTHONS)
    full = plan(event="push", ref="refs/tags/v1.0.0")["test_matrix"]
    assert sorted(j["python"] for j in full if j["os"] == "ubuntu-latest" and not j["floor"]) == sorted(ci_plan.TEST_PYTHONS)
    assert [j["python"] for j in full if j["floor"]] == [ci_plan.FLOOR_PYTHON]
    assert {j["os"]: j["python"] for j in full if j["os"] != "ubuntu-latest"} == {"windows-latest": ci_plan.OS_PYTHON,
                                                                                    "macos-latest": ci_plan.OS_PYTHON}


def test_the_plan_can_also_be_written_as_json_for_the_final_report(tmp_path, monkeypatch):
    for k in ("PLAN_JSON", "GITHUB_OUTPUT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EVENT", "push")
    tag = ci_plan.tag_for(ci_plan.read_version())              # a release run must name the package's own version (tests/test_release_tag.py)
    monkeypatch.setenv("REF", f"refs/tags/{tag}")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out.txt"))
    ci_plan.main()
    assert not (tmp_path / "plan.json").exists()
    monkeypatch.setenv("PLAN_JSON", str(tmp_path / "plan.json"))
    ci_plan.main()
    saved = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    assert saved["run_release"] is True and saved["test_matrix"] == plan(event="push", ref=f"refs/tags/{tag}")["test_matrix"]
    assert "run_release=true" in (tmp_path / "out.txt").read_text(encoding="utf-8")


def test_skip_leaves_things_out_even_on_a_release_and_a_typo_is_an_error():
    p = plan(event="push", ref="refs/tags/v1.0.0", skip="mutation, macos;nuitka")
    assert p["skipped"] == ["macos", "mutation", "nuitka"] and p["run_release"] and p["run_live"]
    assert not p["run_mutation"] and "macos-latest" not in {j["os"] for j in p["test_matrix"]}
    assert {b["tool"] for b in p["build_matrix"]} == {"pyinstaller"} and "macos-latest" not in {b["os"] for b in p["build_matrix"]}
    q = plan(event="push", ref="refs/tags/v1.0.0", skip="floor,windows,security,pyinstaller,live")
    assert not q["run_security"] and not q["run_live"] and not any(j["floor"] for j in q["test_matrix"])
    assert {j["os"] for j in q["test_matrix"]} == {"ubuntu-latest", "macos-latest"}
    assert {b["tool"] for b in q["build_matrix"]} == {"nuitka"} and {b["os"] for b in q["build_matrix"]} == {"ubuntu-22.04", "macos-latest"}
    with pytest.raises(SystemExit, match="mutatoin"):
        plan(event="push", ref="refs/tags/v1.0.0", skip="mutatoin")
    assert plan(event="push", ref="refs/heads/main", skip="")["skipped"] == []


def test_security_scans_and_the_package_check_run_on_releases_and_manual_runs_but_not_on_every_push():
    assert [(plan(event=e, ref=r)["run_security"], plan(event=e, ref=r)["run_package"]) for e, r in (
        ("push", "refs/heads/main"), ("pull_request", "refs/pull/1/merge"), ("push", "refs/tags/v1.0.0"),
        ("workflow_dispatch", "refs/heads/main"))] == [(False, False), (False, False), (True, True), (True, True)]


def test_a_plain_push_is_cheap_and_builds_nothing():
    p = plan(event="push", ref="refs/heads/main")
    assert p["mode"] == "ci" and not p["has_builds"] and not p["run_release"] and not p["run_mutation"]
    assert [j["os"] for j in p["test_matrix"]] == ["ubuntu-latest", "ubuntu-latest"]


def test_a_manual_run_does_only_what_was_ticked():
    p = plan(event="workflow_dispatch", ref="refs/heads/main", platforms="linux+windows", tests="full", nuitka="true",
             mutation="true", live="false")
    assert p["mode"] == "manual" and not p["run_release"] and p["run_mutation"] and not p["run_live"]
    assert {b["os"] for b in p["build_matrix"]} == {"ubuntu-22.04", "windows-latest"}      # no macOS (costs 10x)
    assert len(p["build_matrix"]) == 8
    q = plan(event="workflow_dispatch", ref="refs/heads/main")                              # nothing ticked
    assert q["has_builds"] and {b["tool"] for b in q["build_matrix"]} == {"pyinstaller"} and q["run_live"]


def test_extra_arm_builds_are_marked_experimental():
    p = plan(event="workflow_dispatch", ref="refs/heads/x", extra_arm="true")
    arm = [b for b in p["build_matrix"] if b["os"] == "ubuntu-24.04-arm"]
    assert arm and all(b["experimental"] for b in arm)


@pytest.mark.parametrize("bad", [{"platforms": "beos"}, {"tests": "some"}])
def test_nonsense_choices_stop_the_run_early(bad):
    with pytest.raises(SystemExit):
        plan(event="workflow_dispatch", ref="refs/heads/x", **bad)


def test_every_planned_build_is_something_build_binary_accepts():
    p = plan(event="push", ref="refs/tags/v0.0.1")
    for b in p["build_matrix"]:
        assert b["name"].endswith(".zip") == (b["mode"] in ("onedir", "standalone"))
        assert b["name"].endswith(".exe") == (b["os"] == "windows-latest" and not b["name"].endswith(".zip"))
        build_binary.plan(b["tool"], b["mode"], Path("/w"))                    # raises SystemExit on a bad combination


def test_outputs_are_written_as_key_value_lines_with_compact_json(tmp_path):
    out = tmp_path / "gh_output"
    ci_plan.write_outputs(plan(event="push", ref="refs/tags/v1.0.0"), str(out))
    kv = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
    assert kv["run_release"] == "true" and kv["mode"] == "release"
    assert json.loads(kv["test_matrix"])[0]["python"] == "3.10" and " " not in kv["test_matrix"]


# ======================================== build_binary ========================================
def test_pyinstaller_recipe_is_the_verified_one():
    p = build_binary.plan("pyinstaller", "onefile", Path("/w"), python="py", has_maxmind=False)
    cmd = p["cmd"]
    assert cmd[:3] == ["py", "-m", "PyInstaller"] and "--onefile" in cmd
    assert cmd[cmd.index("--collect-all") + 1] == "textual" and "segno" in cmd
    assert cmd[-1].endswith(os.path.join("packaging", "entry.py")) and Path(cmd[-1]).exists()
    assert "maxminddb" not in " ".join(cmd)
    assert "maxminddb" in " ".join(build_binary.plan("pyinstaller", "onedir", Path("/w"), has_maxmind=True)["cmd"])


def test_the_launcher_imports_zinc_as_a_package_so_relative_imports_work():
    text = (ROOT / "packaging" / "entry.py").read_text(encoding="utf-8")
    assert "from zinc.__main__ import main" in text
    assert "from ." in (ROOT / "zinc" / "__main__.py").read_text(encoding="utf-8")          # that is WHY the launcher exists


def test_nuitka_recipe_uses_the_current_flag_style_and_includes_the_ui_toolkit():
    for mode in ("onefile", "standalone"):
        cmd = build_binary.plan("nuitka", mode, Path("/w"), python="py", jobs=3, has_maxmind=False)["cmd"]
        assert f"--mode={mode}" in cmd and "--onefile" not in cmd and "--standalone" not in cmd     # old style is gone
        assert {"--include-package=textual", "--include-package-data=textual", "--include-package=zinc",
                "--assume-yes-for-downloads", "--jobs=3"} <= set(cmd)
    assert build_binary.NUITKA_PIN.startswith("nuitka==")


def test_folder_builds_are_zipped_under_one_folder_keeping_the_executable_bit(tmp_path):
    folder = tmp_path / "dist"
    (folder / "lib").mkdir(parents=True)
    exe = folder / "zinc"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)
    (folder / "lib" / "x.bin").write_bytes(b"1")
    build_binary.zip_folder(folder, tmp_path / "out" / "zinc.zip")
    with zipfile.ZipFile(tmp_path / "out" / "zinc.zip") as z:
        assert sorted(z.namelist()) == ["zinc/lib/x.bin", "zinc/zinc"]
        if os.name != "nt":                    # NTFS has no executable bit, so a Windows build cannot carry one
            assert stat.S_IMODE(z.getinfo("zinc/zinc").external_attr >> 16) & 0o111


def test_names_must_agree_with_the_build_mode(tmp_path):
    for name, mode in (("zinc-x.zip", "onefile"), ("zinc-x", "onedir")):
        with pytest.raises(SystemExit):
            build_binary.main(["--tool", "pyinstaller", "--mode", mode, "--name", name, "--dry-run",
                               "--work", str(tmp_path)])


# ======================================== assemble ========================================
def put(root, rel, data=b"x"):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)


def test_artifacts_are_sorted_into_reports_and_release_assets_whatever_their_folder_depth(tmp_path):
    b = tmp_path / "bundle"
    put(b, "reports-test-a/junit-a-3.13.xml")
    put(b, "reports-test-a/reports/coverage.json")                  # nested one level deeper: still just a name
    put(b, "dist-zinc-linux-x64/zinc-linux-x64", b"BIN")
    put(b, "dist-package/zinc_link-0.1.0-py3-none-any.whl")
    put(b, "plan/plan.json")                                        # not ours: left alone, but mentioned
    got = assemble.assemble(b, tmp_path / "r", tmp_path / "a")
    assert sorted(p.name for p in (tmp_path / "r").iterdir()) == ["coverage.json", "junit-a-3.13.xml"]
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["zinc-linux-x64", "zinc_link-0.1.0-py3-none-any.whl"]
    assert (tmp_path / "a" / "zinc-linux-x64").read_bytes() == b"BIN"
    assert got["ignored"] == ["plan/plan.json"] and "plan.json" not in {p.name for p in (tmp_path / "r").iterdir()}


def test_two_different_files_with_one_name_are_an_error_but_a_duplicate_is_fine(tmp_path, capsys):
    b = tmp_path / "bundle"
    put(b, "dist-one/zinc", b"A")
    put(b, "dist-two/zinc", b"B")
    with pytest.raises(assemble.Collision, match="'zinc'"):
        assemble.assemble(b, tmp_path / "r", tmp_path / "a")
    assert assemble.main(["--bundle", str(b), "--reports", str(tmp_path / "r2"), "--assets", str(tmp_path / "a2")]) == 2
    assert "two different files" in capsys.readouterr().err
    (b / "dist-two" / "zinc").write_bytes(b"A")                    # identical now: not a conflict
    assert assemble.main(["--bundle", str(b), "--reports", str(tmp_path / "r3"), "--assets", str(tmp_path / "a3")]) == 0
    assert (tmp_path / "a3" / "zinc").read_bytes() == b"A"


def test_an_empty_or_missing_bundle_gives_empty_folders_not_a_crash(tmp_path):
    for name in ("nope", "empty"):
        (tmp_path / "empty").mkdir(exist_ok=True)
        got = assemble.assemble(tmp_path / name, tmp_path / f"r-{name}", tmp_path / f"a-{name}")
        assert got == {"reports": [], "assets": [], "ignored": []}
        assert (tmp_path / f"r-{name}").is_dir() and (tmp_path / f"a-{name}").is_dir()


# ======================================== smoke ========================================
def test_smoke_passes_a_well_behaved_program():
    r = smoke.run_steps(FAKE_ZINC)
    assert [(s["name"], s["status"]) for s in r["steps"]] == [
        ("version", "passed"), ("help-settings", "passed"), ("config-path", "passed"), ("bad-argument", "passed"),
        ("tui-start-and-quit", "passed" if sys.platform != "win32" else "skipped")], r
    assert r["ok"]


@pytest.mark.parametrize("what,failing", [("version", "version"), ("version_exit", "version"), ("tui_exit", "tui-start-and-quit"),
                                          ("help", "help-settings"), ("config", "config-path"),
                                          ("argument", "bad-argument"), ("tui_crash", "tui-start-and-quit"),
                                          ("tui_silent", "tui-start-and-quit")])
@pytest.mark.skipif(sys.platform == "win32", reason="the UI step needs a pty")
def test_smoke_notices_each_kind_of_breakage(monkeypatch, what, failing):
    monkeypatch.setenv("FAKE_ZINC_BREAK", what)
    # A program that never draws is only found out by waiting for it. The real wait (45 s) is made for a slow machine; this fake
    # starts in well under a second, so 8 s is enough here and the case no longer takes most of a minute.
    quick = [(n, functools.partial(smoke.step_tui, start_timeout=8, quit_timeout=8) if n == "tui-start-and-quit" else fn) for n, fn in smoke.STEPS]
    r = smoke.run_steps(FAKE_ZINC, steps=quick)
    assert [s["name"] for s in r["steps"] if s["status"] == "failed"] == [failing] and not r["ok"]


@pytest.mark.skipif(sys.platform == "win32", reason="the UI step needs a pty")
def test_smoke_does_not_hang_on_a_program_that_ignores_ctrl_q(monkeypatch):
    monkeypatch.setenv("FAKE_ZINC_BREAK", "tui_hang")
    with __import__("tempfile").TemporaryDirectory() as tmp:
        ok, detail = smoke.step_tui(FAKE_ZINC, {**os.environ, "XDG_CONFIG_HOME": tmp}, Path(tmp),
                                    start_timeout=3, quit_timeout=2)
    assert ok is False and "did not quit" in detail


def test_a_skipped_step_is_never_counted_as_a_pass():
    only_skipped = smoke.run_steps(FAKE_ZINC, steps=[("x", lambda *a: (None, "no pty"))])
    assert only_skipped["steps"][0]["status"] == "skipped" and only_skipped["ok"] is False
    mixed = smoke.run_steps(FAKE_ZINC, steps=[("a", lambda *a: (True, "")), ("b", lambda *a: (None, ""))])
    assert mixed["ok"] is True


def test_a_crashing_step_is_a_failing_step_not_a_crash():
    r = smoke.run_steps(FAKE_ZINC, steps=[("boom", lambda *a: 1 / 0)])
    assert r["steps"][0]["status"] == "failed" and "ZeroDivisionError" in r["steps"][0]["detail"]


@pytest.mark.skipif(sys.platform == "win32", reason="the UI step needs a pty")
def test_the_real_zinc_passes_its_own_smoke_test():
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "smoke.py"), "--", sys.executable, "-m", "zinc"],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("✅") == 5


# ======================================== live_check ========================================
def test_a_crashing_check_and_a_leaked_secret_are_both_contained():
    async def go():
        rep = live_check.Report(["hunter2-secret"])

        async def crashes():
            raise RuntimeError("could not reach https://api.example/?key=hunter2-secret")
        await rep.step("crash", crashes)
        await rep.step("fine", lambda: asyncio.sleep(0, ("passed", "all good")))
        return rep.result()
    r = asyncio.run(go())
    assert [s["status"] for s in r["steps"]] == ["failed", "passed"] and r["ok"] is False
    assert "hunter2-secret" not in json.dumps(r) and "***" in r["steps"][0]["detail"]


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shell-script stand-in for cloudflared")
def test_live_check_survives_a_cloudflared_whose_tunnels_never_answer_and_never_leaks_keys(tmp_path):
    wrapper = tmp_path / "cloudflared"
    wrapper.write_text(f'#!/bin/sh\nexec {sys.executable} {FAKE_CF} "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    out = tmp_path / "live.json"
    env = {**os.environ, "ZINC_VT_KEY": "vt-secret-key-123", "ZINC_PROVIDER_TIMEOUT_S": "3",
           "ZINC_WEBHOOK_URL": "https://hooks.example/very-secret-path"}
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "live_check.py"), "--cloudflared", str(wrapper),
                        "--reach-within", "3", "--links", "2", "--json", str(out)],
                       env=env, capture_output=True, text=True, timeout=120, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr                            # never fails the build unless --strict
    data = json.loads(out.read_text(encoding="utf-8"))
    status = {s["name"]: s["status"] for s in data["steps"]}
    assert status["cloudflared-installed"] == "passed" and status["tunnel-starts"] == "passed"
    assert status["public-redirect"] == "failed"                             # the fake hostname does not exist
    assert status["hard-destroy-stops-answering"] == "skipped"               # nothing to compare when it never answered
    assert status["provider-safe-browsing"] == "skipped" and status["provider-urlhaus"] == "skipped"
    blob = r.stdout + r.stderr + out.read_text(encoding="utf-8")
    assert "vt-secret-key-123" not in blob and "very-secret-path" not in blob
    strict = subprocess.run([sys.executable, str(ROOT / "tools" / "live_check.py"), "--skip-tunnel",
                             "--skip-providers", "--strict"], env=env, capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert strict.returncode == 0                                            # nothing ran, nothing failed


# ======================================== report ========================================
def fixture_run(tmp_path, *, test_fail=False, drop_windows=False, nuitka_ok=False, survivors=False, live_fail=True):
    reports, assets = tmp_path / "reports", tmp_path / "assets"
    reports.mkdir()
    assets.mkdir()

    def junit(name, tests, failures=0, skipped=0):
        (reports / name).write_text(f'<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="{tests}" '
                                    f'failures="{failures}" errors="0" skipped="{skipped}"/></testsuites>', encoding="utf-8")
    junit("junit-ubuntu-latest-3.13.xml", 584, failures=2 if test_fail else 0, skipped=1)
    if not drop_windows:
        junit("junit-windows-latest-3.12.xml", 580)
    (reports / "coverage.json").write_text(json.dumps({"totals": {"percent_covered": 96.4}}), encoding="utf-8")
    plan_ = {"test_matrix": [{"os": "ubuntu-latest", "python": "3.13"}, {"os": "windows-latest", "python": "3.12"}],
             "expected_assets": ["zinc-linux-x64", "zinc-nuitka-linux-x64"],
             "build_matrix": [{"name": "zinc-linux-x64", "experimental": False}, {"name": "zinc-nuitka-linux-x64", "experimental": True}],
             "run_mutation": True, "run_live": True}
    (assets / "zinc-linux-x64").write_bytes(b"binary" * 1000)
    (reports / "build-zinc-linux-x64.json").write_text(json.dumps({"tool": "pyinstaller", "tool_version": "6.1", "seconds": 61}), encoding="utf-8")
    good = {"ok": True, "steps": [{"name": "version", "status": "passed", "detail": "", "seconds": 1}]}
    (reports / "smoke-zinc-linux-x64.json").write_text(json.dumps(good), encoding="utf-8")
    if nuitka_ok:
        (assets / "zinc-nuitka-linux-x64").write_bytes(b"n" * 10)
        (reports / "smoke-zinc-nuitka-linux-x64.json").write_text(json.dumps(good), encoding="utf-8")
    res = [{"id": "S1", "status": "killed", "info": "", "file": "zinc/server.py", "bug": "wrong suffix works"}]
    if survivors:
        res.append({"id": "L7", "status": "SURVIVED", "info": "", "file": "zinc/locale.py", "bug": "a | b order"})
    (reports / "mutation.json").write_text(json.dumps({"total": len(res), "caught": 1, "needs_attention": len(res) - 1, "results": res}), encoding="utf-8")
    steps = [{"name": "tunnel-starts", "status": "passed", "detail": "ok", "seconds": 5},
             {"name": "country-header", "status": "info", "detail": "none", "seconds": 0}]
    if live_fail:
        steps.append({"name": "public-redirect", "status": "failed", "detail": "never answered", "seconds": 90})
    (reports / "live-check.json").write_text(json.dumps({"steps": steps, "facts": {"tunnel_start_s": 4.2}}), encoding="utf-8")
    (reports / "bandit.json").write_text(json.dumps({"results": [
        {"issue_severity": "MEDIUM", "filename": "zinc/x.py", "line_number": 3, "test_id": "B108", "issue_text": "tmp"}]}), encoding="utf-8")
    (reports / "pip-audit.json").write_text(json.dumps({"dependencies": [{"name": "aiohttp", "version": "3.9", "vulns": []}]}), encoding="utf-8")
    (reports / "vermin.txt").write_text("Minimum required versions: 3.8\n", encoding="utf-8")
    return reports, assets, plan_


def test_a_job_is_recognised_by_its_label_not_by_its_runner(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    plan_["test_matrix"].append({"os": "ubuntu-latest", "python": "3.13", "label": "ubuntu-floor", "floor": True})
    text, info = report.build_report(reports, assets, plan_, {})
    assert info["verdicts"]["Tests"] == "❌" and "| ubuntu-floor | 3.13 | – |" in text and "no report (job did not finish)" in text
    (reports / "junit-ubuntu-floor-3.13.xml").write_text('<testsuites><testsuite tests="580" failures="0" errors="0" skipped="0"/></testsuites>', encoding="utf-8")
    text, info = report.build_report(reports, assets, plan_, {})
    assert info["verdicts"]["Tests"] == "✅" and "| ubuntu-floor | 3.13 | 580 |" in text and "no report" not in text


def test_the_python_package_is_checked_when_it_was_requested(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    assert report.build_report(reports, assets, plan_, {})[1]["verdicts"]["Python package"] == report.SKIP       # not requested
    plan_["run_package"] = True
    text, info = report.build_report(reports, assets, plan_, {})
    assert info["verdicts"]["Python package"] == "❌"
    assert "no wheel was built" in text and "no sdist was built" in text and "not smoke-tested" in text
    (assets / "zinc_link-0.1.0-py3-none-any.whl").write_bytes(b"w")
    (assets / "zinc_link-0.1.0.tar.gz").write_bytes(b"s")
    (reports / "smoke-wheel.json").write_text(json.dumps({"ok": False, "steps": [
        {"name": "tui-start-and-quit", "status": "failed", "detail": "", "seconds": 1}]}), encoding="utf-8")
    text, info = report.build_report(reports, assets, plan_, {})
    assert info["verdicts"]["Python package"] == "❌" and "failed its smoke test: tui-start-and-quit" in text
    assert "no wheel" not in text and "zinc_link-0.1.0-py3-none-any.whl" in text
    (reports / "smoke-wheel.json").write_text(json.dumps({"ok": True, "steps": [
        {"name": "version", "status": "passed", "detail": "", "seconds": 1}]}), encoding="utf-8")
    text, info = report.build_report(reports, assets, plan_, {})
    assert info["verdicts"]["Python package"] == "✅" and "Problems" not in text


def test_a_vulnerable_old_dependency_floor_is_reported_by_name(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    (reports / "pip-audit-floor.json").write_text(json.dumps({"dependencies": [
        {"name": "aiohttp", "version": "3.10.11", "vulns": [{"id": f"PYSEC-{i}"} for i in range(9)]},
        {"name": "rich", "version": "13.9.4", "vulns": []}]}), encoding="utf-8")
    text, _ = report.build_report(reports, assets, plan_, {})
    assert "OLDEST dependency versions" in text and "1 affected package(s) out of 2" in text
    assert "aiohttp 3.10.11: PYSEC-0, PYSEC-1, PYSEC-2, PYSEC-3, PYSEC-4, PYSEC-5 …" in text


def test_the_report_header_names_what_was_left_out_on_purpose(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    assert "left out on purpose" not in report.build_report(reports, assets, plan_, {})[0]
    plan_["skipped"] = ["macos", "mutation"]
    assert "left out on purpose (ZINC_RELEASE_SKIP): macos, mutation" in report.build_report(reports, assets, plan_, {})[0]


def test_the_report_tells_github_whether_the_release_is_ready(tmp_path, monkeypatch):
    for broken, expect in ((True, "ready=false"), (False, "ready=true")):
        d = sub(tmp_path, f"run-{broken}")
        reports, assets, plan_ = fixture_run(d, test_fail=broken)
        (reports / "plan.json").write_text(json.dumps(plan_), encoding="utf-8")
        out = d / "gh-output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out))
        assert report.main(["--reports", str(reports), "--assets", str(assets), "--plan", str(reports / "plan.json"),
                            "--out", str(d / "REPORT.md"), "--sums", str(d / "SUMS")]) == 0
        text = out.read_text(encoding="utf-8")     # report.py writes $GITHUB_OUTPUT as UTF-8, never the locale's codec
        lines = text.splitlines()
        assert expect in lines and any(l.startswith("overall=") for l in lines)
        assert ("NOT READY" in text) == broken


def sub(tmp_path, name):
    (tmp_path / name).mkdir()
    return tmp_path / name


def verdicts(tmp_path, **kw):
    reports, assets, plan_ = fixture_run(tmp_path, **kw)
    text, info = report.build_report(reports, assets, plan_, {"tag": "v0.1.0", "sha": "abcdef1234567890", "repo": "me/zinc",
                                                              "attested": True})
    return text, info


def test_report_marks_each_area_and_the_overall_verdict(tmp_path):
    text, info = verdicts(tmp_path)
    assert info["verdicts"] == {"Tests": "✅", "Python package": "⏭", "Executables": "⚠️", "Mutation testing": "✅",
                                "Real-world check": "⚠️", "Security scans": "⚠️"}
    assert info["overall"] == "Ready, with warnings to read" and info["blockers"] == []
    assert "96.4%" in text and "bandit" in text and "3.8" in text and "gh attestation verify" in text
    assert "zinc-nuitka-linux-x64" in text and "not built" in text and "What this report does not prove" in text


def test_a_failing_test_or_a_missing_test_job_blocks_the_release(tmp_path):
    _, info = verdicts(tmp_path, test_fail=True)
    assert info["verdicts"]["Tests"] == "❌" and info["blockers"] == ["Tests"] and info["overall"].startswith("NOT READY")
    text, info = verdicts(sub(tmp_path, "b"), drop_windows=True)
    assert info["verdicts"]["Tests"] == "❌" and "no report (job did not finish)" in text


def test_an_executable_that_is_not_experimental_must_exist_and_pass_its_smoke_test(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    (assets / "zinc-linux-x64").unlink()
    assert report.build_report(reports, assets, plan_, {})[1]["verdicts"]["Executables"] == "❌"
    (assets / "zinc-linux-x64").write_bytes(b"x")
    (reports / "smoke-zinc-linux-x64.json").write_text(json.dumps({"ok": False, "steps": [
        {"name": "tui-start-and-quit", "status": "failed", "detail": "", "seconds": 1}]}), encoding="utf-8")
    text, info = report.build_report(reports, assets, plan_, {})
    assert info["verdicts"]["Executables"] == "❌" and "tui-start-and-quit" in text


def test_surviving_mutants_and_failed_live_steps_are_warnings_listed_by_name(tmp_path):
    text, info = verdicts(tmp_path, survivors=True)
    assert info["verdicts"]["Mutation testing"] == "⚠️" and "L7" in text and "a \\| b order" in text   # pipe escaped
    assert "warning, not a release blocker" in text
    _, info = verdicts(sub(tmp_path, "ok"), live_fail=False, nuitka_ok=True)
    assert info["verdicts"]["Real-world check"] == "✅" and info["verdicts"]["Executables"] == "✅"


def test_an_empty_run_is_reported_as_not_run_never_as_fine(tmp_path):
    (tmp_path / "reports").mkdir()
    text, info = report.build_report(tmp_path / "reports", tmp_path / "assets", {}, {})
    assert set(info["verdicts"].values()) == {"⏭"} and info["blockers"] == []
    assert "not run" in text.lower() or "No JUnit" in text


def test_checksums_cover_every_asset_and_match(tmp_path):
    import hashlib
    reports, assets, plan_ = fixture_run(tmp_path)
    (assets / "b.zip").write_bytes(b"hello")
    sums = tmp_path / "SHA256SUMS.txt"
    report.write_sums(assets, sums)
    lines = dict(reversed(l.split("  ")) for l in sums.read_text(encoding="utf-8").splitlines())
    assert lines["b.zip"] == hashlib.sha256(b"hello").hexdigest() and set(lines) == {"b.zip", "zinc-linux-x64"}
    assert lines["b.zip"] in report.build_report(reports, assets, plan_, {})[0]
    assert report.main(["--reports", str(reports), "--assets", str(assets), "--plan", str(tmp_path / "none.json"),
                        "--out", str(tmp_path / "R.md"), "--sums", str(tmp_path / "S.txt"), "--strict"]) in (0, 1)


# ======================================== floor_requirements ========================================
def test_floors_become_exact_pins_and_comments_are_ignored():
    text = ('[project]\nname = "x"\ndependencies = [\n    "aiohttp>=3.14.4",   # fixes CVEs\n    "Rich >= 13.9.4",\n]\n'
            '[project.optional-dependencies]\ndev = ["pytest>=8"]\n')
    assert floor_requirements.floors(text) == ["aiohttp==3.14.4", "Rich==13.9.4"]


@pytest.mark.parametrize("dep", ["aiohttp", "aiohttp>3.1", "aiohttp~=3.1", "aiohttp[speedups]>=3.1", "aiohttp>=3.1,<4"])
def test_a_dependency_that_is_not_a_plain_minimum_is_refused(dep):
    with pytest.raises(SystemExit, match="cannot turn"):
        floor_requirements.floors(f'dependencies = [\n    "{dep}",\n]\n')


def test_a_pyproject_without_a_dependency_list_is_refused():
    with pytest.raises(SystemExit, match="no `dependencies"):
        floor_requirements.floors("[project]\nname = 'x'\n")


def test_the_real_pyproject_floors_are_all_pinnable():
    pins = floor_requirements.floors((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert {p.split("==")[0] for p in pins} == {"aiohttp", "textual", "rich", "segno"}
    assert all(p.count("==") == 1 for p in pins)


# ======================================== mutate.py command line ========================================
def test_the_mutation_runner_refuses_nonsense_instead_of_reporting_a_green_zero(capsys):
    assert mutate.main(["J99"]) == 2
    assert "unknown mutant id(s): J99" in capsys.readouterr().err
    assert mutate.main(["--report"]) == 2 and "--report needs a file name" in capsys.readouterr().err
    assert mutate.main(["--report", "--list"]) == 2
    assert mutate.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "--report FILE" in out and "--list" in out and "MUTATE_JOBS" in out
    assert mutate.main(["--list"]) == 0 and "J1 " in capsys.readouterr().out


def mini_project(tmp_path):
    """A project of one module and three tests, small enough to mutate in a second: X = 1 and what each test makes of it."""
    (tmp_path / "zinc").mkdir()
    (tmp_path / "zinc" / "__init__.py").write_text("", encoding="utf-8")      # a regular package: without this file Python prefers any installed `zinc` over it (see the test below)
    (tmp_path / "zinc" / "a.py").write_text("X = 1\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_checks.py").write_text("from zinc.a import X\n\n\ndef test_x():\n    assert X == 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_shrugs.py").write_text("def test_nothing():\n    assert True\n", encoding="utf-8")
    (tmp_path / "tests" / "test_empty.py").write_text("# no tests in here\n", encoding="utf-8")
    (tmp_path / "tests" / "test_browser.py").write_text("import pytest\npytest.skip('no browser here', allow_module_level=True)\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("tests, verdict", [("tests/test_checks.py", "killed"), ("tests/test_shrugs.py", "SURVIVED"), ("tests/test_browser.py", "SKIPPED"),
                                           ("tests/test_empty.py", "BROKEN")])
def test_a_mutant_is_killed_survives_is_skipped_or_has_no_tests_and_skipped_is_never_a_survivor(tmp_path, monkeypatch, tests, verdict):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    got = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", [tests]))
    assert got[1] == verdict
    if verdict == "killed":
        assert "test_checks.py::test_x" in got[2], got[2]       # caught by the assertion failing, not by an import that broke on the way


@pytest.mark.parametrize("reason, verdict", [("could not import 'playwright.sync_api': No module named playwright", "SKIPPED"),
                                             ("Chromium is not available: nothing to launch", "SKIPPED"), ("no Chromium: nothing to launch", "SKIPPED"),
                                             ("node is not installed", "SKIPPED"), ("this system has no symlinks", "SURVIVED")])
def test_runner_does_not_call_it_a_survivor_when_the_tests_that_need_a_browser_or_node_were_skipped(tmp_path, monkeypatch, reason, verdict):
    """The beta.3 release report listed 24 survivors in docs/script.js. Their tests are a plain file and a browser file; the CI job had no
    browser, the plain half passed, and the runner said nothing was checking the behaviour. Installing a browser caught all 24."""
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    (tmp_path / "tests" / "test_needs.py").write_text(f"import pytest\n\n\ndef test_needs_a_tool():\n    pytest.skip({reason!r})\n", encoding="utf-8")
    got = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_shrugs.py", "tests/test_needs.py"]))
    assert got[1] == verdict, got


def test_runner_calls_one_named_test_in_a_module_without_a_browser_skipped_not_broken(tmp_path, monkeypatch):
    """Six website mutants name a single browser test. With no Playwright pytest cannot find that test in the module it skipped, and
    leaves with status 4, which the runner read as "the test list matches nothing"."""
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    (tmp_path / "tests" / "test_needs.py").write_text("import pytest\n\npytest.skip(\"Chromium is not available: x\", allow_module_level=True)\n", encoding="utf-8")
    got = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_needs.py::test_one"]))
    assert got[1] == "SKIPPED", got
    typo = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py::test_no_such_test"]))
    assert typo[1] != "SKIPPED", typo


def test_runner_does_not_let_the_check_of_the_mutant_texts_catch_the_mutants(tmp_path, monkeypatch):
    """That test fails whenever a mutant has been applied, so with it among the judges a mutant nobody tests was reported as killed."""
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    name = mutate.NOT_A_JUDGE.split("::")[1]
    (tmp_path / "tests" / "test_workflows.py").write_text(
        f"from pathlib import Path\n\n\ndef test_something_else():\n    pass\n\n\ndef {name}():\n"
        "    assert 'X = 1' in (Path(__file__).parent.parent / 'zinc' / 'a.py').read_text()\n", encoding="utf-8")
    got = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_workflows.py"]))
    assert got[1] == "SURVIVED", got
    assert f"def {name}(" in (ROOT / "tests" / "test_workflows.py").read_text(encoding="utf-8"), "the excluded test was renamed: name the new one"


def test_runner_mutants_do_not_ask_pytest_to_be_quieter_than_the_runner_already_does():
    """The runner passes -q and reads the line that counts passed and skipped tests. A second -q takes that line away, and six website
    mutants then read as BROKEN wherever there is no browser."""
    assert [mid for mid, *_rest, tests in mutate.M if {"-q", "-qq", "--quiet"} & set(tests)] == []


def test_an_installed_copy_of_the_package_does_not_hide_the_project_under_test(tmp_path, monkeypatch):
    """A PC where `pip install zinc-link` was run (not -e) has a regular package `zinc` in its site-packages. The mini project's own
    `zinc` folder used to have no __init__.py, and Python prefers a regular package anywhere on the path to a folder without one, so the
    child pytest imported the installed zinc, found no a.py in it, and stopped on a collection error instead of on the failing assertion.
    The runner called that "killed" all the same, so only the check on the reason (the failing test's own name) showed it, on one PC."""
    installed = tmp_path / "site-packages"
    (installed / "zinc").mkdir(parents=True)
    (installed / "zinc" / "__init__.py").write_text("", encoding="utf-8")        # an installed zinc: a regular package with no a.py in it
    monkeypatch.setenv("PYTHONPATH", str(installed))
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(mutate, "ROOT", mini_project(project))
    got = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]))
    assert got[1] == "killed"
    assert "test_checks.py::test_x" in got[2], got[2]


def _fake_pytest_child(monkeypatch, returncode, stdout="", stderr=""):
    """Replace the child process the runner starts with one that has already finished; returns what the runner asked to start."""
    asked = []

    def fake(cmd, **kwargs):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)
    monkeypatch.setattr(mutate.subprocess, "run", fake)
    return asked


def test_the_child_python_is_not_isolated_so_it_can_see_packages_installed_with_pip_install_user(tmp_path, monkeypatch):
    """python -I (and -s) hide the user's own site-packages. The Microsoft Store Python puts pytest exactly there, so on
    such a PC the child could not find pytest, exited with status 1 and every mutant was reported as killed."""
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    asked = _fake_pytest_child(monkeypatch, 1, stdout="FAILED tests/test_checks.py::test_x - assert 2 == 1\n1 failed in 0.01s\n")
    assert mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]))[1] == "killed"
    assert len(asked) == 1 and asked[0][1:3] == ["-m", "pytest"]
    assert not {"-I", "-s", "-S"} & set(asked[0]), asked[0]


def test_a_python_without_pytest_gives_broken_never_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    _fake_pytest_child(monkeypatch, 1, stderr="C:\\Python312\\python.exe: No module named pytest\n")
    mid, status, detail = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]))
    assert (mid, status) == ("T1", "BROKEN") and "pytest" in detail


def test_a_failing_test_that_merely_mentions_a_missing_pytest_is_still_just_killed(tmp_path, monkeypatch):
    """The runner's own tests print that sentence when they check this very case, so it cannot be taken at face value."""
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    _fake_pytest_child(monkeypatch, 1, stdout="FAILED tests/test_x.py::test_a - assert 'No module named pytest' in ''\n1 failed in 0.02s\n")
    assert mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]))[1] == "killed"


def test_a_run_that_skipped_some_mutants_says_how_many_and_does_not_count_them_as_caught(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    monkeypatch.setattr(mutate, "M", [("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]),
                                     ("T2", "zinc/a.py", "X = 1", "X = 3", "x is wrong again", ["tests/test_browser.py"])])
    out_file = tmp_path / "out" / "mutation.json"
    assert mutate.main(["--report", str(out_file)]) == 0                 # a skip is not a failure ...
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert (data["total"], data["caught"], data["skipped"], data["needs_attention"]) == (1, 1, 1, 0)   # ... and not a catch either
    assert "1/1 mutants caught" in capsys.readouterr().out
    assert {r["id"]: r["status"] for r in data["results"]} == {"T1": "killed", "T2": "SKIPPED"}


# ---------- the runner on Windows: a folder that will not go away, one mutant that blows up, and tests that Windows skips ----------
class _Rmtree:
    """A stand-in for shutil.rmtree that fails the first `fail` times with what Windows says while something still has a file open."""

    def __init__(self, fail, error=None):
        self.fail, self.calls, self.error = fail, 0, error or PermissionError(13, "The process cannot access the file because it is being used by another process")

    def __call__(self, path, *args, **kwargs):
        self.calls += 1
        if self.calls <= self.fail:
            raise self.error


def test_runner_retries_a_folder_that_windows_will_not_let_go_of_and_waits_between_tries(tmp_path):
    """A full Windows run died at mutant W5 with PermissionError WinError 32 while deleting its copy, and the other 600 results were lost."""
    rmtree, naps = _Rmtree(fail=2), []
    shutil_stub = type("S", (), {"rmtree": staticmethod(rmtree)})
    saved, mutate.shutil = mutate.shutil, shutil_stub
    try:
        assert mutate.remove_tree(tmp_path / "copy", tries=5, pause=0.25, sleep=naps.append) is True
    finally:
        mutate.shutil = saved
    assert rmtree.calls == 3 and naps == [0.25, 0.25]            # it let go on the third try, after waiting twice


def test_runner_gives_up_on_a_folder_that_never_goes_away_without_raising_and_says_it_is_still_there(tmp_path):
    stuck = tmp_path / "copy"
    stuck.mkdir()
    rmtree, naps = _Rmtree(fail=99), []
    saved, mutate.shutil = mutate.shutil, type("S", (), {"rmtree": staticmethod(rmtree)})
    try:
        assert mutate.remove_tree(stuck, tries=4, pause=0, sleep=naps.append) is False
    finally:
        mutate.shutil = saved
    assert rmtree.calls == 4 and len(naps) == 3                  # four tries, three waits: none after the last
    assert stuck.exists()


def test_runner_treats_a_folder_that_is_already_gone_as_deleted_and_does_not_wait(tmp_path):
    rmtree, naps = _Rmtree(fail=1, error=FileNotFoundError(2, "gone")), []
    saved, mutate.shutil = mutate.shutil, type("S", (), {"rmtree": staticmethod(rmtree)})
    try:
        assert mutate.remove_tree(tmp_path / "copy", sleep=naps.append) is True
    finally:
        mutate.shutil = saved
    assert rmtree.calls == 1 and naps == []


def test_runner_keeps_the_verdict_when_the_copy_cannot_be_deleted_and_tells_you_where_it_is(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    monkeypatch.setattr(mutate, "REMOVE_PAUSE", 0)
    scratch = tmp_path / "scratch"                                              # the copies go here, so that nothing else's is ever touched
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    rmtree = _Rmtree(fail=10 ** 6)
    monkeypatch.setattr(mutate, "shutil", type("S", (), {"rmtree": staticmethod(rmtree), "copytree": staticmethod(mutate.shutil.copytree),
                                                          "copy2": staticmethod(mutate.shutil.copy2),
                                                          "ignore_patterns": staticmethod(mutate.shutil.ignore_patterns)}))
    got = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]))
    assert got[1] == "killed" and "test_checks.py::test_x" in got[2]          # the verdict is still the test's
    err = capsys.readouterr().err
    (left,) = list(scratch.glob("mut-T1-*"))                                    # it really is still there, and the note names exactly it
    assert str(left) in err and "could not be deleted" in err, err


def test_runner_one_mutant_that_blows_up_is_its_own_broken_result_and_the_run_goes_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    monkeypatch.setattr(mutate, "M", [("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"]),
                                     ("T2", "zinc/a.py", "X = 1", "X = 3", "x is wrong again", ["tests/test_checks.py"])])
    real = mutate.run_one

    def run_one(item):
        if item[0] == "T1":
            raise OSError(28, "No space left on device")
        return real(item)
    monkeypatch.setattr(mutate, "run_one", run_one)
    out_file = tmp_path / "out" / "mutation.json"
    assert mutate.main(["--report", str(out_file)]) == 1                    # T1 needs attention ...
    results = {r["id"]: r for r in json.loads(out_file.read_text(encoding="utf-8"))["results"]}
    assert results["T1"]["status"] == "BROKEN" and "No space left" in results["T1"]["info"] and "OSError" in results["T1"]["info"]
    assert results["T2"]["status"] == "killed"                               # ... and T2 still ran
    assert "1/2 mutants caught" in capsys.readouterr().out


def test_runner_a_console_that_cannot_show_a_character_gets_a_question_mark_and_the_run_goes_on(monkeypatch):
    """A full Windows run (cp950 console) stopped at mutant O2: the failing test's name had Chinese in it, the child wrote it in cp950, the
    runner read that as UTF-8 and got U+FFFD, and print() could not show U+FFFD on the console. The first 108 results were all there was."""
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp950", errors="strict")
    monkeypatch.setattr(sys, "stdout", console)
    monkeypatch.setattr(mutate, "M", [("T1", "zinc/a.py", "X = 1", "X = 2", "x", ["tests/test_checks.py"]),
                                     ("T2", "zinc/a.py", "X = 1", "X = 3", "y", ["tests/test_checks.py"])])
    monkeypatch.setattr(mutate, "run_one", lambda item: (item[0], "killed", "FAILED tests/test_options.py::test_range_edges - ValueError: \ufffdu\ufffd"))
    assert mutate.main([]) == 0
    console.flush()
    lines = raw.getvalue().decode("cp950").splitlines()
    assert [ln.split()[0] for ln in lines[:2]] == ["T1", "T2"], lines                  # both results are on the screen, in order ...
    assert "?u?" in lines[0] and "\ufffd" not in lines[0], lines[0]                    # ... with a ? where the console cannot show the character
    assert "2/2 mutants caught" in lines[-1], lines


def test_runner_emit_replaces_what_the_stream_cannot_encode_and_prints_the_rest_as_it_is():
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="ascii", errors="strict")
    mutate.emit("caf\u00e9 \u4e2d ok", file=stream)
    mutate.emit("plain", file=stream)
    stream.flush()
    assert raw.getvalue().decode("ascii").splitlines() == ["caf? ? ok", "plain"]


def test_runner_reads_a_child_that_writes_the_console_code_page_without_stopping(tmp_path, monkeypatch):
    """The other half of the O2 crash: a Windows child pytest writes cp950 into the pipe, the runner reads UTF-8, and Chinese in the name of a
    failing test does not decode. That must come out as a replacement character in the result, not as an exception that ends the run."""
    root = mini_project(tmp_path)
    (root / "tests" / "test_words.py").write_text("from zinc.a import X\n\n\ndef test_\u4e2d\u6587_x():\n    assert X == 1\n", encoding="utf-8")
    monkeypatch.setattr(mutate, "ROOT", root)
    monkeypatch.setenv("PYTHONIOENCODING", "cp950")                                   # what a Windows console gives the programs started from it
    mid, status, info = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_words.py"]))
    assert (mid, status) == ("T1", "killed") and "FAILED tests/test_words.py::test_" in info, (status, info)
    assert "\u4e2d" not in info, "the child did write cp950: this test is not about a child that happens to write UTF-8"


def test_runner_judges_a_mutant_in_the_environment_it_runs_in_and_changes_none_of_it(tmp_path, monkeypatch):
    """The first fix for the O2 crash told the child pytest to write UTF-8. That also made the setdefault of the same variable in
    tests/conftest.py a no-op, so mutant EN11 (which spoils that line) survived, on every system. A mutant is judged exactly the way the suite runs."""
    root = mini_project(tmp_path)
    seen = tmp_path / "seen.txt"
    (root / "tests" / "test_probe.py").write_text(
        "import os\nimport pathlib\n\nfrom zinc.a import X\n\n\ndef test_probe():\n"
        "    pathlib.Path(os.environ['PROBE_FILE']).write_text(repr(os.environ.get('PYTHONIOENCODING')), encoding='utf-8')\n    assert X == 1\n", encoding="utf-8")
    monkeypatch.setattr(mutate, "ROOT", root)
    monkeypatch.setenv("PROBE_FILE", str(seen))
    row = ("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_probe.py"])
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    assert mutate.run_one(row)[1] == "killed"
    assert seen.read_text(encoding="utf-8") == "None", "the variable was not there, and the runner put one in"
    monkeypatch.setenv("PYTHONIOENCODING", "cp950")
    assert mutate.run_one(row)[1] == "killed"
    assert seen.read_text(encoding="utf-8") == "'cp950'", "the variable was there, and the runner changed it"


def test_runner_on_windows_a_mutant_that_only_a_test_skipped_there_can_catch_is_skipped_and_never_started(tmp_path, monkeypatch):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    monkeypatch.setattr(mutate, "NOT_ON_WINDOWS", {"T1": "its only catch is a test that needs a POSIX signal"})
    asked = _fake_pytest_child(monkeypatch, 1, stdout="FAILED tests/test_checks.py::test_x - assert 2 == 1\n1 failed in 0.01s\n")
    row = ("T1", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_checks.py"])
    monkeypatch.setattr(mutate.sys, "platform", "win32")
    assert mutate.run_one(row) == ("T1", "SKIPPED", "its only catch is a test that needs a POSIX signal")
    assert asked == []                                                        # nothing was run: it would only have shown a survivor that the Linux run has caught
    other = mutate.run_one(("T3", "zinc/a.py", "X = 1", "X = 4", "x is wrong", ["tests/test_checks.py"]))
    assert other[1] == "killed" and len(asked) == 1                           # a mutant not on the list is run as usual on Windows
    monkeypatch.setattr(mutate.sys, "platform", "linux")
    assert mutate.run_one(row)[1] == "killed" and len(asked) == 2             # and on Linux the same mutant runs


def test_runner_on_windows_the_field_test_kit_mutants_are_skipped_but_not_a_mutant_that_has_another_test_too(tmp_path, monkeypatch):
    monkeypatch.setattr(mutate, "ROOT", mini_project(tmp_path))
    asked = _fake_pytest_child(monkeypatch, 1, stdout="FAILED tests/test_checks.py::test_x - assert 2 == 1\n1 failed in 0.01s\n")
    monkeypatch.setattr(mutate.sys, "platform", "win32")
    kit = mutate.run_one(("T1", "zinc/a.py", "X = 1", "X = 2", "the kit breaks", ["tests/test_field_test.py", "-k", "something"]))
    assert kit[1] == "SKIPPED" and "Windows" in kit[2] and asked == []
    both = mutate.run_one(("T2", "zinc/a.py", "X = 1", "X = 2", "x is wrong", ["tests/test_field_test.py", "tests/test_checks.py"]))
    assert both[1] == "killed" and len(asked) == 1                            # the other test file can still catch it on Windows
    assert mutate.not_run_on_windows(["-k", "anything"]) is False             # no test file named: nothing to say about it
    assert mutate.not_run_on_windows(["tests/test_field_test.py::test_a", "tests/test_field_test.py::test_b"]) is True


def test_runner_the_windows_lists_name_real_mutants_and_files_that_really_skip_there():
    ids = {m[0] for m in mutate.M}
    assert set(mutate.NOT_ON_WINDOWS) <= ids, sorted(set(mutate.NOT_ON_WINDOWS) - ids)
    assert all(reason.strip() for reason in mutate.NOT_ON_WINDOWS.values())
    for name in mutate.WINDOWS_SKIPPED_FILES:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert 'sys.platform == "win32"' in text and "allow_module_level=True" in text, f"{name} does not skip itself on Windows"


def test_the_report_says_when_some_mutants_needed_a_browser_and_were_not_run(tmp_path):
    for skipped, shown in ((0, False), (3, True)):
        reports = tmp_path / f"r{skipped}"
        reports.mkdir()
        (reports / "mutation.json").write_text(json.dumps({"total": 5, "caught": 5, "needs_attention": 0, "skipped": skipped, "results": []}), encoding="utf-8")
        status, summary, body = report.section_mutation(reports, {"run_mutation": True})
        assert ("3 more need a browser and were not run" in summary) is shown, summary
        assert summary.startswith("5/5 deliberate bugs were caught")


# ======================================== ci-summary.json (what the website reads) ========================================
def run_main(d, reports, assets, plan_, **extra):
    (reports / "plan.json").write_text(json.dumps(plan_), encoding="utf-8")
    args = ["--reports", str(reports), "--assets", str(assets), "--plan", str(reports / "plan.json"),
            "--out", str(d / "REPORT.md"), "--sums", str(d / "SHA256SUMS.txt"), "--tag", "v0.1.0", "--sha", "abcdef1234567890",
            "--repo", "me/zinc", "--run-url", "https://github.com/me/zinc/actions/runs/99"]
    for k, v in extra.items():
        args += [f"--{k}", v]
    return report.main(args)


def summary_of(assets):
    return json.loads((assets / report.SUMMARY_NAME).read_text(encoding="utf-8"))


def test_the_release_run_writes_a_summary_for_machines_next_to_the_assets(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    assert run_main(tmp_path, reports, assets, plan_) == 0
    got = summary_of(assets)
    assert got["schema"] == 1 and got["tag"] == "v0.1.0" and got["commit"] == "abcdef1234567890"
    assert got["run_url"] == "https://github.com/me/zinc/actions/runs/99" and got["overall"] == "warnings"
    by = {a["id"]: a for a in got["areas"]}
    assert [a["id"] for a in got["areas"]] == ["tests", "package", "executables", "mutation", "live", "security"]
    assert {k: v["verdict"] for k, v in by.items()} == {"tests": "ok", "package": "skip", "executables": "warn", "mutation": "ok",
                                                        "live": "warn", "security": "warn"}
    assert by["tests"]["facts"] == {"runs": 1164, "failed": 0, "jobs": 2, "missing_jobs": 0, "coverage": 96.4}
    assert by["executables"]["facts"] == {"ok": 1, "expected": 2, "failed": 0, "warnings": 1}
    assert by["mutation"]["facts"] == {"caught": 1, "total": 1, "survivors": 0}
    assert by["live"]["facts"] == {"passed": 1, "failed": 1, "skipped": 0}
    assert by["security"]["facts"] == {"bandit": {"high": 0, "medium": 1, "low": 0}, "pip_audit": {"vulnerable": 0, "packages": 1},
                                       "python_floor": "3.8"}
    assert by["package"]["facts"] == {}


def test_what_the_report_tool_writes_is_exactly_what_the_website_accepts(tmp_path):
    """The two tools never run together in CI, so this is the only place their agreement is checked."""
    import site_data
    for kw in ({}, {"test_fail": True}, {"survivors": True, "nuitka_ok": True, "live_fail": False}):
        d = sub(tmp_path, f"r{len(kw)}{sorted(kw)}".replace(" ", ""))
        reports, assets, plan_ = fixture_run(d, **kw)
        run_main(d, reports, assets, plan_)
        written = summary_of(assets)
        cleaned, why = site_data.clean_ci_summary(written, "v0.1.0", "me/zinc")
        assert why == "" and cleaned == written, (kw, why)


def test_the_overall_word_is_blocked_warnings_ready_or_unchecked(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path, test_fail=True)
    run_main(tmp_path, reports, assets, plan_)
    assert summary_of(assets)["overall"] == "blocked"
    d = sub(tmp_path, "clean")
    reports, assets, plan_ = fixture_run(d, nuitka_ok=True, live_fail=False)
    (reports / "bandit.json").write_text(json.dumps({"results": []}), encoding="utf-8")
    (reports / "vermin.txt").write_text("Minimum required versions: 3.10\n", encoding="utf-8")
    run_main(d, reports, assets, plan_)
    assert summary_of(assets)["overall"] == "ready"
    d = sub(tmp_path, "empty")
    (d / "reports").mkdir()
    assert report.main(["--reports", str(d / "reports"), "--assets", str(d / "assets"), "--out", str(d / "R.md"),
                        "--sums", str(d / "S.txt"), "--tag", "v1"]) == 0
    assert summary_of(d / "assets")["overall"] == "unchecked", "a run that checked nothing must not read as ready"


def test_the_summary_is_covered_by_the_checksums_and_listed_in_the_report(tmp_path):
    import hashlib
    reports, assets, plan_ = fixture_run(tmp_path)
    run_main(tmp_path, reports, assets, plan_)
    digest = hashlib.sha256((assets / report.SUMMARY_NAME).read_bytes()).hexdigest()
    assert f"{digest}  {report.SUMMARY_NAME}" in (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    assert digest in (tmp_path / "REPORT.md").read_text(encoding="utf-8")


def test_the_summary_is_never_mistaken_for_an_executable_even_on_a_second_run(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path)
    plan_.pop("expected_assets")                                 # the fallback: "every file in assets is expected"
    plan_["build_matrix"] = []
    for _ in range(2):                                           # the second run finds the first run's ci-summary.json
        run_main(tmp_path, reports, assets, plan_)
        assert summary_of(assets)["areas"][2]["facts"]["expected"] == 1
    assert report.SUMMARY_NAME not in (tmp_path / "REPORT.md").read_text(encoding="utf-8").split("## Executables")[1].split("## Mutation")[0]


def test_no_sentence_from_a_tool_can_reach_the_summary(tmp_path):
    reports, assets, plan_ = fixture_run(tmp_path, survivors=True)
    evil = "<script>alert(1)</script>"
    (reports / "mutation.json").write_text(json.dumps({"total": 2, "caught": 1, "results": [
        {"id": "L7", "status": "SURVIVED", "info": evil, "file": evil, "bug": evil}]}), encoding="utf-8")
    (reports / "bandit.json").write_text(json.dumps({"results": [{"issue_severity": "HIGH", "filename": evil, "line_number": 1,
                                                                     "test_id": evil, "issue_text": evil}]}), encoding="utf-8")
    (reports / "live-check.json").write_text(json.dumps({"steps": [{"name": evil, "status": "failed", "detail": evil, "seconds": 1}],
                                                        "facts": {evil: evil}}), encoding="utf-8")
    run_main(tmp_path, reports, assets, plan_)
    text = (assets / report.SUMMARY_NAME).read_text(encoding="utf-8")
    assert "script" not in text and "alert" not in text
    words = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                words.add(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            words.add(x)
    walk(json.loads(text)["areas"])
    assert words <= {"id", "verdict", "facts", "tests", "package", "executables", "mutation", "live", "security", "ok", "warn", "bad", "skip",
                     "runs", "failed", "jobs", "missing_jobs", "coverage", "wheel", "sdist", "smoke_ok", "warnings", "expected", "caught",
                     "total", "survivors", "passed", "skipped", "bandit", "high", "medium", "low", "pip_audit", "vulnerable", "packages",
                     "pip_audit_floor", "python_floor", "sbom", "3.8"}, words
