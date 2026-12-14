"""TEACHING.md is read by an AI that is about to teach a stranger how to use zinc, so a wrong key, a setting that does not exist or an on-screen word
quoted wrongly gets repeated to a person who trusts it. Two kinds of text are in it, and they are checked differently:

  * the lists between <!-- sync:... --> comments are generated from the same data as the program and the website, and tools/sync_docs.py --check
    (tests/test_sync_docs.py) keeps them in step; here we check that they are COMPLETE, i.e. that every key, mode, field, setting, preset, limit and
    answer there is in the file, and that nothing the real screen would contradict got in;
  * the words around them are by hand, and here each thing they name has to exist: a key that is a real key, an on-screen word that is really in
    the program, a limit and an answer that are really in the data, a setting that is really a setting, and the three settled decisions.

Everything is one function, `problems(text, contributing)`, so each way of getting it wrong is tried on the real file with one thing broken."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import mutate  # noqa: E402
import sync_docs  # noqa: E402

from tests.test_agent_files import settled_decisions, squash  # noqa: E402
from tests.test_contributing import dead_references, spans  # noqa: E402

RAW_URL = "https://raw.githubusercontent.com/zien0709/zinc/main/TEACHING.md"
HEADINGS = ["# Teaching zinc", "## What this file is, and how far to trust it", "## Who you are speaking for", "## How to teach", "## Before you start: find out",
            "## Install", "## Your first link, step by step", "### When it does not work", "## The terminal screen", "### Keys", "### Game modes",
            "### The new-link form", "## Settings", "### Presets", "### Every setting", "## What zinc cannot do, and what nobody has checked",
            "## Questions people ask", "## Things you must not do", "## When you do not know"]
REGIONS = re.compile(r"<!-- sync:([a-z-]+) -->(.*?)<!-- /sync:\1 -->", re.S)
SECRET_WARNING = "never ask a person to paste it into a chat"


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def data(name: str):
    return json.loads(read(f"docs/data/{name}.json"))


def by_hand(text: str) -> str:
    return REGIONS.sub("", text)


def by_hand_only(text: str) -> str:
    """The words written by hand, with the three inline numbers left in (they are generated, but they sit inside a sentence)."""
    return REGIONS.sub(lambda m: m.group(0) if m.group(1) in ("tests", "mutants", "settings", "tui-version") else "", text)


def region(text: str, name: str) -> str:
    return next(m.group(2) for m in REGIONS.finditer(text) if m.group(1) == name)


def screen_words() -> str:
    """Everything the program can put on the screen: the data the TUI is built from, and the source of every module that draws or words anything."""
    return read("docs/data/tui.json") + "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "zinc").glob("*.py")))


def problems(text: str, contributing: str) -> list[str]:
    found: list[str] = []
    tui, limits, faq = data("tui"), data("limits"), data("faq")
    options = {o["key"]: o for o in tui["options"]}
    mine = by_hand(text)
    # ---- the shape
    lines = text.splitlines()
    for h in HEADINGS:
        if h not in lines:
            found.append(f"missing heading {h!r}")
    at = [lines.index(h) for h in HEADINGS if h in lines]
    if at != sorted(at):
        found.append("the sections are out of order")
    # ---- the generated lists are complete
    try:
        keys, modes, form = region(text, "teach-keys"), region(text, "teach-modes"), region(text, "teach-form")
        presets, settings, lim, answers = region(text, "teach-presets"), region(text, "teach-settings"), region(text, "teach-limits"), region(text, "teach-faq")
    except StopIteration:
        return found + ["a generated list is missing from the file"]
    found += [f"the key {k['key']!r} is not in the list of keys" for k in tui["keys"] if f"| `{k['key']}` |" not in keys]
    found += [f"the game mode {m[1]!r} is not in the list of modes" for m in tui["modes"] if f"- `{m[1]}`:" not in modes]
    found += [f"the form field {f['id']!r} is not in the form" for f in tui["form"]["fields"] if f"- `{f['id']}` (" not in form]
    found += [f"the setting {k!r} is not in the list of settings" for k in options if f"- `{k}` (" not in settings]
    found += [f"the preset {p['name']!r} is not in the list of presets" for p in tui["presets"] if f"- `{p['name']}`:" not in presets]
    found += [f"the limit {i['id']!r} is not in the list of limits" for i in limits["items"] if f"(`{i['id']}`)" not in lim]
    for i in faq["items"]:
        has = f"(`{i['id']}`)" in answers
        if "{stars}" in i["a"]["en"]:
            if has:
                found.append(f"the answer {i['id']!r} needs the website's star counter and must not be in the file")
        elif not has:
            found.append(f"the answer {i['id']!r} is not in the list of answers")
    for k, o in options.items():
        line = next((ln for ln in settings.splitlines() if ln.startswith(f"- `{k}` (")), "")
        if o["per_link"] != (", per link)" in line.split(":", 1)[0] + ")"):
            found.append(f"the setting {k!r} is{' not' if o['per_link'] else ''} marked 'per link' but is{'' if o['per_link'] else ' not'} one that can be")
        if o["kind"] == "secret" and SECRET_WARNING not in line:
            found.append(f"the setting {k!r} holds a secret and its line does not say never to ask for it")
    if re.search(r"\(Here\b", keys):
        found.append("the list of keys repeats a remark that is true only of the website's demo screen")
    # ---- what is written by hand names real things
    letters = {k["key"] for k in tui["keys"]}
    for s in spans(mine):
        if len(s) == 1 and s.isalpha() and s not in letters:
            found.append(f"`{s}` is named as a key and is not a key of the screen")
        if s.startswith("ctrl+") and s not in letters:
            found.append(f"`{s}` is named as a key and is not a key of the screen")
        if re.fullmatch(r"[a-z]+(_[a-z0-9]+)+", s) and s not in options:
            found.append(f"`{s}` looks like a setting and there is no such setting")
        if re.fullmatch(r"ZINC_[A-Z_]+(=\S+)?( zinc)?", s) and s != "ZINC_<NAME>":
            var = s.split("=")[0].split()[0]
            if var[5:].lower() not in options and not re.search(rf"\b{var}\b", screen_words()):
                found.append(f"`{var}` is not an environment variable zinc reads")
        if s.endswith(".md") and "/" not in s and not (ROOT / s).is_file():
            found.append(f"`{s}` does not exist")
    for mode in (m[1] for m in tui["modes"]):
        if f"- `{mode}` " not in mine:
            found.append(f"the game mode {mode!r} is not explained in the words written by hand")
    corpus = screen_words()
    for word in re.findall(r"「([^」]+)」", mine):
        if word not in corpus:
            found.append(f"「{word}」 is quoted as something on the screen and nothing in the program says it")
    limit_ids, faq_ids = {i["id"] for i in limits["items"]}, {i["id"] for i in faq["items"]}
    for ident in re.findall(r"the limit `([a-z0-9-]+)`", mine) + re.findall(r"\| `([a-z0-9-]+)` \|\n", mine):
        if ident not in limit_ids:
            found.append(f"`{ident}` is named as a limit and there is no such limit")
    for ident in re.findall(r"the answers? `([a-z0-9-]+)`", mine):
        if ident not in faq_ids:
            found.append(f"`{ident}` is named as an answer and there is no such answer")
    for decision in settled_decisions(contributing):
        if decision not in squash(text):
            found.append(f"TEACHING.md does not repeat the settled decision {decision!r}")
    for need in ("zinc --version", "zinc --help-settings", "zinc --config-path", "README.md", "SECURITY.md", "ask them to paste an API key", "UNVERIFIED"):
        if need not in text:
            found.append(f"TEACHING.md does not mention {need!r}")
    for flag in ("--help-settings", "--config-path", "--version"):
        if flag in text and f'"{flag}"' not in read("zinc/__main__.py"):
            found.append(f"zinc has no {flag} flag")
    return found + dead_references(mine, ROOT)


def real() -> tuple[str, str]:
    return read("TEACHING.md"), read("CONTRIBUTING.md")


def test_the_real_file_has_nothing_wrong_with_it():
    assert problems(*real()) == []


def test_the_file_is_generated_from_the_data_by_the_sync_tool_and_the_mutation_runner_copies_it():
    """sync_docs fills the lists in; a mutant runs in a copy of the project, and without the file every mutant of this test would fail in its setup,
    which looks exactly like a caught bug."""
    project = sync_docs.load_project(ROOT)
    assert "TEACHING.md" in [t.path for t in sync_docs.targets(project)]
    assert "TEACHING.md" in mutate.COPIED_FILES
    assert set(sync_docs.TEACH_BLOCKS) <= {m.group(1) for m in REGIONS.finditer(read("TEACHING.md"))}


def test_a_person_can_find_the_file_from_the_readmes_and_from_the_notes_for_contributors():
    for rel in ("README.md", "README.zh-Hant.md"):
        assert RAW_URL in read(rel), rel
    assert "TEACHING.md" in read("AGENTS.md") and "TEACHING.md" in read("CONTRIBUTING.md")


def test_the_numbers_are_the_real_numbers_the_page_and_readme_use():
    """The three numbers the file lets an agent quote are the ones the README prints."""
    text = re.sub(r"<!-- /?sync:[a-z-]+ -->", "", by_hand_only(read("TEACHING.md")))
    ctx = sync_docs.derive(ROOT)
    assert f"{ctx['tests']} test functions" in text
    assert f"{ctx['mutants']} deliberate breakages" in text
    assert f"Do not read all {ctx['settings']} settings" in text


def test_the_secrets_in_the_settings_are_marked_and_the_marker_is_on_exactly_those():
    settings = region(read("TEACHING.md"), "teach-settings")
    secret = [o["key"] for o in data("tui")["options"] if o["kind"] == "secret"]
    assert len(secret) >= 3
    assert settings.count(SECRET_WARNING) == len(secret)


# ---- the checker itself has teeth
def broken(old: str, new: str, count: int = 1) -> list[str]:
    text, contributing = real()
    assert text.count(old) >= 1, f"{old!r} is not in TEACHING.md"
    return problems(text.replace(old, new, count), contributing)


def test_a_key_that_is_not_a_key_is_reported():
    assert any("is not a key" in p for p in broken("Press `n`. A form titled", "Press `a`. A form titled"))
    assert any("is not a key" in p for p in broken("Quitting zinc with `ctrl+q`", "Quitting zinc with `ctrl+w`"))


def test_a_word_quoted_as_on_screen_that_the_program_never_says_is_reported():
    assert any("nothing in the program says it" in p for p in broken("the button 「建立」", "the button 「新建」"))
    assert any("nothing in the program says it" in p for p in broken("「找不到 cloudflared」", "「無法找到 cloudflared」"))


def test_a_made_up_setting_or_variable_is_reported():
    assert any("no such setting" in p for p in broken("the setting `cloudflared_path`", "the setting `cloudflared_dir`"))
    assert any("not an environment variable" in p for p in broken("`ZINC_CLOUDFLARED`", "`ZINC_CLOUDFLARE`"))


def test_a_limit_or_answer_that_is_not_in_the_data_is_reported():
    assert any("no such limit" in p for p in broken("| `hides-nothing` |", "| `hides-everything` |"))
    assert any("no such limit" in p for p in broken("the limit `rules-do-not-combine`", "the limit `rules-combine`"))
    assert any("no such answer" in p for p in broken("the answer `confirm-page`", "the answer `confirm-pages`"))


def test_a_mode_that_is_not_explained_or_a_lost_settled_decision_is_reported():
    assert any("is not explained" in p for p in broken("- `door` lets the visitor pick a door.", "- door lets the visitor pick a door."))
    assert any("settled decision" in p for p in broken("A visitor is never forwarded by itself", "A visitor is sometimes forwarded by itself"))
    assert any("settled decision" in p for p in broken("says that zinc only forwards.**", "says that zinc forwards and more.**"))


def test_a_missing_or_reordered_section_is_reported():
    assert any("missing heading" in p for p in broken("## When you do not know", "## When you are unsure"))
    text, contributing = real()
    swapped = text.replace("## Install\n", "## @@\n").replace("## Settings\n", "## Install\n").replace("## @@\n", "## Settings\n")
    assert any("out of order" in p for p in problems(swapped, contributing))


def test_a_generated_list_that_lost_a_line_is_reported():
    text, contributing = real()
    setting = data("tui")["options"][0]["key"]
    line = next(ln for ln in text.splitlines() if ln.startswith(f"- `{setting}` ("))
    assert any(f"the setting {setting!r} is not in the list" in p for p in problems(text.replace(line, ""), contributing))
    key_line = next(ln for ln in text.splitlines() if ln.startswith("| `y` |"))
    assert any("'y' is not in the list of keys" in p for p in problems(text.replace(key_line, ""), contributing))
    limit = data("limits")["items"][0]["id"]
    assert any(f"the limit {limit!r}" in p for p in problems(text.replace(f"(`{limit}`)", ""), contributing))


def test_a_secret_that_lost_its_warning_or_a_demo_remark_that_came_back_is_reported():
    assert any("holds a secret" in p for p in broken("**A secret: never ask a person to paste it into a chat.**", "", count=1))
    assert any("demo screen" in p for p in broken("| Show a QR code of the link. |", "| Show a QR code of the link. (Here it is a picture only.) |"))


def test_the_star_joke_that_needs_the_website_is_kept_out_and_a_reference_to_a_missing_file_is_reported():
    text, contributing = real()
    assert "(`stars`)" not in text
    assert any("star counter" in p for p in problems(text.replace("(`beta`)", "(`beta`) (`stars`)", 1), contributing))
    assert any("does not exist" in p for p in broken("`SECURITY.md`", "`SECURITY-POLICY.md`"))
