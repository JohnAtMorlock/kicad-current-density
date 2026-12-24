"""Filled-via detection (SWIG, IPC and .kicad_pcb s-expression), via barrel current density and temperature
estimate, exports of the new via fields, and the IPC-2152 no-plane baseline note and > 100 °C ceiling flag."""
import json
import math
import os
import types

import pytest

from kicad_current_density import ipc2152, power, report, stackup
from kicad_current_density.geometry import BoardSnapshot, Contact, Layer, Shape, Via, rect_ring
from kicad_current_density.solver import (Settings, solve, via_barrel_area_mm2, via_delta_t_c, ViaResult)

MIL = 0.0254
BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")


def via_board(drill=0.3, filled=False):
    lay = [Layer("F.Cu", 0.035, 0.0175), Layer("B.Cu", 0.035, 1.5825)]
    sh = [Shape("F.Cu", "N", [[rect_ring(-2, -2, 2, 2)]]), Shape("B.Cu", "N", [[rect_ring(-2, -2, 2, 2)]])]
    b = BoardSnapshot("t", lay, nets=["N"], shapes=sh,
                      vias=[Via(0, 0, drill, 2 * drill, ["F.Cu", "B.Cu"], "N", filled=filled)])
    cs = [Contact("A", 1, ["F.Cu"], polys={"F.Cu": [[rect_ring(-2.5, -2.5, 2.5, 2.5)]]}),
          Contact("B", -1, ["B.Cu"], polys={"B.Cu": [[rect_ring(-2.5, -2.5, 2.5, 2.5)]]})]
    return b, cs


def solve_via(drill=0.3, filled=False, I=1.0, **kw):
    b, cs = via_board(drill, filled)
    cs[0].current, cs[1].current = I, -I
    return solve(b, ["N"], cs, Settings(cell_mm=0.05, plating_um=25, **kw))


# ------------------------------------------------------------------ (a) filled vs plated
def test_barrel_area_plated_and_filled():
    # plated: annulus pi*(r_o^2 - r_i^2) = pi * t * (drill - t); filled: solid disc pi/4 * drill^2
    assert via_barrel_area_mm2(0.3, 25.0, False) == pytest.approx(math.pi * (0.15 ** 2 - 0.125 ** 2))
    assert via_barrel_area_mm2(0.3, 25.0, False) == pytest.approx(math.pi * 0.025 * (0.3 - 0.025))
    assert via_barrel_area_mm2(0.3, 25.0, True) == pytest.approx(math.pi / 4 * 0.3 ** 2)
    # plating thicker than the radius: the plated barrel is solid too
    assert via_barrel_area_mm2(0.03, 25.0, False) == pytest.approx(math.pi / 4 * 0.03 ** 2)


def test_filled_vs_plated_resistance_area_and_current_density():
    rp = solve_via(filled=False).vias[0]
    rf = solve_via(filled=True).vias[0]
    ap = math.pi * 0.025 * (0.3 - 0.025)
    af = math.pi / 4 * 0.3 ** 2
    assert not rp.filled and rf.filled
    assert rp.barrel_area_mm2 == pytest.approx(ap)
    assert rf.barrel_area_mm2 == pytest.approx(af)
    assert rf.resistance / rp.resistance == pytest.approx(ap / af, rel=1e-9)
    assert rf.resistance < rp.resistance
    assert rp.current == pytest.approx(1.0, rel=1e-6)
    assert rp.j_barrel_amm2 == pytest.approx(1.0 / ap, rel=1e-6)
    assert rf.j_barrel_amm2 == pytest.approx(1.0 / af, rel=1e-6)
    assert rf.j_barrel_amm2 < rp.j_barrel_amm2


def test_via_delta_t_matches_equivalent_trace_fit():
    r = solve_via(filled=False, I=2.0).vias[0]
    w_mil = (r.barrel_area_mm2 / 0.035) / MIL
    hand = 215.3 * r.current ** 2 * w_mil ** -1.15 * (0.035 / MIL) ** -1.0
    assert r.dt_c == pytest.approx(hand, rel=1e-9)
    assert via_delta_t_c(0.0, 0.02) == 0.0
    # more current -> larger rise; filled barrel (more copper) -> smaller rise at the same current
    assert solve_via(I=3.0).vias[0].dt_c > solve_via(I=1.0).vias[0].dt_c
    assert solve_via(filled=True, I=2.0).vias[0].dt_c < solve_via(filled=False, I=2.0).vias[0].dt_c


