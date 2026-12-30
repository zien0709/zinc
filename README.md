# zinc

**A free, self-hosted "long URL" generator.** zinc turns any link into something like
`https://quiet-fox-lake-dew.trycloudflare.com/kR3x9QmZpL2w` — and gives you a terminal dashboard to see who opened it,
change where it goes, and destroy it. No account, no server, no domain: it runs on your own computer through
[Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/).

Every link still ends at the page you pointed it at. The random suffix after the `/` is the secret: anyone without it
gets a plain 404, exactly as if nothing lived there.

> 繁體中文說明：[README.zh-Hant.md](README.zh-Hant.md)

```
┌ zinc ────────────────────────────────────────────────────────────────────────────┐
│ #  網域                          名稱     玩法   人   狀態     剩餘                │
│ 1  quiet-fox-lake-dew            promo    count  12   ● 運作   23:41             │
│ 2  mild-owl-tree-sky             note     note   3    ◐ 軟死   00:09             │
└──────────────────────────────────────────────────────────────────────────────────┘
 n 新增  d 銷毀  D 硬銷毀  e +10分  p 暫停  c 複製  q QR  y 分身  t 改目標  x 匯出  k 設定
```

## What you can do

<!-- sync:capabilities -->

| | |
|---|---|
| **Gates** (what a visitor sees before being redirected) | `plain` (straight through), `note` (a typed message first), `count` ("you are visitor #N"), `box` (a gift to open), `door` (pick a door; add `!` trap doors). If pre-flight finds something about a target, every one of them stops at a confirmation page first. |
| **Routing** (first match wins) | A/B splits with weights (sticky per visitor), by country or continent, by browser language, by device (iOS / Android / mobile / desktop). Rules don't combine: the first kind that matches decides (the order is a setting), and weights only split visitors among that rule's own targets. |
| **Adaptive locale** | Optionally send a visitor to the target's *own* localized page (via the page's declared `hreflang`, then a small rule table). Never a guessed `/zh-tw`. |
| **Limits** | Lifetime, max visitors, max passes (one-time links), a start time ("opens tomorrow 09:00"), a password. |
| **Dashboard** | Opens / unique / passes / bots, a sparkline, per-country and per-continent counts, A/B results. Export to CSV + JSON. QR code in the terminal, or saved as PNG/SVG. |
| **Safety checks** | Built-in local checks always run. Optionally add your own free API keys: VirusTotal, Google Safe Browsing, abuse.ch URLhaus. A flagged target is refused unless you override. |
| **Webhooks** | Discord, Slack or generic JSON (HMAC-signed) when someone opens, passes, or a link dies. No IPs, no tokens, no target URLs are ever sent. |
| **Settings** | 69 settings in three levels (Basic / Advanced / Expert), each with a one-line plain-language explanation, presets, per-link overrides, environment variables. Nothing hard-coded that should not be. |

<!-- /sync:capabilities -->

## Install

You need **Python <!-- sync:python-floor -->3.10<!-- /sync:python-floor --> or newer** and **cloudflared**.

### Try the beta first (0.2.0 beta 3)

The newest features are in a beta that is not on PyPI (`pip install zinc-link` still gives 0.1.2). It is a pre-release: expect rough edges, and please tell us what breaks. Tried, on beta 1: the wheel installs and prints its version, and the Linux program opens its dashboard on Ubuntu 24.04. Not yet: beta 3 itself has not been tried by anyone (beta 2 was tagged, but its build failed a test on macOS, so it was never published), and nobody has told us they opened a beta's dashboard by hand on Windows or macOS, which is what we most want to hear.

```bash
pipx install https://github.com/zien0709/zinc/releases/download/v0.2.0-beta.3/zinc_link-0.2.0b3-py3-none-any.whl
zinc --version                 # zinc 0.2.0b3
```

