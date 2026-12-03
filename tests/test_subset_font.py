"""tools/subset_font.py: finds the characters the site draws in Chinese and cuts exactly those out of sliced font files into one woff2.
The fonts here are tiny ones made on the spot, so these tests need no download."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("fontTools")
pytest.importorskip("brotli")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import subset_font  # noqa: E402

from fontTools.fontBuilder import FontBuilder  # noqa: E402
from fontTools.pens.ttGlyphPen import TTGlyphPen  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402


def make_slice(path: Path, chars: str) -> None:
    """A font that has a square glyph for each of `chars` (plus .notdef) and nothing else."""
    names = [".notdef"] + [f"uni{ord(c):04X}" for c in chars]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): f"uni{ord(c):04X}" for c in chars})
    pen = TTGlyphPen(None)
    pen.moveTo((100, 0)); pen.lineTo((100, 700)); pen.lineTo((600, 700)); pen.lineTo((600, 0)); pen.closePath()
    glyph = pen.glyph()
    fb.setupGlyf({n: glyph for n in names})
    fb.setupHorizontalMetrics({n: (700, 100) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Slice", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.font.flavor = "woff2"
    fb.save(str(path))


def site(tmp_path, html="", demo="{}", js=""):
    docs = tmp_path / "docs"
    (docs / "data").mkdir(parents=True)
    (docs / "index.html").write_text(html, encoding="utf-8")
    (docs / "data" / "demo.json").write_text(demo, encoding="utf-8")
    (docs / "script.js").write_text(js, encoding="utf-8")
    return docs


# ------------------------------------------------------------------------------------------------ which characters
def test_only_chinese_text_counts_and_the_language_is_inherited_by_what_is_inside(tmp_path):
    docs = site(tmp_path, '<p lang="en">甲 english</p><p lang="zh-Hant">乙<b>丙<i>丁</i></b></p><div lang="zh-Hant"><br><span>戊</span></div>'
                          '<p>己</p><span lang="en">庚</span>')
    assert subset_font.characters_the_site_uses(docs) == set("乙丙丁戊")


def test_text_after_a_chinese_element_has_closed_is_no_longer_chinese(tmp_path):
    docs = site(tmp_path, '<p lang="zh-Hant"><span>乙</span>丙</p>辛<p>壬</p>')
    assert subset_font.characters_the_site_uses(docs) == set("乙丙")


def test_punctuation_the_data_file_and_the_strings_of_the_script_count_but_the_comments_of_the_script_do_not(tmp_path):
    docs = site(tmp_path, '<p lang="zh-Hant">「好」，行。</p>', demo='{"line": {"zh": "貼文"}}',
                js='var a = "字串"; // 註解裡的詞\n/* 另一個註解 */ var b = "ok";\n')
    got = subset_font.characters_the_site_uses(docs)
    assert got >= set("「」，。好行貼文字串")
    assert not (got & set("註解裡的詞另一個")), got
    assert not any(c in got for c in "ok ")


def test_what_a_font_has_to_supply_is_han_punctuation_fullwidth_and_bopomofo_never_latin_or_digits():
    for c in "中「」，。ㄓ：！—…“”":
        assert subset_font.is_han_or_punct(c), c
    for c in "aZ5 -.\"'é":
        assert not subset_font.is_han_or_punct(c), c


# ------------------------------------------------------------------------------------------------ cutting
def test_the_result_has_exactly_the_wanted_characters_taken_from_whichever_slice_has_them(tmp_path):
    src = tmp_path / "slices"
    src.mkdir()
    make_slice(src / "f-0-400-normal.woff2", "甲乙丙丁")
    make_slice(src / "f-1-400-normal.woff2", "戊己庚")
    make_slice(src / "f-2-400-normal.woff2", "辛壬")                    # nothing wanted in here: not even opened for the result
    out = tmp_path / "out.woff2"
    size, missing = subset_font.build(src, out, chars=set("乙丁戊庚"))
    font = TTFont(str(out))
    assert font.flavor == "woff2" and size == out.stat().st_size
    assert set(font.getBestCmap()) == {ord(c) for c in "乙丁戊庚"}, "no glyph that was not asked for"
    assert missing == set()


def test_a_character_no_slice_has_is_reported_not_silently_dropped(tmp_path):
    src = tmp_path / "slices"
    src.mkdir()
    make_slice(src / "f-0-400-normal.woff2", "甲乙")
    _size, missing = subset_font.build(src, tmp_path / "o.woff2", chars=set("甲熵"))
    assert missing == {"熵"}


def test_a_character_that_two_slices_both_have_is_cut_once(tmp_path):
    src = tmp_path / "slices"
    src.mkdir()
    make_slice(src / "f-0-400-normal.woff2", "甲乙")
    make_slice(src / "f-1-400-normal.woff2", "乙丙")
    out = tmp_path / "o.woff2"
    subset_font.build(src, out, chars=set("甲乙丙"))
    assert set(TTFont(str(out)).getBestCmap()) == {ord(c) for c in "甲乙丙"}


def test_no_slices_is_an_error_that_says_where_it_looked(tmp_path):
    with pytest.raises(SystemExit, match="no \\*-400-normal.woff2"):
        subset_font.build(tmp_path, tmp_path / "o.woff2", chars=set("甲"))


def test_the_command_line_prints_size_and_count_and_names_the_characters_it_could_not_find(tmp_path, capsys):
    src = tmp_path / "slices"
    src.mkdir()
    make_slice(src / "f-0-400-normal.woff2", "甲")
    docs = site(tmp_path, '<p lang="zh-Hant">甲熵</p>')
    real = subset_font.characters_the_site_uses
    subset_font.characters_the_site_uses = lambda d=docs: real(d)
    try:
        assert subset_font.main(["--from", str(src), "--out", str(tmp_path / "o.woff2")]) == 0
    finally:
        subset_font.characters_the_site_uses = real
    out = capsys.readouterr().out
    assert "1 characters" in out and "熵" in out
