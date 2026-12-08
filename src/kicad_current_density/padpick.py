"""Pick footprint pads as current sources or sinks (no GUI imports, so it is unit-testable).

A pad contact uses the pad's real copper: its flashed polygon on every copper layer it has copper on.
SMD pads therefore sit on their own layer only; through-hole pads carry their ring on every layer they are
flashed on and reach the other layers through the plated barrel (the solver's via model, built from the
pad's drill and layers).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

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
