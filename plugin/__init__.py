"""KiCad Current Density - SWIG ActionPlugin entry (KiCad 9.x / 10.x PCB editor).

Drop-in: copy this folder to the KiCad scripting plugins directory, e.g.
  Linux   ~/.local/share/kicad/9.0/scripting/plugins/kicad_current_density_plugin/
  Windows %APPDATA%\\kicad\\9.0\\scripting\\plugins\\  (or Documents\\KiCad\\9.0\\scripting\\plugins)
  macOS   ~/Documents/KiCad/9.0/scripting/plugins/
then Tools > External Plugins > Refresh Plugins.
"""
import os
import sys
import traceback

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

try:
    from kicad_current_density.kicad_swig_plugin import CurrentDensityAction
    CurrentDensityAction().register()
except Exception:   # never break KiCad start-up
    with open(os.path.join(_here, "load_error.log"), "w") as _f:
        _f.write(traceback.format_exc())
