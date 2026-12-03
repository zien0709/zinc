"""Translations of the website, one JSON file per language. The English page is the source; nothing else has to be edited.

    python tools/i18n.py new ja "日本語"     start docs/i18n/ja.json: every English text of the page, each with an empty "text" to fill in
    python tools/i18n.py update ja           after the English changed: add the new texts, drop the ones that no longer exist
    python tools/i18n.py check               every translation file: valid tags, the same tags as the English, nothing stale; shows coverage
    python tools/i18n.py list                the texts of the page that can be translated, with their keys
    python tools/i18n.py pseudo --out F      a made-up language ("⟦like this⟧") for trying the mechanism without translating anything

How a translation is found. The English page has ~280 pieces of text marked lang="en" (the Traditional Chinese pieces next to
them are not used). Each piece is written without its tag attributes and with its whitespace squeezed ("bare" form), and a short
hash of that string is its key. A translation file maps key -> {"en": the bare English, "text": the translation}. The page script does
the same on load: bare form -> key -> look it up. A text without a translation, or whose English has changed since, stays English.

What a translator may touch: the words. A translation keeps the same tags as the English, in the same order (<code>, <b>, <a>, <br> ...)
and no attributes: links, classes and everything else come from the English page, so a translation cannot change where a link goes.

Numbers the build works out (<!-- sync:tests -->728<!-- /sync:tests -->) show up in a text as {tests}: write {tests} in the translation and the page puts
the current number there, so a translation does not go out of date when a count changes. A value the page script fills in at run time
(a star count, a version) is an empty tag in the text: <b></b>. Leave it empty; the page fills it.

The key function must give the same answer here and in docs/script.js (i18nKey); tests/test_i18n.py runs both and compares them.
Standard library only.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
I18N = DOCS / "i18n"
CORE = ("en", "zh-Hant")                                   # the two languages the page itself carries
TAG_RE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP_IDS = {"slip", "slip-url", "demo-where"}               # the demo link: typed and replaced by script, so it stays as it is
SKIP_CLASSES = {"seg"}                                      # the language switch itself
SKIP_TAGS = {"head", "title", "script", "style", "noscript"}               # noscript: shown only when the script that does the translating is not running
FORBIDDEN_INSIDE = {"script", "style", "iframe", "object", "embed", "form", "input", "select", "textarea"}
WS = re.compile(r"[ \t\r\n\f]+")
SYNC_OPEN = re.compile(r"\s*(?:sync|n):([A-Za-z0-9_-]+)\s*")                # <!-- sync:tests -->728<!-- /sync:tests -->, or <!-- n:tests -->728<!-- /n:tests -->: a number tools/sync_docs.py keeps current
SYNC_CLOSE = re.compile(r"\s*/(?:sync|n):([A-Za-z0-9_-]+)\s*")
FILLED = ("data-fact", "data-sim")                                         # elements whose text the page script writes at run time
PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_-]+)\}")


# ---------------------------------------------------------------------------------------------- the key (same function in script.js)
def bare(inner_html: str) -> str:
    """Squeeze whitespace and remove attributes from tags: what the key is made of."""
    return WS.sub(" ", re.sub(r"<(/?[A-Za-z][A-Za-z0-9-]*)(?:\s[^>]*)?>", r"<\1>", inner_html)).strip()


def key_of(bare_html: str) -> str:
    """FNV-1a (32 bit) over the UTF-16 code units of the string, as 8 hex digits."""
    h = 0x811C9DC5
    data = bare_html.encode("utf-16-le")
    for i in range(0, len(data), 2):
        h ^= data[i] | (data[i + 1] << 8)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def escape_text(s: str) -> str:
    """What a browser writes for text in element.innerHTML."""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace(" ", "&nbsp;")


# ---------------------------------------------------------------------------------------------- finding the pieces in index.html
class Unit:
    def __init__(self, tag: str, line: int) -> None:
        self.tag, self.line, self.buf, self.has_id = tag, line, [], False

    @property
    def bare(self) -> str:
        return bare("".join(self.buf))


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []
        self.units: list[Unit] = []
        self.skipped: list[tuple[int, str]] = []
        self.active: Unit | None = None
        self.forbidden: set[str] = set()
        self.mute = 0                                             # inside an element the script fills in: its text is not part of the piece
        self.sync: str | None = None                              # inside a <!-- sync:NAME --> ... <!-- /sync:NAME --> pair: written as {NAME}

    def _quiet(self) -> bool:
        return self.mute > 0 or self.sync is not None

    def _excluded(self, tag: str, attrs: dict) -> bool:
        return (tag in SKIP_TAGS or "data-type" in attrs or attrs.get("id") in SKIP_IDS
                or bool(SKIP_CLASSES & set((attrs.get("class") or "").split())))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        excluded = (self.stack[-1]["excluded"] if self.stack else False) or self._excluded(tag, a)
        if self.active:
            if not self._quiet():
                self.active.buf.append(f"<{tag}>")
            if "id" in a:
                self.active.has_id = True
            if tag in FORBIDDEN_INSIDE:
                self.forbidden.add(tag)
        entry = {"tag": tag, "excluded": excluded, "unit": None}
        if not self.active and a.get("lang") == "en" and not excluded and tag not in ("html", "body"):
            entry["unit"] = self.active = Unit(tag, self.getpos()[0])
            if "id" in a:
                self.active.has_id = True
        if tag not in VOID:
            if self.active and self.sync is None and any(k in a for k in FILLED):
                entry["fill"] = True
                self.mute += 1
            self.stack.append(entry)
        elif entry["unit"]:                                       # an empty void element marked lang="en": nothing to translate
            self.active = None

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                closed = self.stack[i:]
                del self.stack[i:]
                break
        else:
            return
        self.mute -= sum(1 for entry in closed if entry.get("fill"))
        for entry in reversed(closed):
            if entry["unit"] is not None:
                u = entry["unit"]
                self.active = None
                self.mute, self.sync = 0, None
                if u.has_id:
                    self.skipped.append((u.line, "has an id inside (a hidden anchor would break)"))
                elif not u.bare:
                    self.skipped.append((u.line, "empty"))
                else:
                    self.units.append(u)
                return
        if self.active and not self._quiet():
            self.active.buf.append(f"</{tag}>")

    def handle_data(self, data):
        if self.active and not self._quiet():
            self.active.buf.append(escape_text(data))

    def handle_comment(self, data):
        if not self.active:
            return
        opened = SYNC_OPEN.fullmatch(data)
        if opened and self.sync is None and not self.mute:
            self.active.buf.append("{" + opened.group(1) + "}")
            self.sync = opened.group(1)
        elif self.sync is not None:
            closed = SYNC_CLOSE.fullmatch(data)
            if closed and closed.group(1) == self.sync:
                self.sync = None
        elif not self.mute:
            self.active.buf.append(f"<!--{data}-->")


def source_texts(html_text: str | None = None) -> dict[str, str]:
    """key -> bare English, in page order. Two places with the same English share one entry."""
    text = (DOCS / "index.html").read_text(encoding="utf-8") if html_text is None else html_text
    c = _Collector()
    c.feed(text)
    c.close()
    out: dict[str, str] = {}
    for u in c.units:
        k, b = key_of(u.bare), u.bare
        if k in out and out[k] != b:
            raise SystemExit(f"two different English texts have the key {k}: {out[k]!r} and {b!r}. Change one of them a little.")
        out[k] = b
    return out


# ---------------------------------------------------------------------------------------------- checking a translation
class _Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.attrs: list[str] = []
        self.comments = 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if attrs:
            self.attrs.append(tag)

    handle_startendtag = handle_starttag

    def handle_comment(self, data):
        self.comments += 1


def tags_of(s: str) -> _Tags:
    p = _Tags()
    p.feed(s)
    p.close()
    return p


def problems_in(entry: object, source: dict[str, str], key: str) -> tuple[list[str], list[str]]:
    """(errors, warnings) for one entry of a language file."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(entry, dict) or not isinstance(entry.get("en"), str) or not isinstance(entry.get("text"), str):
        return [f'{key}: must be {{"en": "...", "text": "..."}}'], warnings
    if key not in source:
        return errors, [f"{key}: the English text no longer exists on the page (run `update`)"]
    if entry["en"] != source[key]:
        return errors, [f"{key}: the English text has changed (run `update`)"]
    text = entry["text"]
    if not text.strip():
        return errors, warnings
    t, e = tags_of(text), tags_of(source[key])
    if t.attrs:
        errors.append(f"{key}: write <{t.attrs[0]}> without attributes: links and classes come from the English page")
    if t.comments:
        errors.append(f"{key}: no comments in a translation")
    if t.tags != e.tags:
        errors.append(f"{key}: the tags must be the same as the English, in the same order: expected {e.tags}, got {t.tags}")
    wanted, got = sorted(PLACEHOLDER.findall(source[key])), sorted(PLACEHOLDER.findall(text))
    if got != wanted:
        errors.append(f"{key}: the {{...}} placeholders must be the same as the English: expected {wanted}, got {got}")
    if len(text) > 4 * len(source[key]) + 40:
        warnings.append(f"{key}: much longer than the English ({len(text)} against {len(source[key])} characters)")
    return errors, warnings


