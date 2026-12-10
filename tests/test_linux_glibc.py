"""v0.1.2's Linux executable and .deb were built on a machine with glibc 2.42, so they do not run on Ubuntu 22.04 or 24.04. The README
(in both languages), the website's Linux panel and the .deb channel's note say so. A warning that nothing checks stays on the page after it
stops being true, so this holds all four to one fact: they carry the warning for exactly as long as the README tells people to download
v0.1.2's files. The day the install section points at a newer release, the warnings must go (or be rewritten about that release)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK = "releases/download/v0.1.2/"            # the install section's link to the v0.1.2 .deb, the files the warning is about
WARNED = {                                    # where the warning is, and the words that show it is there
    "README.md": "ldd --version",
    "README.zh-Hant.md": "ldd --version",
    "docs/index.html": "Check yours with <code>ldd --version</code>",
    "docs/data/channels.json": "glibc 2.38 to 2.42",
}


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_both_readmes_point_at_the_same_release_for_the_deb():
    assert (LINK in read("README.md")) == (LINK in read("README.zh-Hant.md"))


def test_the_glibc_warning_is_everywhere_it_belongs_while_the_readme_links_v0_1_2_and_nowhere_after():
    linked = LINK in read("README.md")
    for rel, marker in WARNED.items():
        assert (marker in read(rel)) == linked, (
            f"{rel}: the README {'still links v0.1.2' if linked else 'no longer links v0.1.2'}, so the glibc warning should "
            f"{'be here' if linked else 'be gone (or rewritten for the release it now links)'}")


def test_the_warning_says_what_was_found_and_what_was_not():
    en, zh = read("README.md"), read("README.zh-Hant.md")
    for text in (en, zh):
        assert "2.42" in text and "2.38" in text and "2.39" in text and "2.35" in text
    assert "was not tried" in en and "沒有實測" in zh, "Ubuntu 22.04 was never run: the warning must not claim it was"
    assert "(tried)" in en and "（實測）" in zh
