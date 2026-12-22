"""tools/weight.py counts what a visitor downloads to open the website, and the build fails when that grows past the budget.

The counting is tested on small made-up sites where every byte is known, because a counter that is a little wrong would pass the real site
and prove nothing; then the real site is held to its budget, and the website's own FAQ answer is held to the same two numbers."""
from __future__ import annotations

import gzip
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEIGHT_PY = ROOT / "tools" / "weight.py"


def load():
    spec = importlib.util.spec_from_file_location("zinc_weight_for_tests", WEIGHT_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


W = load()

PAGE = """<!doctype html><html><head>
<link rel="canonical" href="https://example.invalid/">
<link rel="icon" href="assets/icon.svg">
<link rel="preload" href="fonts/latin.woff2" as="font">
<link rel="stylesheet" href="style.css">
<script defer src="app.js"></script>
</head><body>hello</body></html>"""


def make_site(root: Path, **sizes: int) -> Path:
    """A site whose text is highly compressible and whose fonts are not, so a counter that forgets to compress, or compresses a font, is off."""
    docs = root / "docs"
    (docs / "fonts").mkdir(parents=True)
    (docs / "assets").mkdir()
    (docs / "data").mkdir()
    (docs / "index.html").write_text(PAGE, encoding="utf-8")
    (docs / "style.css").write_text("a { color: red }\n" * 400, encoding="utf-8")
    (docs / "assets" / "icon.svg").write_text("<svg/>" * 50, encoding="utf-8")
    (docs / "app.js").write_text('fetch("data/list.json"); // ' + "x" * 3000, encoding="utf-8")
    (docs / "data" / "list.json").write_text(json.dumps({"rows": ["row"] * 500}), encoding="utf-8")
    (docs / "data" / "never-asked-for.json").write_text("{}" * 9000, encoding="utf-8")
    (docs / "fonts" / "latin.woff2").write_bytes(os.urandom(sizes.get("latin", 1000)))
    (docs / "fonts" / "hand-zh.woff2").write_bytes(os.urandom(sizes.get("zh", 5000)))
    return docs


def zipped(path: Path) -> int:
    return len(gzip.compress(path.read_bytes(), 6, mtime=0))


def test_text_is_counted_compressed_and_fonts_as_they_are(tmp_path):
    docs = make_site(tmp_path)
    rep = W.report(docs)
    names = [n for n, _ in rep["en"]["files"]]
    assert sorted(names) == sorted(["index.html", "app.js", "assets/icon.svg", "style.css", "data/list.json", "fonts/latin.woff2"])
    expected = sum(zipped(docs / n) for n in ("index.html", "app.js", "assets/icon.svg", "style.css", "data/list.json")) + 1000
    assert rep["en"]["total"] == expected
    raw = sum((docs / n).stat().st_size for n in names)
    assert rep["en"]["total"] < raw / 2, "the text is highly compressible: a counter that does not compress would be off by a mile"


def test_only_the_chinese_page_pays_for_the_chinese_font(tmp_path):
    docs = make_site(tmp_path, latin=1000, zh=5000)
    rep = W.report(docs)
    assert "fonts/hand-zh.woff2" not in [n for n, _ in rep["en"]["files"]]
    assert "fonts/hand-zh.woff2" in [n for n, _ in rep["zh-Hant"]["files"]]
    assert rep["zh-Hant"]["total"] - rep["en"]["total"] == 5000


def test_a_data_file_is_counted_when_a_script_fetches_it_and_not_otherwise(tmp_path):
    docs = make_site(tmp_path)
    names = [n for n, _ in W.report(docs)["en"]["files"]]
    assert "data/list.json" in names and "data/never-asked-for.json" not in names
    (docs / "app.js").write_text("// no fetch any more", encoding="utf-8")
    assert "data/list.json" not in [n for n, _ in W.report(docs)["en"]["files"]]


def test_the_stylesheet_the_icon_and_every_script_are_found_in_the_page_and_a_link_to_somewhere_else_is_not(tmp_path):
    docs = make_site(tmp_path)
    (docs / "second.js").write_text('fetch("data/list.json")', encoding="utf-8")
    (docs / "index.html").write_text(PAGE.replace('<script defer src="app.js"></script>',
                                                  '<script defer src="app.js"></script><script defer src="second.js"></script>'), encoding="utf-8")
    names = [n for n, _ in W.report(docs)["en"]["files"]]
    assert {"style.css", "assets/icon.svg", "app.js", "second.js"} <= set(names)
    assert not any("example.invalid" in n for n in names), "the canonical link is an address, not a download"
    assert names.count("index.html") == 1 and names.count("data/list.json") == 1, "a file two scripts ask for is downloaded once"


def test_a_file_the_page_points_to_that_is_missing_is_an_error_and_not_a_lighter_page(tmp_path):
    docs = make_site(tmp_path)
    (docs / "style.css").unlink()
    with pytest.raises(FileNotFoundError, match="style.css"):
        W.first_view(docs, "en")
    assert W.main(["--docs", str(docs)]) == 2


def test_the_budget_is_a_ceiling_that_equal_still_meets():
    rep = {"en": {"files": [("a.js", 100), ("big.woff2", 900), ("b.css", 50)], "total": 1050, "budget": 1050}}
    assert W.over_budget(rep) == []
    rep["en"]["total"] = 1051
    problems = W.over_budget(rep)
    assert len(problems) == 1 and "en page" in problems[0] and "big.woff2" in problems[0]


def test_check_fails_the_command_only_when_asked_and_only_over_budget(tmp_path, capsys, monkeypatch):
    docs = make_site(tmp_path)
    monkeypatch.setitem(W.BUDGET, "en", 10)
    assert W.main(["--docs", str(docs)]) == 0, "without --check the numbers are only printed"
    assert W.main(["--docs", str(docs), "--check"]) == 1
    assert "over the wire" in capsys.readouterr().err
    monkeypatch.setitem(W.BUDGET, "en", 10_000_000)
    monkeypatch.setitem(W.BUDGET, "zh-Hant", 10_000_000)
    assert W.main(["--docs", str(docs), "--check"]) == 0


def test_the_real_pages_are_under_their_budgets():
    rep = W.report()
    problems = W.over_budget(rep)
    assert not problems, "; ".join(problems) + ". Make the page lighter, or change BUDGET here and the two numbers in the FAQ answer `light` together."
    assert rep["en"]["total"] < rep["zh-Hant"]["total"], "the Chinese page also carries the handwriting font"


def test_the_command_line_runs_on_the_real_site_and_prints_both_pages():
    r = subprocess.run([sys.executable, str(WEIGHT_PY), "--check"], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert "en: " in r.stdout and "zh-Hant: " in r.stdout and "martian-mono-latin.woff2" in r.stdout


def test_the_faq_answer_quotes_the_budgets_the_build_enforces():
    faq = json.loads((ROOT / "docs" / "data" / "faq.json").read_text(encoding="utf-8"))
    item = next(i for i in faq["items"] if i["id"] == "light")
    for lang in ("en", "zh"):
        text = item["a"][lang]
        for budget in W.BUDGET.values():
            assert f"{budget // 1000} KB" in text, f"the {lang} answer must say the {budget // 1000} KB budget that tools/weight.py enforces"


def test_the_faq_answer_says_how_big_the_chinese_font_is_and_it_is():
    """The font is cut again whenever the Chinese text gains a character, so its size drifts; the answer says "270 KB or so" and the file stays near it."""
    size = (ROOT / "docs" / "fonts" / "iansui-zh.woff2").stat().st_size
    assert abs(size - 270_000) <= 15_000, f"the handwriting font is {size} bytes now: change 'about 270 KB' in the FAQ answer `light`, English and Chinese"
    faq = json.loads((ROOT / "docs" / "data" / "faq.json").read_text(encoding="utf-8"))
    item = next(i for i in faq["items"] if i["id"] == "light")
    assert "270 KB or so" in item["a"]["en"] and "約 270 KB" in item["a"]["zh"]


# What the answer compares the page with: the 2025 Web Almanac of the HTTP Archive (crawl of July 2025, bytes transferred, home pages).
# Both numbers are read off its charts: the median home page on a phone (2,559 KB) and the 10th percentile of home pages (589 KB).
ALMANAC_MEDIAN_PHONE_HOME_PAGE = 2_559_000
ALMANAC_LIGHTEST_TENTH_OF_HOME_PAGES = 589_000


def faq_light():
    faq = json.loads((ROOT / "docs" / "data" / "faq.json").read_text(encoding="utf-8"))
    return next(i for i in faq["items"] if i["id"] == "light")["a"]


def test_the_faq_answer_states_what_the_tool_measures_and_how_that_compares_with_the_web_s_median():
    """The brag is only worth making while it is true, so every figure in it that the page decides is read from the page: the size,
    the number of requests, and the two comparisons. When the page grows past one of them, this fails and says which sentence to change."""
    rep = W.report()["en"]
    total, requests = rep["total"], len(rep["files"])
    answer = faq_light()
    assert abs(total - 220_000) <= 8_000, f"the English page is {total} bytes now: change 'about 220 KB' in the FAQ answer `light`"
    assert "about 220 KB" in answer["en"] and "約 220 KB" in answer["zh"]
    assert f"in {requests} requests" in answer["en"] and f"{requests} 個請求" in answer["zh"], f"the page opens with {requests} files now"
    times = round(ALMANAC_MEDIAN_PHONE_HOME_PAGE / total)
    assert times == 12, f"the page is 1/{times} of the median phone home page now: change 'a twelfth' / '十二分之一' in the FAQ answer `light`"
    assert "a twelfth of the median phone home page" in answer["en"] and "手機首頁中位數的十二分之一" in answer["zh"]
    assert total < ALMANAC_LIGHTEST_TENTH_OF_HOME_PAGES, "the page is no longer lighter than the lightest tenth: say so in the FAQ answer `light`"
    assert "lighter than the lightest tenth" in answer["en"] and "比「最輕的那一成」還輕" in answer["zh"]
    for text in (answer["en"], answer["zh"]):
        assert f"{ALMANAC_MEDIAN_PHONE_HOME_PAGE / 1_000_000:.2f} MB" in text and f"{ALMANAC_LIGHTEST_TENTH_OF_HOME_PAGES // 1000} KB" in text


def test_the_faq_answer_names_its_source_and_says_what_the_comparison_is_and_is_not():
    """Three things were wrong or missing in the first version of this answer: it did not say where the median came from, it said the
    project's page on GitHub "says the same few sentences" (it is a code browser; it does another job), and it did not say that its
    own numbers are single lab runs. Each is pinned, in both languages."""
    answer = faq_light()
    for needle in ("Web Almanac", "July 2025", "not a ranking", "single runs", "code browser"):
        assert needle in answer["en"], f"the English answer must say: {needle}"
    for needle in ("Web Almanac", "2025 年 7 月", "不是排名", "單次測試", "程式碼瀏覽器"):
        assert needle in answer["zh"], f"the Chinese answer must say: {needle}"
    for banned in ("like-for-like", "the same few sentences", "same sentences"):
        assert banned not in answer["en"], f"the GitHub page is not a like-for-like comparison: {banned!r}"
    for banned in ("公平比較", "同樣那幾句話"):
        assert banned not in answer["zh"], f"the GitHub page is not a like-for-like comparison: {banned!r}"
