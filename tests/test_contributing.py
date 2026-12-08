"""The "Adding a feature, step by step" section of CONTRIBUTING.md is a checklist people will follow without thinking, so it is
checked like code: every file, command, flag, mutant id and environment variable it names must exist, its six steps must all be
there in order, and the claims it makes about what fails must be true of the tools."""
from __future__ import annotations

import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HEADING = "## Adding a feature, step by step"
STEPS = ["### 1. Write the test first", "### 2. Change the code", "### 3. Update the single source of truth", "### 4. Run the tests",
         "### 5. Does it need a new mutant?", "### 6. Commit"]
FILE_RE = re.compile(r"^[\w./-]+\.(?:py|json|md|yml|html|js|svg)$")
KNOWN_FLAG_OWNERS = {"tools/sync_docs.py", "tools/mutate.py", "tools/site_data.py"}


def section(text: str) -> str:
    start = text.index(HEADING)
    nxt = re.search(r"^## ", text[start + len(HEADING):], re.M)
    return text[start:start + len(HEADING) + nxt.start()] if nxt else text[start:]


def spans(md: str) -> list[str]:
    """Inline code spans and fenced block lines, each as one string."""
    out = re.findall(r"(?<!`)`([^`\n]+)`(?!`)", md)
    for block in re.findall(r"```\n(.*?)```", md, re.S):
        out += [re.sub(r"\s+#.*$", "", ln).strip() for ln in block.splitlines() if ln.strip()]
    return out


