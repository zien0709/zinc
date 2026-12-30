"""What zinc knows about the terminal it runs in.

The Linux kernel console (TERM=linux, what you get at a server's keyboard and screen with no SSH) cannot draw Chinese and has no
glyphs for most of the block and box characters. zinc's interface stays Traditional Chinese on purpose (see CONTRIBUTING: one
language keeps the project small and the code easy to follow), so on that console zinc does three small things instead: it says
so before it starts (in plain ASCII, the one thing the console can show), it draws with characters the console has, and it
makes the QR code fit a small screen. The way to get Chinese there is to run zinc inside fbterm with a CJK font, see README "Linux server console".

fbterm draws the Chinese but does not read colour codes the way other terminals do (its source, src/lib/vterm_action.cpp):
it ignores the bright colours 90-97 and 100-107, reads 38 as "cyan, underlined", paints underlined text cyan and italic text green,
and keeps its 256 colours behind codes of its own, ESC[1;N} and ESC[2;N}. Sent the usual codes, a QR code drawn black on white came
out black on black and nothing showed which field was selected. So there zinc rewrites every colour on its way out.

Its TERM is not the same everywhere: newer sources set "fbterm", while the 1.7 that Debian and Ubuntu package sets "linux", the same
as the bare kernel console (its manual says to set TERM=fbterm yourself). name_fbterm does that when fbterm is what started zinc."""
from __future__ import annotations

import os
import re
import subprocess
from typing import Callable, Mapping, MutableMapping, Optional

HINT = (
    "zinc: this is the Linux kernel console (TERM=linux). It cannot draw Chinese,\n"
    "      so most of the screen will be blank. To read it, run zinc inside fbterm\n"
    "      with a CJK font (README, \"Linux server console\").\n"
    "      ZINC_NO_HINT=1 hides this message and the pause.\n"
)
CLEAR = "\x1b[0m\x1b[2J\x1b[H"   # put the colours back, clear the screen, cursor to the top left: what the console needs when zinc ends
HINT_SECONDS = 6.0           # four lines of English, read by someone looking at a screen that is about to go blank: 2 seconds was too short (it took a screen recording to read it)


def on_linux_console(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get("TERM", "") == "linux"


def on_fbterm(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get("TERM", "") == "fbterm"


def _process(pid: int) -> tuple[str, int]:
    """A running process's (name, parent's pid), read from /proc (Linux); ("", 0) where that cannot be read."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            head, _, tail = f.read().rpartition(")")          # the name is in brackets and may itself contain one
        return head.partition("(")[2], int(tail.split()[1])
    except (OSError, ValueError, IndexError):
        return "", 0


def started_by_fbterm(pid: int, process: Callable[[int], tuple[str, int]] = _process) -> bool:
    """True when `pid` or something above it is fbterm."""
    for _ in range(64):
        name, parent = process(pid)
        if name == "fbterm":
            return True
        if parent <= 1:
            break
        pid = parent
    return False


def name_fbterm(env: Optional[MutableMapping[str, str]] = None, started: Callable[[int], bool] = started_by_fbterm) -> None:
    """Under an fbterm that calls itself "linux", say what it is, so that everything after this treats it as fbterm."""
    env = os.environ if env is None else env
    if env.get("TERM") == "linux" and started(os.getpid()):
        env["TERM"] = "fbterm"


def in_tmux_on_fbterm(env: Optional[Mapping[str, str]] = None) -> bool:
    """tmux inside fbterm: in there TERM says "screen", which Textual reads as 16 colours (orange came out red, blue teal). The screen
    that draws is still fbterm, with 256, and tmux does the translating, so it is enough to know. Asked only inside tmux."""
    env = os.environ if env is None else env
    if not env.get("TMUX"):
        return False
    try:
        asked = subprocess.run(["tmux", "display-message", "-p", "#{client_termname} #{client_pid}"], capture_output=True,
                               encoding="utf-8", errors="replace", timeout=2)
    except (OSError, subprocess.SubprocessError):
        return False
    name, _, pid = asked.stdout.strip().partition(" ")
    return name == "fbterm" or (name == "linux" and pid.isdigit() and started_by_fbterm(int(pid)))


def fbterm_colours(data: str) -> str:
    """The same output with every colour written the way fbterm reads it; everything that is not a colour is left alone."""
    return re.sub(r"\x1b\[([0-9;]*)m", _for_fbterm, data)


def _for_fbterm(found: "re.Match[str]") -> str:
    given = found.group(1).split(";")
    kept, colours, i = [], [], 0
    while i < len(given):
        n = int(given[i] or 0)
        if n in (38, 48) and given[i + 1:i + 2] == ["5"]:
            colours.append((1 if n == 38 else 2, int(given[i + 2])))
            i += 3
        elif n in (38, 48) and given[i + 1:i + 2] == ["2"]:           # 24-bit: the nearest of the 256
            colours.append((1 if n == 38 else 2, _nearest_of_256(*(int(x) for x in given[i + 2:i + 5]))))
            i += 5
        else:
            if 90 <= n <= 97:
                colours.append((1, n - 82))
            elif 100 <= n <= 107:
                colours.append((2, n - 92))
            elif n not in (3, 4):                                     # italic and underline would repaint the text green or cyan
                kept.append(given[i])
            i += 1
    plain = f"\x1b[{';'.join(kept)}m" if kept else ""                  # first: a reset in it would undo the private codes
    return plain + "".join(f"\x1b[{layer};{colour}}}" for layer, colour in colours)


def _nearest_of_256(red: int, green: int, blue: int) -> int:
    from rich.color import Color, ColorSystem
    return Color.from_rgb(red, green, blue).downgrade(ColorSystem.EIGHT_BIT).number


def console_farewell(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """What to write when zinc ends, or None. Most terminals put back what was on the screen before zinc (the alternate screen);
    the kernel console and fbterm have none, so without this the interface stays on the screen and only scrolls away after many Enter presses."""
    return CLEAR if on_linux_console(env) or on_fbterm(env) else None


def console_hint(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The ASCII message to print before the TUI starts, or None when it is not the kernel console (or the host turned it off)."""
    e = os.environ if env is None else env
    if not on_linux_console(e) or e.get("ZINC_NO_HINT"):
        return None
    return HINT
