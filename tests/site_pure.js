// Pure helpers of docs/script.js, run with: node tests/site_pure.js   (exit code 1 on the first wrong answer)
"use strict";
const assert = require("node:assert/strict");
const z = require("../docs/script.js");

// ---- pickLang: a stored choice wins; otherwise the first language the browser lists decides; any Chinese means Traditional
assert.equal(z.pickLang("en", ["zh-TW"]), "en");
assert.equal(z.pickLang("zh-Hant", ["en-US"]), "zh-Hant");
assert.equal(z.pickLang("fr", ["zh-TW"]), "zh-Hant", "an unknown stored value is ignored");
assert.equal(z.pickLang(null, ["zh-CN"]), "zh-Hant");
assert.equal(z.pickLang(null, ["ZH"]), "zh-Hant");
assert.equal(z.pickLang(null, ["en-GB", "zh-TW"]), "en");
assert.equal(z.pickLang(null, ["ja", "zh-TW"]), "en", "the FIRST language decides, not any later one");
assert.equal(z.pickLang(null, ["", "zh-TW"]), "zh-Hant", "empty entries are skipped");
assert.equal(z.pickLang(null, []), "en");
assert.equal(z.pickLang(null, undefined), "en");
assert.equal(z.pickLang(undefined, null), "en");
assert.equal(z.pickLang("", ["zh-HK"]), "zh-Hant");
assert.equal(z.pickLang(null, ["azh"]), "en", "only a language that STARTS with zh counts");

// ---- pickTheme
assert.equal(z.pickTheme("dark"), "dark");
assert.equal(z.pickTheme("light"), "light");
assert.equal(z.pickTheme("auto"), "");
assert.equal(z.pickTheme(null), "");
assert.equal(z.pickTheme("Dark"), "");

// ---- detectOS
assert.equal(z.detectOS("MacIntel", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0), "macos");
assert.equal(z.detectOS("macOS", "", 0), "macos");
assert.equal(z.detectOS("Win32", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 0), "windows");
assert.equal(z.detectOS("Windows", "", 0), "windows");
assert.equal(z.detectOS("", "Mozilla/5.0 (Windows NT 10.0)", 0), "windows");
assert.equal(z.detectOS("Linux x86_64", "Mozilla/5.0 (X11; Linux x86_64)", 0), "linux");
assert.equal(z.detectOS("Linux armv81", "Mozilla/5.0 (Linux; Android 14; Pixel 8)", 5), "linux", "phones get the Linux panel");
assert.equal(z.detectOS("iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)", 5), "linux", "an iPhone UA says 'Mac OS X' but is not a Mac");
assert.equal(z.detectOS("MacIntel", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5), "linux", "an iPad posing as a Mac");
assert.equal(z.detectOS("MacIntel", "Mozilla/5.0 (Macintosh)", 1), "macos", "one touch point is a normal Mac");
assert.equal(z.detectOS("", "", 0), "linux");
assert.equal(z.detectOS(undefined, undefined, undefined), "linux");
assert.equal(z.detectOS("darwin-like", "", 0), "linux", "'win' inside another word is not Windows");

// ---- formatBytes
assert.equal(z.formatBytes(0), "0 B");
assert.equal(z.formatBytes(1023), "1023 B");
assert.equal(z.formatBytes(1024), "1.0 KB");
assert.equal(z.formatBytes(1536), "1.5 KB");
assert.equal(z.formatBytes(102400), "100 KB");
assert.equal(z.formatBytes(1048576), "1.0 MB");
assert.equal(z.formatBytes(31400000), "29.9 MB");
assert.equal(z.formatBytes(1048575), "1.0 MB", "rounds up into the next unit instead of '1024 KB'");
assert.equal(z.formatBytes(5 * 1024 ** 3), "5.0 GB");
assert.equal(z.formatBytes(5000 * 1024 ** 3), "5000 GB", "no unit above GB");
assert.equal(z.formatBytes(-1), "");
assert.equal(z.formatBytes(NaN), "");
assert.equal(z.formatBytes(Infinity), "");
assert.equal(z.formatBytes("12"), "");
assert.equal(z.formatBytes(null), "");

