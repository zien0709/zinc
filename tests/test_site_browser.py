"""The website in a real browser (Chromium through Playwright). Skipped when Playwright or its browser is not installed:

    pip install playwright && playwright install chromium

What test_site.py and site_pure.js cannot see: that the page really switches language, remembers it, shows the right
install steps for the chosen system, copies, draws a release from data/site.json, refuses a link that does not point at this
repository, never turns data into markup, and never asks another server for anything."""
from __future__ import annotations

import copy
import http.server
import json
import re
import shutil
import socketserver
import threading
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
BASE = "https://github.com/zien0709/zinc/releases/download/v0.1.0/"


def asset(name, kind, os_="", size=1_000_000, tool="pyinstaller", experimental=False, arch="x64", url=None):
    return {"name": name, "size": size, "url": url or BASE + name, "sha256": ("%064x" % (abs(hash(name)) % 16**64)),
            "os": os_, "arch": arch, "kind": kind, "tool": tool, "experimental": experimental}


def release(extra=()):
    return {"tag": "v0.1.0", "name": "zinc v0.1.0", "url": "https://github.com/zien0709/zinc/releases/tag/v0.1.0",
            "published": "2026-11-27T03:00:00Z", "prerelease": False,
            "assets": [asset("zinc-linux-x64", "binary", "linux"), asset("zinc-windows-x64.exe", "binary", "windows"),
                       asset("zinc-macos-arm64", "binary", "macos", arch="arm64"),
                       asset("zinc-nuitka-linux-x64", "binary", "linux", tool="nuitka", experimental=True),
                       asset("SHA256SUMS.txt", "checksums"), asset("REPORT.md", "report"), *extra]}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """Serves a copy of docs/ whose data/site.json a test may replace."""
    root = tmp_path_factory.mktemp("site")
    shutil.copytree(DOCS, root / "docs")
    served = root / "docs"

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(served), **k)

        def log_message(self, *a):
            pass

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield type("S", (), {"url": f"http://127.0.0.1:{srv.server_address[1]}", "site_json": served / "data" / "site.json",
                         "original": (served / "data" / "site.json").read_bytes()})
    srv.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:                                           # noqa: BLE001  (no browser installed: not a failure)
            pytest.skip(f"Chromium is not available: {e}")
        yield b
        b.close()


