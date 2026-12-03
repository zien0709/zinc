/* The words the demos on this page draw from. A real quick-tunnel name is four random words (quiet-fox-lake-dew); these are only
   used to make demo names that look like one. Pure: no DOM, so tests/site_pure.js can run it under node. */
(function (root) {
  "use strict";

  var WORDS = ("able acid aged also area army away baby back ball band bank base bath bear beat bell belt bird blue boat body bone book boot " +
    "born both bowl bulb burn busy cake calm camp card care cart case cash cave chat chip city clay clip club coal coat code coin cold " +
    "cook cool cope copy cork corn cost crab crew crop cube cute dark data dawn deal dear deep deer desk dial dice dish dive dock dome " +
    "door dove down draw dream drop drum dual duck dust duty each earn east easy edge fair fall farm fast fern file film fine fire firm " +
    "fish five flag flat flip flow foam fold folk food foot fork form fort four free frog fuel fund gain game gate gear gift glad glow " +
    "goat gold golf good gown grab gray grid grin grow gulf hair half hall hand hard harp hawk heal heat help herb hill hint hold home " +
    "hope horn host hour hush icon idea iron isle jade jazz jolly jump keen keep kind king kite knee lake lamp land lane lark last lazy " +
    "leaf lend lens life lift lime line link lion list live loaf long loop lost loud love luck lune main mild mind mint mist moon moss " +
    "much nest next nice nine noon nose note oak oats ocean open orbit otter oval owl pace pack page palm park path pear peak pine " +
    "plan play plum pond pony pool port quiet quick rain ramp rare reed rest rice ride ring rise road rock roof room root rope rose " +
    "ruby rush sage sail salt sand seal seed shy silk sing sink sky slow snow soft song soon star stay stem sun swan tall tape team " +
    "tent tide tiny toad tree true tune twin vase vest view vine walk warm wave west wide wild wind wing wise wolf wood wren yard " +
    "year yoga zero zest zinc").split(" ");

  function pick(rng, list) {
    return list[Math.min(list.length - 1, Math.floor(rng() * list.length))];
  }

  /* four different words, joined like Cloudflare's: quiet-fox-lake-dew. Drawn from a shrinking pool, so it ends even if the random source is stuck. */
  function makeHost(rng) {
    var pool = WORDS.slice(), out = [];
    for (var i = 0; i < 4; i++) out.push(pool.splice(Math.max(0, Math.min(pool.length - 1, Math.floor(rng() * pool.length))), 1)[0]);
    return out.join("-");
  }

  var api = { WORDS: WORDS, pick: pick, makeHost: makeHost };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ZincWords = api;
})(typeof window !== "undefined" ? window : globalThis);
