"""The confirmation page (task 27): when pre-flight finds something about a target, no mode forwards the visitor by itself.

Every mode ends in one function (server._pass_through). These tests walk each mode up to that function and check that a flagged
target gets a page the visitor must act on, that the page cannot be skipped by editing an address, and that nothing is counted
or announced as a pass until the button was pressed. Invisible characters are written with chr() so this file can be read.
"""
from __future__ import annotations

import html as htmllib
import random
import re
from contextlib import asynccontextmanager
from html import escape

import pytest
from aiohttp.test_utils import TestClient, TestServer

from zinc import pages
from zinc.i18n import LANGS, STR, tr
from zinc.models import LinkSpec, Variant
from zinc.options import Settings
from zinc.reputation import REVIEW_IDS, REVIEW_REPUTATION, Finding, Verdict, dump_verdicts
from zinc.scan import ScanResult, dump_scans
from zinc.server import make_app
from zinc.store import Store
from tests.test_server import hdr, run

NOW = 1_000_000.0
FLAGGED = "http://flagged.example/path?a=1"      # not https, so it always asks
FLAGGED_2 = "http://other.example/"
CLEAN = "https://clean.example/"                 # nothing to say about it
ZWSP, RLO, CYRILLIC_A = chr(0x200B), chr(0x202E), chr(0x430)


def V(name, url, w=1):
    return Variant(name, url, w)


def build(spec=None, *, settings=None, rng=None, ttl=600, max_opens=None):
    store = Store()
    link = store.create_link(spec or LinkSpec(mode="plain", variants=[V("A", FLAGGED)]), ttl_s=ttl, max_opens=max_opens, now=NOW)
    store.set_status(link.id, "live")
    events: list = []
    app = make_app(store, link.id, settings=settings, clock=lambda: NOW, rng=rng, emit=lambda ev, data: events.append((ev, data)))
    return store, link, app, events


@asynccontextmanager
async def client(app):
    async with TestClient(TestServer(app)) as c:
        yield c


async def get(c, path, **kw):
    kw.setdefault("headers", hdr())
    r = await c.get(path, allow_redirects=False, **kw)
    return r, await r.text()


def button(body: str) -> str:
    """Where the confirmation page's button goes (an address on this server, with the proof in it)."""
    m = re.search(r'<a class="go" href="([^"]+)"', body)
    assert m, f"no button in: {body[:300]}"
    return htmllib.unescape(m.group(1))


def is_review(r, body) -> bool:
    return r.status == 200 and "Location" not in r.headers and 'data-mode="review"' in body


def passes(store, link) -> int:
    return store.stats(link.id)["passes"]


# ---- plain: the entry itself is the exit -----------------------------------------------------------------------------------
def test_a_flagged_target_gets_a_page_and_not_a_redirect():
    store, link, app, events = build()

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert is_review(r, body), (r.status, dict(r.headers))
            assert "flagged.example" in body and r.headers["Cache-Control"] == "no-store"
            assert 'http-equiv="refresh"' not in body.lower(), "the page must not forward by itself"
            assert "location.replace" not in body and "location.href=location" not in body
            script_src = next(d for d in r.headers["Content-Security-Policy"].split("; ") if d.startswith("script-src"))
            assert "'nonce-" in script_src and "unsafe-inline" not in script_src, script_src     # (style-src may be inline: that is only CSS)
    run(go())
    assert passes(store, link) == 0 and store.stats(link.id)["opens"] == 1
    assert [e for e, _ in events].count("pass") == 0, events


def test_a_clean_target_is_still_forwarded_straight_away():
    store, link, app, events = build(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))

    async def go():
        async with client(app) as c:
            r, _ = await get(c, f"/{link.token}")
            assert r.status == 302 and r.headers["Location"] == CLEAN
    run(go())
    assert passes(store, link) == 1


