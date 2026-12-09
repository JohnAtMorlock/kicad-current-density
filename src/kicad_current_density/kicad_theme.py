"""Read the PCB editor's colour theme (colors/*.json) so the field map can follow KiCad's board colours.

KiCad stores the active PCB theme name in ``pcbnew.json`` under ``appearance.color_theme`` (for example
``_builtin_default`` or a user file name) and the theme files in the ``colors`` folder next to it. Built-in themes
(``_builtin_default``, ``_builtin_classic``) are compiled into KiCad, so they are not files and cannot be read here;
for them the system palette is used. Everything in this module is defensive: a missing, unreadable or garbled file
gives ``None`` and the caller falls back to the system palette.
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple

RGB = Tuple[int, int, int]

_RGB = re.compile(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9.]+)\s*)?\)", re.I)
_HEX = re.compile(r"^#([0-9a-f]{6})([0-9a-f]{2})?$", re.I)


def parse_colour(text) -> Optional[RGB]:
    """``rgb(r, g, b)`` / ``rgba(r, g, b, a)`` / ``#rrggbb`` -> (r, g, b); None if not understood."""
    if not isinstance(text, str):
        return None
    t = text.strip()
    m = _RGB.match(t)
    if m:
        v = tuple(int(m.group(i)) for i in (1, 2, 3))
        return v if all(0 <= c <= 255 for c in v) else None
    m = _HEX.match(t)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return None


def parse_theme(data: dict) -> Optional[dict]:
    """Theme JSON (dict) -> ``{"name", "background", "copper": {layer: rgb}, "grid"}``; None if unusable.

    KiCad 6+ theme files keep the copper colours under ``board.copper``; older / partial files are tolerated."""
    if not isinstance(data, dict):
        return None
    board = data.get("board")
    if not isinstance(board, dict):
        return None
    bg = parse_colour(board.get("background"))
    if bg is None:
        return None
    copper_src = board.get("copper") if isinstance(board.get("copper"), dict) else data.get("copper")
    copper: Dict[str, RGB] = {}
    if isinstance(copper_src, dict):
        for k, v in copper_src.items():
            c = parse_colour(v)
            if c is not None:
                copper[str(k).lower()] = c
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    return {"name": str(meta.get("name", "")), "background": bg, "copper": copper,
            "grid": parse_colour(board.get("grid"))}


def config_dirs() -> List[str]:
    """KiCad user configuration folders, newest version first (…/kicad/<ver>)."""
    if sys.platform.startswith("win"):
        base = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "kicad")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Preferences/kicad")
    else:
        base = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "kicad")
    out = []
    try:
        vers = sorted((d for d in os.listdir(base) if re.match(r"^\d+\.\d+$", d)),
                      key=lambda v: tuple(int(x) for x in v.split(".")), reverse=True)
        out = [os.path.join(base, v) for v in vers]
    except OSError:
        pass
    return out


def active_theme_name(cfg_dir: str) -> Optional[str]:
    try:
        with open(os.path.join(cfg_dir, "pcbnew.json"), encoding="utf-8") as f:
            d = json.load(f)
        name = (d.get("appearance") or {}).get("color_theme")
        return str(name) if name else None
    except Exception:
        return None


def load_active_theme(cfg_dirs: Optional[List[str]] = None) -> Tuple[Optional[dict], str]:
    """``(theme, note)``. theme is None when there is no readable user theme (built-in theme, missing or garbled
    file); note explains why."""
    dirs = config_dirs() if cfg_dirs is None else cfg_dirs
    if not dirs:
        return None, "no KiCad configuration folder found"
    notes = []
    for d in dirs:
        name = active_theme_name(d)
        if not name:
            continue
        if name.startswith("_builtin"):
            return None, f"KiCad uses the built-in theme '{name}', which is not stored as a file"
        path = os.path.join(d, "colors", name + ".json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            notes.append(f"theme file {path} not found")
            continue
        except Exception:
            notes.append(f"theme file {path} is not readable JSON")
            continue
        t = parse_theme(data)
        if t is None:
            notes.append(f"theme file {path} has no board background colour")
            continue
        t["name"] = t["name"] or name
        return t, f"KiCad theme '{t['name']}'"
    return None, "; ".join(notes) or "no active KiCad theme recorded"
