"""Render the website's terminal screenshots from the REAL zinc TUI, filled with demo data.

    python tools/make_screens.py [--out docs/assets/screens]

It starts the actual Textual app headlessly, seeds an in-memory store with invented links and visits (nothing touches
the network or your own config), presses the same keys you would, and saves `app.export_screenshot()` as SVG.
The SVGs are then made self-contained: Textual's template pulls its font from a CDN, which a privacy-minded page must not
do, so that is replaced by the visitor's own monospace font.

The demo data is labelled as such on the site. If the UI changes, run this again and commit the new SVGs.
"""
from __future__ import annotations

import argparse
import asyncio
import html
import re
import sys
import time
from pathlib import Path

from rich.cells import cell_len

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zinc.config import Settings  # noqa: E402
from zinc.manager import Manager  # noqa: E402
from zinc.models import GeoRule, LinkSpec, Variant  # noqa: E402
from zinc.store import Store  # noqa: E402
from zinc.tui import ZincApp  # noqa: E402

MONO = '"SF Mono", "Cascadia Mono", Menlo, Consolas, "DejaVu Sans Mono", "Liberation Mono", monospace'
SIZE = (128, 32)
CONTINENT = {"TW": "AS", "JP": "AS", "KR": "AS", "US": "NA", "DE": "EU"}


async def _no_scan(urls):
    return {}


# (label, spec, host, status, minutes_left, hits)   hits: list of (minutes_ago, kind, visitor, country, variant)
def demo_links(now: float):
    A = lambda url: [Variant("A", url)]  # noqa: E731
    return [
        ("promo", LinkSpec(mode="count", variants=A("https://example.com/launch"), label="promo"),
         "quiet-fox-lake-dew", "live", 23 * 60 + 41,
         [(18, "open", "a", "TW", None), (16, "open", "b", "JP", None), (15, "open", "c", "TW", None),
          (13, "open", "d", "US", None), (12, "bot", "x", None, None), (9, "open", "e", "TW", None),
          (7, "open", "f", "DE", None), (6, "open", "g", "TW", None), (4, "open", "h", "JP", None),
          (3, "open", "i", "TW", None), (2, "open", "j", "US", None), (1, "open", "k", "TW", None)]),
        ("ab-test", LinkSpec(mode="plain", variants=[Variant("A", "https://example.com/a"), Variant("B", "https://example.com/b", 3)],
                             label="ab-test"),
         "mild-owl-tree-sky", "live", 5 * 60 + 12,
         [(14, "open", "a", "TW", "A"), (11, "open", "b", "TW", "B"), (10, "open", "c", "JP", "B"),
          (8, "open", "d", "US", "B"), (5, "open", "e", "TW", "A"), (2, "open", "f", "KR", "B")]),
        ("note", LinkSpec(mode="note", variants=A("https://example.com/menu"), message="You made it. Enter.", label="note"),
         "calm-ruby-moss-hare", "soft_dead", 0,
         [(30, "open", "a", "TW", None), (29, "pass", "a", "TW", None)]),
        ("door", LinkSpec(mode="door", variants=[Variant("1", "https://example.com/prize"), Variant("2", ""), Variant("3", "")],
                          label="door"),
         "lazy-pine-dusk-wolf", "live", 59,
         [(3, "open", "a", "TW", None)]),
        ("geo", LinkSpec(mode="plain", variants=A("https://example.com/en"),
                         geo_rules=[GeoRule("TW", A("https://example.com/zh-tw")), GeoRule("asia", A("https://example.com/asia"))],
                         label="geo"),
         "icy-lark-vale-corn", "paused", 2 * 3600 + 5 * 60, [(40, "open", "a", "TW", None), (35, "open", "b", "JP", None)]),
    ]