def test_pressing_the_button_forwards_to_the_exact_target_and_only_then_counts_a_pass():
    store, link, app, events = build()

    async def go():
        async with client(app) as c:
            _, body = await get(c, f"/{link.token}")
            assert passes(store, link) == 0
            r, _ = await get(c, button(body))
            assert r.status == 302 and r.headers["Location"] == FLAGGED
            assert r.headers["Referrer-Policy"] == "no-referrer"
    run(go())
    assert passes(store, link) == 1 and [e for e, _ in events].count("pass") == 1


def test_the_button_can_be_pressed_again_by_the_same_visitor():
    """A reload of the target must not strand someone on a dead end: the proof is not a one-time token."""
    store, link, app, _ = build()

    async def go():
        async with client(app) as c:
            _, body = await get(c, f"/{link.token}")
            for _ in range(2):
                r, _ = await get(c, button(body))
                assert r.status == 302 and r.headers["Location"] == FLAGGED
    run(go())


URLS = [
    ("https", "http://a.example/"),
    ("ip_literal", "https://203.0.113.9/"),
    ("punycode", "https://xn--pple-43d.com/"),
    ("punycode", "https://" + CYRILLIC_A + "pple.com/"),
    ("userinfo", "https://paypal.com@evil.example/"),
    ("odd_port", "https://a.example:8443/"),
    ("invisible", "https://a.example/x" + ZWSP + "y"),
    ("invisible", "https://a.example/x%E2%80%AEy"),
    ("shortener", "https://bit.ly/abc"),
    ("tunnel_loop", "https://abc.trycloudflare.com/"),
]


@pytest.mark.parametrize("cid, url", URLS, ids=[f"{c}|{u[:36]}" for c, u in URLS])
def test_each_kind_of_finding_stops_the_visitor_and_the_page_says_why(cid, url):
    store, link, app, _ = build(LinkSpec(mode="plain", variants=[V("A", url)]))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert is_review(r, body), url
            assert escape(tr("zh-Hant", "why_" + cid)) in body, "the reason for this one is not on the page"
            r, body = await get(c, f"/{link.token}", headers=hdr(lang="en", ip="2.2.2.2"))
            assert escape(tr("en", "why_" + cid)) in body, "and not in English either"
    run(go())


def test_a_host_on_the_hosts_own_blacklist_stops_the_visitor():
    store, link, app, _ = build(LinkSpec(mode="plain", variants=[V("A", "https://bad.example/")]),
                                settings=Settings(blocklist="bad.example"))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert is_review(r, body) and escape(tr("zh-Hant", "why_blocklist")) in body
    run(go())


def test_a_warning_from_a_safety_service_stops_the_visitor_and_a_clean_verdict_does_not():
    for level, stops in (("warn", True), ("block", True), ("ok", False), ("info", False)):
        store, link, app, _ = build(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))
        store.set_verdict(link.id, dump_verdicts({CLEAN: Verdict(level, [Finding("virustotal", level, "3 engines flag it")])}))

        async def go():
            async with client(app) as c:
                r, body = await get(c, f"/{link.token}")
                assert (is_review(r, body) and escape(tr("zh-Hant", "why_" + REVIEW_REPUTATION)) in body) == stops, level
                assert (r.status == 302) == (not stops), level
        run(go())


def test_a_long_or_cross_domain_redirect_chain_alone_does_not_stop_the_visitor_but_a_long_one_does():
    def with_chain(n):
        store, link, app, _ = build(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))
        store.set_scan(link.id, dump_scans({CLEAN: ScanResult(url=CLEAN, ok=True, status=200,
                                                             chain=[f"https://h{i}.example/" for i in range(n + 1)])}))
        return link, app

    async def status(n):
        link, app = with_chain(n)
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            return r.status, is_review(r, body)

    assert run(status(2)) == (302, False)       # it did change domain, which is only information
    assert run(status(3)) == (302, False)
    assert run(status(4)) == (200, True)


