"""Copper thickness from Board Setup > Physical Stackup and via data from the board's own definitions.

Boards are generated with pcbnew scripting; the stackup text and the vias are then changed and the plugin's
R, dV and reported sources must follow.
"""
import math
import os
import re
import shutil
import sys

import pytest
pcbnew = pytest.importorskip("pcbnew")

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import make_examples as mk                                             # noqa: E402
from kicad_current_density.loader import load                          # noqa: E402
from kicad_current_density.contacts import parse_spec                  # noqa: E402
from kicad_current_density.geometry import Contact, rect_ring          # noqa: E402
from kicad_current_density.solver import solve, Settings               # noqa: E402
from kicad_current_density import physics                              # noqa: E402

TESTBOARD = os.path.join(HERE, "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")
RHO = physics.rho_at(25)
SIGMA = 1.0 / RHO
MM = pcbnew.FromMM

# stackups: (copper thicknesses in um, dielectric thicknesses in mm); inner weights differ from the outer ones
STACKS = {
    2: ([70, 35], [1.51]),
    4: ([70, 17.5, 35, 70], [0.2, 1.0, 0.2]),
    6: ([35, 17.5, 52.5, 17.5, 70, 35], [0.1, 0.3, 0.6, 0.3, 0.1]),
    8: ([35, 17.5, 17.5, 35, 52.5, 17.5, 17.5, 70], [0.1, 0.2, 0.3, 0.2, 0.3, 0.2, 0.1]),
}
LEN, W, EXT = 20.0, 1.0, 2.0


def layer_names(n):
    return ["F.Cu"] + [f"In{i}.Cu" for i in range(1, n - 1)] + ["B.Cu"]


def make_board(path, n, stack=True):
    """n-layer board with one 1 mm x 20 mm trace on every copper layer (own net each)."""
    b = mk.new_board(n, 1.6)
    ids = {nm: b.GetLayerID(nm) for nm in layer_names(n)}
    for k, nm in enumerate(layer_names(n)):
        mk.track(b, [(10, 10 + 5 * k), (10 + LEN, 10 + 5 * k)], W, ids[nm], f"N{k}")
    b.SetFileName(path)
    pcbnew.SaveBoard(path, b)
    with open(path[:-10] + ".kicad_pro", "w") as f:
        f.write('{"meta": {"filename": "x.kicad_pro", "version": 1}}\n')
    if stack:
        cu, di = STACKS[n]
        assert mk.add_stackup(path, cu, di)
    return path


def trace_R(snap, k, nm, st=None):
    y = 10 + 5 * k
    cs = [Contact("A", 2.0, [nm], polys={nm: [[rect_ring(10 - 1, y - 1, 10 + EXT, y + 1)]]}),
          Contact("B", -2.0, [nm], polys={nm: [[rect_ring(10 + LEN - EXT, y - 1, 10 + LEN + 1, y + 1)]]})]
    return solve(snap, [f"N{k}"], cs, st or Settings(cell_mm=0.1))


def expected_R(t_um):
    return RHO * (LEN - 2 * EXT) * 1e-3 / (W * 1e-3 * t_um * 1e-6)


def set_copper_um(path, name, um):
    """Rewrite one copper layer's thickness in the .kicad_pcb stackup (um=None deletes it)."""
    s = open(path).read()
    pat = re.compile(r'(\(layer "%s"\s*\(type "copper"\)\s*)\(thickness [0-9.eE+-]+\)' % re.escape(name))
    assert pat.search(s), name
    s = pat.sub(lambda m: m.group(1) + ("" if um is None else f"(thickness {um / 1000:.5f})"), s, count=1)
    open(path, "w").write(s)


# ---------------------------------------------------------------- thickness from the stackup
@pytest.mark.parametrize("n", [2, 4, 6, 8])
def test_every_layer_uses_its_own_stackup_thickness(tmp_path, n):
    p = make_board(str(tmp_path / f"b{n}.kicad_pcb"), n)
    snap = load(p)[0]
    cu, _ = STACKS[n]
    names = layer_names(n)
    assert [l.name for l in snap.layers] == names
    assert [l.thickness_mm * 1e3 for l in snap.layers] == pytest.approx(cu)
    assert all(l.from_stackup for l in snap.layers)
    for k, nm in enumerate(names):
        r = trace_R(snap, k, nm)
        assert r.thickness_source == {nm: "stackup"}
        assert r.thickness_mm[nm] * 1e3 == pytest.approx(cu[k])
        assert r.totals["r_eff_ohm"] == pytest.approx(expected_R(cu[k]), rel=0.015)
        assert not [w for w in r.warnings if w.startswith("WARNING")]


