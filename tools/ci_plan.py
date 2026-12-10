"""Decide what a GitHub Actions run should do, from the event and the manual-run inputs.

Reads environment variables, writes `key=value` lines to $GITHUB_OUTPUT (or stdout):

    EVENT      github.event_name            (push | pull_request | workflow_dispatch)
    REF        github.ref                   (refs/tags/v1.2.3 means "release")
    PLATFORMS  linux | linux+windows | all  (manual runs; releases always use "all")
    TESTS      min | full
    NUITKA, MUTATION, LIVE, PYINSTALLER, EXTRA_ARM    "true" / "false"
    SKIP       comma list of things to leave out even on a release (a repository variable, so no YAML edit):
               mutation, live, nuitka, pyinstaller, security, floor, windows, macos        (e.g. "mutation,macos")
    PLAN_JSON  optional path: also write the whole plan there as JSON (the final report reads it)

A release run also checks that the tag names the version the package says it is (zinc/__init__.py): see check_tag().
By hand, before you push a tag:   python tools/ci_plan.py --check-tag v0.2.0

Keeping this logic in a script (not in YAML expressions) means it can be unit-tested and read like normal code.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PLATFORM_OS = {            # platform id -> (runner label, asset suffix, exe extension)
    # A frozen program runs only where glibc is at least as new as on the machine that built it (tools/glibc_floor.py reads it back), so the
    # Linux program is built on the oldest system we promise to run on, never on `ubuntu-latest`, which moves: it went to Ubuntu 26.04 and
    # v0.1.2 came out needing glibc 2.42. GitHub retires this image on 2027-04-17; before then, build in an ubuntu:22.04 container instead.
    "linux": ("ubuntu-22.04", "linux-x64", ""),
    "windows": ("windows-latest", "windows-x64", ".exe"),
    "macos": ("macos-latest", "macos-arm64", ""),
    "linux-arm": ("ubuntu-24.04-arm", "linux-arm64", ""),
}
PLATFORM_SETS = {"linux": ["linux"], "linux+windows": ["linux", "windows"], "all": ["linux", "windows", "macos"]}
TEST_PYTHONS = ["3.10", "3.11", "3.12", "3.13"]
CHEAP_PYTHONS = [TEST_PYTHONS[0], TEST_PYTHONS[-1]]       # push / pull request: the oldest and the newest only
FLOOR_PYTHON = TEST_PYTHONS[-1]                            # the job that installs the oldest dependency versions runs on the newest Python
OS_PYTHON = "3.12"                                         # the Windows and macOS test jobs (one Python each: they are slow and expensive)
SKIPPABLE = ("mutation", "live", "nuitka", "pyinstaller", "security", "floor", "windows", "macos")
ROOT = Path(__file__).resolve().parent.parent
RELEASE_TAG = re.compile(r"v(?P<base>\d+\.\d+\.\d+)(?:-(?P<kind>alpha|beta|rc)\.(?P<n>\d+))?")
PRE_RELEASE_LETTERS = {"alpha": "a", "beta": "b", "rc": "rc"}      # how Python writes a pre-release version: 0.2.0-rc.1 is 0.2.0rc1


def read_version(root: Path = ROOT) -> str:
    """The version the package says it is. Read as text, not imported: the planner runs before anything is installed."""
    found = re.search(r'^__version__\s*=\s*"([^"]+)"', (root / "zinc" / "__init__.py").read_text(encoding="utf-8"), flags=re.M)
    if not found:
        raise SystemExit("zinc/__init__.py has no __version__ = \"...\" line, so a release tag cannot be checked against it")
    return found.group(1)


def check_tag(tag: str, version: str) -> str | None:
    """None when the tag names `version`; otherwise a sentence that says what is wrong.

    The wheel and the PyPI upload take their version from __version__, never from the tag, so a tag that disagrees would publish
    files named for one version under a release called another. The dash form (v0.2.0-rc.1) is the only pre-release spelling,
    because the release workflow marks a release as a pre-release when the tag contains a dash."""
    found = RELEASE_TAG.fullmatch(tag)
    if not found:
        return (f"{tag!r} is not a release tag: write v1.2.3, or v1.2.3-rc.1 (also -beta.1, -alpha.1) for a pre-release. "
                "The dash is what marks the GitHub release as a pre-release, so v1.2.3rc1 would be published as a final one.")
    kind = found.group("kind")
    named = found.group("base") + (PRE_RELEASE_LETTERS[kind] + found.group("n") if kind else "")
    if named != version:
        right = tag_for(version)
        return (f"the tag {tag} means version {named}, but zinc/__init__.py says __version__ = {version!r}"
                + (f" (the tag for that is {right})" if right else "") + ". "
                "Make them agree before tagging: the wheel and PyPI take the version from __version__, not from the tag.")
    return None


def tag_for(version: str) -> str | None:
    """The tag that names `version` ("0.2.0rc1" -> "v0.2.0-rc.1"), or None for a version this scheme has no tag for (.dev, .post)."""
    found = re.fullmatch(r"(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+))?", version)
    if not found:
        return None
    kinds = {letters: kind for kind, letters in PRE_RELEASE_LETTERS.items()}
    return "v" + found.group(1) + (f"-{kinds[found.group(2)]}.{found.group(3)}" if found.group(2) else "")


def deb_version(tag: str) -> str:
    """The Debian package version for a release tag: v0.2.0 -> 0.2.0, v0.2.0-beta.1 -> 0.2.0~beta.1.

    In Debian's ordering a hyphen starts the packaging revision, so 0.2.0-beta.1 sorts AFTER 0.2.0 and apt would never move anyone from the
    beta to the release. A tilde sorts before everything, even before nothing, which is what a pre-release means: 0.2.0~beta.1 < 0.2.0~rc.1 < 0.2.0."""
    found = RELEASE_TAG.fullmatch(tag)
    if not found:
        raise SystemExit(f"{tag!r} is not a release tag: write v1.2.3, or v1.2.3-rc.1 (also -beta.1, -alpha.1) for a pre-release.")
    return found["base"] if not found["kind"] else f"{found['base']}~{found['kind']}.{found['n']}"


def parse_skip(text: str | None) -> list[str]:
    """`"mutation, macos"` -> ["mutation", "macos"]; a typo is an error, never a silently ignored word."""
    words = [w.strip().lower() for w in (text or "").replace(";", ",").replace(" ", ",").split(",") if w.strip()]
    unknown = [w for w in words if w not in SKIPPABLE]
    if unknown:
        raise SystemExit(f"unknown SKIP word(s) {unknown}; choose from {list(SKIPPABLE)}")
    return sorted(set(words))


def truthy(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _job(os_name: str, python: str, cov: bool = False, floor: bool = False) -> dict[str, object]:
    """One test job. `label` names its report file: junit-<label>-<python>.xml."""
    return {"os": os_name, "python": python, "cov": cov, "floor": floor,
            "label": "ubuntu-floor" if floor else os_name}


def plan(env: dict[str, str], version: str | None = None) -> dict[str, object]:
    """`version`: what zinc/__init__.py says. Given, a release tag that does not name it stops the run before anything is built."""
    ref, event = env.get("REF", ""), env.get("EVENT", "")
    release = ref.startswith("refs/tags/v")
    manual = event == "workflow_dispatch"
    if release and version is not None:
        problem = check_tag(ref.removeprefix("refs/tags/"), version)
        if problem:
            raise SystemExit(problem)

    if release:
        platforms, tests = "all", "full"
        nuitka = pyinstaller = mutation = live = True
        extra_arm = truthy(env.get("EXTRA_ARM"), False)
    else:
        platforms = env.get("PLATFORMS") or "linux"
        tests = env.get("TESTS") or "min"
        nuitka = truthy(env.get("NUITKA"), False)
        pyinstaller = truthy(env.get("PYINSTALLER"), manual)
        mutation = truthy(env.get("MUTATION"), False)
        live = truthy(env.get("LIVE"), manual)
        extra_arm = truthy(env.get("EXTRA_ARM"), False)
    if platforms not in PLATFORM_SETS:
        raise SystemExit(f"unknown PLATFORMS {platforms!r}; choose one of {sorted(PLATFORM_SETS)}")
    if tests not in ("min", "full"):
        raise SystemExit(f"unknown TESTS {tests!r}; choose min or full")
    skip = parse_skip(env.get("SKIP"))
    nuitka, pyinstaller, mutation, live = (flag and name not in skip for flag, name in
                                           ((nuitka, "nuitka"), (pyinstaller, "pyinstaller"), (mutation, "mutation"),
                                            (live, "live")))
    chosen = [p for p in PLATFORM_SETS[platforms] if p not in skip]

    # ---- test matrix --------------------------------------------------------------------------------
    pythons = TEST_PYTHONS if tests == "full" else CHEAP_PYTHONS
    test_matrix = [_job("ubuntu-latest", p, cov=p == "3.13") for p in pythons]
    if "windows" in chosen:
        test_matrix.append(_job("windows-latest", OS_PYTHON))
    if "macos" in chosen:
        test_matrix.append(_job("macos-latest", OS_PYTHON))
    if tests == "full" and "floor" not in skip:                       # the oldest dependency versions we still claim to support, audited too
        test_matrix.append(_job("ubuntu-latest", FLOOR_PYTHON, floor=True))

    # ---- build matrix: one job per (platform, tool, mode) ------------------------------------------------
    build = []
    plats = chosen + (["linux-arm"] if extra_arm else [])
    for plat in plats:
        runner, suffix, ext = PLATFORM_OS[plat]
        if pyinstaller:
            build.append({"os": runner, "tool": "pyinstaller", "mode": "onefile", "name": f"zinc-{suffix}{ext}",
                          "experimental": plat == "linux-arm"})
            build.append({"os": runner, "tool": "pyinstaller", "mode": "onedir", "name": f"zinc-{suffix}-folder.zip",
                          "experimental": plat == "linux-arm"})
        if nuitka:
            build.append({"os": runner, "tool": "nuitka", "mode": "onefile", "name": f"zinc-nuitka-{suffix}{ext}",
                          "experimental": True})
            build.append({"os": runner, "tool": "nuitka", "mode": "standalone", "name": f"zinc-nuitka-{suffix}-folder.zip",
                          "experimental": True})
    return {
        "mode": "release" if release else ("manual" if manual else "ci"),
        "test_matrix": test_matrix,
        "build_matrix": build,
        "has_builds": bool(build),
        "run_mutation": mutation,
        "run_live": live,
        "run_security": (release or manual) and "security" not in skip,
        "run_package": release or manual,
        "run_release": release,
        "skipped": skip,
        "expected_assets": [b["name"] for b in build],
    }


def write_outputs(result: dict[str, object], path: str | None) -> None:
    lines = []
    for key, value in result.items():
        text = json.dumps(value, separators=(",", ":")) if not isinstance(value, str) else value
        if isinstance(value, bool):
            text = "true" if value else "false"
        lines.append(f"{key}={text}")
    out = "\n".join(lines) + "\n"
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(out)
    else:
        sys.stdout.write(out)


USAGE = """usage: ci_plan.py                      plan a run from the environment (REF, EVENT, ...), as the workflow's first job does
       ci_plan.py --check-tag TAG       exit 1 with a sentence if TAG does not name the version in zinc/__init__.py
       ci_plan.py --deb-version TAG     print the Debian package version for a release tag (v0.2.0-beta.1 -> 0.2.0~beta.1)
"""


def main(argv: list[str] | None = None) -> None:
    argv = argv or []
    if argv[:1] in (["--help"], ["-h"]):
        print(USAGE)
        return
    if argv[:1] == ["--check-tag"]:                                   # by hand, before pushing a tag
        if len(argv) != 2:
            raise SystemExit("usage: python tools/ci_plan.py --check-tag v1.2.3")
        problem = check_tag(argv[1], read_version())
        if problem:
            raise SystemExit(problem)
        print(f"ok: {argv[1]} matches __version__ {read_version()}")
        return
    if argv[:1] == ["--deb-version"]:                                 # the release job names the .deb with this
        if len(argv) != 2:
            raise SystemExit("usage: python tools/ci_plan.py --deb-version v1.2.3")
        print(deb_version(argv[1]))
        return
    env = dict(os.environ)
    release = env.get("REF", "").startswith("refs/tags/v")
    result = plan(env, version=read_version() if release else None)
    write_outputs(result, os.environ.get("GITHUB_OUTPUT"))
    if os.environ.get("PLAN_JSON"):
        with open(os.environ["PLAN_JSON"], "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