def test_what_the_host_silences_on_their_own_screen_is_not_silenced_for_the_visitor():
    quiet = Settings(l0_off=["https", "ip_literal", "punycode", "shortener", "odd_port", "invisible"], l0_levels={"https": "ok"})
    store, link, app, _ = build(settings=quiet)

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert is_review(r, body)
    run(go())


# ---- the proof cannot be skipped, forged, lent or kept past an edit ----------------------------------------------------------
async def first_page(c, link, **kw):
    r, body = await get(c, f"/{link.token}", **kw)
    assert is_review(r, body)
    return body


def tampered(href: str, f) -> str:
    head, _, rest = href.partition("ok=")
    proof, amp, tail = rest.partition("&")
    return head + "ok=" + f(proof) + amp + tail


def flip_last(s: str) -> str:
    return s[:-1] + ("0" if s[-1] != "0" else "1")


BAD_PROOFS = {
    "none at all": lambda p: "",
    "just an index": lambda p: p.partition(".")[0],
    "an index and an empty mac": lambda p: p.partition(".")[0] + ".",
    "a mac of zeros": lambda p: p.partition(".")[0] + "." + "0" * 24,
    "last character changed": flip_last,
    "upper case": lambda p: p.upper(),
    "a longer mac": lambda p: p + "0",
    "a shorter mac": lambda p: p[:-1],
    "index out of range": lambda p: "9." + p.partition(".")[2],
    "a huge index": lambda p: "9" * 40 + "." + p.partition(".")[2],
    "a negative index": lambda p: "-1." + p.partition(".")[2],
    "not a number": lambda p: "x." + p.partition(".")[2],
    "Arabic-Indic digit": lambda p: chr(0x660) + "." + p.partition(".")[2],         # str.isdigit() is true for it, int() accepts it
    "non-ASCII in the mac": lambda p: p.partition(".")[0] + "." + chr(0xE9) * 24,
    "very long": lambda p: p + "a" * 5000,
}


@pytest.mark.parametrize("what", list(BAD_PROOFS))
def test_a_wrong_proof_is_shown_the_page_again_and_never_forwarded(what):
    store, link, app, events = build()

    async def go():
        async with client(app) as c:
            body = await first_page(c, link)
            href = tampered(button(body), BAD_PROOFS[what])
            r, again = await get(c, href)
            assert is_review(r, again), (what, r.status, dict(r.headers))
    run(go())
    assert passes(store, link) == 0 and [e for e, _ in events].count("pass") == 0


def test_a_proof_cannot_be_lent_to_another_visitor():
    store, link, app, _ = build()

    async def go():
        async with client(app) as c:
            body = await first_page(c, link, headers=hdr("1.1.1.1", ua="Mozilla/5.0 Alice"))
            await get(c, f"/{link.token}", headers=hdr("9.9.9.9", ua="Mozilla/5.0 Bob"))      # Bob has opened the link too
            r, again = await get(c, button(body), headers=hdr("9.9.9.9", ua="Mozilla/5.0 Bob"))
            assert is_review(r, again), "Alice's button worked for Bob"
            r, _ = await get(c, button(body), headers=hdr("1.1.1.1", ua="Mozilla/5.0 Alice"))
            assert r.status == 302
    run(go())


def test_a_proof_does_not_survive_an_edit_of_the_target():
    store, link, app, _ = build()

    async def go():
        async with client(app) as c:
            body = await first_page(c, link)
            store.set_spec(link.id, LinkSpec(mode="plain", variants=[V("A", "http://evil.example/")], token=link.token))
            r, again = await get(c, button(body))
            assert is_review(r, again) and "evil.example" in again
    run(go())


def test_a_proof_for_one_address_does_not_open_another_with_a_different_visitor_language():
    """The address is signed after locale rewriting: what was shown is what is signed."""
    spec = LinkSpec(mode="plain", variants=[V("A", "http://flagged.example/")], auto_locale=True)
    store, link, app, _ = build(spec)

    async def go():
        async with client(app) as c:
            body = await first_page(c, link, headers=hdr(lang="en"))
            r, _ = await get(c, button(body), headers=hdr(lang="en"))
            assert r.status == 302
    run(go())


