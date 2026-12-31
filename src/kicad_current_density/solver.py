"""2.5-D finite-volume DC current-density / IR-drop solver.

Model
-----
* Each copper layer is a thin sheet with sheet conductance g = sigma * t
  (siemens per square).  Cells of a regular grid (size h) carry a coverage
  fraction f, so the cell sheet conductance is g_c = f * sigma * t.
* Neighbouring cells on a layer are joined by G = 2 g1 g2 / (g1 + g2)
  (harmonic mean = series connection of two half cells; square cells so the
  geometric factor h/h = 1).
* Vias / plated holes are vertical resistors between the copper layers they
  span: R = L / (sigma * pi * (r_o^2 - r_i^2)), r_o = drill/2,
  r_i = r_o - plating, L = z distance between the layers' copper centres.
  A filled via (v.filled) is a solid copper cylinder, r_i = 0.
  On each layer the barrel node is tied to the cells under the via pad.
* Contacts inject (+I) or extract (-I) current.  'equipotential' contacts
  (default; a soldered lead or terminal) are a super-node tied strongly to the
  covered cells; 'uniform' contacts spread the current by area.
* Kirchhoff current law at every node -> sparse SPD system L V = b, solved
  with one grounded reference node (the largest sink) per connected region.

Outputs: voltage per cell, sheet current density K = |g grad V| (A/mm of
width), volume current density J = K / t (A/mm^2), power density, per-via
currents, contact voltages, effective resistance, hotspots, islands.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from scipy.sparse.csgraph import connected_components

from . import physics
from .geometry import BoardSnapshot, Contact
from .raster import Grid, SuperMask


class SolveCancelled(Exception):
    """Raised between solver stages when the caller's ``cancel`` callback returns True."""


class SolveError(Exception):
    """User-facing error (no path between contacts, imbalance, no copper...)."""


@dataclass
class Settings:
    cell_mm: float = 0.1
    supersample: int = 3
    temperature_c: float = 25.0
    sigma0: float = physics.SIGMA0_S_PER_M
    alpha: float = physics.ALPHA_PER_C
    default_copper_um: float = physics.DEFAULT_COPPER_UM   # used when the stackup has no value
    use_stackup_thickness: bool = True
    thickness_override_um: Dict[str, float] = field(default_factory=dict)
    plating_um: float = physics.DEFAULT_PLATING_UM
    min_coverage: float = 0.02
    contact_link: float = 200.0      # strength of equipotential contact links (x cell conductance)
    via_link: float = 2.0            # via-to-plane link (x cell conductance) per pad cell
    balance: str = "error"           # error | normalize
    solver: str = "auto"             # auto | direct | amg | cg
    direct_limit: int = 700_000
    max_cells: int = 4_000_000       # per solve, all layers (safety)
    margin_mm: Optional[float] = None
    j_floor_coverage: float = 0.25   # J = K / (t * max(f, this))
    j_avg_disc_mm: float = 0.5       # radius of the disc used to average |J| for warnings

    def to_dict(self):
        return asdict(self)


@dataclass
class ContactResult:
    name: str
    current: float
    voltage: float          # relative to reference sink [V]
    layers: List[str]
    n_cells: int


@dataclass
class ViaResult:
    x: float
    y: float
    net: str
    kind: str
    drill: float
    layers: List[str]
    current: float          # max |I| through any barrel segment [A]
    resistance: float       # full barrel resistance top-to-bottom of span [ohm]
    power: float            # barrel I^2R [W]
    ref: str = ""
    pad_diameter: float = 0.0   # the via's own pad diameter [mm] (from the board)
    filled: bool = False        # copper-filled barrel (solid drill) instead of a plated barrel
    barrel_area_mm2: float = 0.0  # copper cross-section of the barrel [mm^2]
    j_barrel_amm2: float = 0.0  # barrel current density = current / barrel_area_mm2 [A/mm^2]
    dt_c: float = 0.0           # estimated barrel temperature rise above ambient [deg C] (see via_delta_t_c)


# ----------------------------------------------------------------------
# Via barrel current density and temperature-rise estimate
VIA_J_WARN_A_MM2 = 100.0     # barrel |J| above this: WARNING
VIA_J_DANGER_A_MM2 = 200.0   # barrel |J| above this: DANGER
VIA_DT_REF_THICKNESS_MM = 0.035   # 1 oz copper, the reference sheet of the equivalent-trace estimate
TEMP_CEILING_C = 100.0       # ambient + estimated rise above this is flagged


def via_barrel_area_mm2(drill_mm: float, plating_um: float, filled: bool = False) -> float:
    """Copper cross-section of a via barrel [mm^2].

    Plated barrel: the annulus pi * (r_o^2 - r_i^2) with r_o = drill/2 and r_i = r_o - plating, i.e. the same
    area the solver uses for the barrel resistance (equal to pi * plating * (drill - plating)).
    Filled (solid copper) barrel: the full drill disc pi/4 * drill^2.
    """
    r_o = max(float(drill_mm), 0.0) / 2.0
    if filled:
        return math.pi * r_o * r_o
    r_i = max(r_o - float(plating_um) * 1e-3, 0.0)
    return math.pi * (r_o * r_o - r_i * r_i)


