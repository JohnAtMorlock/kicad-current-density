"""Regression tests for the 2026-12-30 stress-test fixes: invalid CLI options and contacts exit 2 with 'ERROR:'."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "src"))
EX1 = os.path.join(HERE, "..", "examples", "ex1_straight_trace", "ex1_straight_trace.kicad_pcb")
LAUNCH = ("import sys,runpy; sys.path.insert(0, %r); sys.argv=['kicad_current_density']+sys.argv[1:]; "
          "runpy.run_module('kicad_current_density', run_name='__main__')") % SRC


def run(tmp_path, *args, board=EX1):
    out = tmp_path / "out"
    p = subprocess.run([sys.executable, "-c", LAUNCH, "solve", board, *args, "--out", str(out)],
                       capture_output=True, text=True, timeout=300)
    files = list(out.iterdir()) if out.exists() else []
    return p, files


BASE = ["--net", "VBUS", "-c", "J1=+5", "-c", "J2=-5"]


@pytest.mark.parametrize("extra", [
    ["--cell", "0"], ["--cell", "-0.1"], ["--cell", "nan"], ["--cell", "inf"],
    ["--copper-um", "-35", "--ignore-stackup"], ["--copper-um", "0", "--ignore-stackup"],
    ["--copper-um", "nan", "--ignore-stackup"], ["--copper-um", "inf"],
    ["--solver", "bogus"], ["--quantities", "bogus"], ["--quantities", "j,bogus"], ["--temp", "nan"],
])
def test_bad_options_exit_2_before_solving(tmp_path, extra):
    p, files = run(tmp_path, *BASE, *extra)
    assert p.returncode == 2, (p.returncode, p.stderr[-500:])
    assert "Traceback" not in p.stderr
    assert "ERROR:" in p.stderr
    assert files == [], "no output files should be written for rejected options"


@pytest.mark.parametrize("args", [
    ["--net", "VBUS", "-c", "J1=+5", "-c", "J99=-5"],
    ["--net", "NOPE", "-c", "J1=+5", "-c", "J2=-5"],
    ["--net", "VBUS", "-c", "J1=nan", "-c", "J2=-5"],
    ["--net", "VBUS", "-c", "J1=inf", "-c", "J2=-inf"],
    ["-c", "J1=+5", "-c", "J2=-5"],
])
def test_bad_contacts_exit_2(tmp_path, args):
    p, files = run(tmp_path, *args)
    assert p.returncode == 2, (p.returncode, p.stderr[-500:])
    assert "Traceback" not in p.stderr
    assert "ERROR:" in p.stderr


def test_empty_board_with_contacts_exit_2(tmp_path):
    b = tmp_path / "empty.kicad_pcb"
    b.write_text('(kicad_pcb (version 20240108) (generator "pcbnew") (layers (0 "F.Cu" signal) (31 "B.Cu" signal)))\n')
    p, _ = run(tmp_path, "-c", "J1=+1", "-c", "J2=-1", board=str(b))
    assert p.returncode == 2
    assert "Traceback" not in p.stderr and "ERROR:" in p.stderr


def test_nominal_solve_still_works(tmp_path):
    p, files = run(tmp_path, *BASE)
    assert p.returncode == 0, p.stderr[-800:]
    assert files


def test_solver_api_rejects_bad_settings():
    from kicad_current_density.solver import Settings, SolveError, _validate_settings
    for kw in (dict(cell_mm=0), dict(cell_mm=float("nan")), dict(default_copper_um=-35),
               dict(default_copper_um=float("inf")), dict(solver="bogus")):
        with pytest.raises(SolveError):
            _validate_settings(Settings(**kw))
    _validate_settings(Settings())


ASPECT = os.path.join(os.path.dirname(HERE), "..", "plugin-stress-tests", "boards", "wave2", "aspect_100x0p1.kicad_pcb")


def _solve_aspect(cell):
    from kicad_current_density.loader import load
    from kicad_current_density.contacts import parse_spec
    from kicad_current_density.solver import solve, Settings
    snap, _ = load(os.path.abspath(ASPECT), ["THIN"], False)
    cs = [parse_spec(snap, "J1=+0.1", "THIN"), parse_spec(snap, "J2=-0.1", "THIN")]
    return solve(snap, ["THIN"], cs, Settings(cell_mm=cell))


def _coarse(res):
    return [w for w in res.warnings if "coarser than the narrowest track" in w]


COARSE_BOARD_PRESENT = os.path.isfile(ASPECT)


@pytest.mark.skipif(not COARSE_BOARD_PRESENT, reason="wave-2 aspect-ratio board not present")
def test_coarse_cell_warning_fires_when_cell_exceeds_track_width():
    res = _solve_aspect(0.2)
    w = _coarse(res)
    assert len(w) == 1, res.warnings
    assert "0.1 mm" in w[0] and "0.2 mm" in w[0]


@pytest.mark.skipif(not COARSE_BOARD_PRESENT, reason="wave-2 aspect-ratio board not present")
def test_coarse_cell_warning_absent_when_cell_is_finer_than_track():
    assert _coarse(_solve_aspect(0.05)) == []
    assert _coarse(_solve_aspect(0.1)) == []
