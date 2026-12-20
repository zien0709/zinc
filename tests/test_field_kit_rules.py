"""The field-test kit's checks that do not need a POSIX shell, so they run on Windows as well.

The rest of the kit's tests use shell scripts, tmux and POSIX paths and skip themselves whole on Windows (tests/test_field_test.py)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "field-test"


def stop_tmux(sock):
    """Stop the private tmux server, only where tmux is installed: machines without it skip the tmux tests (see needs_tmux).

    Tests that pretend a tool is installed patch shutil.which, and the patch is still on while box tears down, so a
    tmux that cannot be started is treated as a server that does not need stopping."""
    if shutil.which("tmux") is None:
        return
    try:
        subprocess.run(["tmux", "kill-server"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, env={**os.environ, "TMUX_TMPDIR": sock})
    except FileNotFoundError:
        pass


def test_a_machine_without_tmux_is_not_asked_to_stop_a_server(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: calls.append(args))
    stop_tmux(str(tmp_path))
    assert calls == []


def test_a_test_that_pretends_tmux_is_installed_does_not_fail_teardown_on_a_machine_without_it(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/" + name)
    missing = FileNotFoundError(2, "No such file or directory", "tmux")

    def no_tmux(*args, **kwargs):
        raise missing

    monkeypatch.setattr(subprocess, "run", no_tmux)
    stop_tmux(str(tmp_path))


def test_the_script_keeps_unix_line_endings_even_when_it_is_checked_out_on_windows():
    attributes = (KIT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "ft text eol=lf" in attributes
    assert b"\r" not in (KIT / "ft").read_bytes()
    assert (KIT / "ft").read_bytes().startswith(b"#!/usr/bin/env python3\n")
