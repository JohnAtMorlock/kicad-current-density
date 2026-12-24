"""Adapter: KiCad SWIG `pcbnew` board -> BoardSnapshot (KiCad 9.x and 10.x).

The SWIG bindings are deprecated (removed in KiCad 11); see kicad_ipc.py for
the IPC-API adapter.  Only this module imports pcbnew.
"""
from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Optional, Sequence, Tuple

import pcbnew

from .geometry import BoardSnapshot, Contact, Layer, Pad, Shape, Track, Via, circle_ring
from .stackup import read_stackup
from . import physics

NM = 1e-6   # nm -> mm
MAX_ERR_NM = 5000   # 5 um polygonisation error for pads


def _pt(p):
    return (p.x * NM, p.y * NM)


def polyset_to_polys(ps) -> List[list]:
    out = []
    for i in range(ps.OutlineCount()):
        rings = []
        ol = ps.Outline(i)
        rings.append([_pt(ol.CPoint(k)) for k in range(ol.PointCount())])
        for hI in range(ps.HoleCount(i)):
            hl = ps.Hole(i, hI)
            rings.append([_pt(hl.CPoint(k)) for k in range(hl.PointCount())])
        out.append(rings)
    return out


def _item_poly(item, layer) -> List[list]:
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, MAX_ERR_NM, pcbnew.ERROR_INSIDE)
    return polyset_to_polys(ps)


def copper_layers(board) -> List[Tuple[int, str]]:
    ids = list(board.GetEnabledLayers().CuStack())
    return [(i, board.GetLayerName(i)) for i in ids]


def board_layers(board, default_um: float = physics.DEFAULT_COPPER_UM) -> Tuple[List[Layer], float]:
    cu = copper_layers(board)
    ds = board.GetDesignSettings()
    bt = ds.GetBoardThickness() * NM
    st = read_stackup(board.GetFileName()) if board.GetFileName() else None
    layers = []
    if st and ds.m_HasStackup:
        m = {n: (t, z) for n, t, z in st["copper"]}
        for i, (lid, name) in enumerate(cu):
            std = board.GetStandardLayerName(lid) if hasattr(board, "GetStandardLayerName") else name
            t, z = m.get(name, m.get(std, (0.0, None)))
            if z is None:
                z = bt * i / max(len(cu) - 1, 1)
            layers.append(Layer(name, t if t > 0 else default_um * 1e-3, z, from_stackup=t > 0))
        bt = st.get("board_mm", bt) or bt
    else:
        for i, (lid, name) in enumerate(cu):
            layers.append(Layer(name, default_um * 1e-3, bt * i / max(len(cu) - 1, 1), from_stackup=False))
    return layers, bt


def _board_fill_default(board) -> bool:
    """Board Setup > Board Stackup > Via Protection default 'filling' (design settings m_FillVias)."""
    try:
        return bool(board.GetDesignSettings().m_FillVias)
    except Exception:
        return False


def via_filled(item, board=None) -> bool:
    """True when KiCad marks the via (or plated pad hole) barrel as filled.

    KiCad 10 stores per-via via-protection features.  PCB_VIA.GetFillingMode() is FILLING_MODE_FILLED (1),
    FILLING_MODE_NOT_FILLED (2) or FILLING_MODE_FROM_BOARD (0, follow the board default).  The resolved flag
    GetPrimaryDrillFilledFlag() is False for FROM_BOARD even when the board default is 'filled', so FROM_BOARD is
    resolved here from the board default.  Tenting, plugging, covering and capping do not fill the barrel and are
    ignored.  KiCad 9 and older have no filling API: vias are reported unfilled (False).
    """
    try:
        get_mode = getattr(item, "GetFillingMode", None)
        if get_mode is not None:
            mode = int(get_mode())
            filled_mode = int(getattr(pcbnew, "FILLING_MODE_FILLED", 1))
            from_board = int(getattr(pcbnew, "FILLING_MODE_FROM_BOARD", 0))
            if mode == filled_mode:
                return True
            if mode == from_board:
                return _board_fill_default(board) if board is not None else False
            return False
        flag = getattr(item, "GetPrimaryDrillFilledFlag", None)
        if flag is not None:
            return bool(flag())
    except Exception:
        return False
    return False


