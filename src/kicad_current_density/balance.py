"""Automatic current balancing between sources and sinks (no GUI imports).

Rules (all currents in A, signs as stored on the contacts: sources +, sinks -):
- The total current to move is the *Total current* the user set, or, if none is set, the sum of the source currents.
  With a total set, the unlocked sources are scaled (or split if they are zero) so that the sources add up to it.
- Unlocked sinks share the part of that total that the locked sinks do not already take:
    equal      every unlocked sink gets the same share
    area       shares proportional to the contact area (pad copper, or the circle for a clicked contact)
    floating   the one floating sink takes what is left after every other sink
- Locked contacts (manual override) never change.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence

import numpy as np

MODES = ["equal", "area", "floating"]
MODE_LABELS = ["Split equally", "Split by pad area", "One floating sink (remainder)"]


def _ring_area(r) -> float:
    a = np.asarray(r, float)
    x, y = a[:, 0], a[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def contact_area(c) -> float:
    """Copper area of a contact [mm²]: pad polygons (outer ring minus holes) on the layers it touches, else the
    circle of its diameter."""
    a = 0.0
    for ln in c.layers:
        for poly in c.polys.get(ln, []):
            a += _ring_area(poly[0]) - sum(_ring_area(h) for h in poly[1:])
    if a <= 0:
        a = math.pi * (c.diameter / 2) ** 2
    return a


def is_locked(c) -> bool:
    return bool(getattr(c, "locked", False))


@dataclass
class BalanceState:
    sources: float          # sum of source currents [A]
    sinks: float            # sum of sink magnitudes [A]
    target: float           # total the circuit should carry [A]
    zero: int = 0           # contacts with current 0 (neither source nor sink)

    @property
    def imbalance(self) -> float:
        return self.sources - self.sinks

    @property
    def ok(self) -> bool:
        return self.sources > 0 and self.sinks > 0 and abs(self.imbalance) <= 1e-9 * max(self.sources, self.sinks)

    def text(self) -> str:
        if self.sources <= 0 and self.sinks <= 0:
            return "No contacts yet"
        if self.ok:
            return f"Sources {self.sources:.4g} A, sinks {self.sinks:.4g} A ✓ balanced"
        return (f"Sources {self.sources:.4g} A, sinks {self.sinks:.4g} A ✗ unbalanced by "
                f"{abs(self.imbalance):.4g} A ({'sources' if self.imbalance > 0 else 'sinks'} larger)")


def balance_state(contacts: Sequence, total: Optional[float] = None) -> BalanceState:
    s = sum(c.current for c in contacts if c.current > 0)
    k = -sum(c.current for c in contacts if c.current < 0)
    tgt = float(total) if total and total > 0 else s
    return BalanceState(s, k, tgt, sum(1 for c in contacts if c.current == 0))


def balance(contacts: List, mode: str = "equal", total: Optional[float] = None,
            floating=None) -> List[str]:
    """Balance in place. `floating` is the contact that takes the remainder in floating mode. Returns notes
    (problems or what was changed)."""
    notes: List[str] = []
    src = [c for c in contacts if c.current > 0]
    snk = [c for c in contacts if c.current < 0]
    if mode not in MODES:
        raise ValueError(f"unknown balance mode {mode}")
    # ---- sources vs total
    target = float(total) if total and total > 0 else sum(c.current for c in src)
    if total and total > 0 and src:
        locked = sum(c.current for c in src if is_locked(c))
        free = [c for c in src if not is_locked(c)]
        if not free:
            if abs(locked - total) > 1e-9 * total:
                notes.append(f"all sources are locked at {locked:.4g} A but the total is {total:g} A")
        elif locked >= total - 1e-12 and abs(locked - total) > 1e-9 * total:
            notes.append(f"locked sources already carry {locked:.4g} A, more than the total {total:g} A")
        else:
            rest = total - locked
            _split(free, rest, "prop" if all(c.current > 0 for c in free) else "equal")
    if not snk:
        notes.append("no sink to balance")
        return notes
    if target <= 0:
        notes.append("no source current and no total current: set one of them")
        return notes
    # ---- sinks
    locked_k = -sum(c.current for c in snk if is_locked(c))
    free = [c for c in snk if not is_locked(c)]
    if mode == "floating":
        fl = floating if floating in free else (free[0] if len(free) == 1 else None)
        if fl is None:
            notes.append("choose the floating sink (select it in the contact list) – the unlocked sinks were split equally")
            mode = "equal"
        else:
            others = -sum(c.current for c in snk if c is not fl)
            rem = target - others
            if rem <= 0:
                notes.append(f"the other sinks already take {others:.4g} A, not less than the total {target:g} A; "
                             "the floating sink cannot take a negative remainder")
                return notes
            fl.current = -rem
            return notes
    if not free:
        if abs(locked_k - target) > 1e-9 * target:
            notes.append(f"all sinks are locked at {locked_k:.4g} A but the sources give {target:.4g} A")
        return notes
    rest = target - locked_k
    if rest <= 0:
        notes.append(f"locked sinks already take {locked_k:.4g} A, not less than the sources' {target:.4g} A")
        return notes
    _split(free, rest, mode)
    return notes


def _split(items: List, amount: float, mode: str) -> None:
    sign = 1.0 if (not items or items[0].current >= 0) else -1.0
    if mode == "prop":
        w = [abs(c.current) for c in items]
    elif mode == "area":
        w = [contact_area(c) for c in items]
    else:
        w = [1.0] * len(items)
    tot = sum(w)
    if tot <= 0:
        w = [1.0] * len(items); tot = float(len(items))
    for c, wi in zip(items, w):
        c.current = sign * amount * wi / tot