def test_layers_with_different_weights_give_different_R(tmp_path):
    p = make_board(str(tmp_path / "b6.kicad_pcb"), 6)
    snap = load(p)[0]
    R = [trace_R(snap, k, nm).totals["r_eff_ohm"] for k, nm in enumerate(layer_names(6))]
    cu = STACKS[6][0]
    for i in range(6):
        for j in range(6):
            assert R[i] / R[j] == pytest.approx(cu[j] / cu[i], rel=0.01)


def test_halving_stackup_copper_doubles_trace_R(tmp_path):
    p = str(tmp_path / "tb.kicad_pcb")
    shutil.copy(TESTBOARD, p)
    shutil.copy(TESTBOARD[:-10] + ".kicad_pro", p[:-10] + ".kicad_pro")

    def run(path):
        snap = load(path)[0]
        cs = [parse_spec(snap, "S2A.1=+2", "T2"), parse_spec(snap, "S2B.1=-2", "T2")]
        return solve(snap, ["T2"], cs, Settings(cell_mm=0.1))

    r1 = run(p)
    assert r1.thickness_source["F.Cu"] == "stackup" and r1.thickness_mm["F.Cu"] * 1e3 == pytest.approx(35)
    set_copper_um(p, "F.Cu", 17.5)
    r2 = run(p)
    assert r2.thickness_mm["F.Cu"] * 1e3 == pytest.approx(17.5)
    assert r2.thickness_source["F.Cu"] == "stackup"
    assert r2.totals["r_eff_ohm"] == pytest.approx(2 * r1.totals["r_eff_ohm"], rel=0.005)
    assert r2.totals["delta_v"] == pytest.approx(2 * r1.totals["delta_v"], rel=0.005)
    assert r2.totals["j_peak_amm2"] == pytest.approx(2 * r1.totals["j_peak_amm2"], rel=0.02)
    assert r2.totals["power_w"] == pytest.approx(2 * r1.totals["power_w"], rel=0.005)


def test_missing_layer_thickness_falls_back_with_a_warning_naming_the_layer(tmp_path):
    p = make_board(str(tmp_path / "b4.kicad_pcb"), 4)
    set_copper_um(p, "In2.Cu", None)
    snap = load(p)[0]
    assert [l.from_stackup for l in snap.layers] == [True, True, False, True]
    r = trace_R(snap, 2, "In2.Cu", Settings(cell_mm=0.1, default_copper_um=50.0))
    assert r.thickness_source["In2.Cu"] == "manual (no stackup thickness)"
    assert r.thickness_mm["In2.Cu"] * 1e3 == pytest.approx(50.0)
    assert r.totals["r_eff_ohm"] == pytest.approx(expected_R(50.0), rel=0.015)
    warn = [w for w in r.warnings if w.startswith("WARNING")]
    assert len(warn) == 1 and "In2.Cu" in warn[0] and "50.0 um" in warn[0]
    # the other layers keep their stackup values
    r0 = trace_R(snap, 1, "In1.Cu")
    assert r0.thickness_source["In1.Cu"] == "stackup"
    assert not [w for w in r0.warnings if w.startswith("WARNING")]


def test_board_without_a_stackup_uses_manual_values_and_says_so(tmp_path):
    p = make_board(str(tmp_path / "b4.kicad_pcb"), 4, stack=False)
    snap = load(p)[0]
    assert not any(l.from_stackup for l in snap.layers)
    r = trace_R(snap, 1, "In1.Cu")
    assert r.thickness_source["In1.Cu"] == "manual (no stackup thickness)"
    assert r.totals["r_eff_ohm"] == pytest.approx(expected_R(35.0), rel=0.015)
    assert any("In1.Cu" in w and w.startswith("WARNING") for w in r.warnings)