def test_viaresult_new_fields_have_backwards_compatible_defaults():
    v = ViaResult(0, 0, "N", "through", 0.3, ["F.Cu", "B.Cu"], 1.0, 1e-3, 1e-3)
    assert v.filled is False and v.barrel_area_mm2 == 0.0 and v.j_barrel_amm2 == 0.0 and v.dt_c == 0.0


def _barrel_warnings(res):
    return [w for w in res.warnings if "Via barrel current density" in w]


def test_barrel_current_density_warning_and_danger_levels():
    # 0.3 mm drill, 25 um plating: area 0.0216 mm^2 -> 1 A gives ~46 A/mm^2 (no warning)
    r1 = solve_via(I=1.0)
    assert r1.vias[0].j_barrel_amm2 < 100 and not _barrel_warnings(r1)
    r3 = solve_via(I=3.0)                          # ~139 A/mm^2 -> WARNING
    assert 100 < r3.vias[0].j_barrel_amm2 < 200
    w = _barrel_warnings(r3)
    assert len(w) == 1 and w[0].startswith("WARNING") and "> 100 A/mm²" in w[0]
    r5 = solve_via(I=5.0)                          # ~231 A/mm^2 -> DANGER
    assert r5.vias[0].j_barrel_amm2 > 200
    w = _barrel_warnings(r5)
    assert len(w) == 1 and w[0].startswith("DANGER") and "> 200 A/mm²" in w[0]
    # a filled via of the same drill carries the same current at lower barrel J
    assert solve_via(filled=True, I=3.0).vias[0].j_barrel_amm2 < r3.vias[0].j_barrel_amm2


def test_via_temperature_ceiling_warning():
    r = solve_via(I=5.0)
    hot = [w for w in r.warnings if "Temperature ceiling exceeded" in w and "via barrel" in w]
    assert r.settings.temperature_c + r.vias[0].dt_c > 100
    assert hot and "> 100 °C" in hot[0]
    r_cold = solve_via(I=1.0)
    assert not [w for w in r_cold.warnings if "Temperature ceiling" in w]


def test_via_fields_in_json_text_csv_and_power_report(tmp_path):
    r = solve_via(filled=True, I=2.0)
    v = r.vias[0]
    base = str(tmp_path / "rep")
    txt = report.write_report(r, base, [], "t")
    j = json.load(open(base + ".json"))["vias"][0]
    assert j["filled"] is True
    assert j["barrel_area_mm2"] == pytest.approx(v.barrel_area_mm2)
    assert j["j_barrel_amm2"] == pytest.approx(v.j_barrel_amm2)
    assert j["dt_c"] == pytest.approx(v.dt_c)
    assert "filled" in txt and "J = " in txt and "A/mm²" in txt and "ΔT ≈" in txt
    csv_path = str(tmp_path / "vias.csv")
    report.write_via_csv(r, csv_path)
    lines = open(csv_path, encoding="utf-8").read().splitlines()
    head = lines[0].split(",")
    for col in ("filled", "barrel_area_mm2", "J_barrel_A_per_mm2", "dT_barrel_C"):
        assert col in head
    row = lines[1].split(",")
    assert row[head.index("filled")] == "yes"
    assert float(row[head.index("J_barrel_A_per_mm2")]) == pytest.approx(v.j_barrel_amm2, rel=1e-5)
    pr = power.power_report_text(r)
    assert "J A/mm²" in pr and "ΔT °C" in pr and "filled" in pr
    rows = power.via_rows(r)
    assert rows[0]["filled"] is True and rows[0]["j_barrel_amm2"] == pytest.approx(v.j_barrel_amm2)


def test_via_fields_in_html_report():
    pytest.importorskip("matplotlib")
    from kicad_current_density import report_html
    b, cs = via_board(filled=True)
    cs[0].current, cs[1].current = 2.0, -2.0
    r = solve(b, ["N"], cs, Settings(cell_mm=0.1))
    h = report_html.build_html(r, b, cs, [], "t")
    for s in ("Barrel area mm²", "Barrel J A/mm²", "Barrel ΔT °C", ">filled<"):
        assert s in h


