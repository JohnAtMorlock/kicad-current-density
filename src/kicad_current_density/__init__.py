"""KiCad Current Density - 2.5-D DC current-density and IR-drop analysis for KiCad PCBs.

The solver core (geometry, raster, solver, physics, report) has no KiCad
dependency; adapters for the SWIG `pcbnew` API (KiCad 9/10) and the IPC API
(`kipy`, KiCad 9+/10/11) convert a board into a BoardSnapshot.
"""
__version__ = "1.0.2"
