"""Read the physical stackup from a .kicad_pcb file (s-expression).

KiCad 9's SWIG bindings do not wrap BOARD_STACKUP, so the SWIG adapter reads
the saved file.  Returns copper thickness and the z of each copper layer.
"""
from __future__ import annotations

import math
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



# ----------------------------------------------------------------------
# Via filling (KiCad 10 via protection: IPC-4761 "filled") from the .kicad_pcb s-expression
def _parse_all(text: str):
    """Parse the whole s-expression file into nested lists (strings unquoted)."""
    stack: List[list] = []
    root: list = []
    cur = root
    for m in _TOK.finditer(text):
        t = m.group(0)
        if t == "(":
            nl: list = []
            cur.append(nl)
            stack.append(cur)
            cur = nl
        elif t == ")":
            if stack:
                cur = stack.pop()
        else:
            if t.startswith('"'):
                t = t[1:-1]
            cur.append(t)
    return root


def _child(node, key):
    for it in node[1:] if isinstance(node, list) else []:
        if isinstance(it, list) and it and it[0] == key:
            return it
    return None


def _yes(node) -> Optional[bool]:
    if node is None or len(node) < 2:
        return None
    return str(node[1]).lower() in ("yes", "true", "1")


def read_via_fills(path: str) -> Optional[Dict[str, object]]:
    """Read via / plated-hole filling from a saved .kicad_pcb.

    KiCad 10 writes the board default as (setup ... (filling yes|no)) and, per via or plated pad hole,
    (filling yes) / (filling no); an item that follows the board default has no (filling ...) entry.
    Returns {'board_default': bool, 'items': [(x_mm, y_mm, filled), ...]} with absolute positions, or None
    when the file cannot be read.  Files from KiCad 9 and older carry no filling entries: default False.
    """
    import math
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return None
    root = _parse_all(text)
    if not root or not isinstance(root[0], list):
        return None
    board = root[0]
    default = False
    setup = _child(board, "setup")
    if setup is not None:
        d = _yes(_child(setup, "filling"))
        default = bool(d) if d is not None else False
    items: List[Tuple[float, float, bool]] = []

    def item_fill(node) -> bool:
        v = _yes(_child(node, "filling"))
        return default if v is None else v

    def at_of(node):
        a = _child(node, "at")
        if a is None or len(a) < 3:
            return None
        try:
            rot = float(a[3]) if len(a) > 3 else 0.0
            return float(a[1]), float(a[2]), rot
        except ValueError:
            return None

    for node in board[1:]:
        if not isinstance(node, list) or not node:
            continue
        if node[0] == "via":
            a = at_of(node)
            if a:
                items.append((a[0], a[1], item_fill(node)))
        elif node[0] == "footprint":
            fa = at_of(node) or (0.0, 0.0, 0.0)
            th = math.radians(fa[2])
            c, s = math.cos(th), math.sin(th)
            for pad in node[1:]:
                if not (isinstance(pad, list) and len(pad) > 2 and pad[0] == "pad"
                        and pad[2] in ("thru_hole", "np_thru_hole")):
                    continue
                if _child(pad, "drill") is None:
                    continue
                pa = at_of(pad) or (0.0, 0.0, 0.0)
                # KiCad rotates footprints counter-clockwise on screen (y axis points down)
                x = fa[0] + pa[0] * c + pa[1] * s
                y = fa[1] - pa[0] * s + pa[1] * c
                # plated pad holes do not follow the board via-filling default (checked with KiCad 10.0.8):
                # filled only when the pad itself carries (filling yes)
                items.append((x, y, bool(_yes(_child(pad, 'filling')))))
    return {"board_default": default, "items": items}


def read_via_fill_default(path: str) -> Optional[bool]:
    """Board default via filling (KiCad 10 (setup (filling yes))); None when the file cannot be read."""
    d = read_via_fills(path)
    return None if d is None else bool(d["board_default"])


def apply_via_fills(snap, path: str, tol_mm: float = 1e-3) -> int:
    """Set Via.filled of the snapshot's vias / plated holes from the saved .kicad_pcb at path.

    Items are matched by position.  Returns the number of snapshot vias matched (-1 when the file is unreadable).
    """
    import math
    d = read_via_fills(path)
    if d is None:
        return -1
    step = max(tol_mm * 4, 1e-3)
    grid: Dict[Tuple[int, int], list] = {}
    for x, y, f in d["items"]:
        grid.setdefault((int(math.floor(x / step)), int(math.floor(y / step))), []).append((x, y, f))
    n = 0
    for v in snap.vias:
        gx, gy = int(math.floor(v.x / step)), int(math.floor(v.y / step))
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for x, y, f in grid.get((gx + dx, gy + dy), []):
                    dd = math.hypot(x - v.x, y - v.y)
                    if dd <= tol_mm and (best is None or dd < best[0]):
                        best = (dd, f)
        if best is not None:
            v.filled = bool(best[1])
            n += 1
    return n
