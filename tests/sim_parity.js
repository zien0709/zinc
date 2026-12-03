// Runs the same inputs through docs/sim.js that tests/test_sim_parity.py ran through the real Python, and prints what came out.
// usage: node tests/sim_parity.js cases.json > results.json
"use strict";
const fs = require("fs");
const path = require("path");
const z = require(path.join(__dirname, "..", "docs", "sim.js"));
const data = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "docs", "data", "tui.json"), "utf8"));
const opt = (key) => data.options.find((o) => o.key === key);
const ok = (value) => ({ ok: true, value });
const guard = (fn) => { try { return ok(fn()); } catch (e) { return { ok: false, msg: String(e && e.message) }; } };

const run = {
  coerce: ([key, raw]) => { const r = z.coerceOption(opt(key), raw); return r.ok ? ok(r.value) : { ok: false, msg: r.msg }; },
  token: ([t]) => { const m = z.validateToken(t); return m ? { ok: false, msg: m } : ok(null); },
  targets: ([t]) => ok(z.parseTargets(t).map((v) => [v.name, v.url, v.weight])),
  remaining: ([s]) => ok(z.fmtRemaining(s)),
  spark: ([v]) => ok(z.spark(v)),
  bars: ([d, width, top]) => ok(z.bars(d, width, top)),
  rules: ([t]) => guard(() => { const r = z.parseRules(t); return { geo: r.geo.map((g) => [g.match, g.variants.map((v) => [v.name, v.url, v.weight])]),
    route: r.route.map((g) => [g.kind, g.match, g.variants.map((v) => [v.name, v.url, v.weight])]) }; }),
  start: ([t, now]) => guard(() => z.parseStart(t, now)),
  overrides: ([t]) => guard(() => z.parseOverrides(data, t)),
  display: ([key, value, width]) => ok([z.optDisplay(opt(key), value, width), z.optText(opt(key), value)]),
  form: ([f, now]) => guard(() => {
    const b = z.buildFromForm(f, data, now), s = b.spec;
    return { mode: s.mode, variants: s.variants.map((v) => [v.name, v.url, v.weight]), message: s.message, token: s.token, label: s.label, locale: s.locale,
      options: s.options, hasPassword: s.hasPassword, maxPasses: s.maxPasses, startsAt: s.startsAt, ttl: b.ttl, cap: b.cap,
      geo: s.geoRules.map((g) => [g.match, g.variants.map((v) => [v.name, v.url, v.weight])]),
      route: s.routeRules.map((g) => [g.kind, g.match, g.variants.map((v) => [v.name, v.url, v.weight])]) };
  }),
};
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
process.stdout.write(JSON.stringify(cases.map((c) => run[c[0]](c[1]))));
