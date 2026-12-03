#!/usr/bin/env python3
"""Builds docs/fonts/iansui-zh.woff2: the Traditional-Chinese handwriting face of the site, cut down to the characters the site uses.

Why a tool and not a downloaded font: the site must work with no third-party requests, so the font lives in docs/fonts/, and a whole
Chinese font is megabytes. The cut-down copy is about a quarter of a megabyte, and only a visitor reading the Chinese side downloads it.

The face is 芫荽 Iansui (SIL Open Font License 1.1, by the Iansui Project Authors, github.com/ButTaiwan/iansui), taken from the @fontsource/iansui package, which ships it in slices:

    npm pack @fontsource/iansui && mkdir iansui && tar xzf fontsource-iansui-*.tgz -C iansui
    python tools/subset_font.py --from iansui/package/files

The characters come from the page itself (every Traditional-Chinese span of docs/index.html, docs/data/demo.json, the strings of
docs/script.js), so when a sentence changes, run this again; tests/test_site.py fails until you do, naming the missing characters.
Needs fontTools and brotli:  pip install fonttools brotli
"""
from __future__ import annotations

import argparse
import html.parser
import io
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "fonts" / "iansui-zh.woff2"
FAMILY = "Iansui"


class _ZhText(html.parser.HTMLParser):
    """Collects the text of every element that is in Traditional Chinese (an ancestor says lang="zh-Hant")."""

    VOID = {"br", "img", "meta", "link", "input", "hr", "source", "wbr", "area", "base", "col", "embed", "param", "track"}

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, bool]] = []
        self.out: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        zh = (dict(attrs).get("lang") or "").lower().startswith("zh") or (self.stack and self.stack[-1][1])
        self.stack.append((tag, bool(zh)))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.stack and self.stack[-1][1]:
            self.out.append(data)


def is_han_or_punct(ch: str) -> bool:
    """What a font has to supply: Han, CJK punctuation, full-width forms, Bopomofo. Latin and digits are the other fonts' job."""
    cp = ord(ch)
    return (0x2E80 <= cp <= 0x9FFF) or (0xFF00 <= cp <= 0xFFEF) or (0x3000 <= cp <= 0x303F) or (0x3100 <= cp <= 0x312F) or (0x2014 <= cp <= 0x2027)


def characters_the_site_uses(docs: Path = DOCS) -> set[str]:
    parser = _ZhText()
    parser.feed((docs / "index.html").read_text(encoding="utf-8"))
    text = "".join(parser.out)
    text += (docs / "data" / "demo.json").read_text(encoding="utf-8")
    js = (docs / "script.js").read_text(encoding="utf-8")
    text += "".join(re.findall(r'"([^"\n]*)"', js))                   # only inside string literals, not the comments around them
    return {c for c in text if is_han_or_punct(c)}


def covered_by(font_path: Path) -> set[int]:
    from fontTools.ttLib import TTFont
    return set(TTFont(str(font_path), lazy=True).getBestCmap())


def build(source: Path, out: Path = OUT, chars: set[str] | None = None) -> tuple[int, set[str]]:
    """Cut `chars` out of the sliced font files in `source` and write them as ONE woff2. Returns (bytes written, characters not found)."""
    from fontTools import subset
    from fontTools.merge import Merger
    from fontTools.ttLib import TTFont

    chars = characters_the_site_uses() if chars is None else chars
    want = {ord(c) for c in chars}
    slices = sorted(source.glob("*-400-normal.woff2"))
    if not slices:
        raise SystemExit(f"no *-400-normal.woff2 files in {source}")
    taken: set[int] = set()
    pieces: list[Path] = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, path in enumerate(slices):
            here = (covered_by(path) & want) - taken
            if not here:
                continue
            opts = subset.Options()
            opts.layout_features = []                                  # no kerning, no alternates: a note is a few words of handwriting
            opts.name_IDs = ["*"]
            opts.notdef_outline = True
            opts.glyph_names = False
            opts.hinting = False
            font = TTFont(str(path))
            sub = subset.Subsetter(opts)
            sub.populate(unicodes=sorted(here))
            sub.subset(font)
            piece = Path(tmp) / f"piece-{i:03d}.ttf"
            font.flavor = None
            font.save(str(piece))
            pieces.append(piece)
            taken |= here
        merged = Merger().merge([str(p) for p in pieces])
        merged.flavor = "woff2"
        out.parent.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        merged.save(buf)
        out.write_bytes(buf.getvalue())
    return len(buf.getvalue()), {chr(c) for c in want - taken}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--from", dest="source", required=True, type=Path, help="the folder with the fontsource *-400-normal.woff2 slices")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    size, missing = build(args.source, args.out)
    print(f"{args.out}: {size / 1024:.0f} KB, {len(characters_the_site_uses()) - len(missing)} characters")
    if missing:
        print(f"the font has no glyph for {len(missing)}: {''.join(sorted(missing))}  (the browser draws those with another face)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
