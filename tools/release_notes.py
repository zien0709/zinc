"""Draft release notes from what the repository and the release run already hold. No model writes a word of them.

    python tools/release_notes.py [--tag v0.2.0-rc.1] [--summary assets/ci-summary.json] [--out RELEASE_NOTES.md]

Reads: changes/<id>.json, the commits since the previous release tag, the settings table (zinc/options.py, then and now) and
ci-summary.json from tools/report.py. It needs the whole history and the tags, and it creates no release and publishes nothing.

The order is a table (RULES), not a judgement. Three things are pinned, whatever else is in the release:
  1. a change marked as a security fix comes first;
  2. what behaves differently if you change nothing (breaking changes, changed or new default settings) comes second;
  3. what was not checked has a section of its own, always written and never folded away.
Every listed change says, folded, why it is where it is.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from ci_plan import RELEASE_TAG, read_version, tag_for                                                      # noqa: E402
from report import NOT_PROVEN as PROJECT_NOT_PROVEN                                                         # noqa: E402


def _load_trace():
    """tools/trace.py under a name of its own: `import trace` would get the standard library's module of that name."""
    spec = importlib.util.spec_from_file_location("zinc_trace_for_notes", HERE / "trace.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


trace = _load_trace()

# The ranking table. A change goes to the FIRST line that fits it; the order of the lines is the order on the page.
RULES = (
    ("security", "marked as a security fix", "標記為安全性修正"),
    ("breaking", "breaks or changes something you may rely on", "會改變你原本依賴的行為"),
    ("feat", "a new feature", "新功能"),
    ("fix", "a fix", "修正"),
    ("perf", "faster or lighter", "速度或大小"),
    ("other", "another kind of change", "其他改動"),
    ("internal", "behind the scenes: tests, build and tooling only", "幕後：只動到測試、建置、工具"),
)
RULE_AT = {rule[0]: n for n, rule in enumerate(RULES, 1)}
STAGE = {"alpha": 0, "beta": 1, "rc": 2, None: 3}                          # 3 = a stable release
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.M)


class NotesError(RuntimeError):
    pass


def tag_key(tag: str) -> tuple | None:
    """Sortable version of a release tag, or None for a tag that does not name a release."""
    found = RELEASE_TAG.fullmatch(tag)
    if not found:
        return None
    return (tuple(int(x) for x in found["base"].split(".")), STAGE[found["kind"]], int(found["n"] or 0))


def is_stable(key: tuple) -> bool:
    return key[1] == STAGE[None]


def previous_tags(root: Path, tag: str, version: str) -> tuple[str, str]:
    """(where the list of changes starts, what the default settings are compared with); "" when there is no such tag.

    A stable release lists everything since the last stable one. A pre-release lists what is new since the last release of any
    kind. Defaults are always compared with the last STABLE release, because that is what most people have installed."""
    name = tag or tag_for(version) or ""
    mine = tag_key(name)
    if mine is None:
        raise NotesError(f"{(tag or version)!r} does not name a release (expected v1.2.3 or v1.2.3-rc.1)")
    reachable = {t: tag_key(t) for t in trace.git(root, "tag", "--merged", "HEAD").split() if tag_key(t)}
    if tag:
        older = {t: k for t, k in reachable.items() if k < mine}
    else:                                                                   # a rehearsal: no tag yet, so "since what is already out"
        here = set(trace.git(root, "tag", "--points-at", "HEAD").split())
        older = {t: k for t, k in reachable.items() if k <= mine and t not in here}
    stable = {t: k for t, k in older.items() if is_stable(k)}
    changes_from = stable if is_stable(mine) else older
    return (max(changes_from, key=changes_from.get, default=""), max(stable, key=stable.get, default=""))


# ---------------------------------------------------------------- default settings, then and now
def load_options(source: str, where: str) -> dict:
    """{key: (label, default)} from the text of a zinc/options.py. It is run, not parsed, so that a default written as a name or
    an expression is compared by its value."""
    mod = types.ModuleType(f"zinc_options_at_{re.sub(r'[^A-Za-z0-9]', '_', where)}")
    sys.modules[mod.__name__] = mod
    try:
        exec(compile(source, where, "exec"), mod.__dict__)
        return {key: (opt.label, opt.default) for key, opt in mod.OPTIONS.items()}
    except Exception as e:                                                  # noqa: BLE001 - whatever an old file does, say which one
        raise NotesError(f"cannot read the settings of {where}: {type(e).__name__}: {e}") from e
    finally:
        sys.modules.pop(mod.__name__, None)