// ---- links: only https, nothing sneaky; downloads must be inside this repository
assert.ok(z.isHttpsUrl("https://example.org/a?b=1#c"));
assert.ok(z.isHttpsUrl("https://example.org:8443/x"));
assert.ok(!z.isHttpsUrl("http://example.org/"));
assert.ok(!z.isHttpsUrl("javascript:alert(1)"));
assert.ok(!z.isHttpsUrl("//example.org/"));
assert.ok(!z.isHttpsUrl("https://user@example.org/"));
assert.ok(!z.isHttpsUrl("https://example.org/a b"));
assert.ok(!z.isHttpsUrl("https://example.org/\"onmouseover=1"));
assert.ok(!z.isHttpsUrl("https://example.org/<x>"));
assert.ok(!z.isHttpsUrl("https://example.org/a\\b"));
assert.ok(!z.isHttpsUrl(""));
assert.ok(!z.isHttpsUrl(null));
assert.ok(!z.isHttpsUrl(42));
const base = "https://github.com/zien0709/zinc/";
assert.ok(z.isSafeUrl(base + "releases/download/v1/zinc-linux-x64"));
assert.ok(z.isSafeUrl(base + "releases/tag/v1"));
assert.ok(!z.isSafeUrl("https://github.com/zien0709/zinc-evil/releases/x"), "a prefix of the name is not the repository");
assert.ok(!z.isSafeUrl("https://github.com/zien0709/zinc"), "needs the trailing path");
assert.ok(!z.isSafeUrl("https://github.com.evil.example/zien0709/zinc/x"));
assert.ok(!z.isSafeUrl("https://evil.example/https://github.com/zien0709/zinc/x"));
assert.ok(!z.isSafeUrl("http://github.com/zien0709/zinc/x"));
assert.ok(!z.isSafeUrl(base + "x y"));
for (const sneaky of ["../../evil/x", "./../x", "%2e%2e/%2e%2e/evil/x", "%2E%2e/x", "a/../../../evil", "a/..", "a/../", "a/.%2e/x", "a/%2e./x", "a/..?x=1", "a/..#x"])
  assert.ok(!z.isSafeUrl(base + sneaky), "a dot segment can climb out of the repository: " + sneaky);
for (const fine of ["releases/download/v1/zinc.linux.x64", "releases/download/v1/a..b", "releases/download/v1/..hidden", "releases/download/v1/x.", "releases/download/v1/zinc_0.1.0_amd64.deb"])
  assert.ok(z.isSafeUrl(base + fine), "an ordinary file name with dots is fine: " + fine);
assert.ok(z.isSafeUrl("https://github.com/other/repo/releases/x", "other/repo"));
assert.ok(!z.isSafeUrl(base + "x", "other/repo"));

// ---- checksums and dates
assert.ok(z.validSha("ab".repeat(32)));
assert.ok(!z.validSha("AB".repeat(32)), "lower-case hex only, as sha256sum writes it");
assert.ok(!z.validSha("ab".repeat(31)));
assert.ok(!z.validSha("ab".repeat(33)));
assert.ok(!z.validSha("zz".repeat(32)));
assert.ok(!z.validSha(null));
assert.equal(z.shortDate("2026-11-27T03:00:00Z"), "2026-11-27");
assert.equal(z.shortDate("2026-11-27"), "2026-11-27");
assert.equal(z.shortDate(""), "");
assert.equal(z.shortDate("yesterday"), "");
assert.equal(z.shortDate(null), "");
assert.equal(z.shortDate("x2026-11-27"), "");

