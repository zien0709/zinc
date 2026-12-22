"""One source of truth for "what zinc can do and what it is built with" (docs/data/project.json) and the tool that copies it.

The point of these tests is that a copy which drifts, a marker that gets deleted, or a Python version typed by hand is noticed."""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ci_plan  # noqa: E402
import mutate  # noqa: E402
import sync_docs  # noqa: E402

COPIED = ["README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "docs/index.html", "docs/data/project.json", "docs/data/faq.json", "docs/data/missions.json", "docs/data/limits.json", "docs/data/tui.json", "AGENTS.md", "TEACHING.md", "zinc/reputation.py", "zinc/locale.py",
          "pyproject.toml", "zinc/options.py", "zinc/geo.py", "zinc/models.py", "zinc/tui.py", "zinc/__init__.py", "zinc/secret.py", "tools/mutate.py"]
COPIED += sorted(str(p.relative_to(Path(__file__).resolve().parent.parent)) for p in (Path(__file__).resolve().parent).glob("test_*.py"))   # tests are counted
PROJECT = json.loads((ROOT / "docs" / "data" / "project.json").read_text(encoding="utf-8"))


@pytest.fixture()
def repo(tmp_path):
    """A throw-away copy of just the files sync_docs reads or writes, so a test can break them freely."""
    for rel in COPIED:
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, dest)
    return tmp_path


def edit(repo: Path, rel: str, fn):
    path = repo / rel
    text = path.read_text(encoding="utf-8")
    new = fn(text)
    assert new != text, "the edit changed nothing, so the test would prove nothing"
    path.write_text(new, encoding="utf-8")


