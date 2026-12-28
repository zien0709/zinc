"""Keep every place that says what zinc can do, and what it is made of, in step with ONE file: docs/data/project.json.

    python tools/sync_docs.py            rewrite the generated regions (run it after editing project.json, pyproject.toml or ci_plan.py)
    python tools/sync_docs.py --check    change nothing; exit 1 if a copy is out of date (the test suite runs this too)

A generated region sits between two comments, so a person reads the file normally and only this script writes inside them:

    <!-- sync:capabilities -->
    ...generated, do not edit by hand...
    <!-- /sync:capabilities -->

Where each fact comes from (so there is exactly one place to change it):

    what zinc can do, the six highlights, the tech stack,
      what each key of the terminal screen does ............ docs/data/project.json
    the version of each library ............................... pyproject.toml  (never typed in project.json)
    the keys, the new-link form and every setting of the
      "try it" screen on the website ....................... zinc/tui.py + zinc/options.py  -> docs/data/tui.json (a whole file, generated)
    the default / smallest / largest secret-suffix length ..... zinc/options.py  (token_length)
    the Python versions that are tested ....................... tools/ci_plan.py  (TEST_PYTHONS)
    the oldest supported Python ............................... pyproject.toml  (requires-python)
    how many settings there are ............................... zinc/options.py  (counted)
    how many tests / deliberate bugs / PBKDF2 rounds .......... tests/*.py, tools/mutate.py, zinc/secret.py  (counted)
    the FQA on the website (questions, answers, which
      document each one points to) ......................... docs/data/faq.json  (every pointer is checked against the real document)
    what zinc does not do, what it inherits from Cloudflare,
      what nobody has checked ............................... docs/data/limits.json  (every claim has to name its proof, and the proof is looked for)
    the five answers AGENTS.md gives as examples of the voice  docs/data/faq.json  (the items marked "voice": true)
    what TEACHING.md lists: every key, game mode, form field, setting, preset, limit and answer
                                                              the same files as above (tui.json, limits.json, faq.json, project.json's tui_help)
    the number of GitHub stars ................................ nowhere in the repository: the page fills it in from data/site.json

Standard library only, and it runs on every Python zinc supports (no tomllib: the few pyproject fields it needs are read with
regular expressions, and a test checks them against the real file).
"""
from __future__ import annotations

import argparse
import ast
import html
import importlib.util
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import ci_plan  # noqa: E402
import site_data  # noqa: E402
import tui_data  # noqa: E402

LANGS = ("en", "zh")
CJK = re.compile(r"[　-〿一-鿿＀-￯]")
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
KNOWN_PLACEHOLDERS = ("settings", "python", "pythons", "mutants", "tests", "pbkdf2", "token_default", "token_min", "token_max", "stars")
BRANCH_URL = "https://github.com/zien0709/zinc/blob/main/"          # where the FQA links to the project's own documents
REGION = re.compile(r"<!-- (/?)sync:([a-z][a-z0-9-]*) -->")
KINDS_ORDER = ("runtime", "library", "optional", "external", "tooling")
UNSAFE_IN_TEXT = re.compile(r"[<>|\n\r\x00]")       # '|' would break a Markdown table cell; the rest would be read as markup (NUL is the renderer's own bookmark)


class SyncError(Exception):
    pass


# ------------------------------------------------------------------------------------------------------------- what is derived
def read_pyproject(root: Path) -> dict[str, Any]:
    """The few fields we need: the Python floor, the runtime dependencies (in order) and the extras, each as {name: minimum}."""
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    floor = re.search(r'^requires-python\s*=\s*"[>=~ ]*(\d+\.\d+)', text, flags=re.M)
    if not floor:
        raise SyncError("pyproject.toml has no requires-python")

    def pins(block: str) -> dict[str, str]:
        block = re.sub(r"#.*", "", block)                   # a comment may contain quotes and operators
        return {m.group(1).lower(): m.group(2) for m in re.finditer(r'"([A-Za-z0-9_.-]+)\s*>=\s*([0-9][0-9A-Za-z.]*)', block)}

    deps = re.search(r"^dependencies\s*=\s*\[(.*?)^\]", text, flags=re.M | re.S)
    if not deps:
        raise SyncError("pyproject.toml has no dependencies list")
    extras: dict[str, dict[str, str]] = {}
    sect = re.search(r"^\[project\.optional-dependencies\]\n(.*?)(?=^\[|\Z)", text, flags=re.M | re.S)
    for m in re.finditer(r"^([a-z0-9_-]+)\s*=\s*\[(.*?)\]", sect.group(1) if sect else "", flags=re.M | re.S):
        extras[m.group(1)] = pins(m.group(2))
    return {"python": floor.group(1), "dependencies": pins(deps.group(1)), "extras": extras}