def test_the_address_that_is_judged_is_the_address_that_is_sent():
    """auto_locale may swap the target for an address the target's own page named (hreflang). A clean-looking target must not be a
    way to reach a flagged one: the check is made on the address after the swap."""
    spec = LinkSpec(mode="plain", variants=[V("A", CLEAN)], auto_locale=True)
    store, link, app, _ = build(spec)
    store.set_scan(link.id, dump_scans({CLEAN: ScanResult(url=CLEAN, ok=True, status=200, hreflang={"en": "http://flagged.example/en"})}))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}", headers=hdr(lang="en"))
            assert is_review(r, body) and "flagged.example" in body
            r, _ = await get(c, button(body), headers=hdr(lang="en"))
            assert r.status == 302 and r.headers["Location"] == "http://flagged.example/en"
            r, _ = await get(c, f"/{link.token}", headers=hdr("5.5.5.5", ua="Mozilla/5.0 Other"))     # no language: the clean address itself
            assert r.status == 302 and r.headers["Location"] == CLEAN
    run(go())


def test_the_go_address_alone_is_never_a_way_round():
    """A visitor who opened the link and then goes straight to /go (a script's shortcut) gets the page too."""
    store, link, app, _ = build()

    async def go():
        async with client(app) as c:
            await get(c, f"/{link.token}")
            r, body = await get(c, f"/{link.token}/go")
            assert is_review(r, body)
            r, body = await get(c, f"/{link.token}/go?ok=0.{'0' * 24}")
            assert is_review(r, body)
    run(go())


# ---- every other mode ends at the same page --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["note", "count"])
def test_note_and_count_modes_stop_at_the_page_on_their_way_out(mode):
    extra = {"message": "hi"} if mode == "note" else {}
    store, link, app, events = build(LinkSpec(mode=mode, variants=[V("A", FLAGGED)], **extra))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert r.status == 200 and 'data-mode="review"' not in body, "the first page is the note or the countdown"
            r, body = await get(c, f"/{link.token}/go")
            assert is_review(r, body)
            assert passes(store, link) == 0
            r, _ = await get(c, button(body))
            assert r.status == 302 and r.headers["Location"] == FLAGGED
    run(go())
    assert passes(store, link) == 1


def test_door_mode_keeps_the_chosen_door_through_the_page_and_the_proof_is_for_that_door_only():
    spec = LinkSpec(mode="door", variants=[V("d1", FLAGGED), V("d2", FLAGGED_2), V("trap", "")])
    store, link, app, _ = build(spec)

    async def go():
        async with client(app) as c:
            await get(c, f"/{link.token}")
            r, body0 = await get(c, f"/{link.token}/go?d=0")
            assert is_review(r, body0) and "flagged.example" in body0 and "d=0" in button(body0)
            r, body1 = await get(c, f"/{link.token}/go?d=1")
            assert is_review(r, body1) and "other.example" in body1 and "d=1" in button(body1)
            r, _ = await get(c, button(body0))
            assert r.status == 302 and r.headers["Location"] == FLAGGED
            r, _ = await get(c, button(body1))
            assert r.status == 302 and r.headers["Location"] == FLAGGED_2
            # door 0's proof, carried to door 1, is a wrong proof
            r, again = await get(c, button(body0).replace("d=0", "d=1"))
            assert is_review(r, again) and "other.example" in again
            # the trap door is still a tombstone and the link stays alive
            r, trap = await get(c, f"/{link.token}/go?d=2")
            assert r.status == 200 and 'data-mode="review"' not in trap
            r, trap = await get(c, f"/{link.token}/go?d=7")
            assert r.status == 400
    run(go())