@pytest.fixture
def open_page(browser, server):
    """open_page(site=None|dict, lang='en-US', width=1280, scheme='light') -> (page, problems)"""
    contexts = []

    def go(site=None, locale="en-US", width=1280, scheme="light", path="index.html", visit=True, motion=False):
        server.site_json.write_bytes(server.original if site is None else json.dumps(site).encode())
        ctx = browser.new_context(viewport={"width": width, "height": 900}, locale=locale, color_scheme=scheme,
                                  reduced_motion="no-preference" if motion else "reduce")
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=server.url)
        contexts.append(ctx)
        page = ctx.new_page()
        problems = []
        page.on("console", lambda m: problems.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("request", lambda r: problems.append(f"asked another server: {r.url}")
                if not r.url.startswith(server.url) and not r.url.startswith("data:") else None)
        page.on("dialog", lambda d: (problems.append(f"dialog: {d.message}"), d.dismiss()))
        if visit:
            page.goto(f"{server.url}/{path}")
            page.wait_for_load_state("networkidle")
        return page, problems

    go.server_url = server.url
    yield go
    for c in contexts:
        c.close()
    server.site_json.write_bytes(server.original)


def wait_until(page, js, timeout=4.0):
    """Polls an expression with evaluate(). (page.wait_for_function() would need 'unsafe-eval', which the page's policy refuses.)"""
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if page.evaluate(js):
            return
        page.wait_for_timeout(40)
    raise AssertionError(f"still false after {timeout}s: {js}")


def fake_site(release_=None, channels=None, stars=None):
    site = json.loads(Path(DOCS / "data" / "site.json").read_text(encoding="utf-8"))
    site["release"] = release_
    if channels is not None:
        site["channels"] = channels
    if stars is not None:
        site["stars"] = stars
    return site


# ---------------------------------------------------------------------------------------------------- loading
def test_the_page_loads_clean_in_both_languages_and_asks_no_other_server_for_anything(open_page):
    for locale in ("en-US", "zh-TW"):
        page, problems = open_page(locale=locale)
        assert problems == []
        assert page.locator("h1").first.is_visible()


def test_the_page_follows_the_browsers_language_until_told_otherwise(open_page):
    page, _ = open_page(locale="zh-TW")
    assert page.evaluate("document.documentElement.lang") == "zh-Hant"
    page, _ = open_page(locale="en-US")
    assert page.evaluate("document.documentElement.lang") == "en"
    page, _ = open_page(locale="ja-JP")
    assert page.evaluate("document.documentElement.lang") == "en"


def test_only_one_language_is_visible_at_a_time(open_page):
    page, _ = open_page(locale="en-US")
    assert page.locator('#features h2 [lang="en"]').first.is_visible()
    assert not page.locator('#features h2 [lang="zh-Hant"]').first.is_visible()
    page.click('[data-set-lang="zh-Hant"]')
    assert page.locator('#features h2 [lang="zh-Hant"]').first.is_visible()
    assert not page.locator('#features h2 [lang="en"]').first.is_visible()
    # the language buttons themselves stay readable in both
    assert page.locator('[data-set-lang="en"]').is_visible() and page.locator('[data-set-lang="zh-Hant"]').is_visible()


def test_the_chosen_language_survives_a_reload_and_beats_the_browser_language(open_page):
    page, _ = open_page(locale="en-US")
    page.click('[data-set-lang="zh-Hant"]')
    assert page.locator('[data-set-lang="zh-Hant"]').get_attribute("aria-pressed") == "true"
    page.reload()
    assert page.evaluate("document.documentElement.lang") == "zh-Hant"
    page.click('[data-set-lang="en"]')
    page.reload()
    assert page.evaluate("document.documentElement.lang") == "en"
    assert page.title() != ""


def test_the_tab_title_follows_the_language(open_page):
    page, _ = open_page(locale="en-US")
    en = page.title()
    page.click('[data-set-lang="zh-Hant"]')
    assert page.title() != en


def test_the_theme_button_flips_and_remembers_it(open_page):
    page, _ = open_page(scheme="light")
    assert page.locator("#theme").get_attribute("aria-pressed") == "false"
    page.click("#theme")
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    assert page.locator("#theme").get_attribute("aria-pressed") == "true"
    page.reload()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") != "rgb(217, 223, 227)"      # really dark, not just labelled


def test_the_dark_scheme_of_the_system_is_followed_without_a_stored_choice(open_page):
    page, _ = open_page(scheme="dark")
    assert page.locator("#theme").get_attribute("aria-pressed") == "true"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") != "rgb(217, 223, 227)"


# ---------------------------------------------------------------------------------------------------- the hero
def test_another_one_makes_a_new_demo_link_in_the_same_shape(open_page):
    import re
    page, _ = open_page()
    seen = set()
    for _ in range(6):
        page.click("#again")
        host, key = page.inner_text("#demo-host"), page.inner_text("#demo-key")
        assert re.fullmatch(r"[a-z]+(-[a-z]+){3}", host), host
        assert re.fullmatch(r"[A-Za-z0-9_-]{12}", key), key
        seen.add((host, key))
    assert len(seen) == 6


def test_copy_puts_the_command_on_the_clipboard_and_says_so_briefly(open_page):
    page, _ = open_page()
    btn = page.locator('[data-copy="#hero-cmd"]')
    btn.click()
    assert page.evaluate("navigator.clipboard.readText()") == "pipx install zinc-link"
    assert "copied" in btn.get_attribute("class")
    wait_until(page, "!document.querySelector('[data-copy=\"#hero-cmd\"]').classList.contains('copied')")


# ---------------------------------------------------------------------------------------------------- install
def panel_visible(page, os_):
    return page.locator(f'#install [data-os-panel="{os_}"]').first.is_visible()


def test_the_install_steps_follow_the_chosen_system(open_page):
    page, _ = open_page()
    for pick in ("macos", "windows", "linux"):
        page.click(f'#install [role="radio"][data-os="{pick}"]')
        assert page.locator(f'#install [role="radio"][data-os="{pick}"]').get_attribute("aria-checked") == "true"
        for other in ("macos", "windows", "linux"):
            assert panel_visible(page, other) == (other == pick), (pick, other)


def test_choosing_a_system_in_one_place_changes_it_in_the_other_too(open_page):
    page, _ = open_page()
    page.click('#install [role="radio"][data-os="windows"]')
    assert page.locator('#download [role="radio"][data-os="windows"]').get_attribute("aria-checked") == "true"


def test_the_system_is_guessed_from_the_browser(browser, server):
    for ua, expected in (("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120", "windows"),
                         ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/120", "macos"),
                         ("Mozilla/5.0 (X11; Linux x86_64) Chrome/120", "linux")):
        ctx = browser.new_context(user_agent=ua)
        page = ctx.new_page()
        page.goto(f"{server.url}/index.html")
        assert page.evaluate("document.documentElement.dataset.os") == expected, ua
        ctx.close()


def test_the_arrow_keys_move_between_systems_and_between_tabs(open_page):
    page, _ = open_page()
    page.click('#install [role="radio"][data-os="macos"]')
    page.keyboard.press("ArrowRight")
    assert page.evaluate("document.documentElement.dataset.os") == "windows"
    page.keyboard.press("End")
    assert page.evaluate("document.documentElement.dataset.os") == "linux"
    page.click("#tab-pipx")
    page.keyboard.press("ArrowRight")
    assert page.locator("#tab-file").get_attribute("aria-selected") == "true"
    assert page.locator("#pane-file").is_visible() and not page.locator("#pane-pipx").is_visible()
    page.keyboard.press("Home")
    assert page.locator("#tab-pipx").get_attribute("aria-selected") == "true"


def test_exactly_one_tab_is_reachable_by_the_tab_key_in_each_list(open_page):
    page, _ = open_page()
    for lst in ("#install .tabs", "#screens .tabs"):
        assert page.locator(f'{lst} [role="tab"][tabindex="0"]').count() == 1, lst


def test_the_screens_switch_and_every_picture_loads(open_page):
    page, _ = open_page()
    for name in ("list", "new", "settings"):
        page.click(f"#tab-{name}")
        shot = page.locator(f"#shot-{name}")
        assert shot.is_visible()
        for other in {"list", "new", "settings"} - {name}:
            assert not page.locator(f"#shot-{other}").is_visible()
        img = shot.locator("img:visible").first
        img.scroll_into_view_if_needed()
        for _ in range(100):
            if img.evaluate("i => i.complete && i.naturalWidth > 0"):
                break
            page.wait_for_timeout(40)
        assert img.evaluate("i => i.complete && i.naturalWidth > 0"), f"the {name} picture did not load"


# ---------------------------------------------------------------------------------------------------- release and channels
def test_without_release_data_the_page_says_so_and_shows_no_files(open_page):
    page, _ = open_page()
    assert page.locator("#rel-empty").is_visible() and not page.locator("#rel-body").is_visible()


def test_a_release_shows_the_file_for_the_chosen_system_with_its_checksum(open_page):
    page, problems = open_page(fake_site(release()))
    assert page.locator("#rel-empty").is_hidden() and page.locator("#rel-body").is_visible()
    assert page.inner_text("#rel-tag") == "v0.1.0"
    page.click('#download [role="radio"][data-os="windows"]')
    links = page.locator("#rel-files a[href]")
    hrefs = [links.nth(i).get_attribute("href") for i in range(links.count())]
    assert BASE + "zinc-windows-x64.exe" in hrefs
    assert BASE + "zinc-linux-x64" not in hrefs and BASE + "zinc-macos-arm64" not in hrefs
    assert "zinc-windows-x64.exe" in page.inner_text("#rel-files")
    page.click('#download [role="radio"][data-os="linux"]')
    assert BASE + "zinc-linux-x64" in [page.locator("#rel-files a[href]").nth(i).get_attribute("href")
                                       for i in range(page.locator("#rel-files a[href]").count())]
    assert problems == []


def test_experimental_builds_wait_behind_a_fold_and_the_checksum_file_is_linked(open_page):
    page, _ = open_page(fake_site(release()))
    page.click('#download [role="radio"][data-os="linux"]')
    assert page.locator("#rel-more").is_visible() and not page.locator("#rel-more-files").is_visible()
    page.click("#rel-more summary")
    assert "zinc-nuitka-linux-x64" in page.inner_text("#rel-more-files")
    extra = page.locator("#rel-extra a[href]")
    assert BASE + "SHA256SUMS.txt" in [extra.nth(i).get_attribute("href") for i in range(extra.count())]


def test_a_file_that_does_not_live_in_this_repository_is_never_linked(open_page):
    bad = [asset("zinc-linux-x64-evil", "binary", "linux", url="https://evil.example/zinc-linux-x64"),
           asset("zinc-linux-x64-js", "binary", "linux", url="javascript:alert(1)"),
           asset("zinc-linux-x64-other", "binary", "linux", url="https://github.com/someone-else/zinc/releases/download/v1/x"),
           asset("zinc-linux-x64-http", "binary", "linux", url="http://github.com/zien0709/zinc/releases/download/v1/x"),
           asset("zinc-linux-x64-dots", "binary", "linux", url="https://github.com/zien0709/zinc/../../evil/x")]
    page, problems = open_page(fake_site(release(bad)))
    page.click('#download [role="radio"][data-os="linux"]')
    page.click("#rel-more summary")
    hrefs = page.evaluate("[...document.querySelectorAll('#rel a[href]')].map(a => a.href)")
    assert hrefs and all(h.startswith("https://github.com/zien0709/zinc/") and "/../" not in h for h in hrefs), hrefs
    assert not any("evil" in h or h.startswith(("javascript:", "http:")) for h in hrefs)
    assert problems == []


def test_a_release_whose_own_link_is_foreign_is_not_shown_at_all(open_page):
    rel = release()
    rel["url"] = "https://evil.example/release"
    page, _ = open_page(fake_site(rel))
    assert page.locator("#rel-empty").is_visible() and not page.locator("#rel-body").is_visible()


def test_a_release_with_no_build_for_the_system_says_to_use_pipx(open_page):
    rel = release()
    rel["assets"] = [a for a in rel["assets"] if a["os"] != "macos"]
    page, _ = open_page(fake_site(rel))
    page.click('#download [role="radio"][data-os="macos"]')
    assert "pipx" in page.inner_text("#rel-files")


def test_text_from_the_data_file_becomes_text_never_markup(open_page):
    payload = '<img src=x onerror="document.title=\'pwned\'"><script>document.title="pwned"</script>'
    rel = release()
    rel["tag"] = payload
    channels = [{"id": "deb", "status": "available", "os": ["linux", "windows", "macos"], "title": {"en": payload, "zh": payload},
                 "steps": [{"cmd": payload, "note": {"en": payload, "zh": payload}}], "note": {"en": payload, "zh": payload}}]
    page, problems = open_page(fake_site(rel, channels))
    page.wait_for_timeout(300)
    assert page.title() != "pwned"
    assert page.locator("#rel img[src='x'], #install img[src='x']").count() == 0
    assert page.locator("#install .tabs script, #install script").count() == 0
    assert not [p for p in problems if "dialog" in p or "pageerror" in p]


def test_the_stars_and_counts_appear_only_when_they_are_believable(open_page):
    page, _ = open_page()
    assert page.locator("#stars").is_hidden()
    page, _ = open_page(fake_site(None, stars=42))
    assert page.inner_text("#stars") == "42"
    for silly in (0, -3, 10**9, "many", None, True):
        page, _ = open_page(fake_site(None, stars=silly))
        assert page.locator("#stars").is_hidden(), silly


def channel(id_, status, os_, steps=None, **extra):
    return {"id": id_, "status": status, "os": os_, "title": {"en": id_, "zh": id_}, "steps": steps or [],
            "soon_note": {"en": f"{id_} is coming", "zh": f"{id_} 快好了"}, **extra}


def test_install_channels_appear_as_tabs_real_ones_first_promises_last(open_page):
    chans = [channel("apt", "soon", ["linux"]),
             channel("deb", "available", ["linux"], [{"cmd": "sudo apt install ./zinc_0.1.0_amd64.deb"}]),
             channel("winget", "available", ["windows"], [{"cmd": "winget install Zien.zinc"}])]
    page, problems = open_page(fake_site(release(), chans))
    page.click('#install [role="radio"][data-os="linux"]')
    labels = page.locator("#install .tabs [role=tab]:visible").evaluate_all("els => els.map(e => e.id)")
    assert labels.index("tab-ch-deb") < labels.index("tab-pipx") < labels.index("tab-ch-apt"), labels
    assert "tab-ch-winget" not in labels
    assert page.locator("#pane-ch-deb").is_visible(), "a real install channel is what a Linux visitor sees first"
    assert "sudo apt install ./zinc_0.1.0_amd64.deb" in page.inner_text("#pane-ch-deb")
    page.click("#tab-ch-apt")
    assert "apt is coming" in page.inner_text("#pane-ch-apt")
    assert page.locator("#pane-ch-apt .copy").count() == 0, "nothing to copy for something that does not exist yet"
    page.click('#install [role="radio"][data-os="windows"]')
    labels = page.locator("#install .tabs [role=tab]:visible").evaluate_all("els => els.map(e => e.id)")
    assert "tab-ch-winget" in labels and "tab-ch-deb" not in labels and "tab-ch-apt" not in labels
    assert page.locator("#install .tabs [role=tab][aria-selected=true]:visible").count() == 1
    assert problems == []


def test_a_channels_command_can_be_copied(open_page):
    chans = [channel("winget", "available", ["windows"], [{"cmd": "winget install Zien.zinc"}])]
    page, _ = open_page(fake_site(None, chans))
    page.click('#install [role="radio"][data-os="windows"]')
    page.locator("#pane-ch-winget .copy").click()
    assert page.evaluate("navigator.clipboard.readText()") == "winget install Zien.zinc"


def test_a_visitor_who_picked_a_tab_is_not_moved_when_the_channels_arrive(open_page, server):
    """The data file arrives after the page is drawn. If the visitor already chose Single file, leave them there."""
    chans = [channel("deb", "available", ["linux", "windows", "macos"], [{"cmd": "sudo apt install ./x.deb"}])]
    page, _ = open_page(fake_site(None, chans), visit=False)
    held = []
    page.route("**/data/site.json", lambda route: held.append(route))          # keep the file back until the visitor has chosen
    page.goto(f"{server.url}/index.html", wait_until="domcontentloaded")
    page.click("#tab-file")
    assert page.locator("#pane-file").is_visible()
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(50)
    assert held, "the page never asked for its data file"
    held[0].continue_()
    page.wait_for_selector("#tab-ch-deb", state="attached")
    assert page.locator("#tab-file").get_attribute("aria-selected") == "true", "the visitor's choice was overridden"
    assert page.locator("#pane-file").is_visible() and not page.locator("#pane-ch-deb").is_visible()


def test_a_visitor_who_chose_nothing_starts_on_the_first_real_channel(open_page, server):
    chans = [channel("deb", "available", ["linux", "windows", "macos"], [{"cmd": "sudo apt install ./x.deb"}])]
    page, _ = open_page(fake_site(None, chans))
    assert page.locator("#tab-ch-deb").get_attribute("aria-selected") == "true"
    assert page.locator("#pane-ch-deb").is_visible() and not page.locator("#pane-pipx").is_visible()


def test_a_broken_channel_does_not_take_the_rest_down(open_page):
    chans = [{"id": "../../x", "status": "available", "os": ["linux"]}, {"id": "ok-one", "status": "maybe", "os": ["linux"]},
             {"id": "no-os", "status": "soon"}, None, 7,
             channel("fine", "available", ["linux", "windows", "macos"], [{"cmd": "echo fine"}, {"nocmd": 1}, None])]
    page, problems = open_page(fake_site(None, chans))
    ids = page.locator("#install .tabs [role=tab]").evaluate_all("els => els.map(e => e.id)")
    assert "tab-ch-fine" in ids and not [i for i in ids if "x" == i[-1] and "ch-" in i and i != "tab-ch-fine"]
    assert "tab-ch-ok-one" not in ids and "tab-ch-no-os" not in ids
    assert problems == []


def test_a_broken_data_file_leaves_the_page_working(open_page, server):
    page, problems = open_page(fake_site(None), visit=False)
    server.site_json.write_bytes(b"{ this is not json")
    page.goto(f"{server.url}/index.html")
    page.wait_for_load_state("networkidle")
    assert page.locator("#rel-empty").is_visible()
    assert page.locator("#install .tabs [role=tab]").count() == 3
    assert not [p for p in problems if "pageerror" in p]


# ---------------------------------------------------------------------------------------------------- small screens, 404, motion
@pytest.mark.parametrize("locale", ["en-US", "zh-TW"])
def test_a_phone_never_scrolls_sideways(open_page, locale):
    page, _ = open_page(fake_site(release()), locale=locale, width=360)
    for pick in ("macos", "windows", "linux"):
        page.click(f'#install [role="radio"][data-os="{pick}"]')
        page.click(f'#download [role="radio"][data-os="{pick}"]')
        width = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        assert width[0] <= width[1], (pick, width)


def test_the_not_found_page_works_and_links_home(open_page, server):
    page, problems = open_page(visit=False)
    page.goto(f"{server.url}/404.html")
    assert page.locator("a[href]").count() >= 1
    assert page.locator('a[href="https://zien0709.github.io/zinc/"]').count() == 1, "an error page can be served from any depth, so its way home is absolute"
    assert problems == []


def test_nothing_on_the_page_is_hidden_from_a_keyboard_that_should_reach_it(open_page):
    page, _ = open_page()
    seen = set()
    for _ in range(60):
        page.keyboard.press("Tab")
        seen.add(page.evaluate("document.activeElement && (document.activeElement.id || document.activeElement.tagName)"))
    assert {"theme", "again"} <= seen and "tab-pipx" in seen
    focused_visible = page.evaluate("document.activeElement.getBoundingClientRect().width > 0")
    assert focused_visible


# ---------------------------------------------------------------------------------------------------- what the release run checked
def ci_summary(tag="v0.1.0", **over):
    d = {"schema": 1, "tag": tag, "commit": "abcdef123456", "run_url": "https://github.com/zien0709/zinc/actions/runs/123456",
         "generated": "2026-11-27T03:00:00Z", "overall": "warnings", "areas": [
             {"id": "tests", "verdict": "ok", "facts": {"runs": 4100, "failed": 0, "jobs": 14, "missing_jobs": 0, "coverage": 93.4}},
             {"id": "package", "verdict": "ok", "facts": {"wheel": True, "sdist": True, "smoke_ok": True}},
             {"id": "executables", "verdict": "warn", "facts": {"ok": 4, "expected": 5, "failed": 0, "warnings": 1}},
             {"id": "mutation", "verdict": "ok", "facts": {"caught": 177, "total": 177, "survivors": 0}},
             {"id": "live", "verdict": "skip", "facts": {}},
             {"id": "security", "verdict": "bad", "facts": {"bandit": {"high": 1, "medium": 0, "low": 0}}}]}
    d.update(over)
    return d


def test_the_release_check_shows_what_the_run_measured_in_the_visitors_language(open_page):
    page, problems = open_page(fake_site(release()) | {"ci": ci_summary()})
    assert page.locator("#ci").is_visible() and page.locator("#ci").get_attribute("data-verdict") == "warnings"
    rows = page.locator("#ci-areas li")
    assert rows.count() == 6
    assert "Tests" in rows.nth(0).inner_text() and "passed" in rows.nth(0).inner_text()
    assert "4100 test runs on 14 system and Python combinations, 0 failed, 93.4% line and branch coverage." in rows.nth(0).inner_text()
    assert "not run" in rows.nth(4).inner_text() and "failed" in rows.nth(5).inner_text() and "bandit: 1 high, 0 medium" in rows.nth(5).inner_text()
    assert "Passed, with warnings worth reading." in page.inner_text("#ci-overall")
    marks = page.locator("#ci-areas .ci-mark").all_inner_texts()
    assert marks == ["✓", "✓", "!", "✓", "–", "✕"], "a mark per verdict, so colour is never the only signal"
    page.click('[data-set-lang="zh-Hant"]')
    assert "共跑 4100 次測試" in page.inner_text("#ci-areas li:first-child") and "有警告" in page.inner_text("#ci-areas li:nth-child(3)")
    assert "通過了，但有值得看一下的警告。" in page.inner_text("#ci-overall")
    hrefs = page.evaluate("[...document.querySelectorAll('#ci-links a')].map(a => a.href)")
    assert hrefs == [BASE + "REPORT.md", "https://github.com/zien0709/zinc/actions/runs/123456"]
    assert page.inner_text("#ci-when") == "commit abcdef1 · 2026-11-27"
    assert problems == []


def test_the_release_check_is_the_same_order_whatever_order_the_file_lists_it_in(open_page):
    ci = ci_summary()
    ci["areas"].reverse()
    page, _ = open_page(fake_site(release()) | {"ci": ci})
    names = page.locator("#ci-areas .ci-name").all_inner_texts()
    assert [n.strip() for n in names] == ["Tests", "Python package", "Executables", "Mutation tests", "Real tunnel check", "Security scans"]


@pytest.mark.parametrize("ci", [None, ci_summary(tag="v9.9.9"), ci_summary(overall="great"), ci_summary(schema=2), ci_summary(areas=[]),
                                ci_summary(areas="no"), ci_summary(areas=[{"id": "astrology", "verdict": "ok"}, {"id": "tests", "verdict": "excellent"}]),
                                "text", 5, []])
def test_a_summary_that_does_not_belong_to_the_release_or_is_odd_is_not_shown_at_all(open_page, ci):
    page, problems = open_page(fake_site(release()) | {"ci": ci})
    assert page.locator("#ci").is_hidden()
    assert not [p for p in problems if "pageerror" in p]


def test_a_summary_without_a_release_is_not_shown(open_page):
    page, _ = open_page(fake_site(None) | {"ci": ci_summary()})
    assert page.locator("#ci").is_hidden()


def test_a_foreign_link_in_the_summary_is_dropped_and_text_in_numbers_never_becomes_markup(open_page):
    ci = ci_summary(run_url="https://evil.example/actions/runs/1", commit='<img src=x onerror="document.title=\'pwned\'">')
    ci["areas"][0]["facts"] = {"runs": '<img src=x onerror="document.title=\'pwned\'">', "jobs": 1, "failed": 0}
    page, problems = open_page(fake_site(release()) | {"ci": ci})
    assert page.locator("#ci").is_visible()
    hrefs = page.evaluate("[...document.querySelectorAll('#ci-links a')].map(a => a.href)")
    assert hrefs == [BASE + "REPORT.md"]
    assert "commit" not in page.inner_text("#ci-when") and page.title() != "pwned"
    assert "No details. Read the report." in page.inner_text("#ci-areas li:first-child")
    assert page.locator("#ci img").count() == 0 and not [p for p in problems if "dialog" in p or "pageerror" in p]


def test_the_report_link_is_left_out_when_the_release_has_no_report_file(open_page):
    rel = release()
    rel["assets"] = [a for a in rel["assets"] if a["kind"] != "report"]
    page, _ = open_page(fake_site(rel) | {"ci": ci_summary(run_url="")})
    assert page.locator("#ci-links a").count() == 0 and page.locator("#ci").is_visible()


# ---------------------------------------------------------------------------------------------------- the demo link goes chalky
SETTLED = "!document.querySelector('#demo-url').hasAttribute('data-typing') && document.querySelectorAll('#demo-key .ch').length === 0 && document.querySelector('#demo-key').textContent.length === 12"


def demo_settled(page, timeout=9):
    """The demo link has finished typing (or never started) and nothing is flaking: it is a whole link."""
    wait_until(page, SETTLED, timeout=timeout)


def test_another_one_burns_the_old_link_counts_it_and_grows_a_new_one(open_page):
    page, problems = open_page(motion=True)
    demo_settled(page)                                                  # the first link types itself on load
    assert page.locator("#burned").is_hidden()
    old = page.inner_text("#demo-key")
    page.click("#again")
    assert page.locator("#burned").is_visible() and page.locator("[data-burned]:visible").first.inner_text() == "1"
    assert page.locator("#demo-key .ch").count() == 12, "the old key is split into letters that flake away one by one"
    assert page.inner_text("#demo-key") == old, "while it flakes, the text is still the old link"
    wait_until(page, "document.querySelectorAll('#demo-key .ch').length === 0", timeout=3)
    demo_settled(page)
    assert page.inner_text("#demo-key") != old and len(page.inner_text("#demo-key")) == 12
    assert "corroding" not in (page.locator("#demo-key").get_attribute("class") or "")
    assert problems == []


def test_pressing_again_while_a_link_is_still_flaking_does_not_count_twice(open_page):
    page, _ = open_page(motion=True)
    demo_settled(page)
    page.click("#again")
    page.click("#again")
    page.click("#again")
    demo_settled(page)
    assert page.locator("[data-burned]:visible").first.inner_text() == "1"
    page.click("#again")
    demo_settled(page)
    assert page.locator("[data-burned]:visible").first.inner_text() == "2"


def test_with_reduced_motion_the_new_link_replaces_the_old_one_at_once(open_page):
    page, _ = open_page(motion=False)
    old = page.inner_text("#demo-key")
    page.click("#again")
    assert page.inner_text("#demo-key") != old and page.locator("#demo-key .ch").count() == 0
    assert page.locator("[data-burned]:visible").first.inner_text() == "1"


def test_the_burned_counter_reads_naturally_in_both_languages(open_page):
    page, _ = open_page()
    page.click("#again")
    assert "Burned so far: 1" in page.inner_text(".slip-cap")
    page.click('[data-set-lang="zh-Hant"]')
    assert "已銷毀：1 條" in page.inner_text(".slip-cap")


# ---------------------------------------------------------------------------------------------------- cloudflared, PATH and the agent
def test_the_first_screen_tells_a_visitor_they_need_cloudflared(open_page):
    for locale, needle in (("en-US", "You also need cloudflared"), ("zh-TW", "還要裝 cloudflared")):
        page, _ = open_page(locale=locale)
        assert needle in page.inner_text(".need") and page.locator(".need").is_visible()
        page.click('.need a[href="#install"]:visible')
        assert page.evaluate("location.hash") == "#install"


def test_the_not_found_advice_matches_the_chosen_system(open_page):
    page, _ = open_page()
    page.locator("#help-path summary").click()
    for pick, shows, hides in (("windows", "where.exe cloudflared", "command -v cloudflared"), ("macos", "command -v cloudflared", "where.exe cloudflared"),
                               ("linux", "command -v cloudflared", "setx ZINC_CLOUDFLARED")):
        page.click(f'#install [role="radio"][data-os="{pick}"]')
        text = page.inner_text("#help-path")
        assert shows in text and hides not in text, pick
    page.click('#install [role="radio"][data-os="windows"]')
    assert "setx" in page.inner_text("#help-path") and "export ZINC_CLOUDFLARED" not in page.inner_text("#help-path")


def test_each_system_sees_its_own_way_to_install_cloudflared(open_page):
    page, _ = open_page()
    seen = {}
    for pick in ("macos", "windows", "linux"):
        page.click(f'#install [role="radio"][data-os="{pick}"]')
        seen[pick] = page.inner_text("#install .step:first-child")
    assert "brew install cloudflared" in seen["macos"] and "winget" not in seen["macos"] and "apt-get" not in seen["macos"]
    assert "winget install --id Cloudflare.cloudflared" in seen["windows"] and "brew install" not in seen["windows"]
    assert "apt-get install cloudflared" in seen["linux"] and "winget" not in seen["linux"] and "brew install" not in seen["linux"]
    for text in seen.values():
        assert "cloudflared --version" in text and "zinc does not install it for you" in text


def test_the_agent_prompt_copies_in_the_visitors_language(open_page):
    page, _ = open_page()
    assert not page.locator("#agent-en").is_visible(), "folded away until asked for"
    page.locator("#agent summary").click()
    assert page.locator("#agent-en").is_visible() and not page.locator("#agent-zh").is_visible()
    page.locator('[data-copy="#agent-en"]').click()
    copied = page.evaluate("navigator.clipboard.readText()")
    assert copied.startswith("I want to run zinc") and "show me each command before you run it" in copied and "Do not start zinc" in copied
    page.click('[data-set-lang="zh-Hant"]')
    assert page.locator("#agent-zh").is_visible() and not page.locator("#agent-en").is_visible()
    page.locator('[data-copy="#agent-zh"]').click()
    copied = page.evaluate("navigator.clipboard.readText()")
    assert copied.startswith("我想執行 zinc") and "不要幫我啟動 zinc" in copied


# ---------------------------------------------------------------------------------------------------- the name
def test_the_name_section_is_reachable_and_shows_the_element(open_page):
    page, _ = open_page()
    page.click('.nav a[href="#name"]')
    assert page.evaluate("location.hash") == "#name"
    assert page.locator("#name .tile-box").is_visible()
    assert page.inner_text("#name .tile-box").split() == ["30", "Zn", "zinc", "65.38"]
    assert "sacrificial coating" in page.inner_text("#name")
    page.click('[data-set-lang="zh-Hant"]')
    assert "犧牲保護" in page.inner_text("#name") and "sacrificial" not in page.inner_text("#name")


def test_the_page_logs_one_friendly_line_and_nothing_alarming(open_page, server):
    page, _ = open_page(visit=False)
    logs = []
    page.on("console", lambda m: logs.append((m.type, m.text)))
    page.goto(f"{server.url}/index.html")
    page.wait_for_load_state("networkidle")
    assert [t for t, _ in logs] == ["log"] and logs[0][1].startswith("zinc: nothing in here to leak")


# ---------------------------------------------------------------------------------------------------- the "try it" screen
URL_RE = r"https://[a-z]+(?:-[a-z]+){3}\.trycloudflare\.com/([A-Za-z0-9_-]+)"


def sim_rows(page):
    return page.locator("#sim .sim-rows .sim-row")


def sim_url(page):
    """The address shown first in the detail pane of the selected link."""
    import re
    m = re.search(URL_RE, page.inner_text("#sim .sim-detail"))
    return m.group(0) if m else None


def sim_make_link(page, target="https://example.org/x", token=None, expect_rows=3):
    page.locator("#sim").focus()
    page.keyboard.press("n")
    page.fill("#sim-f-targets", target)
    if token is not None:
        page.click(".sim-coll summary")
        page.fill("#sim-f-token", token)
    page.keyboard.press("Enter")                                        # Enter in a field = the create button, as in the real screen
    wait_until(page, f"document.querySelectorAll('#sim .sim-rows .sim-row').length === {expect_rows}", 4)


def done_missions(page):
    return page.evaluate("[...document.querySelectorAll('.missions li.done')].map(li => li.dataset.mission)")


def test_the_try_it_screen_loads_clean_with_two_sample_links_and_a_button_for_every_key(open_page):
    page, problems = open_page()
    data = json.loads((DOCS / "data" / "tui.json").read_text(encoding="utf-8"))
    assert page.locator("#sim").is_visible() and page.locator("#sim-status").is_hidden()
    assert sim_rows(page).count() == 2
    assert page.locator("#sim .sim-foot .sim-key").count() == len(data["keys"])
    assert [k.split()[0] for k in page.locator("#sim .sim-foot .sim-key").all_inner_texts()] == [k["key"].replace("ctrl+", "^") for k in data["keys"]]
    assert page.inner_text("#sim-count") == "0 / 6"
    assert sim_url(page)                                                # the selected sample link shows its address
    assert problems == []


def test_n_opens_the_form_with_the_cursor_in_the_address_field_and_escape_closes_it(open_page):
    page, _ = open_page()
    page.locator("#sim").focus()
    page.keyboard.press("n")
    assert page.locator("#sim .sim-dialog").count() == 1
    assert page.evaluate("document.activeElement.id") == "sim-f-targets"
    page.keyboard.press("Escape")
    assert page.locator("#sim .sim-dialog").count() == 0
    assert page.evaluate("document.activeElement.id") == "sim"          # focus comes back to the screen, so the next key works


def test_enter_makes_a_link_with_a_random_secret_and_ticks_the_first_mission(open_page):
    page, problems = open_page()
    sim_make_link(page)
    url = sim_url(page)
    assert url and len(url.rsplit("/", 1)[1]) == 12                     # the real default: 12 random characters
    assert done_missions(page) == ["new"] and page.inner_text("#sim-count") == "1 / 6"
    assert "https://example.org/x" in page.inner_text("#sim .sim-detail")
    assert problems == []


def test_a_custom_suffix_becomes_the_end_of_the_address(open_page):
    page, _ = open_page()
    sim_make_link(page, token="a")
    assert sim_url(page).endswith("/a")
    assert set(done_missions(page)) == {"new", "suffix"}


def test_the_form_says_what_is_wrong_and_puts_the_cursor_there(open_page):
    page, _ = open_page()
    page.locator("#sim").focus()
    page.keyboard.press("n")
    page.keyboard.press("Enter")
    assert "至少要一個目標網址" in page.inner_text("#sim .sim-err")
    assert page.locator("#sim .sim-dialog").count() == 1 and page.evaluate("document.activeElement.id") == "sim-f-targets"
    page.fill("#sim-f-targets", "https://example.org")
    page.click(".sim-coll summary")
    page.fill("#sim-f-token", "a/b")
    page.click(".sim-coll summary")                                     # fold the advanced part again: the error must open it
    assert page.locator(".sim-coll").evaluate("e => e.open") is False
    page.click('.sim-dialog [data-id="ok"]')
    assert page.inner_text("#sim .sim-err").startswith("✗")
    assert page.locator(".sim-coll").evaluate("e => e.open") is True and page.evaluate("document.activeElement.id") == "sim-f-token"
    assert sim_rows(page).count() == 2                                  # nothing was created


def test_a_link_can_be_extended_paused_destroyed_softly_and_destroyed_for_real(open_page):
    page, _ = open_page()
    page.locator("#sim").focus()
    first = lambda: sim_rows(page).nth(0).inner_text()                  # noqa: E731
    page.keyboard.press("p")
    assert "暫停" in first()
    page.keyboard.press("p")
    assert "運作" in first()
    page.keyboard.press("e")
    assert page.evaluate("document.querySelector('.sim-detail').textContent").count("33:") + page.evaluate("document.querySelector('.sim-detail').textContent").count("34:") >= 1
    page.keyboard.press("d")
    assert "軟死" in first()
    page.keyboard.press("D")
    assert page.locator(".sim-dialog [data-id='yes']").is_visible()
    page.click(".sim-dialog [data-id='no']")
    assert "軟死" in first()                                            # declined: nothing changed
    page.keyboard.press("D")
    page.click(".sim-dialog [data-id='yes']")
    assert "死亡" in first()
    assert set(done_missions(page)) == {"pause", "resume", "extend", "soft", "hard"}


def test_changing_the_random_length_in_the_settings_screen_changes_the_next_link(open_page):
    page, _ = open_page()
    page.locator("#sim").focus()
    page.keyboard.press("k")
    assert page.locator('[data-key="token_length"]').count() == 0       # it is an advanced setting: hidden at the basic level
    page.select_option("#sim-level", "advanced")
    page.click('[data-key="token_length"]')
    page.fill("#sim-value", "3")
    page.keyboard.press("Enter")
    assert "✗" in page.inner_text(".sim-msg") and "6" in page.inner_text(".sim-msg") and "40" in page.inner_text(".sim-msg")
    page.fill("#sim-value", "6")
    page.keyboard.press("Enter")
    assert "已暫存" in page.inner_text(".sim-msg")
    page.click('.sim-dialog [data-id="ok"]')
    assert page.locator("#sim .sim-dialog").count() == 0
    sim_make_link(page)
    assert len(sim_url(page).rsplit("/", 1)[1]) == 6
    assert {"new", "length"} <= set(done_missions(page))


def test_tab_never_leaves_an_open_dialog(open_page):
    page, _ = open_page()
    page.locator("#sim").focus()
    page.keyboard.press("n")
    for key in ["Tab"] * 40 + ["Shift+Tab"] * 40:
        page.keyboard.press(key)
        assert page.evaluate("!!document.activeElement.closest('.sim-dialog')"), key


def test_start_over_puts_everything_back(open_page):
    page, _ = open_page()
    sim_make_link(page)
    assert done_missions(page) == ["new"]
    page.click("#sim-reset")
    assert sim_rows(page).count() == 2 and done_missions(page) == [] and page.inner_text("#sim-count") == "0 / 6"


def test_the_footer_buttons_work_with_a_mouse_or_a_finger(open_page):
    page, _ = open_page()
    page.click('#sim .sim-key[data-action="new"]')
    assert page.locator("#sim .sim-dialog").count() == 1
    page.click('.sim-dialog [data-id="cancel"]')
    page.click('#sim .sim-key[data-action="pause"]')
    assert "暫停" in sim_rows(page).nth(0).inner_text()


def test_the_try_it_screen_fits_a_phone_and_so_does_its_form(open_page):
    page, _ = open_page(width=360)
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    page.locator("#sim").scroll_into_view_if_needed()
    page.locator("#sim").focus()
    page.keyboard.press("n")
    box = page.locator(".sim-dialog").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 360
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_the_try_it_screen_says_so_when_its_data_cannot_load(open_page, server):
    page, problems = open_page(visit=False)
    page.route("**/data/tui.json", lambda r: r.fulfill(status=404, body="no"))
    page.goto(f"{server.url}/index.html")
    page.wait_for_load_state("networkidle")
    assert page.locator("#sim-status").is_visible() and page.locator("#sim").is_hidden()
    assert all("404" in p or "Failed to load" in p for p in problems)    # the browser's own note about the missing file, nothing else


def test_a_newer_release_than_the_screen_shows_is_announced_and_an_older_one_is_not(open_page):
    page, _ = open_page()
    shown = json.loads((DOCS / "data" / "tui.json").read_text(encoding="utf-8"))["version"]
    page.evaluate("v => document.dispatchEvent(new CustomEvent('zinc:latest', {detail: v}))", shown)
    assert page.locator("#sim-newer").is_hidden()
    _, major, minor, patch = re.match(r"((\d+)\.(\d+)\.(\d+))", shown).groups()         # "0.2.0b1" -> "0.2.0": the screen may be made from a beta
    newer = f"{major}.{minor}.{int(patch) + 1}"
    page.evaluate("v => document.dispatchEvent(new CustomEvent('zinc:latest', {detail: v}))", newer)
    assert page.locator("#sim-newer").is_visible() and newer in page.inner_text("#sim-newer")


def test_the_first_paint_is_already_in_the_visitors_language_and_theme_even_when_script_js_is_slow(open_page):
    """boot() in script.js decides the language and the theme before anything is painted. If a slow script.js were allowed to arrive after
    the first paint (a `defer`, an `async`), a Chinese-speaking, dark-mode visitor would see the English light page first and then watch it
    rewrite itself, which is also a layout shift of half a screen. What the page looks like is read at the moment of the first paint."""
    import time
    page, _ = open_page(locale="zh-TW", visit=False)
    page.add_init_script("""
      window.__first = null;
      try { localStorage.setItem("zinc-theme", "dark"); } catch (e) {}
      new PerformanceObserver(function (list) {
        for (const e of list.getEntries()) if (e.name === "first-contentful-paint" && window.__first === null)
          window.__first = document.documentElement.lang + "/" + document.documentElement.getAttribute("data-theme");
      }).observe({ type: "paint", buffered: true });""")

    def slow(route):
        time.sleep(0.6)
        route.continue_()

    page.route("**/script.js", slow)
    page.goto(f"{open_page.server_url}/index.html")
    wait_until(page, "window.__first !== null", timeout=8.0)
    assert page.evaluate("window.__first") == "zh-Hant/dark"


def test_a_screen_made_from_a_beta_announces_the_release_that_follows_it(open_page):
    page, _ = open_page()
    page.evaluate("() => { const n = document.getElementById('sim-newer'); if (n) n.hidden = true; }")
    shown = json.loads((DOCS / "data" / "tui.json").read_text(encoding="utf-8"))["version"]
    release = re.match(r"(\d+\.\d+\.\d+)", shown).group(1)
    page.evaluate("v => document.dispatchEvent(new CustomEvent('zinc:latest', {detail: v}))", release)
    if shown == release:
        assert page.locator("#sim-newer").is_hidden()                    # a release is not newer than itself
    else:
        assert page.locator("#sim-newer").is_visible() and release in page.inner_text("#sim-newer")   # a beta is older than its own release


def test_aiming_a_note_moves_it_with_translate_and_leaves_the_layout_alone(open_page):
    """The hand-written notes around the demo link are aimed at the part of the link they talk about, and re-aimed whenever the link or the
    fonts change. They used to be moved with margins, which the browser counts as the page shifting (an outside test scored the page 0.12,
    'good' is under 0.1). `translate` moves what is painted and leaves the layout alone.
    This asks whether each note and arrow IS moved by translate, from the amount the script set (`--aim`), and not whether one of them happens
    to be away from zero at the moment of looking: an arrow is at 0 whenever the part it points at is at the left end of its note, which is
    most of the time the link is being typed, so waiting for a non-zero one made the test depend on how fast the machine types."""
    page, _ = open_page(motion=True)
    wait_until(page, "document.querySelector('.slip-url').classList.contains('aimed')", timeout=15.0)
    read = """() => [...document.querySelectorAll('.slip-url .note, .slip-url .arrow')].map(e => {
        const c = getComputedStyle(e); return [e.className.baseVal === undefined ? e.className : "arrow", c.marginLeft, c.translate, e.style.marginLeft, e.style.getPropertyValue("--aim")]; })"""
    seen = page.evaluate(read)
    assert {name.split()[0] for name, *_ in seen} >= {"note", "arrow"} or len(seen) >= 4, f"notes and arrows not found: {seen}"
    for name, margin, translate, inline, aim in seen:
        assert margin == "0px" and inline == "", f"{name}: aimed with a margin ({margin})"       # a margin is a fault whenever it is looked at
        assert aim.endswith("px"), f"{name}: the script never gave it an aim ({aim!r})"
        painted = 0.0 if translate in ("none", "") else float(translate.split()[0].removesuffix("px"))
        assert abs(painted - float(aim[:-2])) < 0.6, f"{name}: the script set {aim} but it is painted at translate {translate}"
    # An arrow whose aim is 0 would look the same if the stylesheet ignored the aim, so hand every note and arrow a known aim and see it painted.
    probe = """() => [...document.querySelectorAll('.slip-url .note, .slip-url .arrow')].map(e => {
        const before = e.style.getPropertyValue("--aim"); e.style.setProperty("--aim", "7.5px");
        const painted = getComputedStyle(e).translate; e.style.setProperty("--aim", before); return painted; })"""
    for painted in page.evaluate(probe):
        assert painted.split()[0] == "7.5px", f"the stylesheet does not move a note or an arrow by its --aim (translate is {painted!r})"


def test_the_try_it_screen_makes_no_request_beyond_this_site(open_page):
    page, problems = open_page()
    sim_make_link(page)
    page.keyboard.press("q")
    page.keyboard.press("Escape")
    assert not [p for p in problems if p.startswith("asked another server")]


def test_saving_some_other_setting_does_not_count_as_changing_the_random_length(open_page):
    page, _ = open_page()
    page.locator("#sim").focus()
    page.keyboard.press("k")
    row = page.locator('.sim-opts [data-key="auto_copy"]')
    before = row.locator(".c1").inner_text()
    row.click()
    page.keyboard.press("Space")
    assert row.locator(".c1").inner_text() != before                    # staged: the value on the row flipped
    page.click('.sim-dialog [data-id="ok"]')
    assert "length" not in done_missions(page) and page.locator("#sim .sim-toast").count() >= 1


def test_the_list_and_its_detail_sit_side_by_side_only_when_the_screen_is_wide_enough(open_page):
    columns = "getComputedStyle(document.querySelector('#sim .sim-layout')).gridTemplateColumns.split(' ').length"
    wide, _ = open_page(width=1280)
    assert wide.evaluate(columns) == 2
    mid, _ = open_page(width=800)                                       # the window is wider than a phone, but the screen itself is not wide
    assert mid.evaluate(columns) == 1
    assert mid.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


# ---------------------------------------------------------------------------------------------------- the demo link types itself
DEMO = json.loads((DOCS / "data" / "demo.json").read_text(encoding="utf-8"))
HOSTS = set(DEMO["hosts"])


def shown(page):
    return page.inner_text("#demo-host"), page.inner_text("#demo-key"), page.inner_text("#demo-where")


def clocked(open_page, **kw):
    """A page whose timers only move when the test says so: install, load, then pause at one second. Returns (page, problems, run)."""
    holder = {}

    def run(ms):
        for _ in range(max(1, ms // 250)):                              # in small steps: timers that schedule timers need the clock to keep going
            holder["page"].clock.run_for(min(250, ms))

    page, problems = open_page(motion=True, visit=False, **kw)
    holder["page"] = page
    page.clock.install(time=0)
    page.goto(f"{open_page.server_url}/index.html")
    page.wait_for_load_state("networkidle")
    page.clock.pause_at(1000)
    return page, problems, run


def settle(page, run, limit_ms=20_000):
    """Move the clock until the link is whole again (not typing, not flaking)."""
    for _ in range(limit_ms // 100):
        if not page.locator("#demo-url").evaluate("e => e.hasAttribute('data-typing')") and page.locator("#demo-key .ch").count() == 0:
            return
        run(100)
    raise AssertionError("the demo link never finished typing")


def test_the_demo_link_is_typed_out_on_load_and_ends_as_a_whole_link_with_a_platform(open_page):
    page, problems = open_page(motion=True)
    seen_partial = {"caret": False}
    for _ in range(60):
        if page.locator("#demo-host .caret, #demo-key .caret, #demo-where .caret").count():
            seen_partial["caret"] = True
            break
        page.wait_for_timeout(50)
    assert seen_partial["caret"], "it never looked like typing: no caret was ever on screen"
    demo_settled(page)
    host, key, where = shown(page)
    assert host in HOSTS and len(key) == 12
    assert any(p["name"]["en"] in where and p["line"]["en"] in where for p in DEMO["platforms"]), where
    assert page.locator("#demo-url .caret, #demo-url .untyped, #demo-where .caret, #demo-where .untyped").count() == 0
    assert problems == []


def test_it_changes_by_itself_every_few_seconds_and_never_repeats_what_is_on_screen(open_page):
    page, problems, run = clocked(open_page)
    run(4000)
    settle(page, run)
    seen, last = [page.inner_text("#demo-host")], None
    for _ in range(8):
        run(9000)
        settle(page, run)
        seen.append(page.inner_text("#demo-host"))
    assert len(set(seen)) >= 5, f"eight cycles showed only {seen}"
    assert set(seen) <= HOSTS
    assert page.locator("#burned").is_hidden(), "the cycling itself was counted as someone pressing the button"
    assert problems == []


def test_each_cycle_takes_about_eight_seconds_not_one_and_not_thirty(open_page):
    page, _, run = clocked(open_page)
    run(4000)                                                           # the first one is typed
    settle(page, run)
    a = page.inner_text("#demo-host")
    run(3000)
    assert page.inner_text("#demo-host") == a, "it changed after three seconds: too nervous to read"
    run(9000)
    assert page.inner_text("#demo-host") != a, "twelve seconds and still the same link: too sleepy"


def test_pause_holds_it_still_and_resume_lets_it_go_on(open_page):
    page, _, run = clocked(open_page)
    run(4000)
    settle(page, run)
    assert page.locator("#demo-pause").is_visible()
    page.click("#demo-pause")
    assert page.get_attribute("#demo-pause", "aria-pressed") == "true"
    held = shown(page)
    run(40_000)
    assert shown(page) == held
    page.click("#demo-pause")                                           # the pointer and the focus are still on the button: "keep going" must go anyway
    assert page.get_attribute("#demo-pause", "aria-pressed") == "false"
    run(14_000)
    assert shown(page)[0] != held[0]


def test_it_holds_still_while_the_pointer_is_over_it_or_a_button_inside_it_has_focus(open_page):
    page, _, run = clocked(open_page)
    run(4000)
    settle(page, run)
    held = page.inner_text("#demo-host")
    box = page.locator("#slip").bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 40)
    run(40_000)
    assert page.inner_text("#demo-host") == held, "it changed under the pointer"
    page.mouse.move(2, 2)
    run(14_000)
    settle(page, run)
    assert page.inner_text("#demo-host") != held
    held = page.inner_text("#demo-host")
    page.focus("#again")
    run(40_000)
    assert page.inner_text("#demo-host") == held, "it changed while a button in it had keyboard focus"
    page.evaluate("document.activeElement.blur()")
    run(14_000)
    assert page.inner_text("#demo-host") != held


def test_it_holds_still_while_the_tab_is_in_the_background(open_page):
    page, _, run = clocked(open_page)
    run(4000)
    settle(page, run)
    held = page.inner_text("#demo-host")
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange'))")
    run(40_000)
    assert page.inner_text("#demo-host") == held
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => false}); document.dispatchEvent(new Event('visibilitychange'))")
    run(14_000)
    assert page.inner_text("#demo-host") != held


def test_with_reduced_motion_nothing_types_nothing_changes_and_there_is_no_pause_button(open_page):
    page, _ = open_page(motion=False)
    before = shown(page)
    assert before[0] == DEMO["hosts"][0] and page.locator("#demo-pause").is_hidden()
    page.wait_for_timeout(1500)
    assert shown(page) == before and page.locator(".caret, .untyped").count() == 0


def test_pressing_another_one_in_the_middle_of_typing_finishes_cleanly_and_nothing_keeps_typing_behind_it(open_page):
    page, problems, run = clocked(open_page)
    run(900)                                                            # in the middle of the first host
    assert page.locator("#demo-url").evaluate("e => e.hasAttribute('data-typing')")
    page.click("#again")
    run(300)
    assert page.locator("#demo-key .ch").count() == 12 and len(page.inner_text("#demo-key")) == 12, "the old secret was cut short or overwritten while it flaked"
    run(1200)                                                           # the flake, then the next one starts typing
    run(6000)
    after = shown(page)
    run(3000)
    assert shown(page) == after, "something kept typing into the link after it was done"
    assert after[0] in HOSTS and len(after[1]) == 12
    assert page.locator("[data-burned]:visible").first.inner_text() == "1"
    assert problems == []


def test_the_old_secret_does_not_come_back_while_the_next_host_is_typing(open_page):
    page, _, run = clocked(open_page)
    run(4000)
    settle(page, run)
    old = page.inner_text("#demo-key")
    for _ in range(200):                                                # the hold, the flake, and then the first letters of the next host
        run(100)
        if page.locator("#demo-url").evaluate("e => e.hasAttribute('data-typing')"):
            break
    else:
        raise AssertionError("the next link never started typing")
    assert old not in page.inner_text("#demo-url") and page.locator("#demo-key .ch").count() == 0


@pytest.mark.parametrize("body", [None, {"hosts": ["one-two-three-four"], "platforms": []}, {"hosts": [], "platforms": [DEMO["platforms"][0]]}, {"nonsense": 1}])
def test_a_missing_or_partial_demo_data_file_never_breaks_the_demo(open_page, server, body):
    page, problems = open_page(motion=True, visit=False)
    if body is None:
        page.route("**/data/demo.json", lambda r: r.fulfill(status=404, body="no"))
    else:
        page.route("**/data/demo.json", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(body)))
    page.goto(f"{server.url}/index.html")
    demo_settled(page)
    host = page.inner_text("#demo-host")
    assert re.fullmatch(r"[a-z]+(-[a-z]+){3}", host), host
    page.click("#again")
    demo_settled(page)
    assert re.fullmatch(r"[a-z]+(-[a-z]+){3}", page.inner_text("#demo-host")) and len(page.inner_text("#demo-key")) == 12
    assert [p for p in problems if "pageerror" in p] == []


