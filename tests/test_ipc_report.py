"""IPC-2152 chart estimate (Brooks & Adam fit) and the self-contained HTML report."""
import os
import re
import pytest
from kicad_current_density import ipc2152, keys

BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")
MIL = 0.0254


def hand_ext(I, w_mm, t_mm):
    """ΔT = 215.3 I^2 W^-1.15 Th^-1.0, W and Th in mils (typed out, not through the module)."""
    return 215.3 * I ** 2 * (w_mm / MIL) ** -1.15 * (t_mm / MIL) ** -1.0


def test_fit_formula_and_inverse():
    assert ipc2152.delta_t(4.0, 5 / MIL, 0.035 / MIL, False) == pytest.approx(hand_ext(4.0, 5.0, 0.035))
    assert hand_ext(4.0, 5.0, 0.035) == pytest.approx(5.75, abs=0.01)
    for internal in (False, True):
        I = ipc2152.max_current(40.0, 1.378, 10.0, internal)
        assert ipc2152.delta_t(I, 40.0, 1.378, internal) == pytest.approx(10.0)


def test_internal_coefficients_by_weight():
    assert ipc2152.coefficients(True, 0.69) == (120.0, 2.0, -1.10, -1.52)
    assert ipc2152.coefficients(True, 1.378) == (200.0, 1.9, -1.10, -1.52)
    assert ipc2152.coefficients(True, 2.7) == (300.0, 2.0, -1.15, -1.52)
    assert ipc2152.coefficients(True, 4.1) == (262.5, 1.9, -1.15, -1.52)
    assert ipc2152.coefficients(False, 1.378) == (215.3, 2.0, -1.15, -1.0)
    # internal 1 oz runs cooler than external 1 oz at the same current and width (IPC-2152 result)
    assert ipc2152.delta_t(4, 100, 1.378, True) < ipc2152.delta_t(4, 100, 1.378, False)


def test_range_flags():
    assert ipc2152.range_flags(10, 40, 1.378, 1.6) == []
    assert any("ΔT" in f for f in ipc2152.range_flags(150, 40, 1.378))
    assert any("width" in f for f in ipc2152.range_flags(10, 2, 1.378))
    assert any("board" in f for f in ipc2152.range_flags(10, 40, 1.378, 0.4))
    assert any("shorter" in f for f in ipc2152.range_flags(10, 40, 1.378, None, 0.5))


@pytest.fixture(scope="module")
def tb():
    pytest.importorskip("pcbnew")
    from kicad_current_density.loader import load
    return load(BOARD)[0]


def solve_net(snap, net, a, b, I, h):
    from kicad_current_density.contacts import parse_spec
    from kicad_current_density.solver import solve, Settings
    cs = [parse_spec(snap, f"{a}.1=+{I}", net), parse_spec(snap, f"{b}.1=-{I}", net)]
    return solve(snap, [net], cs, Settings(cell_mm=h)), cs


@pytest.mark.parametrize("net,a,b,I,w,h", [("T5", "S5A", "S5B", 4.0, 5.0, 0.1), ("T2", "S2A", "S2B", 2.0, 2.0, 0.1),
                                            ("T0_5", "S05A", "S05B", 2.0, 0.5, 0.05)])
def test_trace_estimates_match_hand_values(tb, net, a, b, I, w, h):
    r, _ = solve_net(tb, net, a, b, I, h)
    es = ipc2152.estimates(r, tb, [net], 10.0)
    assert es
    e = es[0]
    assert e.layer == "F.Cu" and not e.internal and e.width_mm == pytest.approx(w)
    assert e.current_a == pytest.approx(I, rel=0.02)           # current read from the solved field
    assert e.dt_c == pytest.approx(hand_ext(I, w, 0.035), rel=0.05)
    assert e.imax_a == pytest.approx((10.0 / (215.3 * (w / MIL) ** -1.15 * (0.035 / MIL) ** -1.0)) ** 0.5, rel=1e-9)
    s = ipc2152.summary(es, 10.0)
    assert s["scale"] == pytest.approx(e.imax_a / e.current_a)


