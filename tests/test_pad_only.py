"""Sources and sinks are footprint pads only: old point contacts are snapped to the pad they sit on or dropped,
and the pad right-click menu items."""
import json
import os
import pytest
from kicad_current_density import contacts as contacts_mod, padpick, setup
from kicad_current_density.geometry import Contact
from kicad_current_density.loader import load

BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")


@pytest.fixture(scope="module")
def snap():
    pytest.importorskip("pcbnew")
    return load(BOARD)[0]


def pad(snap, label):
    return next(p for p in snap.pads if p.label == label)


def test_point_on_a_pad_is_snapped_and_keeps_current_lock_mode(snap):
    p = pad(snap, "S5A.1")
    pt = Contact("S1", 4.0, ["F.Cu"], p.x + 0.1, p.y, 1.0, locked=True, mode="uniform")
    m = padpick.migrate_point_contacts(snap, [pt])
    assert [c.name for c in m.contacts] == ["S5A.1"] and m.snapped == [("S1", "S5A.1")] and m.dropped == []
    c = m.contacts[0]
    assert c.polys and c.current == 4.0 and c.locked and c.mode == "uniform"
    assert "S1 → S5A.1" in m.message and "footprint pads only" in m.message


def test_point_on_bare_area_is_dropped_and_listed(snap):
    bare = Contact("K3", -2.0, ["F.Cu"], -500.0, -500.0, 1.0)
    keep = padpick.pad_contact(pad(snap, "S5B.1"), -4.0)
    m = padpick.migrate_point_contacts(snap, [bare, keep])
    assert [c.name for c in m.contacts] == ["S5B.1"]
    assert m.dropped == ["K3"] and "Dropped (not on a footprint pad): K3" in m.message


def test_old_setup_file_with_points_loads_without_crash(snap, tmp_path):
    p = pad(snap, "S5A.1")
    d = setup.setup_dict(contacts=[Contact("S1", 4.0, ["F.Cu"], p.x, p.y, 1.5),
                                  Contact("K1", -4.0, ["F.Cu"], 999.0, 999.0, 1.0)], nets=["T5"])
    path = tmp_path / "old.json"
    path.write_text(json.dumps(d))
    data = setup.load_setup(str(path))
    assert data["point_contacts"] == ["S1", "K1"]
    m = padpick.migrate_point_contacts(snap, data["contact_objects"])
    assert [c.name for c in m.contacts] == ["S5A.1"] and m.dropped == ["K1"]


def test_cli_point_spec_snaps_or_is_rejected(snap):
    p = pad(snap, "S5A.1")
    c = contacts_mod.parse_spec(snap, f"@{p.x},{p.y},F.Cu,1.5=+2", "T5")
    assert c.name == "S5A.1" and c.polys and c.current == 2.0
    with pytest.raises(ValueError, match="footprint pads only"):
        contacts_mod.parse_spec(snap, "@999,999=+2", "T5")
    assert not hasattr(contacts_mod, "circle")


def test_no_point_placement_path_remains_in_the_viewer():
    src = os.path.join(os.path.dirname(__file__), "..", "src", "kicad_current_density")
    viewer = open(os.path.join(src, "viewer.py"), encoding="utf-8").read()
    entry = open(os.path.join(src, "entry.py"), encoding="utf-8").read()
    assert "c_dia" not in viewer and "c_dia" not in entry
    assert "Ø" not in viewer
    assert "Contact(f\"{'S' if src" not in viewer


def test_context_menu_items_for_new_pad_and_existing_contact(snap):
    assert [a for a, _ in padpick.context_menu_items("S5A.1", [])] == ["add_source", "add_sink"]
    c = padpick.pad_contact(pad(snap, "S5A.1"), 4.0)
    assert [a for a, _ in padpick.context_menu_items("S5A.1", [c])] == ["remove", "lock", "to_sink"]
    c.locked = True
    c.current = -4.0
    assert [a for a, _ in padpick.context_menu_items("S5A.1", [c])] == ["remove", "unlock", "to_source"]
    c.current = 0.0
    assert [a for a, _ in padpick.context_menu_items("S5A.1", [c])][-2:] == ["to_sink", "to_source"]


def test_switch_sign():
    c = Contact("A", 3.0, ["F.Cu"])
    padpick.switch_sign(c, False); assert c.current == -3.0
    padpick.switch_sign(c, True); assert c.current == 3.0
    c.current = 0.0
    padpick.switch_sign(c, False); assert c.current == -1.0


def test_hit_test_pad_vs_bare(snap):
    p = pad(snap, "S5A.1")
    assert padpick.find_pad_at(snap, p.x, p.y, "F.Cu").label == "S5A.1"
    assert padpick.find_pad_at(snap, -500.0, -500.0, "F.Cu") is None


def test_list_menu_items_single_and_multi(snap):
    a = padpick.pad_contact(pad(snap, "S5A.1"), 4.0)
    b = padpick.pad_contact(pad(snap, "S5B.1"), -4.0)
    assert padpick.list_menu_items([a, b], []) == []
    assert [x for x, _ in padpick.list_menu_items([a, b], [0])] == ["remove", "flip", "lock"]
    assert padpick.list_menu_items([a, b], [0])[1][1] == "Flip S5A.1 to sink"
    assert padpick.list_menu_items([a, b], [1])[1][1] == "Flip S5B.1 to source"
    assert padpick.list_menu_items([a, b], [0, 1])[1][1] == "Flip 2 contacts (source ↔ sink)"
    b.locked = True
    assert padpick.list_menu_items([a, b], [0, 1])[2][0] == "lock"        # not all locked
    a.locked = True
    assert padpick.list_menu_items([a, b], [0, 1])[2][0] == "unlock"


def test_shared_actions_on_several_contacts(snap):
    cs = [padpick.pad_contact(pad(snap, n), v) for n, v in (("S5A.1", 4.0), ("S5B.1", -4.0), ("S1A.1", 1.0))]
    padpick.apply_contact_action(cs, [0, 1], "flip")
    assert [c.current for c in cs] == [-4.0, 4.0, 1.0]
    padpick.apply_contact_action(cs, [1, 2], "lock")
    assert [c.locked for c in cs] == [False, True, True]
    padpick.apply_contact_action(cs, [1], "unlock")
    assert [c.locked for c in cs] == [False, False, True]
    padpick.apply_contact_action(cs, [0, 2], "remove")
    assert [c.name for c in cs] == ["S5B.1"]


def test_migration_index_map(snap):
    p = pad(snap, "S5A.1")
    cs = [Contact("gone", 1.0, ["F.Cu"], 999.0, 999.0), padpick.pad_contact(pad(snap, "S5B.1"), -1.0),
          Contact("pt", 1.0, ["F.Cu"], p.x, p.y)]
    m = padpick.migrate_point_contacts(snap, cs)
    assert m.index_map == {1: 0, 2: 1} and [c.name for c in m.contacts] == ["S5B.1", "S5A.1"]
