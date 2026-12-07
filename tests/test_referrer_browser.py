"""What the target of a link really sees, in a real browser, through the real zinc server.

The website's "How do I keep the target behind the link?" says not to lean on the Referer header: zinc sends none by default, and
even when the setting is turned on the target learns which PAGE held the link, never that the visitor came through zinc. This pins
that down. Skipped when Playwright or its browser is not installed (pip install playwright && playwright install chromium).

The target is a real https address, https://target.example, that the browser is told to find on this machine (a throw-away certificate,
made by the `cryptography` package from the dev extras; nothing leaves the computer). A plain http or 127.0.0.1 target is one that
pre-flight flags, and zinc then stops at its confirmation page: the last tests are about that."""
from __future__ import annotations

import asyncio
import datetime
import http.server
import os
import ssl
import threading
import time

import pytest
from aiohttp import web

sync_api = pytest.importorskip("playwright.sync_api")
pytest.importorskip("cryptography")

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

    def __init__(self, target_url: str, settings: Settings, overrides: dict | None = None, real_clock: bool = False):
        """`real_clock`: a page that counts down to the link's death reloads itself when the time is up, which a frozen clock
        far from the real date would make it do forever; the confirmation page is one of those."""
        self.store = Store()
        spec = LinkSpec(mode="plain", variants=[Variant("A", target_url, 1)], options=overrides or {})
        self.link = self.store.create_link(spec, ttl_s=600, max_opens=None, now=time.time() if real_clock else 1.0)
        self.store.set_status(self.link.id, "live")
        self.app = make_app(self.store, self.link.id, settings=settings, clock=time.time if real_clock else (lambda: 2.0))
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


TARGET: dict = {}      # filled by the `browser` fixture: the https target's Referer log


def make_certificate(host: str, folder):
    """A throw-away certificate for `host`, valid for two days, so that the browser can reach an https target on this machine."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False).sign(key, hashes.SHA256()))
    cert_file, key_file = folder / "target.crt", folder / "target.key"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_file, key_file


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    seen: list = []

    class Target(http.server.BaseHTTPRequestHandler):             # https://target.example: notes the Referer it was sent
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(self.headers.get("Referer"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"the target")
    cert, key = make_certificate("target.example", tmp_path_factory.mktemp("tls"))
    target = serve_http(Target)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    target.socket = context.wrap_socket(target.socket, server_side=True)
    TARGET["seen"] = seen
    # The browser is started without any proxy from the environment (a company or sandbox proxy would try to reach target.example for real)
    # and is told where target.example lives; it is also told to accept the throw-away certificate.
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    args = ["--no-proxy-server", "--ignore-certificate-errors",
            f"--host-resolver-rules=MAP target.example 127.0.0.1:{target.server_address[1]}"]
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch(env=env, args=args)
        except Exception as exc:                                  # no Chromium installed
            target.shutdown()
            pytest.skip(f"no Chromium: {exc}")
        yield b
        b.close()
    target.shutdown()


def what_the_target_sees(browser, settings: Settings, overrides: dict | None = None):
    """Click a link on a page, through zinc, to a target: return (the Referer the target got, the page's origin, zinc's origin)."""
    seen = TARGET["seen"]
    seen.clear()
    zinc = ZincInAThread("https://target.example/landing", settings, overrides)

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
        context = browser.new_context(user_agent=HUMAN, ignore_https_errors=True)   # headless Chromium's own UA says "HeadlessChrome", which zinc treats as a bot
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{page_srv.server_address[1]}/post/17?private=1")
        page.click("#go")
        page.wait_for_load_state()
        assert page.inner_text("body") == "the target"
        context.close()
        assert len(seen) == 1
        return seen[0], f"http://127.0.0.1:{page_srv.server_address[1]}", zinc.origin
    finally:
        zinc.stop()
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


def flagged_target(browser, settings: Settings):
    """A plain http target on 127.0.0.1 (flagged three ways). Returns (what the target had been asked before the button, the page text
    before the button, the Referer the target got after it, the page text after it)."""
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
    zinc = ZincInAThread(f"http://127.0.0.1:{target.server_address[1]}/landing", settings, real_clock=True)

    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f'<a id="go" href="{zinc.url}">go</a>'.encode())
    page_srv = serve_http(Page)
    try:
        page = browser.new_context(user_agent=HUMAN).new_page()
        page.goto(f"http://127.0.0.1:{page_srv.server_address[1]}/post/17?private=1")
        page.click("#go")
        page.wait_for_selector("a.go")
        before_asked, before_text = list(got), page.inner_text("body")
        page.wait_for_timeout(1500)                              # nothing forwards by itself, however long the visitor waits
        still_asked = list(got)
        page.click("a.go")
        page.wait_for_load_state()
        page.wait_for_function("document.body.innerText === 'the target'")
        return before_asked, still_asked, before_text, got[0] if got else "never reached", page.inner_text("body")
    finally:
        zinc.stop()
        target.shutdown()
        page_srv.shutdown()


def test_a_flagged_target_is_never_reached_until_the_visitor_presses_the_button(browser):
    before, still, text, _referer, after = flagged_target(browser, Settings())
    assert before == [] and still == [], "the target must not be contacted by the visitor before the button is pressed"
    assert "127.0.0.1" in text and "HTTPS" in text or "https" in text.lower(), text      # the page names the destination and says why
    assert after == "the target"


@pytest.mark.parametrize("policy", ["origin", "strict-origin-when-cross-origin"])
def test_the_confirmation_page_stands_between_the_page_that_held_the_link_and_a_flagged_target(browser, policy):
    """Even with the Referer setting turned on, a target behind the confirmation page learns nothing about the page that held the link:
    the visitor's last page is zinc's, and that one sends no referrer."""
    _before, _still, _text, referer, _after = flagged_target(browser, Settings(referrer_policy=policy))
    assert referer is None, referer
