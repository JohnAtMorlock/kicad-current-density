"""Chart-based temperature-rise estimate for traces from the solved current (NOT a thermal simulation).

Fit used (the only one in this module):
    ΔT = K · I^a · W^b · Th^c          ΔT in °C above ambient, I in A, W (width) and Th (thickness) in mils
which is the Brooks & Adam curve fit to the IPC-2152 charts:
    D. G. Brooks and J. Adam, "Trace Currents and Temperatures Revisited", UltraCAD Design, April 2015
    (Eq. 3-2 and Table 3-1), the same coefficients KiCad's PCB Calculator uses (track_width_calculations.cpp).
      external traces (all copper weights)   K = 215.3, a = 2.0,  b = -1.15, c = -1.0
      internal  0.5 oz                       K = 120.0, a = 2.0,  b = -1.10, c = -1.52
      internal  1 oz                         K = 200.0, a = 1.9,  b = -1.10, c = -1.52
      internal  2 oz                         K = 300.0, a = 2.0,  b = -1.15, c = -1.52
      internal  3 oz                         K = 262.5, a = 1.9,  b = -1.15, c = -1.52
The internal set is chosen by the nearest nominal weight (0.689, 1.378, 2.756, 4.134 mil).

What the fit means: IPC-2152 baseline curves, a single straight trace in still air on an IPC test board, no plane,
no neighbouring heat sources, ΔT measured from ambient. It is a fit of the printed charts; IPC-2152 itself gives no
equation. Not applied: board-thickness, plane, adjacent-trace or altitude modifiers (Brooks & Adam's own simulation
of a 1 oz, 200 mil trace gives 94.7 °C without and 33.7 °C with a plane 10 mil below, so a nearby plane makes the
estimate conservative). The paper states no numeric validity limits; the window below is this module's own
conservative flag window.

Per-trace method: for every track segment of the solved net(s) the current through it is read from the solved |K|
field by integrating across the segment's width at 30 %, 50 % and 70 % of its length (median). ΔT follows from that
current and the segment's own width and the layer's copper thickness. The maximum current for a chosen ΔT scales the
whole solved distribution (ΔT ~ I^a), limited by the segment that reaches it first.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

MIL_MM = 0.0254
SOURCE = ("Brooks & Adam, \"Trace Currents and Temperatures Revisited\" (UltraCAD, 2015), Eq. 3-2 / Table 3-1: "
          "curve fit to the IPC-2152 charts; same coefficients as KiCad's PCB Calculator")

# (K, a, b, c)
EXTERNAL = (215.3, 2.0, -1.15, -1.0)
INTERNAL = {0.689: (120.0, 2.0, -1.10, -1.52), 1.378: (200.0, 1.9, -1.10, -1.52),
            2.756: (300.0, 2.0, -1.15, -1.52), 4.134: (262.5, 1.9, -1.15, -1.52)}

# this module's flag window (the source gives no numeric limits)
RANGE_DT_C = (1.0, 100.0)
RANGE_WIDTH_MIL = (5.0, 400.0)
RANGE_THICKNESS_MIL = (0.5, 4.5)         # about 0.4 to 3.3 oz
RANGE_BOARD_MM = (1.0, 2.4)

LABEL = ("Chart-based estimate (IPC-2152 curve fit), not a thermal simulation: single straight trace in still air, "
         "no plane, ambient-referenced.")
NO_PLANE_NOTE = ("Internal-layer ΔT is the Brooks & Adam no-plane baseline: the IPC-2152 internal-trace curves for a "
                 "trace without adjacent copper planes. It is conservative when a plane lies near the trace.")
DEFAULT_AMBIENT_C = 25.0
TEMP_CEILING_C = 100.0


def coefficients(internal: bool, thickness_mil: float) -> Tuple[float, float, float, float]:
    if not internal:
        return EXTERNAL
    nearest = min(INTERNAL, key=lambda t: abs(t - thickness_mil))
    return INTERNAL[nearest]


def delta_t(current_a: float, width_mil: float, thickness_mil: float, internal: bool) -> float:
    K, a, b, c = coefficients(internal, thickness_mil)
    return K * current_a ** a * width_mil ** b * thickness_mil ** c


def max_current(width_mil: float, thickness_mil: float, dt_c: float, internal: bool) -> float:
    K, a, b, c = coefficients(internal, thickness_mil)
    return (dt_c / (K * width_mil ** b * thickness_mil ** c)) ** (1.0 / a)


def range_flags(dt_c: float, width_mil: float, thickness_mil: float, board_mm: Optional[float] = None,
                length_mm: Optional[float] = None) -> List[str]:
    f = []
    if not RANGE_DT_C[0] <= dt_c <= RANGE_DT_C[1]:
        f.append(f"ΔT {dt_c:.3g} °C outside {RANGE_DT_C[0]:g}–{RANGE_DT_C[1]:g} °C")
    if not RANGE_WIDTH_MIL[0] <= width_mil <= RANGE_WIDTH_MIL[1]:
        f.append(f"width {width_mil:.3g} mil outside {RANGE_WIDTH_MIL[0]:g}–{RANGE_WIDTH_MIL[1]:g} mil")
    if not RANGE_THICKNESS_MIL[0] <= thickness_mil <= RANGE_THICKNESS_MIL[1]:
        f.append(f"copper {thickness_mil:.3g} mil outside {RANGE_THICKNESS_MIL[0]:g}–{RANGE_THICKNESS_MIL[1]:g} mil")
    if board_mm is not None and not RANGE_BOARD_MM[0] <= board_mm <= RANGE_BOARD_MM[1]:
        f.append(f"board {board_mm:.3g} mm outside {RANGE_BOARD_MM[0]:g}–{RANGE_BOARD_MM[1]:g} mm")
    if length_mm is not None and length_mm < 2 * width_mil * MIL_MM:
        f.append("segment shorter than twice its width (not a trace; pad/via end effects)")
    return f


@dataclass
class Estimate:
    layer: str
    net: str
    x1: float
    y1: float
    x2: float
    y2: float
    width_mm: float
    thickness_um: float
    internal: bool
    current_a: float
    dt_c: float
    imax_a: float           # current of this segment at which ΔT = target
    scale_to_target: float  # factor on the whole solved current distribution that reaches the target here
    flags: List[str]
    ambient_c: float = DEFAULT_AMBIENT_C   # ambient used for the absolute-temperature ceiling check [°C]

    @property
    def temp_c(self) -> float:
        """Estimated trace temperature: ambient + ΔT [°C]."""
        return self.ambient_c + self.dt_c

    @property
    def over_ceiling(self) -> bool:
        """True when ambient + ΔT > 100 °C."""
        return self.temp_c > TEMP_CEILING_C

    @property
    def baseline(self) -> str:
        return "Brooks & Adam no-plane baseline" if self.internal else "external (still air)"

    @property
    def width_mil(self):
        return self.width_mm / MIL_MM


def _cut_current(result, layer: str, cx: float, cy: float, nx: float, ny: float, width_mm: float) -> float:
    """Current [A] through the cut of length `width_mm` centred on (cx, cy) with direction (nx, ny) (unit,
    perpendicular to the trace), integrating |K| of the solved field."""
    g = result.grid
    K = result.k_amm[layer]
    ds = g.h / 2.0
    half = width_mm / 2.0 + g.h / 2.0
    n = max(2, int(math.ceil(2 * half / ds)))
    tot = 0.0
    for k in range(n):
        s = -half + (k + 0.5) * (2 * half / n)
        j, i = g.cell_of(cx + nx * s, cy + ny * s)
        if 0 <= j < g.ny and 0 <= i < g.nx:
            v = K[j, i]
            if np.isfinite(v):
                tot += float(v) * (2 * half / n)
    return tot


def segment_current(result, t) -> float:
    dx, dy = t.x2 - t.x1, t.y2 - t.y1
    L = math.hypot(dx, dy)
    if L <= 0:
        return 0.0
    nx, ny = -dy / L, dx / L
    vals = []
    for f in (0.3, 0.5, 0.7):
        vals.append(_cut_current(result, t.layer, t.x1 + dx * f, t.y1 + dy * f, nx, ny, t.width))
    return float(statistics.median(vals))


def ceiling_warning(ests: Sequence[Estimate], ambient_c: Optional[float] = None) -> str:
    """Warning text when any segment's ambient + ΔT exceeds 100 °C, else ''."""
    hot = [e for e in ests if (e.ambient_c if ambient_c is None else ambient_c) + e.dt_c > TEMP_CEILING_C]
    if not hot:
        return ""
    w = max(hot, key=lambda e: e.dt_c)
    amb = w.ambient_c if ambient_c is None else ambient_c
    return (f"WARNING: Temperature ceiling exceeded: {w.layer} segment ({w.x1:.1f},{w.y1:.1f}) -> ({w.x2:.1f},{w.y2:.1f}) "
            f"reaches about {amb + w.dt_c:.1f} °C (ambient {amb:g} °C + ΔT ≈ {w.dt_c:.1f} °C) > {TEMP_CEILING_C:g} °C; "
            f"{len(hot)} segment(s) above the ceiling.")


