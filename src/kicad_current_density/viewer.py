"""wxPython + matplotlib viewer: net picker, footprint-pad sources and sinks, solve, heat maps, probes, exports.
Dark UI; exports can use the light print style.
Runs standalone (python -m kicad_current_density view board.kicad_pcb) or inside KiCad (SWIG ActionPlugin
or IPC plugin) with a `hooks` object that talks to the board.
"""
from __future__ import annotations

import copy
import math
import os
import threading
import time
import traceback
from typing import List, Optional

import numpy as np
import wx
import matplotlib
matplotlib.use("WXAgg")
from matplotlib.collections import EllipseCollection
from matplotlib.figure import Figure
from .wxsvg_compat import ensure_wx_svg
ensure_wx_svg()          # Matplotlib's wx backend imports wx.svg; stub it if its _nanosvg extension is missing
from matplotlib.backends.backend_wxagg import FigureCanvasWxAgg, NavigationToolbar2WxAgg
from . import toolbar_png
toolbar_png.install(NavigationToolbar2WxAgg)

from . import theme, entry, kicad_theme
from . import balance, ipc2152, keys, padpick, physics, power, report, report_html, setup, __version__
from .docs_text import DOCS, HELP, SHORTCUTS
from .geometry import BoardSnapshot, Contact
from .raster import Grid, SuperMask
from .solver import Settings, SolveCancelled, SolveError, solve

BG = wx.Colour(30, 32, 36)
PANEL = wx.Colour(38, 41, 46)
FIELD = wx.Colour(48, 52, 58)
FG = wx.Colour(225, 225, 225)
MUTED = wx.Colour(160, 165, 172)
ACCENT = wx.Colour(255, 140, 64)
WARN_Y = wx.Colour(255, 205, 60)
WARN_R = wx.Colour(255, 85, 75)
OK_G = wx.Colour(120, 210, 120)
SRC_C = wx.Colour(255, 90, 79)
SNK_C = wx.Colour(90, 160, 255)
INVALID_BG = wx.Colour(120, 30, 30)
INVALID_FG = wx.Colour(255, 255, 255)
PLOT_THEME = None            # map colours when a KiCad theme or the light system palette applies
PALETTE = {}
ZOOM_PAINT_GAP = 0.03        # s: wheel ticks arriving faster than this share one repaint


def apply_system_palette(force_dark=None):
    """Rebind the module colour constants from the desktop / KiCad widget colours (call after a wx.App exists)."""
    global BG, PANEL, FIELD, FG, MUTED, ACCENT, WARN_Y, WARN_R, OK_G, SRC_C, SNK_C, INVALID_BG, INVALID_FG, PALETTE
    def rgb(c):
        return (c.Red(), c.Green(), c.Blue())
    try:
        bg = rgb(wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW))
        fg = rgb(wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT))
        btn = rgb(wx.SystemSettings.GetColour(wx.SYS_COLOUR_BTNFACE))
        hl = rgb(wx.SystemSettings.GetColour(wx.SYS_COLOUR_HIGHLIGHT))
    except Exception:
        return
    dark = theme.is_dark(bg) if force_dark is None else force_dark
    p = theme.system_palette(bg, fg, btn, hl, dark)
    PALETTE = p
    C = wx.Colour
    BG, PANEL, FIELD, FG = C(*p["bg"]), C(*p["panel"]), C(*p["field"]), C(*p["fg"])
    MUTED, ACCENT, WARN_Y, WARN_R, OK_G = C(*p["muted"]), C(*p["accent"]), C(*p["warn"]), C(*p["error"]), C(*p["ok"])
    SRC_C, SNK_C = C(*p["source"]), C(*p["sink"])
    INVALID_BG, INVALID_FG = C(*p["invalid_bg"]), C(*p["invalid_fg"])

QUANTITY_KEYS = ["drop", "j", "k", "pmm", "p", "copper"]
QUANTITY_LABELS = ["Voltage drop [mV]", "|J| current density [A/mm²]", "Current per width [A/mm]",
                   "Power density [W/mm²]", "Power density [W/cm²]", "Copper (coverage)"]
RESOLUTIONS = ["Auto", "0.05", "0.075", "0.1", "0.15", "0.2", "0.25", "0.35", "0.5"]


def _style(w, bg=None, fg=None):
    bg = PANEL if bg is None else bg
    fg = FG if fg is None else fg
    try:
        w.SetBackgroundColour(bg)
        w.SetForegroundColour(fg)
    except Exception:
        pass
    return w


