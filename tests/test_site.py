"""The website in docs/: structure, honesty, privacy, accessibility, and the pure helpers in script.js (run with node).

Nothing here needs a browser. tests/test_site_browser.py drives a real one when Playwright is installed."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT / "tools"))
import site_data  # noqa: E402
import sync_docs  # noqa: E402

HTML = (DOCS / "index.html").read_text(encoding="utf-8")
CSS = (DOCS / "style.css").read_text(encoding="utf-8")
JS = (DOCS / "script.js").read_text(encoding="utf-8")
REPO_URL = "https://github.com/zien0709/zinc"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


# ------------------------------------------------------------------ a small HTML tree (the standard parser only gives events)
class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids, self.text = tag, dict(attrs), parent, [], []

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()

    def alltext(self, skip=()):
        """All the text below. `skip`: languages whose elements are left out (a quoted label of the Chinese-only terminal interface is
        marked lang="zh-TW" inside English text, which the language switch deliberately never hides)."""
        return "".join(self.text) + "".join(k.alltext(skip) for k in self.kids if k.attrs.get("lang") not in skip)

    def siblings(self):
        return self.parent.kids if self.parent else []


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", [], None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.text.append(data)


def parse(src):
    t = Tree()
    t.feed(src)
    return t.root


DOC = parse(HTML)
NODES = list(DOC.walk())


def by_tag(tag):
    return [n for n in NODES if n.tag == tag]


def ids():
    return [n.attrs["id"] for n in NODES if "id" in n.attrs]


# ------------------------------------------------------------------ two languages, side by side
def test_every_english_element_has_its_chinese_twin_right_after_it():
    pairs = 0
    for n in NODES:
        lang = n.attrs.get("lang")
        if n.tag == "html" or lang not in ("en", "zh-Hant"):
            continue
        sibs = [s for s in n.siblings()]
        i = sibs.index(n)
        if lang == "en":
            twin = sibs[i + 1] if i + 1 < len(sibs) else None
            assert twin is not None and twin.attrs.get("lang") == "zh-Hant" and twin.tag == n.tag, \
                f"<{n.tag} lang=en> {n.alltext().strip()[:50]!r} has no Chinese twin"
            pairs += 1
        else:
            prev = sibs[i - 1] if i > 0 else None
            assert prev is not None and prev.attrs.get("lang") == "en" and prev.tag == n.tag, \
                f"<{n.tag} lang=zh-Hant> {n.alltext().strip()[:50]!r} has no English twin"
    assert pairs > 100


def test_both_languages_have_text_and_chinese_really_is_chinese():
    for n in NODES:
        lang = n.attrs.get("lang")
        if n.tag in ("html", "img") or lang not in ("en", "zh-Hant"):
            continue
        text = n.alltext(skip=("zh-TW",)).strip()
        assert text or n.alltext().strip(), f"empty <{n.tag} lang={lang}>"
        if lang == "zh-Hant" and not re.search(r"[一-鿿]", text):
            assert re.fullmatch(r"[\w.\- ()/]+", text), f"Chinese twin without Chinese: {text!r}"     # a bare product name is fine
        if lang == "en":
            assert not re.search(r"[一-鿿]", text), f"English element with Chinese in it: {text[:40]!r}"


def test_pairs_inside_a_pair_do_not_nest_the_same_language():
    for n in NODES:
        if n.tag != "html" and n.attrs.get("lang") in ("en", "zh-Hant"):
            for k in n.walk():
                if k is not n and k.attrs.get("lang") in ("en", "zh-Hant"):
                    assert k.attrs["lang"] != n.attrs["lang"], "same language nested inside itself"
                    pytest.fail(f"a {k.attrs['lang']} element inside a {n.attrs['lang']} one would never show")


def test_toggle_buttons_are_not_hidden_by_the_language_rule():
    """The two language buttons are visible in BOTH languages, so neither may carry lang=en or lang=zh-Hant."""
    for b in (n for n in NODES if "data-set-lang" in n.attrs):
        assert b.attrs.get("lang") not in ("en", "zh-Hant"), "the language switch would hide itself"


def test_the_page_starts_in_english_and_titles_exist_in_both():
    html = by_tag("html")[0]
    assert html.attrs["lang"] == "en" and html.attrs["data-lang"] == "en"
    title = by_tag("title")[0]
    assert title.attrs["data-en"] == title.alltext() and re.search(r"[一-鿿]", title.attrs["data-zh"])
    assert re.search(r"data-lang=\"en\"\]\s+body\s+\[lang=\"zh-Hant\"\]", CSS)


# ------------------------------------------------------------------ privacy: nothing from anywhere else
CSP = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', HTML).group(1)


def test_a_strict_content_security_policy_is_set_and_the_page_obeys_it():
    d = dict(part.strip().split(" ", 1) for part in CSP.split(";"))
    assert d["default-src"] == "'none'"
    assert d["script-src"] == "'self'" and d["style-src"] == "'self'" and d["connect-src"] == "'self'"
    assert d["img-src"] == "'self'" and d["font-src"] == "'self'" and d["form-action"] == "'none'" and d["base-uri"] == "'none'"
    assert "unsafe" not in CSP and "http" not in CSP and "*" not in CSP
    for s in by_tag("script"):
        assert "src" in s.attrs and not s.alltext().strip(), "no inline scripts: the policy would block them"
    assert not by_tag("style"), "no <style> elements: the policy would block them"
    for n in NODES:
        for a in n.attrs:
            assert not a.startswith("on"), f"inline event handler {a}"
            assert a != "style", f"inline style attribute on <{n.tag}> would be blocked"
    assert 'name="referrer" content="no-referrer"' in HTML


def test_the_try_it_script_waits_for_the_page_and_the_three_that_decide_what_it_looks_like_do_not():
    """script.js sets the language, the theme and the system before anything is painted (its boot() says so): a visitor whose browser is in
    Chinese must never see the English page first and then watch it rewrite itself, nor a dark-mode visitor a light one. So words.js,
    typer.js and script.js stay plain scripts in the head, and the first paint waits for them. sim.js, the "try it" screen, has its own
    data and nothing the first screen needs: `defer` fetches it beside the others and runs it once the page is parsed, still after them
    because it reads what they put on the window. (`async` would run it whenever it arrived.)"""
    scripts = by_tag("script")
    assert [s.attrs["src"] for s in scripts] == ["words.js", "typer.js", "script.js", "sim.js"]
    for s in scripts:
        assert s.parent.tag == "head"
        assert "async" not in s.attrs and s.attrs.get("type") in (None, ""), f"{s.attrs['src']} must run in order, as a plain script"
    for s in scripts[:3]:
        assert "defer" not in s.attrs, f"{s.attrs['src']} must run before the first paint: it decides the language and the theme"
    assert "defer" in scripts[3].attrs, "sim.js holds up the parser for nothing the first screen needs"


def test_the_notes_are_aimed_with_translate_and_not_with_margins():
    """A margin that changes is a layout shift; a translate is not. The aim is a custom property (--aim) that script.js sets and the
    stylesheet turns into a translate, on the note and on its arrow."""
    assert 'setProperty("--aim"' in JS and "marginLeft" not in JS, "script.js must not move notes with margins"
    for selector in (".slip-url .note", ".slip-url .arrow"):
        rules = re.findall(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
        assert any("translate: var(--aim" in r for r in rules), f"{selector} does not turn --aim into a translate"


def test_the_fonts_the_first_screen_is_set_in_are_preloaded_so_that_they_are_there_before_it_is_painted():
    """A font that arrives after the first paint replaces the fallback and re-wraps the text around it, which the browser counts as the
    page shifting. The three Latin faces (the link, the body text, the handwriting) are fetched while the stylesheet is, instead of after
    it; the big Chinese handwriting face is not, because only the Chinese page wants it. DebugBear's advice is two or three, no more."""
    links = [n for n in by_tag("link") if n.attrs.get("rel") == "preload"]
    hrefs = [n.attrs["href"] for n in links]
    assert sorted(hrefs) == ["fonts/martian-mono-latin.woff2", "fonts/nanum-pen-script-latin.woff2", "fonts/schibsted-grotesk-latin.woff2"]
    for n in links:
        assert n.attrs.get("as") == "font" and n.attrs.get("type") == "font/woff2", n.attrs
        assert "crossorigin" in n.attrs, f"{n.attrs['href']}: a font preloaded without crossorigin is fetched twice"
        assert (DOCS / n.attrs["href"]).is_file(), n.attrs["href"]
        assert f'url("{n.attrs["href"]}")' in CSS, f"{n.attrs['href']} is preloaded but no @font-face uses it"


