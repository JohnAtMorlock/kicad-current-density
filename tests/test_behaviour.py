import json, os
import numpy as np
import pytest
from helpers import plate, end_contacts
from kicad_current_density.geometry import BoardSnapshot, Shape, Contact, rect_ring, circle_ring, default_layers
from kicad_current_density.solver import solve, Settings, SolveError
from kicad_current_density.raster import Grid, polygon_coverage
from kicad_current_density.contacts import match_totals
from kicad_current_density import report, stackup

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_raster_area_exact_for_rectangle_and_hole():
    g = Grid(0, 0, 0.1, 100, 100)
    c = polygon_coverage(g, [[rect_ring(1, 1, 6, 6), rect_ring(2, 2, 3, 3)]], ss=3)
    assert c.sum() * 0.01 == pytest.approx(25 - 1, rel=1e-3)
    d = polygon_coverage(g, [[circle_ring(5, 5, 3, 256)]], ss=4)
    assert d.sum() * 0.01 == pytest.approx(np.pi * 9, rel=0.01)


def test_imbalance_error_and_normalize():
    cs = end_contacts(30, 1.0); cs[1].current = -4
    with pytest.raises(SolveError, match="balance"):
        solve(plate(), ["N"], cs, Settings(cell_mm=0.2))
    r = solve(plate(), ["N"], cs, Settings(cell_mm=0.2, balance="normalize"))
    assert any("scaled" in w for w in r.warnings)
    assert match_totals(end_contacts(30, 1.0))[1].current == -5


def test_no_path_error_and_islands():
    b = BoardSnapshot("t", default_layers(2), nets=["N"], shapes=[
        Shape("F.Cu", "N", [[rect_ring(0, 0, 5, 1)]]), Shape("F.Cu", "N", [[rect_ring(10, 0, 15, 1)]]),
        Shape("F.Cu", "N", [[rect_ring(20, 0, 22, 1)]])])
    cs = [Contact("A", 1, ["F.Cu"], x=1, y=0.5), Contact("B", -1, ["F.Cu"], x=14, y=0.5)]
    with pytest.raises(SolveError, match="no conductive path"):
        solve(b, ["N"], cs, Settings(cell_mm=0.1))
    cs = [Contact("A", 1, ["F.Cu"], x=1, y=0.5), Contact("B", -1, ["F.Cu"], x=4, y=0.5)]
    r = solve(b, ["N"], cs, Settings(cell_mm=0.1))
    assert r.info["islands"] == 2


def test_contact_off_copper():
    with pytest.raises(SolveError, match="does not touch"):
        solve(plate(), ["N"], [Contact("A", 1, ["F.Cu"], x=10, y=5), Contact("B", -1, ["F.Cu"], x=20, y=0)],
              Settings(cell_mm=0.2))


def test_multiple_sources_and_sinks_and_warnings():
    b = BoardSnapshot("t", default_layers(2), nets=["N"], shapes=[Shape("F.Cu", "N", [[rect_ring(0, 0, 20, 20)]])])
    cs = [Contact("S1", 3, ["F.Cu"], x=2, y=2), Contact("S2", 2, ["F.Cu"], x=2, y=18),
          Contact("K1", -2.5, ["F.Cu"], x=18, y=2), Contact("K2", -2.5, ["F.Cu"], x=18, y=18, mode="uniform")]
    r = solve(b, ["N"], cs, Settings(cell_mm=0.1))
    assert r.totals["current_a"] == 5
    assert r.totals["power_w"] > 0 and len(r.hotspots) >= 2
    r2 = solve(plate(), ["N"], end_contacts(30, 1.0, I=1.0), Settings(cell_mm=0.2))   # 28.6 A/mm2 -> caution
    assert any(w.startswith("CAUTION") for w in r2.warnings)


def test_exports(tmp_path):
    cs = end_contacts(30, 1.0)
    r = solve(plate(), ["N"], cs, Settings(cell_mm=0.2))
    for q in ("drop", "j", "k", "p"):
        report.render_figure(r, "F.Cu", q, str(tmp_path / f"{q}.png"), theme="light", contacts=cs, dpi=100)
        assert (tmp_path / f"{q}.png").stat().st_size > 5000
    report.render_figure(r, "F.Cu", "j", str(tmp_path / "log.png"), log=True, theme="dark", palette="White-hot", dpi=80)
    report.write_grid_csv(r, str(tmp_path / "g.csv"))
    txt = report.write_report(r, str(tmp_path / "rep"), cs, "t")
    assert "Total current" in txt and json.load(open(tmp_path / "rep.json"))["totals"]["current_a"] == 5
    report.write_probe_report(r, [{"x": 15, "y": 0, "layer": "F.Cu"}], str(tmp_path / "p.csv"))
    assert len(open(tmp_path / "p.csv").read().splitlines()) == 2


def test_snapshot_json_roundtrip(tmp_path):
    b = plate()
    b.save(str(tmp_path / "s.json"))
    b2 = BoardSnapshot.load(str(tmp_path / "s.json"))
    r1 = solve(b, ["N"], end_contacts(30, 1), Settings(cell_mm=0.2)); r2 = solve(b2, ["N"], end_contacts(30, 1), Settings(cell_mm=0.2))
    assert r1.totals["r_eff_ohm"] == r2.totals["r_eff_ohm"]


def test_stackup_parser_examples():
    s = stackup.read_stackup(os.path.join(ROOT, "examples", "ex2_buck_output", "ex2_buck_output.kicad_pcb"))
    assert [c[1] for c in s["copper"]] == [0.07, 0.07]
    s4 = stackup.read_stackup(os.path.join(ROOT, "examples", "ex3_4layer_pdn", "ex3_4layer_pdn.kicad_pcb"))
    assert len(s4["copper"]) == 4 and s4["copper"][1][2] == pytest.approx(0.2629, abs=1e-3)


def test_package_metadata_valid():
    jsonschema = pytest.importorskip("jsonschema")
    import sys
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import build_packages as bp
    bp.validate(bp.metadata("swig", "com.github.johnatmorlock.kicad-current-density", "x", "9.0", "10.99"))
    bp.validate_plugin_json()
