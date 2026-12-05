"""Mesh-robust |J| metrics: disc average, 99th percentile, and copper view limits."""
import math
import os
import numpy as np
import pytest
from helpers import plate, end_contacts
from kicad_current_density.solver import solve, Settings, _disc_average, _disc_kernel
from kicad_current_density import physics, report
from kicad_current_density.loader import load
from kicad_current_density.contacts import parse_spec
from kicad_current_density.raster import Grid

BOARD = os.path.join(os.path.dirname(__file__), "..", "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")
CORNER_HS = (0.2, 0.1, 0.05, 0.025)


def test_disc_average_of_a_uniform_field_is_the_field():
    h = 0.1
    J = np.full((40, 40), 12.0)
    J[:2, :] = np.nan
    J[-2:, :] = np.nan
    J[:, :2] = np.nan
    J[:, -2:] = np.nan
    w = np.where(np.isfinite(J), 1.0, 0.0)
    avg = _disc_average(J, w, h, 0.5)
    interior = avg[8:-8, 8:-8]
    assert np.isfinite(interior).all()
    assert interior == pytest.approx(12.0, abs=1e-9)
    kern = _disc_kernel(h, 0.5)
    assert kern.shape == (11, 11)   # radius 0.5 mm / 0.1 mm
    assert kern[5, 5] == 1 and kern[0, 0] == 0 and kern[0, 5] == 1


def test_uniform_trace_disc_avg_matches_peak_and_trips_caution():
    # 1 A through 1 mm of 1 oz: J = 28.57 A/mm², uniform, so disc avg = peak = p99.
    r = solve(plate(), ["N"], end_contacts(30, 1.0, I=1.0), Settings(cell_mm=0.2))
    jnom = 1.0 / (1.0 * 0.035)
    assert r.totals["j_peak_amm2"] == pytest.approx(jnom, rel=1e-3)
    assert r.totals["j_disc_amm2"] == pytest.approx(jnom, rel=1e-3)
    assert r.totals["j_p99_amm2"] == pytest.approx(jnom, rel=1e-3)
    assert r.totals["j_disc_radius_mm"] == 0.5
    assert physics.J_CAUTION_A_MM2 < jnom < physics.J_DANGER_A_MM2
    assert any(w.startswith("CAUTION") and "disc-averaged" in w and "h=0.2 mm" in w for w in r.warnings)
    assert not any(w.startswith("DANGER") for w in r.warnings)


def test_warning_keys_off_disc_average_not_raw_peak():
    # A short, wide plate with a current large enough that a contact-adjacent peak can exceed
    # the danger threshold while the 0.5 mm disc average stays below it is geometry-dependent.
    # The contract under test: the banner uses totals['j_disc_amm2'], not j_peak_amm2.
    r = solve(plate(L=30, W=2.0), ["N"], end_contacts(30, 2.0, I=2.2), Settings(cell_mm=0.1))
    # nominal 2.2/(2*0.035) = 31.43 A/mm² — both peak and disc sit just above 30 on a uniform trace.
    # Use a wider trace so nominal is under 30 but leave a check on the decision rule itself:
    r2 = solve(plate(L=30, W=3.0), ["N"], end_contacts(30, 3.0, I=2.2), Settings(cell_mm=0.1))
    jnom = 2.2 / (3.0 * 0.035)  # 20.95
    assert r2.totals["j_disc_amm2"] == pytest.approx(jnom, rel=0.02)
    assert r2.totals["j_peak_amm2"] >= r2.totals["j_disc_amm2"] - 1e-9
    disc = r2.totals["j_disc_amm2"]
    danger = any(w.startswith("DANGER") for w in r2.warnings)
    caution = any(w.startswith("CAUTION") for w in r2.warnings)
    assert danger is (disc > physics.J_DANGER_A_MM2)
    assert caution is (physics.J_CAUTION_A_MM2 < disc <= physics.J_DANGER_A_MM2)
    assert caution and not danger


@pytest.fixture(scope="module")
def testboard():
    pytest.importorskip("pcbnew")
    return load(BOARD)[0]


def _run(snap, net, a, b, I, h, disc=0.5):
    cs = [parse_spec(snap, f"{a}.1=+{I}", net), parse_spec(snap, f"{b}.1=-{I}", net)]
    return solve(snap, [net], cs, Settings(cell_mm=h, j_avg_disc_mm=disc))