def default_changes(root: Path, base: str) -> dict | None:
    """Settings whose default changed, appeared or disappeared since `base`; None when there is nothing to compare with."""
    path = root / "zinc" / "options.py"
    if not base or not path.is_file():
        return None
    try:
        old_source = trace.git(root, "show", f"{base}:zinc/options.py")
    except trace.GitError:
        return None
    old, new = load_options(old_source, base), load_options(path.read_text(encoding="utf-8"), "this commit")
    return {
        "changed": [(k, new[k][0], old[k][1], new[k][1]) for k in new if k in old and old[k][1] != new[k][1]],
        "added": [(k, new[k][0], new[k][1]) for k in new if k not in old],
        "removed": [(k, old[k][0], old[k][1]) for k in old if k not in new],
    }


# ---------------------------------------------------------------- what is in the release
def read_record_files(root: Path) -> tuple[dict, list[str]]:
    records, unreadable = {}, []
    for f in sorted((root / "changes").glob("*.json")):
        if f.name.startswith("_"):
            continue
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rec = None
        if trace.record_problems(rec, f.stem):
            unreadable.append(f.stem)
        else:
            records[f.stem] = rec
    return records, unreadable


def breaking_by_footer(root: Path, rng: str | None) -> set[str]:
    out = trace.git(root, "log", "--format=%H%x1f%B%x1e", rng or "HEAD", "--")
    pairs = (chunk.strip().split("\x1f", 1) for chunk in out.split("\x1e") if "\x1f" in chunk)
    return {sha for sha, body in pairs if BREAKING_FOOTER.search(body)}


def rule_of(record: dict, commits: list[dict]) -> str:
    if record.get("impact") == "security":
        return "security"
    if record.get("impact") == "breaking" or any(c["breaking"] for c in commits):
        return "breaking"
    if commits and all(c["scope"] in trace.INTERNAL_SCOPES for c in commits):
        return "internal"
    return record["kind"] if record["kind"] in trace.NEEDS_RECORD else "other"


def collect(root: Path, base: str) -> dict:
    """The changes of this release, ranked, plus the commits no record speaks for."""
    records, unreadable = read_record_files(root)
    rng = f"{base}..HEAD" if base else None
    footers = breaking_by_footer(root, rng)
    bound: dict[str, list[dict]] = {}
    loose, loose_internal = [], 0
    for c in reversed(trace.read_commits(root, rng)):                       # oldest first
        if len(c["parents"]) > 1:
            continue
        info = trace.parse_subject(c["subject"]) or {"type": "", "scope": "", "breaking": False}
        commit = {"sha": c["sha"][:7], "subject": c["subject"], "scope": info["scope"], "type": info["type"],
                  "breaking": info["breaking"] or c["sha"] in footers}
        ids = (set(c["changes"]) | trace.touched_records(c["files"])) & set(records)
        for rid in ids:
            bound.setdefault(rid, []).append(commit)
        if ids or not (commit["breaking"] or commit["type"] in trace.NEEDS_RECORD):
            continue
        if commit["scope"] in trace.INTERNAL_SCOPES and not commit["breaking"]:
            loose_internal += 1
        else:
            loose.append(commit)

    old_records = set()
    if base:
        old_records = {Path(n).stem for n in trace.git(root, "ls-tree", "--name-only", base, "changes/").split()}
    items = []
    for rid, rec in records.items():
        new = rid not in old_records
        commits = bound.get(rid, [])
        if not new and not commits:
            continue
        claims = rec.get("claims", [])
        items.append({
            "id": rid, "title": rec["title"], "why": rec["why"], "kind": rec["kind"], "limits": rec.get("limits", []),
            "follow_up": not new, "commits": commits, "claims": len(claims),
            "tests": sum(len(c.get("tests", [])) for c in claims), "mutants": sum(len(c.get("mutants", [])) for c in claims),
            "rule": rule_of(rec, commits),
        })
    # Inside one rule: new before follow-up, then more claims, then more tests and mutants named, then by name.
    items.sort(key=lambda i: (RULE_AT[i["rule"]], i["follow_up"], -i["claims"], -(i["tests"] + i["mutants"]), i["id"]))
    return {"items": items, "loose": loose, "loose_internal": loose_internal, "unreadable": unreadable}


