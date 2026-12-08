"""SWIG ActionPlugin glue (KiCad 9.x / 10.x): selection -> contacts, open the viewer, overlay hooks."""
from __future__ import annotations

import os
import traceback

import pcbnew
import wx

from . import kicad_swig, __version__


class SwigHooks:
    def __init__(self, board):
        self.board = board

    def selection_contacts(self, net=None):
        snap = kicad_swig.snapshot(self.board, [net] if net else None)
        return kicad_swig.selected_contacts(self.board, snap, net)

    def overlay(self, result, layer, q, log, palette):
        from .kicad_overlay import add_overlay
        return add_overlay(self.board, result, layer)

    def remove_overlay(self):
        from .kicad_overlay import remove_overlay
        return remove_overlay(self.board)

    def power_overlay(self, result, layer):
        from .kicad_overlay import add_power_overlay
        return add_power_overlay(self.board, result, layer)

    def remove_power_overlay(self):
        from .kicad_overlay import remove_power_overlay
        return remove_power_overlay(self.board)


def _ensure_deps(parent=None) -> bool:
    """numpy/scipy/matplotlib: use KiCad's Python if it has them, else the plugin's private folder, else fetch them
    once from PyPI (SHA-256 checked) with a progress dialog. No user action is needed."""
    from . import deps
    if not deps.missing() or (deps.activate() and not deps.missing()):
        return True
    dlg = wx.ProgressDialog("KiCad Current Density – first-run setup",
                            "Fetching numpy, scipy and matplotlib for KiCad's Python (one time, about 77 MB)…",
                            maximum=1000, parent=parent,
                            style=wx.PD_APP_MODAL | wx.PD_CAN_ABORT | wx.PD_ELAPSED_TIME | wx.PD_AUTO_HIDE)

    def progress(msg, frac):
        cont, _skip = dlg.Update(max(0, min(999, int(frac * 1000))), msg)
        return cont

    try:
        ok = deps.ensure(progress=progress)
    except Exception as ex:   # network, TLS, no wheel for this Python...
        dlg.Destroy()
        wx.MessageBox("KiCad Current Density could not set up its Python packages automatically:\n\n"
                      f"{ex}\n\nCheck the internet connection and try again. Packages go to\n{deps.deps_dir()}\n"
                      "(see the README, 'Troubleshooting the first-run setup').",
                      "KiCad Current Density – setup failed", wx.ICON_WARNING)
        return False
    dlg.Destroy()
    if not ok:
        wx.MessageBox("Setup finished but these packages still do not import: " + ", ".join(deps.missing()),
                      "KiCad Current Density – setup failed", wx.ICON_WARNING)
    return ok


def launch(board=None, parent=None):
    board = board or pcbnew.GetBoard()
    if not _ensure_deps(parent):
        return None
    from .viewer import ViewerFrame
    from .solver import Settings
    unfilled = [z for z in board.Zones() if not z.GetIsRuleArea() and not z.IsFilled()]
    if unfilled:
        if wx.MessageBox(f"{len(unfilled)} zone(s) are not filled. The analysis uses the zone FILL.\nRefill all zones now?",
                         "KiCad Current Density", wx.YES_NO | wx.ICON_QUESTION) == wx.YES:
            pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    busy = wx.BusyInfo("Reading copper…")
    try:
        snap = kicad_swig.snapshot(board)
        nets = kicad_swig.selected_nets(board)
        net = nets[0] if nets else None
        contacts = kicad_swig.selected_contacts(board, snap, net)
    finally:
        del busy
    # sensible default currents: first selected item sources 1 A, the rest sink equally
    if contacts:
        contacts[0].current = 1.0
        rest = contacts[1:]
        for c in rest:
            c.current = -1.0 / len(rest)
    frame = ViewerFrame(snap, contacts, nets[:1] if nets else [], Settings(), board, SwigHooks(board),
                        title_suffix=f"  (KiCad {pcbnew.Version()})")
    frame.Show()
    return frame


class CurrentDensityAction(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "Current Density / IR Drop"
        self.category = "Analysis"
        self.description = ("2.5-D DC current-density and voltage-drop analysis of traces, pours and vias. "
                            "Select source/sink pads first, or place them in the viewer.")
        self.show_toolbar_button = True
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for cand in (os.path.join(here, "icon.png"), os.path.join(here, "resources", "icon.png")):
            if os.path.exists(cand):
                self.icon_file_name = cand
                self.dark_icon_file_name = cand
                break

    def Run(self):
        log = os.path.join(os.path.expanduser("~"), "kicad_current_density_last_run.log")
        try:
            with open(log, "w", encoding="utf-8") as f:
                f.write("Run() called\n")
            self._frame = launch()
            with open(log, "a") as f:
                f.write(f"frame: {self._frame}\n")
        except Exception as ex:
            with open(log, "a") as f:
                f.write(traceback.format_exc())
            wx.MessageBox(f"{ex}\n\n{traceback.format_exc()}", "KiCad Current Density – error", wx.ICON_ERROR)
