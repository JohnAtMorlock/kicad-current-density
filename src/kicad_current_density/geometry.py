"""KiCad-independent copper geometry snapshot.

All lengths are millimetres. A snapshot is produced by a KiCad adapter
(SWIG `pcbnew` or IPC `kipy`) or built by hand in tests, and can be saved as
JSON so the solver/viewer run without KiCad.

Polygons are lists of rings; ring 0 is the outline and the remaining rings
are holes (even-odd fill is used, so ring orientation does not matter).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Sequence, Tuple

Point = Tuple[float, float]
Ring = List[Point]
Polygon = List[Ring]


@dataclass
class Layer:
    name: str
    thickness_mm: float          # copper thickness
    z_mm: float = 0.0            # z of copper centre, measured from top surface (down = +)
    from_stackup: bool = True    # False if thickness is a fallback value


@dataclass
class Track:
    layer: str
    net: str
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    kind: str = "track"          # "track" or "arc" (arcs are pre-segmented)


@dataclass
class Shape:
    """A filled copper region (zone fill, pad, graphic copper)."""
    layer: str
    net: str
    polys: List[Polygon]
    kind: str = "zone"           # zone | pad | graphic | via
    ref: str = ""                # e.g. "U1.3" for pads, zone name for zones


@dataclass
class Via:
    x: float
    y: float
    drill: float
    diameter: float
    layers: List[str]            # copper layers spanned, top to bottom (all of them, inclusive)
    net: str
    kind: str = "through"        # through | blind | buried | micro | pth (plated pad hole)
    ref: str = ""
    filled: bool = False         # copper-filled barrel


@dataclass
class Pad:
    ref: str                     # footprint reference, e.g. "U1"
    number: str                  # pad number
    net: str
    x: float
    y: float
    layers: List[str]            # copper layers the pad has copper on
    polys: Dict[str, List[Polygon]] = field(default_factory=dict)
    drill: float = 0.0           # 0 for SMD

    @property
    def label(self) -> str:
        return f"{self.ref}.{self.number}" if self.ref else f"pad {self.number}"


@dataclass
class Contact:
    """A current source (+A, current flows INTO the copper) or sink (-A)."""
    name: str
    current: float               # amperes; + = source, - = sink
    layers: List[str]
    x: float = 0.0
    y: float = 0.0
    diameter: float = 1.0        # circular contact (TraceHeat default 1 mm)
    polys: Dict[str, List[Polygon]] = field(default_factory=dict)  # pad-shaped contact (overrides circle)
    mode: str = "equipotential"  # equipotential (soldered lead / ideal terminal) | uniform (uniform injection)
    locked: bool = False         # manual override: automatic balancing leaves this current unchanged

    @property
    def is_source(self) -> bool:
        return self.current > 0


@dataclass
class BoardSnapshot:
    name: str
    layers: List[Layer]
    tracks: List[Track] = field(default_factory=list)
    shapes: List[Shape] = field(default_factory=list)
    vias: List[Via] = field(default_factory=list)
    pads: List[Pad] = field(default_factory=list)
    nets: List[str] = field(default_factory=list)
    board_thickness_mm: float = 1.6
    source: str = ""             # file path / provenance
    units: str = "mm"
    meta: Dict[str, str] = field(default_factory=dict)

    # ------------------------------------------------------------------
    def layer(self, name: str) -> Layer:
        for l in self.layers:
            if l.name == name:
                return l
        raise KeyError(name)

    def layer_names(self) -> List[str]:
        return [l.name for l in self.layers]

    def filter_nets(self, nets: Sequence[str]) -> "BoardSnapshot":
        keep = set(nets)
        return BoardSnapshot(
            name=self.name, layers=self.layers,
            tracks=[t for t in self.tracks if t.net in keep],
            shapes=[s for s in self.shapes if s.net in keep],
            vias=[v for v in self.vias if v.net in keep],
            pads=[p for p in self.pads if p.net in keep],
            nets=[n for n in self.nets if n in keep],
            board_thickness_mm=self.board_thickness_mm, source=self.source,
            meta=dict(self.meta),
        )

    def net_stats(self) -> Dict[str, Dict[str, int]]:
        st: Dict[str, Dict[str, int]] = {}
        for coll, key in ((self.tracks, "tracks"), (self.shapes, "shapes"), (self.vias, "vias"), (self.pads, "pads")):
            for it in coll:
                d = st.setdefault(it.net, {"tracks": 0, "shapes": 0, "vias": 0, "pads": 0, "zones": 0})
                d[key] += 1
                if key == "shapes" and getattr(it, "kind", "") == "zone":
                    d["zones"] += 1
        return st

    def bbox(self, nets: Optional[Sequence[str]] = None) -> Tuple[float, float, float, float]:
        keep = set(nets) if nets else None
        xs: List[float] = []
        ys: List[float] = []
        for t in self.tracks:
            if keep is None or t.net in keep:
                xs += [t.x1 - t.width / 2, t.x2 + t.width / 2, t.x1 + t.width / 2, t.x2 - t.width / 2]
                ys += [t.y1 - t.width / 2, t.y2 + t.width / 2, t.y1 + t.width / 2, t.y2 - t.width / 2]
        for s in self.shapes:
            if keep is None or s.net in keep:
                for poly in s.polys:
                    for x, y in poly[0]:
                        xs.append(x); ys.append(y)
        for v in self.vias:
            if keep is None or v.net in keep:
                r = v.diameter / 2
                xs += [v.x - r, v.x + r]; ys += [v.y - r, v.y + r]
        if not xs:
            raise ValueError("no copper found for the selected net(s)")
        return min(xs), min(ys), max(xs), max(ys)

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f)

    @staticmethod
    def from_dict(d: dict) -> "BoardSnapshot":
        def tup_poly(poly):
            return [[(float(x), float(y)) for x, y in ring] for ring in poly]
        return BoardSnapshot(
            name=d["name"],
            layers=[Layer(**l) for l in d["layers"]],
            tracks=[Track(**t) for t in d.get("tracks", [])],
            shapes=[Shape(layer=s["layer"], net=s["net"], polys=[tup_poly(p) for p in s["polys"]],
                          kind=s.get("kind", "zone"), ref=s.get("ref", "")) for s in d.get("shapes", [])],
            vias=[Via(**v) for v in d.get("vias", [])],
            pads=[Pad(ref=p["ref"], number=p["number"], net=p["net"], x=p["x"], y=p["y"], layers=p["layers"],
                      polys={k: [tup_poly(pp) for pp in v] for k, v in p.get("polys", {}).items()},
                      drill=p.get("drill", 0.0)) for p in d.get("pads", [])],
            nets=d.get("nets", []),
            board_thickness_mm=d.get("board_thickness_mm", 1.6),
            source=d.get("source", ""), units=d.get("units", "mm"), meta=d.get("meta", {}),
        )

    @staticmethod
    def load(path: str) -> "BoardSnapshot":
        with open(path) as f:
            return BoardSnapshot.from_dict(json.load(f))


# ----------------------------------------------------------------------
# helpers used by adapters and tests

def circle_ring(cx: float, cy: float, r: float, n: int = 32) -> Ring:
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def rect_ring(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def arc_to_segments(cx: float, cy: float, r: float, a0: float, a1: float, max_err: float = 0.005) -> List[Point]:
    """Points along an arc (angles in radians, a0 -> a1)."""
    span = a1 - a0
    if r <= 0:
        return [(cx, cy)]
    step = 2 * math.acos(max(min(1 - max_err / r, 1.0), -1.0)) if r > max_err else math.pi / 4
    n = max(2, int(math.ceil(abs(span) / max(step, 1e-3))) + 1)
    return [(cx + r * math.cos(a0 + span * k / (n - 1)), cy + r * math.sin(a0 + span * k / (n - 1))) for k in range(n)]


def default_layers(n: int = 2, thickness_mm: float = 0.035, board_mm: float = 1.6) -> List[Layer]:
    names = ["F.Cu"] + [f"In{i}.Cu" for i in range(1, n - 1)] + ["B.Cu"] if n > 1 else ["F.Cu"]
    zs = [board_mm * i / max(n - 1, 1) for i in range(n)]
    return [Layer(nm, thickness_mm, z, from_stackup=False) for nm, z in zip(names, zs)]
