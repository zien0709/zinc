"""tools/i18n.py: finding the translatable pieces of docs/index.html, starting and updating a language, and refusing a translation that
could change what the page does. The browser half (the page really laying a language over the English) is in test_i18n_browser.py."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import i18n  # noqa: E402

PAGE = """<!doctype html>
<html lang="en"><head><title lang="en">Title</title></head><body lang="en">
<nav><div class="seg"><button lang="en">EN</button></div></nav>
<p><span lang="en">Hello <a href="/x" class="k">world</a>, <code>zinc</code></span><span lang="zh-Hant">你好</span></p>
<p id="slip"><span lang="en">the demo link</span><span lang="zh-Hant">示範</span></p>
<p><span lang="en">Plain</span><span lang="zh-Hant">純</span></p>
<p data-type="once"><span lang="en">typed out by script</span></p>
<p><span lang="en">Two <span lang="en">nested</span> parts</span></p>
<p><span lang="en">Again</span></p>
<p><span lang="en">Again</span></p>
<p><span lang="en">has an <b id="inner">anchor</b></span></p>
<p><span lang="en"></span></p>
</body></html>
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A throw-away repository whose docs/index.html is PAGE, with the tool pointed at it."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.html").write_text(PAGE, encoding="utf-8")
    monkeypatch.setattr(i18n, "ROOT", tmp_path)
    monkeypatch.setattr(i18n, "DOCS", tmp_path / "docs")
    monkeypatch.setattr(i18n, "I18N", tmp_path / "docs" / "i18n")
    return tmp_path


def lang_file(env, tag="ja"):
    return env / "docs" / "i18n" / f"{tag}.json"


def read(env, tag="ja"):
    return json.loads(lang_file(env, tag).read_text(encoding="utf-8"))


def fill(env, tag, texts, en=None):
    """Writes a language file whose strings are {english key-text: translation}."""
    source = i18n.source_texts()
    data = {"tag": tag, "name": "N", "strings": {}}
    for k, b in source.items():
        data["strings"][k] = {"en": (en or {}).get(b, b), "text": texts.get(b, "")}
    i18n.write_json(lang_file(env, tag), data)
    i18n.write_index([{"tag": tag, "name": "N"}])
    return data


HELLO = "Hello <a>world</a>, <code>zinc</code>"


# ------------------------------------------------------------------------------------------------------------------ the pieces
def test_the_translatable_pieces_are_the_english_spans_and_nothing_else(env):
    assert list(i18n.source_texts().values()) == [HELLO, "Plain", "Two <span>nested</span> parts", "Again"]


def test_attributes_never_reach_the_key_text_and_whitespace_is_squeezed():
    assert i18n.bare('  <a  href="x"\n class=y>Hi \n\t there</a> <br> ') == "<a>Hi there</a> <br>"
    assert i18n.bare("<b>x</b>") == "<b>x</b>"
    assert i18n.bare("a<!-- c -->b") == "a<!-- c -->b"                       # comments are part of the text: the browser sees them too


def test_what_the_page_hides_from_translation_stays_out(env):
    texts = i18n.source_texts().values()
    for hidden in ("the demo link", "typed out by script", "EN", "Title"):
        assert not any(hidden in t for t in texts), hidden


def test_what_is_shown_only_when_script_is_off_is_not_translated(env):
    html = '<html><body><p><span lang="en">kept</span></p><noscript><p><span lang="en">needs script</span></p></noscript></body></html>'
    assert list(i18n.source_texts(html).values()) == ["kept"]


def test_a_piece_inside_another_is_not_a_piece_of_its_own(env):
    texts = list(i18n.source_texts().values())
    assert not any(t == "nested" for t in texts)
    assert sum("nested" in t for t in texts) == 1


def test_pieces_with_an_anchor_inside_or_nothing_in_them_are_left_alone_and_reported(env):
    c = i18n._Collector()
    c.feed(PAGE)
    c.close()
    assert sorted(r for _, r in c.skipped) == ["empty", "has an id inside (a hidden anchor would break)"]
    assert not any("anchor" in t for t in i18n.source_texts().values())


