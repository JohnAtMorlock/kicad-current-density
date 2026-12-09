"""Exports follow the viewer: scale (linear / log), palette, map type, layer and overlays; light print style only
changes the background and text."""
import numpy as np
import pytest
from matplotlib.colors import LogNorm, Normalize
from helpers import plate, end_contacts
from kicad_current_density import report, report_html
from kicad_current_density.solver import solve, Settings

CS = end_contacts(30, 1.0)


@pytest.fixture(scope="module")
def res():
    return solve(plate(), ["N"], CS, Settings(cell_mm=0.2))


def map_image(fig):
    ims = [im for ax in fig.axes for im in ax.images if im.get_zorder() == 2]
    assert len(ims) == 1
    return ims[0]


def ends(cmap):
    return np.array(cmap(0.0)[:3]), np.array(cmap(1.0)[:3])


def lum(c):
    return float(np.dot(c, (0.2126, 0.7152, 0.0722)))


@pytest.mark.parametrize("log", [False, True])
def test_scale_follows_view(res, log):
    fig = report.render_figure(res, "F.Cu", "j", view=report.ViewState(q="j", layer="F.Cu", log=log), dpi=50)
    norm = map_image(fig).norm
    assert isinstance(norm, LogNorm) == log
    assert type(norm) is (LogNorm if log else Normalize)
    assert ("log scale" in fig.texts[0].get_text()) == log and ("linear scale" in fig.texts[0].get_text()) != log


@pytest.mark.parametrize("pal", report.PALETTES)
@pytest.mark.parametrize("print_light", [False, True])
def test_palette_follows_view_and_survives_light_print(res, pal, print_light):
    vs = report.ViewState(q="j", layer="F.Cu", palette=pal, print_light=print_light)
    fig = report.render_figure(res, "F.Cu", "j", view=vs, dpi=50)
    cm = map_image(fig).cmap
    ref = report.colormap(pal, "dark")                 # what the viewer draws
    assert np.allclose(cm(np.linspace(0, 1, 9)), ref(np.linspace(0, 1, 9)))
    lo, hi = ends(cm)
    if pal == "White-hot":                              # dense = white
        assert lum(hi) > 0.95 and lum(lo) < 0.05
    if pal == "Black-hot":                              # dense = black
        assert lum(lo) > 0.95 and lum(hi) < 0.05


def test_light_print_changes_only_background_and_text(res):
    d = report.render_figure(res, "F.Cu", "drop", view=report.ViewState(q="drop", log=True, palette="Black-hot"), dpi=50)
    l = report.render_figure(res, "F.Cu", "drop", view=report.ViewState(q="drop", log=True, palette="Black-hot",
                                                                         print_light=True), dpi=50)
    assert d.get_facecolor() != l.get_facecolor() and lum(l.get_facecolor()[:3]) > 0.9 > 0.3 > lum(d.get_facecolor()[:3])
    assert isinstance(map_image(d).norm, LogNorm) and isinstance(map_image(l).norm, LogNorm)
    assert map_image(d).cmap(0.0) == map_image(l).cmap(0.0) and map_image(d).cmap(1.0) == map_image(l).cmap(1.0)
    assert map_image(d).get_array().shape == map_image(l).get_array().shape


def test_overlay_toggles_follow_view(res):
    on = report.render_figure(res, "F.Cu", "j", view=report.ViewState(arrows=True, ghost=True), dpi=50)
    off = report.render_figure(res, "F.Cu", "j", view=report.ViewState(arrows=False, ghost=False), dpi=50)
    n_on = sum(len(ax.collections) for ax in on.axes) + sum(len(ax.images) for ax in on.axes)
    n_off = sum(len(ax.collections) for ax in off.axes) + sum(len(ax.images) for ax in off.axes)
    assert n_on > n_off
    assert len(off.axes[0].images) == 1                 # no ghost copper image


def test_saved_png_pixels_follow_scale_and_palette(res, tmp_path):
    from matplotlib.image import imread
    def png(name, **kw):
        p = str(tmp_path / name)
        report.render_figure(res, "F.Cu", "j", p, view=report.ViewState(**kw), dpi=60)
        return imread(p)[..., :3]
    lin, log = png("a.png"), png("b.png", log=True)
    wh, bh = png("c.png", palette="White-hot"), png("d.png", palette="Black-hot")
    assert not np.allclose(lin, log)
    assert not np.allclose(wh, bh)
    h, w = wh.shape[:2]
    mid = (slice(int(h * .35), int(h * .65)), slice(int(w * .1), int(w * .8)))
    assert wh[mid].mean() != bh[mid].mean()


def test_explicit_args_still_work_without_view(res):
    fig = report.render_figure(res, "F.Cu", "j", log=True, palette="White-hot", theme="dark", dpi=50)
    assert isinstance(map_image(fig).norm, LogNorm)


def test_html_follows_view(res, monkeypatch):
    calls = []
    real = report.render_figure
    def spy(*a, **kw):
        calls.append((a[2], kw.get("view"), kw.get("theme")))
        return real(*a, **kw)
    monkeypatch.setattr(report, "render_figure", spy)
    vs = report.ViewState(q="k", layer="F.Cu", log=True, palette="Black-hot")
    h = report_html.build_html(res, plate(), CS, [], "t", view=vs, maps=("j", "drop"))
    assert "log scale, palette Black-hot" in h and "Plots follow the viewer" in h
    assert [c[0] for c in calls] == ["k", "j", "drop"]          # the viewed map comes first
    assert all(c[1] is vs and c[2] == "light" for c in calls)    # white page: print background, view scale/palette
