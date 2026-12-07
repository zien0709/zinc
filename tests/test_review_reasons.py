"""When must a visitor confirm before being sent on? zinc/reputation.py: raw_findings, local_checks, review_reasons.

The rule (Sun 2026-12-06): if pre-flight finds something about a target, no mode may forward the visitor without a page they have
to act on. These tests pin what counts, what does not, and that no setting for the host's own screen can switch it off.
"""
from __future__ import annotations

import pytest

from zinc.reputation import (L0_IDS, REVIEW_IDS, REVIEW_REPUTATION, Finding, Verdict, local_checks, raw_findings,
                             review_reasons)
from zinc.scan import ScanResult

QUIET = "https://example.com/a/b?q=1#frag"


def ids(url, scan=None, **kw):
    return [cid for cid, _ in review_reasons(url, scan, **kw)]


def chain(n):
    """A scan that followed n redirects (n + 1 addresses)."""
    return ScanResult(url="x", ok=True, chain=[f"https://h{i}.example/" for i in range(n + 1)])


# ---- what makes a visitor confirm -------------------------------------------------------------------------------------
CASES = [
    ("https", "http://example.com/", None),
    ("ip_literal", "https://203.0.113.9/", None),
    ("ip_literal", "https://[2001:db8::1]/", None),
    ("punycode", "https://xn--pple-43d.com/", None),
    ("punycode", "https://\u0430pple.com/", None),                        # a Cyrillic "\u0430" written straight into the address, not as xn--
    ("punycode", "https://例え.jp/", None),
    ("userinfo", "https://paypal.com@evil.example/", None),
    ("odd_port", "https://example.com:8443/", None),
    ("odd_port", "https://example.com:1/", None),
    ("odd_port", "https://example.com:99999/", None),                # not a port at all
    ("odd_port", "https://example.com:abc/", None),
    ("invisible", "https://example.com/a\u200bb", None),             # zero-width space
    ("invisible", "https://example.com/a\u202eb", None),             # right-to-left override
    ("invisible", "https://example.com/a\u00adb", None),             # soft hyphen
    ("invisible", "https://example.com/a\ufeffb", None),             # byte-order mark
    ("invisible", "https://example.com/a\u200db", None),             # zero-width joiner
    ("invisible", "https://example.com/a\tb", None),                 # a control character
    ("invisible", "https://example.com/a%E2%80%AEb", None),          # the same override, percent-encoded
    ("invisible", "https://example.com/a%00b", None),
    ("shortener", "https://bit.ly/abc", None),
    ("tunnel_loop", "https://abc-def.trycloudflare.com/x", None),
    ("redirects", QUIET, chain(4)),                                  # more than three hops
    ("redirects", QUIET, chain(9)),
    ("redirects", QUIET, ScanResult(url="x", ok=True, chain=["https://a.example/", "https://b.example/", "https://a.example/"])),   # a loop
]


@pytest.mark.parametrize("cid, url, scan", CASES, ids=[f"{c}|{u[:44]}" for c, u, _ in CASES])
def test_what_pre_flight_finds_makes_the_visitor_confirm(cid, url, scan):
    assert cid in ids(url, scan), review_reasons(url, scan)


def test_a_listed_host_makes_the_visitor_confirm_and_a_subdomain_of_it_too():
    assert ids("https://bad.example/", blocklist=["bad.example"]) == ["blocklist"]
    assert ids("https://www.bad.example/", blocklist=["bad.example"]) == ["blocklist"]
    assert ids("https://notbad.example/", blocklist=["bad.example"]) == []


def test_every_reason_the_page_can_give_is_one_these_cases_actually_produce():
    """If an id is added to REVIEW_IDS without a case above, or a case stops producing its id, this names the odd one out."""
    produced = {cid for _c, url, scan in CASES for cid, _ in review_reasons(url, scan)} | {"blocklist", REVIEW_REPUTATION}
    assert produced == set(REVIEW_IDS) | {REVIEW_REPUTATION}, produced ^ (set(REVIEW_IDS) | {REVIEW_REPUTATION})
    assert set(REVIEW_IDS) - {"blocklist"} <= set(L0_IDS)      # the host can see (and quieten) all of them except the host's own list


# ---- what does not ----------------------------------------------------------------------------------------------------
QUIET_URLS = [
    QUIET,
    "https://example.com",
    "https://example.com:443/",
    "https://sub.example.co.uk/path/路徑/文件?name=王小明",           # Chinese in the path is not invisible
    "https://example.com/a%20b",                                     # a percent-encoded space is visible
    "https://example.com/😀",                                        # an emoji is visible
    "https://example.com/a-b_c.d~e",
]


@pytest.mark.parametrize("url", QUIET_URLS)
def test_an_ordinary_address_never_makes_the_visitor_confirm(url):
    assert review_reasons(url, None) == []


def test_three_hops_and_a_change_of_domain_alone_are_not_a_reason():
    assert review_reasons(QUIET, chain(3)) == []
    assert review_reasons(QUIET, chain(1)) == []
    assert review_reasons(QUIET, ScanResult(url="x", ok=True, chain=[QUIET])) == []


