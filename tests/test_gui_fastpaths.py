"""Viewer fast paths: one paint per redraw, in-place redraws that match a full rebuild, pad-hover blitting and wheel
coalescing. Needs wxPython and a display: set KCD_GUI_TESTS=1."""
import os
import time

import numpy as np
import pytest

pytest.importorskip("wx")
pytestmark = pytest.mark.skipif(os.environ.get("KCD_GUI_TESTS") != "1", reason="set KCD_GUI_TESTS=1 (needs a display)")

BOARD = "examples/kcd_test_board/kcd_test_board.kicad_pcb"


class Ev:
    def __init__(self, ax, x, y, button="up"):
        self.inaxes, self.xdata, self.ydata, self.button, self.x, self.y = ax, x, y, button, 0, 0


@pytest.fixture(scope="module")
def env():
    import wx
    from kicad_current_density import padpick, viewer
    from kicad_current_density.loader import load
    snap = load(BOARD)[0]
    app = wx.App(False)
    f = viewer.ViewerFrame(snap, nets=["T5"])
    f.SetSize((1200, 800)); f.Show()
    n = {"draw": 0, "blit": 0}
    od, ob = f.canvas.draw, f.canvas.blit
    def draw(*a, **k): n["draw"] += 1; return od(*a, **k)
    def blit(*a, **k): n["blit"] += 1; return ob(*a, **k)
    f.canvas.draw, f.canvas.blit = draw, blit

    def settle(quiet=0.15):
        last = time.time()
        while time.time() - last < quiet:
            app.Yield(); time.sleep(0.005)
    settle(1.0)
    pads = {p.label: p for p in snap.pads}
    padpick.add_pads(f.contacts, [pads["S5A.1"]], True); padpick.add_pads(f.contacts, [pads["S5B.1"]], False)
    f._rebalance(); f._refresh_contacts(select=0)
    f.res.SetSelection(f.res.GetCount() - 2)
    f.on_solve(None)
    while f.busy:
        app.Yield(); time.sleep(0.05)
    settle(0.5)
    yield f, n, settle, pads
    f.Destroy()


def pixels(f):
    f.canvas.draw()
    return np.array(f.canvas.buffer_rgba()).copy()


def test_redraw_paints_once(env):
    f, n, settle, _ = env
    settle(); n.update(draw=0, blit=0)
    f.redraw(); settle()
    assert n["draw"] == 1                                       # the colour bar is aligned before that paint


def _same_as_full_rebuild(f):
    """Pixels of the in-place redraw == pixels after throwing the scene away and rebuilding the figure."""
    f.redraw(); a = np.array(f.canvas.buffer_rgba()).copy()
    f._scene = None; f.redraw(); b = np.array(f.canvas.buffer_rgba()).copy()
    assert a.shape == b.shape and np.array_equal(a, b)


def test_in_place_redraw_matches_full_rebuild(env):
    f, n, settle, _ = env
    f.redraw()
    sc = f._scene
    ax = f.fig.axes[0]
    for change in (lambda: f.cb_arrows.SetValue(True), lambda: f.scale.SetSelection(1),
                   lambda: f.pal.SetSelection(1), lambda: f.cb_ghost.SetValue(False), lambda: f.cb_vias.SetValue(False)):
        change()
        f.redraw()
        assert f._scene is sc and f.fig.axes[0] is ax          # same axes, rulers and colour bar kept
        a = np.array(f.canvas.buffer_rgba()).copy()
        sc_keep = f._scene; f._scene = None; f.redraw(); b = np.array(f.canvas.buffer_rgba()).copy()
        assert np.array_equal(a, b)
        f._scene = None; f.redraw(); sc = f._scene; ax = f.fig.axes[0]
    f.cb_arrows.SetValue(False); f.scale.SetSelection(0); f.pal.SetSelection(0)
    f.cb_ghost.SetValue(True); f.cb_vias.SetValue(True)
    for i in range(f.layer.GetCount()):
        f.layer.SetSelection(i); _same_as_full_rebuild(f)


def test_layout_change_falls_back_to_full_rebuild(env):
    f, n, settle, _ = env
    f.redraw(); sc = f._scene
    f.result, keep = None, f.result
    f.redraw()
    assert f._scene is not sc and f._scene["kind"] in ("preview", None.__class__) or f._scene is None or f._scene["kind"] == "preview"
    f.result = keep
    f.redraw()
    assert f._scene["kind"] == "solved"


def test_pad_hover_blits_and_matches_a_full_paint(env):
    f, n, settle, pads = env
    f.redraw(); settle()
    ax = f.fig.axes[0]
    p = pads["S5A.1"]
    n.update(draw=0, blit=0)
    f.on_hover(Ev(ax, p.x, p.y))
    assert f._hover_pad == "S5A.1" and n["draw"] == 0 and n["blit"] == 1
    assert all(a.get_animated() for a in f._hover_artists)
    blitted = np.array(f.canvas.buffer_rgba()).copy()
    f.canvas.draw()                                             # a full paint puts the same outline on top
    assert np.array_equal(blitted, np.array(f.canvas.buffer_rgba()))
    n.update(draw=0, blit=0)
    f.on_hover(Ev(ax, *(np.mean(ax.get_xlim()), np.mean(ax.get_ylim()))))
    assert f._hover_pad is None and n["draw"] == 0 and n["blit"] == 1
    clean = np.array(f.canvas.buffer_rgba()).copy()
    f._hover_artists = []; f._hover_pad = None
    assert np.array_equal(clean, pixels(f))                     # leaving restores the pixels without the outline


def test_hover_falls_back_to_a_paint_when_the_cache_is_stale(env):
    f, n, settle, pads = env
    f.redraw(); settle()
    ax = f.fig.axes[0]
    x0, x1 = ax.get_xlim(); ax.set_xlim(x0 + 0.1, x1 - 0.1)    # zoomed, not painted yet
    n.update(draw=0, blit=0)
    f.on_hover(Ev(ax, pads["S5A.1"].x, pads["S5A.1"].y))
    assert n["blit"] == 0
    settle()
    assert n["draw"] >= 1 and f._hover_pad == "S5A.1"
    f.on_hover(Ev(ax, np.mean(ax.get_xlim()), np.mean(ax.get_ylim()))); settle()
    f.redraw(); settle()


def test_wheel_burst_updates_the_view_at_once_and_paints_less(env):
    f, n, settle, _ = env
    f.redraw(); settle()
    ax = f.fig.axes[0]
    w0 = abs(np.diff(ax.get_xlim())[0])
    cx, cy = np.mean(ax.get_xlim()), np.mean(ax.get_ylim())
    n.update(draw=0, blit=0)
    for _ in range(8):
        f.on_scroll(Ev(ax, cx, cy, "up"))
    assert abs(np.diff(ax.get_xlim())[0]) == pytest.approx(w0 / 1.25 ** 8)    # limits are exact right away
    settle(0.3)
    assert 1 <= n["draw"] <= 3
    for _ in range(8):
        f.on_scroll(Ev(ax, cx, cy, "down"))
    settle(0.3)
    assert abs(np.diff(ax.get_xlim())[0]) == pytest.approx(w0)
