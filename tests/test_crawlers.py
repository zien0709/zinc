"""What zinc tells (and does not tell) crawlers and AI fetchers.

The user-agent strings below are the ones Google publishes on its "user-triggered fetchers" page
(https://developers.google.com/crawling/docs/crawlers-fetchers/google-user-triggered-fetchers), copied as they appear there.
The AI-assistant names are the tokens their makers use (written from memory, not re-checked against each maker's page); the rest of
those strings is shortened on purpose, because the default rule only looks for the token, and none of them contains "bot" or "crawl".

Two things these tests refuse to forget:
* robots.txt is a request. Google itself says these fetchers "generally ignore robots.txt rules" because a person asked for the
  fetch, so a header and a file are never the lock. The lock is the password (see test_a_password_hides_the_target_from_every_user_agent).
* a missing robots.txt is not neutral: RFC 9309 reads a 4xx answer as "no rules, crawl everything".
"""
from __future__ import annotations

import re

import pytest

from tests.test_server import A, hdr, run
from tests.test_settings_wiring import serve, gets
from zinc.config import Settings
from zinc.models import LinkSpec, Variant
from zinc.options import BOT_REGEX, OPTIONS
from zinc.secret import hash_password


def get(app, path, headers=None):
    return gets(app, (path, headers))[0]

CHROME_137 = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
GOOGLE_FETCHERS = {
    "Google-Agent (mobile)": "Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X Build/MMB29P) AppleWebKit/537.36 (KHTML, like Gecko) "
                             "Chrome/W.X.Y.Z Mobile Safari/537.36 (compatible; Google-Agent; "
                             "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)",
    "Google-Agent (desktop)": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko; compatible; Google-Agent; "
                              "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent) Chrome/W.X.Y.Z Safari/537.36",
    "Google-GeminiNotebook": CHROME_137 + " (compatible; Google-GeminiNotebook; "
                             "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-gemininotebook)",
    "Google-Read-Aloud (desktop)": CHROME_137 + " (compatible; Google-Read-Aloud; +https://support.google.com/webmasters/answer/1061943)",
    "Google-Read-Aloud (mobile)": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Mobile "
                                  "Safari/537.36 (compatible; Google-Read-Aloud; +https://support.google.com/webmasters/answer/1061943)",
    "PageSpeed Insights": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/W.X.Y.Z Safari/537.36 Chrome-Lighthouse",
    "Web Preview": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko; Google Web Preview) Chrome/W.X.Y.Z Safari/537.36",
    "Feedfetcher": "FeedFetcher-Google; (+http://www.google.com/feedfetcher.html)",
    "Apps Script": "Mozilla/5.0 (compatible; Google-Apps-Script; beanserver; +https://script.google.com; id: SCRIPT_ID)",
    "Site Verifier": "Mozilla/5.0 (compatible; Google-Site-Verification/1.0)",
    "Chrome Web Store": "Mozilla/5.0 (compatible; Google-CWS)",
    "Cloud Tasks": "Google-Cloud-Tasks",
    "Pinpoint": "Google-Pinpoint",
    "Messages": "GoogleMessages",
    "Image Proxy": "Mozilla/5.0 (Windows NT 5.1; rv:11.0) Gecko Firefox/11.0 (via ggpht.com GoogleImageProxy)",
    "Publisher Center": "GoogleProducer; (+https://developers.google.com/search/docs/crawling-indexing/google-producer)",
    "App Engine": "Mozilla/5.0 AppEngine-Google; (+http://code.google.com/appengine; appid: x)",
    "APIs-Google": "APIs-Google; (+https://developers.google.com/webmasters/APIs-Google.html)",
    "Googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "GoogleOther": "Mozilla/5.0 (compatible; GoogleOther)",
}
ASSISTANTS = ["ChatGPT-User/1.0", "Perplexity-User/1.0", "Claude-User/1.0", "MistralAI-User/1.0", "meta-externalagent/1.1", "cohere-ai"]
PEOPLE = {
    "Chrome on Windows": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    "Chrome on Android (Pixel)": "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Mobile Safari/537.36",
    "Safari on iPhone": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1",
    "Google app on iPhone": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) GSA/370.0 Mobile/15E148 Safari/604.1",
    "Chrome on iPhone": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/138.0.0.0 Mobile/15E148 Safari/604.1",
    "Firefox on Linux": "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
    "Edge": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36 Edg/138.0.0.0",
    "Samsung Internet": "Mozilla/5.0 (Linux; Android 14; SAMSUNG SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/27.0 Chrome/125.0.0.0 Mobile Safari/537.36",
    "Chrome on Android (Google Pixel Fold)": "Mozilla/5.0 (Linux; Android 14; Pixel Fold) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Mobile Safari/537.36",
}


def is_bot(ua: str) -> bool:
    return bool(re.search(BOT_REGEX, ua[:300], re.I))


@pytest.mark.parametrize("name", GOOGLE_FETCHERS)
def test_every_fetcher_google_documents_is_treated_as_a_bot_by_default(name):
    assert is_bot(GOOGLE_FETCHERS[name]), name


@pytest.mark.parametrize("name", [n for n in GOOGLE_FETCHERS if "Agent" in n or "Gemini" in n])
def test_the_google_ai_fetchers_are_recognised_by_their_own_name_not_by_a_word_in_the_url(name):
    """Google-Agent and Google-GeminiNotebook used to pass only because their documentation URL says "crawling"."""
    without_url = re.sub(r"\+https?://\S+?\)", ")", GOOGLE_FETCHERS[name])
    assert "crawl" not in without_url.lower() and is_bot(without_url), without_url


@pytest.mark.parametrize("ua", ASSISTANTS)
def test_the_assistants_that_open_a_link_for_a_person_are_treated_as_bots(ua):
    assert is_bot(ua)


