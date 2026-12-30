"""guides/: the step-by-step guide for Ubuntu 22.04 Server, in English and in Traditional Chinese.

It was written from documentation and from a sandbox, then corrected with the report of one tester on a real machine. What these tests hold on to:
the two languages say the same commands, every command and name in it is real, the recipe agrees with the README, and what nobody has checked is
still marked as unchecked in both."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from zinc import options, term  # noqa: E402

EN = (ROOT / "guides" / "ubuntu-22.04-server.en.md").read_text(encoding="utf-8")
ZH = (ROOT / "guides" / "ubuntu-22.04-server.zh-Hant.md").read_text(encoding="utf-8")
BOTH = [("en", EN), ("zh", ZH)]


def blocks(text):
    return re.findall(r"(?ms)^```[a-z]*\n(.*?)^```", text)


def commands(text):
    """every code block, with comments taken off (they are the only part written in the guide's own language)"""
    out = []
    for block in blocks(text):
        out.append("\n".join(re.sub(r"\s+#.*$", "", line).rstrip() for line in block.splitlines() if not line.lstrip().startswith("#")))
    return out


def test_both_languages_have_the_same_parts_in_the_same_order():
    assert re.findall(r"(?m)^## Part (\d)\.", EN) == list("12345678")
    assert re.findall(r"(?m)^## 第 (\d) 部分：", ZH) == list("12345678")
    assert "## Report back" in EN and "## 回報" in ZH
    assert "## Before you start" in EN and "## 開始前" in ZH
    assert "## Screenshots to take" in EN and "## 要補的截圖" in ZH


def test_both_languages_say_the_same_commands_and_show_the_same_screens():
    assert commands(EN) == commands(ZH)


def test_the_marks_are_the_same_set_and_each_is_explained():
    for name, text in BOTH:
        for mark in ("✅", "📄", "🔎", "🧪", "⚠️"):
            assert mark in text, (name, mark)
    for mark in ("🧪", "⚠️", "📄", "🔎", "✅"):
        assert EN.count(mark) > 0 and ZH.count(mark) > 0
    assert "| 🧪 tester |" in EN and "| 🧪 實測 |" in ZH


# ---- the commands and names are real ---------------------------------------------------------------------------------------------------
def test_the_settings_flags_and_variables_the_guide_names_exist():
    for text in (EN, ZH):
        for level in re.findall(r"zinc --help-settings (basic|advanced|expert)", text):
            assert subprocess.run([sys.executable, "-m", "zinc", "--help-settings", level], cwd=ROOT, capture_output=True).returncode == 0
        for var in set(re.findall(r"\bZINC_[A-Z_]+\b", text)) - {"ZINC_<NAME>", "ZINC_<名稱>"}:
            source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "zinc").glob("*.py"))
            assert var[5:].lower() in options.OPTIONS or var in source, var
    assert "ZINC_NO_HINT" in (ROOT / "zinc" / "term.py").read_text(encoding="utf-8")


def test_every_key_in_the_key_table_is_a_key_of_the_screen():
    bindings = set(re.findall(r'Binding\("([^"]+)"', (ROOT / "zinc" / "tui.py").read_text(encoding="utf-8")))
    for text in (EN, ZH):
        table = text[text.index("| `n` |") - 80:text.index("| `Ctrl+Q` |") + 200]
        keys = re.findall(r"(?m)^\| `([^`]+)` \|", table)
        assert keys == ["n", "d", "D", "e", "p", "q", "Ctrl+Q"]
        for key in keys:
            assert key.lower() in {b.lower() for b in bindings}, key
    assert "ctrl+q" in bindings


