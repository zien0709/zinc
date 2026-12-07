"""The host is told (task 27): a visitor will meet a confirmation page. view.review_notice / detail_text and the TUI toasts."""
from __future__ import annotations

import inspect

from tests.test_tui import drive, make_link, until
from zinc.models import GeoRule, LinkSpec, Variant
from zinc.reputation import Finding, Verdict, dump_verdicts
from zinc.scan import ScanResult, dump_scans
from zinc.store import Store
from zinc.view import REVIEW_EXPLAIN, detail_text, review_notice, review_notice_text

NOW = 1_000_000.0
BAD, BAD2, CLEAN = "http://flagged.example/a", "http://other.example/", "https://clean.example/"


def V(name, url):
    return Variant(name, url, 1)


def link_with(spec, *, scans=None, verdicts=None):
    store = Store()
    link = store.create_link(spec, ttl_s=600, now=NOW)
    store.set_status(link.id, "live")
    if scans:
        store.set_scan(link.id, dump_scans(scans))
    if verdicts:
        store.set_verdict(link.id, dump_verdicts(verdicts))
    return store, store.get_link(link.id)


# ---- review_notice ---------------------------------------------------------------------------------------------------------------
def test_nothing_is_reported_for_a_link_whose_targets_are_all_fine():
    _, link = link_with(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))
    assert review_notice(link) == []


def test_only_the_flagged_targets_are_reported_and_each_comes_with_its_reasons_in_words():
    _, link = link_with(LinkSpec(mode="box", variants=[V("A", CLEAN), V("B", BAD), V("C", "http://203.0.113.9:8080/")]))
    got = dict(review_notice(link))
    assert list(got) == [BAD, "http://203.0.113.9:8080/"]
    assert got[BAD] == ["目標不是 HTTPS"]
    assert "目標不是 HTTPS" in got["http://203.0.113.9:8080/"] and any("連接埠" in r for r in got["http://203.0.113.9:8080/"])


def test_every_group_of_targets_is_looked_at_and_a_target_is_reported_once():
    spec = LinkSpec(mode="plain", variants=[V("A", CLEAN), V("again", BAD)], geo_rules=[GeoRule("TW", [V("TW", BAD), V("TW2", BAD2)])])
    _, link = link_with(spec)
    assert [u for u, _ in review_notice(link)] == [BAD, BAD2]


def test_an_empty_target_a_trap_door_is_not_a_target():
    _, link = link_with(LinkSpec(mode="door", variants=[V("d1", CLEAN), V("trap", "")]))
    assert review_notice(link) == []


def test_the_hosts_own_list_is_taken_into_account_when_it_is_given():
    _, link = link_with(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))
    assert review_notice(link) == [] and [u for u, _ in review_notice(link, ["clean.example"])] == [CLEAN]


def test_a_warning_from_a_safety_service_is_reported_with_its_own_text():
    _, link = link_with(LinkSpec(mode="plain", variants=[V("A", CLEAN)]),
                        verdicts={CLEAN: Verdict("warn", [Finding("virustotal", "warn", "3 家引擎判為惡意")])})
    assert review_notice(link) == [(CLEAN, ["3 家引擎判為惡意"])]


def test_a_long_redirect_chain_from_the_stored_scan_is_reported():
    chain = [f"https://h{i}.example/" for i in range(6)]
    _, link = link_with(LinkSpec(mode="plain", variants=[V("A", CLEAN)]), scans={CLEAN: ScanResult(url=CLEAN, ok=True, status=200, chain=chain)})
    assert [u for u, _ in review_notice(link)] == [CLEAN]


def test_there_is_no_argument_that_could_switch_it_off():
    assert list(inspect.signature(review_notice).parameters) == ["link", "blocklist"]


# ---- the toast text ---------------------------------------------------------------------------------------------------------------
def test_the_toast_says_which_target_why_and_that_there_is_no_switch():
    text = review_notice_text([(BAD, ["目標不是 HTTPS", "網址用了不常見的連接埠 :8080"])])
    assert BAD in text and "目標不是 HTTPS；網址用了不常見的連接埠 :8080" in text
    assert REVIEW_EXPLAIN in text and "沒有開關" in text and "「繼續前往」" in text
    assert "還有" not in text


def test_the_toast_counts_the_other_flagged_targets_and_shortens_a_very_long_address():
    long = "http://flagged.example/" + "x" * 200
    text = review_notice_text([(long, ["目標不是 HTTPS"]), (BAD2, ["目標不是 HTTPS"])])
    assert "（還有 1 個目標也是）" in text and long not in text and "…" in text
    assert text.splitlines()[0].startswith("http://flagged.example/x") and len(text.splitlines()[0]) < 90


# ---- the detail pane ----------------------------------------------------------------------------------------------------------------
def detail(store, link, **kw):
    return detail_text(link, store.stats(link.id), "https://x.trycloudflare.com/t", NOW, **kw).plain