# ARIA in HTML: the roles an element may be given, for the elements a page like this one is likely to put a role on. An element that is not
# listed is not judged. Lighthouse's "agentic browsing" check ("accessibility tree malformed") and axe both fail a page that breaks this.
ROLES_ALLOWED = {
    "figure": {"none", "presentation"},
    "button": {"checkbox", "combobox", "link", "menuitem", "menuitemcheckbox", "menuitemradio", "option", "radio", "switch", "tab"},
    "ul": {"directory", "group", "listbox", "menu", "menubar", "none", "presentation", "radiogroup", "tablist", "toolbar", "tree"},
    "ol": {"directory", "group", "listbox", "menu", "menubar", "none", "presentation", "radiogroup", "tablist", "toolbar", "tree"},
    "li": {"menuitem", "menuitemcheckbox", "menuitemradio", "option", "none", "presentation", "radio", "separator", "tab", "treeitem"},
    "nav": {"menu", "menubar", "none", "presentation", "tablist"},
    "h1": {"none", "presentation", "tab"}, "h2": {"none", "presentation", "tab"}, "h3": {"none", "presentation", "tab"},
    "summary": set(),
}


def test_no_element_is_given_a_role_it_may_not_have():
    """PageSpeed Insights scored the page 1 of 2 on its agentic-browsing check because each screenshot panel was a <figure role="tabpanel">:
    a figure may not take that role, so the accessibility tree a screen reader or an AI agent reads was malformed. The panel is a div (which
    may be anything) and the figure sits inside it."""
    bad = [f"<{n.tag} role={n.attrs['role']!r}>" for n in NODES if n.tag in ROLES_ALLOWED and "role" in n.attrs and n.attrs["role"] not in ROLES_ALLOWED[n.tag]]
    assert not bad, "roles the element may not take: " + ", ".join(bad)
    for n in NODES:
        if n.attrs.get("role") == "tabpanel":
            assert n.tag in ("div", "section"), f"a tab panel on <{n.tag}>"
            assert n.attrs.get("aria-labelledby") in ids_of_tabs(), f"the panel {n.attrs.get('id')} is not labelled by one of the page's tabs"


def ids_of_tabs():
    return {n.attrs["id"] for n in NODES if n.attrs.get("role") == "tab" and "id" in n.attrs}


def external_urls(text):
    return set(re.findall(r"https?://[^\s\"'<>)\\]+", text))


PROJECT = json.loads((DOCS / "data" / "project.json").read_text(encoding="utf-8"))
ALLOWED_LINKS = {
    "https://github.com/zien0709/zinc", "https://pypi.org/project/zinc-link/", "https://zien0709.github.io/zinc/",
    "https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/",
    "https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/",     # where the 'inherited' limits say Cloudflare says so (docs/data/limits.json)
} | {s["url"] for s in PROJECT["stack"]}          # the tech-stack list links to each project's own site (tests/test_sync_docs.py checks the shape)