def test_a_dead_or_unreachable_target_is_not_by_itself_a_reason():
    """It is the owner's problem, not a trick played on the visitor."""
    assert review_reasons(QUIET, ScanResult(url="x", ok=False, error="timeout")) == []
    assert review_reasons(QUIET, ScanResult(url="x", ok=True, status=404)) == []


def test_an_over_long_address_alone_is_not_a_reason():
    assert review_reasons("https://example.com/" + "a" * 2100, None) == []


# ---- no setting for the host's own screen switches it off ---------------------------------------------------------------
def test_silencing_or_regrading_a_check_for_the_host_does_not_silence_it_for_the_visitor():
    url = "http://203.0.113.9:8080/"
    assert {"https", "ip_literal", "odd_port"} <= set(ids(url))
    quiet = local_checks(url, None, off=("https", "ip_literal", "odd_port"))
    assert [f.level for f in quiet] == ["ok"], "the host's own screen was meant to go quiet"
    assert {"https", "ip_literal", "odd_port"} <= set(ids(url)), "but the visitor must still be asked"
    graded_ok = local_checks(url, None, levels={"https": "ok", "ip_literal": "ok", "odd_port": "ok"})
    assert [f.level for f in graded_ok] == ["ok"]
    assert "https" in ids(url)


def test_review_reasons_has_no_parameter_that_could_switch_a_reason_off():
    import inspect
    assert set(inspect.signature(review_reasons).parameters) == {"url", "scan", "blocklist", "verdict"}


def test_a_check_regraded_to_block_blocks_for_the_host_and_the_reason_text_stays_the_same():
    url = "https://203.0.113.9/"
    assert any(f.level == "block" for f in local_checks(url, None, levels={"ip_literal": "block"}))
    assert [c for c, _ in review_reasons(url, None)] == ["ip_literal"]


# ---- the stored third-party verdict ----------------------------------------------------------------------------------
def verdict(*findings):
    return Verdict(level="ok", findings=[Finding(*f) for f in findings])


def test_a_warning_from_a_safety_service_makes_the_visitor_confirm():
    for level in ("warn", "block"):
        got = review_reasons(QUIET, None, verdict=verdict(("virustotal", level, "3 engines flag it")))
        assert got == [(REVIEW_REPUTATION, "3 engines flag it")], got


def test_the_most_serious_third_party_finding_is_the_one_quoted():
    v = verdict(("virustotal", "warn", "mild"), ("urlhaus", "block", "known malware"), ("safebrowsing", "warn", "other"))
    assert review_reasons(QUIET, None, verdict=v) == [(REVIEW_REPUTATION, "known malware")]


def test_findings_that_are_not_a_warning_or_not_from_a_service_are_not_a_reason():
    v = verdict(("virustotal", "ok", "clean"), ("urlhaus", "info", "seen once"), ("safebrowsing", "skip", "no key"),
                ("privacy", "warn", "address was not sent"), ("local", "warn", "the host's own old finding"))
    assert review_reasons(QUIET, None, verdict=v) == []


def test_the_local_part_of_a_stored_verdict_is_ignored_because_the_checks_are_run_again():
    """A stored verdict may be from before a setting was changed; the address itself is judged afresh every time."""
    old = verdict(("local", "ok", "基礎檢查通過"))
    assert ids("http://example.com/", verdict=old) == ["https"]


def test_a_reason_is_given_once_per_kind_in_a_stable_order():
    url = "http://203.0.113.9:8080/"
    got = ids(url, chain(5), verdict=verdict(("urlhaus", "warn", "x")))
    assert got == ["https", "ip_literal", "odd_port", "redirects", REVIEW_REPUTATION]
    assert len(got) == len(set(got))


# ---- the refactor underneath: local_checks says what it always said ---------------------------------------------------
def test_local_checks_still_reports_the_same_findings_for_the_old_checks():
    got = {(f.level, f.text) for f in local_checks("http://203.0.113.9/", None)}
    assert ("warn", "目標不是 HTTPS") in got and ("warn", "網址用 IP 而不是網域") in got
    assert [f.text for f in local_checks(QUIET, None)] == ["基礎檢查通過"]


def test_raw_findings_are_what_local_checks_is_made_of():
    url = "http://203.0.113.9:8080/a\u200bb"
    raw = {cid for cid, _lvl, _txt in raw_findings(url, None)}
    assert raw == {"https", "ip_literal", "odd_port", "invisible"}
    assert len(local_checks(url, None)) == len(raw)


def test_the_text_for_the_host_names_the_odd_port_and_the_look_alike_host():
    texts = dict(review_reasons("https://\u0430pple.com:8443/", None))
    assert ":8443" in texts["odd_port"]
    assert "\u0430pple.com" in texts["punycode"] or "xn--" in texts["punycode"]
    assert dict(review_reasons("https://xn--pple-43d.com/", None))["punycode"].count("pple") == 1
