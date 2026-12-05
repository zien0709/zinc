"""The stand-in for cloudflared must never give two tunnels of one test run the same name.

Why this file exists: tests/fake_cloudflared.py used to draw 4 of 12 words at random, so two tunnels met about once in 11,880
pairs. test_admin_features.py::test_clone_prefills_everything_but_the_password_and_makes_a_new_url asks "does a clone get a new
name?", and on GitHub it failed once with the same name on both (py3.10, then passed on a rerun): a test that flips a coin
tells nobody anything. The fake now numbers its names inside a folder the test run owns (tests/conftest.py), so the answer
is always the same.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

FAKE = Path(__file__).with_name("fake_cloudflared.py")
URL = re.compile(r"https://([a-z-]+)\.trycloudflare\.com")
FIRST_NAMES = ["mild-owl-tree-sky", "mild-owl-tree-quiet", "mild-owl-tree-fox", "mild-owl-tree-lake"]     # the first four of the fixed order


def start_one(names_folder):
    """Start the fake, let it print its name and exit by itself (die_after_0.1), and return the name."""
    env = {k: v for k, v in os.environ.items() if k != "FAKE_CF_NAMES"}
    env["FAKE_CF_MODE"] = "die_after_0.1"
    if names_folder is not None:
        env["FAKE_CF_NAMES"] = str(names_folder)
    r = subprocess.run([sys.executable, str(FAKE)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    found = URL.search(r.stdout)
    assert found, (r.stdout, r.stderr)
    return found.group(1)


def test_tunnels_started_in_one_run_get_different_names_taken_in_a_fixed_order(tmp_path):
    names = [start_one(tmp_path) for _ in range(4)]
    assert names == FIRST_NAMES      # spelled out: a list that matched itself would prove nothing, and a random draw would not match it


def test_a_name_is_taken_by_number_so_one_already_used_is_skipped(tmp_path):
    (tmp_path / "0").write_text("", encoding="utf-8")            # two earlier tunnels of this run already hold numbers 0 and 1
    (tmp_path / "1").write_text("", encoding="utf-8")
    assert start_one(tmp_path) == FIRST_NAMES[2]


def test_without_a_names_folder_the_fake_still_makes_a_four_word_name():
    assert re.fullmatch(r"[a-z]+(-[a-z]+){3}", start_one(None))


def test_every_test_run_has_its_own_names_folder_ready():
    folder = os.environ.get("FAKE_CF_NAMES")
    assert folder and Path(folder).is_dir(), "tests/conftest.py should set FAKE_CF_NAMES for the whole run"