# ------------------------------------------------------------------ (b) s-expression (filling yes)
SEXPR = '''(kicad_pcb
	(version 20260206)
	(generator "pcbnew")
	(setup
		(stackup
			(layer "F.Cu" (type "copper") (thickness 0.035))
		)
		(tenting (front yes) (back yes))
		(filling {default})
	)
	(via (at 10 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (filling yes) (net "N"))
	(via (at 12 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (filling no) (net "N"))
	(via
		(at 14 10)
		(size 0.6)
		(drill 0.3)
		(layers "F.Cu" "B.Cu")
		(net "N")
	)
	(footprint "lib:fp"
		(layer "F.Cu")
		(at 20 20 90)
		(pad "1" thru_hole circle
			(at 2 0 90)
			(size 1.5 1.5)
			(drill 0.8)
			(layers "*.Cu" "*.Mask")
			(filling yes)
		)
		(pad "2" thru_hole circle
			(at 0 2)
			(size 1.5 1.5)
			(drill 0.8)
			(layers "*.Cu" "*.Mask")
		)
	)
)
'''


def _write(tmp_path, default):
    p = tmp_path / f"f_{default}.kicad_pcb"
    p.write_text(SEXPR.format(default=default), encoding="utf-8")
    return str(p)


@pytest.mark.parametrize("default,expect_follow", [("no", False), ("yes", True)])
def test_sexpr_filling_per_via_and_board_default(tmp_path, default, expect_follow):
    p = _write(tmp_path, default)
    assert stackup.read_via_fill_default(p) is expect_follow
    d = stackup.read_via_fills(p)
    got = {(round(x, 3), round(y, 3)): f for x, y, f in d["items"]}
    assert got[(10.0, 10.0)] is True            # (filling yes)
    assert got[(12.0, 10.0)] is False           # (filling no)
    assert got[(14.0, 10.0)] is expect_follow   # no entry: follows the board default
    # footprint at (20, 20) rotated 90 deg: pad (2, 0) -> (20, 18); pad (0, 2) -> (22, 20)
    assert got[(20.0, 18.0)] is True            # pad with (filling yes)
    assert got[(22.0, 20.0)] is False           # pad without entry: not filled, even if the board default is yes


def test_sexpr_apply_to_snapshot_and_missing_file(tmp_path):
    p = _write(tmp_path, "yes")
    vias = [Via(10, 10, 0.3, 0.6, ["F.Cu", "B.Cu"], "N"), Via(12, 10, 0.3, 0.6, ["F.Cu", "B.Cu"], "N"),
            Via(14, 10, 0.3, 0.6, ["F.Cu", "B.Cu"], "N"), Via(20, 18, 0.8, 0.8, ["F.Cu", "B.Cu"], "N", "pth", "U1.1")]
    snap = BoardSnapshot("t", [Layer("F.Cu", 0.035, 0.0)], vias=vias)
    assert stackup.apply_via_fills(snap, p) == 4
    assert [v.filled for v in snap.vias] == [True, False, True, True]
    assert stackup.apply_via_fills(snap, str(tmp_path / "missing.kicad_pcb")) == -1
    assert stackup.read_via_fill_default(str(tmp_path / "missing.kicad_pcb")) is None


def test_kicad9_file_without_filling_entries_is_unfilled():
    d = stackup.read_via_fills(BOARD)
    assert d is not None and d["board_default"] is False
    assert d["items"] and not any(f for _, _, f in d["items"])


def test_loader_swig_and_sexpr_agree_on_filled_vias(tmp_path):
    pcbnew = pytest.importorskip("pcbnew")
    from kicad_current_density import kicad_swig, loader
    if not hasattr(pcbnew.PCB_VIA, "GetFillingMode"):
        pytest.skip("KiCad without the via filling API")
    b = pcbnew.LoadBoard(BOARD)
    vs = [t for t in b.GetTracks() if t.GetClass() == "PCB_VIA"]
    b.GetDesignSettings().m_FillVias = True
    vs[0].SetFillingMode(pcbnew.FILLING_MODE_FILLED)
    vs[1].SetFillingMode(pcbnew.FILLING_MODE_FROM_BOARD)    # follows board default: filled
    vs[2].SetFillingMode(pcbnew.FILLING_MODE_NOT_FILLED)
    p = str(tmp_path / "fill.kicad_pcb")
    b.Save(p)
    b = pcbnew.LoadBoard(p)
    sw = {(round(v.x, 3), round(v.y, 3)): v.filled for v in kicad_swig.snapshot(b).vias}
    sx = {(round(x, 3), round(y, 3)): f for x, y, f in stackup.read_via_fills(p)["items"]}
    assert sw == {k: sx[k] for k in sw}
    ld, _ = loader.load(p)
    assert {(round(v.x, 3), round(v.y, 3)): v.filled for v in ld.vias} == sw
    filled = {k for k, f in sw.items() if f}
    pos = lambda t: (round(t.GetPosition().x * 1e-6, 3), round(t.GetPosition().y * 1e-6, 3))
    assert pos(vs[0]) in filled and pos(vs[1]) in filled and pos(vs[2]) not in filled