def test_the_version_and_config_commands_run():
    out = subprocess.run([sys.executable, "-m", "zinc", "--version"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout
    assert out.startswith("zinc ")
    assert subprocess.run([sys.executable, "-m", "zinc", "--config-path"], cwd=ROOT, capture_output=True).returncode == 0


# ---- it agrees with the README and with the program ------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,text", BOTH, ids=["en", "zh"])
def test_the_fbterm_recipe_is_the_one_the_tester_found_and_the_readme_gives(name, text):
    code = "\n".join(commands(text))
    assert "fbterm" in code.split("\n") and "fbterm -n" not in code, "a font that is not fixed-width cut every character off"
    assert "-s 18" not in code, "18 was too big on the real screen"
    assert 'sudo usermod -aG video "$USER"' in code and "sudo apt install -y fbterm fonts-wqy-microhei" in code
    assert "Ctrl+Alt+F3" in text and "stdin isn't a interactive tty!" in text
    assert not re.search(r"apt\S* +install[^\n]*kmscon", code), "kmscon is not packaged on Ubuntu 22.04"
    for readme in ("README.md", "README.zh-Hant.md"):
        assert "`fbterm -s 14`" in (ROOT / readme).read_text(encoding="utf-8")


def test_the_hint_the_guide_quotes_is_the_old_one_and_the_guide_says_newer_versions_name_fbterm():
    hint_block = next(b for b in blocks(EN) if b.startswith("zinc: this is the Linux kernel console"))
    assert "Install kmscon and a CJK font" in hint_block, "it quotes what 0.1.2 and the 0.2.0 beta print"
    assert "later versions name `fbterm` here" in EN and "後續版本這裡會改成 `fbterm`" in ZH
    assert "fbterm" in term.HINT and "kmscon" not in term.HINT


def test_the_form_cursor_note_matches_what_the_program_does():
    assert 'AUTO_FOCUS = "#targets"' in (ROOT / "zinc" / "tui.py").read_text(encoding="utf-8")
    assert "press **Tab**" in EN and "要按 **Tab**" in ZH


# ---- what nobody has checked stays marked ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,text", BOTH, ids=["en", "zh"])
def test_the_table_says_which_parts_nobody_has_run_on_a_real_server(name, text):
    table = text[text.index("| 1 | "):text.index("| 8 | ")]
    rows = {m.group(1): m.group(0) for m in re.finditer(r"(?m)^\| (\d) \|.*$", table + text[text.index("| 8 | "):].split("\n")[0])}
    assert sorted(rows) == list("12345678")
    for part in "5678":
        assert "UNVERIFIED" in rows[part], (name, part)
    for part in "1234":
        assert "🧪" in rows[part], (name, part)
    assert "UNVERIFIED" in rows["4"], "zinc inside fbterm is still unverified"


@pytest.mark.parametrize("name,text", BOTH, ids=["en", "zh"])
def test_the_unverified_things_are_still_called_unverified_where_they_are_discussed(name, text):
    assert text.count("UNVERIFIED") >= 10
    for needle in ("Alt+F2", "setcap", "fbgrab", "field-test/PLAYBOOK.md"):
        assert needle in text, needle
    flat = " ".join(text.split())
    assert ("UNVERIFIED:** the report says fbterm started" in flat) or ("UNVERIFIED：** 回報說 fbterm 啟動了" in flat)
    assert ("making a link and testing it with `curl`; the tester's report does not include it" in flat) or "建立連結並用 `curl` 測試；實測者的回報裡沒有這一步" in flat


def test_the_header_says_who_checked_what_and_when():
    assert "corrected on 2026-12-14" in EN and "one tester" in EN and "2026-12-10" in EN
    assert "2026-12-14 依一位測試者的回報更正" in ZH and "2026-12-10" in ZH
    assert "Nobody has yet run Parts 5 to 8 there, or zinc itself inside `fbterm`" in EN
    assert "第 5 到第 8 部分、以及 zinc 本身在 `fbterm` 裡的樣子，還沒有人在上面跑過" in ZH


def test_nothing_in_the_guide_asks_for_a_phone():
    assert "You do not need a phone" in EN and "不需要手機" in ZH
    assert "tmux capture-pane -p -t zinc" in EN and "tmux capture-pane -p -t zinc" in ZH


# ---- links, privacy --------------------------------------------------------------------------------------------------------------------
def test_the_readmes_and_the_teaching_file_point_to_the_guides_and_the_guides_exist():
    assert "guides/ubuntu-22.04-server.en.md" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "guides/ubuntu-22.04-server.zh-Hant.md" in (ROOT / "README.zh-Hant.md").read_text(encoding="utf-8")
    assert "guides/ubuntu-22.04-server.en.md" in (ROOT / "TEACHING.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("name,text", BOTH, ids=["en", "zh"])
def test_no_personal_data(name, text):
    for bad in (r"[\w.+-]+@[\w-]+\.[\w.]+", r"/home/(?!<)\w+", r"C:\\Users", r"\b(?!127\.|0\.0\.0\.0)(?:\d{1,3}\.){3}\d{1,3}\b", r"gh[pousr]_\w{20,}", r"AKIA\w{12,}"):
        assert not re.findall(bad, text), (name, bad, re.findall(bad, text))


def test_the_mutation_runner_copies_the_guides():
    sys.path.insert(0, str(ROOT / "tools"))
    import mutate
    assert "guides" in mutate.COPIED_DIRS
