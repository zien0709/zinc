"""Another language laid over the English page, in a real browser (Chromium through Playwright; skipped when it is not installed).

The page carries English and Traditional Chinese itself. A further language is a file in docs/i18n/ that the page lays over the English,
piece by piece, with English wherever a piece has no translation. These tests serve a copy of docs/ with made-up language files and check what
a visitor gets: that the page and tools/i18n.py find the very same pieces, that a translation can change words but never markup, links or
behaviour, that the choice is remembered without flashing another language, and that nothing is left behind when the visitor goes back."""
from __future__ import annotations

import http.server
import json
import shutil
import socketserver
import sys
import threading
import time
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT / "tools"))
import i18n  # noqa: E402

REPO = "https://github.com/zien0709/zinc"

# pieces whose text is awkward on purpose: entities, a non-breaking space, a line break, a comment, an emoji (two UTF-16 units), nesting, a link
PROBES = f"""
<section id="i18n-probes" class="wrap">
<p class="probe-hard" lang="en">A&nbsp;&amp; B &lt;i&gt; <br> c<!-- note --> 😀 <b>bold</b> <i>slant</i></p>
<p class="probe-nest" lang="en">One <b>two</b> <i>three</i></p>
<p class="probe-link" lang="en">Read <a href="{REPO}">the repo</a> now</p>
<p class="probe-attr" lang="en">Attr <a href="{REPO}">probe</a> text</p>
<p class="probe-slash" lang="en">Slash <a href="{REPO}">probe</a> text</p>
<p class="probe-swap" lang="en">Swap <b>probe</b> text</p>
<p class="probe-plain" lang="en">Plain probe text</p>
<p class="probe-stale" lang="en">Stale probe text</p>
<p class="probe-empty" lang="en">Empty probe text</p>
<p class="probe-text" lang="en">Entity probe text</p>
<p class="probe-img" lang="en">Image probe text</p>
<p class="probe-script" lang="en">Script probe text</p>
<p class="probe-sync" lang="en">There are <!-- sync:probe-count -->12<!-- /sync:probe-count --> things, and <b data-fact="probe-fill">old</b> more <!-- n:probe-other -->7<!-- /n:probe-other -->.</p>
</section>
"""

