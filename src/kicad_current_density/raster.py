"""Rasterise copper geometry onto a regular grid with sub-cell coverage.

Each grid cell gets a coverage fraction f in [0, 1] computed by
supersampling (ss x ss samples per cell).  Coverage-weighted conductance
lets traces narrower than a cell still carry the right total conductance
to first order.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

import numpy as np

from .geometry import Polygon


@dataclass
class Grid:
    x0: float      # x of left edge of cell column 0 [mm]
    y0: float      # y of top edge of cell row 0 [mm] (KiCad y grows downward)
    h: float       # cell size [mm]
    nx: int
    ny: int

    @staticmethod
    def around(bbox: Tuple[float, float, float, float], h: float, margin: float = None) -> "Grid":
        xmin, ymin, xmax, ymax = bbox
        m = 2 * h if margin is None else margin
        xmin -= m; ymin -= m; xmax += m; ymax += m
        nx = max(1, int(math.ceil((xmax - xmin) / h)))
        ny = max(1, int(math.ceil((ymax - ymin) / h)))
        return Grid(xmin, ymin, h, nx, ny)

    def centers(self):
        xs = self.x0 + (np.arange(self.nx) + 0.5) * self.h
        ys = self.y0 + (np.arange(self.ny) + 0.5) * self.h
        return xs, ys

    def cell_of(self, x: float, y: float) -> Tuple[int, int]:
        return int((y - self.y0) // self.h), int((x - self.x0) // self.h)

    @property
    def extent(self):
        """matplotlib imshow extent (left, right, bottom, top) with y downward."""
        return (self.x0, self.x0 + self.nx * self.h, self.y0 + self.ny * self.h, self.y0)


class SuperMask:
    """Boolean supersampled mask for one layer."""

    def __init__(self, grid: Grid, ss: int = 3):
        self.g = grid
        self.ss = ss
        self.hs = grid.h / ss
        self.NX = grid.nx * ss
        self.NY = grid.ny * ss
        self.m = np.zeros((self.NY, self.NX), dtype=bool)

    # sample centre coordinates
    def _sx(self, i0, i1):
        return self.g.x0 + (np.arange(i0, i1) + 0.5) * self.hs

    def _sy(self, j0, j1):
        return self.g.y0 + (np.arange(j0, j1) + 0.5) * self.hs

    def _rows(self, ymin, ymax):
        j0 = max(0, int(math.floor((ymin - self.g.y0) / self.hs - 0.5)))
        j1 = min(self.NY, int(math.ceil((ymax - self.g.y0) / self.hs + 0.5)) + 1)
        return j0, j1

    def _cols(self, xmin, xmax):
        i0 = max(0, int(math.floor((xmin - self.g.x0) / self.hs - 0.5)))
        i1 = min(self.NX, int(math.ceil((xmax - self.g.x0) / self.hs + 0.5)) + 1)
        return i0, i1

    def add_polygon(self, poly: Polygon) -> None:
        """OR an even-odd filled polygon (outline + holes) into the mask."""
        if not poly or len(poly[0]) < 3:
            return
        ex0, ey0, ex1, ey1 = [], [], [], []
        for ring in poly:
            a = np.asarray(ring, dtype=float)
            if len(a) < 3:
                continue
            b = np.roll(a, -1, axis=0)
            ex0.append(a[:, 0]); ey0.append(a[:, 1]); ex1.append(b[:, 0]); ey1.append(b[:, 1])
        X0 = np.concatenate(ex0); Y0 = np.concatenate(ey0); X1 = np.concatenate(ex1); Y1 = np.concatenate(ey1)
        outer = np.asarray(poly[0], dtype=float)
        j0, j1 = self._rows(outer[:, 1].min(), outer[:, 1].max())
        i0, i1 = self._cols(outer[:, 0].min(), outer[:, 0].max())
        if j1 <= j0 or i1 <= i0:
            return
        ys = self._sy(j0, j1)
        # non-horizontal edges only
        nz = Y0 != Y1
        X0, Y0, X1, Y1 = X0[nz], Y0[nz], X1[nz], Y1[nz]
        ylo = np.minimum(Y0, Y1); yhi = np.maximum(Y0, Y1)
        rows_out = []
        xs_out = []
        # process edges in chunks to bound memory
        CH = max(1, 4_000_000 // max(len(ys), 1))
        for k in range(0, len(X0), CH):
            sl = slice(k, k + CH)
            yy = ys[:, None]
            hit = (yy >= ylo[None, sl]) & (yy < yhi[None, sl])
            r, e = np.nonzero(hit)
            if len(r) == 0:
                continue
            e = e + k
            t = (ys[r] - Y0[e]) / (Y1[e] - Y0[e])
            xs_out.append(X0[e] + t * (X1[e] - X0[e]))
            rows_out.append(r)
        if not rows_out:
            return
        r = np.concatenate(rows_out); x = np.concatenate(xs_out)
        order = np.lexsort((x, r))
        r = r[order]; x = x[order]
        # pairs (0,1),(2,3)... within each row; rows have even counts for closed rings
        if len(r) % 2:
            return
        ra = r[0::2]; xa = x[0::2]; xb = x[1::2]
        ca = np.ceil((xa - self.g.x0) / self.hs - 0.5).astype(np.int64)
        cb = np.ceil((xb - self.g.x0) / self.hs - 0.5).astype(np.int64)   # exclusive
        ca = np.clip(ca, i0, i1); cb = np.clip(cb, i0, i1)
        ok = cb > ca
        ra, ca, cb = ra[ok], ca[ok], cb[ok]
        W = i1 - i0 + 1
        diff = np.zeros((j1 - j0) * W, dtype=np.int32)
        np.add.at(diff, ra * W + (ca - i0), 1)
        np.add.at(diff, ra * W + (cb - i0), -1)
        fill = np.cumsum(diff.reshape(j1 - j0, W), axis=1)[:, :-1] > 0
        self.m[j0:j1, i0:i1] |= fill

    def add_capsule(self, x1, y1, x2, y2, w) -> None:
        r = w / 2.0
        j0, j1 = self._rows(min(y1, y2) - r, max(y1, y2) + r)
        i0, i1 = self._cols(min(x1, x2) - r, max(x1, x2) + r)
        if j1 <= j0 or i1 <= i0:
            return
        X = self._sx(i0, i1)[None, :]
        Y = self._sy(j0, j1)[:, None]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 <= 1e-18:
            d2 = (X - x1) ** 2 + (Y - y1) ** 2
        else:
            t = np.clip(((X - x1) * dx + (Y - y1) * dy) / L2, 0.0, 1.0)
            d2 = (X - (x1 + t * dx)) ** 2 + (Y - (y1 + t * dy)) ** 2
        self.m[j0:j1, i0:i1] |= d2 <= r * r

    def add_disc(self, cx, cy, d) -> None:
        self.add_capsule(cx, cy, cx, cy, d)

    def coverage(self) -> np.ndarray:
        ss = self.ss
        return self.m.reshape(self.g.ny, ss, self.g.nx, ss).mean(axis=(1, 3), dtype=np.float64)


def polygon_coverage(grid: Grid, polys: Iterable[Polygon], ss: int = 3) -> np.ndarray:
    sm = SuperMask(grid, ss)
    for p in polys:
        sm.add_polygon(p)
    return sm.coverage()


def disc_coverage(grid: Grid, cx: float, cy: float, d: float, ss: int = 3) -> np.ndarray:
    sm = SuperMask(grid, ss)
    sm.add_disc(cx, cy, d)
    return sm.coverage()