def test_the_handwritten_notes_are_written_out_once_and_end_complete(open_page):
    page, _ = open_page(motion=True)
    full = page.evaluate("[...document.querySelectorAll('[data-type=once]')].map(n => n.textContent)")
    wait_until(page, "document.querySelectorAll('[data-type=once] .untyped, [data-type=once] .caret').length === 0", timeout=8)
    after = page.evaluate("[...document.querySelectorAll('[data-type=once]')].map(n => n.textContent)")
    assert len(after) >= 3 and all(a.strip() for a in after)
    assert page.locator("[data-type=once]").count() == len(after)
    assert page.locator('[data-type=once] [lang="en"]').first.inner_text().strip() != ""
    reduced, _ = open_page(motion=False)
    assert reduced.locator("[data-type=once] .untyped, [data-type=once] .caret").count() == 0


def test_if_the_script_dies_half_way_the_highlighter_still_shows_up_on_its_own(open_page, server):
    page, _ = open_page(motion=True, visit=False)
    page.route("**/script.js", lambda r: r.fulfill(status=200, content_type="text/javascript",
                                                   body="document.documentElement.classList.add('js'); throw new Error('boom');"))
    page.goto(f"{server.url}/index.html")
    size = lambda: page.evaluate("getComputedStyle(document.querySelector('#demo-key')).backgroundSize")      # noqa: E731
    assert size().startswith("0%") or size().startswith("0px"), "the test is not exercising the dead-script case"
    page.wait_for_timeout(4600)
    assert size().startswith("100%"), size()


