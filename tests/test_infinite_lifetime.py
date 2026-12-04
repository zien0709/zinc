"""A link must never be given a lifetime that is infinite, not a number, or absurdly long (issue #3).

float() happily reads "inf", "nan" and "1e999". An "inf" typed into the lifetime box used to be saved as a link that
never ends, and the table then crashed on every refresh: int(float("inf")) is an OverflowError. Three layers now
stop it, and each has its own tests so that one cannot quietly cover for another:
  1. the form refuses such a number,                          (this file, first section)
  2. the store refuses to save one,                           (second section)
  3. a row an older version already saved is read as "never ends" and shown as ∞.   (third section)
"""
from __future__ import annotations

import math
import time

import pytest

from tests.test_server import client, hdr, run
from tests.test_tui import cell, drive, make_link
from zinc.models import LinkSpec, Variant
from zinc.server import make_app
from zinc.store import Store
from zinc.view import MAX_TTL_DAYS, build_from_form, fmt_remaining, state_label

TARGET = "https://example.com"


def ttl_of(text: str):
    return build_from_form(mode="plain", targets=TARGET, ttl_min=text)[1]


# ---- 1. the form
@pytest.mark.parametrize("text", ["inf", "-inf", "+inf", "Infinity", "nan", "NaN", "1e999", "-1e999"])
def test_the_form_refuses_a_lifetime_that_is_not_a_finite_number(text):
    with pytest.raises(ValueError, match="確切的數字"):
        ttl_of(text)


@pytest.mark.parametrize("text", ["5256001", "99999999", "1e12", "1e300"])
def test_the_form_refuses_a_lifetime_longer_than_ten_years(text):
    with pytest.raises(ValueError, match="太大了"):
        ttl_of(text)


def test_the_form_accepts_up_to_exactly_ten_years_and_not_one_minute_more():
    assert MAX_TTL_DAYS == 3650
    assert ttl_of("5256000") == 3650 * 86400                       # 3650 days of 1440 minutes
    with pytest.raises(ValueError, match="太大了"):
        ttl_of("5256000.5")


@pytest.mark.parametrize("text, seconds", [("30", 1800.0), ("0.5", 30.0), (" 60 ", 3600.0), ("1e2", 6000.0)])
def test_the_form_still_turns_ordinary_minutes_into_seconds(text, seconds):
    assert ttl_of(text) == seconds


def test_an_empty_lifetime_box_still_means_never_and_a_zero_or_negative_one_is_still_refused():
    assert ttl_of("") is None and ttl_of("   ") is None
    for text in ("0", "-5"):
        with pytest.raises(ValueError, match="大於 0"):
            ttl_of(text)
    with pytest.raises(ValueError, match="要是數字"):
        ttl_of("soon")


def test_the_refusals_tell_the_person_how_to_get_what_they_probably_wanted():
    for text in ("inf", "99999999"):
        with pytest.raises(ValueError, match="留空"):
            ttl_of(text)


# ---- 2. the store
def fresh(ttl_s=None, now=1000.0, mode="plain"):
    """A store with one link in it, made the way the manager makes one."""
    store = Store()
    spec = build_from_form(mode=mode, targets=TARGET)[0]
    return store, store.create_link(spec, ttl_s=ttl_s, now=now)


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
def test_the_store_will_not_create_a_link_whose_lifetime_is_not_a_finite_number(bad):
    store = Store()
    spec = build_from_form(mode="plain", targets=TARGET)[0]
    with pytest.raises(ValueError, match="ttl_s"):
        store.create_link(spec, ttl_s=bad)
    assert store.list_links() == []                                # and nothing half-made is left behind


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
def test_the_store_will_not_move_an_expiry_to_a_time_that_is_not_a_finite_number(bad):
    store, link = fresh(ttl_s=60)
    with pytest.raises(ValueError, match="expires_at"):
        store.set_expiry(link.id, bad)
    with pytest.raises(ValueError, match="seconds"):
        store.extend(link.id, bad, now=1000.0)
    assert store.get_link(link.id).expires_at == 1060.0            # the link is exactly as it was


def test_the_store_still_takes_no_limit_and_ordinary_numbers():
    store, link = fresh()
    assert link.expires_at is None
    store.set_expiry(link.id, 5000.0)
    assert store.get_link(link.id).expires_at == 5000.0
    store.extend(link.id, 600, now=1000.0)
    assert store.get_link(link.id).expires_at == 5600.0
    store.set_expiry(link.id, None)
    assert store.get_link(link.id).expires_at is None
    assert fresh(ttl_s=60)[1].expires_at == 1060.0


# ---- 3. a link an older version already saved with an infinite lifetime
def with_old_infinite_row():
    store, link = fresh()
    store._db.execute("UPDATE links SET expires_at=?", (math.inf,))     # what version 0.1.2 wrote when "inf" was typed
    store._db.commit()
    return store, link


def test_a_link_saved_with_an_infinite_lifetime_is_read_as_one_that_never_ends():
    store, link = with_old_infinite_row()
    for got in (store.get_link(link.id), store.list_links()[0]):    # the table reads through list_links
        assert got.expires_at is None and got.remaining(time.time()) is None


def test_the_display_never_does_arithmetic_on_an_infinite_time():
    for seconds in (None, math.inf, -math.inf, math.nan):
        assert fmt_remaining(seconds) == "∞"
    assert [fmt_remaining(s) for s in (0, -5, 59, 600, 3599, 3600, 7260)] == ["00:00", "00:00", "00:59", "10:00", "59:59", "1h00m", "2h01m"]


def test_the_state_label_of_such_a_link_does_not_crash_either():
    store, link = with_old_infinite_row()
    assert state_label(store.get_link(link.id), time.time(), 0)


def test_the_table_survives_such_a_link_and_shows_it_as_unlimited(tmp_path):
    async def t(app, pilot, store, *_):
        await make_link(app, pilot, store)
        store._db.execute("UPDATE links SET expires_at=?", (math.inf,))
        store._db.commit()
        app.refresh_all()                                           # this is the line the traceback in issue #3 points at
        assert cell(app, "剩餘") == "∞"
    drive(t, tmp_path)


@pytest.mark.parametrize("mode, ua", [("note", "Mozilla/5.0 Test"), ("plain", "curl/8.5.0")])
def test_a_visitor_can_still_open_such_a_link(mode, ua):
    """The note page prints the end time and the plain-text answer to curl prints the seconds left; both did arithmetic on it."""
    store = Store()
    link = store.create_link(LinkSpec(mode=mode, variants=[Variant("A", TARGET, 1)], message="hello"), now=1000.0)
    store._db.execute("UPDATE links SET expires_at=?", (math.inf,))
    store._db.commit()
    store.set_status(link.id, "live")
    app = make_app(store, link.id, clock=lambda: 1000.0)

    async def go():
        async with client(app) as c:
            r = await c.get(f"/{link.token}", headers=hdr(ua=ua), allow_redirects=False)
            assert r.status == 200, (r.status, await r.text())
    run(go())
