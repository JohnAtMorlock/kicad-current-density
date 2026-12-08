"""Pad picking (copper from the pad's real shape and layers) and the viewer's keyboard rules."""
import os
import pytest
from kicad_current_density import keys, padpick
from kicad_current_density.geometry import BoardSnapshot, Pad, Shape, default_layers, rect_ring, circle_ring
from kicad_current_density.solver import solve, Settings

H = lambda x0, y0, x1, y1: [rect_ring(x0, y0, x1, y1)]


def board():
    smd = Pad("R1", "1", "N", 1.0, 0.0, ["F.Cu"], {"F.Cu": [H(0, -0.5, 2, 0.5)]})
    smd10 = Pad("R10", "2", "N", 29.0, 0.0, ["F.Cu"], {"F.Cu": [H(28, -0.5, 30, 0.5)]})
    # through-hole pad with a ring on F.Cu and B.Cu only, plus a smaller SMD pad on top of it (overlap)
    tht = Pad("J1", "1", "N", 15.0, 0.0, ["F.Cu", "B.Cu"],
              {"F.Cu": [[circle_ring(15, 0, 1.0)]], "B.Cu": [[circle_ring(15, 0, 1.0)]]}, drill=0.6)
    other = Pad("U2", "A1", "M", 5.0, 5.0, ["F.Cu"], {"F.Cu": [H(4, 4, 6, 6)]})
    b = BoardSnapshot("t", default_layers(2), shapes=[Shape("F.Cu", "N", [H(0, -1, 30, 1)])], nets=["N", "M"])
    b.pads = [smd10, tht, smd, other]
    return b


def test_list_sorted_and_filtered():
    b = board()
    assert [e.label for e in padpick.list_pads(b)] == ["J1.1", "R1.1", "R10.2", "U2.A1"]   # natural order
    assert [e.label for e in padpick.list_pads(b, ["N"])] == ["J1.1", "R1.1", "R10.2"]
    assert [e.label for e in padpick.list_pads(b, None, "r1")] == ["R1.1", "R10.2"]
    assert [e.label for e in padpick.list_pads(b, None, "tht")] == ["J1.1"]
    assert [e.label for e in padpick.list_pads(b, None, "smd N")] == ["R1.1", "R10.2"]
    assert padpick.list_pads(b, None, "zzz") == []


def test_kinds_and_layers():
    b = board()
    kinds = {e.label: (e.kind, e.layers) for e in padpick.list_pads(b)}
    assert kinds["R1.1"] == ("SMD", ["F.Cu"])
    assert kinds["J1.1"] == ("THT", ["F.Cu", "B.Cu"])


def test_find_pad_at_uses_layer_and_net():
    b = board()
    assert padpick.find_pad_at(b, 1.0, 0.0, "F.Cu").label == "R1.1"
    assert padpick.find_pad_at(b, 1.0, 0.0, "B.Cu") is None               # SMD pad is on F.Cu only
    assert padpick.find_pad_at(b, 15.0, 0.0, "B.Cu").label == "J1.1"      # THT ring on the bottom
    assert padpick.find_pad_at(b, 5.0, 5.0, "F.Cu", ["N"]) is None         # other net not picked
    assert padpick.find_pad_at(b, 5.0, 5.0, "F.Cu", ["M"]).label == "U2.A1"
    assert padpick.find_pad_at(b, 10.0, 0.0, "F.Cu") is None


def test_pad_contact_keeps_real_shape_and_layers():
    b = board()
    smd = next(p for p in b.pads if p.label == "R1.1")
    c = padpick.pad_contact(smd, 2.0)
    assert c.layers == ["F.Cu"] and c.polys["F.Cu"] == smd.polys["F.Cu"] and c.current == 2.0
    tht = next(p for p in b.pads if p.label == "J1.1")
    c = padpick.pad_contact(tht, -2.0)
    assert set(c.layers) == {"F.Cu", "B.Cu"} and set(c.polys) == {"F.Cu", "B.Cu"}
    with pytest.raises(ValueError):
        padpick.pad_contact(Pad("X", "1", "N", 0, 0, ["F.Cu"], {}), 1.0)


