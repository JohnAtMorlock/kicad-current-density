"""Figures and data exports (no wx dependency; uses matplotlib Agg when headless)."""
from __future__ import annotations

import csv
import datetime as _dt
import json
import math
from typing import Dict, List, Optional, Sequence

import numpy as np
from matplotlib.collections import EllipseCollection
from dataclasses import dataclass

from . import physics, __version__

QUANTITIES = {
    "drop": ("Voltage drop", "mV"),
    "j": ("|J| current density", "A/mm²"),
    "k": ("Current per width", "A/mm"),
    "p": ("Power density", "W/cm²"),
    "pmm": ("Power density", "W/mm²"),
    "copper": ("Copper coverage", ""),
}
PALETTES = ["Red-hot / blue-cold", "White-hot", "Black-hot", "Monochrome red", "Viridis (print-safe)"]

@dataclass(frozen=True)
class ViewState:
    """What the user sees in the viewer, shared by the viewer and every exporter (what you see is what you get).

    ``q`` map type, ``layer`` displayed layer, ``log`` linear (False) or logarithmic scale, ``palette`` one of
    :data:`PALETTES`, ``arrows`` / ``vias`` / ``ghost`` the overlay toggles. ``print_light`` is the *Light print
    style* option: it changes only the background, text and grid colours (``theme``); it never changes the palette,
    the scale, the map type or the layer."""
    q: str = "j"
    layer: Optional[str] = None
    log: bool = False
    palette: str = PALETTES[0]
    arrows: bool = False
    vias: bool = True
    ghost: bool = True
    print_light: bool = False

    @property
    def theme(self) -> str:
        return "light" if self.print_light else "dark"

    @property
    def scale_name(self) -> str:
        return "log scale" if self.log else "linear scale"

    def describe(self) -> str:
        return f"{QUANTITIES[self.q][0]}, {self.scale_name}, palette {self.palette}"


THEMES = {
    "dark": {"bg": "#1b1d21", "ax": "#23262b", "fg": "#e6e6e6", "grid": "#3a3f47", "ghost": "#4a4f57",
             "src": "#ff5a4f", "snk": "#4fa3ff", "probe": "#ffd84f"},
    "light": {"bg": "#ffffff", "ax": "#ffffff", "fg": "#111111", "grid": "#d0d0d0", "ghost": "#d9d9d9",
              "src": "#c0141b", "snk": "#0b4fa8", "probe": "#222222"},
}


def colormap(name: str, theme: str = "dark"):
    from matplotlib.colors import LinearSegmentedColormap
    import matplotlib
    if name.startswith("Red-hot"):
        return LinearSegmentedColormap.from_list(
            "kcd_rhbc", ["#0a2a8c", "#1f6fd1", "#36b6e0", "#7fd8a0", "#f2e35b", "#f39237", "#d7301f", "#8b0000"])
    if name == "White-hot":
        return LinearSegmentedColormap.from_list("kcd_wh", ["#000000", "#5a5a5a", "#ffffff"])
    if name == "Black-hot":
        return LinearSegmentedColormap.from_list("kcd_bh", ["#ffffff", "#8a8a8a", "#000000"])
    if name == "Monochrome red":      # the same colours in the viewer and in every export (theme only sets the background)
        return LinearSegmentedColormap.from_list("kcd_mr", ["#200000", "#8b0000", "#ff2020", "#ffc0c0"])
    return matplotlib.colormaps["viridis"]


def field(result, layer: str, q: str) -> np.ndarray:
    if q == "drop":
        return result.drop_mv(layer)
    if q == "j":
        return result.j_amm2[layer]
    if q == "k":
        return result.k_amm[layer]
    if q == "p":
        return result.p_wmm2[layer] * 100.0      # W/mm^2 -> W/cm^2
    if q == "pmm":
        return result.p_wmm2[layer]
    if q == "copper":
        c = result.coverage[layer].copy()
        c[c < result.settings.min_coverage] = np.nan
        return c
    raise KeyError(q)


def color_limits(arr: np.ndarray, log: bool, q: str):
    v = arr[np.isfinite(arr)]
    if v.size == 0:
        return 0.0, 1.0
    if log:
        pos = v[v > 0]
        if pos.size == 0:
            return 1e-6, 1.0
        lo = max(float(np.percentile(pos, 1)), float(pos.max()) * 1e-4)
        return lo, float(pos.max())
    lo = 0.0 if q in ("j", "k", "p", "drop") else float(v.min())
    return lo, float(v.max()) if v.max() > lo else lo + 1e-12