// ---- the demo link
const B64 = /^[A-Za-z0-9_-]+$/;
let seq = 0;
const counting = (n) => (seq++ % n);
const s = z.makeSuffix(counting, 12);
assert.equal(s.length, 12);
assert.match(s, B64);
assert.equal(z.makeSuffix(() => 0, 5), "AAAAA", "index 0 is the first character of the alphabet");
assert.equal(z.makeSuffix((n) => n - 1, 3), "___", "the last index is the last character");
assert.equal(z.makeSuffix(() => 26, 2), "aa");
assert.equal(z.makeSuffix(() => 52, 2), "00");
assert.equal(z.makeSuffix(() => 62, 2), "--");
assert.equal(z.makeSuffix(() => 0, 0), "");
let seen = new Set();
for (let i = 0; i < 40; i++) seen.add(z.makeSuffix(() => Math.floor(Math.random() * 64), 12));
assert.ok(seen.size > 35, "random suffixes differ");
// ---- the words (docs/words.js)
const words = require("../docs/words.js");
for (const stuck of [0, 0.5, 0.999999, 1, -1, 7]) {
  const host = words.makeHost(() => stuck);
  assert.equal(host.split("-").length, 4, "four words, and it ends, even from a stuck random source");
  assert.equal(new Set(host.split("-")).size, 4, "never the same word twice");
}
assert.equal(words.makeHost(() => 0), words.WORDS.slice(0, 4).join("-"), "index 0 four times takes the first four, each from what is left");
for (let i = 0; i < 200; i++) {
  const parts = words.makeHost(() => Math.random()).split("-");
  assert.equal(parts.length, 4);
  assert.equal(new Set(parts).size, 4, "no word twice in one host");
  parts.forEach((w) => assert.match(w, /^[a-z]+$/));
}
assert.equal(new Set(words.WORDS).size, words.WORDS.length, "the word list has no duplicates");
assert.equal(words.pick(() => 0.999999, ["a", "b", "c"]), "c");
assert.equal(words.pick(() => 1, ["a", "b", "c"]), "c", "a random source that returns exactly 1 does not fall off the list");
assert.equal(words.pick(() => 0, ["a", "b", "c"]), "a");

// ---- the typewriter (docs/typer.js), on a clock we control
const typer = require("../docs/typer.js");
function fakeClock() {
  let queue = [], now = 0, next = 1;
  return {
    timer: { set: (f, ms) => { queue.push({ f, at: now + ms, id: next }); return next++; }, clear: (id) => { queue = queue.filter((x) => x.id !== id); } },
    run: (ms) => { const end = now + ms; for (;;) { queue.sort((a, b) => a.at - b.at); if (!queue.length || queue[0].at > end) break; const t = queue.shift(); now = t.at; t.f(); } now = end; },
    pending: () => queue.length,
  };
}
{
  const c = fakeClock(), seen = [];
  let done = 0;
  const h = typer.typeInto((t) => seen.push(t), "zinc", { rng: () => 0.5, speed: 50, timer: c.timer, onDone: () => done++ });
  assert.deepEqual(seen, [""], "starts empty, at once");
  c.run(10_000);
  assert.deepEqual(seen, ["", "z", "zi", "zin", "zinc"], "one more character each time");
  assert.equal(done, 1); assert.equal(h.done, true); assert.equal(c.pending(), 0, "nothing left scheduled");
  h.finish(); h.cancel();
  assert.equal(done, 1, "finishing twice does not announce twice");
}
{
  const c = fakeClock(), seen = [];
  let done = 0;
  const h = typer.typeInto((t) => seen.push(t), "hello", { rng: () => 0.5, speed: 50, timer: c.timer, onDone: () => done++ });
  c.run(120);
  const so_far = seen.length;
  assert.ok(so_far > 1 && so_far < 6, "stopped in the middle");
  h.finish();
  assert.equal(seen[seen.length - 1], "hello", "finish jumps to the whole text");
  assert.equal(done, 1); assert.equal(c.pending(), 0, "and leaves no timer running");
  c.run(10_000);
  assert.equal(seen[seen.length - 1], "hello"); assert.equal(done, 1);
}
{
  const c = fakeClock(), seen = [];
  let done = 0;
  const h = typer.typeInto((t) => seen.push(t), "hello", { rng: () => 0.5, speed: 50, timer: c.timer, onDone: () => done++ });
  c.run(120);
  h.cancel();
  const frozen = seen.slice();
  c.run(10_000);
  assert.deepEqual(seen, frozen, "cancel stops where it is and writes nothing more");
  assert.equal(done, 0, "a cancelled typing is not a finished one");
}
{
  let done = 0; const seen = [];
  typer.typeInto((t) => seen.push(t), "", { onDone: () => done++ });
  assert.deepEqual(seen, [""]); assert.equal(done, 1, "empty text is done at once");
}
{
  const d = typer.delays("a b-c.d", () => 0.5, 100);
  assert.equal(d.length, 7);
  assert.equal(d[0], 100, "0.5 is the middle of the wobble: exactly the speed");
  assert.equal(d[2], 150, "after a space people pause");
  assert.equal(d[4], 150, "after a hyphen too");
  assert.equal(d[6], 150, "and after a full stop");
  assert.ok(typer.delays("abc", () => 0, 100).every((x) => x >= 8), "never a zero wait");
  assert.ok(typer.delays("abc", () => 0.999, 100).every((x) => x <= 135), "the wobble stays within a third");
  assert.deepEqual(typer.delays("", Math.random, 50), []);
}
for (let count = 2; count <= 6; count++) for (let cur = -1; cur < count; cur++) {
  const hit = new Set();
  for (let i = 0; i < 400; i++) {
    const n = typer.pickIndex(count, cur, Math.random);
    assert.ok(Number.isInteger(n) && n >= 0 && n < count, `index ${n} in range`);
    assert.notEqual(n, cur, "another one is never the one on screen");
    hit.add(n);
  }
  assert.equal(hit.size, count - (cur >= 0 ? 1 : 0), `every other position can be chosen (count ${count}, now ${cur})`);
}
assert.equal(typer.pickIndex(1, 0, Math.random), 0); assert.equal(typer.pickIndex(0, -1, Math.random), 0);
assert.equal(typer.pickIndex(5, 2, () => 0.9999999), 4); assert.equal(typer.pickIndex(5, 4, () => 0.9999999), 3);

