"""Who is let through a password, how often they may guess, and whose confirmation counts.

Each test here was first run against the code as it was, where it got in: twenty guesses with a limit of three, one
person's password letting the next visitor in, a password that the /go address did not ask for."""
from __future__ import annotations

import asyncio
import html
import re
import time

import pytest

from tests.test_features import PW, locked_spec
from tests.test_server import A, V, client, hdr, run
from tests.test_settings_wiring import serve
from zinc.config import Settings
from zinc.models import LinkSpec
from zinc.secret import hash_password

SECRET = "https://secret-target.example/"


def test_requests_that_dawdle_over_their_body_get_no_extra_guesses():
    store, link, app = serve(locked_spec(), Settings(unlock_tries=3))

    async def go():
        arrived, finish = [], asyncio.Event()
        async with client(app) as c:
            async def guess():
                async def body():
                    yield b'{"p":'
                    arrived.append(1)
                    await finish.wait()                     # the server is now waiting for the rest of this request
                    yield b'"wrong"}'
                return (await c.post(f"/{link.token}/unlock", data=body(), headers=hdr())).status
            sent = [asyncio.ensure_future(guess()) for _ in range(12)]
            while len(arrived) < 12:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.3)
            finish.set()
            return sorted(await asyncio.gather(*sent))
    assert run(go()) == [401] * 3 + [429] * 9


def test_a_new_browser_name_does_not_buy_new_guesses():
    store, link, app = serve(locked_spec(), Settings(unlock_tries=3))

    async def go():
        async with client(app) as c:
            return [(await c.post(f"/{link.token}/unlock", json={"p": "wrong"}, headers=hdr(ua=f"Mozilla/5.0 n{i}"))).status
                    for i in range(5)]
    assert run(go()) == [401] * 3 + [429] * 2


