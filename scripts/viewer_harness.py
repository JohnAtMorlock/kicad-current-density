"""Drive the real viewer window for screenshots/tests: load board, set net+contacts, solve, set display, capture.

usage: viewer_harness.py BOARD NET OUT_PREFIX --contact SPEC ... [--layer L] [--q j] [--log] [--cell 0.1]
       [--probe x,y] [--place-demo]
Screenshots are taken of the real window with ImageMagick `import` (X11), so they are genuine captures.
"""
import argparse, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import wx
from kicad_current_density.loader import load
from kicad_current_density.contacts import parse_spec
from kicad_current_density.viewer import ViewerFrame, RESOLUTIONS, QUANTITY_KEYS, TextDialog
from kicad_current_density.docs_text import DOCS

ap = argparse.ArgumentParser()
ap.add_argument("board"); ap.add_argument("net"); ap.add_argument("out")
ap.add_argument("--contact", action="append", default=[])
ap.add_argument("--layer"); ap.add_argument("--q", default="j"); ap.add_argument("--log", action="store_true")
ap.add_argument("--cell", default="Auto"); ap.add_argument("--probe", action="append", default=[])
ap.add_argument("--palette", type=int, default=0); ap.add_argument("--arrows", action="store_true")
ap.add_argument("--docs", action="store_true"); ap.add_argument("--zoom")
ap.add_argument("--presolve-shot", action="store_true")
a = ap.parse_args()

snap, board = load(a.board)
contacts = [parse_spec(snap, c, a.net) for c in a.contact]
app = wx.App(False)
fr = ViewerFrame(snap, contacts, [a.net])
fr.SetSize((1900, 1150)); fr.SetPosition((5, 5)); fr.Show()

def shot(name):
    wx.Yield(); time.sleep(0.8); wx.Yield()
    wid = fr.GetHandle()
    subprocess.run(["import", "-window", "root", "-crop", "1910x1190+0+0", name], check=False)
    print("saved", name, flush=True)

def step2():
    if a.presolve_shot:
        shot(a.out + "_presolve.png")
    sel = [r if r == "Auto" else r for r in RESOLUTIONS].index(a.cell)
    fr.res.SetSelection(sel)
    fr.on_solve(None)
    wait()

def wait():
    if fr.busy:
        wx.CallLater(300, wait); return
    if fr.result is None:
        print("solve failed", flush=True); shot(a.out + "_error.png"); wx.CallLater(500, fr.Close); return
    if a.layer and a.layer in fr.result.layers:
        fr.layer.SetStringSelection(a.layer)
    fr.q.SetSelection(QUANTITY_KEYS.index(a.q))
    fr.scale.SetSelection(1 if a.log else 0)
    fr.pal.SetSelection(a.palette)
    fr.cb_arrows.SetValue(a.arrows)
    for p in a.probe:
        x, y = map(float, p.split(","))
        fr.probes.append({"x": x, "y": y, "layer": fr.layer.GetStringSelection()})
    fr._refresh_probes()
    fr.redraw(keep_view=False)
    if a.zoom:
        x0, x1, y0, y1 = map(float, a.zoom.split(","))
        ax = fr.fig.axes[0]; ax.set_xlim(x0, x1); ax.set_ylim(y1, y0); fr.canvas.draw()
    # fake a hover readout in the middle of the hottest spot
    hs = fr.result.hotspots[0] if fr.result.hotspots else None
    if hs:
        r = fr.result.value_at(fr.layer.GetStringSelection(), hs["x"], hs["y"])
        if r:
            class E: pass
            e = E(); e.inaxes = fr.fig.axes[0]; e.xdata = hs["x"]; e.ydata = hs["y"]
            fr.on_motion(e)
    wx.CallLater(1200, final)

def final():
    shot(a.out + ".png")
    if a.docs:
        dlg = TextDialog(fr, "Documentation", DOCS); dlg.SetPosition((400, 150)); dlg.Show()
        wx.CallLater(1200, lambda: (shot(a.out + "_docs.png"), dlg.Destroy(), wx.CallLater(300, fr.Close)))
        return
    wx.CallLater(300, fr.Close)

wx.CallLater(1500, step2)
app.MainLoop()