def estimates(result, snap, nets: Optional[Sequence[str]] = None, target_dt_c: float = 10.0,
              layer_order: Optional[Sequence[str]] = None, min_current_a: float = 1e-6,
              ambient_c: Optional[float] = None) -> List[Estimate]:
    """Per-segment estimates for the tracks of `nets` on the solved layers (largest ΔT first)."""
    nets = set(nets or result.nets)
    order = list(layer_order or snap.layer_names())
    ext = {order[0], order[-1]} if order else set()
    out: List[Estimate] = []
    bt = getattr(snap, "board_thickness_mm", None)
    if ambient_c is None:
        ambient_c = float(getattr(getattr(result, "settings", None), "temperature_c", DEFAULT_AMBIENT_C))
    for t in snap.tracks:
        if t.net not in nets or t.layer not in result.layers:
            continue
        I = segment_current(result, t)
        if I < min_current_a:
            continue
        th_mm = result.thickness_mm.get(t.layer, 0.035)
        if t.width <= 0.0 or th_mm <= 0.0:
            continue
        th_mil = th_mm / MIL_MM
        w_mil = t.width / MIL_MM
        internal = t.layer not in ext
        dt = delta_t(I, w_mil, th_mil, internal)
        imax = max_current(w_mil, th_mil, target_dt_c, internal)
        K, a, b, c = coefficients(internal, th_mil)
        scale = imax / I
        L = math.hypot(t.x2 - t.x1, t.y2 - t.y1)
        flags = range_flags(dt, w_mil, th_mil, bt, L)
        if internal:
            flags.append("internal layer: Brooks & Adam no-plane baseline")
        if ambient_c + dt > TEMP_CEILING_C:
            flags.append(f"> {TEMP_CEILING_C:g} °C: ambient {ambient_c:g} °C + ΔT ≈ {dt:.3g} °C = {ambient_c + dt:.3g} °C")
        out.append(Estimate(t.layer, t.net, t.x1, t.y1, t.x2, t.y2, t.width, th_mm * 1e3, internal, I, dt, imax,
                            scale, flags, float(ambient_c)))
    out.sort(key=lambda e: -e.dt_c)
    return out


