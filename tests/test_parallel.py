"""The whole suite can run on several cores: `pytest -n 2 --dist loadscope` (pytest-xdist). It halved the time on a two-core machine
(457 s to 237 s, same 1931 tests), but only because no test assumes it is alone: every server asks the system for its port, and no test
writes to a path that another worker could also write to. A test added later that breaks either habit passes when run on its own and fails
once in a while on a busy machine, which is the worst kind of failure to chase, so the two habits are checked here by reading the tests.

`--dist loadscope` matters: it keeps all the tests of one file on one worker, so the browser a file starts for its tests is started once
per file and not once per worker. How the flags are explained to a contributor is checked too, and each check is also run on a copy that
has been spoiled on purpose, because a checker that cannot fail proves nothing."""
from __future__ import annotations

import ast
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import sync_docs  # noqa: E402

FLAGS = "-n 2 --dist loadscope"
LISTENERS = {"TCPSite", "HTTPServer", "ThreadingHTTPServer", "TCPServer", "ThreadingTCPServer", "bind", "create_server", "start_server",
             "TestServer", "run_app"}                    # not `serve`: in these tests that is a helper that builds an app, not a socket
HAS_XDIST = importlib.util.find_spec("xdist") is not None


# ======================================== what is read from the tests ========================================
def _called(node: ast.Call) -> str:
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _on_tempfile(node: ast.Call) -> bool:
    """`tempfile.mktemp()` names one shared place; `tmp_path_factory.mktemp()` makes a private folder, so only the first is a problem."""
    f = node.func
    return isinstance(f, ast.Name) or (isinstance(f.value, ast.Name) and f.value.id == "tempfile")


def _fixed_numbers(node: ast.AST) -> bool:
    """Does this argument contain a port written out (an int above 0, or an upper-case name such as PORT), however deep in a tuple?"""
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and type(n.value) is int and n.value > 0:
            return True
        if isinstance(n, ast.Name) and n.id.isupper() and "PORT" in n.id:
            return True
    return False


def port_problems(source: str, name: str = "<test>") -> list[str]:
    """Every place a test starts a server on a port that is written down. Port 0 means "give me a free one", and is the only fixed
    thing a test may ask for."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or _called(node) not in LISTENERS:
            continue
        args = list(node.args) + [k.value for k in node.keywords if k.arg == "port"]
        if any(_fixed_numbers(a) for a in args):
            found.append(f"{name}:{node.lineno}: {_called(node)}(...) names a port; use 0 and read the one the system gave")
    return found


def path_problems(source: str, name: str = "<test>") -> list[str]:
    """Every place a test names a shared place on disk instead of the folder pytest hands it (tmp_path, tmp_path_factory)."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.match(r"(/tmp|/var/tmp|/dev/shm)(/|$)", node.value):
            found.append(f"{name}:{node.lineno}: the path {node.value!r} is shared by every worker; ask for tmp_path")
        if isinstance(node, ast.Call) and _called(node) in {"gettempdir", "mktemp"} and _on_tempfile(node):
            found.append(f"{name}:{node.lineno}: tempfile.{_called(node)}() is shared by every worker; ask for tmp_path")
    return found


def docs_problems(contributing: str, pyproject: str) -> list[str]:
    found = []
    if FLAGS not in contributing:
        found.append(f"CONTRIBUTING.md does not tell a contributor to run `pytest {FLAGS}`")
    if not re.search(r"loadscope\W[^.]*one worker[^.]*browser", contributing):
        found.append("CONTRIBUTING.md does not say why it is loadscope (one browser per file)")
    dev = re.search(r"^dev\s*=\s*\[(.*?)\]", pyproject, re.M | re.S)
    if not dev or not re.search(r'"pytest-xdist\s*>=\s*3\.5"', dev.group(1)):
        found.append('pyproject.toml: the dev extra needs "pytest-xdist>=3.5"')
    return found


def test_the_suite_starts_every_server_on_a_port_the_system_chose():
    problems = [p for path in sorted((ROOT / "tests").glob("*.py")) for p in port_problems(path.read_text(encoding="utf-8"), path.name)]
    assert problems == []


