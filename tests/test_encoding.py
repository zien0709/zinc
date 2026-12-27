"""Nothing in this repository may fall back on the computer's own text encoding.

Why this file exists: on Linux and macOS the "own encoding" is UTF-8, so a bare read_text() works
there by luck. On a Windows machine set up for Traditional Chinese it is cp950, and the same line
quietly reads the repository's own Chinese text as garbage, or stops with an error. Tests that pass
on the author's Linux box and fail on the user's Windows box are the worst kind, so this file looks
at the source instead of at the machine: every call that turns bytes into text, or text into bytes,
has to say which encoding. It runs everywhere, so a Linux CI run catches what only Windows could
have shown.

The rules, one line each:
  * open(...) / io.open(...) / os.fdopen(...) in text mode needs encoding=
  * Path.read_text() / Path.write_text() / Path.open() in text mode needs an encoding
  * subprocess calls that ask for text (text=True, universal_newlines=True) need encoding=
  * tempfile.NamedTemporaryFile and friends in a text mode need encoding=
Binary mode ("rb", "wb") is fine: bytes have no encoding to forget.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCANNED_DIRS = ("zinc", "tools", "tests", "packaging")
EXTRA_PYTHON_FILES = ("field-test/ft",)                # Python source with no .py suffix: the kit a tester copies to a Linux server
SUBPROCESS_CALLS = {"run", "Popen", "check_output", "check_call", "call"}
TEMPFILE_CALLS = {"NamedTemporaryFile", "TemporaryFile", "SpooledTemporaryFile"}
MODE_LETTERS = set("rwxabt+U")                 # what a file mode can contain, so "http://..." is not mistaken for one


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _const_str(node) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_binary(mode) -> bool:
    """True only when the mode is spelled out and says binary. A mode we cannot read counts as text."""
    text = _const_str(mode)
    return text is not None and "b" in text


def _says_encoding(call: ast.Call, position: int) -> bool:
    return _kw(call, "encoding") is not None or len(call.args) > position


def _name_of(func) -> tuple[str, str]:
    """('module-ish owner', 'attribute') for a call target: subprocess.run -> ('subprocess', 'run')."""
    if isinstance(func, ast.Attribute):
        owner = func.value.id if isinstance(func.value, ast.Name) else ""
        return owner, func.attr
    if isinstance(func, ast.Name):
        return "", func.id
    return "", ""


def fallback_calls(source: str) -> list[tuple[ast.Call, str]]:
    """Every call in this source that would use the system encoding, with what to fix."""
    found: list[tuple[ast.Call, str]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        owner, attr = _name_of(node.func)
        bare = isinstance(node.func, ast.Name)
        if (bare and attr == "open") or (owner == "io" and attr == "open"):
            mode = node.args[1] if len(node.args) > 1 else _kw(node, "mode")
            if not _is_binary(mode) and not _says_encoding(node, 3):
                found.append((node, "open() in text mode needs encoding="))
        elif owner == "os" and attr == "fdopen":
            mode = node.args[1] if len(node.args) > 1 else _kw(node, "mode")
            if not _is_binary(mode) and not _says_encoding(node, 3):
                found.append((node, "os.fdopen() in text mode needs encoding="))
        elif not bare and attr == "read_text":
            if not _says_encoding(node, 0):
                found.append((node, "read_text() needs encoding="))
        elif not bare and attr == "write_text":
            if not _says_encoding(node, 1):
                found.append((node, "write_text() needs encoding="))
        elif not bare and attr == "open" and not (owner and owner[:1].isupper()):
            # Path.open(): no argument at all, or a file mode first. Anything else (a Request, an image
            # path, webbrowser.open("http://...")) is somebody else's open().
            first = node.args[0] if node.args else _kw(node, "mode")
            text = _const_str(first)
            looks_like_path_open = first is None or (text is not None and text != "" and set(text) <= MODE_LETTERS)
            if looks_like_path_open and not _is_binary(first) and not _says_encoding(node, 1):
                found.append((node, "Path.open() in text mode needs encoding="))
        elif owner == "subprocess" and attr in SUBPROCESS_CALLS:
            asks_for_text = any(isinstance(_kw(node, n), ast.Constant) and _kw(node, n).value is True
                                for n in ("text", "universal_newlines"))
            if asks_for_text and _kw(node, "encoding") is None:
                found.append((node, f"subprocess.{attr}(text=True) needs encoding="))
        elif owner == "tempfile" and attr in TEMPFILE_CALLS:
            mode = node.args[0] if node.args else _kw(node, "mode")
            if mode is not None and not _is_binary(mode) and _kw(node, "encoding") is None:
                found.append((node, f"tempfile.{attr}() in text mode needs encoding="))
    return found


def fallbacks(source: str) -> list[tuple[int, str]]:
    """Every (line, what-to-fix) in this source where the system encoding would be used."""
    return sorted({(call.lineno, what) for call, what in fallback_calls(source)})


def python_files():
    for d in SCANNED_DIRS:
        for path in sorted((ROOT / d).rglob("*.py")):
            if "__pycache__" not in path.parts:
                yield path
    for name in EXTRA_PYTHON_FILES:
        yield ROOT / name


# ---- the whole repository
def test_nothing_in_the_repository_depends_on_the_computers_own_text_encoding():
    offenders = []
    for path in python_files():
        for line, what in fallbacks(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(ROOT).as_posix()}:{line}  {what}")
    assert not offenders, (
        "These lines read or write text without saying which encoding. On Windows with a Chinese locale that is cp950, "
        "not UTF-8. Add encoding=\"utf-8\":\n  " + "\n  ".join(offenders))


def test_the_scan_really_looks_at_every_folder_with_code_in_it():
    seen = {p.relative_to(ROOT).parts[0] for p in python_files()}
    assert seen == {"zinc", "tools", "tests", "packaging", "field-test"}, seen   # spelled out here: comparing the list with itself proves nothing
    assert sum(1 for _ in python_files()) >= 40            # a scan that quietly finds nothing would pass forever


# ---- the checker itself: what it must flag ...
@pytest.mark.parametrize("code, what", [
    ("open('a.txt')", "open()"),
    ("open('a.txt', 'r')", "open()"),
    ("open('a.txt', 'w')", "open()"),
    ("open('a.txt', mode)", "open()"),                               # a mode we cannot read is assumed to be text
    ("io.open('a.txt')", "open()"),
    ("os.fdopen(fd, 'w')", "fdopen()"),
    ("p.read_text()", "read_text()"),
    ("(tmp / 'x').read_text()", "read_text()"),
    ("p.read_text(errors='replace')", "read_text()"),               # errors= alone does not choose an encoding
    ("p.write_text('x')", "write_text()"),
    ("p.write_text(json.dumps(d))", "write_text()"),
    ("p.open()", "Path.open()"),
    ("p.open('r')", "Path.open()"),
    ("p.open(mode='w')", "Path.open()"),
    ("subprocess.run(cmd, capture_output=True, text=True)", "subprocess.run"),
    ("subprocess.check_output(cmd, universal_newlines=True)", "subprocess.check_output"),
    ("subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)", "subprocess.Popen"),
    ("tempfile.NamedTemporaryFile('w')", "NamedTemporaryFile"),
    ("tempfile.NamedTemporaryFile(mode='w+')", "NamedTemporaryFile"),
    ("x = (\n    p\n    .read_text()\n)", "read_text()"),            # however the line is broken up
])
def test_the_checker_flags_every_way_of_using_the_system_encoding(code, what):
    hits = fallbacks(code)
    assert len(hits) == 1 and what in hits[0][1], (code, hits)


# ---- ... and what it must leave alone
@pytest.mark.parametrize("code", [
    "open('a.bin', 'rb')",
    "open('a.bin', 'wb')",
    "open('a.txt', encoding='utf-8')",
    "open('a.txt', 'w', encoding='utf-8')",
    "open('a.txt', 'r', -1, 'utf-8')",                                # positional encoding
    "io.open('a.txt', encoding='utf-8')",
    "os.fdopen(fd, 'wb')",
    "os.fdopen(fd, 'w', encoding='utf-8')",
    "p.read_text(encoding='utf-8')",
    "p.read_text('utf-8')",                                           # positional encoding
    "p.write_text('x', encoding='utf-8')",
    "p.write_text('x', 'utf-8')",
    "p.write_bytes(b'x')",
    "p.read_bytes()",
    "p.open('rb')",
    "p.open('w', encoding='utf-8')",
    "Image.open(png).convert('L')",                                   # somebody else's open()
    "self.opener.open(urllib.request.Request(url), timeout=25)",
    "webbrowser.open('http://127.0.0.1:8000/')",
    "subprocess.run(cmd, capture_output=True)",                       # bytes in, bytes out
    "subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')",
    "subprocess.Popen(cmd, stdout=subprocess.PIPE)",
    "tempfile.NamedTemporaryFile('wb')",
    "tempfile.NamedTemporaryFile('w', encoding='utf-8')",
    "tempfile.NamedTemporaryFile()",                                  # defaults to binary
    "def read_text(self):\n    return self.x",                       # defining one is not calling one
])
def test_the_checker_leaves_alone_what_already_says_its_encoding(code):
    assert fallbacks(code) == [], code


def test_the_checker_reports_the_line_of_the_call_not_the_line_of_the_statement():
    code = "a = 1\nb = 2\nvalue = (\n    prefix\n    + path.read_text()\n)\n"
    assert fallbacks(code) == [(5, "read_text() needs encoding=")]


def test_a_file_with_two_problems_reports_both():
    assert [ln for ln, _ in fallbacks("p.read_text()\nq.write_text('x')\n")] == [1, 2]


# ---- the other end of the pipe: what a Python child writes
def test_the_programs_tests_start_write_utf8_to_their_pipes_even_on_a_system_that_cannot_hold_chinese():
    """tests/conftest.py tells children to write UTF-8. Here the child is put on a system whose own encoding is
    plain ASCII (the closest thing Linux has to a Windows code page that is not UTF-8): without the conftest line
    it cannot print this word at all, and with it the word arrives intact."""
    word = "\u92c5\u9023\u7d50"                                      # 鋅連結, written as escapes so no editor can change it
    env = {**os.environ, "LC_ALL": "C", "LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
    env.pop("PYTHONIOENCODING", None)          # CI sets it for every job; left in, it does conftest's work and this test cannot tell
    child = "print('\\u92c5\\u9023\\u7d50')"                             # the child builds the word itself: no Chinese on the command line
    conftest = str(Path(__file__).with_name("conftest.py"))
    code = f"import runpy, subprocess, sys; runpy.run_path({conftest!r}); sys.exit(subprocess.run([sys.executable, '-c', {child!r}]).returncode)"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, timeout=30)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert r.stdout.decode("utf-8").strip() == word
