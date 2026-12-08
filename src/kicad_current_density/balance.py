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
            return f"Sources {self.sources:.4g} A · Sinks −{self.sinks:.4g} A ✓ balanced"
        return (f"Sources {self.sources:.4g} A · Sinks −{self.sinks:.4g} A ✗ unbalanced by "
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


def balance_side(contacts: List, target_total: float, side: str, mode: str = "equal", floating=None):
    """Set the currents of one side so that side's total equals ``target_total`` (a positive magnitude, A).

    ``side`` is "sources" (positive currents) or "sinks" (negative currents). Locked contacts on that side keep
    their value; the unlocked ones share the remainder according to ``mode`` (equal / area / floating = one
    contact takes the remainder). Works on copies first: if the side is empty, everything on it is locked, or the
    locked contacts already exceed the target, nothing is changed. Returns ``(ok, message)``.
    """
    if side not in ("sources", "sinks"):
        raise ValueError("side must be 'sources' or 'sinks'")
    if mode not in MODES:
        raise ValueError(f"unknown balance mode {mode}")
    sign = 1.0 if side == "sources" else -1.0
    name = "sources" if side == "sources" else "sinks"
    group = [c for c in contacts if (c.current > 0 if side == "sources" else c.current < 0)]
    target = float(target_total)
    if not group:
        return False, f"No {name} to adjust"
    if target <= 0:
        return False, f"The other side carries 0 A, so the {name} cannot be balanced to it"
    locked = sum(abs(c.current) for c in group if is_locked(c))
    free = [c for c in group if not is_locked(c)]
    if not free:
        return False, f"All {name} are locked (at {locked:.4g} A); nothing changed"
    rest = target - locked
    if rest <= 1e-12 * max(target, 1.0):
        return False, (f"Locked {name} already carry {locked:.4g} A, not less than the target {target:.4g} A; "
                       "nothing changed")
    new = {}
    if mode == "floating":
        fl = next((c for c in free if c is floating), None)
        if fl is None and len(free) == 1:
            fl = free[0]
        if fl is None:
            return False, f"Select the floating contact among the {name} in the list, or pick another split mode"
        others = sum(abs(c.current) for c in group if c is not fl and not is_locked(c))
        rem = rest - others
        if rem <= 0:
            return False, f"The other {name} already take {others:.4g} A; the floating contact cannot take a negative remainder"
        new[id(fl)] = sign * rem
    else:
        if mode == "area":
            w = [contact_area(c) for c in free]
        else:
            w = [1.0] * len(free)
        tot = sum(w)
        if tot <= 0:
            w = [1.0] * len(free); tot = float(len(free))
        for c, wi in zip(free, w):
            new[id(c)] = sign * rest * wi / tot
    for c in free:
        if id(c) in new:
            c.current = new[id(c)]
    return True, f"{name.capitalize()} set to {target:.4g} A ({len(free)} adjusted, {len(group) - len(free)} locked)"


# ---------------------------------------------------------------- one-row "Balance" model used by the viewer
FOLLOW = ["off", "sinks", "sources"]
FOLLOW_LABELS = ["Off", "Sinks follow sources", "Sources follow sinks"]
SPLITS = ["equal", "area", "remainder"]
SPLIT_LABELS = ["Equal", "By pad area", "Remainder"]
_SPLIT_TO_MODE = {"equal": "equal", "area": "area", "remainder": "floating"}


def split_to_mode(split: str) -> str:
    """Split choice -> the ``mode`` understood by :func:`balance_side` (remainder = one contact takes what is left)."""
    return _SPLIT_TO_MODE.get(split, "equal")


def apply_follow(contacts: List, follow: str, split: str = "equal", floating=None):
    """Live balancing: with ``follow`` = "sinks" the sinks are set to carry the sources' total, with "sources" the
    sources carry the sinks' total, "off" does nothing. Locked contacts keep their value and the rest share the
    remainder according to ``split`` (equal / area / remainder). In "remainder" split, ``floating`` (if it is an
    unlocked contact on the following side) takes what is left, otherwise the last unlocked one does.

    Returns ``(ok, message)``; on failure nothing is changed. A side with no contacts yet is not an error."""
    if follow not in FOLLOW:
        raise ValueError(f"unknown follow mode {follow}")
    if follow == "off":
        return True, ""
    side = follow
    other_pos = side == "sinks"
    other = [abs(c.current) for c in contacts if (c.current > 0 if other_pos else c.current < 0)]
    group = [c for c in contacts if (c.current < 0 if side == "sinks" else c.current > 0)]
    if not group:
        return True, ""
    if not other:
        return False, f"No {'source' if other_pos else 'sink'} current yet, so the {side} have nothing to follow"
    fl = floating
    if split == "remainder":
        free = [c for c in group if not is_locked(c)]
        if free and not any(c is floating for c in free):
            fl = free[-1]
    return balance_side(contacts, sum(other), side, split_to_mode(split), fl)