def count_tests(root: Path) -> int:
    """How many test functions there are (read with ast, so it needs neither pytest nor the project's dependencies)."""
    n = 0
    for path in sorted((root / "tests").glob("test_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                n += 1
    return n


def count_mutants(root: Path) -> int:
    """The number of deliberate bugs in tools/mutate.py (its list `M`)."""
    tree = ast.parse((root / "tools" / "mutate.py").read_text(encoding="utf-8"))
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
        if isinstance(target, ast.Name) and target.id == "M" and isinstance(getattr(node, "value", None), (ast.List, ast.Tuple)):
            return len(node.value.elts)
    raise SyncError("tools/mutate.py has no list called M")


def pbkdf2_rounds(root: Path) -> int:
    m = re.search(r"^_ITER\s*=\s*([0-9_]+)", (root / "zinc" / "secret.py").read_text(encoding="utf-8"), flags=re.M)
    if not m:
        raise SyncError("zinc/secret.py has no _ITER")
    return int(m.group(1).replace("_", ""))


def derive(root: Path) -> dict[str, Any]:
    pj = read_pyproject(root)
    tui = tui_data.build(root)
    token = next(o for o in tui["options"] if o["key"] == "token_length")
    pythons = list(ci_plan.TEST_PYTHONS)
    if not pythons:
        raise SyncError("ci_plan.TEST_PYTHONS is empty")
    return {
        "settings": site_data.count_settings(root),
        "tests": count_tests(root),
        "mutants": count_mutants(root),
        "pbkdf2": pbkdf2_rounds(root),
        "python": pj["python"],
        "pythons": pythons,
        "cheap": list(ci_plan.CHEAP_PYTHONS),
        "floor_python": ci_plan.FLOOR_PYTHON,
        "os_python": ci_plan.OS_PYTHON,
        "tui": tui,
        "token": {"default": token["default"], "min": int(token["min"]), "max": int(token["max"])},
        "pyproject": pj,
    }


def join_list(items: list[str], lang: str) -> str:
    if lang == "zh":
        return "、".join(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ------------------------------------------------------------------------------------------------------------- the data file
def load_project(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / "docs" / "data" / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SyncError(f"docs/data/project.json: {e}") from e


def _pair(where: str, value: Any, errors: list[str], *, optional: bool = False, name_ok: bool = False, allowed: tuple[str, ...] = ("settings", "python", "pythons")) -> None:
    """`name_ok`: the Chinese side may be a bare product name such as "Webhook" (titles only)."""
    if value is None and optional:
        return
    if not isinstance(value, dict) or set(value) != set(LANGS):
        errors.append(f"{where}: needs exactly the keys {list(LANGS)}")
        return
    for lang in LANGS:
        text = value[lang]
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{where}.{lang}: empty")
            continue
        if text != text.strip():
            errors.append(f"{where}.{lang}: spaces at the ends")
        if UNSAFE_IN_TEXT.search(text):
            errors.append(f"{where}.{lang}: contains one of < > | or a line break")
        if text.count("`") % 2 or re.search(r"``", text):
            errors.append(f"{where}.{lang}: unbalanced or empty `code`")
        outside = re.sub(r"`[^`]*`", "", text)                 # what is inside `backticks` is shown as it is: `*3` is a weight, not an emphasis
        if outside.count("~~") % 2:
            errors.append(f"{where}.{lang}: unbalanced ~~strike-through~~")
        if outside.replace("**", "").count("*") % 2 or "**" in outside:
            errors.append(f"{where}.{lang}: unbalanced *emphasis* (bold is not supported)")
        plain = PLACEHOLDER.sub("", re.sub(r"`[^`]*`", "", text))
        if lang == "en" and CJK.search(plain):
            errors.append(f"{where}.en: Chinese text in the English side")
        if lang == "zh" and not CJK.search(text) and not (name_ok and re.fullmatch(r"[A-Za-z0-9.\- ]+", text)):
            errors.append(f"{where}.zh: no Chinese in the Chinese side")
        for name in PLACEHOLDER.findall(text):
            if name not in allowed:
                errors.append(f"{where}.{lang}: unknown placeholder {{{name}}}")


def validate_project(project: Any, root: Optional[Path] = None) -> list[str]:
    """Every problem we can see in the data file, as readable sentences (empty list = fine). With `root`, also checks the stack
    against pyproject.toml."""
    errors: list[str] = []
    if not isinstance(project, dict) or project.get("schema") != 1:
        return ["project.json: schema must be 1"]
    for key in ("highlights", "capabilities", "stack"):
        if not isinstance(project.get(key), list) or not project[key]:
            errors.append(f"{key}: must be a non-empty list")
    if not isinstance(project.get("tui_help"), dict) or not project["tui_help"]:
        errors.append("tui_help: must be an object with one explanation for each key of the terminal screen")
    if errors:
        return errors
    for action, text in project["tui_help"].items():
        _pair(f"tui_help.{action}", text, errors)

    def ids(section: str) -> None:
        seen: set[str] = set()
        for i, item in enumerate(project[section]):
            if not isinstance(item, dict):
                errors.append(f"{section}[{i}]: not an object")
                continue
            ident = item.get("id")
            if not isinstance(ident, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", ident):
                errors.append(f"{section}[{i}]: id must be lowercase letters, digits and dashes")
            elif ident in seen:
                errors.append(f"{section}: id {ident!r} appears twice")
            else:
                seen.add(ident)

    for section in ("highlights", "capabilities", "stack"):
        ids(section)
    if errors:
        return errors
    for h in project["highlights"]:
        _pair(f"highlights.{h['id']}.title", h.get("title"), errors, name_ok=True)
        _pair(f"highlights.{h['id']}.text", h.get("text"), errors)
    for c in project["capabilities"]:
        _pair(f"capabilities.{c['id']}.title", c.get("title"), errors, name_ok=True)
        _pair(f"capabilities.{c['id']}.text", c.get("text"), errors)
        _pair(f"capabilities.{c['id']}.hint", c.get("hint"), errors, optional=True)
    kinds = project.get("kinds")
    if not isinstance(kinds, dict) or set(kinds) != set(KINDS_ORDER):
        errors.append(f"kinds: needs exactly {list(KINDS_ORDER)}")
        kinds = {}
    for k, v in kinds.items():
        _pair(f"kinds.{k}", v, errors)
    for s in project["stack"]:
        where = f"stack.{s['id']}"
        _pair(f"{where}.role", s.get("role"), errors)
        if s.get("kind") not in KINDS_ORDER:
            errors.append(f"{where}.kind: one of {list(KINDS_ORDER)}")
        if not isinstance(s.get("name"), str) or not s["name"].strip() or UNSAFE_IN_TEXT.search(s["name"]):
            errors.append(f"{where}.name: missing or contains markup")
        if not re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}(/[A-Za-z0-9._~/%-]*)?", str(s.get("url", ""))):
            errors.append(f"{where}.url: must be a plain https:// address (no query, no credentials)")
    if root is not None and not errors:
        errors += check_stack_against_pyproject(project, read_pyproject(root))
    return errors


def check_tui_help(project: dict[str, Any], tui: dict[str, Any]) -> list[str]:
    """The website explains every key of the real screen. A key added to zinc/tui.py with no explanation, or an explanation for a key
    that no longer exists, is an error: that is how the "try it" section cannot quietly go out of date."""
    actions = [k["action"] for k in tui["keys"]]
    errors = [f"zinc/tui.py has the key for {a!r} but tui_help in project.json does not explain it" for a in actions if a not in project["tui_help"]]
    errors += [f"tui_help.{a} explains a key that zinc/tui.py no longer has" for a in project["tui_help"] if a not in actions]
    return errors


def check_stack_against_pyproject(project: dict[str, Any], pj: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    by_id = {s["id"]: s for s in project["stack"]}
    wanted = {"library": set(pj["dependencies"]), "optional": {n for k, v in pj["extras"].items() if k != "dev" for n in v}}
    for kind, names in wanted.items():
        have = {s["id"] for s in project["stack"] if s["kind"] == kind}
        for n in sorted(names - have):
            errors.append(f"stack: pyproject.toml needs {n} ({kind}) but project.json does not list it")
        for n in sorted(have - names):
            errors.append(f"stack: {n} is listed as {kind} but pyproject.toml does not have it")
    for n in pj["extras"].get("dev", {}):
        if n in by_id and by_id[n]["kind"] != "tooling":
            errors.append(f"stack: {n} is a development tool, so its kind is 'tooling'")
    if by_id.get("python", {}).get("kind") != "runtime":
        errors.append("stack: the entry with id 'python' must have kind 'runtime'")
    return errors


# ------------------------------------------------------------------------------------------------------------- text helpers
STARS_HTML = {"en": ' <span data-needs="stars" hidden>(right now: <b data-fact="stars"></b>)</span>',
              "zh": '<span data-needs="stars" hidden>（目前 <b data-fact="stars"></b> 顆）</span>'}


def fill(text: str, lang: str, ctx: dict[str, Any], html_mode: bool = False) -> str:
    """Put the derived numbers in. `{stars}` is only a place for the page's script to fill in later, so it exists only in HTML."""
    rounds = ctx["pbkdf2"]
    values = {"settings": str(ctx["settings"]), "python": ctx["python"], "pythons": join_list(ctx["pythons"], lang),
              "mutants": str(ctx["mutants"]), "tests": str(ctx["tests"]), "token_default": str(ctx["token"]["default"]),
              "token_min": str(ctx["token"]["min"]), "token_max": str(ctx["token"]["max"]),
              "pbkdf2": (f"{rounds // 10000} 萬" if lang == "zh" and rounds % 10000 == 0 else f"{rounds:,}")}
    if html_mode:
        values["stars"] = STARS_HTML[lang]

    def one(m: re.Match) -> str:
        name = m.group(1)
        if name not in values:
            raise SyncError(f"{{{name}}} cannot be used here")
        if html_mode and name != "stars":                  # marked, so tools/i18n.py can show the number as {name} and a translation never goes out of date when it changes
            return f"<!-- n:{name} -->{values[name]}<!-- /n:{name} -->"
        return values[name]
    return PLACEHOLDER.sub(one, text)


def to_html_inline(text: str, lang: str = "zh") -> str:
    out = html.escape(text, quote=False)
    spans: list[str] = []

    def code(m: re.Match) -> str:                         # Chinese inside English text is a label from the Chinese-only terminal screen
        tag = ' lang="zh-TW"' if lang == "en" and CJK.search(m.group(1)) else ""
        spans.append(f"<code{tag}>{m.group(1)}</code>")
        return f"\x00{len(spans) - 1}\x00"                # set aside until the end: `*3` must not become <code><em>3</code>
    out = re.sub(r"`([^`]+)`", code, out)
    out = re.sub(r"~~(.+?)~~", r"<s>\1</s>", out)
    out = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", out)
    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], out)


def pair_html(pair: dict[str, str], ctx: dict[str, Any], tag: str = "span") -> str:
    return "".join(f'<{tag} lang="{code}">{fill(to_html_inline(pair[key], key), key, ctx, html_mode=True)}</{tag}>'
                   for key, code in (("en", "en"), ("zh", "zh-Hant")))


def load_missions(root: Path) -> list[dict[str, Any]]:
    """docs/data/missions.json: the chapters of things to try beside the pretend screen. Ids are unique, every text is in both languages."""
    chapters = json.loads((root / "docs" / "data" / "missions.json").read_text(encoding="utf-8"))["chapters"]
    seen: set[str] = set()
    for c in chapters:
        if not 5 <= len(c["items"]) <= 6:
            raise SyncError(f"missions.json: chapter {c['id']} needs 5 or 6 items (has {len(c['items'])})")
        for x in [c, *c["items"]]:
            if x["id"] in seen:
                raise SyncError(f"missions.json: the id {x['id']} is used twice")
            seen.add(x["id"])
        for pair in [c["title"], c.get("hook", {}), c["badge"], *(i["text"] for i in c["items"])]:
            if not (pair.get("en", "").strip() and pair.get("zh", "").strip()):
                raise SyncError(f"missions.json: chapter {c['id']} has a text that is not in both languages")
    return chapters


PRIZE = {"en": "Tick them all to become:", "zh": "全部打勾，你就是："}
POEM_TITLE = {"en": "Every step done. Those six lines were one poem.", "zh": "全部破完。剛剛那六句，其實是一首詩。"}


def html_missions(chapters: list[dict[str, Any]], ctx: dict[str, Any]) -> str:
    def both(pair: dict[str, str]) -> str:
        return re.sub(r"\[\[(.+?)\]\]", r"<kbd>\1</kbd>", pair_html(pair, ctx))
    out = []
    for c in chapters:
        out.append(f'<div class="chapter" data-chapter="{c["id"]}">')
        out.append(f'  <h4>{both(c["title"])}</h4>')
        out.append(f'  <p class="hook">{both(c["hook"])}</p>')
        out.append('  <ol class="missions">')
        for i in c["items"]:
            done = html.escape(json.dumps(i["done"], ensure_ascii=False, separators=(",", ":")), quote=True)
            out.append(f'    <li data-mission="{i["id"]}" data-done="{done}">{both(i["text"])}</li>')
        out.append("  </ol>")
        out.append(f'  <p class="prize">{both(PRIZE)} <b class="badge-name">{both(c["badge"])}</b></p>')
        out.append("</div>")
    # the hooks, read from top to bottom, are one poem; the page shows it when every step is done
    out.append('<div class="poem" id="poem">')
    out.append(f'  <p class="poem-title">{both(POEM_TITLE)}</p>')
    out += [f'  <p class="verse">{both(c["hook"])}</p>' for c in chapters]
    out.append("</div>")
    return "\n".join(out)


def version_of(entry: dict[str, Any], ctx: dict[str, Any]) -> str:
    """What the minimum is, read from pyproject: '≥ 3.14.4'. Programs and services with no pinned version have none."""
    if entry["id"] == "python":
        return f"≥ {ctx['python']}"
    pj = ctx["pyproject"]
    low = pj["dependencies"].get(entry["id"]) or next((v[entry["id"]] for k, v in pj["extras"].items() if k != "dev" and entry["id"] in v), None)
    return f"≥ {low}" if low else ""


# ------------------------------------------------------------------------------------------------------------- Markdown renderers
def md_capabilities(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    rows = []
    for c in project["capabilities"]:
        head = f"**{c['title'][lang]}**" + (f"（{c['hint'][lang]}）" if c.get("hint") and lang == "zh" else
                                            f" ({c['hint'][lang]})" if c.get("hint") else "")
        rows.append(f"| {head} | {fill(c['text'][lang], lang, ctx)} |")
    return "\n".join(["| | |", "|---|---|"] + rows)


def md_stack(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    heads = {"en": ("Part", "Kind", "What it does"), "zh": ("元件", "種類", "做什麼")}[lang]
    rows = [f"| {heads[0]} | {heads[1]} | {heads[2]} |", "|---|---|---|"]
    for s in project["stack"]:
        ver = version_of(s, ctx)
        name = f"[{s['name']}]({s['url']})" + (f" `{ver}`" if ver else "")
        rows.append(f"| {name} | {project['kinds'][s['kind']][lang]} | {fill(s['role'][lang], lang, ctx)} |")
    return "\n".join(rows)


def _names(project: dict[str, Any], ctx: dict[str, Any]) -> list[str]:
    by_id = {s["id"]: s["name"] for s in project["stack"]}
    return [f"{by_id[n]} {v}" for n, v in ctx["pyproject"]["dependencies"].items()]


def inline_values(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> dict[str, str]:
    pys, cheap = ctx["pythons"], ctx["cheap"]
    return {
        "python-floor": ctx["python"],
        "settings": str(ctx["settings"]),
        "pythons-slash": (" / " if lang == "en" else "／").join(pys),
        "pythons-range": f"{pys[0]}–{pys[-1]}",
        "python-floor-job": ctx["floor_python"],
        "python-os-job": ctx["os_python"],
        "token-default": str(ctx["token"]["default"]),
        "token-min": str(ctx["token"]["min"]),
        "token-max": str(ctx["token"]["max"]),
        "tests": str(ctx["tests"]),
        "mutants": str(ctx["mutants"]),
        "pbkdf2": fill("{pbkdf2}", lang, ctx),
        "tui-version": ctx["tui"]["version"],
        "pythons-cheap": join_list(cheap, lang) if lang == "en" else " 與 ".join(cheap),
        "deps-min": join_list(_names(project, ctx), "zh") if lang == "zh" else ", ".join(_names(project, ctx)),
    }


# ------------------------------------------------------------------------------------------------------------- HTML renderers
def html_capabilities(project: dict[str, Any], ctx: dict[str, Any]) -> str:
    out = ['<dl class="caps">']
    for c in project["capabilities"]:
        hint = f'<span class="hint">{pair_html(c["hint"], ctx)}</span>' if c.get("hint") else ""
        out += ['  <div class="cap">',
                f'    <dt>{pair_html(c["title"], ctx)}{hint}</dt>',
                f'    <dd>{pair_html(c["text"], ctx)}</dd>',
                "  </div>"]
    return "\n".join(out + ["</dl>"])


def html_stack(project: dict[str, Any], ctx: dict[str, Any]) -> str:
    out = ['<ul class="stack">']
    for s in project["stack"]:
        ver = version_of(s, ctx)
        out += [f'  <li data-kind="{s["kind"]}">',
                f'    <span class="who"><a class="pkg" href="{html.escape(s["url"])}" rel="noopener">{html.escape(s["name"], quote=False)}</a>'
                + (f'<span class="ver">{html.escape(ver, quote=False)}</span>' if ver else "") + "</span>",
                f'    <span class="kind">{pair_html(project["kinds"][s["kind"]], ctx)}</span>',
                f'    <span class="role">{pair_html(s["role"], ctx)}</span>',
                "  </li>"]
    return "\n".join(out + ["</ul>"])


def key_cap(key: str) -> str:
    return "Ctrl+Q" if key == "ctrl+q" else key


def html_keys(project: dict[str, Any], ctx: dict[str, Any]) -> str:
    head = {"key": {"en": "Key", "zh": "按鍵"}, "label": {"en": "On the screen", "zh": "畫面上的名稱"}, "does": {"en": "What it does", "zh": "做什麼"}}
    out = ['<table class="keys">', "  <thead><tr>"]
    out += [f'    <th scope="col">{pair_html(head[c], ctx)}</th>' for c in ("key", "label", "does")]
    out += ["  </tr></thead>", "  <tbody>"]
    for k in ctx["tui"]["keys"]:
        out += [f'    <tr data-action="{html.escape(k["action"])}">',
                f'      <th scope="row"><kbd>{html.escape(key_cap(k["key"]), quote=False)}</kbd></th>',
                f'      <td><code lang="zh-TW">{html.escape(k["label"], quote=False)}</code></td>',
                f'      <td>{pair_html(project["tui_help"][k["action"]], ctx)}</td>',
                "    </tr>"]
    return "\n".join(out + ["  </tbody>", "</table>"])


def html_highlight(project: dict[str, Any], ctx: dict[str, Any], ident: str) -> str:
    h = next(x for x in project["highlights"] if x["id"] == ident)
    return f'<h3>{pair_html(h["title"], ctx)}</h3>\n<p>\n  {pair_html(h["text"], ctx)}\n</p>'


# ------------------------------------------------------------------------------------------------------------- the FQA
FENCE = re.compile(r"^ {0,3}(```|~~~)")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
PAGE_REF = re.compile(r"^page:([a-z][a-z0-9-]*)$")
DOC_FILE = re.compile(r"^[A-Za-z0-9._-]+\.md$")
FQA_LABELS = {"en": "Details:", "zh": "詳細請看："}
VOICE_COUNT = 5                                      # how many answers AGENTS.md quotes


def load_faq(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / "docs" / "data" / "faq.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SyncError(f"docs/data/faq.json: {e}") from e


def github_slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lower-case, everything but letters, digits, spaces, '-' and '_' dropped, spaces to '-'."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def md_sections(text: str) -> list[tuple[int, str, str]]:
    """[(level, heading, the text under it up to the next heading of the same or a higher level)]. Lines inside a code fence are
    never headings (a shell comment `# 1) cloudflared` is not one)."""
    heads: list[tuple[int, str, int]] = []
    lines = text.split("\n")
    fenced = False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        m = None if fenced else HEADING.match(line)
        if m:
            heads.append((len(m.group(1)), m.group(2), i))
    out = []
    for n, (level, title, at) in enumerate(heads):
        end = next((h[2] for h in heads[n + 1:] if h[0] <= level), len(lines))
        out.append((level, title, "\n".join(lines[at + 1:end])))
    return out


def normalize_see(entry: Any) -> dict[str, Any]:
    return {"ref": entry} if isinstance(entry, str) else entry


def validate_faq(faq: Any, root: Optional[Path] = None) -> list[str]:
    """Every problem in docs/data/faq.json as a readable sentence. With `root`, also that each document it points to has the heading,
    that each quoted sentence is really under it, and that each page section it links to exists in docs/index.html."""
    errors: list[str] = []
    if not isinstance(faq, dict) or faq.get("schema") != 1:
        return ["faq.json: schema must be 1"]
    docs, pages, items = faq.get("docs"), faq.get("pages"), faq.get("items")
    if not isinstance(docs, dict) or not isinstance(pages, dict) or not isinstance(items, list) or not items:
        return ["faq.json: needs docs (an object), pages (an object) and items (a non-empty list)"]
    for ident, d in docs.items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", ident):
            errors.append(f"docs.{ident}: the id must be lowercase letters, digits and dashes")
        if not isinstance(d, dict) or set(d) != set(LANGS):
            errors.append(f"docs.{ident}: needs exactly the keys {list(LANGS)}")
            continue
        for lang in LANGS:
            e = d[lang]
            if not isinstance(e, dict) or set(e) != {"file", "heading"} or not all(isinstance(v, str) and v.strip() for v in e.values()):
                errors.append(f"docs.{ident}.{lang}: needs a file and a heading")
            elif not DOC_FILE.match(e["file"]):
                errors.append(f"docs.{ident}.{lang}.file: a Markdown file in the top folder, e.g. README.md")
    for ident, label in pages.items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", ident):
            errors.append(f"pages.{ident}: the id must be lowercase letters, digits and dashes")
        _pair(f"pages.{ident}", label, errors, allowed=())
    used_docs: set[str] = set()
    used_pages: set[str] = set()
    seen: set[str] = set()
    with_stars = tuple(KNOWN_PLACEHOLDERS)
    without_stars = tuple(n for n in KNOWN_PLACEHOLDERS if n != "stars")
    for i, item in enumerate(items):
        ident = item.get("id") if isinstance(item, dict) else None
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", ident):
            errors.append(f"items[{i}]: the id must be lowercase letters, digits and dashes")
            continue
        if ident in seen:
            errors.append(f"items: id {ident!r} appears twice")
        seen.add(ident)
        _pair(f"items.{ident}.q", item.get("q"), errors, allowed=without_stars)
        _pair(f"items.{ident}.a", item.get("a"), errors, allowed=with_stars)
        if "voice" in item and not isinstance(item["voice"], bool):
            errors.append(f"items.{ident}.voice: true or false")
        if item.get("voice") is True and isinstance(item.get("a"), dict) and "{stars}" in str(item["a"].get("en", "")):
            errors.append(f"items.{ident}: a question that AGENTS.md quotes cannot use {{stars}}, which only the website's script can fill in")
        see = item.get("see", [])
        if not isinstance(see, list):
            errors.append(f"items.{ident}.see: must be a list")
            continue
        for j, raw in enumerate(see):
            e = normalize_see(raw)
            where = f"items.{ident}.see[{j}]"
            ref = e.get("ref") if isinstance(e, dict) else None
            if not isinstance(ref, str) or not set(e) <= {"ref", "quote"}:
                errors.append(f"{where}: a text like 'readme-using', or an object with ref and optionally quote")
                continue
            page = PAGE_REF.match(ref)
            if page:
                used_pages.add(page.group(1))
                if page.group(1) not in pages:
                    errors.append(f"{where}: pages has no {page.group(1)!r}")
                if "quote" in e:
                    errors.append(f"{where}: a page link cannot have a quote")
                continue
            used_docs.add(ref)
            if ref not in docs:
                errors.append(f"{where}: docs has no {ref!r}")
            quote = e.get("quote")
            if quote is not None and (not isinstance(quote, dict) or set(quote) != set(LANGS)
                                      or not all(isinstance(v, str) and v.strip() for v in quote.values())):
                errors.append(f"{where}.quote: needs a non-empty text for each of {list(LANGS)}")
    voices = [i["id"] for i in items if isinstance(i, dict) and i.get("voice") is True]
    if len(voices) != VOICE_COUNT:
        errors.append(f"items: exactly {VOICE_COUNT} questions are marked \"voice\": true (AGENTS.md shows them as the examples of how the project sounds), found {len(voices)}")
    for ident in sorted(set(docs) - used_docs):
        errors.append(f"docs.{ident}: no question uses it")
    for ident in sorted(set(pages) - used_pages):
        errors.append(f"pages.{ident}: no question uses it")
    if root is not None and not errors:
        errors += check_faq_against_documents(faq, root)
    return errors


def check_faq_against_documents(faq: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    cache: dict[str, list[tuple[int, str, str]]] = {}

    def sections(rel: str) -> Optional[list[tuple[int, str, str]]]:
        if rel not in cache:
            try:
                cache[rel] = md_sections((root / rel).read_text(encoding="utf-8"))
            except OSError:
                errors.append(f"faq.json points to {rel}, which does not exist")
                cache[rel] = []
                return None
        return cache[rel]

    for ident, d in faq["docs"].items():
        for lang in LANGS:
            rel, heading = d[lang]["file"], d[lang]["heading"]
            secs = sections(rel)
            if secs is None:
                continue
            found = [s for s in secs if s[1] == heading]
            if len(found) != 1:
                errors.append(f"docs.{ident}.{lang}: {rel} has {len(found)} headings called {heading!r} (needs exactly one)")
    for item in faq["items"]:
        for raw in item.get("see", []):
            e = normalize_see(raw)
            if e["ref"] not in faq["docs"] or "quote" not in e:
                continue
            for lang in LANGS:
                d = faq["docs"][e["ref"]][lang]
                found = [s for s in cache.get(d["file"], []) if s[1] == d["heading"]]
                if len(found) == 1 and e["quote"][lang] not in found[0][2]:
                    errors.append(f"items.{item['id']}: {d['file']} under {d['heading']!r} does not say {e['quote'][lang]!r}")
    index = root / "docs" / "index.html"
    page_text = index.read_text(encoding="utf-8") if index.exists() else ""
    for ident in faq["pages"]:
        if len(re.findall(rf'\bid="{re.escape(ident)}"', page_text)) != 1:
            errors.append(f"pages.{ident}: docs/index.html needs exactly one element with id=\"{ident}\"")
    return errors


def doc_url(entry: dict[str, str]) -> str:
    return f"{BRANCH_URL}{entry['file']}#{urllib.parse.quote(github_slug(entry['heading']), safe='-_')}"


def see_html(faq: dict[str, Any], item: dict[str, Any], lang: str) -> str:
    links = []
    for raw in item.get("see", []):
        ref = normalize_see(raw)["ref"]
        page = PAGE_REF.match(ref)
        if page:
            links.append(f'<a href="#{page.group(1)}">{html.escape(faq["pages"][page.group(1)][lang], quote=False)}</a>')
        else:
            d = faq["docs"][ref][lang]
            links.append(f'<a href="{html.escape(doc_url(d))}" rel="noopener">{html.escape(d["file"] + ": " + d["heading"], quote=False)}</a>')
    if not links:
        return ""
    return f'<p class="see">{FQA_LABELS[lang]}{" " if lang == "en" else ""}{(", " if lang == "en" else "、").join(links)}</p>'


def html_faq(faq: dict[str, Any], ctx: dict[str, Any]) -> str:
    out = ['<div class="faq">']
    for item in faq["items"]:
        out += [f'  <details class="qa" id="fqa-{item["id"]}">',
                f'    <summary>{pair_html(item["q"], ctx)}</summary>',
                '    <div class="qa-body">']
        for key, code in (("en", "en"), ("zh", "zh-Hant")):
            out += [f'      <div lang="{code}">',
                    f'        <p>{fill(to_html_inline(item["a"][key], key), key, ctx, html_mode=True)}</p>']
            see = see_html(faq, item, key)
            if see:
                out.append(f"        {see}")
            out.append("      </div>")
        out += ["    </div>", "  </details>"]
    return "\n".join(out + ["</div>"])


# ------------------------------------------------------------------------------------------------------------- the limits
LIMIT_KINDS = ("cannot", "inherited", "unverified")
PROOF_FILE = "tests/test_limits.py"
PROOF_PREFIX = "test_proof_"
SOURCE_URL = re.compile(r"https://[a-z0-9.-]+\.[a-z]{2,}(/[A-Za-z0-9._~/%-]*)?")
PROOF_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*")
LIMITS_REGION = re.compile(r"<!-- sync:limits -->.*?<!-- /sync:limits -->", re.S)
README_OF = {"en": "README.md", "zh": "README.zh-Hant.md"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def load_limits(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / "docs" / "data" / "limits.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SyncError(f"docs/data/limits.json: {e}") from e


def proof_test_name(ident: str) -> str:
    """Where the proof of a 'cannot' lives: the limit `rules-do-not-combine` is proved by `test_proof_rules_do_not_combine`."""
    return PROOF_PREFIX + ident.replace("-", "_")


def _proof_shape(where: str, ident: str, kind: str, proof: Any) -> list[str]:
    if not isinstance(proof, dict):
        return [f"{where}.proof: needs an object"]
    keys, errors = set(proof), []
    strings = all(isinstance(v, str) and v.strip() and "\n" not in v for v in proof.values())
    if not strings:
        return [f"{where}.proof: every value must be a one-line text"]
    if kind == "cannot":
        if keys != {"test"}:
            errors.append(f"{where}.proof: a 'cannot' is proved by a test, and by nothing else: {{\"test\": ...}}")
        elif proof["test"] != f"{PROOF_FILE}::{proof_test_name(ident)}":
            errors.append(f"{where}.proof.test: must be {PROOF_FILE}::{proof_test_name(ident)}")
    elif kind == "inherited":
        if not {"source", "checked"} <= keys <= {"source", "checked", "test"}:
            errors.append(f"{where}.proof: needs source and checked (and may name the test of what zinc does about it)")
        else:
            if not SOURCE_URL.fullmatch(proof["source"]):
                errors.append(f"{where}.proof.source: a plain https:// address")
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", proof["checked"]):
                errors.append(f"{where}.proof.checked: the month it was read, as YYYY-MM")
    else:
        if keys not in ({"file", "text"}, {"file", "text", "text_zh"}):
            errors.append(f"{where}.proof: needs file and text (and text_zh when the file is README.md)")
        elif not PROOF_PATH.fullmatch(proof["file"]) or ".." in proof["file"]:
            errors.append(f"{where}.proof.file: a path inside the repository")
        elif (proof["file"] == README_OF["en"]) != ("text_zh" in proof):
            errors.append(f"{where}.proof: text_zh goes with README.md, and only with it")
    return errors


def validate_limits(limits: Any, root: Optional[Path] = None) -> list[str]:
    """Every problem in docs/data/limits.json as a readable sentence. With `root`, also that each claim's proof exists in the repository."""
    if not isinstance(limits, dict) or limits.get("schema") != 1:
        return ["limits.json: schema must be 1"]
    errors: list[str] = []
    kinds, items = limits.get("kinds"), limits.get("items")
    if not isinstance(kinds, dict) or set(kinds) != set(LIMIT_KINDS):
        errors.append(f"kinds: needs exactly {list(LIMIT_KINDS)}")
        kinds = {}
    for k, v in kinds.items():
        if not isinstance(v, dict) or set(v) != {"title", "intro"}:
            errors.append(f"kinds.{k}: needs title and intro")
            continue
        _pair(f"kinds.{k}.title", v["title"], errors, allowed=())
        _pair(f"kinds.{k}.intro", v["intro"], errors, allowed=())
    if not isinstance(items, list) or not items:
        return errors + ["items: needs a non-empty list"]
    seen: set[str] = set()
    for i, item in enumerate(items):
        ident = item.get("id") if isinstance(item, dict) else None
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", ident):
            errors.append(f"items[{i}]: the id must be lowercase letters, digits and dashes")
            continue
        if ident in seen:
            errors.append(f"items: id {ident!r} appears twice")
        seen.add(ident)
        where = f"items.{ident}"
        if set(item) - {"id", "kind", "title", "text", "proof"}:
            errors.append(f"{where}: unknown keys {sorted(set(item) - {'id', 'kind', 'title', 'text', 'proof'})}")
        _pair(f"{where}.title", item.get("title"), errors, allowed=())
        _pair(f"{where}.text", item.get("text"), errors, allowed=())
        if item.get("kind") not in LIMIT_KINDS:
            errors.append(f"{where}.kind: one of {list(LIMIT_KINDS)}")
            continue
        errors += _proof_shape(where, ident, item["kind"], item.get("proof"))
    if root is not None and not errors:
        errors += check_limits_against_repository(limits, root)
    return errors


def _trace_tools() -> Any:
    """tools/trace.py under a name of its own: `import trace` would shadow the standard library's module of that name."""
    spec = importlib.util.spec_from_file_location("zinc_trace_for_limits", HERE / "trace.py")
    mod = importlib.util.module_from_spec(spec)           # type: ignore[arg-type]
    spec.loader.exec_module(mod)                          # type: ignore[union-attr]
    return mod


def check_limits_against_repository(limits: dict[str, Any], root: Path) -> list[str]:
    """Each claim must still have what it says it rests on: the test is there, the words are still in the file, and no UNVERIFIED
    marker in the code is left without an entry."""
    errors: list[str] = []
    trace = _trace_tools()
    index = trace.index_tests(root)
    proved = set()
    for item in limits["items"]:
        proof, where = item["proof"], f"items.{item['id']}"
        if "test" in proof:
            why = trace.check_test_id(proof["test"], index)
            if why:
                errors.append(f"{where}: its test is gone ({why})")
        if item["kind"] == "cannot":
            proved.add(proof_test_name(item["id"]))
        if item["kind"] != "unverified":
            continue
        for lang, key in (("en", "text"), ("zh", "text_zh")):
            if key not in proof and lang == "zh":
                continue
            rel = README_OF[lang] if proof["file"] == README_OF["en"] else proof["file"]
            try:
                text = (root / rel).read_text(encoding="utf-8")
            except OSError:
                errors.append(f"{where}: {rel} does not exist")
                continue
            if rel in README_OF.values():
                text = LIMITS_REGION.sub("", text)                  # the generated list repeats the claim, so it cannot be what vouches for it
            if proof[key] not in text:
                errors.append(f"{where}: {rel} no longer says {proof[key]!r}; if someone has checked it, remove the entry")
    stray = sorted(n for n in index.get(PROOF_FILE, (set(), {}))[0] if n.startswith(PROOF_PREFIX) and n not in proved)
    errors += [f"{PROOF_FILE}::{n} proves a limit that limits.json does not list" for n in stray]
    named = {item["proof"]["file"] for item in limits["items"] if item["kind"] == "unverified"}
    for path in sorted((root / "zinc").glob("*.py")):
        rel = f"zinc/{path.name}"
        if "UNVERIFIED" in path.read_text(encoding="utf-8") and rel not in named:
            errors.append(f"{rel} says UNVERIFIED, but no 'unverified' entry in limits.json names that file")
    return errors


def checked_in(checked: str, lang: str) -> str:
    year, month = checked.split("-")
    return f"{MONTHS[int(month) - 1]} {year}" if lang == "en" else f"{year} 年 {int(month)} 月"


def limit_how(item: dict[str, Any], lang: str, html_mode: bool) -> str:
    """One sentence on how we know, in Markdown or in HTML."""
    p = item["proof"]
    code = (lambda t: f"<code>{html.escape(t, quote=False)}</code>") if html_mode else (lambda t: f"`{t}`")
    if item["kind"] == "cannot":
        return (f"A test fails on the day this stops being true: {code(p['test'])}." if lang == "en"
                else f"這件事一旦不再成立，這個測試就會失敗：{code(p['test'])}。")
    if item["kind"] == "inherited":
        cloud = ({"en": "Cloudflare's documentation", "zh": "Cloudflare 官方文件"})[lang]
        link = f'<a href="{html.escape(p["source"])}" rel="noopener">{cloud}</a>' if html_mode else f"[{cloud}]({p['source']})"
        out = f"From {link}, checked {checked_in(p['checked'], lang)}." if lang == "en" else f"出自{link}，{checked_in(p['checked'], lang)}查證。"
        if "test" in p:
            out += f" What zinc does about it is tested by {code(p['test'])}." if lang == "en" else f"zinc 的因應有測試：{code(p['test'])}。"
        return out
    where = "" if p["file"] == "README.md" else (f" Marked in {code(p['file'])}." if lang == "en" else f"程式裡標在 {code(p['file'])}。")
    return ("Not checked." if lang == "en" else "尚未驗證。") + where


def _lead(title: str, lang: str) -> str:
    return f"**{title}.**" if lang == "en" else f"**{title}。**"


def md_limits(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    limits, out = ctx["limits"], []
    for kind in LIMIT_KINDS:
        items = [i for i in limits["items"] if i["kind"] == kind]
        if items:
            k = limits["kinds"][kind]
            out.append(_lead(k["title"][lang], lang) + ("" if lang == "zh" else " ") + k["intro"][lang])
            out.append("\n".join(f"- {_lead(i['title'][lang], lang)}{'' if lang == 'zh' else ' '}{i['text'][lang]} *{limit_how(i, lang, False)}*" for i in items))
    return "\n\n".join(out)


def md_limits_agents(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """The same list for an agent: no way of knowing, just the claim and its id, so the entry can be found in limits.json."""
    limits, out = ctx["limits"], []
    for kind in LIMIT_KINDS:
        items = [i for i in limits["items"] if i["kind"] == kind]
        if items:
            out.append(f"**{limits['kinds'][kind]['title']['en']}.**")
            out.append("\n".join(f"- **{i['title']['en']}.** {i['text']['en']} (`{i['id']}`)" for i in items))
    return "\n\n".join(out)


def md_faq_voice(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """The answers marked "voice" in faq.json, as quotations, so an agent reads how the project sounds from the current text."""
    return "\n\n".join(f"> **{fill(i['q']['en'], 'en', ctx)}** {fill(i['a']['en'], 'en', ctx)}" for i in ctx["faq"]["items"] if i.get("voice") is True)


TEACH_NOT_ON_THE_REAL_SCREEN = re.compile(r"\s*\(Here[^)]*\)")      # a remark in tui_help that is true only of the website's demo screen
TEACHING_SKIPS_FAQ = "{stars}"          # an answer that needs the website's star counter cannot be written into a Markdown file, so the guide leaves it out


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def md_teach_keys(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """Every key of the terminal screen: the key, what it does (the website's own English), and what the screen calls it."""
    rows = ["| Key | What it does | What the screen calls it |", "|---|---|---|"]
    for k in ctx["tui"]["keys"]:
        said = TEACH_NOT_ON_THE_REAL_SCREEN.sub("", project["tui_help"][k["action"]]["en"])      # the site's "try it" screen is a picture; the real one is not
        rows.append(f"| `{k['key']}` | {_cell(said)} | {k['label']} |")
    return "\n".join(rows)


def md_teach_modes(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """The game modes by their real names, with the label the screen shows."""
    out = []
    for label, ident in ctx["tui"]["modes"]:
        out.append(f"- `{ident}`: the screen shows 「{label.split(ident, 1)[1].strip()}」")
    return "\n".join(out)


def md_teach_form(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """The new-link form, field by field, in the words on the screen."""
    form = ctx["tui"]["form"]
    out = [f"The form is titled {_json(form['titles']['new'])} when you make a link, {_json(form['titles']['clone'])} for a clone and "
           f"{_json(form['titles']['edit'])} when you change a target. The advanced fields sit under the heading {_json(form['group'])}. "
           f"The buttons are {' / '.join(_json(' or '.join(b['labels'])) for b in form['buttons'])}.", ""]
    for f in form["fields"]:
        notes = []
        if f["advanced"]:
            notes.append("advanced part")
        if f.get("locked_when_editing"):
            notes.append("cannot be changed when editing a link")
        if f.get("password"):
            notes.append("hidden as you type")
        out.append(f"- `{f['id']}` ({f['widget']}{', ' + ', '.join(notes) if notes else ''}): {f['label']}{f.get('edit_note', '').strip()}")
    return "\n".join(out)


def md_teach_settings(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """Every setting, by group, with its kind, default, where it can be set and the words the screen uses. The list IS zinc/options.py."""
    tui = ctx["tui"]
    levels = dict(tui["levels"])
    out = []
    for gid, gtitle in tui["groups"].items():
        mine = [o for o in tui["options"] if o["group"] == gid]
        if not mine:
            continue
        out.append(f"#### {gtitle} (`{gid}`)\n")
        for o in mine:
            bits = [levels[o["level"]], o["kind"], "default " + (_json(o["default"]) if o["kind"] != "secret" else "empty")]
            if o["per_link"]:
                bits.append("per link")
            line = f"- `{o['key']}` ({', '.join(bits)}): {o['label']}. {o['help']}"
            if o["choices"]:
                line += " Choices: " + ", ".join(f"`{c}`" for c in o["choices"]) + "."
            if o["min"] is not None or o["max"] is not None:
                line += f" Range: {o['min'] if o['min'] is not None else '…'} to {o['max'] if o['max'] is not None else '…'}."
            if o["example"]:
                line += f" Example: {o['example']}"
            if o["kind"] == "secret":
                line += " **A secret: never ask a person to paste it into a chat.**"
            out.append(line)
        out.append("")
    return "\n".join(out).rstrip()


def md_teach_presets(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    return "\n".join(f"- `{p['name']}`: {p['desc']}. Sets {', '.join(f'`{k}`' for k in p['changes'])}." for p in ctx["tui"]["presets"])


def md_teach_limits(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    return md_limits_agents(project, ctx, lang)


def md_teach_faq(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:
    """Every answer the website gives, in the author's own words, so an agent that answers for him starts from what he already said."""
    out = []
    for i in ctx["faq"]["items"]:
        if TEACHING_SKIPS_FAQ in i["a"]["en"]:
            continue
        out.append(f"**{fill(i['q']['en'], 'en', ctx)}** (`{i['id']}`)\n\n{fill(i['a']['en'], 'en', ctx)}")
    return "\n\n".join(out)


TEACH_BLOCKS = {"teach-keys": md_teach_keys, "teach-modes": md_teach_modes, "teach-form": md_teach_form, "teach-settings": md_teach_settings,
                "teach-presets": md_teach_presets, "teach-limits": md_teach_limits, "teach-faq": md_teach_faq}


def html_limits(limits: dict[str, Any], ctx: dict[str, Any]) -> str:
    out = ['<div class="faq limits">']
    for kind in LIMIT_KINDS:
        items = [i for i in limits["items"] if i["kind"] == kind]
        if not items:
            continue
        k = limits["kinds"][kind]
        out += [f'  <p class="lim-kind">{pair_html(k["title"], ctx)}</p>', f'  <p class="lim-intro">{pair_html(k["intro"], ctx)}</p>']
        for i in items:
            out += [f'  <details class="qa" id="limit-{i["id"]}">', f'    <summary>{pair_html(i["title"], ctx)}</summary>', '    <div class="qa-body">']
            for key, code in (("en", "en"), ("zh", "zh-Hant")):
                out += [f'      <div lang="{code}">', f'        <p>{to_html_inline(i["text"][key], key)}</p>',
                        f'        <p class="see">{limit_how(i, key, True)}</p>', "      </div>"]
            out += ["    </div>", "  </details>"]
    return "\n".join(out + ["</div>"])


# ------------------------------------------------------------------------------------------------------------- the files we write into
class Target:
    def __init__(self, path: str, kind: str, lang: Optional[str], inline: tuple[str, ...], blocks: tuple[str, ...] = ()):
        self.path, self.kind, self.lang, self.inline, self.blocks = path, kind, lang, inline, blocks


README_INLINE = ("python-floor", "pythons-slash", "pythons-range", "pythons-cheap", "python-floor-job", "python-os-job", "deps-min", "tests", "mutants", "pbkdf2")


def targets(project: dict[str, Any]) -> list[Target]:
    highlights = tuple(f"highlight-{h['id']}" for h in project["highlights"])
    return [
        Target("README.md", "md", "en", README_INLINE, ("capabilities", "stack", "limits")),
        Target("README.zh-Hant.md", "md", "zh", README_INLINE, ("capabilities", "stack", "limits")),
        Target("CONTRIBUTING.md", "md", "en", ("python-floor",)),
        Target("AGENTS.md", "md", "en", (), ("limits-agents", "faq-voice")),
        Target("TEACHING.md", "md", "en", ("tui-version", "settings", "tests", "mutants"), tuple(TEACH_BLOCKS)),
        Target("docs/index.html", "html", None, ("python-floor", "settings", "token-default", "token-min", "token-max", "tui-version"), ("capabilities", "stack", "fqa", "keys", "limits", "missions") + highlights),
    ]


def find_regions(text: str, path: str) -> list[tuple[str, int, int, int, int]]:
    """[(name, open_start, open_end, close_start, close_end)], checking that every marker has its partner and none nest."""
    found: list[tuple[str, int, int, int, int]] = []
    open_: Optional[re.Match] = None
    for m in REGION.finditer(text):
        slash, name = m.group(1), m.group(2)
        if not slash:
            if open_ is not None:
                raise SyncError(f"{path}: sync:{name} starts inside sync:{open_.group(2)}")
            open_ = m
        else:
            if open_ is None or open_.group(2) != name:
                raise SyncError(f"{path}: /sync:{name} closes something that is not open")
            found.append((name, open_.start(), open_.end(), m.start(), m.end()))
            open_ = None
    if open_ is not None:
        raise SyncError(f"{path}: sync:{open_.group(2)} is never closed")
    return found


def render_block(target: Target, name: str, project: dict[str, Any], ctx: dict[str, Any], indent: str) -> str:
    if target.kind == "md":
        body = {"capabilities": md_capabilities, "stack": md_stack, "limits": md_limits, "limits-agents": md_limits_agents,
                "faq-voice": md_faq_voice, **TEACH_BLOCKS}[name](project, ctx, target.lang or "en")
        return f"\n\n{body}\n\n"
    if name == "capabilities":
        body = html_capabilities(project, ctx)
    elif name == "fqa":
        body = html_faq(ctx["faq"], ctx)
    elif name == "keys":
        body = html_keys(project, ctx)
    elif name == "limits":
        body = html_limits(ctx["limits"], ctx)
    elif name == "missions":
        body = html_missions(ctx["missions"], ctx)
    elif name == "stack":
        body = html_stack(project, ctx)
    else:
        body = html_highlight(project, ctx, name[len("highlight-"):])
    return "\n" + "\n".join((indent + line) if line else line for line in body.split("\n")) + "\n" + indent


def sync_text(target: Target, text: str, project: dict[str, Any], ctx: dict[str, Any]) -> str:
    regions = find_regions(text, target.path)
    names = [r[0] for r in regions]
    for name in names:
        if name not in target.inline and name not in target.blocks:
            raise SyncError(f"{target.path}: unknown region sync:{name}")
    for name in target.blocks:
        if names.count(name) != 1:
            raise SyncError(f"{target.path}: needs exactly one sync:{name} region (found {names.count(name)})")
    for name in target.inline:
        if name not in names:
            raise SyncError(f"{target.path}: needs at least one sync:{name} region")
    values = {lang: inline_values(project, ctx, lang) for lang in LANGS}
    out, last = [], 0
    for name, o_start, o_end, c_start, c_end in regions:
        out.append(text[last:o_end])
        if name in target.blocks:
            line_start = text.rfind("\n", 0, o_start) + 1
            indent = text[line_start:o_start]
            if indent.strip():
                raise SyncError(f"{target.path}: sync:{name} must start its own line")
            out.append(render_block(target, name, project, ctx, indent))
        else:
            lang = target.lang or "en"
            if target.kind == "html" and values["en"][name] != values["zh"][name]:
                raise SyncError(f"sync:{name} differs by language, so it cannot sit in the shared HTML page")
            out.append(values[lang][name])
        out.append(text[c_start:c_end])
        last = c_end
    out.append(text[last:])
    return "".join(out)


GENERATED = ("docs/data/tui.json",)


def generated_text(ctx: dict[str, Any]) -> dict[str, str]:
    """Files that are written whole (not a region inside a hand-written file)."""
    return {"docs/data/tui.json": json.dumps(ctx["tui"], ensure_ascii=False, indent=1) + "\n"}


def run(root: Path, check: bool, say: Callable[[str], None] = print) -> list[str]:
    """Rewrite (or, with check=True, only compare) every target. Returns the files that were or would be changed."""
    project = load_project(root)
    errors = validate_project(project, root)
    if errors:
        raise SyncError("docs/data/project.json is not valid:\n  - " + "\n  - ".join(errors))
    faq = load_faq(root)
    errors = validate_faq(faq, root)
    if errors:
        raise SyncError("docs/data/faq.json is not valid:\n  - " + "\n  - ".join(errors))
    limits = load_limits(root)
    errors = validate_limits(limits, root)
    if errors:
        raise SyncError("docs/data/limits.json is not valid:\n  - " + "\n  - ".join(errors))
    ctx = derive(root)
    errors = check_tui_help(project, ctx["tui"])
    if errors:
        raise SyncError("docs/data/project.json does not explain every key:\n  - " + "\n  - ".join(errors))
    ctx["faq"] = faq
    ctx["missions"] = load_missions(root)
    ctx["limits"] = limits
    changed = []
    for t in targets(project):
        path = root / t.path
        old = path.read_text(encoding="utf-8")
        new = sync_text(t, old, project, ctx)
        if new != old:
            changed.append(t.path)
            if not check:
                path.write_text(new, encoding="utf-8")
    for rel, new in generated_text(ctx).items():
        path = root / rel
        old = path.read_text(encoding="utf-8") if path.exists() else None
        if new != old:
            changed.append(rel)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(new, encoding="utf-8")
    for p in changed:
        say(("out of date: " if check else "updated: ") + p)
    if not changed and not check:
        say("everything was already in step")
    return changed


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if a generated region is out of date")
    ap.add_argument("--root", default=str(ROOT), help="the repository to work on (default: this one)")
    args = ap.parse_args(argv)
    try:
        changed = run(Path(args.root), args.check)
    except SyncError as e:
        print(f"sync_docs: {e}", file=sys.stderr)
        return 2
    if args.check and changed:
        print("run `python tools/sync_docs.py` and commit the result", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