def snapshot(board, nets: Optional[Sequence[str]] = None, include_pads: bool = True) -> BoardSnapshot:
    """Extract copper of `nets` (all nets if None) as built: tracks, arcs, zone fills, pads, vias."""
    keep = set(nets) if nets else None
    layers, bt = board_layers(board)
    cu = copper_layers(board)
    lname = dict(cu)
    order = [lid for lid, _ in cu]
    pos = {lid: k for k, lid in enumerate(order)}
    snap = BoardSnapshot(name=os.path.basename(board.GetFileName() or "board"), layers=layers,
                         board_thickness_mm=bt, source=board.GetFileName() or "")
    netnames = set()

    def want(n):
        return n and (keep is None or n in keep)

    for t in board.GetTracks():
        cls = t.GetClass()
        net = t.GetNetname()
        if not want(net):
            continue
        netnames.add(net)
        if cls == "PCB_VIA":
            top, bot = t.TopLayer(), t.BottomLayer()
            a, b = sorted((pos.get(top, 0), pos.get(bot, len(order) - 1)))
            span = [lname[order[k]] for k in range(a, b + 1)]
            vt = t.GetViaType()
            kind = {pcbnew.VIATYPE_THROUGH: "through", pcbnew.VIATYPE_MICROVIA: "micro"}.get(vt, "blind")
            if kind == "blind" and 0 < a and b < len(order) - 1:
                kind = "buried"
            try:
                dia = t.GetWidth(top) * NM
            except TypeError:
                dia = t.GetWidth() * NM
            x, y = _pt(t.GetPosition())
            snap.vias.append(Via(x, y, t.GetDrillValue() * NM, dia, span, net, kind, filled=via_filled(t, board)))
            for k in range(a, b + 1):
                lid = order[k]
                if t.FlashLayer(lid):
                    try:
                        d = t.GetWidth(lid) * NM
                    except TypeError:
                        d = dia
                    snap.shapes.append(Shape(lname[lid], net, [[circle_ring(x, y, d / 2, 24)]], "via"))
        elif cls == "PCB_ARC":
            lid = t.GetLayer()
            if lid not in lname:
                continue
            s, m, e = _pt(t.GetStart()), _pt(t.GetMid()), _pt(t.GetEnd())
            pts = _arc3(s, m, e)
            for p, q in zip(pts[:-1], pts[1:]):
                snap.tracks.append(Track(lname[lid], net, p[0], p[1], q[0], q[1], t.GetWidth() * NM, "arc"))
        else:
            lid = t.GetLayer()
            if lid not in lname:
                continue
            (x1, y1), (x2, y2) = _pt(t.GetStart()), _pt(t.GetEnd())
            snap.tracks.append(Track(lname[lid], net, x1, y1, x2, y2, t.GetWidth() * NM))

    for z in board.Zones():
        if z.GetIsRuleArea():
            continue
        net = z.GetNetname()
        if not want(net):
            continue
        for lid in z.GetLayerSet().CuStack():
            if lid not in lname or not z.HasFilledPolysForLayer(lid):
                continue
            polys = polyset_to_polys(z.GetFilledPolysList(lid))
            if polys:
                netnames.add(net)
                snap.shapes.append(Shape(lname[lid], net, polys, "zone", z.GetZoneName() or ""))

    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            net = pad.GetNetname()
            if not want(net):
                continue
            netnames.add(net)
            x, y = _pt(pad.GetPosition())
            pl = [lname[l] for l in pad.GetLayerSet().CuStack() if l in lname]
            polys = {}
            for lid in pad.GetLayerSet().CuStack():
                if lid in lname and pad.FlashLayer(lid):
                    p = _item_poly(pad, lid)
                    if p:
                        polys[lname[lid]] = p
                        snap.shapes.append(Shape(lname[lid], net, p, "pad", f"{ref}.{pad.GetNumber()}"))
            drill = 0.0
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                ds = pad.GetDrillSize()
                drill = min(ds.x, ds.y) * NM
                if drill > 0 and len(pl) >= 2:
                    pl_sorted = sorted(pl, key=lambda n: [nm for _, nm in cu].index(n))
                    snap.vias.append(Via(x, y, drill, drill, pl_sorted, net, "pth", f"{ref}.{pad.GetNumber()}",
                                        filled=via_filled(pad, board)))
            if include_pads:
                snap.pads.append(Pad(ref, str(pad.GetNumber()), net, x, y, pl, polys, drill))

    for d in board.GetDrawings():
        if d.GetClass() != "PCB_SHAPE":
            continue
        lid = d.GetLayer()
        if lid not in lname:
            continue
        net = d.GetNetname() if hasattr(d, "GetNetname") else ""
        if not want(net):
            continue
        p = _item_poly(d, lid)
        if p:
            netnames.add(net)
            snap.shapes.append(Shape(lname[lid], net, p, "graphic"))

    snap.nets = sorted(netnames)
    snap.meta["kicad_version"] = pcbnew.Version()
    snap.meta["adapter"] = "swig"
    from . import projectinfo
    vd = projectinfo.read_via_defs(board.GetFileName())
    if vd:
        snap.meta["via_defs"] = json.dumps(vd)
    try:
        if board.GetFileName() and board.IsModified():
            snap.meta["stackup_warning"] = ("the board has unsaved changes; the stackup thickness is read from the saved "
                                            "file, so save the board after editing Board Setup > Physical Stackup")
    except Exception:
        pass
    return snap


