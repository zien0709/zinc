"""tools/release_notes.py puts the changes of a release in a fixed order, so it is tested on throw-away git repositories where the
right order, the right starting tag and the right default settings are known in advance. It reads git, so a pretend git proves nothing."""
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
TOOL = ROOT / "tools" / "release_notes.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def load():
    spec = importlib.util.spec_from_file_location("zinc_release_notes_for_tests", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)
    return mod


notes = load()


@pytest.fixture(autouse=True)
def _git_is_the_same_everywhere(monkeypatch, tmp_path):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    for key, val in {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                     "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(key, val)


# ---------------------------------------------------------------- a throw-away repository
def settings(**defaults) -> str:
    """A zinc/options.py with just what the tool reads. NAMED shows that a default is compared by value, not by how it is written."""
    head = ("from dataclasses import dataclass\nfrom typing import Any\n\n\n@dataclass(frozen=True)\nclass Opt:\n"
            "    label: str\n    default: Any\n\n\n")
    return head + "".join(f"NAMED_{k} = {v!r}\n" for k, v in defaults.items()) + "OPTIONS = {" + ", ".join(
        f"{k!r}: Opt('label of {k}', NAMED_{k})" for k in defaults) + "}\n"


def record(rid, kind="feat", *, claims=1, tests=0, limits=(), why="", **extra) -> dict:
    body = [{"id": f"c{n}", "text": "true after the change", "tests": [f"tests/t.py::t{m}" for m in range(tests)] if n == 1 else [],
             "mutants": []} for n in range(1, claims + 1)]
    return {"id": rid, "title": f"Title of {rid}", "kind": kind, "why": why or f"why of {rid}", "claims": body, "limits": list(limits), **extra}


class Repo:
    def __init__(self, path: Path, version="0.2.0"):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.write("zinc/__init__.py", f'__version__ = "{version}"\n')
        self.commit("chore: start")

    def git(self, *args) -> str:
        r = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True, text=True, encoding="utf-8", check=True)
        return r.stdout.strip()

    def write(self, name: str, text: str):
        f = self.path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, message: str, *records, files: dict | None = None):
        for rec in records:
            self.write(f"changes/{rec['id']}.json", json.dumps(rec))
        for name, text in (files or {}).items():
            self.write(name, text)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def tag(self, name: str):
        self.git("tag", name)

    def notes(self, tag="", summary=None) -> str:
        return notes.build(self.path, tag, summary)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")


def section(text: str, start: str) -> str:
    """One "## " section of the page, by the start of its heading."""
    found = [part for part in text.split("\n## ") if part.startswith(start)]
    assert len(found) == 1, (start, text)
    return found[0]


def titles(text: str) -> list[str]:
    return [line.split("(`")[1].split("`")[0] for line in text.splitlines() if line.startswith("- **") and "(`" in line]


SECURITY, DIFFERENT, CHANGED, UNCHECKED = "Security", "Different even", "What changed", "Not checked"


# ---------------------------------------------------------------- where the list starts
def releases(tmp_path, version) -> Repo:
    repo = Repo(tmp_path / "r", version)
    for tag, rid in (("v0.1.0", "old-stable"), ("v0.2.0-beta.1", "first-beta"), ("v0.2.0-beta.2", "second-beta")):
        repo.commit(f"feat: {rid}\n\nChange: {rid}", record(rid))
        repo.tag(tag)
    repo.commit("feat: newest\n\nChange: newest", record("newest"))
    return repo


@pytest.mark.parametrize("version,tag,base,inside", [
    ("0.2.0", "v0.2.0", "v0.1.0", ["first-beta", "newest", "second-beta"]),        # stable: everything since the last stable
    ("0.2.0rc1", "v0.2.0-rc.1", "v0.2.0-beta.2", ["newest"]),                        # pre-release: since the last release of any kind
    ("0.2.0b2", "", "v0.2.0-beta.2", ["newest"]),                                    # rehearsal, version not moved yet: what is not out
    ("0.2.0", "", "v0.1.0", ["first-beta", "newest", "second-beta"]),               # rehearsal of the stable release
])
def test_the_list_starts_at_the_right_earlier_release(tmp_path, version, tag, base, inside):
    repo = releases(tmp_path, version)
    if tag:
        repo.tag(tag)                                                               # the tag being built points at HEAD
    page = repo.notes(tag)
    assert f"Changes since `{base}`" in page
    assert titles(section(page, CHANGED)) == inside