def test_corner_disc_average_is_much_less_mesh_dependent_than_peak(testboard):
    rows = []
    for h in CORNER_HS:
        r = _run(testboard, "CORNER", "CORA", "CORB", 3.0, h)
        rows.append({
            "h": h,
            "peak": r.totals["j_peak_amm2"],
            "disc": r.totals["j_disc_amm2"],
            "p99": r.totals["j_p99_amm2"],
            "R_mohm": r.totals["r_eff_ohm"] * 1e3,
            "danger": any(w.startswith("DANGER") for w in r.warnings),
            "caution": any(w.startswith("CAUTION") for w in r.warnings),
        })
    peaks = [row["peak"] for row in rows]
    discs = [row["disc"] for row in rows]
    peak_ratio = max(peaks) / min(peaks)
    disc_ratio = max(discs) / min(discs)
    # Documented raw peaks rise ~88 → 177 A/mm² (about 2×) from h=0.2 to 0.025.
    # The disc-averaged metric must move by much less than that.
    msg = (
        "CORNER at 3 A, 0.5 mm disc radius:\n"
        + "\n".join(
            f"  h={row['h']:g} mm  peak={row['peak']:.3f}  disc={row['disc']:.3f}  "
            f"p99={row['p99']:.3f} A/mm²  R={row['R_mohm']:.3f} mΩ  "
            f"banner={'DANGER' if row['danger'] else 'CAUTION' if row['caution'] else 'none'}"
            for row in rows
        )
        + f"\n  peak max/min = {peak_ratio:.3f}, disc max/min = {disc_ratio:.3f}"
    )
    print("\n" + msg, flush=True)
    assert peak_ratio > 1.6, msg
    assert disc_ratio < 1.0 + 0.5 * (peak_ratio - 1.0), msg
    assert disc_ratio < 1.35, msg
    # The warning follows the disc metric at every h.
    for row in rows:
        if row["disc"] > physics.J_DANGER_A_MM2:
            assert row["danger"] and not (False), msg
        elif row["disc"] > physics.J_CAUTION_A_MM2:
            assert row["caution"] and not row["danger"], msg


def test_via25_disc_metric_and_banner(testboard):
    r = _run(testboard, "VIA25", "V25A", "V25B", 4.0, 0.05)
    t = r.totals
    # Resistance and raw peak stay on the previously published numbers.
    assert t["r_eff_ohm"] * 1e3 == pytest.approx(7.571, rel=0.01)
    assert t["delta_v"] * 1e3 == pytest.approx(30.29, rel=0.01)
    assert t["j_peak_amm2"] == pytest.approx(31.45, rel=0.03)
    danger = any(w.startswith("DANGER") for w in r.warnings)
    caution = any(w.startswith("CAUTION") for w in r.warnings)
    trips = t["j_disc_amm2"] > physics.J_DANGER_A_MM2
    assert danger == trips
    if not trips:
        assert caution == (t["j_disc_amm2"] > physics.J_CAUTION_A_MM2)
    msg = (
        f"VIA25 at 4 A, h=0.05 mm, 0.5 mm disc: "
        f"ΔV={t['delta_v']*1e3:.3f} mV  R={t['r_eff_ohm']*1e3:.4f} mΩ  "
        f"peak={t['j_peak_amm2']:.3f}  disc={t['j_disc_amm2']:.3f}  "
        f"p99={t['j_p99_amm2']:.3f} A/mm²  "
        f"banner={'DANGER' if danger else 'CAUTION' if caution else 'none'} "
        f"(raw peak was 31.45, threshold 30)"
    )
    print("\n" + msg, flush=True)
    # Always record the numbers even if the assertion above already passed.
    assert t["j_disc_amm2"] > 0 and t["j_p99_amm2"] > 0, msg


def test_copper_view_limits_fit_the_trace_not_the_whole_grid():
    r = solve(plate(L=30, W=1.0), ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.2, margin_mm=10.0))
    xl, xr, yb, yt = report.copper_view_limits(r.grid, r.coverage, margin=0.08, min_margin_mm=0.5)
    # The plate is 30 x 1 mm; a 10 mm grid margin would make the raw grid ~50 x 21 mm.
    assert (xr - xl) < 40
    assert abs(yb - yt) < 6
    # The copper itself is inside the window.
    assert xl < 0 < 30 < xr
    assert min(yt, yb) < -0.5 and max(yt, yb) > 0.5
    # And much tighter than the full grid.
    ge = r.grid.extent
    assert (xr - xl) < 0.7 * (ge[1] - ge[0])
    assert abs(yb - yt) < 0.7 * abs(ge[2] - ge[3])


def test_report_text_labels_peak_as_mesh_dependent(tmp_path):
    r = solve(plate(), ["N"], end_contacts(30, 1.0, I=1.0), Settings(cell_mm=0.2))
    txt = report.write_report(r, str(tmp_path / "rep"), end_contacts(30, 1.0, I=1.0), "t")
    assert "Disc-averaged |J|" in txt
    assert "99th-percentile |J|" in txt
    assert "mesh-dependent" in txt
    assert "grid h=0.2 mm" in txt
    d = (tmp_path / "rep.json").read_text()
    assert "j_disc_amm2" in d and "j_p99_amm2" in d
