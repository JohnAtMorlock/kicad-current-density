"""Draw result annotations back into KiCad (SWIG): IR-drop isolines, high-|J| regions,
hotspot and via-current markers on a User layer, grouped as 'KCD_overlay' so they can be removed.

KiCad 9.0's SWIG bindings do not wrap REFERENCE_IMAGE, so the colour heat map stays in the
viewer window; the board overlay uses vector graphics instead.
"""
from __future__ import annotations

import math
from typing import List

import numpy as np
import pcbnew

from . import physics

GROUP_NAME = "KCD_overlay"


def _v(x_mm, y_mm):
    return pcbnew.VECTOR2I(int(round(x_mm * 1e6)), int(round(y_mm * 1e6)))


def _layer_id(board, name_or_id):
    if isinstance(name_or_id, int):
        return name_or_id
    lid = board.GetLayerID(name_or_id)
    return lid if lid >= 0 else pcbnew.User_9


def remove_overlay(board) -> int:
    n = 0
    for g in list(board.Groups()):
        if g.GetName() == GROUP_NAME:
            for it in list(g.GetItems()):
                board.Remove(it); n += 1
            board.Remove(g)
    pcbnew.Refresh()
    return n


def _nice_levels(lo, hi, n=8):
    if hi <= lo:
        return []
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=raw)
    first = math.ceil(lo / step) * step
    lv = []
    v = first
    while v < hi - 1e-12:
        if v > lo + 1e-12:
            lv.append(round(v, 10))
        v += step
    return lv


POWER_GROUP_NAME = "KCD_power_overlay"


