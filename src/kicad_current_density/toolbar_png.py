"""Navigation-toolbar icons from pre-rendered PNGs when wx.svg (nanosvg) is unavailable.

Matplotlib's wx toolbar loads its icons from SVG files through ``wx.BitmapBundle.FromSVG``. When wx.svg cannot be
imported, :func:`install` replaces the icon loader of the toolbar class with one that reads the 24 px PNG copies in
``resources/toolbar`` (rendered once from Matplotlib's own toolbar SVGs). Buttons, tooltips and callbacks are
Matplotlib's own, so they are unchanged. If a PNG is missing too, the tool gets an empty bitmap and shows its text label.
"""
from __future__ import annotations

import os

import wx

from .wxsvg_compat import svg_available

ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "toolbar")
_installed = False


def png_icon(name: str):
    """Bitmap for a Matplotlib toolbar image name such as ``home.svg`` (or without extension)."""
    base = os.path.splitext(os.path.basename(name))[0]
    path = os.path.join(ICON_DIR, base + ".png")
    try:
        if os.path.isfile(path):
            img = wx.Image(path, wx.BITMAP_TYPE_PNG)     # wx.Image works without a wx.App
            if img.IsOk():
                return wx.Bitmap(img)
    except Exception:
        pass
    try:
        return wx.Bitmap(24, 24)
    except Exception:          # no wx.App yet: let Matplotlib handle a missing bitmap
        return wx.NullBitmap


def install(toolbar_cls) -> bool:
    """Patch ``toolbar_cls._icon`` to use PNG icons if wx.svg is missing. Returns True if the PNG path is active."""
    global _installed
    if svg_available():
        return False
    if not _installed:
        toolbar_cls._icon = staticmethod(png_icon)
        _installed = True
    return True
