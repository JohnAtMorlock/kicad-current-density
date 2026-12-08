import pytest

from kicad_current_density import theme


def test_luminance_and_threshold():
    assert theme.relative_luminance((0, 0, 0)) == 0
    assert theme.relative_luminance((255, 255, 255)) == pytest.approx(1.0)
    assert theme.is_dark((30, 32, 36)) and theme.is_dark((48, 52, 58))
    assert not theme.is_dark((255, 255, 255)) and not theme.is_dark((240, 240, 240))
    assert theme.contrast_text((30, 32, 36)) == (255, 255, 255)
    assert theme.contrast_text((255, 255, 255)) == (0, 0, 0)


def test_solver_progress_stages_and_cancel():
    pytest.importorskip("pcbnew")
    from kicad_current_density.loader import load
    from kicad_current_density.solver import solve, SolveCancelled
    from kicad_current_density.geometry import Contact
    snap = load("examples/kcd_test_board/kcd_test_board.kicad_pcb")[0]
    pads = {p.label: p for p in snap.pads}
    from kicad_current_density import padpick
    cs = []
    padpick.add_pads(cs, [pads["S5A.1"]], True); padpick.add_pads(cs, [pads["S5B.1"]], False)
    cs[0].current = 4; cs[1].current = -4
    seen, old = [], []
    solve(snap, ["T5"], cs, progress=lambda m, pct=None: seen.append((m, pct)))
    solve(snap, ["T5"], cs, progress=lambda m: old.append(m))          # legacy one-argument callback still works
    pcts = [p for _, p in seen]
    assert pcts == sorted(pcts) and pcts[0] == 10 and 90 in pcts
    assert any("meshing" in m for m, _ in seen) and any(m.startswith("solving") for m, _ in seen)
    assert len(old) == len(seen)
    with pytest.raises(SolveCancelled):
        solve(snap, ["T5"], cs, cancel=lambda: True)
