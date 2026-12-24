"""Power dissipation: per-layer I²R table, per-via / per-barrel dissipation, total check against I·ΔV.

The solver stores the power density p_wmm2 [W/mm²] of every grid cell of every layer and the barrel power of
every via (ViaResult.power). Summing them gives the layer and via powers. The total dissipated power is also
Σ I·V over the contacts, which for one source and one sink equals I·ΔV.
"""
from __future__ import annotations

from typing import Dict, List

import numpy as np


def layer_power_w(result, layer: str) -> float:
    p = result.p_wmm2[layer]
    return float(np.nansum(p)) * result.grid.h ** 2


def power_table(result) -> Dict:
    """{'layers': [{layer, thickness_um, power_w, share}], 'vias': {...}, 'total_w', 'iv_w', 'rel_err'}."""
    h2 = result.grid.h ** 2
    rows = []
    for ln in result.layers:
        pw = float(np.nansum(result.p_wmm2[ln])) * h2
        rows.append({"layer": ln, "thickness_um": result.thickness_mm.get(ln, float("nan")) * 1e3, "power_w": pw})
    vias = list(result.vias)
    via_p = float(sum(v.power for v in vias))
    planes = sum(r["power_w"] for r in rows)
    total = float(result.totals.get("power_w", planes + via_p))
    links = total - planes - via_p
    floor = 1e-9 * max(total, 1e-30)      # numerical noise on layers the current does not reach
    rows = [r for r in rows if r["power_w"] > floor]
    for r in rows:
        r["share"] = r["power_w"] / total if total else float("nan")
    iv = float(result.totals["current_a"] * result.totals["delta_v"])
    return {
        "layers": rows,
        "planes_w": planes,
        "vias_w": via_p,
        "n_vias": len(vias),
        "links_w": links,
        "total_w": total,
        "iv_w": iv,
        "rel_err": abs(total - iv) / iv if iv else float("nan"),
        "current_a": float(result.totals["current_a"]),
        "delta_v_v": float(result.totals["delta_v"]),
    }


VIA_BARREL_NOTE = ("fill = filled (solid copper, area π/4·drill²) or plated (barrel annulus π·t·(drill − t)); "
                   "A = barrel copper cross-section [mm²]; J = barrel current density I/A [A/mm²]; "
                   "ΔT = estimated barrel rise above ambient [°C], equivalent 1 oz external-trace IPC-2152 "
                   "(Brooks & Adam) chart estimate, not a thermal simulation")


def via_rows(result, limit: int = 0) -> List[Dict]:
    """Per via / plated barrel: current, barrel resistance and dissipation, largest dissipation first."""
    out = []
    for v in sorted(result.vias, key=lambda v: -v.power):
        if v.power <= 0 and v.current <= 1e-9:
            continue
        out.append({"x": v.x, "y": v.y, "kind": v.kind, "ref": v.ref, "drill_mm": v.drill,
                    "layers": f"{v.layers[0]}–{v.layers[-1]}" if v.layers else "",
                    "current_a": v.current, "r_mohm": v.resistance * 1e3, "power_mw": v.power * 1e3,
                    "filled": bool(getattr(v, "filled", False)),
                    "barrel_area_mm2": float(getattr(v, "barrel_area_mm2", 0.0)),
                    "j_barrel_amm2": float(getattr(v, "j_barrel_amm2", 0.0)),
                    "dt_c": float(getattr(v, "dt_c", 0.0))})
    return out[:limit] if limit else out


def power_report_text(result, max_vias: int = 25) -> str:
    t = power_table(result)
    L = ["Power dissipation (I²R)",
         f"{'Layer':<10}{'Cu µm':>8}{'P mW':>12}{'share':>9}"]
    for r in t["layers"]:
        L.append(f"{r['layer']:<10}{r['thickness_um']:>8.3g}{r['power_w'] * 1e3:>12.4g}{r['share'] * 100:>8.1f}%")
    L.append(f"{'Copper layers':<10}{'':>8}{t['planes_w'] * 1e3:>12.4g}")
    L.append(f"{'Vias/barrels':<10}{'':>8}{t['vias_w'] * 1e3:>12.4g}   ({t['n_vias']} via(s) / plated hole(s))")
    if abs(t["links_w"]) > 1e-6 * max(t["total_w"], 1e-30):
        L.append(f"{'Links':<10}{'':>8}{t['links_w'] * 1e3:>12.4g}   (via-to-plane and contact links)")
    L.append(f"{'Total':<10}{'':>8}{t['total_w'] * 1e3:>12.4g}")
    L.append(f"Check I·ΔV = {t['current_a']:.4g} A × {t['delta_v_v'] * 1e3:.4g} mV = {t['iv_w'] * 1e3:.4g} mW"
             f"   (difference {t['rel_err'] * 100:.3g} %)")
    vr = via_rows(result, max_vias)
    if vr:
        L.append("")
        L.append(f"Per via / barrel dissipation (top {len(vr)} by power):")
        L.append(f"  {'x,y mm':<16}{'kind':<8}{'ref':<9}{'layers':<16}{'I A':>8}{'R mΩ':>9}{'P mW':>10}"
                 f"{'fill':>8}{'A mm²':>10}{'J A/mm²':>10}{'ΔT °C':>8}")
        for v in vr:
            L.append(f"  {v['x']:7.2f},{v['y']:<8.2f}{v['kind']:<8}{v['ref']:<9}{v['layers']:<16}"
                     f"{v['current_a']:>8.3g}{v['r_mohm']:>9.3g}{v['power_mw']:>10.3g}"
                     f"{('filled' if v['filled'] else 'plated'):>8}{v['barrel_area_mm2']:>10.3g}"
                     f"{v['j_barrel_amm2']:>10.3g}{v['dt_c']:>8.3g}")
        L.append("  " + VIA_BARREL_NOTE)
    return "\n".join(L)