def test_the_same_english_twice_is_one_entry_but_two_pieces_on_the_page(env):
    c = i18n._Collector()
    c.feed(PAGE)
    c.close()
    assert [u.bare for u in c.units].count("Again") == 2
    assert list(i18n.source_texts().values()).count("Again") == 1


def test_two_different_texts_with_one_key_are_refused_loudly(env, monkeypatch):
    monkeypatch.setattr(i18n, "key_of", lambda b: "00000000")
    with pytest.raises(SystemExit) as e:
        i18n.source_texts()
    assert "00000000" in str(e.value)


def test_text_is_written_the_way_a_browser_writes_it():
    assert i18n.escape_text("a&b<c> d e") == "a&amp;b&lt;c&gt;&nbsp;d e"
    assert i18n.escape_text("→ 😀") == "→ 😀"


def test_keys_are_eight_hex_digits_and_known_values_stay_known():
    assert i18n.key_of("") == "811c9dc5"
    assert i18n.key_of("a") == "e40c292c"                                      # the published FNV-1a 32-bit test vectors
    assert i18n.key_of("foobar") == "bf9cf968"
    assert i18n.key_of("😀") != i18n.key_of("?")                              # two UTF-16 units, not one code point
    assert len(i18n.key_of("anything")) == 8


# ------------------------------------------------------------------------------------------------------------------ one function in two languages
node = shutil.which("node")


