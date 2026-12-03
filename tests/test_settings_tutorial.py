"""The "Settings" section of both READMEs teaches how to change a setting (from the screen, the file, the environment, or for one link)
and walks through Protected Quick Tunnels as the example. Every example in it is fed to the real program, and every claim it
makes (what wins over what, what is read when, what an expert setting is called) is checked against the code, in both languages."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sync_docs  # noqa: E402

from zinc.config import load_settings, save_settings  # noqa: E402
from zinc.manager import Manager  # noqa: E402
from zinc.options import OPTIONS, Settings, options_for, validate_overrides  # noqa: E402
from zinc.store import Store  # noqa: E402
from zinc.tunnel import default_cmd  # noqa: E402
from zinc.view import parse_overrides  # noqa: E402

DOCS = {"en": ("README.md", "Settings"), "zh": ("README.zh-Hant.md", "設定")}
MAILS = ["--allowed-mail", "alice@example.com", "--allowed-mail", "*@example.org"]


def section(lang: str) -> str:
    rel, heading = DOCS[lang]
    text = (ROOT / rel).read_text(encoding="utf-8")
    found = [body for level, title, body in sync_docs.md_sections(text) if title == heading]
    assert len(found) == 1, f"{rel} must have exactly one '{heading}' section"
    return found[0]


def fences(md: str, lang_tag: str = "") -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"```" + lang_tag + r"\n(.*?)```", md, re.S)]


def spans(md: str) -> list[str]:
    return re.findall(r"(?<!`)`([^`\n]+)`(?!`)", md)


@pytest.fixture(params=["en", "zh"])
def md(request):
    return section(request.param)


# ---------------------------------------------------------------------------------------------------- the examples run
def test_the_json_example_is_a_working_config_file_that_makes_cloudflared_ask_for_the_emails(md, tmp_path):
    blocks = fences(md, "json")
    assert len(blocks) == 1, "one JSON example"
    cfg = tmp_path / "config.json"
    cfg.write_text(blocks[0], encoding="utf-8")
    s = load_settings(cfg, env={})
    assert s.tunnel_extra_args == MAILS
    cmd = default_cmd(5000, "", s.tunnel_extra_args)
    assert cmd[cmd.index("--url") + 2:] == MAILS, cmd                       # the flags come after the address, once each, in order


def test_the_text_to_type_into_the_settings_screen_means_the_same_as_the_json(md):
    typed = [b for b in fences(md, "") if b.startswith("--allowed-mail")]
    assert len(typed) == 1
    assert OPTIONS["tunnel_extra_args"].coerce(typed[0]) == MAILS


def test_quotes_would_end_up_inside_the_value_so_the_section_is_right_to_say_not_to_add_them(md):
    quoted = OPTIONS["tunnel_extra_args"].coerce("--allowed-mail 'alice@example.com'")
    assert quoted[1] == "'alice@example.com'"                               # no shell is involved: the quotes would be part of the address
    assert re.search(r"quotes|引號", md)


def test_the_environment_example_gives_the_same_flags(md):
    examples = [s for s in spans(md) if s.startswith("ZINC_TUNNEL_EXTRA_ARGS=")]
    assert len(examples) == 1
    value = re.match(r'ZINC_TUNNEL_EXTRA_ARGS="([^"]+)" zinc$', examples[0])
    assert value, examples[0]
    s = load_settings(Path("/nonexistent/config.json"), env={"ZINC_TUNNEL_EXTRA_ARGS": value.group(1)})
    assert s.tunnel_extra_args == ["--allowed-mail", "alice@example.com"]


def test_the_override_example_is_accepted_for_one_link_and_the_expert_setting_is_refused_there(md):
    cells = [s for s in spans(md) if s.startswith("theme=")]
    assert len(cells) == 1, cells
    assert parse_overrides(cells[0]) == {"theme": "dark", "language": "en"}
    for key in ("tunnel_extra_args", "cloudflared_path"):
        with pytest.raises(ValueError):
            validate_overrides({key: "x"})
    assert not OPTIONS["tunnel_extra_args"].per_link, "the section says a per-link list does not exist yet; if it does now, rewrite it"


# ---------------------------------------------------------------------------------------------------- the claims
def test_every_environment_variable_the_section_names_is_a_real_setting(md):
    names = set(re.findall(r"ZINC_([A-Z][A-Z_]*[A-Z])", md)) - {"NAME"}
    assert names, "the section names no variable"
    assert {n.lower() for n in names} <= set(OPTIONS), sorted(n for n in names if n.lower() not in OPTIONS)
    assert re.search(r"ZINC_<(NAME|名稱)>", md), "the general rule (ZINC_<NAME>) is not stated"


def test_the_settings_it_says_to_search_for_exist_and_are_expert_ones_which_is_why_the_screen_must_be_switched(md):
    assert "tunnel_extra_args" in md
    assert "tunnel_extra_args" not in {o.key for o in options_for("basic")} | {o.key for o in options_for("advanced")}
    assert "tunnel_extra_args" in {o.key for o in options_for("expert", query="tunnel_extra_args")}
    from zinc.tui import SettingsScreen
    assert SettingsScreen(Settings()).level == "basic", "the section says the screen opens at the simple level"


def test_what_wins_is_the_file_then_the_environment_then_the_one_link_exactly_as_the_table_orders_them(tmp_path, md):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"theme": "light", "language": "en"}), encoding="utf-8")
    s = load_settings(cfg, env={"ZINC_THEME": "dark"})
    assert (s.theme, s.language) == ("dark", "en")                           # the environment beats the file
    assert s.for_link({"theme": "light"}).theme == "light"                   # one link beats both
    assert s.for_link({"theme": "light"}).language == "en"                   # and only what it names
    table = [ln for ln in md.splitlines() if ln.startswith("|") and "---" not in ln][1:]
    order = [re.search(r"`[^`]+`", ln).group(0) for ln in table]
    assert len(order) == 4 and "k" in order[0] and "config-path" in order[1] and "ZINC_THEME" in order[2] and "theme=dark" in order[3]


def test_the_tunnel_settings_are_read_when_a_tunnel_starts_so_they_only_reach_links_made_afterwards():
    s = Settings()
    mgr = Manager(Store(), settings=s)
    before = mgr.cmd_factory(4242)
    s.tunnel_extra_args = ["--allowed-mail", "later@example.com"]            # changed after the manager exists, as the settings screen does
    after = mgr.cmd_factory(4242)
    assert "--allowed-mail" not in before and after[-2:] == ["--allowed-mail", "later@example.com"]


def test_saving_writes_what_is_in_effect_including_what_came_from_the_environment_as_the_section_admits(tmp_path, md):
    """If this ever stops being true, delete the 'one quirk' sentence from both READMEs."""
    cfg = tmp_path / "config.json"
    save_settings(load_settings(cfg, env={"ZINC_THEME": "dark"}), cfg)
    assert json.loads(cfg.read_text(encoding="utf-8"))["theme"] == "dark"
    assert re.search(r"environment variable|環境變數", md) and re.search(r"quirk|怪癖", md)


def test_help_settings_lists_the_setting_with_its_default_and_what_it_accepts_and_does_not_promise_an_example_for_each(md):
    from zinc.options import help_all
    text = help_all("expert")
    assert "tunnel_extra_args" in text and "預設" in text
    assert any(not o.example for o in OPTIONS.values()), "if every setting has an example now, the section may say so again"
    assert not re.search(r"example for each|每項都有範例", md)


# ---------------------------------------------------------------------------------------------------- both languages say the same
def test_the_two_languages_give_the_same_examples_the_same_version_and_the_same_link():
    en, zh = section("en"), section("zh")
    assert fences(en) == fences(zh), "the code blocks differ between the two languages"
    for what in ("2026.9.3", "blog.cloudflare.com/protected-quick-tunnels", "ZINC_THEME=dark zinc", "theme=dark; language=en", "tunnel_extra_args"):
        assert what in en and what in zh, f"{what!r} is missing from one language"
    literal = lambda md: sorted(s for s in spans(md) if re.match(r"ZINC_[A-Z]|theme=", s))      # noqa: E731  (the examples, not the ZINC_<NAME> placeholder)
    assert literal(en) == literal(zh) and len(literal(en)) == 3, (literal(en), literal(zh))
    assert (re.findall(r"####? ", en) and len(re.findall(r"^#### ", en, re.M)) == len(re.findall(r"^#### ", zh, re.M)))


def test_it_says_plainly_that_it_was_not_tried_against_a_real_cloudflared(md):
    assert re.search(r"not run this against a real|沒拿真的 cloudflared 實測", md.replace("\n", " ")), "the honesty line is gone"