def copper_view_limits(grid, coverage, min_coverage: float = 0.02, margin: float = 0.08,
                       min_margin_mm: float = 0.5):
    """Matplotlib (x0, x1, y_bottom, y_top) tight to copper, with a small margin.

    KiCad y grows downward, so y_bottom > y_top, matching Grid.extent. `coverage` is a
    dict of arrays or a single array. Falls back to the full grid if no copper is found.
    """
    if isinstance(coverage, dict):
        mask = None
        for a in coverage.values():
            m = np.asarray(a) >= min_coverage
            mask = m if mask is None else (mask | m)
    else:
        mask = np.asarray(coverage) >= min_coverage
    if mask is None or not mask.any():
        return grid.extent
    rows, cols = np.where(mask)
    h = grid.h
    x0 = grid.x0 + cols.min() * h
    x1 = grid.x0 + (cols.max() + 1) * h
    y0 = grid.y0 + rows.min() * h
    y1 = grid.y0 + (rows.max() + 1) * h
    mx = max((x1 - x0) * margin, min_margin_mm)
    my = max((y1 - y0) * margin, min_margin_mm)
    return (x0 - mx, x1 + mx, y1 + my, y0 - my)


def sync_colorbar(ax, cax):
    """Keep the colour bar the same height as the map after equal-aspect box adjustment."""
    if cax is None or not cax.get_visible():
        return
    ax.apply_aspect()
    p = ax.get_position()
    cp = cax.get_position()
    cax.set_position([cp.x0, p.y0, cp.width, p.height])