def test_every_link_leaves_the_page_only_to_a_known_place():
    for a in by_tag("a"):
        href = a.attrs.get("href", "")
        if href.startswith("#"):
            continue
        assert href.startswith("https://"), f"link {href!r} is neither an anchor nor https"
        assert href in ALLOWED_LINKS or href.startswith(REPO_URL + "/"), f"unexpected outside link {href}"
        assert "noopener" in a.attrs.get("rel", "") or href.startswith("https://zien0709.github.io"), f"{href} opens without rel=noopener"


def test_nothing_is_loaded_from_another_origin():
    for n in NODES:
        if n.tag in ("link", "script", "img", "source", "iframe", "embed", "object", "audio", "video"):
            ref = n.attrs.get("src") or n.attrs.get("href") or ""
            if n.tag == "link" and n.attrs.get("rel") == "canonical":
                continue
            assert ref and not re.match(r"([a-z]+:)?//", ref), f"<{n.tag}> loads {ref!r}"
    assert not re.search(r"url\(\s*[\"']?(https?:)?//", CSS)
    assert "@import" not in CSS
    for url in external_urls(JS):
        assert url.startswith("https://github.com/") or url.startswith("https://pypi.org/") or "w3.org" in url, f"script.js mentions {url}"
    assert not re.search(r"\bfetch\(\s*[\"']https?:", JS)
    assert not re.search(r"XMLHttpRequest|sendBeacon|WebSocket|EventSource|importScripts|eval\(|new Function|document\.write|innerHTML|outerHTML|insertAdjacentHTML", JS)


def test_the_404_page_is_self_contained_and_pointed_at_the_real_address():
    src = (DOCS / "404.html").read_text(encoding="utf-8")
    tree = parse(src)
    assert not [n for n in tree.walk() if n.tag in ("script", "img", "iframe") or (n.tag == "link" and n.attrs.get("rel") != "canonical")]
    assert "default-src 'none'" in src and "unsafe-inline'" in src and "script-src" not in src
    assert not re.search(r"url\(|@import|src=", src)
    for a in (n for n in tree.walk() if n.tag == "a"):
        assert a.attrs["href"] == "https://zien0709.github.io/zinc/"       # a 404 can be served at any depth, so no relative links
    assert 'name="robots" content="noindex"' in src and re.search(r"[一-鿿]", src)


def test_screenshots_are_self_contained_svgs_with_a_description():
    shots = sorted((DOCS / "assets" / "screens").glob("*.svg"))
    assert [s.stem for s in shots] == ["list", "new", "settings"]
    for s in shots:
        raw = s.read_text(encoding="utf-8")
        root = ET.fromstring(raw)
        assert root.tag.endswith("svg") and root.attrib.get("role") == "img" and root.attrib.get("aria-label")
        assert not re.search(r"xlink:href|\shref=|@import|@font-face|<image|<script|<foreignObject|url\(\s*[\"']?https?:", raw)
        assert "<!--" not in raw
        assert 30_000 < len(raw) < 150_000, f"{s.name} is {len(raw)} bytes"
        assert re.search(r"[一-鿿]", raw), "a real screenshot of the (Chinese) TUI"
    referenced = set(re.findall(r'src="assets/screens/(\w+)\.svg"', HTML))
    assert referenced == {"list", "new", "settings"}
    for img in by_tag("img"):
        assert img.attrs.get("alt", "").strip() and img.attrs.get("width") and img.attrs.get("height")


def test_the_docs_folder_holds_only_what_the_site_needs():
    allowed = {"index.html", "404.html", "style.css", "script.js", "words.js", "typer.js", "sim.js", ".nojekyll"}
    top = {p.name for p in DOCS.iterdir()}
    assert top == allowed | {"assets", "data", "fonts", "i18n"}, top
    assert {p.suffix for p in (DOCS / "i18n").iterdir()} == {".json"}, "docs/i18n holds translation files and their index, nothing else"
    files = [p for p in DOCS.rglob("*") if p.is_file()]
    assert sum(p.stat().st_size for p in files) < 1_500_000
    assert {p.suffix for p in files} <= {".html", ".css", ".js", ".json", ".svg", ".woff2", ".txt", ""}
    for font in (DOCS / "fonts").glob("*.woff2"):
        name = re.sub(r"-(latin|zh)$", "", font.stem)
        assert (DOCS / "fonts" / f"LICENSE-{name}.txt").is_file(), f"{font.name} ships without its licence"
    for url in re.findall(r'url\("([^"]+)"\)', CSS):
        assert (DOCS / url).is_file(), f"style.css points at missing {url}"


# ------------------------------------------------------------------ links inside the page resolve
def test_ids_are_unique_and_every_reference_resolves():
    all_ids = ids()
    assert len(all_ids) == len(set(all_ids)), sorted({i for i in all_ids if all_ids.count(i) > 1})
    for n in NODES:
        href = n.attrs.get("href", "")
        if n.tag == "a" and href.startswith("#"):
            assert href[1:] in all_ids, f"anchor {href} has no target"
        for attr in ("aria-controls", "aria-labelledby", "aria-describedby"):
            for ref in n.attrs.get(attr, "").split():
                assert ref in all_ids, f"{attr}={ref} has no target"
        if "data-copy" in n.attrs:
            assert n.attrs["data-copy"].startswith("#") and n.attrs["data-copy"][1:] in all_ids
    for rel in re.findall(r'(?:src|href)="((?!https?:|#|data:)[^"]+)"', HTML):
        assert (DOCS / rel).is_file(), f"index.html references missing {rel}"
    for a in by_tag("a"):
        if a.attrs.get("href", "").startswith("#") and len(a.attrs["href"]) > 1:
            target = next(n for n in NODES if n.attrs.get("id") == a.attrs["href"][1:])
            assert target.tag in ("section", "div", "h2", "h3", "main", "p", "button", "details"), target.tag