def test_5mm_4a_numbers(tb):
    r, _ = solve_net(tb, "T5", "S5A", "S5B", 4.0, 0.1)
    e = ipc2152.estimates(r, tb, ["T5"], 10.0)[0]
    assert e.dt_c == pytest.approx(5.75, abs=0.15)
    assert e.imax_a == pytest.approx(5.27, abs=0.05)
    assert "not a thermal simulation" in ipc2152.text([e], 4.0)


def test_thin_trace_is_flagged(tb):
    r, _ = solve_net(tb, "T0_5", "S05A", "S05B", 2.0, 0.05)
    e = ipc2152.estimates(r, tb, ["T0_5"], 10.0)[0]
    assert e.dt_c > 15
    assert ipc2152.summary([e], 10.0)["scale"] < 1


def test_html_report_via25_is_self_contained(tb, tmp_path):
    from kicad_current_density.contacts import parse_spec
    from kicad_current_density.solver import solve, Settings
    from kicad_current_density import report_html
    cs = [parse_spec(tb, "V25A.1=+4", "VIA25"), parse_spec(tb, "V25B.1=-4", "VIA25")]
    r = solve(tb, ["VIA25"], cs, Settings(cell_mm=0.05))
    p = report_html.write_html(str(tmp_path / "r.html"), r, tb, cs, [{"x": 50.0, "y": 85.0, "layer": "F.Cu"}],
                               "kcd_test_board.kicad_pcb")
    h = open(p, encoding="utf-8").read()
    assert not re.search(r"(src|href)\s*=\s*['\"]?(https?:|//|file:)", h) and "<script" not in h and "<link" not in h
    assert h.count("data:image/png;base64,") >= 3
    for must in ("kcd_test_board.kicad_pcb", "VIA25", "30.29 mV", "7.571", "121.1 mW", "V25A.1", "stackup",
                 "Disc-averaged", "99th-percentile", "mesh-dependent", "Power dissipation", "IPC-2152",
                 "not a thermal simulation", "Brooks", "P1"):
        assert must in h, must
    assert "0.05 mm" in h


def test_undo_key_routing():
    assert keys.undo_target("z", True, False, "text") == "field"
    assert keys.undo_target("y", True, False, "text") == "field"
    assert keys.undo_target("z", True, False, "list") == "undo"
    assert keys.undo_target("z", True, True, "other") == "redo"
    assert keys.undo_target("y", True, False, "button") == "redo"
    assert keys.undo_target("z", False, False, "other") == ""


def test_ipc2152_skips_zero_width_track_and_via_solid_fallback():
    """Regression: zero-width tracks do not raise ZeroDivisionError; drill <= 2*plating gives solid disc."""
    import math
    from types import SimpleNamespace
    import numpy as np
    from kicad_current_density import ipc2152
    from kicad_current_density.geometry import Track
    from kicad_current_density.raster import Grid
    from kicad_current_density.solver import via_barrel_area_mm2

    # drill=0.04 mm, plating=25 um -> 2*plating >= drill -> solid copper disc
    assert math.isclose(via_barrel_area_mm2(0.04, 25.0, filled=False), math.pi * 0.02 ** 2, rel_tol=1e-9)

    grid = Grid(0.0, 0.0, 10, 10, 0.5)
    res = SimpleNamespace(
        grid=grid,
        layers=["F.Cu"],
        nets=["PWR"],
        thickness_mm={"F.Cu": 0.035},
        k_amm={"F.Cu": np.full((10, 10), 2.0)},
        settings=SimpleNamespace(temperature_c=25.0),
    )
    snap = SimpleNamespace(
        tracks=[
            Track("F.Cu", "PWR", 0.5, 2.5, 4.5, 2.5, 0.0),   # malformed zero-width track
            Track("F.Cu", "PWR", 0.5, 2.5, 4.5, 2.5, 1.0),   # valid 1 mm track
        ],
        layer_names=lambda: ["F.Cu", "B.Cu"],
        board_thickness_mm=1.6,
    )
    ests = ipc2152.estimates(res, snap, nets=["PWR"])
    assert len(ests) == 1
    assert ests[0].width_mm == 1.0