def add_power_overlay(board, result, layer: str, user_layer="User.8", width_mm=0.06, text_mm=0.8,
                      n_levels=6, max_vias=25) -> str:
    """Power density map [W/mm²] of `layer` as labelled iso-lines, plus the per-via dissipation and the layer /
    total power table as text, all on `user_layer` in one group (KCD_power_overlay). Returns a description."""
    import matplotlib
    matplotlib.use("Agg") if not matplotlib.get_backend() else None
    from matplotlib.figure import Figure
    from . import power
    remove_power_overlay(board)
    lid = _layer_id(board, user_layer)
    ls = board.GetEnabledLayers()
    if not ls.Contains(lid):
        ls.AddLayer(lid)
        board.SetEnabledLayers(ls)
    grp = pcbnew.PCB_GROUP(board)
    grp.SetName(POWER_GROUP_NAME)
    board.Add(grp)
    items = []
    w = int(width_mm * 1e6)

    def add(it):
        board.Add(it); grp.AddItem(it); items.append(it)

    def text(x, y, s_, size=text_mm):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s_); t.SetLayer(lid); t.SetPosition(_v(x, y))
        t.SetTextSize(pcbnew.VECTOR2I(int(size * 1e6), int(size * 1e6)))
        t.SetTextThickness(int(size * 0.12 * 1e6))
        add(t)

    g = result.grid
    xs, ys = g.centers()
    P = result.p_wmm2[layer]
    n_lines = 0
    fin = P[np.isfinite(P)]
    if fin.size and fin.max() > 0:
        # levels spread over decades-free linear range, skipping the zero level
        lv = _nice_levels(0.0, float(fin.max()), n_levels + 1)
        lv = [v for v in lv if v > 0]
        if lv:
            ax = Figure().add_subplot(111)
            cs = ax.contour(xs, ys, np.where(np.isfinite(P), P, np.nan), levels=lv)
            for level, segs in zip(cs.levels, cs.allsegs):
                for seg in segs:
                    if len(seg) < 2:
                        continue
                    keep = [seg[0]]
                    for p in seg[1:]:
                        if math.hypot(p[0] - keep[-1][0], p[1] - keep[-1][1]) >= 2 * g.h:
                            keep.append(p)
                    for a, b in zip(keep[:-1], keep[1:]):
                        s_ = pcbnew.PCB_SHAPE(board); s_.SetShape(pcbnew.SHAPE_T_SEGMENT)
                        s_.SetStart(_v(*a)); s_.SetEnd(_v(*b)); s_.SetLayer(lid); s_.SetWidth(w)
                        add(s_); n_lines += 1
                    if len(keep) > 6:
                        m = keep[len(keep) // 2]
                        text(m[0], m[1], f"{level * 1e3:.3g} mW/mm²", text_mm * 0.8)
    n_v = 0
    for v in [v for v in power.via_rows(result) if layer in (v["layers"].split("–"))][:max_vias]:
        text(v["x"] + 1.2, v["y"] - 0.9, f"{v['power_mw']:.3g} mW", text_mm * 0.75); n_v += 1
    t = power.power_table(result)
    lines = [f"KCD power {layer}: " + "  ".join(f"{r['layer']} {r['power_w'] * 1e3:.3g} mW" for r in t["layers"]),
             f"vias {t['vias_w'] * 1e3:.3g} mW   total {t['total_w'] * 1e3:.4g} mW   "
             f"I·dV {t['iv_w'] * 1e3:.4g} mW"]
    x0 = g.x0 + 1; y0 = g.y0 - 1.5
    for k, ln in enumerate(lines):
        text(x0 + 25, y0 - k * text_mm * 1.6, ln, text_mm)
    pcbnew.Refresh()
    return (f"Power overlay on {board.GetLayerName(lid)}: {n_lines} power-density iso-line segments, "
            f"{n_v} via label(s), {len(items)} items (group {POWER_GROUP_NAME})")


def remove_power_overlay(board) -> int:
    n = 0
    for g in list(board.Groups()):
        if g.GetName() == POWER_GROUP_NAME:
            for it in list(g.GetItems()):
                board.Remove(it); n += 1
            board.Remove(g)
    pcbnew.Refresh()
    return n


def add_overlay(board, result, layer: str, user_layer="User.9", width_mm=0.08, text_mm=0.8, max_hotspots=6,
                max_vias=8) -> str:
    """Add the overlay. Returns a short description."""
    import matplotlib
    matplotlib.use("Agg") if not matplotlib.get_backend() else None
    from matplotlib.figure import Figure
    remove_overlay(board)
    lid = _layer_id(board, user_layer)
    ls = board.GetEnabledLayers()
    if not ls.Contains(lid):
        ls.AddLayer(lid)
        board.SetEnabledLayers(ls)
    grp = pcbnew.PCB_GROUP(board)
    grp.SetName(GROUP_NAME)
    board.Add(grp)
    items: List = []
    w = int(width_mm * 1e6)

    def add(it):
        board.Add(it); grp.AddItem(it); items.append(it)

    def text(x, y, s, size=text_mm):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s); t.SetLayer(lid); t.SetPosition(_v(x, y))
        t.SetTextSize(pcbnew.VECTOR2I(int(size * 1e6), int(size * 1e6)))
        t.SetTextThickness(int(size * 0.12 * 1e6))
        add(t)

    g = result.grid
    xs, ys = g.centers()
    drop = result.drop_mv(layer)
    fig = Figure()
    ax = fig.add_subplot(111)
    n_lines = 0
    fin = drop[np.isfinite(drop)]
    if fin.size:
        lv = _nice_levels(float(fin.min()), float(fin.max()), 8)
        if lv:
            filled = np.where(np.isfinite(drop), drop, np.nan)
            cs = ax.contour(xs, ys, filled, levels=lv)
            for level, segs in zip(cs.levels, cs.allsegs):
                for seg in segs:
                    if len(seg) < 2:
                        continue
                    # decimate to ~2 cells
                    keep = [seg[0]]
                    for p in seg[1:]:
                        if math.hypot(p[0] - keep[-1][0], p[1] - keep[-1][1]) >= 2 * g.h:
                            keep.append(p)
                    if len(keep) < 2:
                        continue
                    for a, b in zip(keep[:-1], keep[1:]):
                        s = pcbnew.PCB_SHAPE(board); s.SetShape(pcbnew.SHAPE_T_SEGMENT)
                        s.SetStart(_v(*a)); s.SetEnd(_v(*b)); s.SetLayer(lid); s.SetWidth(w)
                        add(s); n_lines += 1
                    if len(keep) > 6:
                        m = keep[len(keep) // 2]
                        text(m[0], m[1], f"{level:g} mV", text_mm * 0.8)
    # high current density regions (>= caution threshold) as filled polygons
    J = result.j_amm2[layer]
    n_poly = 0
    if np.isfinite(J).any() and np.nanmax(J) >= physics.J_CAUTION_A_MM2:
        cf = ax.contourf(xs, ys, np.nan_to_num(J, nan=0.0), levels=[physics.J_CAUTION_A_MM2, 1e12])
        for segs in cf.allsegs:
            for seg in segs:
                if len(seg) < 3:
                    continue
                s = pcbnew.PCB_SHAPE(board); s.SetShape(pcbnew.SHAPE_T_POLY)
                s.SetPolyPoints([_v(x, y) for x, y in seg])
                s.SetFilled(False); s.SetLayer(lid); s.SetWidth(int(w * 1.5))
                add(s); n_poly += 1
    for k, hs in enumerate([h for h in result.hotspots if h["layer"] == layer][:max_hotspots]):
        c = pcbnew.PCB_SHAPE(board); c.SetShape(pcbnew.SHAPE_T_CIRCLE)
        c.SetCenter(_v(hs["x"], hs["y"])); c.SetEnd(_v(hs["x"] + 0.6, hs["y"])); c.SetLayer(lid); c.SetWidth(w)
        add(c)
        text(hs["x"] + 1.6, hs["y"] - 0.8, f"J{k + 1} {hs['j_amm2']:.3g} A/mm²")
    for v in [v for v in result.vias if layer in v.layers][:max_vias]:
        if v.current < 1e-3:
            break
        text(v.x + 1.2, v.y + 0.9, f"{v.current:.2g} A", text_mm * 0.75)
    t = result.totals
    x0 = g.x0 + 1; y0 = g.y0 - 1.5
    text(x0 + 25, y0, f"KCD {layer}: I={t['current_a']:.3g} A  dV={t['delta_v'] * 1e3:.3g} mV  "
                     f"R={t['r_eff_ohm'] * 1e3:.3g} mOhm  Jpk={t['j_peak_amm2']:.3g} A/mm2", text_mm)
    pcbnew.Refresh()
    return (f"Overlay on {board.GetLayerName(lid)}: {n_lines} isoline segments, {n_poly} |J|≥"
            f"{physics.J_CAUTION_A_MM2:g} A/mm² outlines, {len(items)} items (group {GROUP_NAME})")
