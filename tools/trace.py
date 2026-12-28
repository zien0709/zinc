"""Trace: which commit says what, and does the record that claims it hold up?   (in shadow mode it reports and never fails a build)

    python tools/trace.py                         report on the history since the project adopted change records
    python tools/trace.py --range v0.2.0..HEAD    only these commits (any range git understands)
    python tools/trace.py --json                  the same report for a machine
    python tools/trace.py --markdown              the same report for a release page or a job summary
    python tools/trace.py --root ../other-clone   look at another checkout
    python tools/trace.py --strict                exit 1 if there is any finding, whatever changes/_config.json says

changes/_config.json says how strict it is: "mode": "shadow" (today) prints the report and exits 0; "mode": "enforce" exits 1 when
there is a finding. Exit 2 is for a problem running it (no git, a range git does not understand), in either mode.

The convention (CONTRIBUTING.md, "Commits and change records"):

  * a commit's first line is a Conventional Commit:  type(scope): what it does
  * a change a user can notice (feat, fix, perf) has a record, changes/<id>.json, written by a person: what changed, why, and for
    each claim the tests and mutants that would notice if it stopped being true
  * a commit belongs to a record when it carries the trailer "Change: <id>" or when it adds or edits changes/<id>.json
  * no hash is ever stored in a record, so history can be amended without breaking one

What it checks is that things EXIST and agree with each other: that the test and the mutant a claim names are really there, that a
feature record has a feature commit, that nothing user-visible goes unrecorded. It does NOT check that a test proves the claim;
that is the evidence stage, still to come, and a green report here is not a promise.

Standard library only; needs git on the PATH.
"""
from __future__ import annotations

import argparse
import ast
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TYPES = ("feat", "fix", "perf", "refactor", "docs", "test", "ci", "build", "chore", "style", "revert")
NEEDS_RECORD = ("feat", "fix", "perf")                       # what a user can notice
INTERNAL_SCOPES = ("tests", "ci", "tools", "docs", "repo", "build", "deps")      # a fix in these is not something a user can notice
SUBJECT = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()\s][^()]*)\))?(?P<bang>!)?: (?P<text>\S.*)$")
CHANGE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
MODES = ("shadow", "enforce")                                  # what changes/_config.json may say; only "enforce" lets a finding fail a build
RECORD_KEYS = {"id", "title", "kind", "why", "claims", "limits", "impact"}
IMPACTS = ("security", "breaking")                          # optional: it moves a change to the top of the release notes
CLAIM_KEYS = {"id", "text", "tests", "mutants"}
GIT_FORMAT = "%x1e%H%x1f%P%x1f%aI%x1f%s%x1f%(trailers:key=Change,valueonly=true,separator=%x1d)%x1f"

WHAT = {
    "bad-config": "changes/_config.json is missing or wrong, so nothing is judged",
    "bad-record": "a change record is not written the way the convention asks",
    "unknown-change": "a commit names a change record that does not exist",
    "not-conventional": "a commit's first line is not a Conventional Commit",
    "unbound-change": "a feat, fix or perf commit that no change record claims",
    "kind-mismatch": "the commit and the record it belongs to do not agree on what kind of change this is",
    "claim-without-check": "a claim of a feat, fix or perf record names no test and no mutant",
    "test-missing": "a claim names a test that does not exist",
    "mutant-missing": "a claim names a mutant that does not exist",
}


class GitError(RuntimeError):
    pass


def finding(fid: str, where: str, detail: str, commit: str = "") -> dict:
    return {"id": fid, "where": where, "detail": detail, "commit": commit}