class TextDialog(wx.Dialog):
    def __init__(self, parent, title, text):
        super().__init__(parent, title=title, size=(760, 640), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        _style(self, BG)
        tc = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        tc.SetFont(wx.Font(10, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL))
        _style(tc, FIELD)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(tc, 1, wx.EXPAND | wx.ALL, 8)
        b = wx.Button(self, wx.ID_OK, "Close")
        s.Add(b, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(s)
        theme.apply_contrast(self)


class PadDialog(wx.Dialog):
    """Pick footprint pads (REF.PAD) from a filtered list. Enter = Add, Escape = Cancel."""

    def __init__(self, parent, snap, nets, source=True, kicad_selection=None):
        super().__init__(parent, title="Add pads as sources / sinks", size=(560, 560),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        _style(self, BG)
        self.snap, self.nets = snap, list(nets)
        self.kicad_selection = kicad_selection      # callable -> list of contact names, or None
        self.entries: List[padpick.PadEntry] = []
        self.chosen: List[padpick.PadEntry] = []
        s = wx.BoxSizer(wx.VERTICAL)
        lbl = wx.StaticText(self, label="Filter by reference, pad, net or type (SMD / THT); several words must all match:")
        _style(lbl, BG, FG)
        s.Add(lbl, 0, wx.ALL, 8)
        self.filter = wx.SearchCtrl(self)
        self.filter.ShowCancelButton(True)
        _style(self.filter, FIELD)
        self.filter.Bind(wx.EVT_TEXT, lambda e: self._fill())
        s.Add(self.filter, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.lst = wx.ListCtrl(self, style=wx.LC_REPORT)
        _style(self.lst, FIELD)
        for i, (c, w) in enumerate((("Pad", 90), ("Net", 150), ("Type", 50), ("Copper layers", 220))):
            self.lst.InsertColumn(i, c, width=w)
        self.lst.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda e: self.EndModal(wx.ID_OK))
        s.Add(self.lst, 1, wx.EXPAND | wx.ALL, 8)
        self.count = wx.StaticText(self, label="")
        _style(self.count, BG, MUTED)
        s.Add(self.count, 0, wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.as_ = wx.RadioBox(self, label="Add as", choices=["Source (+)", "Sink (−)"], style=wx.RA_HORIZONTAL)
        self.as_.SetSelection(0 if source else 1)
        _style(self.as_, BG, FG)
        row.Add(self.as_, 0, wx.RIGHT, 8)
        if kicad_selection is not None:
            b = wx.Button(self, label="Select KiCad &selection")
            b.SetToolTip("Select the pads that are currently selected in the PCB editor")
            b.Bind(wx.EVT_BUTTON, self.on_kicad)
            row.Add(b, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(row, 0, wx.ALL, 8)
        bs = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, "&Add")
        ok.SetToolTip("Add the selected pads (Enter)")
        ok.SetDefault()
        ca = wx.Button(self, wx.ID_CANCEL, "Cancel")
        ca.SetToolTip("Close without adding (Esc)")
        bs.AddButton(ok); bs.AddButton(ca); bs.Realize()
        s.Add(bs, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(s)
        self.SetAffirmativeId(wx.ID_OK); self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self._fill()
        self.filter.SetFocus()
        theme.apply_contrast(self)

    def _fill(self):
        self.entries = padpick.list_pads(self.snap, self.nets, self.filter.GetValue())
        self.lst.DeleteAllItems()
        for i, e in enumerate(self.entries):
            self.lst.InsertItem(i, e.label)
            self.lst.SetItem(i, 1, e.net)
            self.lst.SetItem(i, 2, e.kind)
            self.lst.SetItem(i, 3, "all through barrel: " + "/".join(e.layers) if e.kind == "THT" else "/".join(e.layers))
        self.count.SetLabel(f"{len(self.entries)} pad(s) on the checked net(s)")

    def on_kicad(self, evt):
        try:
            names = self.kicad_selection()
        except Exception as ex:
            wx.MessageBox(f"Could not read the KiCad selection:\n{ex}", "KiCad selection", wx.ICON_ERROR)
            return
        self.filter.ChangeValue("")
        self._fill()
        hit = padpick.entries_for_selection(self.entries, names)
        for i, e in enumerate(self.entries):
            self.lst.Select(i, e in hit)
        if hit:
            self.lst.EnsureVisible(self.entries.index(hit[0]))
        else:
            wx.MessageBox("No pads of the checked net(s) are selected in the PCB editor.", "KiCad selection")

    def on_ok(self, evt):
        sel = []
        i = self.lst.GetFirstSelected()
        while i != -1:
            sel.append(self.entries[i])
            i = self.lst.GetNextSelected(i)
        if not sel:
            wx.MessageBox("Select one or more pads in the list (Ctrl/Shift-click for several).", "Add pads")
            return
        self.chosen = sel
        self.EndModal(wx.ID_OK)

    @property
    def is_source(self):
        return self.as_.GetSelection() == 0


DEFAULT_FRAME_SIZE = (1600, 1000)


def fitted_frame_size(want, client_area, decorations=(0, 0)):
    """Initial frame size that fits inside the display's client area (screen minus panels/taskbars) including the
    window manager decorations. ``client_area`` and ``decorations`` are (w, h) in pixels."""
    avail_w = client_area[0] - decorations[0]
    avail_h = client_area[1] - decorations[1]
    return (max(320, min(want[0], avail_w)), max(240, min(want[1], avail_h)))


class ViewerFrame(wx.Frame):
    def _fit_to_display(self):
        """Shrink the initial size so the window, title bar included, fits on a small screen (e.g. 1000 px tall)."""
        try:
            idx = wx.Display.GetFromWindow(self)
            disp = wx.Display(idx if idx != wx.NOT_FOUND else 0)
            ca = disp.GetClientArea()
            gs, cs = self.GetSize(), self.GetClientSize()
            # decorations are unknown before the window is mapped; reserve a typical title bar + borders
            dec = (max(0, gs.width - cs.width) + 8, max(0, gs.height - cs.height) + 40)
            w, h = fitted_frame_size(DEFAULT_FRAME_SIZE, (ca.width, ca.height), dec)
            self.SetSize((w, h))
            self.SetPosition((ca.x + max(0, (ca.width - w) // 2), ca.y + max(0, min(20, ca.height - h))))
        except Exception:
            pass

    def __init__(self, snap: BoardSnapshot, contacts=None, nets=None, settings: Optional[Settings] = None,
                 board=None, hooks=None, title_suffix=""):
        super().__init__(None, title=f"KiCad Current Density – {snap.name}{title_suffix}", size=(1600, 1000))
        self._fit_to_display()
        apply_system_palette()
        self.snap = snap
        self.board = board
        self.hooks = hooks
        self.st = settings or Settings()
        self.contacts: List[Contact] = list(contacts or [])
        self._point_notes: List[str] = []
        self._migrate_points()          # sources and sinks are footprint pads only
        self.result = None
        self.probes: List[dict] = []
        self.place_mode = None       # "source" | "sink" | None
        self.move_mode = False
        self.probe_mode = False
        self.undo_stack = setup.UndoStack()
        self.preview = None          # (grid, {layer: coverage}, layers)
        self.busy = False
        self._last_hover = None
        _style(self, BG)
        self._build_ui()
        stats = snap.net_stats()
        self.all_nets = sorted(stats.keys(), key=lambda n: (-(stats[n]["zones"] * 10000 + stats[n]["vias"] * 10
                                                              + stats[n]["tracks"]), n))
        self.net_stats = stats
        self._fill_nets(nets or [])
        self._refresh_contacts()
        self._update_preview()
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        ids = [wx.NewIdRef() for _ in range(6)]
        for i, h in zip(ids, (self.on_solve, self.on_pick_pads, lambda e: self._toggle_place("source"),
                              lambda e: self._toggle_place("sink"), self.on_undo, self.on_redo)):
            self.Bind(wx.EVT_MENU, h, id=i)
        self.SetAcceleratorTable(wx.AcceleratorTable([
            wx.AcceleratorEntry(wx.ACCEL_NORMAL, wx.WXK_F5, ids[0].GetId()),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("P"), ids[1].GetId()),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("1"), ids[2].GetId()),
            wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("2"), ids[3].GetId()),
            ]))

    # ------------------------------------------------------------------ keyboard
    def _focus_kind(self):
        w = wx.Window.FindFocus()
        while w is not None and w is not self:
            if isinstance(w, (wx.Button, wx.ToggleButton)):
                return "button"
            if w in getattr(self, "_field_of_window", {}):
                return "entry"
            if isinstance(w, (wx.TextCtrl, wx.SpinCtrlDouble, wx.SearchCtrl, wx.ComboBox)):
                return "text"
            if isinstance(w, wx.ListCtrl):
                return "list"
            w = w.GetParent()
        return "other"

    def on_key(self, evt):
        code = evt.GetKeyCode()
        if evt.ControlDown() and code in (ord("Z"), ord("Y")):
            act = keys.undo_target(chr(code), True, evt.ShiftDown(), self._focus_kind())
            if act == "field":
                w = wx.Window.FindFocus()
                if hasattr(w, "CanUndo") and w.CanUndo():
                    w.Undo()                      # the field's own undo, not the source/sink undo
                else:
                    evt.Skip()
            elif act == "undo":
                self.on_undo(None)
            elif act == "redo":
                self.on_redo(None)
            return
        name = {wx.WXK_RETURN: keys.ENTER, wx.WXK_NUMPAD_ENTER: keys.ENTER, wx.WXK_ESCAPE: keys.ESCAPE,
                wx.WXK_DELETE: keys.DELETE, wx.WXK_BACK: keys.BACKSPACE}.get(code)
        if name is None or evt.HasModifiers():
            evt.Skip(); return
        act = keys.key_action(name, self._focus_kind(), bool(self.place_mode or self.probe_mode or self.move_mode),
                              bool(self.toolbar.mode),
                              self._sel_contact() is not None, self.busy)
        if act == "commit":
            name = self._field_for_focus()
            if name is not None:
                self.commit_field(name, advance=True, backwards=evt.ShiftDown())
        elif act == "solve":
            if self._focus_kind() == "text":
                self.on_contact_edit(None)      # commit a field being edited first
            self.on_solve(None)
        elif act == "cancel":
            self.cancel_tool()
        elif act == "remove":
            self.on_remove_contact(None)
        else:
            evt.Skip()

    def cancel_tool(self):
        """Escape: leave probe, move or place mode, else pan/zoom, else clear the contact selection."""
        if self.probe_mode:
            self.b_probe.SetValue(False); self.probe_mode = False
            self.SetStatusText("Probe tool off")
        elif self.move_mode:
            self.b_move.SetValue(False); self.move_mode = False
            self.SetStatusText("Move cancelled")
        elif self.place_mode:
            self.b_src.SetValue(False); self.b_snk.SetValue(False)
            self.place_mode = None
            self.SetStatusText("Placement cancelled")
        elif self.toolbar.mode:
            if "pan" in str(self.toolbar.mode).lower():
                self.toolbar.pan()
            else:
                self.toolbar.zoom()
        else:
            i = self._sel_contact()
            if i is not None:
                self.clist.Select(i, False)

    def _toggle_place(self, mode):
        b = self.b_src if mode == "source" else self.b_snk
        b.SetValue(not b.GetValue())
        self.on_place_mode(mode)

    # ------------------------------------------------------------------ UI
    def _label(self, parent, text, bold=False, color=None, size=None):
        color = FG if color is None else color
        t = wx.StaticText(parent, label=text)
        f = t.GetFont()
        if bold:
            f.SetWeight(wx.FONTWEIGHT_BOLD)
        if size:
            f.SetPointSize(size)
        t.SetFont(f)
        _style(t, PANEL, color)
        return t

    def _spin(self, parent, val, lo, hi, digits=3, inc=1.0, handler=None, width=95):
        s = wx.SpinCtrlDouble(parent, value=str(val), min=lo, max=hi, inc=inc, initial=val, size=(width, -1))
        s.SetDigits(digits)
        _style(s, FIELD)
        if handler:
            s.Bind(wx.EVT_SPINCTRLDOUBLE, handler)
            s.Bind(wx.EVT_TEXT_ENTER, handler)
        return s

    def _section(self, sizer, parent, title):
        sizer.AddSpacer(8)
        sizer.Add(self._label(parent, title, bold=True, color=ACCENT, size=10), 0, wx.LEFT | wx.TOP, 4)
        line = wx.StaticLine(parent)
        sizer.Add(line, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 3)

    def _btn(self, parent, label, handler, tip=None):
        b = wx.Button(parent, label=label)
        _style(b, FIELD)
        b.Bind(wx.EVT_BUTTON, handler)
        if tip:
            b.SetToolTip(tip)
        return b

    # ------------------------------------------------------------------ enter-to-commit
    def _spin_text(self, s):
        for ch in s.GetChildren():
            if isinstance(ch, wx.TextCtrl):
                return ch.GetValue()
        return s.GetTextValue() if hasattr(s, "GetTextValue") else str(s.GetValue())

    def _spin_set_text(self, s, text):
        for ch in s.GetChildren():
            if isinstance(ch, wx.TextCtrl):
                ch.SetValue(text); return
        s.SetValue(float(text))

    def _register_fields(self):
        """name -> field description, in the panel flow order (entry.FIELD_ORDER)."""
        self._fields = {
            "oz": dict(w=self.oz, label="Default copper (oz)", unit="oz", lo=0.1, hi=20.0, commit=self._commit_setting),
            "um": dict(w=self.um, label="Default copper (µm)", unit="µm", lo=1.0, hi=700.0, commit=self._commit_setting),
            "temp": dict(w=self.temp, label="Temperature", unit="°C", lo=physics.T_MIN_C, hi=physics.T_MAX_C,
                         commit=self._commit_setting),
            "plating": dict(w=self.plating, label="Via plating", unit="µm", lo=1.0, hi=100.0, commit=self._commit_setting),
            "j_disc": dict(w=self.j_disc, label="Warning disc radius", unit="mm", lo=0.05, hi=20.0, commit=self._commit_setting),
            "c_cur": dict(w=self.c_cur, label="Selected current", unit="A", lo=-10000.0, hi=10000.0,
                          commit=self._commit_contact),
            "target_dt": dict(w=self.target_dt, label="Target ΔT", unit="°C", lo=1.0, hi=100.0, commit=self._commit_noop),
        }
        self._field_of_window = {}
        self._field_flag = {}
        self._field_orig = {}
        for name in entry.FIELD_ORDER:
            f = self._fields[name]
            w = f["w"]
            self._field_of_window[w] = name
            for ch in w.GetChildren():
                self._field_of_window[ch] = name
                ch.Bind(wx.EVT_KILL_FOCUS, self._on_field_kill_focus)
            w.Bind(wx.EVT_KILL_FOCUS, self._on_field_kill_focus)

    @staticmethod
    def _find_in_sizer(sizer, target):
        """(parent sizer, item) of `target` (a sizer or window) somewhere below `sizer`, else None."""
        for item in sizer.GetChildren():
            sub = item.GetSizer()
            if (sub is not None and sub is target) or (sub is None and item.GetWindow() is target):
                return sizer, item
            if sub is not None:
                r = ViewerFrame._find_in_sizer(sub, target)
                if r:
                    return r
        return None

    def _build_field_errors(self):
        """One hidden error line directly under the row of every numeric field; shown while the field is invalid."""
        self._field_err = {}
        for name in entry.FIELD_ORDER:
            w = self._fields[name]["w"]
            root = w.GetParent().GetSizer()
            row = w.GetContainingSizer()
            found = self._find_in_sizer(root, row) if root is not None and row is not None else None
            if found is None and root is not None:
                found = self._find_in_sizer(root, w)
            if found is None:
                continue
            parent, item = found
            lab = wx.StaticText(w.GetParent(), label="")
            lab.SetForegroundColour(WARN_R)
            lab.Hide()
            idx = [i for i in parent.GetChildren()].index(item)
            parent.Insert(idx + 1, lab, 0, wx.LEFT | wx.BOTTOM, 6)
            parent.Show(lab, False)
            self._field_err[name] = lab

    def _show_field_error(self, name, msg):
        lab = getattr(self, "_field_err", {}).get(name)
        if lab is None:
            return
        shown = bool(msg)
        lab.SetForegroundColour(WARN_R)
        lab.SetLabel(msg.replace("  (not saved)", "") + "  – not saved" if shown else "")
        if shown:
            lab.Wrap(300)
        lab.Show(shown)
        pw = lab.GetParent()
        pw.Layout()
        if hasattr(pw, "FitInside"):
            pw.FitInside()

    def _field_for_focus(self):
        w = wx.Window.FindFocus()
        while w is not None and w is not self:
            if w in self._field_of_window:
                return self._field_of_window[w]
            w = w.GetParent()
        return None

    def _on_field_kill_focus(self, evt):
        evt.Skip()
        name = self._field_of_window.get(evt.GetEventObject())
        if name is not None:
            wx.CallAfter(self._commit_on_focus_loss, name)

    def _commit_on_focus_loss(self, name):
        if getattr(self, "_committing", False) or name not in getattr(self, "_fields", {}):
            return
        f = self._fields[name]
        v, _ = entry.parse_number(self._spin_text(f["w"]))
        if v is not None and abs(v - self._stored_value(name)) < 1e-12:
            self._set_field_flag(name, False)
            return
        self.commit_field(name, advance=False)

    def _fmt(self, name, v):
        return f"{v:.{self._fields[name]['w'].GetDigits()}f}"

    def _stored_value(self, name):
        f = self._fields[name]
        return float(f["w"].GetValue())

    def _set_field_flag(self, name, bad, msg=""):
        f = self._fields[name]
        w = f["w"]
        if bad:
            if name not in self._field_flag:
                self._field_orig[name] = (w.GetBackgroundColour(), w.GetForegroundColour())
            self._field_flag[name] = True
            bg, fg = INVALID_BG, INVALID_FG
        else:
            if name not in self._field_flag:
                return
            del self._field_flag[name]
            bg, fg = self._field_orig.pop(name)
        targets = [w] + [ch for ch in w.GetChildren() if isinstance(ch, wx.TextCtrl)]
        for t in targets:
            t.SetBackgroundColour(bg); t.SetForegroundColour(fg); t.Refresh()
        self._show_field_error(name, msg if bad else "")
        if msg:
            self.SetStatusText(msg)

    def commit_field(self, name, advance=True, backwards=False) -> bool:
        """Validate and commit a numeric field. Bad input: keep the typed text, flag the field, stay there.
        On success move the focus to the next field in the panel flow (Enter) unless ``advance`` is False."""
        f = self._fields[name]
        w = f["w"]
        text = self._spin_text(w)
        v, msg = entry.validate_number(text, f["lo"], f["hi"], f"{f['label']} [{f['unit']}]")
        if v is None:
            self._set_field_flag(name, True, msg + "  (not saved)")
            return False
        self._set_field_flag(name, False)
        if self.GetStatusBar() is not None and "(not saved)" in self.GetStatusBar().GetStatusText():
            self.SetStatusText(f"{f['label']}: {v:g} {f['unit']} saved")
        self._committing = True
        try:
            w.SetValue(v)
            f["commit"](name)
        finally:
            self._committing = False
        if advance:
            nxt = entry.next_field(entry.FIELD_ORDER, name, self._field_available, backwards)
            if nxt is not None:
                self._focus_field(nxt)
        return True

    def _field_available(self, name):
        w = self._fields[name]["w"]
        return w.IsEnabled() and w.IsShownOnScreen()

    def _focus_field(self, name):
        w = self._fields[name]["w"]
        nb = self.nb
        page = w
        while page is not None and page.GetParent() is not nb:
            page = page.GetParent()
        if page is not None:
            for i in range(nb.GetPageCount()):
                if nb.GetPage(i) is page and nb.GetSelection() != i:
                    nb.SetSelection(i)
        w.SetFocus()
        try:
            for ch in w.GetChildren():
                if isinstance(ch, wx.TextCtrl):
                    ch.SelectAll(); break
        except Exception:
            pass

    def _commit_noop(self, name):
        pass

    def _commit_setting(self, name):
        if name == "oz":
            self.um.SetValue(round(physics.oz_to_um(self.oz.GetValue()), 1))
        elif name == "um":
            self.oz.SetValue(round(physics.um_to_oz(self.um.GetValue()), 3))
        if name == "plating":
            self._update_net_info()

    def _commit_contact(self, name):
        self.on_contact_edit(None)

    def _build_ui(self):
        root = wx.BoxSizer(wx.HORIZONTAL)
        self.nb = wx.Notebook(self)
        self.nb.SetMinSize((390, -1))
        _style(self.nb, PANEL)
        left = wx.ScrolledWindow(self.nb, style=wx.VSCROLL)       # tab 1: nets and copper
        left.SetScrollRate(0, 12)
        _style(left, PANEL)
        L = wx.BoxSizer(wx.VERTICAL)
        P = left
        self._tab_nets = left

        # nets
        self._section(L, P, "1  Net(s)")
        self.net_filter = wx.SearchCtrl(P, size=(-1, -1))
        self.net_filter.ShowCancelButton(True)
        self.net_filter.Bind(wx.EVT_TEXT, lambda e: self._fill_nets(self._checked_nets()))
        _style(self.net_filter, FIELD)
        L.Add(self.net_filter, 0, wx.EXPAND | wx.ALL, 3)
        self.net_list = wx.CheckListBox(P, size=(-1, 120))
        _style(self.net_list, FIELD)
        self.net_list.Bind(wx.EVT_CHECKLISTBOX, self.on_net_change)
        L.Add(self.net_list, 0, wx.EXPAND | wx.ALL, 3)
        self.net_info = self._label(P, "", color=MUTED)
        L.Add(self.net_info, 0, wx.ALL, 3)

        # copper
        self._section(L, P, "2  Copper && material")
        g = wx.FlexGridSizer(0, 3, 4, 6)       # one row per quantity: label | field | unit (same grid for all rows)
        VC = wx.ALIGN_CENTER_VERTICAL

        def row(label, field, unit=""):
            g.Add(self._label(P, label), 0, VC); g.Add(field, 0, VC)
            u = self._label(P, unit); g.Add(u, 0, VC)
            return u
        self.oz = self._spin(P, round(physics.um_to_oz(self.st.default_copper_um), 3), 0.1, 20, 2, 1.0, self.on_oz)
        self.um = self._spin(P, self.st.default_copper_um, 1, 700, 1, 1.0, self.on_um)
        row("Default copper", self.oz, "oz")
        row("  = thickness", self.um, "µm")
        self.temp = self._spin(P, self.st.temperature_c, physics.T_MIN_C, physics.T_MAX_C, 1, 1.0)
        row("Temperature", self.temp, "°C")
        self.plating = self._spin(P, self.st.plating_um, 1, 100, 1, 1.0)
        self.plating.Bind(wx.EVT_SPINCTRLDOUBLE, lambda e: self._update_net_info())
        self.plating_lbl = row("Via plating", self.plating, "µm (assumed)")
        self.res = wx.Choice(P, choices=[r if r == "Auto" else r + " mm" for r in RESOLUTIONS], size=(95, -1))
        _style(self.res, FIELD)
        self.res.SetSelection(0)
        row("Grid cell", self.res)
        self.j_disc = self._spin(P, self.st.j_avg_disc_mm, 0.05, 20, 2, 0.1)
        row("Warning disc radius", self.j_disc, "mm")
        L.Add(g, 0, wx.ALL, 3)
        self.use_stackup = wx.CheckBox(P, label="Use board stackup thickness when present")
        self.use_stackup.SetValue(self.st.use_stackup_thickness)
        self.use_stackup.Bind(wx.EVT_CHECKBOX, lambda e: self._update_net_info())
        _style(self.use_stackup)
        L.Add(self.use_stackup, 0, wx.ALL, 3)
        self.stack_info = self._label(P, "", color=MUTED)
        L.Add(self.stack_info, 0, wx.ALL, 3)

        left.SetSizer(L)
        left = wx.ScrolledWindow(self.nb, style=wx.VSCROLL)       # tab 2: sources, sinks, solve
        left.SetScrollRate(0, 12)
        _style(left, PANEL)
        L = wx.BoxSizer(wx.VERTICAL)
        P = left
        self._tab_contacts = left

        # contacts: add -> set current -> balance -> solve
        self._section(L, P, "3  Sources && sinks")
        bh = wx.BoxSizer(wx.HORIZONTAL)
        self.b_src = wx.ToggleButton(P, label="Add &source (+)")
        self.b_snk = wx.ToggleButton(P, label="Add s&ink (−)")
        self.b_src.SetToolTip("Add a source: press, then click a footprint pad on the map\n(or use Add pads from list). Ctrl+1. Esc cancels.")
        self.b_snk.SetToolTip("Add a sink: press, then click a footprint pad on the map\n(or use Add pads from list). Ctrl+2. Esc cancels.")
        for b, m in ((self.b_src, "source"), (self.b_snk, "sink")):
            _style(b, FIELD)
            b.Bind(wx.EVT_TOGGLEBUTTON, lambda e, m=m: self.on_place_mode(m))
            bh.Add(b, 1, wx.RIGHT, 3)
        L.Add(bh, 0, wx.EXPAND | wx.ALL, 3)
        L.Add(self._btn(P, "Add &pads from list…", self.on_pick_pads,
                        "Pick footprint pads (REF.PAD) from a filtered list. Ctrl+P"), 0, wx.EXPAND | wx.ALL, 3)
        if self.hooks is not None:
            L.Add(self._btn(P, "Add KiCad selection (pads / footprints / vias)", self.on_add_selection,
                            "Add the pads, footprints or vias currently selected in the PCB editor"), 0, wx.EXPAND | wx.ALL, 3)
        self.clist = wx.ListCtrl(P, style=wx.LC_REPORT, size=(-1, 130))
        _style(self.clist, FIELD)
        for i_, (c, w) in enumerate((("Contact", 120), ("I [A]", 56), ("Layer", 84), ("Mode", 64), ("Lock", 44))):
            self.clist.InsertColumn(i_, c, width=w)
        self.clist.SetToolTip("Sources (+A, red), sinks (−A, blue). Ctrl/Shift+click selects several.\n"
                              "Columns: name · I [A] · layer · mode · L = locked, F = takes the remainder")
        self.clist.Bind(wx.EVT_LIST_ITEM_SELECTED, self.on_contact_sel)
        self.clist.Bind(wx.EVT_LIST_ITEM_RIGHT_CLICK, self.on_list_right_click)
        L.Add(self.clist, 0, wx.EXPAND | wx.ALL, 3)
        bh2 = wx.BoxSizer(wx.HORIZONTAL)
        bh2.Add(self._btn(P, "&Remove", self.on_remove_contact,
                          "Remove the selected contact(s) (Delete or Backspace)"), 1, wx.RIGHT, 3)
        bh2.Add(self._btn(P, "Clear all", self.on_clear_contacts, "Remove every source and sink"), 1, wx.RIGHT, 3)
        self.b_move = wx.ToggleButton(P, label="&Move")
        _style(self.b_move, FIELD)
        self.b_move.SetToolTip("Move the selected contact: press, then click the new position on the map. Esc cancels.")
        self.b_move.Bind(wx.EVT_TOGGLEBUTTON, self.on_move_mode)
        bh2.Add(self.b_move, 1)
        L.Add(bh2, 0, wx.EXPAND | wx.ALL, 3)

        L.Add(self._label(P, "Selected contact", bold=True, color=ACCENT), 0, wx.LEFT | wx.TOP, 4)
        er = wx.BoxSizer(wx.HORIZONTAL)
        er.Add(self._label(P, "Selected current [A]"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.c_cur = self._spin(P, 1.0, -10000, 10000, 3, 1.0, self.on_contact_edit)
        self.c_cur.SetToolTip("Current of the selected contact(s) in A: sources +, sinks −.\n"
                              "Press Enter to apply; with Balance on, the other side follows.")
        er.Add(self.c_cur, 0, wx.RIGHT, 8)
        L.Add(er, 0, wx.ALL, 3)
        self.lock_note = self._label(P, "", color=WARN_Y)
        L.Add(self.lock_note, 0, wx.LEFT | wx.BOTTOM, 6)
        L.Show(self.lock_note, False)
        er2 = wx.BoxSizer(wx.HORIZONTAL)
        er2.Add(self._label(P, "Layer"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.c_layer = wx.ComboBox(P, choices=[], style=wx.CB_READONLY)
        _style(self.c_layer, FIELD)
        self.c_layer.SetToolTip("Copper layers of the selected pad (read from the board)")
        self.c_layer.Enable(False)      # display only: a pad keeps the layers it is flashed on
        er2.Add(self.c_layer, 1, wx.RIGHT, 8)
        er2.Add(self._label(P, "Mode"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.c_mode = wx.ComboBox(P, choices=["equipotential", "uniform"], style=wx.CB_READONLY)
        _style(self.c_mode, FIELD)
        self.c_mode.SetToolTip("equipotential: one voltage over the whole contact (ideal pad / plug).\n"
                               "uniform: the same current density over the contact area.")
        self.c_mode.Bind(wx.EVT_COMBOBOX, self.on_contact_edit)
        er2.Add(self.c_mode, 1)
        L.Add(er2, 0, wx.EXPAND | wx.ALL, 3)
        self.b_lock = self._btn(P, "&Lock / unlock selected", self.on_toggle_lock,
                                "A locked contact keeps its current when balancing (Alt+L). "
                                "Typing a current on the side that follows locks it.")
        L.Add(self.b_lock, 0, wx.EXPAND | wx.ALL, 3)

        L.Add(self._label(P, "Balance", bold=True, color=ACCENT), 0, wx.LEFT | wx.TOP, 4)
        br = wx.BoxSizer(wx.HORIZONTAL)
        self.bal_follow = wx.ComboBox(P, choices=balance.FOLLOW_LABELS, style=wx.CB_READONLY)
        self.bal_follow.SetSelection(1)
        _style(self.bal_follow, FIELD)
        self.bal_follow.SetToolTip("Off: currents stay as typed.\nSinks follow sources, or sources follow sinks: the totals always match.\n"
                                   "Applied live; locked contacts are kept.")
        self.bal_follow.Bind(wx.EVT_COMBOBOX, lambda e: self.on_balance_option("balance mode"))
        self.bal_split = wx.ComboBox(P, choices=balance.SPLIT_LABELS, style=wx.CB_READONLY)
        self.bal_split.SetSelection(0)
        _style(self.bal_split, FIELD)
        self.bal_split.SetToolTip("How the following side shares the current:\nEqual · By pad area · "
                                  "Remainder (the selected contact takes what the others leave)")
        self.bal_split.Bind(wx.EVT_COMBOBOX, lambda e: self.on_balance_option("balance split"))
        br.Add(self.bal_follow, 3, wx.RIGHT, 4)
        br.Add(self.bal_split, 2)
        L.Add(br, 0, wx.EXPAND | wx.ALL, 3)
        self.balance_lbl = self._label(P, "", color=MUTED)
        self.balance_lbl.SetToolTip("Read-only: the source and sink totals and whether they balance")
        L.Add(self.balance_lbl, 0, wx.ALL, 3)
        self.float_contact = None
        self._balance_notes = []
        bh3 = wx.BoxSizer(wx.HORIZONTAL)
        self.b_undo = self._btn(P, "&Undo", self.on_undo, "Undo the last edit, including the balancing it caused (Ctrl+Z)")
        self.b_redo = self._btn(P, "Re&do", self.on_redo, "Redo the undone edit (Ctrl+Y or Ctrl+Shift+Z)")
        bh3.Add(self.b_undo, 1, wx.RIGHT, 3)
        bh3.Add(self.b_redo, 1, wx.RIGHT, 3)
        bh3.Add(self._btn(P, "Sa&ve setup…", self.on_save_setup,
                          "Save contacts, currents, locks, balance options and solver settings to a JSON file next to the board"), 1, wx.RIGHT, 3)
        bh3.Add(self._btn(P, "Loa&d setup…", self.on_load_setup, "Load a saved setup (warns if the board file changed)"), 1)
        L.Add(bh3, 0, wx.EXPAND | wx.ALL, 3)

        # solve
        self._section(L, P, "4  Compute")
        self.b_solve = wx.Button(P, label="S&olve  (Enter / F5)")
        self.b_solve.SetToolTip("Solve the current distribution with the sources and sinks above (Enter or F5)")
        f = self.b_solve.GetFont(); f.SetWeight(wx.FONTWEIGHT_BOLD); f.SetPointSize(f.GetPointSize() + 2)
        self.b_solve.SetFont(f)
        self.b_solve.SetBackgroundColour(wx.Colour(200, 95, 30)); self.b_solve.SetForegroundColour(wx.WHITE)
        self.b_solve.Bind(wx.EVT_BUTTON, self.on_solve)
        L.Add(self.b_solve, 0, wx.EXPAND | wx.ALL, 3)
        self.status_lbl = self._label(P, "Place a source and a sink, then Solve.", color=MUTED)
        L.Add(self.status_lbl, 0, wx.ALL, 3)
        prow = wx.BoxSizer(wx.HORIZONTAL)
        self.gauge = wx.Gauge(P, range=100, size=(-1, 14))
        self.gauge.SetToolTip("Solve progress by stage: meshing, assembling, solving, post-processing")
        self.b_cancel = wx.Button(P, label="&Cancel", size=(80, -1))
        self.b_cancel.SetToolTip("Stop the running solve at the next stage boundary")
        self.b_cancel.Bind(wx.EVT_BUTTON, self.on_cancel_solve)
        self.b_cancel.Disable()
        prow.Add(self.gauge, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        prow.Add(self.b_cancel, 0)
        L.Add(prow, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 3)
        self._cancel_solve = False

        left.SetSizer(L)
        self.nb.AddPage(self._tab_nets, "Net && copper")
        self.nb.AddPage(self._tab_contacts, "Sources && sinks")
        self.nb.SetSelection(0)      # landing page: Net & copper
        left = self.nb
        # second control column (right edge)
        side = wx.ScrolledWindow(self, style=wx.VSCROLL)
        side.SetScrollRate(0, 12)
        side.SetMinSize((370, -1))
        _style(side, PANEL)
        self._left = left
        self._side = side
        L = wx.BoxSizer(wx.VERTICAL)
        P = side
        # display
        self._section(L, P, "5  Display")
        d = wx.FlexGridSizer(0, 2, 4, 6)
        d.Add(self._label(P, "Map"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.q = wx.Choice(P, choices=QUANTITY_LABELS); self.q.SetSelection(1); _style(self.q, FIELD)
        d.Add(self.q, 1, wx.EXPAND)
        d.Add(self._label(P, "Layer"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.layer = wx.Choice(P, choices=[]); _style(self.layer, FIELD)
        d.Add(self.layer, 1, wx.EXPAND)
        d.Add(self._label(P, "Palette"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.pal = wx.Choice(P, choices=report.PALETTES); self.pal.SetSelection(0); _style(self.pal, FIELD)
        d.Add(self.pal, 1, wx.EXPAND)
        d.Add(self._label(P, "Scale"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.scale = wx.RadioBox(P, choices=["Linear", "Log"], style=wx.RA_HORIZONTAL); _style(self.scale)
        d.Add(self.scale)
        L.Add(d, 0, wx.EXPAND | wx.ALL, 3)
        oh = wx.FlexGridSizer(2, 8, 2)      # 2 x 2: four check boxes in one row clipped "KiCad colours"
        oh.AddGrowableCol(0, 1); oh.AddGrowableCol(1, 1)
        self.cb_arrows = wx.CheckBox(P, label="Flow arrows"); _style(self.cb_arrows)
        self.cb_vias = wx.CheckBox(P, label="Vias"); self.cb_vias.SetValue(True); _style(self.cb_vias)
        self.cb_ghost = wx.CheckBox(P, label="Copper outline"); self.cb_ghost.SetValue(True); _style(self.cb_ghost)
        self.cb_kicad_theme = wx.CheckBox(P, label="KiCad colours"); self.cb_kicad_theme.SetValue(True)
        _style(self.cb_kicad_theme)
        self.cb_kicad_theme.SetToolTip("Map colours from the active KiCad theme (user themes only).\n"
                                       "Built-in themes are not files; the system palette is used then.")
        self.cb_kicad_theme.Bind(wx.EVT_CHECKBOX, self.on_kicad_theme_toggle)
        for cb in (self.cb_arrows, self.cb_ghost, self.cb_vias, self.cb_kicad_theme):
            oh.Add(cb, 0, wx.RIGHT, 8)
            cb.Bind(wx.EVT_CHECKBOX, lambda e: self.redraw())
        L.Add(oh, 0, wx.EXPAND | wx.ALL, 3)
        for w_ in (self.q, self.layer, self.pal):
            w_.Bind(wx.EVT_CHOICE, lambda e: self.redraw())
        self.scale.Bind(wx.EVT_RADIOBOX, lambda e: self.redraw())

        # results
        self._section(L, P, "6  Results")
        self.results = wx.TextCtrl(P, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2, size=(-1, 230))
        self.results.SetFont(wx.Font(9, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL))
        _style(self.results, FIELD)
        L.Add(self.results, 0, wx.EXPAND | wx.ALL, 3)
        self.warn_lbl = self._label(P, "", color=WARN_Y)
        self.warn_lbl.Wrap(350)
        L.Add(self.warn_lbl, 0, wx.ALL, 3)

        # probes
        self._section(L, P, "7  Probes")
        self.b_probe = wx.ToggleButton(P, label="&Probe tool")
        _style(self.b_probe, FIELD)
        self.b_probe.SetToolTip("Click-to-read probe: click the map to read local |J|, voltage, power density, layer and x/y. Esc exits.")
        self.b_probe.Bind(wx.EVT_TOGGLEBUTTON, self.on_probe_mode)
        L.Add(self.b_probe, 0, wx.EXPAND | wx.ALL, 3)
        self.probe_lbl = self._label(P, "Probe: click the map with the probe tool on.", color=MUTED)
        L.Add(self.probe_lbl, 0, wx.ALL, 3)
        self.plist = wx.ListCtrl(P, style=wx.LC_REPORT, size=(-1, 100))
        _style(self.plist, FIELD)
        for i, (c, w) in enumerate((("#", 30), ("Layer", 58), ("x,y mm", 92), ("drop mV", 62), ("|J| A/mm²", 68), ("P W/mm²", 62))):
            self.plist.InsertColumn(i, c, width=w)
        L.Add(self.plist, 0, wx.EXPAND | wx.ALL, 3)
        L.Add(self._btn(P, "Clear probes", self.on_clear_probes), 0, wx.ALL, 3)

        # export
        self._section(L, P, "8  Export")
        th = wx.BoxSizer(wx.HORIZONTAL)
        th.Add(self._label(P, "Target ΔT for max current"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.target_dt = self._spin(P, 10.0, 1, 100, 1, 1.0, width=70)
        self.target_dt.SetToolTip("Temperature rise used for the 'maximum current' of the IPC-2152 estimate")
        th.Add(self.target_dt); th.Add(self._label(P, " °C"), 0, wx.ALIGN_CENTER_VERTICAL)
        L.Add(th, 0, wx.ALL, 3)
        self.cb_light = wx.CheckBox(P, label="Light print background (PNG, 300 dpi)"); self.cb_light.SetValue(False)
        _style(self.cb_light)
        L.Add(self.cb_light, 0, wx.ALL, 3)
        def group(title):
            L.Add(self._label(P, title, color=MUTED), 0, wx.LEFT | wx.TOP, 6)
            g_ = wx.GridSizer(0, 2, 3, 3)
            L.Add(g_, 0, wx.EXPAND | wx.ALL, 3)
            return g_
        eg = group("Images and reports (follow the view above)")
        eg.Add(self._btn(P, "Heat-map PNG…", self.on_export_png), 0, wx.EXPAND)
        eg.Add(self._btn(P, "HTML &report…", self.on_export_html,
                         "One self-contained HTML report: result, contacts, copper, power table, IPC-2152 estimate, maps, probes"), 0, wx.EXPAND)
        eg.Add(self._btn(P, "PDF maps…", self.on_export_pdf,
                         "Multi-page PDF with the maps of every layer, in the scale and palette you see"), 0, wx.EXPAND)
        eg.Add(self._btn(P, "Data report…", self.on_export_report), 0, wx.EXPAND)
        eg = group("Data and analysis")
        eg.Add(self._btn(P, "Grid CSV…", self.on_export_csv), 0, wx.EXPAND)
        eg.Add(self._btn(P, "Probe report…", self.on_export_probes), 0, wx.EXPAND)
        eg.Add(self._btn(P, "Temp. rise (IPC-&2152)", self.on_ipc,
                         "Chart-based IPC-2152 estimate per trace segment (not a thermal simulation).\n"
                         "Internal layers: Brooks & Adam no-plane baseline; warns above 100 °C"), 0, wx.EXPAND)
        eg.Add(self._btn(P, "Po&wer report", self.on_power_report,
                         "Per-layer and total I²R table, check against I·ΔV, per-via / barrel dissipation"), 0, wx.EXPAND)
        if self.hooks is not None:
            eg = group("On the PCB (User layer)")
            eg.Add(self._btn(P, "Overlay on board", self.on_overlay, "Place the current map as an image on a User layer"), 0, wx.EXPAND)
            eg.Add(self._btn(P, "Remove overlay", self.on_remove_overlay), 0, wx.EXPAND)
            eg.Add(self._btn(P, "Power overlay on board", self.on_power_overlay,
                             "Power density map (W/mm²) of the displayed layer, via dissipation and power table on a User layer"), 0, wx.EXPAND)
            eg.Add(self._btn(P, "Remove power overlay", self.on_remove_power_overlay), 0, wx.EXPAND)

        # help
        self._section(L, P, "9  Help")
        hh = wx.BoxSizer(wx.HORIZONTAL)
        hh.Add(self._btn(P, "Help", lambda e: TextDialog(self, "Help", HELP).ShowModal()), 1, wx.RIGHT, 3)
        hh.Add(self._btn(P, "Documentation", lambda e: TextDialog(self, "Documentation", DOCS).ShowModal()), 1, wx.RIGHT, 3)
        hh.Add(self._btn(P, "Shortcuts", lambda e: TextDialog(self, "Keyboard shortcuts", SHORTCUTS).ShowModal(),
                         "Every keyboard shortcut of this window"), 1)
        L.Add(hh, 0, wx.EXPAND | wx.ALL, 3)
        L.Add(self._label(P, f"KiCad Current Density v{__version__}", color=MUTED), 0, wx.ALL, 6)
        L.AddSpacer(14)             # room under the last line, so the scrolled panel never ends on a clipped row
        side.SetSizer(L)

        # right: canvas
        right = wx.Panel(self)
        _style(right, BG)
        R = wx.BoxSizer(wx.VERTICAL)
        self._update_plot_theme()
        self.fig = Figure(facecolor=(PLOT_THEME or report.THEMES["dark"])["bg"])
        self.canvas = FigureCanvasWxAgg(right, -1, self.fig)
        self.canvas.SetMinSize((320, 240))      # the figure's own size must not push the side panel off-screen
        self.toolbar = NavigationToolbar2WxAgg(self.canvas)
        self.toolbar.Realize()
        R.Add(self.toolbar, 0, wx.EXPAND)
        R.Add(self.canvas, 1, wx.EXPAND)
        self.hover = wx.StaticText(right, label=" ")
        self.hover.SetFont(wx.Font(10, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL))
        _style(self.hover, BG, FG)
        R.Add(self.hover, 0, wx.EXPAND | wx.ALL, 4)
        right.SetSizer(R)
        self.canvas.mpl_connect("motion_notify_event", self.on_motion)
        self.canvas.mpl_connect("button_press_event", self.on_click)
        self.canvas.mpl_connect("motion_notify_event", self.on_hover)
        self._hover_pad = None
        self._hover_artists = []
        self.canvas.mpl_connect("scroll_event", self.on_scroll)
        self.canvas.mpl_connect("draw_event", self._on_draw_event)
        self._hover_bg = None            # (saved map pixels without the hover outline, view key)
        self._scene = None               # axes, colour bar and rulers kept between redraws
        self._last_paint_end = 0.0
        self._zoom_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.canvas.draw_idle(), self._zoom_timer)
        root.Add(left, 0, wx.EXPAND)
        root.Add(right, 1, wx.EXPAND)
        root.Add(side, 0, wx.EXPAND)
        self.SetSizer(root)
        self.CreateStatusBar()
        self.SetStatusText("Ready")
        self._apply_tooltips()
        self._register_fields()
        self._build_field_errors()
        theme.apply_contrast(self)      # white text in dark entry boxes (light GTK themes draw dark text)

    # ------------------------------------------------------------------ tooltips
    TIPS = {
        "net_filter": "Type to filter the net list",
        "net_list": "Tick the net(s) to solve. Nets with zones, vias and many tracks are listed first.",
        "oz": "Default copper weight in oz/ft² (linked to µm). Used only for layers the board stackup has no thickness for.",
        "um": "Default copper thickness in µm (linked to oz). 35 µm = 1 oz.",
        "temp": "Copper temperature in °C for the resistivity (0.393 %/°C above 20 °C)",
        "plating": "Via barrel plating thickness in µm. KiCad stores none, so this is an assumption.",
        "res": "Grid cell size: smaller is more accurate and slower. Auto picks one from the board size.",
        "j_disc": "Radius of the disc over which |J| is averaged for the CAUTION / DANGER warnings (the raw peak is mesh-dependent)",
        "use_stackup": "Use each copper layer's thickness from Board Setup → Physical Stackup when it has one",
        "q": "Quantity shown on the map: current density, voltage drop, power density, ...",
        "layer": "Copper layer shown on the map",
        "pal": "Colour palette of the map",
        "scale": "Linear or logarithmic colour scale",
        "cb_arrows": "Draw arrows showing the direction and size of the current flow",
        "cb_vias": "Mark the vias on the map",
        "cb_ghost": "Outline all copper of the layer, also where the net is not solved",
        "results": "Totals, |J| metrics, contacts and via currents of the last solve (read-only).\n"
                   "Vias: I [A], barrel J [A/mm²], estimated barrel ΔT [°C] above ambient",
        "plist": "Pinned probes. Columns: # · Layer · x,y [mm] · voltage drop [mV] · |J| [A/mm²] · power density [W/mm²]",
        "cb_light": "White background, dark text, 300 dpi for PNG exports.\nScale, palette, map and layer still match the view.",
    }
    BUTTON_TIPS = {
        "Clear probes": "Remove all pinned probes",
        "Heat-map PNG": "Save the displayed map as a PNG (with colour bar, rulers and metadata)",
        "Grid CSV": "Save the solved grid (x, y, voltage, |J|, power density) as CSV",
        "Data report": "Save the full numeric report as text and JSON",
        "Probe report": "Save the pinned probes as CSV",
        "Help": "Short help: workflow, keys and tools",
        "Documentation": "Equations, assumptions and limits",
        "Overlay on board": "Place the current map as an image on a User layer of the board",
        "Remove overlay": "Remove the overlay from the board",
    }

    def _apply_tooltips(self):
        for name, tip in self.TIPS.items():
            w = getattr(self, name, None)
            if w is not None:
                w.SetToolTip(tip)
        stack = [self]
        while stack:
            w = stack.pop()
            stack.extend(w.GetChildren())
            if isinstance(w, wx.Button) and not w.GetToolTipText():
                label = w.GetLabel().replace("&", "").rstrip("… ")
                tip = self.BUTTON_TIPS.get(label)
                if tip:
                    w.SetToolTip(tip)
        # composite widgets: GTK shows the tip of the inner child under the pointer, so copy it to the children
        stack = [self]
        while stack:
            w = stack.pop()
            stack.extend(w.GetChildren())
            tip = w.GetToolTipText()
            if tip and isinstance(w, (wx.SpinCtrlDouble, wx.ComboBox, wx.SearchCtrl, wx.ListCtrl, wx.CheckListBox)):
                for ch in w.GetChildren():
                    if not ch.GetToolTipText():
                        ch.SetToolTip(tip)

    # ------------------------------------------------------------------ nets
    def _checked_nets(self):
        return [self.net_list.GetString(i) for i in self.net_list.GetCheckedItems()] + \
               [n for n in getattr(self, "_hidden_checked", [])]

    def _fill_nets(self, checked):
        flt = self.net_filter.GetValue().lower() if hasattr(self, "net_filter") else ""
        shown = [n for n in self.all_nets if flt in n.lower()]
        self._hidden_checked = [n for n in checked if n not in shown]
        self.net_list.Set(shown)
        for i, n in enumerate(shown):
            if n in checked:
                self.net_list.Check(i)
        self._update_net_info()

    def _update_net_info(self):
        nets = self._checked_nets()
        tz = sum(self.net_stats[n]["zones"] for n in nets)
        tt = sum(self.net_stats[n]["tracks"] for n in nets)
        tv = sum(self.net_stats[n]["vias"] for n in nets)
        self.net_info.SetLabel(f"{len(nets)} net(s): {tz} zone fills, {tt} track segs, {tv} vias/PTH"
                               if nets else "Check a net (sorted: pours first)")
        lines = []
        missing = []
        use_st = self.use_stackup.GetValue()
        man = float(self.um.GetValue())
        for l in self.snap.layers:
            if use_st and l.from_stackup:
                t, src = l.thickness_mm * 1e3, "stackup"
            else:
                t = man
                src = "MANUAL (stackup ignored)" if l.from_stackup else "MANUAL (no stackup thickness)"
                if not l.from_stackup:
                    missing.append(l.name)
            lines.append(f"{l.name}: {t:.4g} µm ({physics.um_to_oz(t):.2f} oz)  {src}")
        if missing:
            lines.append(f"WARNING: the stackup has no thickness for {', '.join(missing)}; the manual value above is used")
        if self.snap.meta.get("stackup_warning"):
            lines.append("WARNING: " + self.snap.meta["stackup_warning"])
        self.stack_info.SetLabel("\n".join(lines))
        self.stack_info.SetForegroundColour(WARN_R if missing else MUTED)
        self.stack_info.Wrap(max(200, self._left.GetClientSize().width - 24))
        pl = float(self.plating.GetValue())
        self.plating_lbl.SetLabel("µm (assumed)" if abs(pl - physics.DEFAULT_PLATING_UM) < 1e-9 else "µm (manual)")

    def on_net_change(self, evt):
        self.result = None
        self._update_net_info()
        self._update_preview()

    # ------------------------------------------------------------------ preview
    def _active_layers(self):
        nets = set(self._checked_nets())
        used = set()
        for t in self.snap.tracks:
            if t.net in nets: used.add(t.layer)
        for s in self.snap.shapes:
            if s.net in nets: used.add(s.layer)
        return [l.name for l in self.snap.layers if l.name in used] or [l.name for l in self.snap.layers]

    def _update_preview(self):
        nets = self._checked_nets()
        layers = self._active_layers()
        cur = self.layer.GetStringSelection()
        self.layer.Set(layers)
        self.layer.SetSelection(layers.index(cur) if cur in layers else 0)
        self.c_layer.Set(self.snap.layer_names())
        if not nets:
            self.preview = None
            self.redraw()
            return
        try:
            sel = self.snap.filter_nets(nets)
            bb = sel.bbox()
            span = max(bb[2] - bb[0], bb[3] - bb[1])
            h = max(span / 1400.0, 0.03)
            grid = Grid.around(bb, h, 1.0)
            cov = {}
            for ln in layers:
                sm = SuperMask(grid, 1)
                for s in sel.shapes:
                    if s.layer == ln:
                        for p in s.polys: sm.add_polygon(p)
                for t in sel.tracks:
                    if t.layer == ln:
                        sm.add_capsule(t.x1, t.y1, t.x2, t.y2, max(t.width, h))
                cov[ln] = sm.coverage()
            self.preview = (grid, cov, layers)
        except Exception as ex:
            self.preview = None
            self.SetStatusText(f"preview failed: {ex}")
        self.redraw()

    # ------------------------------------------------------------------ drawing
    def _q(self):
        return QUANTITY_KEYS[self.q.GetSelection()]

    def view_state(self):
        """The one view object that feeds both the map and every exporter."""
        layer = self.layer.GetStringSelection()
        return report.ViewState(q=self._q(), layer=layer or None, log=self.scale.GetSelection() == 1,
                                palette=self.pal.GetStringSelection() or report.PALETTES[0],
                                arrows=self.cb_arrows.GetValue(), vias=self.cb_vias.GetValue(),
                                ghost=self.cb_ghost.GetValue(), print_light=self.cb_light.GetValue())

    def _update_plot_theme(self):
        """Map colours: the active KiCad theme's board colours if readable and enabled, else the system palette
        (light system -> light map), else the dark default."""
        global PLOT_THEME
        PLOT_THEME = None
        use = getattr(self, "cb_kicad_theme", None) is None or self.cb_kicad_theme.GetValue()
        kt, note = (None, "")
        if use:
            try:
                kt, note = kicad_theme.load_active_theme()
            except Exception as ex:
                kt, note = None, str(ex)
        sys_dark = bool(PALETTE.get("dark", True))
        if kt is not None:
            PLOT_THEME = theme.plot_theme(sys_dark, kt)
        elif not sys_dark:
            PLOT_THEME = theme.plot_theme(False)
        self._kicad_theme_note = note

    def on_kicad_theme_toggle(self, evt):
        self._update_plot_theme()
        if getattr(self, "_kicad_theme_note", ""):
            self.SetStatusText(self._kicad_theme_note)
        self.fig.set_facecolor((PLOT_THEME or report.THEMES["dark"])["bg"])
        self.redraw()

    def redraw(self, keep_view=True):
        """Repaint the map. When the figure layout is the same as last time (another layer, scale, palette, overlay or
        contact), the axes, rulers and colour bar are kept and only the data artists are replaced; switching between
        the net preview, a solved map and the empty view builds the figure again."""
        self._hover_artists = []            # removed with the other artists below
        self._hover_pad = None
        self._hover_bg = None
        T = PLOT_THEME or report.THEMES["dark"]
        layer = self.layer.GetStringSelection()
        solved = self.result is not None and layer in self.result.layers
        kind = "solved" if solved else ("preview" if self.preview is not None else "empty")
        old = None
        if keep_view and self.fig.axes and getattr(self, "_view_key", None) == self._cur_view_key():
            a = self.fig.axes[0]
            old = (a.get_xlim(), a.get_ylim())
        sc = self._scene
        if (sc is not None and sc["kind"] == kind and sc["T"] == T and len(self.fig.axes) == 2
                and self.fig.axes[0] is sc["ax"] and self.fig.axes[1] is sc["cax"]):
            ax, cax = sc["ax"], sc["cax"]
            self.fig.set_facecolor(T["bg"])
            for artists in (ax.images, ax.patches, ax.collections, ax.lines, ax.texts):
                for art in list(artists):
                    art.remove()
        else:
            self.fig.clear()
            self.fig.set_facecolor(T["bg"])
            ax = self.fig.add_axes([0.06, 0.08, 0.80, 0.86])
            cax = self.fig.add_axes([0.90, 0.12, 0.018, 0.76])
            sc = self._scene = {"kind": kind, "T": dict(T), "ax": ax, "cax": cax} if kind != "empty" else None
        if kind == "solved":
            q = self._q()
            vs = self.view_state()
            report.draw_map(ax, self.result, layer, q, vs.log, vs.palette,
                            "dark", self.contacts, [p for p in self.probes if p["layer"] == layer],
                            ghost=vs.ghost, arrows=vs.arrows,
                            vias=vs.vias, cax=cax, fig=self.fig, fontsize=9, scene=sc)
            ax.set_title(f"{QUANTITY_LABELS[QUANTITY_KEYS.index(q)]} – {layer}", color=T["fg"], fontsize=11)
        elif kind == "preview":
            grid, cov, layers = self.preview
            from matplotlib.colors import ListedColormap
            ax.set_facecolor(T["ax"])
            for ln in layers:
                if ln != layer:
                    m = np.where(cov[ln] > 0.3, 1.0, np.nan)
                    ax.imshow(m, extent=grid.extent, cmap=ListedColormap([T["ghost"]]), alpha=0.6, interpolation="nearest")
            if layer in cov:
                m = np.where(cov[layer] > 0.3, 1.0, np.nan)
                ax.imshow(m, extent=grid.extent, cmap=ListedColormap(["#c8783c"]), interpolation="nearest")
            nets = set(self._checked_nets())
            vv = [v for v in self.snap.vias if v.net in nets and layer in v.layers]
            if vv:          # one collection for all vias
                d = np.array([2 * max(v.drill / 2, 0.1) for v in vv])
                ax.add_collection(EllipseCollection(d, d, np.zeros(len(vv)), units="xy",
                                                    offsets=np.array([(v.x, v.y) for v in vv]),
                                                    offset_transform=ax.transData, facecolors=T["bg"],
                                                    edgecolors=T["fg"], linewidths=0.4))
            self._draw_contacts(ax, layer, T)
            xl, xr, yb, yt = report.copper_view_limits(grid, cov)
            ax.set_xlim(xl, xr); ax.set_ylim(yb, yt)
            ax.set_aspect("equal", adjustable="box")
            ax.tick_params(colors=T["fg"], labelsize=8)
            for s in ax.spines.values(): s.set_color(T["grid"])
            ax.set_xlabel("x [mm]", color=T["fg"]); ax.set_ylabel("y [mm]", color=T["fg"])
            ax.set_title(f"Copper of {', '.join(self._checked_nets())} – {layer} (click a pad to add it, then Solve)",
                         color=T["fg"], fontsize=11)
            cax.set_visible(False)
        else:
            ax.set_facecolor(T["ax"]); cax.set_visible(False)
            ax.text(0.5, 0.5, "Select a net to analyse", color=T["fg"], ha="center", va="center", transform=ax.transAxes,
                    fontsize=14)
            ax.set_xticks([]); ax.set_yticks([])
        if old:
            ax.set_xlim(*old[0]); ax.set_ylim(*old[1])
        self._view_key = self._cur_view_key()
        if cax.get_visible():
            report.sync_colorbar(ax, cax)       # before the one paint, so the colour bar needs no second one
        self.canvas.draw()

    def _cur_view_key(self):
        return (tuple(self._checked_nets()), self.result is not None)

    def _draw_contacts(self, ax, layer, T):
        import matplotlib.patches as mp
        for c in self.contacts:
            col = T["src"] if c.current > 0 else T["snk"]
            ls = "-" if layer in c.layers else ":"
            if c.polys:
                for ln, pl in c.polys.items():
                    if ln != layer and layer in c.polys:
                        continue
                    for poly in pl:
                        ax.add_patch(mp.Polygon(np.asarray(poly[0]), closed=True, fill=False, ec=col, lw=1.5, ls=ls))
                    break
            else:
                ax.add_patch(mp.Circle((c.x, c.y), c.diameter / 2, fill=False, ec=col, lw=1.5, ls=ls))
            ax.annotate(f"{c.name}\n{c.current:+.3g} A", (c.x, c.y), xytext=(6, 6), textcoords="offset points",
                        color=col, fontsize=8, fontweight="bold")

    # ------------------------------------------------------------------ mouse
    def on_scroll(self, evt):
        if evt.inaxes is None or not self.fig.axes:
            return
        ax = self.fig.axes[0]
        k = 1 / 1.25 if evt.button == "up" else 1.25
        x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
        cx, cy = evt.xdata, evt.ydata
        ax.set_xlim(cx + (x0 - cx) * k, cx + (x1 - cx) * k)
        ax.set_ylim(cy + (y0 - cy) * k, cy + (y1 - cy) * k)
        # The view limits are already updated; ticks that arrive faster than a paint share one repaint.
        if self._zoom_timer.IsRunning():
            return
        wait = ZOOM_PAINT_GAP - (time.perf_counter() - self._last_paint_end)
        if wait <= 0:
            self.canvas.draw_idle()
        else:
            self._zoom_timer.StartOnce(int(wait * 1000) + 1)

    def on_motion(self, evt):
        if evt.inaxes is None or not self.fig.axes or evt.inaxes is not self.fig.axes[0]:
            return
        x, y = evt.xdata, evt.ydata
        layer = self.layer.GetStringSelection()
        s = f"x {x:8.3f} mm ({x / 0.0254:7.0f} mil)   y {y:8.3f} mm ({y / 0.0254:7.0f} mil)   {layer}"
        if self.result is not None and layer in self.result.layers:
            r = self.result.value_at(layer, x, y)
            if r:
                s += (f"   drop {r['drop_mv']:9.4g} mV   |J| {r['j']:8.4g} A/mm²   K {r['k']:7.3g} A/mm   "
                      f"P {r['p'] * 100:7.3g} W/cm²")
            else:
                s += "   (no copper)"
        if self.place_mode:
            s += f"   [click a pad to add it as {self.place_mode}]"
        if self.probe_mode:
            s += "   [probe: click to pin]"
        if self.move_mode:
            s += "   [move: click the new position]"
        self.hover.SetLabel(s)
        self.SetStatusText(s)

    def _pad_at(self, x, y, layer):
        return padpick.find_pad_at(self.snap, x, y, layer, self._checked_nets())

    def on_click(self, evt):
        if evt.inaxes is None or not self.fig.axes or evt.inaxes is not self.fig.axes[0]:
            return
        if evt.button == 3:                 # right-click: pad context menu (bare copper: nothing)
            if not self.toolbar.mode:
                pad = self._hover_pad_at(evt.xdata, evt.ydata)
                if pad is not None:
                    self._popup_pad_menu(pad, self._event_pos(evt, self.canvas))
            return
        if evt.button != 1:
            return
        if self.toolbar.mode:   # pan/zoom active
            return
        x, y = evt.xdata, evt.ydata
        layer = self.layer.GetStringSelection()
        if self.move_mode:
            i = self._sel_contact()
            if i is None:
                self.SetStatusText("Select a contact in the list to move"); return
            c = self.contacts[i]
            self._checkpoint("move " + c.name)
            setup.move_contact(c, x - c.x, y - c.y)
            self.b_move.SetValue(False); self.move_mode = False
            self.result = None
            self._refresh_contacts(select=i)
            self.SetStatusText(f"Moved {c.name} to ({x:.3f}, {y:.3f}) mm")
            self.redraw()
            return
        if self.probe_mode:
            self._read_probe(x, y, layer, pin=True)
            return
        if self.place_mode:
            src = self.place_mode == "source"
            cur = padpick.default_current(self.contacts, src)
            pad = self._pad_at(x, y, layer)
            if pad is None:                     # sources and sinks are footprint pads only
                self.SetStatusText(f"Click a pad to add it as a {self.place_mode} (or use Add pads from list)")
                return
            if any(c.name == pad.label for c in self.contacts):
                self.SetStatusText(f"{pad.label} is already a contact")
                return
            c = padpick.pad_contact(pad, cur)
            self._checkpoint("add " + c.name)
            self.contacts.append(c)
            self._rebalance()
            self._refresh_contacts(select=len(self.contacts) - 1)
            self.result = None if False else self.result
            self.redraw()
            return
        if self.result is not None and layer in self.result.layers and self.result.value_at(layer, x, y):
            self.probes.append({"x": x, "y": y, "layer": layer})
            self._refresh_probes()
            self.redraw()

    # ------------------------------------------------------------------ pad hover and right-click menu
    def _hover_pad_at(self, x, y):
        """Footprint pad whose copper covers (x, y): the displayed layer first, then the other copper layers."""
        nets = self._checked_nets()
        layer = self.layer.GetStringSelection()
        pad = padpick.find_pad_at(self.snap, x, y, layer, nets)
        if pad is None:
            for ln in self.snap.layer_names():
                if ln != layer:
                    pad = padpick.find_pad_at(self.snap, x, y, ln, nets)
                    if pad is not None:
                        break
        return pad

    def _clear_hover(self):
        for a in self._hover_artists:
            try:
                a.remove()
            except ValueError:
                pass
        had = bool(self._hover_artists)
        self._hover_artists = []
        self._hover_pad = None
        return had

    @staticmethod
    def _bg_key(ax):
        return (id(ax), ax.get_xlim(), ax.get_ylim(), tuple(round(v, 1) for v in ax.bbox.bounds))

    def _on_draw_event(self, evt):
        """After every full paint: keep the map pixels (the hover outline is animated, so it is not in them) and put
        the outline on top, so that moving over pads only has to restore and blit that region."""
        self._last_paint_end = time.perf_counter()
        if not self.fig.axes:
            self._hover_bg = None
            return
        ax = self.fig.axes[0]
        self._hover_bg = (self.canvas.copy_from_bbox(ax.bbox), self._bg_key(ax))
        for a in self._hover_artists:
            ax.draw_artist(a)

    def _show_hover(self):
        """Blit the hover outline over the cached map; a full repaint only when the cache is missing or out of date
        (before the first paint, or after a zoom, pan, resize or redraw that has not been painted yet)."""
        if not self.fig.axes:
            return
        ax = self.fig.axes[0]
        bg = self._hover_bg
        if bg is None or bg[1] != self._bg_key(ax):
            self.canvas.draw_idle()
            return
        self.canvas.restore_region(bg[0])
        for a in self._hover_artists:
            ax.draw_artist(a)
        self.canvas.blit(ax.bbox)

    def _draw_hover(self, pad):
        import matplotlib.patches as mp
        layer = self.layer.GetStringSelection()
        ax = self.fig.axes[0]
        polys = pad.polys.get(layer) or [poly for pl in pad.polys.values() for poly in pl]
        for poly in polys:
            pts = np.asarray(poly[0], float)
            # yellow dashed outline over a dark halo: visible on copper, on the background and on the contact colours
            halo = mp.Polygon(pts, closed=True, fill=False, ec="#101010", lw=5.0, zorder=9, animated=True)
            a = mp.Polygon(pts, closed=True, fill=False, ec="#ffe14d", lw=2.4, ls=(0, (4, 2)), zorder=10, animated=True)
            ax.add_patch(halo)
            ax.add_patch(a)
            self._hover_artists += [halo, a]
        self._hover_pad = pad.label

    def on_hover(self, evt):
        if not self.fig.axes or evt.inaxes is not self.fig.axes[0] or self.toolbar.mode:
            if self._clear_hover():
                self._show_hover()
            return
        pad = self._hover_pad_at(evt.xdata, evt.ydata)
        label = pad.label if pad is not None else None
        if label == self._hover_pad:
            return
        self._clear_hover()
        if pad is not None:
            self._draw_hover(pad)
        self._show_hover()

    def _apply_menu_action(self, idx, action, label):
        """Shared by the map's pad menu and the contact list's menu: one undo step, then the live Balance."""
        if not idx and action not in ("add_source", "add_sink"):
            return
        self._checkpoint(f"{action} {label}")
        if action == "remove" and self.float_contact is not None and any(self.contacts[i] is self.float_contact for i in idx):
            self.float_contact = None
        padpick.apply_contact_action(self.contacts, idx, action)
        self._rebalance()
        keep = None if action == "remove" else [i for i in idx if i < len(self.contacts)]
        self._refresh_contacts(select=keep[0] if keep else None)
        for i in (keep or [])[1:]:
            self.clist.Select(i)
        self.result = None
        self.redraw()

    def on_pad_menu(self, pad, action):
        """One action of the pad context menu on the map."""
        idx = next((i for i, c in enumerate(self.contacts) if c.name == pad.label), None)
        if action in ("add_source", "add_sink"):
            if idx is not None:
                return
            self._checkpoint("add " + pad.label)
            self.contacts.append(padpick.pad_contact(pad, padpick.default_current(self.contacts, action == "add_source")))
            self._rebalance()
            self._refresh_contacts(select=len(self.contacts) - 1)
            self.result = None
            self.redraw()
            return
        if idx is not None:
            self._apply_menu_action([idx], action, pad.label)

    def select_list_row_for_menu(self, row):
        """A right-clicked row that is not selected becomes the selection; an already selected row keeps the
        multi-selection, so the menu acts on all selected rows."""
        if row < 0 or row >= len(self.contacts):
            return []
        if row not in self._sel_contacts():
            for i in self._sel_contacts():
                self.clist.Select(i, 0)
            self.clist.Select(row)
            self.clist.Focus(row)
        return self._sel_contacts()

    def on_list_right_click(self, evt):
        idx = self.select_list_row_for_menu(evt.GetIndex())
        items = padpick.list_menu_items(self.contacts, idx)
        if not items:
            return
        menu = wx.Menu()
        for aid, label in items:
            item = menu.Append(wx.ID_ANY, label)
            menu.Bind(wx.EVT_MENU, lambda e, a=aid, ix=list(idx): self._apply_menu_action(ix, a, "contact"), item)
        self.clist.PopupMenu(menu, self._event_pos(evt, self.clist))
        menu.Destroy()

    @staticmethod
    def _event_pos(evt, win):
        """Where a context menu opens: at the event's own position in ``win`` (never the pointer position wx
        reads itself, which is wrong when the pointer is not where the click came from, e.g. under Xvfb)."""
        try:
            g = getattr(evt, "guiEvent", None)
            if g is not None and hasattr(g, "GetPosition"):
                return g.GetPosition()
            if hasattr(evt, "GetPoint"):
                return evt.GetPoint()
            if hasattr(evt, "x") and hasattr(evt, "y"):                  # matplotlib: y counts from the bottom
                return wx.Point(int(evt.x), int(win.GetClientSize().height - evt.y))
        except Exception:
            pass
        return wx.DefaultPosition

    def _popup_pad_menu(self, pad, pos=wx.DefaultPosition):
        menu = wx.Menu()
        for aid, label in padpick.context_menu_items(pad.label, self.contacts):
            item = menu.Append(wx.ID_ANY, label)
            menu.Bind(wx.EVT_MENU, lambda e, a=aid: self.on_pad_menu(pad, a), item)
        self.canvas.PopupMenu(menu, pos)
        menu.Destroy()

    def _set_warning(self, text):
        """Set the warning text, wrap it to the panel and refit the scroll range."""
        self.warn_lbl.SetLabel(text)
        self.warn_lbl.Wrap(max(200, self._side.GetClientSize().width - 24))
        self._side.Layout(); self._side.FitInside()

    # ------------------------------------------------------------------ contacts
    def on_place_mode(self, mode):
        b = self.b_src if mode == "source" else self.b_snk
        other = self.b_snk if mode == "source" else self.b_src
        if b.GetValue():
            other.SetValue(False)
            self.place_mode = mode
            self._leave_other_tools("place")
            if self.toolbar.mode:
                # leave pan/zoom
                if "pan" in str(self.toolbar.mode).lower():
                    self.toolbar.pan()
                else:
                    self.toolbar.zoom()
        else:
            self.place_mode = None

    def _refresh_contacts(self, select=None):
        self.clist.DeleteAllItems()
        for i, c in enumerate(self.contacts):
            self.clist.InsertItem(i, c.name)
            self.clist.SetItem(i, 1, f"{c.current:+.4g}")
            self.clist.SetItem(i, 2, "/".join(c.layers) if len(c.layers) <= 2 else f"{len(c.layers)} layers")
            self.clist.SetItem(i, 3, c.mode[:5])
            self.clist.SetItem(i, 4, ("L" if getattr(c, "locked", False) else "") + (" F" if c is self.float_contact else ""))
            self.clist.SetItemTextColour(i, SRC_C if c.current > 0 else SNK_C)
        if select is not None and 0 <= select < len(self.contacts):
            self.clist.Select(select)
        self._update_balance_label()
        if hasattr(self, "lock_note"):
            self._update_lock_note()

    def _follow(self):
        return balance.FOLLOW[max(0, self.bal_follow.GetSelection())]

    def _split(self):
        return balance.SPLITS[max(0, self.bal_split.GetSelection())]

    def _update_balance_label(self):
        st = balance.balance_state(self.contacts)
        txt = st.text()
        if self._balance_notes:
            txt += "\n" + "\n".join(self._balance_notes)
        self.balance_lbl.SetLabel(txt)
        self.balance_lbl.SetForegroundColour(OK_G if st.ok else WARN_R)
        self.balance_lbl.Wrap(340)

    def _rebalance(self, force=False):
        """Apply the live balance (no undo step of its own: it folds into the edit that caused it)."""
        follow = self._follow()
        if follow == "off" and force:
            follow = "sinks"
        if follow == "off":
            self._balance_notes = []
            self._update_balance_label()
            return
        sel = self._sel_contact()
        if sel is not None and self.contacts[sel].current != 0 and (self.contacts[sel].current < 0) == (follow == "sinks"):
            self.float_contact = self.contacts[sel]          # the selected contact takes the remainder
        elif self.float_contact is not None and not any(c is self.float_contact for c in self.contacts):
            self.float_contact = None
        ok, msg = balance.apply_follow(self.contacts, follow, self._split(), self.float_contact)
        self._balance_notes = [] if ok else [msg]
        if not ok:
            self.SetStatusText(msg)
        self.result = None if self._balance_notes else self.result
        self._refresh_contacts(select=sel)
        i = self._sel_contact()
        if i is not None:
            self.c_cur.SetValue(self.contacts[i].current)
        self.redraw()

    def on_balance_option(self, what):
        """The mode or split choice changed: one undo step, then rebalance."""
        self._checkpoint(what)
        self._rebalance()

    def on_toggle_lock(self, evt):
        idx = self._sel_contacts()
        if not idx:
            self.SetStatusText("Select a contact in the list first"); return
        self._checkpoint("lock " + self.contacts[idx[0]].name)
        new = not getattr(self.contacts[idx[0]], "locked", False)
        for i in idx:
            self.contacts[i].locked = new
        self._refresh_contacts(select=idx[0])
        for i in idx[1:]:
            self.clist.Select(i)

    def _sel_contact(self):
        i = self.clist.GetFirstSelected()
        return i if 0 <= i < len(self.contacts) else None

    def _sel_contacts(self):
        out, i = [], self.clist.GetFirstSelected()
        while i != -1:
            if 0 <= i < len(self.contacts):
                out.append(i)
            i = self.clist.GetNextSelected(i)
        return out

    def _update_lock_note(self):
        """A visible cue next to the current field: this contact is locked, so Balance leaves its current alone."""
        i = self._sel_contact()
        locked = i is not None and getattr(self.contacts[i], "locked", False)
        if locked:
            self.lock_note.SetLabel("🔒 Locked: Balance keeps this current. Alt+L releases it.")
            self.lock_note.SetForegroundColour(WARN_Y)
        sz = self.lock_note.GetContainingSizer()
        if sz is not None:
            sz.Show(self.lock_note, bool(locked))
            self.lock_note.GetParent().Layout()

    def on_contact_sel(self, evt):
        i = self._sel_contact()
        if i is None:
            return
        c = self.contacts[i]
        self.c_cur.SetValue(c.current)
        self._update_lock_note()
        if c.layers and c.layers[0] in self.snap.layer_names():
            self.c_layer.SetSelection(self.snap.layer_names().index(c.layers[0]))
        self.c_mode.SetSelection(0 if c.mode == "equipotential" else 1)

    def on_contact_edit(self, evt):
        idx = self._sel_contacts()
        if not idx:
            return
        snap_before = copy.deepcopy(self._edit_state("edit " + self.contacts[idx[0]].name))   # one undo step
        follow = self._follow()
        cur = float(self.c_cur.GetValue())
        msgs = []
        for i in idx:
            c = self.contacts[i]
            if abs(cur - c.current) > 1e-12:
                c.current = cur
                # a typed current on the side that follows is a manual override
                if follow != "off" and (c.current < 0) == (follow == "sinks") and not getattr(c, "locked", False):
                    c.locked = True
                    msgs.append(c.name)
            c.mode = self.c_mode.GetStringSelection() or "equipotential"
        if msgs:
            self.SetStatusText(f"{', '.join(msgs)}: current set by hand on the following side, contact locked "
                               "(Lock / unlock to release)")
        changed = any(abs(a.current - b.current) > 1e-12 or a.diameter != b.diameter or a.layers != b.layers
                      or a.mode != b.mode or getattr(a, "locked", False) != getattr(b, "locked", False)
                      for a, b in zip(snap_before.contacts, self.contacts))
        if changed:
            self.undo_stack.push(snap_before)
            self._update_undo_buttons()
        self._rebalance()
        self._refresh_contacts(select=idx[0])
        for i in idx[1:]:
            self.clist.Select(i)
        self.redraw()

    def on_remove_contact(self, evt):
        idx = self._sel_contacts()
        if idx:
            self._checkpoint("remove " + self.contacts[idx[0]].name)
            for i in reversed(idx):
                if self.contacts[i] is self.float_contact:
                    self.float_contact = None
                del self.contacts[i]
            self._rebalance()
            self._refresh_contacts()
            self.redraw()

    def on_clear_contacts(self, evt):
        if self.contacts:
            self._checkpoint("clear all")
        self.contacts = []
        self.float_contact = None
        self._balance_notes = []
        self._refresh_contacts()
        self.redraw()

    def on_pick_pads(self, evt):
        nets = self._checked_nets()
        if not nets:
            wx.MessageBox("Check a net first; the list shows the pads on the checked net(s).", "Add pads")
            return
        ks = None
        if self.hooks is not None:
            ks = lambda: [c.name for c in self.hooks.selection_contacts(None)]
        dlg = PadDialog(self, self.snap, nets, self.place_mode != "sink", ks)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            self._checkpoint("add pads")
            new = padpick.add_pads(self.contacts, [e.pad for e in dlg.chosen], dlg.is_source)
        finally:
            dlg.Destroy()
        if not new:
            self.SetStatusText("Those pads are already contacts")
            return
        self._rebalance()
        self._refresh_contacts(select=len(self.contacts) - 1)
        self.SetStatusText(f"Added {len(new)} pad(s) as {'sources' if dlg.is_source else 'sinks'}")
        self.redraw()

    def on_add_selection(self, evt):
        try:
            nets = self._checked_nets()
            new = self.hooks.selection_contacts(nets[0] if len(nets) == 1 else None)
        except Exception as ex:
            wx.MessageBox(f"Could not read the KiCad selection:\n{ex}", "KiCad selection", wx.ICON_ERROR)
            return
        if not new:
            wx.MessageBox("Nothing usable is selected in the PCB editor (select pads, footprints or vias).",
                          "KiCad selection")
            return
        self._checkpoint("add KiCad selection")
        for c in new:
            if c.current == 0:
                c.current = 1.0 if not any(x.current > 0 for x in self.contacts) else -1.0
            self.contacts.append(c)
        self._rebalance()
        self._refresh_contacts(select=len(self.contacts) - 1)
        self.redraw()

    # ------------------------------------------------------------------ solve
    def _settings(self):
        st = Settings(**{k: v for k, v in self.st.to_dict().items()})
        st.default_copper_um = float(self.um.GetValue())
        st.temperature_c = float(self.temp.GetValue())
        st.plating_um = float(self.plating.GetValue())
        st.use_stackup_thickness = self.use_stackup.GetValue()
        st.j_avg_disc_mm = float(self.j_disc.GetValue())
        r = RESOLUTIONS[self.res.GetSelection()]
        if r == "Auto":
            nets = self._checked_nets()
            bb = self.snap.filter_nets(nets).bbox()
            nl = max(1, len(self._active_layers()))
            area = (bb[2] - bb[0] + 2) * (bb[3] - bb[1] + 2) * nl
            h = math.sqrt(area / 3.0e6)
            choices = [0.05, 0.075, 0.1, 0.15, 0.2, 0.25, 0.35, 0.5, 0.75, 1.0]
            st.cell_mm = next((c for c in choices if c >= h), 1.0)
        else:
            st.cell_mm = float(r)
        return st

    def on_solve(self, evt):
        if self.busy:
            return
        nets = self._checked_nets()
        if not nets:
            wx.MessageBox("Select at least one net.", "Solve"); return
        bs = balance.balance_state(self.contacts)
        if self.contacts and bs.sources > 0 and bs.sinks > 0 and not bs.ok:
            dlg = wx.MessageDialog(self, bs.text() + ".\n\nBalance the unlocked sinks before solving?",
                                   "Currents do not balance", wx.YES_NO | wx.CANCEL | wx.ICON_WARNING)
            dlg.SetYesNoLabels("&Balance and solve", "Solve &anyway")
            r = dlg.ShowModal(); dlg.Destroy()
            if r == wx.ID_CANCEL:
                self.SetStatusText("Solve cancelled: currents unbalanced"); return
            if r == wx.ID_YES:
                self._rebalance(force=True)
                bs = balance.balance_state(self.contacts)
                if not bs.ok:
                    wx.MessageBox(bs.text() + "\n" + "\n".join(self._balance_notes), "Still unbalanced", wx.ICON_WARNING)
                    return
        st = self._settings()
        contacts = [Contact(**c.__dict__) for c in self.contacts]
        self.busy = True
        self.b_solve.Disable()
        self._cancel_solve = False
        self.b_cancel.Enable()
        self.gauge.SetValue(0)
        self.status_lbl.SetLabel(f"Solving at {st.cell_mm} mm…"); self.status_lbl.SetForegroundColour(ACCENT)
        self.SetStatusText("Solving…")

        def work():
            try:
                res = solve(self.snap, nets, contacts, st,
                            progress=lambda m, pct=None: wx.CallAfter(self._progress, m, pct),
                            cancel=lambda: self._cancel_solve)
                wx.CallAfter(self._done, res, None)
            except SolveCancelled:
                wx.CallAfter(self._done, None, None, True)
            except SolveError as ex:
                wx.CallAfter(self._done, None, str(ex))
            except Exception as ex:
                wx.CallAfter(self._done, None, f"{type(ex).__name__}: {ex}\n{traceback.format_exc()}")
        threading.Thread(target=work, daemon=True).start()

    def _progress(self, msg, pct=None):
        if not self.busy:
            return
        text = f"{pct}%  {msg}" if pct is not None else msg
        self.status_lbl.SetLabel(text); self.status_lbl.SetForegroundColour(ACCENT)
        self.SetStatusText(text)
        if pct is not None:
            self.gauge.SetValue(max(0, min(100, int(pct))))

    def on_cancel_solve(self, evt):
        if self.busy:
            self._cancel_solve = True
            self.b_cancel.Disable()
            self.SetStatusText("Cancelling at the next stage…")

    def _done(self, res, err, cancelled=False):
        self.busy = False
        self.b_solve.Enable()
        self.b_cancel.Disable()
        if cancelled:
            self.gauge.SetValue(0)
            self.status_lbl.SetLabel("Solve cancelled"); self.status_lbl.SetForegroundColour(MUTED)
            self.SetStatusText("Solve cancelled")
            return
        if err:
            self.gauge.SetValue(0)
            self.status_lbl.SetLabel("Solve failed – see message"); self.status_lbl.SetForegroundColour(WARN_R)
            self.SetStatusText("Error")
            wx.MessageBox(err, "Cannot solve", wx.ICON_ERROR)
            return
        self.gauge.SetValue(100)
        self.result = res
        self.probes = [p for p in self.probes if p["layer"] in res.layers]
        t = res.totals; i = res.info
        self.status_lbl.SetLabel(f"Solved {i['n_unknowns']:,} unknowns at {res.grid.h} mm in {i['t_total_s']:.1f} s ({i['method']})")
        self.status_lbl.SetForegroundColour(OK_G)
        rdisc = t.get("j_disc_radius_mm", res.settings.j_avg_disc_mm)
        h = res.grid.h
        lines = [f"Total current   {t['current_a']:.4g} A",
                 f"Total ΔV        {t['delta_v'] * 1e3:.4g} mV",
                 f"Total R (ΔV/I)  {t['r_eff_ohm'] * 1e3:.4g} mΩ",
                 f"Total power     {t['power_w'] * 1e3:.4g} mW",
                 f"Disc-avg |J|    {t.get('j_disc_amm2', float('nan')):.4g} A/mm²  "
                 f"({rdisc:g} mm radius, {t.get('j_disc_layer', '')})  h={h:g} mm",
                 f"99th-pct |J|    {t.get('j_p99_amm2', float('nan')):.4g} A/mm²  h={h:g} mm",
                 f"Peak |J|        {t['j_peak_amm2']:.4g} A/mm²  ({t.get('j_peak_layer', '')}, mesh-dependent)",
                 f"Peak K          {t['k_peak_amm']:.4g} A/mm",
                 "Contacts:"] + [f"  {c.name:<16}{c.current:+8.3g} A {c.voltage * 1e3:9.4g} mV" for c in res.contacts]
        if res.vias:
            lines += ["Top vias:  (I [A] · barrel J [A/mm²] · est. ΔT [°C])"] + [
                f"  {v.ref or v.kind:<8}({v.x:.1f},{v.y:.1f}) {v.current:.3g} A  "
                f"J {getattr(v, 'j_barrel_amm2', 0.0):.3g} A/mm²  ΔT {getattr(v, 'dt_c', 0.0):.3g} °C"
                + ("  filled" if getattr(v, "filled", False) else "") for v in res.vias[:5]]
        self.results.SetValue("\n".join(lines))
        jw = [w for w in res.warnings if w.startswith(("DANGER", "CAUTION"))]
        other = [w for w in res.warnings if w not in jw]
        self.warn_lbl.SetForegroundColour(WARN_R if any(w.startswith("DANGER") for w in jw) else WARN_Y)
        self._set_warning("\n".join(jw + other))
        self.SetStatusText("Done")
        self._refresh_probes()
        self.redraw(keep_view=True)

    # ------------------------------------------------------------------ probes
    def _refresh_probes(self):
        self.plist.DeleteAllItems()
        for k, p in enumerate(self.probes):
            r = self.result.value_at(p["layer"], p["x"], p["y"]) if self.result else {}
            self.plist.InsertItem(k, f"P{k + 1}")
            self.plist.SetItem(k, 1, p["layer"])
            self.plist.SetItem(k, 2, f"{p['x']:.2f},{p['y']:.2f}")
            self.plist.SetItem(k, 3, f"{r.get('drop_mv', float('nan')):.4g}")
            self.plist.SetItem(k, 4, f"{r.get('j', float('nan')):.4g}")
            self.plist.SetItem(k, 5, f"{r.get('p', float('nan')):.4g}")

    def on_clear_probes(self, evt):
        self.probes = []
        self._refresh_probes()
        self.redraw()

    # ------------------------------------------------------------------ export
    def _need_result(self):
        if self.result is None:
            wx.MessageBox("Solve first.", "Export")
            return False
        return True

    def _ask(self, msg, default, wildcard):
        d = os.path.dirname(self.snap.source) if self.snap.source else os.getcwd()
        with wx.FileDialog(self, msg, defaultDir=d, defaultFile=default, wildcard=wildcard,
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            return dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None

    def _base(self):
        return os.path.splitext(self.snap.name)[0] + "_" + "_".join(n.strip("/").replace("/", "_") for n in self.result.nets)

    def on_export_png(self, evt):
        if not self._need_result():
            return
        layer = self.layer.GetStringSelection(); q = self._q()
        path = self._ask("Export heat map", f"{self._base()}_{q}_{layer.replace('.', '_')}.png", "PNG (*.png)|*.png")
        if path:
            vs = self.view_state()          # same scale, palette, layer, map and overlays as on screen
            report.render_figure(self.result, layer, q, path, view=vs,
                                 contacts=self.contacts, probes=[p for p in self.probes if p["layer"] == layer],
                                 board_name=self.snap.name, dpi=300 if vs.print_light else 200)
            self.SetStatusText(f"Saved {path}")

    def on_export_csv(self, evt):
        if self._need_result():
            path = self._ask("Export grid CSV", self._base() + "_grid.csv", "CSV (*.csv)|*.csv")
            if path:
                report.write_grid_csv(self.result, path)
                via_path = os.path.splitext(path)[0] + "_vias.csv"
                report.write_via_csv(self.result, via_path)
                self.SetStatusText(f"Saved {path} and {os.path.basename(via_path)}")

    def on_export_report(self, evt):
        if self._need_result():
            path = self._ask("Export data report (TXT + JSON)", self._base() + "_report.txt", "Text (*.txt)|*.txt")
            if path:
                report.write_report(self.result, os.path.splitext(path)[0], self.contacts, self.snap.name)
                self.SetStatusText(f"Saved {path} and .json")

    def on_export_probes(self, evt):
        if self._need_result():
            path = self._ask("Export probe report", self._base() + "_probes.csv", "CSV (*.csv)|*.csv")
            if path:
                report.write_probe_report(self.result, self.probes, path); self.SetStatusText(f"Saved {path}")

    def on_ipc(self, evt):
        if self._need_result():
            dt = float(self.target_dt.GetValue())
            ests = ipc2152.estimates(self.result, self.snap, self.result.nets, dt)
            TextDialog(self, "Temperature rise (IPC-2152 chart estimate)",
                       ipc2152.text(ests, self.result.totals["current_a"], dt)).ShowModal()

    def on_export_html(self, evt):
        if not self._need_result():
            return
        path = self._ask("Export HTML report", self._base() + "_report.html", "HTML (*.html)|*.html")
        if not path:
            return
        try:
            bs = balance.balance_state(self.contacts)
            report_html.write_html(path, self.result, self.snap, self.contacts, self.probes, self.snap.name,
                                   target_dt_c=float(self.target_dt.GetValue()), balance_note=bs.text(),
                                   view=self.view_state())
            self.SetStatusText(f"Saved {path}")
        except Exception as ex:
            wx.MessageBox(f"Report failed:\n{ex}\n{traceback.format_exc()}", "HTML report", wx.ICON_ERROR)

    def on_export_pdf(self, evt):
        if not self._need_result():
            return
        path = self._ask("Export PDF maps", self._base() + "_maps.pdf", "PDF (*.pdf)|*.pdf")
        if not path:
            return
        try:
            vs = self.view_state()
            report_html.write_pdf_maps(path, self.result, self.contacts, self.probes, self.snap.name, view=vs)
            self.SetStatusText(f"Saved {path}")
        except Exception as ex:
            wx.MessageBox(f"PDF failed:\n{ex}", "PDF maps", wx.ICON_ERROR)

    def on_power_report(self, evt):
        if self._need_result():
            TextDialog(self, "Power dissipation", power.power_report_text(self.result)).ShowModal()

    def on_power_overlay(self, evt):
        if self._need_result():
            try:
                msg = self.hooks.power_overlay(self.result, self.layer.GetStringSelection())
                self.SetStatusText(msg or "Power overlay placed")
            except Exception as ex:
                wx.MessageBox(f"Power overlay failed:\n{ex}\n{traceback.format_exc()}", "Power overlay", wx.ICON_ERROR)

    def on_remove_power_overlay(self, evt):
        try:
            n = self.hooks.remove_power_overlay()
            self.SetStatusText(f"Removed {n} power overlay item(s)")
        except Exception as ex:
            wx.MessageBox(f"Remove failed:\n{ex}", "Power overlay", wx.ICON_ERROR)

    def on_overlay(self, evt):
        if self._need_result():
            try:
                msg = self.hooks.overlay(self.result, self.layer.GetStringSelection(), self._q(),
                                         self.scale.GetSelection() == 1, self.pal.GetStringSelection())
                self.SetStatusText(msg or "Overlay placed")
            except Exception as ex:
                wx.MessageBox(f"Overlay failed:\n{ex}\n{traceback.format_exc()}", "Overlay", wx.ICON_ERROR)

    def on_remove_overlay(self, evt):
        try:
            n = self.hooks.remove_overlay()
            self.SetStatusText(f"Removed {n} overlay item(s)")
        except Exception as ex:
            wx.MessageBox(f"Remove failed:\n{ex}", "Overlay", wx.ICON_ERROR)

    # ------------------------------------------------------------------ undo / redo
    def _edit_state(self, label=""):
        fl = None
        if self.float_contact is not None:
            fl = next((k for k, c in enumerate(self.contacts) if c is self.float_contact), None)
        return setup.EditState(list(self.contacts), self._follow(), self._split(), fl, label)

    def _checkpoint(self, label=""):
        self.undo_stack.push(self._edit_state(label))
        self._update_undo_buttons()

    def _restore_state(self, st):
        self.contacts = self._migrate_list(list(st.contacts))[0]      # undo never brings back a point contact
        self.bal_follow.SetSelection(balance.FOLLOW.index(st.follow) if st.follow in balance.FOLLOW else 1)
        self.bal_split.SetSelection(balance.SPLITS.index(st.split) if st.split in balance.SPLITS else 0)
        self.float_contact = self.contacts[st.floating] if st.floating is not None and st.floating < len(self.contacts) else None
        self._balance_notes = []
        self.result = None
        self._refresh_contacts()
        self._update_undo_buttons()
        self.redraw()

    def _update_undo_buttons(self):
        if hasattr(self, "b_undo"):
            self.b_undo.Enable(self.undo_stack.can_undo())
            self.b_redo.Enable(self.undo_stack.can_redo())

    def on_undo(self, evt):
        st = self.undo_stack.undo_to(self._edit_state())
        if st is None:
            self.SetStatusText("Nothing to undo"); return
        self._restore_state(st)
        self.SetStatusText(f"Undo: {st.label}" if st.label else "Undo")

    def on_redo(self, evt):
        st = self.undo_stack.redo_to(self._edit_state())
        if st is None:
            self.SetStatusText("Nothing to redo"); return
        self._restore_state(st)
        self.SetStatusText(f"Redo: {st.label}" if st.label else "Redo")

    # ------------------------------------------------------------------ move
    def on_move_mode(self, evt):
        self.move_mode = self.b_move.GetValue()
        if self.move_mode:
            if self._sel_contact() is None:
                self.b_move.SetValue(False); self.move_mode = False
                self.SetStatusText("Select a source or sink in the list first"); return
            self._leave_other_tools("move")
            self.SetStatusText("Click the new position of the selected contact (Esc cancels)")

    def _leave_other_tools(self, keep):
        if keep != "place":
            self.b_src.SetValue(False); self.b_snk.SetValue(False); self.place_mode = None
        if keep != "probe":
            self.b_probe.SetValue(False); self.probe_mode = False
        if keep != "move":
            self.b_move.SetValue(False); self.move_mode = False

    # ------------------------------------------------------------------ probe
    def on_probe_mode(self, evt):
        self.probe_mode = self.b_probe.GetValue()
        if self.probe_mode:
            self._leave_other_tools("probe")
            self.SetStatusText("Probe: click the map to read values (Esc exits)")

    def _read_probe(self, x, y, layer, pin=False):
        if self.result is None or layer not in self.result.layers:
            self.probe_lbl.SetLabel("Probe: solve first."); return
        r = self.result.value_at(layer, x, y)
        if not r:
            self.probe_lbl.SetLabel(f"Probe ({x:.3f}, {y:.3f}) mm, {layer}: no copper"); return
        txt = (f"Probe {layer}  x {x:.3f}  y {y:.3f} mm\n"
               f"|J| {r['j']:.4g} A/mm²   V {r['drop_mv']:.4g} mV (rel. sink)\n"
               f"P {r['p']:.4g} W/mm²  ({r['p'] * 100:.4g} W/cm²)")
        self.probe_lbl.SetLabel(txt)
        self.SetStatusText(txt.replace("\n", "   "))
        if pin:
            self.probes.append({"x": x, "y": y, "layer": layer})
            self._refresh_probes()
            self.redraw()

    # ------------------------------------------------------------------ setups
    def _board_path(self):
        return self.snap.source or None

    def on_save_setup(self, evt):
        d = os.path.dirname(self._board_path()) if self._board_path() else os.getcwd()
        default = os.path.basename(setup.default_setup_path(self._board_path()))
        with wx.FileDialog(self, "Save setup", defaultDir=d, defaultFile=default,
                           wildcard="Setup (*.kcd-setup.json)|*.kcd-setup.json|JSON (*.json)|*.json",
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        fl = next((k for k, c in enumerate(self.contacts) if c is self.float_contact), None)
        sd = self._settings().to_dict()
        sd["grid_choice"] = RESOLUTIONS[self.res.GetSelection()]
        setup.save_setup(path, contacts=self.contacts, nets=self._checked_nets(), settings=sd,
                         follow=self._follow(), split=self._split(), floating=fl, board_path=self._board_path())
        self.SetStatusText(f"Saved setup {path}")

    def on_load_setup(self, evt):
        d = os.path.dirname(self._board_path()) if self._board_path() else os.getcwd()
        with wx.FileDialog(self, "Load setup", defaultDir=d, wildcard="Setup (*.json)|*.json", style=wx.FD_OPEN) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        try:
            data = setup.load_setup(path)
        except Exception as ex:
            wx.MessageBox(f"Could not load the setup:\n{ex}", "Load setup", wx.ICON_ERROR); return
        warn = setup.board_check(data.get("board") or {}, self._board_path())
        if warn and wx.MessageBox(warn + "\n\nLoad it anyway?", "Board changed",
                                  wx.YES_NO | wx.ICON_WARNING) != wx.YES:
            return
        self._checkpoint("load setup")
        self.apply_setup(data)
        self.SetStatusText(f"Loaded setup {path}" + (" (board changed)" if warn else "")
                           + (" · " + self._point_notes[-1].replace("\n", " ") if self._point_notes else ""))
        self.show_point_notes()

    def _migrate_points(self):
        """Replace old circular point contacts by the footprint pad they sit on, or drop them. Returns the note."""
        if all(c.polys for c in self.contacts):
            return ""
        self.contacts, msg = self._migrate_list(self.contacts)
        if msg:
            self._point_notes.append(msg)
        return msg

    def _migrate_list(self, contacts):
        pts = [c for c in contacts if not c.polys]
        self._mig_map = {k: k for k in range(len(contacts))}
        if not pts:
            return list(contacts), ""
        m = padpick.migrate_point_contacts(self.snap, contacts)
        self._mig_map = m.index_map
        return m.contacts, m.message

    def show_point_notes(self):
        if self._point_notes:
            wx.MessageBox("\n\n".join(self._point_notes), "Point contacts", wx.ICON_INFORMATION)
            self._point_notes = []

    def apply_setup(self, data):
        self.contacts = list(data["contact_objects"])
        note = self._migrate_points()
        b = data.get("balance") or {}
        m = data.get("balance_migrated") or setup.migrate_balance(b)      # also reads files from before 1.3.3
        self.bal_follow.SetSelection(balance.FOLLOW.index(m["follow"]))
        self.bal_split.SetSelection(balance.SPLITS.index(m["split"]))
        fi = m["floating_index"]
        fi = self._mig_map.get(fi) if isinstance(fi, int) else None     # indices shift when a point was dropped
        self.float_contact = self.contacts[fi] if isinstance(fi, int) and 0 <= fi < len(self.contacts) else None
        st = data.get("settings") or {}
        if st:
            fields = Settings.__dataclass_fields__
            self.st = Settings(**{k: v for k, v in st.items() if k in fields})
            self.um.SetValue(self.st.default_copper_um)
            self.oz.SetValue(round(physics.um_to_oz(self.st.default_copper_um), 3))
            self.temp.SetValue(self.st.temperature_c)
            self.plating.SetValue(self.st.plating_um)
            self.j_disc.SetValue(self.st.j_avg_disc_mm)
            self.use_stackup.SetValue(self.st.use_stackup_thickness)
            ch = st.get("grid_choice")
            if ch in RESOLUTIONS:
                self.res.SetSelection(RESOLUTIONS.index(ch))
        nets = data.get("nets") or []
        if nets:
            self._fill_nets(list(nets))
        self.result = None
        self._balance_notes = []
        self._refresh_contacts()
        self._update_preview()
        self.redraw()

    # ------------------------------------------------------------------ misc
    def on_oz(self, evt):
        self.um.SetValue(round(physics.oz_to_um(self.oz.GetValue()), 1))

    def on_um(self, evt):
        self.oz.SetValue(round(physics.um_to_oz(self.um.GetValue()), 3))

    def on_close(self, evt):
        self._zoom_timer.Stop()
        self.Destroy()


def run_viewer(snap, contacts=None, nets=None, settings=None, board=None, hooks=None, block=None):
    """Open the viewer. Creates a wx.App (and runs the main loop) when none exists (standalone)."""
    app = wx.GetApp()
    own = app is None
    if own:
        app = wx.App(False)
    if not nets:
        # guess: the net with the most zone fills
        st = snap.net_stats()
        if contacts:
            pass
        nets = []
    frame = ViewerFrame(snap, contacts, nets, settings, board, hooks)
    frame.Show()
    wx.CallAfter(frame.show_point_notes)       # old point contacts snapped to pads or dropped
    if own if block is None else block:
        app.MainLoop()
    return frame
