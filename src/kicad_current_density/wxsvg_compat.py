"""Make ``import wx.svg`` safe when the compiled ``_nanosvg`` extension is missing.

Matplotlib's wx backend (``matplotlib.backends.backend_wx``) starts with ``import wx.svg``. Some KiCad-bundled
wxPython builds ship ``wx/svg/__init__.py`` without the compiled ``_nanosvg`` extension, so that import raises
``ModuleNotFoundError: No module named 'wx.svg_nanosvg'`` and the plugin cannot open. This module probes wx.svg once
and, if it is broken, registers an empty placeholder module so the matplotlib import succeeds. The viewer then
builds the navigation toolbar with the pre-rendered PNG icons in ``resources/toolbar`` instead of Matplotlib's SVGs.
"""
from __future__ import annotations

import importlib
import sys
import types

_STATE = None   # None = not probed, True = real wx.svg usable, False = placeholder installed


def ensure_wx_svg() -> bool:
    """Return True if the real wx.svg (with _nanosvg) imports; otherwise install a placeholder and return False."""
    global _STATE
    if _STATE is not None:
        return _STATE
    try:
        importlib.import_module("wx.svg")
        _STATE = True
    except Exception:          # ImportError, and OSError from a broken/mismatched extension
        for name in [n for n in sys.modules if n == "wx.svg" or n.startswith("wx.svg.")]:
            del sys.modules[name]
        stub = types.ModuleType("wx.svg")
        stub.__doc__ = "placeholder installed by kicad_current_density: wx.svg._nanosvg is not available"
        sys.modules["wx.svg"] = stub
        _STATE = False
    return _STATE


def svg_available() -> bool:
    return ensure_wx_svg()
