import json
import math
from types import SimpleNamespace as NS

from kicad_current_density import balance, setup


def C(i, locked=False, area=1.0):
    return NS(current=i, locked=locked, layers=[], polys={}, diameter=2 * math.sqrt(area / math.pi))


def cur(cs):
    return [c.current for c in cs]


def test_off_changes_nothing():
    cs = [C(4), C(-1)]
    assert balance.apply_follow(cs, "off", "equal") == (True, "")
    assert cur(cs) == [4, -1]


def test_sinks_follow_sources_equal_and_signs():
    cs = [C(3), C(1), C(-1), C(-1), C(-1)]
    ok, _ = balance.apply_follow(cs, "sinks", "equal")
    assert ok and all(abs(c + 4 / 3) < 1e-12 for c in cur(cs)[2:]) and cur(cs)[:2] == [3, 1]
    assert abs(sum(cur(cs))) < 1e-12


def test_sources_follow_sinks_area_and_locked():
    cs = [C(1, area=1), C(1, area=3), C(1, locked=True, area=1), C(-10)]
    ok, _ = balance.apply_follow(cs, "sources", "area")
    assert ok and cs[2].current == 1 and abs(cs[0].current - 9 / 4) < 1e-12 and abs(cs[1].current - 27 / 4) < 1e-12
    assert abs(sum(cur(cs))) < 1e-12


def test_remainder_split_uses_floating_else_last():
    cs = [C(5), C(-1), C(-2)]
    ok, _ = balance.apply_follow(cs, "sinks", "remainder", floating=cs[1])
    assert ok and cur(cs) == [5, -3, -2]            # chosen contact takes what the other sink leaves
    ok, _ = balance.apply_follow(cs, "sinks", "remainder", floating=None)
    assert ok and cur(cs) == [5, -3, -2]            # last unlocked sink takes it: 5 - 3 = 2
    cs = [C(5), C(-1, locked=True), C(-2)]
    ok, _ = balance.apply_follow(cs, "sinks", "remainder")
    assert ok and cur(cs) == [5, -1, -4]            # locked one untouched, last unlocked takes the rest


def test_errors_change_nothing():
    cs = [C(4, locked=True), C(-1, locked=True)]
    ok, msg = balance.apply_follow(cs, "sinks", "equal")
    assert not ok and "locked" in msg and cur(cs) == [4, -1]
    cs = [C(-1)]                                      # nothing to follow
    ok, msg = balance.apply_follow(cs, "sinks", "equal")
    assert not ok and cur(cs) == [-1]
    assert balance.apply_follow([C(3)], "sinks", "equal") == (True, "")   # no sinks yet is not an error


def test_migrate_old_setup_keys():
    m = setup.migrate_balance({"auto": True, "mode": "area", "total_current_a": 4.0, "floating_index": 1})
    assert m == {"follow": "sinks", "split": "area", "floating_index": 1}
    assert setup.migrate_balance({"auto": False, "mode": "equal"})["follow"] == "off"
    assert setup.migrate_balance({"auto": True, "mode": "floating", "floating_index": 2}) == \
        {"follow": "sinks", "split": "remainder", "floating_index": 2}
    assert setup.migrate_balance(None) == {"follow": "sinks", "split": "equal", "floating_index": None}
    assert setup.migrate_balance({"follow": "sources", "split": "remainder"})["follow"] == "sources"


def test_load_pre_1_3_3_file(tmp_path):
    old = {"format": setup.SETUP_FORMAT, "version": 1, "board": {}, "nets": ["T5"], "contacts": [],
           "balance": {"auto": False, "mode": "floating", "total_current_a": 8.0, "floating_index": None},
           "settings": {}}
    p = tmp_path / "old.kcd-setup.json"
    p.write_text(json.dumps(old))
    d = setup.load_setup(str(p))
    assert d["balance_migrated"] == {"follow": "off", "split": "remainder", "floating_index": None}


def test_new_file_keeps_legacy_keys_for_older_versions():
    d = setup.setup_dict([], follow="off", split="remainder")
    assert d["balance"]["auto"] is False and d["balance"]["mode"] == "floating"
    assert setup.migrate_balance(d["balance"]) == {"follow": "off", "split": "remainder", "floating_index": None}