@pytest.mark.skipif(node is None, reason="node is not installed")
def test_the_key_made_in_python_and_the_key_made_by_the_page_are_the_same():
    samples = ["", "a", "Skip to content", '<a  href="x" class=y>Hi \n\t there</a> <br> ', "繁體中文 → next", "😀 and 𝒳", "a&amp;b &lt;c&gt; &nbsp;",
               "x<!-- sync:tests -->728<!-- /sync:tests -->y", "<b>What is real:</b> the keys", "  lead and trail  ", "<br/>", "a b"]
    script = ("const z=require(process.argv[1]);const s=JSON.parse(process.argv[2]);"
              "console.log(JSON.stringify(s.map(x=>{const b=z.i18nBare(x);return [b,z.i18nKey(b)]})))")
    out = subprocess.run([node, "-e", script, str(ROOT / "docs" / "script.js"), json.dumps(samples)], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    for x, (b, k) in zip(samples, got):
        assert b == i18n.bare(x), repr(x)
        assert k == i18n.key_of(i18n.bare(x)), repr(x)


@pytest.mark.skipif(node is None, reason="node is not installed")
def test_the_page_only_accepts_tags_that_look_like_language_tags_and_are_not_built_in():
    script = ("const z=require(process.argv[1]);console.log(JSON.stringify(JSON.parse(process.argv[2]).map(t=>[z.validTag(t),z.pickOverlay(t)])))")
    tags = ["ja", "ko", "de", "pt-BR", "fr-CA", "qps-ploc", "en", "zh-Hant", "EN", "j", "../x", "ja/../en", "a b", "", "ja-", "ja\n", "javascript:alert(1)", "xx-<b>"]
    out = subprocess.run([node, "-e", script, str(ROOT / "docs" / "script.js"), json.dumps(tags)], capture_output=True, text=True, timeout=30, encoding="utf-8")
    got = dict(zip(tags, json.loads(out.stdout)))
    for ok in ("ja", "ko", "de", "pt-BR", "fr-CA", "qps-ploc"):
        assert got[ok] == [True, ok], ok
        assert i18n.TAG_RE.fullmatch(ok)
    for bad in ("en", "zh-Hant", "EN", "j", "../x", "ja/../en", "a b", "", "ja-", "ja\n", "javascript:alert(1)", "xx-<b>"):
        assert got[bad] == [False, ""], bad
        assert bad in i18n.CORE or not i18n.TAG_RE.fullmatch(bad), bad               # the tool refuses exactly what the page would refuse


# ------------------------------------------------------------------------------------------------------------------ new / update
def test_a_new_language_lists_every_text_with_an_empty_translation(env, capsys):
    assert i18n.new_language("ja", "日本語") == 0
    data = read(env)
    assert data["tag"] == "ja" and data["name"] == "日本語"
    assert [v["en"] for v in data["strings"].values()] == list(i18n.source_texts().values())
    assert all(v["text"] == "" for v in data["strings"].values())
    assert json.loads((env / "docs" / "i18n" / "index.json").read_text(encoding="utf-8")) == {"languages": [{"tag": "ja", "name": "日本語"}]}
    assert "4 texts" in capsys.readouterr().out


@pytest.mark.parametrize("tag", ["en", "zh-Hant", "EN", "j", "../x", "ja/x", "ja ", "ja\n", "", "xx-"])
def test_a_language_the_page_cannot_use_is_refused_and_nothing_is_written(env, tag, capsys):
    assert i18n.new_language(tag, "X") == 2
    assert not (env / "docs" / "i18n").exists()
    assert "cannot be added" in capsys.readouterr().err


def test_a_language_cannot_be_started_twice(env, capsys):
    i18n.new_language("ja", "日本語")
    lang_file(env).write_text(json.dumps({"tag": "ja", "name": "日本語", "strings": {}}), encoding="utf-8")
    assert i18n.new_language("ja", "other") == 2
    assert read(env)["strings"] == {}, "the work already in the file is not overwritten"
    assert "exists already" in capsys.readouterr().err


def test_the_index_is_sorted_and_each_language_appears_once(env):
    i18n.new_language("ko", "한국어")
    i18n.new_language("de", "Deutsch")
    assert [x["tag"] for x in i18n.load_index()] == ["de", "ko"]


def test_update_keeps_what_was_translated_adds_what_is_new_and_drops_what_is_gone(env, capsys):
    i18n.new_language("ja", "日本語")
    data = read(env)
    plain = next(k for k, v in data["strings"].items() if v["en"] == "Plain")
    data["strings"][plain]["text"] = "ふつう"
    data["strings"]["deadbeef"] = {"en": "gone from the page", "text": "消えた"}
    del data["strings"][next(k for k, v in data["strings"].items() if v["en"] == "Again")]
    i18n.write_json(lang_file(env), data)
    capsys.readouterr()
    assert i18n.update_language("ja") == 0
    after = read(env)
    assert after["strings"][plain] == {"en": "Plain", "text": "ふつう"}
    assert "deadbeef" not in after["strings"]
    assert any(v["en"] == "Again" and v["text"] == "" for v in after["strings"].values())
    out = capsys.readouterr().out
    assert "1 new, 1 dropped, 3 kept" in out and "gone from the page" in out


def test_update_follows_the_english_when_it_changes_but_forgets_nothing_it_can_keep(env):
    i18n.new_language("ja", "日本語")
    fill(env, "ja", {"Plain": "ふつう"})
    (env / "docs" / "index.html").write_text(PAGE.replace("Plain", "Simple"), encoding="utf-8")
    assert i18n.update_language("ja") == 0
    texts = {v["en"]: v["text"] for v in read(env)["strings"].values()}
    assert texts["Simple"] == "" and "Plain" not in texts, "a translation of words that are no longer there must not stay attached to new words"


def test_update_of_a_language_that_does_not_exist_says_so(env, capsys):
    assert i18n.update_language("ja") == 2
    assert "does not exist" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------------------ check
def run_check(env, capsys, strict=False):
    code = i18n.check(strict)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_nothing_to_check_is_fine_and_says_how_to_start(env, capsys):
    code, out, _ = run_check(env, capsys)
    assert code == 0 and "new <tag> <name>" in out


def test_a_good_translation_passes_and_the_progress_is_counted(env, capsys):
    fill(env, "ja", {"Plain": "ふつう", HELLO: "こんにちは <a>世界</a>、<code>zinc</code>"})
    code, out, err = run_check(env, capsys, strict=True)
    assert code == 0 and err == ""
    assert "2/4 translated (50%)" in out


@pytest.mark.parametrize("bad, words", [
    ('こんにちは <a href="https://evil.example">世界</a>、<code>zinc</code>', "without attributes"),
    ("こんにちは <a onclick=x>世界</a>、<code>zinc</code>", "without attributes"),
    ("こんにちは <a>世界</a>、<code>zinc</code><img>", "same as the English"),
    ("こんにちは 世界、<code>zinc</code>", "same as the English"),
    ("こんにちは <code>zinc</code> <a>世界</a>", "same as the English"),
    ("こんにちは <a>世界</a>、<code>zinc</code><!-- hi -->", "no comments"),
    ("<script>alert(1)</script>こんにちは <a>世界</a>、<code>zinc</code>", "same as the English"),
])
def test_a_translation_that_changes_the_markup_is_an_error(env, capsys, bad, words):
    fill(env, "ja", {HELLO: bad})
    code, _, err = run_check(env, capsys)
    assert code == 1 and words in err


def test_an_entry_that_is_not_an_en_text_pair_is_an_error(env, capsys):
    data = fill(env, "ja", {})
    k = next(iter(data["strings"]))
    for broken in ("just text", {"en": "x"}, {"text": "x"}, {"en": 1, "text": "x"}, None, ["a"]):
        data["strings"][k] = broken
        i18n.write_json(lang_file(env), data)
        code, _, err = run_check(env, capsys)
        assert code == 1 and "must be" in err, broken


def test_a_translation_of_old_english_is_only_a_warning_until_strict(env, capsys):
    fill(env, "ja", {"Plain": "ふつう"}, en={"Plain": "Old plain"})
    code, out, _ = run_check(env, capsys)
    assert code == 0 and "has changed" in out
    code, _, _ = run_check(env, capsys, strict=True)
    assert code == 1
    assert "0/4 translated" in out, "an out-of-date translation does not count as done"


def test_a_text_the_page_no_longer_has_and_a_text_not_yet_in_the_file_are_warnings(env, capsys):
    data = fill(env, "ja", {})
    data["strings"]["deadbeef"] = {"en": "x", "text": "y"}
    del data["strings"][next(iter(data["strings"]))]
    i18n.write_json(lang_file(env), data)
    code, out, _ = run_check(env, capsys)
    assert code == 0 and "no longer exists" in out and "1 texts of the page are not in the file" in out
    assert run_check(env, capsys, strict=True)[0] == 1


def test_a_translation_far_longer_than_the_english_is_a_warning(env, capsys):
    fill(env, "ja", {"Plain": "x" * 300})
    code, out, _ = run_check(env, capsys)
    assert code == 0 and "much longer" in out
    fill(env, "ja", {"Plain": "x" * 40})
    assert "much longer" not in run_check(env, capsys)[1]


@pytest.mark.parametrize("mutate, words", [
    (lambda d: d.update(tag="ko"), '"tag" must be "ja"'),
    (lambda d: d.update(name="other"), '"name" must be the same'),
    (lambda d: d.update(dir="rtl"), "left-to-right"),
    (lambda d: d.update(strings=[]), 'needs a "strings" object'),
])
def test_the_file_must_agree_with_the_index(env, capsys, mutate, words):
    data = fill(env, "ja", {})
    mutate(data)
    i18n.write_json(lang_file(env), data)
    code, _, err = run_check(env, capsys)
    assert code == 1 and words in err


def test_the_index_can_not_list_a_missing_file_a_broken_file_or_a_language_twice(env, capsys):
    i18n.write_index([{"tag": "ja", "name": "N"}])
    assert "does not exist" in run_check(env, capsys)[2]
    lang_file(env).write_text("{not json", encoding="utf-8")
    assert "not valid JSON" in run_check(env, capsys)[2]
    (env / "docs" / "i18n" / "index.json").write_text(json.dumps({"languages": [{"tag": "ja", "name": "N"}, {"tag": "ja", "name": "N"}]}), encoding="utf-8")
    assert "twice" in run_check(env, capsys)[2]


@pytest.mark.parametrize("tag", ["en", "zh-Hant", "JA", "../x", "ja\n", "", None])
def test_the_index_cannot_list_a_language_the_page_cannot_use(env, capsys, tag):
    (env / "docs" / "i18n").mkdir()
    (env / "docs" / "i18n" / "index.json").write_text(json.dumps({"languages": [{"tag": tag, "name": "N"}]}), encoding="utf-8")
    code, _, err = run_check(env, capsys)
    assert code == 1 and "is not a language tag that can be added" in err


def test_a_language_with_no_name_is_refused(env, capsys):
    fill(env, "ja", {})
    i18n.write_index([{"tag": "ja", "name": "  "}])
    assert "needs a name" in run_check(env, capsys)[2]


# ------------------------------------------------------------------------------------------------------------------ pseudo-language
def test_the_made_up_language_wraps_every_run_of_text_and_leaves_tags_alone():
    assert i18n.pseudo_text("a <b>c d</b> <br> e") == "⟦a ⟧<b>⟦c d⟧</b> <br>⟦ e⟧"
    assert i18n.pseudo_text("<b></b>") == "<b></b>"


def test_the_made_up_language_covers_every_text_and_passes_its_own_check(env, capsys):
    data = i18n.pseudo_overlay("qps-ploc", "Pseudo")
    assert data["tag"] == "qps-ploc" and len(data["strings"]) == len(i18n.source_texts())
    assert all("⟦" in v["text"] and v["en"] in i18n.source_texts().values() for v in data["strings"].values())
    i18n.write_json(lang_file(env, "qps-ploc"), data)
    i18n.write_index([{"tag": "qps-ploc", "name": "Pseudo"}])
    code, out, err = run_check(env, capsys, strict=True)
    assert code == 0 and err == "" and "4/4 translated (100%)" in out


# ------------------------------------------------------------------------------------------------------------------ the real page
def test_the_real_page_is_translatable_and_every_committed_language_passes():
    texts = i18n.source_texts()
    assert len(texts) > 200
    assert all(t == t.strip() and "  " not in t and "\n" not in t for t in texts.values())
    assert not any(" href=" in t or " class=" in t for t in texts.values())
    assert i18n.check() == 0


def test_the_real_page_translates_what_people_read_and_not_what_script_rewrites():
    texts = " ".join(i18n.source_texts().values())
    assert "Why zinc" in texts and "Fine print" in texts and "More languages" in texts
    demo = json.loads((ROOT / "docs" / "data" / "demo.json").read_text(encoding="utf-8"))
    assert demo["platforms"][0]["line"]["en"] not in texts, "the demo link is typed and replaced by script: translating it would be undone at once"


def test_the_command_line_has_all_the_commands_the_contributing_guide_names():
    for cmd in ("new", "update", "check", "list", "pseudo"):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "i18n.py"), cmd, "--help"], capture_output=True, text=True, timeout=30, encoding="utf-8")
        assert r.returncode == 0, cmd
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "i18n.py"), "check"], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert r.returncode == 0, r.stderr


