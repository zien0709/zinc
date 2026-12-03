"""What the website's "try it" screen needs to know about the real terminal interface, read from the real source.

    build(root) -> dict      what goes into docs/data/tui.json (tools/sync_docs.py writes and checks that file)

Nothing here is typed in by hand: the keys and their labels come from `ZincApp.BINDINGS`, the form from `NewLink.compose`, the settings
from zinc/options.py. When someone changes the terminal interface, `python tools/sync_docs.py --check` (and the test suite) says the copy is
out of date, so the demo on the website cannot quietly keep showing a screen that no longer exists.

Standard library only. The Textual interface file is parsed with `ast`, never imported (so Textual need not be installed), and the options
file is loaded by path (it imports nothing but the standard library).
"""
from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

WIDGETS = ("Input", "Select", "Switch")


class TuiDataError(Exception):
    pass


def _const(node: ast.AST | None) -> Any:
    return node.value if isinstance(node, ast.Constant) else None


def _text(node: ast.AST | None) -> str | None:
    """A label's text: a plain string, or `"text" + (... if edit else "")` (then only the part that is always there)."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _text(node.left)
    value = _const(node)
    return value if isinstance(value, str) else None


def _edit_note(node: ast.AST | None) -> str:
    """The extra words a label gets only while editing: `"x" + ("（改目標時不變）" if edit else "")`."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and isinstance(node.right, ast.IfExp):
        test = node.right.test
        if isinstance(test, ast.Name) and test.id == "edit":
            return _const(node.right.body) or ""
    return ""


def _kw(call: ast.Call, name: str) -> ast.AST | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _class(tree: ast.Module, name: str) -> ast.ClassDef:
    found = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name), None)
    if found is None:
        raise TuiDataError(f"zinc/tui.py has no class {name}")
    return found


def _assign(body: list[ast.stmt], name: str) -> Any:
    for n in body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            return n.value
    raise TuiDataError(f"zinc/tui.py has no {name}")


def read_keys(tree: ast.Module) -> list[dict[str, str]]:
    value = _assign(_class(tree, "ZincApp").body, "BINDINGS")
    out = []
    for call in getattr(value, "elts", []):
        args = [_const(a) for a in getattr(call, "args", [])]
        if len(args) != 3 or not all(isinstance(a, str) for a in args):
            raise TuiDataError("a Binding in ZincApp.BINDINGS is not Binding(key, action, label) with plain strings")
        out.append({"key": args[0], "action": args[1], "label": args[2]})
    if not out:
        raise TuiDataError("ZincApp.BINDINGS is empty")
    return out


def read_form(tree: ast.Module) -> dict[str, Any]:
    """The creation form, in the order the widgets are written: each field with the label above it."""
    cls = _class(tree, "NewLink")
    titles = ast.literal_eval(_assign(cls.body, "TITLES"))
    compose = next((f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == "compose"), None)
    if compose is None:
        raise TuiDataError("NewLink has no compose()")
    calls = sorted((n for n in ast.walk(compose) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)),
                   key=lambda n: (n.lineno, n.col_offset))
    fields: list[dict[str, Any]] = []
    buttons: list[dict[str, Any]] = []
    group, label, note = "", None, ""
    for c in calls:
        kind = c.func.id  # type: ignore[union-attr]
        if kind == "Collapsible":
            group = str(_const(_kw(c, "title")) or "")
        elif kind == "Label":
            if _const(_kw(c, "classes")) == "title":
                continue
            label, note = _text(c.args[0] if c.args else None), _edit_note(c.args[0] if c.args else None)
        elif kind in WIDGETS:
            ident = _const(_kw(c, "id"))
            if not isinstance(ident, str):
                raise TuiDataError(f"a {kind} in NewLink.compose has no id")
            if ident == "nopw":                                        # only shown when editing a link that has a password
                label = None
                continue
            field: dict[str, Any] = {"id": ident, "widget": kind.lower(), "label": label or "", "advanced": bool(group)}
            if note:
                field["edit_note"] = note
            if kind == "Input":
                placeholder = _const(_kw(c, "placeholder"))
                if placeholder:
                    field["placeholder"] = placeholder
                if _const(_kw(c, "password")) is True:
                    field["password"] = True
                disabled = _kw(c, "disabled")
                if isinstance(disabled, ast.Name) and disabled.id == "edit":
                    field["locked_when_editing"] = True
            fields.append(field)
            label, note = None, ""
        elif kind == "Button":
            ident = _const(_kw(c, "id"))
            first = c.args[0] if c.args else None
            names = [_const(first.body), _const(first.orelse)] if isinstance(first, ast.IfExp) else [_const(first)]
            buttons.append({"id": ident, "labels": [n for n in names if isinstance(n, str)]})
    if not fields:
        raise TuiDataError("could not read any field out of NewLink.compose")
    return {"titles": titles, "group": group, "fields": fields, "buttons": buttons}