@pytest.mark.parametrize("name", PEOPLE)
def test_ordinary_browsers_are_never_mistaken_for_bots(name):
    assert not is_bot(PEOPLE[name]), name


def test_the_default_rule_is_short_enough_to_be_saved_as_a_setting():
    assert len(BOT_REGEX) <= 500 and OPTIONS["bot_regex"].coerce(BOT_REGEX) == BOT_REGEX


# ---------------------------------------------------------------------------------- what the server does with them
@pytest.mark.parametrize("name", ["Google-Agent (desktop)", "Google-Read-Aloud (desktop)", "PageSpeed Insights", "Google-GeminiNotebook"])
def test_a_google_fetcher_gets_the_generic_card_and_costs_the_link_nothing(name):
    store, link, app = serve(LinkSpec(mode="plain", variants=[Variant("A", A, 1)]))
    status, headers, body = get(app, f"/{link.token}", hdr(ua=GOOGLE_FETCHERS[name]))
    assert status == 200 and "Location" not in headers and A not in body, "a fetcher must not be sent to (or told) the target"
    stats = store.stats(link.id)
    assert stats["opens"] == 0 and stats["passes"] == 0, stats


def test_without_a_matching_rule_the_same_fetcher_would_have_been_let_through():
    """The other half of the test above: proves it is the rule that stops them, not something else."""
    store, link, app = serve(LinkSpec(mode="plain", variants=[Variant("A", A, 1)]), Settings(bot_regex="nothing-matches-this"))
    status, headers, _ = get(app, f"/{link.token}", hdr(ua=GOOGLE_FETCHERS["Google-Read-Aloud (desktop)"]))
    assert status == 302 and headers["Location"] == A


def test_a_password_hides_the_target_from_every_user_agent():
    """The only thing that holds against a fetcher dressed as an ordinary browser: it has no password."""
    spec = LinkSpec(mode="note", variants=[Variant("A", A, 1)], message="hi", pw_hash=hash_password("open sesame"))
    store, link, app = serve(spec)
    uas = (PEOPLE["Chrome on Windows"], CHROME_137, "curl/8.5.0")          # a browser, a browser-lookalike with no name, a script
    for ua, (status, headers, body) in zip(uas, gets(app, *[(f"/{link.token}", hdr(ua=ua)) for ua in uas])):
        assert A not in body and "Location" not in headers, ua
    assert store.stats(link.id)["passes"] == 0


# ---------------------------------------------------------------------------------- robots.txt and the header
def test_robots_txt_says_do_not_crawl_by_default_and_is_plain_text():
    _, _, app = serve()
    status, headers, body = get(app, "/robots.txt")
    assert status == 200 and headers["Content-Type"].startswith("text/plain")
    assert body == "User-agent: *\nDisallow: /\n"


def test_robots_txt_is_a_404_when_the_setting_is_off_so_nothing_is_announced():
    _, _, app = serve(settings=Settings(crawler_policy="off"))
    status, headers, body = get(app, "/robots.txt")
    assert status == 404 and "page not found" in body and "Disallow" not in body


def test_robots_txt_does_not_count_as_a_visit_and_is_not_mistaken_for_a_token():
    store, link, app = serve()
    gets(app, ("/robots.txt", None), ("/robots.txt", hdr(ua=PEOPLE["Chrome on Windows"])))
    assert store.stats(link.id)["opens"] == 0 and store.stats(link.id)["bots"] == 0


def test_a_real_link_still_works_next_to_robots_txt():
    store, link, app = serve()
    status, headers, _ = get(app, f"/{link.token}", hdr(ua=PEOPLE["Chrome on Windows"]))
    assert status == 302 and headers["Location"] == A


def test_every_answer_that_goes_through_the_security_headers_also_says_noindex():
    """Redirect, bot card, password page, curl text and robots.txt itself: all of them."""
    spec = LinkSpec(mode="note", variants=[Variant("A", A, 1)], message="hi", pw_hash=hash_password("x"))
    _, locked, locked_app = serve(spec)
    _, plain, plain_app = serve()
    plain_cases = [(f"/{plain.token}", PEOPLE["Chrome on Windows"]),                  # redirect
                   (f"/{plain.token}", GOOGLE_FETCHERS["Google-Agent (desktop)"]),         # bot card
                   (f"/{plain.token}", "curl/8.5.0"),                                      # curl text
                   ("/robots.txt", "anything")]
    answers = gets(plain_app, *[(path, hdr(ua=ua)) for path, ua in plain_cases])
    answers += gets(locked_app, (f"/{locked.token}", hdr(ua=PEOPLE["Chrome on Windows"])))   # password page
    assert len(answers) == 5
    for (_, headers, _), what in zip(answers, ["redirect", "bot card", "curl text", "robots.txt", "password page"]):
        assert headers.get("X-Robots-Tag") == "noindex, nofollow, noarchive", (what, headers)


def test_with_the_policy_off_no_header_is_sent_and_the_decoy_stays_bare():
    store, link, app = serve(settings=Settings(crawler_policy="off"))
    (_, headers, _), (_, decoy_headers, _) = gets(app, (f"/{link.token}", hdr(ua=PEOPLE["Chrome on Windows"])), ("/nope", None))
    assert "X-Robots-Tag" not in headers and "X-Robots-Tag" not in decoy_headers


def test_the_setting_is_global_only_visible_in_the_ops_group_and_has_a_plain_description():
    opt = OPTIONS["crawler_policy"]
    assert opt.default == "deny" and opt.choices == ("deny", "off") and opt.group == "ops" and not opt.per_link
    assert "密碼" in opt.help and "不是鎖" not in opt.help          # points at the real lock, in the words the TUI uses