EDGE = {                       # what the English says -> (what the language file says, or a replacement for its "en")
    "probe-hard": 'Ａ&nbsp;&amp; Ｂ &lt;i&gt; <br> <b>粗</b> <i>斜</i>',
    "probe-nest": "<b>二 <i>三</i></b>",
    "probe-link": "連結在 <a>倉庫</a> 裡",
    "probe-attr": 'evil <a href="https://evil.example/x" onclick="window.pwned=1" target="_top">link</a>',
    "probe-slash": "evil <a/onclick=window.pwned=4>link</a>",
    "probe-swap": "換 <i>探針</i> 字",
    "probe-plain": "普通",
    "probe-empty": "   ",
    "probe-text": "&lt;b&gt;not bold&lt;/b&gt;",
    "probe-img": '<img src="https://evil.example/p.png" onerror="window.pwned=2">',
    "probe-script": "<script>window.pwned=3</script>x",
    "probe-sync": "共有 {probe-count} 件，還有 <b>自己亂寫</b> 個 {probe-other}，{probe-count} 再一次，{nope} 不存在，{constructor} 也不行。",
}
def cls_words(cls: str) -> str:
    """a piece of the English of each probe that no other text on the page contains"""
    return {"probe-hard": "slant", "probe-nest": "One <b>two</b>", "probe-link": "Read <a>the repo</a> now", "probe-attr": "Attr <a>probe</a> text", "probe-slash": "Slash <a>probe</a> text", "probe-swap": "Swap <b>probe</b>", "probe-plain": "Plain probe",
            "probe-stale": "Stale probe", "probe-empty": "Empty probe", "probe-text": "Entity probe", "probe-img": "Image probe",
            "probe-script": "Script probe", "probe-sync": "things, and"}[cls]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("i18n-site")
    served = root / "docs"
    shutil.copytree(DOCS, served)
    page = served / "index.html"
    page.write_text(page.read_text(encoding="utf-8").replace("</main>", PROBES + "</main>", 1), encoding="utf-8")
    old = (i18n.ROOT, i18n.DOCS, i18n.I18N)
    old_skip = (i18n.SKIP_IDS, i18n.SKIP_CLASSES)
    i18n.ROOT, i18n.DOCS, i18n.I18N = root, served, served / "i18n"
    try:
        source = i18n.source_texts()
        collector = i18n._Collector()
        collector.feed(page.read_text(encoding="utf-8"))
        collector.close()
        units = len(collector.units)
        by_probe = {cls: next(k for k, b in source.items() if cls_words(cls) in b) for cls in EDGE | {"probe-stale": ""}}
        i18n.write_json(served / "i18n" / "qps-ploc.json", i18n.pseudo_overlay("qps-ploc", "Pseudo"))
        edge = {"tag": "xx-edge", "name": "Edge", "strings": {}}
        for cls, text in EDGE.items():
            edge["strings"][by_probe[cls]] = {"en": source[by_probe[cls]], "text": text}
        edge["strings"][by_probe["probe-stale"]] = {"en": "Old words that the page no longer says", "text": "舊的"}
        i18n.write_json(served / "i18n" / "xx-edge.json", edge)
        i18n.write_json(served / "i18n" / "xx-wrong.json", {"tag": "ja", "name": "Wrong", "strings": {}})
        # a file that offers translations for what the page keeps for itself (the demo link, the language buttons, empty text such as an image's): none may be used
        kept = dict(source)
        i18n.SKIP_IDS, i18n.SKIP_CLASSES = set(), set()
        try:
            hidden = {k: b for k, b in i18n.source_texts().items() if k not in kept}
        finally:
            i18n.SKIP_IDS, i18n.SKIP_CLASSES = old_skip
        skip = {"tag": "xx-skip", "name": "Skip", "strings": {k: {"en": b, "text": i18n.pseudo_text(b)} for k, b in hidden.items()}}
        skip["strings"][i18n.key_of("")] = {"en": "", "text": "oops"}
        i18n.write_json(served / "i18n" / "xx-skip.json", skip)
        i18n.write_json(served / "i18n" / "index.json", {"languages": [{"tag": "qps-ploc", "name": "Pseudo"}, {"tag": "xx-edge", "name": "Edge"},
                                                                       {"tag": "xx-wrong", "name": "Wrong"}, {"tag": "xx-gone", "name": "Gone"}, {"tag": "xx-skip", "name": "Skip"}]})
    finally:
        i18n.ROOT, i18n.DOCS, i18n.I18N = old

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(served), **k)

        def log_message(self, *a):
            pass

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield type("S", (), {"url": f"http://127.0.0.1:{srv.server_address[1]}", "units": units, "keys": by_probe, "served": served, "hidden": len(hidden)})
    srv.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:                                           # noqa: BLE001  (no browser installed: not a failure)
            pytest.skip(f"Chromium is not available: {e}")
        yield b
        b.close()


@pytest.fixture
def visit(browser, site):
    """visit(stored=None, locale='en-US', width=1280, wait='networkidle') -> (page, problems). `stored` is the language a visitor chose on an earlier day."""
    contexts = []

    def go(stored=None, locale="en-US", width=1280, wait="networkidle", routes=None):
        ctx = browser.new_context(viewport={"width": width, "height": 900}, locale=locale, reduced_motion="reduce")
        contexts.append(ctx)
        page = ctx.new_page()
        problems = []
        page.on("console", lambda m: problems.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text else None)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("request", lambda r: problems.append(f"asked another server: {r.url}") if not r.url.startswith(site.url) and not r.url.startswith("data:") else None)
        page.on("dialog", lambda d: (problems.append(f"dialog: {d.message}"), d.dismiss()))
        if stored is not None:
            ctx.add_init_script(f"try {{ if (!sessionStorage.getItem('seeded')) {{ localStorage.setItem('zinc-lang', {json.dumps(stored)}); sessionStorage.setItem('seeded', '1'); }} }} catch (e) {{}}")
        for pattern, handler in (routes or {}).items():
            page.route(pattern, handler)
        page.goto(site.url + "/index.html", wait_until=wait)
        if wait == "networkidle":
            page.wait_for_timeout(100)
        return page, problems

    yield go
    for c in contexts:
        c.close()