def test_the_suite_names_no_shared_path_on_disk():
    problems = [p for path in sorted((ROOT / "tests").glob("*.py")) if path.name != Path(__file__).name
                for p in path_problems(path.read_text(encoding="utf-8"), path.name)]
    assert problems == []


BAD_PORTS = [
    'web.TCPSite(runner, "127.0.0.1", 8080)',
    'web.TCPSite(runner, "127.0.0.1", port=8080)',
    'http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler)',
    's.bind(("127.0.0.1", 9000))',
    'asyncio.start_server(cb, "127.0.0.1", 7777)',
    'srv.start_server(port=8123)',
    'web.TCPSite(runner, host, PORT)',
    'socketserver.TCPServer(("", TEST_PORT), handler)',
]
GOOD_PORTS = [
    'web.TCPSite(runner, "127.0.0.1", 0)',
    'http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)',
    's.bind(("127.0.0.1", 0))',
    'srv.start_server()',
    's.connect_ex(("127.0.0.1", 8123))',                       # looking at a port is not owning it
    'web.TCPSite(runner, "127.0.0.1", 0, backlog=128)',
    'print(8080)',
    'serve(LinkSpec(mode="plain"), 1)',                       # a helper of the tests that happens to be called serve
]


@pytest.mark.parametrize("line", BAD_PORTS)
def test_a_server_on_a_written_down_port_is_found(line):
    assert len(port_problems(line)) == 1


@pytest.mark.parametrize("line", GOOD_PORTS)
def test_a_server_on_a_port_of_the_systems_choosing_is_left_alone(line):
    assert port_problems(line) == []


BAD_PATHS = ['p = "/tmp/zinc-test"', 'open("/tmp/x.json", "w")', 'q = "/var/tmp"', 'tempfile.gettempdir()', 'tempfile.mktemp()', 'r = "/dev/shm/a"', 'mktemp()']
GOOD_PATHS = ['p = tmp_path / "x.json"', 'q = "/tmpl/x"', 's = "a /tmp/ in the middle"', 'tempfile.mkdtemp()', 'tempfile.TemporaryDirectory()',
              'tmp_path_factory.mktemp("names")']


@pytest.mark.parametrize("line", BAD_PATHS)
def test_a_shared_path_is_found(line):
    assert len(path_problems(line)) == 1


@pytest.mark.parametrize("line", GOOD_PATHS)
def test_a_private_folder_is_left_alone(line):
    assert path_problems(line) == []


