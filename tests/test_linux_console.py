"""zinc at a server's own keyboard and screen (task 28): the Linux kernel console, TERM=linux, no SSH.

It cannot draw Chinese and has no glyphs for the eighth blocks or rounded corners; its screen is often 80x25. zinc keeps its
Traditional Chinese interface on purpose, so these tests pin what it does instead: an ASCII hint before it starts, characters the
console has, a QR code that fits, and colours the console can show (measured, not assumed: see the pty tests)."""
from __future__ import annotations

import collections
import io
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_qr_dialog import painted, shows
from tests.test_tui import drive
from zinc import __main__ as entry
from zinc.qr import fit_qr, qr_size, qr_text
from zinc.term import CLEAR, HINT, HINT_SECONDS, console_farewell, console_hint, on_linux_console
from zinc.tui import QRScreen
from zinc.view import _SPARK, _SPARK_ASCII, spark

ROOT = Path(__file__).resolve().parent.parent
URL = "https://abcd-efgh-ijkl-mnop.trycloudflare.com/" + "x" * 22        # a real-sized link: 68 characters


# ---- the hint ---------------------------------------------------------------------------------------------------------------------
def test_only_the_kernel_console_gets_the_hint_and_the_host_can_turn_it_off():
    assert console_hint({"TERM": "linux"}) == HINT
    for other in ("xterm-256color", "xterm", "screen", "tmux-256color", "dumb", "vt100", "linux-16color", ""):
        assert console_hint({"TERM": other}) is None, other
    assert console_hint({}) is None
    assert console_hint({"TERM": "linux", "ZINC_NO_HINT": "1"}) is None
    assert on_linux_console({"TERM": "linux"}) and not on_linux_console({"TERM": "xterm"})


def test_the_hint_is_plain_ascii_that_fits_an_80_column_screen_and_says_what_to_do():
    assert HINT.isascii(), "the console cannot show anything else"
    lines = HINT.splitlines()
    assert 1 <= len(lines) <= 4 and max(map(len, lines)) <= 79, [len(x) for x in lines]
    assert "fbterm" in HINT and "kmscon" not in HINT and "CJK" in HINT and "README" in HINT and "ZINC_NO_HINT" in HINT and "TERM=linux" in HINT
    assert "the pause" in HINT, "the screen holds still for a few seconds: say that ZINC_NO_HINT=1 ends that too"


def test_the_hint_stays_long_enough_to_read_and_both_readmes_say_how_long():
    """It was 2 seconds, which nobody could read (it took a screen recording). The number is the one the READMEs promise, in both languages."""
    assert HINT_SECONDS >= 5, "four lines of English for a person looking at a screen that is about to go blank"
    said = []
    for name, pattern in (("README.md", r"waits (\d+) seconds"), ("README.zh-Hant.md", r"等 (\d+) 秒")):
        found = re.findall(pattern, _console_section(name))
        assert len(found) == 1, f"{name} must say once how long the hint stays"
        said.append(int(found[0]))
    assert said == [int(HINT_SECONDS)] * 2, (said, HINT_SECONDS)


class Screen(io.StringIO):
    def __init__(self, log, tty):
        super().__init__()
        self.log, self.tty = log, tty

    def write(self, text):
        self.log.append("hint")
        return super().write(text)

    def isatty(self):
        return self.tty


def run_main(monkeypatch, term, *, tty, hide=False, crash=False):
    """Call main() with a fake interface, returning what happened in which order."""
    log: list = []
    slept: list = []
    err = Screen(log, tty)

    class FakeApp:
        def __init__(self, *a, **k):
            log.append("app")

        def run(self):
            log.append("run")
            if crash:
                raise RuntimeError("the interface crashed")

    import zinc.tui
    monkeypatch.setattr(zinc.tui, "ZincApp", FakeApp)
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.setenv("TERM", term)
    monkeypatch.delenv("ZINC_NO_HINT", raising=False)
    if hide:
        monkeypatch.setenv("ZINC_NO_HINT", "1")
    try:
        entry.main([], sleep=slept.append)
    except RuntimeError:
        assert crash, "only the crash this helper asks for may get out"
        log.append("crashed")
    return log, slept, err.getvalue()


def test_main_prints_the_hint_before_the_interface_starts_and_waits_a_moment_when_somebody_is_looking(monkeypatch):
    log, slept, text = run_main(monkeypatch, "linux", tty=True)
    assert text == HINT + CLEAR and log[0] == "hint" and log.index("app") > log.index("hint")
    assert slept == [HINT_SECONDS]