def test_with_reduced_motion_the_highlighter_is_simply_there_and_buttons_show_where_the_keyboard_is(open_page):
    page, _ = open_page(motion=False)
    assert page.evaluate("getComputedStyle(document.querySelector('#demo-key')).backgroundSize").startswith("100%")
    assert page.evaluate("getComputedStyle(document.querySelector('.u-key')).transitionDuration") in ("0s", "0s, 0s")
    page.focus("#again")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "again"
    assert page.evaluate("getComputedStyle(document.activeElement).outlineStyle") == "solid"
    assert float(page.evaluate("getComputedStyle(document.activeElement).outlineWidth").replace("px", "")) >= 2


def test_it_never_shows_the_same_link_twice_in_a_row_even_when_the_randomness_is_stuck(open_page):
    page, _ = open_page(motion=True, visit=False)
    page.add_init_script("window.crypto.getRandomValues = function (a) { a.fill(0); return a; };")
    holder = {"page": page}
    page.clock.install(time=0)
    page.goto(f"{open_page.server_url}/index.html")
    page.wait_for_load_state("networkidle")
    page.clock.pause_at(1000)
    hosts, wheres, was = [], [], False
    for _ in range(1500):                                               # 150 seconds
        page.clock.run_for(100)
        typing = page.locator("#demo-url").evaluate("e => e.hasAttribute('data-typing')")
        if was and not typing:
            hosts.append(page.inner_text("#demo-host"))
            wheres.append(page.inner_text("#demo-where"))
        was = typing
    assert len(hosts) >= 10, hosts
    assert all(a != b for a, b in zip(hosts, hosts[1:])), hosts
    assert all(a != b for a, b in zip(wheres, wheres[1:])), "the same platform twice in a row"
    del holder


