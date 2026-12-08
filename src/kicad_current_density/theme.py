"""Contrast helper: when a control's background is dark, force a light (white) text colour.

wxGTK native entries (the inner text of SpinCtrlDouble, TextCtrl, Choice ...) may keep the GTK theme's text colour,
which is dark when the desktop theme is light, while this viewer paints its fields dark. :func:`apply_contrast`
walks a window tree after it is built and sets explicit colours on text-entry and list controls (and their child
windows) whose effective background is dark. Light backgrounds are left alone.
"""
from __future__ import annotations

DARK_THRESHOLD = 0.5          # relative luminance below this = dark background
LIGHT_TEXT = (255, 255, 255)
DARK_TEXT = (0, 0, 0)


def relative_luminance(rgb) -> float:
    """WCAG relative luminance of an (r, g, b) colour, 0..255 each."""
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(float(c)) for c in tuple(rgb)[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def is_dark(rgb, threshold: float = DARK_THRESHOLD) -> bool:
    return relative_luminance(rgb) < threshold


def contrast_text(bg_rgb):
    """Text colour (r, g, b) that reads on ``bg_rgb``: white on dark, black on light."""
    return LIGHT_TEXT if is_dark(bg_rgb) else DARK_TEXT


# ---- wx part (imported lazily so the pure functions above are testable without wx) ----

def _rgb(c):
    return (c.Red(), c.Green(), c.Blue())


def _effective_bg(w, wx):
    c = w.GetBackgroundColour()
    if not c.IsOk():
        c = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)
    return _rgb(c)


def system_is_dark() -> bool:
    import wx
    try:
        if wx.SystemSettings.GetAppearance().IsDark():
            return True
    except Exception:
        pass
    return is_dark(_rgb(wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)))


def apply_contrast(root) -> int:
    """Force white text on dark text-entry / list controls under ``root`` (root included). Returns the count styled."""
    import wx
    kinds = tuple(k for k in (getattr(wx, n, None) for n in
                              ("TextCtrl", "SpinCtrl", "SpinCtrlDouble", "ComboBox", "Choice", "ListCtrl",
                               "SearchCtrl", "grid.Grid")) if isinstance(k, type))
    n = 0
    stack = [root]
    while stack:
        w = stack.pop()
        stack.extend(w.GetChildren())
        parent = w.GetParent()
        target = isinstance(w, kinds) or (parent is not None and isinstance(parent, kinds))
        if not target:
            continue
        own = w.GetBackgroundColour()
        if own.IsOk():
            bg = _rgb(own)
        elif parent is not None and isinstance(parent, kinds) and parent.GetBackgroundColour().IsOk():
            bg = _rgb(parent.GetBackgroundColour())
        else:
            # native control without an explicit colour: the desktop theme paints it
            bg = (0, 0, 0) if system_is_dark() else (255, 255, 255)
        fg = wx.Colour(*contrast_text(bg))
        w.SetForegroundColour(fg)
        if isinstance(w, wx.ListCtrl):
            w.SetTextColour(fg)
        n += 1
    if n:
        root.Refresh()
    return n