def draw_map(ax, result, layer, q="j", log=False, palette=PALETTES[0], theme="dark", contacts=(), probes=(),
             ghost=True, arrows=False, vias=True, cax=None, fig=None, fontsize=8, vlim=None, rulers=True,
             interpolation="nearest", scene=None):
    """Draw one map into `ax` (+ colorbar into cax). Returns the AxesImage.

    scene (a dict) lets the interactive viewer redraw in place: the first call stores the rulers and the colour bar
    in it, later calls on the same (emptied) axes reuse them instead of building them again. Exports pass None."""
    from matplotlib.colors import LogNorm, Normalize
    import matplotlib.patches as mpatches
    T = THEMES[theme]
    g = result.grid
    ax.set_facecolor(T["ax"])
    if ghost:
        # all solved copper (any layer) as faint background, current layer slightly stronger
        anyc = np.zeros((g.ny, g.nx))
        for ln in result.layers:
            anyc = np.maximum(anyc, (result.coverage[ln] > 0.3) * 0.5)
        anyc = np.maximum(anyc, (result.coverage[layer] > 0.3) * 1.0)
        from matplotlib.colors import ListedColormap
        gm = np.where(anyc > 0, anyc, np.nan)
        ax.imshow(gm, extent=g.extent, cmap=ListedColormap([T["ghost"]]), vmin=0, vmax=1, alpha=0.9,
                  interpolation="nearest", zorder=1)
    arr = field(result, layer, q)
    lo, hi = vlim if vlim else color_limits(arr, log, q)
    norm = LogNorm(vmin=max(lo, 1e-12), vmax=max(hi, lo * 1.0001 + 1e-12)) if log else Normalize(vmin=lo, vmax=hi)
    a2 = np.where(arr > 0, arr, np.nan) if log else arr
    cm = colormap(palette, theme)
    if hasattr(cm, "with_extremes"):
        cm = cm.with_extremes(bad=(0.0, 0.0, 0.0, 0.0))
    else:
        cm.set_bad(alpha=0.0)
    im = ax.imshow(a2, extent=g.extent, cmap=cm, norm=norm, interpolation=interpolation, zorder=2)
    if arrows and q in ("j", "k"):
        step = max(1, int(max(g.nx, g.ny) / 45))
        xs, ys = g.centers()
        X, Y = np.meshgrid(xs[::step], ys[::step])
        U = result.jx[layer][::step, ::step]; Vv = result.jy[layer][::step, ::step]
        M = np.hypot(U, Vv)
        ok = np.isfinite(M) & (M > np.nanmax(M) * 0.02) if np.isfinite(M).any() else np.zeros_like(M, bool)
        ax.quiver(X[ok], Y[ok], (U / M)[ok], (Vv / M)[ok], color=T["fg"], alpha=0.55, scale=55, width=0.0018,
                  zorder=4, angles="xy", scale_units="width")
    if vias:
        vv = [v for v in result.vias if layer in v.layers]
        if vv:      # one collection instead of one patch per via: same outlines, far cheaper to paint
            d = np.array([2 * max(v.drill / 2, g.h * 0.6) for v in vv])
            ax.add_collection(EllipseCollection(d, d, np.zeros(len(vv)), units="xy",
                                                offsets=np.array([(v.x, v.y) for v in vv]), offset_transform=ax.transData,
                                                facecolors="none", edgecolors=T["fg"], linewidths=0.5, alpha=0.6,
                                                zorder=5))
    for c in contacts:
        if layer not in c.layers and c.layers:
            ls = ":"
        else:
            ls = "-"
        col = T["src"] if c.current > 0 else T["snk"]
        if c.polys:
            for ln, pl in c.polys.items():
                if ln != layer and layer in c.polys:
                    continue
                for poly in pl:
                    ring = np.asarray(poly[0])
                    ax.add_patch(mpatches.Polygon(ring, closed=True, fill=False, ec=col, lw=1.2, ls=ls, zorder=6))
                break
        else:
            ax.add_patch(mpatches.Circle((c.x, c.y), c.diameter / 2, fill=False, ec=col, lw=1.4, ls=ls, zorder=6))
        ax.annotate(f"{c.name}\n{c.current:+.3g} A", (c.x, c.y), xytext=(6, 6), textcoords="offset points",
                    color=col, fontsize=fontsize * 0.85, zorder=7, fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.15", fc=T["bg"], ec="none", alpha=0.7))
    for k, p in enumerate(probes):
        ax.plot([p["x"]], [p["y"]], marker="+", ms=8, mew=1.5, color=T["probe"], zorder=8)
        ax.annotate(f"P{k + 1}", (p["x"], p["y"]), xytext=(4, -10), textcoords="offset points", color=T["probe"],
                    fontsize=fontsize * 0.85, zorder=8)
    xl, xr, yb, yt = copper_view_limits(g, result.coverage, min_coverage=result.settings.min_coverage)
    ax.set_xlim(xl, xr); ax.set_ylim(yb, yt)
    ax.set_aspect("equal", adjustable="box")
    ax.tick_params(colors=T["fg"], labelsize=fontsize * 0.85)
    for s in ax.spines.values():
        s.set_color(T["grid"])
    if rulers:
        ax.set_xlabel("x [mm]", color=T["fg"], fontsize=fontsize)
        ax.set_ylabel("y [mm]", color=T["fg"], fontsize=fontsize)
        if scene is not None and "rulers" in scene:
            sx, sy = scene["rulers"]
        else:
            sx = ax.secondary_xaxis("top", functions=(lambda x: x / 0.0254, lambda m: m * 0.0254))
            sy = ax.secondary_yaxis("right", functions=(lambda x: x / 0.0254, lambda m: m * 0.0254))
            if scene is not None:
                scene["rulers"] = (sx, sy)
        for s_ in (sx, sy):
            s_.tick_params(colors=T["fg"], labelsize=fontsize * 0.75)
        sx.set_xlabel("x [mil]", color=T["fg"], fontsize=fontsize * 0.85)
        sy.set_ylabel("y [mil]", color=T["fg"], fontsize=fontsize * 0.85)
    if cax is not None and fig is not None:
        name, unit = QUANTITIES[q]
        if scene is not None and "cb" in scene:
            cb = scene["cb"]
            for t_ in list(cax.texts):
                t_.remove()
            cb.update_normal(im)
        else:
            cb = fig.colorbar(im, cax=cax)
            if scene is not None:
                scene["cb"] = cb
        cb.set_label(f"{name} [{unit}]" if unit else name, color=T["fg"], fontsize=fontsize)
        cb.ax.tick_params(colors=T["fg"], labelsize=fontsize * 0.8)
        cb.outline.set_edgecolor(T["grid"])
        cax.set_title(f"max\n{hi:.3g}", color=T["fg"], fontsize=fontsize * 0.75)
        cax.text(0.5, -0.02, f"min\n{lo:.3g}", transform=cax.transAxes, ha="center", va="top", color=T["fg"],
                 fontsize=fontsize * 0.75)
    return im


def scale_bar(ax, result, theme="light", fontsize=8):
    """mm scale bar in the lower-left corner of the *visible* window."""
    T = THEMES[theme]
    xl = ax.get_xlim(); yl = ax.get_ylim()
    span = abs(xl[1] - xl[0]); hspan = abs(yl[1] - yl[0])
    nice = [0.25, 0.5, 1, 2, 5, 10, 20, 50, 100]
    L = max([n for n in nice if n <= span / 5] or [nice[0]])
    x0 = min(xl) + span * 0.04
    bottom = max(yl)
    y0 = bottom - hspan * 0.10
    ax.plot([x0, x0 + L], [y0, y0], color=T["fg"], lw=2.5, solid_capstyle="butt", zorder=9)
    ax.text(x0 + L / 2, y0 - hspan * 0.02, f"{L:g} mm ({L / 0.0254:.0f} mil)", ha="center", va="bottom",
            color=T["fg"], fontsize=fontsize * 0.85, zorder=9,
            bbox=dict(boxstyle="round,pad=0.15", fc=T["bg"], ec="none", alpha=0.75))


def metadata_lines(result, contacts=(), board_name="", layer=None, q=None) -> List[str]:
    t = result.totals
    st = result.settings
    th = ", ".join(f"{ln} {result.thickness_mm[ln] * 1e3:.4g} µm ({physics.um_to_oz(result.thickness_mm[ln] * 1e3):.2f} oz, "
                   f"{result.thickness_source.get(ln, 'stackup')})" for ln in result.layers)
    lines = [
        f"Board: {board_name}   Net(s): {', '.join(result.nets)}" + (f"   Layer shown: {layer}" if layer else ""),
        f"I = {t['current_a']:.3g} A   ΔV = {t['delta_v'] * 1e3:.3g} mV   R = {t['r_eff_ohm'] * 1e3:.4g} mΩ   "
        f"P = {t['power_w'] * 1e3:.3g} mW   disc-avg |J| ({t.get('j_disc_radius_mm', 0.5):g} mm) = "
        f"{t.get('j_disc_amm2', t['j_peak_amm2']):.3g} A/mm²   99th-pct |J| = {t.get('j_p99_amm2', float('nan')):.3g} "
        f"A/mm²   peak |J| = {t['j_peak_amm2']:.3g} A/mm² (mesh-dependent)",
        f"Copper: {th}",
        f"T = {st.temperature_c:g} °C  σ = {t['sigma_s_per_m']:.4g} S/m   via plating {st.plating_um:g} µm ({result.plating_source.split(' (')[0]})   "
        f"grid {result.grid.h:g} mm, {result.info['n_unknowns']:,} unknowns   KiCad Current Density v{__version__}",
    ]
    return lines


def render_figure(result, layer, q="j", path=None, theme=None, palette=PALETTES[0], log=False, contacts=(),
                  probes=(), board_name="", title=None, width_mm=170.0, dpi=300, arrows=False, fontsize=8,
                  height_mm=None, vlim=None, metadata=True, ghost=True, crop=None, view=None, vias=True):
    """Publication figure: map + colour bar + mm/mil rulers + scale bar + metadata block.

    ``view`` (a :class:`ViewState`) supplies the scale, palette and overlay toggles of the viewer; ``q`` and ``layer``
    stay explicit so one view can be exported for several maps. ``theme`` defaults to the view's print style."""
    import matplotlib
    if view is not None:
        log, palette, arrows, vias, ghost = view.log, view.palette, view.arrows, view.vias, view.ghost
        theme = theme or view.theme
    theme = theme or "light"
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    T = THEMES[theme]
    g = result.grid
    if crop:                                  # (x0, x1, y0, y1) in mm: zoom into a window of the board
        aspect = abs(crop[3] - crop[2]) / max(abs(crop[1] - crop[0]), 1e-12)
    else:
        xl, xr, yb, yt = copper_view_limits(g, result.coverage, min_coverage=result.settings.min_coverage)
        aspect = abs(yb - yt) / max(abs(xr - xl), 1e-12)
    w_in = width_mm / 25.4
    map_w = w_in * 0.78
    meta_h = 0.75 if metadata else 0.0
    h_in = height_mm / 25.4 if height_mm else min(max(map_w * aspect + 0.9 + meta_h, 2.4), 9.5)
    fig = Figure(figsize=(w_in, h_in), dpi=dpi, facecolor=T["bg"])
    FigureCanvasAgg(fig)
    bottom = (meta_h + 0.45) / h_in
    top = 1 - 0.55 / h_in - (0.2 / h_in if title else 0)
    ax = fig.add_axes([0.08, bottom, 0.74, top - bottom])
    cax = fig.add_axes([0.90, bottom + 0.05 * (top - bottom), 0.022, 0.85 * (top - bottom)])
    draw_map(ax, result, layer, q, log, palette, theme, contacts, probes, cax=cax, fig=fig, fontsize=fontsize,
             arrows=arrows, vlim=vlim, ghost=ghost, vias=vias)
    if crop:
        ax.set_xlim(crop[0], crop[1]); ax.set_ylim(crop[3], crop[2])
    scale_bar(ax, result, theme, fontsize)
    name, unit = QUANTITIES[q]
    if title is None:
        title = f"{name} – {layer} ({'log' if log else 'linear'} scale, {palette})"
    if title:
        fig.text(0.08, 1 - 0.12 / h_in, title, color=T["fg"], fontsize=fontsize * 1.25, fontweight="bold", va="top")
    if metadata:
        lines = metadata_lines(result, contacts, board_name, layer, q)
        fig.text(0.02, 0.03 / h_in * 2, "\n".join(lines), color=T["fg"], fontsize=fontsize * 0.82, va="bottom",
                 family="DejaVu Sans", linespacing=1.35)
    if path:
        fig.savefig(path, dpi=dpi, facecolor=T["bg"])
    return fig


def overlay_rgba(result, layer, q="j", log=False, palette=PALETTES[0], alpha=0.85):
    """RGBA uint8 image of one map (transparent where there is no copper) for the KiCad overlay."""
    from matplotlib.colors import LogNorm, Normalize
    arr = field(result, layer, q)
    lo, hi = color_limits(arr, log, q)
    norm = LogNorm(vmin=max(lo, 1e-12), vmax=hi) if log else Normalize(vmin=lo, vmax=hi)
    cm = colormap(palette)
    with np.errstate(invalid="ignore"):
        rgba = cm(norm(np.where(np.isfinite(arr), np.maximum(arr, lo if log else -np.inf), lo)))
    rgba[..., 3] = np.where(np.isfinite(arr), alpha, 0.0)
    return (rgba * 255).astype(np.uint8), (lo, hi)


# ----------------------------------------------------------------------
def write_grid_csv(result, path, layers: Optional[Sequence[str]] = None):
    xs, ys = result.grid.centers()
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["layer", "x_mm", "y_mm", "coverage", "v_V", "drop_mV", "J_A_per_mm2", "K_A_per_mm", "P_W_per_mm2"])
        vmin = result.v_min()
        for ln in (layers or result.layers):
            V = result.voltage[ln]
            jj, ii = np.nonzero(np.isfinite(V))
            for j, i in zip(jj, ii):
                w.writerow([ln, f"{xs[i]:.4f}", f"{ys[j]:.4f}", f"{result.coverage[ln][j, i]:.3f}", f"{V[j, i]:.7g}",
                            f"{(V[j, i] - vmin) * 1e3:.6g}", f"{result.j_amm2[ln][j, i]:.5g}",
                            f"{result.k_amm[ln][j, i]:.5g}", f"{result.p_wmm2[ln][j, i]:.5g}"])