// ---- data/demo.json, as the page checks it before using it
const okText = (en, zh) => ({ en, zh });
const demo = z.validDemo({ hosts: ["quiet-fox-lake-dew", "Bad-Case-Name-Here", "three-word-name", "five-words-are-too-many", "ok-ok-ok-ok", 7, null],
  platforms: [{ name: okText("Threads", "Threads"), line: okText("a", "b") }, { name: okText("x", "y"), line: okText("<b>", "b") }, { name: okText("", "y"), line: okText("a", "b") },
    { name: okText("x", "y") }, null, { name: okText("x", "y"), line: okText("a".repeat(121), "b") }] });
assert.deepEqual(demo.hosts, ["quiet-fox-lake-dew", "ok-ok-ok-ok"], "only exactly four lowercase words");
assert.equal(demo.platforms.length, 1, "only a platform with a name and a line in both languages, without markup, not too long");
assert.equal(z.validDemo(null), null); assert.equal(z.validDemo("x"), null); assert.equal(z.validDemo({}), null); assert.equal(z.validDemo({ hosts: [], platforms: [] }), null);
assert.deepEqual(z.validDemo({ hosts: ["a-b-c-d"] }).platforms, [], "hosts alone are enough");

// ---- install channels for a system
const mk = (id, status, os) => ({ id, status, os });
const list = [mk("apt", "soon", ["linux"]), mk("deb", "available", ["linux"]), mk("winget", "available", ["windows"]),
  mk("brew", "available", ["macos", "linux"]), mk("x", "maybe", ["linux"]), mk("BAD ID", "available", ["linux"]),
  mk("noos", "available", "linux"), null, 7, { status: "available", os: ["linux"] }, mk("a", "available", ["linux"])];
let v = z.visibleChannels(list, "linux");
assert.deepEqual(v.available.map((c) => c.id), ["deb", "brew"]);
assert.deepEqual(v.soon.map((c) => c.id), ["apt"]);
v = z.visibleChannels(list, "windows");
assert.deepEqual(v.available.map((c) => c.id), ["winget"]);
assert.deepEqual(v.soon, []);
v = z.visibleChannels(list, "macos");
assert.deepEqual(v.available.map((c) => c.id), ["brew"]);
assert.deepEqual(z.visibleChannels(undefined, "linux"), { available: [], soon: [] });
assert.deepEqual(z.visibleChannels("nope", "linux"), { available: [], soon: [] });

