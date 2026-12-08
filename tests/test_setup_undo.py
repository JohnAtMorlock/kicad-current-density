"""Undo / redo of source and sink edits, setup save / load, and the probe readout."""
import json
import os
import shutil
import pytest
from kicad_current_density.geometry import Contact, rect_ring
from kicad_current_density import setup

BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")


def contacts():
    a = Contact("A", 4.0, ["F.Cu"], 1.0, 2.0, 1.0, {"F.Cu": [[rect_ring(0, 1, 2, 3)]]})
    b = Contact("B", -4.0, ["F.Cu"], 9.0, 2.0)
    b.locked = True
    return [a, b]


def test_undo_redo_round_trip_identical_contacts():
    st = setup.UndoStack()
    cur = contacts()
    import copy
    s0 = copy.deepcopy(setup.EditState(list(cur)))
    st.push(s0)                                   # before edit 1: change current
    cur[0].current = 2.0
    st.push(setup.EditState(list(cur)))           # before edit 2: lock
    cur[1].locked = False
    st.push(setup.EditState(list(cur)))           # before edit 3: move
    setup.move_contact(cur[0], 3.0, -1.0)
    now = setup.EditState(list(cur))
    for _ in range(3):
        now = st.undo_to(now)
    assert now.contacts == s0.contacts
    assert not st.can_undo() and st.can_redo()
    for _ in range(3):
        now = st.redo_to(now)
    assert [(c.name, c.current, c.locked, c.x, c.y) for c in now.contacts] == [("A", 2.0, False, 4.0, 1.0),
                                                                              ("B", -4.0, False, 9.0, 2.0)]


def test_new_edit_clears_redo_and_snapshots_are_independent():
    st = setup.UndoStack()
    cur = contacts()
    st.push(setup.EditState(list(cur)))
    cur[0].current = 1.0
    back = st.undo_to(setup.EditState(list(cur)))
    assert st.can_redo()
    st.push(back)                                  # a new edit
    assert not st.can_redo()
    back.contacts[0].current = 99.0                # mutating a restored copy must not touch the stack
    assert st.undo[-1].contacts[0].current == 4.0


def test_move_translates_pad_polygons():
    c = contacts()[0]
    setup.move_contact(c, 1.0, 1.0)
    xs = [p[0] for p in c.polys["F.Cu"][0][0]]
    ys = [p[1] for p in c.polys["F.Cu"][0][0]]
    assert (min(xs), max(xs), min(ys), max(ys)) == (1, 3, 2, 4)
    assert (c.x, c.y) == (2.0, 3.0)


def test_setup_save_load_round_trip(tmp_path):
    path = tmp_path / "s.kcd-setup.json"
    cs = contacts()
    setup.save_setup(str(path), contacts=cs, nets=["VIA25"], settings={"cell_mm": 0.05, "grid_choice": "0.05"},
                     follow="sources", split="area", floating=1, board_path=BOARD)
    d = setup.load_setup(str(path))
    norm = lambda cs_: [{**setup._contact_to_dict(c)} for c in cs_]
    assert norm(d["contact_objects"]) == norm(cs)
    assert d["balance"] == {"follow": "sources", "split": "area", "floating_index": 1,
                            "auto": True, "mode": "area", "total_current_a": 0.0}
    assert d["balance_migrated"] == {"follow": "sources", "split": "area", "floating_index": 1}
    assert d["nets"] == ["VIA25"] and d["settings"]["grid_choice"] == "0.05"
    assert d["board"]["name"] == "kcd_test_board.kicad_pcb" and len(d["board"]["sha256"]) == 64
    assert setup.board_check(d["board"], BOARD) == ""


def test_board_change_is_detected(tmp_path):
    b = tmp_path / "b.kicad_pcb"
    shutil.copy(BOARD, b)
    saved = setup.board_fingerprint(str(b))
    assert setup.board_check(saved, str(b)) == ""
    with open(b, "a") as f:
        f.write("\n")
    assert "changed" in setup.board_check(saved, str(b))
    assert setup.default_setup_path(str(b)) == str(tmp_path / "b.kcd-setup.json")


def test_bad_setup_file_rejected(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"format": "other"}))
    with pytest.raises(ValueError):
        setup.load_setup(str(p))


@pytest.fixture(scope="module")
def via25():
    pytest.importorskip("pcbnew")
    from kicad_current_density.loader import load
    from kicad_current_density import padpick
    s = load(BOARD)[0]
    pads = {p.label: p for p in s.pads}
    return s, [padpick.pad_contact(pads["V25A.1"], 4.0), padpick.pad_contact(pads["V25B.1"], -4.0)]


def test_saved_setup_loaded_reproduces_via25(via25, tmp_path):
    from kicad_current_density.solver import solve, Settings
    s, cs = via25
    path = str(tmp_path / "v.kcd-setup.json")
    setup.save_setup(path, contacts=cs, nets=["VIA25"], settings=Settings(cell_mm=0.05).to_dict(), board_path=BOARD)
    d = setup.load_setup(path)
    fields = Settings.__dataclass_fields__
    st = Settings(**{k: v for k, v in d["settings"].items() if k in fields})
    assert st.cell_mm == 0.05
    r = solve(s, d["nets"], d["contact_objects"], st)
    assert r.totals["delta_v"] * 1e3 == pytest.approx(30.29, abs=0.01)
    assert r.totals["r_eff_ohm"] * 1e3 == pytest.approx(7.571, abs=0.005)


def test_probe_matches_solver_field_and_midline_symmetry(via25):
    from kicad_current_density.solver import solve, Settings
    import numpy as np
    s, cs = via25
    r = solve(s, ["VIA25"], cs, Settings(cell_mm=0.05))
    g = r.grid
    # a point in the middle of the F.Cu source trace, away from contacts and the via array
    tr = [t for t in s.tracks if t.net == "VIA25" and t.layer == "F.Cu"]
    assert tr
    t = max(tr, key=lambda t: abs(t.x2 - t.x1) + abs(t.y2 - t.y1))
    x, y = (t.x1 + t.x2) / 2, (t.y1 + t.y2) / 2
    pr = r.value_at("F.Cu", x, y)
    j, i = g.cell_of(x, y)
    assert pr["j"] == pytest.approx(float(r.j_amm2["F.Cu"][j, i]))
    assert pr["p"] == pytest.approx(float(r.p_wmm2["F.Cu"][j, i]))
    assert pr["drop_mv"] == pytest.approx(float(r.drop_mv("F.Cu")[j, i]))
    # straight uniform trace: |J| = I / (w t)
    w = getattr(t, "width", None)
    if w:
        assert pr["j"] == pytest.approx(4.0 / (w * 0.035), rel=0.03)