def _arc3(s, m, e, max_err=0.005):
    from .kicad_arc import arc3
    return arc3(s, m, e, max_err)


# ----------------------------------------------------------------------
# selection -> contacts

def selected_contacts(board, snap: BoardSnapshot, net: Optional[str] = None, default_current: float = 1.0,
                      diameter: float = 1.0) -> List[Contact]:
    """Build contacts from selected pads, vias and footprints. Currents default to 0 (user sets them)."""
    out: List[Contact] = []
    cu = copper_layers(board)
    lname = dict(cu)
    for fp in board.GetFootprints():
        fp_sel = fp.IsSelected()
        pads = [p for p in fp.Pads() if (fp_sel or p.IsSelected()) and (net is None or p.GetNetname() == net)]
        if not pads:
            continue
        if fp_sel and len(pads) > 1:
            polys: Dict[str, list] = {}
            layers = set()
            for p in pads:
                for lid in p.GetLayerSet().CuStack():
                    if lid in lname and p.FlashLayer(lid):
                        polys.setdefault(lname[lid], []).extend(_item_poly(p, lid))
                        layers.add(lname[lid])
            x, y = _pt(fp.GetPosition())
            out.append(Contact(f"{fp.GetReference()} ({pads[0].GetNetname()})", 0.0,
                               [l for _, l in cu if l in layers], x, y, diameter, polys))
        else:
            for p in pads:
                polys = {}
                for lid in p.GetLayerSet().CuStack():
                    if lid in lname and p.FlashLayer(lid):
                        polys[lname[lid]] = _item_poly(p, lid)
                x, y = _pt(p.GetPosition())
                out.append(Contact(f"{fp.GetReference()}.{p.GetNumber()}", 0.0, list(polys.keys()), x, y, diameter, polys))
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA" and t.IsSelected() and (net is None or t.GetNetname() == net):
            x, y = _pt(t.GetPosition())
            v = next((v for v in snap.vias if abs(v.x - x) < 1e-6 and abs(v.y - y) < 1e-6), None)
            layers = v.layers if v else [cu[0][1], cu[-1][1]]
            out.append(Contact(f"via@{x:.2f},{y:.2f}", 0.0, layers, x, y, (v.diameter if v else diameter)))
    return out


def selected_nets(board) -> List[str]:
    """Nets of the selection, most common first (a net shared by every selected footprint wins)."""
    from collections import Counter
    cnt = Counter()
    for fp in board.GetFootprints():
        nets = set()
        for p in fp.Pads():
            if (p.IsSelected() or fp.IsSelected()) and p.GetNetname():
                nets.add(p.GetNetname())
        cnt.update(nets)
    for t in board.GetTracks():
        if t.IsSelected() and t.GetNetname():
            cnt[t.GetNetname()] += 1
    for z in board.Zones():
        if z.IsSelected() and z.GetNetname():
            cnt[z.GetNetname()] += 1
    return [n for n, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))]
