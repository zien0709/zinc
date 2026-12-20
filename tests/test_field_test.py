"""field-test/: the kit for trying a zinc beta on a real server from an SSH session (the playbook is checked at the end of this file).

`ft` is a script with no .py, so it is loaded by hand. Its network goes through file:// and 127.0.0.1, its tmux through a private socket, and
the machine-changing steps (sudo, pipx) through fakes on PATH that write down what they were asked to do."""
from __future__ import annotations

import ast
import contextlib
import http.server
import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zlib
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

import zinc

if sys.platform == "win32":
    pytest.skip("the kit is for a Linux server, and these tests use shell scripts, tmux and POSIX paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "field-test"
SECRET = "kR3x9QmZpL2w"
LIVE = "https://quiet-fox-lake-dew.trycloudflare.com/" + SECRET


def load():
    spec = importlib.util.spec_from_loader("field_ft", SourceFileLoader("field_ft", str(KIT / "ft")))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ft = load()
needs_tmux = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")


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


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A private FT_HOME, no dry run, and a private tmux socket (a short folder: socket paths are limited to about 100 characters)."""
    for name in ("FT_DRY_RUN", "FT_BASE_URL", "FT_LINK_HOST", "FT_FB_DEV", "FT_FB_SYS", "FT_FB_ORDER", "TMUX"):
        monkeypatch.delenv(name, raising=False)
    sock = tempfile.mkdtemp(prefix="ft")
    monkeypatch.setenv("FT_HOME", str(tmp_path / "zinc-beta"))
    monkeypatch.setenv("TMUX_TMPDIR", sock)
    monkeypatch.setenv("FT_RETRY_SECONDS", "0")
    yield tmp_path
    stop_tmux(sock)
    shutil.rmtree(sock, ignore_errors=True)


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


def say_of(capsys):
    return capsys.readouterr().out


def saved(name):
    return (Path(os.environ["FT_HOME"]) / name).read_text(encoding="utf-8")


def fake(directory: Path, name: str, body: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


# ---- what it is --------------------------------------------------------------------------------------------------------------------------
def test_it_needs_only_python_3_8_and_the_standard_library():
    tree = ast.parse((KIT / "ft").read_text(encoding="utf-8"), feature_version=(3, 8))
    modules = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)} | \
              {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    import sys
    assert modules <= set(sys.stdlib_module_names), modules - set(sys.stdlib_module_names)


def test_every_step_that_is_listed_exists_and_every_step_is_listed():
    assert set(ft.HELP) == set(ft.COMMANDS)
    assert ft.main(["nonsense"]) == 2


def test_the_kit_is_pinned_to_the_version_it_is_for_and_to_the_files_the_release_really_has():
    assert ft.VERSION == zinc.__version__, "a new version needs the kit looked at: file names, tag, and what the playbook expects"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{ft.BASE}/{ft.WHEEL}" in readme and ft.PROGRAM in readme and ft.DEB in readme
    assert ft.DEB_PROGRAM.lstrip("/") in (ROOT / "packaging/deb/build-deb.sh").read_text(encoding="utf-8")
    assert ft.SUMS in (ROOT / "tools/report.py").read_text(encoding="utf-8")


# ---- what must not travel ----------------------------------------------------------------------------------------------------------------
def test_redact_removes_what_must_not_travel_and_leaves_ordinary_text_alone(monkeypatch):
    monkeypatch.setattr(ft.getpass, "getuser", lambda: "alexander")
    monkeypatch.setattr(ft.socket, "gethostname", lambda: "srv-rack-9")
    monkeypatch.setattr(ft.Path, "home", classmethod(lambda cls: Path("/home/alexander")))
    assert ft.redact(LIVE) == "https://<words>.trycloudflare.com/<secret>"
    assert ft.redact(f"│ ● 運作  {LIVE} │") == "│ ● 運作  https://<words>.trycloudflare.com/<secret> │"
    assert ft.redact("https://quiet-fox-lake-dew.trycloudflare.com") == "https://<words>.trycloudflare.com"
    assert ft.redact("https://quiet-fox-lake-dew.trycloudflare.com/") == "https://<words>.trycloudflare.com/"
    assert ft.redact("/home/alexander/.config/zinc/config.json") == "~/.config/zinc/config.json"
    assert ft.redact("alexander@srv-rack-9:~$ zinc") == "<user>@<hostname>:~$ zinc"
    assert ft.redact("from 10.1.2.3 and 192.168.0.12") == "from <ip> and <ip>"
    assert ft.redact("Maintainer: zinc contributors <someone@example.org>") == "Maintainer: zinc contributors <<email>>"
    assert ft.redact("pipx run zinc@0.2.0b1 and a.b+c@mail.example.co.uk") == "pipx run zinc@0.2.0b1 and <email>"
    assert ft.redact("link-layer aa:bb:cc:dd:ee:ff ok") == "link-layer <mac-or-ip6> ok"
    assert ft.redact("password = hunter2\nZINC_API_KEY=abc123\ntoken: xyz") == "password = <removed>\nZINC_API_KEY=<removed>\ntoken: <removed>"
    for plain in ("listening on 127.0.0.1:8080 and 0.0.0.0", "zinc 0.2.0b1", "Python 3.10.12", "cloudflared version 2026.12.0", "at 12:34:56",
                  "5.15.0-91-generic", "tokens are counted", "the secretary", "https://example.com/a/b"):
        assert ft.redact(plain) == plain, plain
    for text in (LIVE, "/home/alexander x 10.1.2.3 alexander"):
        assert ft.redact(ft.redact(text)) == ft.redact(text)


def test_everything_it_says_is_saved_redacted_and_the_secret_is_in_neither(box, capsys):
    ft.say(f"look: {LIVE}")
    assert SECRET not in say_of(capsys) and SECRET not in saved("log.txt")
    assert "<secret>" in saved("log.txt")


# ---- fetch ---------------------------------------------------------------------------------------------------------------------------------
def release(folder: Path, *, skip=(), unlisted=(), tamper=()):
    """A folder that looks like the beta's download address, with the checksum file the real release carries."""
    folder.mkdir(parents=True, exist_ok=True)
    sums = []
    for name in (ft.PROGRAM, ft.DEB, ft.WHEEL):
        body = (name + " contents").encode()
        if name not in skip:
            (folder / name).write_bytes(body + (b"!" if name in tamper else b""))
        if name not in unlisted:
            sums.append(f"{ft.hashlib.sha256(body).hexdigest()}  {name}")
    (folder / ft.SUMS).write_text("\n".join(sums) + "\n", encoding="utf-8")
    return folder.as_uri()


def test_fetch_takes_the_three_files_checks_each_against_the_release_and_makes_the_program_runnable(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_BASE_URL", release(box / "rel"))
    assert ft.main(["fetch"]) == 0
    out = say_of(capsys)
    assert "RESULT fetch: PASS" in out and out.count("ok   ") == 3
    assert os.access(Path(os.environ["FT_HOME"]) / ft.PROGRAM, os.X_OK)


@pytest.mark.parametrize("fault,fragment", [
    ({"tamper": (ft.DEB,)}, f"FAIL {ft.DEB}: sha256 is"),
    ({"unlisted": (ft.WHEEL,)}, f"FAIL {ft.WHEEL}: {ft.SUMS} does not list it"),
    ({"skip": (ft.PROGRAM,)}, f"FAIL {ft.PROGRAM}: could not download"),
])
def test_a_file_that_is_changed_unlisted_or_missing_fails_the_step_and_says_which(box, capsys, monkeypatch, fault, fragment):
    monkeypatch.setenv("FT_BASE_URL", release(box / "rel", **fault))
    assert ft.main(["fetch"]) == 1
    out = say_of(capsys)
    assert fragment in out and "RESULT fetch: FAIL" in out


def test_a_file_the_release_does_not_list_passes_only_against_the_hash_seen_before_and_says_it_is_a_weaker_check(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_BASE_URL", release(box / "rel", unlisted=(ft.DEB,)))
    monkeypatch.setitem(ft.OBSERVED, ft.DEB, ft.hashlib.sha256((ft.DEB + " contents").encode()).hexdigest())
    assert ft.main(["fetch"]) == 0
    out = say_of(capsys)
    assert f"{ft.DEB}" in out and "NOTE: SHA256SUMS.txt does not list it" in out
    assert f"2 file(s) match the release's SHA256SUMS.txt; {ft.DEB} was checked only against a hash seen on 2026-12-15, a weaker check" in out


def test_a_file_the_release_does_not_list_fails_when_it_is_not_the_one_seen_before(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_BASE_URL", release(box / "rel", unlisted=(ft.DEB,), tamper=(ft.DEB,)))
    monkeypatch.setitem(ft.OBSERVED, ft.DEB, ft.hashlib.sha256((ft.DEB + " contents").encode()).hexdigest())
    assert ft.main(["fetch"]) == 1
    assert "is not the one seen on 2026-12-15" in say_of(capsys)


def test_a_deb_the_release_does_not_list_fails_and_prints_its_hash_so_the_tester_can_put_it_in_the_report(box, capsys, monkeypatch):
    """The playbook tells the tester to copy that hash into the report and to skip the .deb step, so the line has to carry it."""
    monkeypatch.setenv("FT_BASE_URL", release(box / "rel", unlisted=(ft.DEB,)))
    assert ft.main(["fetch"]) == 1
    out = say_of(capsys)
    want = ft.hashlib.sha256((ft.DEB + " contents").encode()).hexdigest()
    assert f"FAIL {ft.DEB}: SHA256SUMS.txt does not list it, so it cannot be checked (its sha256 is {want})" in out
    assert "RESULT fetch: FAIL" in out and "1 file(s) not usable" in out


def test_nothing_is_trusted_on_sight_but_what_is_there_is_only_the_deb_with_a_real_sha256():
    """Beta 1's .deb had no line in SHA256SUMS.txt, so its hash was taken from one download. Beta 2's list is meant to name it: the list is empty again,
    and whoever fills it later must do it for the .deb only, with a real hash."""
    assert set(ft.OBSERVED) <= {ft.DEB} and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in ft.OBSERVED.values())
    assert ft.OBSERVED == {}, "a hash seen once is a weaker check than the release's own list: do not add one without saying so in the playbook"


def test_without_the_checksum_file_nothing_is_called_checked(box, capsys, monkeypatch):
    (box / "rel").mkdir()
    (box / "rel" / ft.PROGRAM).write_bytes(b"x")
    monkeypatch.setenv("FT_BASE_URL", (box / "rel").as_uri())
    assert ft.main(["fetch"]) == 1
    assert "RESULT fetch: FAIL could not get SHA256SUMS.txt" in say_of(capsys)


# ---- program ---------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("body,ok,fragment", [
    (f'[ "$1" = "--version" ] && echo "zinc {ft.VERSION}"; exit 0', True, f"prints zinc {ft.VERSION}"),
    ("cat <<'EOF'\n./zinc: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.42' not found (required by ./zinc)\nEOF\nexit 1", False, "needs glibc 2.42"),
    ('echo "zinc 0.1.2"; exit 0', False, f"did not print zinc {ft.VERSION}"),
    (f'echo "zinc {ft.VERSION}"; exit 1', False, f"did not print zinc {ft.VERSION} (exit 1)"),
])
def test_the_program_step_passes_only_on_the_right_version_and_names_a_glibc_that_is_too_old(box, capsys, body, ok, fragment):
    fake(Path(os.environ["FT_HOME"]), ft.PROGRAM, body)
    assert ft.main(["program"]) == (0 if ok else 1)
    assert fragment in say_of(capsys)


def test_the_program_step_without_the_program_says_what_to_do_first(box, capsys):
    assert ft.main(["program"]) == 1
    assert "run ./ft fetch first" in say_of(capsys)


# ---- the steps that change the machine ---------------------------------------------------------------------------------------------------
@pytest.fixture
def machine(box, monkeypatch):
    """fake sudo and pipx that only write down what they were asked, and a home folder of their own"""
    bin_, note = box / "bin", box / "asked.txt"
    for tool in ("sudo", "pipx"):
        fake(bin_, tool, f'echo "{tool} $@" >> "{note}"')
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(ft.Path, "home", classmethod(lambda cls: box / "home"))
    (box / "home").mkdir()
    return note


def test_in_a_dry_run_the_deb_the_removal_and_pipx_show_their_commands_and_run_none_of_them(box, machine, capsys, monkeypatch):
    monkeypatch.setenv("FT_DRY_RUN", "1")
    for name in (ft.DEB, ft.WHEEL):
        (Path(os.environ["FT_HOME"])).mkdir(parents=True, exist_ok=True)
        (Path(os.environ["FT_HOME"]) / name).write_bytes(b"x")
    for step in ("deb", "deb-remove", "pipx"):
        assert ft.main([step]) == 0
    out = say_of(capsys)
    assert f"$ sudo apt install -y ./{ft.DEB}" in out and "$ sudo apt remove -y zinc" in out and f"pipx install --force" in out
    assert out.count("(dry run: not run)") == 3 and "dry run: nothing" in out
    asked = machine.read_text(encoding="utf-8") if machine.exists() else ""
    assert "install" not in asked and "remove" not in asked, "a dry run must not run sudo or pipx to change anything: " + asked


def test_the_deb_step_asks_apt_for_the_file_in_its_folder_and_pipx_for_the_wheel(box, machine, capsys):
    home = Path(os.environ["FT_HOME"])
    home.mkdir(parents=True)
    for name in (ft.DEB, ft.WHEEL):
        (home / name).write_bytes(b"x")
    ft.main(["deb"])
    ft.main(["pipx"])
    asked = machine.read_text(encoding="utf-8").splitlines()
    assert f"sudo apt install -y ./{ft.DEB}" in asked
    assert f"pipx install --force {home / ft.WHEEL}" in asked


def test_the_pipx_step_passes_only_if_the_installed_program_prints_the_beta_version(box, machine, capsys):
    home = Path(os.environ["FT_HOME"])
    home.mkdir(parents=True)
    (home / ft.WHEEL).write_bytes(b"x")
    fake(box / "home" / ".local" / "bin", "zinc", 'echo "zinc 0.1.2"')
    assert ft.main(["pipx"]) == 1
    fake(box / "home" / ".local" / "bin", "zinc", f'echo "zinc {ft.VERSION}"')
    assert ft.main(["pipx"]) == 0
    assert "RESULT pipx: PASS" in say_of(capsys)


def test_the_steps_that_need_a_file_or_a_tool_say_so_instead_of_pretending(box, capsys, monkeypatch):
    assert ft.main(["deb"]) == 1
    monkeypatch.setattr(ft.shutil, "which", lambda name: None)
    assert ft.main(["pipx"]) == 1
    out = say_of(capsys)
    assert f"{ft.DEB} is not there; run ./ft fetch first" in out and "sudo apt install -y pipx" in out


# ---- doctor and report ---------------------------------------------------------------------------------------------------------------------
def test_doctor_names_the_missing_tool_and_the_apt_line_that_fixes_it(box, capsys, monkeypatch):
    monkeypatch.setattr(ft, "reachable", lambda url: True)
    monkeypatch.setattr(ft.shutil, "which", lambda name: None if name in ("tmux", "pipx") else "/usr/bin/" + name)
    assert ft.main(["doctor"]) == 1
    out = say_of(capsys)
    assert "MISSING tmux" in out and "sudo apt install -y pipx tmux" in out and "RESULT doctor: FAIL" in out
    monkeypatch.setattr(ft.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setenv("FT_FB_DEV", str(box / "fb"))
    (box / "fb").write_bytes(b"")
    assert ft.main(["doctor"]) == 0


def test_doctor_counts_a_site_that_cannot_be_reached_as_a_problem(box, capsys, monkeypatch):
    monkeypatch.setattr(ft, "reachable", lambda url: "pypi" not in url)
    monkeypatch.setattr(ft.shutil, "which", lambda name: "/usr/bin/" + name)
    assert ft.main(["doctor"]) == 1
    assert "MISSING can reach https://pypi.org" in say_of(capsys)


def test_the_report_has_the_facts_a_reader_needs_lists_every_zinc_on_the_path_and_keeps_the_person_out_of_it(box, capsys, monkeypatch):
    fake(box / "bin", "zinc", f'echo "zinc {ft.VERSION}"')
    monkeypatch.setenv("PATH", f"{box / 'bin'}{os.pathsep}{os.environ['PATH']}")
    assert ft.main(["report", "before beta"]) == 0
    text = saved("report-before-beta.txt")
    for key in ("system:", "kernel:", "glibc:", "python3:", "pipx:", "cloudflared:", "fbterm package:", "TERM:", "groups:", "/dev/fb0:", "fb size:", "Chinese fonts:"):
        assert key in text, key
    assert f"zinc {ft.VERSION}" in text and str(box / "bin" / "zinc").replace(str(Path.home()), "~") in text or "bin/zinc" in text
    assert socket.gethostname() not in text or len(socket.gethostname()) < 2
    assert str(Path.home()) not in text.replace("~", "")


# ---- watch -----------------------------------------------------------------------------------------------------------------------------
def tmux(*args):
    subprocess.run(["tmux", *args], check=True, stdout=subprocess.DEVNULL)


def wait_for_screen(text, timeout=20.0):
    """Wait until the session shows `text`: how long a shell takes to start is not something a test may guess (a busy machine is slow)."""
    end = time.time() + timeout
    while time.time() < end:
        shown = subprocess.run(["tmux", "capture-pane", "-p", "-t", "zinc"], capture_output=True, text=True, encoding="utf-8").stdout
        if text in shown:
            return
        time.sleep(0.05)
    raise AssertionError(f"the session never showed {text!r}")


def wait_for_saved(name, text, timeout=20.0):
    """Wait until the file the tool saves holds `text` (it gives up quietly: the asserts after it say what was missing)."""
    end = time.time() + timeout
    path = Path(os.environ["FT_HOME"]) / name
    while time.time() < end:
        if path.exists() and text in path.read_text(encoding="utf-8"):
            return
        time.sleep(0.05)


@needs_tmux
def test_watch_saves_a_screen_when_it_changes_with_the_secret_taken_out(box, capsys, monkeypatch):
    """No test here guesses a time. The first screen is kept on show until the watcher has saved it, and then for a while longer (so it looks at it many
    times), the screen changes only when the test says so, and the session ends when the second screen is saved so that the watcher stops."""
    flag = box / "go"
    tmux("new-session", "-d", "-s", "zinc", "-x", "120", "-y", "20", f"sh -c 'echo one ● 運作 {LIVE}; while [ ! -e {flag} ]; do sleep 0.05; done; echo two; sleep 60'")
    monkeypatch.setenv("FT_WATCH_SECONDS", "90")
    monkeypatch.setenv("FT_INTERVAL", "0.05")

    def drive():
        try:
            wait_for_saved("watch-zinc.txt", "one")
            time.sleep(0.6)
            flag.write_text("go", encoding="utf-8")
            wait_for_saved("watch-zinc.txt", "two")
        finally:
            tmux("kill-session", "-t", "zinc")

    driver = threading.Thread(target=drive, daemon=True)
    driver.start()
    assert ft.main(["watch", "zinc"]) == 0
    driver.join(30)
    text = saved("watch-zinc.txt")
    assert "one ● 運作" in text and "two" in text and "<secret>" in text and SECRET not in text
    entries = text.split("=== +")[1:]
    assert sum("one" in e and "two" not in e for e in entries) == 1, "the first screen stayed on show for half a second: one entry, not one for every look"
    assert sum("two" in e for e in entries) == 1
    bodies = [e.split("===\n", 1)[1].strip() for e in entries]
    assert all(a != b for a, b in zip(bodies, bodies[1:])), "two neighbouring entries are the same screen"
    assert f"kept {len(entries)} different screen(s)" in say_of(capsys)


@needs_tmux
def test_watch_of_a_session_that_does_not_exist_fails_and_says_how_to_look(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_WATCH_SECONDS", "1")
    assert ft.main(["watch", "nothing-here"]) == 1
    assert "no tmux session called 'nothing-here'" in say_of(capsys)


# ---- linkcheck -------------------------------------------------------------------------------------------------------------------------
@contextlib.contextmanager
def link_server(*, leak=False, dead=False, starting=0):
    """What zinc is supposed to answer: the secret gets a redirect, everything else a 404. `leak` answers 200 without the secret, `dead` never
    knows the secret, `starting` answers 530 to the first requests for the secret (a tunnel Cloudflare does not know yet)."""
    seen = {"n": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/" + SECRET and not dead:
                seen["n"] += 1
                code = 530 if seen["n"] <= starting else 302
            else:
                code = 200 if (leak and self.path == "/") else 404
            self.send_response(code)
            if code == 302:
                self.send_header("Location", "https://example.com/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def show_link(port, text="x"):
    tmux("new-session", "-d", "-s", "zinc", "-x", "120", "-y", "20", f"sh -c 'echo \"│ ● 運作 http://127.0.0.1:{port}/{SECRET} │ {text}\"; sleep 30'")
    wait_for_screen("運作")


@needs_tmux
def test_linkcheck_passes_when_the_link_answers_a_visitor_and_404_without_the_secret_and_with_a_wrong_one(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_LINK_HOST", r"127\.0\.0\.1:\d+")
    with link_server() as port:
        show_link(port)
        assert ft.main(["linkcheck", "zinc"]) == 0
    out = say_of(capsys)
    assert "302  asked with the secret" in out and "404  asked with no secret" in out and "404  asked with a wrong secret" in out
    assert SECRET not in out and SECRET not in saved("log.txt")


@needs_tmux
def test_linkcheck_fails_when_the_front_door_answers_without_the_secret(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_LINK_HOST", r"127\.0\.0\.1:\d+")
    with link_server(leak=True) as port:
        show_link(port)
        assert ft.main(["linkcheck", "zinc"]) == 1
    assert "FAIL 200  asked with no secret" in say_of(capsys)


@needs_tmux
def test_linkcheck_fails_when_the_link_does_not_know_its_own_secret(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_LINK_HOST", r"127\.0\.0\.1:\d+")
    with link_server(dead=True) as port:
        show_link(port)
        assert ft.main(["linkcheck", "zinc"]) == 1
    assert "FAIL 404  asked with the secret" in say_of(capsys)


@needs_tmux
def test_linkcheck_asks_again_while_a_new_tunnel_is_not_known_yet(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_LINK_HOST", r"127\.0\.0\.1:\d+")
    with link_server(starting=2) as port:
        show_link(port)
        assert ft.main(["linkcheck", "zinc"]) == 0
    assert "302  asked with the secret" in say_of(capsys)


@needs_tmux
def test_linkcheck_with_no_link_on_the_screen_says_what_it_did_see_and_fails(box, capsys):
    tmux("new-session", "-d", "-s", "zinc", "-x", "120", "-y", "20", "sh -c 'echo nothing to see; echo see trycloudflare soon; sleep 30'")
    wait_for_screen("see trycloudflare soon")
    assert ft.main(["linkcheck", "zinc"]) == 1
    out = say_of(capsys)
    assert "no link on that screen" in out and "see trycloudflare soon" in out


@needs_tmux
def test_linkcheck_of_a_session_that_does_not_exist_fails(box, capsys):
    assert ft.main(["linkcheck", "nope"]) == 1
    assert "no tmux session called 'nope'" in say_of(capsys)


# ---- shot --------------------------------------------------------------------------------------------------------------------------------
def png_pixels(path: Path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, idat, size = 8, b"", None
    while i < len(data):
        n = int.from_bytes(data[i:i + 4], "big")
        kind, body = data[i + 4:i + 8], data[i + 8:i + 8 + n]
        assert int.from_bytes(data[i + 8 + n:i + 12 + n], "big") == zlib.crc32(kind + body) & 0xFFFFFFFF, kind
        if kind == b"IHDR":
            size = (int.from_bytes(body[:4], "big"), int.from_bytes(body[4:8], "big"))
            assert body[8:] == bytes([8, 2, 0, 0, 0])
        if kind == b"IDAT":
            idat += body
        i += 12 + n
    raw = zlib.decompress(idat)
    w, h = size
    rows = [raw[y * (1 + 3 * w):(y + 1) * (1 + 3 * w)] for y in range(h)]
    assert all(r[0] == 0 for r in rows)
    return w, h, [[tuple(r[1 + 3 * x:4 + 3 * x]) for x in range(w)] for r in rows]


def screen(box, monkeypatch, *, w, h, bpp, stride, data):
    sysdir = box / "sys"
    sysdir.mkdir(exist_ok=True)
    (sysdir / "virtual_size").write_text(f"{w},{h}\n", encoding="utf-8")
    (sysdir / "bits_per_pixel").write_text(f"{bpp}\n", encoding="utf-8")
    (sysdir / "stride").write_text(f"{stride}\n", encoding="utf-8")
    (box / "fb0").write_bytes(data)
    monkeypatch.setenv("FT_FB_SYS", str(sysdir))
    monkeypatch.setenv("FT_FB_DEV", str(box / "fb0"))


def test_a_32_bit_screen_with_padding_at_the_end_of_each_line_becomes_the_right_picture(box, capsys, monkeypatch):
    row0 = bytes([1, 2, 3, 0]) + bytes([10, 20, 30, 0]) + b"\xff" * 8          # two pixels (blue, green, red, unused) and eight bytes of padding
    row1 = bytes([0, 0, 255, 0]) + bytes([255, 255, 255, 0]) + b"\xee" * 8
    screen(box, monkeypatch, w=2, h=2, bpp=32, stride=16, data=row0 + row1)
    assert ft.main(["shot", "a"]) == 0
    w, h, px = png_pixels(Path(os.environ["FT_HOME"]) / "shot-a.png")
    assert (w, h) == (2, 2)
    assert px == [[(3, 2, 1), (30, 20, 10)], [(255, 0, 0), (255, 255, 255)]]
    assert "2x2, 32 bits per pixel" in say_of(capsys)


def test_the_colour_order_can_be_swapped_for_a_screen_that_stores_red_first(box, capsys, monkeypatch):
    screen(box, monkeypatch, w=1, h=1, bpp=32, stride=4, data=bytes([1, 2, 3, 0]))
    monkeypatch.setenv("FT_FB_ORDER", "rgb")
    assert ft.main(["shot", "o"]) == 0
    assert png_pixels(Path(os.environ["FT_HOME"]) / "shot-o.png")[2] == [[(1, 2, 3)]]


def test_24_and_16_bit_screens_are_read_too(box, capsys, monkeypatch):
    screen(box, monkeypatch, w=1, h=1, bpp=24, stride=3, data=bytes([1, 2, 3]))
    assert ft.main(["shot", "b24"]) == 0
    assert png_pixels(Path(os.environ["FT_HOME"]) / "shot-b24.png")[2] == [[(3, 2, 1)]]
    screen(box, monkeypatch, w=3, h=1, bpp=16, stride=6, data=(0xF800).to_bytes(2, "little") + (0x07E0).to_bytes(2, "little") + (0x001F).to_bytes(2, "little"))
    assert ft.main(["shot", "b16"]) == 0
    assert png_pixels(Path(os.environ["FT_HOME"]) / "shot-b16.png")[2] == [[(255, 0, 0), (0, 255, 0), (0, 0, 255)]]


def test_a_screen_that_is_all_one_colour_is_saved_but_the_person_is_told_to_doubt_it(box, capsys, monkeypatch):
    screen(box, monkeypatch, w=4, h=3, bpp=32, stride=16, data=b"\x00" * 48)
    assert ft.main(["shot", "dark"]) == 0
    out = say_of(capsys)
    assert "every pixel is the same colour" in out and "(but the picture is one colour)" in out


def test_the_modes_file_gives_the_visible_size_when_the_buffer_is_bigger(box, capsys, monkeypatch):
    screen(box, monkeypatch, w=2, h=4, bpp=32, stride=8, data=bytes(range(32)))
    (box / "sys" / "modes").write_text("U:2x2p-60\n", encoding="utf-8")
    assert ft.main(["shot", "m"]) == 0
    assert png_pixels(Path(os.environ["FT_HOME"]) / "shot-m.png")[:2] == (2, 2)


@pytest.mark.parametrize("bpp,data,fragment", [
    (8, b"\x00" * 4, "8 bits per pixel is not one this tool can turn into a picture"),
    (32, b"\x00" * 3, "the framebuffer gave 3 bytes and 4 were expected"),
])
def test_a_screen_it_cannot_read_fails_in_words(box, capsys, monkeypatch, bpp, data, fragment):
    screen(box, monkeypatch, w=1, h=1, bpp=bpp, stride=4, data=data)
    assert ft.main(["shot", "x"]) == 1
    assert fragment in say_of(capsys)


def test_no_framebuffer_and_no_permission_are_told_apart(box, capsys, monkeypatch):
    monkeypatch.setenv("FT_FB_SYS", str(box / "nowhere"))
    assert ft.main(["shot"]) == 1
    assert "cannot read the screen" in say_of(capsys)
    screen(box, monkeypatch, w=1, h=1, bpp=32, stride=4, data=bytes(4))

    import builtins

    def refuse(path, mode="r", *a, **k):
        if mode == "rb":
            raise PermissionError(13, "denied")
        return builtins.open(path, mode, *a, **k)
    monkeypatch.setattr(ft, "open", refuse, raising=False)
    assert ft.main(["shot"]) == 1
    assert "add yourself to the video group" in say_of(capsys)


# ---- summary and bundle -------------------------------------------------------------------------------------------------------------------
def test_summary_prints_only_the_result_lines(box, capsys):
    ft.say("some chatter")
    ft.result("one", True, "fine")
    ft.info("two", "just so you know")
    ft.result("three", False, "broken")
    capsys.readouterr()
    assert ft.main(["summary"]) == 0
    assert say_of(capsys).splitlines() == ["RESULT one: PASS fine", "RESULT two: INFO just so you know", "RESULT three: FAIL broken"]


def test_bundle_packs_the_outputs_and_leaves_the_big_downloads_behind(box, capsys, monkeypatch):
    home = Path(os.environ["FT_HOME"])
    ft.say(f"link {LIVE}")
    for name in ("report-now.txt", "watch-zinc.txt", "shot-form.png", ft.PROGRAM, ft.DEB, ft.WHEEL, ft.SUMS, "report.part"):
        (home / name).write_bytes(b"data")
    assert ft.main(["bundle"]) == 0
    archive = next(home.glob("ft-results-*.tar.gz"))
    with tarfile.open(archive) as t:
        names = sorted(t.getnames())
        body = t.extractfile("log.txt").read().decode()
    assert names == ["log.txt", "report-now.txt", "shot-form.png", "watch-zinc.txt"]
    assert SECRET not in body
    assert "may show a live link" in say_of(capsys)


def test_bundle_with_nothing_saved_says_so(box, capsys):
    assert ft.main(["bundle"]) == 1
    assert "nothing saved yet" in say_of(capsys)


# ---- the playbook ----------------------------------------------------------------------------------------------------------------------------
PLAYBOOK = (KIT / "PLAYBOOK.md").read_text(encoding="utf-8")
STEPS = re.findall(r"(?m)^### (Step \d+[^\n]*)$", PLAYBOOK)


def section(title):
    start = PLAYBOOK.index(f"## {title}")
    nxt = re.search(r"(?m)^## ", PLAYBOOK[start + 3:])
    return PLAYBOOK[start:start + 3 + nxt.start()] if nxt else PLAYBOOK[start:]


def test_the_playbook_names_every_step_of_the_script_and_every_file_the_script_fetches():
    for name in ft.COMMANDS:
        assert f"./ft {name}" in PLAYBOOK, name
    for name in (ft.PROGRAM, ft.DEB, ft.WHEEL, ft.SUMS, ft.TAG, ft.VERSION, ft.DEB_PROGRAM):
        assert name in PLAYBOOK, name


def test_every_numbered_step_says_where_it_happens_and_the_steps_run_in_order():
    assert [s.split()[1] for s in STEPS] == [str(i) for i in range(1, len(STEPS) + 1)], STEPS
    assert len(STEPS) >= 8
    for s in STEPS:
        assert "💻" in s or "🖥️" in s, s
    assert "at the server's own screen" in PLAYBOOK and "No phone" not in PLAYBOOK and "no phone" in PLAYBOOK


def test_the_keys_that_matter_are_typed_at_the_server_and_not_scripted():
    step3 = next(s for s in re.split(r"(?m)^### ", PLAYBOOK) if s.startswith("Step 3"))
    assert step3.startswith("Step 3 🖥️") and "💻" not in step3.split("\n")[0]
    assert "press `n`" in step3 and "Tab" in step3
    assert "Do not do the 🖥️ steps for them".lower() in " ".join(PLAYBOOK.split()).lower() or "do not do the 🖥️ steps for them" in PLAYBOOK


def test_the_playbook_keeps_the_rules_that_protect_the_person():
    flat = " ".join(PLAYBOOK.split())
    assert "Never ask the person to paste an API key, a password, a webhook address or the secret part of a link into the conversation." in flat
    assert "A picture of the screen can show a live link and its secret." in flat
    assert "https://example.com" in flat and "never at a private address" in flat
    assert "Never write \"should work\"" in flat
    assert "Do not ask the person to run `sudo` for anything this playbook does not list." in flat
    assert "https://raw.githubusercontent.com/zien0709/zinc/main/TEACHING.md" in flat


def test_what_nobody_has_verified_is_listed_and_not_called_a_pass():
    flat = " ".join(section("What is still not verified, whatever happens here").split())
    for thing in ("zinc's own Chinese screen inside fbterm", "tmux inside fbterm", "the Alt+F2 switch", "a real link on a real Ubuntu 22.04 server",
                  "the beta's Linux program, `.deb` and pipx install on 22.04", "macOS", "Windows"):
        assert thing in flat, thing
    assert "one tester on one machine on one day" in flat


def test_the_report_to_hand_back_has_a_line_for_every_test_and_an_honest_empty_slot():
    block = section("What to hand back")
    for t in ("T1", "T2", "T3", "T4", "T5", "T6"):
        assert re.search(rf"(?m)^{t} ", block), t
    assert "not run" in block and "Not tested:" in block and "Surprises, in the person's words:" in block


def test_every_failure_the_script_can_print_has_a_row_telling_the_leader_what_to_do():
    table = section("If something fails")
    for sign in ("is not the one seen on 2026-12-15", "bad interpreter", "could not download", "sha256 is", "needs glibc", "asked with the secret", "asked with no secret", "cannot read /dev/fb0",
                 "every pixel is the same colour", "stdin isn't a interactive tty!", "nothing appears when typing"):
        assert sign in table, sign
    src = (KIT / "ft").read_text(encoding="utf-8")
    for fragment in ("could not download", "sha256 is", "asked {label}", "cannot read {dev}", "every pixel is the same colour"):
        assert fragment in src, fragment


def test_the_script_keeps_unix_line_endings_even_when_it_is_checked_out_on_windows():
    attributes = (KIT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "ft text eol=lf" in attributes
    assert b"\r" not in (KIT / "ft").read_bytes()
    assert (KIT / "ft").read_bytes().startswith(b"#!/usr/bin/env python3\n")


def test_the_kit_holds_no_personal_data():
    for path in (p for p in KIT.iterdir() if p.is_file()):
        text = path.read_text(encoding="utf-8")
        for bad in (r"[\w.+-]+@[\w-]+\.[\w.]+", r"/home/\w+", r"/root", r"C:\\Users", r"\b(?!127\.|0\.0\.0\.0)(?:\d{1,3}\.){3}\d{1,3}\b", r"gh[pousr]_\w{20,}", r"AKIA\w{12,}"):
            hits = [m for m in re.findall(bad, text) if m not in ("<user>@<hostname>",)]
            assert not hits, (path.name, bad, hits)


def test_the_mutation_runner_copies_the_kit():
    """Each mutant runs in a copy of the project; without field-test/ in it these tests would fail in their setup, which looks like noticing the bug."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import mutate
    assert "field-test" in mutate.COPIED_DIRS


def test_the_playbook_is_written_for_a_chat_assistant_that_cannot_run_anything():
    flat = " ".join(PLAYBOOK.split())
    assert "You are probably a chat assistant in a web page. **You cannot run anything, open links or see the server.**" in flat
    assert "work from this file alone: every step you need is here" in flat
    assert "ask for the one `RESULT` line" in flat and "Never describe output you were not given" in flat


def test_the_playbook_says_the_release_checksums_should_name_the_deb_now_and_what_to_do_when_they_do_not():
    flat = " ".join(PLAYBOOK.split())
    assert "should list the `.deb` too" in flat and "**UNVERIFIED** until a release is built with it" in flat
    assert "skip step 5 (do not install the `.deb`)" in flat and "does not list it, so it cannot be checked" in flat
    assert ft.TAG in flat and ft.DEB in flat and ft.WHEEL in flat and f"zinc {ft.VERSION}" in flat, "the playbook names the files and the version the kit is pinned to"


def test_the_debs_own_description_does_not_carry_its_maintainers_email_into_what_is_saved(box, capsys):
    ft.say("Maintainer: zinc contributors <someone@example.org>")
    assert "someone@example.org" not in say_of(capsys) and "someone@example.org" not in saved("log.txt")
