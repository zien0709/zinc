"""Set-up shared by every test.

The programs these tests start (the zinc command, the tools, a second Python) print to a pipe that the test
then reads as UTF-8, because every test says so out loud (see test_encoding.py). On Windows a Python child
writes to a pipe in the system code page (cp950 on a Traditional Chinese PC), so without this line the two
ends of the pipe disagree about every Chinese character. Telling the children to write UTF-8 makes them agree
on every system.

Only the three standard streams are affected. Files are still opened with the encoding the code itself names,
so a missing encoding= in the product would still show up (and test_encoding.py looks for exactly that).
"""
import os

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