# ---------------------------------------------------------------- what exists in the checkout
def index_tests(root: Path) -> dict[str, tuple[set[str], dict[str, set[str]]]]:
    """For every tests/test_*.py: its top-level test functions and, per class, its test methods."""
    out: dict[str, tuple[set[str], dict[str, set[str]]]] = {}
    for path in sorted((root / "tests").rglob("test_*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
        names = {n.name for n in tree.body if isinstance(n, funcs)}
        classes = {n.name: {m.name for m in n.body if isinstance(m, funcs)} for n in tree.body if isinstance(n, ast.ClassDef)}
        out[path.relative_to(root).as_posix()] = (names, classes)
    return out


def mutant_index(root: Path) -> set[str]:
    """The ids in tools/mutate.py's list M, read without running the file."""
    path = root / "tools" / "mutate.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) else None
        if isinstance(target, ast.Name) and target.id == "M" and isinstance(node.value, ast.List):
            return {e.elts[0].value for e in node.value.elts
                    if isinstance(e, ast.Tuple) and e.elts and isinstance(e.elts[0], ast.Constant) and isinstance(e.elts[0].value, str)}
    return set()


def check_test_id(test_id: str, index: dict) -> str:
    """'' when the test named by a claim exists, otherwise why not.  tests/test_x.py, tests/test_x.py::test_y or ...::Class::test_y"""
    parts = test_id.split("::")
    if parts[0] not in index:
        return f"there is no test file {parts[0]}"
    if len(parts) == 1:
        return ""
    names, classes = index[parts[0]]
    leaf = parts[-1].split("[")[0]                                  # a parametrized case is named by its function
    if len(parts) == 2:
        return "" if leaf in names else f"{parts[0]} has no test function {leaf}"
    if len(parts) == 3:
        return "" if leaf in classes.get(parts[1], set()) else f"{parts[0]} has no {parts[1]}::{leaf}"
    return f"{test_id!r} is not a test id"


# ---------------------------------------------------------------- the change records
def read_config(root: Path) -> tuple[dict | None, list[dict]]:
    path = root / "changes" / "_config.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return None, [finding("bad-config", "changes/_config.json", "the file is not there: change records are not adopted in this checkout")]
    except ValueError as e:
        return None, [finding("bad-config", "changes/_config.json", f"not valid JSON ({e})")]
    if not isinstance(cfg, dict) or set(cfg) != {"adopted_on", "mode"}:
        return None, [finding("bad-config", "changes/_config.json", 'it must be an object with exactly "adopted_on" and "mode"')]
    if cfg["mode"] not in MODES:
        return None, [finding("bad-config", "changes/_config.json", '"mode" must be "shadow" or "enforce"')]
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(cfg["adopted_on"])):
            raise ValueError("not YYYY-MM-DD")
        datetime.date.fromisoformat(cfg["adopted_on"])
    except ValueError:
        return None, [finding("bad-config", "changes/_config.json", '"adopted_on" must be a date like 2026-12-08')]
    return cfg, []


def record_problems(rec, stem: str) -> list[str]:
    """Everything wrong with one record's shape, as plain sentences."""
    if not isinstance(rec, dict):
        return ["a record is a JSON object"]
    bad: list[str] = []
    if "evidence" in rec:
        bad.append('"evidence" is written by the machine, never by a person')
    for key in sorted(set(rec) - RECORD_KEYS - {"evidence"}):
        bad.append(f"unknown key {key!r}")
    if rec.get("id") != stem:
        bad.append(f'"id" must be {stem!r}, the name of the file')
    if not CHANGE_ID.match(stem):
        bad.append("the file name must be lower-case letters, digits and hyphens (2 to 64 of them)")
    for key in ("title", "why"):
        if not isinstance(rec.get(key), str) or not rec[key].strip():
            bad.append(f"{key!r} must be a sentence")
    kind = rec.get("kind")
    if kind not in TYPES:
        bad.append(f'"kind" must be one of {", ".join(TYPES)}')
    claims = rec.get("claims")
    if not isinstance(claims, list):
        return bad + ['"claims" must be a list']
    if kind in NEEDS_RECORD and not claims:
        bad.append(f"a {kind} record needs at least one claim")
    seen: set = set()
    for i, claim in enumerate(claims, 1):
        if not isinstance(claim, dict):
            bad.append(f"claim {i} must be an object")
            continue
        for key in sorted(set(claim) - CLAIM_KEYS):
            bad.append(f"claim {i}: unknown key {key!r}")
        cid = claim.get("id")
        if not isinstance(cid, str) or not cid.strip():
            bad.append(f"claim {i} needs an id")
        elif cid in seen:
            bad.append(f"claim id {cid!r} is used twice")
        else:
            seen.add(cid)
        if not isinstance(claim.get("text"), str) or not claim["text"].strip():
            bad.append(f"claim {i} needs its text")
        for key in ("tests", "mutants"):
            val = claim.get(key, [])
            if not isinstance(val, list) or not all(isinstance(v, str) and v for v in val):
                bad.append(f"claim {i}: {key!r} must be a list of names")
    if "impact" in rec and rec["impact"] not in IMPACTS:
        bad.append(f'"impact" must be one of {", ".join(IMPACTS)}, or left out')
    limits = rec.get("limits", [])
    if not isinstance(limits, list) or not all(isinstance(v, str) and v for v in limits):
        bad.append('"limits" must be a list of sentences')
    return bad


def read_records(root: Path, tests: dict, mutants: set[str]) -> tuple[dict[str, dict], list[dict]]:
    """Every changes/<id>.json, with a 'valid' flag; the findings are what is wrong inside them."""
    records: dict[str, dict] = {}
    found: list[dict] = []
    folder = root / "changes"
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if path.name.startswith("_"):
            continue
        stem = path.stem
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            found.append(finding("bad-record", stem, f"not valid JSON ({e})"))
            records[stem] = {"valid": False, "id": stem}
            continue
        problems = record_problems(rec, stem)
        for p in problems:
            found.append(finding("bad-record", stem, p))
        if problems:
            records[stem] = {"valid": False, "id": stem}
            continue
        records[stem] = {"valid": True, **rec}
        for claim in rec["claims"]:
            where = f"{stem}/{claim['id']}"
            if rec["kind"] in NEEDS_RECORD and not claim.get("tests") and not claim.get("mutants"):
                found.append(finding("claim-without-check", where, "it names no test and no mutant that would notice if it stopped being true"))
            for tid in claim.get("tests", []):
                why = check_test_id(tid, tests)
                if why:
                    found.append(finding("test-missing", where, f"{tid}: {why}"))
            for mid in claim.get("mutants", []):
                if mid not in mutants:
                    found.append(finding("mutant-missing", where, f"{mid}: tools/mutate.py has no such mutant"))
    return records, found


# ---------------------------------------------------------------- git
def git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise GitError(f"cannot run git: {e}") from e
    if r.returncode:
        raise GitError(r.stderr.strip() or f"git {args[0]} failed")
    return r.stdout


def read_commits(root: Path, rng: str | None) -> list[dict]:
    if not rng:
        try:
            git(root, "rev-parse", "--verify", "-q", "HEAD")
        except GitError:
            git(root, "rev-parse", "--git-dir")                              # raises when this is no repository at all
            return []                                                       # a repository with no commit yet
    out = git(root, "log", "--name-only", "--format=" + GIT_FORMAT, rng or "HEAD", "--")
    commits = []
    for chunk in out.split("\x1e")[1:]:
        sha, parents, date, subject, trailers, names = chunk.split("\x1f", 5)
        commits.append({
            "sha": sha, "parents": parents.split(), "date": date[:10], "subject": subject,
            "changes": [t.strip() for t in trailers.split("\x1d") if t.strip()],
            "files": {n for n in names.splitlines() if n.strip()},
        })
    return commits


def parse_subject(subject: str) -> dict | None:
    m = SUBJECT.match(subject)
    if m and m["type"] in TYPES:
        return {"type": m["type"], "scope": m["scope"] or "", "breaking": bool(m["bang"])}
    if subject.startswith('Revert "'):                                      # what `git revert` writes by itself
        return {"type": "revert", "scope": "", "breaking": False}
    return None


def touched_records(files: set[str]) -> set[str]:
    out = set()
    for f in files:
        parts = f.split("/")
        if len(parts) == 2 and parts[0] == "changes" and parts[1].endswith(".json") and not parts[1].startswith("_"):
            out.add(parts[1][:-5])
    return out


# ---------------------------------------------------------------- the report
def analyse(root: Path, rng: str | None = None, strict: bool = False) -> dict:
    root = Path(root)
    config, found = read_config(root)
    tests, mutants = index_tests(root), mutant_index(root)
    records, more = read_records(root, tests, mutants)
    found += more
    commits = read_commits(root, rng)
    adopted = config["adopted_on"] if config else None

    judged, before, merges = [], 0, 0
    by_type: dict[str, int] = {}
    bound: dict[str, list[dict]] = {}
    for c in commits:
        if len(c["parents"]) > 1:
            merges += 1
            continue
        if adopted is None or c["date"] < adopted:
            before += 1
            continue
        judged.append(c)
        short, subject = c["sha"][:7], c["subject"]
        info = parse_subject(subject)
        name = info["type"] if info else "other"
        by_type[name] = by_type.get(name, 0) + 1
        if info is None:
            found.append(finding("not-conventional", subject, "it must start with type(scope): and the type must be one of " + ", ".join(TYPES), short))
        ids = set(c["changes"]) | touched_records(c["files"])
        for cid in sorted(ids):
            if not CHANGE_ID.match(cid):
                found.append(finding("unknown-change", subject, f"{cid!r} is not a change id", short))
            elif cid not in records:
                found.append(finding("unknown-change", subject, f"there is no changes/{cid}.json", short))
            else:
                bound.setdefault(cid, []).append(c)
        if info and (info["type"] in NEEDS_RECORD or info["breaking"]) and info["scope"] not in INTERNAL_SCOPES:
            kinds = {records[i].get("kind") for i in ids if i in records and records[i]["valid"]}
            if not ids:
                found.append(finding("unbound-change", subject, f"a {info['type']} commit needs 'Change: <id>' or a changes/<id>.json of its own", short))
            elif kinds and not kinds & set(NEEDS_RECORD):
                found.append(finding("kind-mismatch", subject, f"it is a {info['type']} but every record it belongs to is a {'/'.join(sorted(kinds))}", short))

    if rng is None:                                                         # with a range, the commit that made a record may be outside it
        for rid, rec in sorted(records.items()):
            if rec["valid"] and rec["kind"] in NEEDS_RECORD and rid in bound:
                kinds = {(parse_subject(c["subject"]) or {}).get("type") for c in bound[rid]}
                if rec["kind"] not in kinds:
                    found.append(finding("kind-mismatch", rid, f"the record says {rec['kind']} but no {rec['kind']} commit belongs to it"))

    changes = []
    for rid, rec in sorted(records.items()):
        claims = rec.get("claims", [])
        changes.append({
            "id": rid, "valid": rec["valid"], "kind": rec.get("kind", ""), "title": rec.get("title", ""),
            "commits": [{"sha": c["sha"][:7], "subject": c["subject"]} for c in reversed(bound.get(rid, []))],
            "claims": len(claims), "tests": sum(len(c.get("tests", [])) for c in claims), "mutants": sum(len(c.get("mutants", [])) for c in claims),
        })
    return {
        "range": rng or "", "mode": config["mode"] if config else "shadow", "adopted_on": adopted or "",
        "enforced": bool(strict) or (config is not None and config["mode"] == "enforce"),
        "commits": {"total": len(commits), "judged": len(judged), "before_adoption": before, "merges": merges, "by_type": dict(sorted(by_type.items()))},
        "changes": changes, "findings": found,
    }


HEADLINE = {False: "shadow mode: nothing here fails a build", True: "enforcing: a finding fails the build"}
NOT_PROVEN = ("What this does not prove: that the tests a claim names really check it, that the claim is true, or that the commits "
              "before adoption were any good. It only says the records and the commits agree with each other.")


def render_text(rep: dict) -> str:
    c = rep["commits"]
    lines = [f"zinc change report  ({HEADLINE[rep['enforced']]})"]
    lines.append(f"records adopted on {rep['adopted_on']}" if rep["adopted_on"] else "records are not adopted in this checkout: no commit is judged")
    if rep["range"]:
        lines.append(f"range: {rep['range']}")
    lines.append(f"commits: {c['judged']} judged, {c['before_adoption']} before adoption (not judged), {c['merges']} merges (skipped)")
    if c["by_type"]:
        lines.append("judged, by type: " + ", ".join(f"{k} {v}" for k, v in c["by_type"].items()))
    lines += ["", f"change records ({len(rep['changes'])})"]
    for ch in rep["changes"]:
        if ch["valid"]:
            lines.append(f"  {ch['id']}  [{ch['kind']}]  {ch['title']}")
            lines.append(f"      {len(ch['commits'])} commits, {ch['claims']} claims, {ch['tests']} tests named, {ch['mutants']} mutants named")
        else:
            lines.append(f"  {ch['id']}  (not readable, see the findings)")
    lines += ["", f"findings ({len(rep['findings'])})"]
    for f in rep["findings"]:
        lines.append(f"  [{f['id']}] {(f['commit'] + ' ') if f['commit'] else ''}{f['where']}: {f['detail']}")
    if not rep["findings"]:
        lines.append("  none")
    return "\n".join(lines + ["", NOT_PROVEN, ""])


def render_markdown(rep: dict) -> str:
    c = rep["commits"]
    lines = [f"## Change report ({HEADLINE[rep['enforced']]})", ""]
    lines.append(f"Records adopted on **{rep['adopted_on']}**." if rep["adopted_on"] else "Records are **not adopted** in this checkout: no commit is judged.")
    if rep["range"]:
        lines.append(f"Range: `{rep['range']}`.")
    lines.append(f"Commits: {c['judged']} judged, {c['before_adoption']} before adoption (not judged), {c['merges']} merges (skipped).")
    if c["by_type"]:
        lines.append("Judged, by type: " + ", ".join(f"{k} {v}" for k, v in c["by_type"].items()) + ".")
    lines += ["", "| change | kind | commits | claims | tests named | mutants named |", "|---|---|---|---|---|---|"]
    for ch in rep["changes"]:
        lines.append(f"| `{ch['id']}` {ch['title']} | {ch['kind']} | {len(ch['commits'])} | {ch['claims']} | {ch['tests']} | {ch['mutants']} |")
    lines += ["", f"### Findings ({len(rep['findings'])})", ""]
    lines += [f"- `{f['id']}` {('`' + f['commit'] + '` ') if f['commit'] else ''}{f['where']}: {f['detail']}" for f in rep["findings"]] or ["None."]
    return "\n".join(lines + ["", f"_{NOT_PROVEN}_", ""])


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Report on commits and change records. In shadow mode (the default configuration) it never fails a build;"
                                             ' with "mode": "enforce" in changes/_config.json, or --strict, a finding exits 1.')
    ap.add_argument("--range", help="only these commits, e.g. v0.2.0..HEAD")
    ap.add_argument("--root", default=str(ROOT), help="the checkout to look at (default: this one)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if there is any finding, whatever the configuration says")
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="machine-readable report")
    fmt.add_argument("--markdown", action="store_true", help="report as Markdown")
    args = ap.parse_args(argv)
    try:
        rep = analyse(Path(args.root), args.range, args.strict)
    except GitError as e:
        print(f"trace: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif args.markdown:
        sys.stdout.write(render_markdown(rep))
    else:
        sys.stdout.write(render_text(rep))
    return 1 if rep["enforced"] and rep["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
