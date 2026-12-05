"""End-to-end on real KiCad files through the SWIG adapter (skipped without pcbnew)."""
import os
import pytest
pcbnew = pytest.importorskip("pcbnew")
from kicad_current_density.loader import load
from kicad_current_density.contacts import parse_spec
from kicad_current_density.solver import solve, Settings
from kicad_current_density import physics

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def test_ex1_matches_analytic():
    snap, _ = load(os.path.join(EX, "ex1_straight_trace", "ex1_straight_trace.kicad_pcb"))
    assert snap.layer("F.Cu").from_stackup
    cs = [parse_spec(snap, "J1.1=+5", "VBUS"), parse_spec(snap, "J2.1=-5", "VBUS")]
    r = solve(snap, ["VBUS"], cs, Settings(cell_mm=0.05))
    R0 = physics.rho_at(25) * 0.031 / (1e-3 * 35e-6)      # pad edge to pad edge 31 mm
    assert abs(r.totals["r_eff_ohm"] / R0 - 1) < 0.005


def test_ex3_multilayer_blind_via_path():
    snap, _ = load(os.path.join(EX, "ex3_4layer_pdn", "ex3_4layer_pdn.kicad_pcb"))
    kinds = {v.kind for v in snap.vias}
    assert {"through", "blind", "pth"} <= kinds
    cs = [parse_spec(snap, s, "+3V3") for s in ("J1.1=+8", "U1=-4", "U2.1=-1.5", "U4.1=-2.5")]
    r = solve(snap, ["+3V3"], cs, Settings(cell_mm=0.1))
    blind = [v for v in r.vias if v.kind == "blind"][0]
    assert blind.current == pytest.approx(2.5, rel=1e-3)      # U4 is fed only through the blind via
    assert r.info["energy_balance_err"] < 1e-6


def test_unconnected_load_reports_no_path(tmp_path):
    snap, _ = load(os.path.join(EX, "ex2_buck_output", "ex2_buck_output.kicad_pcb"))
    snap.vias = []                                            # remove stitching vias -> bottom load isolated
    cs = [parse_spec(snap, s, "VOUT") for s in ("L1.2=+10", "U2.1=-6", "U3.1=-4")]
    from kicad_current_density.solver import SolveError
    with pytest.raises(SolveError, match="no conductive path"):
        solve(snap, ["VOUT"], cs, Settings(cell_mm=0.2))