def test_nothing_around_the_demo_link_moves_while_it_types_even_on_a_phone(open_page):
    page, _, run = clocked(open_page, width=360)
    heights = []
    for _ in range(300):
        run(100)
        if page.locator("#demo-url").evaluate("e => e.hasAttribute('data-typing')"):
            heights.append(page.evaluate("[document.querySelector('#slip').getBoundingClientRect().height, document.querySelector('#again').getBoundingClientRect().top - document.querySelector('#slip').getBoundingClientRect().top]"))
        elif heights:
            break
    assert len(heights) >= 5, "it never typed"
    first = heights[0]
    assert all(abs(h[0] - first[0]) <= 1 and abs(h[1] - first[1]) <= 1 for h in heights), f"the slip grew or shrank while it typed: {heights[:12]}"


# ---------------------------------------------------------------------------------------------------- the pen arrows
ARROWS_JS = r"""() => {
  const frame = document.querySelector('#slip-url').getBoundingClientRect();
  const code = document.querySelector('#demo-url').getBoundingClientRect();
  const out = {frame: [frame.left, frame.right], code: [code.top, code.bottom], view: document.documentElement.clientWidth, notes: {}};
  for (const [name, part, which] of [['host', '#demo-host', 'first'], ['key', '#demo-key', 'last']]) {
    const note = document.querySelector('.note-' + name), svg = note.querySelector('svg');
    const lines = [];                                                      // one box per line: a half-typed name is several pieces on the same line
    for (const x of document.querySelector(part).getClientRects()) {
      if (x.width <= 0) continue;
      const l = lines[lines.length - 1];
      if (l && Math.abs(l.top - x.top) < 2) { l.left = Math.min(l.left, x.left); l.right = Math.max(l.right, x.right); }
      else lines.push({left: x.left, right: x.right, top: x.top, bottom: x.bottom});
    }
    const r = which === 'first' ? lines[0] : lines[lines.length - 1];
    const b = svg.getBoundingClientRect(), n = note.getBoundingClientRect();
    const aim = note.style.getPropertyValue('--aim'); note.style.setProperty('--aim', '0px'); const flushBox = note.getBoundingClientRect(); note.style.setProperty('--aim', aim);   // how big it is with nothing pushing it sideways
    const flipped = getComputedStyle(svg).transform !== 'none';
    const apex = svg.querySelectorAll('path')[1].getAttribute('d').match(/-?\d+(\.\d+)?/g).map(Number).slice(2, 4);   // the point of the arrow head
    out.notes[name] = {
      part: {left: r.left, right: r.right, top: r.top, bottom: r.bottom},
      tip: {x: b.left + (flipped ? 64 - apex[0] : apex[0]) * b.width / 64, y: b.top + apex[1] * b.height / 44},
      arrow: {left: b.left, right: b.right, top: b.top, bottom: b.bottom},
      note: {left: n.left, right: n.right, height: n.height, width: n.width, flush: flushBox.height, flushWidth: flushBox.width},
      visible: getComputedStyle(svg).visibility,
      align: getComputedStyle(note).textAlign,
    };
  }
  return out;
}"""
FRAMES = "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))"
HOSTS_BY_LENGTH = sorted(DEMO["hosts"], key=len)
HOST_CASES = {"shortest": HOSTS_BY_LENGTH[0], "longest": HOSTS_BY_LENGTH[-1], "extreme": "abcdefghij-klmnopqrst-uvwxyzabcd-efghijklmn"}