def test_ipc_adapter_filled_modes(tmp_path):
    from kicad_current_density import kicad_ipc
    p = _write(tmp_path, "yes")

    def item(mode):
        return types.SimpleNamespace(padstack=types.SimpleNamespace(drill=types.SimpleNamespace(filled=mode)))

    board = types.SimpleNamespace(document=types.SimpleNamespace(project=types.SimpleNamespace(path=p)), name="")
    assert kicad_ipc.via_filled(item(1)) is True          # VDFM_FILLED
    assert kicad_ipc.via_filled(item(2)) is False         # VDFM_UNFILLED
    assert kicad_ipc.via_filled(item(3), board) is True   # VDFM_FROM_DESIGN_RULES -> board default yes
    assert kicad_ipc.via_filled(item(3)) is False         # default unknown without a file
    assert kicad_ipc.via_filled(types.SimpleNamespace()) is False   # older API without the field
    p2 = _write(tmp_path, "no")
    board2 = types.SimpleNamespace(document=types.SimpleNamespace(project=types.SimpleNamespace(path=p2)), name="")
    assert kicad_ipc.via_filled(item(3), board2) is False


# ------------------------------------------------------------------ (c) IPC-2152 baseline note and ceiling
def _est(internal, dt, ambient=25.0):
    return ipc2152.Estimate("In1.Cu" if internal else "F.Cu", "N", 0, 0, 10, 0, 1.0, 35.0, internal, 1.0, dt, 1.0,
                            1.0, [], ambient)


def test_ipc2152_no_plane_baseline_note_in_text():
    txt = ipc2152.text([_est(True, 10.0), _est(False, 5.0)], 1.0, 10.0)
    assert "Brooks & Adam no-plane baseline" in txt
    assert "Internal-layer" in ipc2152.NO_PLANE_NOTE
    assert "no-plane baseline" in ipc2152.text([], 1.0)


def test_ipc2152_ceiling_flag_default_ambient_25():
    assert ipc2152.ceiling_warning([_est(False, 75.0)]) == ""          # 25 + 75 = 100, not above
    w = ipc2152.ceiling_warning([_est(False, 75.1)])
    assert w.startswith("WARNING") and "> 100 °C" in w and "ambient 25 °C" in w
    assert _est(True, 80.0).over_ceiling and not _est(True, 70.0).over_ceiling
    assert _est(True, 60.0, ambient=45.0).over_ceiling                  # explicit hotter ambient
    txt = ipc2152.text([_est(True, 90.0)], 1.0)
    assert "Temperature ceiling exceeded" in txt and "[> 100 °C]" in txt
    assert "Temperature ceiling" not in ipc2152.text([_est(True, 20.0)], 1.0)
    s = ipc2152.summary([_est(True, 90.0)])
    assert "Temperature ceiling exceeded" in s["ceiling_warning"]
    assert s["internal_baseline"] == ipc2152.NO_PLANE_NOTE


def test_ipc2152_estimates_use_solver_temperature_as_ambient(tmp_path):
    pcbnew = pytest.importorskip("pcbnew")
    from kicad_current_density.loader import load
    from kicad_current_density.contacts import parse_spec
    snap = load(BOARD)[0]
    cs = [parse_spec(snap, "S5A.1=+4", "T5"), parse_spec(snap, "S5B.1=-4", "T5")]
    r = solve(snap, ["T5"], cs, Settings(cell_mm=0.1, temperature_c=40.0))
    es = ipc2152.estimates(r, snap, ["T5"], 10.0)
    assert es and all(e.ambient_c == 40.0 for e in es)