def test_the_detail_pane_has_a_standing_line_for_a_link_with_a_flagged_target():
    store, link = link_with(LinkSpec(mode="plain", variants=[V("A", BAD)]))
    shown = detail(store, link)
    assert "🛑 訪客不會被直接轉走" in shown and "確認頁" in shown and "沒有開關可以關掉" in shown
    assert BAD in shown.split("🛑")[1] and "目標不是 HTTPS" in shown.split("🛑")[1]


def test_the_detail_pane_says_nothing_of_the_kind_for_a_clean_link():
    store, link = link_with(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))
    assert "🛑" not in detail(store, link) and "確認頁" not in detail(store, link)


def test_it_is_still_there_when_the_host_silenced_that_check_on_their_own_screen():
    """The stored verdict was made with the check switched off, so the pane's "security" section says all is well: the visitor
    will still be stopped, and the pane must not claim otherwise."""
    store, link = link_with(LinkSpec(mode="plain", variants=[V("A", BAD)]),
                        verdicts={BAD: Verdict("ok", [Finding("local", "ok", "基礎檢查通過")])})
    assert "🛑 訪客不會被直接轉走" in detail(store, link)


def test_the_hosts_blacklist_reaches_the_pane():
    store, link = link_with(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))
    assert "🛑" not in detail(store, link) and "🛑" in detail(store, link, blocklist=["clean.example"])


# ---- in the TUI -------------------------------------------------------------------------------------------------------------------------
def toasts(app):
    return [(n.title, n.severity, n.message) for n in app._notifications]


def explained(app):
    return [t for t in toasts(app) if "確認頁" in t[0]]


def test_creating_a_link_to_a_flagged_target_tells_the_host_what_visitors_will_see(tmp_path):
    async def t(app, pilot, store, mgr, s):
        link = await make_link(app, pilot, store, targets="http://example.com")
        assert await until(lambda: explained(app), pilot)
        title, severity, message = explained(app)[0]
        assert severity == "warning" and "http://example.com" in message and "目標不是 HTTPS" in message
        assert REVIEW_EXPLAIN in message
        assert "🛑 訪客不會被直接轉走" in app._detail.render().plain
    drive(t, tmp_path)


def test_creating_a_link_to_a_fine_target_adds_no_such_toast(tmp_path):
    async def t(app, pilot, store, mgr, s):
        await make_link(app, pilot, store, targets="https://example.com")
        await pilot.pause(0.5)
        assert explained(app) == [] and "🛑" not in app._detail.render().plain
    drive(t, tmp_path)


def test_editing_a_link_so_that_its_target_is_flagged_says_so_and_editing_it_back_does_not(tmp_path):
    async def t(app, pilot, store, mgr, s):
        link = await make_link(app, pilot, store, targets="https://example.com")
        await pilot.press("t")
        await pilot.pause()
        app.screen.query_one("#targets").value = "http://example.com"
        await pilot.click("#ok")
        assert await until(lambda: store.get_link(link.id).spec.variants[0].url == "http://example.com", pilot)
        assert await until(lambda: explained(app), pilot)
        assert "http://example.com" in explained(app)[-1][2]
        before = len(explained(app))
        await pilot.press("t")
        await pilot.pause()
        app.screen.query_one("#targets").value = "https://example.com"
        await pilot.click("#ok")
        assert await until(lambda: store.get_link(link.id).spec.variants[0].url == "https://example.com", pilot)
        await pilot.pause(0.5)
        assert len(explained(app)) == before, "a fine target must not bring the warning back"
        assert "🛑" not in app._detail.render().plain
    drive(t, tmp_path)


def test_the_pane_in_the_tui_follows_the_hosts_blacklist(tmp_path):
    async def t(app, pilot, store, mgr, s):
        await make_link(app, pilot, store, targets="https://example.com")
        assert "🛑" not in app._detail.render().plain
        s.blocklist = ["example.com"]
        app.refresh_detail()
        await pilot.pause(0.2)
        assert "🛑" in app._detail.render().plain
    drive(t, tmp_path)


def test_a_link_made_anyway_to_a_blacklisted_host_still_tells_the_host_what_visitors_will_see(tmp_path):
    """Pressing "create anyway" past the hard block must not mean the visitors skip the page."""
    async def t(app, pilot, store, mgr, s):
        s.blocklist = ["example.com"]
        await pilot.press("n")
        await pilot.pause()
        app.screen.query_one("#targets").value = "https://example.com"
        await pilot.click("#ok")
        await pilot.pause(0.5)
        await pilot.click("#yes")
        assert await until(lambda: any(l.status == "live" for l in store.list_links()), pilot)
        assert await until(lambda: explained(app), pilot)
        assert "https://example.com" in explained(app)[0][2] and "黑名單" in explained(app)[0][2]
    drive(t, tmp_path)