// ---- which release files to offer for a system
const A = (name, kind, os, experimental) => ({ name, kind, os, experimental: !!experimental });
const assets = [A("zinc-linux-x64", "binary", "linux"), A("zinc_1_amd64.deb", "deb", "linux"), A("zinc-nuitka-linux-x64", "binary", "linux", true),
  A("zinc-windows-x64.exe", "binary", "windows"), A("zinc-linux-x64-folder.zip", "folder", "linux"), A("SHA256SUMS.txt", "checksums", ""),
  A("REPORT.md", "report", ""), A("pkg.whl", "package", ""), A("z.msi", "msi", "windows"), A("z.rpm", "rpm", "linux"), A("s.exe", "installer", "windows"),
  A("sbom", "sbom", ""), null, { kind: "binary" }];
let p = z.pickAssets(assets, "linux");
assert.deepEqual(p.main.map((a) => a.name), ["zinc-linux-x64", "zinc_1_amd64.deb", "zinc-linux-x64-folder.zip", "z.rpm"]);
assert.deepEqual(p.more.map((a) => a.name), ["zinc-nuitka-linux-x64"]);
p = z.pickAssets(assets, "windows");
assert.deepEqual(p.main.map((a) => a.name), ["zinc-windows-x64.exe", "z.msi", "s.exe"]);
assert.deepEqual(p.more, []);
p = z.pickAssets(assets, "macos");
assert.deepEqual(p, { main: [], more: [] });
assert.deepEqual(z.pickAssets(undefined, "linux"), { main: [], more: [] });

// ---- what the release run checked: one sentence per area, built from numbers only
const T = (id, verdict, facts) => z.ciText({ id, verdict, facts });
assert.deepEqual(T("tests", "ok", { runs: 4100, jobs: 14, failed: 0, coverage: 93.44, missing_jobs: 0 }),
  { en: "4100 test runs on 14 system and Python combinations, 0 failed, 93.4% line and branch coverage.",
    zh: "14 組系統與 Python 組合共跑 4100 次測試，失敗 0 次，覆蓋率 93.4%（含分支）。" });
assert.equal(T("tests", "bad", { runs: 1, jobs: 1, failed: 1, coverage: null, missing_jobs: 2 }).en,
  "1 test run on 1 system and Python combination, 1 failed, 2 never reported.");
assert.equal(T("tests", "ok", { runs: 5, jobs: 1, failed: 0, coverage: 0 }).en.includes("0.0% line and branch coverage"), true, "a measured 0% is shown, not hidden");
assert.equal(T("tests", "ok", { runs: 5, jobs: 1, failed: 0, coverage: 100.5 }).en.includes("coverage"), false, "an impossible percentage is left out");
assert.equal(T("tests", "ok", { runs: -1, jobs: 1, failed: 0 }).en, "No details. Read the report.", "a bad number makes the sentence vaguer, not wrong");
assert.equal(T("tests", "ok", { runs: "5", jobs: 1, failed: 0 }).en, "No details. Read the report.");
assert.equal(T("tests", "ok", { runs: 1.5, jobs: 1, failed: 0 }).en, "No details. Read the report.");
assert.equal(T("tests", "ok", { runs: NaN, jobs: 1, failed: 0 }).en, "No details. Read the report.");
assert.equal(T("tests", "ok", { runs: Infinity, jobs: 1, failed: 0 }).en, "No details. Read the report.");
assert.equal(T("tests", "ok", { runs: 2e7, jobs: 1, failed: 0 }).en, "No details. Read the report.");
assert.equal(T("tests", "skip", {}).en, "Not run in this release.");
assert.equal(T("tests", "ok", undefined).en, "No details. Read the report.");
assert.equal(z.ciText(null).en, "No details. Read the report.");
assert.deepEqual(T("package", "ok", { wheel: true, sdist: true, smoke_ok: true }).en, "Wheel and source package built, installed in a clean environment and smoke-tested.");
assert.equal(T("package", "ok", { wheel: true, sdist: true, smoke_ok: false }).en, "No details. Read the report.", "never say 'smoke-tested' unless it was");
assert.equal(T("package", "bad", { wheel: true, sdist: true, smoke_ok: true }).en, "No details. Read the report.", "nor when the verdict is not ok");
assert.deepEqual(T("executables", "warn", { ok: 4, expected: 5, failed: 0, warnings: 1 }),
  { en: "4 of 5 executables built and smoke-tested; 1 experimental did not.", zh: "5 個執行檔中，4 個已建置並通過試跑；1 個實驗性版本沒過。" });