def mutant_ids(root: Path) -> set[str]:
    spec = importlib.util.spec_from_file_location("zinc_mutate_for_docs", root / "tools" / "mutate.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)
    return {m[0] for m in mod.M}


def problems(md: str, root: Path) -> list[str]:
    """The section's six steps are all there in order, and everything it points at exists."""
    found: list[str] = []
    for step in STEPS:
        if step not in md:
            found.append(f"missing step {step!r}")
    positions = [md.find(s) for s in STEPS]
    if positions != sorted(positions):
        found.append("the six steps are out of order")
    return found + dead_references(md, root)


def dead_references(md: str, root: Path) -> list[str]:
    """Every file, script, flag, mutant id and variable named in code spans that is not there."""
    found: list[str] = []
    ids = mutant_ids(root)
    for sp in spans(md):
        words = sp.split()
        if not words:
            continue
        if sp in ("--check",) or sp.startswith("--"):
            continue
        if words[0] == "python" and len(words) > 1 and words[1].endswith(".py"):
            script = words[1]
            if not (root / script).is_file():
                found.append(f"{sp!r}: {script} does not exist")
                continue
            src = (root / script).read_text(encoding="utf-8")
            for w in words[2:]:
                if w.startswith("--") and f'"{w}"' not in src and f"'{w}'" not in src:
                    found.append(f"{sp!r}: {script} has no {w} flag")
                if script == "tools/mutate.py" and re.fullmatch(r"[A-Z]+\d+", w) and w not in ids:
                    found.append(f"{sp!r}: there is no mutant {w}")
        elif words[0] == "pytest":
            for w in words[1:]:
                if "/" in w and not (root / w).exists():
                    found.append(f"{sp!r}: {w} does not exist")
        elif words[0] == "MUTATE_JOBS=4" or sp.startswith("MUTATE_JOBS"):
            if "MUTATE_JOBS" not in (root / "tools/mutate.py").read_text(encoding="utf-8"):
                found.append("MUTATE_JOBS is not read by tools/mutate.py")
        elif FILE_RE.match(sp) and "/" in sp and not sp.startswith(("http", "docs/data/*")):
            if not (root / sp).exists():
                found.append(f"{sp!r} does not exist")
    return found


@pytest.fixture(scope="module")
def md() -> str:
    return section((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"))


def test_everything_the_checklist_points_at_exists(md):
    assert problems(md, ROOT) == []


def test_the_rest_of_contributing_md_points_at_things_that_exist_too():
    whole = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert dead_references(whole, ROOT) == []


def test_the_checklist_names_a_decent_number_of_things_so_the_check_above_is_not_vacuous(md):
    named = [s for s in spans(md) if FILE_RE.match(s) or s.startswith(("python ", "pytest "))]
    assert len(named) >= 25, named


# ---- the checker itself has teeth
@pytest.mark.parametrize("bad,expect", [
    ("`tests/test_no_such_file.py`", "does not exist"),
    ("`python tools/no_such_tool.py`", "does not exist"),
    ("`python tools/sync_docs.py --no-such-flag`", "has no --no-such-flag flag"),
    ("`python tools/mutate.py ZZ999`", "there is no mutant ZZ999"),
    ("`pytest tests/test_gone.py -q`", "does not exist"),
])
def test_the_checker_notices_a_dead_reference(md, bad, expect):
    broken = md + "\n" + bad + "\n"
    assert any(expect in p for p in problems(broken, ROOT)), problems(broken, ROOT)


def test_the_checker_notices_a_lost_or_reordered_step(md):
    assert any("missing step" in p for p in problems(md.replace(STEPS[2], "### 3. Something else"), ROOT))
    swapped = md.replace(STEPS[0], "@@A").replace(STEPS[1], STEPS[0]).replace("@@A", STEPS[1])
    assert any("out of order" in p for p in problems(swapped, ROOT))


def test_the_checker_notices_a_mutant_environment_variable_that_the_tool_stopped_reading(md, tmp_path):
    fake = tmp_path / "tools"
    fake.mkdir()
    for name in ("sync_docs.py", "site_data.py", "make_screens.py", "mutate.py"):
        (fake / name).write_text((ROOT / "tools" / name).read_text(encoding="utf-8").replace("MUTATE_JOBS", "OTHER_NAME"), encoding="utf-8")
    for rel in ("tests", "docs", "zinc"):
        try:
            (tmp_path / rel).symlink_to(ROOT / rel, target_is_directory=True)
        except OSError:                           # Windows without Developer Mode may not make links: a copy is just as good here
            shutil.copytree(ROOT / rel, tmp_path / rel, ignore=shutil.ignore_patterns("__pycache__"))
    assert any("MUTATE_JOBS" in p for p in problems(md, tmp_path))


# ---- the claims the checklist makes about the tools are true
def test_the_claim_that_a_setting_without_help_fails_is_true():
    text = (ROOT / "tests" / "test_options.py").read_text(encoding="utf-8")
    assert "plain-language help is mandatory" in text


def test_the_claim_that_a_key_with_no_explanation_fails_the_sync_is_true():
    text = (ROOT / "tools" / "sync_docs.py").read_text(encoding="utf-8")
    assert "but tui_help in project.json does not explain it" in text and "pyproject.toml needs" in text and "but project.json does not list it" in text
    assert "test_a_new_key_without_an_explanation_fails_the_build" in (ROOT / "tests" / "test_sync_docs.py").read_text(encoding="utf-8")


def test_the_four_mutant_verdicts_the_checklist_explains_are_the_ones_the_tool_prints(md):
    src = (ROOT / "tools" / "mutate.py").read_text(encoding="utf-8")
    for word in ("killed", "SURVIVED", "BROKEN", "SKIPPED"):
        assert f"`{word}`" in md and f'"{word}"' in src


def test_the_pages_workflow_really_runs_the_checks_the_checklist_relies_on():
    wf = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "sync_docs.py --check" in wf and "site_data.py --check" in wf


def test_the_files_the_checklist_says_to_commit_are_the_ones_the_sync_writes():
    sync = (ROOT / "tools" / "sync_docs.py").read_text(encoding="utf-8")
    for rel in ("README.md", "README.zh-Hant.md", "index.html", "tui.json"):
        assert rel in sync, rel


# ---- the "Commits and change records" section says what tools/trace.py really enforces
TRACE_HEADING = "## Commits and change records"


def load_trace():
    spec = importlib.util.spec_from_file_location("zinc_trace_for_docs", ROOT / "tools" / "trace.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)
    return mod


def trace_section(text: str) -> str:
    start = text.index(TRACE_HEADING)
    nxt = re.search(r"^## ", text[start + len(TRACE_HEADING):], re.M)
    return text[start:start + len(TRACE_HEADING) + nxt.start()] if nxt else text[start:]


def trace_doc_problems(sec: str, trace) -> list[str]:
    """Everything the judge knows that the page does not say: each commit type, each scope that needs no record, each key of a record and
    of a claim, each kind of finding, the trailer, the command and the settings file."""
    found = [f"commit type {t} is not named" for t in trace.TYPES if f"`{t}`" not in sec]
    found += [f"scope {s} is not named" for s in trace.INTERNAL_SCOPES if f"`{s}`" not in sec]
    found += [f"record key {k} is not shown" for k in sorted(trace.RECORD_KEYS | trace.CLAIM_KEYS) if f'"{k}"' not in sec]
    found += [f"finding {f} is not explained" for f in trace.WHAT if f"`{f}`" not in sec]
    found += [f"{need!r} is not mentioned" for need in ("Change: ", "python tools/trace.py", "changes/_config.json") if need not in sec]
    return found


def test_the_commit_section_says_everything_the_trace_tool_enforces():
    sec = trace_section((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"))
    assert trace_doc_problems(sec, load_trace()) == []


@pytest.mark.parametrize("gone", ["`style`", "`deps`", '"mutants"', '"limits"', "`unbound-change`", "`mutant-missing`", "Change: ", "changes/_config.json"])
def test_the_drift_check_notices_a_lost_mention(gone):
    sec = trace_section((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"))
    assert gone in sec
    assert trace_doc_problems(sec.replace(gone, "..."), load_trace()), gone


def test_the_commit_section_is_inside_the_whole_file_check_too():
    """A command in the section that the tool does not understand is caught by dead_references() like any other."""
    whole = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "python tools/trace.py --range" in whole
    assert any("no --no-such" in p for p in dead_references(whole + "\n`python tools/trace.py --no-such-flag`\n", ROOT))
