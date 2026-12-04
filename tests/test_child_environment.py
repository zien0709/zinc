"""The programs a test starts must find the same packages the test itself does (see tests/conftest.py).

On Windows, Python works out the folder of `pip install --user` packages from %APPDATA%. test_gaps.py starts the zinc
command with APPDATA moved into a temporary folder, to see where it would keep its settings, and on a PC where aiohttp
lives in the user's own site-packages (python.org's installer and the Microsoft Store both do that) the child then
died with ModuleNotFoundError before it printed anything. Linux and CI installs go to the system folder, which a
changed home directory does not hide, so only that kind of PC could show it. This test makes any machine show it by
asking the child, directly, where it thinks the user's packages are.
"""
from __future__ import annotations

import os
import site
import subprocess
import sys


def test_a_child_keeps_the_users_package_folder_when_a_test_moves_the_home_directory(tmp_path):
    moved = {**os.environ, "HOME": str(tmp_path), "APPDATA": str(tmp_path), "USERPROFILE": str(tmp_path)}
    child = subprocess.run([sys.executable, "-c", "import site; print(site.getuserbase())"],
                           env=moved, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert child.returncode == 0, child.stderr
    assert child.stdout.strip() == site.getuserbase()