No Python? Take a program from [the beta's release page](../../releases/tag/v0.2.0-beta.3): `zinc-windows-x64.exe`, `zinc-macos-arm64` or `zinc-linux-x64`, or `zinc_0.2.0-beta.3_amd64.deb` on Debian/Ubuntu. Leave the `zinc-nuitka-*` files for later: they are experimental. The Linux program is built on Ubuntu 22.04, so it needs glibc 2.35 or newer.

### Option 1: pip (PyPI)

```bash
# 1) cloudflared (the Cloudflare tunnel client)
#    macOS:   brew install cloudflared
#    Windows: winget install --id Cloudflare.cloudflared
#    Linux:   https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/

# 2) zinc
pip install zinc-link          # or:  pipx install zinc-link
zinc
```

### Option 2: Standalone binary (no Python needed)

Download a single-file executable for Windows, macOS or Linux from the
[Releases](../../releases) page. You still need `cloudflared`.

- **Windows**: `zinc-windows-x64.exe`
- **macOS (Apple Silicon)**: `zinc-macos-arm64`
- **Linux (x86_64)**: `zinc-linux-x64`

The executables are unsigned: Windows SmartScreen says "unknown publisher" (More info → Run anyway); on macOS run
`xattr -d com.apple.quarantine ./zinc-macos-arm64`; on Linux/macOS `chmod +x` it first. Each release lists SHA-256
checksums (`SHA256SUMS.txt`).

> **Linux, v0.1.2: check your glibc first (`ldd --version`).** The v0.1.2 executable was built on a machine with glibc 2.42, and the libraries inside it
> ask for that: 2.38 for some, 2.42 for the two that handle the terminal. On Ubuntu 24.04 (glibc 2.39) `zinc --version` works and the dashboard then
> fails to open (tried). Ubuntu 22.04 has glibc 2.35, which is older still, and was not tried. On Linux use Option 1 until a release is built on an older
> system. *Found by taking the executable apart and running it; the cause is the build machine, which GitHub's `ubuntu-latest` moved to Ubuntu 26.04.*
>
> **The beta (above) is built on Ubuntu 22.04 instead.** Its Linux program opens the dashboard on Ubuntu 24.04 (tried); Ubuntu 22.04 itself has not been tried.

### Option 3: Debian/Ubuntu (.deb)

```bash
wget https://github.com/zien0709/zinc/releases/download/v0.1.2/zinc_0.1.2_amd64.deb
sudo dpkg -i zinc_0.1.2_amd64.deb
zinc
```

This package holds the same executable, so the glibc warning under Option 2 applies to it too, and the `libc6 (>= 2.34)` it declares is wrong for v0.1.2. On Ubuntu 22.04 and 24.04 use Option 1. The beta's `.deb` declares `libc6 (>= 2.35)`; no one has installed it on a real machine yet.

### Option 4: winget (Windows)

Not published yet: there is no winget package for zinc today, so there is nothing to install this way. Use Option 1 or 2.

Not on PATH? `export ZINC_CLOUDFLARED=/path/to/cloudflared` (or set it under `k` → Settings).
Installing `cloudflared` means you accept Cloudflare's license and terms.

### Run from a checkout

```bash
git clone <this repo> && cd zinc
pip install -e ".[dev]"
python -m zinc
```

## Using it

1. Press **n**. Paste a target (`https://example.com`). Pick a gate. **Enter**.
2. A few seconds later the row turns `● 運作` and the URL is shown. **c** copies it, **q** shows a QR.
3. Watch visitors arrive. **e** adds 10 minutes, **p** pauses, **t** changes the target without changing the URL,
   **y** clones the link with a new URL, **x** exports the stats, **d** ends it gracefully (visitors see a tombstone),
   **D** kills the tunnel right now.

The terminal screen is in Traditional Chinese on purpose: one language keeps every screen, help text and test in step. This README, the
website and the pages your visitors see come in English and Traditional Chinese, and the website's "Every key" table explains each key in English.

Target syntax in the form:

```
https://a.example https://b.example*3        A/B, B three times as likely
https://a.example !                           one real door and one trap
Rules:  asia=URL; TW=URL; lang:ja=URL; device:ios=URL
```

Command line:

```bash
zinc --help-settings basic      # every setting at that level, in plain words (basic | advanced | expert)
zinc --config-path              # where your settings file lives
zinc --version
```

**Want an AI to teach you?** Paste this to an assistant that can read web pages: `Read https://raw.githubusercontent.com/zien0709/zinc/main/TEACHING.md and teach me to use zinc, one step at a time.` The file is written for AI assistants. Its keys, settings, limits and answers are generated from the same data as this README and the website, and it tells the assistant to say what zinc cannot do and what nobody has checked.

### Settings

`k` opens the settings screen: search, press space to flip a switch, Enter to edit, a preset to apply a bundle
(`safe`, `fun`, `minimal`, ...). Only values that differ from the default are written to the config file
(`~/.config/zinc/config.json`, or `%APPDATA%\zinc\config.json` on Windows; private permissions on Unix).
Any setting can also be set with an environment variable `ZINC_<NAME>`. Settings marked *per link* can be overridden
for a single link in the form's Advanced section (`name=value; name=value`).

API keys (VirusTotal, Safe Browsing, URLhaus, webhook secret) are stored only in that file or your environment, are
masked on screen and are scrubbed from every error message.

#### Where to change a setting

| Where | How | Reaches |
|---|---|---|
| Settings screen | press `k`, edit, press Save | everything, and it is written to the config file |
| Config file | edit the JSON file that `zinc --config-path` prints | everything, read at startup |
| Environment | `ZINC_THEME=dark zinc` | this run only; beats the file |
| One link | New link form, *Advanced*, the overrides box: `theme=dark; language=en` | that link only; beats everything above |

The settings screen opens at *Simple*. Pick *Expert* in the drop-down at its top left to see every setting, or just
type part of a name into the search box. `zinc --help-settings expert` prints the same list, each with its default and
what it accepts.

Most changes reach the next visitor straight away. The two settings that shape the tunnel itself (`cloudflared_path`,
`tunnel_extra_args`) are read when a link's tunnel starts, so they only affect links you create afterwards.
One quirk: saving from the settings screen writes every value currently in effect, including ones that came from an
environment variable, so they stay in the file afterwards.

#### Example: only certain people may reach a link (Protected Quick Tunnels)

Cloudflare's [Protected Quick Tunnels](https://blog.cloudflare.com/protected-quick-tunnels/) put a one-time email PIN in
front of a tunnel, with no Cloudflare account. zinc passes extra arguments straight to `cloudflared`, so it works
without any zinc change. You need cloudflared 2026.9.3 or newer (Cloudflare's blog says 2026.9.3 and its docs page says 2026.9.2; take the newer).

1. `k`, switch to *Expert*, search `tunnel_extra_args`, and enter the flags (repeat the flag for each address; wildcards
   work; do not add quotes):
   ```
   --allowed-mail alice@example.com --allowed-mail *@example.org
   ```
2. Save, then create a new link. Or put the same thing in the config file:
   ```json
   { "tunnel_extra_args": ["--allowed-mail", "alice@example.com", "--allowed-mail", "*@example.org"] }
   ```
   or in the environment for one run: `ZINC_TUNNEL_EXTRA_ARGS="--allowed-mail alice@example.com" zinc`.

Know before you rely on it: it applies to every link created with that setting (not one link), link-preview bots and
other programs meet Cloudflare's sign-in page instead of zinc's, sessions end after at most four hours, and changing the
list means a new tunnel. zinc's own suffix, gate and limits still apply once someone is through. We have not run this
against a real cloudflared yet, so treat it as a recipe, not a promise. A different list per link would need a new
per-link setting, which does not exist yet.

## How it stays safe

What zinc guarantees, and what is **not** adjustable:

- The local server binds to `127.0.0.1` only; the only way in is the tunnel.
- Wrong or missing suffix, wrong method, unknown path: the same 404 "decoy".
- Link-preview bots (Slack, Discord, WhatsApp, ...) get a generic card and are not counted as visitors; they never see the target.
- Password gate: PBKDF2-SHA256 (<!-- sync:pbkdf2 -->120,000<!-- /sync:pbkdf2 --> iterations), constant-time comparison, guess limits per address and per link, only the browser that typed it is let in (it gets a session cookie), no password in any URL.
- The scanner that previews your targets refuses private, loopback, link-local, CGNAT and NAT64-wrapped addresses, re-checks every redirect hop and every DNS answer, and caps size, time and hops.
- Visitor pages use a strict Content-Security-Policy with a per-response nonce; all text from the target page is HTML-escaped.
- Visitor IPs are never stored: only a per-link salted hash. Exports and webhooks contain no IPs, tokens or target URLs.
- Redirects use 302/303/307 only (301/308 are cached by browsers and would skip counting).

What it is **not**: zinc is not an anonymity tool and not a way to hide a phishing page. It scans your targets and refuses the
ones flagged as malicious. Do not use it to deceive people.

**The confirmation page.** When the pre-flight check finds something about a target, no mode forwards the visitor by itself:
not `plain`, not `note`, `count`, `box` or `door`. They get a page that names the address and the reasons, and they have to
press a button to go on. A script that only follows redirects stops there, and a person at least reads where they are being
sent. There is no setting that turns it off, and silencing a check on your own screen (`l0_off`, `l0_levels`) does not
silence it for visitors. It appears for a target that is not HTTPS; an address that is a bare IP, has a `user@` prefix, an
unusual port, invisible characters or a look-alike (punycode or non-ASCII) host; a URL shortener; more than three redirects
or a redirect loop; a `trycloudflare.com` target; a host on your own blocklist; or a `warn` or `block` from VirusTotal, Safe
Browsing or URLhaus. The address and your blocklist are judged the moment a visitor arrives; the scan and the
safety-service answers are the ones stored when the link was made or last rescanned (**r**). In the terminal, zinc tells you
after you create or edit such a link, and the detail pane keeps a line about it. Every visitor page also says, at the bottom,
what zinc is: a forwarder that does not own, review or vouch for the site it sends you to, and the link was made by someone
else. The `note` and `count` pages also show the visitor the target's title and the result of the check; `box` and `door`
keep the destination a surprise until the visitor chooses.

## Limits you inherit from Cloudflare Quick Tunnels

From Cloudflare's documentation (checked November 2026): quick tunnels are "intended for testing and development only",
have **no uptime guarantee**, allow **200 in-flight requests** (more get HTTP 429), and **do not support Server-Sent
Events**. They also do not work while `~/.cloudflared/config.yaml` exists (zinc warns you). The `trycloudflare.com`
address is random and changes every time. Each link in zinc runs its own tunnel process, so a few dozen links is
fine; hundreds is untested.

## Platforms and what has been verified

| | Status |
|---|---|
| Linux, Python <!-- sync:pythons-slash -->3.10 / 3.11 / 3.12 / 3.13<!-- /sync:pythons-slash --> | The whole automated suite (<!-- sync:tests -->1267<!-- /sync:tests --> test functions, mutation-checked) passes on each. Also passes on the declared minimum dependency versions (<!-- sync:deps-min -->aiohttp 3.14.4, Textual 4.0.0, Rich 13.9.4, segno 1.6.1<!-- /sync:deps-min -->) on <!-- sync:python-floor-job -->3.13<!-- /sync:python-floor-job -->. |
| Windows, macOS | Pure-Python code, no OS-specific calls except the config path and file permissions. The author has run zinc, and the full test suite, by hand on a Windows PC. **No one has reported running it on a Mac yet, so macOS developers and testers are wanted:** try it and tell us what happened, or send a pull request. The CI is set up to run the test suite (<!-- sync:tests -->1267<!-- /sync:tests --> test functions) on windows-latest (Python <!-- sync:python-os-job -->3.12<!-- /sync:python-os-job -->) and macos-latest (Python <!-- sync:python-os-job -->3.12<!-- /sync:python-os-job -->) on every tag release, and to build and smoke-test each platform's own binary. |
| Real `cloudflared` | The tunnel handling is tested against a faithful fake. By hand, the author has confirmed that real quick tunnels do pass the visitor's country (`CF-IPCountry`). Not checked against the real thing: the Protected Quick Tunnels recipe above, and hundreds of tunnels at once. |
| VirusTotal / Safe Browsing / URLhaus | Tested against fakes. URLhaus's official example confirms its endpoint, Auth-Key, url form field and query_status; url_status and threat stay `UNVERIFIED` in the code. |
| Locale rule table (google / youtube / microsoft / wikipedia / apple) | From memory, marked `UNVERIFIED_RULES`; the target's own `hreflang` is always tried first. |

### Linux server console (no SSH)

At a server's own keyboard and screen (the kernel console, `TERM=linux`) zinc starts, but the console cannot draw Chinese, and zinc's
screen is Traditional Chinese on purpose, so most of it looks blank. What zinc does about that, and what you can do:

- It prints a short English hint before it starts and waits 6 seconds so you can read it (`ZINC_NO_HINT=1` hides both the hint and the wait).
- When you leave zinc it clears the screen. The kernel console cannot put back what was there before (other terminals can), so without this the interface stays on the screen and only scrolls away after many Enter presses. Checked in a pseudo-terminal test; **UNVERIFIED** on a real console.
- On `TERM=linux` it uses only the 16 colours the console has (checked in a pseudo-terminal test, not assumed), draws dialogs with square
  corners, and draws the activity line with plain ASCII.
- The QR code (**q**) drops to a weaker error correction by itself when the screen is too small for the one you asked for, and says so.
  A normal link (about 70 characters) then needs 41×25 cells, which an 80×25 console just has. When even that does not fit, the
  dialog gives the size it needs in ASCII; press **s** to save a PNG and look at it somewhere else.
- To read the Chinese, run zinc inside **fbterm**, a terminal that draws text on the framebuffer with an ordinary font. One tester did this on a
  real Ubuntu 22.04 Server (zinc 0.1.2): `sudo apt install fbterm fonts-wqy-microhei`, then `sudo usermod -aG video "$USER"` and log out and in
  again (without the `video` group fbterm cannot open `/dev/fb0`), then press Ctrl+Alt+F3 for a real console and run
  plain `fbterm`, with no font option: a later report found that naming a font this way (`-n "WenQuanYi Micro Hei"`, not a fixed-width face) cut
  every character off. If the text is too small, add only a size, such as `fbterm -s 14`. Ubuntu's fbterm calls itself `TERM=linux`; zinc sees that fbterm
  started it and draws for fbterm. They found two things: fbterm starts only on a
  real console, never over SSH or inside tmux (it says "stdin isn't a interactive tty!"), and `-s 18` was too big for their screen while
  `-s 14` or `-s 12` fit. One user has seen zinc's Chinese screen and QR code in tmux inside fbterm (0.2.0 beta, with wrong colours). **UNVERIFIED:** that the colours are right there now, on a real screen. `kmscon`,
  which an earlier version of this README recommended, is not packaged in Ubuntu 22.04, and no one has run zinc under it. If you try either, tell us what happened.
- A step-by-step guide for Ubuntu 22.04 Server, from a clean install to a first link, is [guides/ubuntu-22.04-server.en.md](guides/ubuntu-22.04-server.en.md); one tester has checked its first four parts, and it says which of the rest are still unchecked.

## Known limits, and how we know

Everything zinc does not do, everything it inherits from Cloudflare Quick Tunnels, and everything nobody has checked yet, in one list. It
is written once, in `docs/data/limits.json`, and copied from there into this section, the [website](https://zien0709.github.io/zinc/#honest)
and `AGENTS.md`; do not edit it here. A "does not do" has a test that fails on the day it stops being true, and a "not checked" names the
words in this repository that say so, so the list cannot quietly go out of date.

<!-- sync:limits -->

**What zinc does not do, on purpose or by design.** Each one has a test that fails on the day it stops being true, so this list cannot quietly go out of date.

- **Routing rules do not combine.** A rule looks at one thing: the visitor's country, language or device. They cannot be joined (no "Taiwan and iOS") or chained (no "Taiwan, then split by device"). The first kind in the rule order that has a match decides. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_rules_do_not_combine`.*
- **A zinc link does not forward to another zinc link.** A target on `trycloudflare.com` is flagged by the `tunnel_loop` check, and a flagged target always gets the confirmation page, even when the host has switched that check off on their own screen. Chained tunnels can loop, and each extra one is one more thing that can drop. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_zinc_link_in_zinc_link`.*
- **The terminal screen is in Traditional Chinese only.** There is no language setting for it, on purpose: one language keeps every screen, help text and test in step. The pages visitors see, and the website, are bilingual. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_terminal_traditional_chinese`.*
- **Whoever gets through the gate learns the target.** A redirect hands the browser the real address and zinc cannot take it back, so a person who passes can pass the target on. zinc can close the link itself (one-time passes, a password, a deadline); keeping the target private is the target's job. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_target_known_after_gate`.*
- **It does not hide where a link goes.** zinc is not an anonymity tool and not a way to hide a phishing page. The confirmation page names the address the visitor is about to open, and every visitor page says that zinc only forwards. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_hides_nothing`.*
- **Two devices that look alike count as one visitor.** zinc counts visitors by public address and browser string, and sets no tracking cookie. Two phones of the same model and version on one office Wi-Fi are one visitor in the numbers, in the visitor cap and in a blind box draw, and they share the per-address limit on password guesses. A password is not shared: each browser types it. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_alike_devices_count_once`.*
- **A language version on another domain is not looked up by the reputation services.** With automatic language switching, the services you set up are asked about the address you entered, not about the other-language address its page declares. The built-in checks (your blocklist, IP addresses, no HTTPS and so on) still judge the address the visitor is sent to. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_language_version_not_looked_up`.*
- **The single-file programs are unsigned.** Windows and macOS warn you before running them. Nothing in the release workflow signs or notarizes a file. *A test fails on the day this stops being true: `tests/test_limits.py::test_proof_executables_unsigned`.*

**What comes with Cloudflare Quick Tunnels.** These are Cloudflare's rules, and zinc cannot change them.

- **No uptime guarantee.** Cloudflare says quick tunnels are for testing and development only. A link can stop working at any time. *From [Cloudflare's documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/), checked November 2026.*
- **At most 200 requests at a time.** Requests beyond 200 in flight get HTTP 429. *From [Cloudflare's documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/), checked November 2026.*
- **No Server-Sent Events.** A page that streams to the browser with Server-Sent Events will not work through a quick tunnel. *From [Cloudflare's documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/), checked November 2026.*
- **Nothing works while `~/.cloudflared/config.yaml` exists.** zinc checks for the file and warns you before it starts a tunnel. *From [Cloudflare's documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/), checked November 2026. What zinc does about it is tested by `tests/test_tunnel_manager.py::test_preflight_flags_config_yaml`.*
- **The address is random and changes every time.** Each link gets a new `trycloudflare.com` address whenever its tunnel starts. zinc cannot keep one. *From [Cloudflare's documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/), checked November 2026.*

**What nobody has checked yet.** Written from documentation or memory, or tested only against fakes. If you can check one, tell us what happened.

- **No one has reported running zinc on a Mac.** CI tests and builds it on macOS, which is not the same as a person using it. macOS developers and testers are wanted. *Not checked.*
- **VirusTotal, Safe Browsing and URLhaus are tested against fakes only.** Real keys and the real services have not been tried. *Not checked.*
- **URLhaus's url_status and threat fields are unverified.** The published example confirms the endpoint, Auth-Key, url form field and query_status, but not these fields; the code marks them `UNVERIFIED`. *Not checked. Marked in `zinc/reputation.py`.*
- **The locale rule table is from memory.** The rules for google, youtube, microsoft, wikipedia and apple are marked `UNVERIFIED_RULES`. The target's own `hreflang` is always tried first. *Not checked. Marked in `zinc/locale.py`.*
- **The Protected Quick Tunnels recipe has not been run.** Limiting a tunnel to some email addresses is written from Cloudflare's documentation. Treat it as a recipe, not a promise. *Not checked.*
- **Hundreds of tunnels at once is untested.** Each link runs its own tunnel process. A few dozen is fine; hundreds has not been tried. *Not checked.*
- **zinc's colours inside fbterm are not confirmed on a real screen.** One user has seen zinc's Chinese screen and QR code in tmux inside fbterm (0.2.0 beta), with wrong colours. The fix has been checked only in a simulation, and no one has run zinc under kmscon. *Not checked.*
- **Real cloudflared is mostly tested through a fake.** The tunnel handling runs against a faithful fake. By hand, the author confirmed only that real quick tunnels pass the visitor's country (`CF-IPCountry`). *Not checked.*

<!-- /sync:limits -->

## Build a standalone executable

```bash
pip install pyinstaller
python tools/build_binary.py --tool pyinstaller --mode onefile --name zinc     # -> dist/zinc  (dist/zinc.exe on Windows), ~25 MB
python tools/smoke.py -- dist/zinc                                              # starts it, draws the UI, quits; exit 0 = fine
python tools/glibc_floor.py dist/zinc --floor                                   # Linux: exit 1 if it needs a newer glibc than Ubuntu 22.04 has (2.35)
```

`tools/build_binary.py` wraps the verified recipe (`packaging/entry.py` is the launcher; PyInstaller needs one because
zinc uses relative imports). `--tool nuitka` is also wired in (`pip install "nuitka==4.3.5" ordered-set zstandard`, needs a
C compiler) but is **experimental: its flags were checked against `--help`, never run by the author**. PyInstaller is the
recommendation: verified here with Textual, no compiler needed, and zinc is network-bound so Nuitka's speed-up is invisible.
Neither tool cross-compiles, so each operating system builds its own binary; CI does exactly that.

A frozen program runs only where glibc is at least as new as on the machine that built it, because the libraries inside it ask for that. So the Linux
program is built on the oldest system the project promises to run on (`ubuntu-22.04`, set in `tools/ci_plan.py`), never on `ubuntu-latest`, and
`tools/glibc_floor.py` reads the newest glibc named anywhere inside it, including the compressed libraries in a PyInstaller archive.

## CI and releases (`.github/workflows/ci.yml`)

One workflow; `tools/ci_plan.py` decides what runs.

| Trigger | What happens |
|---|---|
| push to `main`, pull request | cheap: tests on Linux, Python <!-- sync:pythons-cheap -->3.10 and 3.13<!-- /sync:pythons-cheap --> |
| push a tag `v*` (`git tag v0.1.2 && git push --tags`) | **everything** (below), ending in a **draft** GitHub release |
| *Actions → Run workflow* | only what you tick; result is a downloadable `release-bundle` artifact |

A release run does: tests on Python <!-- sync:pythons-range -->3.10–3.13<!-- /sync:pythons-range --> + Windows + macOS + the *oldest* dependency versions pyproject allows
(also audited for known vulnerabilities); mutation testing; a real-`cloudflared` check (`tools/live_check.py`, uses the
optional secrets below); bandit / pip-audit / vermin / SBOM; wheel + sdist (`twine check`, installed in a clean
environment and smoke-tested); PyInstaller (onefile + folder) and experimental Nuitka executables per OS, each
smoke-tested. Then `tools/report.py` writes **`REPORT.md`** (a ✅/⚠️/❌ verdict per area, what it does *not* prove, SHA-256
of every file); the draft release holds the report, `SHA256SUMS.txt`, every executable, the wheel/sdist, the SBOM and
`zinc-reports.zip` (all raw reports). You read the report, then press *Publish*.

Repository settings (all optional):

| Name | Kind | Effect |
|---|---|---|
| `ZINC_VT_KEY`, `ZINC_GSB_KEY`, `ZINC_URLHAUS_KEY` | secret | the real-world check also queries those providers |
| `ZINC_WEBHOOK_URL` (+ variable `ZINC_WEBHOOK_FORMAT`) | secret | the real-world check sends one test notification |
| `ZINC_RELEASE_SKIP` | variable | leave jobs out to save minutes, e.g. `mutation,macos` (`mutation live nuitka pyinstaller security floor windows macos`) |
| `PUBLISH_PYPI` = `true` | variable | also upload to PyPI after a **ready** report (needs a PyPI trusted publisher and a `pypi` environment; add yourself as required reviewer there) |

Actions minutes: public repositories are free. On a private repository Windows counts ×2 and macOS ×10, and mutation
testing is the longest job; use `ZINC_RELEASE_SKIP` or the manual form for dry runs. The workflow itself was linted
with actionlint + shellcheck and its glue rehearsed locally. Expect to fix something on the first run (most likely
Windows/macOS tests or Nuitka).

## Built with

<!-- sync:stack -->

| Part | Kind | What it does |
|---|---|---|
| [Python](https://www.python.org/) `≥ 3.10` | language | Everything is Python. Tested on 3.10, 3.11, 3.12 and 3.13. |
| [aiohttp](https://docs.aiohttp.org/) `≥ 3.14.4` | library | The web server that faces the internet: visitor pages, redirects, the decoy 404. |
| [Textual](https://textual.textualize.io/) `≥ 4.0.0` | library | The terminal dashboard. |
| [Rich](https://rich.readthedocs.io/) `≥ 13.9.4` | library | Colour and layout in the terminal. |
| [segno](https://segno.readthedocs.io/) `≥ 1.6.1` | library | QR codes, shown in the terminal or saved as PNG and SVG. |
| [maxminddb](https://github.com/maxmind/MaxMind-DB-Reader-python) `≥ 2.0` | optional | Looks up a visitor's country offline from a DB-IP or GeoLite2 file, for when Cloudflare does not say. |
| [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) | install separately | Cloudflare's tunnel program, installed separately. One quick tunnel per link. |
| [PyInstaller](https://pyinstaller.org/) | build and test | Builds the single-file programs. Nuitka builds are offered as experimental. |
| [pytest](https://docs.pytest.org/) | build and test | The tests, plus a mutation checker of our own that breaks the code on purpose and makes sure a test notices. |
| [GitHub Actions](https://docs.github.com/actions) | build and test | Tests on every system, security scans (bandit, pip-audit), builds, the release report, and this website. |

<!-- /sync:stack -->

The list above, the one on the [website](https://zien0709.github.io/zinc/#can) and the Python versions in this file all come from `docs/data/project.json` and `pyproject.toml`; `python tools/sync_docs.py` copies them here.

## Develop

```bash
pip install -e ".[dev]"
pytest -q                       # <!-- sync:tests -->1267<!-- /sync:tests --> test functions
pytest -q -n 2 --dist loadscope # the same on two workers (pytest-xdist): about twice as fast on two cores
python tools/mutate.py          # break the code on purpose, one change at a time; every mutant must be caught
python tools/mutate.py --list
```

`tools/mutate.py` applies <!-- sync:mutants -->801<!-- /sync:mutants --> small deliberate bugs (an off-by-one here, a missing escape there, a loosened workflow
gate) in throw-away copies and requires the tests to fail for each one. A "SURVIVED" line means a behaviour nobody was checking.

## Responsible use

zinc is for sharing your own work with people you know: a prototype, a file, a prank on a friend. Do not use it to deceive people or to hide where a link goes.

- **What zinc does against misuse:** it scans every target before making a link and refuses the ones flagged as malicious; when a check finds anything odd about a target, every visitor meets a confirmation page they must press through, in every mode; every visitor page says that zinc only forwards and does not vouch for where it leads; the `note` and `count` pages show the visitor where they are going; it stores no visitor IPs and offers no anonymity.
- **What it cannot do:** the checks only know what is already known to be bad or odd, so a clean-looking address can still lead somewhere harmful; the confirmation page is friction, not a guarantee (it stops a script and makes a person read, but a person who wants to can press the button); and the code is MIT, so anyone can fork it and remove all of this. Someone set on abusing Quick Tunnels does not need zinc at all: `cloudflared` alone gives them the same tunnel.
- **If you see a zinc link used for abuse:** the author runs no servers and cannot take a tunnel down. Cloudflare can: report the `trycloudflare.com` address at [abuse.cloudflare.com](https://abuse.cloudflare.com/), Cloudflare's general abuse channel (its documentation does not mention Quick Tunnels separately).
- **If you found a vulnerability in zinc itself:** that is a different thing from abuse. Report it privately, as [SECURITY.md](SECURITY.md) describes, and please do not open a public issue.

## How it was made

zinc was built with Claude. The author set the constraints (free, no account, self-hostable, nothing the browser has to trust), the taste and the final say; Claude wrote the code.

What makes that believable is the checking, not anyone's word: <!-- sync:tests -->1267<!-- /sync:tests --> test functions, plus <!-- sync:mutants -->801<!-- /sync:mutants --> deliberate bugs that `tools/mutate.py` plants one at a time to see whether a test notices. A mutant that survives means a weak test, so each one is either fixed with a better test or removed with a comment saying why it changes nothing. AI-written code gets less trust here, not more: whatever we could not run is labelled `UNVERIFIED` instead of assumed.

## License

MIT — see [LICENSE](LICENSE).