def arrows(page):
    return page.evaluate(ARROWS_JS)


def assert_arrows_point_at_their_parts(page, where=""):
    """The tip of each pen arrow is over the middle of the part it names, a hand's width from it, and no arrow is drawn across the link."""
    a = arrows(page)
    h, k = a["notes"]["host"], a["notes"]["key"]
    for name, n in (("host", h), ("secret", k)):
        centre = (n["part"]["left"] + n["part"]["right"]) / 2
        assert n["visible"] == "visible", f"{where}: the {name} arrow is hidden"
        assert abs(n["tip"]["x"] - centre) <= 2.5, f"{where}: the {name} arrow points at x={n['tip']['x']:.0f}, but the {name} is at {n['part']['left']:.0f}..{n['part']['right']:.0f}"
        assert n["arrow"]["left"] >= -1 and n["arrow"]["right"] <= a["view"] + 1, f"{where}: the {name} arrow is off the screen"
        assert n["note"]["left"] >= a["frame"][0] - 1 and n["note"]["right"] <= a["frame"][1] + 1, f"{where}: the {name} note sticks out of the slip"
        assert abs(n["note"]["height"] - n["note"]["flush"]) <= 0.5 and abs(n["note"]["width"] - n["note"]["flushWidth"]) <= 0.5, \
            f"{where}: the {name} note is {n['note']['width']:.0f}x{n['note']['height']:.0f}px where it sits but {n['note']['flushWidth']:.0f}x{n['note']['flush']:.0f}px unshifted: moving it re-wrapped its words"
        in_right_half = centre - a["frame"][0] > (a["frame"][1] - a["frame"][0]) / 2
        assert (n["align"] == "right") is in_right_half, f"{where}: the {name} note leans {n['align']} but its part is in the {'right' if in_right_half else 'left'} half"
        clamped = n["note"]["left"] <= a["frame"][0] + 1 or n["note"]["right"] >= a["frame"][1] - 1      # a note pushed against the slip's edge cannot also sit on its part
        edge = n["note"]["right"] if n["align"] == "right" else n["note"]["left"]
        assert clamped or abs(edge - (centre + 10 if n["align"] == "right" else centre - 10)) <= 1.5, \
            f"{where}: the {name} note's {'right' if n['align'] == 'right' else 'left'} edge is at {edge:.1f}, not 10px past its part ({centre:.1f}): it was placed for a different width"
    gap = h["part"]["top"] - h["tip"]["y"]
    assert 1 <= gap <= 14, f"{where}: the host arrow ends {gap:.0f}px above the host (want 1..14)"
    gap = k["tip"]["y"] - k["part"]["bottom"]
    assert 1 <= gap <= 14, f"{where}: the secret arrow ends {gap:.0f}px below the secret (want 1..14)"
    assert h["arrow"]["bottom"] <= a["code"][0] + 12, f"{where}: the host arrow is drawn across the link"
    assert k["arrow"]["top"] >= a["code"][1] - 12, f"{where}: the secret arrow is drawn across the link"