def via_delta_t_c(current_a: float, area_mm2: float) -> float:
    """Estimated via-barrel temperature rise above ambient [deg C] (chart estimate, not a thermal simulation).

    The plugin has no dedicated via thermal model, so the barrel is mapped onto the plugin's existing
    Brooks & Adam curve fit to the IPC-2152 charts (external-trace coefficients, K = 215.3, a = 2.0,
    b = -1.15, c = -1.0; see ipc2152.py).  The barrel is replaced by an equivalent 1 oz (35 um) external
    trace with the same copper cross-section: width_eq = area_mm2 / 0.035 mm.  A via is short and tied to
    copper on its layers, which spreads heat, so this isolated-trace estimate is generally conservative.
    """
    from . import ipc2152
    if area_mm2 <= 0 or current_a == 0:
        return 0.0
    w_mil = (area_mm2 / VIA_DT_REF_THICKNESS_MM) / ipc2152.MIL_MM
    t_mil = VIA_DT_REF_THICKNESS_MM / ipc2152.MIL_MM
    return float(ipc2152.delta_t(abs(current_a), w_mil, t_mil, internal=False))


def via_warnings(vias: Sequence["ViaResult"], ambient_c: float = 25.0) -> List[str]:
    """Barrel current-density warnings (> 100 A/mm^2 WARNING, > 200 A/mm^2 DANGER) and the > 100 deg C ceiling."""
    out: List[str] = []
    worst = max(vias, key=lambda v: v.j_barrel_amm2, default=None)
    if worst is not None and worst.j_barrel_amm2 > VIA_J_WARN_A_MM2:
        n_d = sum(1 for v in vias if v.j_barrel_amm2 > VIA_J_DANGER_A_MM2)
        n_w = sum(1 for v in vias if v.j_barrel_amm2 > VIA_J_WARN_A_MM2)
        lvl = "DANGER" if n_d else "WARNING"
        lim = VIA_J_DANGER_A_MM2 if n_d else VIA_J_WARN_A_MM2
        out.append(f"{lvl}: Via barrel current density {worst.j_barrel_amm2:.1f} A/mm² at "
                   f"({worst.x:.2f}, {worst.y:.2f}) mm{' ' + worst.ref if worst.ref else ''} > {lim:.0f} A/mm²; "
                   f"{n_w} via(s)/barrel(s) above {VIA_J_WARN_A_MM2:.0f} A/mm², {n_d} above {VIA_J_DANGER_A_MM2:.0f} A/mm². "
                   f"Consider more vias in parallel, a larger drill or filled vias.")
    hot = [v for v in vias if ambient_c + v.dt_c > TEMP_CEILING_C]
    if hot:
        w = max(hot, key=lambda v: v.dt_c)
        out.append(f"WARNING: Temperature ceiling exceeded: estimated via barrel temperature "
                   f"{ambient_c + w.dt_c:.1f} °C (ambient {ambient_c:g} °C + ΔT ≈ {w.dt_c:.1f} °C) at "
                   f"({w.x:.2f}, {w.y:.2f}) mm > {TEMP_CEILING_C:g} °C; {len(hot)} via(s)/barrel(s) above the ceiling "
                   f"(equivalent 1 oz external-trace IPC-2152 estimate).")
    return out


@dataclass
class Result:
    grid: Grid
    layers: List[str]
    thickness_mm: Dict[str, float]
    coverage: Dict[str, np.ndarray]
    voltage: Dict[str, np.ndarray]       # V, NaN where no copper (relative to reference sink)
    k_amm: Dict[str, np.ndarray]         # |K| A/mm (current per unit width)
    j_amm2: Dict[str, np.ndarray]        # |J| A/mm^2
    jx: Dict[str, np.ndarray]            # signed J components for arrows (A/mm^2)
    jy: Dict[str, np.ndarray]
    p_wmm2: Dict[str, np.ndarray]        # dissipated power density W/mm^2
    contacts: List[ContactResult]
    vias: List[ViaResult]
    totals: Dict[str, float]
    hotspots: List[dict]
    warnings: List[str]
    info: Dict[str, object]
    settings: Settings
    nets: List[str]
    thickness_source: Dict[str, str] = field(default_factory=dict)   # layer -> stackup | manual ...
    plating_source: str = ""
    board_meta: Dict[str, str] = field(default_factory=dict)

    def v_min(self):
        vals = [np.nanmin(v) for v in self.voltage.values() if np.isfinite(v).any()]
        return min(vals) if vals else 0.0

    def drop_mv(self, layer: str) -> np.ndarray:
        """Voltage above the lowest point of the solved copper, in mV."""
        return (self.voltage[layer] - self.v_min()) * 1e3

    def value_at(self, layer: str, x: float, y: float) -> dict:
        j, i = self.grid.cell_of(x, y)
        if not (0 <= j < self.grid.ny and 0 <= i < self.grid.nx):
            return {}
        v = self.voltage[layer][j, i]
        if not np.isfinite(v):
            return {}
        return {"x": x, "y": y, "layer": layer, "v": float(v), "drop_mv": float((v - self.v_min()) * 1e3),
                "j": float(self.j_amm2[layer][j, i]), "k": float(self.k_amm[layer][j, i]),
                "p": float(self.p_wmm2[layer][j, i]), "coverage": float(self.coverage[layer][j, i])}


