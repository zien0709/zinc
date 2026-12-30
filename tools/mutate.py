"""Mutation check: break the code on purpose, one small change at a time, and confirm the tests notice.

    python tools/mutate.py            # run every mutation (about 10 minutes)
    python tools/mutate.py S4 K1      # only these ids
    python tools/mutate.py --list
    python tools/mutate.py --report reports/mutation.json     (machine-readable result; MUTATE_JOBS=4 to run 4 at once)

A mutant that SURVIVES (all tests still pass) means a behaviour nobody is checking. Each run happens in a
throw-away copy of the project, so the real files are never touched.
A mutant whose tests need a real browser or node reports SKIPPED where there is none (nothing could be checked: it counts
as neither caught nor missed). So does a mutant that only a test of another system can catch (NOT_ON_WINDOWS): where that
test is skipped, running the mutant would show a "survivor" that the Linux run has already caught.
"""
from __future__ import annotations

import concurrent.futures as cf
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAST = ["tests/test_core.py", "tests/test_server.py", "tests/test_scan_locale.py", "tests/test_reputation.py",
        "tests/test_options.py", "tests/test_qr.py", "tests/test_tunnel_manager.py", "tests/test_settings_wiring.py",
        "tests/test_features.py", "tests/test_notify_edit.py", "tests/test_gaps.py", "tests/test_fuzz_settings.py"]
ADMIN = ["tests/test_admin_features.py"]
TUI = ["tests/test_tui.py", "tests/test_tui_settings.py"]
GAPS = ["tests/test_gaps.py"]
CRAWL = ["tests/test_crawlers.py"]
SIM = ["tests/test_sim_parity.py"]                                          # the pretend terminal against the real rules (needs node)
TOOLS = ["tests/test_tools.py"]
WFT = ["tests/test_workflows.py"]
DEBSUM = ["tests/test_workflows.py", "-k", "checksum_list or that_line"]     # the .deb is named in SHA256SUMS.txt: where the line sits, and what it really writes
SITE = "tests/test_site_browser.py"          # these need Playwright + Chromium; where there is none they skip, and the mutant is reported SKIPPED
ARROWS = [SITE, "-k", "pen_arrow or arrows or arrow_points or even_when_nothing"]                  # the pen arrows on the first screen
DEMO = [SITE, "-k", "demo or changes_by_itself or each_cycle or pause_holds or holds_still or reduced_motion or another_one or burn or never_shows or old_secret or written_out or highlighter or never_breaks"]
INK = [SITE, "-k", "written_by_adding or prefix_of_the_whole or ink_is_only or written_out"]               # the handwritten notes are inked letter by letter
I18N = ["tests/test_i18n.py"]                                           # the tool's half, and the node half of the page's keys
I18N_PAGE = ["tests/test_i18n.py", "tests/test_i18n_browser.py"]        # the page laying a language over itself (the browser tests are SKIPPED where there is no Chromium)
PURE = ["tests/test_site.py::test_the_pure_helpers_in_script_js_behave"]     # the typewriter and the word list, under node
LIMITS = ["tests/test_limits.py"]                              # what zinc cannot do, written once, and the proof that each claim holds
PARALLEL = ["tests/test_parallel.py"]                         # the suite may run on several cores: nothing in it may assume it is alone
DEFER = ["tests/test_site.py::test_the_try_it_script_waits_for_the_page_and_the_three_that_decide_what_it_looks_like_do_not",
         "tests/test_site_browser.py::test_the_first_paint_is_already_in_the_visitors_language_and_theme_even_when_script_js_is_slow"]     # which scripts may wait for the page
RNOTES = ["tests/test_release_notes.py"]                       # the order of the release notes, against throw-away git repositories
TRACE = ["tests/test_trace.py"]                                  # the judge of commits and change records, against throw-away git repositories
GLIBCF = ["tests/test_glibc_floor.py"]                                # which glibc a Linux program needs, read from inside it
GLIBC = ["tests/test_linux_glibc.py"]                                # the warning about v0.1.2's Linux files, held to the link it is about
SHIFT = ["tests/test_site.py::test_the_notes_are_aimed_with_translate_and_not_with_margins",
         "tests/test_site.py::test_the_fonts_the_first_screen_is_set_in_are_preloaded_so_that_they_are_there_before_it_is_painted",
         "tests/test_site_browser.py::test_aiming_a_note_moves_it_with_translate_and_leaves_the_layout_alone"]     # the page must not jump about while it loads
AIMED = ["tests/test_site_browser.py::test_aiming_a_note_moves_it_with_translate_and_leaves_the_layout_alone"]    # the one browser test that hands every note and arrow a known aim
RUNNER = ["tests/test_tools.py", "-k", "test_runner_"]                                        # the runner itself: a copy that will not go away, one mutant that blows up, tests Windows skips
ROLES = ["tests/test_site.py::test_no_element_is_given_a_role_it_may_not_have"]                # roles that the element may take
SITEVER = ["tests/test_site_version.py"]                           # which release is newer, pre-releases included
WEIGHT = ["tests/test_weight.py"]                                    # what a visitor downloads to open the website, against its budget
SECURITY = ["tests/test_security_policy.py"]
TEACH = ["tests/test_teaching.py", "tests/test_sync_docs.py::test_every_copy_in_the_repository_is_in_step"]      # TEACHING.md: complete, and in step with the data                          # where to report a vulnerability, in both languages
BETA = ["tests/test_beta.py"]                                          # how to get a pre-release, named from the version, and gone when the release comes

