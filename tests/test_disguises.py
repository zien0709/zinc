"""Addresses written so that zinc reads one host and the browser, or the connection, goes to another.

A browser and the HTTP library both decode %xx in a host, fold full-width letters and odd full stops into plain ones, read
0x7f000001 as 127.0.0.1 and take a backslash for a slash. The checks have to judge the host that results."""
from __future__ import annotations

import pytest
from aiohttp import web

from tests.test_server import V, client, hdr, run
from tests.test_settings_wiring import gets, serve
from zinc import scan as zscan
from zinc.config import Settings
from zinc.models import LinkSpec, is_http_url
from zinc.pages import preview_card
from zinc.reputation import Reputation, review_reasons
from zinc.scan import ScanResult, dump_scans, parse_html, scan_url


def reasons(url, blocklist=("evil.com",)):
    return {cid for cid, _ in review_reasons(url, None, blocklist)}


@pytest.mark.parametrize("url, expected", [
    ("https://%65vil.com/", "blocklist"), ("https://ｅｖｉｌ.com/", "blocklist"), ("https://evil。com/", "blocklist"),
    ("https://ev%C2%ADil.com/", "blocklist"), ("https://evil.com\\@good.example/", "blocklist"),
    ("https://\\evil.com/", "blocklist"), ("https://sub.%45VIL.com./x", "blocklist"),
    ("https://0x7f000001/", "ip_literal"), ("https://0x7f.0.0.1/", "ip_literal"), ("https://017700000001/", "ip_literal"),
    ("https://%31%32%37.0.0.1/", "ip_literal"), ("https://１２７.０.０.１/", "ip_literal"), ("https://127.0x1/", "ip_literal"),
    ("https://a%2Etrycloudflare%2Ecom/", "tunnel_loop"), ("https://bit%2Ely/x", "shortener"),
    ("https://good.example\\@other.example/", "userinfo"),
])
def test_a_disguised_host_is_judged_as_where_it_goes(url, expected):
    assert expected in reasons(url), (url, reasons(url))


@pytest.mark.parametrize("url", [
    "https://example.com/a?b=%2F#c\\d", "https://2024.example.com/", "https://0x.org/", "https://123.example/",
    "https://example.com:443/", "https://good.example/?u=https://evil.com\\@x",
])
def test_an_ordinary_address_is_left_alone(url):
    assert reasons(url) == set(), (url, reasons(url))


def test_the_allow_list_goes_by_the_host_the_visitor_reaches():
    """An allowed domain is never sent to the outside services, so a disguise here would switch them off."""
    rep = Reputation(Settings(allowlist=("trusted.example",)), providers=[])
    assert rep.allowed("https://trusted.example/x") and rep.allowed("https://%74rusted.example/")
    assert not rep.allowed("https://evil.com\\@trusted.example/")


def test_the_confirmation_page_names_the_real_host():
    store, link, app = serve(LinkSpec(mode="plain", variants=[V("A", "https://%65vil.com/")]), Settings(blocklist=("evil.com",)))
    (status, _, body), = gets(app, (f"/{link.token}", None))
    assert status == 200 and '<div class="t">evil.com</div>' in body


def test_an_address_the_library_cannot_read_is_not_an_address():
    assert not is_http_url("http://[abc") and is_http_url("http://[::1]/")


# ---- the scanner runs on the host's own computer: it must not be talked into reading what only that computer can reach ----------
async def local_page(hits, body="<title>ROUTER ADMIN</title>", location=None):
    async def handler(request):
        hits.append(request.headers.get("Host"))
        if location and request.path == "/go":
            return web.Response(status=302, headers={"Location": location.format(port=request.url.port)})
        return web.Response(text=body, content_type="text/html")
    app = web.Application()
    app.router.add_get("/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    return runner, runner.addresses[0][1]


@pytest.mark.parametrize("host", ["１２７.０.０.１", "127。0。0。1", "①②⑦.0.0.1", "ⓛocalhost", "127.0.0.1."])
def test_the_scanner_does_not_read_this_computer_through_a_disguised_name(host):
    async def go():
        hits = []
        runner, port = await local_page(hits)
        try:
            return await scan_url(f"http://{host}:{port}/", timeout_s=5), hits
        finally:
            await runner.cleanup()
    result, hits = run(go())
    assert hits == [] and not result.ok and "ADMIN" not in result.title and result.error


def test_a_redirect_to_a_disguised_name_is_refused_too(monkeypatch):
    """The first hop stands for a public page: only that one address is let through by the test."""
    real, asked = zscan.literal_host_blocked, []

    def first_one_passes(host):
        asked.append(host)
        return len(asked) > 1 and real(host)
    monkeypatch.setattr(zscan, "literal_host_blocked", first_one_passes)

    async def go():
        hits = []
        runner, port = await local_page(hits, location="http://１２７.０.０.１:{port}/admin")
        try:
            return await scan_url(f"http://127.0.0.1:{port}/go", timeout_s=5), hits
        finally:
            await runner.cleanup()
    result, hits = run(go())
    assert len(hits) == 1 and not result.ok and "ADMIN" not in result.title and "blocked" in result.error


@pytest.mark.parametrize("location", ["http://[", "http://" + "a" * 70 + ".example/", "http://ex ample/"])
def test_a_nonsense_redirect_is_a_scan_error_not_a_crash(location):
    async def go():
        hits = []
        runner, port = await local_page(hits, location=location)
        try:
            return await scan_url(f"http://127.0.0.1:{port}/go", allow_private=True, timeout_s=5)
        finally:
            await runner.cleanup()
    result = run(go())
    assert result.error and not result.ok


# ---- the picture on the preview card is fetched by the visitor's browser, and the target page chooses its address -------------
def card(favicon, final="https://site.example/page"):
    scan = ScanResult(url="https://site.example/page", ok=True, title="T", final_url=final, https=True, favicon=favicon,
                      chain=[final])
    return preview_card(scan, "https://site.example/page", False)


@pytest.mark.parametrize("favicon", ["https://site.example/favicon.ico", "https://SITE.example:443/i.png?v=2"])
def test_the_target_sites_own_icon_is_shown(favicon):
    assert f'src="{favicon}"' in card(favicon)


@pytest.mark.parametrize("favicon", [
    "https://tracker.example/i.png", "http://site.example/favicon.ico", "https://192.168.1.1/reboot", "https://who@site.example/i.png",
    "https://site.example@192.168.1.1/x", "https://192.168.1.1\\@site.example/x", "http://[",
])
def test_an_icon_from_anywhere_else_is_left_out(favicon):
    assert "src=" not in card(favicon)


def test_visitor_pages_load_pictures_over_https_only():
    store, link, app = serve(LinkSpec(mode="note", message="hi", variants=[V("A", "https://a.example/")]))
    (_, headers, _), = gets(app, (f"/{link.token}", None))
    assert "img-src https: data:;" in headers["Content-Security-Policy"]
