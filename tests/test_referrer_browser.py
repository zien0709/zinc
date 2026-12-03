"""What the target of a link really sees, in a real browser, through the real zinc server.

The website's "How do I keep the target behind the link?" says not to lean on the Referer header: zinc sends none by default, and
even when the setting is turned on the target learns which PAGE held the link, never that the visitor came through zinc. This pins
that down. Skipped when Playwright or its browser is not installed (pip install playwright && playwright install chromium)."""
from __future__ import annotations

import asyncio
import http.server
import threading

import pytest
from aiohttp import web

sync_api = pytest.importorskip("playwright.sync_api")

from zinc.models import LinkSpec, Variant  # noqa: E402
from zinc.options import Settings  # noqa: E402
from zinc.server import make_app  # noqa: E402
from zinc.store import Store  # noqa: E402


HUMAN = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"


def serve_http(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class ZincInAThread:
    """The real zinc app, listening on a port of its own, so a browser can follow its redirect."""

    def __init__(self, target_url: str, settings: Settings, overrides: dict | None = None):
        self.store = Store()
        spec = LinkSpec(mode="plain", variants=[Variant("A", target_url, 1)], options=overrides or {})
        self.link = self.store.create_link(spec, ttl_s=600, max_opens=None, now=1.0)
        self.store.set_status(self.link.id, "live")
        self.app = make_app(self.store, self.link.id, settings=settings, clock=lambda: 2.0)
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()

        def run():
            asyncio.set_event_loop(self.loop)
            self.runner = web.AppRunner(self.app)
            self.loop.run_until_complete(self.runner.setup())
            site = web.TCPSite(self.runner, "127.0.0.1", 0)
            self.loop.run_until_complete(site.start())
            self.port = site._server.sockets[0].getsockname()[1]
            ready.set()
            self.loop.run_forever()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        assert ready.wait(10)

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def url(self):
        return f"{self.origin}/{self.link.token}"

    def stop(self):
        asyncio.run_coroutine_threadsafe(self.runner.cleanup(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as exc:                                  # no Chromium installed
            pytest.skip(f"no Chromium: {exc}")
        yield b
        b.close()


def what_the_target_sees(browser, settings: Settings, overrides: dict | None = None):
    """Click a link on a page, through zinc, to a target: return (the Referer the target got, the page's origin, zinc's origin)."""
    got: list = []

    class Target(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            got.append(self.headers.get("Referer"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"the target")
    target = serve_http(Target)
    zinc = ZincInAThread(f"http://127.0.0.1:{target.server_address[1]}/landing", settings, overrides)

    class Page(http.server.BaseHTTPRequestHandler):               # the page that holds the link: a post, a chat web app ...
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f'<a id="go" href="{zinc.url}">go</a>'.encode())
    page_srv = serve_http(Page)
    try:
        page = browser.new_context(user_agent=HUMAN).new_page()        # headless Chromium's own UA says "HeadlessChrome", which zinc treats as a bot
        page.goto(f"http://127.0.0.1:{page_srv.server_address[1]}/post/17?private=1")
        page.click("#go")
        page.wait_for_load_state()
        assert page.inner_text("body") == "the target"
        page.close()
        assert len(got) == 1
        return got[0], f"http://127.0.0.1:{page_srv.server_address[1]}", zinc.origin
    finally:
        zinc.stop()
        target.shutdown()
        page_srv.shutdown()


def test_by_default_the_target_is_told_nothing_about_where_the_visitor_came_from(browser):
    referer, _page, _zinc = what_the_target_sees(browser, Settings())
    assert referer is None


@pytest.mark.parametrize("policy", ["origin", "strict-origin-when-cross-origin"])
def test_with_the_setting_turned_on_the_target_sees_the_page_that_held_the_link_never_zinc(browser, policy):
    referer, page, zinc = what_the_target_sees(browser, Settings(referrer_policy=policy))
    assert referer == page + "/", f"the target should learn which page held the link, got {referer!r}"
    assert zinc not in (referer or ""), "the redirect must not make zinc the referrer: the website tells people it never is"


def test_same_origin_is_as_good_as_none_for_a_target_on_another_site(browser):
    referer, _page, _zinc = what_the_target_sees(browser, Settings(referrer_policy="same-origin"))
    assert referer is None


def test_one_link_can_turn_it_on_while_the_rest_stay_silent(browser):
    referer, page, _zinc = what_the_target_sees(browser, Settings(), overrides={"referrer_policy": "origin"})
    assert referer == page + "/"