def load_index() -> list[dict]:
    path = I18N / "index.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("languages", [])


def check(strict: bool = False) -> int:
    source = source_texts()
    errors: list[str] = []
    warnings: list[str] = []
    langs = load_index()
    tags = [lang.get("tag") for lang in langs]
    if len(set(tags)) != len(tags):
        errors.append("index.json lists a language twice")
    for lang in langs:
        tag = lang.get("tag")
        if not isinstance(tag, str) or not TAG_RE.fullmatch(tag) or tag in CORE:
            errors.append(f"index.json: {tag!r} is not a language tag that can be added (the page carries en and zh-Hant itself)")
            continue
        if not isinstance(lang.get("name"), str) or not lang["name"].strip():
            errors.append(f"index.json: {tag} needs a name in its own language")
        path = I18N / f"{tag}.json"
        if not path.exists():
            errors.append(f"index.json lists {tag} but {path.name} does not exist")
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            errors.append(f"{path.name}: not valid JSON ({e})")
            continue
        if data.get("tag") != tag:
            errors.append(f'{path.name}: "tag" must be "{tag}"')
        if data.get("name") != lang.get("name"):
            errors.append(f'{path.name}: "name" must be the same as in index.json')
        if data.get("dir", "ltr") != "ltr":
            errors.append(f"{path.name}: only left-to-right languages are supported for now")
        strings = data.get("strings")
        if not isinstance(strings, dict):
            errors.append(f'{path.name}: needs a "strings" object')
            continue
        done = 0
        for k, entry in strings.items():
            e, w = problems_in(entry, source, k)
            errors += [f"{path.name}: {m}" for m in e]
            warnings += [f"{path.name}: {m}" for m in w]
            if not e and isinstance(entry, dict) and entry.get("en") == source.get(k) and str(entry.get("text", "")).strip():
                done += 1
        missing = [k for k in source if k not in strings]
        if missing:
            warnings.append(f"{path.name}: {len(missing)} texts of the page are not in the file (run `update {tag}`)")
        print(f"{tag:8} {lang['name']:12} {done}/{len(source)} translated ({100 * done // max(1, len(source))}%)")
    for m in warnings:
        print("warning:", m)
    for m in errors:
        print("error:  ", m, file=sys.stderr)
    if not langs:
        print("no translations yet. Start one with: python tools/i18n.py new <tag> <name>")
    return 1 if errors or (strict and warnings) else 0


