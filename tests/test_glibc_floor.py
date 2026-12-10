"""tools/glibc_floor.py reads which glibc a Linux program needs from inside it, so that a build on a machine newer than the people who run it
fails in CI instead of in front of them (v0.1.2 needed 2.42; Ubuntu 24.04 has 2.39 and 22.04 has 2.35).

A checker that can pass by mistake is worse than none, so the dangerous cases come first: a program it could not open all the way must be an error and
never a pass, versions are compared as numbers (2.9 is older than 2.35), and what is inside a PyInstaller archive is compressed, so it is only found by opening the archive."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "glibc_floor.py"


def load():
    spec = importlib.util.spec_from_file_location("zinc_glibc_floor_for_tests", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


G = load()


def lib(*versions: str) -> bytes:
    """Bytes that look like a library's version table: the names are stored as text, with other things around them."""
    return b"\x7fELF\x02\x01\x01\x00" + b"".join(b"\x00GLIBC_" + v.encode() + b"\x00" for v in versions) + b"\x00libc.so.6\x00GLIBC_PRIVATE\x00GLIBCXX_3.4.29\x00"


def test_versions_are_compared_as_numbers_and_only_glibc_counts():
    assert G.highest(lib("2.35", "2.9", "2.4")) == (2, 35), "2.9 is older than 2.35, whatever the order the names are stored in"
    assert G.highest(lib("2.9", "2.35")) == (2, 35)
    assert G.highest(lib("2.2.5", "2.17")) == (2, 17), "GLIBC_2.2.5 is a real name and is older than 2.17"
    assert G.highest(b"GLIBCXX_3.4.33\x00GLIBC_PRIVATE\x00") is None, "the C++ library has its own numbers and they are not glibc's"
    assert G.highest(b"no versions here") is None


def test_a_version_given_on_the_command_line_must_be_one():
    assert G.parse("2.35") == (2, 35) and G.show((2, 35)) == "2.35"
    for bad in ("", "2", "glibc", "2.x"):
        with pytest.raises(ValueError):
            G.parse(bad)


def test_a_folder_is_read_file_by_file_including_the_ones_in_sub_folders(tmp_path):
    (tmp_path / "_internal" / "lib").mkdir(parents=True)
    (tmp_path / "zinc").write_bytes(lib("2.34"))
    (tmp_path / "_internal" / "lib" / "libtinfo.so.6").write_bytes(lib("2.17", "2.42"))
    (tmp_path / "_internal" / "notes.txt").write_text("nothing to see", encoding="utf-8")
    found = G.needs(tmp_path)
    assert [(n.replace("\\", "/"), v) for n, v in found] == [("_internal/lib/libtinfo.so.6", (2, 42)), ("zinc", (2, 34))]


def fake_onefile(tmp_path: Path, entries: dict[str, bytes], bootloader: bytes) -> Path:
    """What PyInstaller makes: the bootloader program with an archive of compressed files appended."""
    pytest.importorskip("PyInstaller")
    from PyInstaller.archive.writers import CArchiveWriter
    src = tmp_path / "src"
    src.mkdir()
    toc = []
    for name, data in entries.items():
        (src / name.replace("/", "_")).write_bytes(data)
        toc.append((name, str(src / name.replace("/", "_")), True, "b"))
    CArchiveWriter(str(tmp_path / "archive"), toc, "libpython3.12.so")
    out = tmp_path / "zinc-linux-x64"
    out.write_bytes(bootloader + (tmp_path / "archive").read_bytes())
    return out


def test_what_is_inside_a_pyinstaller_archive_is_found_though_it_is_compressed(tmp_path):
    exe = fake_onefile(tmp_path, {"libtinfo.so.6": lib("2.42"), "libz.so.1": lib("2.4")}, bootloader=lib("2.34"))
    raw = exe.read_bytes()
    assert G.highest(raw) == (2, 34), "in the raw file only the bootloader's own names show: the libraries are compressed, so reading the file would pass"
    assert b"GLIBC_2.42" not in raw
    found = G.needs(exe)
    assert found[0][1] == (2, 42) and found[0][0].endswith(":libtinfo.so.6")
    assert {n.split(":")[-1] for n, _ in found} >= {"libtinfo.so.6", "libz.so.1"}


def test_a_pyinstaller_archive_that_cannot_be_opened_is_an_error_and_never_a_pass(tmp_path, monkeypatch):
    exe = fake_onefile(tmp_path, {"libtinfo.so.6": lib("2.42")}, bootloader=lib("2.34"))
    monkeypatch.setitem(sys.modules, "PyInstaller.archive.readers", None)          # `import` of it now raises ImportError, as on a machine without PyInstaller
    with pytest.raises(G.Unreadable, match="PyInstaller"):
        G.needs(exe)
    assert G.main([str(exe), "--floor"]) == 2
    broken = tmp_path / "broken"
    broken.write_bytes(lib("2.34") + G.PYINSTALLER_MAGIC + b"\x00" * 40)
    monkeypatch.undo()
    assert G.main([str(broken), "--floor"]) == 2, "something that claims to be an archive and is not must not pass either"


def test_the_exit_codes_say_pass_fail_and_could_not_tell(tmp_path, capsys):
    new, old = tmp_path / "new", tmp_path / "old"
    new.write_bytes(lib("2.42"))
    old.write_bytes(lib("2.35"))
    assert G.main([str(old), "--floor"]) == 0, "needing exactly what Ubuntu 22.04 has is fine"
    assert G.main([str(new), "--floor"]) == 1 and "2.42" in capsys.readouterr().err
    assert G.main([str(new), "--max", "2.42"]) == 0
    assert G.main([str(new)]) == 0, "without a ceiling it only reports"
    assert G.main([str(tmp_path / "missing"), "--floor"]) == 2
    empty = tmp_path / "static"
    empty.write_bytes(b"\x7fELF but no library names at all")
    assert G.main([str(empty), "--floor"]) == 2, "finding nothing is not the same as passing: it may be the wrong file"
    with pytest.raises(SystemExit) as e:
        G.main([str(old), "--floor", "--max", "2.31"])
    assert e.value.code == 2


def test_the_command_line_reports_the_newest_files(tmp_path):
    (tmp_path / "a").write_bytes(lib("2.42"))
    (tmp_path / "b").write_bytes(lib("2.38"))
    r = subprocess.run([sys.executable, str(TOOL), str(tmp_path), "--floor"], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert r.returncode == 1 and "needs glibc 2.42" in r.stdout and "2 file(s) ask for more" in r.stderr


def test_the_floor_is_ubuntu_22_04_and_the_deb_says_the_same_number():
    assert G.FLOOR == (2, 35)
    control = (ROOT / "packaging" / "deb" / "control").read_text(encoding="utf-8")
    assert f"Depends: libc6 (>= {G.show(G.FLOOR)})" in control, "the package must not promise a glibc older than the one the program is checked against"
    assert "statically-linked" not in control and "static" not in control.lower(), "the program is frozen, not static: it carries libraries that need glibc"


def test_the_linux_program_is_built_on_the_oldest_system_we_promise_and_not_on_latest():
    spec = importlib.util.spec_from_file_location("zinc_ci_plan_for_glibc", ROOT / "tools" / "ci_plan.py")
    plan = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = plan
    spec.loader.exec_module(plan)
    runner = plan.PLATFORM_OS["linux"][0]
    assert runner == "ubuntu-22.04", "a program built on ubuntu-latest needs the glibc of whatever latest is that month"
    assert "latest" not in runner
