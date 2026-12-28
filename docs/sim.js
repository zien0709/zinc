/* "Try it": a working copy of zinc's terminal screen, in this page.
   Nothing here talks to a network except one read of data/tui.json (the real keys, form and settings, generated from the source by
   tools/sync_docs.py). No tunnel is opened and nothing is stored: every link is a pretend one, and a reload starts over.
   The pure helpers (settings rules, form rules, text layout) are exported for tests/site_pure.js; the screen itself is built with DOM calls
   only (no innerHTML), as the page's Content-Security-Policy and our own rules require. */
(function (root) {
  "use strict";

  /* ============================================================ pure helpers (mirrors of zinc/options.py, view.py, models.py) */
  var B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";       // what Python's secrets.token_urlsafe draws from
  var TRUE_WORDS = ["1", "true", "yes", "on", "y", "是", "開", "開啟"];
  var FALSE_WORDS = ["0", "false", "no", "off", "n", "否", "關", "關閉"];
  var SPARK = "▁▂▃▄▅▆▇█";
  var CONTINENT_OF = { TW: "asia", JP: "asia", KR: "asia", SG: "asia", US: "north_america", CA: "north_america", DE: "europe", FR: "europe",
    GB: "europe", BR: "south_america", AU: "oceania" };
  var COUNTRIES = Object.keys(CONTINENT_OF);

  /* Python's repr() of a text: single quotes, unless it holds a ' and no ", then double quotes. */
  function repr(s) {
    s = String(s);
    var q = s.indexOf("'") >= 0 && s.indexOf('"') < 0 ? '"' : "'";
    var out = s.replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/\r/g, "\\r").replace(/\t/g, "\\t");
    if (q === "'") out = out.replace(/'/g, "\\'");
    return q + out + q;
  }
  function pyStr(v) { return v === null || v === undefined ? "None" : String(v); }
  /* str() of a Python float keeps the ".0" (5.0, not 5) because Python knows the type; JSON and JavaScript do not, so a setting's kind decides. */
  function pyFloatStr(x) { return Number.isFinite(x) && x === Math.floor(x) && Math.abs(x) < 1e16 ? x.toFixed(1) : String(x); }
  function valueStr(o, v) { return o.kind === "float" && typeof v === "number" ? pyFloatStr(v) : String(v); }
  function trim(s) { return String(s).trim(); }

  /* Python's float(text): null when it is not a number at all; NaN and Infinity are numbers there too. */
  var FLOAT_RE = /^[+-]?(?:\d+(?:_\d+)*(?:\.(?:\d+(?:_\d+)*)?)?|\.\d+(?:_\d+)*)(?:[eE][+-]?\d+(?:_\d+)*)?$/;
  function pyFloat(raw) {
    var t = trim(raw);
    if (/^[+-]?(inf|infinity|nan)$/i.test(t)) return /nan/i.test(t) ? NaN : (t.charAt(0) === "-" ? -Infinity : Infinity);
    return FLOAT_RE.test(t) ? Number(t.replace(/_/g, "")) : null;
  }

  function makeToken(length, rng) {
    var out = "";
    for (var i = 0; i < length; i++) out += B64.charAt(Math.min(63, Math.floor(rng() * 64)));
    return out;
  }

  function fmtRemaining(seconds) {
    if (seconds === null || seconds === undefined) return "∞";
    var s = Math.floor(Math.max(0, seconds));
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    return s >= 3600 ? Math.floor(s / 3600) + "h" + pad(Math.floor((s % 3600) / 60)) + "m" : pad(Math.floor(s / 60)) + ":" + pad(s % 60);
  }

  function quoteToken(token) { return encodeURIComponent(token).replace(/%2D/g, "-").replace(/%5F/g, "_"); }
  function urlOf(link) { return link.host ? "https://" + link.host + ".trycloudflare.com/" + quoteToken(link.token) : ""; }

  function validateToken(token) {
    if (token === "") return null;
    if (token.length > 64 || /[\/?#%\s\\]/.test(token) || token === "." || token === "..") return "自訂後綴最多 64 字，不能有 / ? # % 空白";
    return null;
  }

  function parseTargets(text) {
    var out = [];
    String(text).split(/\s+/).filter(Boolean).forEach(function (tok, i) {
      var name = i < 26 ? String.fromCharCode(65 + i) : "V" + i;
      if (tok === "!") { out.push({ name: name, url: "", weight: 1 }); return; }
      var url = tok, weight = 1, at = tok.lastIndexOf("*");
      if (at >= 0 && /^\d+$/.test(tok.slice(at + 1))) { url = tok.slice(0, at); weight = parseInt(tok.slice(at + 1), 10); }
      out.push({ name: name, url: url, weight: weight });
    });
    return out;
  }

  /* what Python's urlsplit() finds in an address: the scheme, the user name and password, and the host name */
  function splitUrl(text) {
    var m = /^([a-zA-Z][a-zA-Z0-9+.\-]*):(?:\/\/([^\/?#]*))?/.exec(String(text));
    if (!m) return { scheme: "", host: "", user: "", password: "" };
    var authority = m[2] === undefined ? "" : m[2], at = authority.lastIndexOf("@"), info = at >= 0 ? authority.slice(0, at) : "", host = authority.slice(at + 1);
    host = host.charAt(0) === "[" ? host.slice(1, Math.max(1, host.indexOf("]") < 0 ? host.length : host.indexOf("]"))) : host.split(":")[0];
    var colon = info.indexOf(":");
    return { scheme: m[1].toLowerCase(), host: host.toLowerCase(), user: colon < 0 ? info : info.slice(0, colon), password: colon < 0 ? "" : info.slice(colon + 1) };
  }
  function isHttpUrl(url) { var p = splitUrl(url); return (p.scheme === "http" || p.scheme === "https") && p.host !== ""; }

  /* "asia=URL URL; TW=URL; lang:ja=URL; device:ios=URL" (zinc/view.py: parse_rules) */
  function parseRules(text) {
    var geo = [], route = [];
    String(text).split(";").map(trim).filter(Boolean).forEach(function (chunk) {
      var eq = chunk.indexOf("="), key = trim(eq < 0 ? chunk : chunk.slice(0, eq)), rest = eq < 0 ? "" : chunk.slice(eq + 1);
      if (!trim(rest)) throw new Error("規則缺少網址：" + repr(chunk));
      var colon = key.indexOf(":");
      if (colon >= 0) {
        var kind = key.slice(0, colon).toLowerCase();
        if (kind !== "lang" && kind !== "device") throw new Error("規則前綴只有 lang: 和 device:（收到 " + repr(key.slice(0, colon)) + "）");
        route.push({ kind: kind, match: trim(key.slice(colon + 1)), variants: parseTargets(rest) });
      } else geo.push({ match: key, variants: parseTargets(rest) });
    });
    return { geo: geo, route: route };
  }
  function stamp(sec) {                                              // "11-29 14:30", like strftime("%m-%d %H:%M")
    var d = new Date(sec * 1000), z = function (n) { return (n < 10 ? "0" : "") + n; };
    return z(d.getMonth() + 1) + "-" + z(d.getDate()) + " " + z(d.getHours()) + ":" + z(d.getMinutes());
  }
  function formatTargets(variants) { return variants.map(function (v) { return v.url ? v.url + (v.weight > 1 ? "*" + v.weight : "") : "!"; }).join(" "); }
  function formatRules(geo, route) {
    return geo.map(function (r) { return r.match + "=" + formatTargets(r.variants); })
      .concat(route.map(function (r) { return r.kind + ":" + r.match + "=" + formatTargets(r.variants); })).join("; ");
  }

  function formatOverrides(options) {
    return Object.keys(options).map(function (k) {
      var v = options[k];
      return k + "=" + (Array.isArray(v) ? v.join(", ") : v === true ? "True" : v === false ? "False" : String(v));
    }).join("; ");
  }

  /* "+30m", "+2h", "+1d", "2026-12-25 09:00" -> seconds since 1970, or 0 for "open at once" (zinc/view.py: parse_start) */
  var START_HINT = "（例：+30m、+2h、+1d、2026-12-25 09:00）";
  /* zinc/view.py: parse_start. Same limit too: a link that opens in more than ten years is a typo. */
  var MAX_START_DAYS = 3650;
  function parseStart(text, nowSec) {
    text = trim(text);
    if (!text) return 0;
    var unreadable = "開放時間看不懂：" + repr(text) + START_HINT, when;
    if (text.charAt(0) === "+") {
      var body = trim(text.slice(1)).toLowerCase(), last = body.charAt(body.length - 1), hasUnit = body !== "" && "mhd".indexOf(last) >= 0;
      var n = pyFloat(hasUnit ? body.slice(0, -1) : body);
      if (n === null || !isFinite(n)) throw new Error(unreadable);           // "inf" and "nan" parse as floats but are not times
      if (n <= 0) throw new Error("開放時間要在未來");
      when = nowSec + n * { m: 60, h: 3600, d: 86400 }[hasUnit ? last : "m"];
    } else {
      var m = /^(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{1,2})$/.exec(text);
      if (!m) throw new Error(unreadable);
      var d = new Date(2000, 0, 1);                                            // setFullYear: new Date(50, ...) would mean 1950
      d.setFullYear(+m[1], +m[2] - 1, +m[3]);
      d.setHours(+m[4], +m[5], 0, 0);
      if (d.getFullYear() !== +m[1] || d.getMonth() !== +m[2] - 1 || d.getDate() !== +m[3] || d.getHours() !== +m[4] || d.getMinutes() !== +m[5]) throw new Error(unreadable);
      when = d.getTime() / 1000;
      if (when <= nowSec) throw new Error("開放時間已經過了，請填未來的時間");
    }
    if (!isFinite(when) || when - nowSec > MAX_START_DAYS * 86400) throw new Error("開放時間太遠了（最多 " + MAX_START_DAYS + " 天內）");
    return when;
  }

  /* "theme=dark; accent=#e11d48" -> per-link settings, checked like the settings screen checks them (zinc/view.py: parse_overrides) */
  function parseOverrides(data, text) {
    text = trim(text);
    if (!text) return {};
    var chunks = (text.indexOf(";") >= 0 ? text.split(";") : text.split(/\s+/)).map(trim).filter(Boolean), raw = {}, out = {};
    chunks.forEach(function (chunk) {
      var eq = chunk.indexOf("=");
      if (eq < 0) throw new Error("覆寫的格式是 名稱=值（錯在 " + repr(chunk) + "）");
      raw[trim(chunk.slice(0, eq))] = trim(chunk.slice(eq + 1));
    });
    Object.keys(raw).forEach(function (k) {
      var o = data.options.filter(function (x) { return x.key === k; })[0];
      if (!o) throw new Error("沒有這個設定：" + k);
      if (!o.per_link) throw new Error("「" + o.label + "」不能每條連結單獨設定，請改全域設定");
      var r = coerceOption(o, raw[k]);
      if (!r.ok) throw new Error(r.msg);
      out[k] = r.value;
    });
    return out;
  }

  function checkGroup(group, mode, rules) {
    if (!group.length || group.length > rules.max_variants) throw new Error("each group needs 1.." + rules.max_variants + " variants");
    if (mode === "door" && group.length < 2) throw new Error("door mode needs at least 2 doors per group");
    var real = 0;
    group.forEach(function (v) {
      if (v.weight < 1) throw new Error("weight must be >= 1");
      if (v.url === "") { if (mode !== "door") throw new Error("empty url (trap door) only allowed in door mode"); return; }
      if (!isHttpUrl(v.url)) throw new Error("not an http(s) url: " + repr(v.url));
      real++;
    });
    if (real === 0) throw new Error("a group cannot be all trap doors");
  }

  /* The new-link form's rules, in the order and with the words of zinc/view.py: build_from_form and zinc/models.py: validate_spec.
     (A few of the real program's messages are in English; so are these.) */
  function about(field, fn) {                                       // an error that says which box of the form it is about
    try { return fn(); } catch (e) { e.field = field; throw e; }
  }

  function buildFromForm(f, data, nowSec) {
    var variants = about("targets", function () { return parseTargets(f.targets); });
    if (!variants.length) throw about("targets", function () { throw new Error("至少要一個目標網址"); });
    var rules = about("geo", function () { return parseRules(f.geo || ""); });
    var passes = trim(f.passes || "");
    if (passes && !(/^\d+$/.test(passes) && parseInt(passes, 10) >= 1)) about("passes", function () { throw new Error("通關上限要是大於 0 的整數（留空 = 不限）"); });
    var password = f.password || "";
    if (password && password.length > 200) about("password", function () { throw new Error("密碼最長 200 字"); });
    var options = about("ovr", function () { return parseOverrides(data, f.ovr || ""); });
    var startsAt = about("starts", function () { return parseStart(f.starts || "", nowSec); });
    var mode = f.mode, message = trim(f.message || ""), token = trim(f.token || ""), label = trim(f.name || "");
    if (mode === "note" && !message) about("message", function () { throw new Error("note mode needs a message"); });
    var bad = validateToken(token);
    if (bad) about("token", function () { throw new Error(bad); });
    if (label.length > data.rules.max_label || /[\x00-\x1f]/.test(label)) about("name", function () { throw new Error("名稱最多 " + data.rules.max_label + " 字，不能有換行"); });
    var maxPasses = passes ? parseInt(passes, 10) : 0;
    if (maxPasses > 1000000) about("passes", function () { throw new Error("通關上限要是 0（不限）到 1000000 的整數"); });
    var seen = {};
    rules.geo.forEach(function (r) { about("geo", function () {
      if (!(data.geo.continents.indexOf(r.match) >= 0 || Object.prototype.hasOwnProperty.call(data.geo.countries, r.match)))
        throw new Error("bad geo match " + repr(r.match) + " (use e.g. 'TW' or 'asia')");
      if (seen[r.match]) throw new Error("duplicate geo rule for " + repr(r.match));
      seen[r.match] = true;
    }); });
    var seenRoute = {};
    rules.route.forEach(function (r) { about("geo", function () {
      r.match = trim(r.match).toLowerCase();
      if (r.kind === "device" && data.rules.devices.indexOf(r.match) < 0) throw new Error("裝置只能是 " + data.rules.devices.join("、") + "（收到 " + repr(r.match) + "）");
      if (r.kind === "lang" && !new RegExp(data.rules.lang_tag).test(r.match)) throw new Error("語言要像 ja 或 zh-tw（收到 " + repr(r.match) + "）");
      if (seenRoute[r.kind + ":" + r.match]) throw new Error("重複的規則：" + r.kind + ":" + r.match);
      seenRoute[r.kind + ":" + r.match] = true;
    }); });
    [variants].concat(rules.geo.map(function (r) { return r.variants; }), rules.route.map(function (r) { return r.variants; })).forEach(function (g) {
      about("targets", function () { checkGroup(g, mode, data.rules); });
    });
    var ttl = null, ttlText = trim(f.ttl || "");
    if (ttlText) about("ttl", function () {
      var minutes = pyFloat(ttlText);
      if (minutes === null) throw new Error("存活分鐘要是數字");
      ttl = minutes * 60;
      if (ttl <= 0) throw new Error("存活分鐘要大於 0（留空 = 不限時）");
    });
    var cap = null, capText = trim(f.maxo || "");
    if (capText) about("maxo", function () {
      if (!/^\d+$/.test(capText) || parseInt(capText, 10) < 1) throw new Error("人數上限要是正整數（留空 = 不限）");
      cap = parseInt(capText, 10);
    });
    return { spec: { mode: mode, variants: variants, geoRules: rules.geo, routeRules: rules.route, message: message, token: token, label: label, locale: !!f.locale,
      options: options, hasPassword: !!password, maxPasses: maxPasses, startsAt: startsAt }, ttl: ttl, cap: cap };
  }

  /* One setting's value from text (zinc/options.py: Opt.coerce): the same checks, the same words. */
  function coerceOption(o, raw) {
    var name = o.label, k = o.kind, s, num;
    var bad = function (m) { return { ok: false, msg: m }; };
    if (k === "bool") {
      if (typeof raw === "boolean") return { ok: true, value: raw };
      s = trim(raw).toLowerCase();
      if (TRUE_WORDS.indexOf(s) >= 0) return { ok: true, value: true };
      if (FALSE_WORDS.indexOf(s) >= 0) return { ok: true, value: false };
      return bad("「" + name + "」要填 開 或 關（收到 " + repr(raw) + "）");
    }
    if (k === "int" || k === "float") {
      var word = k === "int" ? "整數" : "數字";
      if (typeof raw === "boolean") return bad("「" + name + "」要是數字（收到 " + (raw ? "True" : "False") + "）");
      num = pyFloat(raw);
      /* Python: int() of nan/inf/1.5 all fail as "an integer"; a float setting accepts the parse of nan/inf and then refuses it as "finite". */
      if (num === null || (k === "int" && (isNaN(num) || !isFinite(num) || num !== Math.floor(num)))) return bad("「" + name + "」要是" + word + "（收到 " + repr(raw) + "）");
      if (!isFinite(num)) return bad("「" + name + "」要是有限的數字（收到 " + repr(raw) + "）");   // NaN is not finite either
      if ((o.min !== null && num < o.min) || (o.max !== null && num > o.max))
        return bad("「" + name + "」要在 " + pyStr(o.min) + " 到 " + pyStr(o.max) + " 之間（收到 " + (k === "float" ? pyFloatStr(num) : num) + "）");
      return { ok: true, value: num };
    }
    if (k === "choice") {
      s = trim(raw).toLowerCase();
      for (var i = 0; i < o.choices.length; i++) if (String(o.choices[i]).toLowerCase() === s) return { ok: true, value: o.choices[i] };
      return bad("「" + name + "」只能選：" + o.choices.join("、") + "（收到 " + repr(raw) + "）");
    }
    if (k === "color") {
      s = trim(raw).toLowerCase();
      if (s && !/^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/.test(s)) return bad("「" + name + "」要是顏色碼，例如 #0f766e（留空 = 預設）；收到 " + repr(raw));
      return { ok: true, value: s };
    }
    if (k === "list") {
      var items = (Array.isArray(raw) ? raw : String(raw).split(/[,\s]+/)).map(function (x) { return trim(x); }).filter(Boolean);
      var unknown = o.choices.length ? items.filter(function (x) { return o.choices.indexOf(x) < 0; }) : [];
      if (unknown.length) return bad("「" + name + "」不認得：" + unknown.join("、") + "；可用：" + o.choices.join("、"));
      return { ok: true, value: items };
    }
    if (k === "map") {
      var pairs = [], j;
      if (raw && typeof raw === "object" && !Array.isArray(raw)) Object.keys(raw).forEach(function (key) { pairs.push([trim(key), trim(raw[key])]); });
      else {
        var chunks = String(raw).split(/[,;\n]/).map(trim).filter(Boolean);
        for (j = 0; j < chunks.length; j++) {
          var eq = chunks[j].indexOf("=");
          if (eq < 0) return bad("「" + name + "」格式是 名稱=值，用逗號分隔（錯在 " + repr(chunks[j]) + "）");
          pairs.push([trim(chunks[j].slice(0, eq)), trim(chunks[j].slice(eq + 1))]);
        }
      }
      var badKeys = o.key_choices.length ? pairs.filter(function (p) { return o.key_choices.indexOf(p[0]) < 0; }).map(function (p) { return p[0]; }) : [];
      if (badKeys.length) return bad("「" + name + "」不認得的名稱：" + badKeys.join("、") + "；可用：" + o.key_choices.join("、"));
      var badValues = o.choices.length ? pairs.filter(function (p) { return o.choices.indexOf(p[1]) < 0; }).map(function (p) { return p[1]; }) : [];
      if (badValues.length) return bad("「" + name + "」的值只能是：" + o.choices.join("、") + "（錯在 " + badValues.join("、") + "）");
      var out = {};
      pairs.forEach(function (p) { out[p[0]] = p[1]; });
      return { ok: true, value: out };
    }
    if (k === "regex") {
      s = String(raw);
      if (s.length > o.maxlen) return bad("「" + name + "」太長（上限 " + o.maxlen + " 字元）");
      try { new RegExp(s); } catch (e) { return bad("「" + name + "」不是合法的正規表示式"); }
      return { ok: true, value: s };
    }
    if (k === "url") {
      s = trim(raw);
      if (s === "") return { ok: true, value: "" };
      var u = splitUrl(s), loopback = u.host === "localhost" || u.host === "127.0.0.1" || u.host === "::1";
      if ((u.scheme !== "http" && u.scheme !== "https") || !u.host || (u.scheme === "http" && !loopback))
        return bad("「" + name + "」要是 https:// 開頭的網址（只有本機 localhost 可以用 http）；收到 " + repr(raw));
      if (u.user || u.password) return bad("「" + name + "」不要把帳密寫在網址裡");
      if (s.length > o.maxlen) return bad("「" + name + "」太長（上限 " + o.maxlen + " 字元）");
      return { ok: true, value: s };
    }
    s = String(raw);
    if (s.length > o.maxlen) return bad("「" + name + "」太長（上限 " + o.maxlen + " 字元）");
    return { ok: true, value: k === "secret" ? s.trim() : s };
  }

  function optText(o, value) {
    if (o.kind === "secret") return "";
    if (o.kind === "bool") return value ? "開" : "關";
    if (o.kind === "list") return value.join(", ");
    if (o.kind === "map") return Object.keys(value).map(function (key) { return key + "=" + value[key]; }).join(", ");
    return valueStr(o, value).replace(/\n/g, "\\n");
  }

  /* zinc/config.py: mask(). Counts characters the way Python does (an emoji is one, not two). */
  function maskKey(key) {
    var cs = Array.from(String(key || ""));
    if (!cs.length) return "（未設定）";
    return cs.length > 10 ? cs.slice(0, 4).join("") + "…" + cs.slice(-4).join("") : new Array(cs.length + 1).join("•");
  }

  function optDisplay(o, value, width) {
    var w = width || 28, text;
    if (o.kind === "secret") text = maskKey(value);
    else if (o.kind === "bool") text = value ? "開" : "關";
    else if (o.kind === "list" || o.kind === "map") text = optText(o, value) || "（空）";
    else text = valueStr(o, value) !== "" ? valueStr(o, value).replace(/\n/g, "\\n") : "（空）";
    var cs = Array.from(text);
    return cs.length <= w ? text : cs.slice(0, w - 1).join("") + "…";
  }

  function sameValue(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

  function optionsFor(data, level, query) {
    var rank = data.levels.map(function (l) { return l[0]; }).indexOf(level), q = String(query || "").trim().toLowerCase();
    return data.options.filter(function (o) {
      if (data.levels.map(function (l) { return l[0]; }).indexOf(o.level) > rank) return false;
      return !q || (o.key + " " + o.label + " " + o.help + " " + data.groups[o.group]).toLowerCase().indexOf(q) >= 0;
    });
  }

  function levelLabel(data, level) { return data.levels.filter(function (l) { return l[0] === level; })[0][1]; }

  /* Python's round(): halves go to the even number (round(2.5) is 2, round(3.5) is 4) */
  function pyRound(x) {
    var f = Math.floor(x), d = x - f;
    return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1);
  }

  /* zinc/view.py: spark */
  function spark(values) {
    var peak = Math.max.apply(null, values.concat([0]));
    if (peak === 0) return new Array(values.length + 1).join(SPARK.charAt(0));
    return values.map(function (v) { return v <= 0 ? SPARK.charAt(0) : SPARK.charAt(Math.max(1, pyRound((v / peak) * 7))); }).join("");
  }

  /* zinc/view.py: bars. Longest first; what is beyond `top` is folded into "other". */
  function bars(counts, width, top) {
    width = width || 12; top = top || 5;
    var items = Object.keys(counts).map(function (k) { return [k, counts[k]]; }).sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0); });
    if (items.length > top) {
      var rest = 0;
      items.slice(top).forEach(function (x) { rest += x[1]; });
      items = items.slice(0, top).concat([["other", rest]]);
    }
    var peak = Math.max.apply(null, items.map(function (x) { return x[1]; }).concat([0])), labelW = Math.max.apply(null, items.map(function (x) { return x[0].length; }).concat([0]));
    return items.filter(function (x) { return x[1] > 0; }).map(function (x) {
      return x[0] + new Array(labelW - x[0].length + 1).join(" ") + " " + new Array(Math.max(1, Math.ceil((x[1] / peak) * width)) + 1).join("█") + " " + x[1];
    });
  }

  function stateLabel(link) {
    if (link.status === "dead") return "✝ 死亡";
    if (link.status === "live" && link.startsIn > 0) return "⏳ 未開放";
    if (link.status === "soft") return "◐ 軟死";
    if (link.maxOpens && link.opens >= link.maxOpens) return "◍ 額滿";
    if (link.status === "paused") return "⏸ 暫停";
    return "● 運作";
  }

  function detailLines(link, graceNote, geoTable) {
    var L = [], url = urlOf(link);
    L.push(url || "（沒有公開網址）");
    if (link.label) L.push("📛 " + link.label);
    var flags = [];
    if (link.hasPassword) flags.push("🔒 有密碼");
    if (link.maxPasses) flags.push("🎟 通關上限 " + link.maxPasses);
    if (link.startsIn > 0) flags.push("⏳ 開放於 " + link.startsText);
    if (flags.length) L.push(flags.join("　"));
    L.push("玩法 " + link.mode + "　剩餘 " + fmtRemaining(link.status === "soft" ? link.graceLeft : link.remaining) + (link.maxOpens ? "　上限 " + link.maxOpens + " 人" : "") +
      (link.locale ? "　🌐 自適應語系" : ""));
    L.push("", "目標");
    link.variants.forEach(function (v) { L.push("  " + v.name + "  " + (v.url || "💀 陷阱門") + (v.weight > 1 ? "  ×" + v.weight : "")); });
    link.geoRules.forEach(function (r) {
      L.push("  📍" + r.match);
      r.variants.forEach(function (v) { L.push("     " + v.name + "  " + (v.url || "💀 陷阱門")); });
    });
    link.routeRules.forEach(function (r) {
      L.push("  " + (r.kind === "lang" ? "🈯" : "📱") + r.kind + ":" + r.match);
      r.variants.forEach(function (v) { L.push("     " + v.name + "  " + (v.url || "💀 陷阱門")); });
    });
    L.push("", "統計", "  開啟 " + link.opens + "　不重複 " + link.uniques + "　通關 " + link.passes + "　機器人 " + link.bots);
    if (link.uniques) L.push("  轉換率 " + Math.floor((link.passUniques * 100) / link.uniques) + "%（通關的不重複訪客 / 不重複訪客）");
    L.push("  近 20 分鐘 " + spark(link.spark));
    var continents = {}, countries = link.countries;
    Object.keys(countries).forEach(function (c) { var k = (geoTable || CONTINENT_OF)[c] || "unknown"; continents[k] = (continents[k] || 0) + countries[c]; });
    if (Object.keys(continents).length) {
      L.push("", "地區（不重複訪客）");
      bars(continents, 12, 7).forEach(function (x) { L.push("  " + x); });
      L.push("");
      bars(countries).forEach(function (x) { L.push("  " + x); });
    }
    L.push("", "安全檢查", "  ✅ 未發現威脅　已檢查：僅內建基礎檢查");
    if (graceNote) L.push("", graceNote);
    return L;
  }

  /* the little checklist next to the screen: which tasks the visitor has done, from what they actually did */
  /* one condition from missions.json: {"min": n} and {"has": x} for numbers and lists, anything else must be equal */
  function fits(value, want) {
    if (want !== null && typeof want === "object") {
      if ("min" in want) return value >= want.min;
      return Array.isArray(value) && value.indexOf(want.has) >= 0;
    }
    return value === want;
  }
  /* which of `missions` ([{id, on, where}]) the visitor has done, from what they actually did; the order is the list's */
  function missionsDone(events, missions) {
    return missions.filter(function (m) {
      return events.some(function (e) {
        return e.name === m.on && Object.keys(m.where || {}).every(function (k) { return fits(e[k], m.where[k]); });
      });
    }).map(function (m) { return m.id; });
  }

  /* what a new link is made of, in the words missions.json asks about */
  function factsOf(built) {
    var sp = built.spec, all = [sp.variants].concat(sp.geoRules.map(function (r) { return r.variants; }), sp.routeRules.map(function (r) { return r.variants; }));
    var some = function (test) { return all.some(function (g) { return g.some(test); }); };
    var continent = function (r) { return ["asia", "europe", "africa", "oceania", "north-america", "south-america", "antarctica"].indexOf(r.match) >= 0; };
    return { mode: sp.mode, targets: sp.variants.length, weighted: some(function (v) { return v.weight > 1; }), trap: some(function (v) { return v.url === ""; }),
      country: sp.geoRules.some(function (r) { return !continent(r); }), continent: sp.geoRules.some(continent),
      lang: sp.routeRules.some(function (r) { return r.kind === "lang"; }), device: sp.routeRules.some(function (r) { return r.kind === "device"; }),
      named: !!sp.label, password: !!sp.hasPassword, passLimit: sp.maxPasses > 0, scheduled: !!sp.startsAt, capped: built.cap !== null,
      ttlMinutes: built.ttl === null ? null : built.ttl / 60, override: Object.keys(sp.options).length > 0 };
  }

  /* a QR-looking picture: three corner squares and a pattern from the link id. It is a picture of a QR code, not one. */
  function fakeQr(seed, size) {
    var n = size || 21, grid = [], h = 2166136261, y, x;
    for (var i = 0; i < seed.length; i++) { h ^= seed.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    var next = function () { h ^= h << 13; h >>>= 0; h ^= h >>> 17; h ^= h << 5; h >>>= 0; return h; };
    var finder = function (fx, fy) {
      for (y = 0; y < 7; y++) for (x = 0; x < 7; x++) grid[(fy + y) * n + fx + x] = (x === 0 || y === 0 || x === 6 || y === 6 || (x > 1 && x < 5 && y > 1 && y < 5)) ? 1 : 0;
    };
    for (y = 0; y < n * n; y++) grid[y] = next() % 2;
    for (y = 0; y < 8; y++) for (x = 0; x < 8; x++) { grid[y * n + x] = 0; grid[y * n + n - 8 + x] = 0; grid[(n - 8 + y) * n + x] = 0; }
    finder(0, 0); finder(n - 7, 0); finder(0, n - 7);
    var rows = [];
    for (y = 0; y < n; y += 2) {
      var line = "";
      for (x = 0; x < n; x++) { var a = grid[y * n + x], b = y + 1 < n ? grid[(y + 1) * n + x] : 0; line += a && b ? "█" : a ? "▀" : b ? "▄" : " "; }
      rows.push(line);
    }
    return rows;
  }

  /* ============================================================ the screen */
  function mount(host, data, hooks) {
    var doc = host.ownerDocument, H = hooks || {};
    var rng = H.rng || Math.random;
    var S = { links: [], sel: 0, settings: {}, modal: null, events: [], toasts: [], clock: 0 };
    data.options.forEach(function (o) { S.settings[o.key] = JSON.parse(JSON.stringify(o.default)); });
    var optByKey = {};
    data.options.forEach(function (o) { optByKey[o.key] = o; });

    var el = function (tag, cls, text) { var n = doc.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
    var emit = function (name, extra) { var e = extra || {}; e.name = name; S.events.push(e); if (H.onEvent) H.onEvent(name, e, S.events); };

    /* ---------- links ---------- */
    function blankLink(extra) {
      var l = { id: "", host: "", token: "", label: "", mode: "plain", variants: [], remaining: null, graceLeft: 0, maxOpens: 0, opens: 0, uniques: 0, passes: 0,
        bots: 0, passUniques: 0, status: "live", hasPassword: false, maxPasses: 0, locale: false, geoRules: [], routeRules: [], options: {}, startsIn: 0, startsText: "", message: "", spark: [], countries: {} };
      for (var i = 0; i < 20; i++) l.spark.push(0);
      Object.keys(extra || {}).forEach(function (k) { l[k] = extra[k]; });
      return l;
    }
    function seedLinks() {
      S.links = [
        blankLink({ id: "a3f1", host: "quiet-fox-lake-dew", token: "kR3x9QmZpL2w", label: "promo", mode: "count", remaining: 23 * 60 + 41, opens: 14, uniques: 12, passes: 5,
          passUniques: 4, bots: 1, variants: [{ name: "A", url: "https://example.com/launch", weight: 1 }],
          spark: [0, 0, 1, 0, 2, 1, 0, 0, 3, 1, 0, 2, 1, 0, 0, 1, 4, 2, 1, 1], countries: { TW: 6, JP: 2, US: 3, DE: 1 } }),
        blankLink({ id: "b72c", host: "mild-owl-tree-sky", token: "Xq7Lw2NfD9sA", label: "note", mode: "note", status: "soft", graceLeft: 9, remaining: 0, opens: 4, uniques: 3,
          variants: [{ name: "A", url: "https://example.org/", weight: 1 }], message: "hi", spark: [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 1, 0, 0], countries: { TW: 2, US: 1 } })
      ];
      S.sel = 0;
    }
    var current = function () { return S.links[S.sel] || null; };
    var shortHost = function (l) { var h = l.host || "（未連線）"; return h.length <= 26 ? h : h.slice(0, 25) + "…"; };

    /* ---------- toasts ---------- */
    var toastBox;
    function notify(text, kind, seconds) {
      var t = el("div", "sim-toast" + (kind ? " " + kind : ""), text);
      toastBox.appendChild(t);
      while (toastBox.children.length > 4) toastBox.removeChild(toastBox.firstChild);
      var gone = function () { if (t.parentNode) t.parentNode.removeChild(t); };
      setTimeout(gone, (seconds || 5) * 1000);
      t.addEventListener("click", gone);
    }

    /* ---------- skeleton ---------- */
    host.textContent = "";
    var top = el("div", "sim-top");
    var layout = el("div", "sim-layout");
    var listBox = el("div", "sim-list");
    listBox.setAttribute("role", "listbox");
    listBox.setAttribute("aria-label", "連結");
    var head = el("div", "sim-row sim-head");
    ["#", "網域", "名稱", "玩法", "人", "狀態", "剩餘"].forEach(function (h, i) { head.appendChild(el("span", "c" + i, h)); });
    var rowsBox = el("div", "sim-rows");
    listBox.appendChild(head); listBox.appendChild(rowsBox);
    var side = el("div", "sim-side"), detail = el("pre", "sim-detail");
    side.appendChild(detail);
    layout.appendChild(listBox); layout.appendChild(side);
    var foot = el("div", "sim-foot");
    toastBox = el("div", "sim-toasts");
    toastBox.setAttribute("role", "status");
    toastBox.setAttribute("aria-live", "polite");
    var modalBox = el("div", "sim-modal-layer");
    host.appendChild(top); host.appendChild(layout); host.appendChild(foot); host.appendChild(toastBox); host.appendChild(modalBox);

    function renderFoot() {
      foot.textContent = "";
      data.keys.forEach(function (k) {
        var b = el("button", "sim-key"), kd = el("kbd", "", k.key === "ctrl+q" ? "^q" : k.key);
        b.type = "button";
        b.setAttribute("data-action", k.action);
        b.appendChild(kd); b.appendChild(doc.createTextNode(" " + k.label));
        b.addEventListener("click", function () { if (!S.modal) { run(k.action); host.focus(); } });
        foot.appendChild(b);
      });
    }

    function render() {
      var live = 0, total = 0;
      S.links.forEach(function (l) { if (l.status === "live") live++; total += l.uniques; });
      top.textContent = " zinc · 長連結　運作 " + live + " · 總人數 " + total;
      rowsBox.textContent = "";
      if (!S.links.length) {
        rowsBox.appendChild(el("p", "sim-empty", "（還沒有連結）"));
      }
      S.links.forEach(function (l, i) {
        var r = el("div", "sim-row" + (i === S.sel ? " sel" : ""));
        r.setAttribute("role", "option");
        r.setAttribute("aria-selected", i === S.sel ? "true" : "false");
        [l.id.slice(0, 4), shortHost(l), l.label.slice(0, 10), l.mode, String(l.uniques), stateLabel(l), fmtRemaining(l.status === "soft" ? l.graceLeft : l.remaining)]
          .forEach(function (t, c) { r.appendChild(el("span", "c" + c, t)); });
        r.addEventListener("click", function () { S.sel = i; render(); host.focus(); });
        rowsBox.appendChild(r);
      });
      var l = current();
      detail.textContent = l ? detailLines(l, l.status === "soft" ? "軟死中：訪客看到墓碑。按 e 可復活。" : "", data.geo.countries).join("\n")
        : "按 n 新增第一條長連結。\n\n每條連結 = 一個臨時的 trycloudflare 網址。";
    }

    /* ---------- actions (the same names as ZincApp.BINDINGS) ---------- */
    var actions = {
      new: function () { openForm("new"); },
      clone: function () { if (current()) openForm("clone"); },
      edit: function () {
        var l = current();
        if (!l) return;
        if (l.status === "dead") { notify("這條連結已經結束，不能改（可以按 y 複製一條新的）", "warn"); return; }
        openForm("edit");
      },
      soft: function () {
        var l = current();
        if (!l) return;
        l.status = "soft"; l.graceLeft = S.settings.grace_s;
        notify("軟銷毀：訪客會看到墓碑，" + S.settings.grace_s + " 秒後隧道關閉（按 e 可復活）");
        emit("soft"); render();
      },
      hard: function () {
        var l = current();
        if (!l) return;
        openConfirm("硬銷毀會立刻殺掉隧道，訪客看到的是 Cloudflare 的錯誤頁。", "硬銷毀", function () { l.status = "dead"; l.remaining = 0; emit("hard"); render(); });
      },
      extend: function () {
        var l = current();
        if (!l || l.status === "dead") return;
        var revived = l.status === "soft";
        if (l.remaining !== null) l.remaining += 600;
        if (l.status === "soft") { l.status = "live"; l.remaining = Math.max(l.remaining, 600); }
        emit("extended", { revived: revived }); render();
      },
      pause: function () {
        var l = current();
        if (!l || l.status === "dead" || l.status === "soft") return;
        l.status = l.status === "paused" ? "live" : "paused";
        emit("paused", { paused: l.status === "paused" }); render();
      },
      copy: function () { var l = current(); if (l && urlOf(l)) notify("已複製：" + urlOf(l)); },
      qr: function () { var l = current(); if (l && urlOf(l)) openQr(l); },
      save: function () { var l = current(); if (l && urlOf(l)) notify("已存：./zinc-" + l.id + ".png（和同名 .svg）", "", 8); },
      rescan: function () { if (current()) notify("重新掃描並檢查中…"); },
      export: function () { var l = current(); if (l) notify("已匯出：\n./zinc-" + l.id + "-hits.csv\n./zinc-" + l.id + "-summary.json", "", 10); },
      keys: function () { openSettings(); },
      quit: function () { notify("（這只是示範：真的 zinc 會在這裡結束。）", "warn"); }
    };
    function run(name) { if (actions[name]) { actions[name](); emit("pressed", { action: name }); } }

    /* ---------- modal plumbing ---------- */
    function openModal(title, build) {
      closeModal(true);
      var dlg = el("div", "sim-dialog");
      dlg.setAttribute("role", "dialog");
      dlg.setAttribute("aria-modal", "true");
      dlg.setAttribute("aria-label", title);
      S.modal = { dlg: dlg, title: title };
      build(dlg);
      modalBox.appendChild(dlg);
      host.classList.add("has-modal");
      var first = dlg.querySelector("input:not([disabled]),select,button");
      if (first) first.focus();
    }
    function closeModal(quiet) {
      if (!S.modal) return;
      modalBox.textContent = "";
      S.modal = null;
      host.classList.remove("has-modal");
      if (!quiet) host.focus();
    }
    function field(parent, label, input, note) {
      var wrap = el("label", "sim-field");
      wrap.appendChild(el("span", "sim-label", label + (note || "")));
      wrap.appendChild(input);
      parent.appendChild(wrap);
      return input;
    }
    function buttons(parent, specs) {
      var row = el("div", "sim-buttons");
      specs.forEach(function (s) {
        var b = el("button", "sim-btn" + (s.cls ? " " + s.cls : ""), s.text);
        b.type = "button"; b.setAttribute("data-id", s.id);
        b.addEventListener("click", s.fn);
        row.appendChild(b);
      });
      parent.appendChild(row);
    }

    function openConfirm(text, yes, onYes) {
      openModal("確認", function (d) {
        d.appendChild(el("p", "sim-confirm", text));
        buttons(d, [{ id: "yes", text: yes, cls: "danger", fn: function () { closeModal(); onYes(); } }, { id: "no", text: "取消", fn: function () { closeModal(); } }]);
      });
    }

    function openQr(l) {
      openModal("QR", function (d) {
        d.classList.add("qr");
        var pre = el("pre", "sim-qr", fakeQr(l.id + l.token).join("\n"));
        pre.setAttribute("aria-label", "QR 示意圖（掃不了）");
        d.appendChild(pre);
        d.appendChild(el("p", "sim-qrurl", urlOf(l)));
        d.appendChild(el("p", "sim-qrnote", "（這是示意圖，掃不了。真的 zinc 會畫出可以掃的 QR。）"));
        buttons(d, [{ id: "save", text: "s 存成 PNG/SVG", fn: function () { run("save"); } }, { id: "back", text: "esc 返回", fn: function () { closeModal(); } }]);
      });
      emit("qr");
    }

    /* ---------- the new-link form ---------- */
    function openForm(kind) {
      var cur = current(), edit = kind === "edit", form = data.form, S0 = S.settings;
      var pre = kind === "new" ? {} : {
        targets: formatTargets(cur.variants), mode: cur.mode, message: cur.message, geo: formatRules(cur.geoRules, cur.routeRules), ovr: formatOverrides(cur.options),
        locale: cur.locale, name: cur.label, passes: cur.maxPasses ? String(cur.maxPasses) : "", starts: "" };
      openModal(form.titles[kind], function (d) {
        d.classList.add("wide");
        d.appendChild(el("h3", "sim-title", form.titles[kind]));
        var scroll = el("div", "sim-fields"), adv = null, inputs = {};
        form.fields.forEach(function (f) {
          var parent = scroll;
          if (f.advanced) {
            if (!adv) {
              adv = doc.createElement("details");
              adv.className = "sim-coll";
              adv.appendChild(el("summary", "", form.group));
              scroll.appendChild(adv);
            }
            parent = adv;
          }
          var input, note = edit && f.edit_note ? f.edit_note : "";
          if (f.widget === "select") {
            input = doc.createElement("select");
            data.modes.forEach(function (m) { var o = el("option", "", m[0]); o.value = m[1]; input.appendChild(o); });
            input.value = pre.mode || S0.default_mode;
          } else if (f.widget === "switch") {
            input = doc.createElement("input"); input.type = "checkbox"; input.setAttribute("role", "switch");
            input.checked = !!pre.locale;
          } else {
            input = doc.createElement("input"); input.type = f.password ? "password" : "text"; input.autocomplete = "off"; input.spellcheck = false;
            if (f.placeholder) input.placeholder = f.placeholder;
            var v = pre[f.id];
            if (kind === "new" || kind === "clone") {
              if (f.id === "ttl") v = S0.default_ttl_min === 0 ? "" : String(S0.default_ttl_min);
              if (f.id === "maxo") v = S0.default_max_opens === 0 ? "" : String(S0.default_max_opens);
            } else if (edit && f.id === "ttl") v = cur.remaining === null ? "" : String(Math.ceil(cur.remaining / 60));
            else if (edit && f.id === "maxo") v = cur.maxOpens ? String(cur.maxOpens) : "";
            else if (edit && f.id === "token") v = cur.token;
            input.value = v || "";
            if (edit && f.locked_when_editing) input.disabled = true;
          }
          input.id = "sim-f-" + f.id;
          inputs[f.id] = input;
          field(parent, f.label, input, note);
          if (f.widget === "switch") parent.lastChild.classList.add("inline");
        });
        if (kind !== "new") { var any = ["name", "passes", "token"].some(function (k) { return inputs[k] && inputs[k].value; }); if (any && adv) adv.open = true; }
        d.appendChild(scroll);
        var err = el("p", "sim-err");
        err.setAttribute("role", "alert");
        d.appendChild(err);
        var okText = form.buttons[0].labels[edit ? 0 : 1], cancelText = form.buttons[1].labels[0];
        var submit = function () {
            var values = {};
            Object.keys(inputs).forEach(function (k) { values[k] = inputs[k].type === "checkbox" ? inputs[k].checked : inputs[k].value; });
            values.mode = inputs.mode.value;
            var built;
            try { built = buildFromForm(values, data, Date.now() / 1000); } catch (e) {
              err.textContent = "✗ " + e.message;
              var bad = e.field && inputs[e.field];
              if (bad) { if (adv && adv.contains(bad)) adv.open = true; bad.focus(); }
              return;
            }
            closeModal();
            if (edit) updateLink(cur, built); else createLink(built, kind === "clone");
        };
        S.modal.submit = submit;                                            // Enter in any text field = the create/save button (zinc/tui.py: NewLink.on_input_submitted)
        buttons(d, [
          { id: "ok", text: okText, cls: "ok", fn: submit },
          { id: "cancel", text: cancelText, fn: function () { closeModal(); } }
        ]);
      });
    }

    function createLink(built, clone) {
      var sp = built.spec;
      notify("建立中：掃描目標、安全檢查、開隧道…", "", 4);
      setTimeout(function () {
        var l = blankLink({ id: ("0000000" + Math.floor(rng() * 4294967296).toString(16)).slice(-8), host: H.makeHost ? H.makeHost(rng) : "quiet-fox-lake-dew",
          token: sp.token || makeToken(S.settings.token_length, rng), label: sp.label, mode: sp.mode, variants: sp.variants, message: sp.message,
          geoRules: sp.geoRules, routeRules: sp.routeRules, options: sp.options, startsIn: sp.startsAt ? Math.max(1, Math.round(sp.startsAt - Date.now() / 1000)) : 0,
          startsText: sp.startsAt ? stamp(sp.startsAt) : "", locale: sp.locale, hasPassword: sp.hasPassword, maxPasses: sp.maxPasses, remaining: built.ttl, maxOpens: built.cap || 0 });
        S.links.push(l);
        S.sel = S.links.length - 1;
        var url = urlOf(l);
        notify(S.settings.auto_copy ? "已建立並複製：" + url : "已建立：" + url + "（按 c 複製）", "", 8);
        var facts = factsOf(built);
        facts.customToken = !!sp.token; facts.token = l.token; facts.clone = !!clone;
        emit("created", facts);
        render();
      }, 700);
    }
    function updateLink(l, built) {
      var sp = built.spec;
      l.variants = sp.variants; l.mode = sp.mode; l.message = sp.message; l.geoRules = sp.geoRules; l.routeRules = sp.routeRules; l.options = sp.options;
      l.locale = sp.locale; l.label = sp.label; l.maxPasses = sp.maxPasses;
      if (sp.startsAt) { l.startsIn = Math.max(1, Math.round(sp.startsAt - Date.now() / 1000)); l.startsText = stamp(sp.startsAt); }
      if (sp.hasPassword) l.hasPassword = true;
      notify("已更新，網址、暗號和統計都沒變", "", 6);
      emit("edited"); render();
    }

    /* ---------- settings ---------- */
    function openSettings() {
      openModal("設定", function (d) {
        d.classList.add("wide");
        var level = "basic", query = "", key = null, draft = {}, usedPreset = false;
        var valueOf = function (k) { return Object.prototype.hasOwnProperty.call(draft, k) ? draft[k] : S.settings[k]; };
        var row2 = el("div", "sim-row2");
        var levelSel = doc.createElement("select"); levelSel.id = "sim-level"; levelSel.setAttribute("aria-label", "層級");
        data.levels.forEach(function (l) { var o = el("option", "", l[1]); o.value = l[0]; levelSel.appendChild(o); });
        var search = doc.createElement("input"); search.type = "search"; search.placeholder = "搜尋設定（名稱或說明）"; search.id = "sim-search"; search.autocomplete = "off";
        row2.appendChild(levelSel); row2.appendChild(search);
        var list = el("div", "sim-opts"); list.setAttribute("role", "listbox"); list.setAttribute("aria-label", "設定"); list.tabIndex = 0;
        var help = el("div", "sim-help"), msg = el("p", "sim-msg");
        var row3 = el("div", "sim-row2"), valueBox = doc.createElement("input"); valueBox.id = "sim-value"; valueBox.autocomplete = "off";
        var reset = el("button", "sim-btn", "還原預設"); reset.type = "button"; reset.setAttribute("data-id", "reset");
        row3.appendChild(valueBox); row3.appendChild(reset);
        var row4 = el("div", "sim-row2"), presetSel = doc.createElement("select"); presetSel.id = "sim-preset"; presetSel.setAttribute("aria-label", "預設組合");
        var blank = el("option", "", "預設組合…"); blank.value = ""; presetSel.appendChild(blank);
        data.presets.forEach(function (p) { var o = el("option", "", p.name + "　" + p.desc); o.value = p.name; presetSel.appendChild(o); });
        var apply = el("button", "sim-btn", "套用組合"); apply.type = "button"; apply.setAttribute("data-id", "apply-preset");
        row4.appendChild(presetSel); row4.appendChild(apply);
        d.appendChild(row2); d.appendChild(list); d.appendChild(help); d.appendChild(row3); d.appendChild(msg); d.appendChild(row4);

        var say = function (t, ok) { msg.textContent = t; msg.className = "sim-msg" + (ok ? " ok" : t ? " bad" : ""); };
        function showHelp() {
          help.textContent = "";
          if (!key) { help.textContent = "沒有符合的設定。試試別的關鍵字，或切到「專家」看全部。"; valueBox.value = ""; return; }
          var o = optByKey[key];
          var l1 = el("p", "sim-h1"); l1.appendChild(el("b", "", o.label)); l1.appendChild(doc.createTextNode("　[" + levelLabel(data, o.level) + "]" + (o.per_link ? "　可每條連結單獨設定" : "")));
          var bits = ["預設：" + optDisplay(o, o.default, 40)];
          if (o.choices.length) bits.push("可選：" + o.choices.join(" / "));
          if (o.min !== null || o.max !== null) bits.push("範圍：" + o.min + "–" + o.max);
          if (o.example) bits.push("例：" + o.example);
          help.appendChild(l1); help.appendChild(el("p", "", o.help)); help.appendChild(el("p", "sim-dim", bits.join("　")));
          valueBox.type = o.kind === "secret" ? "password" : "text";
          valueBox.placeholder = o.kind === "secret" ? "（留空 = 不變；要清除請按「還原預設」）" : "";
          valueBox.value = optText(o, valueOf(key));
        }
        function fill() {
          list.textContent = "";
          var opts = optionsFor(data, level, query);
          if (!opts.some(function (o) { return o.key === key; })) key = opts.length ? opts[0].key : null;
          opts.forEach(function (o) {
            var r = el("div", "sim-row" + (o.key === key ? " sel" : ""));
            r.setAttribute("role", "option"); r.setAttribute("aria-selected", o.key === key ? "true" : "false"); r.setAttribute("data-key", o.key);
            r.appendChild(el("span", "c0", (sameValue(valueOf(o.key), o.default) ? "  " : "● ") + o.label));
            r.appendChild(el("span", "c1", optDisplay(o, valueOf(o.key))));
            r.addEventListener("click", function () { commit(); key = o.key; say(""); fill(); });
            list.appendChild(r);
          });
          if (!opts.length) list.appendChild(el("p", "sim-empty", "（沒有符合的設定）"));
          showHelp();
          var selRow = list.querySelector(".sel");
          if (selRow) { var t0 = selRow.offsetTop, h = list.clientHeight; if (t0 < list.scrollTop) list.scrollTop = t0; else if (t0 + selRow.offsetHeight > list.scrollTop + h) list.scrollTop = t0 + selRow.offsetHeight - h; }
        }
        function stage(k, v) {
          if (sameValue(v, S.settings[k])) delete draft[k]; else draft[k] = v;
        }
        function commit() {
          if (!key) return true;
          var o = optByKey[key], raw = valueBox.value;
          if (o.kind === "secret" && !raw.trim()) return true;
          if (raw === optText(o, valueOf(key))) return true;
          var r = coerceOption(o, o.kind === "str" ? raw.replace(/\\n/g, "\n") : raw);
          if (!r.ok) { say("✗ " + r.msg); return false; }
          stage(key, r.value);
          say("✓ 已暫存，按「儲存」才會生效", true);
          return true;
        }
        function cycle() {
          if (!key) return;
          var o = optByKey[key], cur = valueOf(key);
          if (o.kind === "bool") stage(key, !cur);
          else if (o.kind === "choice") stage(key, o.choices[(o.choices.indexOf(cur) + 1) % o.choices.length]);
          else { say("這項請在下方輸入框打字，按 Enter 暫存", true); return; }
          fill(); say("✓ 已暫存，按「儲存」才會生效", true);
        }
        function move(delta) {
          var opts = optionsFor(data, level, query), i = opts.map(function (o) { return o.key; }).indexOf(key);
          if (!opts.length) return;
          if (!commit()) return;
          key = opts[Math.max(0, Math.min(opts.length - 1, i + delta))].key; say(""); fill();
        }
        levelSel.addEventListener("change", function () { level = levelSel.value; fill(); });
        search.addEventListener("input", function () { query = search.value; fill(); });
        valueBox.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); commit(); fill(); } });
        list.addEventListener("keydown", function (e) {
          if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
          else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
          else if (e.key === " ") { e.preventDefault(); cycle(); }
        });
        reset.addEventListener("click", function () { if (!key) return; stage(key, JSON.parse(JSON.stringify(optByKey[key].default))); fill(); say("✓ 已改回預設，按「儲存」才會生效", true); });
        apply.addEventListener("click", function () {
          var name = presetSel.value;
          if (!name) { say("先在左邊選一個預設組合"); return; }
          var p = data.presets.filter(function (x) { return x.name === name; })[0], changed = [];
          Object.keys(p.changes).forEach(function (k) {
            var r = coerceOption(optByKey[k], p.changes[k]);
            if (r.ok && !sameValue(valueOf(k), r.value)) { stage(k, r.value); changed.push(k); }
          });
          fill();
          if (changed.length) usedPreset = true;
          say(changed.length ? "✓ 「" + name + "」改了 " + changed.length + " 項：" + changed.slice(0, 4).map(function (k) { return optByKey[k].label; }).join("、") + (changed.length > 4 ? "…" : "") + "（按「儲存」才生效）"
            : "「" + name + "」跟你目前的設定一樣，沒有要改的", true);
        });
        buttons(d, [
          { id: "ok", text: "儲存", cls: "ok", fn: function () {
            if (!commit()) return;
            var keys = Object.keys(draft);
            keys.forEach(function (k) { S.settings[k] = draft[k]; });
            closeModal();
            if (keys.length) { notify("已儲存 " + keys.length + " 項設定：~/.config/zinc/config.json", "", 6); emit("saved", { keys: keys, preset: usedPreset }); }
            render();
          } },
          { id: "cancel", text: "取消", fn: function () { closeModal(); } }
        ]);
        fill();
      });
      emit("settings");
    }

    /* ---------- keyboard ---------- */
    host.addEventListener("keydown", function (e) {
      if (e.altKey || e.metaKey) return;
      if (S.modal) {
        if (e.key === "Escape") { e.preventDefault(); closeModal(); return; }
        if (e.key === "Enter" && S.modal.submit && e.target.tagName === "INPUT" && e.target.type !== "checkbox") { e.preventDefault(); S.modal.submit(); return; }
        if (e.key === "Tab") {                                              // keep Tab inside the dialog
          var f = Array.prototype.filter.call(S.modal.dlg.querySelectorAll("input,select,button,summary,[tabindex='0']"), function (n) { return !n.disabled && n.offsetParent !== null; });
          if (f.length) {
            var i = f.indexOf(doc.activeElement);
            if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
            else if (!e.shiftKey && (i === f.length - 1 || i < 0)) { e.preventDefault(); f[0].focus(); }
          }
        }
        if (S.modal.title === "QR" && !/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) && (e.key === "q" || e.key === "s")) {
          e.preventDefault();
          if (e.key === "q") closeModal(); else run("save");
        }
        return;
      }
      if (e.target !== host) return;                                        // a focused footer button handles its own keys
      if (e.key === "Escape") { host.blur(); return; }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); S.sel = Math.max(0, Math.min(S.links.length - 1, S.sel + (e.key === "ArrowDown" ? 1 : -1))); render(); return; }
      var hit = data.keys.filter(function (k) { return k.key === "ctrl+q" ? e.ctrlKey && e.key.toLowerCase() === "q" : !e.ctrlKey && e.key === k.key; })[0];
      if (hit) { e.preventDefault(); run(hit.action); }
    });

    /* ---------- time passes ---------- */
    function tick() {
      S.clock++;
      S.links.forEach(function (l) {
        if (l.status === "live" && l.remaining !== null) {
          l.remaining = Math.max(0, l.remaining - 1);
          if (l.remaining === 0) { l.status = "soft"; l.graceLeft = S.settings.grace_s; }
        } else if (l.status === "soft") {
          l.graceLeft = Math.max(0, l.graceLeft - 1);
          if (l.graceLeft === 0) l.status = "dead";
        }
        if (S.clock % 60 === 0) { l.spark.shift(); l.spark.push(0); }
        if (l.startsIn > 0) l.startsIn--;
        if (l.status === "live" && l.startsIn <= 0 && !(l.maxOpens && l.opens >= l.maxOpens) && rng() < 0.04) {
          var c = COUNTRIES[Math.min(COUNTRIES.length - 1, Math.floor(rng() * COUNTRIES.length))], fresh = rng() < 0.8;
          l.opens++; l.spark[19]++;
          if (fresh) { l.uniques++; l.countries[c] = (l.countries[c] || 0) + 1; if (rng() < 0.4) { l.passes++; l.passUniques++; } }
          if (S.settings.toast_on_open) notify("👀 有人打開了 " + shortHost(l) + "（" + c + "）", "", 6);
        }
      });
      render();
    }

    seedLinks();
    renderFoot();
    render();
    return {
      state: S, tick: tick, press: run, notify: notify, reset: function () { closeModal(true); S.events = []; S.clock = 0; data.options.forEach(function (o) { S.settings[o.key] = JSON.parse(JSON.stringify(o.default)); }); seedLinks(); render(); if (H.onEvent) H.onEvent("reset", { name: "reset" }, S.events); },
      focus: function () { host.focus(); }
    };
  }

  /* ============================================================ page wiring */
  function init() {
    var host = document.getElementById("sim");
    if (!host) return;
    var status = document.getElementById("sim-status");
    var setMissions = checklist(document);
    var fail = function () { if (status) status.hidden = false; host.hidden = true; };
    fetch("data/tui.json").then(function (r) { if (!r.ok) throw new Error("tui.json " + r.status); return r.json(); }).then(function (data) {
      var words = root.ZincWords;
      host.hidden = false;
      var sim = mount(host, data, { makeHost: words && words.makeHost, onEvent: function (name, e, events) { setMissions(events); } });
      setMissions([]);
      var visible = true, timer = null;
      var loop = function () { if (!timer) timer = setInterval(function () { if (visible && !document.hidden) sim.tick(); }, 1000); };
      if ("IntersectionObserver" in root) new IntersectionObserver(function (es) { visible = es[0].isIntersecting; }).observe(host);
      loop();
      var again = document.getElementById("sim-reset");
      if (again) again.addEventListener("click", function () { sim.reset(); sim.focus(); });
      var go = document.getElementById("sim-focus");
      if (go) go.addEventListener("click", function () { sim.focus(); });
      Array.prototype.forEach.call(document.querySelectorAll("[data-sim='version']"), function (n) { n.textContent = data.version; });
      host.__zinc = sim;
      var latest = root.__zincLatest;
      if (latest) noteVersion(data.version, latest);
      document.addEventListener("zinc:latest", function (e) { noteVersion(data.version, e.detail); });
    }).catch(fail);
  }

  /* the chapters beside the screen: ticks, the chapter switcher, a badge when a chapter is finished, fireworks when all of them are */
  function checklist(doc) {
    var chapters = Array.prototype.map.call(doc.querySelectorAll(".chapter"), function (box) {
      return { box: box, items: Array.prototype.slice.call(box.querySelectorAll("[data-mission]")), won: false };
    });
    var missions = [], tabs = doc.getElementById("chapter-tabs"), current = 0, finished = false;
    var counter = doc.getElementById("sim-count"), total = doc.getElementById("sim-total"), badge = doc.getElementById("achievement"), timer = null;
    chapters.forEach(function (c) {
      c.items.forEach(function (li) { var d = JSON.parse(li.getAttribute("data-done")); missions.push({ id: li.getAttribute("data-mission"), on: d.on, where: d.where }); });
    });
    var ticked = function (c) { return c.items.filter(function (li) { return li.classList.contains("done"); }).length; };
    var copyInto = function (into, from) {
      Array.prototype.forEach.call(from.childNodes, function (n) {
        var copy = n.cloneNode(true);
        if (copy.setAttribute) copy.setAttribute("data-made", "");       // a copy made by script is not a new sentence to translate
        into.appendChild(copy);
      });
    };
    var show = function () {
      chapters.forEach(function (c, i) {
        c.box.hidden = i !== current;
        var tab = tabs.children[i];
        tab.setAttribute("aria-pressed", i === current ? "true" : "false");
        tab.querySelector(".tab-mark").textContent = c.won ? "✓ " : "";
        tab.querySelector(".tab-count").textContent = ticked(c) + " / " + c.items.length;
      });
      if (counter && chapters[current]) counter.textContent = ticked(chapters[current]) + " / " + chapters[current].items.length;
    };
    if (tabs) {
      chapters.forEach(function (c, i) {
        var b = doc.createElement("button"), name = doc.createElement("span"), mark = doc.createElement("span"), count = doc.createElement("span");
        b.type = "button"; b.className = "seg-b";
        name.className = "tab-name"; mark.className = "tab-mark"; count.className = "tab-count";
        name.appendChild(mark);
        copyInto(name, c.box.querySelector("h4"));                        // the group's own title, in both languages
        b.appendChild(name); b.appendChild(count);
        b.addEventListener("click", function () { current = i; show(); });
        tabs.appendChild(b);
      });
    }
    var award = function (c) {
      if (!badge) return;
      var name = doc.getElementById("achievement-name");
      name.textContent = "";
      copyInto(name, c.box.querySelector(".badge-name"));
      badge.classList.add("on");
      clearTimeout(timer);
      timer = setTimeout(function () { badge.classList.remove("on"); }, 6000);
    };
    return function (events) {
      var done = missionsDone(events, missions), fresh = null;
      chapters.forEach(function (c) {
        c.items.forEach(function (li) { li.classList.toggle("done", done.indexOf(li.getAttribute("data-mission")) >= 0); });
        var full = ticked(c) === c.items.length;
        if (full && !c.won) fresh = c;
        c.won = full;
        c.box.classList.toggle("won", full);
      });
      if (total) total.textContent = done.length + " / " + missions.length;
      if (tabs) show();
      if (fresh) award(fresh);
      var all = missions.length > 0 && done.length === missions.length;
      var poem = doc.getElementById("poem");
      if (poem) poem.classList.toggle("on", all);
      if (all && !finished) fireworks(doc.getElementById("fireworks"));
      finished = all;
    };
  }

  function fireworks(canvas) {
    if (!canvas || !canvas.getContext || (root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches)) return;
    var g = canvas.getContext("2d"), w = canvas.width = root.innerWidth, h = canvas.height = root.innerHeight, sparks = [], frame = 0;
    var colours = ["#e11d48", "#f59e0b", "#10b981", "#3b82f6", "#a855f7"];
    canvas.classList.add("on");
    var step = function () {
      if (frame % 18 === 0 && frame < 110) {
        var x = w * (0.2 + Math.random() * 0.6), y = h * (0.15 + Math.random() * 0.35), colour = colours[(frame / 18) % colours.length];
        for (var i = 0; i < 48; i++) { var a = (i / 48) * Math.PI * 2, v = 2 + Math.random() * 3; sparks.push({ x: x, y: y, dx: Math.cos(a) * v, dy: Math.sin(a) * v, life: 60, c: colour }); }
      }
      g.clearRect(0, 0, w, h);
      sparks = sparks.filter(function (p) { return p.life > 0; });
      sparks.forEach(function (p) { p.x += p.dx; p.y += p.dy; p.dy += 0.06; p.life--; g.globalAlpha = p.life / 60; g.fillStyle = p.c; g.fillRect(p.x, p.y, 3, 3); });
      if (++frame < 180) root.requestAnimationFrame(step); else canvas.classList.remove("on");
    };
    root.requestAnimationFrame(step);
  }

  /* is version `a` newer than `b`? Dotted numbers, optionally with a pre-release the way Python spells it ("0.2.0b1", "0.2.0rc2");
     a pre-release comes before the release it leads to (0.2.0b1 < 0.2.0), and a < b < rc. Anything else is "not newer". */
  var VERSION = /^(\d+(?:\.\d+){0,3})(?:(a|b|rc)(\d+))?$/;
  var PRE = { a: 0, b: 1, rc: 2 };
  function isNewer(a, b) {
    if (typeof a !== "string" || typeof b !== "string") return false;
    var p = VERSION.exec(a), q = VERSION.exec(b);
    if (!p || !q) return false;
    var x = p[1].split(".").map(Number), y = q[1].split(".").map(Number);
    for (var i = 0; i < Math.max(x.length, y.length); i++) {
      var d = (x[i] || 0) - (y[i] || 0);
      if (d !== 0) return d > 0;
    }
    if (!p[2] || !q[2]) return !p[2] && !!q[2];                          // the release is newer than its own pre-release; two releases are equal
    if (PRE[p[2]] !== PRE[q[2]]) return PRE[p[2]] > PRE[q[2]];
    return Number(p[3]) > Number(q[3]);
  }

  function noteVersion(shown, latest) {
    var box = document.getElementById("sim-newer");
    if (!box || !isNewer(latest, shown)) return;
    Array.prototype.forEach.call(box.querySelectorAll("[data-sim='latest']"), function (n) { n.textContent = latest; });
    box.hidden = false;
  }

  var api = { makeToken: makeToken, fmtRemaining: fmtRemaining, quoteToken: quoteToken, urlOf: urlOf, validateToken: validateToken, parseTargets: parseTargets,
    buildFromForm: buildFromForm, parseRules: parseRules, parseStart: parseStart, parseOverrides: parseOverrides, formatTargets: formatTargets, formatRules: formatRules,
    formatOverrides: formatOverrides, repr: repr, pyFloat: pyFloat, pyRound: pyRound, splitUrl: splitUrl, coerceOption: coerceOption, optText: optText, optDisplay: optDisplay,
    optionsFor: optionsFor, spark: spark, bars: bars, stateLabel: stateLabel, detailLines: detailLines, missionsDone: missionsDone, factsOf: factsOf, isNewer: isNewer,
    fakeQr: fakeQr, mount: mount, B64: B64 };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else {
    root.ZincSim = api;
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  }
})(typeof window !== "undefined" ? window : globalThis);