def test_leaving_zinc_on_the_kernel_console_clears_the_screen_because_the_console_cannot_put_it_back(monkeypatch):
    """Every other terminal puts back what was on screen before zinc started; the kernel console has no alternate screen, so zinc's interface
    stayed on the screen after it ended and scrolled away only after many Enter presses (reported from a real server)."""
    log, slept, text = run_main(monkeypatch, "linux", tty=True)
    assert log == ["hint", "app", "run", "hint"], "the clear comes after the interface has ended, and is one more write to the screen"
    assert text.endswith(CLEAR)


def test_the_screen_is_cleared_even_when_the_interface_crashed_and_the_crash_is_still_reported(monkeypatch):
    log, slept, text = run_main(monkeypatch, "linux", tty=True, crash=True, hide=True)
    assert log == ["app", "run", "hint", "crashed"], "the clear is written before the crash gets out, and the crash does get out"
    assert text == CLEAR, "a crash must not leave the interface on the console"


def test_the_clear_sequence_is_plain_ascii_that_resets_clears_and_homes_and_only_screens_without_an_alternate_one_get_it():
    assert CLEAR.isascii() and "\x1b[0m" in CLEAR and "\x1b[2J" in CLEAR and CLEAR.endswith("\x1b[H")
    assert console_farewell({"TERM": "linux"}) == CLEAR
    assert console_farewell({"TERM": "linux", "ZINC_NO_HINT": "1"}) == CLEAR, "turning the hint off does not leave the interface on the screen"
    for other in ("xterm-256color", "screen", "tmux-256color", "dumb", ""):
        assert console_farewell({"TERM": other}) is None, other
    assert console_farewell({}) is None


def test_main_does_not_wait_when_nobody_is_looking(monkeypatch):
    log, slept, text = run_main(monkeypatch, "linux", tty=False)
    assert text == HINT and slept == [], "stderr is a file or a pipe: a pause (or an escape sequence) would only get in a script's way"


def test_main_says_nothing_on_other_terminals(monkeypatch):
    log, slept, text = run_main(monkeypatch, "xterm-256color", tty=True)
    assert text == "" and slept == [] and log == ["app", "run"]


def test_when_the_hint_is_turned_off_there_is_no_message_and_no_wait_but_the_screen_is_still_cleared_at_the_end(monkeypatch):
    log, slept, text = run_main(monkeypatch, "linux", tty=True, hide=True)
    assert text == CLEAR and slept == [] and log == ["app", "run", "hint"]


# ---- characters the console has -----------------------------------------------------------------------------------------------------
def test_the_activity_sparkline_is_ascii_on_the_kernel_console_and_blocks_elsewhere(monkeypatch):
    values = [0, 1, 2, 5, 9, 9, 3]
    monkeypatch.setenv("TERM", "linux")
    plain = spark(values)
    assert plain.isascii() and len(plain) == len(values) and set(plain) <= set(_SPARK_ASCII)
    assert plain[0] == _SPARK_ASCII[0] and plain[4] == _SPARK_ASCII[7], "zero is the lowest mark and the peak the highest"
    assert spark([0, 0, 0]) == _SPARK_ASCII[0] * 3
    monkeypatch.setenv("TERM", "xterm-256color")
    fancy = spark(values)
    assert set(fancy) <= set(_SPARK) and not fancy.isascii()


def test_the_ascii_ramp_rises_with_the_values(monkeypatch):
    monkeypatch.setenv("TERM", "linux")
    marks = [_SPARK_ASCII.index(spark([v, 8])[0]) for v in range(0, 9)]
    assert marks == sorted(marks) and marks[0] < marks[-1]
    assert len(set(_SPARK_ASCII)) == 8 == len(_SPARK)


