"""wx.svg / _nanosvg missing (some KiCad-bundled wxPython builds): the plugin must still import and use PNG icons."""
import importlib
import os
import sys

import pytest

wx = pytest.importorskip("wx")


@pytest.fixture
def no_svg(monkeypatch):
    from kicad_current_density import toolbar_png, wxsvg_compat
    import matplotlib.backends.backend_wx as bw          # import while wx.svg still works
    saved = {n: m for n, m in sys.modules.items() if n == "wx.svg" or n.startswith("wx.svg.")}
    for n in saved:
        monkeypatch.delitem(sys.modules, n, raising=False)
    monkeypatch.setitem(sys.modules, "wx.svg", None)       # makes `import wx.svg` raise ModuleNotFoundError
    monkeypatch.setattr(wxsvg_compat, "_STATE", None)
    monkeypatch.setattr(toolbar_png, "_installed", False)
    monkeypatch.setattr(bw.NavigationToolbar2Wx, "_icon", bw.NavigationToolbar2Wx.__dict__["_icon"])
    yield wxsvg_compat, toolbar_png, bw
    for n in [n for n in sys.modules if n == "wx.svg" or n.startswith("wx.svg.")]:
        sys.modules.pop(n, None)
    sys.modules.update(saved)


def test_missing_wx_svg_is_stubbed_and_png_fallback_installed(no_svg):
    compat, toolbar_png, bw = no_svg
    assert compat.ensure_wx_svg() is False
    assert isinstance(sys.modules["wx.svg"], type(sys)) and "placeholder" in sys.modules["wx.svg"].__doc__
    importlib.import_module("matplotlib.backends.backend_wx")     # would fail without the placeholder
    import kicad_current_density.viewer as viewer                 # imports the backend and installs the fallback
    assert viewer.toolbar_png.install(bw.NavigationToolbar2Wx) is True
    assert bw.NavigationToolbar2Wx._icon is toolbar_png.png_icon


def test_png_icons_exist_and_load(no_svg):
    _, toolbar_png, _ = no_svg
    for name in ("home", "back", "forward", "move", "zoom_to_rect", "subplots", "filesave"):
        assert os.path.isfile(os.path.join(toolbar_png.ICON_DIR, name + ".png"))
        assert open(os.path.join(toolbar_png.ICON_DIR, name + ".png"), "rb").read(8) == b"\x89PNG\r\n\x1a\n"
        if wx.App.Get() is not None:          # wx needs an App (and a display) to decode images
            bmp = toolbar_png.png_icon(name + ".svg")
            assert isinstance(bmp, wx.Bitmap) and bmp.IsOk() and bmp.GetWidth() == 24
    toolbar_png.png_icon("does_not_exist.svg")                     # text-label fallback, must not raise


def test_real_wx_svg_keeps_matplotlib_icons():
    from kicad_current_density import toolbar_png, wxsvg_compat
    if not wxsvg_compat.ensure_wx_svg():
        pytest.skip("this wxPython has no usable wx.svg")
    import matplotlib.backends.backend_wx as bw
    assert toolbar_png.install(bw.NavigationToolbar2Wx) is False