def read_modes(tree: ast.Module) -> list[list[str]]:
    return [list(m) for m in ast.literal_eval(_assign(tree.body, "MODES"))]


def load_options(root: Path):
    """zinc/options.py, loaded from this repository by path (it uses only the standard library)."""
    return _load(root / "zinc" / "options.py", "_zinc_options_for_docs")


def load_geo(root: Path):
    """zinc/geo.py (the country and continent tables), loaded by path the same way."""
    return _load(root / "zinc" / "geo.py", "_zinc_geo_for_docs")


def read_rules(root: Path) -> dict[str, Any]:
    """The limits zinc/models.py puts on a link, read without importing it (it imports the rest of the package)."""
    tree = ast.parse((root / "zinc" / "models.py").read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for key, name in (("max_variants", "MAX_VARIANTS"), ("max_label", "MAX_LABEL"), ("devices", "DEVICES")):
        out[key] = list(ast.literal_eval(_assign(tree.body, name))) if key == "devices" else ast.literal_eval(_assign(tree.body, name))
    call = _assign(tree.body, "_LANG_TAG")
    if not (isinstance(call, ast.Call) and call.args and isinstance(_const(call.args[0]), str)):
        raise TuiDataError("zinc/models.py: _LANG_TAG is no longer re.compile(<text>)")
    out["lang_tag"] = _const(call.args[0])
    return out


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise TuiDataError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module                                   # dataclasses looks its own module up while the class is built
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return module


def build(root: Path) -> dict[str, Any]:
    tui = ast.parse((root / "zinc" / "tui.py").read_text(encoding="utf-8"))
    opts = load_options(root)
    geo = load_geo(root)
    version = re.search(r'^__version__\s*=\s*"([^"]+)"', (root / "zinc" / "__init__.py").read_text(encoding="utf-8"), flags=re.M)
    if not version:
        raise TuiDataError("zinc/__init__.py has no __version__")
    options = []
    for o in opts._ALL:
        options.append({"key": o.key, "group": o.group, "level": o.level, "kind": o.kind, "default": o.default, "label": o.label,
                        "help": o.help, "example": o.example, "min": o.min, "max": o.max, "choices": list(o.choices),
                        "key_choices": list(o.key_choices), "per_link": o.per_link, "maxlen": o.maxlen})
    return {
        "schema": 1,
        "_help": "Generated by tools/sync_docs.py from zinc/tui.py and zinc/options.py. Do not edit by hand: run `python tools/sync_docs.py`.",
        "version": version.group(1),
        "keys": read_keys(tui),
        "modes": read_modes(tui),
        "form": read_form(tui),
        "rules": read_rules(root),
        "geo": {"continents": list(geo.CONTINENTS), "countries": dict(sorted(geo.COUNTRY_TO_CONTINENT.items()))},
        "levels": [[lv, opts.LEVEL_LABELS[lv]] for lv in opts.LEVELS],
        "groups": dict(opts.GROUP_LABELS),
        "options": options,
        "presets": [{"name": n, "desc": d, "changes": c} for n, (d, c) in opts.PRESETS.items()],
    }
