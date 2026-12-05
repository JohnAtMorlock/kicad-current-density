"""Via definitions kept in the KiCad project: netclass via sizes and the Board Setup pre-defined via sizes.

KiCad stores these in the ``.kicad_pro`` JSON next to the board (``net_settings.classes[]`` and
``board.design_settings.via_dimensions``).  They are used for reporting (which vias deviate from the netclass or from the
pre-defined sizes); the solver itself always uses each via's own drill, pad diameter, type and layer span read from the
board.  KiCad does **not** store via plating thickness anywhere (only ``copper_finish`` and ``edge_plating`` flags), so
plating stays a manual setting that every output labels as "assumed" until the user changes it.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional


def read_via_defs(pcb_path: str) -> Optional[Dict[str, object]]:
    if not pcb_path:
        return None
    pro = os.path.splitext(pcb_path)[0] + ".kicad_pro"
    try:
        with open(pro, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    classes = []
    for c in (d.get("net_settings", {}) or {}).get("classes", []) or []:
        classes.append({"name": c.get("name", ""), "via_diameter": c.get("via_diameter"), "via_drill": c.get("via_drill"),
                        "microvia_diameter": c.get("microvia_diameter"), "microvia_drill": c.get("microvia_drill")})
    dims = []
    for v in ((d.get("board", {}) or {}).get("design_settings", {}) or {}).get("via_dimensions", []) or []:
        if isinstance(v, dict) and v.get("diameter"):
            dims.append({"diameter": v.get("diameter"), "drill": v.get("drill")})
    return {"netclasses": classes, "predefined": dims, "file": os.path.basename(pro)}


def describe(defs: Optional[Dict[str, object]], vias) -> List[str]:
    """Text lines: board via definitions and how many solved vias match them. `vias` are ViaResult-like objects."""
    if not defs:
        return ["Via definitions (netclass / Board Setup): no .kicad_pro found next to the board"]
    out = [f"Via definitions from {defs['file']}:"]
    for c in defs["netclasses"]:
        out.append(f"  netclass '{c['name']}': via {c['via_diameter']}/{c['via_drill']} mm (pad/drill), "
                   f"microvia {c['microvia_diameter']}/{c['microvia_drill']} mm")
    pre = ", ".join(f"{p['diameter']}/{p['drill']}" for p in defs["predefined"]) or "none"
    out.append(f"  Board Setup pre-defined via sizes (pad/drill, mm): {pre}")
    known = {(round(float(c["via_diameter"]), 3), round(float(c["via_drill"]), 3)) for c in defs["netclasses"]
             if c.get("via_diameter") and c.get("via_drill")}
    known |= {(round(float(p["diameter"]), 3), round(float(p["drill"]), 3)) for p in defs["predefined"] if p.get("drill")}
    real = [v for v in vias if getattr(v, "kind", "") != "pth"]
    off = [v for v in real if (round(v.pad_diameter, 3), round(v.drill, 3)) not in known]
    out.append(f"  {len(real) - len(off)} of {len(real)} solved vias use a netclass or pre-defined size; "
               f"{len(off)} use a custom size (the solver uses each via's own size either way)")
    return out