# (id, file, old, new, what a good test suite would say, test files)
M: list[tuple[str, str, str, str, str, list[str]]] = [
    # ---- server: who gets in, what they see ----
    ("S1", "zinc/server.py", ' or request.match_info.get("token") != link.token:', ":", "a wrong secret suffix still works", FAST),
    ("S2", "zinc/server.py", "return bool(re.search(o.bot_regex, ua[:300], re.I))", "return False", "link-preview bots are served like humans", FAST),
    ("S3", "zinc/server.py", "if not store.has_hit(link.id, vid, \"open\") or", "if False and not store.has_hit(link.id, vid, \"open\") or", "/go works without opening the gate first", FAST),
    ("S4", "zinc/server.py", "ok = await asyncio.get_running_loop().run_in_executor(None, check_password, pw, link.spec.pw_hash)", "ok = True", "any password unlocks", FAST),
    ("S5", "zinc/server.py", "len(mine) >= o.unlock_tries or", "len(mine) > o.unlock_tries or", "one extra password guess allowed", FAST),
    ("S6", "zinc/server.py", "if not let_in(request, link):                         # nothing", "if False:                         # nothing", "the password gate is skipped", FAST),
    ("S7", "zinc/server.py", 'store.count_hits(link.id, "pass") >= link.spec.max_passes', 'store.count_hits(link.id, "pass") > link.spec.max_passes', "one pass too many", FAST),
    ("S8", "zinc/server.py", "\"base-uri 'none'; form-action 'none'; frame-ancestors 'none'\")", "\"base-uri 'none'; frame-ancestors 'none'\")", "CSP loses form-action", FAST),
    ("S9", "zinc/server.py", "script = f\"script-src 'nonce-{nonce}'\" if nonce else \"script-src 'none'\"", "script = \"script-src 'unsafe-inline'\"", "CSP allows any inline script", FAST),
    ("S10", "zinc/server.py", 'resp.headers["Cache-Control"] = "no-store"', "pass", "pages become cacheable", FAST),
    ("S11", "zinc/server.py", '        if link.status in ("starting", "live", "paused"):\n            store.set_status(link.id, "soft_dead"', '        if False:\n            store.set_status(link.id, "soft_dead"', "lazy death never happens", FAST),
    ("S12", "zinc/server.py", '        if not admitted:\n            tell("open", link, geo)', '        if True:\n            tell("open", link, geo)', "refreshing re-announces to the webhook", FAST),
    ("S14", "zinc/server.py", 'store.add_hit(link.id, "open", vid, geo.country, geo.continent, lang_of(request), now=now)', 'store.add_hit(link.id, "open", vid, None, None, lang_of(request), now=now)', "region stats lose the country", FAST),
    ("S15", "zinc/server.py", "status=int(o.redirect_status)", "status=302", "redirect_status ignored", FAST),
    ("S16", "zinc/server.py", "        if passes_used_up(link):                      # that was the last allowed pass", "        if False:                      # that was the last allowed pass", "the link survives its last allowed pass", FAST),
    ("S17", "zinc/server.py", " or len(link_attempts) >= max(30, o.unlock_tries * 10)", "", "no per-link cap on password guessing", FAST),
    ("S18", "zinc/server.py", "if spec.starts_at and now < spec.starts_at:", "if False:", "the start time is ignored", FAST),
    ("S19", "zinc/server.py", 'key_ip, key_ua = ("" if o.unique_by == "ua" else ip), ("" if o.unique_by == "ip" else ua)', "key_ip, key_ua = ip, ua", "unique_by ignored", FAST),
    ("S20", "zinc/server.py", "unlocked.add(f\"{person(request, link)}|{ticket}\")", "pass", "a correct password does not unlock", FAST),
    ("S21", "zinc/server.py", 'app.router.add_route("*", "/{tail:.*}", root)', 'app.router.add_get("/{tail:.*}", root)', "other methods get 405 instead of the decoy", FAST),
    ("S22", "zinc/server.py", "mine = attempts.get(who) or deque()", "mine = attempts.setdefault(who, deque())", "refused unlock requests grow memory without bound", GAPS),
    ("S23", "zinc/server.py", "if len(attempts) > 1000:", "if len(attempts) > 10**9:", "the attempt table is never pruned", GAPS),
    ("S24", "zinc/server.py", "        attempts[who] = mine\n", "", "password attempts are never remembered per visitor", FAST),
    ("W1", "zinc/reputation.py", 'return self.skip(f"VirusTotal 提交失敗 HTTP {r.status}")', "pass", "a failed VT submit continues with a bogus id", GAPS),
    ("W2", "zinc/reputation.py", "            if not await self.throttle.acquire():\n                break", "            if False:\n                break", "VT polling ignores the budget", GAPS),
    ("W3", "zinc/reputation.py", 'if r.status in (401, 403):\n                return self.skip("URLhaus Auth-Key 無效")', 'if False:\n                return self.skip("URLhaus Auth-Key 無效")', "URLhaus bad key is misread", GAPS),
    ("W4", "zinc/tunnel.py", "self.proc.kill()", "pass", "a hung cloudflared is never killed", GAPS),
    ("W5", "zinc/manager.py", "            self.store.set_scan(link_id, dump_scans(scans))\n            self.store.set_verdict(link_id, dump_verdicts(await self.reputation.check_all(urls, scans)))", "            pass", "rescan does nothing", GAPS),
    ("W6", "zinc/manager.py", 'self.errors["_ticker"] = str(e)', "raise", "one bad tick kills the ticker loop", GAPS),
    ("W7", "zinc/geo.py", 'return code if _ALPHA2.match(code) else None', "return code or None", "offline geo DB can return junk country codes", GAPS),
    ("W8", "zinc/config.py", 'if sys.platform == "win32" and env.get("APPDATA"):', 'if env.get("APPDATA"):', "APPDATA is used on non-Windows systems", GAPS),
    ("W9", "zinc/options.py", 'if p.username or p.password:', 'if False:', "webhook URLs with embedded credentials are accepted", GAPS),
    ("W10", "zinc/scan.py", "uniq = list(dict.fromkeys(u for u in urls if u))", "uniq = [u for u in urls if u]", "duplicate targets are scanned twice", GAPS),
    ("W11", "zinc/server.py", '        if is_bot(o, ua):\n            return decoy(o)\n        if effective_state(link, now, store.count_opens(link.id), admitted=True) == "dead":', '        if False:\n            return decoy(o)\n        if effective_state(link, now, store.count_opens(link.id), admitted=True) == "dead":', "bots can use the unlock endpoint", GAPS),
    ("W12", "zinc/reputation.py", 'return Finding(self.name, "warn",\n                           f"URLhaus lists this URL; its status could not be read: {url_status}")',
     'return self.skip(f"URLhaus lists this URL; its status could not be read: {url_status}")',
     "an unrecognized or missing URLhaus status is not a warning", FAST),
    ("W13", "zinc/reputation.py", 'f"URLhaus lists this URL; its status could not be read: {url_status}"',
     'f"URLhaus URL status is unknown: {url_status}"',
     "URLhaus status fallback loses its explicit explanation", FAST),
    # ---- routing ----
    ("R1", "zinc/resolver.py", 'digest = hashlib.sha256(f"{salt}:{vid}".encode()).digest()', 'digest = hashlib.sha256(f"{vid}".encode()).digest()', "A/B split ignores the per-link salt", FAST),
    ("R2", "zinc/resolver.py", "if geo.country and geo.country in by_match:", "if False:", "a country rule loses to its continent", FAST),
    ("R3", "zinc/resolver.py", "for key in (t, t.split(\"-\")[0]):", "for key in (t.split(\"-\")[0], t):", "zh beats zh-tw", FAST),
    ("R4", "zinc/resolver.py", "if any(k in ua for k in _IOS):", "if False:", "iPhones are not detected", FAST),
    ("R5", "zinc/resolver.py", 'device in ("ios", "android")', 'device in ("android",)', "mobile rule skips iOS", FAST),
    ("R6", "zinc/geo.py", "if not _ALPHA2.match(raw) or raw.upper() in _UNKNOWN_CODES:", "if not _ALPHA2.match(raw):", "unknown country codes XX/T1 count as places", FAST),
    # ---- scanner (SSRF) ----
    ("C1", "zinc/scan.py", "or addr.is_reserved or addr.is_unspecified or not addr.is_global)", "or addr.is_reserved or addr.is_unspecified)", "CGNAT 100.64/10 and other non-global ranges look public", FAST),
    ("C8", "zinc/scan.py", "elif addr in _NAT64:", "elif False:", "64:ff9b::7f00:1 (NAT64 around 127.0.0.1) looks public", FAST),
    ("C9", "zinc/scan.py", '("64:ff9b:1::/48", "fec0::/10")', '("64:ff9b:1::/48",)', "site-local IPv6 looks public", FAST),
    ("C2", "zinc/scan.py", ' or h.endswith(".local") or h.endswith(".internal")', "", ".local/.internal hosts are fetched", FAST),
    ("C3", "zinc/scan.py", "if ip_is_public(i[4][0])]", "if True]", "DNS answers are not filtered", FAST),
    ("C4", "zinc/scan.py", "if not allow_private and literal_host_blocked(target.host or \"\"):", "if False:", "literal private hosts are fetched", FAST),
    ("C5", "zinc/scan.py", "for _ in range(max_hops + 1):", "for _ in range(max_hops + 2):", "one redirect too many", FAST),
    ("C6", "zinc/scan.py", 'if urlsplit(v).scheme in ("http", "https")}', "if True}", "javascript: hreflang links accepted", FAST),
    ("C7", "zinc/scan.py", "await resp.content.read(max_bytes)", "await resp.content.read()", "no body size cap", FAST),
    # ---- safety checks ----
    ("P1", "zinc/reputation.py", 'return bool(domain) and (host == domain or host.endswith("." + domain))', "return bool(domain) and host.endswith(domain)", "look-alike domains match the allow/blocklist", FAST),
    ("P2", "zinc/reputation.py", "    if p.username or p.password:\n        return True", "    if False:\n        return True", "user:pass@ urls are sent to third parties", FAST),
    ("P3", "zinc/reputation.py", "k.lower() in _SECRET_KEYS", "k in _SECRET_KEYS", "TOKEN= (upper case) is not recognised as a secret", FAST),
    ("P4", "zinc/reputation.py", "if len(self._day) >= self.per_day:", "if len(self._day) > self.per_day:", "daily quota off by one", FAST),
    ("P5", "zinc/reputation.py", "if len(self._window) >= self.per_minute:", "if len(self._window) > self.per_minute:", "per-minute quota off by one", FAST),
    ("P6", "zinc/reputation.py", 'level = max((f.level for f in findings), key=ORDER.__getitem__, default="ok")', 'level = min((f.level for f in findings), key=ORDER.__getitem__, default="ok")', "best finding wins instead of the worst", FAST),
    ("P7", "zinc/reputation.py", "elif has_secret_params(url) and not self.s.send_secret_urls:", "elif False:", "token-like urls are sent to third parties", FAST),
    ("P8", "zinc/reputation.py", 'if res.level != "skip" and self.cache_ttl > 0:', "if self.cache_ttl > 0:", "failed lookups are cached", FAST),
    ("P9", "zinc/reputation.py", 'if _in_domain(host, "trycloudflare.com"):', "if False:", "tunnel loops are not flagged", FAST),
    # ---- settings / secrets ----
    ("F1", "zinc/config.py", '            text = text.replace(s, "***")', "            pass", "API keys survive scrubbing", FAST),
    ("F2", "zinc/config.py", 'return key[:4] + "…" + key[-4:] if len(key) > 10 else "•" * len(key)', "return key", "keys are shown in full", FAST + TUI),
    ("F3", "zinc/config.py", "os.chmod(path, 0o600)", "os.chmod(path, 0o644)", "the key file is world-readable", FAST),
    ("K1", "zinc/secret.py", "return hmac.compare_digest(got.hex(), want)", "return True", "every password matches", FAST),
    ("K2", "zinc/secret.py", "    if not is_hash(stored):\n        return False\n    _, iters", "    _, iters", "malformed hashes raise", FAST),
    # ---- model rules ----
    ("M1", "zinc/models.py", 'or token in (".", "..")', "", "a vanity suffix of '..' is accepted", FAST),
    ("M2", "zinc/models.py", "len(token) > 64", "len(token) > 640", "over-long suffix accepted", FAST),
    ("M3", "zinc/models.py", "0 <= spec.max_passes <= 1_000_000", "0 <= spec.max_passes <= 10_000_000", "pass limit range", FAST),
    ("M4", "zinc/lifecycle.py", "human_opens >= link.max_opens", "human_opens > link.max_opens", "max_opens allows one extra visitor", FAST),
    ("M5", "zinc/lifecycle.py", "not admitted and human_opens", "human_opens", "admitted visitors are locked out at the last step", FAST),
    ("M6", "zinc/lifecycle.py", "now >= link.expires_at", "now > link.expires_at", "expiry boundary", FAST),
    # ---- manager ----
    ("N1", "zinc/manager.py", 'if w and w[1].level == "block" and self.settings.block_on_malicious and not force:', "if False:", "malicious targets are never blocked", FAST),
    ("N2", "zinc/manager.py", 'if w and w[1].level == "block" and self.settings.block_on_malicious and not force:', 'if w and w[1].level == "block" and self.settings.block_on_malicious:', "force override does nothing", FAST),
    ("N3", "zinc/manager.py", "        spec.token = link.token\n", "", "editing a link can change its secret suffix", FAST),
    ("N4", "zinc/manager.py", "if rt and spec.pw_hash != link.spec.pw_hash:", "if False:", "old unlocks survive a password change", FAST),
    ("N5", "zinc/manager.py", 'elif link.status == "soft_dead" and link.grace_until is not None and now >= link.grace_until:', "elif False:", "soft-dead links never get hard-killed", FAST),
    ("N6", "zinc/manager.py", "if ttl_s is not None:  # the clock starts", "if False:  # the clock starts", "links never expire", FAST),
    ("N7", "zinc/manager.py", "scans, verdicts, note = await self._vet(spec, force)\n        self.store.set_spec", "scans, verdicts, note = {}, {}, ''\n        self.store.set_spec", "edits skip the safety checks", FAST),
    # ---- webhooks ----
    ("Y1", "zinc/notify.py", "if v is not None and k in _FIELDS}", "if v is not None}", "webhook bodies can carry arbitrary fields (IP, token...)", FAST),
    ("Y2", "zinc/notify.py", "hmac.new(s.webhook_secret.encode(), body, hashlib.sha256)", "hmac.new(s.webhook_secret.encode(), b'', hashlib.sha256)", "signature does not cover the body", FAST),
    ("Y3", "zinc/notify.py", '"allowed_mentions": {"parse": []}', '"allowed_mentions": {"parse": ["everyone"]}', "a label can ping @everyone", FAST),
    ("Y4", "zinc/notify.py", 'self.last_error = f"webhook 送不出去：{type(e).__name__}"', 'self.last_error = f"webhook 送不出去：{e}"', "error text leaks the secret webhook host", FAST),
    ("Y5", "zinc/notify.py", "allow_redirects=False,", "allow_redirects=True,", "webhook redirects are followed", FAST),
    ("Y6", "zinc/notify.py", "if len(self._recent) >= self.s.webhook_max_per_min:", "if len(self._recent) > self.s.webhook_max_per_min:", "rate cap off by one", FAST),
    # ---- export / view ----
    ("X1", "zinc/export.py", 'return "\'" + text if text[:1] in ("=", "+", "-", "@", "\\t", "\\r") else text', "return text", "CSV formula injection", FAST + ADMIN),
    ("X2", "zinc/export.py", '(row["vid"] or "")[:8]', '(row["vid"] or "")', "full visitor ids in the export", ADMIN),
    ("V1", "zinc/view.py", "    if when <= now:", "    if False:", "past start times accepted", ADMIN),
    ("V2", "zinc/view.py", "        if n <= 0:", "        if False:", "+0 start time accepted", ADMIN),
    ("VW1", "zinc/view.py", "        if not math.isfinite(n):", "        if False:", "+inf as a start time is accepted and crashes later", ADMIN),
    ("VW2", "zinc/view.py", " or when - now > MAX_START_DAYS * 86400", "", "a start time years in the future is accepted", ADMIN),
    ("VW3", "zinc/view.py", "when - now > MAX_START_DAYS * 86400", "when - now >= MAX_START_DAYS * 86400", "the farthest allowed start time is refused", ADMIN),
    # ---- adaptive locale ----
    ("L1", "zinc/locale.py", "        if q > 0:\n", "        if q >= 0:\n", "q=0 ('not acceptable') languages are accepted", FAST),
    ("L2", "zinc/locale.py", "items.append((-q, i, tag))", "items.append((-q, -i, tag))", "equal-q languages come out reversed", FAST),
    ("L3", "zinc/locale.py", 'if tag.lower() == "zh" and country in _ZH_COUNTRY:', "if False:", "bare 'zh' is not refined by country", FAST),
    ("L4", "zinc/locale.py", "if not out and country in _COUNTRY_LANG:", "if country in _COUNTRY_LANG:", "country overrides the browser's own language list", FAST),
    ("L5", "zinc/locale.py", "if not (t.lower() in seen or seen.add(t.lower()))]", "if not (t in seen or seen.add(t))]", "zh-TW and zh-tw are tried twice", FAST),
    ("L6", "zinc/locale.py", "if key in hreflang and is_http_url(hreflang[key]):", "if key in hreflang:", "a javascript: hreflang can become the redirect", FAST),
    ("L7", "zinc/locale.py", 'for key in [low, *_ALIASES.get(low, []), low.split("-")[0]]:', 'for key in [low.split("-")[0], low, *_ALIASES.get(low, [])]:', "bare language beats the exact regional tag", FAST),
    ("L8", "zinc/locale.py", "keep_blank_values=True) if k != key]", "keep_blank_values=True) if True]", "?hl= is duplicated instead of replaced", FAST),
    ("L9", "zinc/locale.py", '    if p.path not in ("", "/"):\n        return None                       # article', '    if False:\n        return None                       # article', "wikipedia article links are rewritten to the portal", FAST),
    ("L10", "zinc/locale.py", 'or not country or country == "US":', "or not country:", "apple.com US visitors get /us/", FAST),
    ("L11", "zinc/locale.py", 'if host == base or host.endswith("." + base):', "if host == base or host.endswith(base):", "notgoogle.com is treated as google.com", FAST),
    ("L12", "zinc/locale.py", "if not auto_locale or not is_http_url(url):", "if not auto_locale:", "non-http urls are rewritten", FAST),
    ("L13", "zinc/locale.py", "if scan and scan.hreflang:", "if False:", "the target's own hreflang is ignored", FAST),
    ("L14", "zinc/locale.py", 'return (new, f"rule:{tag}") if new != url else (url, None)', 'return (new, f"rule:{tag}")', "a no-op rewrite is reported as a rule hit", FAST),
    ("L15", "zinc/locale.py", "            if new is None:                      # this rule has nothing for that language: try the visitor's next one\n                continue\n", "", "a rule with nothing for the first language gives up instead of trying the next", FAST),
    # ---- stats / identity ----
    ("T3", "zinc/store.py", "\"SELECT COUNT(DISTINCT vid) n FROM hits WHERE link_id=? AND kind='open'\",", "\"SELECT COUNT(vid) n FROM hits WHERE link_id=? AND kind='open'\",", "unique visitors count repeat visits", FAST),
    ("T4", "zinc/store.py", "idx = minutes - 1 - int((now - t) // 60)", "idx = minutes - int((now - t) // 60)", "sparkline is shifted a minute", FAST),
    ("T5", "zinc/store.py", 'r["country"] or "??"', 'r["country"] or "XX"', "unknown-country bucket renamed", FAST),
    ("T6", "zinc/resolver.py", 'f"{salt}|{ip}|{user_agent}"', 'f"{ip}|{user_agent}"', "visitor ids can be joined across links", FAST),
    ("T7", "zinc/store.py", 'if kind not in ("open", "pass", "bot"):', "if False:", "bad hit kinds are stored", FAST),
    # ---- settings values / form parsing ----
    ("O1", "zinc/options.py", "(self.min is not None and num < self.min)", "(self.min is not None and num <= self.min)", "minimum value rejected", FAST),
    ("O2", "zinc/options.py", "(self.max is not None and num > self.max)", "(self.max is not None and num >= self.max)", "maximum value rejected", FAST),
    ("O3", "zinc/options.py", "if not math.isfinite(num):", "if False:", "NaN/inf pass every range check", FAST),
    ("O4", "zinc/options.py", '            if isinstance(raw, bool):\n                raise ValueError(f"「{name}」要是數字', '            if False:\n                raise ValueError(f"「{name}」要是數字', "true/false accepted as 1/0", FAST),
    ("O5", "zinc/options.py", "                bad = [i for i in out if i not in self.choices]", "                bad = []", "unknown list items accepted", FAST),
    ("O6", "zinc/options.py", "except (TypeError, ValueError, OverflowError):", "except (TypeError, ValueError):",
     "typing inf (or 1e999) into a whole-number setting crashes with OverflowError instead of explaining", FAST),
    ("V3", "zinc/view.py", "            if tail.isdigit():", "            if True:", "a url containing * crashes the form", FAST + ADMIN),
    ("V4", "zinc/view.py", 'name = chr(ord("A") + i) if i < 26 else f"V{i}"', 'name = chr(ord("A") + i) if i <= 26 else f"V{i}"', "the 27th target is named '['", FAST + ADMIN),
    ("V6", "zinc/view.py", 'f"*{v.weight}" if v.weight > 1 else ""', 'f"*{v.weight}" if v.weight >= 1 else ""', "weight 1 is written out as *1", FAST + ADMIN),
    # ---- release tooling ----
    ('J1', 'tools/ci_plan.py', 'release = ref.startswith("refs/tags/v")', 'release = ref.startswith("refs/tags/")', 'any tag, not just v-tags, publishes a release', TOOLS),
    ('J2', 'tools/ci_plan.py', 'pyinstaller = truthy(env.get("PYINSTALLER"), manual)', 'pyinstaller = truthy(env.get("PYINSTALLER"), True)', 'every push builds executables (burns the Actions quota)', TOOLS),
    ('J3', 'tools/ci_plan.py', 'cov=p == "3.13")', 'cov=True)', 'every test job measures coverage', TOOLS),
    ('J4', 'tools/ci_plan.py', 'if "macos" in chosen:', 'if True:', 'macOS (10x minutes) is always in the test matrix', TOOLS),
    ('J5', 'tools/ci_plan.py', 'nuitka = pyinstaller = mutation = live = True', 'nuitka = pyinstaller = mutation = live = False', 'a release run skips its checks', TOOLS),
    ('J6', 'tools/report.py', 'verdict = BAD if (failed or missing) else OK', 'verdict = BAD if failed else OK', 'a test job that never finished is not noticed', TOOLS),
    ('J7', 'tools/report.py', 'state, note = (WARN if exp else BAD), "not built (build failed or job did not run)"', 'state, note = OK, "not built (build failed or job did not run)"', 'a missing executable is not noticed', TOOLS),
    ('J8', 'tools/report.py', 'return (WARN if survivors else OK), summary, body', 'return OK, summary, body', 'surviving mutants are hidden', TOOLS),
    ('J9', 'tools/report.py', 'str(text).replace("|", "\\\\|").replace("\\n", " ")', 'str(text).replace("\\n", " ")', 'table cells containing | break the layout', TOOLS),
    ('J10', 'tools/report.py', 'overall = "NOT READY — fix the ❌ items first" if blockers else (', 'overall = "Ready" if True else (', 'blockers do not change the verdict', TOOLS),
    ('J11', 'tools/smoke.py', '"ok": all(r["status"] != "failed" for r in results) and any(r["status"] == "passed" for r in results)', '"ok": all(r["status"] != "failed" for r in results)', 'a run where everything was skipped counts as passing', TOOLS),
    ('J12', 'tools/smoke.py', 'ok = r.returncode == 0 and re.match', 'ok = re.match', 'a --version that crashes still passes', TOOLS),
    ('J13', 'tools/smoke.py', 'return drew and proc.returncode == 0, f"drew', 'return drew, f"drew', 'a UI that crashes on quit still passes', TOOLS),
    ('J14', 'tools/live_check.py', 'return scrub(str(text), self.secrets)[:400]', 'return str(text)[:400]', 'live-check output can leak API keys', TOOLS),
    ('J15', 'tools/live_check.py', 'if not rep.facts.get("public_url_answered"):', 'if False:', 'the destroy check passes vacuously', TOOLS),
    ('J16', 'tools/build_binary.py', 'if folder_build != args.name.endswith(".zip"):', 'if False:', 'folder builds can be given a single-file name', TOOLS),
    ('J17', 'tools/ci_plan.py', '"label": "ubuntu-floor" if floor else os_name}', '"label": os_name}', 'the oldest-dependencies job gets the same report name as the normal job', TOOLS),
    ('J18', 'tools/ci_plan.py', 'if tests == "full" and "floor" not in skip:', 'if True:', 'the oldest-dependencies job runs on every push', TOOLS),
    ('J19', 'tools/report.py', 'label = job.get("label", job["os"])', 'label = job["os"]', 'a missing oldest-dependencies report is not noticed', TOOLS),
    ('J20', 'tools/ci_plan.py', 'if os.environ.get("PLAN_JSON"):', 'if False:', 'the plan file for the report is never written', TOOLS),
    ('J21', 'tools/assemble.py', 'KINDS = {"reports-": "reports", "dist-": "assets"}', 'KINDS = {"reports-": "assets", "dist-": "assets"}', 'reports are attached to the release as if they were downloads', TOOLS),
    ('J22', 'tools/assemble.py', 'return result\n    for art in sorted', 'return {}\n    for art in sorted', 'a missing bundle crashes the report step', TOOLS),
    ('J23', 'tools/assemble.py', 'if filecmp.cmp(f, dest, shallow=False):', 'if True:', 'two different files with one name silently overwrite each other', TOOLS),
    ('J24', 'tools/assemble.py', 'dest = targets[kind] / f.name', 'dest = targets[kind] / f.relative_to(art)', 'files keep their artifact sub-folder and the report cannot find them', TOOLS),
    ('J25', 'tools/ci_plan.py', '    if unknown:\n        raise SystemExit(f"unknown SKIP', '    if False:\n        raise SystemExit(f"unknown SKIP', 'a typo in ZINC_RELEASE_SKIP is silently ignored and the expensive job runs anyway', TOOLS),
    ('J26', 'tools/ci_plan.py', 'chosen = [p for p in PLATFORM_SETS[platforms] if p not in skip]', 'chosen = [p for p in PLATFORM_SETS[platforms]]', 'skipping macOS/Windows has no effect', TOOLS),
    ('J27', 'tools/ci_plan.py', '"run_security": (release or manual) and "security" not in skip,', '"run_security": True,', 'security scans run on every push', TOOLS),
    ('J28', 'tools/ci_plan.py', '"run_package": release or manual,', '"run_package": True,', 'the package is built on every push', TOOLS),
    ('J29', 'tools/report.py', 'if not plan.get("run_package"):', 'if False:', 'an unrequested package build is reported as a failure', TOOLS),
    ('J30', 'tools/report.py', 'f.write(f"ready={\'false\' if info[\'blockers\'] else \'true\'}', 'f.write(f"ready={\'true\'}', 'PyPI would publish a release the report called NOT READY', TOOLS),
    ('J31', 'tools/report.py', '("pip-audit-floor", "pip-audit-floor.json")', '("pip-audit-floor", "pip-audit.json")', 'a vulnerable dependency floor is never reported', TOOLS),
    ('J32', 'tools/report.py', 'if plan.get("skipped"):', 'if False:', 'the report hides what was left out on purpose', TOOLS),
    ('J33', 'tools/floor_requirements.py', 'if not m:\n            raise SystemExit(f"cannot turn', 'if False:\n            raise SystemExit(f"cannot turn', 'a floor that cannot be pinned is silently mangled', TOOLS),
    ('J34', 'tools/report.py', 'if smoke is None:\n        problems.append("the wheel was not smoke-tested")', 'if False:\n        problems.append("the wheel was not smoke-tested")', 'an untested wheel passes', TOOLS),
    ('K9', 'zinc/store.py', 'unknown = set(cols) - self._UPDATABLE', 'unknown = set()', 'a column name in a link update is not checked against the allow-list (SQL injection if a caller ever passes user text)', GAPS),
    ('J35', 'tools/mutate.py', '    if unknown:\n        emit(f"error: unknown mutant', '    if False:\n        emit(f"error: unknown mutant', 'a mistyped mutant id is a green 0/0 run', TOOLS),
    ('J36', 'tools/mutate.py', 'i = argv.index("--report")\n        if i + 1 >= len(argv) or', 'i = argv.index("--report")\n        if False and i + 1 >= len(argv) or', '--report without a file name crashes with a traceback', TOOLS),
    ('WF1', '.github/workflows/ci.yml', "cancel-in-progress: ${{ !startsWith(github.ref, 'refs/tags/') }}", 'cancel-in-progress: true', 'a second push cancels a release that is being built', WFT),
    ('WF2', '.github/workflows/ci.yml', "if: ${{ !cancelled() && needs.plan.outputs.run_release == 'true' && needs.report.result == 'success' }}", "if: ${{ !cancelled() && needs.report.result == 'success' }}", 'every manual run creates a GitHub release', WFT),
    ('WF3', '.github/workflows/ci.yml', " && needs.report.outputs.ready == 'true' && needs.package.result", ' && needs.package.result', 'PyPI publishes a release the report called NOT READY', WFT),
    ('WF4', '.github/workflows/ci.yml', 'flags=(--draft --title', 'flags=(--title', 'the release is published immediately instead of as a draft', WFT),
    ('WF5', '.github/workflows/ci.yml', '--no-deps\n          .floor/bin/python -m pip install "pytest', '\n          .floor/bin/python -m pip install "pytest', 'the oldest-dependency environment is quietly upgraded by pip', WFT),
    ('WF6', '.github/workflows/ci.yml', 'timeout-minutes: 150', 'timeout-minutes: ${{ vars.T }}', 'the mutation job can hang for six hours', WFT),
    ('WF7', '.github/workflows/ci.yml', 'pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # release/v1 (v1.14.3)', 'pypa/gh-action-pypi-publish@release/v1', 'the PyPI upload action is a moving target', WFT),
    ('WF8', '.github/workflows/ci.yml', 'run: python tools/build_binary.py --tool "$TOOL"', 'run: python tools/build_binary.py --compiler "$TOOL"', 'the build step passes a flag build_binary does not have', WFT),
    ('WF9', '.github/workflows/ci.yml', 'path: dist/${{ matrix.name }}', 'path: dist/', 'the whole dist folder, not the one executable, is attached', WFT),
    ('WF11', '.github/workflows/ci.yml', '          SKIP: ${{ vars.ZINC_RELEASE_SKIP }}\n', "          SKIP: ''\n", 'the ZINC_RELEASE_SKIP variable no longer reaches the planner', WFT),
    ('WF12', '.github/workflows/ci.yml', 'PYTHONUTF8: "1"', 'PYTHONUTF8: "0"', "Windows crashes printing the report's emoji", WFT),
    ('WF13', '.github/workflows/ci.yml', '        if: ${{ !matrix.floor }}\n', '        if: ${{ matrix.floor }}\n', 'the normal tests install the oldest dependencies', WFT),
    ('WF14', '.github/workflows/ci.yml', "if: ${{ needs.plan.outputs.run_release == 'true' && github.event.repository.private == false }}", "if: ${{ needs.plan.outputs.run_release == 'true' && github.event.repository.private == true }}", 'attestation attempted only where it cannot work', WFT),
    ('WF15', '.github/workflows/ci.yml', "ATTESTED: ${{ steps.attest.outcome == 'success' }}", "ATTESTED: ${{ steps.attest.outcome != 'skipped' }}", 'the report claims attestation when it failed', WFT),
    ('WF16', '.github/workflows/ci.yml', 'fromJSON(needs.plan.outputs.build_matrix)', 'fromJSON(needs.plan.outputs.test_matrix)', 'executables are built from the test matrix', WFT),
    ('WF17', '.github/workflows/ci.yml', '          LABEL: ${{ matrix.label }}\n', '          LABEL: ${{ matrix.os }}\n', "the oldest-dependency report gets the normal job's file name", WFT),
    ('WF18', '.github/workflows/ci.yml', '          persist-credentials: false\n      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7\n        with:\n          python-version: "3.12"\n      - name: Decide what to run', '          persist-credentials: true\n      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7\n        with:\n          python-version: "3.12"\n      - name: Decide what to run', 'the checkout leaves a write token in the workspace', WFT),
    ('WF20', '.github/workflows/ci.yml', "    if: ${{ github.event_name == 'pull_request' }}\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n        with:\n          fetch-depth: 0", "    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n        with:\n          fetch-depth: 0", 'the commit check runs on every push, where there is no pull request to judge', WFT),
    ('WF21', '.github/workflows/ci.yml', "          fetch-depth: 0              # the check reads", "          fetch-depth: 1              # the check reads", 'the commit check gets one commit of history, so its range cannot be judged', WFT),
    ('WF22', '.github/workflows/ci.yml', '          python tools/trace.py --range "$BASE..$HEAD"\n\n', '          python tools/trace.py --range "$BASE..$HEAD" || true\n\n', 'the verdict of the commit check can never fail the job', WFT),
    # ---- website: the pen arrows, the typewriter, the demo link (need a browser, or node; reported SKIPPED where there is none) ----
    ('AR1', 'docs/script.js', 'if (last && Math.abs(last.top - r.top) < 2) {', 'if (false) {', 'a half-typed name (three pieces on one line) is measured as its first piece, so the arrow points at one letter', ARROWS),
    ('AR2', 'docs/script.js', 'var first = h[0], last = k[k.length - 1];', 'var first = h[h.length - 1], last = k[0];', 'a wrapped link has its arrows aimed at the wrong lines (and across the text)', ARROWS),
    ('AR3', 'docs/script.js', 'aimNote(nh, box, first.left + first.width / 2 - frame.left);', 'aimNote(nh, box, first.left - frame.left);', 'the host arrow points at the start of the host, not its middle', ARROWS),
    ('AR4', 'docs/script.js', 'var right = x > room / 2, tip', 'var right = x < room / 2, tip', 'a note leans away from the part it names', ARROWS),
    ('AR5', 'docs/script.js', 'Math.max(0, Math.min(room - w, right', 'Math.max(0, Math.min(room, right', 'a note on the right edge sticks out of the slip', ARROWS),
    ('AR6', 'docs/script.js', '(x - left - tip).toFixed(1)', '(x - left).toFixed(1)', "the arrow tip is not where the arrow drawing's point is", ARROWS),
    ('AR7', 'docs/script.js', '    box.classList.add("aimed");\n', '', 'the arrows stay hidden for ever', ARROWS),
    ('AR8', 'docs/script.js', '    safely(watchArrows);\n', '', 'nothing aims the arrows when the page loads', ARROWS),
    ('AR9', 'docs/script.js', '    syncLangUi();\n    aimSoon();\n', '    syncLangUi();\n', "the arrows are not aimed again when the language changes the notes' width", [SITE, "-k", "no_font_is_left_to_arrive"]),
    ('AR10', 'docs/script.js', 'aimArrows();                                                       // the new host is laid out in full (the untyped part is only invisible), so this is where the arrow stays', '', 'a new demo host leaves the arrow where the old one was', ARROWS),
    ('AR11', 'docs/script.js', '    window.addEventListener("resize", aimSoon);\n', '', 'a resized window leaves the arrows where they were', ARROWS),
    ('AR12', 'docs/script.js', '    if ("ResizeObserver" in window && $("#slip-url")) new window.ResizeObserver(aimSoon).observe($("#slip-url"));\n', '', 'a box that changes size without the window changing leaves the arrows behind', ARROWS),
    ('AR13', 'docs/script.js', '    if (document.fonts && document.fonts.ready) document.fonts.ready.then(aimSoon);\n    if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", aimSoon);   // the Chinese face loads when it is first needed: the notes get a little wider or narrower then\n', '', 'late fonts move the text and the arrows stay where the fallback font put them (each of the two font hooks alone is covered by the other, so both go)', ARROWS),
    ('AR14', 'docs/style.css', '.slip-url:not(.aimed) .arrow { visibility: hidden; }', '.slip-url:not(.aimed) .arrow { visibility: visible; }', 'before (or without) the script an arrow points at a guess', ARROWS),
    ('AR15', 'docs/style.css', '.note-host.r .arrow, .note-key:not(.r) .arrow { transform: scaleX(-1); }', '.note-host.r .arrow, .note-key .arrow { transform: scaleX(-1); }', "the arrow's mirror image is wrong for one of the notes, so its tip is not where the script thinks", ARROWS),
    ('TY1', 'docs/typer.js', 'return n >= current ? n + 1 : n;', 'return n > current ? n + 1 : n;', '"Another one" can give the one already on screen', PURE),
    ('TY2', 'docs/typer.js', 'if (finished) return;\n        if (id !== null) timer.clear(id);', 'if (id !== null) timer.clear(id);', 'finishing a typing that is already done runs its callback twice', PURE),
    ('TY3', 'docs/typer.js', 'prev === " " || prev === "-" || prev === "."', 'prev === " " || prev === "."', 'people no longer pause after a hyphen', PURE),
    ('TY4', 'docs/typer.js', 'return Math.min(count - 1, Math.floor(r() * count));      // nothing shown yet: any of them', 'return 0;      // nothing shown yet: any of them', 'the first link is always the first one in the list', PURE),
    ('WD1', 'docs/words.js', 'pool.splice(Math.max(0, Math.min(pool.length - 1, Math.floor(rng() * pool.length))), 1)[0]', 'pool[Math.max(0, Math.min(pool.length - 1, Math.floor(rng() * pool.length)))]', 'a host can repeat a word, and a stuck random source loops for ever', PURE),
    ('DM1', 'docs/script.js', '{ rng: rand01, speed: 64, onDone: finished }', '{ rng: rand01, speed: 64 }', 'the new link never counts as finished: the page stays in typing mode', DEMO),
    ('DM2', 'docs/script.js', 'var HOLD_MS = 5200, FLAKE_MS = 760;', 'var HOLD_MS = 1200, FLAKE_MS = 760;', 'the demo link changes too fast to read', DEMO),
    ('DM3', 'docs/script.js', 'function holdStill() { return demo.userPaused || demo.hover || demo.focus || demo.hidden; }', 'function holdStill() { return demo.userPaused || demo.hover || demo.focus; }', 'the demo keeps changing in a background tab', DEMO),
    # DM4 (drop the first holdStill() check in reschedule) was removed: equivalent. The same check runs again when the timer fires, so a held demo never advances either way.
    ('DM5', 'docs/script.js', '    if (manual) countBurned();\n', '', 'pressing Another one is not counted as a burned link', DEMO),
    ('DM6', 'docs/script.js', '    if (!animated()) return;                                         // reduced motion, or no typewriter: the page stays exactly as written', '', 'with reduced motion the page types anyway', DEMO),
    # ---- misc ----
    ("Q1", "zinc/qr.py", 'dark="#000000", light="#ffffff"', 'dark="#ffffff", light="#000000"', "QR exports are inverted (unscannable)", FAST),
    ("T1", "zinc/tunnel.py", '_NOT_TUNNEL = {"api"}', "_NOT_TUNNEL = set()", "api.trycloudflare.com is mistaken for the tunnel", FAST),
    ("T2", "zinc/tunnel.py", 'return configured or os.environ.get("ZINC_CLOUDFLARED") or shutil.which("cloudflared")', 'return os.environ.get("ZINC_CLOUDFLARED") or configured or shutil.which("cloudflared")', "env var beats the setting", FAST),
    ("I1", "zinc/i18n.py", 'return "zh-Hant" if tags[0].split("-")[0] == "zh" else "en"', 'return "zh-Hant" if tags[0].split("-")[0] != "zh" else "en"', "languages swapped", FAST),
    ("G1", "zinc/pages.py", '<div class="t">{escape(title)}</div>', '<div class="t">{title}</div>', "scanned page titles are not escaped (XSS)", FAST),
    ("G2", "zinc/pages.py", 'data-text="{escape(message, quote=True)}"', 'data-text="{message}"', "note text is not escaped (XSS)", FAST),
    ("U1", "zinc/urlutil.py", "if k not in have]", "if True]", "utm parameters overwrite the target's own", FAST),
    ("U2", "zinc/urlutil.py", 'quote(token, safe="")', 'quote(token, safe="/")', "slashes in a suffix are not encoded", FAST),
    ("D1", "zinc/store.py", "secrets.token_urlsafe(token_length * 3 // 4 + 1)[:token_length]", "secrets.token_urlsafe(token_length * 3 // 4 + 1)[:token_length + 1]", "suffix length is off by one", FAST),
    # ---- crawlers and AI fetchers: what zinc says to them, and who it takes for one ----
    ("CR1", "zinc/options.py", 'r"google-|googleother|', 'r"googleother|', "Google-Agent, Google-Read-Aloud and friends are served like people", CRAWL),
    ("CR2", "zinc/options.py", "|googleother|", "|", "GoogleOther is served like a person", CRAWL),
    ("CR3", "zinc/options.py", "|googlemessages|", "|", "Google Messages' link fetcher is served like a person", CRAWL),
    ("CR4", "zinc/options.py", "|googleimageproxy|", "|", "Google's image proxy is served like a person", CRAWL),
    ("CR5", "zinc/options.py", "|feedfetcher|", "|", "Feedfetcher is served like a person", CRAWL),
    ("CR6", "zinc/options.py", "|appengine|", "|", "App Engine fetches are served like a person", CRAWL),
    ("CR7", "zinc/options.py", "|apis-google|", "|", "APIs-Google is served like a person", CRAWL),
    ("CR8", "zinc/options.py", "|lighthouse|", "|", "PageSpeed Insights (Lighthouse) is served like a person", CRAWL),
    ("CR9", "zinc/options.py", 'r"chatgpt|', 'r"', "ChatGPT's \"open this link for me\" fetcher is served like a person", CRAWL),
    ("CR10", "zinc/options.py", "|perplexity|", "|", "Perplexity's fetcher is served like a person", CRAWL),
    ("CR11", "zinc/options.py", "|claude|", "|", "Claude's fetcher is served like a person", CRAWL),
    ("CR12", "zinc/options.py", "|mistralai|", "|", "Mistral's fetcher is served like a person", CRAWL),
    ("CR13", "zinc/options.py", "|cohere|", "|", "Cohere's fetcher is served like a person", CRAWL),
    ("CR14", "zinc/options.py", "|cohere|meta-external", "|cohere", "Meta's AI fetcher is served like a person", CRAWL),
    ("CR15", "zinc/options.py", '"crawler_policy", "ops", "advanced", "choice", "deny"', '"crawler_policy", "ops", "advanced", "choice", "off"',
     "robots.txt and noindex are off unless someone turns them on", CRAWL),
    ("CR16", "zinc/server.py", 'if base.crawler_policy != "deny":\n            return decoy(base)', 'if True:\n            return decoy(base)',
     "robots.txt is always a 404 (which crawlers read as \"crawl everything\")", CRAWL),
    ("CR17", "zinc/server.py", 'text="User-agent: *\\nDisallow: /\\n"', 'text="User-agent: *\\nDisallow: /private\\n"', "robots.txt only forbids one folder", CRAWL),
    ("CR18", "zinc/server.py", '    app.router.add_get("/robots.txt", robots)', "    pass", "robots.txt is taken for a wrong secret suffix (404)", CRAWL),
    ("CR19", "zinc/server.py", 'if base.crawler_policy == "deny":\n            resp.headers["X-Robots-Tag"]', 'if False:\n            resp.headers["X-Robots-Tag"]',
     "no response says noindex", CRAWL),
    ("CR20", "zinc/server.py", '"noindex, nofollow, noarchive"', '"noarchive"', "the noindex header says only noarchive", CRAWL),
    # ---- the new-link form ----
    ("TU1", "zinc/tui.py", 'AUTO_FOCUS = "#targets"', "AUTO_FOCUS = None", "the new-link form opens with no field focused, so typing goes nowhere",
     ["tests/test_tui.py", "-k", "enter_in_a_field"]),
    ("TU2", "zinc/tui.py", '        e.stop()\n        self._submit()', "        e.stop()", "Enter in a field of the new-link form does nothing",
     ["tests/test_tui.py", "-k", "enter_in_a_field"]),
    # ---- the mutation runner itself ----
    ("MU1", "tools/mutate.py", "\n        if (r.returncode in (0, 5) or unfound)", "\n        if (r.returncode == 0 or unfound)", "a test module that collects nothing counts as a catch",
     ["tests/test_tools.py", "-k", "mutant_is_killed or skipped_some_mutants"]),
    ("MU2", "tools/mutate.py", 'if re.search(r"\\b\\d+ skipped\\b", out):', "if False:", "a mutant whose tests were skipped (no browser) is reported as broken, not skipped",
     ["tests/test_tools.py", "-k", "mutant_is_killed or skipped_some_mutants"]),
    ("MU3", "tools/mutate.py", "    ran = len(items) - skipped\n", "    ran = len(items)\n", "skipped mutants are counted as caught",
     ["tests/test_tools.py", "-k", "mutant_is_killed or skipped_some_mutants"]),
    # ---- ci-summary.json ----
    ("RS1", "tools/report.py", '"REPORT.md", "SHA256SUMS.txt", SUMMARY_NAME)', '"REPORT.md", "SHA256SUMS.txt")', "the summary file is mistaken for an executable that was never built",
     ["tests/test_tools.py", "-k", "summary or overall_word"]),
    ("RS2", "tools/report.py", '"unchecked" if set(verdicts.values()) == {SKIP} else', '"unchecked" if False else', "a run that checked nothing says it is ready",
     ["tests/test_tools.py", "-k", "summary or overall_word"]),
    ("RS3", "tools/report.py", '"overall": "blocked" if blockers else (', '"overall": "warnings" if False else (', "a blocked release is summarised as something milder",
     ["tests/test_tools.py", "-k", "summary or overall_word"]),
    # ---- what the target sees (these need a browser: reported SKIPPED where there is none) ----
    ("RF1", "zinc/options.py", '"redirect", "expert", "choice", "no-referrer", "Referrer 政策"', '"redirect", "expert", "choice", "origin", "Referrer 政策"', "by default the target is told which site the visitor came from",
     ["tests/test_referrer_browser.py"]),
    ("RF2", "zinc/server.py", 'resp.headers["Referrer-Policy"] = referrer', 'resp.headers["Referrer-Policy"] = "origin"', "the Referrer-Policy header ignores the setting and always leaks the origin",
     ["tests/test_referrer_browser.py"]),
    # ---- the website's pretend terminal (docs/sim.js) against the real rules; these need node (reported SKIPPED where there is none) ----
    ("SM1", "docs/sim.js", 'if (n === null || !isFinite(n)) throw new Error(unreadable);', 'if (n === null) throw new Error(unreadable);', "the pretend screen accepts +inf as an opening time", SIM),
    ("SM2", "docs/sim.js", 'when - nowSec > MAX_START_DAYS * 86400', 'when - nowSec >= MAX_START_DAYS * 86400', "the pretend screen refuses the farthest opening time the real one accepts", SIM),
    ("SM3", "docs/sim.js", '(isNaN(num) || !isFinite(num) || num !== Math.floor(num))', '(isNaN(num) || num !== Math.floor(num))', "the pretend screen takes inf for a whole-number setting", SIM),
    # ---- the Pythons the docs quote ----
    ("CP1", "tools/ci_plan.py", "else CHEAP_PYTHONS", "else TEST_PYTHONS", "a push or pull request tests every Python, not just the oldest and the newest",
     ["tests/test_tools.py", "-k", "pythons_named_in_ci_plan"]),
    ("CP2", "tools/ci_plan.py", '_job("windows-latest", OS_PYTHON)', '_job("windows-latest", "3.11")', "the Windows job runs a different Python from the one named",
     ["tests/test_tools.py", "-k", "pythons_named_in_ci_plan"]),
    ("CP3", "tools/ci_plan.py", '_job("ubuntu-latest", FLOOR_PYTHON, floor=True)', '_job("ubuntu-latest", "3.10", floor=True)', "the oldest-dependencies job runs a different Python from the one named",
     ["tests/test_tools.py", "-k", "pythons_named_in_ci_plan"]),
    # ---- the handwritten notes: inked letter by letter, arrows with a curl ----
    ("WR1", "docs/script.js", 'if (!ink || !rest || prefix.length !== shown.length + 1 || prefix.slice(0, shown.length) !== shown) {', 'if (true) {', "every letter redraws the whole note (the letters before it are drawn again)", INK),
    ("WR2", "docs/script.js", '/\\s/.test(ch) ? document.createTextNode(ch) : el("span", "ink", ch)', 'el("span", "ink", ch)', "spaces are wrapped in ink too", INK),
    ("WR3", "docs/script.js", '      if (!caret) node.insertBefore((caret = el("span", "caret")), rest);\n', '', "the pen mark never appears after the first letter (and the finish breaks)", INK),
    ("WR4", "docs/script.js", '      if (prefix.length < full.length) rest.textContent = full.slice(prefix.length);\n', '      if (prefix.length < full.length) rest.textContent = full;\n', "the not-yet-written part is not shortened as the note is written", INK),
    ("WR5", "docs/script.js", 'else { node.removeChild(caret); node.removeChild(rest); caret = rest = null; }', 'else { caret = rest = null; }', "a finished note keeps its pen mark and its invisible rest", INK),
    ("WR6", "docs/script.js", 'el("span", "ink", ch)', 'el("span", "inked", ch)', "the ink class is misspelled", INK),
    ("WR7", "docs/script.js", 'T.typeInto(writer(s, full[i], true), full[i]', 'T.typeInto(writer(s, full[i], false), full[i]', "the notes are typed, not inked", INK),
    ("WR8", "docs/style.css", '.ink { animation: ink-in .3s cubic-bezier(.3, .6, .4, 1) both; }', '.ink { }', "letters appear without the wipe", ["tests/test_site.py", "-k", "ink_is_a_short"]),
    ("WR9", "docs/style.css", '@media (prefers-reduced-motion: reduce) { .ink { animation: none; } }', '', "the wipe ignores reduced motion", ["tests/test_site.py", "-k", "ink_is_a_short"]),
    ("CU1", "docs/index.html", 'C 28 17, 33 23, 38 19 C 42 15, 36 9, 30 13 C 22 19, 16 27, 10 35', 'C 28 17, 20 23, 10 35', "the pen arrow pointing down has no loop in its shaft", ["tests/test_site.py", "-k", "loop_in_its_shaft"]),
    ("CU2", "docs/index.html", 'C 36 27, 31 21, 26 25 C 22 29, 28 35, 34 31 C 42 25, 48 17, 54 9', 'C 36 27, 42 25, 54 9', "the pen arrow pointing up has no loop in its shaft", ["tests/test_site.py", "-k", "loop_in_its_shaft"]),
    ("CU3", "docs/index.html", 'M8 39 C 17 42, 27 40, 32 33 C 36 27, 31 21, 26 25', 'M8 39 C 17 42, 27 40, 32 33 C 36 27, 31 91, 26 95', "a shaft leaves the box its drawing sits in", ["tests/test_site.py", "-k", "inside_its_box"]),
    ("AR17", "docs/script.js", '    if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", aimSoon);', '', "the arrows are not aimed again when a font that was loaded on demand arrives (the Chinese face, on a switch of language)", [SITE, "-k", "face_that_arrives_after_the_switch"]),

    # ---- other languages: tools/i18n.py and the page's overlay (docs/script.js)
    ("IN1", "tools/i18n.py", 'SYNC_OPEN = re.compile(r"\\s*(?:sync|n):', 'SYNC_OPEN = re.compile(r"\\s*(?:sync):', "a number the page text marks with <!-- n:... --> is not a placeholder, so its translation would go stale at every build", I18N),
    ("IN2", "tools/i18n.py", 'FILLED = ("data-fact", "data-sim")', 'FILLED = ("data-fact",)', "text the script writes into data-sim elements is part of the key, which the page cannot reproduce", I18N),
    ("IN3", "tools/i18n.py", "                self.mute += 1", "                self.mute += 0", "an element the script fills in is not emptied in the text", I18N),
    ("IN4", "tools/i18n.py", 'self.mute -= sum(1 for entry in closed if entry.get("fill"))', "self.mute -= 0", "everything after an element the script fills in goes missing from the text", I18N),
    ("IN5", "tools/i18n.py", "                self.mute, self.sync = 0, None", "                pass", "a marker that is never closed swallows every piece after it", I18N),
    ("IN6", "tools/i18n.py", '"script", "style", "noscript"}', '"script", "style"}', "what is shown only without script is offered for translation, and the page can never find it", I18N),
    ("IN7", "tools/i18n.py", "    if got != wanted:", "    if False:", "a translation may drop, add or misspell a {placeholder}", I18N),
    ("IN8", "tools/i18n.py", "    if not TAG_RE.fullmatch(tag) or", "    if not TAG_RE.match(tag) or", "a language tag with junk after it can be started", I18N),
    ("IN9", "tools/i18n.py", 'isinstance(tag, str) or not TAG_RE.fullmatch(tag)', 'isinstance(tag, str) or not TAG_RE.match(tag)', "the index may list a language tag with junk after it", I18N),
    ("IN10", "tools/i18n.py", "h = (h * 0x01000193) & 0xFFFFFFFF", "h = (h * 0x01000191) & 0xFFFFFFFF", "the tool's keys are not the page's keys", I18N),
    ("IN11", "tools/i18n.py", '.replace(">", "&gt;").replace("\u00a0", "&nbsp;")', '.replace(">", "&gt;")', "a non-breaking space is not written as the browser writes it, so its key differs", I18N),
    ("IN12", "tools/i18n.py", 'WS = re.compile(r"[ \\t\\r\\n\\f]+")', 'WS = re.compile(r"[ \\t\\r\\n\\f\\xa0]+")', "a non-breaking space is squeezed like a space, which the page does not do", I18N),
    ("IN13", "tools/i18n.py", "dropped = [k for k in old if k not in source]", "dropped = []", "update keeps translations of texts that are no longer on the page", I18N),
    ("IJ1", "docs/script.js", "h = Math.imul(h, 0x01000193) >>> 0;", "h = Math.imul(h, 0x01000191) >>> 0;", "the page's keys are not the tool's keys: nothing would be translated", I18N),
    ("IJ2", "docs/script.js", '.replace(/\\u00a0/g, "&nbsp;");', ";", "a non-breaking space is read differently from the tool: the piece is not found", I18N_PAGE),
    ("IJ3", "docs/script.js", 'c.data.replace(/&/g, "&amp;").', "c.data.", "an ampersand is read differently from the tool", I18N_PAGE),
    ("IJ4", "docs/script.js", 'if (!open) { out += "<!--" + c.data + "-->"; continue; }', "if (!open) { continue; }", "an ordinary comment is left out of the text, unlike in the tool", I18N_PAGE),
    ("IJ5", "docs/script.js", '(VOID_TAGS[name] ? "" : (isFilled(c) ? "" : i18nHtml(c)) + "</" + name + ">")', '((isFilled(c) ? "" : i18nHtml(c)) + "</" + name + ">")', "<br> is read as <br></br>", I18N_PAGE),
    ("IJ6", "docs/script.js", '(isFilled(c) ? "" : i18nHtml(c))', "i18nHtml(c)", "the value the script wrote is read as part of the wording", I18N_PAGE),
    ("IJ7", "docs/script.js", 'out += "{" + open[1] + "}";', 'out += "";', "a number the build keeps current is dropped from the text instead of becoming {name}", I18N_PAGE),
    ("IJ8", "docs/script.js", "    if (hasAttrs(text)) return null;\n", "", "a translation with onclick or an href is handed to the browser to parse", I18N_PAGE),
    ("IJ9", "docs/script.js", "*(?=[\\s\\/])[\\s\\/]*", "*[\\s\\/]*", "a plain <code> is taken for a tag with an attribute", I18N),
    ("IJ10", "docs/script.js", "    if (model.length !== got.length) return null;\n", "", "a translation with more or fewer tags than the English is used", I18N_PAGE),
    ("IJ11", "docs/script.js", "    for (var i = 0; i < model.length; i++) if (model[i].localName !== got[i].localName) return null;\n", "", "a translation whose tags are other tags than the English is used", I18N_PAGE),
    ("IJ12", "docs/script.js", " || entry.en !== bare) return;", ") return;", "a translation written for older English is used", I18N_PAGE),
    ("IJ13", "docs/script.js", " || !entry.text.trim()", "", "an empty translation blanks the piece", I18N_PAGE),
    ("IJ14", "docs/script.js", "Object.prototype.hasOwnProperty.call(values, name) ? values[name] : m", "values[name] !== undefined ? values[name] : m", "{constructor} in a translation becomes the source of a built-in function", I18N_PAGE),
    ("IJ15", "docs/script.js", "if (isFilled(me)) m.textContent = me.textContent;", 'if (isFilled(me)) m.textContent = "";', "the number the script wrote is lost in the translated copy", I18N_PAGE),
    ("IJ16", "docs/script.js", "    state.overlayTry++;", "", "a language file that arrives late wins over a later choice", I18N_PAGE),
    ("IJ17", "docs/script.js", "      if (mine !== state.overlayTry) return;\n", "", "a language file that arrives late is laid over the page anyway", I18N_PAGE),
    ("IJ18", "docs/script.js", 'return validTag(stored) ? stored : "";', 'return typeof stored === "string" ? stored : "";', "anything a visitor's browser has stored becomes a file name", I18N),
    ("IJ19", "docs/script.js", ' && tag !== "en" && tag !== "zh-Hant"', "", "the built-in languages can be listed as extra ones", I18N),
    ("IJ20", "docs/script.js", 'var lang = state.wantOverlay ? "en" : pickLang(', "var lang = pickLang(", "a visitor who chose another language sees their browser's language flash by while the file loads", I18N_PAGE),
    ("IJ21", "docs/script.js", "l && validTag(l.tag) && typeof l.name", "l && typeof l.name", "the menu lists any tag the index names", I18N_PAGE),
    ("IJ22", "docs/script.js", "          removeStore(STORAGE.lang);\n", "", "a remembered language that has gone is asked for on every visit", I18N_PAGE),
    ("IJ23", "docs/script.js", "var back = pickLang(null, window.navigator.languages || [window.navigator.language]);", 'var back = "en";', "a visitor whose remembered language has gone is no longer given their browser's language", I18N_PAGE),
    ("IJ24", "docs/script.js", '    $$("[data-tr]").forEach(function (n) { n.removeAttribute("data-tr"); });\n', "", "the English stays hidden after going back to it", I18N_PAGE),
    ("IJ25", "docs/script.js", '!data || data.tag !== tag', '!data', "a file that says it is another language is used", I18N_PAGE),
    ("IJ26", "docs/script.js", "VOID_TAGS[e.localName] || ", "", "an image is counted as a piece of text", I18N_PAGE),
    ("IJ28", "docs/script.js", "        wrap.hidden = false;\n", "", "the menu never appears", I18N_PAGE),
    # Not mutated, because each is equivalent today: the page's skip list names `.seg` (its buttons say lang="en-US", not "en"), `#demo-where` (it sits
    # inside `#slip`) and `[data-type]` (the typed notes sit inside `#slip` too). They stay in the list so that markup added later is kept out as well.
    ("IJ29", "docs/script.js", "[data-type], #slip, #slip-url,", "[data-type], #slip-url,", "the demo link, which script writes, is offered for translation", I18N_PAGE),
    # ---- the Pages workflow (.github/workflows/pages.yml) ----
    ("PG1", ".github/workflows/pages.yml", "\npermissions: {}\n", "\npermissions: write-all\n", "every job of the Pages workflow gets write access to everything", ["tests/test_pages_workflow.py", "tests/test_contributing.py"]),
    ("PG2", ".github/workflows/pages.yml", "actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346 # v5", "actions/deploy-pages@v5", "the deploy action is a moving tag, not a pinned commit", ["tests/test_pages_workflow.py", "tests/test_contributing.py"]),
    ("PG3", ".github/workflows/pages.yml", "cancel-in-progress: false", "cancel-in-progress: true", "a newer run can cancel a deployment halfway", ["tests/test_pages_workflow.py", "tests/test_contributing.py"]),
    ("PG4", ".github/workflows/pages.yml", "    if: ${{ github.event_name != 'release' }}\n", "    if: ${{ true }}\n", "a published release builds and deploys from its own tag", ["tests/test_pages_workflow.py", "tests/test_contributing.py"]),
    ("PG5", ".github/workflows/pages.yml", "        run: python tools/sync_docs.py --check\n", "        run: 'true'\n", "the Pages build no longer checks that the copied numbers are in step", ["tests/test_pages_workflow.py", "tests/test_contributing.py"]),
    ("PG6", ".github/workflows/pages.yml", "        if: ${{ github.event_name != 'schedule' }}\n", "", "the weekly refresh also spends minutes on the browser tests", ["tests/test_pages_workflow.py", "tests/test_contributing.py"]),
    # ---- nothing may depend on the computer's own text encoding (tests/test_encoding.py) ----
    ('EN1', 'tests/test_encoding.py', '(bare and attr == "open") or (owner == "io" and attr == "open")', '(bare and attr == "open")', 'io.open() without an encoding goes unnoticed', ["tests/test_encoding.py"]),
    ('EN2', 'tests/test_encoding.py', 'if not _says_encoding(node, 0):', 'if not _says_encoding(node, 1):', 'an encoding given as the first argument of read_text() is not recognised, so a correct call is reported', ["tests/test_encoding.py"]),
    ('EN3', 'tests/test_encoding.py', 'if not _says_encoding(node, 1):\n                found.append((node, "write_text()', 'if not _says_encoding(node, 0):\n                found.append((node, "write_text()', 'write_text() is accepted as soon as it has any text to write, encoding or not', ["tests/test_encoding.py"]),
    ('EN4', 'tests/test_encoding.py', 'for n in ("text", "universal_newlines"))', 'for n in ("text",))', 'a subprocess asking for text by its old name (universal_newlines) goes unnoticed', ["tests/test_encoding.py"]),
    ('EN5', 'tests/test_encoding.py', 'return text is not None and "b" in text', 'return text is not None', "every file mode spelled out counts as binary, so open(path, 'r') goes unnoticed", ["tests/test_encoding.py"]),
    ('EN6', 'tests/test_encoding.py', 'SCANNED_DIRS = ("zinc", "tools", "tests", "packaging")', 'SCANNED_DIRS = ("tools", "tests", "packaging")', 'the product code is no longer scanned', ["tests/test_encoding.py"]),
    ('EN7', 'tests/test_encoding.py', 'and set(text) <= MODE_LETTERS', 'and True', "webbrowser.open('http://...') is mistaken for a file being opened", ["tests/test_encoding.py"]),
    ('EN8', 'tests/test_encoding.py', 'looks_like_path_open = first is None or (', 'looks_like_path_open = False or (', 'Path.open() with no mode at all goes unnoticed', ["tests/test_encoding.py"]),
    ('EN9', 'tests/test_encoding.py', 'if mode is not None and not _is_binary(mode) and _kw(node, "encoding") is None:', 'if mode is not None and _is_binary(mode) and _kw(node, "encoding") is None:', 'a text-mode temporary file goes unnoticed (and a binary one is reported)', ["tests/test_encoding.py"]),
    ('EN10', 'tests/test_encoding.py', 'elif owner == "os" and attr == "fdopen":', 'elif owner == "os" and attr == "fdopen_":', 'os.fdopen() in text mode goes unnoticed', ["tests/test_encoding.py"]),
    ('EN11', 'tests/conftest.py', 'os.environ.setdefault("PYTHONIOENCODING", "utf-8")', 'os.environ.setdefault("PYTHONIOENCODING", "ascii")', 'the programs the tests start write to their pipes in the system encoding again, and a Windows PC reads Chinese as garbage', ["tests/test_encoding.py"]),
    # ---- an infinite or absurdly long lifetime is refused by the form (tests/test_infinite_lifetime.py) ----
    ("IF1", "zinc/view.py", "        if not math.isfinite(ttl_s):", "        if False:", "the form takes 'nan' as a lifetime, so the link is saved with no expiry date at all", ["tests/test_infinite_lifetime.py"]),
    ("IF2", "zinc/view.py", "        if ttl_s > MAX_TTL_DAYS * 86400:", "        if False:", "the form takes a lifetime of a million years, which later code cannot turn into a date", ["tests/test_infinite_lifetime.py"]),
    ("IF3", "zinc/view.py", "        if ttl_s > MAX_TTL_DAYS * 86400:", "        if ttl_s >= MAX_TTL_DAYS * 86400:", "a lifetime of exactly ten years is refused: the limit is off by one", ["tests/test_infinite_lifetime.py"]),
    # ---- a link may not have an infinite lifetime, and one already saved is read as never ending (tests/test_infinite_lifetime.py) ----
    ("IF4", "zinc/view.py", "    if seconds is None or not math.isfinite(seconds):", "    if seconds is None:", "the time left is shown with int(inf), and the table crashes on every refresh (issue #3)", ["tests/test_infinite_lifetime.py"]),
    ("IF5", "zinc/store.py", "        if expires is not None and not math.isfinite(expires):", "        if False:", "a link saved with an infinite lifetime is read back as infinite, and visitors get an error page", ["tests/test_infinite_lifetime.py"]),
    ("IF6", "zinc/store.py", "        _need_finite(ttl_s, \"ttl_s\")", "        pass", "a new link can be created with an infinite lifetime", ["tests/test_infinite_lifetime.py"]),
    ("IF7", "zinc/store.py", "        _need_finite(expires_at, \"expires_at\")", "        pass", "an expiry can be moved to an infinite time", ["tests/test_infinite_lifetime.py"]),
    ("IF8", "zinc/store.py", "        _need_finite(seconds, \"seconds\")", "        pass", "a link can be extended by an infinite number of seconds", ["tests/test_infinite_lifetime.py"]),
    ("IF9", "zinc/store.py", "    if value is not None and not math.isfinite(value):", "    if False:", "the store's check for a finite number never refuses anything", ["tests/test_infinite_lifetime.py"]),
    # ---- the mutation runner must see a user-installed pytest and must not call a missing one a catch (tests/test_tools.py) ----
    ("RP1", "tools/mutate.py", "[sys.executable, \"-m\", \"pytest\", \"-x\", \"-q\"", "[sys.executable, \"-I\", \"-m\", \"pytest\", \"-x\", \"-q\"", "the runner starts its pytest in isolated mode again, so a pytest installed with pip install --user is invisible and every mutant looks killed", ["tests/test_tools.py::test_the_child_python_is_not_isolated_so_it_can_see_packages_installed_with_pip_install_user"]),
    ("RP2", "tools/mutate.py", "if \"No module named pytest\" in out and not re.search(r\"\\b\\d+ (passed|failed|errors?|skipped)\\b\", out):", "if False:", "a Python without pytest makes every mutant look killed", ["tests/test_tools.py::test_a_python_without_pytest_gives_broken_never_killed"]),
    # ---- (continued) a failing test that only mentions a missing pytest is not mistaken for one ----
    ("RP3", "tools/mutate.py", "if \"No module named pytest\" in out and not re.search(r\"\\b\\d+ (passed|failed|errors?|skipped)\\b\", out):", "if \"No module named pytest\" in out:", "any test output that mentions a missing pytest turns the mutant into BROKEN, e.g. the runner's own tests", ["tests/test_tools.py::test_a_failing_test_that_merely_mentions_a_missing_pytest_is_still_just_killed"]),
    # ---- the programs the tests start find the packages the tests do (tests/conftest.py, tests/test_child_environment.py) ----
    ("EN12", "tests/conftest.py", "os.environ.setdefault(\"PYTHONUSERBASE\", site.getuserbase())", "pass", "a test that moves the home directory leaves its child unable to find aiohttp, on a PC that installed packages for the user only", ["tests/test_child_environment.py"]),
    # ---- an installed zinc must not hide the mini project the runner tests are about (tests/test_tools.py) ----
    ("PC1", "tests/pty_child.py", "if k not in (\"COLUMNS\", \"LINES\")", "if k not in ()", "the zinc under test inherits the 80x24 that GNU readline left in the test workers", ["tests/test_pty_child.py"]),
    ("PC2", "tests/pty_child.py", "fcntl.ioctl(0, termios.TIOCSWINSZ, size)", "pass", "the zinc under test starts before its terminal has a size", ["tests/test_pty_child.py"]),
    ("SEC1", "zinc/server.py", "        if spent:\n            return secure(refused)", "        if False:\n            return secure(refused)", "requests that send their body slowly get unlimited password guesses", ["tests/test_access.py"]),
    ("SEC2", "zinc/server.py", "who = visitor_id(link.salt, address(request), \"\")", "who = person(request, link)", "a new browser name buys new password guesses", ["tests/test_access.py"]),
    ("SEC3", "zinc/server.py", "f\"{person(request, link)}|{request.cookies.get(PASS_COOKIE, '')}\" in unlocked", "any(u.startswith(person(request, link) + '|') for u in unlocked)", "two phones alike on one Wi-Fi share a password", ["tests/test_access.py"]),
    ("SEC4", "zinc/server.py", "f\"{person(request, link)}|{request.cookies.get(PASS_COOKIE, '')}\" in unlocked", "any(u.endswith('|' + request.cookies.get(PASS_COOKIE, '-')) for u in unlocked)", "the password cookie works from any address and browser", ["tests/test_access.py"]),
    ("SEC5", "zinc/server.py", "or not let_in(request, link):   # skipping", ":   # skipping", "/go does not ask for a password added after the visit", ["tests/test_access.py"]),
    ("SEC6", "zinc/server.py", "who = person(request, link)\n        confirmed", "who = vid\n        confirmed", "a confirmation can be handed to someone who counts as the same visitor", ["tests/test_access.py"]),
    ("SEC7", "zinc/server.py", "if text.isascii() and text.isdigit() and len(text) <= 9 and", "if text.isdigit() and", "an odd number in the address is a 500", ["tests/test_access.py"]),
    ("SEC8", "zinc/server.py", "secure=request.headers.get(\"X-Forwarded-Proto\") == \"https\")", "secure=False)", "the password cookie may travel over plain http", ["tests/test_access.py"]),
    ("SEC9", "zinc/server.py", "httponly=True", "httponly=False", "page scripts can read the password cookie", ["tests/test_access.py"]),
    ("SEC10", "zinc/pages.py", "credentials:'same-origin'", "credentials:'omit'", "the browser throws the password cookie away, so a right password never opens the link", ["tests/test_access.py"]),
    ("DIS1", "zinc/urlutil.py", "for c in unquote(host) if", "for c in host if", "%65vil.com walks past the blacklist", ["tests/test_disguises.py"]),
    ("DIS2", "zinc/urlutil.py", "if unicodedata.category(c) != \"Cf\")", "if True)", "an invisible character hides a blacklisted host", ["tests/test_disguises.py"]),
    ("DIS3", "zinc/urlutil.py", "unicodedata.normalize(\"NFKC\", name)", "name", "full-width letters hide a blacklisted host", ["tests/test_disguises.py"]),
    ("DIS4", "zinc/urlutil.py", ".translate(_FULL_STOPS)", "", "an ideographic full stop hides a blacklisted host", ["tests/test_disguises.py"]),
    ("DIS5", "zinc/urlutil.py", "return _as_ipv4(name) or name", "return name", "an address written as 0x7f000001 is not seen as an IP", ["tests/test_disguises.py"]),
    ("DIS6", "zinc/urlutil.py", ".replace(\"\\\\\", \"/\")", "", "a backslash makes zinc read another host than the browser does", ["tests/test_disguises.py"]),
    ("DIS7", "zinc/urlutil.py", ".lstrip(\"/\") + rest[cut:]", " + rest[cut:]", "extra slashes after the scheme hide the host", ["tests/test_disguises.py"]),
    ("DIS8", "zinc/reputation.py", "if written.username or p.username:", "if p.username:", "a user@ disguised with a backslash is not flagged", ["tests/test_disguises.py"]),
    ("DIS9", "zinc/reputation.py", "host = real_host(split_as_a_browser(url).hostname or \"\")\n        return any(", "host = (urlsplit(url).hostname or \"\").lower()\n        return any(", "a disguised host is taken for one on the allow list and is not sent for checking", ["tests/test_disguises.py"]),
    ("DIS10", "zinc/pages.py", "host = real_host(split_as_a_browser(url).hostname or \"\")\n    try:", "host = split_as_a_browser(url).hostname or \"\"\n    try:", "the confirmation page names something other than the host the visitor reaches", ["tests/test_disguises.py"]),
    ("DIS11", "zinc/models.py", "except ValueError:              # e.g.", "except KeyError:              # e.g.", "a target page can crash the language switch with a broken address", ["tests/test_disguises.py"]),
    ("SCN1", "zinc/scan.py", "literal_host_blocked(target.host or \"\")", "literal_host_blocked(parts.hostname)", "the scanner reads this computer's own pages through a full-width address", ["tests/test_disguises.py"]),
    ("SCN2", "zinc/scan.py", "OSError, LookupError, ValueError) as e:", "OSError, LookupError) as e:", "a nonsense redirect crashes the whole scan", ["tests/test_disguises.py"]),
    ("VET1", "zinc/manager.py", "            note = f\"掃描失敗：{e}\"\n", "            return {}, {}, f\"掃描失敗：{e}\"\n", "a page that breaks the scan switches off the outside safety services", ["tests/test_vet.py"]),
    ("ICO1", "zinc/pages.py", "return favicon if same and icon.scheme == \"https\" and not icon.username else \"\"", "return favicon", "the visitor's browser fetches any address the target page names", ["tests/test_disguises.py"]),
    ("ICO2", "zinc/pages.py", "and icon.scheme == \"https\"", "", "the preview icon is fetched over plain http", ["tests/test_disguises.py"]),
    ("ICO3", "zinc/pages.py", " and not icon.username else", " else", "an icon address with a user@ part is fetched", ["tests/test_disguises.py"]),
    ("ICO4", "zinc/server.py", "img-src https: data:; ", "img-src https: http: data:; ", "visitor pages load pictures over plain http", ["tests/test_disguises.py"]),
    ("FBL1", "zinc/__main__.py", "    name_fbterm()   #", "    pass   #", "Ubuntu's fbterm is taken for the bare console", ["tests/test_fbterm.py", "-k", "fbterm_that or looked_for or loops or process_table or renamed or still_recognised or under_an_fbterm"]),
    ("FBL2", "zinc/term.py", "if env.get(\"TERM\") == \"linux\" and started(os.getpid()):", "if started(os.getpid()):", "every terminal started under fbterm is renamed", ["tests/test_fbterm.py", "-k", "fbterm_that or looked_for or loops or process_table or renamed or still_recognised or under_an_fbterm"]),
    ("FBL3", "zinc/term.py", "        pid = parent\n    return False", "        break\n    return False", "only zinc's own process is looked at", ["tests/test_fbterm.py", "-k", "fbterm_that or looked_for or loops or process_table or renamed or still_recognised or under_an_fbterm"]),
    ("FBL4", "zinc/term.py", "if name == \"fbterm\":", "if \"fbterm\" in name:", "anything with fbterm in its name counts", ["tests/test_fbterm.py", "-k", "fbterm_that or looked_for or loops or process_table or renamed or still_recognised or under_an_fbterm"]),
    ("FBL5", "zinc/term.py", "or (name == \"linux\" and pid.isdigit() and started_by_fbterm(int(pid)))", "", "tmux started from Ubuntu's fbterm is not recognised", ["tests/test_fbterm.py", "-k", "fbterm_that or looked_for or loops or process_table or renamed or still_recognised or under_an_fbterm"]),
    ("MP1", "tests/test_tools.py", "(tmp_path / \"zinc\" / \"__init__.py\").write_text(\"\", encoding=\"utf-8\")", "pass", "the mini project's zinc is a plain folder again, so an installed zinc is imported instead of it", ["tests/test_tools.py::test_an_installed_copy_of_the_package_does_not_hide_the_project_under_test"]),
    # ---- two tunnels of one test run never share a name (tests/fake_cloudflared.py, tests/conftest.py, tests/test_fake_cloudflared.py) ----
    ("FK1", "tests/fake_cloudflared.py", "n % 11880", "0", "every fake takes the same name, whatever number it holds", ["tests/test_fake_cloudflared.py"]),
    ("FK2", "tests/fake_cloudflared.py", "os.O_CREAT | os.O_EXCL | os.O_WRONLY", "os.O_CREAT | os.O_WRONLY", "a number already taken is taken again, so two fakes can hold number 0", ["tests/test_fake_cloudflared.py"]),
    ("FK3", "tests/fake_cloudflared.py", "    if not folder:", "    if True:", "the names folder is ignored and the name is drawn at random, so two tunnels can meet again", ["tests/test_fake_cloudflared.py"]),
    ("FK4", "tests/conftest.py", "os.environ[\"FAKE_CF_NAMES\"] = str(tmp_path_factory.mktemp(\"fake-tunnel-names\"))", "tmp_path_factory.mktemp(\"fake-tunnel-names\")", "the test run never tells the fakes where to number their names", ["tests/test_fake_cloudflared.py"]),
    # ---- a test may not skip on a package the dev extras do not install (pyproject.toml, tests/test_optional_modules.py) ----
    ("OM1", "pyproject.toml", "\"fonttools>=4.40\", \"brotli>=1.0\", ", "\"fonttools>=4.40\", ", "brotli leaves the dev extras, so the font tests skip themselves on GitHub again", ["tests/test_optional_modules.py"]),
    ("OM2", "pyproject.toml", "\"fonttools>=4.40\", ", "", "fonttools leaves the dev extras, so the font tests skip themselves on GitHub again", ["tests/test_optional_modules.py"]),
    # ---- code spans in the website text are never emphasis (tools/sync_docs.py, tests/test_sync_docs.py) ----
    ("SI1", "tools/sync_docs.py", "        spans.append(f\"<code{tag}>{m.group(1)}</code>\")", "        return f\"<code{tag}>{m.group(1)}</code>\"", "code goes into the text at once, so the emphasis rule runs over it again: <code><em>3</code>", ["tests/test_sync_docs.py::test_a_star_or_a_tilde_inside_backticks_is_code_not_emphasis", "tests/test_sync_docs.py::test_a_broken_data_file_is_refused_with_a_sentence_that_says_why", "tests/test_sync_docs.py::test_asterisks_and_tildes_inside_backticks_are_accepted"]),
    ("SI2", "tools/sync_docs.py", "return re.sub(r\"\\x00(\\d+)\\x00\", lambda m: spans[int(m.group(1))], out)", "return out", "the set-aside code is never put back: the page shows the bookmarks instead", ["tests/test_sync_docs.py::test_a_star_or_a_tilde_inside_backticks_is_code_not_emphasis", "tests/test_sync_docs.py::test_a_broken_data_file_is_refused_with_a_sentence_that_says_why", "tests/test_sync_docs.py::test_asterisks_and_tildes_inside_backticks_are_accepted"]),
    ("SI3", "tools/sync_docs.py", "outside = re.sub(r\"`[^`]*`\", \"\", text)", "outside = text", "a lone * inside backticks makes the text count as unbalanced emphasis again, so nobody can write a weight", ["tests/test_sync_docs.py::test_a_star_or_a_tilde_inside_backticks_is_code_not_emphasis", "tests/test_sync_docs.py::test_a_broken_data_file_is_refused_with_a_sentence_that_says_why", "tests/test_sync_docs.py::test_asterisks_and_tildes_inside_backticks_are_accepted"]),
    ("SI4", "tools/sync_docs.py", "if outside.count(\"~~\") % 2:", "if text.count(\"~~\") % 2:", "a ~~ inside backticks is counted as an open strike-through", ["tests/test_sync_docs.py::test_a_star_or_a_tilde_inside_backticks_is_code_not_emphasis", "tests/test_sync_docs.py::test_a_broken_data_file_is_refused_with_a_sentence_that_says_why", "tests/test_sync_docs.py::test_asterisks_and_tildes_inside_backticks_are_accepted"]),
    ("SI5", "tools/sync_docs.py", "UNSAFE_IN_TEXT = re.compile(r\"[<>|\\n\\r\\x00]\")", "UNSAFE_IN_TEXT = re.compile(r\"[<>|\\n\\r]\")", "a text may contain the renderer's own bookmark character and come out with code in the wrong place", ["tests/test_sync_docs.py::test_a_star_or_a_tilde_inside_backticks_is_code_not_emphasis", "tests/test_sync_docs.py::test_a_broken_data_file_is_refused_with_a_sentence_that_says_why", "tests/test_sync_docs.py::test_asterisks_and_tildes_inside_backticks_are_accepted"]),
    # ---- the mutation runner's copy has what the sync tests need (tools/mutate.py) ----
    ("SI6", "tools/mutate.py", "COPIED_FILES = (\"pyproject.toml\", \"README.md\", \"README.zh-Hant.md\", \"CONTRIBUTING.md\", \"AGENTS.md\", \"SECURITY.md\", \"TEACHING.md\", \"LICENSE\")", "COPIED_FILES = (\"pyproject.toml\", \"README.md\", \"README.zh-Hant.md\", \"AGENTS.md\", \"SECURITY.md\", \"TEACHING.md\", \"LICENSE\")", "CONTRIBUTING.md is missing from every mutant's copy, so the sync tests fail in their setup and every mutant looks killed", ["tests/test_sync_docs.py::test_the_mutation_runner_copies_every_file_the_sync_tests_need"]),
    # ---- a release tag names the version the package says it is (tools/ci_plan.py, tests/test_release_tag.py) ----
    ("RT1", "tools/ci_plan.py", "    if named != version:", "    if named == version:", "the check is upside down: a matching tag is refused and a wrong one is accepted", ["tests/test_release_tag.py"]),
    ("RT2", "tools/ci_plan.py", "\"rc\": \"rc\"}", "\"rc\": \"c\"}", "a release candidate tag is turned into the wrong Python version (0.2.0c1)", ["tests/test_release_tag.py"]),
    ("RT3", "tools/ci_plan.py", "(?:-(?P<kind>alpha|beta|rc)\\.(?P<n>\\d+))?", "(?:-?(?P<kind>alpha|beta|rc)\\.?(?P<n>\\d+))?", "v0.2.0rc1 is accepted as a tag, so GitHub would publish a release candidate as a final release", ["tests/test_release_tag.py"]),
    ("RT4", "tools/ci_plan.py", "    if release and version is not None:", "    if False and version is not None:", "the planner never compares the tag with the version", ["tests/test_release_tag.py"]),
    ("RT5", "tools/ci_plan.py", "version=read_version() if release else None", "version=None", "main() forgets to pass the package version, so the check is skipped on a real run", ["tests/test_release_tag.py"]),
    ("RT6", "tools/ci_plan.py", "if argv[:1] == [\"--check-tag\"]:", "if argv[:1] != [\"--check-tag\"]:", "the by-hand check runs a whole plan instead, and a plan run ignores --check-tag", ["tests/test_release_tag.py"]),
    ("RT7", "tools/ci_plan.py", "main(sys.argv[1:])", "main()", "python tools/ci_plan.py --check-tag does nothing special: the arguments never reach main()", ["tests/test_release_tag.py::test_the_check_can_be_run_by_hand_before_pushing_a_tag"]),
    ("RT8", "tools/ci_plan.py", "removeprefix(\"refs/tags/\")", "removeprefix(\"refs/heads/\")", "the tag keeps its refs/tags/ prefix, so no real tag ever matches", ["tests/test_release_tag.py"]),
    ("RT9", "tools/ci_plan.py", "f\"-{kinds[found.group(2)]}.{found.group(3)}\"", "f\"{kinds[found.group(2)]}.{found.group(3)}\"", "tag_for forgets the dash of a pre-release tag", ["tests/test_release_tag.py"]),
    ("RT10", "tools/ci_plan.py", "(f\" (the tag for that is {right})\" if right else \"\")", "\"\"", "the message no longer says which tag the version wants", ["tests/test_release_tag.py"]),
    ("RT11", "tools/ci_plan.py", "flags=re.M)", "flags=0)", "__version__ is only found when it is the very first line of the file", ["tests/test_release_tag.py"]),
    # ---- the confirmation page: no mode forwards a visitor when pre-flight found something (task 27) ----
    ("RW1", "zinc/server.py", "        if why and not confirmed:", "        if False and not confirmed:", "a flagged target is forwarded without any page", ["tests/test_review_page.py"]),
    ("RW2", "zinc/server.py", "and hmac.compare_digest(said, proof_for(link, who, at, final_of(variants[at]))))", "and True)", "any proof at all is accepted, so the page can be skipped by writing ok=0.x", ["tests/test_review_page.py"]),
    ("RW3", "zinc/server.py", "f\"review|{who}|{idx}|{final}\"", "f\"review||{idx}|{final}\"", "a proof made for one visitor works for every other visitor", ["tests/test_review_page.py"]),
    ("RW4", "zinc/server.py", "f\"review|{who}|{idx}|{final}\"", "f\"review|{who}|{idx}|\"", "a proof outlives an edit of the target", ["tests/test_review_page.py"]),
    ("RW5", "zinc/server.py", "at is not None and said.isascii() and", "at is not None and", "a non-ASCII proof crashes the comparison: a 500 any visitor can trigger", ["tests/test_review_page.py"]),
    ("RW6", "zinc/server.py", "        if confirmed:\n            idx = at", "        if False:\n            idx = at", "box mode draws a second time after the visitor pressed the button, so they are sent somewhere they were not shown", ["tests/test_review_page.py"]),
    ("RW7", "zinc/server.py", "and door in (None, at)", "and True", "a proof made for one door opens another door", ["tests/test_review_page.py"]),
    ("RW8", "zinc/server.py", "        if why and not confirmed:\n            nonce", "        store.add_hit(link.id, \"pass\", vid, geo.country, geo.continent, lang_of(request), variant.name, now=now)\n        if why and not confirmed:\n            nonce", "a pass is counted when the page is shown, before anyone pressed the button", ["tests/test_review_page.py"]),
    ("RW9", "zinc/server.py", "        if why and not confirmed:\n            nonce", "        tell(\"pass\", link, geo, variant=variant.name)\n        if why and not confirmed:\n            nonce", "the host's webhook announces a pass for a visitor who has only seen the warning", ["tests/test_review_page.py"]),
    ("RW10", "zinc/server.py", "why = review_reasons(final, scans.get(variant.url)", "why = review_reasons(variant.url, scans.get(variant.url)", "the check is made on the address before auto_locale swapped it, not on the one the visitor is sent to", ["tests/test_review_page.py"]),
    ("RW11", "zinc/server.py", "flagged = [cid for cid, _ in review_reasons(", "flagged = [] and [cid for cid, _ in review_reasons(", "curl is not told that the target is flagged and is told to run a command that cannot work", ["tests/test_review_page.py"]),
    ("RW12", "zinc/server.py", "review_reasons(final, scans.get(variant.url), o.blocklist, verdicts.get(variant.url))", "review_reasons(final, scans.get(variant.url), (), verdicts.get(variant.url))", "the host's own blacklist is not consulted when a visitor arrives", ["tests/test_review_page.py"]),
    ("RW13", "zinc/server.py", "review_reasons(final, scans.get(variant.url), o.blocklist, verdicts.get(variant.url))", "review_reasons(final, scans.get(variant.url), o.blocklist, None)", "a warning from VirusTotal / Safe Browsing / URLhaus is not shown to the visitor", ["tests/test_review_page.py"]),
    ("RW20", "zinc/reputation.py", "    if port is not None and port not in (80, 443):", "    if False:", "an unusual port is not flagged", ["tests/test_review_reasons.py"]),
    ("RW21", "zinc/reputation.py", "port not in (80, 443):", "port not in (80, 443, 8080):", "port 8080 counts as usual", ["tests/test_review_reasons.py"]),
    ("RW22", "zinc/reputation.py", "        port = -1\n", "        port = None\n", "a port that is not a number is not flagged", ["tests/test_review_reasons.py"]),
    ("RW23", "zinc/reputation.py", " or _hidden_chars(unquote(url))", "", "an invisible character written as %E2%80%AE is not noticed", ["tests/test_review_reasons.py"]),
    ("RW24", "zinc/reputation.py", "or not n.isascii()), None)", "), None)", "a look-alike host written straight in Unicode is not flagged, only the xn-- form is", ["tests/test_review_reasons.py"]),
    ("RW25", "zinc/reputation.py", "if len(scan.chain) > 4:", "if len(scan.chain) > 5:", "four redirects are allowed without a page", ["tests/test_review_reasons.py"]),
    ("RW26", "zinc/reputation.py", "if len(scan.chain) > 4:", "if len(scan.chain) > 3:", "three redirects already stop the visitor", ["tests/test_review_reasons.py"]),
    ("RW27", "zinc/reputation.py", "elif len(set(scan.chain)) < len(scan.chain):", "elif False:", "a redirect loop is not noticed", ["tests/test_review_reasons.py"]),
    ("RW28", "zinc/reputation.py", "and not (cid == \"redirects\" and level == \"info\")]", "]", "merely landing on another domain stops every visitor", ["tests/test_review_reasons.py"]),
    ("RW29", "zinc/reputation.py", "x.source not in (\"local\", \"privacy\")", "x.source not in (\"privacy\",)", "zinc's own old finding stored in the verdict is counted as a third-party warning", ["tests/test_review_reasons.py"]),
    ("RW30", "zinc/reputation.py", "x.level in (\"warn\", \"block\")]\n        if outside:", "x.level in (\"block\",)]\n        if outside:", "a third-party warning (not a block) does not stop the visitor", ["tests/test_review_reasons.py"]),
    ("RW31", "zinc/reputation.py", "max(outside, key=lambda x: ORDER[x.level]).text", "outside[0].text", "the page quotes the first third-party finding, not the most serious", ["tests/test_review_reasons.py"]),
    ("RW32", "zinc/reputation.py", "\"odd_port\", \"invisible\", \"shortener\", \"redirects\",", "\"odd_port\", \"invisible\", \"redirects\",", "a URL shortener as target no longer stops the visitor", ["tests/test_review_reasons.py"]),
    ("RW33", "zinc/reputation.py", "unicodedata.category(c) in (\"Cf\", \"Cc\")]", "unicodedata.category(c) in (\"Cf\",)]", "control characters (a tab, a NUL) in an address are not noticed", ["tests/test_review_reasons.py"]),
    ("RW34", "zinc/reputation.py", "    if written.username or p.username:", "    if False:", "user@host addresses are not flagged", ["tests/test_review_reasons.py"]),
    ("RW40", "zinc/pages.py", "f'<p class=\"legal\">{escape(tr(lang, \"disclaimer\"))}</p>'", "''", "no page says what zinc is and is not", ["tests/test_review_page.py"]),
    ("RW41", "zinc/pages.py", "f\"⟦U+{ord(c):04X}⟧\" if unicodedata.category(c) in (\"Cf\", \"Cc\") else c", "c", "invisible characters stay invisible on the page that warns about them", ["tests/test_review_page.py"]),
    ("RW42", "zinc/pages.py", "return host.encode(\"idna\").decode(\"ascii\")", "return host", "a look-alike host is shown to the visitor as it looks, not as the network sees it", ["tests/test_review_page.py"]),
    ("RW43", "zinc/pages.py", " rel=\"noopener noreferrer\">{escape(tr(lang, \"review_go\"))}", ">{escape(tr(lang, \"review_go\"))}", "the button leaks the page address to the target", ["tests/test_review_page.py"]),
    ("RW44", "zinc/pages.py", "escape(proof, quote=True)", "proof", "the proof is written into the page unescaped", ["tests/test_review_page.py"]),
    ("RW45", "zinc/pages.py", "mode=\"review\", o=o,", "mode=\"note\", o=o,", "the confirmation page runs the note page's script and forwards by itself", ["tests/test_review_page.py"]),
    ("RW46", "zinc/pages.py", "(f\"&amp;d={door}\" if door is not None else \"\")", "(\"\")", "door mode loses the chosen door on the way through the page", ["tests/test_review_page.py"]),
    # ---- the host is told about the confirmation page (task 27) ----
    ("RN1", "zinc/view.py", "            if why:\n                out.append(", "            if False:\n                out.append(", "the host is never told which targets a visitor will be stopped at", ["tests/test_review_notice.py"]),
    ("RN2", "zinc/view.py", "if not v.url or v.url in seen:", "if v.url in seen:", "a trap door (empty target) is reported as a flagged target", ["tests/test_review_notice.py"]),
    ("RN3", "zinc/view.py", "            seen.add(v.url)\n", "            pass\n", "the same target is listed once per place it appears", ["tests/test_review_notice.py"]),
    ("RN4", "zinc/view.py", "for group in link.spec.groups():", "for group in [link.spec.variants]:", "targets inside geo and route rules are not looked at", ["tests/test_review_notice.py"]),
    ("RN5", "zinc/view.py", "    reviewed = review_notice(link, blocklist)", "    reviewed = []", "the detail pane never shows the confirmation-page line", ["tests/test_review_notice.py"]),
    ("RN6", "zinc/view.py", "這是固定的安全設計，沒有開關可以關掉。", "", "the host is not told there is no switch for it", ["tests/test_review_notice.py"]),
    ("RN7", "zinc/view.py", "more = f\"（還有 {len(items) - 1} 個目標也是）\" if len(items) > 1 else \"\"", "more = \"\"", "the toast hides that more targets are flagged", ["tests/test_review_notice.py"]),
    ("RN8", "zinc/view.py", "shown = url if len(url) <= 60 else url[:57] + \"…\"", "shown = url", "a 2000-character address fills the screen", ["tests/test_review_notice.py"]),
    ("RN9", "zinc/tui.py", "        if items:\n            self.notify(review_notice_text(items)", "        if False:\n            self.notify(review_notice_text(items)", "the TUI never tells the host", ["tests/test_review_notice.py"]),
    ("RN10", "zinc/tui.py", "            self.notify(f\"已建立：{url}（按 c 複製）\", timeout=8)\n        self._explain_review(link)", "            self.notify(f\"已建立：{url}（按 c 複製）\", timeout=8)\n        pass", "creating a link says nothing about the confirmation page", ["tests/test_review_notice.py"]),
    ("RN11", "zinc/tui.py", "        self.notify(\"已更新，網址、暗號和統計都沒變\", timeout=6)\n        self._explain_review(link)", "        self.notify(\"已更新，網址、暗號和統計都沒變\", timeout=6)\n        pass", "editing a link to a flagged target says nothing", ["tests/test_review_notice.py"]),
    ("RN12", "zinc/tui.py", "items = review_notice(link, self.settings.for_link(link.spec.options).blocklist)", "items = review_notice(link)", "the toast forgets the host's own blacklist", ["tests/test_review_notice.py"]),
    ("RN13", "zinc/tui.py", "url, now, self.manager.errors.get(lk.id),\n                                    self.settings.for_link(lk.spec.options).blocklist)", "url, now, self.manager.errors.get(lk.id))", "the detail pane forgets the host's own blacklist", ["tests/test_review_notice.py"]),
    # ---- the Linux kernel console, no SSH (task 28) ----
    ("TM1", "zinc/term.py", ".get(\"TERM\", \"\") == \"linux\"", ".get(\"TERM\", \"\") != \"linux\"", "the hint and the ASCII drawing switch on everywhere except the Linux console", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM2", "zinc/term.py", "if not on_linux_console(e) or e.get(\"ZINC_NO_HINT\"):", "if not on_linux_console(e):", "the host cannot hide the hint", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM3", "zinc/term.py", "To read it, run zinc inside fbterm", "To read it, run zinc inside it", "the hint no longer names the fix", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TH1", "zinc/term.py", "HINT_SECONDS = 6.0", "HINT_SECONDS = 2.0", "the hint is on the screen for 2 seconds again", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TH2", "zinc/term.py", "hides this message and the pause.", "hides this.", "the hint does not say that the pause goes away too", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TH3", "README.md", "waits 6 seconds so you can read it", "waits two seconds so you can read it", "the English README promises the old wait", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TH4", "README.zh-Hant.md", "等 6 秒讓你讀完", "等兩秒讓你讀完", "the Chinese README promises the old wait", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX1', 'zinc/term.py', 'CLEAR = "\\x1b[0m\\x1b[2J\\x1b[H"', 'CLEAR = "\\x1b[0m\\x1b[H"', 'the clear sequence no longer clears', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX2', 'zinc/term.py', 'return CLEAR if on_linux_console(env) or on_fbterm(env) else None', 'return None', 'nothing is written when zinc ends on the kernel console', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX3', 'zinc/term.py', 'return CLEAR if on_linux_console(env) or on_fbterm(env) else None', 'return CLEAR', 'every terminal gets the clear, not only the screens without an alternate one', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX4', 'zinc/__main__.py', 'if farewell and sys.stderr.isatty():', 'if False:', 'zinc never clears the screen when it ends', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX5', 'zinc/__main__.py', 'if farewell and sys.stderr.isatty():', 'if farewell:', 'the clear is written into a file or a pipe as well', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX6', 'zinc/__main__.py', '    finally:        # also when it crashed', '    except BaseException:        # also when it crashed', 'a crash of the interface is swallowed instead of reported', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX7', 'README.md', 'When you leave zinc it clears the screen.', 'When you leave zinc it leaves the screen alone.', 'the English README says the opposite', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX8', 'README.zh-Hant.md', '離開 zinc 時會把畫面清掉', '離開 zinc 時不會動畫面', 'the Chinese README says the opposite', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ('TX9', 'zinc/__main__.py', '    finally:        # also when it crashed', '    except KeyboardInterrupt:\n        raise\n    else:        # also when it crashed', 'the screen is only cleared after a clean exit, a crash leaves the interface on the console', ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("MR1", "tools/mutate.py", "    for attempt in range(tries):\n", "    for attempt in range(1):\n", "a folder that Windows holds for a moment is tried only once, and the run goes back to dying on it", RUNNER),
    ("MR2", "tools/mutate.py", "                sleep(pause)\n", "                pass\n", "the tries to delete a copy follow each other with no wait, so a program that is still closing has no time to let go", RUNNER),
    ("MR3", "tools/mutate.py", "        except FileNotFoundError:\n            return True\n", "        except FileNotFoundError:\n            return False\n", "a copy that is already gone is reported as one that could not be deleted", RUNNER),
    ("MR4", "tools/mutate.py", "        except OSError:\n            if attempt + 1 < tries:\n", "        except FileNotFoundError:\n            if attempt + 1 < tries:\n", "the refusal of Windows (WinError 32) is no longer caught, and it stops the whole run again", RUNNER),
    ("MR5", "tools/mutate.py", "            if attempt + 1 < tries:\n", "            if True:\n", "the runner waits once more after the last try, for nothing", RUNNER),
    ("MR6", "tools/mutate.py", "\n    except Exception as e:      # noqa: BLE001", "\n    except KeyError as e:      # noqa: BLE001", "one mutant that blows up (a full disk) is no longer its own BROKEN result", RUNNER),
    ("MR7", "tools/mutate.py", "pool.map(run_one_safely, items):\n", "pool.map(run_one, items):\n", "the run does not use the safe wrapper, so one exception ends it and throws away what came after", RUNNER),
    ("MR8", "tools/mutate.py", "        if not remove_tree(work):\n", "        if False:\n", "a copy that could not be deleted is left behind without a word", RUNNER),
    ("MR9", "tools/mutate.py", "    if sys.platform == \"win32\" and (mid in NOT_ON_WINDOWS", "    if (mid in NOT_ON_WINDOWS", "the mutants for Windows are skipped on every system", RUNNER),
    ("MR10", "tools/mutate.py", "or not_run_on_windows(tests)):\n        return mid, \"SKIPPED\"", "):\n        return mid, \"SKIPPED\"", "the field-test kit mutants are run on Windows, where their tests skip themselves", RUNNER),
    ("MR11", "tools/mutate.py", "    return bool(paths) and all(p in WINDOWS_SKIPPED_FILES for p in paths)\n", "    return all(p in WINDOWS_SKIPPED_FILES for p in paths)\n", "a mutant that names no test file at all counts as one Windows skips", RUNNER),
    ("MR12", "tools/mutate.py", "    return bool(paths) and all(p in WINDOWS_SKIPPED_FILES for p in paths)\n", "    return bool(paths) and any(p in WINDOWS_SKIPPED_FILES for p in paths)\n", "a mutant that has one more test file than the kit is skipped on Windows too, and loses its other catch", RUNNER),
    ("MR13", "tools/mutate.py", "timeout=240, encoding=\"utf-8\", errors=\"replace\")", "timeout=240, encoding=\"utf-8\", errors=\"replace\", env={**os.environ, \"PYTHONIOENCODING\": \"utf-8\"})", "the child pytest is told to write UTF-8 again, which also turns the setdefault of that variable in tests/conftest.py into a no-op (EN11 survives)", RUNNER),
    ("MR18", "tools/mutate.py", "\n            if MISSING_TOOL.search(out):", "\n            if False:", "a mutant whose browser tests were skipped is reported as a survivor", RUNNER),
    ("MR19", "tools/mutate.py", "\n            if MISSING_TOOL.search(out):", "\n            if \"SKIPPED\" in out:", "any skipped test at all excuses a mutant that survived", RUNNER),
    ("MR20", "tools/mutate.py", "\"-q\", \"-rfEs\", \"-p\"", "\"-q\", \"-p\"", "pytest is not asked why tests were skipped, so the runner cannot tell", RUNNER),
    ("MR21", "tools/mutate.py", "\n        unfound = r.returncode == 4 and", "\n        unfound = False and", "one named test in a module that skips itself for want of a browser is reported as broken", RUNNER),
    ("MR14", "tools/mutate.py", "timeout=240, encoding=\"utf-8\", errors=\"replace\")", "timeout=240, encoding=\"utf-8\", errors=\"strict\")", "a child that writes in the console's code page, Chinese and all, ends the run with UnicodeDecodeError instead of being read with a ? where it cannot be", RUNNER),
    ("MR15", "tools/mutate.py", "    except UnicodeEncodeError:\n        enc =", "    except ZeroDivisionError:\n        enc =", "a character the console cannot show ends the whole run again (O2 on Windows)", RUNNER),
    ("MR16", "tools/mutate.py", ".encode(enc, \"replace\").decode(enc)", ".encode(enc, \"ignore\").decode(enc)", "the character the console cannot show disappears without a trace instead of showing a ?", RUNNER),
    ("MR17", "tools/mutate.py", "            emit(f\"{mid:4} {status:9} {info}\")\n", "            print(f\"{mid:4} {status:9} {info}\", flush=True)\n", "the results are printed with plain print() again, and one bad character in one of them ends the run", RUNNER),
    ("CF1", "README.md", "only a size, such as `fbterm -s 14`", "only a size, such as `fbterm -s 18`", "the README tells people the font size that was too big", ["tests/test_linux_console.py", "-k", "readme"]),
    ("CF2", "README.zh-Hant.md", "sudo usermod -aG video", "sudo usermod -aG audio", "the Chinese README names the wrong group, so fbterm cannot open the screen", ["tests/test_linux_console.py", "-k", "readme"]),
    ("CF3", "README.md", "never over SSH or inside tmux", "over SSH and inside tmux too", "the README says fbterm starts over SSH too", ["tests/test_linux_console.py", "-k", "readme"]),
    ("FB1", "zinc/term.py", "n in (38, 48) and given[i + 1:i + 2] == [\"5\"]", "n == 38 and given[i + 1:i + 2] == [\"5\"]", "fbterm gets 256-colour backgrounds in a form it cannot read", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB2", "zinc/term.py", "colours.append((1, n - 82))", "colours.append((1, n - 90))", "bright text comes out in the dim colour", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB3", "zinc/term.py", "colours.append((2, n - 92))", "colours.append((1, n - 92))", "a bright background is painted on the text instead", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB4", "zinc/term.py", "elif n not in (3, 4):", "elif n != 3:", "underlined text reaches fbterm, which paints it cyan", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB5", "zinc/term.py", "return plain + \"\".join(f\"\\x1b[{layer};{colour}}}\" for layer, colour in colours)", "return \"\".join(f\"\\x1b[{layer};{colour}}}\" for layer, colour in colours) + plain", "a reset after the private codes undoes them", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB6", "zinc/term.py", "if kept else \"\"", "if True else \"\"", "a colour-only sequence turns into a reset", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB7", "zinc/tui.py", "super().write(fbterm_colours(data))", "super().write(data)", "the interface is sent to fbterm untranslated", ["tests/test_fbterm.py", "-k", "real_program or other_terminals"]),
    ("FB8", "zinc/tui.py", "if not on_fbterm() or driver.__module__", "if on_fbterm() or driver.__module__", "other terminals get fbterm's codes and fbterm does not", ["tests/test_fbterm.py", "-k", "real_program or other_terminals"]),
    ("FB9", "zinc/__main__.py", "setdefault(\"TEXTUAL_COLOR_SYSTEM\", \"256\")", "setdefault(\"TEXTUAL_COLOR_SYSTEM\", \"standard\")", "fbterm is given 16 colours instead of the 256 it has", ["tests/test_fbterm.py", "-k", "real_program or other_terminals"]),
    ("FB10", "zinc/term.py", "return CLEAR if on_linux_console(env) or on_fbterm(env) else None", "return CLEAR if on_linux_console(env) else None", "the interface stays on the fbterm screen after zinc ends", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB11", "zinc/term.py", "downgrade(ColorSystem.EIGHT_BIT)", "downgrade(ColorSystem.STANDARD)", "24-bit colours collapse to 16 in fbterm", ["tests/test_fbterm.py", "-k", "not real_program and not other_terminals"]),
    ("FB12", "zinc/__main__.py", "if on_fbterm() or in_tmux_on_fbterm():", "if on_fbterm():", "in tmux on fbterm zinc takes itself to have 16 colours", ["tests/test_fbterm.py", "-k", "program_in_tmux"]),
    ("FB13", "zinc/term.py", "return name == \"fbterm\" or (", "return bool(name) or (", "every terminal behind tmux counts as fbterm", ["tests/test_fbterm.py", "-k", "asked_which or outside_tmux"]),
    ("FB14", "zinc/term.py", "if not env.get(\"TMUX\"):", "if False:", "tmux is run although zinc is not inside it", ["tests/test_fbterm.py", "-k", "asked_which or outside_tmux"]),
    ("FB15", "zinc/view.py", "style=\"green\")     # a console font", "style=\"\")     # a console font", "on a console without colour emoji the all-clear tick is not green", ["tests/test_gaps.py", "-k", "all_clear_line_is_green"]),
    ("WG1", "README.md", "Not published yet: there is no winget package", "`winget install zien0709.zinc` works. There is no winget package", "the README offers a winget command for a package that does not exist", ["tests/test_site.py", "-k", "winget_command_while"]),
    ("TM4", "zinc/view.py", "ramp = _SPARK_ASCII if on_linux_console() else _SPARK", "ramp = _SPARK", "the sparkline uses glyphs the kernel console does not have", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM5", "zinc/view.py", "_SPARK_ASCII = \"_.-=+*#@\"", "_SPARK_ASCII = \"_.-=+*#\"", "the ASCII sparkline has seven steps for eight levels", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM6", "zinc/qr.py", "for level in _LEVELS[_LEVELS.index(asked):]:", "for level in _LEVELS[_LEVELS.index(asked):_LEVELS.index(asked) + 1]:", "the QR never drops to a weaker error correction to fit", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM7", "zinc/qr.py", "return level, cols + 4, lines + 6, False", "return level, cols, lines, False", "the 'too small' message names a size that is not enough", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM8", "zinc/qr.py", "if width >= cols + 4 and height >= lines + 6:", "if width >= cols and height >= lines:", "the QR is declared to fit when the dialog around it does not", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM9", "zinc/tui.py", "qr_text(self.url, self._border, level)", "qr_text(self.url, self._border, self._err)", "the QR is drawn at the old size although a smaller one was chosen to fit", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("QD1", "zinc/tui.py", "    .qrbox Static{width:auto;height:auto}\n", "", "the QR dialog is an empty white square on the screen (Textual 8) while its text is fine", ["tests/test_qr_dialog.py"]),
    ("TM11", "zinc/tui.py", "if on_linux_console():          # the kernel", "if False:          # the kernel", "dialogs keep rounded corners the kernel console cannot draw", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM12", "zinc/tui.py", "f\"QR needs {need_w}x{need_h} cells, this screen is {w}x{h}. Press s to save a PNG.\")", "\"\")", "on the kernel console the 'too small' message is not readable at all", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM13", "zinc/tui.py", "if level != self._err.lower():", "if False:", "the QR changes its error correction without saying so", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM14", "zinc/__main__.py", "    if hint:        # the Linux kernel console", "    if False:        # the Linux kernel console", "the hint is never printed", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM15", "zinc/__main__.py", "        if sys.stderr.isatty():", "        if True:", "a script or a pipe waits two seconds for nothing", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    ("TM16", "zinc/__main__.py", "            sleep(HINT_SECONDS)", "            pass", "the hint is wiped by the interface before anyone can read it", ["tests/test_linux_console.py", "-k", "not real_program and not modern_terminal"]),
    # ---- tools/trace.py: the judge of commits and change records
    ("TR1", "tools/trace.py", "NEEDS_RECORD = (\"feat\", \"fix\", \"perf\")", "NEEDS_RECORD = (\"feat\", \"fix\")", "a speed-up needs no change record", TRACE),
    ("TR2", "tools/trace.py", "if adopted is None or c[\"date\"] < adopted:", "if adopted is None or c[\"date\"] <= adopted:", "commits on the day records were adopted are not judged", TRACE),
    ("TR3", "tools/trace.py", "if len(c[\"parents\"]) > 1:", "if len(c[\"parents\"]) > 2:", "merge commits are judged like any other", TRACE),
    ("TR4", "tools/trace.py", "INTERNAL_SCOPES = (\"tests\", \"ci\",", "INTERNAL_SCOPES = (\"ci\",", "a fix in tests needs a record", TRACE),
    ("TR5", "tools/trace.py", "if rng is None:", "if True:", "the whole-history check of a record also runs on a range", TRACE),
    ("TR6", "tools/trace.py", "if rec[\"valid\"] and rec[\"kind\"] in NEEDS_RECORD and rid in bound:", "if rec[\"valid\"] and rec[\"kind\"] in NEEDS_RECORD:", "a record nobody has committed yet is flagged", TRACE),
    ("TR7", "tools/trace.py", "elif kinds and not kinds & set(NEEDS_RECORD):", "elif False:", "a feature that only a docs record claims goes unnoticed", TRACE),
    ("TR8", "tools/trace.py", "if not ids:", "if False:", "an unrecorded feature goes unnoticed", TRACE),
    ("TR9", "tools/trace.py", "if info is None:", "if False:", "a first line that is no Conventional Commit goes unnoticed", TRACE),
    ("TR10", "tools/trace.py", "elif cid not in records:", "elif False:", "a trailer naming a record that does not exist goes unnoticed", TRACE),
    ("TR11", "tools/trace.py", "if not CHANGE_ID.match(cid):", "if False:", "a trailer that is no id is described as a missing file", TRACE),
    ('TR12', 'tools/trace.py', 'if cfg["mode"] not in MODES:', 'if False:', 'any mode is accepted in the configuration', TRACE),
    ("TR13", "tools/trace.py", "if \"evidence\" in rec:", "if False:", "a person may write the machine's evidence", TRACE),
    ("TR14", "tools/trace.py", "if rec.get(\"id\") != stem:", "if False:", "a record may carry another record's id", TRACE),
    ("TR15", "tools/trace.py", "if kind in NEEDS_RECORD and not claims:", "if False:", "a feature record with no claim is accepted", TRACE),
    ("TR16", "tools/trace.py", "leaf = parts[-1].split(\"[\")[0]", "leaf = parts[-1]", "a parametrized test is not found", TRACE),
    ("TR17", "tools/trace.py", "if len(parts) == 1:", "if len(parts) == 7:", "a test named by its file only is rejected", TRACE),
    ("TR18", "tools/trace.py", " and not claim.get(\"mutants\"):", ":", "a claim that names only tests is called unchecked", TRACE),
    ("TR19", "tools/trace.py", "if mid not in mutants:", "if False:", "a mutant that does not exist is accepted", TRACE),
    ("TR20", "tools/trace.py", "if why:", "if False:", "a test that does not exist is accepted", TRACE),
    ("TR21", "tools/trace.py", "target.id == \"M\"", "target.id == \"N\"", "no mutant is found in tools/mutate.py", TRACE),
    ("TR22", "tools/trace.py", "if parts[0] not in index:", "if False:", "a test in a file that does not exist crashes the judge", TRACE),
    ("TR23", "tools/trace.py", " and not parts[1].startswith(\"_\")", "", "editing the configuration binds a commit to a record", TRACE),
    ("TR24", "tools/trace.py", "parts[0] == \"changes\"", "parts[0] != \"\"", "any json file binds a commit to a record", TRACE),
    ("TR25", "tools/trace.py", "if subject.startswith('Revert \"'):", "if False:", "a revert that git wrote is not a Conventional Commit", TRACE),
    ("TR26", "tools/trace.py", "%(trailers:key=Change,", "%(trailers:key=Changes,", "the Change trailer is not read", TRACE),
    ('TR27', 'tools/trace.py', '    return 1 if rep["enforced"] and rep["findings"] else 0\n\n\nif __name__', '    return 1 if rep["findings"] else 0\n\n\nif __name__', 'findings fail the build in shadow mode (they must not)', TRACE),
    ("TR28", "tools/trace.py", "        return 2\n    if args.json:", "        return 0\n    if args.json:", "a git error exits with success", TRACE),
    ("TR29", "tools/trace.py", "if rec[\"kind\"] not in kinds:", "if False:", "a feature record no feature commit belongs to goes unnoticed", TRACE),
    ("TR30", "tools/trace.py", "ids = set(c[\"changes\"]) | touched_records(c[\"files\"])", "ids = set(c[\"changes\"])", "adding a record file does not bind the commit to it", TRACE),
    ("TR31", "tools/trace.py", "by_type[name] = by_type.get(name, 0) + 1", "by_type[name] = by_type.get(name, 0) + 2", "the count by type is wrong", TRACE),
    ("TR32", "tools/trace.py", "git(root, \"rev-parse\", \"--git-dir\")", "None", "a folder that is no repository gives an empty report instead of an error", TRACE),
    ("TR33", "tools/trace.py", "elif cid in seen:", "elif False:", "two claims of one record may share an id", TRACE),
    ("TR34", "tools/trace.py", "if path.name.startswith(\"_\"):", "if False:", "the configuration file is read as a record", TRACE),
    ("TR35", "tools/trace.py", "and info[\"scope\"] not in INTERNAL_SCOPES:", "and info[\"scope\"] != \"never-a-scope\":", "a fix in ci or tools needs a record", TRACE),
    ("TR36", "tools/trace.py", "(info[\"type\"] in NEEDS_RECORD or info[\"breaking\"])", "(info[\"type\"] in NEEDS_RECORD)", "a breaking change of another type needs no record", TRACE),
    ("TR37", "tools/trace.py", "if len(parts) == 3:", "if len(parts) == 4:", "a test named by class and method is not found", TRACE),
    ("TR38", "tools/trace.py", "\"\" if leaf in names else", "\"\" if True else", "a test function that does not exist is accepted", TRACE),
    ("TR39", "tools/trace.py", "    except ValueError as e:\n        return None, [finding(\"bad-config\"", "    except ValueError as e:\n        return {\"adopted_on\": \"2026-12-08\", \"mode\": \"shadow\"}, [finding(\"bad-config\"", "an unreadable configuration still adopts records", TRACE),
    ('TR40', 'tools/trace.py', '    return 1 if rep["enforced"] and rep["findings"] else 0\n\n\nif __name__', '    return 1 if rep["enforced"] else 0\n\n\nif __name__', 'an enforced check fails the build even when it found nothing', TRACE),
    ('TR41', 'tools/trace.py', '"enforced": bool(strict) or (', '"enforced": False or (', '--strict changes nothing, so a shadow-mode check cannot be made to fail', TRACE),
    ('TR42', 'tools/trace.py', 'config is not None and config["mode"] == "enforce"),', 'config is not None and config["mode"] == "shadow"),', 'a configuration that says "enforce" does not enforce', TRACE),
    ('TR43', 'tools/trace.py', 'HEADLINE = {False: "shadow mode: nothing here fails a build", True: "enforcing: a finding fails the build"}', 'HEADLINE = {True: "shadow mode: nothing here fails a build", False: "enforcing: a finding fails the build"}', 'the report says it is only watching when it enforces, and the other way round', TRACE),
    ('TR44', 'tools/trace.py', 'rep = analyse(Path(args.root), args.range, args.strict)', 'rep = analyse(Path(args.root), args.range)', 'the --strict flag is read and then dropped', TRACE),
    ('TR45', 'tools/trace.py', '"mode": config["mode"] if config else "shadow",', '"mode": "shadow",', 'the report always says shadow, whatever the configuration is', TRACE),
    ('PX1', 'tests/test_parallel.py', '        if any(_fixed_numbers(a) for a in args):', '        if False and any(_fixed_numbers(a) for a in args):', 'a server on a port that is written down goes unnoticed', PARALLEL),
    ('PX2', 'tests/test_parallel.py', 'args = list(node.args) + [k.value for k in node.keywords if k.arg == "port"]', 'args = list(node.args)', 'a port given as port=8080 goes unnoticed', PARALLEL),
    ('PX3', 'tests/test_parallel.py', 'type(n.value) is int and n.value > 0', 'type(n.value) is int', "port 0, the system's own choice, is reported as a fixed port", PARALLEL),
    ('PX4', 'tests/test_parallel.py', '"bind", "create_server", "start_server",', '"create_server", "start_server",', 'socket.bind() on a written-down port goes unnoticed', PARALLEL),
    ('PX5', 'tests/test_parallel.py', 'r"(/tmp|/var/tmp|/dev/shm)(/|$)"', 'r"(/tmp)(/|$)"', 'a test that names /var/tmp or /dev/shm goes unnoticed', PARALLEL),
    ('PX6', 'tests/test_parallel.py', 'return isinstance(f, ast.Name) or (isinstance(f.value, ast.Name) and f.value.id == "tempfile")', 'return True', 'tmp_path_factory.mktemp(), a private folder, is reported as a shared path', PARALLEL),
    ('PX7', 'tests/test_parallel.py', 'return isinstance(f, ast.Name) or (isinstance(f.value, ast.Name) and f.value.id == "tempfile")', 'return isinstance(f, ast.Name) and False', 'tempfile.mktemp() goes unnoticed', PARALLEL),
    ('PX8', 'tests/test_parallel.py', '    if FLAGS not in contributing:', '    if False and FLAGS not in contributing:', 'the contributor is no longer told which flags to run', PARALLEL),
    ('PX9', 'tests/test_parallel.py', 'r"loadscope\\W[^.]*one worker[^.]*browser"', 'r"loadscope"', 'the guide may drop the reason for loadscope without anyone noticing', PARALLEL),
    ('PX10', 'tests/test_parallel.py', 'r\'"pytest-xdist\\s*>=\\s*3\\.5"\'', 'r\'"pytest-xdist\\s*>=\\s*3\'', 'an older pytest-xdist than the one that was measured is accepted', PARALLEL),
    ('PX11', 'tests/test_parallel.py', 'if not k.startswith("PYTEST_XDIST") and', 'if True and', 'a pytest started by a test inherits the variables that make it a worker', PARALLEL),
    ('PX12', 'tests/test_parallel.py', '[sys.executable, "-m", "pytest", "-n", "2", "--dist", "loadscope"', '[sys.executable, "-m", "pytest", "-n", "1", "--dist", "loadscope"', 'the check that runs on two workers runs on one', PARALLEL),
    ('PX13', 'tests/test_parallel.py', '"-n", "2", "--dist", "loadscope", "-q"', '"-n", "2", "--dist", "load", "-q"', 'the check no longer keeps a file on one worker', PARALLEL),
    ('LM1', 'tools/sync_docs.py', 'elif proof["test"] != f"{PROOF_FILE}::{proof_test_name(ident)}":', 'elif False:', "a 'cannot' may name any test as its proof", LIMITS),
    ('LM2', 'tools/sync_docs.py', 're.fullmatch(r"\\d{4}-(0[1-9]|1[0-2])", proof["checked"])', 're.fullmatch(r"\\d{4}-\\d\\d", proof["checked"])', "a month that does not exist is accepted as the month Cloudflare's page was read", LIMITS),
    ('LM3', 'tools/sync_docs.py', 'SOURCE_URL = re.compile(r"https://', 'SOURCE_URL = re.compile(r"https?://', 'a source over plain http is accepted', LIMITS),
    ('LM4', 'tools/sync_docs.py', 'elif (proof["file"] == README_OF["en"]) != ("text_zh" in proof):', 'elif False:', 'a README claim without its Chinese words, or a code claim with them, is accepted', LIMITS),
    ('LM5', 'tools/sync_docs.py', 'text = LIMITS_REGION.sub("", text)', 'text = text', 'the generated list is allowed to vouch for itself', LIMITS),
    ('LM6', 'tools/sync_docs.py', 'n.startswith(PROOF_PREFIX) and n not in proved', 'n.startswith(PROOF_PREFIX) and False', 'a proof test whose limit was deleted is tolerated', LIMITS),
    ('LM7', 'tools/sync_docs.py', '"UNVERIFIED" in path.read_text(encoding="utf-8") and rel not in named', '"UNVERIFIED" in path.read_text(encoding="utf-8") and False', 'an UNVERIFIED marker in zinc/ that no entry names is tolerated', LIMITS),
    ('LM8', 'tools/sync_docs.py', '        if ident in seen:\n            errors.append(f"items: id {ident!r} appears twice")\n        seen.add(ident)\n        where = f"items.{ident}"\n        if set(item)', '        if False:\n            errors.append(f"items: id {ident!r} appears twice")\n        seen.add(ident)\n        where = f"items.{ident}"\n        if set(item)', 'two limits may share one id', LIMITS),
    ('LM9', 'tools/sync_docs.py', 'proved.add(proof_test_name(item["id"]))', 'pass', 'no proof test is ever recognised as belonging to a limit', LIMITS),
    ('LM10', 'tools/sync_docs.py', 'f\'  <details class="qa" id="limit-{i["id"]}">\'', 'f\'  <details class="qa">\'', 'a limit on the website cannot be linked to', LIMITS),
    ('LM11', 'tools/sync_docs.py', 'MONTHS[int(month) - 1]', 'MONTHS[int(month)]', "the month Cloudflare's page was read is off by one", LIMITS),
    ('LM12', 'tools/sync_docs.py', '    if len(voices) != VOICE_COUNT:', '    if False:', 'AGENTS.md may quote any number of answers', LIMITS),
    ('LM13', 'tools/sync_docs.py', 'for i in ctx["faq"]["items"] if i.get("voice") is True)', 'for i in ctx["faq"]["items"])', 'AGENTS.md quotes every answer, not the five marked', LIMITS),
    ('LM14', 'tools/sync_docs.py', '        if "test" in proof:\n            why =', '        if False:\n            why =', 'a test named by a claim may have been deleted without anyone noticing', LIMITS),
    ('LM15', 'tools/sync_docs.py', '(`{i[\'id\']}`)"', '"', 'the list for agents no longer says which entry of limits.json a claim is', LIMITS),
    ('LP1', 'zinc/tui.py', 'from __future__ import annotations\n\nimport time\n', 'from __future__ import annotations\n\nfrom .i18n import tr  # noqa: F401\nimport time\n', "the terminal screen starts reading the translations of the visitor pages (the limit 'Traditional Chinese only' is lifted)", LIMITS),
    ('LP2', '.github/workflows/ci.yml', '        run: python tools/build_binary.py --tool "$TOOL" --mode "$MODE" --name "$NAME"\n', '        run: python tools/build_binary.py --tool "$TOOL" --mode "$MODE" --name "$NAME"\n      - name: Sign it\n        run: codesign --force --sign - "dist/$NAME"\n', "a workflow signs the program it built (the limit 'unsigned' is lifted)", LIMITS),
    ('LP3', 'zinc/reputation.py', 'if cid in REVIEW_IDS and not (cid == "redirects" and level == "info")]', 'if cid in REVIEW_IDS and cid != "tunnel_loop" and not (cid == "redirects" and level == "info")]', "a link to another quick tunnel is forwarded without the confirmation page (the limit 'no zinc link in a zinc link' is lifted)", LIMITS),
    ('DF1', 'docs/index.html', '<script src="script.js"></script>', '<script defer src="script.js"></script>', 'script.js runs after the first paint: a Chinese or dark-mode visitor sees the English, light page first', DEFER),
    ('DF2', 'docs/index.html', '<script src="words.js"></script>\n<script src="typer.js"></script>', '<script src="typer.js"></script>\n<script src="words.js"></script>', 'the helper scripts run in the wrong order', DEFER),
    ('DF3', 'docs/index.html', '<script defer src="sim.js"></script>', '<script async src="sim.js"></script>', 'the simulator runs whenever it happens to arrive', DEFER),
    ('DF4', 'docs/index.html', '<script defer src="sim.js"></script>', '<script src="sim.js"></script>', 'the try-it script holds up the first paint again', DEFER),
    ('DF5', 'docs/index.html', '<script src="typer.js"></script>', '<script defer src="typer.js"></script>', 'typer.js runs after script.js, which reads it', DEFER),
    ('WB1', 'tools/weight.py', 'return len(gzip.compress(data, GZIP_LEVEL, mtime=0)) if path.suffix in TEXT else len(data)', 'return len(data)', 'text is counted as it is on disk, not as it is sent', WEIGHT),
    ('WB2', 'tools/weight.py', 'if lang == "zh-Hant" or not font.stem.endswith(CHINESE_ONLY):', 'if True:', 'the English page is charged for the Chinese font', WEIGHT),
    ('WB3', 'tools/weight.py', 'if lang == "zh-Hant" or not font.stem.endswith(CHINESE_ONLY):', 'if not font.stem.endswith(CHINESE_ONLY):', 'the Chinese page is not charged for its own font', WEIGHT),
    ('WB4', 'tools/weight.py', 'names += FETCHED.findall(text)', 'names += []', 'the data files a script fetches are not counted', WEIGHT),
    ('WB5', 'tools/weight.py', 'in ("stylesheet", "icon")', 'in ("icon",)', 'the stylesheet is not counted', WEIGHT),
    ('WB6', 'tools/weight.py', 'raise FileNotFoundError(f"the page asks for {name}, which is not in {docs}")', 'continue', 'a file the page needs that is missing makes the page look lighter', WEIGHT),
    ('WB7', 'tools/weight.py', 'if r["total"] > r["budget"]:', 'if r["total"] >= r["budget"]:', 'a page exactly at its budget fails', WEIGHT),
    ('WB8', 'tools/weight.py', 'return 1 if (args.check and problems) else 0', 'return 1 if problems else 0', 'the command fails without being asked to', WEIGHT),
    ('WB9', 'tools/weight.py', 'for name in dict.fromkeys(names):', 'for name in names:', 'a file two scripts ask for is counted twice', WEIGHT),
    ('WB10', 'tools/weight.py', 'BUDGET = {"en": 250_000, "zh-Hant": 550_000}', 'BUDGET = {"en": 25_000_000, "zh-Hant": 550_000}', "the English budget is loosened without the website's answer changing", WEIGHT),
    ('WB11', 'tools/weight.py', 'BUDGET = {"en": 250_000, "zh-Hant": 550_000}', 'BUDGET = {"en": 150_000, "zh-Hant": 550_000}', 'the English budget is tightened below what the page weighs', WEIGHT),
    ('WB12', 'docs/data/faq.json', '250 KB or the Chinese one passes 550 KB', '200 KB or the Chinese one passes 550 KB', 'the English answer quotes a different budget than the build enforces', WEIGHT),
    ('WB13', 'docs/data/faq.json', '英文頁超過 250 KB、或中文頁超過 550 KB', '英文頁超過 250 KB、或中文頁超過 500 KB', 'the Chinese answer quotes a different budget than the build enforces', WEIGHT),
    ('WB14', 'docs/data/faq.json', 'is another 270 KB or so.', 'is another 70 KB or so.', 'the answer undersells the Chinese font', WEIGHT),
    ('GL1', 'README.md', '(`ldd --version`)', '(`uname -r`)', 'the English README loses its glibc warning while it still links v0.1.2', GLIBC),
    ('GL2', 'README.zh-Hant.md', '（`ldd --version`）', '（`uname -r`）', 'the Chinese README loses its glibc warning while it still links v0.1.2', GLIBC),
    ('GL3', 'docs/index.html', 'Check yours with <code>ldd --version</code>', 'Check yours with <code>uname -r</code>', "the website's Linux panel loses the warning", GLIBC),
    ('GL4', 'docs/data/channels.json', 'needs glibc 2.38 to 2.42 and does not run', 'needs a recent glibc and does not run', "the .deb channel's note loses the numbers", GLIBC),
    ('GL5', 'README.md', 'releases/download/v0.1.2/', 'releases/download/v0.2.0/', 'the install section moves to a new release and the warning stays behind', GLIBC),
    ('GL6', 'README.md', 'and was not tried.', 'and was tried.', 'the warning claims Ubuntu 22.04 was run', GLIBC),
    ('GF1', 'tools/glibc_floor.py', 'return max(found) if found else None', 'return found[-1] if found else None', 'the last version named is taken for the newest', GLIBCF),
    ('GF2', 'tools/glibc_floor.py', 'return max(found) if found else None', 'return max(found, key=str) if found else None', 'versions are compared as text: 2.9 looks newer than 2.35', GLIBCF),
    ('GF3', 'tools/glibc_floor.py', 'rb"GLIBC_(\\d+)\\.(\\d+)(?:\\.(\\d+))?(?![\\w.])"', 'rb"GLIBC\\w*_(\\d+)\\.(\\d+)(?:\\.(\\d+))?(?![\\w.])"', "the C++ library's GLIBCXX numbers are read as glibc's", GLIBCF),
    ('GF4', 'tools/glibc_floor.py', 'if data.rfind(PYINSTALLER_MAGIC) < 0:', 'if True:', 'the files inside a PyInstaller archive are never read', GLIBCF),
    ('GF5', 'tools/glibc_floor.py', 'raise Unreadable(f"{path.name} is a PyInstaller archive and PyInstaller is not installed here, so its libraries cannot be read") from e', 'return', 'an archive that cannot be opened for lack of PyInstaller passes', GLIBCF),
    ('GF6', 'tools/glibc_floor.py', 'if args.max is not None and top > args.max:', 'if args.max is not None and top >= args.max:', 'a program that needs exactly the allowed glibc fails', GLIBCF),
    ('GF7', 'tools/glibc_floor.py', '    if not found:\n', '    if False:\n', 'a file with no glibc names at all is neither passed nor refused', GLIBCF),
    ('GF8', 'tools/glibc_floor.py', 'FLOOR = (2, 35)', 'FLOOR = (2, 39)', "the floor is Ubuntu 24.04's glibc", GLIBCF),
    ('GF9', 'tools/glibc_floor.py', 'path.rglob("*")', 'path.glob("*")', 'files in sub-folders of a folder build are not read', GLIBCF),
    ('GF10', 'tools/glibc_floor.py', '    except Exception as e:\n        raise Unreadable(f"{path.name}: cannot open the PyInstaller archive: {e}") from e\n', '    except Exception:\n        return\n', 'an archive that is not one passes quietly', GLIBCF),
    ('GF11', 'tools/ci_plan.py', '"linux": ("ubuntu-22.04", "linux-x64", ""),', '"linux": ("ubuntu-latest", "linux-x64", ""),', 'the Linux program is built on whatever ubuntu-latest is this month', GLIBCF),
    ('GF12', 'packaging/deb/control', 'Depends: libc6 (>= 2.35)', 'Depends: libc6 (>= 2.34)', 'the package promises an older glibc than the program is checked against', GLIBCF),
    ('GF13', 'packaging/deb/control', 'single executable that carries its own Python', 'single statically-linked binary that carries its own Python', 'the package calls a frozen program static again', GLIBCF),
    ('DV1', 'tools/ci_plan.py', 'f"{found[\'base\']}~{found[\'kind\']}.{found[\'n\']}"', 'f"{found[\'base\']}-{found[\'kind\']}.{found[\'n\']}"', 'a pre-release .deb gets a hyphen, so it sorts after the release it leads to', ["tests/test_release_tag.py"]),
    ('DV2', 'tools/ci_plan.py', 'f"{found[\'base\']}~{found[\'kind\']}.{found[\'n\']}"', 'f"{found[\'base\']}+{found[\'kind\']}.{found[\'n\']}"', 'a pre-release .deb gets a plus, which also sorts after the release', ["tests/test_release_tag.py"]),
    ('DV3', 'tools/ci_plan.py', 'f"{found[\'base\']}~{found[\'kind\']}.{found[\'n\']}"', 'f"{found[\'base\']}~{found[\'kind\']}"', 'beta 1 and beta 2 get the same package version', ["tests/test_release_tag.py"]),
    ('DV4', 'tools/ci_plan.py', 'return found["base"] if not found["kind"] else', 'return found["base"] if found["kind"] else', 'a final release gets a tilde and a pre-release does not', ["tests/test_release_tag.py"]),
    ('DV5', 'tools/ci_plan.py', '    found = RELEASE_TAG.fullmatch(tag)\n    if not found:\n        raise SystemExit(f"{tag!r} is not a release tag: write v1.2.3, or v1.2.3-rc.1 (also -beta.1, -alpha.1) for a pre-release.")\n    return found["base"]', '    found = RELEASE_TAG.fullmatch(tag)\n    if False:\n        raise SystemExit(f"{tag!r} is not a release tag: write v1.2.3, or v1.2.3-rc.1 (also -beta.1, -alpha.1) for a pre-release.")\n    return found["base"]', 'a name that is not a release tag crashes instead of being refused', ["tests/test_release_tag.py"]),
    ('DV6', 'tools/ci_plan.py', 'if argv[:1] == ["--deb-version"]:', 'if argv[:1] == ["--debversion"]:', "the release job's command is gone", ["tests/test_release_tag.py"]),
    ('DV7', 'tools/ci_plan.py', 'if argv[:1] in (["--help"], ["-h"]):', 'if argv[:1] in (["--hlp"], ["-h"]):', 'asking for help runs the planner instead', ["tests/test_release_tag.py"]),
    ('SV1', 'docs/sim.js', 'return !p[2] && !!q[2];', 'return false;', "a release is never newer than its own beta, so a screen made from a beta stays quiet when the release arrives", SITEVER),
    ('SV2', 'docs/sim.js', 'return !p[2] && !!q[2];', 'return !!p[2] && !q[2];', 'a beta counts as newer than the release it leads to', SITEVER),
    ('SV3', 'docs/sim.js', 'var PRE = { a: 0, b: 1, rc: 2 };', 'var PRE = { a: 0, b: 2, rc: 1 };', 'a release candidate is older than a beta', SITEVER),
    ('SV4', 'docs/sim.js', 'return Number(p[3]) > Number(q[3]);', 'return p[3] > q[3];', 'beta 10 is older than beta 9 (compared as text)', SITEVER),
    ('SV5', 'docs/sim.js', r'(?:(a|b|rc)(\d+))?$/;', r'(?:(a|b|rc)(\d+))?/;', 'a version with trailing nonsense ("0.2.0dev1") is read as if it were plain', SITEVER),
    ('SV6', 'docs/sim.js', 'return PRE[p[2]] > PRE[q[2]];', 'return PRE[p[2]] < PRE[q[2]];', 'alpha is newer than beta', SITEVER),
    ('CL1', 'docs/script.js', 'note.style.setProperty("--aim", left.toFixed(1) + "px");', 'note.style.marginLeft = left.toFixed(1) + "px";', 'a note is aimed with a margin again: every re-aim is a layout shift', SHIFT),
    ('CL2', 'docs/script.js', 'if (arrow) arrow.style.setProperty("--aim", (x - left - tip).toFixed(1) + "px");', 'if (arrow) arrow.style.marginLeft = (x - left - tip).toFixed(1) + "px";', 'an arrow is aimed with a margin again', SHIFT),
    ('CL9', 'docs/style.css', '.slip-url .arrow { translate: var(--aim, 0px) 0; }', '.slip-url .arrow { translate: 0 0; }', 'the stylesheet ignores the amount the script set for an arrow, so the script aims and nothing moves', AIMED),
    ('CL10', 'docs/style.css', '.slip-url .note { width: min(27ch, 100%); translate: var(--aim, 0px) 0; }', '.slip-url .note { width: min(27ch, 100%); translate: 0 0; }', 'the stylesheet ignores the amount the script set for a note', AIMED),
    ('CL3', 'docs/style.css', '.slip-url .note { width: min(27ch, 100%); translate: var(--aim, 0px) 0; }', '.slip-url .note { width: min(27ch, 100%); }', 'the stylesheet no longer turns the aim of a note into a translate: notes stay where they were', SHIFT),
    ('CL4', 'docs/style.css', '.slip-url .arrow { translate: var(--aim, 0px) 0; }\n', '', 'the stylesheet no longer turns the aim of an arrow into a translate', SHIFT),
    ('CL5', 'docs/index.html', '<link rel="preload" href="fonts/schibsted-grotesk-latin.woff2" as="font" type="font/woff2" crossorigin>\n', '', 'the body font is no longer preloaded: it arrives after the first paint and re-wraps the text', SHIFT),
    ('CL6', 'docs/index.html', '<link rel="preload" href="fonts/nanum-pen-script-latin.woff2" as="font" type="font/woff2" crossorigin>\n', '', 'the handwriting font is no longer preloaded: the notes re-wrap when it arrives', SHIFT),
    ('CL7', 'docs/index.html', '<link rel="preload" href="fonts/martian-mono-latin.woff2" as="font" type="font/woff2" crossorigin>', '<link rel="preload" href="fonts/martian-mono-latin.woff2" as="font" type="font/woff2">', 'a font preloaded without crossorigin is fetched twice', SHIFT),
    ('CL8', 'docs/index.html', 'href="fonts/schibsted-grotesk-latin.woff2" as="font"', 'href="fonts/schibsted-grotesk-latin.woff" as="font"', 'a preload for a file that does not exist', SHIFT),
    ('RL1', 'docs/index.html', '<div class="shot is-on" role="tabpanel" id="shot-list"', '<figure class="shot is-on" role="tabpanel" id="shot-list"', 'a screenshot panel is a figure with a role it may not have: the accessibility tree is malformed', ROLES),
    ('RL2', 'docs/index.html', '<button type="button" class="tab" role="tab" id="tab-new"', '<button type="button" class="tab" role="tabpanel" id="tab-new"', 'a button is given the role of a tab panel', ROLES),
    ('RL3', 'docs/index.html', 'role="tabpanel" id="shot-settings" aria-labelledby="tab-settings"', 'role="tabpanel" id="shot-settings" aria-labelledby="tab-nowhere"', 'a tab panel is labelled by a tab that does not exist', ROLES),
    ('FQ1', 'docs/data/faq.json', 'Read the comparison as a size, not a ranking', 'Read the comparison as a ranking', 'a hedge about what the comparison is is dropped from the English answer', WEIGHT),
    ('FQ2', 'docs/data/faq.json', 'does a different job again (it is a code browser, with a file list and a history)', 'is the closest thing to a like-for-like, and says the same few sentences about this project', "the answer calls the project's GitHub page a like-for-like again, and says it holds the same sentences", WEIGHT),
    ('FQ3', 'docs/data/faq.json', '請當成「大小」來看，不是排名', '請當成「排名」來看，不是大小', 'the Chinese answer tells readers to take the comparison as a ranking', WEIGHT),
    ('FQ4', 'docs/data/faq.json', 'is about a twelfth of the median phone home page', 'is about a fortieth of the median phone home page', 'the ratio to the median home page is wrong', WEIGHT),
    ('FQ5', 'docs/data/faq.json', 'about 220 KB over the wire, in 14 requests', 'about 220 KB over the wire, in 4 requests', 'the request count is wrong', WEIGHT),
    ('FQ6', 'docs/data/faq.json', '(HTTP Archive, crawl of July 2025, bytes transferred)', '(HTTP Archive, bytes transferred)', 'the answer does not say which crawl the median comes from', WEIGHT),
    ('FQ7', 'docs/data/faq.json', 'came in at 589 KB or less', 'came in at 59 KB or less', 'the 10th percentile of home pages is misquoted', WEIGHT),
    ('FQ8', 'docs/data/faq.json', '我們的則是單一頁面的單次測試，不是訪客的實測', '我們的則是訪客的實測', 'the Chinese answer forgets that its own numbers are single runs', WEIGHT),
    ('BT1', 'README.md', 'download/v0.2.0-beta.3/zinc_link-0.2.0b3-py3-none-any.whl\nzinc --version', 'download/v0.2.0-beta.4/zinc_link-0.2.0b3-py3-none-any.whl\nzinc --version', "the README sends people to the fourth beta's address while the version is the third", BETA),
    ('BT2', 'README.zh-Hant.md', 'download/v0.2.0-beta.3/zinc_link-0.2.0b3-py3-none-any.whl\nzinc --version', 'download/v0.2.0-beta.4/zinc_link-0.2.0b3-py3-none-any.whl\nzinc --version', "the Chinese README sends people to the fourth beta's address while the version is the third", BETA),
    ('BT3', 'docs/data/faq.json', 'zinc_link-0.2.0b3-py3-none-any.whl`, or take a program', 'zinc_link-0.2.0-py3-none-any.whl`, or take a program', 'the FAQ answer names the wheel of the release, which does not exist yet', BETA),
    ('BT4', 'docs/data/faq.json', '（`zinc-windows-x64.exe`、`zinc-macos-arm64`、`zinc-linux-x64`，或 `.deb`）', '（`zinc-windows-x64.exe`、`zinc-linux-x64`，或 `.deb`）', 'the Chinese FAQ answer forgets the Mac program', BETA),
    ('BT5', 'README.md', '(`pip install zinc-link` still gives 0.1.2)', '(`pip install --pre zinc-link` gets it)', 'the README tells people to ask PyPI for a beta that is not on PyPI', BETA),
    ('BT6', 'README.md', 'Leave the `zinc-nuitka-*` files for later: they are experimental.', 'Take the `zinc-nuitka-*` files too: they are fast.', 'the README recommends the Nuitka programs, which no one has run', BETA),
    ('BT7', 'README.zh-Hant.md', '所以需要 glibc 2.35 以上', '所以需要 glibc 2.31 以上', 'the Chinese README promises the Linux program runs on a glibc older than the one it was built on', BETA),
    ('BT8', 'README.md', 'or `zinc_0.2.0-beta.3_amd64.deb` on Debian/Ubuntu', 'or a `.deb` on Debian/Ubuntu', "the README does not say what the beta's .deb is called", BETA),
    ('BT9', 'README.zh-Hant.md', '../../releases/tag/v0.2.0-beta.3', '../../releases/latest', "the Chinese README links the latest release, which is not the beta, instead of the beta's page", BETA),
    ('BT10', 'zinc/__init__.py', '__version__ = "0.2.0b3"', '__version__ = "0.2.0"', 'the version says full release while the documents still hand out a beta', BETA),
    ('MS1', 'docs/sim.js', '    return value === want;', '    return true;', 'any new link ticks every step about what a link is made of', ["tests/test_site_browser.py", "-k", "chapter or celebrated or reduced_motion_finishing"]),
    ('MS2', 'docs/sim.js', 'if ("min" in want) return value >= want.min;', 'if ("min" in want) return true;', 'a blind box with one target counts as one with two', ["tests/test_site_browser.py", "-k", "chapter or celebrated or reduced_motion_finishing"]),
    ('MS3', 'docs/sim.js', 'emit("extended", { revived: revived }); render();', 'emit("extended", { revived: true }); render();', 'adding time to a live link counts as bringing one back', ["tests/test_site_browser.py", "-k", "chapter or celebrated or reduced_motion_finishing"]),
    ('MS4', 'docs/sim.js', 'if (all && !finished) fireworks(', 'if (!finished) fireworks(', 'fireworks at the first key press', ["tests/test_site_browser.py", "-k", "chapter or celebrated or reduced_motion_finishing"]),
    ('MS5', 'docs/sim.js', 'root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches', 'false', 'fireworks for someone who asked for less motion', ["tests/test_site_browser.py", "-k", "chapter or celebrated or reduced_motion_finishing"]),
    ('MS6', 'docs/sim.js', 'badge.classList.add("on");', '', 'finishing a chapter shows no badge', ["tests/test_site_browser.py", "-k", "chapter or celebrated or reduced_motion_finishing"]),
    ('MS7', 'tools/sync_docs.py', 'if not 5 <= len(c["items"]) <= 6:', 'if not c["items"]:', 'a chapter of four steps is published', ["tests/test_site_data.py", "-x"]),
    ('MS8', 'tools/sync_docs.py', 'if x["id"] in seen:', 'if False:', 'two steps share an id, so doing one ticks both', ["tests/test_site_data.py", "-x"]),
    ('MS9', 'docs/sim.js', '        copyInto(name, c.box.querySelector("h4"));', '        name.appendChild(doc.createTextNode(i + 1));', 'the switcher goes back to bare numbers', ["tests/test_site_browser.py", "-k", "celebrated or reduced_motion_finishing or switcher or reward_and_the_hook"]),
    ('MS10', 'docs/sim.js', 'tab.querySelector(".tab-count").textContent = ticked(c) + " / " + c.items.length;', 'tab.querySelector(".tab-count").textContent = "0 / " + c.items.length;', 'the count under a group never moves', ["tests/test_site_browser.py", "-k", "celebrated or reduced_motion_finishing or switcher or reward_and_the_hook"]),
    ('MS11', 'docs/sim.js', 'poem.classList.toggle("on", all)', 'poem.classList.toggle("on", done.length > 0)', 'the poem is given away at the first tick', ["tests/test_site_browser.py", "-k", "celebrated or reduced_motion_finishing or switcher or reward_and_the_hook"]),
    ('MS12', 'docs/sim.js', 'c.box.classList.toggle("won", full);', '', 'a finished group still shows a locked reward', ["tests/test_site_browser.py", "-k", "celebrated or reduced_motion_finishing or switcher or reward_and_the_hook"]),
    ('MS13', 'docs/style.css', '.poem { display: none; ', '.poem { ', 'the poem is on the page from the start', ["tests/test_site_browser.py", "-k", "celebrated or reduced_motion_finishing or switcher or reward_and_the_hook"]),
    ('MS14', 'docs/style.css', '.prize { margin: .5rem 0 0; ', '.prize { display: none; margin: .5rem 0 0; ', 'the reward is hidden until nobody can see why to try', ["tests/test_site_browser.py", "-k", "celebrated or reduced_motion_finishing or switcher or reward_and_the_hook"]),
    ('MS15', 'tools/sync_docs.py', 'c.get("hook", {}), ', '', 'a group without its line is accepted, and the poem loses a verse', ["tests/test_site_data.py", "-x"]),
    ('RH1', 'CONTRIBUTING.md', 'with `platforms` = `all`,', 'with `platforms` = `linux`,', "the rehearsal CONTRIBUTING asks for leaves out macOS and Windows, the machines that failed last time", BETA),
    ('RH2', 'CONTRIBUTING.md', 'Only a green rehearsal gets a tag.', 'A green rehearsal is nice to have.', "the rehearsal is advice, not a condition for the tag", BETA),
    ('RH3', 'CONTRIBUTING.md', 'Rehearse the whole run by hand before the tag exists.', 'Rehearse the whole run by hand after the tag exists.', "the rehearsal moves to the one moment where it cannot help", BETA),
    ('RH4', 'CONTRIBUTING.md', 'fix `main` and\n   use the next number', 'fix `main` and\n   move the tag', "a failed tag run is answered by moving the tag, which the next sentence of the same step forbids", BETA),
    ('RH5', '.github/workflows/ci.yml', 'options: [linux, linux+windows, all]', 'options: [linux, linux+windows]', "the Run workflow button no longer offers every operating system, so the rehearsal CONTRIBUTING describes cannot be done", BETA),
    ('RH6', 'tools/ci_plan.py', '"run_package": release or manual,', '"run_package": release,', "a rehearsal by hand skips the packaging checks a tag run does", BETA),
    ('RH7', 'tools/ci_plan.py', 'pythons = TEST_PYTHONS if tests == "full" else CHEAP_PYTHONS', 'pythons = TEST_PYTHONS if release else CHEAP_PYTHONS', "a rehearsal by hand with tests = full runs only the oldest and newest Python, not the four a tag run does", BETA),
    ('RH8', 'tools/ci_plan.py', 'mutation = truthy(env.get("MUTATION"), False)', 'mutation = False', "ticking mutation on a rehearsal by hand does nothing", BETA),
    ('RH9', 'tools/ci_plan.py', '"run_security": (release or manual) and "security" not in skip,', '"run_security": release and "security" not in skip,', "a rehearsal by hand skips the security jobs a tag run does", BETA),
    ('SP1', 'SECURITY.md', 'or go straight to <https://github.com/zien0709/zinc/security/advisories/new>', 'or go straight to <https://github.com/zien0709/zinc/issues/new>', 'the English policy sends reporters to the public issue list', SECURITY),
    ('SP2', 'SECURITY.md', '或直接前往 <https://github.com/zien0709/zinc/security/advisories/new>', '或直接前往 <https://github.com/zien0709/zinc/issues/new>', 'the Chinese policy sends reporters to the public issue list', SECURITY),
    ('SP3', 'SECURITY.md', 'There is no security email address on purpose: one place to look is easier to keep up with than two.', 'Write to someone@example.org.', 'an email address appears as a second door', SECURITY),
    ('SP4', 'SECURITY.md', '**7 天**', '**14 天**', 'the Chinese reply time is not the English one', SECURITY),
    ('SP5', 'SECURITY.md', '**90 days**', '**30 days**', 'the English fix time is not the Chinese one', SECURITY),
    ('SP6', 'SECURITY.md', 'If the button is missing, open a public issue that says only "I would like to report a security problem", with no details, and the maintainer will open a private advisory and invite you to it.', 'If the button is missing, write to us.', 'no way to report when the private button is missing', SECURITY),
    ('SP7', 'README.md', 'as [SECURITY.md](SECURITY.md) describes', 'as the policy describes', 'the English README stops linking to the policy', SECURITY),
    ('SP8', 'README.zh-Hant.md', '請照 [SECURITY.md](SECURITY.md) 私下回報', '請私下回報', 'the Chinese README stops linking to the policy', SECURITY),
    ('SP9', 'CONTRIBUTING.md', '[SECURITY.md](SECURITY.md) says how to report it privately', 'the policy says how to report it privately', 'CONTRIBUTING stops linking to the policy', SECURITY),
    ('SP10', 'SECURITY.md', 'There is no bug bounty.', 'There is a bug bounty.', 'the policy promises money the project does not have', SECURITY),
    ('SP11', 'tools/mutate.py', "\"SECURITY.md\", \"TEACHING.md\", \"LICENSE\")", "\"TEACHING.md\", \"LICENSE\")", 'SECURITY.md is missing from every mutant copy, so this file fails in its setup and every mutant looks killed', SECURITY),
    ('SP12', 'README.md', '## How it stays safe', '## How it stays secure', 'the README section the policy names for the guarantees is renamed', SECURITY),
    ('SP13', 'SECURITY.md', '## 支援哪些版本', '', 'the Chinese half loses a section', SECURITY),
    ('SP14', 'SECURITY.md', '# 安全政策（繁體中文）', '# 安全政策', 'the policy has no Chinese half', SECURITY),
    ('TE1', 'tools/sync_docs.py', '            if o["per_link"]:\n                bits.append("per link")', '            if False:\n                bits.append("per link")', 'a setting that can be overridden for one link is no longer marked', TEACH),
    ('TE2', 'tools/sync_docs.py', 'said = TEACH_NOT_ON_THE_REAL_SCREEN.sub("", project["tui_help"][k["action"]]["en"])', 'said = project["tui_help"][k["action"]]["en"]', 'a remark about the website demo screen is taught as if it were the real one', TEACH),
    ('TE3', 'tools/sync_docs.py', 'if TEACHING_SKIPS_FAQ in i["a"]["en"]:', 'if False:', 'the answer that needs the website star counter is written into the file', TEACH),
    ('TE4', 'tools/sync_docs.py', ' **A secret: never ask a person to paste it into a chat.**', '', 'an API key setting loses the warning not to ask for it', TEACH),
    ('TE5', 'tools/sync_docs.py', 'def md_teach_limits(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:\n    return md_limits_agents(project, ctx, lang)', 'def md_teach_limits(project: dict[str, Any], ctx: dict[str, Any], lang: str) -> str:\n    return ""', 'the list of what zinc cannot do is empty', TEACH),
    ('TE6', 'tools/sync_docs.py', '("tui-version", "settings", "tests", "mutants"), tuple(TEACH_BLOCKS)),', '("tui-version", "settings", "tests", "mutants"), tuple(TEACH_BLOCKS)[:-1]),', 'the last generated list is no longer filled in', TEACH),
    ('TE7', 'TEACHING.md', '- `door` lets the visitor pick a door.', '- door lets the visitor pick a door.', 'a game mode is no longer explained', TEACH),
    ('TE8', 'TEACHING.md', 'Press `n`. A form titled', 'Press `a`. A form titled', 'the walkthrough names a key the screen does not have', TEACH),
    ('TE9', 'TEACHING.md', 'Press Enter, or the button 「建立」.', 'Press Enter, or the button 「新建」.', 'the walkthrough quotes a word the screen never says', TEACH),
    ('TE10', 'TEACHING.md', 'A visitor is never forwarded by itself', 'A visitor is sometimes forwarded by itself', 'a settled decision is repeated wrongly', TEACH),
    ('TE11', 'TEACHING.md', '| `hides-nothing` |', '| `hides-everything` |', 'the table of questions names a limit that does not exist', TEACH),
    ('TE12', 'README.md', 'https://raw.githubusercontent.com/zien0709/zinc/main/TEACHING.md', 'https://raw.githubusercontent.com/zien0709/zinc/main/TEACH.md', 'the README sends people to a file that is not there', TEACH),
    ('TE13', 'TEACHING.md', 'the limit `config-yaml-blocks-quick-tunnels`', 'the limit `config-yaml-is-fine`', 'the walkthrough cites a limit that does not exist', TEACH),
    ('TE14', 'tools/mutate.py', "\"TEACHING.md\", \"LICENSE\")\n", "\"LICENSE\")\n", 'TEACHING.md is missing from every mutant copy', TEACH),
    ('WF23', '.github/workflows/ci.yml', 'python tools/glibc_floor.py "$target" --floor\n', 'python tools/glibc_floor.py "$target"\n', 'the glibc check runs without a ceiling and cannot fail', WFT),
    ('WF24', '.github/workflows/ci.yml', "matrix.tool == 'pyinstaller' && contains(matrix.name, 'linux-x64')", "contains(matrix.name, 'linux-x64')", 'the check also runs on Nuitka archives it cannot read, and would pass them', WFT),
    ('WF25', '.github/workflows/ci.yml', 'python tools/glibc_floor.py "$target" --floor\n', 'python tools/glibc_floor.py "$target" --floor || true\n', 'a program that needs too much glibc does not fail the job', WFT),
    ('WF26', '.github/workflows/ci.yml', '          case "$NAME" in *.zip) target="$(dirname "$EXE")" ;; esac\n', '', 'a folder build is checked by its launcher alone, not by the libraries beside it', WFT),
    ('WF27', '.github/workflows/ci.yml', 'build-deb.sh bundle/zinc-linux-x64 "$DEB_VERSION" amd64', 'build-deb.sh bundle/zinc-linux-x64 "$VERSION" amd64', 'the pre-release package gets the hyphen version again', WFT),
    ('WF28', '.github/workflows/ci.yml', '"release/zinc_${VERSION}_amd64.deb"', '"release/zinc_${DEB_VERSION}_amd64.deb"', 'the package file name carries a tilde that GitHub may rewrite', WFT),
    ("WF29", ".github/workflows/ci.yml", "name: release-bundle\n          path: release/", "name: release-bundle\n          path: release/\n          overwrite: false", "a rerun adds a second release-bundle and the release job may take the old one", WFT),
    ("WF30", ".github/workflows/ci.yml", "          python -m playwright install --with-deps chromium\n", "", "the mutation job has no browser, so the browser tests check nothing", WFT),
    ('NT1', "tools/release_notes.py", 'changes_from = stable if is_stable(mine) else older', 'changes_from = older', 'a stable release lists only what is new since the last beta', RNOTES),
    ('NT2', "tools/release_notes.py", 'max(stable, key=stable.get, default=""))', 'max(older, key=older.get, default=""))', 'defaults are compared with a beta nobody installed', RNOTES),
    ('NT3', "tools/release_notes.py", 'if k < mine}', 'if k <= mine}', 'a tag run compares the release with itself', RNOTES),
    ('NT4', "tools/release_notes.py", 'if k <= mine and t not in here}', 'if k <= mine}', 'a rehearsal on a tagged commit shows an empty page', RNOTES),
    ('NT5', "tools/release_notes.py", 'if record.get("impact") == "security":', 'if False:', 'a security fix is not pinned first', RNOTES),
    ('NT6', "tools/release_notes.py", 'or any(c["breaking"] for c in commits):', 'or False:', 'a feat! commit does not pin its change', RNOTES),
    ('NT7', "tools/release_notes.py", 'or c["sha"] in footers}', 'or False}', 'a BREAKING CHANGE footer is not seen', RNOTES),
    ('NT8', "tools/release_notes.py", 're.compile(r"^BREAKING[ -]CHANGE: ", re.M)', 're.compile(r"BREAKING[ -]CHANGE: ", re.M)', 'a sentence that only mentions the footer counts as one', RNOTES),
    ('NT9', "tools/release_notes.py", 'i["follow_up"], -i["claims"]', 'i["follow_up"], i["claims"]', 'the smallest change goes first', RNOTES),
    ('NT10', "tools/release_notes.py", 'RULE_AT[i["rule"]], i["follow_up"], ', 'RULE_AT[i["rule"]], ', 'a follow-up outranks a new change', RNOTES),
    ('NT11', "tools/release_notes.py", 'if commits and all(c["scope"] in trace.INTERNAL_SCOPES for c in commits):', 'if commits and any(c["scope"] in trace.INTERNAL_SCOPES for c in commits):', 'one test commit folds a feature away', RNOTES),
    ('NT12', "tools/release_notes.py", 'if not new and not commits:', 'if False:', 'every old record is listed again in every release', RNOTES),
    ('NT13', "tools/release_notes.py", '.strip() != "false":', '.strip() == "never":', 'a shallow checkout gives short notes without a word', RNOTES),
    ('NT14', "tools/release_notes.py", 'for k in new if k not in old]', 'for k in new if False]', "a new setting's default is not listed", RNOTES),
    ('NT15', "tools/release_notes.py", 'for k in old if k not in new]', 'for k in old if False]', 'a removed setting is not listed', RNOTES),
    ('NT16', "tools/release_notes.py", '.replace("<", "&lt;")', '', 'text from a commit can open an HTML tag', RNOTES),
    ('NT17', "tools/release_notes.py", '.replace("@", "@\\u200b")', '', 'a package name in a commit notifies a stranger', RNOTES),
    ('NT18', "tools/release_notes.py", 'paired = len(parts) % 2 == 1', 'paired = True', 'one stray backtick switches the escaping off', RNOTES),
    ('NT19', "tools/release_notes.py", ' or not sha.startswith(str(summary.get("commit") or "?"))', '', "the results of another commit are reported as this one's", RNOTES),
    ('NT20', "tools/release_notes.py", 'if a.get("verdict") != "ok"]', 'if a.get("verdict") == "bad"]', 'a skipped check is reported as fine', RNOTES),
    ('NT21', "tools/release_notes.py", 'out.append(f"- {safe(limit)} (`{item[\'id\']}`)")', 'pass', 'what a change did not verify is left out', RNOTES),
    ('NT22', "tools/release_notes.py", 'if commit["scope"] in trace.INTERNAL_SCOPES and not commit["breaking"]:', 'if False:', 'tooling commits are listed as features', RNOTES),
    ('NT23', "tools/release_notes.py", 'start = max(len(os.path.commonprefix(texts)) - 20, 0) if', 'start = 0 if', 'two long defaults that differ look the same', RNOTES),
    ('NT24', "tools/release_notes.py", 'return out + [f"- {line}" for line in PROJECT_NOT_PROVEN]', 'return out', 'the standing limits of the project are left out', RNOTES),
    ('NT25', "tools/release_notes.py", 'unreadable.append(f.stem)', 'pass', 'a broken record disappears without a word', RNOTES),
    ('NT26', "tools/release_notes.py", 'print(f"release_notes: {e}", file=sys.stderr)\n        return 2', 'print(f"release_notes: {e}", file=sys.stderr)\n        return 0', 'a failure looks like success', RNOTES),
    ('WF31', ".github/workflows/ci.yml", '          fetch-depth: 0          # the release notes compare with earlier tags\n', '', 'the release notes are drafted from a checkout without history', WFT),
    ('WF32', ".github/workflows/ci.yml", '            echo "**The release notes were not generated.** The log of this step says why." >> "$GITHUB_STEP_SUMMARY"\n', '            true\n', 'a failed generator says nothing', WFT),
    ('WF33', ".github/workflows/ci.yml", '--out notes/RELEASE_NOTES.md; then', '--out release/RELEASE_NOTES.md; then', 'the draft notes are attached to the draft release', WFT),
    ("MU4", "tools/mutate.py", "\"--deselect\", NOT_A_JUDGE, ", "", "the check of the mutant texts counts as a catch again",
     ["tests/test_tools.py::test_runner_does_not_let_the_check_of_the_mutant_texts_catch_the_mutants"]),
    ("TR46", "tools/trace.py", 'and rec["impact"] not in IMPACTS:', "and False:", "a record may claim any impact it likes", TRACE),
    ("CD1", ".github/workflows/ci.yml", "          (cd release && sha256sum zinc_*_amd64.deb >> SHA256SUMS.txt)\n", "          true\n", "the release's SHA256SUMS.txt does not name the .deb, as in v0.2.0-beta.1", DEBSUM),
    ("CD2", ".github/workflows/ci.yml", ">> SHA256SUMS.txt)", "> SHA256SUMS.txt)", "the .deb's line replaces the whole list, and every other file loses its checksum", DEBSUM),
    ("CD3", ".github/workflows/ci.yml", "          (cd release && sha256sum zinc_*_amd64.deb >> SHA256SUMS.txt)\n", "          (sha256sum release/zinc_*_amd64.deb >> release/SHA256SUMS.txt)\n", "the .deb is listed under release/zinc_...deb, a name that matches no downloaded file", DEBSUM),
    ("CD4", ".github/workflows/ci.yml", "          find bundle -type f -exec cp {} release/ \\;\n          # The .deb was built after SHA256SUMS.txt was written in the report job, so the list does not name it: add it, in the same \"hash  name\" form.\n          (cd release && sha256sum zinc_*_amd64.deb >> SHA256SUMS.txt)\n", "          # The .deb was built after SHA256SUMS.txt was written in the report job, so the list does not name it: add it, in the same \"hash  name\" form.\n          (cd release && sha256sum zinc_*_amd64.deb >> SHA256SUMS.txt)\n          find bundle -type f -exec cp {} release/ \\;\n", "the .deb is added to the list before the bundle is copied over it, so the copy wipes it out", DEBSUM),
    ("CD5", ".github/workflows/ci.yml", "          (cd release && sha256sum zinc_*_amd64.deb >> SHA256SUMS.txt)\n          head -c 120000 release/REPORT.md > notes.md\n          flags=(--draft --title \"zinc $TAG ($OVERALL)\" --notes-file notes.md)\n          if [[ \"$TAG\" == *-* ]]; then flags+=(--prerelease); fi\n          if gh release view \"$TAG\" >/dev/null 2>&1; then\n            gh release edit \"$TAG\" \"${flags[@]}\"\n            gh release upload \"$TAG\" release/* --clobber\n          else\n            gh release create \"$TAG\" --verify-tag \"${flags[@]}\" release/*\n          fi\n", "          head -c 120000 release/REPORT.md > notes.md\n          flags=(--draft --title \"zinc $TAG ($OVERALL)\" --notes-file notes.md)\n          if [[ \"$TAG\" == *-* ]]; then flags+=(--prerelease); fi\n          if gh release view \"$TAG\" >/dev/null 2>&1; then\n            gh release edit \"$TAG\" \"${flags[@]}\"\n            gh release upload \"$TAG\" release/* --clobber\n          else\n            gh release create \"$TAG\" --verify-tag \"${flags[@]}\" release/*\n          fi\n          (cd release && sha256sum zinc_*_amd64.deb >> SHA256SUMS.txt)\n", "the .deb is added to the list after the release was uploaded, so the published list does not have it", DEBSUM),
    ("FT1", "field-test/ft", "return \"https://<words>.trycloudflare.com\" + (\"/<secret>\" if path.strip(\"/\") else path)", "return \"https://<words>.trycloudflare.com\" + path", "a link's secret goes into every saved file", ["tests/test_field_test.py", "-x"]),
    ("FT2", "field-test/ft", "elif got != want:", "elif got == \"\":", "a download that does not match its checksum is called good", ["tests/test_field_test.py", "-x"]),
    ("FT3", "field-test/ft", "got, want = sha256_of(path), sums.get(name)", "got, want = sha256_of(path), sums.get(name, sha256_of(path))", "a file the checksum list does not name is called good", ["tests/test_field_test.py", "-x"]),
    ("FT4", "field-test/ft", "(\"with no secret\", \"/\", {404}, 3)", "(\"with no secret\", \"/\", {404, 200}, 3)", "a link that opens without its secret passes", ["tests/test_field_test.py", "-x"]),
    ("FT5", "field-test/ft", "for i in range(tries):", "for i in range(1):", "a tunnel that is not known yet is asked for only once", ["tests/test_field_test.py", "-x"]),
    ("FT6", "field-test/ft", "data[y * stride:(y + 1) * stride]", "data[y * w * 4:(y + 1) * w * 4]", "the padding at the end of each screen line is read as pixels", ["tests/test_field_test.py", "-x"]),
    ("FT7", "field-test/ft", "GLIBC_(\\d+(?:\\.\\d+)*)\\S* not found", "GLIBX_(\\d+(?:\\.\\d+)*)\\S* not found", "a program that needs a newer glibc is not recognised as that", ["tests/test_field_test.py", "-x"]),
    ("FT8", "field-test/ft", "_append(name, redact(f\"=== +", "_append(name, (f\"=== +", "the recorded screens keep the link's secret", ["tests/test_field_test.py", "-x"]),
    ("FT9", "field-test/ft", "p.name == \"log.txt\" or re.fullmatch(r\"(report|watch)-.+\\.txt|shot-.+\\.png\", p.name)", "p.name == \"log.txt\" or re.fullmatch(r\".+\", p.name)", "the bundle takes the big downloads too", ["tests/test_field_test.py", "-x"]),
    ("FT10", "field-test/ft", "type -a zinc 2>/dev/null", "echo none 2>/dev/null", "the report no longer lists the zinc programs on the PATH", ["tests/test_field_test.py", "-x"]),
    ("FT11", "field-test/ft", "if changes and os.environ.get(\"FT_DRY_RUN\"):", "if changes and False:", "a dry run runs sudo and pipx", ["tests/test_field_test.py", "-x"]),
    ("FT12", "field-test/ft", "text = text.replace(where, \"~\")", "text = text.replace(where, where)", "the home folder is left in what is saved", ["tests/test_field_test.py", "-x"]),
    ("FT13", "field-test/ft", "    home().mkdir(parents=True, exist_ok=True)\n    out = home() / f\"shot-{name}.png\"", "    out = home() / f\"shot-{name}.png\"", "the picture of the screen cannot be saved when the folder does not exist yet", ["tests/test_field_test.py", "-x"]),
    ("FT14", "field-test/ft", "bad += 0 if ok else 1", "bad += 0", "a site that cannot be reached does not count as a problem", ["tests/test_field_test.py", "-x"]),
    ("FT15", "field-test/ft", "(home() / PROGRAM).chmod(0o755)", "(home() / PROGRAM).chmod(0o644)", "the downloaded program cannot be run", ["tests/test_field_test.py", "-x"]),
    ("FT16", "field-test/PLAYBOOK.md", "- Never ask the person to paste an API key, a password, a webhook address or the secret part of a link into the conversation.", "- Ask the person to paste an API key, a password, a webhook address or the secret part of a link into the conversation.", "the playbook tells the leader to ask for secrets", ["tests/test_field_test.py", "-x"]),
    ("FT17", "field-test/PLAYBOOK.md", "A picture of the screen can show a live link and its secret.", "A picture of the screen is safe to share.", "the playbook calls a picture of the screen safe", ["tests/test_field_test.py", "-x"]),
    ("FT18", "field-test/PLAYBOOK.md", "### Step 3 🖥️ T1 and the form's cursor, at the server's own screen", "### Step 3 💻 T1 and the form's cursor, at the server's own screen", "the key presses are moved off the server's keyboard", ["tests/test_field_test.py", "-x"]),
    ("FT19", "tools/mutate.py", "COPIED_DIRS = (\"tools\", \"packaging\", \".github\", \"docs\", \"changes\", \"field-test\", \"guides\")", "COPIED_DIRS = (\"tools\", \"packaging\", \".github\", \"docs\", \"changes\", \"guides\")", "field-test/ is missing from every mutant's copy, so the kit's tests fail in their setup and every mutant looks killed", ["tests/test_field_test.py::test_the_mutation_runner_copies_the_kit"]),
    ("FT20", "field-test/.gitattributes", "ft text eol=lf", "ft text", "a Windows checkout gives the script CRLF line endings and its first line stops naming an interpreter", ["tests/test_field_kit_rules.py::test_the_script_keeps_unix_line_endings_even_when_it_is_checked_out_on_windows"]),
    ("GD1", "guides/ubuntu-22.04-server.en.md", "```bash\nfbterm\n```", "```bash\nfbterm -n \"WenQuanYi Micro Hei\" -s 14\n```", "the English guide names a font that cuts every character off", ["tests/test_guides.py", "-x"]),
    ("GD2", "guides/ubuntu-22.04-server.zh-Hant.md", "sudo usermod -aG video \"$USER\"   #", "sudo usermod -aG audio \"$USER\"   #", "the Chinese guide names the wrong group, so fbterm cannot open the screen", ["tests/test_guides.py", "-x"]),
    ("GD3", "guides/ubuntu-22.04-server.en.md", "| 5 | first link and the `curl` test | **UNVERIFIED**", "| 5 | first link and the `curl` test | **checked**", "the table says the first link has been checked on a real server", ["tests/test_guides.py", "-x"]),
    ("GD4", "guides/ubuntu-22.04-server.zh-Hant.md", "sudo apt install -y fbterm fonts-wqy-microhei", "sudo apt install -y kmscon fonts-wqy-microhei", "the Chinese guide installs the package that does not exist on 22.04", ["tests/test_guides.py", "-x"]),
    ("GD6", "guides/ubuntu-22.04-server.en.md", "You do not need a phone.", "You need a phone.", "the guide asks a person without a phone to take photos", ["tests/test_guides.py", "-x"]),
    ("GD7", "guides/ubuntu-22.04-server.zh-Hant.md", "還沒有人在上面跑過。**", "都已經在上面跑過了。**", "the Chinese header says every part has been run on a real server", ["tests/test_guides.py", "-x"]),
    ("GD8", "guides/ubuntu-22.04-server.en.md", "; **UNVERIFIED: zinc inside fbterm** |", "; zinc inside fbterm works |", "the table says zinc's Chinese screen inside fbterm has been seen", ["tests/test_guides.py", "-x"]),
    ("GD5", "tools/mutate.py", "COPIED_DIRS = (\"tools\", \"packaging\", \".github\", \"docs\", \"changes\", \"field-test\", \"guides\")", "COPIED_DIRS = (\"tools\", \"packaging\", \".github\", \"docs\", \"changes\", \"field-test\")", "guides/ is missing from every mutant's copy, so the guide tests fail in their setup and every mutant looks killed", ["tests/test_guides.py::test_the_mutation_runner_copies_the_guides"]),
    ("FT21", "field-test/PLAYBOOK.md", "work from this file alone: every step you need is here", "work from TEACHING.md alone", "the playbook tells a chat assistant that cannot open the link to rely on a file it may not have", ["tests/test_field_test.py", "-x"]),
    ("FT22", "field-test/ft", "if got == OBSERVED[name]:", "if True:", "a .deb the release does not list passes whatever its hash is", ["tests/test_field_test.py", "-x"]),
    ("FT23", "field-test/PLAYBOOK.md", "no tester has run `./ft fetch` against a published release yet", "a tester has run `./ft fetch` against a published release", "the playbook says a tester has already run the check against a published release, which nobody has", ["tests/test_field_test.py", "-x"]),
    ("FT26", "field-test/PLAYBOOK.md", "step 5 (do not install the `.deb`), and go on with the other steps", "step 5, and go on with the other steps", "the playbook stops telling the tester to leave the .deb alone when it cannot be checked", ["tests/test_field_test.py", "-x"]),
    ("FT27", "field-test/ft", "so it cannot be checked (its sha256 is {got})\")", "so it cannot be checked\")", "a .deb the release does not list fails without the hash the tester is told to copy into the report", ["tests/test_field_test.py", "-x"]),
    ("FT28", "field-test/ft", "OBSERVED = {}", "OBSERVED = {\"zinc_0.2.0-beta.3_amd64.deb\": \"0\" * 64}", "a hash nobody saw is trusted for the .deb", ["tests/test_field_test.py", "-x"]),
    ("FT24", "field-test/ft", "text = re.sub(r\"[\\w.+-]+@(?:[\\w-]+\\.)+[A-Za-z]{2,}\", \"<email>\", text)", "text = re.sub(r\"[\\w.+-]+@(?:[\\w-]+\\.)+[A-Za-z]{2,}\", \"<email>\", text) if False else text", "an email address in a package description is saved and shown", ["tests/test_field_test.py", "-x"]),
    ("FT25", "field-test/ft", "            if text != last:\n                kept += 1", "            if True:\n                kept += 1", "the watcher saves every look at the screen, not only the ones that differ", ["tests/test_field_test.py", "-x"]),
    ("FT29", "tests/test_field_kit_rules.py", "    if shutil.which(\"tmux\") is None:\n        return\n", "", "every test's teardown starts a subprocess to stop tmux even on a machine where shutil.which found none (the macOS CI runner)", ["tests/test_field_kit_rules.py::test_a_machine_without_tmux_is_not_asked_to_stop_a_server"]),
    ("FT30", "tests/test_field_kit_rules.py", "    try:\n        subprocess.run([\"tmux\", \"kill-server\"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, env={**os.environ, \"TMUX_TMPDIR\": sock})\n    except FileNotFoundError:\n        pass\n", "    subprocess.run([\"tmux\", \"kill-server\"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, env={**os.environ, \"TMUX_TMPDIR\": sock})\n", "a test that faked tmux in shutil.which makes teardown fail on a machine without tmux (the two doctor tests on the macOS runner)", ["tests/test_field_kit_rules.py::test_a_test_that_pretends_tmux_is_installed_does_not_fail_teardown_on_a_machine_without_it"]),
    ("FT31", "field-test/ft", "    base, suffix = links[0]\n    suffix = max((s for b, s in links if b == base and s.startswith(suffix)), key=len)", "    base, suffix = links[0]", "a wrapped link in the background pane shadows the full link in the QR dialog", ["tests/test_field_test.py::test_linkcheck_picks_the_longest_link_when_the_first_one_is_wrapped"]),
    ("FT32", "field-test/ft", "asking for the longest one three ways", "asking for the first one three ways", "the output still says it checks the first link instead of the longest one", ["tests/test_field_test.py::test_linkcheck_picks_the_longest_link_when_the_first_one_is_wrapped"]),
]


COPIED_DIRS = ("tools", "packaging", ".github", "docs", "changes", "field-test", "guides")                       # what each mutant's throw-away copy gets besides zinc/ and tests/
COPIED_FILES = ("pyproject.toml", "README.md", "README.zh-Hant.md", "CONTRIBUTING.md", "AGENTS.md", "SECURITY.md", "TEACHING.md", "LICENSE")

WINDOWS_SKIPPED_FILES = ("tests/test_field_test.py",)       # test files that skip themselves whole on Windows (the field-test kit is for a Linux server)
NOT_ON_WINDOWS: dict[str, str] = {                          # mutant id -> why Windows cannot catch it: only a test that is skipped there does (see run_one)
    # Found by running every mutant whose tests sit in a file with a Windows-only skip, with those tests left out (the way Windows runs them).
    "W4": "only test_a_cloudflared_that_ignores_sigterm_is_killed catches it, and that is skipped on Windows (terminate() is already a hard kill there)",
    "J12": "only the smoke tests that start the program in a pseudo-terminal catch it, and those are skipped on Windows (no pty)",
    "J13": "only the smoke tests that start the program in a pseudo-terminal catch it, and those are skipped on Windows (no pty)",
    "J15": "only the live-check test with a shell-script stand-in for cloudflared catches it, and that is skipped on Windows",
    # Round two: the tests that check a POSIX permission bit (test_options, test_reputation, test_tui_settings, the zip's executable bit) skip that line on Windows.
    "F3": "only the three tests that read the key file's permission bits catch it, and Windows has no such bits (they skip that line there)",
    # The real-program fbterm test runs zinc under a stand-in fbterm; it needs /proc and a pseudo-terminal, so Windows skips it.
    "FBL1": "only test_the_real_program_under_an_fbterm_that_says_linux_draws_for_fbterm catches it, and that is skipped on Windows (no /proc, no pty)",
}


def not_run_on_windows(tests) -> bool:
    """True when every test file a mutant is judged by is one that Windows skips whole: running it there could only say "SKIPPED"."""
    paths = [t.split("::")[0] for t in tests if t.startswith("tests/")]
    return bool(paths) and all(p in WINDOWS_SKIPPED_FILES for p in paths)



REMOVE_PAUSE = 1.0           # seconds between two tries to delete a throw-away copy


def remove_tree(path, tries: int = 5, pause: float | None = None, sleep=time.sleep) -> bool:
    """Delete a throw-away copy and say whether it is gone. It never raises: one folder that cannot be deleted must not stop the other
    six hundred mutants. Windows refuses (WinError 32) while anything still has the folder or a file in it open, such as a stand-in
    program a failed test left running, and lets go a moment later, so wait and try again before giving up."""
    pause = REMOVE_PAUSE if pause is None else pause
    for attempt in range(tries):
        try:
            shutil.rmtree(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if attempt + 1 < tries:
                sleep(pause)
    return not Path(path).exists()


def emit(line: str, file=None) -> None:
    """print() that cannot end the run: a console that cannot show a character (cp950 and U+FFFD, which stopped a full Windows run at O2)
    shows a ? in its place."""
    file = file or sys.stdout
    try:
        print(line, file=file, flush=True)
    except UnicodeEncodeError:
        enc = getattr(file, "encoding", None) or "ascii"
        print(line.encode(enc, "replace").decode(enc), file=file, flush=True)


# the reasons a test gives when the tool it needs is missing (read from pytest's -rs lines): a mutant that "survives" such a run was not fully checked
MISSING_TOOL = re.compile(r"^SKIPPED \[\d+\] .*(could not import 'playwright|Chromium is not available|no Chromium|node is not installed)", re.MULTILINE)


# This test only asks whether every mutant's text is still in its file. A mutant has changed that text, so it fails for every mutant there is:
# left in, it "caught" each mutant of a file whose tests it sits among, whether or not anything checked the behaviour. It does not judge.
NOT_A_JUDGE = "tests/test_workflows.py::test_every_mutant_still_matches_exactly_one_place_in_its_file"


def run_one(item) -> tuple[str, str, str]:
    mid, rel, old, new, what, tests = item
    src = (ROOT / rel).read_text(encoding="utf-8")
    if src.count(old) != 1:
        return mid, "BROKEN", f"pattern found {src.count(old)} times in {rel}"
    if sys.platform == "win32" and (mid in NOT_ON_WINDOWS or not_run_on_windows(tests)):
        return mid, "SKIPPED", NOT_ON_WINDOWS.get(mid, "its tests are skipped on Windows")
    work = Path(tempfile.mkdtemp(prefix=f"mut-{mid}-"))
    try:
        shutil.copytree(ROOT / "zinc", work / "zinc", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        for extra in COPIED_DIRS:
            if (ROOT / extra).exists():
                shutil.copytree(ROOT / extra, work / extra, ignore=shutil.ignore_patterns("__pycache__"))
        for extra in COPIED_FILES:
            if (ROOT / extra).exists():
                shutil.copy2(ROOT / extra, work / extra)
        (work / rel).write_text(src.replace(old, new), encoding="utf-8")
        try:
            # The child gets our environment as it is: a mutant is judged exactly the way the suite runs. (Telling it to write UTF-8, to keep a Windows
            # console's code page out of what we read, also switched off the setdefault of that very variable in tests/conftest.py: EN11 survived.)
            # errors="replace" is what keeps a cp950 child from stopping the run; emit() is what keeps the console from doing it.
            r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-rfEs", "-p", "no:cacheprovider", "--deselect", NOT_A_JUDGE, *tests],
                               cwd=work, capture_output=True, text=True, timeout=240, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return mid, "killed", "timeout (a hang counts as caught)"
        out = r.stdout + r.stderr
        unfound = r.returncode == 4 and MISSING_TOOL.search(out)                  # 4 = one test was asked for by name in a module that skips itself
        if (r.returncode in (0, 5) or unfound) and not re.search(r"\b\d+ passed\b", out):   # 5 = pytest collected nothing: a module that skips itself
            if re.search(r"\b\d+ skipped\b", out):                                   # (no browser, no node): nothing was checked
                return mid, "SKIPPED", "its tests need a browser or node, which are not here"
            return mid, "BROKEN", "no test ran: the test list matches nothing"
        if "No module named pytest" in out and not re.search(r"\b\d+ (passed|failed|errors?|skipped)\b", out):   # exit status 1 would read as "killed", and every mutant would be
            return mid, "BROKEN", "this Python cannot import pytest, so nothing was tested"
        if r.returncode == 0:
            if MISSING_TOOL.search(out):              # some of its tests passed and the ones that could have caught it did not run
                return mid, "SKIPPED", "some of its tests need a browser or node, which are not here"
            return mid, "SURVIVED", what
        first = next((ln for ln in out.splitlines() if ln.startswith("FAILED") or ln.startswith("ERROR")), "failed")
        return mid, "killed", first[:110]
    finally:
        if not remove_tree(work):
            emit(f"note: {work} could not be deleted (something still has it open); delete it by hand", file=sys.stderr)


def run_one_safely(item) -> tuple[str, str, str]:
    """run_one, but whatever goes wrong with this one mutant (a full disk, a folder that cannot be copied) is its own BROKEN result:
    pool.map would otherwise raise it in the middle of the run and throw away every result that came after."""
    try:
        return run_one(item)
    except Exception as e:      # noqa: BLE001 - the point is to catch everything this one mutant can do
        return item[0], "BROKEN", f"the runner failed on this one: {type(e).__name__}: {e}"[:200]


USAGE = """usage: python tools/mutate.py [ID ...] [--report FILE] [--list]

Break the code on purpose, one small change at a time, and require the tests to notice each one.
  ID ...         only these mutants (default: all)           --list     show every mutant and the bug it plants
  --report FILE  also write the results as JSON              MUTATE_JOBS=N   run N at a time (default 2)
Exit status 1 if any mutant SURVIVED (an unchecked behaviour) or is BROKEN (its pattern no longer matches the code),
2 for a bad command line (an unknown ID is an error, never a silent "0 of 0 caught")."""


def main(argv: list[str]) -> int:
    import json
    import os
    argv = list(argv)
    if "-h" in argv or "--help" in argv:
        print(USAGE)
        return 0
    report = None
    if "--report" in argv:
        i = argv.index("--report")
        if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
            print("error: --report needs a file name\n" + USAGE, file=sys.stderr)
            return 2
        report = Path(argv[i + 1])
        del argv[i:i + 2]
    if "--list" in argv:
        for mid, rel, _o, _n, what, _t in M:
            print(f"{mid:4} {rel:22} {what}")
        return 0
    want = set(argv)
    unknown = sorted(want - {m[0] for m in M})
    if unknown:
        emit(f"error: unknown mutant id(s): {', '.join(unknown)}  (see --list)", file=sys.stderr)
        return 2
    items = [m for m in M if not want or m[0] in want]
    meta = {m[0]: (m[1], m[4]) for m in M}
    results, bad = [], 0
    jobs = max(1, int(os.environ.get("MUTATE_JOBS", "2")))
    with cf.ThreadPoolExecutor(max_workers=jobs) as pool:
        for mid, status, info in pool.map(run_one_safely, items):
            emit(f"{mid:4} {status:9} {info}")
            results.append({"id": mid, "status": status, "info": info, "file": meta[mid][0], "bug": meta[mid][1]})
            bad += status in ("SURVIVED", "BROKEN")
    skipped = sum(r["status"] == "SKIPPED" for r in results)
    ran = len(items) - skipped
    emit(f"\n{ran - bad}/{ran} mutants caught" + ("" if not bad else f"  ·  {bad} need attention")
         + ("" if not skipped else f"  ·  {skipped} not run here (they need a browser, node or another system)"))
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps({"total": ran, "caught": ran - bad, "needs_attention": bad, "skipped": skipped,
                                      "results": results}, indent=1, ensure_ascii=False), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