def test_manual_choice_and_overrides_are_labelled(tmp_path):
    p = make_board(str(tmp_path / "b4.kicad_pcb"), 4)
    snap = load(p)[0]
    r = trace_R(snap, 0, "F.Cu", Settings(cell_mm=0.1, use_stackup_thickness=False, default_copper_um=30.0))
    assert r.thickness_source["F.Cu"] == "manual (stackup ignored)"
    assert r.totals["r_eff_ohm"] == pytest.approx(expected_R(30.0), rel=0.015)
    r = trace_R(snap, 0, "F.Cu", Settings(cell_mm=0.1, thickness_override_um={"F.Cu": 20.0}))
    assert r.thickness_source["F.Cu"] == "manual (override)"
    assert r.totals["r_eff_ohm"] == pytest.approx(expected_R(20.0), rel=0.015)


def test_sources_reach_the_reports(tmp_path):
    import json
    from kicad_current_density import report
    p = make_board(str(tmp_path / "b4.kicad_pcb"), 4)
    set_copper_um(p, "In2.Cu", None)
    snap = load(p)[0]
    r = trace_R(snap, 2, "In2.Cu")
    meta = " ".join(report.metadata_lines(r, board_name="b4"))
    assert "In2.Cu 35 µm (1.00 oz, manual (no stackup thickness))" in meta and "via plating 25 µm (assumed)" in meta
    base = str(tmp_path / "rep")
    report.write_report(r, base, [], "b4")
    d = json.load(open(base + ".json"))
    assert d["thickness_source"] == {"In2.Cu": "manual (no stackup thickness)"}
    assert d["plating"]["source"].startswith("assumed")
    txt = open(base + ".txt").read()
    assert "source: manual (no stackup thickness)" in txt and "Via plating: 25 µm  source: assumed" in txt
    assert any("In2.Cu" in w for w in d["warnings"])


# ---------------------------------------------------------------- vias from the board
def via_board(path, n, drill, dia, top, bot, blind=None, micro=False):
    """pad A (top layer trace) -> one via (top..bot) -> trace on the bottom layer of the via, net VN."""
    b = mk.new_board(n, 1.6)
    names = layer_names(n)
    t, bt = b.GetLayerID(top), b.GetLayerID(bot)
    mk.track(b, [(10, 10), (20, 10)], 1.0, t, "VN")
    mk.track(b, [(20, 10), (30, 10)], 1.0, bt, "VN")
    v = mk.via(b, 20, 10, "VN", drill=drill, dia=dia, top=t, bot=bt, blind=blind)
    if micro:
        v.SetViaType(pcbnew.VIATYPE_MICROVIA)
        v.SetLayerPair(t, bt)          # set the span again: changing the type resets it
    b.SetFileName(path)
    pcbnew.SaveBoard(path, b)
    with open(path[:-10] + ".kicad_pro", "w") as f:
        f.write('{"meta": {"filename": "x.kicad_pro", "version": 1}, "net_settings": {"classes": [{"name": "Default", '
                '"via_diameter": 0.6, "via_drill": 0.3, "microvia_diameter": 0.3, "microvia_drill": 0.1}]}, '
                '"board": {"design_settings": {"via_dimensions": [{"diameter": 0.8, "drill": 0.4}]}}}\n')
    cu, di = STACKS[n]
    assert mk.add_stackup(path, cu, di)
    return path


def via_solve(path, top, bot, st=None):
    snap = load(path)[0]
    cs = [Contact("A", 3.0, [top], polys={top: [[rect_ring(9, 9, 11, 11)]]}),
          Contact("B", -3.0, [bot], polys={bot: [[rect_ring(29, 9, 31, 11)]]})]
    return snap, solve(snap, ["VN"], cs, st or Settings(cell_mm=0.1))


def barrel_R(snap, span, drill, plating_um):
    z = {l.name: l.z_mm for l in snap.layers}
    ro = drill / 2
    ri = ro - plating_um * 1e-3
    area = math.pi * (ro ** 2 - ri ** 2) * 1e-6
    rt = 0.0
    for a, b in zip(span[:-1], span[1:]):
        rt += abs(z[b] - z[a]) * 1e-3 / (SIGMA * area)
    return rt


