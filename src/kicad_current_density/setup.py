"""Undo / redo of source and sink edits, and saving / loading setups as JSON (no GUI imports)."""
from __future__ import annotations

import copy
import hashlib

import numpy as np
import json
import math
import os
from dataclasses import asdict, dataclass, field
from typing import List, Optional

from .geometry import Contact

SETUP_FORMAT = "kicad-current-density-setup"
SETUP_VERSION = 1


# ---------------------------------------------------------------- undo / redo
@dataclass
class EditState:
    contacts: List[Contact]
    follow: str = "sinks"                # "off" | "sinks" (sinks follow sources) | "sources"
    split: str = "equal"                 # "equal" | "area" | "remainder"
    floating: Optional[int] = None       # index of the remainder contact in contacts
    label: str = ""


class UndoStack:
    """Snapshots of the contact list and the balance options. push() is called *before* an edit."""

    def __init__(self, limit: int = 100):
        self.undo: List[EditState] = []
        self.redo: List[EditState] = []
        self.limit = limit

    def push(self, state: EditState) -> None:
        self.undo.append(copy.deepcopy(state))   # the snapshot must not follow later in-place edits
        if len(self.undo) > self.limit:
            del self.undo[0]
        self.redo.clear()

    def can_undo(self) -> bool:
        return bool(self.undo)

    def can_redo(self) -> bool:
        return bool(self.redo)

    def undo_to(self, current: EditState) -> Optional[EditState]:
        if not self.undo:
            return None
        self.redo.append(copy.deepcopy(current))
        return self.undo.pop()

    def redo_to(self, current: EditState) -> Optional[EditState]:
        if not self.redo:
            return None
        self.undo.append(copy.deepcopy(current))
        return self.redo.pop()


def move_contact(c: Contact, dx: float, dy: float) -> None:
    """Translate a contact (centre and any pad polygons) by (dx, dy) mm."""
    c.x += dx; c.y += dy
    if c.polys:
        c.polys = {ln: [[(np.asarray(ring, float) + (dx, dy)).tolist() for ring in poly] for poly in polys]
               for ln, polys in c.polys.items()}


# ---------------------------------------------------------------- board identity
def board_fingerprint(path: Optional[str]) -> dict:
    if not path or not os.path.isfile(path):
        return {"name": os.path.basename(path) if path else "", "sha256": None, "size": None}
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"name": os.path.basename(path), "sha256": h.hexdigest(), "size": os.path.getsize(path)}


def board_check(saved: dict, path: Optional[str]) -> str:
    """'' when the board is the same as when the setup was saved, else a warning text."""
    now = board_fingerprint(path)
    if not saved:
        return ""
    if saved.get("sha256") and now.get("sha256"):
        if saved["sha256"] == now["sha256"]:
            return ""
        return (f"The board file {now['name']} has changed since this setup was saved "
                "(different content hash). Check the sources and sinks.")
    if saved.get("name") and now.get("name") and saved["name"] != now["name"]:
        return f"This setup was saved for board {saved['name']}, the open board is {now['name']}."
    if saved.get("sha256") and not now.get("sha256"):
        return "The board file of this setup could not be found to compare it."
    return ""


# ---------------------------------------------------------------- setup file
def _polys_lists(polys):
    """Polygons as nested plain lists of floats (they may be numpy arrays)."""
    def conv(o):
        if isinstance(o, (list, tuple)) or hasattr(o, "tolist"):
            o = o.tolist() if hasattr(o, "tolist") else o
            return [conv(x) for x in o]
        return float(o)
    return {ln: conv(pl) for ln, pl in (polys or {}).items()}


def _contact_to_dict(c: Contact) -> dict:
    d = asdict(c)
    d["polys"] = _polys_lists(c.polys)
    return d


def _contact_from_dict(d: dict) -> Contact:
    known = {f for f in Contact.__dataclass_fields__}
    kw = {k: v for k, v in d.items() if k in known}
    kw["polys"] = _polys_lists(kw.get("polys"))
    return Contact(**kw)


def migrate_balance(b: Optional[dict]) -> dict:
    """Balance options of a setup file -> ``{"follow", "split", "floating_index"}``.

    New files carry ``follow`` / ``split``. Files written before 1.3.3 carry ``auto`` (bool), ``mode``
    ("equal" | "area" | "floating") and ``total_current_a``: auto on -> "sinks follow sources", auto off -> "off";
    floating -> "remainder". The old total-current field is gone (the saved currents already include it)."""
    b = b or {}
    follow = b.get("follow")
    if follow not in ("off", "sinks", "sources"):
        follow = "sinks" if bool(b.get("auto", True)) else "off"
    split = b.get("split")
    if split not in ("equal", "area", "remainder"):
        split = {"area": "area", "floating": "remainder"}.get(b.get("mode", "equal"), "equal")
    fi = b.get("floating_index")
    return {"follow": follow, "split": split, "floating_index": fi if isinstance(fi, int) else None}


def setup_dict(contacts: List[Contact], *, nets=(), settings: Optional[dict] = None, follow: Optional[str] = None,
               split: Optional[str] = None, floating: Optional[int] = None, board_path: Optional[str] = None,
               auto: Optional[bool] = None, balance_mode: Optional[str] = None, total: float = 0.0) -> dict:
    """``auto`` / ``balance_mode`` / ``total`` are the pre-1.3.3 spellings; they are migrated when ``follow`` /
    ``split`` are not given. The file also keeps the old ``auto`` / ``mode`` keys so older versions can read it."""
    m = migrate_balance({"follow": follow, "split": split, "auto": True if auto is None else auto,
                         "mode": balance_mode or "equal", "floating_index": floating})
    legacy_mode = {"remainder": "floating"}.get(m["split"], m["split"])
    return {
        "format": SETUP_FORMAT, "version": SETUP_VERSION,
        "board": board_fingerprint(board_path),
        "nets": list(nets),
        "contacts": [_contact_to_dict(c) for c in contacts],
        "balance": {"follow": m["follow"], "split": m["split"], "floating_index": m["floating_index"],
                    "auto": m["follow"] != "off", "mode": legacy_mode, "total_current_a": float(total)},
        "settings": dict(settings or {}),
    }


def save_setup(path: str, **kw) -> dict:
    d = setup_dict(**kw)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
    return d


def load_setup(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if d.get("format") != SETUP_FORMAT:
        raise ValueError(f"{os.path.basename(path)} is not a current-density setup file")
    if int(d.get("version", 1)) > SETUP_VERSION:
        raise ValueError(f"setup file version {d.get('version')} is newer than this plugin supports")
    d["contact_objects"] = [_contact_from_dict(c) for c in d.get("contacts", [])]
    d["point_contacts"] = [c.name for c in d["contact_objects"] if not c.polys]   # old circular point contacts
    d["balance_migrated"] = migrate_balance(d.get("balance"))
    return d


def default_setup_path(board_path: Optional[str]) -> str:
    if not board_path:
        return "setup.kcd-setup.json"
    return os.path.splitext(board_path)[0] + ".kcd-setup.json"
