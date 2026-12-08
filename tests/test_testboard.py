"""The 100 x 100 mm KCD test board: plugin results against hand calculations (see README table)."""
import os, shutil, subprocess, math
import pytest
pcbnew = pytest.importorskip("pcbnew")
from kicad_current_density.loader import load
from kicad_current_density.contacts import parse_spec
from kicad_current_density.solver import solve, Settings
from kicad_current_density import physics

BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")
RHO = physics.rho_at(25)


@pytest.fixture(scope="module")
def snap():
    return load(BOARD)[0]


def run(snap, net, a, b, I, h):
    cs = [parse_spec(snap, f"{a}.1=+{I}", net), parse_spec(snap, f"{b}.1=-{I}", net)]
    return solve(snap, [net], cs, Settings(cell_mm=h))


def test_stackup_from_file(snap):
    t = {l.name: l.thickness_mm for l in snap.layers}
    assert t == pytest.approx({"F.Cu": 0.035, "In1.Cu": 0.0175, "In2.Cu": 0.0175, "B.Cu": 0.035})


@pytest.mark.parametrize("net,a,b,w,h", [("T0_5", "S05A", "S05B", 0.5, 0.05), ("T2", "S2A", "S2B", 2.0, 0.1),
                                          ("T5", "S5A", "S5B", 5.0, 0.1)])
def test_straight_traces(snap, net, a, b, w, h):
    r = run(snap, net, a, b, 2.0, h)
    R0 = RHO * 0.038 / (w * 1e-3 * 35e-6)
    assert r.totals["r_eff_ohm"] == pytest.approx(R0, rel=0.01)
    assert r.totals["j_peak_amm2"] == pytest.approx(2.0 / (w * 0.035), rel=0.01)


def test_zone_is_a_wide_trace(snap):
    r = run(snap, "ZONE10", "ZONEA", "ZONEB", 20.0, 0.2)
    assert r.totals["r_eff_ohm"] == pytest.approx(RHO * 0.086 / (10e-3 * 35e-6), rel=0.01)


def test_neck_costs_more_than_the_squares_count(snap):
    r = run(snap, "NECK", "NECKA", "NECKB", 3.0, 0.1)
    R0 = RHO / 35e-6 * 24
    assert 1.0 < r.totals["r_eff_ohm"] / R0 < 1.06
    assert r.totals["j_peak_amm2"] > 3.0 / (0.5 * 0.035)


def test_via_ordering_and_barrel(snap):
    res = {n: run(snap, n, a, b, 4.0, 0.1) for n, a, b in (("VIA1", "V1A", "V1B"), ("VIA4", "V4A", "V4B"), ("VIA25", "V25A", "V25B"))}
    R = {k: v.totals["r_eff_ohm"] for k, v in res.items()}
    assert R["VIA1"] > R["VIA4"] > R["VIA25"]
    # going from 1 to 4 vias saves 2 * R_via * (3/4) of barrel resistance plus some funnelling resistance
    L = 1.6 - 0.035
    rv = L * 1e-3 / ((1 / RHO) * math.pi * (0.15 ** 2 - 0.125 ** 2) * 1e-6)
    assert 1.0 <= (R["VIA1"] - R["VIA4"]) / (2 * rv * 0.75) < 1.4
    assert max(v.current for v in res["VIA1"].vias) == pytest.approx(4.0, rel=1e-3)
    assert max(v.current for v in res["VIA4"].vias) == pytest.approx(1.0, rel=0.1)
    ratio = max(v.current for v in res["VIA25"].vias) / (4 / 25)
    assert 1.1 < ratio < 1.7                                   # edge vias of the array carry more than their share


def test_blind_via_path_uses_in1(snap):
    r = run(snap, "VIA4B", "V4BA", "V4BB", 4.0, 0.1)
    assert set(r.layers) >= {"F.Cu", "In1.Cu"}
    assert all(v.kind == "blind" for v in r.vias)


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_drc_clean(tmp_path):
    out = tmp_path / "drc.json"
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--all-track-errors", "--format", "json", "-o", str(out), BOARD],
                   check=True, capture_output=True)
    import json
    d = json.load(open(out))
    assert d["violations"] == [] and d["unconnected_items"] == []


def test_picked_pads_reproduce_via25_at_4a(snap):
    """Pads picked with padpick (real copper shape and layers) give the documented VIA25 result."""
    from kicad_current_density import padpick
    pads = {p.label: p for p in snap.pads if p.net == "VIA25"}
    assert [e.label for e in padpick.list_pads(snap, ["VIA25"], "v25")] == ["V25A.1", "V25B.1"]
    cs = [padpick.pad_contact(pads["V25A.1"], 4.0), padpick.pad_contact(pads["V25B.1"], -4.0)]
    r = solve(snap, ["VIA25"], cs, Settings(cell_mm=0.05))      # the README table is at 0.05 mm
    t = r.totals
    assert t["delta_v"] * 1e3 == pytest.approx(30.29, abs=0.05)
    assert t["r_eff_ohm"] * 1e3 == pytest.approx(7.571, abs=0.01)
    ref = run(snap, "VIA25", "V25A", "V25B", 4.0, 0.05)
    assert t["r_eff_ohm"] == pytest.approx(ref.totals["r_eff_ohm"], rel=1e-9)


def test_tht_pad_listing_on_test_board(snap):
    from kicad_current_density import padpick
    es = padpick.list_pads(snap, None, "tht")
    for e in es:
        assert e.pad.drill > 0 and len(e.layers) >= 1
