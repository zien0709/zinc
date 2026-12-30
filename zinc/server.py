"""Per-link origin server. One instance per tunnel; it only ever listens on 127.0.0.1.

Every request reads the *effective* settings for its link (global settings + the link's own
overrides), so a change in the settings screen applies to the next visitor without a restart.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import random
import re
import secrets
import time
from collections import deque
from typing import Callable, Optional, Sequence

from aiohttp import web

from . import pages
from .geo import Resolver, client_ip, header_resolver, resolve_geo
from .i18n import pick_lang
from .lifecycle import effective_state
from .locale import finalize_url, parse_accept_language
from .options import Settings
from .resolver import detect_device, pick_random, pick_sticky, select_group, visitor_id
from .reputation import load_verdicts, review_reasons
from .scan import load_scans
from .secret import check_password
from .store import Link, Store
from .urlutil import append_params, quote_token

# Typed keys for the things other modules reach into (aiohttp warns about plain-string keys).
UNLOCKED: "web.AppKey[set]" = web.AppKey("unlocked", set)
ATTEMPTS: "web.AppKey[dict]" = web.AppKey("unlock_attempts", dict)

PASS_COOKIE = "zinc_pass"                     # what a browser that typed the password gets back; a session cookie, this link only

_TEXT_UA = re.compile(r"^(curl|wget|httpie)/", re.I)
Emit = Callable[[str, dict], None]


def make_app(store: Store, link_id: str, *, settings: Optional[Settings] = None,
             clock: Callable[[], float] = time.time,
             geo_chain: Sequence[Resolver] = (header_resolver,),
             rng: Optional[random.Random] = None, emit: Optional[Emit] = None) -> web.Application:
    base = settings if settings is not None else Settings()
    unlocked: set[str] = set()                    # "who|cookie" of those who entered the password (in memory: dies with the process)
    attempts: dict[str, deque] = {}               # address -> recent password attempt times
    link_attempts: deque = deque()                # all visitors together: caps distributed guessing

    def tell(event: str, link: Link, geo, **extra) -> None:
        if emit:
            emit(event, {"link_id": link.id, "label": link.spec.label, "mode": link.spec.mode,
                         "country": geo.country if geo else None, **extra})

    def decoy(o: Settings) -> web.Response:
        return web.Response(status=404, text=o.decoy_text)

    def secure(resp: web.Response, nonce: str = "", referrer: str = "no-referrer", connect: bool = False) -> web.Response:
        script = f"script-src 'nonce-{nonce}'" if nonce else "script-src 'none'"
        conn = "connect-src 'self'; " if connect else ""
        resp.headers["Content-Security-Policy"] = (
            f"default-src 'none'; style-src 'unsafe-inline'; {script}; {conn}img-src https: http: data:; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        resp.headers["Referrer-Policy"] = referrer
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if base.crawler_policy == "deny":
            resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return resp

    def html(body: str, nonce: str = "", status: int = 200, connect: bool = False, **headers) -> web.Response:
        resp = web.Response(text=body, status=status, content_type="text/html")
        resp.headers.update(headers)
        return secure(resp, nonce, connect=connect)

    def ctx(request: web.Request, link: Link, o: Settings):
        ua = request.headers.get("User-Agent", "")
        ip = client_ip(request.headers, request.remote or "")
        geo = resolve_geo(request.headers, ip, geo_chain)
        key_ip, key_ua = ("" if o.unique_by == "ua" else ip), ("" if o.unique_by == "ip" else ua)
        return ua, geo, visitor_id(link.salt, key_ip, key_ua)

    def address(request: web.Request) -> str:
        return client_ip(request.headers, request.remote or "")

    def person(request: web.Request, link: Link) -> str:
        """This address with this browser, whatever `unique_by` counts as one visitor. Whatever lets somebody through goes by
        this, not by the statistics' idea of a visitor."""
        return visitor_id(link.salt, address(request), request.headers.get("User-Agent", ""))

    def let_in(request: web.Request, link: Link) -> bool:
        """No password, or this very browser typed it: two phones alike on one Wi-Fi look the same, only the cookie differs."""
        return not link.spec.pw_hash or f"{person(request, link)}|{request.cookies.get(PASS_COOKIE, '')}" in unlocked

    def position(text: str, count: int) -> Optional[int]:
        """A place in the target list written in an address, or None. ("²".isdigit() is true and int() refuses it.)"""
        if text.isascii() and text.isdigit() and len(text) <= 9 and int(text) < count:
            return int(text)
        return None

    def lang_tags(request: web.Request) -> list[str]:
        return parse_accept_language(request.headers.get("Accept-Language", ""))

    def lang_of(request: web.Request) -> Optional[str]:
        tags = lang_tags(request)
        return tags[0][:12] if tags else None

    def page_lang(request: web.Request, o: Settings) -> str:
        return pick_lang(o.language, request.headers.get("Accept-Language", ""))

    def is_bot(o: Settings, ua: str) -> bool:
        return bool(re.search(o.bot_regex, ua[:300], re.I))

    def group_for(request: web.Request, link: Link, o: Settings, geo, ua: str):
        return select_group(link.spec, geo, lang_tags=lang_tags(request), device=detect_device(ua), order=o.rule_order)

    def passes_used_up(link: Link) -> bool:
        return bool(link.spec.max_passes) and store.count_hits(link.id, "pass") >= link.spec.max_passes

    def proof_for(link: Link, who: str, idx: int, final: str) -> str:
        """What the confirmation page's button carries: this visitor (see person), this position in the target list and this exact address,
        signed with the link's own secret salt. A hand-edited /go address, one carried over to another visitor, and one that
        outlived an edit of the target all fail the check and are shown the page again."""
        mac = hmac.new(link.salt.encode(), f"review|{who}|{idx}|{final}".encode(), hashlib.sha256).hexdigest()[:24]
        return f"{idx}.{mac}"

    def kill_softly(link: Link, now: float, o: Settings, geo, reason: str) -> None:
        """Lazy soft death: the first request to notice flips the state (and tells the host exactly once)."""
        if link.status in ("starting", "live", "paused"):
            store.set_status(link.id, "soft_dead", grace_until=now + o.grace_s)
            tell("dead", link, geo, reason=reason)

    def dead_response(link: Link, now: float, nonce: str, o: Settings, lang: str, geo=None) -> web.Response:
        expired = link.expires_at is not None and now >= link.expires_at
        # Real expiry or a used-up pass limit kills the link. A full link (max_opens) still lets admitted visitors finish.
        if expired:
            kill_softly(link, now, o, geo, "expired")
        elif passes_used_up(link):
            kill_softly(link, now, o, geo, "passes")
        if o.tombstone_status == "404":
            return decoy(o)                      # "pretend there was never anything here" (trap doors never come here)
        died = link.expires_at if expired else now
        return html(pages.page_dead(link_id=link.id, lived_s=max(0.0, min(now, died or now) - link.created_at),
                                    opens=store.count_opens(link.id), nonce=nonce, o=o, lang=lang),
                    nonce, status=410)

    def loaded(request: web.Request):
        link = store.get_link(link_id)
        if link is None or request.match_info.get("token") != link.token:
            return None, base
        return link, base.for_link(link.spec.options)

    async def root(request: web.Request) -> web.Response:
        return decoy(base)

    async def robots(request: web.Request) -> web.Response:
        """Without this file the answer is a 404, and RFC 9309 reads a 404 as "everything may be crawled"."""
        if base.crawler_policy != "deny":
            return decoy(base)
        return secure(web.Response(text="User-agent: *\nDisallow: /\n", content_type="text/plain"))

    async def entry(request: web.Request) -> web.Response:
        link, o = loaded(request)
        if link is None:
            return decoy(o)
        now, nonce = clock(), secrets.token_urlsafe(12)
        ua, geo, vid = ctx(request, link, o)
        lang, spec = page_lang(request, o), link.spec
        if request.method == "HEAD" or is_bot(o, ua):
            if request.method != "HEAD" and o.count_bots:
                store.add_hit(link.id, "bot", vid, now=now)
            return decoy(o) if o.bot_response == "404" else html(pages.page_bot(lang))
        admitted = store.has_hit(link.id, vid, "open")
        state = effective_state(link, now, store.count_opens(link.id), admitted)
        if state == "dead" or passes_used_up(link):
            return dead_response(link, now, nonce, o, lang, geo)
        if state == "paused":
            return html(pages.page_paused(nonce, o, lang), nonce, status=503)
        if spec.starts_at and now < spec.starts_at:           # not counted: nobody has seen the link yet
            return html(pages.page_waiting(starts_at=spec.starts_at, nonce=nonce, o=o, lang=lang), nonce, status=503,
                        **{"Retry-After": str(max(1, int(spec.starts_at - now)))})
        if not let_in(request, link):                         # nothing about the target is revealed before this
            if o.curl_mode and _TEXT_UA.match(ua):
                return secure(web.Response(text=pages.text_curl("", None, locked=True), content_type="text/plain"))
            return html(pages.page_locked(token=link.token, nonce=nonce, o=o, lang=lang), nonce, connect=True)

        _, variants = group_for(request, link, o, geo, ua)
        sticky = pick_sticky(variants, vid, link.salt)
        store.add_hit(link.id, "open", vid, geo.country, geo.continent, lang_of(request), now=now)
        if not admitted:
            tell("open", link, geo)

        if o.curl_mode and (_TEXT_UA.match(ua) or request.query.get("raw") == "1"):
            target = sticky.url if spec.mode in ("plain", "note", "count") else "(a surprise)"
            left = None if link.expires_at is None else int(link.expires_at - now)
            flagged = [cid for cid, _ in review_reasons(sticky.url, load_scans(link.scan).get(sticky.url), o.blocklist,
                                                        load_verdicts(link.verdict).get(sticky.url))] \
                if spec.mode in ("plain", "note", "count") else []
            return secure(web.Response(text=pages.text_curl(target, left, flagged=flagged), content_type="text/plain"))

        if spec.mode == "plain":
            return await _pass_through(request, link, o, vid, geo, now, ua)

        rank = store.visitor_rank(link.id, vid)
        expires_ms = None if link.expires_at is None else int(link.expires_at * 1000)
        card = ""
        if o.show_preview and spec.mode in ("note", "count"):
            card = pages.preview_card(load_scans(link.scan).get(sticky.url), sticky.url, spec.auto_locale,
                                      load_verdicts(link.verdict).get(sticky.url), lang)
        if spec.mode == "note":
            body = pages.page_note(token=link.token, message=spec.message, card=card, nonce=nonce,
                                   expires_ms=expires_ms, rank=rank, o=o, lang=lang)
        elif spec.mode == "count":
            body = pages.page_count(token=link.token, rank=rank, card=card, nonce=nonce,
                                    expires_ms=expires_ms, o=o, lang=lang)
        elif spec.mode == "box":
            body = pages.page_box(token=link.token, nonce=nonce, expires_ms=expires_ms, o=o, lang=lang)
        else:  # door
            body = pages.page_door(token=link.token, count=len(variants), nonce=nonce,
                                   expires_ms=expires_ms, o=o, lang=lang)
        return html(body, nonce)

    async def _pass_through(request, link: Link, o: Settings, vid: str, geo, now: float, ua: str, *,
                            door: Optional[int] = None) -> web.Response:
        """The only place that sends a visitor to a target. When pre-flight found something about that target (review_reasons),
        it answers with the confirmation page instead, once per visitor and target: no mode, no setting and no hand-made address
        skips it, and nothing is counted as a pass until the visitor has pressed the button."""
        _, variants = group_for(request, link, o, geo, ua)
        scans, verdicts = load_scans(link.scan), load_verdicts(link.verdict)

        def final_of(v) -> str:
            final, _why = finalize_url(v.url, auto_locale=link.spec.auto_locale,
                                       accept_language=request.headers.get("Accept-Language", ""),
                                       country=geo.country, scans=scans)
            return append_params(final, o.utm)

        said = request.query.get("ok", "")
        at = position(said.partition(".")[0], len(variants))
        who = person(request, link)
        confirmed = (at is not None and said.isascii() and bool(variants[at].url) and door in (None, at)
                     and hmac.compare_digest(said, proof_for(link, who, at, final_of(variants[at]))))
        if confirmed:
            idx = at                                # the visitor was shown exactly this target: do not draw again (box mode)
        elif door is not None:
            idx = door
        else:
            chosen = pick_random(variants, rng) if link.spec.mode == "box" else pick_sticky(variants, vid, link.salt)
            idx = next(i for i, v in enumerate(variants) if v is chosen)
        variant = variants[idx]
        final = final_of(variant)
        why = review_reasons(final, scans.get(variant.url), o.blocklist, verdicts.get(variant.url))
        if why and not confirmed:
            nonce = secrets.token_urlsafe(12)
            expires_ms = None if link.expires_at is None else int(link.expires_at * 1000)
            return html(pages.page_review(token=link.token, target=final, reasons=[cid for cid, _ in why],
                                          proof=proof_for(link, who, idx, final), door=door, nonce=nonce,
                                          expires_ms=expires_ms, o=o, lang=page_lang(request, o)), nonce)
        store.add_hit(link.id, "pass", vid, geo.country, geo.continent, lang_of(request),
                      variant.name, now=now)
        tell("pass", link, geo, variant=variant.name)
        if passes_used_up(link):                      # that was the last allowed pass: the link dies for everyone else
            kill_softly(link, now, o, geo, "passes")
        return secure(web.Response(status=int(o.redirect_status), headers={"Location": final}),
                      referrer=o.referrer_policy)

    async def go(request: web.Request) -> web.Response:
        link, o = loaded(request)
        if link is None:
            return decoy(o)
        now, nonce = clock(), secrets.token_urlsafe(12)
        ua, geo, vid = ctx(request, link, o)
        lang = page_lang(request, o)
        if is_bot(o, ua) or request.method == "HEAD":
            return decoy(o) if o.bot_response == "404" else html(pages.page_bot(lang))
        if not store.has_hit(link.id, vid, "open") or not let_in(request, link):   # skipping a gate must not count as a pass
            return secure(web.Response(status=302, headers={"Location": f"/{quote_token(link.token)}"}))
        if effective_state(link, now, store.count_opens(link.id), admitted=True) != "live" or passes_used_up(link):
            return dead_response(link, now, nonce, o, lang, geo)
        door = None
        if link.spec.mode == "door":
            _, variants = group_for(request, link, o, geo, ua)
            raw = request.query.get("d", "")
            door = position(raw, len(variants))
            if door is None:
                return secure(web.Response(status=400, text="bad door\n"))
            if variants[door].url == "":      # trap door: a tombstone, the link itself stays alive
                return html(pages.page_dead(link_id=link.id, lived_s=now - link.created_at,
                                            opens=store.count_opens(link.id), nonce=nonce, o=o, trap=True, lang=lang),
                            nonce)
        return await _pass_through(request, link, o, vid, geo, now, ua, door=door)

    async def unlock(request: web.Request) -> web.Response:
        link, o = loaded(request)
        if link is None or not link.spec.pw_hash:
            return decoy(o)
        now = clock()
        ua, geo, vid = ctx(request, link, o)
        if is_bot(o, ua):
            return decoy(o)
        if effective_state(link, now, store.count_opens(link.id), admitted=True) == "dead":
            return secure(web.json_response({"ok": False}, status=410))
        who = visitor_id(link.salt, address(request), "")   # by address alone: a new browser name is not a new guesser

        def budget(at: float) -> tuple[deque, bool]:
            mine = attempts.get(who) or deque()             # not stored yet: refused requests must not grow the table
            for q in (mine, link_attempts):
                while q and at - q[0] >= 60:
                    q.popleft()
            return mine, len(mine) >= o.unlock_tries or len(link_attempts) >= max(30, o.unlock_tries * 10)

        refused = web.json_response({"ok": False}, status=429)
        if budget(now)[1]:                                  # already spent: do not even read what was sent
            return secure(refused)
        try:
            data = await request.json()
            pw = data.get("p") if isinstance(data, dict) else None
        except ValueError:
            pw = None
        if not isinstance(pw, str) or len(pw) > 200:
            return secure(web.json_response({"ok": False}, status=400))
        # Asked again: others may have guessed while this body was arriving. Nothing may be awaited from here to the append.
        now = clock()
        mine, spent = budget(now)
        if spent:
            return secure(refused)
        mine.append(now)
        link_attempts.append(now)
        attempts[who] = mine
        if len(attempts) > 1000:                       # only guessers that were let through get here, so this stays small
            for k in [k for k, q in attempts.items() if not q or now - q[-1] >= 60]:
                del attempts[k]
        ok = await asyncio.get_running_loop().run_in_executor(None, check_password, pw, link.spec.pw_hash)
        if not ok:
            return secure(web.json_response({"ok": False}, status=401))
        ticket = secrets.token_urlsafe(16)
        unlocked.add(f"{person(request, link)}|{ticket}")
        mine.clear()
        resp = web.json_response({"ok": True})
        resp.set_cookie(PASS_COOKIE, ticket, path="/", httponly=True, samesite="Lax",
                        secure=request.headers.get("X-Forwarded-Proto") == "https")
        return secure(resp)

    app = web.Application()
    app[UNLOCKED] = unlocked
    app[ATTEMPTS] = attempts                          # exposed for tests: it must never grow with refused requests
    app.router.add_get("/", root)
    app.router.add_get("/robots.txt", robots)          # before /{token}, which would otherwise take it for a (wrong) token
    app.router.add_get("/{token}", entry)
    app.router.add_get("/{token}/go", go)
    app.router.add_post("/{token}/unlock", unlock)
    app.router.add_route("*", "/{tail:.*}", root)     # every other path and method: the 404 decoy
    return app