assert.equal(T("executables", "bad", { ok: 0, expected: 1, failed: 1, warnings: 0 }).en, "0 of 1 executable built and smoke-tested; 1 failed.");
assert.deepEqual(T("mutation", "ok", { caught: 177, total: 177, survivors: 0 }),
  { en: "177 of 177 deliberate bugs caught by the tests.", zh: "故意放進去的 177 個錯誤，測試抓到 177 個。" });
assert.equal(T("mutation", "ok", { caught: 1, total: 1 }).en, "1 of 1 deliberate bug caught by the tests.");
assert.deepEqual(T("live", "warn", { passed: 3, failed: 1, skipped: 0 }),
  { en: "3 passed, 1 failed, 0 skipped on a real quick tunnel.", zh: "在真實的快速隧道上，3 項通過、1 項失敗、0 項略過。" });
assert.deepEqual(T("security", "ok", { bandit: { high: 0, medium: 1, low: 2 }, pip_audit: { vulnerable: 0, packages: 21 }, python_floor: "3.10", sbom: true }),
  { en: "bandit: 0 high, 1 medium; 0 of 21 dependencies with known vulnerabilities; runs on Python 3.10 or newer; dependency list (SBOM) attached.",
    zh: "bandit：高風險 0、中風險 1；21 個相依套件中 0 個有已知漏洞；Python 3.10 以上可執行；附相依清單（SBOM）。" });
assert.equal(T("security", "ok", { python_floor: "3.10; rm -rf /" }).en, "No details. Read the report.", "a version that is not a version is not shown");
assert.equal(T("security", "ok", { sbom: "yes" }).en, "No details. Read the report.");
assert.equal(T("security", "skip", {}).en, "Not run in this release.");
assert.equal(T("security", "ok", { bandit: { high: 0, medium: "x" } }).en, "No details. Read the report.");
assert.equal(T("astrology", "ok", { runs: 1, jobs: 1, failed: 0 }).en, "No details. Read the report.");
for (const t of ["tests", "package", "executables", "mutation", "live", "security"])
  for (const v of ["ok", "warn", "bad", "skip"]) {
    const x = T(t, v, {});
    assert.ok(x.en.length > 5 && /[一-鿿]/.test(x.zh) && !/[一-鿿]/.test(x.en), `${t}/${v}`);
  }
assert.deepEqual(z.CI_ORDER, ["tests", "package", "executables", "mutation", "live", "security"]);
for (const id of z.CI_ORDER) assert.ok(z.CI_NAMES[id].en && /[一-鿿]/.test(z.CI_NAMES[id].zh), id);
assert.deepEqual(Object.keys(z.CI_VERDICTS), ["ok", "warn", "bad", "skip"]);
assert.deepEqual(Object.keys(z.CI_OVERALL), ["ready", "warnings", "blocked", "unchecked"]);
for (const o of Object.values(z.CI_OVERALL)) assert.ok(o.en && /[一-鿿]/.test(o.zh));
assert.equal(new Set(Object.values(z.CI_VERDICTS).map((v) => v.mark)).size, 4, "every verdict has its own mark, so colour is never the only signal");
for (const [k, v] of Object.entries(z.CI_VERDICTS)) assert.equal(v.cls, "v-" + k);

console.log("site_pure: all assertions passed");