def summary(ests: Sequence[Estimate], target_dt_c: float = 10.0) -> Dict:
    """Worst segment (highest ΔT among real trace segments), and the largest total-current scale that keeps every
    real segment at or below the target ΔT."""
    real = [e for e in ests if not any(f.startswith("segment shorter") for f in e.flags)] or list(ests)
    if not real:
        return {}
    worst = max(real, key=lambda e: e.dt_c)
    scale = min(e.scale_to_target for e in real)
    return {"worst": worst, "target_dt_c": target_dt_c, "scale": scale,
            "narrowest_width_mm": min(e.width_mm for e in real),
            "any_flag": any(e.flags for e in real),
            "ceiling_warning": ceiling_warning(real),
            "internal_baseline": NO_PLANE_NOTE}


def text(ests: Sequence[Estimate], total_current_a: float, target_dt_c: float = 10.0, limit: int = 12) -> str:
    L = ["IPC-2152 temperature-rise estimate", LABEL, "Fit: " + SOURCE + ".", NO_PLANE_NOTE]
    s = summary(ests, target_dt_c)
    if not s:
        L.append("No trace segments carrying current on the solved net(s) (pours and pads are not covered by the "
                 "chart; use |J| and the voltage drop there).")
        return "\n".join(L)
    w = s["worst"]
    L.append(f"Worst segment: {w.layer} ({'internal' if w.internal else 'external'}), width {w.width_mm:.3g} mm "
             f"({w.width_mil:.4g} mil), Cu {w.thickness_um:.3g} µm, carries {w.current_a:.4g} A -> ΔT ≈ {w.dt_c:.3g} °C")
    L.append(f"For ΔT = {target_dt_c:g} °C the whole path can carry about {total_current_a * s['scale']:.4g} A "
             f"(now {total_current_a:.4g} A; limited by the segment above).")
    cw = ceiling_warning(ests)
    if cw:
        L.append(cw)
    flags = sorted({f for e in ests for f in e.flags
                    if not f.startswith("internal layer:") and not f.startswith("> ")})
    if flags:
        L.append("OUTSIDE FIT RANGE: " + "; ".join(flags))
    L.append(f"{'layer':<8}{'type':<5}{'w mm':>7}{'I A':>8}{'ΔT °C':>8}{'T °C':>8}{'Imax@ΔT A':>11}  segment (x1,y1 -> x2,y2)")
    for e in ests[:limit]:
        marked = [f for f in e.flags if not f.startswith("internal layer:")]
        L.append(f"{e.layer:<8}{'int' if e.internal else 'ext':<5}{e.width_mm:>7.3g}{e.current_a:>8.3g}{e.dt_c:>8.3g}"
                 f"{e.ambient_c + e.dt_c:>8.3g}"
                 f"{e.imax_a:>11.3g}  ({e.x1:.1f},{e.y1:.1f}) -> ({e.x2:.1f},{e.y2:.1f})"
                 + ("  [> 100 °C]" if e.over_ceiling else "") + ("  [!]" if marked and not e.over_ceiling else ""))
    if len(ests) > limit:
        L.append(f"… {len(ests) - limit} more segment(s)")
    L.append("T = ambient + ΔT (ambient = solver copper temperature, default 25 °C). Not applied: board-thickness, "
             "plane, adjacent-trace and altitude modifiers.")
    return "\n".join(L)
