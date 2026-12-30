# zinc on Ubuntu 22.04 LTS Server, from a clean install to your first link

**Written 2026-12-09 for zinc 0.1.2 and corrected on 2026-12-14 with the report of one tester, who ran Parts 1 to 4 on a real Ubuntu 22.04 Server (zinc 0.1.2 from PyPI, tested 2026-12-10). Nobody has yet run Parts 5 to 8 there, or zinc itself inside `fbterm`.**
Every step below says how far it has been checked. Where it says **UNVERIFIED**, the step comes from documentation or from reading
the code, and the person who follows this guide is asked to send back what they saw (see "Report back" at the end).

How far each step has been checked:

| Mark | Meaning |
|---|---|
| ✅ sandbox | Run in a Linux sandbox (Ubuntu **24.04**, Python 3.13, no real network to Cloudflare's tunnel service). The output shown was copied from that run. It is not a run on 22.04. |
| 🧪 tester | Run on a real Ubuntu 22.04 Server by one tester (zinc 0.1.2, 2026-12-10) and reported by them. One person, one machine. |
| 📄 docs | Taken from the official documentation of the tool (Ubuntu, Cloudflare). Not run. |
| 🔎 code | Read from zinc's source code. Not run on the machine. |
| ⚠️ UNVERIFIED | Written from knowledge, not from a run or a source. Treat it as a guess until someone confirms it. |

**What has been checked, in one table**

| Part | What it does | Checked how far |
|---|---|---|
| 1 | apt basics: Python, pipx, tmux | 🧪 tester (Python 3.10.12, glibc 2.35, pipx 1.0.0-1) |
| 2 | cloudflared | 🧪 tester got cloudflared 2026.12.0; the report does not say how they installed it |
| 3 | zinc with pipx | 🧪 tester: `pipx install zinc-link` worked with Python 3.10 (zinc 0.1.2) |
| 4 | Chinese on the real console with fbterm | 🧪 tester: fbterm starts on a real console with `-s 14` or `-s 12`; **UNVERIFIED: zinc inside fbterm** |
| 5 | first link and the `curl` test | **UNVERIFIED** (the cursor in the form: 🧪 0.1.2 needs Tab) |
| 6 | tmux | **UNVERIFIED** (tmux inside fbterm especially) |
| 7 | upgrade and backup | **UNVERIFIED** |
| 8 | remove everything | **UNVERIFIED** |

**What you need**

- An Ubuntu 22.04 LTS **Server** (no desktop), installed, with a user that can use `sudo`.
- To sit at the server's own keyboard and screen. This guide does **not** use SSH. (If you do use SSH, skip Part 4: your own terminal draws Chinese, and `fbterm` cannot start over SSH anyway.)
- Internet access from the server: `apt`, PyPI, and Cloudflare must be reachable. About 20 minutes.
- Nothing else. No domain, no Cloudflare account, no open port.

**What you will end up with:** Python 3.10 (already on 22.04), `cloudflared`, zinc installed with `pipx`, a screen that can show zinc's
Traditional Chinese interface, and one working link you tested from a second console.

---

## Before you start: two things that decide how this goes

**1. With zinc 0.1.2 (the version on PyPI), do not use the Linux executable or the `.deb` from the release page on Ubuntu 22.04.**
The executable `zinc-linux-x64` of v0.1.2 starts and prints its version, but the terminal screen crashes with
`GLIBC_2.42 not found`. Ubuntu 22.04 has glibc 2.35. This was run on glibc 2.39 (✅ sandbox) and fails the same way; the `.deb` wraps the same
executable 🔎. Install zinc with `pipx` (Part 3). The 0.2.0 beta's executable and `.deb` are built on Ubuntu 22.04 to fix this, but nobody has run them on a real 22.04 server yet (**UNVERIFIED**); `field-test/PLAYBOOK.md` in the repository is the plan to find out.

**2. At the server's own screen, the console cannot draw Chinese.** zinc's screen is Traditional Chinese on purpose (one language
keeps every screen and test in step). The Linux console (`TERM=linux`) has no Chinese glyphs, so most of the screen looks blank.
zinc 0.1.2's own hint and README suggested `kmscon`, but **Ubuntu 22.04 has no `kmscon` package** (🧪 tester; Ubuntu's package pages list it for 23.10 and newer 📄).
This guide uses `fbterm` instead, which installs from Ubuntu 22.04's `universe` repository 🧪 (Part 4). The tester started `fbterm` on a real console; nobody has yet confirmed that zinc's Chinese screen shows inside it.