# ------------------------------------------------------------------------------------------------------------------ numbers and script-filled values
def one(inner: str) -> list[str]:
    return list(i18n.source_texts(f'<html><body><p><span lang="en">{inner}</span></p></body></html>').values())


@pytest.mark.parametrize("html, bare", [
    ("There are <!-- sync:tests -->728<!-- /sync:tests --> of them", "There are {tests} of them"),
    ("There are <!--sync:tests-->728<!--/sync:tests--> of them", "There are {tests} of them"),
    ("x <!-- n:mutants -->236<!-- /n:mutants --> y", "x {mutants} y"),
    ("<b><!-- sync:python-floor -->3.10<!-- /sync:python-floor --></b>+", "<b>{python-floor}</b>+"),
    ("a <!-- n:a -->1<!-- /n:a --> b <!-- n:b -->2<!-- /n:b --> c", "a {a} b {b} c"),
    ("a<!-- note -->b", "a<!-- note -->b"),                                               # an ordinary comment stays: the browser sees it too
    ("a <!-- sync:t -->1<!-- /sync:other -->2<!-- /sync:t --> b", "a {t} b"),             # a closing marker with another name does not end it
])
def test_a_number_the_build_keeps_current_is_a_placeholder_in_the_text(html, bare):
    assert one(html) == [bare]