def seed(store: Store, now: float) -> None:
    for label, spec, host, status, left_min_or_s, hits in demo_links(now):
        left = left_min_or_s if left_min_or_s > 3600 or status == "soft_dead" else left_min_or_s
        link = store.create_link(spec, ttl_s=None, now=now - 3600)
        store.set_tunnel(link.id, f"{host}.trycloudflare.com", 40000 + len(link.id))
        store.set_status(link.id, status)
        store.set_expiry(link.id, now + (left if status != "soft_dead" else -90))
        for minutes_ago, kind, vid, country, variant in hits:
            store.add_hit(link.id, kind, vid, country=country, continent=CONTINENT.get(country or ""),
                          variant=variant, now=now - minutes_ago * 60)


def fix_wide_text(svg: str) -> str:
    """Rich's SVG exporter sizes every text run as len(text) cells, so Chinese characters (2 cells each) are squeezed to half
    width and print on top of each other. Recompute each run's textLength from its real cell width."""
    size = re.search(r"font-size:\s*([\d.]+)px", svg)
    cell = float(size.group(1)) * 0.61 if size else 12.2

    def fix(m: re.Match) -> str:
        before, length, after, text = m.group(1), float(m.group(2)), m.group(3), m.group(4)
        real = html.unescape(text)
        cells = cell_len(real)
        if cells == len(real):
            return m.group(0)
        return f'<text {before}textLength="{round(cells * cell, 2)}"{after}>{text}</text>'

    return re.sub(r"<text ([^>]*?)textLength=\"([\d.]+)\"([^>]*)>(.*?)</text>", fix, svg, flags=re.S)


def selfcontained(svg: str, label: str) -> str:
    svg = fix_wide_text(svg)
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)                                   # the "generated with" credit holds a URL
    svg = re.sub(r"@font-face\s*\{.*?\}", "", svg, flags=re.S)                          # no CDN fonts
    svg = re.sub(r"font-family:\s*Fira Code,\s*monospace;", f"font-family: {MONO};", svg)
    svg = re.sub(r"font-family:\s*arial;", "font-family: system-ui, sans-serif;", svg)
    return svg.replace('<svg class="rich-terminal"', f'<svg role="img" aria-label="{label}" class="rich-terminal"', 1)


async def render(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    now = time.time()
    store, settings = Store(), Settings()
    seed(store, now)
    mgr = Manager(store, lambda port: [sys.executable, "-c", "pass"], scanner=_no_scan, settings=settings)
    mgr.recover = lambda: None                                   # keep the demo rows "alive": no tunnel exists to recover
    app = ZincApp(store, mgr, settings, qr_dir=out / ".qr", settings_path=out / ".cfg.json")
    shots = [("list", "The zinc dashboard: five demo links, their gates, visitors, state and time left"),
             ("new", "The new-link form"), ("settings", "The settings screen")]
    written = []
    async with app.run_test(size=SIZE) as pilot:
        await pilot.pause(0.6)

        async def snap(name: str, label: str) -> None:
            await pilot.pause(0.4)
            path = out / f"{name}.svg"
            path.write_text(selfcontained(app.export_screenshot(title="zinc"), label), encoding="utf-8")
            written.append(path)

        await snap("list", shots[0][1])
        await pilot.press("n")
        await pilot.pause(0.3)
        for ch in "https://example.com/launch":
            await pilot.press(ch if ch != "/" else "slash")
        await snap("new", shots[1][1])
        await pilot.press("escape")
        await pilot.press("k")
        await snap("settings", shots[2][1])
        await pilot.press("escape")
    await mgr.shutdown()
    for stray in (out / ".qr", out / ".cfg.json"):
        if stray.is_dir():
            for f in stray.iterdir():
                f.unlink()
            stray.rmdir()
        elif stray.exists():
            stray.unlink()
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "docs" / "assets" / "screens"))
    a = ap.parse_args(argv)
    for p in asyncio.run(asyncio.wait_for(render(Path(a.out)), 90)):
        print(f"{p.name}: {p.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
