"""Viewer balance row, selected-current field and tooltips. Needs wxPython and a display: set KCD_GUI_TESTS=1."""
import os
import time

import pytest

pytest.importorskip("wx")
pytestmark = pytest.mark.skipif(os.environ.get("KCD_GUI_TESTS") != "1", reason="set KCD_GUI_TESTS=1 (needs a display)")

BOARD = "examples/kcd_test_board/kcd_test_board.kicad_pcb"


@pytest.fixture(scope="module")
def frame():
    import wx
    from kicad_current_density import padpick, viewer
    from kicad_current_density.loader import load
    snap = load(BOARD)[0]
    app = wx.App(False)
    f = viewer.ViewerFrame(snap, nets=["T5"])
    f.Show()
    end = time.time() + 1
    while time.time() < end:
        app.Yield(); time.sleep(0.02)
    pads = {p.label: p for p in snap.pads}
    yield f, pads, padpick
    f.Destroy()


def cur(f):
    return [round(c.current, 6) for c in f.contacts]


def test_balance_row_live_and_one_undo_step(frame):
    f, pads, padpick = frame
    f.on_clear_contacts(None)
    padpick.add_pads(f.contacts, [pads["S5A.1"]], True); padpick.add_pads(f.contacts, [pads["S5B.1"]], False)
    f.contacts[0].current = 3; f.contacts[1].current = -1
    f._refresh_contacts(select=0)
    assert f._follow() == "sinks" and f._split() == "equal"
    f._rebalance()
    assert cur(f) == [3, -3]
    n = len(f.undo_stack.undo)
    f.c_cur.SetValue(5.0)
    f.on_contact_edit(object())
    assert cur(f) == [5, -5] and len(f.undo_stack.undo) == n + 1          # edit + balancing = one step
    f.on_undo(None)
    assert cur(f) == [3, -3]


def test_typing_on_following_side_locks_and_off_mode_keeps_values(frame):
    f, pads, padpick = frame
    f.on_clear_contacts(None)
    padpick.add_pads(f.contacts, [pads["S5A.1"]], True); padpick.add_pads(f.contacts, [pads["S5B.1"]], False)
    f.contacts[0].current = 4; f.contacts[1].current = -4
    f._refresh_contacts(select=1)
    f.c_cur.SetValue(-2.0); f.on_contact_edit(object())
    assert f.contacts[1].locked and cur(f) == [4, -2]                        # sink typed by hand: locked, not overwritten
    f.bal_follow.SetSelection(0); f.on_balance_option("balance mode")
    f._refresh_contacts(select=0)
    f.c_cur.SetValue(9.0); f.on_contact_edit(object())
    assert cur(f) == [9, -2]                                                  # Off: nothing follows
    f.bal_follow.SetSelection(1)


def test_every_control_has_a_tooltip(frame):
    import wx
    f, _, _ = frame
    kinds = (wx.Button, wx.ToggleButton, wx.CheckBox, wx.SpinCtrlDouble, wx.ComboBox, wx.Choice, wx.ListCtrl,
             wx.CheckListBox, wx.SearchCtrl, wx.TextCtrl, wx.RadioBox)
    missing = []
    stack = [f]
    while stack:
        w = stack.pop()
        stack.extend(w.GetChildren())
        if isinstance(w, kinds) and not isinstance(w.GetParent(), (wx.SpinCtrlDouble, wx.ComboBox, wx.SearchCtrl)) \
                and not w.GetToolTipText():
            missing.append(w.GetLabel() or type(w).__name__)
    assert not missing, missing


def _enter(f, wx):
    e = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    e.SetKeyCode(wx.WXK_RETURN)
    f.GetEventHandler().ProcessEvent(e)
    end = time.time() + 0.3
    while time.time() < end:
        wx.GetApp().Yield(); time.sleep(0.02)


def test_enter_commits_and_moves_focus(frame):
    import wx
    f, _, _ = frame
    f.nb.SetSelection(1)
    f.c_cur.SetFocus()
    f.c_cur.SetValue(2.5)
    _enter(f, wx)
    assert abs(f.c_cur.GetValue() - 2.5) < 1e-9
    assert f._field_for_focus() == "c_dia", f._field_for_focus()


def test_bad_value_is_kept_and_flagged(frame):
    import wx
    f, _, _ = frame
    f.nb.SetSelection(0)
    f.temp.SetFocus()
    before = f.temp.GetValue()
    f.temp.SetValue("")                        # GTK clamps out-of-range numbers itself; an empty field is invalid
    _enter(f, wx)
    assert "temp" in f._field_flag
    assert "enter a number" in f.GetStatusBar().GetStatusText()
    err = f._field_err["temp"]
    assert err.IsShown() and "enter a number" in err.GetLabel() and "not saved" in err.GetLabel()   # inline, under the field
    assert f.temp.GetTextValue() == ""                  # typed (empty) text kept, nothing committed
    assert f._field_for_focus() == "temp"                # focus stays
    f.temp.SetValue(before)
    _enter(f, wx)
    assert "temp" not in f._field_flag
    assert not f._field_err["temp"].IsShown()


def test_every_field_has_an_inline_error_line_under_its_row(frame):
    f, _, _ = frame
    import kicad_current_density.entry as entry
    assert set(f._field_err) == set(entry.FIELD_ORDER)
    for lab in f._field_err.values():
        assert not lab.IsShown()


def test_lock_cue_and_export_buttons(frame):
    import wx
    f, pads, padpick = frame
    f.nb.SetSelection(1)
    f.on_clear_contacts(None)
    padpick.add_pads(f.contacts, [pads["S5A.1"]], True); padpick.add_pads(f.contacts, [pads["S5B.1"]], False)
    f._refresh_contacts(select=1)
    i = f._sel_contact()
    assert i is not None
    f.contacts[i].locked = True
    f._refresh_contacts(select=i)
    assert f.lock_note.IsShown() and "Locked" in f.lock_note.GetLabel()
    f.contacts[i].locked = False
    f._refresh_contacts(select=i)
    assert not f.lock_note.IsShown()
    vs = f.view_state()
    f.scale.SetSelection(1); f.pal.SetSelection(1); f.cb_light.SetValue(True)
    vs = f.view_state()
    assert vs.log and vs.palette == "White-hot" and vs.print_light and vs.theme == "light"
    assert vs.layer == f.layer.GetStringSelection() and vs.q == f._q()
    f.scale.SetSelection(0); f.pal.SetSelection(0); f.cb_light.SetValue(False)
    btns = []
    def walk(w):
        for c in w.GetChildren():
            if isinstance(c, wx.Button):
                btns.append(c.GetLabel().replace("&", ""))
            walk(c)
    walk(f)
    assert "PDF maps…" in btns and "Shortcuts" in btns


def test_dia_spin_is_wide_enough_for_its_arrows(frame):
    f, _, _ = frame
    assert f.c_dia.GetSize().GetWidth() >= 100
    right = f.c_dia.GetScreenPosition().x + f.c_dia.GetSize().GetWidth()
    page_right = f.c_dia.GetParent().GetScreenPosition().x + f.c_dia.GetParent().GetSize().GetWidth()
    assert right <= page_right
