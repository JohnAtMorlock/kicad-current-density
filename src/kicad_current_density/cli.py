"""Command line interface.

  python -m kicad_current_density nets  board.kicad_pcb
  python -m kicad_current_density pads  board.kicad_pcb --net +5V
  python -m kicad_current_density solve board.kicad_pcb --net +5V -c J1=+5 -c U3=-5 --cell 0.1 --out results/
  python -m kicad_current_density view  board.kicad_pcb [--net +5V -c ...]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__


def _settings(a):
    from .solver import Settings
    st = Settings(cell_mm=a.cell, temperature_c=a.temp, plating_um=a.plating, default_copper_um=a.copper_um,
                  balance="normalize" if a.normalize else "error", solver=a.solver,
                  j_avg_disc_mm=a.j_avg_disc)
    if a.ignore_stackup:
        st.use_stackup_thickness = False
    return st


def _check_options(a):
    """Return an error string for invalid numeric / choice options, or None. Checked before the board is loaded."""
    import math
    from .solver import SOLVERS
    from . import report
    if not math.isfinite(a.cell) or a.cell <= 0:
        return f"--cell must be a finite number > 0 mm, got {a.cell}"
    if not math.isfinite(a.copper_um) or a.copper_um <= 0:
        return f"--copper-um must be a finite number > 0, got {a.copper_um}"
    if not math.isfinite(a.plating) or a.plating < 0:
        return f"--plating must be a finite number >= 0 um, got {a.plating}"
    if not math.isfinite(a.temp):
        return f"--temp must be a finite temperature, got {a.temp}"
    if not math.isfinite(a.j_avg_disc) or a.j_avg_disc <= 0:
        return f"--j-avg-disc must be a finite number > 0 mm, got {a.j_avg_disc}"
    if a.solver not in SOLVERS:
        return f"unknown --solver {a.solver!r}; choose one of {', '.join(SOLVERS)}"
    qs = [q.strip() for q in a.quantities.split(",")]
    bad = [q for q in qs if q not in report.QUANTITIES]
    if bad or not any(qs):
        return f"unknown --quantities {', '.join(repr(q) for q in bad) or repr(a.quantities)}; choose from {', '.join(report.QUANTITIES)}"
    return None


def main(argv=None):
    from . import report
    p = argparse.ArgumentParser(prog="kicad_current_density", description=f"KiCad Current Density {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("nets", "pads", "solve", "view", "snapshot"):
        s = sub.add_parser(name)
        s.add_argument("board")
        s.add_argument("--net", action="append", default=[])
        s.add_argument("-c", "--contact", action="append", default=[], help="U1.3=+5 | J1=-5 (footprint pads); an old @x,y point spec is snapped to the pad under it")
        s.add_argument("--cell", type=float, default=0.1)
        s.add_argument("--temp", type=float, default=25.0)
        s.add_argument("--plating", type=float, default=25.0)
        s.add_argument("--copper-um", type=float, default=35.0)
        s.add_argument("--ignore-stackup", action="store_true")
        s.add_argument("--normalize", action="store_true")
        s.add_argument("--solver", default="auto")
        s.add_argument("--j-avg-disc", type=float, default=0.5,
                       help="radius in mm of the disc used to average |J| for warnings (default 0.5)")
        s.add_argument("--refill", action="store_true", help="refill zones before analysis")
        s.add_argument("--out", default=None)
        s.add_argument("--theme", default="light")
        s.add_argument("--quantities", default="j,drop")
        s.add_argument("--log", action="store_true")
        s.add_argument("--palette", default=report.PALETTES[0], choices=report.PALETTES,
                       help="colour palette of the maps (same names as the viewer)")
        s.add_argument("--arrows", action="store_true")
        s.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.cmd in ("solve", "view"):
        err = _check_options(a)
        if err:
            print("ERROR:", err, file=sys.stderr)
            return 2
    from .loader import load
    try:
        snap, board = load(a.board, a.net or None, a.refill)
    except Exception as e:  # missing file, unreadable or malformed board
        print("ERROR:", e, file=sys.stderr)
        return 2
    if a.cmd == "snapshot":
        out = a.out or os.path.splitext(os.path.basename(a.board))[0] + ".snapshot.json"
        snap.save(out); print(out); return 0
    if a.cmd == "nets":
        st = snap.net_stats()
        rows = sorted(st.items(), key=lambda kv: -(kv[1]["zones"] * 10000 + kv[1]["vias"] * 10 + kv[1]["tracks"]))
        print(f"{'net':<28}{'zones':>6}{'tracks':>8}{'vias':>6}{'pads':>6}")
        for n, d in rows:
            print(f"{n:<28}{d['zones']:>6}{d['tracks']:>8}{d['vias']:>6}{d['pads']:>6}")
        return 0
    if a.cmd == "pads":
        for pd in snap.pads:
            print(f"{pd.label:<12}{pd.net:<20}({pd.x:8.3f},{pd.y:8.3f})  {'/'.join(pd.layers)}  drill={pd.drill:.2f}")
        return 0
    from .contacts import parse_spec
    net = a.net[0] if a.net else None
    contacts = []
    for c in a.contact:
        try:
            contacts.append(parse_spec(snap, c, net))
        except (KeyError, ValueError, IndexError) as e:
            msg = e.args[0] if e.args else str(e)
            if net is not None and net not in {pd.net for pd in snap.pads} and net not in set(snap.net_stats()):
                msg = f"unknown net {net!r}"
            elif not snap.pads and a.contact:
                msg = f"{msg} (the board has no pads on the selected net(s); is it empty?)"
            print("ERROR:", msg, file=sys.stderr)
            return 2
    if a.cmd == "view":
        from .viewer import run_viewer
        run_viewer(snap, contacts=contacts, nets=a.net, settings=_settings(a), board=board)
        return 0
    from .solver import solve, SolveError
    from . import report
    try:
        res = solve(snap, a.net, contacts, _settings(a), progress=lambda m: print("..", m, file=sys.stderr))
    except SolveError as e:
        print("ERROR:", e, file=sys.stderr); return 2
    except (ValueError, KeyError, OverflowError) as e:
        print("ERROR:", e.args[0] if e.args else e, file=sys.stderr); return 2
    base = os.path.splitext(os.path.basename(a.board))[0]
    out = a.out or "."
    os.makedirs(out, exist_ok=True)
    txt = report.write_report(res, os.path.join(out, base + "_report"), contacts, base)
    print(txt)
    if res.vias:
        report.write_via_csv(res, os.path.join(out, base + "_vias.csv"))
    for q in a.quantities.split(","):
        for ln in res.layers:
            if q == "j" and not (res.j_amm2[ln] > 0).any():
                continue
            fn = os.path.join(out, f"{base}_{q}_{ln.replace('.', '_')}.png")
            report.render_figure(res, ln, q, fn, theme=a.theme, log=a.log, palette=a.palette, contacts=contacts,
                                 board_name=base, arrows=a.arrows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