@pytest.mark.parametrize("unique_by", ["ip+ua", "ip", "ua"])
def test_one_visitors_password_never_opens_the_link_for_another(unique_by):
    """Whatever counts as one visitor in the statistics, a password that was typed is for that address and browser only."""
    store, link, app = serve(locked_spec(), Settings(unique_by=unique_by))
    path = f"/{link.token}"

    async def go():
        async with client(app) as c:
            first = hdr("1.1.1.1", ua="Mozilla/5.0 One")
            assert (await c.post(f"{path}/unlock", json={"p": PW}, headers=first)).status == 200
            r = await c.get(path, headers=first, allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == SECRET
            for other in (hdr("2.2.2.2", ua="Mozilla/5.0 One"), hdr("1.1.1.1", ua="Mozilla/5.0 Two")):
                r = await c.get(path, headers=other, allow_redirects=False)
                assert r.status == 200 and 'type="password"' in await r.text(), other
                r = await c.get(f"{path}/go", headers=other, allow_redirects=False)
                assert r.headers.get("Location") != SECRET, other
    run(go())


def test_two_phones_alike_on_one_wifi_do_not_share_a_password():
    """Same public address, same browser string: the statistics count one person, the password gate must not."""
    store, link, app = serve(locked_spec())
    path = f"/{link.token}"

    async def go():
        async with client(app) as c:
            r = await c.post(f"{path}/unlock", json={"p": PW}, headers=hdr())
            cookie = r.headers["Set-Cookie"]
            assert r.status == 200 and "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" not in cookie
            ticket = r.cookies["zinc_pass"].value
            c.session.cookie_jar.clear()                                             # from here on, no cookie unless stated
            alike = await c.get(path, headers=hdr(), allow_redirects=False)         # the other phone: no cookie
            assert alike.status == 200 and 'type="password"' in await alike.text()
            mine = await c.get(path, headers={**hdr(), "Cookie": f"zinc_pass={ticket}"}, allow_redirects=False)
            assert mine.status == 302 and mine.headers["Location"] == SECRET
            for other in (hdr("2.2.2.2"), hdr(ua="Mozilla/5.0 Else")):             # a cookie carried elsewhere opens nothing
                r = await c.get(path, headers={**other, "Cookie": f"zinc_pass={ticket}"}, allow_redirects=False)
                assert r.status == 200 and 'type="password"' in await r.text(), other
    run(go())


def test_the_password_cookie_is_https_only_when_the_visitor_came_over_https():
    store, link, app = serve(locked_spec())

    async def go():
        async with client(app) as c:
            r = await c.post(f"/{link.token}/unlock", json={"p": PW}, headers={**hdr(), "X-Forwarded-Proto": "https"})
            assert "Secure" in r.headers["Set-Cookie"]
    run(go())


def test_the_go_address_asks_for_a_password_that_was_added_after_the_visit():
    store, link, app = serve(LinkSpec(mode="note", message="hi", variants=[V("A", A)]))
    path = f"/{link.token}"

    async def go():
        async with client(app) as c:
            await c.get(path, headers=hdr(), allow_redirects=False)
            spec = store.get_link(link.id).spec
            spec.pw_hash = hash_password(PW, iterations=1000)
            store.set_spec(link.id, spec)
            r = await c.get(f"{path}/go", headers=hdr(), allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == path
    run(go())


def test_a_confirmation_cannot_be_handed_to_someone_who_counts_as_the_same_visitor():
    """With `unique_by = ua` two people share a count. The button one of them was shown must not skip the page for the other."""
    store, link, app = serve(LinkSpec(mode="plain", variants=[V("A", "http://plain-http.example/")]),
                             Settings(unique_by="ua"))
    path = f"/{link.token}"

    async def go():
        async with client(app) as c:
            r = await c.get(path, headers=hdr("1.1.1.1"), allow_redirects=False)
            button = html.unescape(re.search(r'<a class="go" href="([^"]+)"', await r.text()).group(1))
            r = await c.get(button, headers=hdr("2.2.2.2"), allow_redirects=False)
            assert r.status == 200 and 'class="go"' in await r.text()
            r = await c.get(button, headers=hdr("1.1.1.1"), allow_redirects=False)   # the control: it works for its owner
            assert r.status == 302 and r.headers["Location"] == "http://plain-http.example/"
    run(go())


@pytest.mark.parametrize("query, status", [
    ("d=%C2%B2", 400), ("d=" + "9" * 5000, 400), ("d=2", 400), ("d=-1", 400), ("d=", 400),
    ("d=0&ok=" + "0" * 5000 + ".x", 302), ("d=0&ok=%C2%B2.x", 302),
])
def test_odd_numbers_in_the_address_are_answered_not_crashed_on(query, status):
    store, link, app = serve(LinkSpec(mode="door", variants=[V("A", A), V("B", "")]))

    async def go():
        async with client(app) as c:
            await c.get(f"/{link.token}", headers=hdr(), allow_redirects=False)
            return (await c.get(f"/{link.token}/go?{query}", headers=hdr(), allow_redirects=False)).status
    assert run(go()) == status


def test_in_a_real_browser_the_password_opens_the_link_and_a_second_browser_is_still_asked():
    """The page's own script sends the password and the browser must keep what comes back. `credentials: 'omit'` would drop it."""
    async_api = pytest.importorskip("playwright.async_api")
    store, link, app = serve(LinkSpec(mode="note", message="behind the gate", variants=[V("A", A)],
                                      pw_hash=hash_password(PW, iterations=1000)), now=time.time())   # the page counts down by the browser's clock

    async def go():
        async with client(app) as c, async_api.async_playwright() as pw:
            try:
                browser = await pw.chromium.launch()
            except Exception as e:                                  # noqa: BLE001  (no browser installed: not a failure)
                pytest.skip(f"Chromium is not available: {e}")
            url = str(c.make_url(f"/{link.token}"))
            phone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1"          # two alike, on one address
            mine, other = await browser.new_context(user_agent=phone), await browser.new_context(user_agent=phone)
            page = await mine.new_page()
            await page.goto(url)
            await page.fill('input[type="password"]', PW)
            await page.press('input[type="password"]', "Enter")
            await page.wait_for_selector("text=behind the gate", timeout=10000)
            await page.goto(url)
            assert await page.locator('input[type="password"]').count() == 0
            page = await other.new_page()
            await page.goto(url)
            assert await page.locator('input[type="password"]').count() == 1
            await browser.close()
    run(go())
