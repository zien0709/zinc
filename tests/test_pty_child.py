"""The pseudo-terminal that the other tests start zinc in has the size they ask for, whatever the test run itself inherited.

It did not: on GitHub's Python 3.10 the workers carried COLUMNS=80 and LINES=24, zinc believed them over the terminal it had been
given, left the QR code out as too big, and the test that looks for one found nothing."""
from __future__ import annotations

import os
import select
import signal
import sys
import time

import pytest

from tests.pty_child import spawn

ASK = "import os, shutil; print(tuple(shutil.get_terminal_size()), tuple(os.get_terminal_size(1)), flush=True)"


@pytest.mark.skipif(sys.platform == "win32", reason="no pseudo-terminals on Windows")
def test_the_child_sees_the_size_it_was_given_not_the_one_the_test_run_inherited(tmp_path):
    env = {**os.environ, "COLUMNS": "80", "LINES": "24"}
    pid, fd = spawn([sys.executable, "-c", ASK], env, tmp_path, rows=42, columns=128)
    said, end = b"", time.time() + 20
    try:
        while time.time() < end:
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            try:
                chunk = os.read(fd, 1024)
            except OSError:                             # the child has ended
                break
            if not chunk:
                break
            said += chunk
    finally:
        os.kill(pid, signal.SIGKILL)                    # our own child; it has normally ended already
        os.waitpid(pid, 0)
        os.close(fd)
    assert b"(128, 42) (128, 42)" in said, said