def edit_project(repo: Path, fn):
    data = json.loads((repo / "docs/data/project.json").read_text(encoding="utf-8"))
    fn(data)
    (repo / "docs/data/project.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------- the real repository
def test_every_copy_in_the_repository_is_in_step():
    assert sync_docs.run(ROOT, check=True, say=lambda *_: None) == [], "run `python tools/sync_docs.py` and commit"


def test_the_command_line_check_passes_and_a_stale_copy_makes_it_fail(repo):
    ok = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_docs.py"), "--check"], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert ok.returncode == 0, ok.stderr
    edit(repo, "README.md", lambda t: t.replace("| language |", "| LANGUAGE |", 1))
    bad = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_docs.py"), "--check", "--root", str(repo)], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert bad.returncode == 1 and "out of date: README.md" in bad.stdout and "sync_docs.py" in bad.stderr
    fixed = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_docs.py"), "--root", str(repo)], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert fixed.returncode == 0 and "updated: README.md" in fixed.stdout
    again = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_docs.py"), "--check", "--root", str(repo)], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert again.returncode == 0


def test_the_real_data_file_is_valid_and_matches_pyproject():
    assert sync_docs.validate_project(PROJECT, ROOT) == []


def test_running_it_twice_changes_nothing(repo):
    first = sync_docs.run(repo, check=False, say=lambda *_: None)
    assert first == []                                        # the repository is already in step
    snapshot = {rel: (repo / rel).read_bytes() for rel in COPIED}
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert snapshot == {rel: (repo / rel).read_bytes() for rel in COPIED}


# ------------------------------------------------------------------------------------------------------------- drift is noticed, and fixed
def test_changing_one_english_sentence_makes_only_the_english_copies_stale(repo):
    def go(data):
        data["capabilities"][0]["text"]["en"] += " Extra."
    edit_project(repo, go)
    assert sorted(sync_docs.run(repo, check=True, say=lambda *_: None)) == ["README.md", "docs/index.html"]
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert "Extra." in (repo / "README.md").read_text(encoding="utf-8")
    assert "Extra." in (repo / "docs/index.html").read_text(encoding="utf-8")
    assert "Extra." not in (repo / "README.zh-Hant.md").read_text(encoding="utf-8")
    assert sync_docs.run(repo, check=True, say=lambda *_: None) == []


def test_changing_one_chinese_sentence_makes_the_chinese_readme_and_the_page_stale(repo):
    edit_project(repo, lambda d: d["capabilities"][1]["text"].update(zh=d["capabilities"][1]["text"]["zh"] + "（新）"))
    assert sorted(sync_docs.run(repo, check=True, say=lambda *_: None)) == ["README.zh-Hant.md", "docs/index.html"]


def test_a_highlight_goes_to_the_page_only(repo):
    edit_project(repo, lambda d: d["highlights"][2]["title"].update(en="It does not last forever"))
    assert sync_docs.run(repo, check=True, say=lambda *_: None) == ["docs/index.html"]


def test_a_hand_edit_inside_a_generated_region_is_overwritten(repo):
    edit(repo, "docs/index.html", lambda t: t.replace("<dl class=\"caps\">", "<dl class=\"caps\"><b>vandal</b>", 1))
    assert sync_docs.run(repo, check=True, say=lambda *_: None) == ["docs/index.html"]
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert "vandal" not in (repo / "docs/index.html").read_text(encoding="utf-8")


def test_text_outside_the_regions_is_never_touched(repo):
    for rel in ("README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "docs/index.html"):
        edit(repo, rel, lambda t: t.replace("<!-- sync:python-floor -->", "MY OWN WORDS <!-- sync:python-floor -->", 1))
    sync_docs.run(repo, check=False, say=lambda *_: None)
    for rel in ("README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "docs/index.html"):
        assert "MY OWN WORDS <!-- sync:python-floor -->" in (repo / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------- derived values follow their real source
def test_the_python_floor_follows_pyproject(repo):
    edit(repo, "pyproject.toml", lambda t: t.replace('requires-python = ">=3.10"', 'requires-python = ">=3.11"'))
    assert set(sync_docs.run(repo, check=True, say=lambda *_: None)) == {"README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "docs/index.html"}
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert "**Python <!-- sync:python-floor -->3.11<!-- /sync:python-floor --> or newer**" in (repo / "README.md").read_text(encoding="utf-8")
    assert "≥ 3.11" in (repo / "docs/index.html").read_text(encoding="utf-8")


def test_a_library_minimum_follows_pyproject_in_every_copy(repo):
    edit(repo, "pyproject.toml", lambda t: t.replace("textual>=4.0.0", "textual>=4.1.0"))
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert "Textual 4.1.0" in (repo / "README.md").read_text(encoding="utf-8")
    assert "Textual 4.1.0" in (repo / "README.zh-Hant.md").read_text(encoding="utf-8")
    assert "≥ 4.1.0" in (repo / "docs/index.html").read_text(encoding="utf-8")
    assert "4.0.0" not in (repo / "README.md").read_text(encoding="utf-8")


def test_the_settings_count_follows_the_options_file(repo):
    edit(repo, "zinc/options.py", lambda t: t + '\n_ALL.append(\n    _o("zzz_new_setting", "visitor", "basic", "bool", True, "新設定", "測試用"))\n')
    sync_docs.run(repo, check=False, say=lambda *_: None)
    n = sync_docs.derive(repo)["settings"]
    assert n == sync_docs.derive(ROOT)["settings"] + 1
    for rel, needle in (("README.md", f"| {n} settings"), ("README.zh-Hant.md", f"| {n} 項設定"), ("docs/index.html", f"<b data-fact=\"settings\"><!-- sync:settings -->{n}<")):
        assert needle in (repo / rel).read_text(encoding="utf-8"), rel


def test_the_settings_count_is_the_real_number_of_options():
    from zinc.options import OPTIONS
    assert sync_docs.derive(ROOT)["settings"] == len(OPTIONS)


def test_the_tested_pythons_follow_ci_plan(monkeypatch, repo):
    monkeypatch.setattr(ci_plan, "TEST_PYTHONS", ["3.10", "3.12", "3.14"])
    monkeypatch.setattr(ci_plan, "CHEAP_PYTHONS", ["3.10", "3.14"])
    sync_docs.run(repo, check=False, say=lambda *_: None)
    en, zh = (repo / "README.md").read_text(encoding="utf-8"), (repo / "README.zh-Hant.md").read_text(encoding="utf-8")
    region = lambda text, name: re.search(rf"<!-- sync:{name} -->(.*?)<!-- /sync:{name} -->", text).group(1)
    assert region(en, "pythons-slash") == "3.10 / 3.12 / 3.14" and region(zh, "pythons-slash") == "3.10／3.12／3.14"
    assert region(en, "pythons-range") == "3.10–3.14"
    assert region(en, "pythons-cheap") == "3.10 and 3.14" and region(zh, "pythons-cheap") == "3.10 與 3.14"
    assert "Tested on 3.10, 3.12 and 3.14." in en and "在 3.10、3.12、3.14 上測試過" in bare((repo / "docs/index.html").read_text(encoding="utf-8"))


def test_ci_plan_really_runs_the_versions_the_docs_will_claim():
    assert ci_plan.TEST_PYTHONS[0] == sync_docs.read_pyproject(ROOT)["python"], "the oldest tested Python must be the one pyproject promises"
    assert ci_plan.CHEAP_PYTHONS == [ci_plan.TEST_PYTHONS[0], ci_plan.TEST_PYTHONS[-1]]
    release = ci_plan.plan({"EVENT": "push", "REF": "refs/tags/v9.9.9"})
    assert [j["python"] for j in release["test_matrix"] if j.get("floor")] == [ci_plan.FLOOR_PYTHON]
    cheap = ci_plan.plan({"EVENT": "push", "REF": "refs/heads/main"})
    on_linux = lambda plan: sorted({j["python"] for j in plan["test_matrix"] if j["os"] == "ubuntu-latest"})
    assert on_linux(release) == sorted(ci_plan.TEST_PYTHONS)
    assert on_linux(cheap) == sorted(ci_plan.CHEAP_PYTHONS)
    os_jobs = {j["os"]: j["python"] for j in release["test_matrix"] if j["os"] != "ubuntu-latest"}
    assert os_jobs == {"windows-latest": ci_plan.OS_PYTHON, "macos-latest": ci_plan.OS_PYTHON}      # the README says which Python they run


def test_my_small_pyproject_reader_agrees_with_a_real_toml_parser():
    tomllib = pytest.importorskip("tomllib")                  # Python 3.11+; the reader itself must also work on 3.10
    real = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    mine = sync_docs.read_pyproject(ROOT)
    pin = lambda items: {re.match(r"[A-Za-z0-9_.-]+", i).group(0).lower(): re.search(r">=\s*([0-9][0-9A-Za-z.]*)", i).group(1) for i in items}
    assert mine["dependencies"] == pin(real["dependencies"])
    assert list(mine["dependencies"]) == [re.match(r"[A-Za-z0-9_.-]+", i).group(0).lower() for i in real["dependencies"]]       # same order
    assert mine["extras"] == {k: pin(v) for k, v in real["optional-dependencies"].items()}
    assert mine["python"] == re.search(r"(\d+\.\d+)", real["requires-python"]).group(1)


# ------------------------------------------------------------------------------------------------------------- nothing is typed in by hand
def outside_regions(text: str) -> str:
    return re.sub(r"<!-- sync:([a-z0-9-]+) -->.*?<!-- /sync:\1 -->", "", text, flags=re.S)


@pytest.mark.parametrize("rel", ["README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "docs/index.html"])
def test_no_python_version_or_count_is_left_typed_by_hand(rel):
    rest = outside_regions((ROOT / rel).read_text(encoding="utf-8"))
    for floor in re.findall(r"Python 3\.\d+|3\.1\d\b", rest):
        pytest.fail(f"{rel} has {floor!r} outside a sync region: it will drift")
    assert not re.search(r"~\s?\d+ settings|約 \d+ 項", rest), f"{rel} types the settings count by hand"
    for lib in ("aiohttp", "textual", "segno"):
        assert not re.search(rf"{lib} \d+\.\d+", rest, flags=re.I), f"{rel} types the minimum version of {lib} by hand"


def test_the_stack_is_checked_against_pyproject_both_ways():
    pj = sync_docs.read_pyproject(ROOT)
    libs = {s["id"] for s in PROJECT["stack"] if s["kind"] == "library"}
    assert libs == set(pj["dependencies"])
    assert {s["id"] for s in PROJECT["stack"] if s["kind"] == "optional"} == set(pj["extras"]["geo"])
    assert "pytest" in pj["extras"]["dev"] and next(s for s in PROJECT["stack"] if s["id"] == "pytest")["kind"] == "tooling"


# ------------------------------------------------------------------------------------------------------------- the generated text
def test_every_capability_and_highlight_reaches_each_place_it_belongs():
    readme, zh, page = (ROOT / "README.md").read_text(encoding="utf-8"), (ROOT / "README.zh-Hant.md").read_text(encoding="utf-8"), \
        (ROOT / "docs/index.html").read_text(encoding="utf-8")
    for c in PROJECT["capabilities"]:
        assert f"**{c['title']['en']}**" in readme and f"**{c['title']['zh']}**" in zh
        assert c["title"]["en"] in page and c["title"]["zh"] in page
    for h in PROJECT["highlights"]:
        assert f"<!-- sync:highlight-{h['id']} -->" in page and h["title"]["zh"] in page
    for s in PROJECT["stack"]:
        assert s["url"] in readme and s["url"] in zh and s["url"] in page


def test_the_heading_above_the_highlights_says_how_many_there_are():
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    n = len(PROJECT["highlights"])
    en = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight"}[n]
    zh = {1: "一", 2: "兩", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八"}[n]
    assert f"{en} things it's good at" in page and f"做得不錯的{zh}件事" in page
    assert page.count('<article class="feat ') == n


def test_html_is_escaped_and_markdown_is_left_alone(repo):
    def go(data):
        data["capabilities"][0]["text"]["en"] = 'Fish & chips, "quoted", `code & more`, *stress*'
    edit_project(repo, go)
    sync_docs.run(repo, check=False, say=lambda *_: None)
    page = (repo / "docs/index.html").read_text(encoding="utf-8")
    assert 'Fish &amp; chips, "quoted", <code>code &amp; more</code>, <em>stress</em>' in page
    assert 'Fish & chips, "quoted", `code & more`, *stress*' in (repo / "README.md").read_text(encoding="utf-8")


def top_folder(rel: str) -> str:
    """The first part of a path as the OS wrote it: COPIED is built with str(Path), so on Windows it holds `tests\\test_x.py`, not `tests/test_x.py`.
    PureWindowsPath reads both separators on every OS, which is what lets Linux catch a split("/") here."""
    return PureWindowsPath(rel).parts[0]


def test_the_first_part_of_a_path_is_found_with_either_separator():
    assert top_folder("tests/test_x.py") == "tests" and top_folder("tests\\test_x.py") == "tests"
    assert top_folder("README.md") == "README.md" and top_folder("docs\\data/faq.json") == "docs"


def test_the_mutation_runner_copies_every_file_the_sync_tests_need():
    """Each mutant runs in a copy of the project. CONTRIBUTING.md was not in that copy, so every test that uses the `repo` fixture
    failed in its setup there, and a setup error looks exactly like "the tests noticed the bug": the mutants of this file were
    all reported killed, for the wrong reason."""
    in_every_copy = {"zinc", "tests", *mutate.COPIED_DIRS, *mutate.COPIED_FILES}
    for rel in (*COPIED, *(r.replace("/", "\\") for r in COPIED)):          # as Linux spells it, and as the Windows run spells it
        assert top_folder(rel) in in_every_copy, f"{rel} is not in the mutation runner's copy"


def test_a_star_or_a_tilde_inside_backticks_is_code_not_emphasis(repo):
    """A weight is written `url*3`. The renderer used to run the emphasis rule over the finished <code> tags, so two weights in one
    sentence came out as <code><em>3</code>, <code></em>5</code>: broken markup, and the website's own translation check noticed."""
    def go(data):
        data["capabilities"][0]["text"]["en"] = "Weights (`*3`, `*5`), a `a~~b~~c`, and *stress `x` here*, ~~gone~~"
    edit_project(repo, go)
    sync_docs.run(repo, check=False, say=lambda *_: None)
    page = (repo / "docs/index.html").read_text(encoding="utf-8")
    assert "Weights (<code>*3</code>, <code>*5</code>), a <code>a~~b~~c</code>, and <em>stress <code>x</code> here</em>, <s>gone</s>" in page
    assert "<code><em>" not in page and "</em>5</code>" not in page
    assert "Weights (`*3`, `*5`), a `a~~b~~c`, and *stress `x` here*, ~~gone~~" in (repo / "README.md").read_text(encoding="utf-8")


def test_the_page_block_is_indented_like_the_marker_so_the_file_stays_readable(repo):
    page = (repo / "docs/index.html").read_text(encoding="utf-8").splitlines()
    start = next(i for i, l in enumerate(page) if "<!-- sync:capabilities -->" in l)
    indent = re.match(r"\s*", page[start]).group(0)
    end = next(i for i, l in enumerate(page) if "<!-- /sync:capabilities -->" in l)
    assert end - start > 20 and indent
    assert all(l.startswith(indent) for l in page[start + 1:end] if l.strip())
    assert page[end].startswith(indent)


def test_the_bilingual_pairs_the_generator_writes_are_pairs():
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    block = re.search(r"<!-- sync:stack -->(.*?)<!-- /sync:stack -->", page, flags=re.S).group(1)
    assert len(re.findall(r'<span lang="en">', block)) == len(re.findall(r'<span lang="zh-Hant">', block)) == 2 * len(PROJECT["stack"])
    for m in re.finditer(r'<span lang="en">(.*?)</span><span lang="zh-Hant">(.*?)</span>', block):
        assert not re.search(r"[一-鿿]", m.group(1)) and re.search(r"[一-鿿]", m.group(2))


# ------------------------------------------------------------------------------------------------------------- broken markers and broken data
@pytest.mark.parametrize("rel,names", [
    ("README.md", ["capabilities", "stack", "python-floor", "pythons-slash", "pythons-range", "pythons-cheap", "python-floor-job", "python-os-job", "deps-min"]),
    ("README.zh-Hant.md", ["capabilities", "stack", "python-floor", "pythons-slash", "pythons-range", "pythons-cheap", "python-floor-job", "python-os-job", "deps-min"]),
    ("CONTRIBUTING.md", ["python-floor"]),
    ("docs/index.html", ["capabilities", "stack", "python-floor", "settings"] + [f"highlight-{h['id']}" for h in PROJECT["highlights"]]),
])
def test_deleting_a_region_is_an_error_not_a_silent_skip(repo, rel, names):
    original = (repo / rel).read_bytes()                       # `repo` is already a throw-away copy: put this one file back between the names
    for name in names:                                         # (copying the whole project for every name took 22 s on Windows, and proved nothing more)
        (repo / rel).write_bytes(original)
        edit(repo, rel, lambda t, n=name: re.sub(rf"<!-- /?sync:{n} -->", "", t))
        with pytest.raises(sync_docs.SyncError, match=re.escape(name)):
            sync_docs.run(repo, check=True, say=lambda *_: None)


def test_a_region_in_the_wrong_file_or_with_a_wrong_name_is_an_error(repo):
    edit(repo, "CONTRIBUTING.md", lambda t: t + "\n<!-- sync:capabilities -->\n<!-- /sync:capabilities -->\n")
    with pytest.raises(sync_docs.SyncError, match="unknown region"):
        sync_docs.run(repo, check=True, say=lambda *_: None)


@pytest.mark.parametrize("breakage,message", [
    (lambda t: t + "\n<!-- sync:python-floor -->\n", "never closed"),
    (lambda t: t + "\n<!-- /sync:python-floor -->\n", "not open"),
    (lambda t: t + "\n<!-- sync:python-floor --><!-- sync:python-floor --><!-- /sync:python-floor --><!-- /sync:python-floor -->\n", "starts inside"),
])
def test_unbalanced_markers_are_refused(repo, breakage, message):
    edit(repo, "CONTRIBUTING.md", breakage)
    with pytest.raises(sync_docs.SyncError, match=message):
        sync_docs.run(repo, check=True, say=lambda *_: None)


def test_a_block_region_that_does_not_start_its_own_line_is_refused(repo):
    edit(repo, "docs/index.html", lambda t: t.replace("<!-- sync:stack -->", "text <!-- sync:stack -->", 1))
    with pytest.raises(sync_docs.SyncError, match="its own line"):
        sync_docs.run(repo, check=True, say=lambda *_: None)


def test_a_block_region_may_exist_only_once(repo):
    edit(repo, "README.md", lambda t: t + "\n<!-- sync:stack -->\n<!-- /sync:stack -->\n")
    with pytest.raises(sync_docs.SyncError, match="exactly one sync:stack"):
        sync_docs.run(repo, check=True, say=lambda *_: None)


def bad(mutate):
    data = copy.deepcopy(PROJECT)
    mutate(data)
    return sync_docs.validate_project(data, ROOT)


@pytest.mark.parametrize("name,mutate,expect", [
    ("no zh key", lambda d: d["highlights"][0]["title"].pop("zh"), "needs exactly the keys"),
    ("extra key", lambda d: d["highlights"][0]["title"].update(fr="x"), "needs exactly the keys"),
    ("empty en", lambda d: d["highlights"][0]["text"].update(en="  "), "empty"),
    ("spaces", lambda d: d["highlights"][0]["text"].update(en=" hi "), "spaces at the ends"),
    ("zh with no Chinese", lambda d: d["highlights"][0]["text"].update(zh="only english"), "no Chinese"),
    ("en with Chinese", lambda d: d["highlights"][0]["text"].update(en="has 中文 inside"), "Chinese text in the English"),
    ("unknown placeholder", lambda d: d["capabilities"][0]["text"].update(en="{nope} here"), "unknown placeholder"),
    ("pipe breaks a table", lambda d: d["capabilities"][0]["text"].update(en="a | b"), "one of < > |"),
    ("angle bracket", lambda d: d["capabilities"][0]["text"].update(en="a <b> c"), "one of < > |"),
    ("line break", lambda d: d["capabilities"][0]["text"].update(en="a\nb"), "one of < > |"),
    ("unbalanced code", lambda d: d["capabilities"][0]["text"].update(en="a `b c"), "unbalanced"),
    ("unbalanced emphasis", lambda d: d["capabilities"][0]["text"].update(en="a *b c"), "unbalanced"),
    ("bold is not supported", lambda d: d["capabilities"][0]["text"].update(en="a **b** c"), "bold"),
    ("an asterisk outside the code is still unbalanced", lambda d: d["capabilities"][0]["text"].update(en="a *b `c*d` e"), "unbalanced"),
    ("strike-through left open outside the code", lambda d: d["capabilities"][0]["text"].update(en="a ~~b `c~~d` e"), "strike"),
    ("NUL is the renderer's bookmark", lambda d: d["capabilities"][0]["text"].update(en="a\x000\x00 b"), "one of < > |"),
    ("duplicate id", lambda d: d["capabilities"][1].update(id=d["capabilities"][0]["id"]), "appears twice"),
    ("odd id", lambda d: d["capabilities"][1].update(id="Has Space"), "id must be"),
    ("unknown kind", lambda d: d["stack"][1].update(kind="magic"), "kind"),
    ("http link", lambda d: d["stack"][1].update(url="http://docs.aiohttp.org/"), "https://"),
    ("query in link", lambda d: d["stack"][1].update(url="https://docs.aiohttp.org/?x=1"), "https://"),
    ("credentials in link", lambda d: d["stack"][1].update(url="https://a:b@docs.aiohttp.org/"), "https://"),
    ("javascript link", lambda d: d["stack"][1].update(url="javascript:alert(1)"), "https://"),
    ("missing kind label", lambda d: d["kinds"].pop("tooling"), "kinds"),
    ("library not in pyproject", lambda d: d["stack"].append({"id": "flask", "kind": "library", "name": "Flask", "url": "https://flask.palletsprojects.com/",
                                                             "role": {"en": "x", "zh": "中"}}), "does not have it"),
    ("pyproject library missing here", lambda d: d["stack"].pop(1), "project.json does not list it"),
    ("tooling listed as library", lambda d: d["stack"][8].update(kind="library"), "development tool"),
    ("empty section", lambda d: d.update(highlights=[]), "non-empty"),
])
def test_a_broken_data_file_is_refused_with_a_sentence_that_says_why(name, mutate, expect):
    problems = bad(mutate)
    assert problems, f"{name}: accepted"
    assert any(expect in p for p in problems), (name, problems)


def test_asterisks_and_tildes_inside_backticks_are_accepted():
    for en in ("weights `*3` and `*5`", "a `**` b", "`~~` alone", "*stress* and `*3`"):
        assert not bad(lambda d: d["capabilities"][0]["text"].update(en=en)), en


def test_a_wrong_schema_is_refused():
    assert sync_docs.validate_project({"schema": 2}) == ["project.json: schema must be 1"]
    assert sync_docs.validate_project([]) == ["project.json: schema must be 1"]


def test_an_invalid_data_file_stops_the_run_before_any_file_is_written(repo):
    before = {rel: (repo / rel).read_bytes() for rel in COPIED}
    edit_project(repo, lambda d: d["capabilities"][0]["text"].pop("zh"))
    with pytest.raises(sync_docs.SyncError, match="not valid"):
        sync_docs.run(repo, check=False, say=lambda *_: None)
    assert {rel: (repo / rel).read_bytes() for rel in COPIED if rel != "docs/data/project.json"} == \
           {rel: b for rel, b in before.items() if rel != "docs/data/project.json"}


def test_exit_codes_tell_the_three_outcomes_apart(repo, capsys):
    assert sync_docs.main(["--check", "--root", str(repo)]) == 0
    edit(repo, "README.md", lambda t: t.replace("| language |", "| LANGUAGE |", 1))
    assert sync_docs.main(["--check", "--root", str(repo)]) == 1
    (repo / "docs/data/project.json").write_text("{not json", encoding="utf-8")
    assert sync_docs.main(["--check", "--root", str(repo)]) == 2
    assert "project.json" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------------- the FQA
FAQ = json.loads((ROOT / "docs" / "data" / "faq.json").read_text(encoding="utf-8"))
UNFILLED = re.compile(r"\{[a-z][a-z0-9_]*\}")


def bare(text: str) -> str:
    """The text as a reader sees it: the invisible sync markers taken out."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def edit_faq(repo: Path, fn):
    data = json.loads((repo / "docs/data/faq.json").read_text(encoding="utf-8"))
    fn(data)
    (repo / "docs/data/faq.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def item(data: dict, ident: str) -> dict:
    return next(i for i in data["items"] if i["id"] == ident)


def fails_with(repo: Path, needle: str):
    with pytest.raises(sync_docs.SyncError) as info:
        sync_docs.run(repo, check=False, say=lambda *_: None)
    assert needle in str(info.value), str(info.value)


def test_the_real_faq_is_valid_and_every_pointer_in_it_is_real():
    assert sync_docs.validate_faq(FAQ, ROOT) == []
    assert len(FAQ["items"]) >= 20


def test_a_placeholder_with_a_digit_is_recognised_not_leaked():
    """{pbkdf2} has a digit in it. A pattern that stops at letters let it through to the page as literal text."""
    assert sync_docs.PLACEHOLDER.findall("{pbkdf2} {token_min} {x2}") == ["pbkdf2", "token_min", "x2"]
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    for rel in ("README.md", "README.zh-Hant.md", "CONTRIBUTING.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        if rel == "CONTRIBUTING.md":                                           # it shows a `{file}` template and, in "Adding a language", the `{tests}` kind of placeholder, on purpose
            text = text.replace("{file}", "")
            text = re.sub(r"## Adding a language to the website.*?(?=\n## )", "", text, flags=re.S)
        assert not UNFILLED.findall(text), rel
    assert not UNFILLED.findall(page)


@pytest.mark.parametrize("heading, slug", [
    ("How it stays safe", "how-it-stays-safe"),
    ("Limits you inherit from Cloudflare Quick Tunnels", "limits-you-inherit-from-cloudflare-quick-tunnels"),
    ("安全承諾（以及不可調的底線）", "安全承諾以及不可調的底線"),
    ("CI 與發版（`.github/workflows/ci.yml`）", "ci-與發版githubworkflowsciyml"),
    ("What you can do", "what-you-can-do"),
    ("snake_case stays", "snake_case-stays"),
])
def test_github_anchors_are_worked_out_the_way_github_does(heading, slug):
    assert sync_docs.github_slug(heading) == slug


def test_a_heading_inside_a_code_block_is_not_a_heading():
    text = "# Top\nintro\n```bash\n# 1) install cloudflared\n```\n## Next\nbody\n"
    assert [(lvl, h) for lvl, h, _ in sync_docs.md_sections(text)] == [(1, "Top"), (2, "Next")]


def test_a_section_runs_to_the_next_heading_of_the_same_or_higher_level():
    text = "## A\none\n### A1\ntwo\n## B\nthree\n"
    body = {h: b for _, h, b in sync_docs.md_sections(text)}
    assert "two" in body["A"] and "three" not in body["A"] and "one" not in body["A1"]


def test_a_renamed_heading_breaks_the_build_instead_of_leaving_a_dead_link(repo):
    edit(repo, "README.md", lambda t: t.replace("## How it stays safe", "## How it is kept safe", 1))
    fails_with(repo, "How it stays safe")


def test_a_renamed_chinese_heading_is_noticed_too(repo):
    edit(repo, "README.zh-Hant.md", lambda t: t.replace("## 使用\n", "## 怎麼用\n", 1))
    fails_with(repo, "使用")


def test_two_headings_with_the_same_name_make_the_link_ambiguous(repo):
    edit(repo, "README.md", lambda t: t + "\n## Using it\nagain\n")
    fails_with(repo, "2 headings")


def test_a_document_that_went_missing_is_an_error(repo):
    (repo / "README.zh-Hant.md").unlink()
    with pytest.raises(sync_docs.SyncError):
        sync_docs.run(repo, check=False, say=lambda *_: None)


def test_a_quote_that_was_reworded_in_the_document_is_caught(repo):
    edit(repo, "README.md", lambda t: t.replace("generic card", "plain card", 1))
    fails_with(repo, "generic card")


def test_the_chinese_quote_is_checked_against_the_chinese_document(repo):
    edit(repo, "README.zh-Hant.md", lambda t: t.replace("通用卡片", "預設卡片", 1))
    fails_with(repo, "通用卡片")


def test_a_quote_must_come_from_under_its_own_heading_not_just_anywhere_in_the_file(repo):
    """The sentence exists in the README, but in "Limits", not in "How it stays safe", where the answer says it is."""
    assert "hundreds is untested" in (repo / "README.md").read_text(encoding="utf-8")
    edit_faq(repo, lambda d: item(d, "previews")["see"][0]["quote"].update(en="hundreds is untested"))
    fails_with(repo, "hundreds is untested")


def test_a_page_link_needs_a_real_section_on_the_page(repo):
    edit(repo, "docs/index.html", lambda t: t.replace('id="faq-suffix"', 'id="faq-sfx"', 1))
    fails_with(repo, "faq-suffix")


def test_an_id_that_appears_twice_on_the_page_is_not_a_valid_link_target(repo):
    edit(repo, "docs/index.html", lambda t: t.replace('<section class="sec" id="name"', '<section class="sec" id="try"', 1))
    fails_with(repo, 'id="try"')


@pytest.mark.parametrize("change, needle", [
    (lambda d: d["docs"].update({"unused-doc": d["docs"]["readme-can"]}), "no question uses it"),
    (lambda d: d["pages"].update({"unused-page": {"en": "x", "zh": "用不到"}}), "no question uses it"),
    (lambda d: d["items"].append(dict(d["items"][0])), "appears twice"),
    (lambda d: item(d, "tui").update(id="Bad Id"), "lowercase"),
    (lambda d: item(d, "tui")["see"].append("nope"), "docs has no 'nope'"),
    (lambda d: item(d, "tui")["see"].append("page:nowhere"), "pages has no 'nowhere'"),
    (lambda d: item(d, "tui")["q"].pop("zh"), "needs exactly the keys"),
    (lambda d: item(d, "tui")["a"].update(en="Uses {zinc2} here"), "unknown placeholder"),
    (lambda d: item(d, "tui")["q"].update(en="How many {stars}?"), "unknown placeholder"),
    (lambda d: item(d, "tui")["a"].update(zh="Only English here"), "no Chinese"),
    (lambda d: item(d, "tui")["a"].update(en="Chinese 中文 in English"), "Chinese text in the English side"),
    (lambda d: item(d, "tui")["a"].update(en="a <b>tag</b>"), "< > |"),
    (lambda d: d["docs"]["readme-can"]["en"].update(file="../README.md"), "top folder"),
    (lambda d: d.update(schema=2), "schema must be 1"),
])
def test_a_broken_faq_file_is_refused_with_a_reason(repo, change, needle):
    edit_faq(repo, change)
    fails_with(repo, needle)


def test_a_see_entry_with_a_quote_on_a_page_link_is_refused():
    broken = json.loads(json.dumps(FAQ))
    item(broken, "tui")["see"] = [{"ref": "page:try", "quote": {"en": "x", "zh": "y"}}]
    assert any("cannot have a quote" in e for e in sync_docs.validate_faq(broken))


def test_changing_one_answer_makes_the_page_stale_and_the_sync_fixes_it(repo):
    edit_faq(repo, lambda d: item(d, "quick")["a"].update(en=item(d, "quick")["a"]["en"] + " Truly."))
    assert sorted(sync_docs.run(repo, check=True, say=lambda *_: None)) == ["TEACHING.md", "docs/index.html"]       # the guide for assistants quotes every answer too
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert "Truly." in (repo / "docs/index.html").read_text(encoding="utf-8")
    assert "Truly." in (repo / "TEACHING.md").read_text(encoding="utf-8")
    assert sync_docs.run(repo, check=True, say=lambda *_: None) == []


def plain(text: str) -> str:
    """The text as a reader sees it: no backticks, and no emphasis or strike-through marks, except the `*3` inside code, which is the text."""
    parts = re.split(r"(`[^`]*`)", text)
    return "".join(part[1:-1] if i % 2 else re.sub(r"[*~]", "", part) for i, part in enumerate(parts))


def test_every_question_reaches_the_page_in_both_languages_with_its_own_anchor():
    import html as html_lib
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    seen_text = html_lib.unescape(re.sub(r"<[^>]+>", "", page))
    ctx = sync_docs.derive(ROOT)
    for it in FAQ["items"]:
        assert f'<details class="qa" id="fqa-{it["id"]}">' in page
        for lang in ("en", "zh"):
            assert plain(sync_docs.fill(it["q"][lang], lang, ctx)) in seen_text, (it["id"], lang)
            answer = sync_docs.fill(it["a"][lang].replace("{stars}", ""), lang, ctx)
            assert plain(answer) in seen_text, (it["id"], lang, "the answer on the page is not the answer in faq.json")


def fqa_region(page: str) -> str:
    return re.search(r"<!-- sync:fqa -->(.*?)<!-- /sync:fqa -->", page, flags=re.S).group(1)


def test_every_details_link_lands_on_a_real_heading_in_the_document_of_the_same_language():
    """Checked on the finished page, with the anchors worked out again, so a bug in the generator cannot vouch for itself."""
    region = fqa_region((ROOT / "docs/index.html").read_text(encoding="utf-8"))
    base = sync_docs.BRANCH_URL
    seen = 0
    for lang, expect_file in (("en", "README.md"), ("zh-Hant", "README.zh-Hant.md")):
        for block in re.findall(rf'<div lang="{lang}">(.*?)</div>', region, flags=re.S):
            for href in re.findall(r'href="([^"]+)"', block):
                if href.startswith("#"):
                    continue
                assert href.startswith(base), href
                rel, _, anchor = href[len(base):].partition("#")
                assert rel == expect_file, f"{lang} answer links to {rel}"
                import urllib.parse
                heads = {sync_docs.github_slug(h) for _, h, _ in sync_docs.md_sections((ROOT / rel).read_text(encoding="utf-8"))}
                assert urllib.parse.unquote(anchor) in heads, f"{href} does not match any heading of {rel}"
                seen += 1
    assert seen >= 20


def test_the_star_count_is_a_hole_for_the_script_to_fill_never_a_typed_number():
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    assert page.count('data-needs="stars" hidden') == 2 and page.count('<b data-fact="stars"></b>') == 2
    with pytest.raises(sync_docs.SyncError, match="cannot be used here"):
        sync_docs.fill("{stars}", "en", sync_docs.derive(ROOT))                  # the READMEs have no script, so no star count there


def test_a_star_count_the_site_does_not_know_stays_hidden():
    script = (ROOT / "docs/script.js").read_text(encoding="utf-8")
    assert 'data-needs="stars"' in script and 'data-fact="stars"' in script


# ------------------------------------------------------------------------------------------------------------- numbers worked out from the code
def test_the_test_count_follows_the_tests(repo):
    n = sync_docs.derive(repo)["tests"]
    (repo / "tests" / "test_zzz_added.py").write_text("def test_a():\n    pass\n\n\nclass TestB:\n    def test_b(self):\n        pass\n\n\ndef helper():\n    pass\n", encoding="utf-8")
    assert sync_docs.derive(repo)["tests"] == n + 2                           # a method counts, a helper does not
    sync_docs.run(repo, check=False, say=lambda *_: None)
    en, zh = bare((repo / "README.md").read_text(encoding="utf-8")), bare((repo / "README.zh-Hant.md").read_text(encoding="utf-8"))
    assert f"{n + 2} test functions" in en and f"{n + 2} 個測試函式" in zh
    assert f"{n + 2} test functions" in en.split("## Develop")[1] and f"{n + 2} 個測試函式" in zh.split("## 開發")[1]        # in the second place it is said, too


def test_the_mutant_count_follows_mutate_py(repo):
    n = sync_docs.derive(repo)["mutants"]
    edit(repo, "tools/mutate.py", lambda t: t.replace("M: list[tuple[str, str, str, str, str, list[str]]] = [", 'M: list[tuple[str, str, str, str, str, list[str]]] = [\n    ("ZZ1", "a", "b", "c", "d", []),', 1))
    assert sync_docs.derive(repo)["mutants"] == n + 1
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert f"{n + 1} small deliberate bugs" in bare((repo / "README.md").read_text(encoding="utf-8"))
    assert f"{n + 1} 個小小的刻意錯誤" in bare((repo / "README.zh-Hant.md").read_text(encoding="utf-8"))
    assert f"{n + 1} bugs on purpose" in bare((repo / "docs/index.html").read_text(encoding="utf-8"))        # the FQA about stars


def test_the_pbkdf2_rounds_follow_secret_py_in_both_readmes_and_the_faq(repo):
    edit(repo, "zinc/secret.py", lambda t: t.replace("_ITER = 120_000", "_ITER = 150_000", 1))
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert "150,000 iterations" in bare((repo / "README.md").read_text(encoding="utf-8"))
    assert "15 萬次" in bare((repo / "README.zh-Hant.md").read_text(encoding="utf-8"))
    page = bare((repo / "docs/index.html").read_text(encoding="utf-8"))
    assert "150,000 rounds" in page and "迭代 15 萬 次" in page
    assert "120,000" not in page and "12 萬" not in page


def test_the_numbers_on_the_real_page_are_the_real_numbers():
    ctx = sync_docs.derive(ROOT)
    assert ctx["tests"] > 100 and ctx["mutants"] > 100 and ctx["pbkdf2"] >= 100_000
    page = bare((ROOT / "docs/index.html").read_text(encoding="utf-8"))
    assert f"{ctx['mutants']} bugs on purpose" in page and f"{ctx['tests']} test functions" in page
    assert f"{ctx['pbkdf2']:,} rounds" in page


@pytest.mark.parametrize("rel", ["README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "docs/index.html"])
def test_a_count_of_tests_mutants_or_rounds_is_never_typed_by_hand(rel):
    rest = re.sub(r"<!--.*?-->", "", outside_regions((ROOT / rel).read_text(encoding="utf-8")), flags=re.S)
    for pattern in (r"\d[\d,]*\s*(?:test functions|tests\b|mutants|deliberate bugs|bugs on purpose)", r"[~約]\s?\d+\s*(?:個|tests|mutants)",
                    r"\d+\s*(?:個測試|個變異|個小小的刻意)", r"\b\d{2,3}k iterations", r"\d{3},\d{3} (?:iterations|rounds)", r"\d+ 萬\s*次"):
        assert not re.search(pattern, rest), f"{rel} types a number that is worked out from the code: {re.search(pattern, rest).group(0)!r}"


# ------------------------------------------------------------------------------------------------------------- the "try it" screen
TUI = json.loads((ROOT / "docs" / "data" / "tui.json").read_text(encoding="utf-8"))


def test_every_key_of_the_real_screen_has_an_explanation_in_both_languages():
    assert sync_docs.check_tui_help(PROJECT, TUI) == []
    assert {k["action"] for k in TUI["keys"]} == set(PROJECT["tui_help"])


def test_a_new_key_without_an_explanation_fails_the_build(repo):
    edit(repo, "zinc/tui.py", lambda t: t.replace('Binding("k", "keys", "設定"),', 'Binding("k", "keys", "設定"), Binding("z", "zap", "電"),', 1))
    fails_with(repo, "'zap'")


def test_an_explanation_for_a_key_that_was_removed_fails_the_build(repo):
    edit_project(repo, lambda d: d["tui_help"].update(zap={"en": "Zap it.", "zh": "電它。"}))
    fails_with(repo, "tui_help.zap")


def test_a_renamed_key_label_reaches_the_data_and_the_page(repo):
    edit(repo, "zinc/tui.py", lambda t: t.replace('Binding("n", "new", "新增")', 'Binding("n", "new", "新建")', 1))
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert any(k["label"] == "新建" for k in json.loads((repo / "docs/data/tui.json").read_text(encoding="utf-8"))["keys"])
    assert '<code lang="zh-TW">新建</code>' in (repo / "docs/index.html").read_text(encoding="utf-8")


def test_a_changed_key_letter_reaches_the_keys_table(repo):
    edit(repo, "zinc/tui.py", lambda t: t.replace('Binding("y", "clone", "分身")', 'Binding("Y", "clone", "分身")', 1))
    sync_docs.run(repo, check=False, say=lambda *_: None)
    row = re.search(r'<tr data-action="clone">\s*<th scope="row"><kbd>(.*?)</kbd>', (repo / "docs/index.html").read_text(encoding="utf-8"))
    assert row and row.group(1) == "Y"


def test_the_keys_table_has_one_row_per_key_with_the_right_letter():
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    rows = dict(re.findall(r'<tr data-action="([a-z]+)">\s*<th scope="row"><kbd>(.*?)</kbd>', page))
    assert rows == {k["action"]: ("Ctrl+Q" if k["key"] == "ctrl+q" else k["key"]) for k in TUI["keys"]}


def test_the_simulator_data_is_the_real_data_and_says_which_version_made_it(repo):
    assert json.loads((ROOT / "docs/data/tui.json").read_text(encoding="utf-8")) == sync_docs.derive(ROOT)["tui"]
    edit(repo, "zinc/__init__.py", lambda t: re.sub(r'__version__ = "[^"]+"', '__version__ = "9.8.7"', t, count=1))
    sync_docs.run(repo, check=False, say=lambda *_: None)
    assert json.loads((repo / "docs/data/tui.json").read_text(encoding="utf-8"))["version"] == "9.8.7"
    assert "<!-- sync:tui-version -->9.8.7<!-- /sync:tui-version -->" in (repo / "docs/index.html").read_text(encoding="utf-8")


def test_the_settings_the_simulator_offers_are_all_of_them():
    assert len(TUI["options"]) == sync_docs.derive(ROOT)["settings"]


# ------------------------------------------------------------------------------------------------------------- what the documents say about the code
def test_the_footer_of_the_screen_drawing_in_the_readme_uses_the_real_labels():
    line = next(l for l in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if l.startswith(" n "))
    shown = [pair.split(" ", 1) for pair in line.strip().split("  ")]
    labels = {k["key"]: k["label"] for k in TUI["keys"]}
    assert len(shown) >= 10
    for key, label in shown:
        assert key in labels, f"the drawing shows a key ({key}) the screen does not have"
        assert labels[key].startswith(label), f"the drawing says {key} = {label!r}, the screen says {labels[key]!r}"


def test_what_the_documents_say_about_redirects_bots_and_defaults_is_true_of_the_code():
    opts = {o["key"]: o for o in TUI["options"]}
    assert opts["redirect_status"]["choices"] == ["302", "303", "307"] and opts["redirect_status"]["default"] == "302"
    assert set(opts["bot_response"]["choices"]) == {"card", "404"}                    # "a generic card, or a 404 if you prefer"
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    minutes = int(opts["default_ttl_min"]["default"])
    assert f"{minutes} minutes by default" in page and f"預設 {minutes} 分鐘" in page, "the page and the default lifetime disagree"
    assert (ROOT / "README.md").read_text(encoding="utf-8").count("302/303/307 only") == 1


def test_the_readmes_say_which_visitor_pages_show_the_target_and_the_code_agrees():
    server = (ROOT / "zinc" / "server.py").read_text(encoding="utf-8")
    shown_in = re.search(r"o\.show_preview and spec\.mode in \(([^)]*)\)", server)
    assert shown_in, "zinc/server.py no longer decides the preview card this way: update this test and the READMEs together"
    modes = re.findall(r'"([a-z]+)"', shown_in.group(1))
    for rel in ("README.md", "README.zh-Hant.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert all(f"`{m}`" in text.split("note")[0] + text or f"`{m}`" in text for m in modes), rel
        assert "visitor page shows where they are going" not in text and "訪客頁也會顯示他們要去哪" not in text


def test_a_number_in_the_page_text_is_marked_so_that_translations_can_use_a_placeholder(repo):
    sync_docs.run(repo, check=False, say=lambda *_: None)
    page = (repo / "docs/index.html").read_text(encoding="utf-8")
    n = sync_docs.derive(repo)["mutants"]
    assert f"<!-- n:mutants -->{n}<!-- /n:mutants --> bugs on purpose" in page
    assert re.search(r"<!-- n:tests -->\d+<!-- /n:tests --> test functions", page)
    assert "<!-- n:stars" not in page, "the star count is filled in by script, not by the build"
    assert not re.search(r"<!-- /?sync:[a-z-]+ -->[^<]*<!-- /?n:", page), "the two kinds of marker never nest (sync_docs would read it as a region inside a region)"
    assert sync_docs.fill("{mutants}", "en", sync_docs.derive(repo)) == str(n), "outside the page (README, terminal) a number is just a number"
