"""Adapter: KiCad IPC API (kicad-python / kipy) -> BoardSnapshot.  KiCad 9.0+, 10.x, 11.

Works with a running KiCad PCB editor (API server enabled in Preferences > Plugins).
This is the forward path: KiCad 11 removes the SWIG bindings.
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Sequence

from .geometry import BoardSnapshot, Contact, Layer, Pad, Shape, Track, Via, circle_ring
from . import physics

NM = 1e-6


def _lname(board, lid) -> str:
    try:
        n = board.get_layer_name(lid)
        if n:
            return n
    except Exception:
        pass
    from kipy.proto.board.board_types_pb2 import BoardLayer
    n = BoardLayer.Name(lid)
    return n[3:].replace("_", ".") if n.startswith("BL_") else n


def _pts_from_polyline(pl, max_err=0.005):
    pts = []
    for node in pl:
        if getattr(node, "has_point", False) and node.has_point:
            pts.append((node.point.x * NM, node.point.y * NM))
        elif getattr(node, "has_arc", False) and node.has_arc:
            a = node.arc
            from .kicad_arc import arc3
            pts.extend(arc3((a.start.x * NM, a.start.y * NM), (a.mid.x * NM, a.mid.y * NM), (a.end.x * NM, a.end.y * NM), max_err))
    return pts


def _poly(pwh) -> list:
    rings = [_pts_from_polyline(pwh.outline)]
    for h in pwh.holes:
        rings.append(_pts_from_polyline(h))
    return rings


def copper_stack(board):
    """[(layer_id, name, thickness_mm, z_mm, from_stackup)] top to bottom, and board thickness."""
    from kipy.proto.board.board_pb2 import BoardStackupLayerType
    out = []
    z = 0.0
    try:
        st = board.get_stackup()
        for l in st.layers:
            th = l.thickness * NM
            if l.type == BoardStackupLayerType.BSLT_COPPER:
                out.append((l.layer, _lname(board, l.layer), th, z + th / 2, th > 0))
                z += th
            elif l.type == BoardStackupLayerType.BSLT_DIELECTRIC:
                z += th
    except Exception:
        out = []
    if not out:
        n = board.get_copper_layer_count()
        from kipy.proto.board.board_types_pb2 import BoardLayer
        ids = [BoardLayer.BL_F_Cu] + [getattr(BoardLayer, f"BL_In{i}_Cu") for i in range(1, n - 1)] + [BoardLayer.BL_B_Cu]
        out = [(lid, _lname(board, lid), physics.DEFAULT_COPPER_UM * 1e-3, 1.6 * i / max(n - 1, 1), False)
               for i, lid in enumerate(ids)]
        z = 1.6
    return out, z


def via_filled(item, board=None) -> bool:
    """True when the IPC API marks the via (or plated pad hole) barrel as filled.

    kicad-python exposes the drill filling as padstack.drill.filled (ViaDrillFillingMode):
    VDFM_FILLED (1), VDFM_UNFILLED (2), VDFM_FROM_DESIGN_RULES (3) or VDFM_UNKNOWN (0).  FROM_DESIGN_RULES follows
    the board default; the IPC API does not expose that default, so the saved .kicad_pcb next to the board is read
    when its path is known, otherwise such a via is reported unfilled.  Tenting, plugging, covering and capping do
    not fill the barrel and are ignored.  Older API versions without the field: False.
    """
    try:
        mode = item.padstack.drill.filled
    except Exception:
        return False
    try:
        mode = int(mode)
    except (TypeError, ValueError):
        return bool(mode) if isinstance(mode, bool) else False
    if mode == 1:
        return True
    if mode == 3 and board is not None:
        try:
            path = board.document.project.path
            name = board.name if hasattr(board, "name") else ""
        except Exception:
            return False
        from .stackup import read_via_fill_default
        for cand in ([os.path.join(path, name)] if path and name else []) + ([path] if path and path.endswith(".kicad_pcb") else []):
            d = read_via_fill_default(cand)
            if d is not None:
                return d
    return False


def snapshot(board, nets: Optional[Sequence[str]] = None) -> BoardSnapshot:
    keep = set(nets) if nets else None
    stack, bt = copper_stack(board)
    lname = {lid: nm for lid, nm, *_ in stack}
    order = [lid for lid, *_ in stack]
    pos = {lid: i for i, lid in enumerate(order)}
    layers = [Layer(nm, th if th > 0 else physics.DEFAULT_COPPER_UM * 1e-3, z, fs) for _, nm, th, z, fs in stack]
    snap = BoardSnapshot(name=os.path.basename(getattr(board, "name", "board") or "board"), layers=layers,
                         board_thickness_mm=bt, source=getattr(board, "name", ""))
    netnames = set()

    def want(n):
        return n and (keep is None or n in keep)

    from kipy.board_types import Track as KTrack, ArcTrack as KArc
    for t in board.get_tracks():
        net = t.net.name
        if not want(net) or t.layer not in lname:
            continue
        netnames.add(net)
        if isinstance(t, KArc):
            from .kicad_arc import arc3
            pts = arc3((t.start.x * NM, t.start.y * NM), (t.mid.x * NM, t.mid.y * NM), (t.end.x * NM, t.end.y * NM))
            for p, q in zip(pts[:-1], pts[1:]):
                snap.tracks.append(Track(lname[t.layer], net, p[0], p[1], q[0], q[1], t.width * NM, "arc"))
        else:
            snap.tracks.append(Track(lname[t.layer], net, t.start.x * NM, t.start.y * NM, t.end.x * NM, t.end.y * NM,
                                     t.width * NM))
    for v in board.get_vias():
        net = v.net.name
        if not want(net):
            continue
        netnames.add(net)
        d = v.padstack.drill
        a, b = sorted((pos.get(d.start_layer, 0), pos.get(d.end_layer, len(order) - 1)))
        span = [lname[order[k]] for k in range(a, b + 1)]
        from kipy.proto.board.board_types_pb2 import ViaType
        kind = {ViaType.VT_THROUGH: "through", ViaType.VT_MICRO: "micro"}.get(v.type, "blind")
        if kind == "blind" and 0 < a and b < len(order) - 1:
            kind = "buried"
        x, y = v.position.x * NM, v.position.y * NM
        dia = v.diameter * NM
        snap.vias.append(Via(x, y, v.drill_diameter * NM, dia, span, net, kind, filled=via_filled(v, board)))
        for nm in span:
            snap.shapes.append(Shape(nm, net, [[circle_ring(x, y, dia / 2, 24)]], "via"))
    for z in board.get_zones():
        if z.is_rule_area():
            continue
        net = z.net.name if hasattr(z, "net") and z.net else ""
        if not want(net):
            continue
        for lid, polys in z.filled_polygons.items():
            if lid not in lname or not polys:
                continue
            netnames.add(net)
            snap.shapes.append(Shape(lname[lid], net, [_poly(p) for p in polys], "zone", getattr(z, "name", "")))
    for fp in board.get_footprints():
        ref = fp.reference_field.text.value
        pads = [p for p in fp.definition.pads if want(p.net.name)]
        if not pads:
            continue
        per_layer: Dict[str, list] = {}
        for lid in order:
            try:
                shapes = board.get_pad_shapes_as_polygons(pads, lid)
            except Exception:
                shapes = [None] * len(pads)
            for p, s in zip(pads, shapes):
                if s is not None:
                    per_layer.setdefault(p.number + "\0" + str(id(p)), {})[lname[lid]] = [_poly(s)]
        for p in pads:
            net = p.net.name
            netnames.add(net)
            polys = per_layer.get(p.number + "\0" + str(id(p)), {})
            x, y = p.position.x * NM, p.position.y * NM
            for nm, pl in polys.items():
                snap.shapes.append(Shape(nm, net, pl, "pad", f"{ref}.{p.number}"))
            drill = 0.0
            try:
                dd = p.padstack.drill.diameter
                drill = min(dd.x, dd.y) * NM
            except Exception:
                pass
            pl_sorted = [nm for _, nm, *_ in stack if nm in polys]
            if drill > 0 and len(pl_sorted) >= 2:
                snap.vias.append(Via(x, y, drill, drill, pl_sorted, net, "pth", f"{ref}.{p.number}",
                                    filled=via_filled(p, board)))
            snap.pads.append(Pad(ref, p.number, net, x, y, pl_sorted, polys, drill))
    snap.nets = sorted(netnames)
    snap.meta["adapter"] = "ipc"
    return snap


def selection_contacts(board, snap: BoardSnapshot, net: Optional[str] = None) -> List[Contact]:
    from kipy.board_types import Pad as KPad, Via as KVia, FootprintInstance
    out = []
    try:
        sel = board.get_selection()
    except Exception:
        return out
    for it in sel:
        if isinstance(it, FootprintInstance):
            ref = it.reference_field.text.value
            nets_ = {p.net.name for p in it.definition.pads if p.net.name}
            for n in ([net] if net else sorted(nets_)):
                pads = [p for p in snap.pads if p.ref == ref and p.net == n]
                if pads:
                    from .contacts import from_footprint
                    out.append(from_footprint(snap, ref, n, 0.0))
        elif isinstance(it, KPad):
            x, y = it.position.x * NM, it.position.y * NM
            p = min((p for p in snap.pads if (net is None or p.net == net)),
                    key=lambda p: (p.x - x) ** 2 + (p.y - y) ** 2, default=None)
            if p is not None and abs(p.x - x) < 1e-4 and abs(p.y - y) < 1e-4:
                out.append(Contact(p.label, 0.0, list(p.polys.keys()), p.x, p.y, 1.0, p.polys))
        elif isinstance(it, KVia):
            x, y = it.position.x * NM, it.position.y * NM
            v = next((v for v in snap.vias if abs(v.x - x) < 1e-4 and abs(v.y - y) < 1e-4), None)
            if v:
                out.append(Contact(f"via@{x:.2f},{y:.2f}", 0.0, v.layers, x, y, v.diameter))
    return out


def selected_nets(board) -> List[str]:
    nets = set()
    try:
        for it in board.get_selection():
            n = getattr(getattr(it, "net", None), "name", "")
            if n:
                nets.add(n)
            if hasattr(it, "definition"):
                for p in it.definition.pads:
                    if p.net.name:
                        nets.add(p.net.name)
    except Exception:
        pass
    return sorted(nets)


class IpcHooks:
    """Overlay via a ReferenceImage (KiCad >= 10.0.1): a real colour heat map on the board canvas."""

    def __init__(self, board, snap):
        self.board = board
        self.snap = snap
        self.created = []

    def selection_contacts(self, net=None):
        return selection_contacts(self.board, self.snap, net)

    def overlay(self, result, layer, q, log, palette):
        import io
        from PIL import Image
        from kipy.board_types import ReferenceImage
        from kipy.geometry import Vector2
        from kipy.proto.board.board_types_pb2 import BoardLayer
        from . import report
        self.remove_overlay()
        rgba, (lo, hi) = report.overlay_rgba(result, layer, q, log, palette)
        g = result.grid
        img = Image.fromarray(rgba, "RGBA")
        buf = io.BytesIO()
        ppi = 25.4 / g.h      # one image pixel per grid cell
        img.save(buf, format="PNG", dpi=(ppi, ppi))
        ri = ReferenceImage()
        ri.layer = BoardLayer.BL_User_9
        cx = (g.x0 + g.nx * g.h / 2) * 1e6; cy = (g.y0 + g.ny * g.h / 2) * 1e6
        ri.position = Vector2.from_xy(int(cx), int(cy))
        ri.image_scale = 1.0
        ri.image_data = buf.getvalue()
        made = self.board.create_items(ri)
        self.created = [m.id for m in made]
        return f"Heat-map image placed on User.9 ({report.QUANTITIES[q][0]} {lo:.3g}–{hi:.3g} {report.QUANTITIES[q][1]})"

    def power_overlay(self, result, layer):
        return self.overlay(result, layer, "pmm", False, "Red-hot / blue-cold")

    def remove_power_overlay(self):
        return self.remove_overlay()

    def remove_overlay(self):
        n = len(self.created)
        if self.created:
            try:
                self.board.remove_items_by_id(self.created)
            except Exception:
                pass
        self.created = []
        return n
