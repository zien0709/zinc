"""Set-up shared by every test.

The programs these tests start (the zinc command, the tools, a second Python) print to a pipe that the test
then reads as UTF-8, because every test says so out loud (see test_encoding.py). On Windows a Python child
writes to a pipe in the system code page (cp950 on a Traditional Chinese PC), so without this line the two
ends of the pipe disagree about every Chinese character. Telling the children to write UTF-8 makes them agree
on every system.

The same goes for where Python looks for packages installed with `pip install --user`. That folder is worked out from
the home directory (%APPDATA% on Windows, $HOME elsewhere), and some tests move the home directory into a temporary
one so the program under test writes its settings there. A child started that way would then look for aiohttp in an
empty folder and stop with ModuleNotFoundError. Pinning PYTHONUSERBASE to what this process already uses keeps
the packages findable whatever the test does to the home directory.

The last block gives every fake tunnel in a run its own name (see tests/fake_cloudflared.py).

Only the three standard streams are affected by the first line. Files are still opened with the encoding the code itself names,
so a missing encoding= in the product would still show up (and test_encoding.py looks for exactly that).
"""
import os
import site

import pytest

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUSERBASE", site.getuserbase())


@pytest.fixture(scope="session", autouse=True)
def _every_fake_tunnel_in_this_run_gets_its_own_name(tmp_path_factory):
    """tests/fake_cloudflared.py numbers its names in this folder, so no two tunnels of one run ever look alike."""
    os.environ["FAKE_CF_NAMES"] = str(tmp_path_factory.mktemp("fake-tunnel-names"))
    yield
    os.environ.pop("FAKE_CF_NAMES", None)
