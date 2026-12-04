"""The "try it" screen against the real thing: the same inputs go through zinc's own Python and through docs/sim.js, and what comes
out (the value, or the exact words of the error) must be identical. This is what keeps the pretend screen from drifting away from the
real one: if someone changes a rule in zinc/options.py, view.py or models.py and not in sim.js, this fails and says which input.

Needs node. The settings checked are all of them (every option in the registry, each with a battery of inputs for its kind)."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest

from zinc import options, view
from zinc.models import validate_token

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
NOW = datetime(2026, 11, 29, 12, 0).timestamp()


def py(fn, *args, **kw):
    """What the real code does, in the shape sim_parity.js reports: ok+value, or not-ok+the error's words. Any other exception is a crash."""
    try:
        return {"ok": True, "value": fn(*args, **kw)}
    except ValueError as e:
        return {"ok": False, "msg": str(e)}


def run_js(tmp_path, cases):
    f = tmp_path / "cases.json"
    f.write_text(json.dumps([[c[0], c[1]] for c in cases], ensure_ascii=False), encoding="utf-8")
    r = subprocess.run(["node", str(ROOT / "tests" / "sim_parity.js"), str(f)], capture_output=True, text=True, timeout=120, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b and type(a) is type(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def compare(tmp_path, cases, expected, *, status_only=()):
    got = run_js(tmp_path, cases)
    bad = []
    for case, want, have in zip(cases, expected, got):
        label = f"{case[0]} {json.dumps(case[1], ensure_ascii=False)[:160]}"
        if case[0] in status_only:
            ok = want["ok"] == have["ok"]
        else:
            ok = want["ok"] == have["ok"] and (same(want.get("value"), have.get("value")) if want["ok"] else want["msg"] == have["msg"])
        if not ok:
            bad.append(f"{label}\n    python: {want}\n    sim.js: {have}")
    assert not bad, f"{len(bad)} of {len(cases)} inputs came out differently:\n" + "\n".join(bad[:12])


# ------------------------------------------------------------------------------------------------------------- every setting
def battery(o: options.Opt) -> list:
    lo, hi = o.min, o.max
    common = ["", " ", "  x  ", "x" * 5]
    if o.kind == "bool":
        return ["on", "OFF", "是", "1", "0", "maybe", "", "Y", " yes ", True, False, "開", "關閉", "n"]
    if o.kind in ("int", "float"):
        out = ["5", "5.0", "5.5", "-1", "abc", "", "1e3", "inf", "-inf", "nan", "  7  ", "0x10", "1_000", "+3", "1__0", ".5", "5.", True, "99999999999"]
        for v in (lo, hi):
            if v is not None:
                out += [str(v), str(v - 1), str(v + 1)]
        return out
    if o.kind == "choice":
        return [str(c) for c in o.choices] + [str(c).upper() for c in o.choices] + ["nope", "", " " + str(o.choices[0]) + " "]
    if o.kind == "color":
        return ["#FFF", "#ffffff", "red", "", "#ff", "#12345g", " #abc ", "#abcd"]
    if o.kind == "list":
        pool = list(o.choices) or ["a", "b"]
        return [",".join(pool), " ".join(pool[:2]), "", ", ,", "zzz", pool[:1], ["x", " y "], "  "]
    if o.kind == "map":
        ks, vs = list(o.key_choices) or ["a", "b"], list(o.choices) or ["1", "2"]
        out = [f"{ks[0]}={vs[0]}", f"{ks[0]}={vs[0]}, {ks[-1]}={vs[-1]}", "a", "=", f"{ks[0]}={vs[0]};{ks[-1]}={vs[-1]}", "zzz=1", f"{ks[0]}=zzz", "", {ks[0]: vs[0]}, {"zzz": vs[0]}]
        return out
    if o.kind == "url":
        return ["https://a.example", "http://localhost:8080", "http://example.com", "ftp://x", "https://", "https://u:p@x.com", "https://u@x.com", "",
                " https://x.org/p?q#f ", "x", "https://[::1]/", "http://[::1]:80", "javascript:alert(1)", "HTTPS://A.EXAMPLE", "https://a b", "http://127.0.0.1", "https://a.example/" + "p" * (o.maxlen + 1)]
    if o.kind == "regex":
        return ["a+", "(", "[a-z]", "", "x" * (o.maxlen + 1)]
    return common + ["x" * o.maxlen, "x" * (o.maxlen + 1), "多位元組", "a\nb"]


def test_every_setting_takes_and_refuses_the_same_things_as_the_real_program(tmp_path):
    cases, want = [], []
    for o in options._ALL:
        if o.kind == "regex":
            continue                                # Python's and JavaScript's regex parsers word their complaints differently: next test
        for raw in battery(o):
            cases.append(("coerce", [o.key, raw]))
            want.append(py(o.coerce, raw))
    assert len(cases) > 800
    compare(tmp_path, cases, want)


def test_regex_settings_agree_on_what_is_acceptable_for_the_simple_cases(tmp_path):
    cases, want = [], []
    for o in options._ALL:
        if o.kind == "regex":
            for raw in ("a+", "[a-z]", "", "(", "x" * (o.maxlen + 1)):
                cases.append(("coerce", [o.key, raw]))
                want.append(py(o.coerce, raw))
    assert cases
    compare(tmp_path, cases, want, status_only=("coerce",))


def test_the_settings_screen_shows_every_value_the_way_the_real_one_does(tmp_path):
    from zinc.config import mask
    cases, want = [], []
    for o in options._ALL:
        values = [o.default] + (["abc", "abcdefghij", "abcdefghijk", "😀" * 11, "😀" * 3, ""] if o.secret else [])
        for value in values:
            for width in (28, 40):
                cases.append(("display", [o.key, value, width]))
                want.append({"ok": True, "value": [view.opt_display(o, value, width), view.opt_text(o, value)]})
    assert mask("abcdefghijk")
    compare(tmp_path, cases, want)


# ------------------------------------------------------------------------------------------------------------- the creation form
def test_vanity_suffixes_are_judged_alike(tmp_path):
    texts = ["", "a", "今天不想上班", "a b", "a/b", "a?b", "a#b", "a%b", "a\\b", ".", "..", "...", "x" * 64, "x" * 65, "a\tb", "-_~"]
    want = [py(lambda t=t: validate_token(t) or None) for t in texts]
    compare(tmp_path, [("token", [t]) for t in texts], want)


def test_target_lists_are_split_alike(tmp_path):
    texts = ["", "   ", "https://a.example", "https://a.example https://b.example*3", "! https://a.example", "https://a.example*0", "a*b", "*3", "x*2*3",
             "https://a.example*07", " https://a.example   https://b.example ", "!!", "https://a.example*"] + [" ".join(f"https://h{i}.example" for i in range(30))]
    want = [{"ok": True, "value": [[v.name, v.url, v.weight] for v in view.parse_targets(t)]} for t in texts]
    compare(tmp_path, [("targets", [t]) for t in texts], want)


def test_remaining_time_is_written_alike(tmp_path):
    values = [None, 0, -5, 0.4, 59, 59.9, 60, 3599, 3600, 3661, 86399, 90000, 12.9, 359999]
    want = [{"ok": True, "value": view.fmt_remaining(v)} for v in values]
    compare(tmp_path, [("remaining", [v]) for v in values], want)


def test_the_little_graph_and_the_bars_are_drawn_alike(tmp_path):
    graphs = [[0] * 20, [1] * 20, [0, 1, 2, 3, 4, 5, 6, 7], [1, 4], [1, 3], [5, 1, 0, 2, 8, 3], [0, 0, 1], [2, 3, 5, 7, 9, 11, 13], list(range(20)), []]
    cases = [("spark", [g]) for g in graphs]
    want = [{"ok": True, "value": view.spark(g)} for g in graphs]
    dicts = [{}, {"TW": 5}, {"TW": 6, "JP": 2, "US": 3, "DE": 1}, {k: i + 1 for i, k in enumerate("ABCDEFGHIJ")}, {"asia": 9, "europe": 9, "africa": 1, "oceania": 4, "x": 4, "y": 4, "z": 4},
             {"TW": 0, "JP": 2}, {"north_america": 12, "asia": 1}]
    for d in dicts:
        for width, top in ((12, 5), (12, 7), (6, 3)):
            cases.append(("bars", [d, width, top]))
            want.append({"ok": True, "value": view.bars(d, width=width, top=top)})
    compare(tmp_path, cases, want)


def test_rules_for_places_languages_and_devices_are_read_alike(tmp_path):
    texts = ["", "asia=https://a.example", "TW=https://tw.example https://x.example*2; asia=https://a.example", "lang:ja=https://j.example", "device:ios=https://i.example !",
             "asia=", "asia", "foo:bar=https://x", "LANG:JA=https://j.example", "lang: ja =https://j.example", "  ;  ; ", "a=b=c", "TW=https://a.example;", "device:=https://x"]

    def real(t):
        geo, route = view.parse_rules(t)
        return {"geo": [[g.match, [[v.name, v.url, v.weight] for v in g.variants]] for g in geo],
                "route": [[r.kind, r.match, [[v.name, v.url, v.weight] for v in r.variants]] for r in route]}
    compare(tmp_path, [("rules", [t]) for t in texts], [py(real, t) for t in texts])


def test_opening_times_are_read_alike(tmp_path):
    texts = ["", "+30", "+30m", "+2h", "+1d", "+0", "+-5m", "+x", "+m", "+ 5 m", "+1.5h", "+1_0m", "+inf", "2026-12-25 09:00", "2026-1-5 9:5", "2027-01-05 9:5",
             "2026-11-29 12:00", "2026-11-29 12:01", "2026-13-01 00:00", "2026-02-30 10:00", "tomorrow", "2026-12-25", "2026-12-25  09:00",
             "+nan", "+-inf", "+99999999d", "+1e308d", "+3650d", "+3650.5d", "+3651d", "+87600h", "+5256000m", "+5256001m", "9999-12-31 23:59", "0050-01-01 00:00",
             "2036-11-28 12:00", "2036-12-01 12:00", "2026-11-29 24:00", "2026-11-29 12:60", "+1e2", "+.5h", "+5.h", "+0.0001"]
    compare(tmp_path, [("start", [t, NOW]) for t in texts], [py(view.parse_start, t, NOW) for t in texts])


def test_per_link_overrides_are_checked_alike(tmp_path):
    per_link = [o for o in options._ALL if o.per_link]
    assert per_link
    texts = ["", "  ", "nope=1", "a", "=", "x=1;", "token_length=9"]
    for o in per_link:
        good = str(o.default) if o.kind not in ("bool", "list", "map") else ("on" if o.kind == "bool" else "")
        texts += [f"{o.key}={good}", f"{o.key}=@@@", f"{o.key}={good}; {o.key}=@@@"]
    texts += ["show_preview=off count_seconds=3", "show_preview=off; count_seconds=3", "show_preview=off; nope=3"]
    texts += [f"{[o for o in options._ALL if not o.per_link][0].key}=1"]
    compare(tmp_path, [("overrides", [t]) for t in texts], [py(view.parse_overrides, t) for t in texts])


FORM_BASE = {"mode": "plain", "targets": "https://a.example", "message": "", "geo": "", "locale": False, "ttl": "", "maxo": "", "token": "", "ovr": "", "name": "",
             "password": "", "passes": "", "starts": ""}


def forms():
    def f(**kw):
        return {**FORM_BASE, **kw}
    out = [f(), f(targets=""), f(targets="   "), f(mode="note"), f(mode="note", message="  hi  "), f(mode="note", message="   "), f(mode="count"), f(mode="box"),
           f(mode="door"), f(mode="door", targets="https://a.example https://b.example"), f(mode="door", targets="https://a.example !"), f(mode="door", targets="! !"),
           f(mode="door", targets="!"), f(targets="https://a.example !"), f(targets="!"), f(targets="https://a.example*0 https://b.example"),
           f(targets=" ".join(f"https://h{i}.example" for i in range(7))), f(targets=" ".join(f"https://h{i}.example" for i in range(6))),
           f(targets="ftp://x"), f(targets="example.com"), f(targets="https://"), f(targets="https://a.example*3 https://b.example", locale=True),
           f(token="a"), f(token="a/b"), f(token="x" * 65), f(token=".."), f(token="  今天  "),
           f(name="x" * 40), f(name="x" * 41), f(name="a\nb"), f(name="  trimmed  "),
           f(passes="0"), f(passes="3"), f(passes="x"), f(passes="1000000"), f(passes="1000001"), f(passes="-1"), f(passes=" 5 "),
           f(password="secret"), f(password="x" * 200), f(password="x" * 201),
           f(ttl="30"), f(ttl="0"), f(ttl="-5"), f(ttl="abc"), f(ttl="1e1"), f(ttl="1_0"), f(ttl=" 2.5 "),
           f(maxo="5"), f(maxo="0"), f(maxo="x"), f(maxo="-3"), f(maxo=" 8 "),
           f(geo="asia=https://a.example"), f(geo="TW=https://tw.example; TW=https://x.example"), f(geo="xx=https://x"), f(geo="asia="), f(geo="tw=https://x"),
           f(geo="lang:ja=https://j.example"), f(geo="lang:JA=https://j.example"), f(geo="lang:xx_yy=https://x"), f(geo="device:ios=https://i.example"),
           f(geo="device:tv=https://x"), f(geo="foo:bar=https://x"), f(geo="lang:ja=https://a; lang:ja=https://b"), f(geo="TW=https://a.example !"),
           f(geo="asia=https://a.example; lang:ja=https://j.example; device:ios=https://i.example"),
           f(ovr="show_preview=off"), f(ovr="nope=1"), f(ovr="show_preview=maybe"),
           f(starts="+30m"), f(starts="+0"), f(starts="bad"), f(starts="2026-12-25 09:00"), f(starts="2020-01-01 00:00"),
           f(targets="", geo="asia"), f(passes="x", ttl="abc"), f(token="a/b", name="x" * 41), f(mode="note", token="a/b")]
    return out


def real_form(fm):
    spec, ttl, cap = view.build_from_form(mode=fm["mode"], targets=fm["targets"], message=fm["message"], geo=fm["geo"], auto_locale=fm["locale"], ttl_min=fm["ttl"],
                                          max_opens=fm["maxo"], token=fm["token"], overrides=fm["ovr"], label=fm["name"], password=fm["password"],
                                          max_passes=fm["passes"], starts=fm["starts"], now=NOW)
    vs = lambda group: [[v.name, v.url, v.weight] for v in group]  # noqa: E731
    return {"mode": spec.mode, "variants": vs(spec.variants), "message": spec.message, "token": spec.token, "label": spec.label, "locale": spec.auto_locale,
            "options": spec.options, "hasPassword": bool(spec.pw_hash), "maxPasses": spec.max_passes, "startsAt": spec.starts_at, "ttl": ttl, "cap": cap,
            "geo": [[g.match, vs(g.variants)] for g in spec.geo_rules], "route": [[r.kind, r.match, vs(r.variants)] for r in spec.route_rules]}


def test_the_new_link_form_accepts_and_refuses_the_same_things_with_the_same_words(tmp_path):
    cases = forms()
    want = [py(real_form, fm) for fm in cases]
    assert sum(w["ok"] for w in want) > 15 and sum(not w["ok"] for w in want) > 40          # a battery that exercises both sides
    compare(tmp_path, [("form", [fm, NOW]) for fm in cases], want)


def test_the_form_battery_reaches_every_message_the_form_can_give():
    """So a message added to the real form without a case here is noticed: every ValueError text in build_from_form's reach shows up."""
    messages = {w["msg"].split("：")[0].split("（")[0] for w in (py(real_form, fm) for fm in forms()) if not w["ok"]}
    for expected in ("至少要一個目標網址", "通關上限要是大於 0 的整數", "密碼最長 200 字", "note mode needs a message", "自訂後綴最多 64 字", "名稱最多 40 字，不能有換行",
                     "door mode needs at least 2 doors per group", "weight must be >= 1", "empty url (trap door) only allowed in door mode", "a group cannot be all trap doors",
                     "存活分鐘要是數字", "存活分鐘要大於 0", "人數上限要是正整數", "規則缺少網址", "規則前綴只有 lang: 和 device:", "沒有這個設定", "開放時間看不懂", "開放時間要在未來",
                     "開放時間已經過了，請填未來的時間", "重複的規則", "裝置只能是 ios", "語言要像 ja 或 zh-tw"):
        assert any(m.startswith(expected) for m in messages), f"no case in the battery gives {expected!r}"


def test_the_real_integer_settings_no_longer_crash_on_infinity():
    """Found by this very comparison: int(float('inf')) is an OverflowError, which the settings screen did not catch."""
    for o in options._ALL:
        if o.kind == "int":
            with pytest.raises(ValueError, match="要是整數"):
                o.coerce("inf")
            return
    pytest.fail("no integer setting")
