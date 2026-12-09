"""Pick footprint pads as current sources or sinks (no GUI imports, so it is unit-testable).

A pad contact uses the pad's real copper: its flashed polygon on every copper layer it has copper on.
SMD pads therefore sit on their own layer only; through-hole pads carry their ring on every layer they are
flashed on and reach the other layers through the plated barrel (the solver's via model, built from the
pad's drill and layers).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .geometry import BoardSnapshot, Contact, Pad


def pad_kind(pad: Pad) -> str:
    """'THT' for a plated through-hole pad (it has a drill), else 'SMD'."""
    return "THT" if pad.drill and pad.drill > 0 else "SMD"


def pad_layers(pad: Pad) -> List[str]:
    """Layers on which the pad has its own copper (flashed), in stack order."""
    return list(pad.polys.keys())


def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


@dataclass
class PadEntry:
    pad: Pad
    label: str          # "U1.3"
    net: str
    kind: str           # SMD | THT
    layers: List[str]


def list_pads(snap: BoardSnapshot, nets: Optional[Iterable[str]] = None, text: str = "") -> List[PadEntry]:
    """Pads on `nets` (all when None) that match every whitespace-separated term of `text`
    (case-insensitive substring of 'REF.PAD NET KIND LAYERS'). Sorted by reference then pad number."""
    want = set(nets) if nets is not None else None
    terms = [t for t in text.lower().split() if t]
    out: List[PadEntry] = []
    for p in snap.pads:
        if want is not None and p.net not in want:
            continue
        if not p.polys:
            continue
        e = PadEntry(p, p.label, p.net, pad_kind(p), pad_layers(p))
        hay = f"{e.label} {e.net} {e.kind} {' '.join(e.layers)}".lower()
        if all(t in hay for t in terms):
            out.append(e)
    out.sort(key=lambda e: (_natural(e.pad.ref), _natural(e.pad.number)))
    return out


def _ring_area(r) -> float:
    a = np.asarray(r, float)
    x, y = a[:, 0], a[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _inside(poly, x: float, y: float) -> bool:
    """poly = [outer ring, hole rings...]"""
    from matplotlib.path import Path
    if not Path(np.asarray(poly[0], float)).contains_point((x, y)):
        return False
    return not any(Path(np.asarray(h, float)).contains_point((x, y)) for h in poly[1:])


def find_pad_at(snap: BoardSnapshot, x: float, y: float, layer: str,
                nets: Optional[Iterable[str]] = None) -> Optional[Pad]:
    """The pad whose copper on `layer` covers (x, y); the smallest one when pads overlap.
    A through-hole pad that has no ring on `layer` (its barrel only passes through) is not hit."""
    want = set(nets) if nets is not None else None
    best, best_a = None, float("inf")
    for p in snap.pads:
        if want is not None and p.net not in want:
            continue
        for poly in p.polys.get(layer, []):
            if _inside(poly, x, y):
                a = _ring_area(poly[0])
                if a < best_a:
                    best, best_a = p, a
    return best


def pad_contact(pad: Pad, current: float, name: Optional[str] = None) -> Contact:
    """Contact on the pad's real copper (all layers it is flashed on)."""
    layers = pad_layers(pad)
    if not layers:
        raise ValueError(f"pad {pad.label} has no copper polygon to use as a contact")
    return Contact(name or pad.label, float(current), layers, pad.x, pad.y, 1.0,
                   {ln: [list(poly) for poly in pl] for ln, pl in pad.polys.items()})


def default_current(contacts: Sequence[Contact], source: bool) -> float:
    """Suggested current for the next contact: sources repeat the mean source current, a sink takes what is
    still unbalanced (or -1 A when nothing is). Call split_unlocked_sinks() after adding several sinks so that
    they share the load instead of each taking the whole remainder."""
    tot_s = sum(c.current for c in contacts if c.current > 0)
    tot_k = -sum(c.current for c in contacts if c.current < 0)
    if source:
        n = sum(1 for c in contacts if c.current > 0)
        return 1.0 if tot_s == 0 else max(1.0, float(round(tot_s / max(1, n))))
    return -(tot_s - tot_k) if tot_s - tot_k > 0 else -1.0


def split_unlocked_sinks(contacts: List[Contact]) -> None:
    """Give every unlocked sink the same share of the current the sources supply (minus locked sinks)."""
    from .balance import balance
    balance(contacts, "equal")


def add_pads(contacts: List[Contact], pads: Iterable[Pad], source: bool) -> List[Contact]:
    """Append one pad contact per pad (skipping pads already present); returns the new contacts."""
    have = {c.name for c in contacts}
    new: List[Contact] = []
    for p in pads:
        if p.label in have:
            continue
        c = pad_contact(p, default_current(contacts, source))
        contacts.append(c)
        have.add(c.name)
        new.append(c)
    if not source and len(new) > 1:
        split_unlocked_sinks(contacts)
    return new


def entries_for_selection(entries: Sequence[PadEntry], names: Iterable[str]) -> List[PadEntry]:
    """Match the names of contacts built from the KiCad selection ('U1.3', or 'U1 (NET)' for a whole
    footprint) to list entries."""
    refs, labels = set(), set()
    for n in names:
        m = re.match(r"^(\S+) \(", n)
        if m:
            refs.add(m.group(1))
        else:
            labels.add(n)
    return [e for e in entries if e.label in labels or e.pad.ref in refs]


