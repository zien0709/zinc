"""Which glibc a Linux program needs, read from inside it, and a ceiling the build holds it under.

    python tools/glibc_floor.py dist/zinc-linux-x64            # what it needs
    python tools/glibc_floor.py dist/zinc-linux-x64 --floor    # exit 1 if it needs more than Ubuntu 22.04 has (glibc 2.35)
    python tools/glibc_floor.py dist/zinc --max 2.31           # a folder build: every file in it; any other ceiling

Why this exists: a one-file PyInstaller program carries its own libraries, and each library asks for the glibc of the machine that built it.
v0.1.2 was built on a machine with glibc 2.42 and so its termios and libtinfo ask for 2.42; Ubuntu 24.04 has 2.39 and Ubuntu 22.04 has 2.35.
Nothing in the build noticed, because the program runs on the machine that built it. A program can only run where glibc is at least as new
as the newest version it names, so the newest version named anywhere inside it is the floor.

How it reads: the symbol versions are written into each library as text (GLIBC_2.38), so the tool looks for that text in the file itself
(the bootloader) and in every file stored inside a PyInstaller archive, which it opens with PyInstaller's own reader because the files in
it are compressed. It reports the newest version *named*, which can be a little higher than the newest actually used, never lower: a
wrong answer can only be a false alarm, not a false pass. A program it cannot open all the way is an error (exit 2), never a pass.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Iterator, Optional

FLOOR = (2, 35)                                            # Ubuntu 22.04, the oldest system the project's own guide installs on
VERSION = re.compile(rb"GLIBC_(\d+)\.(\d+)(?:\.(\d+))?(?![\w.])")      # not GLIBC_PRIVATE, not GLIBCXX_ (that is the C++ library)
PYINSTALLER_MAGIC = b"MEI\014\013\012\013\016"            # what ends the archive PyInstaller appends to its bootloader


class Unreadable(Exception):
    """The program cannot be read all the way, so no answer is better than a guess."""


def parse(text: str) -> tuple[int, ...]:
    m = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", text.strip())
    if not m:
        raise ValueError(f"{text!r} is not a glibc version like 2.35")
    return tuple(int(g) for g in m.groups() if g is not None)


def show(version: tuple[int, ...]) -> str:
    return ".".join(str(n) for n in version)


def highest(data: bytes) -> Optional[tuple[int, ...]]:
    """The newest GLIBC_x.y named in these bytes (compared as numbers: 2.9 is older than 2.35), or None."""
    found = [tuple(int(g) for g in m.groups() if g is not None) for m in VERSION.finditer(data)]
    return max(found) if found else None


def pieces(path: Path) -> Iterator[tuple[str, bytes]]:
    """Every file there is to read: all files in a folder, or a program and, when it is a PyInstaller archive, everything stored inside."""
    if path.is_dir():
        for f in sorted(p for p in path.rglob("*") if p.is_file() and not p.is_symlink()):
            yield str(f.relative_to(path)), f.read_bytes()
        return
    data = path.read_bytes()
    yield path.name, data
    if data.rfind(PYINSTALLER_MAGIC) < 0:
        return
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except ImportError as e:
        raise Unreadable(f"{path.name} is a PyInstaller archive and PyInstaller is not installed here, so its libraries cannot be read") from e
    try:
        reader = CArchiveReader(str(path))
        for name in reader.toc:
            try:
                yield f"{path.name}:{name}", reader.extract(name)
            except Exception as e:                      # a stored file that cannot be unpacked is a file whose needs are unknown
                raise Unreadable(f"{path.name}: cannot unpack {name}: {e}") from e
    except Unreadable:
        raise
    except Exception as e:
        raise Unreadable(f"{path.name}: cannot open the PyInstaller archive: {e}") from e


def needs(path: Path) -> list[tuple[str, tuple[int, ...]]]:
    """(file, newest glibc it names) for each file that names one, newest first."""
    if not path.exists():
        raise Unreadable(f"{path} does not exist")
    out = [(name, v) for name, data in pieces(path) if (v := highest(data)) is not None]
    return sorted(out, key=lambda item: item[1], reverse=True)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Which glibc a Linux program needs.")
    ap.add_argument("path", type=Path, help="a program, or the folder of a folder build")
    ap.add_argument("--max", type=parse, default=None, metavar="X.Y", help="exit 1 if the program needs a newer glibc than this")
    ap.add_argument("--floor", action="store_true", help=f"--max {show(FLOOR)}: the glibc of Ubuntu 22.04, the oldest system the project installs on")
    ap.add_argument("--top", type=int, default=5, help="how many of the newest files to list")
    args = ap.parse_args(argv)
    if args.floor:
        if args.max is not None:
            ap.error("--floor and --max say the same thing: use one")
        args.max = FLOOR
    try:
        found = needs(args.path)
    except Unreadable as e:
        print(f"glibc_floor: {e}", file=sys.stderr)
        return 2
    if not found:
        print(f"glibc_floor: no GLIBC_ version found anywhere in {args.path}: a static program, or the wrong file?", file=sys.stderr)
        return 2
    top = found[0][1]
    print(f"{args.path}: needs glibc {show(top)} (newest of {len(found)} files that name one)")
    for name, v in found[: max(args.top, 1)]:
        print(f"  {show(v):>6}  {name}")
    if args.max is not None and top > args.max:
        over = [name for name, v in found if v > args.max]
        print(f"glibc_floor: needs glibc {show(top)}, more than the {show(args.max)} allowed; {len(over)} file(s) ask for more, newest: {found[0][0]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