def fonts_arrived(page):
    """The Chinese face is fetched when it is first shown: judge the page after it has arrived (not for a test that holds the font back on purpose)."""
    page.evaluate("document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))")


def reaim(page):
    page.evaluate("window.dispatchEvent(new Event('resize'))")
    page.evaluate(FRAMES)


@pytest.mark.parametrize("host", list(HOST_CASES))
@pytest.mark.parametrize("locale", ["en-US", "zh-TW"])
@pytest.mark.parametrize("width", [1280, 1024, 768, 390, 360, 320])
def test_each_pen_arrow_points_at_the_part_it_names_at_every_width_in_both_languages(open_page, width, locale, host):
    page, problems = open_page(width=width, locale=locale)
    fonts_arrived(page)
    assert_arrows_point_at_their_parts(page, f"{width}px {locale} as loaded")
    heights = {n: v["note"]["height"] for n, v in arrows(page)["notes"].items()}
    page.evaluate("t => { document.querySelector('#demo-host').textContent = t; }", HOST_CASES[host])
    page.evaluate("document.querySelectorAll('.slip-url .note').forEach(n => { n.style.setProperty('--aim', '60px'); })")      # start from a stale place: aiming must not care where a note was
    for round_ in range(3):                                      # aiming again must change nothing: a note whose width depends on where it sits would flip between two states
        reaim(page)
        assert_arrows_point_at_their_parts(page, f"{width}px {locale} host={HOST_CASES[host]} (aimed {round_ + 1}x)")
    assert {n: v["note"]["height"] for n, v in arrows(page)["notes"].items()} == heights, "moving a note sideways changed how many lines its words take"
    assert problems == []


def test_the_arrows_follow_a_change_of_language_and_a_change_of_window_size(open_page):
    page, _ = open_page(width=1280)
    page.set_viewport_size({"width": 390, "height": 900})
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after shrinking to a phone")
    page.click("[data-set-lang='zh-Hant']")
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after switching to Chinese on a phone")
    page.set_viewport_size({"width": 1280, "height": 900})
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after growing back to a desktop")
    page.click("[data-set-lang='en']")
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after switching back to English")


def test_the_arrows_stay_on_target_as_the_demo_link_changes_by_itself(open_page):
    page, _, run = clocked(open_page, width=390)
    run(4000)
    settle(page, run)
    seen = []
    for _ in range(6):
        assert_arrows_point_at_their_parts(page, f"link {len(seen) + 1}: {page.inner_text('#demo-host')}")
        seen.append(page.inner_text("#demo-host"))
        run(9000)
        settle(page, run)
    assert len(set(seen)) >= 4, seen


def test_the_arrows_stay_on_target_while_the_new_link_is_still_being_typed(open_page):
    page, _, run = clocked(open_page, width=390)
    run(4000)
    settle(page, run)
    page.click("#again")
    checked = 0
    for _ in range(60):
        run(100)
        if not page.locator("#demo-host .caret").count():
            continue
        assert_arrows_point_at_their_parts(page, f"while typing {page.inner_text('#demo-host')!r}")     # half-typed: already over where the host will be
        page.evaluate("window.dispatchEvent(new Event('resize'))")      # and a resize in the middle of typing measures a half-typed name: three pieces on one line
        run(40)
        if page.locator("#demo-host .caret").count():
            assert_arrows_point_at_their_parts(page, f"after a resize while typing {page.inner_text('#demo-host')!r}")
            checked += 1
        if checked >= 4:
            break
    assert checked >= 4, "never caught it half-typed"


def test_if_the_script_never_runs_no_arrow_points_at_a_guess(open_page, server):
    page, _ = open_page(visit=False)
    page.route("**/script.js", lambda r: r.abort())
    page.goto(f"{server.url}/index.html")
    seen = page.evaluate("[...document.querySelectorAll('.slip-url .arrow')].map(a => getComputedStyle(a).visibility)")
    assert seen == ["hidden", "hidden"], seen
    assert page.locator(".note-host").inner_text().strip() and page.locator(".note-key").inner_text().strip(), "the words must stay"


def test_the_arrows_follow_the_link_when_only_its_box_changes_size_and_not_the_window(open_page):
    page, _ = open_page(width=1280)
    page.evaluate("document.querySelector('#slip').style.width = '520px'")          # a narrower box, same window: only a ResizeObserver notices
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after the box narrowed on its own")
    page.evaluate("document.querySelector('#slip').style.width = ''")
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after the box was restored")


def test_the_arrows_are_aimed_again_when_the_real_fonts_arrive_late(open_page, server):
    """The handwriting and the monospace face change the width of everything. Hold every font back, look, let them go, look again."""
    page, _ = open_page(visit=False, width=390)
    held = []
    page.route(re.compile(r".*\.(woff2?|ttf|otf)(\?.*)?$"), lambda route: held.append(route))
    page.goto(f"{server.url}/index.html", wait_until="domcontentloaded")
    page.wait_for_timeout(600)
    assert_arrows_point_at_their_parts(page, "before the fonts arrived")
    before = page.evaluate("document.querySelector('#demo-host').getBoundingClientRect().width")
    for route in held:
        route.continue_()
    page.wait_for_load_state("networkidle")
    page.evaluate(FRAMES)
    after = page.evaluate("document.querySelector('#demo-host').getBoundingClientRect().width")
    assert held, "the page loads no font files: this test is not exercising anything"
    assert abs(before - after) > 1, "the fonts did not change the layout, so a stale arrow could not be noticed"
    assert_arrows_point_at_their_parts(page, "after the fonts arrived")


@pytest.mark.parametrize("width", [1280, 390])
def test_a_change_of_language_aims_the_arrows_again_even_when_nothing_else_would_tell_them(open_page, server, width):
    """Without a ResizeObserver, only the language switch itself can notice that the notes are now a different width."""
    page, _ = open_page(visit=False, width=width)
    page.add_init_script("delete window.ResizeObserver;")
    page.goto(f"{server.url}/index.html")
    page.wait_for_load_state("networkidle")
    assert_arrows_point_at_their_parts(page, "as loaded in English")
    page.click("[data-set-lang='zh-Hant']")
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after switching to Chinese")
    page.click("[data-set-lang='en']")
    page.evaluate(FRAMES)
    assert_arrows_point_at_their_parts(page, "after switching back")


# The two tests above pass whichever of the two notices first, so each can hide the loss of the other, and which one wins depends on
# how fast the Chinese face arrives (on GitHub's runner a page with either one taken out passed). These two leave only one of them.
def test_the_language_switch_itself_aims_the_arrows_when_no_font_is_left_to_arrive(open_page, server):
    page, _ = open_page(visit=False, width=1280)
    page.add_init_script("delete window.ResizeObserver;")
    page.goto(f"{server.url}/index.html")
    page.wait_for_load_state("networkidle")
    for lang in ("zh-Hant", "en"):                              # both faces are now loaded: no `loadingdone` will fire again
        page.click(f"[data-set-lang='{lang}']")
        page.wait_for_load_state("networkidle")
        fonts_arrived(page)
    for lang in ("zh-Hant", "en"):
        page.click(f"[data-set-lang='{lang}']")
        page.evaluate(FRAMES)
        assert_arrows_point_at_their_parts(page, f"switching to {lang} with every font already there")


def test_a_chinese_face_that_arrives_after_the_switch_aims_the_arrows_again(open_page, server):
    page, _ = open_page(visit=False, width=1280)                # wide: on a phone the notes are held by the edge and hide the difference
    held = []
    page.route(re.compile(r".*iansui.*\.woff2"), lambda route: held.append(route))
    page.add_init_script("delete window.ResizeObserver;")
    page.goto(f"{server.url}/index.html")
    page.wait_for_load_state("networkidle")
    widths = "[...document.querySelectorAll('.slip-url .note')].map(n => n.offsetWidth)"
    page.click("[data-set-lang='zh-Hant']")
    wait_until(page, "document.fonts.status === 'loading'")
    page.evaluate(FRAMES)
    assert held, "the Chinese face was not asked for: this test is not exercising anything"
    assert_arrows_point_at_their_parts(page, "in Chinese, before its face arrived")
    before = page.evaluate(widths)
    for route in held:
        route.continue_()
    wait_until(page, "document.fonts.status === 'loaded'")
    page.evaluate(FRAMES)
    assert page.evaluate(widths) != before, "the face did not change the notes, so a stale arrow could not be noticed"
    assert_arrows_point_at_their_parts(page, "after the Chinese face arrived")


# ---------------------------------------------------------------------------------------------------- written, not typed
def test_a_handwritten_note_is_written_by_adding_letters_never_by_redrawing_the_ones_before(open_page):
    page, _, run = clocked(open_page, width=1280)
    run(200)
    page.evaluate("document.querySelector('.note-host').scrollIntoView({block: 'center'})")
    run(100)
    note = "document.querySelector('.note-host span[lang=en]')"
    seen = []
    for _ in range(40):
        run(60)
        if page.evaluate(f"{note}.querySelectorAll('.ink').length") >= 2:
            break
    assert page.evaluate(f"{note}.querySelectorAll('.ink').length") >= 2, "the note never started to be written"
    page.evaluate(f"window.__first = {note}.querySelector('.ink'); window.__firstText = window.__first.textContent")
    before = page.evaluate(f"{note}.querySelectorAll('.ink').length")
    run(200)
    assert page.evaluate(f"{note}.querySelector('.ink') === window.__first && window.__first.isConnected"), "the first letter was drawn again"
    assert page.evaluate(f"{note}.querySelectorAll('.ink').length") > before, "more letters should have been added"
    assert page.evaluate("window.__first.textContent") == page.evaluate("window.__firstText")
    assert page.evaluate("getComputedStyle(window.__first).animationName") == "ink-in", "a letter should be wiped in, not just appear"
    for _ in range(80):                                                  # (the English side: about 45 letters at 52ms each)
        run(100)
        if not page.evaluate(f"{note}.querySelectorAll('.untyped, .caret').length"):
            break
    full = page.evaluate(f"{note}.textContent")
    assert full == "Cloudflare picks this part. New on every run.", full
    assert page.evaluate(f"{note}.querySelectorAll('.untyped, .caret').length") == 0
    assert page.evaluate(f"{note}.querySelectorAll('.ink').length") == len(full.replace(' ', ''))     # one span per letter that is not a space


