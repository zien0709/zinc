"""While zinc's version is a pre-release, the README (both languages) and one FAQ answer tell people how to get it. Those instructions are only worth
having if they name what was really built, so every name in them is worked out from the version and from the build plan, and the day the version
becomes a full release they must be gone: a "try the beta" paragraph that outlives the beta sends people to a file that is no longer the newest.

The checks are one function over text, `problems(version, ...)`, so the day that has not happened yet (0.2.0b2, 0.2.0) is tested with the real documents
and a different version."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ci_plan  # noqa: E402

DOWNLOAD = "https://github.com/zien0709/zinc/releases/download/"
README_EN, README_ZH = "README.md", "README.zh-Hant.md"
BLOCK = {README_EN: "### Try the beta first", README_ZH: "### 先試試 beta"}
EXPERIMENTAL = {README_EN: "experimental", README_ZH: "實驗性"}


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def faq_beta() -> dict | None:
    items = json.loads(read("docs/data/faq.json"))["items"]
    return next((i["a"] for i in items if i["id"] == "beta"), None)


def pre_release(version: str) -> bool:
    return bool(re.search(r"(a|b|rc)\d+$", version))


def programs() -> list[str]:
    """What the release workflow names the programs it builds for people: zinc-<suffix><extension>, the experimental arm one left out."""
    return [f"zinc-{suffix}{ext}" for plat, (_, suffix, ext) in ci_plan.PLATFORM_OS.items() if plat in ci_plan.PLATFORM_SETS["all"]]


def libc_floor() -> str:
    found = re.search(r"libc6 \(>= ([0-9.]+)\)", read("packaging/deb/control"))
    assert found, "packaging/deb/control no longer says which libc6 the package needs"
    return found.group(1)


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n### ", start + len(heading))
    return text[start:end if end != -1 else len(text)]


def problems(version: str, readmes: dict[str, str], faq: dict | None) -> list[str]:
    found: list[str] = []
    tag = ci_plan.tag_for(version)
    if not pre_release(version):
        for rel, text in readmes.items():
            if BLOCK[rel] in text:
                found.append(f"{rel}: zinc {version} is a full release, so the beta paragraph ({BLOCK[rel]!r}) must be removed")
        if faq is not None:
            found.append(f"docs/data/faq.json: zinc {version} is a full release, so the FAQ item `beta` must be removed")
        return found
    assert tag, f"no tag scheme for {version}"
    wheel = f"zinc_link-{version}-py3-none-any.whl"
    url, deb, page = f"{DOWNLOAD}{tag}/{wheel}", f"zinc_{tag[1:]}_amd64.deb", f"releases/tag/{tag}"
    for rel, text in readmes.items():
        if BLOCK[rel] not in text:
            found.append(f"{rel}: zinc {version} is a pre-release, so it needs the paragraph {BLOCK[rel]!r}")
            continue
        block = section(text, BLOCK[rel])
        for need in (f"pipx install {url}", page, deb, f"zinc --version                 # zinc {version}", f"glibc {libc_floor()}"):
            if need not in block:
                found.append(f"{rel}: the beta paragraph must contain {need!r}")
        for name in programs():
            if f"`{name}`" not in block:
                found.append(f"{rel}: the beta paragraph must name the program `{name}`")
        if "--pre" in block:
            found.append(f"{rel}: the beta is not on PyPI, so no instruction may say --pre")
        for line in block.splitlines():
            if "nuitka" in line and EXPERIMENTAL[rel] not in line:
                found.append(f"{rel}: the Nuitka programs must be called {EXPERIMENTAL[rel]}: {line.strip()[:80]}")
    if faq is None:
        found.append("docs/data/faq.json: zinc is a pre-release, so it needs the FAQ item `beta`")
    else:
        for lang, text in faq.items():
            for need in (f"pipx install {url}", *[f"`{n}`" for n in programs()]):
                if need not in text:
                    found.append(f"faq `beta` ({lang}): must contain {need!r}")
            if "--pre" in text:
                found.append(f"faq `beta` ({lang}): the beta is not on PyPI, so no instruction may say --pre")
    return found


def real() -> tuple[str, dict[str, str], dict | None]:
    return ci_plan.read_version(ROOT), {README_EN: read(README_EN), README_ZH: read(README_ZH)}, faq_beta()


def test_the_documents_say_how_to_get_this_version_and_name_what_the_build_plan_builds():
    version, readmes, faq = real()
    assert problems(version, readmes, faq) == []


def test_the_same_documents_are_wrong_for_the_next_beta_and_for_the_release_that_follows():
    """The check has teeth only if it fails when the version moves on and the documents do not."""
    version, readmes, faq = real()
    found = re.fullmatch(r"(.*?(?:a|b|rc))(\d+)", version)
    assert found, f"{version} is not a pre-release: this check ends the day the beta paragraph is removed"
    for later in (f"{found[1]}{int(found[2]) + 1}", "9.9.9rc1"):               # the next one of the same kind, and a version that is not this one at all
        said = problems(later, readmes, faq)
        assert any("pipx install" in s for s in said), f"{later}: the old address went unnoticed: {said}"
    said = problems("0.2.0", readmes, faq)
    assert any("README.md" in s and "must be removed" in s for s in said), said
    assert any("README.zh-Hant.md" in s and "must be removed" in s for s in said), said
    assert any("FAQ item `beta` must be removed" in s for s in said), said


def test_a_pre_release_with_no_beta_paragraph_and_no_faq_item_is_reported():
    version, readmes, _ = real()
    said = problems(version, {k: v.replace(BLOCK[k], "### Something else") for k, v in readmes.items()}, None)
    assert len([s for s in said if "needs the paragraph" in s]) == 2 and any("needs the FAQ item" in s for s in said), said


def test_the_programs_the_plan_builds_are_the_three_the_readme_has_always_named():
    assert programs() == ["zinc-linux-x64", "zinc-windows-x64.exe", "zinc-macos-arm64"]
    assert all(f"`{name}`" in read(README_EN) and f"`{name}`" in read(README_ZH) for name in programs())


def test_the_tag_the_documents_point_at_is_the_tag_the_release_guard_accepts_for_this_version():
    version = ci_plan.read_version(ROOT)
    if pre_release(version):
        assert ci_plan.check_tag(ci_plan.tag_for(version), version) is None


def beta_steps() -> list[str]:
    """The numbered steps of CONTRIBUTING's "Hand testers a beta" section, each joined into one line."""
    section = read("CONTRIBUTING.md").split("### Hand testers a beta", 1)[1].split("\n### ", 1)[0]
    return [" ".join(step.split()) for step in re.split(r"\n(?=\d+\. )", section)[1:]]