def report_dict(result, contacts=(), board_name="") -> dict:
    t = {k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in result.totals.items()}
    return {
        "tool": f"KiCad Current Density {__version__}",
        "generated": _dt.datetime.now().isoformat(timespec="seconds"),
        "board": board_name, "nets": result.nets, "layers": result.layers,
        "thickness_um": {k: v * 1e3 for k, v in result.thickness_mm.items()},
        "thickness_source": result.thickness_source,
        "plating": {"um": result.settings.plating_um, "source": result.plating_source},
        "via_definitions": json.loads(result.board_meta["via_defs"]) if result.board_meta.get("via_defs") else None,
        "settings": result.settings.to_dict(),
        "totals": t,
        "contacts": [{"name": c.name, "current_a": c.current, "voltage_mv": c.voltage * 1e3, "layers": c.layers,
                      "cells": c.n_cells} for c in result.contacts],
        "vias": [{"x": v.x, "y": v.y, "kind": v.kind, "ref": v.ref, "drill_mm": v.drill, "pad_diameter_mm": v.pad_diameter, "layers": v.layers,
                  "current_a": v.current, "r_barrel_mohm": v.resistance * 1e3, "power_mw": v.power * 1e3,
                  "filled": bool(getattr(v, "filled", False)),
                  "barrel_area_mm2": float(getattr(v, "barrel_area_mm2", 0.0)),
                  "j_barrel_amm2": float(getattr(v, "j_barrel_amm2", 0.0)),
                  "dt_c": float(getattr(v, "dt_c", 0.0))}
                 for v in result.vias if v.current > 1e-6][:200],
        "hotspots": result.hotspots,
        "power_table": power_table_json(result),
        "warnings": result.warnings,
        "info": {k: (float(v) if isinstance(v, (np.floating,)) else v) for k, v in result.info.items()},
    }


