"""SECURITY.md is the page a stranger reads before telling us about a hole, so every door it names has to be the real one, and the two
languages have to promise the same thing. A policy that says "7 days" in English and "14 天" in Chinese is two policies.

The checks are one function over text, `problems(policy, readmes, contributing)`, so each way of getting it wrong is tried on the real
documents with one thing broken, and must be reported exactly once."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import mutate  # noqa: E402

ADVISORY = "https://github.com/zien0709/zinc/security/advisories/new"
CLOUDFLARE_ABUSE = "https://abuse.cloudflare.com/"
ZH_START = "# 安全政策（繁體中文）"
README_EN, README_ZH = "README.md", "README.zh-Hant.md"
README_HEADING = {README_EN: "How it stays safe", README_ZH: "安全承諾（以及不可調的底線）"}      # what the policy says the guarantees are called
README_ABUSE = {README_EN: "## Responsible use", README_ZH: "## 負責任的使用與檢舉"}
FALLBACK = {"en": "I would like to report a security problem", "zh": "我想回報資安問題"}
NO_BOUNTY = {"en": "There is no bug bounty.", "zh": "沒有獎金"}
BEST_EFFORT = {"en": "best effort", "zh": "盡力而為"}
DAYS = {"en": re.compile(r"\*\*(\d+) days\*\*"), "zh": re.compile(r"\*\*(\d+) 天\*\*")}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|mailto:", re.I)


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def halves(policy: str) -> tuple[str, str] | None:
    if policy.count(ZH_START) != 1:
        return None
    en, zh = policy.split(ZH_START)
    return en, zh


def headings(text: str) -> list[str]:
    return re.findall(r"^## .+$", text, re.M)


def problems(policy: str, readmes: dict[str, str], contributing: str) -> list[str]:
    found: list[str] = []
    both = halves(policy)
    if both is None:
        return [f"SECURITY.md must have exactly one Chinese half, starting with {ZH_START!r}"]
    parts = {"en": both[0], "zh": both[1]}
    for lang, text in parts.items():
        if ADVISORY not in text:
            found.append(f"{lang}: the private reporting address {ADVISORY} is missing")
        if CLOUDFLARE_ABUSE not in text:
            found.append(f"{lang}: abuse of a link is Cloudflare's to act on, and its address {CLOUDFLARE_ABUSE} is missing")
        if FALLBACK[lang] not in text:
            found.append(f"{lang}: no way to report when the private button is missing ({FALLBACK[lang]!r})")
        if NO_BOUNTY[lang] not in text:
            found.append(f"{lang}: it must say there is no bounty ({NO_BOUNTY[lang]!r})")
        if BEST_EFFORT[lang] not in text:
            found.append(f"{lang}: the reply time must be called {BEST_EFFORT[lang]!r}, not a guarantee")
    if EMAIL.search(policy):
        found.append("SECURITY.md names an email address or a mailto link: the one door is the private advisory")
    days = {lang: sorted(int(n) for n in DAYS[lang].findall(text)) for lang, text in parts.items()}
    if len(days["en"]) != 2 or days["en"] != days["zh"]:
        found.append(f"the reply and fix times differ between the languages, or are not two numbers: {days}")
    counts = {lang: len(headings(text)) for lang, text in parts.items()}
    if counts["en"] != counts["zh"] or counts["en"] < 6:
        found.append(f"the two halves must have the same sections ({counts})")
    for rel, text in readmes.items():
        lang = "en" if rel == README_EN else "zh"
        if f"## {README_HEADING[rel]}" not in text:
            found.append(f"{rel} has no section called {README_HEADING[rel]!r}, which SECURITY.md sends people to for the guarantees")
        if README_HEADING[rel] not in parts[lang]:
            found.append(f"{lang}: SECURITY.md must name the README section {README_HEADING[rel]!r}")
        if README_ABUSE[rel] not in text:
            found.append(f"{rel} has no {README_ABUSE[rel]!r} section for SECURITY.md to point at")
        if "(SECURITY.md)" not in text:
            found.append(f"{rel} does not link to SECURITY.md")
    if "(SECURITY.md)" not in contributing:
        found.append("CONTRIBUTING.md does not link to SECURITY.md")
    return found


def real() -> tuple[str, dict[str, str], str]:
    return read("SECURITY.md"), {README_EN: read(README_EN), README_ZH: read(README_ZH)}, read("CONTRIBUTING.md")


def test_the_real_policy_has_nothing_wrong_with_it():
    assert problems(*real()) == []


def test_github_finds_the_file_where_it_looks_and_the_mutation_runner_copies_it():
    """GitHub shows the Security policy tab for SECURITY.md in the root (or docs/ or .github/). Each mutant runs in a copy of the project,
    and a copy without the file would make every mutant of this file fail in its setup, which looks exactly like a caught bug."""
    assert (ROOT / "SECURITY.md").is_file()
    assert "SECURITY.md" in mutate.COPIED_FILES


def test_the_address_to_report_to_is_the_address_of_this_repository():
    """The advisory address is typed here and in the policy; the repository the site and the README link to must be the same one."""
    assert ADVISORY == "https://github.com/zien0709/zinc/security/advisories/new"
    assert "https://github.com/zien0709/zinc" in read("docs/index.html") or "zien0709/zinc" in read("README.md")


def broken(old: str, new: str, which: int = 0) -> list[str]:
    policy, readmes, contributing = real()
    assert policy.count(old) > which, f"{old!r} is not in SECURITY.md"
    if which == 0:
        return problems(policy.replace(old, new, 1), readmes, contributing)
    parts = policy.split(old)                                     # the later occurrence: the Chinese half
    return problems(old.join(parts[:which + 1]) + new + old.join(parts[which + 1:]), readmes, contributing)


def test_a_wrong_private_address_is_reported_in_each_language():
    assert len(broken(ADVISORY, "https://github.com/zien0709/zinc/issues/new")) == 1
    assert len(broken(ADVISORY, "https://github.com/zien0709/zinc/issues/new", which=1)) == 1


def test_an_email_address_is_reported():
    assert len(broken("There is no security email address on purpose", "Write to someone@example.org")) == 1
    assert len(broken("這裡刻意沒有資安用的 email", "寫信到 mailto:someone@example.org 就好")) == 1


def test_a_reply_time_that_differs_between_the_languages_is_reported():
    assert len(broken("**7 天**", "**14 天**")) == 1
    assert len(broken("**90 days**", "**30 days**")) == 1
    assert len(broken("(best effort, not a guarantee)", "(guaranteed)")) == 1


def test_a_missing_fallback_or_bounty_line_is_reported():
    assert len(broken("If the button is missing, open a public issue that says only \"I would like to report a security problem\"", "If the button is missing, write to us")) == 1
    assert len(broken("There is no bug bounty.", "There is a bug bounty.")) == 1
    assert len(broken("沒有獎金", "有獎金")) == 1


def test_a_missing_chinese_half_or_missing_section_is_reported():
    policy, readmes, contributing = real()
    assert len(problems(policy.replace(ZH_START, "# Another heading"), readmes, contributing)) == 1
    assert len(problems(policy.replace("## 支援哪些版本", "", 1), readmes, contributing)) == 1


def test_a_missing_link_from_the_readmes_or_contributing_is_reported():
    policy, readmes, contributing = real()
    for rel in (README_EN, README_ZH):
        changed = {**readmes, rel: readmes[rel].replace("(SECURITY.md)", "(LICENSE)")}
        assert len(problems(policy, changed, contributing)) == 1, rel
    assert len(problems(policy, readmes, contributing.replace("(SECURITY.md)", "(LICENSE)"))) == 1


def test_a_renamed_readme_section_is_reported():
    """The policy sends people to the README's list of guarantees by name, so renaming that section must be noticed."""
    policy, readmes, contributing = real()
    changed = {**readmes, README_EN: readmes[README_EN].replace(f"## {README_HEADING[README_EN]}", "## How it stays secure")}
    assert len(problems(policy, changed, contributing)) == 1