# ----------------------------------------------------------------------

def thickness_source(board: BoardSnapshot, name: str, st: Settings) -> str:
    """Where a layer's copper thickness comes from: 'stackup', 'manual (override)', 'manual (stackup ignored)' or
    'manual (no stackup thickness)'."""
    if name in st.thickness_override_um:
        return "manual (override)"
    lay = board.layer(name)
    if st.use_stackup_thickness and lay.from_stackup and lay.thickness_mm > 0:
        return "stackup"
    return "manual (stackup ignored)" if lay.from_stackup and not st.use_stackup_thickness else "manual (no stackup thickness)"


def plating_source(st: Settings) -> str:
    return ("assumed (default; KiCad stores no plating thickness)" if abs(st.plating_um - physics.DEFAULT_PLATING_UM) < 1e-9
            else "manual entry")


def _layer_thickness_mm(board: BoardSnapshot, name: str, st: Settings) -> float:
    if name in st.thickness_override_um:
        t = st.thickness_override_um[name] * 1e-3
    else:
        lay = board.layer(name)
        if st.use_stackup_thickness and lay.from_stackup and lay.thickness_mm > 0:
            t = lay.thickness_mm
        else:
            t = st.default_copper_um * 1e-3
    if not math.isfinite(t) or t <= 0:
        raise SolveError(f"copper thickness of {name} must be a finite number > 0, got {t * 1e3:g} um")
    return t


def rasterize(board: BoardSnapshot, nets: Sequence[str], st: Settings, grid: Optional[Grid] = None,
              extra_bbox=None):
    """Return (grid, {layer: coverage}) for the copper of `nets`."""
    sel = board.filter_nets(nets)
    bb = sel.bbox()
    if extra_bbox is not None:
        bb = (min(bb[0], extra_bbox[0]), min(bb[1], extra_bbox[1]), max(bb[2], extra_bbox[2]), max(bb[3], extra_bbox[3]))
    if grid is None:
        grid = Grid.around(bb, st.cell_mm, st.margin_mm)
    used_layers = set(t.layer for t in sel.tracks) | set(s.layer for s in sel.shapes)
    for v in sel.vias:
        used_layers.update(v.layers)
    layers = [l.name for l in board.layers if l.name in used_layers]
    if grid.nx * grid.ny * max(1, len(layers)) > st.max_cells:
        raise SolveError(
            f"grid too large: {grid.nx}x{grid.ny} cells x {len(layers)} layers at {st.cell_mm} mm. "
            f"Increase the cell size (try {st.cell_mm * math.sqrt(grid.nx*grid.ny*len(layers)/st.max_cells)*1.05:.3f} mm).")
    cov = {}
    for ln in layers:
        sm = SuperMask(grid, st.supersample)
        for s in sel.shapes:
            if s.layer == ln:
                for p in s.polys:
                    sm.add_polygon(p)
        for t in sel.tracks:
            if t.layer == ln:
                sm.add_capsule(t.x1, t.y1, t.x2, t.y2, t.width)
        cov[ln] = sm.coverage()
    return grid, cov, layers


def contact_coverage(c: Contact, grid: Grid, layer: str, ss: int) -> np.ndarray:
    sm = SuperMask(grid, ss)
    if c.polys.get(layer):
        for p in c.polys[layer]:
            sm.add_polygon(p)
    else:
        sm.add_disc(c.x, c.y, c.diameter)
    return sm.coverage()


SOLVERS = ("auto", "direct", "amg", "cg")


def _validate_settings(st: Settings) -> None:
    """Reject non-physical or non-finite solver settings with a SolveError (clean user-facing message)."""
    def finite(x):
        try:
            return math.isfinite(float(x))
        except (TypeError, ValueError):
            return False
    if not finite(st.cell_mm) or st.cell_mm <= 0:
        raise SolveError(f"cell size must be a finite number > 0 mm, got {st.cell_mm}")
    if not finite(st.default_copper_um) or st.default_copper_um <= 0:
        raise SolveError(f"copper thickness must be a finite number > 0 um, got {st.default_copper_um}")
    for ln, t in (st.thickness_override_um or {}).items():
        if not finite(t) or t <= 0:
            raise SolveError(f"copper thickness override for {ln} must be a finite number > 0 um, got {t}")
    if not finite(st.plating_um) or st.plating_um < 0:
        raise SolveError(f"via plating thickness must be a finite number >= 0 um, got {st.plating_um}")
    if st.solver not in SOLVERS:
        raise SolveError(f"unknown solver {st.solver!r}; choose one of {', '.join(SOLVERS)}")


def _narrowest_track_width_mm(board: BoardSnapshot, nets: Sequence[str]):
    """Smallest positive track/arc width on the selected nets, or None when the nets have no tracks."""
    keep = set(nets)
    widths = [t.width for t in board.tracks if t.net in keep and t.width > 0 and math.isfinite(t.width)]
    return min(widths) if widths else None


