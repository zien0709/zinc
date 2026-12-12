/* zinc site: language, theme, copy buttons, install tabs, the demo link, and the release data baked in at deploy time.
   No libraries, nothing loaded from anywhere else. The pure helpers at the top are exported so `node` tests can run them. */
"use strict";
(function (root) {
  var REPO = "zien0709/zinc";
  var STORAGE = { lang: "zinc-lang", theme: "zinc-theme" };
  var B64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  var MAIN_KINDS = { binary: 1, folder: 1, deb: 1, rpm: 1, msi: 1, installer: 1 };

  // ------------------------------------------------------------------ pure helpers
  function pickLang(stored, navLangs) {
    if (stored === "en" || stored === "zh-Hant") return stored;
    var list = navLangs || [];
    for (var i = 0; i < list.length; i++) {
      var l = String(list[i] || "").toLowerCase();
      if (!l) continue;
      return l.indexOf("zh") === 0 ? "zh-Hant" : "en";
    }
    return "en";
  }

  // Other languages come from docs/i18n/<tag>.json (tools/i18n.py makes and checks them). A stored choice that is neither of the two
  // built-in languages is a candidate for one of those files; whether it exists is only known once docs/i18n/index.json has loaded.
  function validTag(tag) { return typeof tag === "string" && /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(tag) && tag !== "en" && tag !== "zh-Hant"; }
  function pickOverlay(stored) { return validTag(stored) ? stored : ""; }
  function i18nBare(html) {                                             // a piece of the page as the translation files know it: no attributes, whitespace squeezed
    return String(html).replace(/<(\/?[A-Za-z][A-Za-z0-9-]*)(?:\s[^>]*)?>/g, "<$1>").replace(/[ \t\r\n\f]+/g, " ").replace(/^ | $/g, "");
  }
  var VOID_TAGS = { area: 1, base: 1, br: 1, col: 1, embed: 1, hr: 1, img: 1, input: 1, link: 1, meta: 1, param: 1, source: 1, track: 1, wbr: 1 };
  var SYNC_OPEN_RE = /^\s*(?:sync|n):([A-Za-z0-9_-]+)\s*$/, SYNC_CLOSE_RE = /^\s*\/(?:sync|n):([A-Za-z0-9_-]+)\s*$/;
  function isFilled(e) { return e.hasAttribute("data-fact") || e.hasAttribute("data-sim"); }          // text that script writes at run time (a count, a version): not part of the wording
  /* What the inside of an element looks like as HTML, written out by hand (the page never parses or serializes markup strings). Two kinds of
     value are not text: a number the build keeps current (<!-- sync:tests -->728<!-- /sync:tests -->) is written {tests}, and an element the script
     fills in is empty. tools/i18n.py does the same to the HTML file. */
  function i18nHtml(node) {
    var out = "", kids = node.childNodes, i = 0;
    while (i < kids.length) {
      var c = kids[i++];
      if (c.nodeType === 3) out += c.data.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\u00a0/g, "&nbsp;");
      else if (c.nodeType === 8) {
        var open = SYNC_OPEN_RE.exec(c.data);
        if (!open) { out += "<!--" + c.data + "-->"; continue; }
        out += "{" + open[1] + "}";
        while (i < kids.length) {
          var d = kids[i++], close = d.nodeType === 8 ? SYNC_CLOSE_RE.exec(d.data) : null;
          if (close && close[1] === open[1]) break;
        }
      } else if (c.nodeType === 1) {
        var name = c.localName;
        out += "<" + name + ">" + (VOID_TAGS[name] ? "" : (isFilled(c) ? "" : i18nHtml(c)) + "</" + name + ">");
      }
    }
    return out;
  }
  function i18nValues(node, into) {                                     // {name} -> the number the build put there
    var kids = node.childNodes, i = 0;
    into = into || {};
    while (i < kids.length) {
      var c = kids[i++];
      if (c.nodeType === 8) {
        var open = SYNC_OPEN_RE.exec(c.data);
        if (!open) continue;
        var text = "";
        while (i < kids.length) {
          var d = kids[i++], close = d.nodeType === 8 ? SYNC_CLOSE_RE.exec(d.data) : null;
          if (close && close[1] === open[1]) break;
          if (d.nodeType !== 8) text += d.textContent;
        }
        into[open[1]] = text;
      } else if (c.nodeType === 1 && !isFilled(c)) i18nValues(c, into);
    }
    return into;
  }
  function i18nKey(bare) {                                              // FNV-1a over the UTF-16 code units; tools/i18n.py key_of() is the same function
    var h = 0x811c9dc5;
    for (var i = 0; i < bare.length; i++) { h ^= bare.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
    return ("00000000" + (h >>> 0).toString(16)).slice(-8);
  }

  var HAS_ATTRS = /<[A-Za-z][^\s\/>]*(?=[\s\/])[\s\/]*[^\s\/>]/;      // a tag with anything after its name: an attribute (on* handlers, hrefs). Translations have none, so one is refused before it is parsed.
  function hasAttrs(text) { return HAS_ATTRS.test(text); }

  function pickTheme(stored) {
    return stored === "light" || stored === "dark" ? stored : "";
  }

  function detectOS(platform, ua, touchPoints) {
    var p = String(platform || "").toLowerCase(), u = String(ua || "").toLowerCase();
    if (/android|iphone|ipad|ipod/.test(u) || (p === "macintel" && touchPoints > 1)) return "linux";
    if (/^win/.test(p) || u.indexOf("windows") >= 0) return "windows";
    if (/^mac/.test(p) || u.indexOf("mac os") >= 0) return "macos";
    return "linux";
  }

  function formatBytes(n) {
    if (typeof n !== "number" || !isFinite(n) || n < 0) return "";
    if (n < 1024) return n + " B";
    var units = ["KB", "MB", "GB"], v = n / 1024, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    var s = v >= 100 ? v.toFixed(0) : v.toFixed(1);
    if (parseFloat(s) >= 1024 && i < units.length - 1) { v /= 1024; i++; s = v.toFixed(1); }
    return s + " " + units[i];
  }

  function isHttpsUrl(u) {
    return typeof u === "string" && /^https:\/\/[a-z0-9.-]+(:\d+)?(\/[^\s<>"'\\]*)?$/i.test(u) && u.indexOf("@") < 0;
  }

  // A link that really points below github.com/<repo>/. A bare prefix test is not enough: a browser resolves
  // github.com/<repo>/../../other/x to another repository, and %2e%2e means the same as "..".
  function isSafeUrl(u, repo) {
    var head = "https://github.com/";
    return isHttpsUrl(u) && u.indexOf(head + (repo || REPO) + "/") === 0 && !/(^|\/)(\.|%2e){1,2}(?=\/|$|\?|#)/i.test(u.slice(head.length));
  }

  function validSha(s) {
    return typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
  }

  function shortDate(iso) {
    var m = /^(\d{4}-\d{2}-\d{2})/.exec(String(iso || ""));
    return m ? m[1] : "";
  }

  function makeSuffix(rand, len) {
    var out = "";
    for (var i = 0; i < len; i++) out += B64URL.charAt(rand(B64URL.length));
    return out;
  }

  /* data/demo.json, checked: only hand-picked four-word names and platforms with a line in both languages survive. null = use nothing. */
  function validDemo(d) {
    if (!d || typeof d !== "object") return null;
    var hosts = (Array.isArray(d.hosts) ? d.hosts : []).filter(function (h) { return typeof h === "string" && /^[a-z]+(-[a-z]+){3}$/.test(h); });
    var text = function (o) { return o && typeof o.en === "string" && typeof o.zh === "string" && o.en && o.zh && !/[<>]/.test(o.en + o.zh) && o.en.length <= 120 && o.zh.length <= 120; };
    var platforms = (Array.isArray(d.platforms) ? d.platforms : []).filter(function (p) { return p && text(p.name) && text(p.line); });
    return hosts.length || platforms.length ? { hosts: hosts, platforms: platforms } : null;
  }

  function visibleChannels(list, os) {
    var out = { available: [], soon: [] };
    (Array.isArray(list) ? list : []).forEach(function (c) {
      if (!c || typeof c.id !== "string" || !/^[a-z0-9-]{2,20}$/.test(c.id)) return;
      if (c.status !== "available" && c.status !== "soon") return;
      if (!Array.isArray(c.os) || c.os.indexOf(os) < 0) return;
      out[c.status].push(c);
    });
    return out;
  }

  function pickAssets(assets, os) {
    var main = [], more = [];
    (Array.isArray(assets) ? assets : []).forEach(function (a) {
      if (!a || !MAIN_KINDS[a.kind] || a.os !== os) return;
      (a.experimental ? more : main).push(a);
    });
    return { main: main, more: more };
  }

  // ------------------------------------------------------------------ what the release run checked (data/site.json "ci")
  function isCount(v) { return typeof v === "number" && isFinite(v) && v >= 0 && v <= 1e7 && Math.floor(v) === v; }
  function pct(v) { return typeof v === "number" && isFinite(v) && v >= 0 && v <= 100 ? (Math.round(v * 10) / 10).toFixed(1) : null; }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  var CI_ORDER = ["tests", "package", "executables", "mutation", "live", "security"];
  var CI_NAMES = {
    tests: { en: "Tests", zh: "測試" }, package: { en: "Python package", zh: "Python 套件" },
    executables: { en: "Executables", zh: "執行檔" }, mutation: { en: "Mutation tests", zh: "突變測試" },
    live: { en: "Real tunnel check", zh: "真實隧道檢查" }, security: { en: "Security scans", zh: "安全掃描" } };
  var CI_VERDICTS = { ok: { en: "passed", zh: "通過", mark: "✓", cls: "v-ok" }, warn: { en: "warnings", zh: "有警告", mark: "!", cls: "v-warn" },
    bad: { en: "failed", zh: "失敗", mark: "✕", cls: "v-bad" }, skip: { en: "not run", zh: "沒跑", mark: "–", cls: "v-skip" } };
  var CI_OVERALL = {
    ready: { en: "Everything this run checks passed.", zh: "這次檢查的項目全部通過。" },
    warnings: { en: "Passed, with warnings worth reading.", zh: "通過了，但有值得看一下的警告。" },
    blocked: { en: "At least one check failed. Read the report before using this version.", zh: "至少有一項檢查失敗。用這個版本之前，請先看報告。" },
    unchecked: { en: "This run did not check anything.", zh: "這次發布沒有檢查任何東西。" } };

  // One sentence (English and Traditional Chinese) for an area, built only from numbers. A missing or odd number means a
  // vaguer sentence, never a wrong one.
  function ciText(a) {
    var f = (a && a.facts) || {}, id = a && a.id, v = a && a.verdict;
    var en, zh, c, parts = { en: [], zh: [] };
    if (id === "tests" && isCount(f.runs) && isCount(f.jobs) && isCount(f.failed)) {
      en = plural(f.runs, "test run", "test runs") + " on " + plural(f.jobs, "system and Python combination", "system and Python combinations") + ", " + f.failed + " failed";
      zh = f.jobs + " 組系統與 Python 組合共跑 " + f.runs + " 次測試，失敗 " + f.failed + " 次";
      if ((c = pct(f.coverage)) !== null) { en += ", " + c + "% line and branch coverage"; zh += "，覆蓋率 " + c + "%（含分支）"; }
      if (isCount(f.missing_jobs) && f.missing_jobs > 0) { en += ", " + f.missing_jobs + " never reported"; zh += "，有 " + f.missing_jobs + " 組沒有回報"; }
      return { en: en + ".", zh: zh + "。" };
    }
    if (id === "package" && v === "ok" && f.wheel === true && f.sdist === true && f.smoke_ok === true)
      return { en: "Wheel and source package built, installed in a clean environment and smoke-tested.", zh: "已建置 wheel 與原始碼套件，在乾淨環境安裝並試跑。" };
    if (id === "executables" && isCount(f.ok) && isCount(f.expected)) {
      en = f.ok + " of " + plural(f.expected, "executable", "executables") + " built and smoke-tested";
      zh = f.expected + " 個執行檔中，" + f.ok + " 個已建置並通過試跑";
      if (isCount(f.warnings) && f.warnings > 0) { en += "; " + f.warnings + " experimental did not"; zh += "；" + f.warnings + " 個實驗性版本沒過"; }
      if (isCount(f.failed) && f.failed > 0) { en += "; " + f.failed + " failed"; zh += "；" + f.failed + " 個失敗"; }
      return { en: en + ".", zh: zh + "。" };
    }
    if (id === "mutation" && isCount(f.caught) && isCount(f.total))
      return { en: f.caught + " of " + plural(f.total, "deliberate bug", "deliberate bugs") + " caught by the tests.", zh: "故意放進去的 " + f.total + " 個錯誤，測試抓到 " + f.caught + " 個。" };
    if (id === "live" && isCount(f.passed) && isCount(f.failed) && isCount(f.skipped))
      return { en: f.passed + " passed, " + f.failed + " failed, " + f.skipped + " skipped on a real quick tunnel.", zh: "在真實的快速隧道上，" + f.passed + " 項通過、" + f.failed + " 項失敗、" + f.skipped + " 項略過。" };
    if (id === "security") {
      var b = f.bandit, pa = f.pip_audit, pf = f.pip_audit_floor;
      if (b && isCount(b.high) && isCount(b.medium)) { parts.en.push("bandit: " + b.high + " high, " + b.medium + " medium"); parts.zh.push("bandit：高風險 " + b.high + "、中風險 " + b.medium); }
      if (pa && isCount(pa.vulnerable) && isCount(pa.packages)) { parts.en.push(pa.vulnerable + " of " + plural(pa.packages, "dependency", "dependencies") + " with known vulnerabilities"); parts.zh.push(pa.packages + " 個相依套件中 " + pa.vulnerable + " 個有已知漏洞"); }
      if (pf && isCount(pf.vulnerable) && isCount(pf.packages)) { parts.en.push(pf.vulnerable + " in the oldest allowed versions"); parts.zh.push("最舊允許版本中 " + pf.vulnerable + " 個"); }
      if (typeof f.python_floor === "string" && /^\d{1,2}\.\d{1,2}$/.test(f.python_floor)) { parts.en.push("runs on Python " + f.python_floor + " or newer"); parts.zh.push("Python " + f.python_floor + " 以上可執行"); }
      if (f.sbom === true) { parts.en.push("dependency list (SBOM) attached"); parts.zh.push("附相依清單（SBOM）"); }
      if (parts.en.length) return { en: parts.en.join("; ") + ".", zh: parts.zh.join("；") + "。" };
    }
    return v === "skip" ? { en: "Not run in this release.", zh: "這個版本沒有跑。" } : { en: "No details. Read the report.", zh: "沒有細節，請看報告。" };
  }

  var api = { pickLang: pickLang, pickOverlay: pickOverlay, validTag: validTag, i18nBare: i18nBare, i18nKey: i18nKey, i18nHtml: i18nHtml, hasAttrs: hasAttrs, pickTheme: pickTheme, detectOS: detectOS, formatBytes: formatBytes, isHttpsUrl: isHttpsUrl,
    isSafeUrl: isSafeUrl, validSha: validSha, shortDate: shortDate, makeSuffix: makeSuffix, validDemo: validDemo,
    visibleChannels: visibleChannels, pickAssets: pickAssets, ciText: ciText, CI_ORDER: CI_ORDER, CI_NAMES: CI_NAMES,
    CI_VERDICTS: CI_VERDICTS, CI_OVERALL: CI_OVERALL };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ browser only
  var de = document.documentElement;
  var state = { os: "linux", site: null, tabTouched: false, wantOverlay: "", languages: null, overlayTry: 0 };

  function getStore(k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } }
  function setStore(k, v) { try { window.localStorage.setItem(k, v); } catch (e) { /* private mode: fine */ } }
  function removeStore(k) { try { window.localStorage.removeItem(k); } catch (e) { /* private mode: fine */ } }
  function reduced() { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); }
  function $(sel, ctx) { return (ctx || document).querySelector(sel); }
  function $$(sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); }

  // boot: runs in <head>, before anything is painted, so there is no flash of the wrong language or theme
  (function boot() {
    de.classList.add("js");
    state.wantOverlay = pickOverlay(getStore(STORAGE.lang));              // shown in English until its file has arrived: no flash of a language that is not the one chosen
    var lang = state.wantOverlay ? "en" : pickLang(getStore(STORAGE.lang), window.navigator.languages || [window.navigator.language]);
    de.setAttribute("data-lang", lang);
    de.setAttribute("lang", lang);
    var theme = pickTheme(getStore(STORAGE.theme));
    if (theme) de.setAttribute("data-theme", theme);
    var nav = window.navigator;
    state.os = detectOS((nav.userAgentData && nav.userAgentData.platform) || nav.platform, nav.userAgent, nav.maxTouchPoints);
    de.setAttribute("data-os", state.os);
  })();

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  // <tag lang="en">…</tag><tag lang="zh-Hant">…</tag>, appended to `parent`
  function pair(parent, tag, cls, obj) {
    var o = obj || {};
    [["en", o.en], ["zh-Hant", o.zh]].forEach(function (p) {
      var e = el(tag, cls, p[1] || "");
      e.setAttribute("lang", p[0]);
      e.setAttribute("data-made", "");                                  // built by script: not part of the page the translation files describe
      parent.appendChild(e);
    });
  }

  // ------------------------------------------------------------------ language and theme
  function setLang(lang) {
    state.overlayTry++;                                                 // a file that is still on its way for an earlier choice must not win over this one
    if (lang !== "en" && lang !== "zh-Hant") { useOverlay(lang); return; }
    state.wantOverlay = "";
    clearOverlay();
    de.setAttribute("data-lang", lang);
    de.setAttribute("lang", lang);
    setStore(STORAGE.lang, lang);
    syncLangUi();
    aimSoon();
  }

  // ------------------------------------------------------------------ other languages
  /* The page carries English and Traditional Chinese side by side. A further language is laid over the English: for each English piece
     that has a translation, a copy of that element (same tag, classes, links) holding the translated words is put right after it, and the
     English one is hidden. Whatever has no translation stays English. The translation file supplies words and nesting only: every element of
     the copy is made from the English element at the same position, so a translation cannot add a tag or change a link. */
  var I18N_SKIP = "[data-type], #slip, #slip-url, #demo-where, .seg, head, title, script, style";
  function i18nUnits() {
    return $$('[lang="en"]').filter(function (e) {
      if (e === de || e === document.body || VOID_TAGS[e.localName] || e.hasAttribute("data-made") || e.closest(I18N_SKIP) || e.id || e.querySelector("[id]")) return false;
      for (var p = e.parentElement; p && p !== de; p = p.parentElement) if (p.getAttribute("lang") === "en") return false;
      return true;
    });
  }
  function i18nBuild(src, text, tag, values) {
    if (hasAttrs(text)) return null;
    var parsed = new window.DOMParser().parseFromString("<body>" + text, "text/html").body;      // a document of its own: nothing in it is loaded or run
    var model = $$("*", src).filter(function (e) { var f = e.parentElement && e.parentElement.closest("[data-fact], [data-sim]"); return !(f && src.contains(f)); });
    var got = $$("*", parsed);
    if (model.length !== got.length) return null;
    for (var i = 0; i < model.length; i++) if (model[i].localName !== got[i].localName) return null;
    var next = 0;
    function words(t) {
      return t.replace(/\{([A-Za-z0-9_-]+)\}/g, function (m, name) { return Object.prototype.hasOwnProperty.call(values, name) ? values[name] : m; });
    }
    function copy(from, into) {
      Array.prototype.forEach.call(from.childNodes, function (c) {
        if (c.nodeType === 3) into.appendChild(document.createTextNode(words(c.data)));
        else if (c.nodeType === 1) {
          var me = model[next++], m = me.cloneNode(false);
          into.appendChild(m);
          if (isFilled(me)) m.textContent = me.textContent;                         // the script's number, not the translator's: it keeps filling in this copy too
          else copy(c, m);
        }
      });
    }
    var shell = src.cloneNode(false);
    shell.setAttribute("lang", tag);
    shell.setAttribute("data-overlay-node", "");
    copy(parsed, shell);
    return shell;
  }
  function clearOverlay() {
    $$("[data-overlay-node]").forEach(function (n) { n.parentNode.removeChild(n); });
    $$("[data-tr]").forEach(function (n) { n.removeAttribute("data-tr"); });
    de.removeAttribute("data-overlay");
  }
  function applyOverlay(tag, data) {
    clearOverlay();
    var strings = (data && data.strings) || {}, n = 0;
    i18nUnits().forEach(function (src) {
      var bare = i18nBare(i18nHtml(src)), entry = strings[i18nKey(bare)];
      if (!entry || typeof entry.text !== "string" || !entry.text.trim() || entry.en !== bare) return;       // no translation, or one written for English that has since changed
      var made = i18nBuild(src, entry.text, tag, i18nValues(src));
      if (!made) return;
      src.setAttribute("data-tr", "");
      src.parentNode.insertBefore(made, src.nextSibling);
      n++;
    });
    de.setAttribute("data-overlay", tag);
    return n;
  }
  function loadLanguages() {
    if (state.languages) return state.languages;
    state.languages = window.fetch("i18n/index.json").then(function (r) { return r.ok ? r.json() : {}; }).then(function (j) {
      var list = (j && Array.isArray(j.languages) ? j.languages : []).filter(function (l) { return l && validTag(l.tag) && typeof l.name === "string" && l.name; });
      var box = $("#more-langs"), wrap = $("#more");
      if (box && wrap && list.length) {
        list.forEach(function (l) { var o = el("option", "", l.name); o.value = l.tag; o.setAttribute("lang", l.tag); box.appendChild(o); });
        wrap.hidden = false;
        syncLangUi();
      }
      return list;
    }).catch(function () { return []; });
    return state.languages;
  }
  function useOverlay(tag) {
    var mine = state.overlayTry;
    loadLanguages().then(function (list) {
      if (!list.some(function (l) { return l.tag === tag; })) return null;
      return window.fetch("i18n/" + tag + ".json").then(function (r) { return r.ok ? r.json() : null; });
    }).then(function (data) {
      if (mine !== state.overlayTry) return;
      if (!data || data.tag !== tag) {                                  // gone, or not what its name says
        if (state.wantOverlay === tag) {                                // it was only a remembered choice: forget it and go back to following the browser
          state.wantOverlay = "";
          removeStore(STORAGE.lang);
          var back = pickLang(null, window.navigator.languages || [window.navigator.language]);
          de.setAttribute("data-lang", back);
          de.setAttribute("lang", back);
          aimSoon();
        }
        syncLangUi();
        return;
      }
      state.wantOverlay = "";
      applyOverlay(tag, data);
      de.setAttribute("data-lang", "en");
      de.setAttribute("lang", tag);
      setStore(STORAGE.lang, tag);
      syncLangUi();
      aimSoon();
    }).catch(function () { /* the file could not be read: the page stays as it is */ });
  }
  function syncLangUi() {
    var lang = de.getAttribute("data-lang"), other = de.getAttribute("data-overlay") || "";
    $$("[data-set-lang]").forEach(function (b) { b.setAttribute("aria-pressed", String(!other && b.getAttribute("data-set-lang") === lang)); });
    var more = $("#more-langs");
    if (more) more.value = other;
    var t = $("title");
    var text = t && t.getAttribute(lang === "zh-Hant" ? "data-zh" : "data-en");
    if (text) document.title = text;
  }
  function effectiveDark() {
    var t = de.getAttribute("data-theme");
    if (t) return t === "dark";
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  function syncThemeUi() {
    var b = $("#theme");
    if (b) b.setAttribute("aria-pressed", String(effectiveDark()));
  }
  function toggleTheme() {
    var next = effectiveDark() ? "light" : "dark";
    de.setAttribute("data-theme", next);
    setStore(STORAGE.theme, next);
    syncThemeUi();
  }

  // ------------------------------------------------------------------ copy buttons
  function copyText(text) {
    if (window.navigator.clipboard && window.isSecureContext) return window.navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var ta = el("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      return ok ? resolve() : reject(new Error("copy failed"));
    });
  }
  function onCopy(btn) {
    var text = btn.getAttribute("data-copy-text");
    if (text == null) {
      var target = $(btn.getAttribute("data-copy"));
      text = target ? target.textContent : "";
    }
    if (!text) return;
    copyText(text).then(function () {
      btn.classList.add("copied");
      window.setTimeout(function () { btn.classList.remove("copied"); }, 1600);
    }, function () { /* clipboard blocked: the text is still selectable on the page */ });
  }
  function copyButton(selectorOrText, isText) {
    var b = el("button", "copy");
    b.type = "button";
    b.setAttribute(isText ? "data-copy-text" : "data-copy", selectorOrText);
    var idle = el("span", "idle"), done = el("span", "done");
    done.setAttribute("aria-hidden", "true");
    pair(idle, "span", "", { en: "Copy", zh: "複製" });
    pair(done, "span", "", { en: "Copied", zh: "已複製" });
    b.appendChild(idle);
    b.appendChild(done);
    return b;
  }

  // ------------------------------------------------------------------ the pen arrows point at what they name
  /* The host's note is above the link, the secret's below it, so a link that wraps onto several lines never has an arrow crossing the text.
     Where each arrow lands is measured, not guessed: the first line of the host, the last line of the secret. A note leans toward
     the side its part is on (the arrow's tip is 10px inside the note's edge there), and is kept inside the link's box. */
  var ARROW_TIP_LEFT = 10, ARROW_TIP_RIGHT = 54;                       // where the tip is inside the 64px arrow drawing, and in its mirror image
  function lineBoxes(node) {                                            // one box per line the node is on (a half-typed name is a text node, a caret and the rest: three pieces on one line)
    var out = [];
    Array.prototype.forEach.call(node.getClientRects(), function (r) {
      if (r.width <= 0) return;
      var last = out[out.length - 1];
      if (last && Math.abs(last.top - r.top) < 2) { last.left = Math.min(last.left, r.left); last.right = Math.max(last.right, r.right); }
      else out.push({ left: r.left, right: r.right, top: r.top });
    });
    return out.map(function (b) { b.width = b.right - b.left; return b; });
  }
  function aimNote(note, box, x) {
    var w = note.offsetWidth, room = box.clientWidth, arrow = $(".arrow", note);
    var right = x > room / 2, tip = right ? ARROW_TIP_RIGHT : ARROW_TIP_LEFT;
    var left = Math.max(0, Math.min(room - w, right ? x - w + (64 - tip) : x - tip));
    if (right) note.classList.add("r"); else note.classList.remove("r");
    note.style.setProperty("--aim", left.toFixed(1) + "px");          // moved with `translate`, not margins: a layout shift is a move that changes the layout, and this one does not
    if (arrow) arrow.style.setProperty("--aim", (x - left - tip).toFixed(1) + "px");
  }
  function aimArrows() {
    var box = $("#slip-url"), host = $("#demo-host"), key = $("#demo-key"), nh = $(".note-host"), nk = $(".note-key");
    if (!box || !host || !key || !nh || !nk) return;
    var frame = box.getBoundingClientRect(), h = lineBoxes(host), k = lineBoxes(key);
    if (!h.length || !k.length || !frame.width) return;
    var first = h[0], last = k[k.length - 1];
    aimNote(nh, box, first.left + first.width / 2 - frame.left);
    aimNote(nk, box, last.left + last.width / 2 - frame.left);
    box.classList.add("aimed");
  }
  var aimQueued = false;
  function aimSoon() {                                                  // for resizes and font loads, which come in bursts
    if (aimQueued) return;
    aimQueued = true;
    window.requestAnimationFrame(function () { aimQueued = false; safely(aimArrows); });
  }
  function watchArrows() {
    aimArrows();
    window.addEventListener("resize", aimSoon);
    if ("ResizeObserver" in window && $("#slip-url")) new window.ResizeObserver(aimSoon).observe($("#slip-url"));
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(aimSoon);
    if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", aimSoon);   // the Chinese face loads when it is first needed: the notes get a little wider or narrower then
  }

  // ------------------------------------------------------------------ the demo link
  // It types itself out, holds for a few seconds, flakes away like zinc does, and types the next one. A different four-word name
  // and a different place to paste it every time. Everything about the timing is here; the words are in data/demo.json.
  var HOLD_MS = 5200, FLAKE_MS = 760;
  var T = window.ZincTyper, W = window.ZincWords;
  var demo = { data: null, host: -1, plat: -1, timer: null, typing: [], busy: false, flaking: false, userPaused: false, hover: false, focus: false, hidden: false };
  var burned = 0;

  function randInt(n) {
    var a = new Uint32Array(1), limit = Math.floor(4294967296 / n) * n;
    do { window.crypto.getRandomValues(a); } while (a[0] >= limit);
    return a[0] % n;
  }
  function rand01() { return randInt(1048576) / 1048576; }
  function countBurned() {
    burned += 1;
    $$("[data-burned]").forEach(function (b) { b.textContent = String(burned); });
    var wrap = $("#burned");
    if (wrap) wrap.hidden = false;
  }

  /* what to show next: a hand-picked host and a platform, never the ones on screen now */
  function nextEntry() {
    var d = demo.data, out = { host: "", platform: null };
    if (d && d.hosts.length) { demo.host = T.pickIndex(d.hosts.length, demo.host, rand01); out.host = d.hosts[demo.host]; }
    else if (W) out.host = W.makeHost(rand01);
    if (d && d.platforms.length) { demo.plat = T.pickIndex(d.platforms.length, demo.plat, rand01); out.platform = d.platforms[demo.plat]; }
    return out;
  }

  /* shows `full` in `node` as: what is typed so far, a blinking caret, and the rest invisible (so nothing around it moves while it types).
     With `ink`, a letter that is one longer than what is on screen is ADDED (in its own span, which the stylesheet inks from left to right)
     instead of everything being drawn again, so the letters before it keep their own animation going: that is what makes it look written. */
  function writer(node, full, ink) {
    var shown = "", caret = null, rest = null;
    function redraw(prefix) {
      node.textContent = "";
      node.appendChild(document.createTextNode(prefix));
      caret = rest = null;
      if (prefix.length < full.length) {
        if (prefix.length) node.appendChild((caret = el("span", "caret")));
        node.appendChild((rest = el("span", "untyped", full.slice(prefix.length))));
      }
      shown = prefix;
    }
    return function (prefix) {
      if (!ink || !rest || prefix.length !== shown.length + 1 || prefix.slice(0, shown.length) !== shown) { redraw(prefix); return; }
      var ch = prefix.charAt(prefix.length - 1);
      node.insertBefore(/\s/.test(ch) ? document.createTextNode(ch) : el("span", "ink", ch), caret || rest);
      if (!caret) node.insertBefore((caret = el("span", "caret")), rest);
      if (prefix.length < full.length) rest.textContent = full.slice(prefix.length);
      else { node.removeChild(caret); node.removeChild(rest); caret = rest = null; }
      shown = prefix;
    };
  }
  function stopTyping(finish) {
    // finishing the host starts the key (its onDone), so keep going until nothing is left: otherwise a typing survives and writes into the next link
    for (var guard = 0; demo.typing.length && guard < 10; guard++) {
      var list = demo.typing;
      demo.typing = [];
      list.forEach(function (h) { if (finish) h.finish(); else h.cancel(); });
    }
    demo.typing = [];
  }
  function setWhere(platform, animate, done) {
    var box = $("#demo-where");
    if (!box || !platform) { done(); return; }
    var left = 0;
    [["en", "en"], ["zh-Hant", "zh"]].forEach(function (pair2) {
      var scope = $('[lang="' + pair2[0] + '"]', box);
      if (!scope) return;
      var name = $("[data-where='name']", scope), line = $("[data-where='line']", scope);
      if (name) name.textContent = platform.name[pair2[1]];
      if (!line) return;
      var full = platform.line[pair2[1]];
      if (!animate) { line.textContent = full; return; }
      left += 1;
      demo.typing.push(T.typeInto(writer(line, full), full, { rng: rand01, speed: 16, onDone: function () { left -= 1; if (!left) done(); } }));
    });
    if (!animate || !left) done();
  }

  function showEntry(entry, animate, whenDone) {
    var host = $("#demo-host"), key = $("#demo-key"), slip = $("#slip"), url = $("#demo-url");
    if (!host || !key) return;
    var suffix = makeSuffix(randInt, 12), pending = 2;
    key.classList.remove("corroding");
    var finished = function () {
      pending -= 1;
      if (pending > 0) return;
      demo.busy = false;
      if (url) url.removeAttribute("data-typing");
      if (slip && !reduced()) { slip.classList.remove("lit"); void slip.offsetWidth; window.requestAnimationFrame(function () { slip.classList.add("lit"); }); }
      if (whenDone) whenDone();
    };
    if (!animate) {
      host.textContent = entry.host || host.textContent;
      key.textContent = suffix;
      pending = 1;
      setWhere(entry.platform, false, function () {});
      aimArrows();
      finished();
      return;
    }
    demo.busy = true;
    if (url) url.setAttribute("data-typing", "");
    if (slip) slip.classList.remove("lit");
    writer(key, suffix)("");                                           // the old secret is gone; its place stays reserved, empty, until it is typed
    setWhere(entry.platform, true, finished);
    var hostName = entry.host || host.textContent;
    demo.typing.push(T.typeInto(writer(host, hostName), hostName, { rng: rand01, speed: 46, onDone: function () {
      demo.typing.push(T.typeInto(writer(key, suffix), suffix, { rng: rand01, speed: 64, onDone: finished }));
    } }));
    aimArrows();                                                       // the new host is laid out in full (the untyped part is only invisible), so this is where the arrow stays
  }

  function animated() { return !!T && !reduced() && !!window.crypto; }

  /* the timer that starts the next one: only while nothing is asking us to hold still */
  function holdStill() { return demo.userPaused || demo.hover || demo.focus || demo.hidden; }
  function reschedule() {
    if (demo.timer) { window.clearTimeout(demo.timer); demo.timer = null; }
    if (!animated() || holdStill() || demo.busy || demo.flaking) return;
    demo.timer = window.setTimeout(function () { demo.timer = null; if (!holdStill()) next(false); }, HOLD_MS);
  }

  /* flake the old key away, then show the next. `manual` = a person pressed the button, which counts as one burned. */
  function next(manual) {
    var key = $("#demo-key");
    if (!key || !window.crypto || demo.flaking) return;
    demo.flaking = true;                                               // from here until the next link is shown, reschedule() does nothing
    stopTyping(true);
    if (demo.timer) { window.clearTimeout(demo.timer); demo.timer = null; }
    demo.busy = false;
    var url = $("#demo-url");
    if (url) url.removeAttribute("data-typing");
    if (manual) countBurned();
    var go = function () { demo.flaking = false; showEntry(nextEntry(), animated(), reschedule); if (!animated()) reschedule(); };
    if (reduced()) { go(); return; }
    var text = key.textContent;
    key.textContent = "";
    var delays = ["d0", "d1", "d2", "d3", "d4", "d5"];
    for (var i = 0; i < text.length; i++) key.appendChild(el("span", "ch " + delays[randInt(6)], text.charAt(i)));
    void key.offsetWidth;                                              // the letters must be painted once before the class that fades them
    key.classList.add("corroding");
    window.setTimeout(go, FLAKE_MS);
  }
  function anotherOne() { next(true); }

  function syncPause() {
    var b = $("#demo-pause");
    if (b) b.setAttribute("aria-pressed", String(demo.userPaused));
  }
  function startDemo() {
    var slip = $("#slip"), pause = $("#demo-pause");
    if (!slip) return;
    fetch("data/demo.json", { credentials: "omit" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      demo.data = validDemo(d);
    }, function () { demo.data = null; }).then(function () {
      if (!animated()) return;                                         // reduced motion, or no typewriter: the page stays exactly as written
      var urlBox = $("#demo-url");
      if (urlBox) urlBox.setAttribute("data-typing", "");              // the first one is about to be typed
      if (pause) { pause.hidden = false; pause.addEventListener("click", function () {
        demo.userPaused = !demo.userPaused;
        if (!demo.userPaused) { demo.hover = false; demo.focus = false; }          // "keep going" means go on, even though the pointer is still on the button
        syncPause();
        reschedule();
      }); }
      slip.addEventListener("mouseenter", function () { demo.hover = true; reschedule(); });
      slip.addEventListener("mouseleave", function () { demo.hover = false; reschedule(); });
      slip.addEventListener("focusin", function () { demo.focus = true; reschedule(); });
      slip.addEventListener("focusout", function () { demo.focus = false; reschedule(); });
      document.addEventListener("visibilitychange", function () { demo.hidden = document.hidden; reschedule(); });
      demo.hidden = !!document.hidden;
      // the first one is typed out while the page settles: the host and the secret appear the way you would write them
      window.setTimeout(function () {
        if (demo.flaking || demo.busy) return;
        var first = nextEntry();
        showEntry(first, true, reschedule);
      }, 350);
    });
  }

  /* handwritten notes (data-type="once") are written out once, the first time they scroll into view */
  function typeNotes() {
    if (!T || reduced() || !("IntersectionObserver" in window)) return;
    $$('[data-type="once"]').forEach(function (note) {
      var spans = Array.prototype.filter.call(note.children, function (c) { return c.tagName === "SPAN" && c.hasAttribute("lang"); });
      var full = spans.map(function (s) { return s.textContent; });
      spans.forEach(function (s, i) { writer(s, full[i], true)(""); });
      note.classList.add("pre-typed");
      var io = new window.IntersectionObserver(function (entries) {
        if (!entries.some(function (e) { return e.isIntersecting; })) return;
        io.disconnect();
        spans.forEach(function (s, i) { T.typeInto(writer(s, full[i], true), full[i], { rng: rand01, speed: 52 }); });
      }, { threshold: 0.6 });
      io.observe(note);
    });
  }

  // ------------------------------------------------------------------ tabs and pickers
  function visibleTabs(list) { return $$('[role="tab"]', list).filter(function (t) { return !t.hidden; }); }
  function selectTab(tab, focus) {
    var list = tab.parentNode;
    if (focus === "user" || focus === true) state.tabTouched = true;
    $$('[role="tab"]', list).forEach(function (t) {
      var on = t === tab;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
      var pane = document.getElementById(t.getAttribute("aria-controls"));
      if (pane) pane.classList.toggle("is-on", on);
    });
    if (focus === true) tab.focus();
  }
  function ensureTab(list) {
    var tabs = visibleTabs(list);
    if (!tabs.length) return;
    var cur = tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0];
    selectTab(cur || tabs[0], false);
  }
  function onKeys(e) {
    var t = e.target, role = t.getAttribute && t.getAttribute("role");
    if (role !== "tab" && role !== "radio") return;
    var keys = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 };
    var group = t.parentNode;
    var items = $$('[role="' + role + '"]', group).filter(function (x) { return !x.hidden; });
    var i = items.indexOf(t), j;
    if (e.key in keys) j = (i + keys[e.key] + items.length) % items.length;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = items.length - 1;
    else return;
    e.preventDefault();
    if (role === "tab") selectTab(items[j], true);
    else { setOS(items[j].getAttribute("data-os")); items[j].focus(); }
  }

  function setOS(os) {
    state.os = os;
    de.setAttribute("data-os", os);
    $$('[role="radio"][data-os]').forEach(function (b) {
      var on = b.getAttribute("data-os") === os;
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
    });
    applyChannelVisibility();
    renderRelease();
  }

  // ------------------------------------------------------------------ install channels from data/site.json
  function channelPane(c) {
    var pane = el("div", "pane");
    pane.id = "pane-ch-" + c.id;
    pane.setAttribute("role", "tabpanel");
    pane.setAttribute("aria-labelledby", "tab-ch-" + c.id);
    pane.tabIndex = 0;
    if (c.status === "available") {
      (c.steps || []).forEach(function (s, n) {
        if (!s || typeof s.cmd !== "string") return;
        var box = el("div", "cmd");
        box.setAttribute("data-cmd", "");
        var code = el("code", "", s.cmd);
        code.id = "ch-" + c.id + "-" + n;
        if (s.cmd.indexOf("\n") >= 0) box.classList.add("cmd-block");
        box.appendChild(code);
        box.appendChild(copyButton("#" + code.id, false));
        pane.appendChild(box);
        if (s.note && (s.note.en || s.note.zh)) {
          var np = el("p", "fine");
          pair(np, "span", "", s.note);
          pane.appendChild(np);
        }
      });
    }
    var text = c.status === "soon" ? c.soon_note : c.note;
    if (c.status === "soon" && !(text && (text.en || text.zh))) text = { en: "Coming soon.", zh: "快好了。" };
    if (text && (text.en || text.zh)) {
      var p = el("p", c.status === "soon" ? "note nope tilt-l" : "fine");
      pair(p, "span", "", text);
      pane.appendChild(p);
    }
    if (c.link && isHttpsUrl(c.link.url)) {
      var lp = el("p", "fine"), a = el("a");
      a.href = c.link.url;
      a.rel = "noopener";
      pair(a, "span", "", c.link.label || { en: "More", zh: "更多" });
      lp.appendChild(a);
      pane.appendChild(lp);
    }
    return pane;
  }

  function renderChannels() {
    var site = state.site, list = $("#install .tabs");
    if (!site || !Array.isArray(site.channels) || !list) return;
    var panes = $("#pane-pipx").parentNode, first = list.firstChild, anchor = $("#install-more");
    var avail = [], soon = [];
    site.channels.forEach(function (c) {
      if (!c || typeof c.id !== "string" || !/^[a-z0-9-]{2,20}$/.test(c.id) || !Array.isArray(c.os)) return;
      if (c.status !== "available" && c.status !== "soon") return;
      var tab = el("button", "tab");
      tab.type = "button";
      tab.id = "tab-ch-" + c.id;
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", "pane-ch-" + c.id);
      tab.setAttribute("aria-selected", "false");
      tab.tabIndex = -1;
      tab.setAttribute("data-ch-os", c.os.join(" "));
      pair(tab, "span", "", c.title || { en: c.id, zh: c.id });
      if (c.status === "soon") {
        var s = el("span", "soon");
        pair(s, "span", "", { en: "soon", zh: "快了" });
        tab.appendChild(s);
      }
      var pane = channelPane(c);
      panes.insertBefore(pane, anchor || null);
      (c.status === "available" ? avail : soon).push(tab);
    });
    avail.forEach(function (t) { list.insertBefore(t, first); });          // real, native installs first
    soon.forEach(function (t) { list.appendChild(t); });                   // promises last
    applyChannelVisibility();
    if (!state.tabTouched) {                                               // nobody has picked a tab yet: start on the first one
      var firstTab = visibleTabs(list)[0];
      if (firstTab) selectTab(firstTab, false);
    }
  }
  function applyChannelVisibility() {
    var list = $("#install .tabs");
    if (!list) return;
    $$('[data-ch-os]', list).forEach(function (t) {
      var ok = t.getAttribute("data-ch-os").split(" ").indexOf(state.os) >= 0;
      t.hidden = !ok;
      var pane = document.getElementById(t.getAttribute("aria-controls"));
      if (pane && !ok) pane.classList.remove("is-on");
      if (!ok) t.setAttribute("aria-selected", "false");
    });
    var sel = $$('[role="tab"]', list).filter(function (t) { return !t.hidden && t.getAttribute("aria-selected") === "true"; })[0];
    if (!sel || !state.tabTouched) {                                       // their tab is gone, or they never chose one: start on the first
      var all = visibleTabs(list);
      if (all.length) selectTab(all[0], false);
    } else {
      selectTab(sel, false);
    }
  }

  // ------------------------------------------------------------------ release
  function fileRow(a) {
    var li = el("li");
    var name = el("span", "f-name", a.name);
    if (typeof a.size === "number") name.appendChild(el("span", "f-meta", formatBytes(a.size)));
    li.appendChild(name);
    var dl = el("a", "btn btn-ghost");
    dl.href = a.url;
    dl.rel = "noopener";
    pair(dl, "span", "", { en: "Download", zh: "下載" });
    dl.appendChild(el("span", "sr-only", " " + a.name));
    li.appendChild(dl);
    var sha = el("p", "f-sha");
    if (validSha(a.sha256)) {
      pair(sha, "span", "", { en: "SHA-256", zh: "SHA-256" });
      sha.appendChild(el("code", "", a.sha256));
      var cp = el("button", "mini");
      cp.type = "button";
      cp.setAttribute("data-copy-text", a.sha256);
      var idle = el("span", "idle"), done = el("span", "done");
      pair(idle, "span", "", { en: "Copy", zh: "複製" });
      pair(done, "span", "", { en: "Copied", zh: "已複製" });
      done.setAttribute("aria-hidden", "true");
      cp.appendChild(idle);
      cp.appendChild(done);
      sha.appendChild(cp);
    } else {
      pair(sha, "span", "", { en: "No checksum is listed for this file.", zh: "這個檔案沒有列出檢查碼。" });
    }
    li.appendChild(sha);
    return li;
  }
  function renderRelease() {
    var rel = state.site && state.site.release;
    var empty = $("#rel-empty"), body = $("#rel-body");
    if (!rel || !isSafeUrl(rel.url) || typeof rel.tag !== "string") return;
    empty.hidden = true;
    body.hidden = false;
    var tag = $("#rel-tag");
    tag.textContent = rel.tag;
    tag.href = rel.url;
    $("#rel-date").textContent = shortDate(rel.published);
    var picked = pickAssets(rel.assets, state.os);
    var files = $("#rel-files"), more = $("#rel-more-files");
    files.textContent = "";
    more.textContent = "";
    picked.main.filter(function (a) { return isSafeUrl(a.url); }).forEach(function (a) { files.appendChild(fileRow(a)); });
    picked.more.filter(function (a) { return isSafeUrl(a.url); }).forEach(function (a) { more.appendChild(fileRow(a)); });
    $("#rel-more").hidden = !more.firstChild;
    if (!files.firstChild) {
      var li = el("li");
      var p = el("p", "fine");
      pair(p, "span", "", { en: "This release has no build for your system. Use pipx instead.", zh: "這個版本沒有適合你系統的執行檔，請改用 pipx。" });
      li.appendChild(p);
      files.appendChild(li);
    }
    var extra = $("#rel-extra");
    extra.textContent = "";
    (rel.assets || []).forEach(function (a) {
      if (!a || !isSafeUrl(a.url)) return;
      var label = a.kind === "checksums" ? { en: "SHA256SUMS.txt", zh: "SHA256SUMS.txt" }
        : a.kind === "report" ? { en: "Release report (tests, scans)", zh: "發布報告（測試與掃描）" } : null;
      if (!label) return;
      var link = el("a");
      link.href = a.url;
      link.rel = "noopener";
      pair(link, "span", "", label);
      extra.appendChild(link);
    });
  }

  function renderCi() {
    var box = $("#ci"), site = state.site;
    if (!box) return;
    var ci = site && site.ci, rel = site && site.release;
    var rows = ci && Array.isArray(ci.areas) ? ci.areas.filter(function (a) { return a && CI_NAMES[a.id] && CI_VERDICTS[a.verdict]; }) : [];
    if (!ci || !rel || ci.schema !== 1 || ci.tag !== rel.tag || !CI_OVERALL[ci.overall] || !rows.length) { box.hidden = true; return; }
    rows.sort(function (a, b) { return CI_ORDER.indexOf(a.id) - CI_ORDER.indexOf(b.id); });
    box.setAttribute("data-verdict", ci.overall);
    var overall = $("#ci-overall");
    overall.textContent = "";
    pair(overall, "span", "", CI_OVERALL[ci.overall]);
    var list = $("#ci-areas");
    list.textContent = "";
    rows.forEach(function (a) {
      var v = CI_VERDICTS[a.verdict], li = el("li", "ci-row " + v.cls);
      var mark = el("span", "ci-mark", v.mark);
      mark.setAttribute("aria-hidden", "true");
      li.appendChild(mark);
      var head = el("span", "ci-head"), name = el("span", "ci-name");
      pair(name, "b", "", CI_NAMES[a.id]);
      head.appendChild(name);
      var word = el("span", "ci-word");
      pair(word, "span", "", v);
      head.appendChild(word);
      li.appendChild(head);
      var what = el("span", "ci-what");
      pair(what, "span", "", ciText(a));
      li.appendChild(what);
      list.appendChild(li);
    });
    var foot = $("#ci-links");
    foot.textContent = "";
    var report = ((rel.assets || []).filter(function (a) { return a && a.kind === "report" && isSafeUrl(a.url); })[0]) || null;
    function link(href, label) {
      var a = el("a");
      a.href = href;
      a.rel = "noopener";
      pair(a, "span", "", label);
      foot.appendChild(a);
    }
    if (report) link(report.url, { en: "Full report", zh: "完整報告" });
    if (ci.run_url && isSafeUrl(ci.run_url)) link(ci.run_url, { en: "The workflow run", zh: "那次的工作流程紀錄" });
    var when = $("#ci-when");
    var bits = [];
    if (typeof ci.commit === "string" && /^[0-9a-f]{7,40}$/.test(ci.commit)) bits.push("commit " + ci.commit.slice(0, 7));
    if (typeof ci.generated === "string" && shortDate(ci.generated)) bits.push(shortDate(ci.generated));
    when.textContent = bits.join(" · ");
    box.hidden = false;
  }

  function applySite() {
    var site = state.site;
    if (!site) return;
    var s = site.stars;
    var stars = $("#stars");
    if (stars && typeof s === "number" && s >= 1 && s < 1e7) { stars.textContent = String(Math.floor(s)); stars.hidden = false; }
    if (typeof s === "number" && s >= 0 && s < 1e7) {                    // FQA answers that mention the star count: shown only when it is known
      $$('[data-fact="stars"]').forEach(function (e) { e.textContent = String(Math.floor(s)); });
      $$('[data-needs="stars"]').forEach(function (e) { e.hidden = false; });
    }
    var n = site.facts && site.facts.settings;
    if (typeof n === "number" && n >= 1 && n < 10000) $$('[data-fact="settings"]').forEach(function (e) { e.textContent = String(Math.floor(n)); });
    var v = site.pypi && site.pypi.version;
    if (typeof v === "string" && /^[0-9A-Za-z.+!_-]{1,40}$/.test(v)) {
      $$('[data-fact="pypi"]').forEach(function (e) { e.textContent = v; });
      $$('[data-show="pypi"]').forEach(function (e) { e.hidden = false; });
      root.__zincLatest = v;                                              // the "try it" screen compares it with the version it was made from
      try { document.dispatchEvent(new window.CustomEvent("zinc:latest", { detail: v })); } catch (e) { /* very old browser: no note, no harm */ }
    }
    renderChannels();
    renderRelease();
    renderCi();
  }
  function loadSite() {
    if (!window.fetch) return;
    window.fetch("data/site.json", { cache: "no-cache", credentials: "omit" }).then(function (r) {
      return r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status));
    }).then(function (data) {
      if (data && data.schema === 1) { state.site = data; applySite(); }
    }).catch(function () { /* opened from disk, or offline: the page already says what to do without it */ });
  }

  // ------------------------------------------------------------------ pen marks draw themselves once
  function drawMarks() {
    var marks = $$(".draw");
    var slip = $("#slip");
    function go(m) {
      var inHero = slip && slip.contains(m);
      if (reduced()) { m.classList.add("on"); return; }
      window.setTimeout(function () { m.classList.add("on"); }, inHero ? 650 : 0);
    }
    if (!("IntersectionObserver" in window)) { marks.forEach(go); return; }
    var io = new window.IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { go(en.target); io.unobserve(en.target); } });
    }, { threshold: 0.6 });
    marks.forEach(function (m) { io.observe(m); });
    if (slip) window.setTimeout(function () { slip.classList.add("lit"); }, reduced() ? 0 : 250);
  }

  /* One step failing must not take the rest of the page with it: a broken data file should not stop the buttons from working. */
  function safely(fn) {
    try { fn(); } catch (e) { try { window.console.error("zinc site:", e); } catch (e2) { /* no console */ } }
  }

  function init() {
    safely(function () { window.console.log("zinc: nothing in here to leak. Try the 404 page, it's more fun: /zinc/nothing-here"); });
    safely(syncLangUi);
    safely(syncThemeUi);
    safely(function () { $$('[role="tablist"]').forEach(ensureTab); });
    safely(function () { setOS(state.os); });
    safely(function () {
      if (!window.matchMedia) return;
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      if (mq.addEventListener) mq.addEventListener("change", syncThemeUi);
    });
    document.addEventListener("click", function (e) {
      var t = e.target.closest && e.target.closest("button, [role='tab']");
      if (!t) return;
      if (t.hasAttribute("data-set-lang")) setLang(t.getAttribute("data-set-lang"));
      else if (t.id === "theme") toggleTheme();
      else if (t.id === "again") anotherOne();
      else if (t.hasAttribute("data-copy") || t.hasAttribute("data-copy-text")) onCopy(t);
      else if (t.getAttribute("role") === "tab") selectTab(t, "user");
      else if (t.getAttribute("role") === "radio" && t.hasAttribute("data-os")) setOS(t.getAttribute("data-os"));
    });
    document.addEventListener("change", function (e) {
      if (e.target && e.target.id === "more-langs") setLang(e.target.value || "en");
    });
    document.addEventListener("keydown", onKeys);
    safely(function () { if (state.wantOverlay) useOverlay(state.wantOverlay); else loadLanguages(); });
    safely(drawMarks);
    safely(watchArrows);
    safely(loadSite);
    safely(startDemo);
    safely(typeNotes);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})(typeof window !== "undefined" ? window : this);
