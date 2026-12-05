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


def _missing_deps():
    miss = []
    for m in ("numpy", "scipy", "matplotlib"):
        try:
            __import__(m)
        except Exception:
            miss.append(m)
    return miss


def launch(board=None, parent=None):
    board = board or pcbnew.GetBoard()
    miss = _missing_deps()
    if miss:
        wx.MessageBox("KiCad Current Density needs the Python packages: " + ", ".join(miss) +
                      "\n\nInstall them for KiCad's Python, e.g.\n  Linux (distro KiCad): sudo apt install python3-scipy python3-matplotlib"
                      "\n  Windows/macOS: open the KiCad command prompt and run\n    python -m pip install numpy scipy matplotlib",
                      "KiCad Current Density – missing packages", wx.ICON_WARNING)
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
            with open(log, "w") as f:
                f.write("Run() called\n")
            self._frame = launch()
            with open(log, "a") as f:
                f.write(f"frame: {self._frame}\n")
        except Exception as ex:
            with open(log, "a") as f:
                f.write(traceback.format_exc())
            wx.MessageBox(f"{ex}\n\n{traceback.format_exc()}", "KiCad Current Density – error", wx.ICON_ERROR)