def test_through_via_reports_its_own_definition_and_barrel_R_follows_the_formula(tmp_path):
    out = {}
    for drill, dia in ((0.2, 0.45), (0.3, 0.6), (0.4, 0.8)):
        p = via_board(str(tmp_path / f"v{drill}.kicad_pcb"), 4, drill, dia, "F.Cu", "B.Cu")
        snap, r = via_solve(p, "F.Cu", "B.Cu")
        v = snap.vias[0]
        assert (v.kind, v.layers) == ("through", ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"])
        assert v.drill == pytest.approx(drill) and v.diameter == pytest.approx(dia)
        vr = r.vias[0]
        assert vr.drill == pytest.approx(drill) and vr.pad_diameter == pytest.approx(dia)
        assert vr.resistance == pytest.approx(barrel_R(snap, v.layers, drill, 25.0), rel=1e-6)
        out[drill] = (vr.resistance, r.totals["r_eff_ohm"], r.totals["delta_v"])
    # barrel R scales like 1 / (r_o^2 - r_i^2): wider drill -> lower R, in the exact formula ratio
    f = lambda d: d ** 2 / 4 - (d / 2 - 0.025) ** 2
    assert out[0.2][0] / out[0.4][0] == pytest.approx(f(0.4) / f(0.2), rel=1e-6)
    # total R and dV follow: the difference between two boards equals the barrel R difference (+- funnelling)
    for a, b in ((0.2, 0.3), (0.3, 0.4)):
        assert out[a][1] > out[b][1]
        assert out[a][1] - out[b][1] == pytest.approx(out[a][0] - out[b][0], rel=0.25)
        assert out[a][2] == pytest.approx(out[a][1] * 3.0, rel=1e-3)          # dV = I R


def test_plating_thickness_scales_barrel_R_and_is_labelled(tmp_path):
    p = via_board(str(tmp_path / "v.kicad_pcb"), 4, 0.3, 0.6, "F.Cu", "B.Cu")
    snap, r25 = via_solve(p, "F.Cu", "B.Cu")
    _, r50 = via_solve(p, "F.Cu", "B.Cu", Settings(cell_mm=0.1, plating_um=50.0))
    assert r25.plating_source.startswith("assumed") and r50.plating_source == "manual entry"
    L = snap.vias[0].layers
    assert r25.vias[0].resistance == pytest.approx(barrel_R(snap, L, 0.3, 25.0), rel=1e-6)
    assert r50.vias[0].resistance == pytest.approx(barrel_R(snap, L, 0.3, 50.0), rel=1e-6)
    ratio = (0.15 ** 2 - 0.125 ** 2) / (0.15 ** 2 - 0.10 ** 2)
    assert r25.vias[0].resistance / r50.vias[0].resistance == pytest.approx(1 / ratio, rel=1e-6)


def test_via_type_and_layer_span_follow_the_board(tmp_path):
    cases = [
        ("through", "F.Cu", "B.Cu", dict()),
        ("blind", "F.Cu", "In1.Cu", dict(blind=True)),
        ("buried", "In1.Cu", "In2.Cu", dict(blind=True)),
        ("micro", "F.Cu", "In1.Cu", dict(micro=True)),
    ]
    for kind, top, bot, kw in cases:
        p = via_board(str(tmp_path / f"{kind}.kicad_pcb"), 4, 0.2, 0.4, top, bot, **kw)
        snap, r = via_solve(p, top, bot)
        v = snap.vias[0]
        assert v.kind == kind
        assert v.layers[0] == top and v.layers[-1] == bot
        assert r.vias[0].kind == kind and r.vias[0].layers == v.layers
        assert r.vias[0].resistance == pytest.approx(barrel_R(snap, v.layers, 0.2, 25.0), rel=1e-6)
    # a short span has a shorter barrel than the full through via
    Rs = {}
    for kind, top, bot, kw in cases[:2]:
        p = str(tmp_path / f"{kind}.kicad_pcb")
        snap, r = via_solve(p, top, bot)
        Rs[kind] = r.vias[0].resistance
    assert Rs["blind"] < Rs["through"] / 5


def test_via_barrel_length_follows_the_stackup(tmp_path):
    """Change the dielectric thickness in the stackup: the barrel (copper-to-copper) length and R follow."""
    p = via_board(str(tmp_path / "v.kicad_pcb"), 2, 0.3, 0.6, "F.Cu", "B.Cu")
    snap, r1 = via_solve(p, "F.Cu", "B.Cu")
    s = open(p).read()
    s2 = re.sub(r'(\(layer "dielectric 1"\s*\(type "core"\)\s*\(thickness )[0-9.]+', r"\g<1>0.755", s, count=1)
    assert s2 != s
    open(p, "w").write(s2)
    snap2, r2 = via_solve(p, "F.Cu", "B.Cu")
    L1 = abs(snap.layers[1].z_mm - snap.layers[0].z_mm)
    L2 = abs(snap2.layers[1].z_mm - snap2.layers[0].z_mm)
    assert L2 < L1 * 0.6
    assert r2.vias[0].resistance / r1.vias[0].resistance == pytest.approx(L2 / L1, rel=1e-6)


def test_netclass_and_board_setup_via_sizes_are_reported(tmp_path):
    import json
    from kicad_current_density import report
    p = via_board(str(tmp_path / "v.kicad_pcb"), 4, 0.4, 0.8, "F.Cu", "B.Cu")
    snap, r = via_solve(p, "F.Cu", "B.Cu")
    defs = json.loads(snap.meta["via_defs"])
    assert defs["netclasses"][0]["via_drill"] == 0.3 and defs["predefined"] == [{"diameter": 0.8, "drill": 0.4}]
    base = str(tmp_path / "rep")
    report.write_report(r, base, [], "v")
    txt = open(base + ".txt").read()
    assert "netclass 'Default': via 0.6/0.3 mm" in txt and "pre-defined via sizes (pad/drill, mm): 0.8/0.4" in txt
    assert "1 of 1 solved vias use a netclass or pre-defined size" in txt
    assert json.load(open(base + ".json"))["vias"][0]["pad_diameter_mm"] == pytest.approx(0.8)
    p2 = via_board(str(tmp_path / "v2.kicad_pcb"), 4, 0.25, 0.5, "F.Cu", "B.Cu")
    _, r2 = via_solve(p2, "F.Cu", "B.Cu")
    report.write_report(r2, base, [], "v2")
    assert "0 of 1 solved vias use a netclass or pre-defined size" in open(base + ".txt").read()


def test_testboard_via_drill_change(tmp_path):
    """Change the drill of the single-via test (VIA1) on the real test board; R follows the barrel formula."""
    def run(path):
        snap = load(path)[0]
        cs = [parse_spec(snap, "V1A.1=+4", "VIA1"), parse_spec(snap, "V1B.1=-4", "VIA1")]
        return snap, solve(snap, ["VIA1"], cs, Settings(cell_mm=0.1))

    p = str(tmp_path / "tb.kicad_pcb")
    shutil.copy(TESTBOARD, p)
    shutil.copy(TESTBOARD[:-10] + ".kicad_pro", p[:-10] + ".kicad_pro")
    snap0, r0 = run(p)
    b = pcbnew.LoadBoard(p)
    n = 0
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA" and t.GetNetname() == "VIA1":
            assert t.GetDrillValue() == MM(0.3)
            t.SetDrill(MM(0.2)); n += 1
    assert n == len([v for v in snap0.vias if v.net == "VIA1"]) == 2
    pcbnew.SaveBoard(p, b)
    snap1, r1 = run(p)
    assert [v.drill for v in snap0.vias if v.net == "VIA1"] == pytest.approx([0.3, 0.3])
    assert [v.drill for v in snap1.vias if v.net == "VIA1"] == pytest.approx([0.2, 0.2])
    for v0, v1 in zip(r0.vias, r1.vias):
        assert v0.resistance == pytest.approx(barrel_R(snap0, v0.layers, 0.3, 25.0), rel=1e-6)
        assert v1.resistance == pytest.approx(barrel_R(snap1, v1.layers, 0.2, 25.0), rel=1e-6)
    assert all(v.drill == pytest.approx(0.2) for v in r1.vias)
    assert r1.totals["delta_v"] > r0.totals["delta_v"]