def test_contributing_says_to_rehearse_the_whole_run_by_hand_before_the_beta_tag_is_pushed():
    """Beta 2's tag run failed on a test that only fails on a Mac (a fixture asked a tmux that the macOS runner does not have to stop a server). Nothing
    but a tag ran those tests, so the tag was spent. The workflow can be run by hand with every operating system, without a tag: CONTRIBUTING has to say
    to do that first, and what it says has to be something the workflow really offers."""
    steps = beta_steps()
    rehearse = [i for i, s in enumerate(steps) if "Rehearse the whole run by hand" in s]
    push = [i for i, s in enumerate(steps) if "Push the tag" in s]
    assert len(rehearse) == 1 and len(push) == 1 and rehearse[0] < push[0], (rehearse, push)
    said = steps[rehearse[0]]
    assert "`platforms` = `all`" in said and "`tests` = `full`" in said and "*mutation* ticked" in said and "Only a green rehearsal gets a tag" in said
    assert "before the tag exists" in said
    all_steps = " ".join(steps)
    assert "Never move or reuse a tag" in all_steps and "fix `main` and use the next number" in all_steps and "beta 3 is the first build with the fix" in all_steps
    workflow = read(".github/workflows/ci.yml")
    assert "options: [linux, linux+windows, all]" in workflow and "options: [min, full]" in workflow, "the rehearsal CONTRIBUTING describes is not what the button offers"
    assert re.search(r"mutation:\n\s+description:[^\n]*\n\s+type: boolean", workflow), "the button has no mutation switch"
    # "Only a green rehearsal gets a tag" says nothing unless the rehearsal is the tag's run without the release itself.
    rehearsal = ci_plan.plan({"EVENT": "workflow_dispatch", "REF": "refs/heads/main", "PLATFORMS": "all", "TESTS": "full", "MUTATION": "true"})
    tagged = ci_plan.plan({"EVENT": "push", "REF": "refs/tags/" + ci_plan.tag_for(ci_plan.read_version(ROOT))})
    for key in ("test_matrix", "run_mutation", "run_live", "run_security", "run_package"):
        assert rehearsal[key] == tagged[key], f"the rehearsal differs from a tag run in {key}"
    assert {b["name"] for b in rehearsal["build_matrix"]} == {b["name"] for b in tagged["build_matrix"] if not b["experimental"]}
    assert tagged["run_release"] is True and rehearsal["run_release"] is False