def find_pad_near(snap: BoardSnapshot, x: float, y: float, layers: Optional[Sequence[str]] = None,
                  nets: Optional[Iterable[str]] = None) -> Optional[Pad]:
    """The pad a point contact sits on: first a pad whose copper covers (x, y) on one of ``layers`` (any copper
    layer if none is given), else the pad nearest to (x, y) within its own size (for custom pad anchors)."""
    lays = list(layers) if layers else [l.name for l in snap.layers]
    for ln in lays:
        p = find_pad_at(snap, x, y, ln, nets)
        if p is not None:
            return p
    want = set(nets) if nets is not None else None
    best, best_d = None, float("inf")
    for p in snap.pads:
        if want is not None and p.net not in want:
            continue
        xs = [pt[0] for polys in p.polys.values() for poly in polys for pt in poly[0]]
        ys = [pt[1] for polys in p.polys.values() for poly in polys for pt in poly[0]]
        if not xs:
            continue
        reach = 0.5 * max(max(xs) - min(xs), max(ys) - min(ys))
        d = math.hypot(p.x - x, p.y - y)
        if d <= max(reach, 1e-6) and d < best_d:
            best, best_d = p, d
    return best


@dataclass
class Migration:
    contacts: List[Contact]
    snapped: List[Tuple[str, str]] = field(default_factory=list)   # (old point name, pad label)
    dropped: List[str] = field(default_factory=list)               # old point names
    index_map: Dict[int, int] = field(default_factory=dict)        # old index -> new index

    @property
    def message(self) -> str:
        parts = []
        if self.snapped:
            parts.append("Snapped to the pad they sit on: " + ", ".join(f"{a} → {b}" for a, b in self.snapped) + ".")
        if self.dropped:
            parts.append("Dropped (not on a footprint pad): " + ", ".join(self.dropped) + ".")
        if parts:
            parts.append("Sources and sinks are now footprint pads only.")
        return "\n".join(parts)


def migrate_point_contacts(snap: BoardSnapshot, contacts: Sequence[Contact], nets: Optional[Iterable[str]] = None) -> Migration:
    """Old setups and CLI specs can hold circular point contacts (no pad copper). Each one is replaced by the
    footprint pad under it; a point that is not on a pad is dropped. Pad contacts pass through unchanged."""
    m = Migration([])
    m.index_map = {}                     # old index -> new index (dropped: absent)
    for k, c in enumerate(contacts):
        if c.polys:
            m.index_map[k] = len(m.contacts)
            m.contacts.append(c)
            continue
        p = find_pad_near(snap, c.x, c.y, c.layers or None, None)
        if p is None or not pad_layers(p):
            m.dropped.append(c.name)
            continue
        nc = pad_contact(p, c.current)
        nc.mode, nc.locked = c.mode, getattr(c, "locked", False)
        # a pad already in the list: keep the first, count the second as dropped
        if any(x.name == nc.name for x in m.contacts):
            m.dropped.append(f"{c.name} (duplicate of {nc.name})")
            continue
        m.index_map[k] = len(m.contacts)
        m.contacts.append(nc)
        m.snapped.append((c.name, nc.name))
    return m


def context_menu_items(pad_label: str, contacts: Sequence[Contact]):
    """Right-click menu of a footprint pad: ``[(action_id, label)]``.

    A pad that is not a contact yet: add as source / sink. A pad that already is a contact: remove it, lock or
    unlock it, and switch it between source and sink."""
    c = next((c for c in contacts if c.name == pad_label), None)
    if c is None:
        return [("add_source", f"Add {pad_label} as source"), ("add_sink", f"Add {pad_label} as sink")]
    items = [("remove", f"Remove {pad_label}")]
    items.append(("unlock" if getattr(c, "locked", False) else "lock",
                  f"Unlock {pad_label}" if getattr(c, "locked", False) else f"Lock {pad_label}"))
    if c.current >= 0:
        items.append(("to_sink", f"Switch {pad_label} to sink"))
    if c.current <= 0:
        items.append(("to_source", f"Switch {pad_label} to source"))
    return items


def switch_sign(c: Contact, to_source: bool) -> None:
    """Make a contact a source (+|I|) or sink (-|I|); a zero current becomes +-1 A."""
    mag = abs(c.current) or 1.0
    c.current = mag if to_source else -mag


def list_menu_items(contacts: Sequence[Contact], idx: Sequence[int]):
    """Right-click menu of the contact list for the selected rows ``idx``: ``[(action_id, label)]``."""
    sel = [contacts[i] for i in idx if 0 <= i < len(contacts)]
    if not sel:
        return []
    what = sel[0].name if len(sel) == 1 else f"{len(sel)} contacts"
    items = [("remove", f"Remove {what}")]
    if all(c.current >= 0 for c in sel):
        items.append(("flip", f"Flip {what} to sink"))
    elif all(c.current <= 0 for c in sel):
        items.append(("flip", f"Flip {what} to source"))
    else:
        items.append(("flip", f"Flip {what} (source ↔ sink)"))
    locked = all(getattr(c, "locked", False) for c in sel)
    items.append(("unlock" if locked else "lock", f"{'Unlock' if locked else 'Lock'} {what}"))
    return items


def apply_contact_action(contacts: List[Contact], idx: Sequence[int], action: str) -> List[Contact]:
    """Apply remove / flip / lock / unlock to the contacts at ``idx`` in place; returns the contacts list.
    Pure list logic shared by the map's pad menu and the contact list's menu (undo and Balance are the caller's)."""
    idx = sorted({i for i in idx if 0 <= i < len(contacts)})
    if action == "remove":
        for i in reversed(idx):
            del contacts[i]
        return contacts
    for i in idx:
        c = contacts[i]
        if action == "flip":
            c.current = -(c.current or 1.0)
        elif action in ("to_source", "to_sink"):
            switch_sign(c, action == "to_source")
        elif action == "lock":
            c.locked = True
        elif action == "unlock":
            c.locked = False
    return contacts
