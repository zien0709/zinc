/* A typewriter that knows nothing about the page: it hands a growing piece of the text to a function you give it, at a human speed.
   No DOM in here, so tests/site_pure.js can run it under node with a fake clock. */
(function (root) {
  "use strict";

  var DEFAULT_SPEED = 42;                                   // milliseconds per character, before the human wobble

  /* How long to wait before each character: a little random, slower after a space, a hyphen or a full stop (people hesitate there). */
  function delays(text, rng, speed) {
    var base = speed > 0 ? speed : DEFAULT_SPEED, out = [], r = rng || Math.random;
    for (var i = 0; i < text.length; i++) {
      var prev = i ? text.charAt(i - 1) : "", f = 0.65 + 0.7 * r();
      if (prev === " " || prev === "-" || prev === "." || prev === "，" || prev === "。" || prev === "：") f *= 1.5;
      out.push(Math.max(8, Math.round(base * f)));
    }
    return out;
  }

  /* write(prefix) is called with "" at once, then with one more character each time, ending with the whole text. onDone runs once.
     opts: {rng, speed, timer: {set, clear}, onDone}. Returns {cancel(), finish(), done}: cancel stops where it is, finish jumps to the end. */
  function typeInto(write, text, opts) {
    opts = opts || {};
    var timer = opts.timer || { set: function (f, ms) { return root.setTimeout(f, ms); }, clear: function (id) { root.clearTimeout(id); } };
    var ds = delays(text, opts.rng, opts.speed), i = 0, id = null, finished = false;
    function end() { finished = true; if (opts.onDone) opts.onDone(); }
    function step() {
      id = null;
      i++;
      write(text.slice(0, i));
      if (i >= text.length) { end(); return; }
      id = timer.set(step, ds[i]);
    }
    write("");
    if (!text.length) end(); else id = timer.set(step, ds[0]);
    return {
      cancel: function () { if (id !== null) timer.clear(id); id = null; finished = true; },
      finish: function () {
        if (finished) return;
        if (id !== null) timer.clear(id);
        id = null;
        i = text.length;
        write(text);
        end();
      },
      get done() { return finished; }
    };
  }

  /* A random position in a list of `count`, never the one we are on (so "another one" is always another one). */
  function pickIndex(count, current, rng) {
    if (count <= 1) return 0;
    var r = rng || Math.random;
    if (!(current >= 0 && current < count)) return Math.min(count - 1, Math.floor(r() * count));      // nothing shown yet: any of them
    var n = Math.min(count - 2, Math.floor(r() * (count - 1)));
    return n >= current ? n + 1 : n;
  }

  var api = { delays: delays, typeInto: typeInto, pickIndex: pickIndex, DEFAULT_SPEED: DEFAULT_SPEED };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ZincTyper = api;
})(typeof window !== "undefined" ? window : globalThis);
