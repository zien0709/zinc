# For AI agents working on zinc

Read `CONTRIBUTING.md` first. It is the rule book, and this file only lists what is easiest to get wrong. `tests/test_agent_files.py`
checks that everything named here exists and that every settled decision of `CONTRIBUTING.md` is repeated below, so this page cannot
quietly go stale.

If you were asked to teach someone how to use zinc, not to change it, read `TEACHING.md` instead.

## Settled decisions

A change against one of these will be declined. If you think one is wrong, say so in an issue and change nothing.

- **The terminal screen is Traditional Chinese, and stays that way.**
- **A visitor is never forwarded by itself when pre-flight found something about the target, and there is no switch for it.**
- **Every page a visitor sees says that zinc only forwards.**

The reasons, and the files that enforce each one, are under "Decisions that are settled" in `CONTRIBUTING.md`.

## Learn how the project sounds first

Before you change anything, read these in this order, then write three sentences in the pull request about how the project sounds: what it
does when it is not sure, how it uses numbers, and what it leaves out.

1. The top of `README.md`, and the section "Responsible use".
2. The five answers below. They are copied from `docs/data/faq.json` (the ones marked `"voice": true`), so they are the current wording.
3. The last five commits, from `git log`: the first line, then the body.
4. The comments above the mutants in `tools/mutate.py`.

<!-- sync:faq-voice -->

> **Each link needs its own cloudflared process. What happens if I open hundreds at once?** Honestly, we don't know. The README says so plainly: a few dozen links is fine, hundreds is untested. If you really open 500 random long links at once, your fans may take off; do report your CPU temperature in an issue.