def css_of_the_app(term):
    env = {k: v for k, v in os.environ.items() if k != "TERM"}
    env["TERM"] = term
    out = subprocess.run([sys.executable, "-c", "import zinc.tui as t; print(t.ZincApp.CSS)"], cwd=ROOT, env=env,
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return out.stdout


def test_dialogs_have_square_corners_on_the_kernel_console_and_rounded_ones_elsewhere():
    assert "border:round" not in css_of_the_app("linux") and "border:solid $primary;background" in css_of_the_app("linux")
    assert "border:round $primary" in css_of_the_app("xterm-256color")


# ---- a QR code that fits ---------------------------------------------------------------------------------------------------------------
def test_the_qr_drops_to_a_weaker_error_correction_to_fit_80x25_and_not_before():
    level, w, h, fits = fit_qr(URL, 2, "m", 80, 25)
    assert (level, fits) == ("l", True) and w <= 80 and h <= 25
    assert fit_qr(URL, 2, "m", 120, 40)[::3] == ("m", True), "a big screen keeps what the host asked for"
    assert fit_qr(URL, 2, "h", 120, 60)[::3] == ("h", True)
    assert fit_qr(URL, 2, "l", 80, 25)[::3] == ("l", True)


def test_when_even_the_smallest_code_does_not_fit_it_says_how_big_a_screen_it_needs():
    level, w, h, fits = fit_qr(URL, 2, "m", 80, 24)
    cols, lines = qr_size(URL, 2, "l")
    assert (level, fits) == ("l", False) and (w, h) == (cols + 4, lines + 6) == (41, 25)
    assert fit_qr(URL, 2, "m", 40, 60)[3] is False and fit_qr(URL, 2, "m", 60, 20)[3] is False


def test_each_step_down_really_makes_the_code_smaller_and_an_unknown_level_means_m():
    sizes = [qr_size(URL, 2, lv)[0] for lv in "hqml"]
    assert sizes == sorted(sizes, reverse=True) and sizes[0] > sizes[-1]
    assert fit_qr(URL, 2, "zz", 120, 40) == fit_qr(URL, 2, "m", 120, 40) and fit_qr(URL, 2, "M", 120, 40)[0] == "m"


def test_the_qr_dialog_on_an_80x25_screen_paints_the_whole_code_inside_the_screen_and_says_what_it_changed(tmp_path):
    seen = {}

    async def t(app, pilot, store, mgr, s):
        app.push_screen(QRScreen(URL, "id"))
        await pilot.pause(0.5)
        seen["rows"] = painted(app)
        seen["note"] = app.screen.query_one("#qrnote").region
        seen["box"] = app.screen.query_one(".qrbox").region
    drive(t, tmp_path, size=(80, 25))
    assert len(seen["rows"]) == 25
    assert shows(seen["rows"], qr_text(URL, 2, "l")), "the whole code, with the weaker error correction, must be on the screen"
    assert any("M 降到 L" in row for row in seen["rows"])
    box = seen["box"]
    assert box.x >= 0 and box.y >= 0 and box.right <= 80 and box.bottom <= 25, box
    assert any(URL in row for row in seen["rows"]) and any("esc 返回" in row for row in seen["rows"])


def test_the_qr_dialog_on_a_screen_that_is_too_small_gives_its_size_in_ascii_too(tmp_path):
    seen = {}

    async def t(app, pilot, store, mgr, s):
        app.push_screen(QRScreen(URL, "id"))
        await pilot.pause(0.5)
        seen["rows"], seen["has_qr"] = painted(app), bool(app.screen.query("#qrfull"))
    drive(t, tmp_path, size=(80, 24))
    text = "\n".join(seen["rows"])
    assert seen["has_qr"] is False
    assert "終端機太小（需要 41×25，現在 80×24）" in text
    assert "QR needs 41x25 cells, this screen is 80x24. Press s to save a PNG." in text


# ---- the real program in a real pseudo-terminal -------------------------------------------------------------------------------------------
needs_pty = pytest.mark.skipif(sys.platform == "win32", reason="no pseudo-terminals on Windows")


def run_in_pty(term, extra=None, seconds=HINT_SECONDS + 7.0):
    """Start `python -m zinc` as if on a console named `term`, answer the terminal queries, and return what it wrote."""
    import fcntl
    import pty
    import select
    import signal
    import struct
    import tempfile
    import termios
    home = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if k not in ("COLORTERM", "TERM", "NO_COLOR", "LANG", "LC_ALL", "ZINC_NO_HINT")}
    env.update(TERM=term, HOME=home, XDG_CONFIG_HOME=home + "/.config", APPDATA=home, LANG="C.UTF-8", PYTHONPATH=str(ROOT))
    env.update(extra or {})
    pid, fd = pty.fork()
    if pid == 0:                                        # pragma: no cover - the child
        os.chdir(home)
        os.execvpe(sys.executable, [sys.executable, "-m", "zinc"], env)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 25, 80, 0, 0))
    buf, end, drawn = b"", time.time() + seconds, None
    while time.time() < end:
        ready, _, _ = select.select([fd], [], [], 0.2)
        if ready:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            if b"\x1b[6n" in chunk or b"\x1b[?" in chunk:
                os.write(fd, b"\x1b[1;1R")
            if drawn is None and b"\x1b[?1049h" in buf:
                drawn = time.time()
        if drawn is not None and time.time() - drawn > 1.5:
            break
    try:
        os.write(fd, b"\x11")                           # ctrl+q
        leaving = time.time() + 2.0                     # and read what zinc writes on its way out
        while time.time() < leaving:
            ready, _, _ = select.select([fd], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(fd, 65536)
                except OSError:                         # the program has ended and the pty is closed
                    break
                if not chunk:
                    break
                buf += chunk
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    except OSError:
        pass
    os.close(fd)
    return buf.decode("utf-8", "replace")


def colour_kinds(text):
    kinds = collections.Counter()
    for sgr in re.findall(r"\x1b\[([0-9;:]*)m", text):
        parts = sgr.replace(":", ";").split(";")
        for i, p in enumerate(parts):
            if p in ("38", "48") and parts[i + 1:i + 2] == ["2"]:
                kinds["truecolor"] += 1
            elif p in ("38", "48") and parts[i + 1:i + 2] == ["5"]:
                kinds["256"] += 1
            elif p.isdigit() and (30 <= int(p) <= 37 or 40 <= int(p) <= 47 or 90 <= int(p) <= 97 or 100 <= int(p) <= 107):
                kinds["16"] += 1
    return kinds


@needs_pty
def test_on_the_kernel_console_the_real_program_says_so_in_ascii_first_and_only_uses_colours_the_console_has():
    out = run_in_pty("linux")
    first_escape = out.index("\x1b")
    before = out[:first_escape]
    assert before.replace("\r\n", "\n") == HINT, f"the hint must be the first thing on the screen, before any escape sequence: {before!r}"
    kinds = colour_kinds(out)
    assert kinds["16"] > 0, "the program drew nothing, so this proves nothing"
    assert kinds["truecolor"] == 0 and kinds["256"] == 0, dict(kinds)
    assert out.endswith(CLEAR), f"zinc must clear the screen as the last thing it does: {out[-60:]!r}"


@needs_pty
def test_on_a_modern_terminal_the_same_program_prints_no_hint_and_does_use_rich_colour():
    """The control for the test above: it shows that the colour check CAN see 24-bit colour when the terminal has it."""
    out = run_in_pty("xterm-256color", {"COLORTERM": "truecolor"})
    assert "kernel console" not in out and out.lstrip("\r\n").startswith("\x1b")
    assert CLEAR not in out, "a terminal that has an alternate screen puts the screen back by itself"
    assert colour_kinds(out)["truecolor"] > 0, dict(colour_kinds(out))


def test_the_suite_does_not_inherit_the_terminal_of_the_machine_it_runs_on():
    """Run it from a kernel console (TERM=linux) and the little graph turns to ASCII; without conftest's fixture, test_sim_parity
    and others would fail only there. The fixture hands every test a different terminal; the ones above ask for linux themselves."""
    assert os.environ.get("TERM") != "linux"
    assert not on_linux_console()


# ---- what the README says to do about it: the way one tester actually got fbterm to start --------------------------------------------
def _console_section(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    start = text.index("### Linux ")
    return text[start:text.index("\n## ", start)]


@pytest.mark.parametrize("name,never_remote", [("README.md", "never over SSH or inside tmux"), ("README.zh-Hant.md", "透過 SSH 或在 tmux 裡都不行")])
def test_readme_gives_the_fbterm_recipe_the_tester_found_and_not_the_one_that_does_not_exist_on_22_04(name, never_remote):
    section = _console_section(name)
    assert "sudo apt install fbterm fonts-wqy-microhei" in section
    assert 'sudo usermod -aG video "$USER"' in section, "without the video group fbterm cannot open /dev/fb0"
    assert "Ctrl+Alt+F3" in section, "fbterm starts only on a real console"
    assert 'fbterm -n "WenQuanYi Micro Hei" -s 14' in section, "-s 18 was too big on the real screen"
    assert "-s 18" in section and "-s 12" in section
    assert "stdin isn't a interactive tty!" in section, "what fbterm says over SSH or in tmux"
    assert never_remote in section, "fbterm cannot be started over SSH or inside tmux"
    assert "apt install kmscon" not in section, "kmscon is not packaged on Ubuntu 22.04"
    assert "UNVERIFIED" in section, "nobody has confirmed zinc's Chinese inside fbterm"


@pytest.mark.parametrize("name, says", [("README.md", "When you leave zinc it clears the screen"), ("README.zh-Hant.md", "離開 zinc 時會把畫面清掉")])
def test_both_readmes_say_that_leaving_zinc_clears_the_console_and_that_a_real_console_has_not_been_seen(name, says):
    bullets = [b for b in _console_section(name).split("\n- ") if says in b]
    assert len(bullets) == 1, f"{name} must say it once"
    assert "UNVERIFIED" in bullets[0], "only a pseudo-terminal has been checked"


def test_the_hint_and_both_readmes_name_the_same_fix():
    for name in ("README.md", "README.zh-Hant.md"):
        assert "fbterm" in _console_section(name)
    assert "fbterm" in HINT and "Linux server console" in HINT
