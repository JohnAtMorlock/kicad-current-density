"""Automatic balancing of sources and sinks, and the power dissipation table."""
import os
import pytest
pcbnew_available = True
from kicad_current_density.geometry import Contact, rect_ring
from kicad_current_density import balance, padpick

BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")


def C(name, i, w=1.0, locked=False):
    c = Contact(name, i, ["F.Cu"], 0, 0, w)
    c.locked = locked
    return c


def cur(cs):
    return [round(c.current, 6) + 0.0 for c in cs]


def test_equal_split_of_sinks():
    cs = [C("S", 4), C("K1", -1), C("K2", -1), C("K3", -0.5)]
    assert balance.balance(cs, "equal") == []
    assert cur(cs) == pytest.approx([4, -4 / 3, -4 / 3, -4 / 3])
    assert balance.balance_state(cs).ok


def test_area_split():
    # circle contacts of diameter 1 and 2 mm -> areas 1 : 4
    cs = [C("S", 5), C("K1", -1, 1.0), C("K2", -1, 2.0)]
    balance.balance(cs, "area")
    assert cur(cs) == [5, -1, -4]


def test_pad_area_from_polygon():
    c = Contact("P", -1, ["F.Cu"], polys={"F.Cu": [[rect_ring(0, 0, 2, 3)]]})
    assert balance.contact_area(c) == pytest.approx(6.0)


def test_floating_sink_takes_remainder():
    k1, k2, fl = C("K1", -1, locked=True), C("K2", -0.5), C("F", -0.1)
    cs = [C("S", 4), k1, k2, fl]
    assert balance.balance(cs, "floating", floating=fl) == []
    assert cur(cs) == [4, -1, -0.5, -2.5]


def test_locked_sink_is_kept_and_others_share_rest():
    cs = [C("S", 6), C("K1", -2, locked=True), C("K2", -1), C("K3", -1)]
    balance.balance(cs, "equal")
    assert cur(cs) == [6, -2, -2, -2]


def test_total_current_scales_sources():
    cs = [C("S1", 1), C("S2", 3), C("K1", -1), C("K2", -1)]
    balance.balance(cs, "equal", total=8)
    assert cur(cs) == [2, 6, -4, -4]


def test_total_with_all_sinks_locked_reports_problem():
    cs = [C("S", 4), C("K", -1, locked=True)]
    notes = balance.balance(cs, "equal")
    assert notes and cur(cs) == [4, -1]
    assert not balance.balance_state(cs).ok
    assert "unbalanced" in balance.balance_state(cs).text()


def test_multi_pad_sink_default_is_split_not_each_the_remainder():
    from kicad_current_density.geometry import Pad
    pads = [Pad("J1", str(n), "N", n, 0, ["F.Cu"], {"F.Cu": [[rect_ring(n, -0.5, n + 0.5, 0.5)]]}) for n in (1, 2, 3)]
    cs = [C("S", 3)]
    padpick.add_pads(cs, pads, source=False)
    assert cur(cs) == [3, -1, -1, -1]


def test_single_sink_default_takes_the_unbalanced_amount():
    from kicad_current_density.geometry import Pad
    p = Pad("J1", "1", "N", 1, 0, ["F.Cu"], {"F.Cu": [[rect_ring(1, -0.5, 1.5, 0.5)]]})
    cs = [C("S", 3), C("K", -1)]
    padpick.add_pads(cs, [p], source=False)
    assert cur(cs) == [3, -1, -2]


@pytest.fixture(scope="module")
def via25():
    pcbnew = pytest.importorskip("pcbnew")
    from kicad_current_density.loader import load
    from kicad_current_density.contacts import parse_spec
    from kicad_current_density.solver import solve, Settings
    s = load(BOARD)[0]
    cs = [parse_spec(s, "V25A.1=+4", "VIA25"), parse_spec(s, "V25B.1=-4", "VIA25")]
    return solve(s, ["VIA25"], cs, Settings(cell_mm=0.05))


def test_power_table_via25_total_equals_I_dv(via25):
    from kicad_current_density import power
    t = power.power_table(via25)
    assert t["total_w"] * 1e3 == pytest.approx(121.1, abs=0.1)
    assert t["iv_w"] * 1e3 == pytest.approx(121.1, abs=0.1)
    assert t["rel_err"] < 1e-6
    layers = {r["layer"]: r["power_w"] * 1e3 for r in t["layers"]}
    assert layers["F.Cu"] > 0 and layers["B.Cu"] > 0
    assert t["planes_w"] + t["vias_w"] + t["links_w"] == pytest.approx(t["total_w"], rel=1e-9)
    assert t["vias_w"] > 0


def test_via_rows_and_text(via25):
    from kicad_current_density import power
    rows = power.via_rows(via25)
    assert len(rows) == 50
    assert all(r["power_mw"] > 0 for r in rows)
    assert sum(r["power_mw"] for r in rows) == pytest.approx(power.power_table(via25)["vias_w"] * 1e3, rel=1e-9)
    txt = power.power_report_text(via25)
    assert "Check I·ΔV" in txt and "Vias/barrels" in txt