def power_table_json(result) -> dict:
    from . import power
    t = power.power_table(result)
    return {**t, "vias": power.via_rows(result, 200)}


def write_report(result, path_base, contacts=(), board_name=""):
    """Writes <base>.json and <base>.txt (general data report)."""
    d = report_dict(result, contacts, board_name)
    with open(path_base + ".json", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, default=str)
    t = d["totals"]
    L = []
    L.append(f"KiCad Current Density – data report ({d['generated']})")
    L.append(f"Board: {board_name}")
    L.append(f"Net(s): {', '.join(result.nets)}   Layers: {', '.join(result.layers)}")
    L.append("Copper thickness per layer:")
    for ln in result.layers:
        L.append(f"  {ln:<8} {result.thickness_mm[ln] * 1e3:8.4g} µm ({physics.um_to_oz(result.thickness_mm[ln] * 1e3):.2f} oz)  "
                 f"source: {result.thickness_source.get(ln, 'stackup')}")
    L.append(f"Via plating: {result.settings.plating_um:g} µm  source: {result.plating_source}")
    from . import projectinfo
    vd = result.board_meta.get("via_defs")
    L.extend(projectinfo.describe(json.loads(vd) if vd else None, result.vias))
    L.append("")
    L.append(f"Total current           {t['current_a']:.4g} A")
    L.append(f"Voltage drop (src-snk)  {t['delta_v'] * 1e3:.4g} mV")
    L.append(f"Resistance  ΔV/I        {t['r_eff_ohm'] * 1e3:.5g} mΩ")
    L.append(f"Resistance  P/I²        {t['r_power_ohm'] * 1e3:.5g} mΩ")
    L.append(f"Power dissipated        {t['power_w'] * 1e3:.4g} mW (planes {t['power_planes_w'] * 1e3:.4g}, vias {t['power_vias_w'] * 1e3:.4g})")
    h = result.grid.h
    rdisc = t.get("j_disc_radius_mm", 0.5)
    L.append(f"Disc-averaged |J| ({rdisc:g} mm radius, excl. contacts) {t.get('j_disc_amm2', float('nan')):.4g} A/mm² "
             f"at {t.get('j_disc_layer', '?')} ({t.get('j_disc_x', 0):.2f}, {t.get('j_disc_y', 0):.2f}) mm   "
             f"[warning metric; grid h={h:g} mm]")
    L.append(f"99th-percentile |J| (excl. contacts) {t.get('j_p99_amm2', float('nan')):.4g} A/mm²   "
             f"[grid h={h:g} mm]")
    L.append(f"Peak |J| (excl. contacts, mesh-dependent) {t['j_peak_amm2']:.4g} A/mm² at {t.get('j_peak_layer', '?')} "
             f"({t.get('j_peak_x', 0):.2f}, {t.get('j_peak_y', 0):.2f}) mm")
    L.append(f"Peak current per width  {t['k_peak_amm']:.4g} A/mm")
    from . import power
    L.append("")
    L.extend(power.power_report_text(result).split("\n"))
    L.append("")
    L.append("Contacts:")
    for c in d["contacts"]:
        L.append(f"  {c['name']:<24} {c['current_a']:+9.4g} A   V = {c['voltage_mv']:9.4g} mV   {'/'.join(c['layers'])}")
    L.append("")
    L.append("Top via currents:")
    for v in d["vias"][:15]:
        L.append(f"  ({v['x']:7.2f},{v['y']:7.2f}) {v['kind']:<7} {v['ref']:<8} pad {v['pad_diameter_mm']:.2f} / drill {v['drill_mm']:.2f} mm {v['layers'][0]}-{v['layers'][-1]}  "
                 f"I = {v['current_a']:.3g} A  R = {v['r_barrel_mohm']:.3g} mΩ  P = {v['power_mw']:.3g} mW  "
                 f"{'filled' if v['filled'] else 'plated'}  A = {v['barrel_area_mm2']:.3g} mm²  "
                 f"J = {v['j_barrel_amm2']:.3g} A/mm²  ΔT ≈ {v['dt_c']:.3g} °C")
    if d["vias"]:
        L.append("  " + power.VIA_BARREL_NOTE)
    L.append("")
    L.append("Hotspots (|J|):")
    for hsp in result.hotspots:
        L.append(f"  {hsp['j_amm2']:8.3g} A/mm²  {hsp['layer']:<8} ({hsp['x']:.2f}, {hsp['y']:.2f}) mm"
                 + ("  [at contact edge]" if hsp["at_contact"] else ""))
    L.append("")
    L.append("Warnings:")
    for w in result.warnings or ["none"]:
        L.append("  " + w)
    L.append("")
    i = d["info"]
    L.append(f"Solver: {i.get('method')} on {i.get('n_unknowns'):,} unknowns, grid {result.grid.nx}x{result.grid.ny} @ "
             f"{result.grid.h} mm, residual {i.get('relative_residual', 0):.2e}, energy balance error "
             f"{i.get('energy_balance_err', 0):.2e}, total {i.get('t_total_s', 0):.2f} s")
    with open(path_base + ".txt", "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return "\n".join(L)


def write_via_csv(result, path):
    """Per via / plated barrel CSV: current, resistance, power, filled flag, barrel area [mm²], barrel current
    density [A/mm²] and estimated barrel temperature rise [°C] (largest barrel current first)."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["x_mm", "y_mm", "kind", "ref", "net", "drill_mm", "pad_diameter_mm", "layers", "filled",
                    "current_A", "R_barrel_mohm", "P_mW", "barrel_area_mm2", "J_barrel_A_per_mm2", "dT_barrel_C"])
        for v in result.vias:
            w.writerow([f"{v.x:.4f}", f"{v.y:.4f}", v.kind, v.ref, v.net, f"{v.drill:.4g}",
                        f"{v.pad_diameter:.4g}", "-".join(v.layers), "yes" if getattr(v, "filled", False) else "no",
                        f"{v.current:.6g}", f"{v.resistance * 1e3:.6g}", f"{v.power * 1e3:.6g}",
                        f"{getattr(v, 'barrel_area_mm2', 0.0):.6g}", f"{getattr(v, 'j_barrel_amm2', 0.0):.6g}",
                        f"{getattr(v, 'dt_c', 0.0):.6g}"])


def write_probe_report(result, probes, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["probe", "layer", "x_mm", "y_mm", "x_mil", "y_mil", "V_mV_rel_ref", "drop_mV", "J_A_per_mm2",
                    "K_A_per_mm", "P_W_per_cm2"])
        for k, p in enumerate(probes):
            r = result.value_at(p["layer"], p["x"], p["y"]) or {}
            w.writerow([f"P{k + 1}", p["layer"], f"{p['x']:.3f}", f"{p['y']:.3f}", f"{p['x'] / 0.0254:.1f}",
                        f"{p['y'] / 0.0254:.1f}", f"{r.get('v', float('nan')) * 1e3:.5g}",
                        f"{r.get('drop_mv', float('nan')):.5g}", f"{r.get('j', float('nan')):.5g}",
                        f"{r.get('k', float('nan')):.5g}", f"{r.get('p', float('nan')) * 100:.5g}"])
