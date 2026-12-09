"""Enter-to-commit for numeric entry fields: parsing, range validation and the tab order (no wx imports).

The user clicks a field, types a value and presses Enter: the value is committed and the focus moves to the next
field of the panel flow. Bad input is never committed: the typed text stays and the field is flagged.
"""
from __future__ import annotations

import math
import re
from typing import Callable, Dict, List, Optional, Sequence, Tuple

# Tab order of the viewer's numeric entry fields, top to bottom in the panel flow.
FIELD_ORDER: List[str] = [
    "oz", "um",              # 2 Copper & material: default copper (oz and µm are linked)
    "temp", "plating", "j_disc",
    "c_cur", "c_dia",        # 3 Selected contact
    "target_dt",             # 8 Export
]

_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def parse_number(text: str) -> Tuple[Optional[float], str]:
    """Parse a typed number. Returns ``(value, "")`` or ``(None, reason)``. Accepts a leading ``+``/``-``, a decimal
    point or comma (``1,5``), and exponent notation. Rejects empty text, letters, units and non-finite values."""
    t = (text or "").strip().replace("\u2212", "-")
    if not t:
        return None, "empty"
    if "," in t and "." not in t and t.count(",") == 1:
        t = t.replace(",", ".")
    if not _NUM.match(t):
        return None, "not a number"
    v = float(t)
    if not math.isfinite(v):
        return None, "not a finite number"
    return v, ""


def validate_number(text: str, lo: Optional[float] = None, hi: Optional[float] = None,
                    label: str = "Value") -> Tuple[Optional[float], str]:
    """``(value, "")`` if ``text`` is a number within ``[lo, hi]``, else ``(None, message for the status line)``."""
    v, why = parse_number(text)
    if v is None:
        shown = (text or "").strip()
        return None, f"{label}: '{shown}' is {why}" if shown else f"{label}: enter a number"
    if lo is not None and v < lo or hi is not None and v > hi:
        rng = (f"{lo:g} to {hi:g}" if lo is not None and hi is not None else
               f"at least {lo:g}" if lo is not None else f"at most {hi:g}")
        return None, f"{label}: {v:g} is out of range ({rng})"
    return v, ""


def next_field(order: Sequence[str], current: str, available: Optional[Callable[[str], bool]] = None,
               backwards: bool = False) -> Optional[str]:
    """The field after (or before) ``current`` in ``order``, skipping fields for which ``available`` is False.
    Wraps around; None if nothing else is available."""
    if current not in order:
        return None
    n = len(order)
    step = -1 if backwards else 1
    i = order.index(current)
    for k in range(1, n):
        cand = order[(i + step * k) % n]
        if available is None or available(cand):
            return cand
    return None
