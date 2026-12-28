"""tools/trace.py judges commits and change records, so it is tested the way a judge should be: a pile of bad histories, each of which
must get exactly the findings it deserves (no more, no fewer), a pile of good ones that must get none, and the report and command line
on top. Every history is a real, throw-away git repository: the judge reads git, so a pretend git would prove nothing.

The corpus is also what tools/mutate.py's TR rows run against: break a rule in the judge and one of these histories must change its verdict."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TRACE_PY = ROOT / "tools" / "trace.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def load():
    spec = importlib.util.spec_from_file_location("zinc_trace_for_tests", TRACE_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)
    return mod


trace = load()


@pytest.fixture(autouse=True)
def _git_is_the_same_everywhere(monkeypatch, tmp_path):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))                # a folder inside tmp_path is never taken for part of some other repository
    for key, val in {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                     "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(key, val)


# ---------------------------------------------------------------- a throw-away repository
class Repo:
    def __init__(self, path: Path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")

    def git(self, *args: str, date: str = "") -> str:
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
        r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-C", str(self.path), *args],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        assert r.returncode == 0, (args, r.stderr)
        return r.stdout

    def write(self, rel: str, text: str) -> None:
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def commit(self, subject: str, body: str = "", files: dict | None = None, date: str = "2026-12-10") -> None:
        for rel, text in (files or {}).items():
            self.write(rel, text)
        self.git("add", "-A")
        paras = [p for p in body.split("\n\n") if p]
        stamp = date if "T" in date else f"{date}T12:00:00+08:00"
        self.git("commit", "-q", "--allow-empty", "-m", subject, *[a for p in paras for a in ("-m", p)], date=stamp)


ALPHA = "def test_one():\n    pass\n\n\nclass TestK:\n    def test_m(self):\n        pass\n"
MUTATE = 'M: list = [\n    ("AA1", "x.py", "a", "b", "what", []),\n    ("AA2", "x.py", "a", "b", "what", []),\n]\n'
CONFIG = json.dumps({"adopted_on": "2026-12-08", "mode": "shadow"})
ENFORCE = json.dumps({"adopted_on": "2026-12-08", "mode": "enforce"})


def make_repo(tmp_path: Path, config: str | None = CONFIG) -> Repo:
    r = Repo(tmp_path / "repo")
    files = {"tests/test_alpha.py": ALPHA, "tools/mutate.py": MUTATE}
    if config is not None:
        files["changes/_config.json"] = config
    r.commit("chore: start the project", files=files, date="2026-12-01")
    return r


def claim(cid: str = "c1", **over) -> dict:
    base = {"id": cid, "text": "It works.", "tests": ["tests/test_alpha.py::test_one"], "mutants": ["AA1"]}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def rec(rid: str, kind: str = "feat", **over) -> dict:
    base = {"id": rid, "title": f"What {rid} does", "kind": kind, "why": "Because.", "claims": [claim()]}
    base.update(over)
    return base


def R(rid: str, kind: str = "feat", **over) -> tuple[str, str]:
    """A record as a file: (path, text)."""
    return f"changes/{rid}.json", json.dumps(rec(rid, kind, **over))


def docs_record(rid: str) -> tuple[str, str]:
    return R(rid, "docs", claims=[])


def C(subject: str, body: str = "", files=None, date: str = "2026-12-10") -> dict:
    return {"subject": subject, "body": body, "files": dict(files or []), "date": date}


def build(tmp_path: Path, commits: list[dict], config: str | None = CONFIG) -> Repo:
    r = make_repo(tmp_path, config)
    for c in commits:
        r.commit(c["subject"], c["body"], c["files"], c["date"])
    return r


def verdict(rep: dict) -> list[tuple[str, str]]:
    return sorted((f["id"], f["where"]) for f in rep["findings"])


# ---------------------------------------------------------------- bad histories: exactly these findings
SUBJ = "feat(form): add a thing"
BAD_HISTORIES = {
    "an unrecorded feature": ([C(SUBJ)], [("unbound-change", SUBJ)]),
    "an unrecorded fix": ([C("fix(server): stop a crash")], [("unbound-change", "fix(server): stop a crash")]),
    "an unrecorded speed-up": ([C("perf(store): look things up faster")], [("unbound-change", "perf(store): look things up faster")]),
    "an unrecorded breaking change of another type": ([C("chore!: drop Python 3.9")], [("unbound-change", "chore!: drop Python 3.9")]),
    "a fix with the scope of the code that users meet": ([C("fix(tui): focus the form")], [("unbound-change", "fix(tui): focus the form")]),
    "a feature with no scope at all": ([C("feat: add a thing")], [("unbound-change", "feat: add a thing")]),
    "a first line that is no Conventional Commit": ([C("Update some stuff")], [("not-conventional", "Update some stuff")]),
    "a missing colon": ([C("feat add a thing")], [("not-conventional", "feat add a thing")]),
    "a capital letter in the type": ([C("Feat: add a thing")], [("not-conventional", "Feat: add a thing")]),
    "no space after the colon": ([C("feat:add a thing")], [("not-conventional", "feat:add a thing")]),
    "a type nobody agreed on": ([C("wip: half a thing")], [("not-conventional", "wip: half a thing")]),
    "an empty scope": ([C("feat(): add a thing")], [("not-conventional", "feat(): add a thing")]),
    "a trailer that names no record": ([C("docs: explain", body="Why.\n\nChange: ghost")], [("unknown-change", "docs: explain")]),
    "a trailer that is not an id": ([C("docs: explain", body="Why.\n\nChange: Not A Valid Id")], [("unknown-change", "docs: explain")]),
    "a Change line that is not in the last paragraph": (
        [C("docs: record x", files=[docs_record("xx")]), C(SUBJ, body="Change: xx\n\nMore words after it.")], [("unbound-change", SUBJ)]),
    "a feature that belongs only to a docs record": (
        [C("docs: record yy", files=[docs_record("yy")]), C(SUBJ, body="Why.\n\nChange: yy")], [("kind-mismatch", SUBJ)]),
    "a feature record that no feature commit belongs to": ([C("docs: add the record", files=[R("zz")])], [("kind-mismatch", "zz")]),
    "a speed-up record that only a feature commit belongs to": ([C(SUBJ, files=[R("pp", "perf")])], [("kind-mismatch", "pp")]),
    "a fix record that only a docs commit belongs to": ([C("docs: add the fix record", files=[R("ff", "fix")])], [("kind-mismatch", "ff")]),
    "a record that was deleted leaves every commit that touched it pointing at nothing": (
        [C("docs: record gone-one", files=[docs_record("gone-one")]), C("chore: tidy", files={"changes/gone-one.json": None})],
        [("unknown-change", "chore: tidy"), ("unknown-change", "docs: record gone-one")]),
    "three different mistakes at once": (
        [C("Update some stuff"), C("fix(server): stop a crash"), C("docs: explain", body="Why.\n\nChange: ghost"), C(SUBJ, files=[R("good-one")])],
        [("not-conventional", "Update some stuff"), ("unbound-change", "fix(server): stop a crash"), ("unknown-change", "docs: explain")]),
    "the same mistake twice": ([C("feat(a): one"), C("feat(b): two")], [("unbound-change", "feat(a): one"), ("unbound-change", "feat(b): two")]),
    "one of two trailers is a ghost": (
        [C("docs: record aa", files=[docs_record("aa")]), C("docs: explain", body="Why.\n\nChange: aa\nChange: ghost")],
        [("unknown-change", "docs: explain")]),
    "a commit on the very day of adoption already counts": ([C("feat: unrecorded", date="2026-12-08")], [("unbound-change", "feat: unrecorded")]),
}


@pytest.mark.parametrize("name", list(BAD_HISTORIES))
def test_every_bad_history_gets_exactly_its_findings(tmp_path, name):
    commits, expect = BAD_HISTORIES[name]
    repo = make_repo(tmp_path)
    for c in commits:
        deleted = [rel for rel, text in c["files"].items() if text is None]
        files = {rel: text for rel, text in c["files"].items() if text is not None}
        for rel in deleted:
            (repo.path / rel).unlink()
        repo.commit(c["subject"], c["body"], files, c["date"])
    assert verdict(trace.analyse(repo.path)) == sorted(expect)


# ---------------------------------------------------------------- good histories: nothing to say
GOOD_HISTORIES = {
    "a feature that adds its own record": [C("feat(form): add t1", files=[R("t1")])],
    "a record added first, the feature later by trailer": [C("docs: record u1", files=[R("u1")]), C("feat(form): add u1", body="Why.\n\nChange: u1")],
    "the trailer shares its block with the others zinc writes": [
        C("docs: record u2", files=[R("u2")]),
        C("feat(form): add u2", body="Why.\n\nChange: u2\nCo-Authored-By: A <a@example.invalid>\nClaude-Session: https://example.invalid/s")],
    "a fix that belongs to the feature record it repairs": [
        C("feat(form): add f1", files=[R("f1")]), C("fix(form): the follow-up", body="Why.\n\nChange: f1")],
    "a feature that belongs to two records": [
        C("docs: record m1", files=[docs_record("m1")]), C("feat(form): add m2", body="Why.\n\nChange: m1\nChange: m2", files=[R("m2")])],
    "a docs record and its own explanation": [C("docs: say it", files=[docs_record("d1")])],
    "a fix in tests": [C("fix(tests): never use the same name twice")],
    "a fix in ci": [C("fix(ci): install a package")],
    "a fix in tools": [C("fix(tools): decode as UTF-8")],
    "a fix in the docs": [C("fix(docs): a typo")],
    "a fix in the repository settings": [C("fix(repo): line endings")],
    "a fix in the build": [C("fix(build): the spec file")],
    "a fix in the dependencies": [C("fix(deps): raise the floor")],
    "commits that need no record": [C("docs: say it"), C("test: more of it"), C("chore: tidy"), C("refactor: rename"), C("ci: a job"),
                                    C("build: a flag"), C("style: spaces"), C("test(windows): a path")],
    "a revert that git wrote": [C('Revert "feat(form): add a thing"')],
    "a revert in the usual form": [C("revert: the thing")],
    "a breaking change with its record": [C("feat(form)!: rename it", files=[R("b1")])],
    "a scope with a space in it": [C("docs(read me): wording")],
    "bad commits from before records were adopted": [C("Update some stuff", date="2026-12-07"), C("feat: unrecorded", date="2026-12-07")],
    "the last minute before adoption, in the author's own time zone": [C("feat: unrecorded", date="2026-12-07T23:59:00+08:00")],
    "an edit of the configuration is not a record": [C("chore(repo): tweak", files={"changes/_config.json": CONFIG + "\n"})],
    "a notes file with an underscore is not a record": [C("docs: notes", files={"changes/_notes.json": "{}"})],
    "json files elsewhere are not records": [C("docs: data", files={"docs/ghost.json": "{}", "a/b.json": "{}"})],
    "claims that name only tests": [C("feat(form): add c1", files=[R("c1", claims=[claim(mutants=None)])])],
    "claims that name only mutants": [C("feat(form): add c2", files=[R("c2", claims=[claim(tests=None)])])],
    "tests named by method, by parameter, by file": [C("feat(form): add c3", files=[R("c3", claims=[claim(
        tests=["tests/test_alpha.py::TestK::test_m", "tests/test_alpha.py::test_one[a-b]", "tests/test_alpha.py"])])])],
    "a docs claim that names nothing to check": [C("docs: add c4", files=[R("c4", "docs", claims=[claim(tests=None, mutants=None)])])],
    "limits written down": [C("feat(form): add c5", files=[R("c5", limits=["Not tried on Windows."])])],
}


@pytest.mark.parametrize("name", list(GOOD_HISTORIES))
def test_every_good_history_is_left_alone(tmp_path, name):
    rep = trace.analyse(build(tmp_path, GOOD_HISTORIES[name]).path)
    assert rep["findings"] == [], rep["findings"]


# ---------------------------------------------------------------- bad records
BAD_RECORDS = {
    "not-json": ("{", "not valid JSON"),
    "an-array": ("[]", "a record is a JSON object"),
    "wrong-id": (json.dumps(rec("wrong-id", id="other")), '"id" must be'),
    "extra-key": (json.dumps(rec("extra-key", extra=1)), "unknown key 'extra'"),
    "with-evidence": (json.dumps(rec("with-evidence", evidence={})), "written by the machine"),
    "bad-kind": (json.dumps(rec("bad-kind", kind="feature")), '"kind" must be one of'),
    "no-title": (json.dumps(rec("no-title", title=" ")), "'title' must be a sentence"),
    "no-why": (json.dumps(rec("no-why", why=3)), "'why' must be a sentence"),
    "no-claims": (json.dumps(rec("no-claims", claims=[])), "needs at least one claim"),
    "claims-not-list": (json.dumps(rec("claims-not-list", claims={})), '"claims" must be a list'),
    "twin-claims": (json.dumps(rec("twin-claims", claims=[claim("c1"), claim("c1")])), "used twice"),
    "claim-no-text": (json.dumps(rec("claim-no-text", claims=[claim(text=None)])), "needs its text"),
    "claim-no-id": (json.dumps(rec("claim-no-id", claims=[claim(id=None)])), "needs an id"),
    "claim-not-object": (json.dumps(rec("claim-not-object", claims=["It works."])), "must be an object"),
    "claim-extra": (json.dumps(rec("claim-extra", claims=[claim(proof=1)])), "unknown key 'proof'"),
    "tests-a-string": (json.dumps(rec("tests-a-string", claims=[claim(tests="tests/test_alpha.py")])), "'tests' must be a list of names"),
    "mutants-with-a-number": (json.dumps(rec("mutants-with-a-number", claims=[claim(mutants=[1])])), "'mutants' must be a list of names"),
    "limits-a-string": (json.dumps(rec("limits-a-string", limits="none")), '"limits" must be a list'),
    "made-up-impact": (json.dumps(rec("made-up-impact", impact="major")), '"impact" must be one of'),
}


@pytest.mark.parametrize("stem", list(BAD_RECORDS))
def test_a_badly_written_record_is_named_once_and_says_why(tmp_path, stem):
    text, why = BAD_RECORDS[stem]
    rep = trace.analyse(build(tmp_path, [C("docs: add the record", files={f"changes/{stem}.json": text})]).path)
    assert verdict(rep) == [("bad-record", stem)]
    assert why in rep["findings"][0]["detail"]
    assert [c["valid"] for c in rep["changes"]] == [False]


@pytest.mark.parametrize("impact", ["security", "breaking"])
def test_a_record_may_say_that_it_is_a_security_fix_or_breaks_something(impact):
    assert trace.record_problems(rec("marked", impact=impact), "marked") == []


def test_a_record_with_a_name_the_trailer_could_not_carry_is_flagged_twice_once_for_the_file_once_for_the_commit(tmp_path):
    rep = trace.analyse(build(tmp_path, [C("docs: add the record", files={"changes/Bad_Name.json": json.dumps(rec("Bad_Name", "docs", claims=[]))})]).path)
    assert verdict(rep) == [("bad-record", "Bad_Name"), ("unknown-change", "docs: add the record")]
    assert "lower-case" in rep["findings"][0]["detail"] and "not a change id" in rep["findings"][1]["detail"]


# ---------------------------------------------------------------- what a claim names must exist
BAD_CLAIMS = {
    "no such test file": (claim(tests=["tests/test_nope.py::test_x"]), [("test-missing", "cl/c1")]),
    "no such test function": (claim(tests=["tests/test_alpha.py::test_nope"]), [("test-missing", "cl/c1")]),
    "no such method": (claim(tests=["tests/test_alpha.py::TestK::test_zzz"]), [("test-missing", "cl/c1")]),
    "no such class": (claim(tests=["tests/test_alpha.py::TestZ::test_m"]), [("test-missing", "cl/c1")]),
    "a function named as if it were a method": (claim(tests=["tests/test_alpha.py::TestK::test_one"]), [("test-missing", "cl/c1")]),
    "a method named as if it were a function": (claim(tests=["tests/test_alpha.py::test_m"]), [("test-missing", "cl/c1")]),
    "a test id that is too deep": (claim(tests=["tests/test_alpha.py::A::B::c"]), [("test-missing", "cl/c1")]),
    "no such mutant": (claim(mutants=["ZZ9"]), [("mutant-missing", "cl/c1")]),
    "a claim with nothing to check it": (claim(tests=None, mutants=None), [("claim-without-check", "cl/c1")]),
    "a claim with empty lists": (claim(tests=[], mutants=[]), [("claim-without-check", "cl/c1")]),
    "three things that are not there": (claim(tests=["tests/test_a.py", "tests/test_alpha.py::test_nope"], mutants=["ZZ9"]),
                                        [("test-missing", "cl/c1"), ("test-missing", "cl/c1"), ("mutant-missing", "cl/c1")]),
}


@pytest.mark.parametrize("name", list(BAD_CLAIMS))
def test_a_claim_that_names_something_missing_is_found(tmp_path, name):
    c, expect = BAD_CLAIMS[name]
    rep = trace.analyse(build(tmp_path, [C("feat(form): add cl", files=[R("cl", claims=[c])])]).path)
    assert verdict(rep) == sorted(expect)


def test_the_second_claim_is_judged_as_well_as_the_first(tmp_path):
    two = [claim("c1"), claim("c2", mutants=["ZZ9"])]
    rep = trace.analyse(build(tmp_path, [C("feat(form): add cl", files=[R("cl", claims=two)])]).path)
    assert verdict(rep) == [("mutant-missing", "cl/c2")]


def test_mutants_are_found_whether_the_list_is_annotated_or_plain(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "mutate.py").write_text('M = [("A1", "f", "a", "b", "w", []), ("A2", "f", "a", "b", "w", [])]\nN = [("B1", "f")]\n', encoding="utf-8")
    assert trace.mutant_index(tmp_path) == {"A1", "A2"}
    (tmp_path / "tools" / "mutate.py").write_text('M: list = [("C1", "f", "a", "b", "w", [])]\n', encoding="utf-8")
    assert trace.mutant_index(tmp_path) == {"C1"}
    (tmp_path / "tools" / "mutate.py").write_text("def broken(:\n", encoding="utf-8")
    assert trace.mutant_index(tmp_path) == set()
    assert trace.mutant_index(tmp_path / "nowhere") == set()


# ---------------------------------------------------------------- the configuration
@pytest.mark.parametrize("config,why", [
    (None, "the file is not there"),
    ("{", "not valid JSON"),
    ("[]", "exactly"),
    (json.dumps({"adopted_on": "2026-12-08"}), "exactly"),
    (json.dumps({"adopted_on": "2026-12-08", "mode": "shadow", "x": 1}), "exactly"),
    (json.dumps({"adopted_on": "2026-12-08", "mode": "strict"}), '"shadow" or "enforce"'),
    (json.dumps({"adopted_on": "2026-12-08", "mode": "Enforce"}), '"shadow" or "enforce"'),
    (json.dumps({"adopted_on": "2026-13-40", "mode": "shadow"}), "date like"),
    (json.dumps({"adopted_on": "20261208", "mode": "shadow"}), "date like"),
    (json.dumps({"adopted_on": "2026-12-8", "mode": "shadow"}), "date like"),
    (json.dumps({"adopted_on": 20261208, "mode": "shadow"}), "date like"),
])
def test_a_missing_or_wrong_configuration_is_one_finding_and_nothing_else_is_judged(tmp_path, config, why):
    rep = trace.analyse(build(tmp_path, [C("Update some stuff"), C("feat: unrecorded")], config=config).path)
    assert verdict(rep) == [("bad-config", "changes/_config.json")]
    assert why in rep["findings"][0]["detail"]
    assert rep["adopted_on"] == "" and rep["commits"]["judged"] == 0 and rep["commits"]["before_adoption"] == 3


# ---------------------------------------------------------------- merges, empty repositories, uncommitted records, ranges
def test_merge_commits_are_skipped_and_counted(tmp_path):
    r = make_repo(tmp_path)
    r.git("switch", "-q", "-c", "side")
    r.commit("fix(tests): on the side")
    r.git("switch", "-q", "main")
    r.commit("docs: on main")
    r.git("merge", "-q", "--no-ff", "side", "-m", "Merge branch 'side'", date="2026-12-10T12:00:00+08:00")
    rep = trace.analyse(r.path)
    assert rep["findings"] == [] and rep["commits"]["merges"] == 1 and rep["commits"]["judged"] == 2


def test_a_record_that_is_written_but_not_committed_yet_is_listed_and_not_flagged(tmp_path):
    r = build(tmp_path, [])
    r.write(*R("wip-one"))
    rep = trace.analyse(r.path)
    assert rep["findings"] == []
    assert [(c["id"], c["commits"]) for c in rep["changes"]] == [("wip-one", [])]


def test_a_repository_with_no_commit_yet_has_nothing_to_judge(tmp_path):
    r = Repo(tmp_path / "empty")
    r.write("changes/_config.json", CONFIG)
    rep = trace.analyse(r.path)
    assert rep["commits"]["total"] == 0 and rep["findings"] == []


def test_something_that_is_not_a_repository_is_an_error_not_an_empty_report(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(trace.GitError):
        trace.analyse(tmp_path / "plain")


def test_a_range_limits_the_commits_and_the_record_side_check_waits_for_the_whole_history(tmp_path):
    r = build(tmp_path, [C("docs: add the record", files=[R("zz")]), C("docs: later")])
    assert verdict(trace.analyse(r.path)) == [("kind-mismatch", "zz")]
    ranged = trace.analyse(r.path, "HEAD~1..HEAD")
    assert ranged["findings"] == [] and ranged["commits"]["judged"] == 1 and ranged["range"] == "HEAD~1..HEAD"
    r2 = build(tmp_path / "again", [C("feat(a): one"), C("feat(b): two")])
    assert verdict(trace.analyse(r2.path, "HEAD~1..HEAD")) == [("unbound-change", "feat(b): two")]
    # the commit that made the record is outside the range, a later docs commit inside it: not a mismatch, the feature is just not in view
    r3 = build(tmp_path / "third", [C("feat(a): add pq", files=[R("pq")]), C("docs: tweak pq", body="Why.\n\nChange: pq")])
    assert trace.analyse(r3.path)["findings"] == []
    assert trace.analyse(r3.path, "HEAD~1..HEAD")["findings"] == []


def test_a_range_git_does_not_understand_is_an_error(tmp_path):
    with pytest.raises(trace.GitError):
        trace.analyse(build(tmp_path, []).path, "no-such-tag..HEAD")


# ---------------------------------------------------------------- the report
def sample(tmp_path):
    return build(tmp_path, [
        C("feat(form): add a thing", files=[R("thing", claims=[claim("c1"), claim("c2", tests=["tests/test_alpha.py::TestK::test_m"], mutants=["AA1", "AA2"])])]),
        C("fix(form): the follow-up", body="Why.\n\nChange: thing"),
        C("docs: explain it"),
        C("Update some stuff"),
    ])


def test_the_report_counts_by_type_and_lists_each_record_with_its_commits(tmp_path):
    rep = trace.analyse(sample(tmp_path).path)
    assert rep["commits"] == {"total": 5, "judged": 4, "before_adoption": 1, "merges": 0, "by_type": {"docs": 1, "feat": 1, "fix": 1, "other": 1}}
    (change,) = rep["changes"]
    assert (change["id"], change["kind"], change["claims"], change["tests"], change["mutants"]) == ("thing", "feat", 2, 2, 3)
    assert [c["subject"] for c in change["commits"]] == ["feat(form): add a thing", "fix(form): the follow-up"]
    assert all(len(c["sha"]) == 7 for c in change["commits"])
    assert rep["mode"] == "shadow" and rep["adopted_on"] == "2026-12-08"


def test_the_text_report_says_what_it_found_and_what_it_cannot_know(tmp_path):
    text = trace.render_text(trace.analyse(sample(tmp_path).path))
    assert "shadow mode: nothing here fails a build" in text
    assert "records adopted on 2026-12-08" in text
    assert "4 judged, 1 before adoption (not judged), 0 merges (skipped)" in text
    assert "judged, by type: docs 1, feat 1, fix 1, other 1" in text
    assert "thing  [feat]  What thing does" in text and "2 commits, 2 claims, 2 tests named, 3 mutants named" in text
    assert "[not-conventional]" in text and "Update some stuff" in text
    assert "does not prove" in text


def test_a_report_with_no_findings_says_none(tmp_path):
    text = trace.render_text(trace.analyse(build(tmp_path, [C("docs: say it")]).path))
    assert "findings (0)\n  none" in text


def test_a_checkout_that_has_not_adopted_records_says_so(tmp_path):
    text = trace.render_text(trace.analyse(build(tmp_path, [], config=None).path))
    assert "not adopted in this checkout: no commit is judged" in text and "[bad-config]" in text


def test_the_markdown_report_is_a_table_and_a_list(tmp_path):
    md = trace.render_markdown(trace.analyse(sample(tmp_path).path, None))
    assert md.startswith("## Change report")
    assert "| change | kind | commits | claims | tests named | mutants named |" in md
    assert "| `thing` What thing does | feat | 2 | 2 | 2 | 3 |" in md
    assert "### Findings (1)" in md and "- `not-conventional`" in md
    assert "Records adopted on **2026-12-08**." in md
    clean = trace.render_markdown(trace.analyse(build(tmp_path / "again", []).path, "HEAD"))
    assert "Range: `HEAD`." in clean and "None." in clean


# ---------------------------------------------------------------- the command line
def cli(*args, cwd=None):
    return subprocess.run([sys.executable, str(TRACE_PY), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)


def test_in_shadow_mode_the_command_line_never_fails_the_build_because_of_what_it_found(tmp_path):
    r = sample(tmp_path)
    out = cli("--root", str(r.path))
    assert out.returncode == 0, out.stderr
    assert "[not-conventional]" in out.stdout and "shadow mode: nothing here fails a build" in out.stdout
    rep = trace.analyse(r.path)
    assert rep["mode"] == "shadow" and rep["enforced"] is False


def test_in_enforce_mode_a_finding_fails_the_build_and_the_report_says_so(tmp_path):
    r = build(tmp_path, [C("Update some stuff")], config=ENFORCE)
    rep = trace.analyse(r.path)
    assert rep["mode"] == "enforce" and rep["enforced"] is True
    assert "enforcing: a finding fails the build" in trace.render_text(rep)
    assert trace.render_markdown(rep).startswith("## Change report (enforcing: a finding fails the build)")
    out = cli("--root", str(r.path))
    assert out.returncode == 1 and "[not-conventional]" in out.stdout and "enforcing" in out.stdout


def test_in_enforce_mode_a_history_without_findings_passes(tmp_path):
    out = cli("--root", str(build(tmp_path, [C("docs: say it")], config=ENFORCE).path))
    assert out.returncode == 0 and "findings (0)" in out.stdout


def test_strict_fails_on_a_finding_even_in_shadow_mode_and_passes_when_there_is_none(tmp_path):
    bad = sample(tmp_path)
    rep = trace.analyse(bad.path, None, strict=True)
    assert rep["mode"] == "shadow" and rep["enforced"] is True
    out = cli("--root", str(bad.path), "--strict")
    assert out.returncode == 1 and "enforcing" in out.stdout
    good = build(tmp_path / "good", [C("docs: say it")])
    assert cli("--root", str(good.path), "--strict").returncode == 0
    assert cli("--root", str(good.path)).returncode == 0


def test_a_checkout_without_the_configuration_is_a_finding_that_only_strict_turns_into_a_failure(tmp_path):
    r = build(tmp_path, [C("docs: say it")], config=None)
    assert cli("--root", str(r.path)).returncode == 0
    out = cli("--root", str(r.path), "--strict")
    assert out.returncode == 1 and "[bad-config]" in out.stdout


def test_a_problem_running_it_is_exit_code_2_in_every_mode(tmp_path):
    r = build(tmp_path, [], config=ENFORCE)
    assert cli("--root", str(r.path), "--strict", "--range", "no-such-tag..HEAD").returncode == 2
    (tmp_path / "plain").mkdir()
    assert cli("--root", str(tmp_path / "plain"), "--strict").returncode == 2


def test_json_output_is_the_report_itself(tmp_path):
    r = sample(tmp_path)
    out = cli("--root", str(r.path), "--json")
    assert out.returncode == 0 and json.loads(out.stdout) == json.loads(json.dumps(trace.analyse(r.path)))


def test_markdown_and_json_cannot_be_asked_for_together(tmp_path):
    assert cli("--json", "--markdown").returncode == 2


def test_the_command_line_takes_a_range(tmp_path):
    r = sample(tmp_path)
    out = cli("--root", str(r.path), "--range", "HEAD~1..HEAD", "--json")
    assert out.returncode == 0 and json.loads(out.stdout)["commits"]["judged"] == 1


def test_something_that_is_not_a_repository_ends_with_exit_code_2_and_a_sentence(tmp_path):
    (tmp_path / "plain").mkdir()
    out = cli("--root", str(tmp_path / "plain"))
    assert out.returncode == 2 and out.stderr.startswith("trace: ") and out.stdout == ""


def test_a_range_git_does_not_know_ends_with_exit_code_2(tmp_path):
    out = cli("--root", str(build(tmp_path, []).path), "--range", "no-such-tag..HEAD")
    assert out.returncode == 2 and "trace:" in out.stderr


# ---------------------------------------------------------------- this repository
def test_this_repositorys_own_records_are_well_written_and_name_only_things_that_exist():
    cfg, found = trace.read_config(ROOT)
    assert found == [] and cfg["mode"] in trace.MODES
    records, found = trace.read_records(ROOT, trace.index_tests(ROOT), trace.mutant_index(ROOT))
    assert found == [], found
    assert records, "the project has adopted change records, so there is at least one"


def test_the_judge_reads_this_repositorys_real_history_without_stopping():
    if not (ROOT / ".git").exists():
        pytest.skip("this is not a git checkout")
    rep = trace.analyse(ROOT)
    assert rep["commits"]["total"] > 0 and rep["mode"] == "shadow"