def solve(board: BoardSnapshot, nets: Sequence[str], contacts: Sequence[Contact], st: Optional[Settings] = None,
          progress=None, cancel=None) -> Result:
    st = st or Settings()
    t0 = time.perf_counter()
    warnings: List[str] = []
    info: Dict[str, object] = {}

    def prog(msg, pct=None):
        """Report a stage. Callbacks that accept (msg, pct) get the stage percent; older one-argument ones get msg."""
        if progress:
            try:
                progress(msg, pct)
            except TypeError:
                progress(msg)
        if cancel is not None and cancel():
            raise SolveCancelled(f"Solve cancelled ({msg})")

    _validate_settings(st)
    if not nets:
        raise SolveError("select at least one net")
    if not contacts:
        raise SolveError("place at least one source and one sink")
    for c in contacts:
        if not math.isfinite(c.current):
            raise SolveError(f"contact {c.name}: current must be a finite number, got {c.current}")
    src = [c for c in contacts if c.current > 0]
    snk = [c for c in contacts if c.current < 0]
    if not src or not snk:
        raise SolveError("need at least one source (+A) and one sink (-A)")
    I_src = sum(c.current for c in src)
    I_snk = -sum(c.current for c in snk)
    contacts = list(contacts)
    if abs(I_src - I_snk) > 1e-9 * max(I_src, I_snk, 1e-12):
        if st.balance == "normalize":
            k = I_src / I_snk
            contacts = [Contact(**{**asdict(c), "current": c.current * (k if c.current < 0 else 1.0)}) for c in contacts]
            warnings.append(f"sources {I_src:.4g} A != sinks {I_snk:.4g} A; sink currents scaled by {k:.4f} to balance")
        else:
            raise SolveError(f"currents do not balance: sources {I_src:.4g} A, sinks {I_snk:.4g} A "
                             f"(set Balance to \"Sinks follow sources\" or enable normalisation)")

    sigma = physics.sigma_at(st.temperature_c, st.sigma0, st.alpha)
    prog("meshing: rasterising copper", 10)
    # make sure circular contacts are inside the grid
    cb = None
    for c in contacts:
        if not c.polys:
            r = c.diameter / 2
            b = (c.x - r, c.y - r, c.x + r, c.y + r)
            cb = b if cb is None else (min(cb[0], b[0]), min(cb[1], b[1]), max(cb[2], b[2]), max(cb[3], b[3]))
    grid, cov, layers = rasterize(board, nets, st, extra_bbox=cb)
    t_r = time.perf_counter()
    h = grid.h
    thick = {ln: _layer_thickness_mm(board, ln, st) for ln in layers}
    tsrc = {ln: thickness_source(board, ln, st) for ln in layers}
    for ln in layers:
        if tsrc[ln] == "manual (no stackup thickness)":
            warnings.append(f"WARNING {ln}: the board stackup has no copper thickness for this layer; using the manual "
                            f"value {thick[ln]*1e3:.1f} um ({physics.um_to_oz(thick[ln]*1e3):.2f} oz)")
    if board.meta.get("stackup_warning"):
        warnings.append("WARNING " + board.meta["stackup_warning"])

    # ---- node numbering for copper cells
    idx = {}
    gcell = {}
    n = 0
    for ln in layers:
        f = cov[ln]
        act = f >= st.min_coverage
        a = -np.ones(f.shape, dtype=np.int64)
        k = int(act.sum())
        a[act] = np.arange(n, n + k)
        n += k
        idx[ln] = a
        gcell[ln] = np.where(act, f, 0.0) * sigma * (thick[ln] * 1e-3)   # siemens per square
    n_cells = n
    if n_cells == 0:
        raise SolveError("no copper found on the selected net(s) at this grid resolution")

    rows: List[np.ndarray] = []
    cols: List[np.ndarray] = []
    vals: List[np.ndarray] = []

    def add_edges(a, b, g):
        rows.append(a); cols.append(b); vals.append(g)

    prog("assembling conductance matrix", 35)
    for ln in layers:
        a = idx[ln]; g = gcell[ln]
        for (sa, sb) in (((slice(None), slice(0, -1)), (slice(None), slice(1, None))),
                         ((slice(0, -1), slice(None)), (slice(1, None), slice(None)))):
            ia = a[sa]; ib = a[sb]
            m = (ia >= 0) & (ib >= 0)
            g1 = g[sa][m]; g2 = g[sb][m]
            add_edges(ia[m], ib[m], 2 * g1 * g2 / (g1 + g2))

    # ---- vias
    lay_pos = {ln: i for i, ln in enumerate(layers)}
    zc = {}
    for l in board.layers:
        zc[l.name] = l.z_mm
    sel_vias = [v for v in board.vias if v.net in set(nets)]
    via_meta = []   # (via, [(layer, node)], [(node_a, node_b, G)])
    tp = st.plating_um * 1e-3
    xs_c, ys_c = grid.centers()
    for v in sel_vias:
        span = [ln for ln in v.layers if ln in lay_pos]
        if len(span) < 2:
            continue
        span.sort(key=lambda s: lay_pos[s])
        r_o = v.drill / 2.0
        r_i = 0.0 if v.filled else max(r_o - tp, 0.0)
        area_m2 = math.pi * (r_o ** 2 - r_i ** 2) * 1e-6
        if area_m2 <= 0:
            continue
        nodes = []
        r_link = max(v.diameter / 2.0, r_o + 0.5 * h, 0.75 * h)
        j0, i0 = grid.cell_of(v.x - r_link, v.y - r_link)
        j1, i1 = grid.cell_of(v.x + r_link, v.y + r_link)
        j0 = max(j0, 0); i0 = max(i0, 0); j1 = min(j1, grid.ny - 1); i1 = min(i1, grid.nx - 1)
        any_cu = False
        for ln in span:
            vn = n; n += 1
            nodes.append((ln, vn))
            if j1 < j0 or i1 < i0:
                continue
            sub = idx[ln][j0:j1 + 1, i0:i1 + 1]
            XX, YY = np.meshgrid(xs_c[i0:i1 + 1], ys_c[j0:j1 + 1])
            near = (sub >= 0) & ((XX - v.x) ** 2 + (YY - v.y) ** 2 <= r_link ** 2)
            if not near.any():
                # fall back to the nearest copper cell within one pad diameter
                d2 = (XX - v.x) ** 2 + (YY - v.y) ** 2
                d2 = np.where(sub >= 0, d2, np.inf)
                if np.isfinite(d2).any() and d2.min() <= (v.diameter / 2 + h) ** 2:
                    near = d2 == d2.min()
            if near.any():
                any_cu = True
                cells = sub[near]
                g = gcell[ln][j0:j1 + 1, i0:i1 + 1][near]
                add_edges(np.full(len(cells), vn), cells, st.via_link * g)
        segs = []
        for (la, na), (lb, nb) in zip(nodes[:-1], nodes[1:]):
            L_m = max(abs(zc.get(lb, 0) - zc.get(la, 0)), 1e-3) * 1e-3
            G = sigma * area_m2 / L_m
            add_edges(np.array([na]), np.array([nb]), np.array([G]))
            segs.append((na, nb, G))
        if not any_cu:
            continue
        via_meta.append((v, nodes, segs))

    # ---- contacts
    b_extra = {}
    contact_nodes = []    # per contact: list of nodes carrying its injection (for components)
    contact_super = []    # supernode or None
    contact_cells = []    # (layer, mask) for reporting/peak exclusion
    contact_info = []
    for c in contacts:
        c_layers = [ln for ln in c.layers if ln in idx]
        if not c_layers:
            raise SolveError(f"contact '{c.name}' is on layer(s) {', '.join(c.layers)} with no copper of the selected net")
        cells_all = []; w_all = []; g_all = []
        masks = []
        for ln in c_layers:
            fc = contact_coverage(c, grid, ln, st.supersample)
            m = (fc > 0.05) & (idx[ln] >= 0)
            masks.append((ln, m))
            if m.any():
                cells_all.append(idx[ln][m]); w_all.append((fc * cov[ln])[m]); g_all.append(gcell[ln][m] * fc[m])
        if not cells_all:
            raise SolveError(f"contact '{c.name}' at ({c.x:.2f}, {c.y:.2f}) mm does not touch copper of the selected "
                             f"net on {', '.join(c_layers)}")
        cells = np.concatenate(cells_all); w = np.concatenate(w_all); gl = np.concatenate(g_all)
        contact_cells.append(masks)
        if c.mode == "uniform":
            inj = c.current * w / w.sum()
            for node, val in zip(cells, inj):
                b_extra[int(node)] = b_extra.get(int(node), 0.0) + float(val)
            contact_super.append(None)
            contact_nodes.append(cells)
        else:
            sn = n; n += 1
            add_edges(np.full(len(cells), sn), cells, st.contact_link * gl)
            b_extra[sn] = b_extra.get(sn, 0.0) + c.current
            contact_super.append(sn)
            contact_nodes.append(np.array([sn]))
        contact_info.append((c, c_layers, len(cells)))

    N = n
    R = np.concatenate(rows); C = np.concatenate(cols); Vv = np.concatenate(vals)
    A = sp.coo_matrix((Vv, (R, C)), shape=(N, N)).tocsr()
    A = A + A.T
    deg = np.asarray(A.sum(axis=1)).ravel()
    Lap = (sp.diags(deg) - A).tocsr()
    b = np.zeros(N)
    for k, val in b_extra.items():
        b[k] += val

    # ---- connectivity
    ncomp, lab = connected_components(A, directed=False)
    comp_of_contact = [int(lab[cn[0]]) for cn in contact_nodes]
    keep_comps = sorted(set(comp_of_contact))
    for comp in keep_comps:
        members = [contacts[i] for i, cc in enumerate(comp_of_contact) if cc == comp]
        s = sum(m.current for m in members)
        if abs(s) > 1e-6 * max(I_src, 1e-12):
            others = [contacts[i].name for i, cc in enumerate(comp_of_contact) if cc != comp]
            raise SolveError("no conductive path between contacts: '"
                             + "', '".join(m.name for m in members)
                             + "' are isolated from '" + "', '".join(others) + "' "
                             f"(net current in that copper region {s:+.4g} A). Check the net selection, "
                             f"unfilled zones, or missing vias.")
    keep = np.isin(lab, keep_comps)
    # island statistics (copper cells only)
    isl_cells = int((~keep[:n_cells]).sum())
    comp_sizes = np.bincount(lab[:n_cells], minlength=ncomp)
    n_islands = int(sum(1 for c_ in range(ncomp) if c_ not in keep_comps and comp_sizes[c_] > 0))
    if isl_cells:
        warnings.append(f"{n_islands} copper island(s) not connected to any contact were excluded "
                        f"({isl_cells * h * h:.1f} mm^2 of cell area)")
    info["islands"] = n_islands
    info["island_area_mm2"] = isl_cells * h * h

    # ---- ground one node per kept component (largest sink)
    ground = []
    for comp in keep_comps:
        best = None
        for i, cc in enumerate(comp_of_contact):
            if cc == comp and contacts[i].current < 0:
                if best is None or contacts[i].current < contacts[best].current:
                    best = i
        ground.append(int(contact_nodes[best][0]))
    free = keep.copy()
    free[ground] = False
    fi = np.nonzero(free)[0]
    Lr = Lap[fi][:, fi].tocsr()
    br = b[fi]
    t_b = time.perf_counter()
    prog(f"solving {len(fi):,} unknowns", 60)
    method = st.solver
    if method == "auto":
        method = "direct" if len(fi) <= st.direct_limit else "amg"
    x = None
    if method == "amg":
        try:
            import pyamg  # optional
            ml = pyamg.smoothed_aggregation_solver(Lr, symmetry="hermitian", max_coarse=500)
            res = []
            x = ml.solve(br, tol=1e-10, accel="cg", maxiter=400, residuals=res)
            info["iterations"] = len(res)
        except ImportError:
            method = "direct" if len(fi) <= 3 * st.direct_limit else "cg"
            warnings.append("pyamg not installed; falling back to " + method)
    if x is None and method == "cg":
        d = Lr.diagonal()
        M = sp.diags(1.0 / d)
        x, it = spla.cg(Lr, br, M=M, rtol=1e-10, maxiter=20000)
        if it != 0:
            warnings.append("CG did not fully converge; results may be inaccurate (install pyamg)")
    if x is None:
        method = "direct"
        x = spla.spsolve(Lr.tocsc(), br, permc_spec="COLAMD")
    info["method"] = method
    V = np.full(N, np.nan)
    V[keep] = 0.0
    V[fi] = x
    resid = float(np.linalg.norm(Lr @ x - br) / max(np.linalg.norm(br), 1e-30))
    info["relative_residual"] = resid
    t_s = time.perf_counter()

    # ---- post-processing per layer
    prog("post-processing", 90)
    volt = {}; kmap = {}; jmap = {}; jxm = {}; jym = {}; pmap = {}
    P_planes = 0.0
    for ln in layers:
        a = idx[ln]; g = gcell[ln]
        act = (a >= 0)
        Vl = np.full(a.shape, np.nan)
        Vl[act] = V[a[act]]
        volt[ln] = Vl
        Ix = np.zeros((a.shape[0], a.shape[1] + 1))   # current through x faces, +x direction
        Iy = np.zeros((a.shape[0] + 1, a.shape[1]))   # +y (down)
        P = np.zeros(a.shape)
        # x faces
        ia, ib = a[:, :-1], a[:, 1:]
        m = (ia >= 0) & (ib >= 0)
        g1, g2 = g[:, :-1], g[:, 1:]
        with np.errstate(invalid="ignore", divide="ignore"):
            G = np.where(m, 2 * g1 * g2 / np.where(m, g1 + g2, 1.0), 0.0)
        dV = np.where(m, np.nan_to_num(Vl[:, :-1]) - np.nan_to_num(Vl[:, 1:]), 0.0)
        Ix[:, 1:-1] = G * dV
        pf = G * dV ** 2
        P[:, :-1] += pf / 2; P[:, 1:] += pf / 2
        ia, ib = a[:-1, :], a[1:, :]
        m = (ia >= 0) & (ib >= 0)
        g1, g2 = g[:-1, :], g[1:, :]
        with np.errstate(invalid="ignore", divide="ignore"):
            G = np.where(m, 2 * g1 * g2 / np.where(m, g1 + g2, 1.0), 0.0)
        dV = np.where(m, np.nan_to_num(Vl[:-1, :]) - np.nan_to_num(Vl[1:, :]), 0.0)
        Iy[1:-1, :] = G * dV
        pf = G * dV ** 2
        P[:-1, :] += pf / 2; P[1:, :] += pf / 2
        Kx = (Ix[:, :-1] + Ix[:, 1:]) / 2 / h      # A/mm
        Ky = (Iy[:-1, :] + Iy[1:, :]) / 2 / h
        K = np.hypot(Kx, Ky)
        fcap = np.maximum(cov[ln], st.j_floor_coverage)
        t_mm = thick[ln]
        J = K / (t_mm * fcap)
        nanm = ~act | ~np.isfinite(Vl)
        for arr in (K, J, P):
            arr[nanm] = np.nan
        kmap[ln] = K
        jmap[ln] = J
        jxm[ln] = np.where(nanm, np.nan, Kx / (t_mm * fcap))
        jym[ln] = np.where(nanm, np.nan, Ky / (t_mm * fcap))
        pmap[ln] = P / (h * h)
        P_planes += float(np.nansum(P))

    # ---- vias
    vres = []
    P_vias = 0.0
    for v, nodes, segs in via_meta:
        if not np.isfinite(V[nodes[0][1]]):
            continue
        Imax = 0.0; Pv = 0.0; Rt = 0.0
        for na, nb, G in segs:
            I = G * (V[na] - V[nb])
            Imax = max(Imax, abs(I)); Pv += G * (V[na] - V[nb]) ** 2; Rt += 1.0 / G
        P_vias += Pv
        area = via_barrel_area_mm2(v.drill, st.plating_um, bool(v.filled))
        jb = float(Imax) / area if area > 0 else 0.0
        vres.append(ViaResult(v.x, v.y, v.net, v.kind, v.drill, [l for l, _ in nodes], float(Imax), float(Rt), float(Pv),
                              v.ref, v.diameter, bool(v.filled), float(area), float(jb), via_delta_t_c(float(Imax), area)))
    vres.sort(key=lambda r: -r.current)
    warnings.extend(via_warnings(vres, st.temperature_c))

    # ---- contacts
    cres = []
    for (c, c_layers, ncell), sn, cn, masks in zip(contact_info, contact_super, contact_nodes, contact_cells):
        if sn is not None:
            vc = float(V[sn])
        else:
            vc = float(np.nanmean(V[cn]))
        cres.append(ContactResult(c.name, c.current, vc, c_layers, ncell))
    total_in = float(sum(c.current for c in contacts if c.current > 0))
    P_total = float(np.nansum([cr.current * cr.voltage for cr in cres]))
    vsrc = max(cr.voltage for cr in cres if cr.current > 0)
    vsnk = min(cr.voltage for cr in cres if cr.current < 0)
    dV_total = vsrc - vsnk
    # peak |J| excluding cells under contacts (current crowding at an ideal contact edge is a model artefact).
    # The DANGER/CAUTION banner uses a mesh-robust disc average of |J|, not the raw peak (a singularity at
    # sharp inner corners). The 99th-percentile |J| is reported alongside; raw peak stays in the report.
    jpk = 0.0; jpk_all = 0.0; jpk_loc = None
    jdisc = 0.0; jdisc_loc = None
    p99_parts = []
    r_disc = float(st.j_avg_disc_mm)
    for li, ln in enumerate(layers):
        J = jmap[ln]
        if not np.isfinite(J).any():
            continue
        jpk_all = max(jpk_all, float(np.nanmax(J)))
        cm = np.zeros(J.shape, dtype=bool)
        for masks in contact_cells:
            for l2, m in masks:
                if l2 == ln:
                    cm |= m
        # dilate by one cell
        cmd = cm.copy()
        cmd[1:, :] |= cm[:-1, :]; cmd[:-1, :] |= cm[1:, :]; cmd[:, 1:] |= cm[:, :-1]; cmd[:, :-1] |= cm[:, 1:]
        Jx = np.where(cmd, np.nan, J)
        if np.isfinite(Jx).any():
            mx = float(np.nanmax(Jx))
            if mx > jpk:
                jpk = mx
                jj, ii = np.unravel_index(np.nanargmax(Jx), Jx.shape)
                jpk_loc = (ln, float(xs_c[ii]), float(ys_c[jj]))
            w = np.where(np.isfinite(Jx), cov[ln], 0.0)
            avg = _disc_average(Jx, w, h, r_disc)
            if np.isfinite(avg).any():
                mxd = float(np.nanmax(avg))
                if mxd > jdisc:
                    jdisc = mxd
                    jj, ii = np.unravel_index(np.nanargmax(avg), avg.shape)
                    jdisc_loc = (ln, float(xs_c[ii]), float(ys_c[jj]))
            p99_parts.append(Jx[np.isfinite(Jx)])
    j_p99 = float(np.percentile(np.concatenate(p99_parts), 99)) if p99_parts else 0.0
    hotspots = _hotspots(jmap, grid, layers, contact_cells)
    totals = {
        "current_a": total_in,
        "delta_v": float(dV_total),
        "r_eff_ohm": float(dV_total / total_in) if total_in else float("nan"),
        "r_power_ohm": float(P_total / total_in ** 2) if total_in else float("nan"),
        "power_w": P_total,
        "power_copper_w": P_planes + P_vias,
        "power_planes_w": P_planes,
        "power_vias_w": P_vias,
        "j_peak_amm2": jpk,
        "j_peak_incl_contacts_amm2": jpk_all,
        "j_disc_amm2": jdisc,
        "j_disc_radius_mm": r_disc,
        "j_p99_amm2": j_p99,
        "k_peak_amm": float(max(np.nanmax(k) for k in kmap.values() if np.isfinite(k).any())),
        "sigma_s_per_m": sigma,
        "rho_ohm_m": 1.0 / sigma,
    }
    if jpk_loc:
        totals["j_peak_layer"] = jpk_loc[0]; totals["j_peak_x"] = jpk_loc[1]; totals["j_peak_y"] = jpk_loc[2]
    if jdisc_loc:
        totals["j_disc_layer"] = jdisc_loc[0]; totals["j_disc_x"] = jdisc_loc[1]; totals["j_disc_y"] = jdisc_loc[2]
    j_warn = jdisc
    h_txt = f"grid h={h:g} mm"
    p99_txt = f"99th-pct |J| {j_p99:.1f} A/mm²"
    if j_warn > physics.J_DANGER_A_MM2:
        warnings.append(
            f"DANGER: Disc-avg |J| ({r_disc:g} mm radius) {j_warn:.1f} A/mm² > {physics.J_DANGER_A_MM2:.0f} A/mm² "
            f"({h_txt}; {p99_txt}). Estimated current density is very high for this copper thickness. "
            f"Risk of excessive heating. Peak |J| {jpk:.1f} A/mm² is mesh-dependent."
        )
    elif j_warn > physics.J_CAUTION_A_MM2:
        warnings.append(
            f"CAUTION: Disc-avg |J| ({r_disc:g} mm radius) {j_warn:.1f} A/mm² > {physics.J_CAUTION_A_MM2:.0f} A/mm² "
            f"({h_txt}; {p99_txt}). Peak |J| {jpk:.1f} A/mm² is mesh-dependent."
        )
    Vk = np.nan_to_num(np.where(keep, V, 0.0))
    P_quad = float(Vk @ (Lap @ Vk))
    cu_area = sum(float(np.nansum(cov[ln][idx[ln] >= 0])) * h * h for ln in layers)
    info.update({
        "n_cells": n_cells, "n_nodes": N, "n_unknowns": int(len(fi)), "grid": [grid.nx, grid.ny], "cell_mm": h,
        "layers": layers, "t_raster_s": t_r - t0, "t_build_s": t_b - t_r, "t_solve_s": t_s - t_b,
        "t_total_s": time.perf_counter() - t0, "n_vias": len(vres), "copper_area_mm2": cu_area,
        "energy_balance_err": float(abs(P_total - P_quad) / max(P_total, 1e-30)),
        "power_links_w": float(P_quad - P_planes - P_vias),
    })
    if cu_area > 0 and P_total / cu_area > 0.01:
        warnings.append(f"power density {P_total / cu_area * 100:.2f} W/cm^2 averaged over the solved copper is high; "
                        f"check temperature rise (IPC-2152)")
    narrow = _narrowest_track_width_mm(board, nets)
    if narrow is not None and h > narrow * (1 + 1e-9):
        warnings.append(
            f"WARNING: grid cell {h:g} mm is coarser than the narrowest track on the solved net(s) "
            f"({narrow:g} mm). Thin copper can be widened or dropped by the raster, so resistance and |J| "
            f"may be wrong (often resistance too low). Use --cell {narrow / 2:g} mm or smaller.")
    return Result(grid=grid, layers=layers, thickness_mm=thick, coverage=cov, voltage=volt, k_amm=kmap, j_amm2=jmap,
                  jx=jxm, jy=jym, p_wmm2=pmap, contacts=cres, vias=vres, totals=totals, hotspots=hotspots,
                  warnings=warnings, info=info, settings=st, nets=list(nets),
                  thickness_source=tsrc, plating_source=plating_source(st), board_meta=dict(board.meta))