---

## Part 1. Update the system and install the basics

Needs `sudo`.

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip pipx curl ca-certificates tmux
```

**You should see** `apt` print its package list and finish without `E:` lines. 🧪 The tester's 22.04 machine had Python 3.10.12 and glibc 2.35, and `pipx` 1.0.0-1 from apt (old, but `pipx install zinc-link` worked with it).

**Check**

```bash
python3 --version          # Python 3.10.x
pipx --version             # 1.0.0 or newer
lsb_release -ds            # Ubuntu 22.04.x LTS
echo "$TERM"               # linux   (on the server's own screen)
locale charmap             # UTF-8
```

**If it fails**

| What you see | What it means | What to do |
|---|---|---|
| `Temporary failure resolving 'archive.ubuntu.com'` | The server has no DNS or no network | `ip a` and `ip route` to see whether you have an address and a gateway; fix the network first (`sudo nano /etc/netplan/*.yaml`, then `sudo netplan apply`) |
| `E: Unable to locate package pipx` | The `universe` repository is off | `sudo add-apt-repository universe && sudo apt update` (install `software-properties-common` first if the command is missing) |
| `locale charmap` prints `ANSI_X3.4-1968` | The locale is not UTF-8 | `sudo locale-gen en_US.UTF-8 && sudo update-locale LANG=en_US.UTF-8`, log out and in |

**Undo:** `sudo apt remove pipx tmux` (leave `python3` alone: Ubuntu needs it).

---

## Part 2. Install cloudflared

`cloudflared` is Cloudflare's tunnel program. zinc starts it for every link. Installing it means you accept Cloudflare's license and terms.
Needs `sudo`. These are Cloudflare's own instructions for Debian and Ubuntu 📄 (page: pkg.cloudflare.com); 22.04 is listed there as `jammy`.

```bash
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update && sudo apt-get install -y cloudflared
```

**You should see** `Setting up cloudflared (...)`.

**Check**

```bash
cloudflared --version
```

✅ sandbox (the same program, from Cloudflare's `.deb`, on Ubuntu 24.04):

```
cloudflared version 2026.12.0 (built 2026-12-03-14:52 UTC)
```

🧪 The tester's 22.04 machine also reported cloudflared 2026.12.0 (the report does not say how it was installed; the apt repository above is Cloudflare's own).

Your numbers will differ: cloudflared releases often. zinc does not pin a version and starts cloudflared with `--no-autoupdate` 🔎, so
it never updates itself; you update it with `apt` (Part 7).

**If it fails**

| What you see | What it means | What to do |
|---|---|---|
| `NO_PUBKEY` or `The repository ... is not signed` | The key file is missing or the `signed-by=` path is wrong | Redo the first two commands; check `ls -l /usr/share/keyrings/cloudflare-main.gpg` is not empty |
| `curl: (6) Could not resolve host: pkg.cloudflare.com` | No DNS / no internet | Same as Part 1 |
| You do not want a third-party repository | | Download the `.deb` directly: `curl -fsSLO https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb` then `sudo apt install ./cloudflared-linux-amd64.deb` (📄 URL from Cloudflare's downloads page; you will have to repeat this to update) |

**Firewall:** zinc and its small web server listen only on `127.0.0.1` 🔎, so you open **no inbound port**. cloudflared connects **out**:
port 7844 over TCP and UDP to Cloudflare, and port 443 to `api.trycloudflare.com` to ask for a link 📄 ✅ (the name appears in cloudflared's own
message below). A fresh Ubuntu server has `ufw` switched off; if you switched it on, outbound traffic is allowed by default and nothing needs to change.

**Undo:**

```bash
sudo apt remove cloudflared
sudo rm /etc/apt/sources.list.d/cloudflared.list /usr/share/keyrings/cloudflare-main.gpg
sudo apt update
```

---

## Part 3. Install zinc

No `sudo`. `pipx` puts zinc in its own private Python environment, so it cannot disturb the system's Python.

```bash
pipx install zinc-link
pipx ensurepath
```

Close the shell and log in again (or run `exec bash -l`) so that `~/.local/bin` is on your `PATH`.

🧪 This worked on a real 22.04 server with zinc 0.1.2. Until 0.2.0 is released, PyPI still gives 0.1.2.

**Check**

```bash
zinc --version
zinc --config-path
```

✅ sandbox (installed with `venv` + `pip` rather than `pipx`, Python 3.13):

```
zinc 0.1.2
/root/.config/zinc/config.json
```

For you the second line is `/home/<your user>/.config/zinc/config.json`. The file does not exist until you change a setting.

If your `pipx` is too old or misbehaves, use a plain virtual environment instead (✅ sandbox):

```bash
python3 -m venv ~/zinc-venv
~/zinc-venv/bin/pip install zinc-link
mkdir -p ~/.local/bin && ln -sf ~/zinc-venv/bin/zinc ~/.local/bin/zinc
```

**If it fails**

| What you see | What it means | What to do |
|---|---|---|
| `zinc: command not found` | `~/.local/bin` is not on your `PATH` yet | `exec bash -l`, or run `~/.local/bin/zinc --version` |
| `ERROR: Could not find a version that satisfies the requirement` | Pip cannot reach PyPI, or the Python is older than 3.10 | `python3 --version`; try `pipx install -vv zinc-link` and read the first error line |
| `No matching distribution found for aiohttp>=3.14.4` | The tester's install used a ready-made Python 3.10 wheel of `aiohttp` 🧪, so this should not happen; pip may be too old, or the network is cut | Run `python3 -m pip --version`, send the full output to the project, and do not install a system `python3-aiohttp`, it is too old |

**Undo:** `pipx uninstall zinc-link` (or `rm -rf ~/zinc-venv ~/.local/bin/zinc`).

---

## Part 4. Make the screen show Chinese (at the server's own console)

If you only connect over SSH, skip this part.

First see what happens without it. Run `zinc` once (Part 5 shows what to do next). You will see this English message for two seconds
🔎 ✅ (the text is in the source of 0.1.2 and of the 0.2.0 beta; later versions name `fbterm` here):

```
zinc: this is the Linux kernel console (TERM=linux). It cannot draw Chinese,
      so most of the screen will be blank. Install kmscon and a CJK font to
      fix that (README, "Linux server console"). ZINC_NO_HINT=1 hides this.
```

Then the screen opens with the layout drawn and most Chinese words blank. Quit with **Ctrl+Q**. (The footer says `^q 離開`; the plain `q` key shows a QR code.)
The hint mentions `kmscon`; on 22.04 that package does not exist, so use `fbterm`:

```bash
sudo apt install -y fbterm fonts-wqy-microhei
fc-list :lang=zh family          # note one family name, for example "WenQuanYi Micro Hei"
sudo usermod -aG video "$USER"   # lets you write to the framebuffer; log out and in afterwards
ls -l /dev/fb0                   # must exist
```

Log out and in again after `usermod` (a group only counts for a new login). Then switch to a real console with **Ctrl+Alt+F3** (`tty3`; any of `tty1` to `tty6` works), log in, and run:

```bash
fbterm
```

No font option is needed. A later report found that `-n "WenQuanYi Micro Hei"` (not a fixed-width face) cut every character off, so leave `-n` out. If the text is too small or too big, give only a size with `-s` (pixel size, from fbterm's manual 📄), for example `fbterm -s 14`.
🧪 The tester found `-s 18` too big for their screen; `-s 14` and `-s 12` fit.
Ubuntu's `fbterm` calls itself `TERM=linux`. zinc (after 0.2.0 beta 3) sees that fbterm started it and draws for fbterm; you do not have to set anything.
**fbterm starts only on a real console.** 🧪 Over SSH, or inside `tmux`, it stops with `stdin isn't a interactive tty!`. Without the `video` group it cannot open `/dev/fb0`.
**Check:** type `echo 你好 繁體中文` and you should read it, not see squares or blanks. **UNVERIFIED:** the report says fbterm started; it does not say the Chinese was read, nor that zinc was run inside it.

The package names, the `video` group and `/dev/fb0` were checked by the tester on one machine 🧪. Still unknown: whether `/dev/fb0` exists on your hardware (a server with `nomodeset` or no graphics output may not have it), and whether
`fbterm` needs the extra permission its manual mentions for its shortcut keys (⚠️ UNVERIFIED):

```bash
sudo setcap 'cap_sys_tty_config+ep' "$(command -v fbterm)"     # only if fbterm complains about shortcuts
```

**If it fails**

| What you see | What it means | What to do |
|---|---|---|
| `stdin isn't a interactive tty!` | `fbterm` was started over SSH or inside `tmux` 🧪 | Start it on the real console (Ctrl+Alt+F3) |
| Text far too big or too small | The pixel size | Change `-s` (🧪 14 and 12 fit the tester's screen, 18 did not) |
| `fbterm: cannot open framebuffer device` | No `/dev/fb0`, or no permission | `ls -l /dev/fb0`; you need to be in group `video` (log out and in); if there is no `/dev/fb0` at all, fbterm cannot work on this machine |
| Squares instead of Chinese | The font family name is wrong | Copy the name from `fc-list :lang=zh family` exactly |
| Wide characters overlap | Ambiguous-width characters | add `-a` to the `fbterm` command (the option is in the manual 📄) |

**Fallbacks if `fbterm` does not work:** connect from another computer with SSH (its terminal draws Chinese), or read zinc with Chinese blank:
the web addresses are plain ASCII, and the keys are the same (Part 5 lists them).

**Undo:** `sudo apt remove fbterm fonts-wqy-microhei && rm -f ~/.fbtermrc && sudo gpasswd -d "$USER" video`

---

## Part 5. Run zinc and make your first link

```bash
zinc
```

✅ sandbox. With cloudflared missing the bottom of the screen shows (copied from the run):

```
 找不到 cloudflared：請安裝，或設環境變數
 ZINC_CLOUDFLARED 指向它。
```

With cloudflared installed (Part 2) there is no such message. Then:

1. Press **n**. Type or paste a target address, for example `https://example.com`. The form is in Chinese; the first field is the address.
   🧪 In zinc **0.1.2** the cursor is not in that first box when the form opens: press **Tab** to move into it (typing did nothing until then for the tester). From 0.2.0 on it is there at once (🔎 `AUTO_FOCUS` in the source; ⚠️ not yet seen on a real terminal). Do not count on the mouse: the Linux console has none, and clicking over SSH has not been checked.
2. Press **Enter**. After a few seconds the row turns `● 運作` and shows an address like `https://quiet-fox-lake-dew.trycloudflare.com/kR3x9QmZpL2w`
   (README example). The part after the last `/` is the secret.
3. Write down the **whole** address. There is no clipboard on the console, so key **c** (copy) does nothing useful here. You can press **q** for a QR code
   and scan it with a phone (it needs 41×25 characters on a link of about 70; an 80×25 console just fits 🔎).

| Key | Does |
|---|---|
| `n` | New link |
| `d` | End it gracefully (visitors see a "gone" page) |
| `D` | Kill the tunnel now |
| `e` | Add 10 minutes |
| `p` | Pause or resume |
| `q` | QR code (`s` saves a PNG) |
| `Ctrl+Q` | Quit zinc (**every link ends**, see Part 6) |

⚠️ UNVERIFIED on 22.04: making a link and testing it with `curl`; the tester's report does not include it.

**Check (the real test): from a second console.** Press **Alt+F2** and log in (⚠️ UNVERIFIED inside `fbterm`; if Alt+F2 does nothing there, run zinc inside `tmux` as in Part 6 and open a second window with **Ctrl+B**, then **C**). Run, with your own address:

```bash
curl -s -o /dev/null -w '%{http_code}\n' "https://quiet-fox-lake-dew.trycloudflare.com/kR3x9QmZpL2w"
curl -s -o /dev/null -w '%{http_code}\n' "https://quiet-fox-lake-dew.trycloudflare.com/"
```

- With the secret, a visitor is passed on (a redirect or the gate's page, depending on the gate you chose; ⚠️ the exact code is UNVERIFIED).
- Without it, **404** 🔎 (README: "anyone without it gets a plain 404").

Return to zinc with **Alt+F1** (or **Ctrl+B**, then **0**, in `tmux`). In the table, the visitor count goes up. If it does, you have a working zinc and a working tunnel.

**If it fails**

| What you see | What it means | What to do |
|---|---|---|
| The row stays on "starting" and then dies with `提前結束` or `沒拿到 trycloudflare 網址` | cloudflared could not reach Cloudflare | Run `cloudflared tunnel --url http://127.0.0.1:8080` by hand (with something listening there) to see the real error. ✅ sandbox example when there was no network: `failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": dial tcp: lookup api.trycloudflare.com ...: no such host` → fix DNS/outbound access |
| `~/.cloudflared/config.yaml 存在` warning | A tunnel config file makes quick tunnels fail (Cloudflare's rule; zinc checks for it 🔎) | `mv ~/.cloudflared/config.yaml ~/.cloudflared/config.yaml.off` |
| `找不到 cloudflared` | Not on the `PATH` | `command -v cloudflared`; or `export ZINC_CLOUDFLARED=/full/path/to/cloudflared` |
| Everything works, but one visitor sees a "confirm first" page | zinc's pre-flight found something about your target and stops visitors until they confirm | This is a feature: see the README ("Safety checks") |

**Undo:** `Ctrl+Q`. There is nothing left behind: links live in memory only 🔎 (`Store(":memory:")`).

---

## Part 6. Keeping it running (there is no service, on purpose)

zinc is a screen program, not a background service: it has no daemon mode, no `systemd` unit, and no log file 🔎. Links live in memory and **die with the
process, as the tunnels do**. A quick-tunnel address also changes every time. So for zinc, "keep it running" means "keep the screen program open".

To keep it open when you log out of the console, run it inside `tmux` (it is in Part 1):

```bash
tmux new -s zinc        # a new session called zinc
zinc                    # start zinc inside it
# detach and leave it running: press Ctrl+B, then D
tmux attach -t zinc     # come back later
tmux kill-session -t zinc   # ends zinc and every link
```

To look at what zinc shows from another computer, over SSH, without a phone or a photo: `tmux capture-pane -p -t zinc` prints the screen as text 🧪 (the tester used it). It only works for a tmux session, not for `fbterm` alone.

⚠️ UNVERIFIED: running `tmux` inside `fbterm` (Part 4). If the Chinese goes wrong inside `tmux`, run `zinc` directly in `fbterm` instead.
A reboot ends all links. Start zinc again after it. A `systemd` unit that restarts zinc on boot would need a terminal to draw on and the links would still be new
ones, so this guide does not offer one.

**Where things are** 🔎

| What | Where |
|---|---|
| Settings file | `~/.config/zinc/config.json` (or `$XDG_CONFIG_HOME/zinc/config.json`). Written only when you change something, readable by you only; holds API keys in plain text |
| Links, visitors, statistics | Memory only. Press **x** to export to CSV and JSON before you quit |
| Logs | zinc writes none. cloudflared's last 30 lines are kept in memory for the screen |
| Changing a setting for one run | `ZINC_<NAME>=value zinc` (for example `ZINC_THEME=dark zinc`) |
| What each setting does | `zinc --help-settings basic` (or `advanced`, `expert`) |

---

## Part 7. Upgrade and back up

```bash
pipx upgrade zinc-link                                  # zinc
sudo apt update && sudo apt install --only-upgrade cloudflared   # cloudflared
zinc --version
```

If you used the `venv`: `~/zinc-venv/bin/pip install -U zinc-link`.

**Back up** the one thing worth backing up, the settings file (it holds your API keys, so keep the copy private):

```bash
install -m 600 ~/.config/zinc/config.json ~/zinc-config.backup.json
```

Restore: `install -m 600 ~/zinc-config.backup.json ~/.config/zinc/config.json`. Links cannot be restored (Part 6).

---

## Part 8. Remove everything

```bash
pipx uninstall zinc-link                    # or: rm -rf ~/zinc-venv ~/.local/bin/zinc
rm -rf ~/.config/zinc ~/zinc-config.backup.json
sudo apt remove -y cloudflared
sudo rm -f /etc/apt/sources.list.d/cloudflared.list /usr/share/keyrings/cloudflare-main.gpg
sudo apt update
# only if you installed them for this guide:
sudo apt remove -y fbterm fonts-wqy-microhei tmux pipx && rm -f ~/.fbtermrc
```

---

## Report back (for the first person who follows this)

Please send, for each part: the part number, whether it worked, and the output of these commands. Remove API keys and the secret part of any address first.

```bash
lsb_release -ds; uname -r; python3 --version; pipx --version; cloudflared --version; zinc --version
echo "$TERM"; locale charmap; ls -l /dev/fb0; fc-list :lang=zh family | head -3
```

For what zinc showed, `tmux capture-pane -p -t zinc > screen.txt` saves the screen as text (remove the secret part of any address from it first).

---

## Screenshots to take (draft list)

You do not need a phone. Inside `tmux` (over SSH or on the console), `tmux capture-pane -p -t zinc > S6.txt` saves what is on the screen as text 🧪. For a picture of the server's real screen, `field-test/ft shot NAME` in the repository (run from SSH; needs the `video` group) writes a PNG, and `fbgrab` (package `fbgrab`) does the same job; both are ⚠️ UNVERIFIED on real hardware. Each capture gets a one-line caption.

| # | Where | What the picture must show |
|---|---|---|
| S1 | Part 1 | `python3 --version`, `echo $TERM` = `linux` and `locale charmap` = `UTF-8` in one screen |
| S2 | Part 2 | `cloudflared --version` after the apt install |
| S3 | Part 3 | `zinc --version` and `zinc --config-path` |
| S4 | Part 4 | zinc on the kernel console **without** fbterm: the English hint, then the screen with blank Chinese |
| S5 | Part 4 | The same screen inside `fbterm` with Chinese readable |
| S6 | Part 5 | The new-link form with an address typed in |
| S7 | Part 5 | The table with one `● 運作` row (blur or replace the secret part of the address before publishing) |
| S8 | Part 5 | The `curl` check on the second console: one 404 and one passed-on request |
| S9 | Part 6 | `tmux ls` showing the `zinc` session |

Do not publish a picture that shows a real address with its secret, an API key, a hostname or IP of the server, or a username other than the one you
want public.