def test_the_same_text_with_another_number_is_the_same_piece_with_the_same_key():
    a, b = one("n <!-- n:t -->1<!-- /n:t -->!")[0], one("n <!-- n:t -->99999<!-- /n:t -->!")[0]
    assert a == b and i18n.key_of(a) == i18n.key_of(b)


@pytest.mark.parametrize("html, bare", [
    ('Latest: <b data-fact="pypi">0.1.0</b> ok', "Latest: <b></b> ok"),
    ('v <b data-sim="version"><!-- sync:v -->0.1<!-- /sync:v --></b>.', "v <b></b>."),
    ('<b data-fact="x"><i>deep</i> text</b> after', "<b></b> after"),
    ('<b data-fact="x"><b>inner</b> more</b> z <b>kept</b>', "<b></b> z <b>kept</b>"),
    ('a <b data-sim="latest"></b> b', "a <b></b> b"),
])
def test_an_element_the_script_fills_in_is_empty_in_the_text(html, bare):
    assert one(html) == [bare]


def test_a_translation_must_use_the_same_placeholders_as_the_english(env, capsys):
    page = PAGE.replace("<span lang=\"en\">Plain</span>", '<span lang="en">Plain <!-- n:tests -->7<!-- /n:tests --> twice <!-- n:tests -->7<!-- /n:tests --></span>')
    (env / "docs" / "index.html").write_text(page, encoding="utf-8")
    english = "Plain {tests} twice {tests}"
    assert english in i18n.source_texts().values()
    for text, ok in [("ふつう {tests} 二回 {tests}", True), ("ふつう {tests} 二回", False), ("ふつう {test} 二回 {tests}", False), ("ふつう 7 二回 7", False),
                     ("ふつう {tests} {tests} {mutants}", False)]:
        fill(env, "ja", {english: text})
        code, _, err = run_check(env, capsys)
        assert (code == 0) is ok, text
        if not ok:
            assert "placeholders must be the same as the English" in err