# ---------------------------------------------------------------- the page
def safe(text) -> str:
    """Text from a record or a commit, for a GitHub page: outside `code`, "<" cannot open an HTML tag and "@name" notifies nobody."""
    parts = " ".join(str(text).split()).split("`")
    paired = len(parts) % 2 == 1
    for n, part in enumerate(parts):
        if not (paired and n % 2):
            parts[n] = part.replace("<", "&lt;").replace("@", "@\u200b")
    return "`".join(parts)


def shown(*values) -> list[str]:
    """The values as table cells. Long ones are cut to the same window, which starts a little before they first differ: two long
    defaults that changed near the end must not look the same."""
    texts = [json.dumps(v, ensure_ascii=False, default=str) for v in values]
    start = max(len(os.path.commonprefix(texts)) - 20, 0) if len(texts) > 1 and max(map(len, texts)) > 60 else 0
    cells = []
    for text in texts:
        cut = ("..." if start else "") + text[start:start + 54] + ("..." if len(text) > start + 54 else "")
        text = text if len(text) <= 60 else cut
        cells.append("`" + text.replace("`", "'").replace("|", "\\|") + "`")
    return cells


def render_item(item: dict) -> list[str]:
    en, zh = next((r[1], r[2]) for r in RULES if r[0] == item["rule"])
    tail = ", follow-up / 後續修正" if item["follow_up"] else ""
    out = [f"- **{safe(item['title'])}** (`{item['id']}`{tail})", "", "  <details><summary>Why it is here / 為什麼排這裡</summary>", "",
           f"  - Rule {RULE_AT[item['rule']]} of {len(RULES)}: {en}. {zh}。",
           f"  - Inside that rule, more goes first (claims: {item['claims']}, tests named: {item['tests']}, mutants named: {item['mutants']}).",
           f"  - Why it was done: {safe(item['why'])}"]
    out += [f"  - {c['sha']} {safe(c['subject'])}" for c in item["commits"]]
    return out + ["", "  </details>", ""]


def settings_table(changes: dict, base: str) -> list[str]:
    rows = [f"| `{k}` {safe(label)} | {' | '.join(shown(old, new))} |" for k, label, old, new in changes["changed"]]
    rows += [f"| `{k}` {safe(label)} | (new setting / 新設定) | {shown(new)[0]} |" for k, label, new in changes["added"]]
    rows += [f"| `{k}` {safe(label)} | {shown(old)[0]} | (removed / 已移除) |" for k, label, old in changes["removed"]]
    if not rows:
        return []
    return [f"Default settings, compared with `{base}` / 預設值（和 `{base}` 比）：", "",
            f"| setting / 設定 | in `{base}` | now / 現在 |", "|---|---|---|", *rows, ""]


def not_checked(found: dict, summary, sha: str, defaults_base: str, defaults: dict | None) -> list[str]:
    out = []
    if not isinstance(summary, dict) or not isinstance(summary.get("areas"), list) or not sha.startswith(str(summary.get("commit") or "?")):
        out.append("- **No results of a release run for this commit were available**, so nothing here says that it builds or that "
                   "its tests pass. 沒有這個 commit 的 CI 結果。")
    else:
        bad = [f"{a.get('id')}: {a.get('verdict')}" for a in summary["areas"] if a.get("verdict") != "ok"]
        where = f" ([run]({summary['run_url']}))" if str(summary.get("run_url", "")).startswith("https://") else ""
        out.append(f"- **Release run: {summary.get('overall')}**{where}. " + (
            "Not ok: " + ", ".join(bad) + ". The full report says what each one means." if bad else "Every area of the report says ok."))
    if defaults is None:
        out.append("- Default settings were not compared: there is no earlier stable release to compare with here. 沒有比對預設值。")
    else:
        out.append(f"- Only the settings table (`zinc/options.py`) is compared with `{defaults_base}`; a default written elsewhere in the "
                   "code is not seen.")
    out.append("- \"Security\" and \"breaking\" are marks people write. A change nobody marked is not detected.")
    if found["loose"] or found["loose_internal"]:
        out.append(f"- {len(found['loose']) + found['loose_internal']} feature or fix commits in this range have no change record, "
                   "so no claim or limit is written down for them.")
    out += [f"- `changes/{rid}.json` could not be read, so it is missing from this page." for rid in found["unreadable"]]
    seen = set()
    for item in found["items"]:
        for limit in item["limits"]:
            if limit not in seen:
                seen.add(limit)
                out.append(f"- {safe(limit)} (`{item['id']}`)")
    return out + [f"- {line}" for line in PROJECT_NOT_PROVEN]


