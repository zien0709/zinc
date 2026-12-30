"""Start a program in a pseudo-terminal of a known size, for the tests that read what zinc draws.

Two things decide what size a program thinks its screen is, and both have to be right before it starts:

* COLUMNS and LINES, when set, win over the terminal itself. Loading GNU readline without a terminal sets them to
  80 and 24 (pytest loads it), and pytest-xdist workers inherit them. A child that inherits them too draws for 80x24.
* The terminal's own size. It is set by the child itself, so the program cannot start before it is in place.
"""
import os
import struct


def spawn(argv, env, cwd, rows, columns):
    """Run `argv` with `env` in `cwd` on a new terminal of `rows` x `columns`. Returns (pid, the terminal's other end)."""
    import fcntl
    import pty
    import termios
    env = {k: v for k, v in env.items() if k not in ("COLUMNS", "LINES")}
    size = struct.pack("HHHH", rows, columns, 0, 0)
    pid, fd = pty.fork()
    if pid == 0:                                        # pragma: no cover - the child
        try:
            fcntl.ioctl(0, termios.TIOCSWINSZ, size)
            os.chdir(cwd)
            os.execvpe(argv[0], argv, env)
        finally:                                        # never let a failed child carry on as a second test run
            os._exit(127)
    return pid, fd