def test_the_real_page_shows_its_numbers_as_placeholders_and_keeps_no_stale_digits():
    texts = list(i18n.source_texts().values())
    joined = " ".join(texts)
    for name in ("{tests}", "{mutants}", "{settings}", "{pbkdf2}", "{python-floor}"):
        assert name in joined, name
    assert not any("sync:" in t or "n:tests" in t for t in texts), "no marker comments are left in the text"
    assert "<b></b>" in joined, "an element the script fills in"


@pytest.mark.skipif(node is None, reason="node is not installed")
def test_the_page_refuses_a_tag_with_an_attribute_however_it_is_spelled_and_accepts_plain_tags():
    refused = ['<a href=x>', '<a href="x">', "<a/onclick=1>", "<a\tclass=y>", "<a\nclass=y>", "<img src=x onerror=y>", "<a  b>", "<B C>", "x <a href=y>z</a>",
               "<a /onclick=x>", "<a/ onclick=x>", "<br class=x/>", "<a\fb>"]
    accepted = ["<b>", "<code>", "<br>", "<br/>", "<br />", "</b>", "a < b and c > d", "I <3 you", "<b>x</b> <i>y</i>", "<!-- c -->", "plain", "", "<a>link</a>",
                "<code>zinc</code>、<a>倉庫</a>", "<span>x</span>"]
    script = "const z=require(process.argv[1]);console.log(JSON.stringify(JSON.parse(process.argv[2]).map(t=>z.hasAttrs(t))))"
    for group, expected in ((refused, True), (accepted, False)):
        out = subprocess.run([node, "-e", script, str(ROOT / "docs" / "script.js"), json.dumps(group)], capture_output=True, text=True, timeout=30, encoding="utf-8")
        assert out.returncode == 0, out.stderr
        assert dict(zip(group, json.loads(out.stdout))) == {t: expected for t in group}
        for t in group:                                                             # the tool's own check says the same about every one of them
            assert (i18n.tags_of(t).attrs != []) is expected, t


def test_an_unclosed_marker_or_element_does_not_swallow_the_next_piece():
    page = ('<html><body><p><span lang="en">a <!-- sync:x -->1 b</span></p><p><span lang="en">next</span></p>'
            '<p><span lang="en">c <b data-fact="f">9</span></p><p><span lang="en">after</span></p></body></html>')
    texts = list(i18n.source_texts(page).values())
    assert texts[0] == "a {x}" and "next" in texts and "after" in texts, texts
