"""What zinc knows about the terminal it runs in.

The Linux kernel console (TERM=linux, what you get at a server's keyboard and screen with no SSH) cannot draw Chinese and has no
glyphs for most of the block and box characters. zinc's interface stays Traditional Chinese on purpose (see CONTRIBUTING: one
language keeps the project small and the code easy to follow), so on that console zinc does three small things instead: it says
so before it starts (in plain ASCII, the one thing the console can show), it draws with characters the console has, and it
makes the QR code fit a small screen. The way to get Chinese there is to run zinc inside fbterm with a CJK font, see README "Linux server console"."""
from __future__ import annotations

import os
from typing import Mapping, Optional

HINT = (
    "zinc: this is the Linux kernel console (TERM=linux). It cannot draw Chinese,\n"
    "      so most of the screen will be blank. To read it, run zinc inside fbterm\n"
    "      with a CJK font (README, \"Linux server console\").\n"
    "      ZINC_NO_HINT=1 hides this.\n"
)
HINT_SECONDS = 2.0           # long enough to read four lines before the full-screen interface takes over


def on_linux_console(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get("TERM", "") == "linux"


def console_hint(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The ASCII message to print before the TUI starts, or None when it is not the kernel console (or the host turned it off)."""
    e = os.environ if env is None else env
    if not on_linux_console(e) or e.get("ZINC_NO_HINT"):
        return None
    return HINT
