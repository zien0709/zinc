"""How much a visitor downloads to open the website, and a budget that the build holds it to.

    python tools/weight.py            # a table for the English page and the Chinese page
    python tools/weight.py --check    # exit 1 if either is over its budget
    python tools/weight.py --json

"Over the wire" means what the browser receives: the text files (page, style, scripts, data, the icon) as GitHub Pages sends them,
gzip-compressed, and the fonts as they are, because a .woff2 file is already compressed. Only what the page asks for when it opens counts;
the screenshots further down are lazy and are not fetched until someone scrolls to them. The Chinese handwriting font is the one file that
only a visit in Chinese pays for, so it is counted in the Chinese page and not in the English one.

The files are not listed here: they are found by reading docs/index.html and the scripts it loads, so a new script, a new font or a new
data file is counted the day it is added, and a file the page points to that is missing is an error, not a smaller number.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

BUDGET = {"en": 250_000, "zh-Hant": 550_000}              # bytes; docs/data/faq.json says the same two numbers, and a test holds them together
LANGS = tuple(BUDGET)
TEXT = {".html", ".css", ".js", ".json", ".svg"}
CHINESE_ONLY = "-zh"                                       # a font file whose name ends like this is fetched only when Chinese is on screen
GZIP_LEVEL = 6

SCRIPT_SRC = re.compile(r'<script\b[^>]*\bsrc="([^"]+)"')
LINK_TAG = re.compile(r"<link\b[^>]*>")
HREF = re.compile(r'\bhref="([^"]+)"')
REL = re.compile(r'\brel="([^"]+)"')
FETCHED = re.compile(r'fetch\("([^"]+\.json)"')


def first_view(docs: Path, lang: str) -> list[Path]:
    """The files the browser asks for when the page opens, found by reading the page and its scripts. Raises FileNotFoundError for one that is
    pointed to and not there."""
    if lang not in LANGS:
        raise ValueError(f"lang must be one of {LANGS}")
    html = (docs / "index.html").read_text(encoding="utf-8")
    names = ["index.html"] + SCRIPT_SRC.findall(html)
    for tag in LINK_TAG.findall(html):
        rel, href = REL.search(tag), HREF.search(tag)
        if rel and href and rel.group(1) in ("stylesheet", "icon") and not href.group(1).startswith(("http:", "https:")):
            names.append(href.group(1))
    for script in SCRIPT_SRC.findall(html):
        text = (docs / script).read_text(encoding="utf-8")
        names += FETCHED.findall(text)
    files = []
    for name in dict.fromkeys(names):                      # once each, in the order the page meets them
        path = docs / name
        if not path.is_file():
            raise FileNotFoundError(f"the page asks for {name}, which is not in {docs}")
        files.append(path)
    for font in sorted((docs / "fonts").glob("*.woff2")):
        if lang == "zh-Hant" or not font.stem.endswith(CHINESE_ONLY):
            files.append(font)
    return files


def over_the_wire(path: Path) -> int:
    data = path.read_bytes()
    return len(gzip.compress(data, GZIP_LEVEL, mtime=0)) if path.suffix in TEXT else len(data)


def report(docs: Path = DOCS) -> dict[str, dict]:
    out = {}
    for lang in LANGS:
        files = [(str(p.relative_to(docs)).replace("\\", "/"), over_the_wire(p)) for p in first_view(docs, lang)]
        out[lang] = {"files": files, "total": sum(n for _, n in files), "budget": BUDGET[lang]}
    return out


def over_budget(rep: dict[str, dict]) -> list[str]:
    """One sentence for each page that weighs more than its budget (equal is fine), naming the three heaviest files."""
    problems = []
    for lang, r in rep.items():
        if r["total"] > r["budget"]:
            heaviest = ", ".join(f"{name} {n / 1000:.0f} KB" for name, n in sorted(r["files"], key=lambda f: -f[1])[:3])
            problems.append(f"the {lang} page is {r['total'] / 1000:.1f} KB over the wire, budget {r['budget'] / 1000:.0f} KB (heaviest: {heaviest})")
    return problems


def table(rep: dict[str, dict]) -> str:
    lines = []
    for lang, r in rep.items():
        lines.append(f"{lang}: {r['total'] / 1000:.1f} KB of a {r['budget'] / 1000:.0f} KB budget")
        for name, n in r["files"]:
            lines.append(f"  {n / 1000:7.1f} KB  {name}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What a visitor downloads to open the website.")
    ap.add_argument("--check", action="store_true", help="exit 1 if a page is over its budget")
    ap.add_argument("--json", action="store_true", help="print the numbers as JSON")
    ap.add_argument("--docs", type=Path, default=DOCS, help="the folder to measure (default: docs/)")
    args = ap.parse_args(argv)
    try:
        rep = report(args.docs)
    except (OSError, ValueError) as e:
        print(f"weight: {e}", file=sys.stderr)
        return 2
    print(json.dumps(rep, indent=2) if args.json else table(rep))
    problems = over_budget(rep)
    for p in problems:
        print(f"weight: {p}", file=sys.stderr)
    return 1 if (args.check and problems) else 0


if __name__ == "__main__":
    sys.exit(main())