def _disc_kernel(h: float, radius_mm: float) -> np.ndarray:
    """Boolean disc of the given radius, in grid cells (cell centres)."""
    r = max(float(radius_mm), 0.0) / max(float(h), 1e-30)
    n = int(math.floor(r + 1e-12))
    yy, xx = np.ogrid[-n:n + 1, -n:n + 1]
    return (xx * xx + yy * yy <= r * r + 1e-12).astype(np.float64)


def _disc_average(J: np.ndarray, weight: np.ndarray, h: float, radius_mm: float) -> np.ndarray:
    """Coverage-weighted average of |J| over a disc of radius `radius_mm`, in mm.

    Cells with zero weight (no copper, or excluded) do not contribute to the
    average. The result is NaN where the centre cell itself has zero weight.
    """
    from scipy.signal import fftconvolve
    w = np.where(np.isfinite(J), np.maximum(weight, 0.0), 0.0)
    kern = _disc_kernel(h, radius_mm)
    num = fftconvolve(np.nan_to_num(J, nan=0.0) * w, kern, mode="same")
    den = fftconvolve(w, kern, mode="same")
    avg = np.full(J.shape, np.nan, dtype=float)
    ok = den > 1e-15
    avg[ok] = num[ok] / den[ok]
    avg[w <= 0] = np.nan
    return avg


def _hotspots(jmap, grid, layers, contact_cells, k=6, sep_mm=1.5):
    cand = []
    xs, ys = grid.centers()
    for ln in layers:
        J = jmap[ln]
        if not np.isfinite(J).any():
            continue
        flat = np.where(np.isfinite(J), J, -1).ravel()
        top = np.argpartition(flat, -min(400, flat.size))[-min(400, flat.size):]
        for t in top:
            if flat[t] <= 0:
                continue
            jj, ii = divmod(int(t), J.shape[1])
            under = any(m[jj, ii] for masks in contact_cells for l2, m in masks if l2 == ln)
            cand.append((float(flat[t]), ln, float(xs[ii]), float(ys[jj]), under))
    cand.sort(key=lambda c: -c[0])
    out = []
    for j, ln, x, y, under in cand:
        if all((ln != o["layer"]) or math.hypot(x - o["x"], y - o["y"]) > sep_mm for o in out):
            out.append({"j_amm2": j, "layer": ln, "x": x, "y": y, "at_contact": under})
        if len(out) >= k:
            break
    return out
