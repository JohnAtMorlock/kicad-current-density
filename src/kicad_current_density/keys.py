"""Keyboard rules of the viewer, as a pure function so they can be unit-tested without a display."""
from __future__ import annotations

ENTER, ESCAPE, DELETE, BACKSPACE = "enter", "escape", "delete", "backspace"


def key_action(key: str, focus: str, place_mode: bool = False, tool_active: bool = False,
               has_selected_contact: bool = False, busy: bool = False) -> str:
    """What a key press does in the main window.

    focus: 'button' (a button has the focus, Enter presses it), 'text' (a text or number field, which keeps
           Backspace/Delete for editing), 'entry' (a numeric entry field: Enter commits it and moves to the next
           field), 'list' (the contact list) or 'other'.
    Returns 'solve', 'commit', 'cancel', 'remove' or '' (let the widget handle the key).
    """
    if key == ENTER:
        if focus == "entry":
            return "commit"
        if focus == "button" or busy:
            return ""
        return "solve"
    if key == ESCAPE:
        return "cancel" if (place_mode or tool_active or has_selected_contact) else ""
    if key in (DELETE, BACKSPACE):
        if focus == "text" or not has_selected_contact:
            return ""
        return "remove"
    return ""


def undo_target(key: str, ctrl: bool, shift: bool, focus: str) -> str:
    """Where Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z go: 'field' (a focused text or number field uses its own undo),
    'undo' / 'redo' (source and sink edits) or '' (not an undo key)."""
    if not ctrl or key.lower() not in ("z", "y"):
        return ""
    if focus == "text":
        return "field"
    if key.lower() == "y" or shift:
        return "redo"
    return "undo"
