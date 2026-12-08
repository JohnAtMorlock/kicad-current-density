from types import SimpleNamespace as NS

from kicad_current_density import balance


def C(i, locked=False, area=1.0):
    import math
    return NS(current=i, locked=locked, layers=[], polys={}, diameter=2 * math.sqrt(area / math.pi))


def test_equal_split_sources_to_sinks():
    cs = [C(1), C(1), C(-4), C(-2)]
    ok, msg = balance.balance_side(cs, 6.0, "sources", "equal")
    assert ok and [c.current for c in cs[:2]] == [3.0, 3.0]
    assert [c.current for c in cs[2:]] == [-4, -2]


def test_equal_split_sinks_to_sources_negative():
    cs = [C(3), C(1), C(-1), C(-1)]
    ok, _ = balance.balance_side(cs, 4.0, "sinks", "equal")
    assert ok and [c.current for c in cs[2:]] == [-2.0, -2.0]


def test_area_split():
    cs = [C(-1, area=1), C(-1, area=3), C(8)]
    ok, _ = balance.balance_side(cs, 8.0, "sinks", "area")
    assert ok and abs(cs[0].current + 2) < 1e-12 and abs(cs[1].current + 6) < 1e-12


def test_locked_kept():
    cs = [C(1, locked=True), C(1), C(1), C(-10)]
    ok, _ = balance.balance_side(cs, 10.0, "sources", "equal")
    assert ok and cs[0].current == 1 and cs[1].current == 4.5 and cs[2].current == 4.5


def test_all_locked_error_changes_nothing():
    cs = [C(1, locked=True), C(2, locked=True), C(-9)]
    ok, msg = balance.balance_side(cs, 9.0, "sources", "equal")
    assert not ok and "locked" in msg and [c.current for c in cs] == [1, 2, -9]


def test_locked_exceeds_target_changes_nothing():
    cs = [C(5, locked=True), C(1), C(-2)]
    ok, msg = balance.balance_side(cs, 2.0, "sources", "equal")
    assert not ok and [c.current for c in cs] == [5, 1, -2]