> **Can I use this for phishing?** It is not what it is for, and it is built to work against it, but nothing stops a determined person. Every target is checked before a link is made, and one flagged as malicious is refused (you can override that, but then it's on you). When a check finds anything odd about a target, every mode stops the visitor at a confirmation page they have to press through, and every visitor page says that zinc only forwards and does not vouch for where it leads. By default the `note` and `count` pages also show the visitor the target's title and the check result. The honest limits: the checks only know what is already known to be bad or odd, the confirmation page is friction and not a guarantee, the code is MIT so anyone can fork it and take all of this out, and a bad actor gets nothing from zinc that `cloudflared` alone does not already give them. If you see a zinc link used for abuse, the author runs no servers and cannot take a tunnel down, but Cloudflare can: the README says where to report it.

> **Does it run on a Mac?** It should: the code has no Mac-specific parts, and CI tests it and builds the program on a Mac runner. But the author has run it on Linux and Windows only, and no one has told us they ran it on a real Mac. So the honest answer is "probably, and we would love to hear". If you have a Mac, try it, then open an issue with what happened (it can be one line), or send a pull request. macOS developers and testers are wanted.

> **You have 1267 test functions and 801 deliberate breakages, yet some things are marked UNVERIFIED. Why?** The public API docs and examples are what I have to go on. URLhaus's official example confirms the endpoint, Auth-Key, url form field and query_status; it says nothing about url_status or threat, so those details stay UNVERIFIED. Fakes let us test the requests zinc builds and how it reads responses, but not whether a live provider accepts them. This is a free side project, not a promise of perfect coverage: I would rather say what is still unknown. (Also, writing fakes is more fun than filling out API-key forms.) Got a key and a minute? Real-world checks, corrections and PRs are welcome.

> **Was this written by AI? Doesn't that make it cheap?** Yes, with Claude, and we would rather say so than make you guess. The author sets the constraints, the taste and the final say; Claude writes the code. What keeps it from being cheap is the checking: 1267 test functions plus 801 deliberate bugs that a test has to notice. AI-written code gets less trust here, not more. Who typed it matters less than what it was held to.

<!-- /sync:faq-voice -->

## What zinc cannot do, and what nobody has checked

Do not write documentation, a test or a pull request that says otherwise. Every entry is in `docs/data/limits.json`. A "cannot" has a test,
`test_proof_<id>` in `tests/test_limits.py`, that fails the day the limit stops being true: if your change lifts a limit, change that file and
delete that proof in the same pull request. If you checked something nobody had, remove its entry and the words that said it was unchecked.

<!-- sync:limits-agents -->

**What zinc does not do, on purpose or by design.**

- **Routing rules do not combine.** A rule looks at one thing: the visitor's country, language or device. They cannot be joined (no "Taiwan and iOS") or chained (no "Taiwan, then split by device"). The first kind in the rule order that has a match decides. (`rules-do-not-combine`)
- **A zinc link does not forward to another zinc link.** A target on `trycloudflare.com` is flagged by the `tunnel_loop` check, and a flagged target always gets the confirmation page, even when the host has switched that check off on their own screen. Chained tunnels can loop, and each extra one is one more thing that can drop. (`zinc-link-in-zinc-link`)
- **The terminal screen is in Traditional Chinese only.** There is no language setting for it, on purpose: one language keeps every screen, help text and test in step. The pages visitors see, and the website, are bilingual. (`terminal-traditional-chinese`)
- **Whoever gets through the gate learns the target.** A redirect hands the browser the real address and zinc cannot take it back, so a person who passes can pass the target on. zinc can close the link itself (one-time passes, a password, a deadline); keeping the target private is the target's job. (`target-known-after-gate`)
- **It does not hide where a link goes.** zinc is not an anonymity tool and not a way to hide a phishing page. The confirmation page names the address the visitor is about to open, and every visitor page says that zinc only forwards. (`hides-nothing`)
- **Two devices that look alike count as one visitor.** zinc counts visitors by public address and browser string, and sets no tracking cookie. Two phones of the same model and version on one office Wi-Fi are one visitor in the numbers, in the visitor cap and in a blind box draw, and they share the per-address limit on password guesses. A password is not shared: each browser types it. (`alike-devices-count-once`)
- **A language version on another domain is not looked up by the reputation services.** With automatic language switching, the services you set up are asked about the address you entered, not about the other-language address its page declares. The built-in checks (your blocklist, IP addresses, no HTTPS and so on) still judge the address the visitor is sent to. (`language-version-not-looked-up`)
- **The single-file programs are unsigned.** Windows and macOS warn you before running them. Nothing in the release workflow signs or notarizes a file. (`executables-unsigned`)

**What comes with Cloudflare Quick Tunnels.**

- **No uptime guarantee.** Cloudflare says quick tunnels are for testing and development only. A link can stop working at any time. (`no-uptime-guarantee`)
- **At most 200 requests at a time.** Requests beyond 200 in flight get HTTP 429. (`200-requests-in-flight`)
- **No Server-Sent Events.** A page that streams to the browser with Server-Sent Events will not work through a quick tunnel. (`no-server-sent-events`)
- **Nothing works while `~/.cloudflared/config.yaml` exists.** zinc checks for the file and warns you before it starts a tunnel. (`config-yaml-blocks-quick-tunnels`)
- **The address is random and changes every time.** Each link gets a new `trycloudflare.com` address whenever its tunnel starts. zinc cannot keep one. (`address-changes-every-time`)

**What nobody has checked yet.**

- **No one has reported running zinc on a Mac.** CI tests and builds it on macOS, which is not the same as a person using it. macOS developers and testers are wanted. (`macos-never-reported`)
- **VirusTotal, Safe Browsing and URLhaus are tested against fakes only.** Real keys and the real services have not been tried. (`reputation-services-fakes-only`)
- **URLhaus's url_status and threat fields are unverified.** The published example confirms the endpoint, Auth-Key, url form field and query_status, but not these fields; the code marks them `UNVERIFIED`. (`urlhaus-names-from-memory`)
- **The locale rule table is from memory.** The rules for google, youtube, microsoft, wikipedia and apple are marked `UNVERIFIED_RULES`. The target's own `hreflang` is always tried first. (`locale-rules-from-memory`)
- **The Protected Quick Tunnels recipe has not been run.** Limiting a tunnel to some email addresses is written from Cloudflare's documentation. Treat it as a recipe, not a promise. (`protected-quick-tunnels-not-run`)
- **Hundreds of tunnels at once is untested.** Each link runs its own tunnel process. A few dozen is fine; hundreds has not been tried. (`hundreds-of-tunnels-untested`)
- **Reading Chinese on the Linux console is only half checked.** One tester started fbterm on a real Ubuntu 22.04 console and found the font size and the permission it needs, but no one has confirmed that zinc's Chinese screen shows inside it, and no one has run zinc under kmscon. (`console-chinese-unverified`)
- **Real cloudflared is mostly tested through a fake.** The tunnel handling runs against a faithful fake. By hand, the author confirmed only that real quick tunnels pass the visitor's country (`CF-IPCountry`). (`real-cloudflared-mostly-faked`)

<!-- /sync:limits-agents -->

## Before you say something works

1. Set up with `pip install -e ".[dev]"`, then run `pytest -q`. Read the failures; do not summarise a run you did not read.
2. A new behaviour has a test that fails without it, and a mutant in `tools/mutate.py`. Run that mutant with `python tools/mutate.py` and its id.
3. Generated files are never edited by hand: the regions between `sync:` comments in the README files and in this one, `docs/data/tui.json`, and the numbers on
   the website. Change the source, run `python tools/sync_docs.py`, and commit what it changed. `python tools/sync_docs.py --check` must pass.
4. Support the oldest Python that `pyproject.toml` names, not only the one you are running.
5. Say in the pull request what you did not run: a platform you could not try, a test you reasoned about but did not execute.

## Commits

- The first line is a Conventional Commit: `feat(form): what it does`. The body says why.
- A `feat`, `fix` or `perf` change has a record, `changes/<id>.json`, and its commits end with a `Change: <id>` line. Run
  `python tools/trace.py` to see what is missing. The format is in "Commits and change records" in `CONTRIBUTING.md`; today it only reports. `python tools/trace.py --strict` shows what it will say when the project turns enforcement on: run it before you push, and treat its findings as failures.
- Do not change `__version__`, create tags or touch a release. How a release is made is described under "Releases" in `CONTRIBUTING.md`.
- A change under `.github/workflows/` says in the pull request what each changed line does.

## How to write

Write the way `README.md` and `CONTRIBUTING.md` do: plain sentences, concrete numbers, no superlatives, no emoji in headings, and a sentence about
what is not known when something is not known. A claim you did not check is a guess, and a guess says so. Do not describe your own work as
robust, comprehensive or seamless; show the test that makes it so.

## Security

Never put a secret, a real visitor address or a private link in a commit, an issue or a test. A vulnerability goes to a private security advisory on GitHub, not a public issue.
