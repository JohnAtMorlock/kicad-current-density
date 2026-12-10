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
    assert f._field_for_focus() == "target_dt", f._field_for_focus()   # Ø is gone: next is target ΔT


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




def _map_click(f, x, y, button=1):
    from types import SimpleNamespace
    ax = f.fig.axes[0]
    f.on_click(SimpleNamespace(inaxes=ax, xdata=x, ydata=y, button=button))


def _pads(f, pads):
    f.on_clear_contacts(None)
    padpick_ = None
    return {k: v for k, v in pads.items()}


def test_click_on_pad_adds_it_and_bare_copper_does_nothing(frame):
    f, pads, _ = frame
    f.nb.SetSelection(1)
    f.on_clear_contacts(None)
    p = pads["S5A.1"]
    f.place_mode = "source"
    _map_click(f, p.x, p.y)
    assert [c.name for c in f.contacts] == ["S5A.1"] and f.contacts[0].polys
    _map_click(f, -500.0, -500.0)                       # bare: nothing added
    assert [c.name for c in f.contacts] == ["S5A.1"]
    assert "Click a pad to add it as a source" in f.GetStatusBar().GetStatusText()
    f.place_mode = None


def test_pad_context_menu_actions_are_single_undo_steps(frame):
    f, pads, _ = frame
    f.on_clear_contacts(None)
    a, b = pads["S5A.1"], pads["S5B.1"]
    f.on_pad_menu(a, "add_source")
    assert [c.name for c in f.contacts] == ["S5A.1"] and f.contacts[0].current > 0
    f.on_pad_menu(b, "add_sink")
    assert [c.name for c in f.contacts] == ["S5A.1", "S5B.1"] and f.contacts[1].current < 0
    n = len(f.undo_stack.undo)
    f.on_pad_menu(b, "lock")
    assert f.contacts[1].locked
    f.on_pad_menu(b, "unlock")
    assert not f.contacts[1].locked
    f.on_pad_menu(a, "to_sink")
    assert f.contacts[0].current < 0
    assert len(f.undo_stack.undo) == n + 3
    f.on_pad_menu(a, "remove")
    assert [c.name for c in f.contacts] == ["S5B.1"]
    f.on_undo(None)
    assert [c.name for c in f.contacts] == ["S5A.1", "S5B.1"]      # one undo brings it back


def test_hover_highlight_only_redraws_its_own_artist(frame):
    from types import SimpleNamespace
    f, pads, _ = frame
    p = pads["S5A.1"]
    ax = f.fig.axes[0]
    n0 = len(ax.patches)
    f.on_hover(SimpleNamespace(inaxes=ax, xdata=p.x, ydata=p.y))
    assert f._hover_pad == "S5A.1" and len(ax.patches) > n0
    f.on_hover(SimpleNamespace(inaxes=ax, xdata=-500.0, ydata=-500.0))
    assert f._hover_pad is None and len(ax.patches) == n0


def test_contact_list_menu_acts_on_all_selected_rows_one_undo_step(frame):
    f, pads, padpick_ = frame
    f.on_clear_contacts(None)
    padpick_.add_pads(f.contacts, [pads["S5A.1"]], True); padpick_.add_pads(f.contacts, [pads["S5B.1"]], False)
    f.contacts[0].current = 4; f.contacts[1].current = -4
    f._refresh_contacts(select=0)
    # right-click on an unselected row selects it first
    f.clist.Select(0, 0)
    assert f.select_list_row_for_menu(1) == [1]
    # multi-selection: right-click inside it keeps both
    f.clist.Select(0)
    idx = f.select_list_row_for_menu(1)
    assert sorted(idx) == [0, 1]
    n = len(f.undo_stack.undo)
    f._apply_menu_action(idx, "flip", "contact")
    assert cur(f) == [-4, 4]
    assert len(f.undo_stack.undo) == n + 1
    f._apply_menu_action([0, 1], "lock", "contact")
    assert all(c.locked for c in f.contacts)
    f._apply_menu_action([0, 1], "unlock", "contact")
    assert not any(c.locked for c in f.contacts)
    f._apply_menu_action([0, 1], "remove", "contact")
    assert f.contacts == []
    f.on_undo(None)
    assert len(f.contacts) == 2


def test_old_point_contacts_migrated_in_viewer(frame):
    from kicad_current_density.geometry import Contact
    f, pads, _ = frame
    p = pads["S5A.1"]
    f._point_notes = []
    f.contacts = [Contact("S1", 4.0, ["F.Cu"], p.x, p.y, 1.0), Contact("K9", -4.0, ["F.Cu"], 999.0, 999.0)]
    f._migrate_points()
    assert [c.name for c in f.contacts] == ["S5A.1"] and f.contacts[0].polys
    assert len(f._point_notes) == 1 and "Dropped (not on a footprint pad): K9" in f._point_notes[0]
    f._point_notes = []


def test_plugin_opens_on_net_and_copper_tab(frame):
    f, _, _ = frame
    assert f.nb.GetPageText(0).replace("&&", "&") == "Net & copper"   # wx 3.3 keeps the escaped &&
    # a fresh frame, after another one was left on the other tab
    import wx
    from kicad_current_density import viewer
    f.nb.SetSelection(1)
    g = viewer.ViewerFrame(f.snap, nets=["T5"])
    try:
        assert g.nb.GetSelection() == 0
        g.nb.SetSelection(1)
        g.apply_setup({"contact_objects": [], "balance": {}, "settings": {}, "nets": []})
        assert g.nb.GetSelection() == 1          # loading a setup mid-session does not switch tabs
    finally:
        g.Destroy()