# ======================================== what a contributor is told ========================================
def test_the_contributing_guide_and_pyproject_say_how_to_use_several_cores():
    assert docs_problems((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"), (ROOT / "pyproject.toml").read_text(encoding="utf-8")) == []


def test_the_dev_extra_really_lists_xdist_as_the_project_reads_it():
    """The same reading the documentation generator uses, so the two cannot disagree about what `pip install -e .[dev]` installs."""
    assert "pytest-xdist" in sync_docs.read_pyproject(ROOT)["extras"]["dev"]


GOOD_CONTRIBUTING = f"Run `pytest {FLAGS}`: loadscope keeps the tests of a file on one worker, so a browser starts once per file."
GOOD_PYPROJECT = 'dev = ["pytest>=8", "pytest-xdist>=3.5"]'


def test_the_documentation_check_passes_on_the_right_text_and_notices_each_loss():
    assert docs_problems(GOOD_CONTRIBUTING, GOOD_PYPROJECT) == []
    assert len(docs_problems(GOOD_CONTRIBUTING.replace("-n 2", "-n 4"), GOOD_PYPROJECT)) == 1
    assert len(docs_problems(GOOD_CONTRIBUTING.replace("loadscope keeps the tests of a file on one worker, so a browser", "it"), GOOD_PYPROJECT)) == 1
    assert len(docs_problems(GOOD_CONTRIBUTING, GOOD_PYPROJECT.replace(', "pytest-xdist>=3.5"', ""))) == 1
    assert len(docs_problems(GOOD_CONTRIBUTING, GOOD_PYPROJECT.replace(">=3.5", ">=3.0"))) == 1


# ======================================== a real run on two workers ========================================
def child_env(environ: dict[str, str], extra: dict[str, str] | None = None) -> dict[str, str]:
    """What a pytest started by a test may inherit. Left in, the variables of xdist would make the child believe it is itself a worker."""
    env = {k: v for k, v in environ.items() if not k.startswith("PYTEST_XDIST") and k != "PYTEST_CURRENT_TEST"}
    env.update(extra or {})
    return env


def run_on_two_workers(paths: list[str], cwd: Path = ROOT, extra_env: dict[str, str] | None = None, timeout: float = 600) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pytest", "-n", "2", "--dist", "loadscope", "-q", "-p", "no:cacheprovider", *paths],
                          cwd=cwd, env=child_env(os.environ, extra_env), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL)


def test_a_child_pytest_does_not_inherit_the_variables_that_make_it_a_worker():
    env = child_env({"PYTEST_XDIST_WORKER": "gw1", "PYTEST_XDIST_WORKER_COUNT": "2", "PYTEST_XDIST_TESTRUNUID": "u", "PYTEST_CURRENT_TEST": "t",
                     "PATH": "/bin", "PYTEST_ADDOPTS": "-q"}, {"WHO_DIR": "x"})
    assert env == {"PATH": "/bin", "PYTEST_ADDOPTS": "-q", "WHO_DIR": "x"}


RECORD = """import os
import pathlib
import pytest

@pytest.mark.parametrize("i", range(6))
def test_one(i):
    assert os.environ["PYTEST_XDIST_WORKER_COUNT"] == "2"
    pathlib.Path(os.environ["WHO_DIR"], "%s-%d" % (pathlib.Path(__file__).stem, i)).write_text(os.environ["PYTEST_XDIST_WORKER"], encoding="utf-8")
"""


@pytest.mark.skipif(not HAS_XDIST, reason="pytest-xdist is not installed (it is in the dev extra)")
def test_the_run_helper_uses_two_workers_and_keeps_every_file_on_one_of_them(tmp_path):
    """Two files of six tests each. Two workers means both are used; loadscope means no file is split between them."""
    who = tmp_path / "who"
    who.mkdir()
    for name in ("test_first.py", "test_second.py"):
        (tmp_path / name).write_text(RECORD, encoding="utf-8")
    r = run_on_two_workers(["test_first.py", "test_second.py"], cwd=tmp_path, extra_env={"WHO_DIR": str(who)}, timeout=120)
    assert r.returncode == 0 and "12 passed" in r.stdout, r.stdout[-800:] + r.stderr[-400:]
    by_file: dict[str, set[str]] = {}
    for f in who.iterdir():
        by_file.setdefault(f.name.split("-")[0], set()).add(f.read_text(encoding="utf-8"))
    assert sorted(by_file) == ["test_first", "test_second"] and all(len(w) == 1 for w in by_file.values()), by_file
    assert len({w for ws in by_file.values() for w in ws}) == 2, "both workers should have been used"


@pytest.mark.skipif(not HAS_XDIST, reason="pytest-xdist is not installed (it is in the dev extra)")
def test_the_run_helper_reports_a_failure_instead_of_hiding_it(tmp_path):
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    pass\n", encoding="utf-8")
    (tmp_path / "test_bad.py").write_text("def test_bad():\n    assert False, 'broken on purpose'\n", encoding="utf-8")
    r = run_on_two_workers(["test_ok.py", "test_bad.py"], cwd=tmp_path, timeout=120)
    assert r.returncode == 1 and "1 passed" in r.stdout and "1 failed" in r.stdout, r.stdout[-800:] + r.stderr[-400:]


@pytest.mark.skipif(not HAS_XDIST, reason="pytest-xdist is not installed (it is in the dev extra)")
def test_the_files_that_start_servers_and_tunnels_pass_when_two_workers_share_the_machine():
    """These are the files most likely to step on each other: real sockets, real child processes, fake tunnels with names."""
    r = run_on_two_workers(["tests/test_server.py", "tests/test_tunnel_manager.py", "tests/test_gaps.py", "tests/test_notify_edit.py"])
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-500:]
