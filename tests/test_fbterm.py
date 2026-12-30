"""zinc inside fbterm, the terminal that shows Chinese on a Linux server's own screen (reported from a real server: wrong
colours, no way to see where Tab had got to, and no QR code at all).

fbterm sets TERM=fbterm and does not read colour codes the way other terminals do. From its source (src/lib/vterm_action.cpp,
set_display_attr): it ignores the bright colours 90-97 and 100-107 and the background form 48;…, reads 38 as "cyan, underlined",
paints underlined text cyan and italic text green, and keeps its 256 colours behind codes of its own, ESC[1;N} and ESC[2;N}.
So a QR code drawn "black on white" came out black on black. These tests read what the real program writes by those rules."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from tests.pty_child import spawn
from zinc import term as zterm
from zinc.term import CLEAR, console_farewell, fbterm_colours, in_tmux_on_fbterm, on_fbterm

ROOT = Path(__file__).resolve().parent.parent
READ_BY_FBTERM = {0, 1, 2, 5, 7, 22, 27, 39, 49, *range(30, 38), *range(40, 48)}   # what it takes to mean what everyone means


def test_only_term_fbterm_counts():
    assert on_fbterm({"TERM": "fbterm"})
    for other in ("linux", "xterm-256color", "screen", "tmux-256color", ""):
        assert not on_fbterm({"TERM": other}), other
    assert not on_fbterm({})


@pytest.mark.parametrize("written, sent", [
    ("\x1b[0;38;5;231;48;5;17m", "\x1b[0m\x1b[1;231}\x1b[2;17}"),        # the private codes come after the reset, never before it
    ("\x1b[38;5;12m", "\x1b[1;12}"),                                       # nothing left over: a bare ESC[m would reset
    ("\x1b[1;97;104m", "\x1b[1m\x1b[1;15}\x1b[2;12}"),
    ("\x1b[90;100m", "\x1b[1;8}\x1b[2;8}"),
    ("\x1b[38;2;255;255;255;48;2;0;0;0m", "\x1b[1;231}\x1b[2;16}"),
    ("\x1b[3;4;31;47m", "\x1b[31;47m"),                                    # underline and italic would repaint the text
    ("\x1b[4m", ""),
    ("\x1b[m", "\x1b[m"),
    ("\x1b[0;7;39;49m", "\x1b[0;7;39;49m"),
    ("中文 ▀▄ \x1b[?25l\x1b[3;4H\x1b]52;c;aGk=\x07", "中文 ▀▄ \x1b[?25l\x1b[3;4H\x1b]52;c;aGk=\x07"),
])
def test_colours_become_codes_fbterm_reads(written, sent):
    assert fbterm_colours(written) == sent


def test_leaving_zinc_in_fbterm_clears_the_screen_because_fbterm_has_no_alternate_screen():
    assert console_farewell({"TERM": "fbterm"}) == CLEAR


# ---- the real program ------------------------------------------------------------------------------------------------------
needs_pty = pytest.mark.skipif(sys.platform == "win32", reason="no pseudo-terminals on Windows, and no fbterm")


def make_a_link_and_open_its_qr(term, tmp_path, extra=None, under=()):
    """Run `python -m zinc` with TERM=`term`, create a link, press q. Returns (everything written, what was written after q)."""
    import select
    import signal
    fake = tmp_path / "cloudflared"
    fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{ROOT / "tests" / "fake_cloudflared.py"}" "$@"\n', encoding="utf-8")
    fake.chmod(0o755)
    home = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if k not in ("COLORTERM", "NO_COLOR", "TMUX", "LC_ALL") and not k.startswith("TEXTUAL_")}
    env.update(TERM=term, HOME=home, XDG_CONFIG_HOME=home + "/.config", LANG="C.UTF-8", PYTHONPATH=str(ROOT),
               ZINC_CLOUDFLARED=str(fake))
    env.update(extra or {})
    pid, fd = spawn([*under, sys.executable, "-m", "zinc"], env, home, rows=42, columns=128)
    buf = bytearray()

    def read_for(seconds, until=None, since=0):
        end = time.time() + seconds
        while time.time() < end:
            if until is not None and until in buf[since:]:
                until, end = None, time.time() + 1.0     # seen: let the frame finish
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                return
            buf.extend(chunk)
            if b"\x1b[6n" in chunk:
                os.write(fd, b"\x1b[1;1R")

    try:
        read_for(20, b"\x1b[?1049h")
        os.write(fd, b"n")
        read_for(3)
        for ch in "https://nothing.invalid/x":
            os.write(fd, ch.encode())
            read_for(0.02)
        os.write(fd, b"\r")
        read_for(30, b"trycloudflare.com")
        pressed = len(buf)
        os.write(fd, b"q")
        read_for(20, b"PNG/SVG", since=pressed)
        os.write(fd, b"\x11")
        read_for(4)
    finally:
        os.kill(pid, signal.SIGKILL)                    # our own child, asked to quit just above
        os.waitpid(pid, 0)
        os.close(fd)
        shutil.rmtree(home, ignore_errors=True)
    return buf.decode("utf-8", "replace"), buf[pressed:].decode("utf-8", "replace")


def half_blocks_as_fbterm_paints_them(text):
    """(foreground, background) of every ▀ and ▄ in `text`, following set_display_attr and fbterm_specific."""
    fg, bg, reverse, cells = 7, 0, False, []
    for found in re.finditer(r"\x1b\[([0-9;]*)([m}])|([▀▄])", text):
        params, kind, block = found.groups()
        if block:
            cells.append((bg, fg) if reverse else (fg, bg))
            continue
        numbers = [int(x or 0) for x in params.split(";")]
        if kind == "}":
            if numbers[0] == 1:
                fg = numbers[1]
            elif numbers[0] == 2:
                bg = numbers[1]
            continue
        for p in numbers:
            if p == 0:
                fg, bg, reverse = 7, 0, False
            elif p == 7:
                reverse = True
            elif p == 27:
                reverse = False
            elif 30 <= p <= 37:
                fg = p - 30
            elif 40 <= p <= 47:
                bg = p - 40
            elif p == 39 or p == 38:
                fg = 7
            elif p == 49:
                bg = 0
    return cells


def plain_sgr_numbers(text):
    return {int(x or 0) for params in re.findall(r"\x1b\[([0-9;]*)m", text) for x in params.split(";")}


@needs_pty
def test_in_fbterm_the_real_program_writes_only_codes_fbterm_reads_and_the_qr_can_be_seen(tmp_path):
    everything, after_q = make_a_link_and_open_its_qr("fbterm", tmp_path)
    assert "PNG/SVG" in after_q, "the QR dialog did not open, so this proves nothing"
    assert plain_sgr_numbers(everything) <= READ_BY_FBTERM, sorted(plain_sgr_numbers(everything) - READ_BY_FBTERM)
    assert any(int(n) >= 16 for n in re.findall(r"\x1b\[[12];(\d+)\}", everything)), "fbterm has 256 colours: use them"
    cells = half_blocks_as_fbterm_paints_them(after_q)
    assert len(cells) > 100, len(cells)
    unseen = [c for c in cells if c[0] == c[1]]
    assert not unseen, f"{len(unseen)} of {len(cells)} QR cells are one solid colour, for example {unseen[:3]}"


@needs_pty
def test_other_terminals_get_none_of_fbterms_private_codes(tmp_path):
    """The control: the same run elsewhere keeps the ordinary 256-colour form."""
    everything, _ = make_a_link_and_open_its_qr("xterm-256color", tmp_path)
    assert not re.search(r"\x1b\[[0-9;]*\}", everything)
    assert re.search(r"\x1b\[[0-9;]*38;5;\d+", everything), "the program drew no 256-colour text, so this proves nothing"


# ---- tmux inside fbterm: TERM in there says "screen", the screen that draws is still fbterm (reported: orange came out red,
# the blue of the selected row teal, because zinc took itself to have 16 colours) ---------------------------------------------
def tmux_that_says(monkeypatch, answer):
    asked = []

    def run(command, **_):
        asked.append(command)
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(command, 0, answer, "")
    monkeypatch.setattr(zterm.subprocess, "run", run)
    return asked


@pytest.mark.parametrize("answer, expected", [
    ("fbterm\n", True), ("xterm-256color\n", False), ("linux\n", False), ("", False),
    (OSError("no tmux"), False), (subprocess.TimeoutExpired("tmux", 2), False),
])
def test_tmux_is_asked_which_terminal_is_behind_it(monkeypatch, answer, expected):
    asked = tmux_that_says(monkeypatch, answer)
    assert in_tmux_on_fbterm({"TMUX": "some-socket,1,0", "TERM": "screen"}) is expected
    assert asked == [["tmux", "display-message", "-p", "#{client_termname} #{client_pid}"]]


def test_nothing_is_run_outside_tmux(monkeypatch):
    asked = tmux_that_says(monkeypatch, "fbterm\n")
    assert not in_tmux_on_fbterm({"TERM": "screen"}) and asked == []


@needs_pty
@pytest.mark.parametrize("behind, colours_256", [("fbterm", True), ("vt220", False)])
def test_the_real_program_in_tmux_uses_256_colours_only_when_fbterm_is_behind_it(tmp_path, behind, colours_256):
    """A stand-in `tmux` on PATH answers the question; no real tmux is needed."""
    stand_in = tmp_path / "bin" / "tmux"
    stand_in.parent.mkdir()
    stand_in.write_text(f"#!/bin/sh\necho {behind}\n", encoding="utf-8")
    stand_in.chmod(0o755)
    extra = {"TMUX": "some-socket,1,0", "PATH": f"{stand_in.parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    everything, _ = make_a_link_and_open_its_qr("screen", tmp_path, extra)
    assert "trycloudflare.com" in everything, "no link was made, so this proves nothing"
    assert bool(re.search(r"\x1b\[[0-9;]*38;5;\d+", everything)) is colours_256
    assert not re.search(r"\x1b\[[0-9;]*\}", everything), "tmux translates; fbterm's own codes would be noise to it"


# ---- the fbterm that Debian and Ubuntu package says TERM=linux ----------------------------------------------------------------
def family(*names):
    """A stand-in process table: names from the child upwards; pid 100 is the child, its parent 101, and so on."""
    table = {100 + i: (name, 101 + i if i + 1 < len(names) else 1) for i, name in enumerate(names)}
    return lambda pid: table.get(pid, ("", 0))


@pytest.mark.parametrize("names, expected", [
    (("zinc", "bash", "fbterm", "login"), True), (("zinc", "bash", "tmux: server"), False), (("zinc", "bash", "login"), False),
    (("fbterm",), True), (("zinc", "fbterm-like", "fbtermx"), False), ((), False),
])
def test_fbterm_is_looked_for_all_the_way_up(names, expected):
    assert zterm.started_by_fbterm(100, family(*names)) is expected


def test_a_process_table_that_loops_does_not_hang():
    assert zterm.started_by_fbterm(100, lambda pid: ("bash", 100)) is False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc")
def test_the_real_process_table_is_read():
    name, parent = zterm._process(os.getpid())
    assert name and parent == os.getppid()
    assert zterm._process(2 ** 30) == ("", 0)


@pytest.mark.parametrize("term, under, after", [
    ("linux", True, "fbterm"), ("linux", False, "linux"), ("xterm-256color", True, "xterm-256color"), ("screen", True, "screen"),
])
def test_only_a_linux_that_fbterm_started_is_renamed(term, under, after):
    env = {"TERM": term}
    zterm.name_fbterm(env, started=lambda pid: under)
    assert env["TERM"] == after


@pytest.mark.parametrize("above, expected", [(True, True), (False, False)])
def test_tmux_started_from_an_fbterm_that_says_linux_is_still_recognised(monkeypatch, above, expected):
    tmux_that_says(monkeypatch, "linux 4321\n")
    asked_about = []
    monkeypatch.setattr(zterm, "started_by_fbterm", lambda pid: asked_about.append(pid) or above)
    assert in_tmux_on_fbterm({"TMUX": "some-socket,1,0", "TERM": "screen"}) is expected and asked_about == [4321]


@needs_pty
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc")
def test_the_real_program_under_an_fbterm_that_says_linux_draws_for_fbterm(tmp_path):
    """A shell script called `fbterm` stands above zinc, as the program itself does on a server's screen."""
    parent = tmp_path / "fbterm"
    parent.write_text('#!/bin/sh\n"$@"\nexit $?\n', encoding="utf-8")
    parent.chmod(0o755)
    everything, cells = make_a_link_and_open_its_qr("linux", tmp_path, under=[str(parent)])
    assert "trycloudflare.com" in everything, "no link was made, so this proves nothing"
    assert "cannot draw Chinese" not in everything
    assert re.search(r"\x1b\[1;\d+\}", everything), "fbterm's own colour codes were not used"
    assert len(cells) > 100, "no QR code"
