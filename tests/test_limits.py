"""What zinc does not do, written once (docs/data/limits.json), and the proof that each claim is still true.

Three kinds of claim live there, and each rests on something different:
  - "cannot": a test in this file, named test_proof_<id>, that fails on the day the limit stops being true. That is the point: the
    day someone adds the feature, this file breaks, and the list in the README, the website and AGENTS.md has to be changed with it.
  - "inherited": Cloudflare's own rule, with where it says so and the month it was read (and the test of what zinc does about it).
  - "unverified": the exact words, in a file, that say nobody has checked. When someone checks, those words go, and the entry with them.
Every UNVERIFIED marker in zinc/ must be named by an entry, so a new "I wrote this from memory" cannot hide.

The first half is the proofs. The second half checks the checker: each rule is run on a copy that has been spoiled on purpose."""
from __future__ import annotations

import ast
import copy
import dataclasses
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import sync_docs  # noqa: E402
from tests.test_review_page import V, build, client, get, is_review  # noqa: E402
from tests.test_server import run  # noqa: E402
from zinc import options  # noqa: E402
from zinc.geo import Geo  # noqa: E402
from zinc.models import GeoRule, LinkSpec, RouteRule  # noqa: E402
from zinc.options import Settings  # noqa: E402
from zinc.resolver import select_group  # noqa: E402

CJK = re.compile(r"[一-鿿]")
LIMITS = json.loads((ROOT / "docs" / "data" / "limits.json").read_text(encoding="utf-8"))


# ================================================================================ the proofs
def test_proof_rules_do_not_combine():
    """A visitor who matches two kinds of rule gets one group, and no rule can hold two conditions."""
    spec = LinkSpec(mode="plain", variants=[V("D", "https://d.example/")],
                    geo_rules=[GeoRule("TW", [V("GEO", "https://geo.example/")])],
                    route_rules=[RouteRule("device", "ios", [V("IOS", "https://ios.example/")])])
    taiwan = Geo(country="TW", continent="asia", source="header")
    group, variants = select_group(spec, taiwan, device="ios")
    assert (group, [v.name for v in variants]) == ("TW", ["GEO"]), "the first kind that matches decides, and nothing is added to it"
    group, variants = select_group(spec, taiwan, device="ios", order=("device", "geo"))
    assert (group, [v.name for v in variants]) == ("device:ios", ["IOS"])
    for rule in (GeoRule, RouteRule):
        fields = {f.name: f.type for f in dataclasses.fields(rule)}
        assert set(fields) <= {"kind", "match", "variants"}, "a rule gained a field: can it now hold a second condition?"
        assert fields["match"] in (str, "str"), "a rule's condition is one text, not a list or a pair"


def test_proof_zinc_link_in_zinc_link():
    """A target on trycloudflare.com is never forwarded by itself, not even when the host switched every check off on their own screen."""
    target = "https://abc-def.trycloudflare.com/"
    everything_off = Settings(l0_off=list(options._L0_IDS))
    store, link, app, events = build(LinkSpec(mode="plain", variants=[V("A", target)]), settings=everything_off)

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert is_review(r, body) and "abc-def.trycloudflare.com" in body, (r.status, dict(r.headers))
    run(go())
    assert store.stats(link.id)["passes"] == 0