def test_an_older_tag_is_not_compared_with_a_newer_one(tmp_path):
    repo = releases(tmp_path, "0.2.0b1")
    repo.git("checkout", "-q", "v0.2.0-beta.1")
    assert notes.previous_tags(repo.path, "v0.2.0-beta.1", "0.2.0b1") == ("v0.1.0", "v0.1.0")


def test_a_rehearsal_on_a_tagged_commit_shows_that_release(tmp_path):
    repo = releases(tmp_path, "0.2.0b2")
    repo.git("checkout", "-q", "v0.2.0-beta.2")
    assert notes.previous_tags(repo.path, "", "0.2.0b2") == ("v0.2.0-beta.1", "v0.1.0")


def test_the_first_release_lists_everything(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.commit("feat: a\n\nChange: a1", record("a1"), files={"zinc/options.py": settings(x=1)})
    page = repo.notes("v0.2.0")
    assert "Everything so far" in page and titles(section(page, CHANGED)) == ["a1"]
    assert "Default settings were not compared" in section(page, UNCHECKED)


@pytest.mark.parametrize("version,tag", [("0.2.0.dev1", ""), ("0.2.0", "latest")])
def test_something_that_names_no_release_is_refused(tmp_path, version, tag):
    with pytest.raises(notes.NotesError):
        Repo(tmp_path / "r", version).notes(tag)


def test_a_shallow_checkout_is_refused_instead_of_giving_short_notes(tmp_path):
    repo = releases(tmp_path, "0.2.0")
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo.path.as_uri(), str(tmp_path / "shallow")], check=True)
    with pytest.raises(notes.NotesError, match="shallow"):
        notes.build(tmp_path / "shallow")


