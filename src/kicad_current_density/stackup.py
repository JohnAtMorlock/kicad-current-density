"""Read the physical stackup from a .kicad_pcb file (s-expression).

KiCad 9's SWIG bindings do not wrap BOARD_STACKUP, so the SWIG adapter reads
the saved file.  Returns copper thickness and the z of each copper layer.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

_TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def _parse(text: str, start_key: str = "(stackup"):
    i = text.find(start_key)
    if i < 0:
        return None
    depth = 0
    stack: List[list] = []
    cur = None
    for m in _TOK.finditer(text, i):
        t = m.group(0)
        if t == "(":
            nl: list = []
            if cur is not None:
                cur.append(nl)
                stack.append(cur)
            cur = nl
            depth += 1
        elif t == ")":
            depth -= 1
            if depth == 0:
                return cur
            cur = stack.pop()
        else:
            if t.startswith('"'):
                t = t[1:-1]
            cur.append(t)
    return None


def read_stackup(path: str) -> Optional[Dict[str, object]]:
    """Return {'copper': [(name, thickness_mm, z_center_mm)], 'board_mm': total} or None."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    tree = _parse(text)
    if not tree:
        return None
    z = 0.0
    copper: List[Tuple[str, float, float]] = []
    for item in tree[1:]:
        if not isinstance(item, list) or not item or item[0] != "layer":
            continue
        name = item[1]
        typ = ""
        th = 0.0
        sub_th = []
        for kv in item[2:]:
            if isinstance(kv, list) and kv:
                if kv[0] == "type":
                    typ = kv[1]
                elif kv[0] == "thickness":
                    try:
                        sub_th.append(float(kv[1]))
                    except ValueError:
                        pass
        th = sum(sub_th)          # dielectric sub-layers each carry a thickness
        if "mask" in typ.lower() and not name.endswith(".Cu"):
            # solder mask is outside the copper stack; count it for z only if it is above F.Cu
            pass
        if typ == "copper":
            copper.append((name, th, z + th / 2))
        if typ in ("copper", "core", "prepreg") or "dielectric" in name:
            z += th
    if not copper:
        return None
    return {"copper": copper, "board_mm": z}