# ---------------------------------------------------------------------------------------------- writing files
def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_index(langs: list[dict]) -> None:
    write_json(I18N / "index.json", {"languages": sorted(langs, key=lambda x: x["tag"])})


def new_language(tag: str, name: str) -> int:
    if not TAG_RE.fullmatch(tag) or tag in CORE:
        print(f"error: {tag!r} cannot be added: use a lowercase language code such as ja, ko, de, pt-BR (en and zh-Hant are built in)", file=sys.stderr)
        return 2
    path = I18N / f"{tag}.json"
    if path.exists():
        print(f"error: {path.relative_to(ROOT)} exists already; use `update {tag}`", file=sys.stderr)
        return 2
    source = source_texts()
    write_json(path, {"tag": tag, "name": name, "strings": {k: {"en": b, "text": ""} for k, b in source.items()}})
    langs = [x for x in load_index() if x.get("tag") != tag] + [{"tag": tag, "name": name}]
    write_index(langs)
    print(f"{path.relative_to(ROOT)}: {len(source)} texts to translate. Fill in every \"text\" you can; the rest stays English.")
    return 0


def update_language(tag: str) -> int:
    path = I18N / f"{tag}.json"
    if not path.exists():
        print(f"error: {path.relative_to(ROOT)} does not exist; use `new {tag} <name>`", file=sys.stderr)
        return 2
    data = json.loads(path.read_text(encoding="utf-8"))
    old = data.get("strings", {})
    source = source_texts()
    strings = {k: {"en": b, "text": (old.get(k) or {}).get("text", "")} for k, b in source.items()}
    added = [k for k in source if k not in old]
    dropped = [k for k in old if k not in source]
    data["strings"] = strings
    write_json(path, data)
    print(f"{path.relative_to(ROOT)}: {len(added)} new, {len(dropped)} dropped, {len(source) - len(added)} kept")
    for k in dropped:
        print(f'  dropped {k}: {(old[k].get("en") if isinstance(old[k], dict) else "")!r}')
    return 0


def pseudo_text(bare_html: str) -> str:
    """Every run of text between tags wrapped in ⟦ ⟧, so a page that shows it is plainly not English and plainly not cut short."""
    parts = re.split(r"(<[^>]+>)", bare_html)
    return "".join(p if (p.startswith("<") or not p.strip()) else "⟦" + p + "⟧" for p in parts)


def pseudo_overlay(tag: str = "qps-ploc", name: str = "Pseudo") -> dict:
    return {"tag": tag, "name": name, "strings": {k: {"en": b, "text": pseudo_text(b)} for k, b in source_texts().items()}}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="i18n.py", description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="start a language")
    n.add_argument("tag")
    n.add_argument("name", help="the language's name in itself, e.g. 日本語")
    u = sub.add_parser("update", help="bring a language file up to date with the English")
    u.add_argument("tag")
    c = sub.add_parser("check", help="validate every translation")
    c.add_argument("--strict", action="store_true", help="warnings (stale or missing texts) fail too")
    sub.add_parser("list", help="the texts that can be translated")
    p = sub.add_parser("pseudo", help="write a made-up language file")
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "new":
        return new_language(args.tag, args.name)
    if args.cmd == "update":
        return update_language(args.tag)
    if args.cmd == "check":
        return check(args.strict)
    if args.cmd == "list":
        for k, b in source_texts().items():
            print(f"{k}  {b}")
        return 0
    write_json(Path(args.out), pseudo_overlay())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