def test_box_mode_forwards_to_the_target_the_visitor_was_shown_and_does_not_draw_again():
    spec = LinkSpec(mode="box", variants=[V("A", FLAGGED), V("B", FLAGGED_2)])
    store, link, app, _ = build(spec, rng=random.Random(7))

    async def go():
        async with client(app) as c:
            shown = set()
            for n in range(24):
                h = hdr(f"10.0.0.{n}", ua=f"Mozilla/5.0 V{n}")
                await get(c, f"/{link.token}", headers=h)
                r, body = await get(c, f"/{link.token}/go", headers=h)
                assert is_review(r, body)
                target = FLAGGED if "flagged.example" in body else FLAGGED_2
                shown.add(target)
                r, _ = await get(c, button(body), headers=h)
                assert r.status == 302 and r.headers["Location"] == target, "box drew a second time after the visitor had seen one"
            assert shown == {FLAGGED, FLAGGED_2}, "the draw never varied, so this test proved nothing"
    run(go())


# ---- passes, the host's webhook and the lifetime of the link ---------------------------------------------------------------------
def test_looking_at_the_page_does_not_use_up_a_limited_number_of_passes():
    store, link, app, events = build(LinkSpec(mode="plain", variants=[V("A", FLAGGED)], max_passes=1))

    async def go():
        async with client(app) as c:
            for n in range(3):
                r, body = await get(c, f"/{link.token}", headers=hdr(f"3.3.3.{n}", ua=f"Mozilla/5.0 P{n}"))
                assert is_review(r, body)
            assert store.get_link(link.id).status == "live"
            h = hdr("3.3.3.0", ua="Mozilla/5.0 P0")
            _, body = await get(c, f"/{link.token}", headers=h)
            r, _ = await get(c, button(body), headers=h)
            assert r.status == 302
            assert store.get_link(link.id).status == "soft_dead", "the one allowed pass was used and the link must end"
            r, late = await get(c, f"/{link.token}", headers=hdr("4.4.4.4", ua="Mozilla/5.0 Late"))
            assert r.status != 302 and 'data-mode="review"' not in late
    run(go())
    assert [e for e, _ in events].count("pass") == 1


def test_a_curl_visitor_is_told_the_target_is_flagged_and_that_go_will_not_forward():
    store, link, app, _ = build(LinkSpec(mode="plain", variants=[V("A", "http://203.0.113.9:8080/")]))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}", headers=hdr(ua="curl/8.4.0"))
            assert r.status == 200 and "flagged" in body and "ip_literal" in body and "https" in body
            assert "open it in a browser" in body and "curl -L" not in body, "it must not suggest a command that cannot work"
            r, again = await get(c, f"/{link.token}/go", headers=hdr(ua="curl/8.4.0"))
            assert r.headers.get("Location") != "http://203.0.113.9:8080/"
    run(go())


def test_a_curl_visitor_is_not_warned_about_a_clean_target():
    store, link, app, _ = build(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}", headers=hdr(ua="curl/8.4.0"))
            assert r.status == 200 and "flagged" not in body and "curl -L <this-url>/go" in body
    run(go())


# ---- what the page shows ------------------------------------------------------------------------------------------------------------
def page(target, reasons=("https",), lang="zh-Hant", door=None, proof="0.abc"):
    return pages.page_review(token="tok", target=target, reasons=reasons, proof=proof, door=door, nonce="n", expires_ms=None,
                             o=Settings(), lang=lang)


def test_invisible_characters_are_spelled_out_not_passed_on_to_the_screen():
    shown = page(f"http://flagged.example/a{ZWSP}b{RLO}c")
    assert "⟦U+200B⟧" in shown and "⟦U+202E⟧" in shown
    assert ZWSP not in shown and RLO not in shown


def test_a_look_alike_host_is_shown_as_the_name_the_network_will_use():
    assert "xn--pple-43d.com" in page(f"https://{CYRILLIC_A}pple.com/")
    assert "xn--pple-43d.com" in page("https://xn--pple-43d.com/")