def test_add_pads_defaults_and_no_duplicates():
    b = board()
    cs = []
    p = {x.label: x for x in b.pads}
    new = padpick.add_pads(cs, [p["R1.1"]], True)
    assert [c.current for c in new] == [1.0]
    new = padpick.add_pads(cs, [p["R1.1"], p["R10.2"]], False)       # R1.1 skipped
    assert [c.name for c in new] == ["R10.2"] and cs[-1].current == -1.0   # balances nothing yet -> -1 A
    assert [c.name for c in cs] == ["R1.1", "R10.2"]


def test_selection_names_to_entries():
    es = padpick.list_pads(board())
    assert [e.label for e in padpick.entries_for_selection(es, ["R1.1"])] == ["R1.1"]
    assert [e.label for e in padpick.entries_for_selection(es, ["R10 (N)"])] == ["R10.2"]


def test_pad_to_pad_solve_matches_strip():
    """Two SMD pads on a 2 mm wide, 35 µm strip: R = rho * L / (w t) within the pad-edge approximations."""
    b = board()
    p = {x.label: x for x in b.pads}
    cs = [padpick.pad_contact(p["R1.1"], 1.0), padpick.pad_contact(p["R10.2"], -1.0)]
    r = solve(b, ["N"], cs, Settings(cell_mm=0.1))
    L = 26.0  # pad inner edges 2 .. 28 mm
    from kicad_current_density import physics
    R0 = physics.rho_at(25) * L * 1e-3 / (2e-3 * 35e-6)
    assert r.totals["r_eff_ohm"] == pytest.approx(R0, rel=0.05)


def ka(key, focus="other", **kw):
    return keys.key_action(key, focus, **kw)


def test_enter_solves_unless_button_or_busy():
    assert ka("enter") == "solve" and ka("enter", "text") == "solve" and ka("enter", "list") == "solve"
    assert ka("enter", "button") == ""        # Enter presses the focused button
    assert ka("enter", busy=True) == ""


def test_escape_cancels_current_tool():
    assert ka("escape", place_mode=True) == "cancel"
    assert ka("escape", tool_active=True) == "cancel"
    assert ka("escape", has_selected_contact=True) == "cancel"
    assert ka("escape") == ""                  # nothing to cancel: never closes the window


def test_delete_and_backspace_remove_selected_contact():
    for k in ("delete", "backspace"):
        assert ka(k, "list", has_selected_contact=True) == "remove"
        assert ka(k, "other", has_selected_contact=True) == "remove"
        assert ka(k, "text", has_selected_contact=True) == ""     # editing text keeps the key
        assert ka(k, "list") == ""                                 # nothing selected


def test_tht_pad_reaches_the_other_layer_through_its_barrel():
    """A THT pad as source feeds a strip that only exists on B.Cu: the current must pass the plated barrel."""
    from kicad_current_density.geometry import Via
    b = BoardSnapshot("t", default_layers(2), shapes=[Shape("F.Cu", "N", [[circle_ring(1, 0, 1.0)]]),
                                                      Shape("B.Cu", "N", [H(0, -1, 30, 1)])], nets=["N"])
    tht = Pad("J1", "1", "N", 1.0, 0.0, ["F.Cu", "B.Cu"],
              {"F.Cu": [[circle_ring(1, 0, 1.0)]], "B.Cu": [[circle_ring(1, 0, 1.0)]]}, drill=0.6)
    sink = Pad("R1", "1", "N", 29.0, 0.0, ["B.Cu"], {"B.Cu": [H(28, -1, 30, 1)]})
    b.pads = [tht, sink]
    b.vias = [Via(1.0, 0.0, 0.6, 0.6, ["F.Cu", "B.Cu"], "N", "pth", "J1.1")]
    r = solve(b, ["N"], [padpick.pad_contact(tht, 1.0), padpick.pad_contact(sink, -1.0)], Settings(cell_mm=0.1))
    assert r.totals["r_eff_ohm"] > 0
    assert any(v.current > 0.0 for v in r.vias)