def test_proof_terminal_traditional_chinese():
    """No setting changes the language of the terminal screen: the one language setting belongs to the pages visitors see, and the
    screen never reads the translation table those pages use."""
    wanting = [o for o in options.OPTIONS.values() if "lang" in o.key.lower()]
    assert [(o.key, o.group) for o in wanting] == [("language", "visitor")], wanting
    tree = ast.parse((ROOT / "zinc" / "tui.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported |= {node.module or ""} | {a.name for a in node.names}
        elif isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
    assert not [m for m in imported if m.split(".")[-1] == "i18n"], "the terminal screen reads the visitor pages' translations"
    assert all(CJK.search(o.label) for o in options.OPTIONS.values() if o.group == "visitor"), "a label on the screen is not in Chinese"


def test_proof_target_known_after_gate():
    """A visitor who is let through is handed the real address: it is in the response, and zinc cannot take it back."""
    from tests.test_review_page import CLEAN
    store, link, app, events = build(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))

    async def go():
        async with client(app) as c:
            r, _ = await get(c, f"/{link.token}")
            assert r.status == 302 and r.headers["Location"] == CLEAN
    run(go())


def test_proof_alike_devices_count_once():
    """Same address and browser string: one visitor in the numbers. (The password gate is another matter, see test_access.py.)"""
    from tests.test_review_page import CLEAN
    store, link, app, events = build(LinkSpec(mode="plain", variants=[V("A", CLEAN)]))

    async def go():
        async with client(app) as c:
            await get(c, f"/{link.token}")
            await get(c, f"/{link.token}")                      # the other phone: nothing tells it apart
    run(go())
    assert store.stats(link.id)["uniques"] == 1 and store.stats(link.id)["opens"] == 2


def test_proof_language_version_not_looked_up():
    """The services are asked about what the host typed; an hreflang address found on that page is not among the questions."""
    from tests.test_tunnel_manager import fake_cmd
    from zinc.manager import Manager
    from zinc.reputation import Finding, Provider, Reputation
    from zinc.scan import ScanResult
    from zinc.store import Store
    asked = []

    class Asked(Provider):
        name = "urlhaus"

        async def check(self, url, session):
            asked.append(url)
            return Finding("urlhaus", "ok", "clean")

    async def scanned(urls):
        return {u: ScanResult(url=u, ok=True, final_url=u, hreflang={"ja": "https://other-domain.example/ja"}) for u in urls}

    async def go():
        s = Settings()
        m = Manager(Store(), fake_cmd, scanner=scanned, settings=s, tunnel_timeout=5, reputation=Reputation(s, providers=[Asked(s)]))
        try:
            await m.create(LinkSpec(mode="plain", variants=[V("A", "https://typed.example/")], auto_locale=True), ttl_s=600)
        finally:
            await m.shutdown()
    run(go())
    assert asked == ["https://typed.example/"]


def test_proof_hides_nothing():
    """The page a visitor must confirm names the address they are about to open, and carries the disclaimer."""
    from tests.test_review_page import FLAGGED
    from zinc.i18n import LANGS, tr
    from html import escape
    store, link, app, events = build(LinkSpec(mode="plain", variants=[V("A", FLAGGED)]))

    async def go():
        async with client(app) as c:
            r, body = await get(c, f"/{link.token}")
            assert is_review(r, body)
            assert "flagged.example" in body
            assert any(escape(tr(lang, "disclaimer")) in body for lang in LANGS), "the page does not say that zinc only forwards"
    run(go())


SIGNING_WORDS = ("signtool", "codesign", "notarytool", "productsign", "osslsigncode", "trusted-signing", "import-codesign-certs")


def signing_in(text: str) -> list[str]:
    return [w for w in SIGNING_WORDS if w in text.lower()]


def test_proof_executables_unsigned():
    """No workflow signs or notarizes the programs it builds. The day one does, the sentence on the website is wrong."""
    found = {p.name: signing_in(p.read_text(encoding="utf-8")) for p in (ROOT / ".github" / "workflows").glob("*.yml")}
    assert {name: words for name, words in found.items() if words} == {}


@pytest.mark.parametrize("line,expected", [("run: signtool sign /f cert.pfx zinc.exe", ["signtool"]), ("codesign --sign - zinc", ["codesign"]),
                                           ("xcrun notarytool submit zinc.zip", ["notarytool"]), ("run: sha256sum zinc-linux-x64", [])])
def test_the_signing_check_knows_what_signing_looks_like(line, expected):
    assert signing_in(line) == expected


# ================================================================================ the checker
def good() -> dict:
    pair = lambda en, zh: {"en": en, "zh": zh}  # noqa: E731
    return {
        "schema": 1,
        "kinds": {k: {"title": pair("Title", "標題"), "intro": pair("Intro", "說明")} for k in sync_docs.LIMIT_KINDS},
        "items": [
            {"id": "a-cannot", "kind": "cannot", "title": pair("A cannot", "甲不行"), "text": pair("It cannot.", "它不行。"),
             "proof": {"test": "tests/test_limits.py::test_proof_a_cannot"}},
            {"id": "an-inherited", "kind": "inherited", "title": pair("An inherited", "繼承的"), "text": pair("Cloudflare says so.", "Cloudflare 這麼說。"),
             "proof": {"source": "https://example.com/docs/page", "checked": "2026-11", "test": "tests/test_other.py::test_thing"}},
            {"id": "readme-unchecked", "kind": "unverified", "title": pair("Unchecked", "沒查過"), "text": pair("Nobody did.", "沒人查。"),
             "proof": {"file": "README.md", "text": "nobody has run this", "text_zh": "沒人跑過"}},
            {"id": "code-unchecked", "kind": "unverified", "title": pair("Guessed", "猜的"), "text": pair("A guess.", "是猜的。"),
             "proof": {"file": "zinc/foo.py", "text": "UNVERIFIED: a guess"}},
        ],
    }


def item(limits: dict, ident: str) -> dict:
    return next(i for i in limits["items"] if i["id"] == ident)


def tree(root: Path) -> Path:
    """A repository with exactly what good() rests on."""
    (root / "tests").mkdir()
    (root / "tests" / "test_limits.py").write_text("def test_proof_a_cannot():\n    pass\n", encoding="utf-8")
    (root / "tests" / "test_other.py").write_text("def test_thing():\n    pass\n", encoding="utf-8")
    (root / "zinc").mkdir()
    (root / "zinc" / "foo.py").write_text('"""UNVERIFIED: a guess"""\n', encoding="utf-8")
    region = "<!-- sync:limits -->\n<!-- /sync:limits -->\n"
    (root / "README.md").write_text("nobody has run this\n" + region, encoding="utf-8")
    (root / "README.zh-Hant.md").write_text("沒人跑過\n" + region, encoding="utf-8")
    return root


def test_the_real_limits_file_is_valid_and_every_proof_in_the_repository_is_found():
    assert sync_docs.validate_limits(LIMITS, ROOT) == []


def test_each_kind_has_entries_so_none_of_the_checks_is_vacuous():
    kinds = [i["kind"] for i in LIMITS["items"]]
    assert all(kinds.count(k) >= 3 for k in sync_docs.LIMIT_KINDS), {k: kinds.count(k) for k in sync_docs.LIMIT_KINDS}


def test_the_small_example_the_checks_are_run_on_is_itself_valid(tmp_path):
    assert sync_docs.validate_limits(good()) == []
    assert sync_docs.validate_limits(good(), tree(tmp_path)) == []


def spoiled(fn):
    def make():
        data = good()
        fn(data)
        return data
    return make


BAD_SHAPES = [
    ("schema", spoiled(lambda d: d.update(schema=2)), "schema must be 1"),
    ("no kinds", spoiled(lambda d: d.pop("kinds")), "kinds: needs exactly"),
    ("a fourth kind", spoiled(lambda d: d["kinds"].update(extra={"title": {}, "intro": {}})), "kinds: needs exactly"),
    ("a kind without its intro", spoiled(lambda d: d["kinds"]["cannot"].pop("intro")), "needs title and intro"),
    ("no items", spoiled(lambda d: d.update(items=[])), "non-empty list"),
    ("an id in capitals", spoiled(lambda d: d["items"][0].update(id="A-Cannot")), "lowercase letters"),
    ("an id twice", spoiled(lambda d: d["items"][1].update(id="a-cannot")), "appears twice"),
    ("an unknown kind", spoiled(lambda d: d["items"][0].update(kind="maybe")), "one of"),
    ("an unknown key", spoiled(lambda d: d["items"][0].update(note="x")), "unknown keys"),
    ("a title without Chinese", spoiled(lambda d: d["items"][0]["title"].update(zh="only latin")), "no Chinese"),
    ("a text with markup", spoiled(lambda d: d["items"][0]["text"].update(en="a <b>b</b>")), "one of < > |"),
    ("a text in one language only", spoiled(lambda d: d["items"][0].update(text={"en": "only"})), "needs exactly the keys"),
    ("a proof of a cannot that names another test", spoiled(lambda d: d["items"][0]["proof"].update(test="tests/test_limits.py::test_other")), "must be tests/test_limits.py::test_proof_a_cannot"),
    ("a proof of a cannot with more in it", spoiled(lambda d: d["items"][0]["proof"].update(source="https://example.com/")), "proved by a test, and by nothing else"),
    ("no proof", spoiled(lambda d: d["items"][0].pop("proof")), "proof: needs an object"),
    ("a proof over several lines", spoiled(lambda d: d["items"][2]["proof"].update(text="a\nb")), "one-line text"),
    ("an inherited without the month", spoiled(lambda d: d["items"][1]["proof"].pop("checked")), "needs source and checked"),
    ("a month that does not exist", spoiled(lambda d: d["items"][1]["proof"].update(checked="2026-13")), "YYYY-MM"),
    ("a month written the other way", spoiled(lambda d: d["items"][1]["proof"].update(checked="11/2026")), "YYYY-MM"),
    ("a source without https", spoiled(lambda d: d["items"][1]["proof"].update(source="http://example.com/x")), "https://"),
    ("a source that is not an address", spoiled(lambda d: d["items"][1]["proof"].update(source="Cloudflare docs")), "https://"),
    ("an unverified in the README without its Chinese", spoiled(lambda d: d["items"][2]["proof"].pop("text_zh")), "text_zh goes with README.md"),
    ("an unverified in code with a Chinese", spoiled(lambda d: d["items"][3]["proof"].update(text_zh="x")), "text_zh goes with README.md"),
    ("a file outside the repository", spoiled(lambda d: d["items"][3]["proof"].update(file="../x.py")), "a path inside the repository"),
    ("an absolute path", spoiled(lambda d: d["items"][3]["proof"].update(file="/etc/passwd")), "a path inside the repository"),
]


@pytest.mark.parametrize("make,fragment", [(m, f) for _, m, f in BAD_SHAPES], ids=[n for n, _, _ in BAD_SHAPES])
def test_a_limits_file_with_this_fault_is_refused_in_words(make, fragment):
    problems = sync_docs.validate_limits(make())
    assert any(fragment in p for p in problems), problems


def broken_tree(how: str, root: Path) -> tuple[dict, Path]:
    data, repo = good(), tree(root)
    if how == "the proof test was deleted":
        (repo / "tests" / "test_limits.py").write_text("def test_something_else():\n    pass\n", encoding="utf-8")
    elif how == "the proof test was renamed":
        (repo / "tests" / "test_limits.py").write_text("def test_proof_a_cannot_now():\n    pass\n", encoding="utf-8")
    elif how == "a proof test has no entry":
        (repo / "tests" / "test_limits.py").write_text("def test_proof_a_cannot():\n    pass\n\ndef test_proof_gone():\n    pass\n", encoding="utf-8")
    elif how == "the test of an inherited limit is gone":
        (repo / "tests" / "test_other.py").write_text("def test_else():\n    pass\n", encoding="utf-8")
    elif how == "the README stopped saying it":
        (repo / "README.md").write_text("<!-- sync:limits -->\n<!-- /sync:limits -->\n", encoding="utf-8")
    elif how == "the Chinese README stopped saying it":
        (repo / "README.zh-Hant.md").write_text("<!-- sync:limits -->\n<!-- /sync:limits -->\n", encoding="utf-8")
    elif how == "only the generated list says it":
        region = "<!-- sync:limits -->\nnobody has run this\n<!-- /sync:limits -->\n"
        (repo / "README.md").write_text(region, encoding="utf-8")
    elif how == "the code stopped saying it":
        (repo / "zinc" / "foo.py").write_text('"""checked"""\n', encoding="utf-8")
    elif how == "a marker has no entry":
        (repo / "zinc" / "bar.py").write_text("# UNVERIFIED: something nobody listed\n", encoding="utf-8")
    elif how == "the file is not there":
        (repo / "zinc" / "foo.py").unlink()
    else:
        raise AssertionError(how)
    return data, repo


BAD_TREES = [
    ("the proof test was deleted", "its test is gone"),
    ("the proof test was renamed", "its test is gone"),
    ("a proof test has no entry", "proves a limit that limits.json does not list"),
    ("the test of an inherited limit is gone", "its test is gone"),
    ("the README stopped saying it", "no longer says"),
    ("the Chinese README stopped saying it", "no longer says"),
    ("only the generated list says it", "no longer says"),
    ("the code stopped saying it", "no longer says"),
    ("a marker has no entry", "no 'unverified' entry"),
    ("the file is not there", "does not exist"),
]


@pytest.mark.parametrize("how,fragment", BAD_TREES, ids=[h for h, _ in BAD_TREES])
def test_a_claim_that_lost_what_it_rests_on_is_found(how, fragment, tmp_path):
    data, repo = broken_tree(how, tmp_path)
    problems = sync_docs.validate_limits(data, repo)
    assert any(fragment in p for p in problems), problems


# ================================================================================ what the list becomes
@pytest.fixture(scope="module")
def ctx():
    c = sync_docs.derive(ROOT)
    c["limits"], c["faq"] = LIMITS, sync_docs.load_faq(ROOT)
    return c


def test_the_markdown_list_has_the_three_groups_in_order_and_each_way_of_knowing(ctx):
    for lang in ("en", "zh"):
        out = sync_docs.md_limits({}, ctx, lang)
        heads = [LIMITS["kinds"][k]["title"][lang] for k in sync_docs.LIMIT_KINDS]
        assert [out.index(h) for h in heads] == sorted(out.index(h) for h in heads)
        for it in LIMITS["items"]:
            assert it["title"][lang] in out and it["text"][lang] in out, it["id"]
        assert out.count("\n- ") == len(LIMITS["items"])
    en = sync_docs.md_limits({}, ctx, "en")
    assert "`tests/test_limits.py::test_proof_rules_do_not_combine`" in en
    assert "checked November 2026" in en and "(https://developers.cloudflare.com/" in en
    assert "Not checked. Marked in `zinc/reputation.py`" in en
    assert "2026 年 11 月查證" in sync_docs.md_limits({}, ctx, "zh")


def test_the_list_for_agents_has_the_claims_and_their_ids_and_nothing_else(ctx):
    out = sync_docs.md_limits_agents({}, ctx, "en")
    for it in LIMITS["items"]:
        assert f"**{it['title']['en']}.** {it['text']['en']} (`{it['id']}`)" in out
    assert "A test fails" not in out and "checked" not in out.split("(`")[0]
    assert not CJK.search(out)


def test_the_website_list_has_one_closed_question_per_claim_in_both_languages(ctx):
    out = sync_docs.html_limits(LIMITS, ctx)
    assert out.count('<details class="qa"') == out.count("</details>") == len(LIMITS["items"])
    for it in LIMITS["items"]:
        block = out[out.index(f'id="limit-{it["id"]}"'):]
        block = block[:block.index("</details>")]
        assert 'lang="en"' in block and 'lang="zh-Hant"' in block
    assert out.count('class="lim-kind"') == out.count('class="lim-intro"') == len(sync_docs.LIMIT_KINDS)
    ids = re.findall(r'id="(limit-[^"]+)"', out)
    assert len(ids) == len(set(ids))


def test_a_month_is_written_out_in_each_language():
    assert sync_docs.checked_in("2026-11", "en") == "November 2026"
    assert sync_docs.checked_in("2027-01", "en") == "January 2027"
    assert sync_docs.checked_in("2026-02", "zh") == "2026 年 2 月"


# ================================================================================ the examples AGENTS.md quotes
def test_exactly_five_answers_are_marked_as_the_voice_and_agents_md_quotes_them(ctx):
    marked = [i for i in ctx["faq"]["items"] if i.get("voice") is True]
    assert len(marked) == sync_docs.VOICE_COUNT == 5
    out = sync_docs.md_faq_voice({}, ctx, "en")
    assert out.count("\n\n> **") + 1 == 5
    for i in marked:
        assert sync_docs.fill(i["q"]["en"], "en", ctx) in out
    assert "{tests}" not in out and "{mutants}" not in out, "a placeholder was left in the examples"


def test_the_marking_of_the_voice_examples_is_checked():
    faq = sync_docs.load_faq(ROOT)
    assert [p for p in sync_docs.validate_faq(faq, ROOT) if "voice" in p] == []
    fewer = copy.deepcopy(faq)
    next(i for i in fewer["items"] if i.get("voice")).pop("voice")
    assert any("exactly 5 questions" in p for p in sync_docs.validate_faq(fewer, ROOT))
    odd = copy.deepcopy(faq)
    odd["items"][0]["voice"] = "yes"
    assert any(".voice: true or false" in p for p in sync_docs.validate_faq(odd, ROOT))