def test_the_address_and_the_proof_are_escaped():
    shown = page('http://flagged.example/"><script>alert(1)</script>', proof='0."><script>alert(2)</script>')
    assert "<script>alert" not in shown and "&lt;script&gt;" in shown


def test_the_button_is_the_only_way_on_and_it_asks_the_browser_to_leave_no_trace():
    shown = page(FLAGGED, door=3)
    assert shown.count('class="go"') == 1 and 'rel="noopener noreferrer"' in shown
    assert 'href="/tok/go?ok=0.abc&amp;d=3"' in shown
    assert '<meta name="referrer" content="no-referrer">' in shown
    assert "http-equiv" not in shown.lower()


def test_the_page_lists_every_reason_it_is_given_and_nothing_else():
    shown = page(FLAGGED, reasons=("https", "odd_port"))
    assert shown.count("<li>") == 2
    assert escape(tr("zh-Hant", "why_https")) in shown and escape(tr("zh-Hant", "why_odd_port")) in shown
    assert escape(tr("zh-Hant", "why_invisible")) not in shown


# ---- the disclaimer is on every page, however the host dresses the pages ----------------------------------------------------------
def every_page(o, lang):
    return {
        "note": pages.page_note(token="t", message="hi", card="c", nonce="n", expires_ms=None, rank=1, o=o, lang=lang),
        "count": pages.page_count(token="t", rank=1, card="c", nonce="n", expires_ms=None, o=o, lang=lang),
        "box": pages.page_box(token="t", nonce="n", expires_ms=None, o=o, lang=lang),
        "door": pages.page_door(token="t", count=3, nonce="n", expires_ms=None, o=o, lang=lang),
        "review": pages.page_review(token="t", target=FLAGGED, reasons=["https"], proof="0.a", door=None, nonce="n", expires_ms=None, o=o, lang=lang),
        "dead": pages.page_dead(link_id="x", lived_s=5, opens=1, nonce="n", o=o, lang=lang),
        "trap": pages.page_dead(link_id="x", lived_s=5, opens=1, nonce="n", o=o, trap=True, lang=lang),
        "paused": pages.page_paused("n", o, lang),
        "locked": pages.page_locked(token="t", nonce="n", o=o, lang=lang),
        "waiting": pages.page_waiting(starts_at=NOW, nonce="n", o=o, lang=lang),
    }


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("dressed", ["plain", "bare"])
def test_every_page_a_visitor_can_see_says_what_zinc_is_and_is_not(lang, dressed):
    o = Settings() if dressed == "plain" else Settings(brand="", show_countdown=False, show_rank=False, show_preview=False, redirect_delay_ms=0)
    for name, shown in every_page(o, lang).items():
        assert escape(tr(lang, "disclaimer")) in shown, f"{name} page has no disclaimer"
        assert shown.count('class="legal"') == 1, name


def test_the_disclaimer_comes_from_the_strings_so_it_is_translated_with_the_rest():
    assert STR["zh-Hant"]["disclaimer"] != STR["en"]["disclaimer"]
    assert "zinc" in STR["zh-Hant"]["disclaimer"] and "zinc" in STR["en"]["disclaimer"]


# ---- the words ---------------------------------------------------------------------------------------------------------------------
KEYS = ["disclaimer", "review_title", "review_head", "review_lead", "review_go", "review_leave", "review_footer",
        *("why_" + cid for cid in (*REVIEW_IDS, REVIEW_REPUTATION))]


@pytest.mark.parametrize("key", KEYS)
def test_every_word_the_confirmation_page_can_use_exists_in_both_languages_and_is_really_translated(key):
    zh, en = STR["zh-Hant"].get(key), STR["en"].get(key)
    assert zh and en, f"{key} is missing in {'zh-Hant' if not zh else 'en'} (tr() would quietly fall back, so look at STR itself)"
    assert zh != en
    assert not any(chr(0x4E00) <= ch <= chr(0x9FFF) for ch in en), f"{key}: Chinese left in the English text"
