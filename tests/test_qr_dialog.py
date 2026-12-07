"""The QR dialog (key q): what is really on the screen.

With Textual 8 the dialog was an empty 4x2 white square for a while: its widgets measured 0x0 and nothing was painted, while
`render().plain` of the QR widget still held a perfectly good code. The older tests decode that text, so they could not see it.
These read the painted screen."""
from __future__ import annotations

from tests.test_tui import drive
from zinc.qr import qr_text
from zinc.tui import QRScreen

URL = "https://abcd-efgh-ijkl-mnop.trycloudflare.com/" + "x" * 22        # a real-sized link: 68 characters


def painted(app):
    """What is really on the screen, row by row. Not what a widget says it would draw: with Textual 8 the QR dialog was once an empty
    4x2 white square on screen while `render().plain` of its widget still held a perfectly good code."""
    return ["".join(seg.text for seg in strip) for strip in app.screen._compositor.render_strips()]


def shows(rows, art):
    """Every line of `art` is on the screen, one under the other."""
    lines = art.splitlines()
    for top in range(len(rows) - len(lines) + 1):
        if all(want in rows[top + n] for n, want in enumerate(lines)):
            return True
    return False


def test_the_qr_dialog_is_really_painted_on_the_screen_at_the_size_the_host_asked_for(tmp_path):
    seen = {}

    async def t(app, pilot, store, mgr, s):
        app.push_screen(QRScreen(URL, "id"))
        await pilot.pause(0.5)
        seen["rows"], seen["notes"] = painted(app), len(app.screen.query("#qrnote"))
    drive(t, tmp_path, size=(120, 40))
    assert shows(seen["rows"], qr_text(URL, 2, "m")), "the code is not on the screen"
    assert seen["notes"] == 0, "a big screen keeps what the host asked for, and says nothing"
    assert any(URL in row for row in seen["rows"])