def test_what_is_on_screen_while_a_note_is_written_is_always_a_prefix_of_the_whole_note(open_page):
    page, _, run = clocked(open_page, width=390)
    run(200)
    page.evaluate("document.querySelector('.note-key').scrollIntoView({block: 'center'})")
    run(100)
    note = "document.querySelector('.note-key span[lang=en]')"
    whole = page.evaluate(f"{note}.textContent")
    seen = set()
    for _ in range(60):
        run(50)
        text = page.evaluate(f"[...{note}.childNodes].filter(n => !(n.classList && n.classList.contains('untyped')) && !(n.classList && n.classList.contains('caret'))).map(n => n.textContent).join('')")
        assert whole.startswith(text), (text, whole)
        seen.add(len(text))
    assert len(seen) > 10, "it should have been seen at many stages"


def test_the_ink_is_only_for_the_handwritten_notes_and_never_for_the_link_or_with_reduced_motion(open_page):
    page, _, run = clocked(open_page, width=1280)
    run(4000)
    assert page.locator("#demo-url .ink, #demo-where .ink").count() == 0
    still, _ = open_page(width=1280)                                     # open_page's default: reduced motion
    still.evaluate("document.querySelector('.note-host').scrollIntoView({block: 'center'})")
    still.wait_for_timeout(300)
    assert still.locator(".ink").count() == 0
    assert still.locator(".note-host span[lang=en]").inner_text().strip() == "Cloudflare picks this part. New on every run."


# ---- the chapters of things to try: every step can really be done in this screen, and finishing them is noticed

def mission_form(page, targets="https://example.org/x", mode=None, **fields):
    """Open the new-link form on the screen, fill it and press the create button; wait for the new row."""
    before = sim_rows(page).count()
    page.locator("#sim").focus()
    page.keyboard.press("n")
    page.fill("#sim-f-targets", targets)
    if mode:
        page.select_option("#sim-f-mode", mode)
    if fields:
        page.locator(".sim-coll").evaluate("e => e.open = true")
    for name, value in fields.items():
        page.fill(f"#sim-f-{name}", value)
    page.click('.sim-dialog [data-id="ok"]')
    wait_until(page, f"document.querySelectorAll('#sim .sim-rows .sim-row').length === {before + 1}", 4)


def mission_keys(page, *keys):
    page.locator("#sim").focus()
    for key in keys:
        page.keyboard.press(key)


def mission_setting(page, key, value=None, preset=None):
    mission_keys(page, "k")
    page.select_option("#sim-level", "advanced")
    if preset:
        page.select_option("#sim-preset", preset)
        page.click('.sim-dialog [data-id="apply-preset"]')
    else:
        page.click(f'[data-key="{key}"]')
        page.fill("#sim-value", value)
        page.keyboard.press("Enter")
    page.click('.sim-dialog [data-id="ok"]')


def mission_edit(page):
    mission_keys(page, "t")
    page.fill("#sim-f-targets", "https://example.org/changed")
    page.click('.sim-dialog [data-id="ok"]')


def mission_hard(page):
    mission_keys(page, "D")
    page.click('.sim-dialog [data-id="yes"]')


def mission_qr(page):
    mission_keys(page, "q")
    page.keyboard.press("Escape")


HOW = {
    "new": lambda p: mission_form(p),
    "suffix": lambda p: mission_form(p, token="a"),
    "name": lambda p: mission_form(p, name="mine"),
    "copy": lambda p: mission_keys(p, "c"),
    "qr": mission_qr,
    "save": lambda p: mission_keys(p, "s"),
    "extend": lambda p: mission_keys(p, "e"),
    "pause": lambda p: mission_keys(p, "p"),
    "resume": lambda p: mission_keys(p, "p"),
    "edit": mission_edit,
    "clone": lambda p: (mission_keys(p, "y"), p.click('.sim-dialog [data-id="ok"]'), p.wait_for_timeout(900)),
    "ttl": lambda p: mission_form(p, ttl="5") if p.locator(".sim-dialog").count() == 0 else None,
    "cap": lambda p: mission_form(p, maxo="3"),
    "soft": lambda p: mission_keys(p, "d"),
    "revive": lambda p: mission_keys(p, "e"),
    "hard": mission_hard,
    "note": lambda p: mission_form(p, mode="note", message="hi"),
    "count": lambda p: mission_form(p, mode="count"),
    "box": lambda p: mission_form(p, "https://a.example https://b.example", mode="box"),
    "trap": lambda p: mission_form(p, "https://a.example !", mode="door"),
    "password": lambda p: mission_form(p, password="sesame"),
    "passes": lambda p: mission_form(p, passes="3"),
    "weight": lambda p: mission_form(p, "https://a.example*3 https://b.example", mode="box"),
    "country": lambda p: mission_form(p, geo="TW=https://tw.example"),
    "continent": lambda p: mission_form(p, geo="asia=https://asia.example"),
    "lang": lambda p: mission_form(p, geo="lang:ja=https://ja.example"),
    "device": lambda p: mission_form(p, geo="device:ios=https://ios.example"),
    "starts": lambda p: mission_form(p, starts="+1h"),
    "length": lambda p: mission_setting(p, "token_length", "6"),
    "mode": lambda p: mission_setting(p, "default_mode", "note"),
    "preset": lambda p: mission_setting(p, None, preset="fun"),
    "override": lambda p: mission_form(p, message="hi", ovr="theme=dark"),
    "export": lambda p: mission_keys(p, "x"),
    "rescan": lambda p: mission_keys(p, "r"),
}


def mission_chapters():
    return json.loads((DOCS / "data" / "missions.json").read_text(encoding="utf-8"))["chapters"]


def test_every_step_in_every_chapter_can_be_done_and_finishing_is_celebrated(open_page):
    chapters = mission_chapters()
    ids = [i["id"] for c in chapters for i in c["items"]]
    assert sorted(ids) == sorted(HOW), "a step without a way to do it here has never been proved possible"
    page, problems = open_page(motion=True)
    for number, chapter in enumerate(chapters):
        page.locator("#chapter-tabs button").nth(number).click()
        for n, item in enumerate(chapter["items"], 1):
            assert item["id"] not in done_missions(page) or item["id"] in ("new", "ttl"), f"{item['id']} was ticked before it was done"
            HOW[item["id"]](page)
            assert item["id"] in done_missions(page), f"doing {item['id']} did not tick it"
        assert page.inner_text("#sim-count") == f"{len(chapter['items'])} / {len(chapter['items'])}"
        assert page.locator("#achievement.on").count() == 1
        assert chapter["badge"]["en"] in page.locator("#achievement-name").text_content()
        assert page.locator("#chapter-tabs button").nth(number).inner_text().startswith("✓")
        assert prize_icon(page, chapter["id"]) == "🏅"
        assert page.locator("#poem").is_visible() == (number == len(chapters) - 1), "the poem is the prize for all of them"
    assert [v.inner_text() for v in page.locator("#poem .verse").all()] == [c["hook"]["en"] for c in chapters]
    assert page.inner_text("#sim-total") == f"{len(ids)} / {len(ids)}"
    assert page.locator("#fireworks.on").count() == 1
    assert problems == []


def prize_icon(page, chapter_id):
    return page.evaluate(f"getComputedStyle(document.querySelector('[data-chapter={chapter_id}] .prize'), '::before').content").strip('" ')


@pytest.mark.parametrize("lang, key", [("en", "en"), ("zh-Hant", "zh")])
def test_the_switcher_names_each_group_in_the_readers_language_and_counts_its_ticks(open_page, lang, key):
    chapters = mission_chapters()
    page, problems = open_page(width=360)
    page.click(f'[data-set-lang="{lang}"]')
    names = page.locator("#chapter-tabs .tab-name")
    assert [n.inner_text().strip() for n in names.all()] == [c["title"][key] for c in chapters]
    counts = page.locator("#chapter-tabs .tab-count")
    assert [c.inner_text() for c in counts.all()] == [f"0 / {len(c['items'])}" for c in chapters]
    mission_keys(page, "c", "e")                                        # one step in the first group, one in the second
    assert [c.inner_text() for c in counts.all()][:3] == ["1 / 6", "1 / 5", "0 / 5"]
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert problems == []


def test_the_reward_and_the_hook_of_a_group_are_on_show_before_anything_is_ticked(open_page):
    first = mission_chapters()[0]
    page, _ = open_page()
    box = page.locator(f'[data-chapter="{first["id"]}"]')
    assert box.locator(".hook").inner_text().strip() == first["hook"]["en"]
    assert box.locator(".prize").is_visible() and first["badge"]["en"] in box.locator(".prize").inner_text()
    assert prize_icon(page, first["id"]) == "🔒" and page.locator("#poem").is_hidden()


def test_only_the_chosen_chapter_is_shown_and_nothing_celebrates_early(open_page):
    page, _ = open_page(motion=True)
    shown = lambda: [c.get_attribute("data-chapter") for c in page.locator(".chapter").all() if c.is_visible()]  # noqa: E731
    ids = [c["id"] for c in mission_chapters()]
    assert shown() == ids[:1]
    page.locator("#chapter-tabs button").nth(3).click()
    assert shown() == ids[3:4] and page.inner_text("#sim-count") == "0 / 6"
    mission_keys(page, "c", "e", "p")
    mission_form(page, mode="box")                                      # a blind box with one target is not the step that asks for two
    assert set(done_missions(page)) == {"copy", "extend", "pause", "new"}   # not "resume", not "revive", not "box"
    assert page.locator("#achievement.on").count() == 0 and page.locator("#fireworks.on").count() == 0


def test_with_reduced_motion_finishing_a_chapter_still_shows_its_badge_and_there_are_no_fireworks_at_the_end(open_page):
    page, _ = open_page()                                               # open_page's default: reduced motion
    for chapter in mission_chapters():
        for item in chapter["items"]:
            HOW[item["id"]](page)
    assert page.locator("#achievement.on").count() == 1
    assert page.inner_text("#sim-total").split(" / ")[0] == page.inner_text("#sim-total").split(" / ")[1]
    assert page.locator("#fireworks.on").count() == 0
    assert page.locator("#poem").is_visible()                           # the poem is words, not motion: it stays