def render(found: dict, *, name: str, changes_base: str, defaults_base: str, defaults: dict | None, summary, sha: str) -> str:
    since = f"Changes since `{changes_base}` / 自 `{changes_base}` 以來的改動" if changes_base else "Everything so far / 目前為止的全部"
    out = [f"# zinc {name}: release notes (draft)", "",
           f"{since}. Commit `{sha[:12]}`.", "",
           "_Put together by `tools/release_notes.py` from change records, commits, the settings table and the release run. "
           "The text of each change comes from its record and is in English only for now. 各項內容目前只有英文。_", ""]
    by_rule = {rule[0]: [i for i in found["items"] if i["rule"] == rule[0]] for rule in RULES}

    out += ["## Security / 安全性", ""]
    for item in by_rule["security"]:
        out += render_item(item)
    if not by_rule["security"]:
        out += ["No change here is marked as a security fix. That is what the records say, not the result of an audit. "
                "沒有任何改動被標記為安全性修正（這不是安全稽核的結論）。", ""]

    out += ["## Different even if you change nothing / 什麼都不改也會不一樣", ""]
    loose_breaking = [c for c in found["loose"] if c["breaking"]]
    for item in by_rule["breaking"]:
        out += render_item(item)
    out += [f"- **{safe(c['subject'])}** ({c['sha']}, marked breaking, no change record)" for c in loose_breaking]
    out += [""] if loose_breaking else []
    table = settings_table(defaults, defaults_base) if defaults else []
    out += table
    if not by_rule["breaking"] and not loose_breaking and not table:
        out += ["Nothing was found: no change marked as breaking and no default setting that differs." if defaults is not None else
                "No change is marked as breaking; default settings were not compared (see below).", ""]

    out += ["## What changed / 改了什麼", ""]
    main = [i for rule in ("feat", "fix", "perf", "other") for i in by_rule[rule]]
    for item in main:
        out += render_item(item)
    if not main:
        out += ["Nothing else has a change record. 沒有其他改動紀錄。", ""]

    out += ["## Not checked / 沒有驗證的部分", "", *not_checked(found, summary, sha, defaults_base, defaults), ""]

    if by_rule["internal"]:
        out += ["<details><summary>Behind the scenes / 幕後改動 (" + str(len(by_rule["internal"])) + ")</summary>", ""]
        for item in by_rule["internal"]:
            out += render_item(item)
        out += ["</details>", ""]
    others = [c for c in found["loose"] if not c["breaking"]]
    if others:
        out += [f"<details><summary>Features and fixes without a change record / 沒有改動紀錄的 commit ({len(others)})</summary>", ""]
        out += [f"- {c['sha']} {safe(c['subject'])}" for c in others]
        out += ["", "</details>", ""]
    return "\n".join(out)


def build(root: Path, tag: str = "", summary=None, sha: str = "") -> str:
    root = Path(root)
    if trace.git(root, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise NotesError("this checkout is shallow: the notes need the whole history and the tags (fetch-depth: 0)")
    version = read_version(root)
    changes_base, defaults_base = previous_tags(root, tag, version)
    sha = sha or trace.git(root, "rev-parse", "HEAD").strip()
    name = tag or f"{version} (rehearsal, no tag)"
    return render(collect(root, changes_base), name=name, changes_base=changes_base, defaults_base=defaults_base,
                  defaults=default_changes(root, defaults_base), summary=summary, sha=sha)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Draft release notes from change records, commits, default settings and ci-summary.json. "
                                             "It creates no release.")
    ap.add_argument("--tag", default="", help="the release tag being built; leave empty for a rehearsal")
    ap.add_argument("--summary", help="ci-summary.json written by tools/report.py")
    ap.add_argument("--out", help="write here instead of printing")
    ap.add_argument("--root", default=str(ROOT), help="the checkout to look at (default: this one)")
    args = ap.parse_args(argv)
    summary = None
    if args.summary:
        try:
            summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            summary = None                                                  # the page then says that no results were available
    try:
        text = build(Path(args.root), args.tag, summary)
    except (NotesError, trace.GitError) as e:
        print(f"release_notes: {e}", file=sys.stderr)
        return 2
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