def test_the_script_only_reaches_for_elements_that_exist():
    for sel in set(re.findall(r'\$\("#([\w-]+)"\)', JS)):
        assert sel in ids() or sel in {"rel-more", "rel-extra"}, f"script.js looks for #{sel}"
    for sel in set(re.findall(r"\[data-([\w-]+)", JS)):
        assert f"data-{sel}" in HTML or f"data-{sel}" in JS.replace(f'[data-{sel}', ''), f"data-{sel} is used by script.js but not set anywhere"
    for needed in ("slip", "demo-host", "demo-key", "again", "theme", "stars", "rel-empty", "rel-body", "rel-tag", "rel-date", "rel-files",
                   "rel-more", "rel-more-files", "rel-extra", "install-more", "pane-pipx"):
        assert needed in ids(), f"script.js needs #{needed}"


def test_every_class_in_the_page_is_styled_or_a_known_script_hook():
    css_classes = set(re.findall(r"\.([A-Za-z][\w-]*)", CSS))
    hooks = {"js", "is-on", "lit", "on", "copied", "again", "tilt-l", "tilt-r", "draw", "files", "cmd-block", "pre-typed"}      # set or read by script.js
    used = set()
    for n in NODES:
        used |= set(n.attrs.get("class", "").split())
    missing = sorted(c for c in used if c not in css_classes and c not in hooks)
    assert not missing, f"classes in index.html with no rule in style.css: {missing}"
    made = set(re.findall(r'el\("[a-z0-9]+", "([^"]+)"', JS)) | set(re.findall(r'pair\([^,]+, "[a-z]+", "([^"]+)"', JS))
    for c in {x for group in made for x in group.split()}:
        assert c in css_classes or c in hooks, f"script.js creates class {c!r} that style.css never styles"


# ------------------------------------------------------------------ accessibility basics
def test_landmarks_headings_and_names():
    assert len(by_tag("h1")) == 1 and len(by_tag("main")) == 1 and len(by_tag("footer")) == 1 and len(by_tag("header")) == 1
    levels = [int(n.tag[1]) for n in NODES if re.fullmatch(r"h[1-6]", n.tag)]
    assert levels[0] == 1 and all(b - a <= 1 for a, b in zip(levels, levels[1:])), f"heading levels skip: {levels}"
    skip = next(a for a in by_tag("a") if "skip" in a.attrs.get("class", ""))
    assert skip.attrs["href"] == "#main" and "main" in ids()
    for sec in by_tag("section"):
        assert "aria-labelledby" in sec.attrs, "a section without a name"
    for b in by_tag("button"):
        assert b.alltext().strip() or b.attrs.get("aria-label"), f"nameless button {b.attrs}"
    for nav in by_tag("nav"):
        assert nav.attrs.get("aria-label")
    for pre in by_tag("pre"):
        assert pre.attrs.get("tabindex") == "0", "a scrollable block must be reachable by keyboard"
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in HTML
    assert "prefers-reduced-motion: reduce" in CSS and ":focus-visible" in CSS
    for outlined in re.findall(r"outline:\s*none|outline:\s*0\b", CSS):
        pytest.fail(f"CSS removes the focus outline: {outlined}")


def test_tabs_follow_the_aria_pattern():
    for tablist in (n for n in NODES if n.attrs.get("role") == "tablist"):
        tabs = [k for k in tablist.kids if k.attrs.get("role") == "tab"]
        assert len(tabs) >= 3
        assert sum(t.attrs["aria-selected"] == "true" for t in tabs) == 1
        for t in tabs:
            panel = next(n for n in NODES if n.attrs.get("id") == t.attrs["aria-controls"])
            assert panel.attrs.get("role") == "tabpanel" and panel.attrs.get("aria-labelledby") == t.attrs["id"]
            assert (t.attrs["aria-selected"] == "true") == (t.attrs.get("tabindex") != "-1")
        first_panel = next(n for n in NODES if n.attrs.get("id") == tabs[0].attrs["aria-controls"])
        assert "is-on" in first_panel.attrs.get("class", "").split(), "the first panel must be visible before any script runs"


def test_nothing_that_controls_visibility_is_a_hidden_attribute_in_the_markup():
    """Panels are shown by CSS/script; a `hidden` attribute would hide them for people without script."""
    allowed = {"stars", "rel-body", "rel-more", "burned", "ci", "sim", "sim-status", "sim-newer", "demo-pause", "more"}          # all revealed by script: without it there is nothing to show
    for n in NODES:
        if "hidden" in n.attrs:
            assert n.attrs.get("id") in allowed or "data-show" in n.attrs or "data-needs" in n.attrs, f"<{n.tag}> is hidden in the markup"


# ------------------------------------------------------------------ colours
def tokens(block):
    return {k: v.upper() for k, v in re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})\b", block)}