STATE = """() => { const de = document.documentElement, g = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  return { lang: de.getAttribute('data-lang'), htmlLang: de.getAttribute('lang'), overlay: de.getAttribute('data-overlay'),
    nodes: document.querySelectorAll('[data-overlay-node]').length, covered: document.querySelectorAll('[data-tr]').length, stored: g('zinc-lang'),
    select: document.getElementById('more-langs').value, menuHidden: document.getElementById('more').hidden,
    pressed: Array.from(document.querySelectorAll('[data-set-lang]')).map(b => b.getAttribute('aria-pressed')) }; }"""


def state(page):
    return page.evaluate(STATE)


def wait_until(page, js, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if page.evaluate(js):
            return
        page.wait_for_timeout(40)
    raise AssertionError(f"still false after {timeout}s: {js}")


def choose(page, tag):
    page.select_option("#more-langs", tag)


def overlay_done(page, tag):
    wait_until(page, f"() => document.documentElement.getAttribute('data-overlay') === {json.dumps(tag)}")


def probe(page, cls):
    """(English element, the translated copy or None) of one probe paragraph."""
    return page.evaluate("""(cls) => { const en = document.querySelector('p.' + cls + '[lang="en"]'); const next = en.nextElementSibling;
      const copy = next && next.hasAttribute('data-overlay-node') ? next : null;
      return { enShown: getComputedStyle(en).display !== 'none', covered: en.hasAttribute('data-tr'),
               copy: copy && { html: copy.innerHTML, text: copy.textContent, lang: copy.getAttribute('lang'), cls: copy.className, shown: getComputedStyle(copy).display !== 'none',
                               attrs: Array.from(copy.querySelectorAll('*')).map(e => [e.localName, Array.from(e.attributes).map(a => a.name + '=' + a.value)]),
                               href: (copy.querySelector('a') || {}).href || null } }; }""", cls)


# ------------------------------------------------------------------------------------------------------------------ the menu
def test_with_no_other_language_there_is_no_menu_and_nothing_changes(visit):
    page, problems = visit(routes={"**/i18n/index.json": lambda r: r.fulfill(body='{"languages": []}', content_type="application/json")})
    s = state(page)
    assert s["menuHidden"] is True and s["overlay"] is None and s["nodes"] == 0 and s["lang"] == "en"
    assert problems == []


@pytest.mark.parametrize("body", ["not json at all", '{"languages": "ja"}', "[]", "null", '{"languages": [{"tag": "ja"}, {"name": "x"}, 7, null]}'])
def test_a_broken_index_is_ignored_quietly(visit, body):
    page, problems = visit(routes={"**/i18n/index.json": lambda r: r.fulfill(body=body, content_type="application/json")})
    assert state(page)["menuHidden"] is True
    assert problems == []


def test_only_entries_the_page_can_use_get_into_the_menu(visit):
    body = json.dumps({"languages": [{"tag": "en", "name": "English"}, {"tag": "zh-Hant", "name": "中文"}, {"tag": "../x", "name": "x"},
                                     {"tag": "JA", "name": "x"}, {"tag": "ja", "name": ""}, {"tag": "ko", "name": "한국어"}]})
    page, _ = visit(routes={"**/i18n/index.json": lambda r: r.fulfill(body=body, content_type="application/json")})
    options = page.evaluate("() => Array.from(document.querySelectorAll('#more-langs option')).map(o => [o.value, o.textContent, o.getAttribute('lang')])")
    assert options == [["", "🌐", None], ["ko", "한국어", "ko"]]
    assert state(page)["menuHidden"] is False


def test_the_menu_lists_each_language_by_its_own_name_and_is_named_for_screen_readers(visit):
    page, problems = visit()
    options = page.evaluate("() => Array.from(document.querySelectorAll('#more-langs option')).map(o => [o.value, o.textContent, o.getAttribute('lang')])")
    assert options == [["", "🌐", None], ["qps-ploc", "Pseudo", "qps-ploc"], ["xx-edge", "Edge", "xx-edge"], ["xx-wrong", "Wrong", "xx-wrong"], ["xx-gone", "Gone", "xx-gone"], ["xx-skip", "Skip", "xx-skip"]]
    assert state(page)["menuHidden"] is False
    label = page.evaluate("() => { const l = document.getElementById('more'); return [l.tagName, l.contains(document.getElementById('more-langs')), l.querySelector('.sr-only [lang=\"en\"]').textContent]; }")
    assert label == ["LABEL", True, "More languages"]
    assert problems == []


# ------------------------------------------------------------------------------------------------------------------ laying a language over the page
def test_every_piece_the_tool_finds_is_found_by_the_page_too_and_covered(visit, site):
    page, problems = visit()
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    s = state(page)
    assert s["nodes"] == s["covered"] == site.units, "the page and tools/i18n.py disagree about which pieces there are"
    assert s["lang"] == "en" and s["htmlLang"] == "qps-ploc" and s["stored"] == "qps-ploc" and s["select"] == "qps-ploc"
    assert s["pressed"] == ["false", "false"], "neither EN nor 繁中 is the language now"
    assert problems == []


def test_each_translated_piece_sits_right_after_its_english_which_is_hidden(visit):
    page, _ = visit()
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    bad = page.evaluate("""() => {
      const out = [];
      document.querySelectorAll('[data-overlay-node]').forEach(n => {
        const en = n.previousElementSibling;
        if (!en || !en.hasAttribute('data-tr') || en.getAttribute('lang') !== 'en') out.push('not after its English: ' + n.outerHTML.slice(0, 60));
        if (getComputedStyle(n).display === 'none') out.push('hidden: ' + n.textContent.slice(0, 40));
        if (en && getComputedStyle(en).display !== 'none') out.push('English still shown: ' + en.textContent.slice(0, 40));
        if (n.getAttribute('lang') !== 'qps-ploc' || !n.textContent.includes('⟦')) out.push('not translated: ' + n.textContent.slice(0, 40));
        if (n.id || n.querySelector('[id]')) out.push('an id was copied');
        if (n.previousElementSibling && n.previousElementSibling.hasAttribute('data-made')) out.push('laid over a piece the script made');
      });
      document.querySelectorAll('span[lang="zh-Hant"]').forEach(z => { if (getComputedStyle(z).display !== 'none') out.push('Chinese showing: ' + z.textContent.slice(0, 20)); });
      return out;
    }""")
    assert bad == []


def test_what_script_writes_and_types_is_not_translated_and_not_disturbed(visit):
    page, _ = visit()
    before = page.evaluate("() => [document.getElementById('slip').outerHTML.length, document.querySelectorAll('[data-type]').length]")
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    inside = page.evaluate("() => document.querySelectorAll('#slip [data-overlay-node], #demo-where [data-overlay-node], .seg [data-overlay-node], [data-type] [data-overlay-node], head [data-overlay-node]').length")
    assert inside == 0
    assert page.evaluate("() => document.querySelectorAll('[data-type]').length") == before[1]
    assert page.evaluate("() => !!document.querySelector('.seg [data-set-lang=\"en\"]') && !!document.getElementById('demo-host')")


def test_a_long_translation_does_not_make_the_page_scroll_sideways(visit):
    page, _ = visit(width=390)
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    page.wait_for_timeout(200)
    assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_awkward_text_is_found_and_written_back_exactly(visit, site):
    """entities, a non-breaking space, <br>, a comment and an emoji: the key made by the page must be the key the tool made, or nothing would be laid over"""
    page, problems = visit()
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    p = probe(page, "probe-hard")
    assert p["covered"] and p["enShown"] is False and p["copy"] and p["copy"]["shown"]
    assert p["copy"]["text"] == "Ａ & Ｂ <i>  粗 斜" or p["copy"]["text"] == "Ａ & Ｂ <i> " + " 粗 斜"
    assert p["copy"]["html"] == "Ａ&nbsp;&amp; Ｂ &lt;i&gt; <br> <b>粗</b> <i>斜</i>"
    assert problems == []


def test_the_translation_decides_the_words_and_where_they_nest_never_the_tags(visit):
    page, _ = visit()
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    nest = probe(page, "probe-nest")["copy"]
    assert nest["html"] == "<b>二 <i>三</i></b>", "the translator put the second tag inside the first"
    plain = probe(page, "probe-plain")
    assert plain["copy"]["text"] == "普通" and plain["copy"]["lang"] == "xx-edge" and plain["copy"]["cls"] == "probe-plain"
    assert plain["enShown"] is False


def test_a_link_in_a_translation_keeps_the_english_pages_address(visit):
    page, problems = visit()
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    link = probe(page, "probe-link")["copy"]
    assert link["href"] == REPO
    assert link["attrs"] == [["a", [f"href={REPO}"]]]
    assert link["text"] == "連結在 倉庫 裡"
    assert problems == []


@pytest.mark.parametrize("cls", ["probe-attr", "probe-slash"])
def test_a_translation_that_brings_attributes_is_refused_whole_before_it_is_parsed(visit, cls):
    """href, onclick, target; and the sneaky form <a/onclick=...> that has no space: none of it is read, the piece stays English, nothing is blocked because nothing ran"""
    page, problems = visit()
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    p = probe(page, cls)
    assert p["copy"] is None and p["enShown"] is True and p["covered"] is False
    assert page.evaluate("() => window.pwned === undefined")
    assert page.evaluate("() => Array.from(document.querySelectorAll('a')).every(a => !a.href.includes('evil.example'))")
    assert problems == [], "not even a console complaint: the handler was never given to the browser to compile"


def test_a_translation_with_other_tags_or_old_english_or_nothing_in_it_leaves_that_piece_english(visit):
    page, problems = visit()
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    for cls in ("probe-stale", "probe-empty", "probe-img", "probe-script", "probe-swap"):
        p = probe(page, cls)
        assert p["copy"] is None and p["enShown"] is True and p["covered"] is False, cls
    assert page.evaluate("() => window.pwned === undefined")
    assert page.evaluate("() => document.querySelectorAll('img[src*=\"evil\"]').length === 0")
    assert problems == []


def test_text_in_a_translation_is_text_never_markup(visit):
    page, _ = visit()
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    p = probe(page, "probe-text")["copy"]
    assert p["text"] == "<b>not bold</b>" and p["html"] == "&lt;b&gt;not bold&lt;/b&gt;"
    assert p["attrs"] == []


def test_a_language_file_that_is_missing_or_is_not_what_its_name_says_changes_nothing(visit):
    page, problems = visit()
    for tag in ("xx-gone", "xx-wrong"):
        choose(page, tag)
        page.wait_for_timeout(400)
        s = state(page)
        assert s["overlay"] is None and s["nodes"] == 0 and s["lang"] == "en" and s["select"] == "", tag
    assert [p for p in problems if p.startswith("pageerror")] == []


# ------------------------------------------------------------------------------------------------------------------ going back
def test_going_back_to_english_or_chinese_leaves_nothing_behind_and_choosing_again_does_not_double_up(visit, site):
    page, problems = visit()
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    page.click('[data-set-lang="en"]')
    s = state(page)
    assert (s["lang"], s["htmlLang"], s["overlay"], s["nodes"], s["covered"], s["stored"], s["select"], s["pressed"]) == ("en", "en", None, 0, 0, "en", "", ["true", "false"])
    page.click('[data-set-lang="zh-Hant"]')
    s = state(page)
    assert (s["lang"], s["htmlLang"], s["overlay"], s["nodes"], s["stored"], s["pressed"]) == ("zh-Hant", "zh-Hant", None, 0, "zh-Hant", ["false", "true"])
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    s = state(page)
    assert s["nodes"] == s["covered"] == site.units, "pieces laid over twice, or not removed when the language changed"
    assert page.evaluate("() => document.querySelectorAll('[data-overlay-node] + [data-overlay-node]').length") == 0
    assert problems == []


def test_choosing_the_empty_entry_of_the_menu_goes_back_to_english(visit):
    page, _ = visit()
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    choose(page, "")
    s = state(page)
    assert s["overlay"] is None and s["nodes"] == 0 and s["lang"] == "en" and s["select"] == ""


# ------------------------------------------------------------------------------------------------------------------ remembering
def test_the_language_is_remembered_and_is_back_after_a_reload(visit, site):
    page, problems = visit()
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    page.reload(wait_until="networkidle")
    overlay_done(page, "qps-ploc")
    s = state(page)
    assert s["nodes"] == site.units and s["select"] == "qps-ploc" and s["stored"] == "qps-ploc" and s["htmlLang"] == "qps-ploc"
    assert s["pressed"] == ["false", "false"]
    assert problems == []


def test_a_remembered_language_shows_english_not_chinese_while_its_file_is_on_the_way(visit):
    held = []
    page, _ = visit(stored="qps-ploc", locale="zh-TW", wait="domcontentloaded", routes={"**/i18n/qps-ploc.json": lambda r: held.append(r)})
    end = time.monotonic() + 5
    while not held and time.monotonic() < end:
        page.wait_for_timeout(30)
    assert held, "the page never asked for the language file"
    s = state(page)
    assert s["lang"] == "en" and s["overlay"] is None, "a visitor whose browser speaks Chinese must not see Chinese flash by before their own language"
    assert page.evaluate("() => Array.from(document.querySelectorAll('span[lang=\"zh-Hant\"]')).every(z => getComputedStyle(z).display === 'none')")
    held[0].continue_()
    overlay_done(page, "qps-ploc")
    assert state(page)["nodes"] > 100


@pytest.mark.parametrize("stored", ["xx-gone", "xx-wrong", "xx-nothere"])
def test_a_remembered_language_that_has_gone_is_forgotten_and_the_browsers_language_is_followed_again(visit, stored):
    page, problems = visit(stored=stored, locale="zh-TW")
    wait_until(page, "() => document.documentElement.getAttribute('data-lang') === 'zh-Hant'")
    s = state(page)
    assert s["overlay"] is None and s["nodes"] == 0 and s["stored"] is None and s["htmlLang"] == "zh-Hant"
    assert [p for p in problems if p.startswith("pageerror")] == []


@pytest.mark.parametrize("stored", ["ja/../en", "<b>", "x", "EN", "zh-hant", "javascript:alert(1)"])
def test_a_remembered_value_that_cannot_be_a_language_is_ignored_and_never_asked_of_the_server(visit, stored):
    asked = []
    page, problems = visit(stored=stored, locale="zh-TW", routes={"**/i18n/*": lambda r: (asked.append(r.request.url), r.continue_())})
    s = state(page)
    assert s["lang"] == "zh-Hant" and s["overlay"] is None and s["nodes"] == 0
    assert [u for u in asked if not u.endswith("/i18n/index.json")] == [], "a stored value must not be turned into a file name"
    assert [p for p in problems if p.startswith("pageerror")] == []


def test_a_remembered_language_that_has_gone_leaves_an_english_browser_in_english(visit):
    page, _ = visit(stored="xx-gone", locale="en-US")
    page.wait_for_timeout(300)
    s = state(page)
    assert s["lang"] == "en" and s["htmlLang"] == "en" and s["overlay"] is None and s["stored"] is None


def test_a_remembered_built_in_language_is_untouched_by_all_of_this(visit):
    page, _ = visit(stored="zh-Hant", locale="en-US")
    s = state(page)
    assert s["lang"] == "zh-Hant" and s["overlay"] is None and s["stored"] == "zh-Hant"


# ------------------------------------------------------------------------------------------------------------------ racing
def test_a_slow_language_file_does_not_win_over_a_later_choice(visit):
    held = []
    page, _ = visit(routes={"**/i18n/qps-ploc.json": lambda r: held.append(r)})
    choose(page, "qps-ploc")
    end = time.monotonic() + 5
    while not held and time.monotonic() < end:
        page.wait_for_timeout(30)
    assert held
    page.click('[data-set-lang="zh-Hant"]')
    held[0].continue_()
    page.wait_for_timeout(500)
    s = state(page)
    assert s["lang"] == "zh-Hant" and s["overlay"] is None and s["nodes"] == 0 and s["stored"] == "zh-Hant"


def test_the_last_of_two_quick_choices_wins(visit):
    held = []
    page, _ = visit(routes={"**/i18n/qps-ploc.json": lambda r: held.append(r)})
    choose(page, "qps-ploc")
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    end = time.monotonic() + 5
    while not held and time.monotonic() < end:
        page.wait_for_timeout(30)
    held[0].continue_()
    page.wait_for_timeout(500)
    s = state(page)
    assert s["overlay"] == "xx-edge" and s["stored"] == "xx-edge" and s["select"] == "xx-edge"
    assert probe(page, "probe-plain")["copy"]["text"] == "普通"


# ------------------------------------------------------------------------------------------------------------------ the page keeps working
def test_the_page_still_works_in_another_language(visit):
    page, problems = visit()
    choose(page, "qps-ploc")
    overlay_done(page, "qps-ploc")
    page.click("#theme")
    assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") in ("dark", "light")
    tab = page.locator('[role="tab"]').nth(1)
    tab.click()
    assert tab.get_attribute("aria-selected") == "true"
    page.click('[data-set-lang="en"]')
    page.click('[data-set-lang="zh-Hant"]')
    assert problems == []


def test_numbers_come_from_the_page_and_script_filled_values_stay_the_scripts(visit):
    page, problems = visit()
    page.evaluate("() => { document.querySelector('p.probe-sync[lang=\"en\"] b').textContent = '99'; }")        # what the script writes when the release data arrives
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    p = probe(page, "probe-sync")
    assert p["covered"] and p["copy"], "the key does not depend on the numbers: they are {name} in the text and empty where the script fills in"
    assert p["copy"]["text"] == "共有 12 件，還有 99 個 7，12 再一次，{nope} 不存在，{constructor} 也不行。", "the translator's own text inside the filled element is not used"
    assert p["copy"]["attrs"] == [["b", ["data-fact=probe-fill"]]]
    page.evaluate("() => document.querySelectorAll('[data-fact=\"probe-fill\"]').forEach(e => { e.textContent = '123'; })")     # the script fills in again: the copy follows
    assert probe(page, "probe-sync")["copy"]["text"].startswith("共有 12 件，還有 123 個")
    assert problems == []


def test_a_new_number_does_not_make_a_translation_stale(visit, site):
    """the build changes {tests} every few commits; the translation was written once"""
    page, _ = visit(routes={"**/index.html": lambda r: r.fulfill(response=r.fetch(), body=r.fetch().text().replace("<!-- sync:probe-count -->12<!-- /sync:probe-count -->", "<!-- sync:probe-count -->4096<!-- /sync:probe-count -->"), content_type="text/html")})
    choose(page, "xx-edge")
    overlay_done(page, "xx-edge")
    assert probe(page, "probe-sync")["copy"]["text"].startswith("共有 4096 件")


def test_a_translation_file_cannot_reach_what_the_page_keeps_for_itself(visit, site):
    """the demo link and the language buttons are written by script or are the controls themselves, and an image has no text: a file that has entries for them is not obeyed"""
    assert site.hidden > 0, "the test would prove nothing: there is nothing the page keeps back"
    page, problems = visit()
    choose(page, "xx-skip")
    overlay_done(page, "xx-skip")
    assert state(page)["nodes"] == 0
    assert page.evaluate("() => document.querySelectorAll('#slip [data-overlay-node], #demo-where [data-overlay-node], .seg [data-overlay-node], [data-type] [data-overlay-node], img[lang=\"en\"] + [data-overlay-node]').length") == 0
    assert problems == []