# ---------------------------------------------------------------- the order
def test_the_order_is_the_table(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    for rid, kind, subject, extra in (
            ("z-perf", "perf", "perf", {}), ("y-fix", "fix", "fix", {}), ("x-feat", "feat", "feat", {}), ("w-docs", "docs", "docs", {}),
            ("v-inside", "fix", "fix(ci)", {}), ("u-bang", "feat", "feat!", {}), ("t-marked", "fix", "fix", {"impact": "breaking"}),
            ("s-secure", "fix", "fix(ci)", {"impact": "security"})):
        repo.commit(f"{subject}: {rid}\n\nChange: {rid}", record(rid, kind, **extra))
    page = repo.notes("v0.2.0")
    assert titles(section(page, SECURITY)) == ["s-secure"]                          # marked security wins over "only tooling"
    assert titles(section(page, DIFFERENT)) == ["t-marked", "u-bang"]
    assert titles(section(page, CHANGED)) == ["x-feat", "y-fix", "z-perf", "w-docs"]
    folded = page.split("<summary>Behind the scenes")[1]
    assert titles(folded) == ["v-inside"]
    heads = [line for line in page.splitlines() if line.startswith("## ")]
    assert [h.split(" /")[0] for h in heads] == ["## Security", "## Different even if you change nothing", "## What changed", "## Not checked"]


def test_a_breaking_footer_counts_like_the_mark_in_the_first_line(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("fix: a\n\nBREAKING CHANGE: the file moved\n\nChange: a1", record("a1", "fix"))
    repo.commit("feat: talks about it\n\nThis is not a BREAKING CHANGE: footer.\n\nChange: b1", record("b1"))
    page = repo.notes("v0.2.0")
    assert titles(section(page, DIFFERENT)) == ["a1"] and titles(section(page, CHANGED)) == ["b1"]


def test_inside_one_rule_more_goes_first_and_follow_ups_last(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.commit("feat: older\n\nChange: a-old", record("a-old", claims=9))
    repo.tag("v0.1.0")
    repo.commit("feat: again\n\nChange: a-old")
    for rid, claims, tests in (("b-one", 1, 0), ("c-two", 2, 0), ("d-one-tested", 1, 3), ("e-one", 1, 0)):
        repo.commit(f"feat: {rid}\n\nChange: {rid}", record(rid, claims=claims, tests=tests))
    page = repo.notes("v0.2.0")
    assert titles(section(page, CHANGED)) == ["c-two", "d-one-tested", "b-one", "e-one", "a-old"]
    assert "(`a-old`, follow-up / 後續修正)" in page
    assert "Inside that rule, more goes first (claims: 1, tests named: 3, mutants named: 0)." in page


def test_a_change_with_one_commit_users_can_notice_is_not_behind_the_scenes(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("feat: the thing\n\nChange: a1", record("a1"))
    repo.commit("fix(tests): its test\n\nChange: a1")
    page = repo.notes("v0.2.0")
    assert titles(section(page, CHANGED)) == ["a1"] and "Behind the scenes" not in page


def test_a_record_from_before_that_nothing_touched_stays_out(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.commit("feat: older\n\nChange: a-old", record("a-old"))
    repo.tag("v0.1.0")
    repo.commit("feat: new\n\nChange: b-new", record("b-new"))
    assert "a-old" not in repo.notes("v0.2.0")


def test_every_change_says_folded_why_it_is_where_it_is(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("fix: broke\n\nChange: a1", record("a1", "fix", why="the list crashed"))
    part = section(repo.notes("v0.2.0"), CHANGED)
    folded = part.split("<summary>Why it is here / 為什麼排這裡</summary>")[1].split("</details>")[0]
    assert "Rule 4 of 7: a fix. 修正。" in folded and "the list crashed" in folded
    assert f"{repo.head()[:7]} fix: broke" in folded


# ---------------------------------------------------------------- commits no record speaks for
def test_commits_without_a_record_are_listed_folded_and_a_breaking_one_is_not(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("feat: nobody wrote this down")
    repo.commit("feat!: and this breaks things")
    repo.commit("fix(tests): nobody can notice this")
    repo.commit("docs: nor this")
    page = repo.notes("v0.2.0")
    assert "and this breaks things** (" in section(page, DIFFERENT)
    folded = page.split("<summary>Features and fixes without a change record")[1]
    assert "(1)" in folded and "nobody wrote this down" in folded and "breaks" not in folded
    assert "nobody can notice" not in page and "nor this" not in page
    assert "3 feature or fix commits in this range have no change record" in section(page, UNCHECKED)


# ---------------------------------------------------------------- default settings
def test_changed_new_and_removed_defaults_are_listed_against_the_last_stable(tmp_path):
    repo = Repo(tmp_path / "r", "0.2.0rc1")
    repo.commit("chore: settings", files={"zinc/options.py": settings(ttl=30, gone=True, same="a")})
    repo.tag("v0.1.0")
    repo.commit("chore: beta", files={"zinc/options.py": settings(ttl=60, crawler_policy="deny", same="a")})
    repo.tag("v0.2.0-beta.1")                                                       # a pre-release is not what people have installed
    repo.commit("chore: more")
    part = section(repo.notes("v0.2.0-rc.1"), DIFFERENT)
    assert "compared with `v0.1.0`" in part
    assert "| `ttl` label of ttl | `30` | `60` |" in part
    assert '| `crawler_policy` label of crawler_policy | (new setting / 新設定) | `"deny"` |' in part
    assert "| `gone` label of gone | `true` | (removed / 已移除) |" in part
    assert "`same`" not in part and "Nothing was found" not in part


def test_two_long_defaults_that_differ_at_the_end_do_not_look_the_same(tmp_path):
    repo = Repo(tmp_path / "r")
    long = "|".join(f"word{n}" for n in range(30))
    repo.commit("chore: settings", files={"zinc/options.py": settings(rx=long, other=long)})
    repo.tag("v0.1.0")
    repo.commit("chore: more", files={"zinc/options.py": settings(rx=long + "|added-at-the-end", other="x" + long)})
    rows = {r.split("`")[1]: r for r in section(repo.notes("v0.2.0"), DIFFERENT).splitlines() if r.startswith("| `")}
    before, after = rows["rx"].split(" | ")[1:]
    assert before != after.rstrip(" |") and "added-at-the-end" in after and before.startswith("`...")
    before, after = rows["other"].split(" | ")[1:]
    assert before.startswith('`"word0') and after.startswith('`"xword0')          # differs at the start: shown from the start
    assert all(len(cell) < 90 for row in rows.values() for cell in row.split(" | "))


def test_no_difference_is_said_in_words(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.commit("chore: settings", files={"zinc/options.py": settings(ttl=30)})
    repo.tag("v0.1.0")
    part = section(repo.notes("v0.2.0"), DIFFERENT)
    assert "Nothing was found" in part and "| setting" not in part


def test_the_real_settings_table_can_be_read_at_every_release_tag():
    """The tool runs the old file of a tag; this is the real one, as the release run will meet it."""
    opts = notes.load_options((ROOT / "zinc" / "options.py").read_text(encoding="utf-8"), "this checkout")
    assert opts["crawler_policy"][1] == "deny" and len(opts) > 50


def test_an_unreadable_old_settings_file_is_a_clear_error(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.commit("chore: broken", files={"zinc/options.py": "OPTIONS = nothing\n"})
    repo.tag("v0.1.0")
    with pytest.raises(notes.NotesError, match="v0.1.0"):
        repo.notes("v0.2.0")


# ---------------------------------------------------------------- what was not checked
def summary_for(sha, **verdicts) -> dict:
    return {"schema": 1, "commit": sha, "overall": "warnings", "run_url": "https://example.invalid/run/1",
            "areas": [{"id": name, "verdict": v, "facts": {}} for name, v in verdicts.items()]}


def test_the_limits_of_the_records_and_of_the_project_are_never_folded(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("feat: a\n\nChange: a1", record("a1", limits=["Not tried on macOS.", "Shared limit."]))
    repo.commit("fix(ci): b\n\nChange: b1", record("b1", "fix", limits=["Shared limit."]))
    part = section(repo.notes("v0.2.0"), UNCHECKED)
    open_part = part.split("<details>")[0]
    assert "- Not tried on macOS. (`a1`)" in open_part
    assert open_part.count("Shared limit.") == 1
    for line in notes.PROJECT_NOT_PROVEN:
        assert f"- {line}" in open_part


def test_the_results_of_the_run_are_reported_as_they_are(tmp_path):
    repo = releases(tmp_path, "0.2.0")
    part = section(repo.notes("v0.2.0", summary_for(repo.head(), tests="ok", live="bad", security="skip")), UNCHECKED)
    assert "Release run: warnings" in part and "([run](https://example.invalid/run/1))" in part
    assert "Not ok: live: bad, security: skip." in part
    assert "Every area of the report says ok." in repo.notes("v0.2.0", summary_for(repo.head()[:12], tests="ok"))


@pytest.mark.parametrize("make", [
    lambda sha: None,
    lambda sha: {"areas": []},                                                      # no commit named
    lambda sha: summary_for("0" * 40, tests="ok"),                                  # the results of some other commit
], ids=["none", "no-commit", "other-commit"])
def test_missing_results_are_never_read_as_success(tmp_path, make):
    repo = releases(tmp_path, "0.2.0")
    part = section(repo.notes("v0.2.0", make(repo.head())), UNCHECKED)
    assert "No results of a release run for this commit" in part and "says ok" not in part


def test_a_record_that_cannot_be_read_is_named(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("chore: bad", files={"changes/broken.json": "{", "changes/odd.json": '{"id": "odd"}'})
    part = section(repo.notes("v0.2.0"), UNCHECKED)
    assert "`changes/broken.json` could not be read" in part and "`changes/odd.json` could not be read" in part


# ---------------------------------------------------------------- the page itself
def test_text_from_records_and_commits_cannot_add_html_or_notify_people(tmp_path):
    repo = Repo(tmp_path / "r")
    repo.tag("v0.1.0")
    repo.commit("feat: a\n\nChange: a1", record("a1", why="a </details> tag, @somebody and `changes/<id>.json`"))
    repo.commit("feat: bump @scope/pkg <b>")
    page = repo.notes("v0.2.0")
    assert "&lt;/details> tag" in page and "@\u200bsomebody" in page and "`changes/<id>.json`" in page
    assert "bump @\u200bscope/pkg &lt;b>" in page
    assert page.count("<details>") == page.count("</details>")


def test_an_unpaired_backtick_does_not_switch_the_escaping_off():
    assert notes.safe("one ` then <b> and @x") == "one ` then &lt;b> and @\u200bx"


def test_the_command_writes_a_file_and_says_why_when_it_cannot(tmp_path):
    repo = releases(tmp_path, "0.2.0")
    summary = tmp_path / "ci-summary.json"
    summary.write_text(json.dumps(summary_for(repo.head(), tests="ok")), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="cp950")                                # a Traditional Chinese Windows console
    run = [sys.executable, str(TOOL), "--root", str(repo.path)]
    r = subprocess.run([*run, "--tag", "v0.2.0", "--summary", str(summary), "--out", str(tmp_path / "n.md")], capture_output=True, env=env)
    assert r.returncode == 0, r.stderr
    assert "Every area of the report says ok." in (tmp_path / "n.md").read_text(encoding="utf-8")
    r = subprocess.run(run, capture_output=True, env=env)
    assert r.returncode == 0 and "為什麼排這裡" in r.stdout.decode("utf-8")
    r = subprocess.run([*run, "--tag", "nonsense"], capture_output=True, env=env)
    assert r.returncode == 2 and b"release_notes:" in r.stderr and not r.stdout
