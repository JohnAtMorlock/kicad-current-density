"""Helpers to build contacts from pad labels, footprints or coordinates."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from .geometry import BoardSnapshot, Contact


def from_pad(snap: BoardSnapshot, label: str, current: float, name: Optional[str] = None) -> Contact:
    """label 'U1.3' -> contact on that pad's copper (all its copper layers)."""
    ref, _, num = label.partition(".")
    pads = [p for p in snap.pads if p.ref == ref and p.number == num]
    if not pads:
        raise KeyError(f"pad {label} not found on the selected net(s)")
    p = pads[0]
    return Contact(name or label, current, list(p.polys.keys()) or p.layers, p.x, p.y, 1.0, p.polys)


def from_footprint(snap: BoardSnapshot, ref: str, net: str, current: float, name: Optional[str] = None) -> Contact:
    """All pads of footprint `ref` on `net`, tied together (one equipotential terminal)."""
    pads = [p for p in snap.pads if p.ref == ref and p.net == net]
    if not pads:
        raise KeyError(f"footprint {ref} has no pads on net {net}")
    polys: Dict[str, list] = {}
    for p in pads:
        for ln, pl in p.polys.items():
            polys.setdefault(ln, []).extend(pl)
    order = snap.layer_names()
    layers = sorted(polys.keys(), key=order.index)
    x = sum(p.x for p in pads) / len(pads); y = sum(p.y for p in pads) / len(pads)
    return Contact(name or f"{ref}:{net}", current, layers, x, y, 1.0, polys)


def circle(x: float, y: float, layer: str, current: float, diameter: float = 1.0, name: Optional[str] = None,
           mode: str = "equipotential") -> Contact:
    return Contact(name or f"{'src' if current > 0 else 'snk'}@{x:.2f},{y:.2f}", current, [layer], x, y, diameter,
                   mode=mode)


_SPEC = re.compile(r"^(?P<what>[^:=]+)[:=](?P<cur>[+-]?[0-9.eE+-]+)$")


def parse_spec(snap: BoardSnapshot, spec: str, net: str) -> Contact:
    """CLI contact spec:
       U1.3=+5          pad U1 pin 3 sources 5 A
       J1=-5            all pads of J1 on the net sink 5 A
       @12.5,30,F.Cu,1.5=+2   circle at (12.5, 30) mm on F.Cu, 1.5 mm diameter
    """
    m = _SPEC.match(spec.strip())
    if not m:
        raise ValueError(f"bad contact spec '{spec}'")
    what, cur = m.group("what"), float(m.group("cur"))
    if what.startswith("@"):
        parts = what[1:].split(",")
        x, y = float(parts[0]), float(parts[1])
        layer = parts[2] if len(parts) > 2 else snap.layers[0].name
        d = float(parts[3]) if len(parts) > 3 else 1.0
        return circle(x, y, layer, cur, d)
    if "." in what:
        return from_pad(snap, what, cur)
    return from_footprint(snap, what, net, cur)


def match_totals(contacts: List[Contact], keep: str = "sources") -> List[Contact]:
    """Scale sinks (keep='sources') or sources (keep='sinks') so totals balance."""
    s = sum(c.current for c in contacts if c.current > 0)
    k = -sum(c.current for c in contacts if c.current < 0)
    if s <= 0 or k <= 0:
        return contacts
    for c in contacts:
        if keep == "sources" and c.current < 0:
            c.current *= s / k
        elif keep == "sinks" and c.current > 0:
            c.current *= k / s
    return contacts
