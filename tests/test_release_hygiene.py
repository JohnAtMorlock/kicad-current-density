"""The version lives in one place; context menus open where the user clicked."""
import pathlib
import re

import pytest

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "kicad_current_density"


def test_version_is_defined_once():
    from kicad_current_density import __version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    hits = []
    for f in SRC.glob("*.py"):
        if f.name == "__init__.py":
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if __version__ in line and "before" not in line:
                hits.append(f"{f.name}:{n}")
    assert not hits, f"hard-coded version string: {hits}"


def test_jwarning_wording_matches_results_text():
    from kicad_current_density import solver
    src = pathlib.Path(solver.__file__).read_text(encoding="utf-8")
    assert "Disc-avg |J|" in src and "disc-averaged |J|" not in src and "A/mm^2 >" not in src


def test_menu_position_comes_from_the_event():
    wx = pytest.importorskip("wx")
    from kicad_current_density.viewer import ViewerFrame

    class Gui:                                  # a wx mouse event as matplotlib hands it over
        def GetPosition(self):
            return wx.Point(30, 40)

    class Mpl:
        guiEvent = Gui()

    class List:
        def GetPoint(self):
            return wx.Point(5, 6)

    class Bare:
        x, y = 10, 90

    class Win:
        def GetClientSize(self):
            return wx.Size(200, 100)

    assert ViewerFrame._event_pos(Mpl(), None) == wx.Point(30, 40)
    assert ViewerFrame._event_pos(List(), None) == wx.Point(5, 6)
    assert ViewerFrame._event_pos(Bare(), Win()) == wx.Point(10, 10)
    assert ViewerFrame._event_pos(object(), None) == wx.DefaultPosition