def lum(hexcolor):
    rgb = [int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    f = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


LIGHT = tokens(re.search(r":root \{(.*?)\n\}", CSS, re.S).group(1))
DARK = {**LIGHT, **tokens(re.search(r':root\[data-theme="dark"\] \{(.*?)\n\}', CSS, re.S).group(1))}


@pytest.mark.parametrize("name,theme", [("light", LIGHT), ("dark", DARK)])
def test_text_colours_are_readable_on_their_backgrounds(name, theme):
    ok = [("ink", "paper", 7), ("ink", "paper-2", 7), ("ink", "paper-3", 7), ("ink-2", "paper", 7), ("ink-2", "paper-2", 7),
          ("ink-3", "paper", 4.5), ("ink-3", "paper-2", 4.5), ("pen", "paper", 4.5), ("pen", "paper-2", 4.5),
          ("term-ink", "term", 7), ("term-dim", "term", 4.5), ("hl", "term", 7), ("bad", "paper", 4.5), ("bad", "paper-2", 4.5)]
    for fg, bg, want in ok:
        got = contrast(theme[fg], theme[bg])
        assert got >= want, f"{name}: {fg} on {bg} is {got:.2f}:1, needs {want}"
    assert contrast(LIGHT["ink"], LIGHT["hl"]) >= 7, "text on the highlighter (light theme)"
    assert contrast("#E3E9ED", "#5C5830") >= 4.5, "dark theme text on the translucent highlighter"


def test_dark_theme_is_defined_twice_and_identically():
    """Once for the system preference and once for the manual switch; they must not drift apart."""
    auto = re.search(r':root:not\(\[data-theme="light"\]\) \{(.*?)\n  \}', CSS, re.S).group(1)
    manual = re.search(r':root\[data-theme="dark"\] \{(.*?)\n\}', CSS, re.S).group(1)
    norm = lambda s: re.sub(r"\s+", " ", s).strip()      # noqa: E731
    assert norm(auto) == norm(manual)


# ------------------------------------------------------------------ the words must be true
def test_install_commands_match_the_real_package_and_command():
    py = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    name = re.search(r'^name\s*=\s*"([^"]+)"', py, re.M).group(1)
    script = re.search(r"\[project\.scripts\]\s*\n\s*(\w+)\s*=", py).group(1)
    assert (name, script) == ("zinc-link", "zinc")
    assert "pipx install zinc-link" in HTML and "pip install zinc-link" in HTML and "zinc --version" in HTML
    assert "python -m zinc" in HTML and (ROOT / "zinc" / "__main__.py").is_file()
    assert f"{REPO_URL}\n" in HTML and "pip install -e ." in HTML
    assert "ZINC_CLOUDFLARED" in HTML and "ZINC_CLOUDFLARED" in (ROOT / "zinc" / "tunnel.py").read_text(encoding="utf-8") \
        or any("ZINC_CLOUDFLARED" in p.read_text(encoding="utf-8") for p in (ROOT / "zinc").glob("*.py"))
    assert "brew install cloudflared" in HTML and "winget install --id Cloudflare.cloudflared" in HTML
    assert "xattr -d com.apple.quarantine" in HTML and "xattr -d com.apple.quarantine" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_file_names_in_the_page_are_the_ones_the_release_builds():
    import ci_plan
    plan = ci_plan.plan({"EVENT": "push", "REF": "refs/tags/v1.0.0"})
    shown = set(re.findall(r"\bzinc-(?:macos-arm64|windows-x64\.exe|linux-x64)\b", HTML))
    assert shown == {"zinc-macos-arm64", "zinc-windows-x64.exe", "zinc-linux-x64"}
    assert shown <= set(plan["expected_assets"]), "the page names a file the release does not build"


def test_nothing_is_promised_that_does_not_exist_yet():
    """apt, .deb and winget commands for zinc come from data/channels.json (and only once they are real), never from the HTML."""
    text = re.sub(r"<[^>]+>", " ", HTML)
    for forbidden in ("apt install zinc", "apt-get install zinc", "winget install zinc", "winget install Zien", "brew install zinc",
                      "apt install ./zinc", "snap install", "choco install", "scoop install"):
        assert forbidden not in text, forbidden
    assert re.search(r"zinc (is|are) (fully |100% )?(anonymous|untraceable|undetectable)", text, re.I) is None
    assert "isn't an anonymity tool" in text and "unsigned" in text and "Traditional Chinese only" in text
    assert "testing and development only" in text and "200 requests" in text and "Server-Sent Events" in text
    assert "~/.cloudflared/config.yaml" in text and "Intel Mac" in text
    assert "Once someone is through the gate" in text and "Referer" in text


def test_the_fine_print_about_leaking_the_target_matches_what_zinc_really_does():
    """The page says a `utm` setting appends text to the target and that zinc sends no Referer by default. Both must stay true."""
    opts = (ROOT / "zinc" / "options.py").read_text(encoding="utf-8")
    assert re.search(r'_o\("utm", "redirect", [^\n]*"str"[^\n]*per_link=True', opts, re.S) or '_o("utm"' in opts
    from zinc import options
    assert options.OPTIONS["utm"].per_link and options.OPTIONS["referrer_policy"].default == "no-referrer"
    assert "(<code>utm</code>)" in HTML
    # the bullet says the Referer setting is called referrer_policy, is per link and is an Expert one, and that it can never name zinc
    assert "<code>referrer_policy</code>" in HTML
    assert options.OPTIONS["referrer_policy"].per_link and options.OPTIONS["referrer_policy"].level == "expert"
    assert "never that the visitor came through zinc" in HTML      # proven in a browser by tests/test_referrer_browser.py


def test_the_numbers_in_the_page_are_the_real_ones():
    from zinc import options
    shown = re.findall(r'<b data-fact="settings">(\d+)</b>', re.sub(r"<!--.*?-->", "", HTML))      # without the sync markers around the number
    assert shown and set(shown) == {str(len(options.OPTIONS))}, "the settings count in index.html is out of date"
    plain = re.sub(r"<!--.*?-->", "", HTML)
    assert f"Python {site_data.python_floor()} or newer" in plain and site_data.python_floor() == sync_docs.read_pyproject(ROOT)["python"]
    assert "Apple-silicon" in HTML


def test_the_licence_and_contributing_links_point_at_files_that_exist():
    assert "MIT" in HTML and "MIT License" in (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert f"{REPO_URL}/blob/main/LICENSE" in HTML and (ROOT / "LICENSE").is_file()
    assert f"{REPO_URL}/blob/main/CONTRIBUTING.md" in HTML and (ROOT / "CONTRIBUTING.md").is_file()


# ------------------------------------------------------------------ the data files
def test_the_committed_data_files_are_valid():
    chans = json.loads((DOCS / "data" / "channels.json").read_text(encoding="utf-8"))
    assert site_data.validate_channels(chans) == []
    site = json.loads((DOCS / "data" / "site.json").read_text(encoding="utf-8"))
    assert site_data.validate_site(site, "zien0709/zinc") == []
    assert site["facts"]["settings"] == site_data.count_settings()
    assert "--check" in chans["_help"] and "release-asset" in chans["_help"]
    for c in chans["channels"]:
        assert c["status"] == "soon", "a channel may only be marked available once its package really exists (or its probe says so)"


def test_script_fetches_only_its_own_data_file_and_validates_what_it_renders():
    assert sorted(re.findall(r'fetch\("([^"]+)"', JS)) == ["data/demo.json", "data/site.json", "i18n/", "i18n/index.json"]
    # the one address built from a variable is a language file, and only a tag that is in the index (each one checked by validTag) is ever asked for
    assert re.findall(r'fetch\("i18n/" \+ (\w+) \+ "\.json"\)', JS) == ["tag"]
    assert "list.some(function (l) { return l.tag === tag; })" in JS and "validTag(l.tag)" in JS
    assert "isSafeUrl(a.url)" in JS and "isSafeUrl(rel.url)" in JS and "isHttpsUrl(c.link.url)" in JS
    assert "validSha(a.sha256)" in JS and "textContent" in JS


# ------------------------------------------------------------------ script.js itself
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_script_is_valid_javascript():
    r = subprocess.run(["node", "--check", str(DOCS / "script.js")], capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_pure_helpers_in_script_js_behave():
    r = subprocess.run(["node", str(ROOT / "tests" / "site_pure.js")], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "all assertions passed" in r.stdout


# ------------------------------------------------------------------ cloudflared is not optional, and the page must say so
def text_of(html_part):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html_part))


INSTALL = HTML[HTML.index('<section class="sec" id="install"'):HTML.index('<section class="sec" id="screens"')]


def test_the_first_screen_says_cloudflared_is_needed_and_links_to_how():
    hero = HTML[HTML.index('<section class="hero"'):HTML.index('<section class="sec" id="features"')]
    assert 'class="need"' in hero and "You also need cloudflared" in hero and "还要" not in hero
    assert "doesn't include it" in hero and 'href="#install"' in hero
    assert "還要裝 cloudflared" in hero


def test_step_one_is_cloudflared_with_a_command_for_every_system_and_a_link_to_the_official_page():
    first = INSTALL[INSTALL.index("<h3>cloudflared</h3>"):INSTALL.index("<h3>zinc</h3>")]
    assert "zinc does not install it for you" in first and "zinc 不會幫你裝它" in first
    for panel, needle in (("macos", "brew install cloudflared"), ("windows", "winget install --id Cloudflare.cloudflared"),
                          ("linux", "https://pkg.cloudflare.com/cloudflare-main.gpg")):
        assert f'data-os-panel="{panel}"' in first and needle in first, panel
    assert "sudo apt-get update &amp;&amp; sudo apt-get install cloudflared" in first
    assert first.count("https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/") >= 3
    assert "cloudflared --version" in first and "cloudflared version" in first


def test_what_to_do_when_the_command_is_not_found_is_given_for_every_system():
    help_ = INSTALL[INSTALL.index('id="help-path"'):INSTALL.index("<h3>zinc</h3>")]
    assert 'data-os-panel="windows"' in help_ and 'data-os-panel="macos linux"' in help_, "each system gets its own advice"
    assert "where.exe cloudflared" in help_ and "setx ZINC_CLOUDFLARED" in help_
    assert "command -v cloudflared" in help_ and "export ZINC_CLOUDFLARED=" in help_
    assert "PATH" in help_ and "new terminal" in help_.lower() and "新的終端機" in help_
    assert "ZINC_CLOUDFLARED" in (ROOT / "zinc" / "tunnel.py").read_text(encoding="utf-8"), "the page names a variable zinc really reads"


def test_the_commands_on_the_page_for_cloudflared_are_the_ones_cloudflare_publishes():
    """Checked against https://pkg.cloudflare.com and Cloudflare's download page when this was written."""
    assert "echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main'" in INSTALL
    assert "sudo tee /etc/apt/sources.list.d/cloudflared.list" in INSTALL
    assert "sudo mkdir -p --mode=0755 /usr/share/keyrings" in INSTALL


def agent_prompt(lang):
    m = re.search(r'<code id="agent-%s">(.*?)</code>' % lang, INSTALL, re.S)
    assert m, lang
    import html as h
    return h.unescape(re.sub(r"<!--.*?-->", "", m.group(1)))        # the sync markers are comments: not part of what gets copied


def test_the_ai_agent_prompt_exists_in_both_languages_and_is_careful():
    en, zh = agent_prompt("en"), agent_prompt("zh")
    for prompt in (en, zh):
        for must in ("brew install cloudflared", "winget install --id Cloudflare.cloudflared", "https://pkg.cloudflare.com", "cloudflared --version",
                     "where.exe cloudflared", "command -v cloudflared", "ZINC_CLOUDFLARED", "pipx install zinc-link", "pip install zinc-link",
                     "zinc --version", "~/.cloudflared/config.yaml", "Python 3.10", "https://github.com/zien0709/zinc",
                     "https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/"):
            assert must in prompt, must
    assert "show me each command before you run it" in en and "Do not edit my PATH" in en and "Do not start zinc" in en
    assert "Do not delete or rename it yourself" in en
    assert "先給我看" in zh and "不要修改我的 PATH" in zh and "不要幫我啟動 zinc" in zh and "不要自己刪除或改名" in zh
    assert not re.search(r"[一-鿿]", en)
    for bad in ("sudo rm", "rm -rf", "curl | sh", "| bash", "sudo -s", "chmod 777", "--force"):
        assert bad not in en and bad not in zh, bad


def test_the_agent_block_warns_that_an_agent_runs_commands():
    agent = INSTALL[INSTALL.index('id="agent"'):]
    assert "An agent runs commands on your computer" in agent and "Agent 會在你的電腦上執行指令" in agent


def test_the_name_has_its_own_section_with_the_real_element_and_the_real_collision():
    name = HTML[HTML.index('<section class="sec" id="name"'):HTML.index('<section class="sec" id="honest"')]
    assert 'href="#name"' in HTML and "Why “zinc”?" in name and "為什麼叫 zinc？" in name
    for fact in ('<span class="t-num">30</span>', '<span class="t-sym">Zn</span>', '<span class="t-mass">65.38</span>'):
        assert fact in name, fact
    assert "sacrificial" in name and "犧牲" in name and "corrodes first" in name
    assert "zlink, zink and linc" in name and "<code>zinc-link</code>" in name and "<code>zinc</code> on PyPI" in name
    assert "wears through" in name and "#honest" in name, "the metaphor must not oversell: it points at the fine print"
    assert "Zinc doesn't rust" in name


def test_the_footer_claims_match_the_script_no_cookies_and_no_other_storage_than_two_choices():
    assert "no cookies" in HTML
    assert "document.cookie" not in JS and "sessionStorage" not in JS and "indexedDB" not in JS
    assert set(re.findall(r'STORAGE\s*=\s*\{([^}]*)\}', JS)[0].replace(" ", "").split(",")) == {'lang:"zinc-lang"', 'theme:"zinc-theme"'}


def test_the_release_check_block_has_every_hook_the_script_fills_in():
    block = HTML[HTML.index('id="ci"'):HTML.index('<div class="verify">')]
    for hook in ('id="ci-overall"', 'id="ci-areas"', 'id="ci-links"', 'id="ci-when"', 'id="h-ci"'):
        assert hook in block, hook
    assert 'id="ci" hidden' in block, "nothing is shown until there is data"
    assert "not typed in" in block and "not that nothing is wrong" in block


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_and_the_report_tool_agree_on_the_words_of_the_release_summary():
    """script.js says verdicts, overall words and area ids; tools/site_data.py and tools/report.py write them. All three must match."""
    import report
    r = subprocess.run(["node", "-e", "const z=require(process.argv[1]);console.log(JSON.stringify({o:Object.keys(z.CI_OVERALL),v:Object.keys(z.CI_VERDICTS),a:z.CI_ORDER}))",
                        str(DOCS / "script.js")], capture_output=True, text=True, timeout=30, encoding="utf-8")
    js = json.loads(r.stdout)
    assert js["o"] == list(site_data.CI_OVERALL) and js["v"] == list(site_data.CI_VERDICTS)
    assert js["a"] == list(report.AREA_ID.values()) and set(js["v"]) == set(report.VERDICT_WORD.values())
    for verdict in js["v"]:
        assert f".v-{verdict} .ci-mark" in CSS, f"verdict {verdict} has no style"


# ------------------------------------------------------------------ the demo link's words (docs/data/demo.json)
DEMO = json.loads((DOCS / "data" / "demo.json").read_text(encoding="utf-8"))


def test_every_demo_host_is_four_lowercase_words_like_the_ones_cloudflare_hands_out():
    hosts = DEMO["hosts"]
    assert len(hosts) >= 30, "a short list repeats itself within a minute"
    assert len(set(hosts)) == len(hosts)
    for h in hosts:
        assert re.fullmatch(r"[a-z]+(-[a-z]+){3}", h), h
        assert len(h) <= 40, f"{h} would wrap the demo link onto three lines"


def test_every_demo_platform_has_a_name_and_one_line_in_both_languages_and_nothing_that_could_be_markup():
    plats = DEMO["platforms"]
    assert len(plats) >= 10
    assert len({p["id"] for p in plats}) == len(plats)
    for p in plats:
        for field in ("name", "line"):
            for lang in ("en", "zh"):
                text = p[field][lang]
                assert text.strip() == text and 1 <= len(text) <= 120, (p["id"], field, lang)
                assert not re.search(r"[<>]", text)
        assert re.search(r"[\u4e00-\u9fff]", p["line"]["zh"]), f"{p['id']}: the Chinese line has no Chinese"
        assert not re.search(r"[\u4e00-\u9fff]", p["line"]["en"]), f"{p['id']}: the English line has Chinese in it"
        assert len(p["line"]["en"]) <= 60, f"{p['id']}: the English line would wrap the demo"
        assert p["line"]["en"].endswith((".", "!", "?")), f"{p['id']}: the English line is a sentence"


def test_the_first_thing_in_the_html_is_the_first_demo_entry_so_the_page_reads_the_same_without_script():
    first_host, first_platform = DEMO["hosts"][0], DEMO["platforms"][0]
    assert f'id="demo-host">{first_host}<' in HTML
    where = re.search(r'<p class="slip-where" id="demo-where">(.*?)</p>', HTML, re.S).group(1)
    assert first_platform["name"]["en"] in where and first_platform["line"]["en"] in where
    assert first_platform["name"]["zh"] in where and first_platform["line"]["zh"] in where


# ------------------------------------------------------------------ the Chinese handwriting font
def test_the_chinese_handwriting_face_is_the_first_choice_for_the_chinese_notes_and_is_really_shipped():
    assert re.search(r'--hand-zh:\s*"Iansui",', CSS), "the handwriting face for the Chinese side"
    assert re.search(r'@font-face \{ font-family: "Iansui"; src: url\("fonts/iansui-zh\.woff2"\) format\("woff2"\);', CSS)
    assert (DOCS / "fonts" / "LICENSE-iansui.txt").read_text(encoding="utf-8").count("SIL OPEN FONT LICENSE Version 1.1") == 1


def test_the_handwriting_font_has_a_glyph_for_every_character_the_chinese_side_uses():
    """If this fails you changed a Chinese sentence: run  python tools/subset_font.py --from <the unpacked @fontsource/iansui files>  (see its docstring)."""
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    sys.path.insert(0, str(ROOT / "tools"))
    import subset_font
    from fontTools.ttLib import TTFont
    have = set(TTFont(str(DOCS / "fonts" / "iansui-zh.woff2")).getBestCmap())
    missing = sorted(c for c in subset_font.characters_the_site_uses(DOCS) if ord(c) not in have)
    assert not missing, f"{len(missing)} characters have no glyph in docs/fonts/iansui-zh.woff2: {''.join(missing)}"


# ------------------------------------------------------------------ the pen arrows curl, and the letters are inked
def _cubic_path_points(d: str, steps: int = 24) -> list[tuple[float, float]]:
    """The points of an `M x y C ... C ...` path (absolute commands only), sampled along every curve."""
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", d)]
    assert d.lstrip().startswith("M") and set(re.findall(r"[A-Za-z]", d)) <= {"M", "C"}, f"only M and C are understood here: {d}"
    cur = (nums[0], nums[1])
    pts = [cur]
    rest = nums[2:]
    assert len(rest) % 6 == 0 and rest, d
    for i in range(0, len(rest), 6):
        (x1, y1), (x2, y2), (x3, y3) = (rest[i], rest[i + 1]), (rest[i + 2], rest[i + 3]), (rest[i + 4], rest[i + 5])
        for s in range(1, steps + 1):
            t = s / steps
            u = 1 - t
            pts.append((u**3 * cur[0] + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * x3,
                        u**3 * cur[1] + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * y3))
        cur = (x3, y3)
    return pts


def _crossings(pts: list[tuple[float, float]]) -> int:
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    n = 0
    for i in range(len(pts) - 1):
        for j in range(i + 2, len(pts) - 1):                 # neighbours share a point: they only "touch"
            a, b, c, d = pts[i], pts[i + 1], pts[j], pts[j + 1]
            if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
                n += 1
    return n


def test_the_crossing_counter_sees_a_loop_and_does_not_see_one_in_a_plain_curve():
    assert _crossings(_cubic_path_points("M0 0 C 10 0, 10 10, 0 10")) == 0
    assert _crossings(_cubic_path_points("M0 0 C 30 0, 30 10, 15 10 C 0 10, 0 -10, 30 0")) >= 1      # a figure with a crossing
    assert _crossings(_cubic_path_points("M56 5 C 47 2, 37 4, 32 11 C 28 17, 20 23, 10 35")) == 0       # the old, straight-ish shaft


def test_each_pen_arrow_has_a_loop_in_its_shaft_and_a_head_that_is_not_part_of_it():
    arrows = re.findall(r'<svg class="arrow"[^>]*>(.*?)</svg>', HTML, re.S)
    assert len(arrows) == 2
    for svg in arrows:
        shaft, head = re.findall(r'<path[^>]*\bd="([^"]+)"', svg)
        assert _crossings(_cubic_path_points(shaft)) == 1, f"the shaft should cross itself once: {shaft}"
        assert "C" not in head and head.count("L") == 2, f"the head is two straight strokes: {head}"


def test_a_shaft_stays_inside_its_box_so_the_loop_is_never_cut_off():
    for d in re.findall(r'<svg class="arrow"[^>]*><path[^>]*\bd="([^"]+)"', HTML):
        xs, ys = zip(*_cubic_path_points(d))
        assert 0 <= min(xs) and max(xs) <= 64 and 0 <= min(ys) and max(ys) <= 44, d


def test_the_ink_is_a_short_wipe_from_left_to_right_that_reduced_motion_turns_off():
    assert re.search(r"\.ink \{ animation: ink-in \.3s [^;]*both; \}", CSS)
    keyframes = re.search(r"@keyframes ink-in \{ from \{ ([^}]*) \} to \{ ([^}]*) \} \}", CSS)
    assert keyframes, "the wipe has no keyframes"
    start, end = keyframes.groups()
    assert re.search(r"clip-path: inset\([^)]* 100% [^)]*\)", start), "it starts with the whole letter covered from the right"
    assert re.search(r"clip-path: inset\(-20% -4% -20% -4%\)", end) and "opacity: 1" in end
    assert re.search(r"@media \(prefers-reduced-motion: reduce\) \{ \.ink \{ animation: none; \} \}", CSS)


def test_the_readmes_offer_no_winget_command_while_the_package_does_not_exist():
    """data/channels.json is where "is it real yet" is written; the site obeys it, and so must the READMEs (they once did not)."""
    channels = json.loads((DOCS / "data" / "channels.json").read_text(encoding="utf-8"))["channels"]
    winget = next(c for c in channels if c["id"] == "winget")
    offered = [name for name in ("README.md", "README.zh-Hant.md") if "winget install zien0709" in (ROOT / name).read_text(encoding="utf-8")]
    assert winget["status"] == "available" or not offered, offered
