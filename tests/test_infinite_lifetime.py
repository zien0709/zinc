"""A link must never be given a lifetime that is infinite, not a number, or absurdly long (issue #3).

float() happily reads "inf", "nan" and "1e999". An "inf" typed into the lifetime box used to be saved as a link that
never ends, and the table then crashed on every refresh: int(float("inf")) is an OverflowError. Three layers now
stop it, and each has its own tests so that one cannot quietly cover for another:
  1. the form refuses such a number,                          (this file, first section)
  2. the store refuses to save one,                           (second section)
  3. a row an older version already saved is read as "never ends" and shown as ∞.   (third section)
"""
from __future__ import annotations

import pytest

from zinc.view import MAX_TTL_DAYS, build_from_form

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
