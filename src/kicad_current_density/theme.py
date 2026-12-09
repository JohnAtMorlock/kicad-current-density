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


# ---------------------------------------------------------------- palettes derived from the system / KiCad theme
def _mix(a, b, t: float):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


def contrast_ratio(a, b) -> float:
    la, lb = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_on(bg, candidates, minimum: float = 4.5):
    """The first candidate colour with contrast >= minimum against bg, else black or white."""
    for c in candidates:
        if contrast_ratio(bg, c) >= minimum:
            return tuple(c)
    return (255, 255, 255) if is_dark(bg) else (0, 0, 0)


def system_palette(window_bg, window_fg, button_bg=None, highlight=None, dark: Optional[bool] = None) -> dict:
    """UI colours derived from the desktop / KiCad widget colours (all (r, g, b)).

    Keys: bg (window), panel, field, fg, muted, accent, warn, error, ok, source, sink, invalid_bg, invalid_fg,
    solve_bg, solve_fg, gauge. Nothing is hard-coded per theme: light and dark follow the given system colours."""
    bg, fg = tuple(window_bg), tuple(window_fg)
    if dark is None:
        dark = is_dark(bg)
    toward_fg = fg
    panel = _mix(bg, toward_fg, 0.04)
    field = _mix(bg, toward_fg, 0.09)
    muted = readable_on(bg, [_mix(fg, bg, 0.35), fg], 3.0)
    if dark:
        accent, warn, error, ok = (255, 170, 90), (255, 205, 60), (255, 110, 100), (120, 210, 120)
        source, sink = (255, 110, 100), (110, 175, 255)
    else:
        accent, warn, error, ok = (176, 78, 0), (140, 100, 0), (190, 20, 20), (20, 120, 40)
        source, sink = (190, 20, 20), (10, 70, 170)
    accent = readable_on(bg, [accent], 3.0)
    hl = tuple(highlight) if highlight else ((60, 110, 180) if not dark else (70, 120, 190))
    invalid_bg = (120, 30, 30) if dark else (255, 214, 214)
    return {"dark": dark, "bg": bg, "panel": panel, "field": field, "fg": fg, "muted": muted, "accent": accent,
            "warn": warn, "error": error, "ok": ok, "source": source, "sink": sink,
            "invalid_bg": invalid_bg, "invalid_fg": readable_on(invalid_bg, [(255, 255, 255), (0, 0, 0)]),
            "solve_bg": (200, 95, 30), "solve_fg": (255, 255, 255), "gauge": hl,
            "button_bg": tuple(button_bg) if button_bg else panel}


def plot_theme(system_dark: bool, kicad: Optional[dict] = None) -> dict:
    """Colours of the map: from the KiCad theme (board background) when given, else the light/dark default."""
    dark_default = {"bg": "#1b1d21", "ax": "#23262b", "fg": "#e6e6e6", "grid": "#3a3f47", "ghost": "#4a4f57",
                    "src": "#ff5a4f", "snk": "#4fa3ff", "probe": "#ffd84f"}
    light_default = {"bg": "#ffffff", "ax": "#ffffff", "fg": "#111111", "grid": "#d0d0d0", "ghost": "#d9d9d9",
                     "src": "#c0141b", "snk": "#0b4fa8", "probe": "#222222"}
    if not kicad:
        return dict(dark_default if system_dark else light_default)
    bg = kicad["background"]
    dark = is_dark(bg)
    base = dict(dark_default if dark else light_default)
    fg = (230, 230, 230) if dark else (17, 17, 17)
    base.update({"bg": _hex(bg), "ax": _hex(bg), "fg": _hex(fg),
                 "grid": _hex(kicad.get("grid") or _mix(bg, fg, 0.2)),
                 "ghost": _hex(_mix(bg, fg, 0.25))})
    cu = kicad.get("copper") or {}
    if "f" in cu:
        base["src"] = _hex(readable_on(bg, [cu["f"], (255, 90, 79)], 2.0))
    if "b" in cu:
        base["snk"] = _hex(readable_on(bg, [cu["b"], (79, 163, 255)], 2.0))
    return base
