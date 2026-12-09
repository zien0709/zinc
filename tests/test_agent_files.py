"""AGENTS.md, .github/copilot-instructions.md and .github/pull_request_template.md are what an AI agent (or a person in a hurry) reads before
CONTRIBUTING.md, so they are checked like code: everything they name must exist, every settled decision of CONTRIBUTING.md must be repeated in
AGENTS.md word for word, the Copilot file may only point at the others, and the pull request template must ask the questions the rules depend on.
A checker that cannot fail would prove nothing, so each check is also run on a copy that has been spoiled on purpose."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.test_contributing import dead_references

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"
COPILOT = ROOT / ".github" / "copilot-instructions.md"
TEMPLATE = ROOT / ".github" / "pull_request_template.md"
SETTLED = "## Decisions that are settled"


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def settled_decisions(contributing: str) -> list[str]:
    """The bold first sentence of each bullet under 'Decisions that are settled'."""
    start = contributing.index(SETTLED)
    nxt = re.search(r"^## ", contributing[start + len(SETTLED):], re.M)
    body = contributing[start:start + len(SETTLED) + nxt.start()] if nxt else contributing[start:]
    return [squash(m) for m in re.findall(r"^- \*\*(.+?)\*\*", body, re.M | re.S)]


def agent_problems(agents: str, contributing: str, root: Path) -> list[str]:
    found = [f"AGENTS.md does not repeat the settled decision {d!r}" for d in settled_decisions(contributing) if d not in squash(agents)]
    found += dead_references(agents, root)
    for need in ("CONTRIBUTING.md", "python tools/trace.py", "Change: <id>", "python tools/sync_docs.py --check", "python tools/mutate.py", "pytest -q",
                 "three sentences", "docs/data/limits.json", "tests/test_limits.py", "<!-- sync:faq-voice -->", "<!-- sync:limits-agents -->"):
        if need not in agents:
            found.append(f"AGENTS.md does not mention {need!r}")
    return found


def template_problems(template: str, root: Path) -> list[str]:
    found = dead_references(template, root)
    for need in ("- [ ] A test that fails without this change", "pytest -q", "python tools/mutate.py", "python tools/sync_docs.py --check",
                 "python tools/trace.py", "Change: <id>", "## What I did not verify", "## Who wrote it", "three sentences", "docs/data/limits.json"):
        if need not in template:
            found.append(f"the template does not ask for {need!r}")
    return found


def copilot_problems(text: str, root: Path) -> list[str]:
    found = dead_references(text, root)
    found += [f"it must point at {f}" for f in ("AGENTS.md", "CONTRIBUTING.md") if f not in text]
    if len(text.splitlines()) > 12:
        found.append("it only points at the other two files; the rules live in one place")
    return found


CONTRIBUTING = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")


def test_the_files_exist_where_the_tools_that_read_them_look():
    for path in (AGENTS, COPILOT, TEMPLATE):
        assert path.is_file(), path


def test_agents_md_is_complete_and_names_only_things_that_exist():
    assert agent_problems(AGENTS.read_text(encoding="utf-8"), CONTRIBUTING, ROOT) == []


def test_the_pull_request_template_asks_what_the_rules_depend_on():
    assert template_problems(TEMPLATE.read_text(encoding="utf-8"), ROOT) == []


def test_the_copilot_file_only_points_at_the_others():
    assert copilot_problems(COPILOT.read_text(encoding="utf-8"), ROOT) == []


def test_there_are_settled_decisions_to_repeat_so_the_check_is_not_vacuous():
    decisions = settled_decisions(CONTRIBUTING)
    assert len(decisions) >= 3 and all(len(d) > 20 for d in decisions), decisions


def test_agents_md_notices_a_settled_decision_that_was_added_to_contributing_md():
    more = CONTRIBUTING.replace(SETTLED + "\n", SETTLED + "\n\n- **Nothing is ever deleted without a backup.** Because.\n", 1)
    assert any("Nothing is ever deleted" in p for p in agent_problems(AGENTS.read_text(encoding="utf-8"), more, ROOT))


@pytest.mark.parametrize("spoil", [
    lambda t: t.replace("**The terminal screen is Traditional Chinese, and stays that way.**", "The terminal screen should be in English."),
    lambda t: t.replace("python tools/trace.py", "python tools/gone.py"),
    lambda t: t.replace("`python tools/sync_docs.py --check`", "`python tools/sync_docs.py --nothing`"),
    lambda t: t.replace("Change: <id>", "Reference: <id>"),
    lambda t: t.replace("`docs/data/tui.json`", "`docs/data/not-there.json`"),
    lambda t: t.replace("three sentences", "a few words"),
    lambda t: t.replace("`docs/data/limits.json`", "`docs/data/limits-gone.json`"),
    lambda t: t.replace("<!-- sync:faq-voice -->", ""),
    lambda t: t.replace("<!-- sync:limits-agents -->", ""),
])
def test_the_agents_check_notices_a_spoiled_copy(spoil):
    text = AGENTS.read_text(encoding="utf-8")
    spoiled = spoil(text)
    assert spoiled != text
    assert agent_problems(spoiled, CONTRIBUTING, ROOT)


@pytest.mark.parametrize("spoil", [
    lambda t: t.replace("- [ ] A test that fails without this change", "- [ ] Some test"),
    lambda t: t.replace("## What I did not verify", "## Notes"),
    lambda t: t.replace("`python tools/sync_docs.py --check`", "`python tools/sync_docs.py --nothing`"),
    lambda t: t.replace("Change: <id>", "Reference: <id>"),
    lambda t: t.replace("three sentences", "a few words"),
    lambda t: t.replace("`docs/data/limits.json`", "`docs/data/gone.json`"),
])
def test_the_template_check_notices_a_spoiled_copy(spoil):
    text = TEMPLATE.read_text(encoding="utf-8")
    assert template_problems(spoil(text), ROOT)


def test_the_copilot_check_notices_a_file_that_grew_its_own_rules_or_lost_a_pointer():
    text = COPILOT.read_text(encoding="utf-8")
    assert copilot_problems(text + "\n".join(f"- rule {i}" for i in range(20)), ROOT)
    assert copilot_problems(text.replace("AGENTS.md", "the agents file"), ROOT)
