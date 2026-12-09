"""Text for the in-app Help and Documentation panels."""

HELP = """KiCad Current Density – quick help

1. Pick the net(s) to analyse (e.g. a power rail and its pour). Use the filter box to search.
2. Check copper: every layer's thickness comes from the board stackup; only a layer without a stackup thickness uses the
   manual default (1 oz = 35 µm, editable in oz or µm), shown in red with a warning naming the layer. Each layer's source
   is listed. Set temperature and via plating (shown as "assumed" until you change it; KiCad stores no plating thickness).
3. Place contacts:
   • In KiCad: select pads / footprints / vias before launching (or press "Add KiCad selection").
   • In this window: press "Add source" or "Add sink", then click a footprint pad on the map (the pad under the
     cursor is outlined; a click on bare copper does nothing), or right-click a pad and choose "Add as source" /
     "Add as sink". "Add pads from list…" (Ctrl+P) picks REF.PAD entries from a filtered list.
   Sources and sinks are footprint pads and vias only. Old setups with clicked point contacts: each point is moved to the
   pad it sits on, or dropped (a message lists the dropped contacts).
   Select a contact (Ctrl/Shift+click for several) and set "Selected current [A]". Sources are +A, sinks are −A.
   "Balance" keeps the totals equal live: "Sinks follow sources" (default) or "Sources follow sinks", shared
   Equal / By pad area / Remainder (the selected contact takes what the others leave); "Off" keeps typed values.
   Locked contacts (Lock / unlock) are never changed, and typing a current on the following side locks it.
4. Press Solve. Results appear as heat maps; choose the map, layer, palette and linear/log scale.
5. Hover to read values; click (with no placement mode active) to pin a probe.
6. Export: heat-map PNG (dark UI or light print style, with colour bar, rulers and metadata),
   grid CSV, data report (TXT + JSON) and probe report (CSV). In KiCad, "Overlay on board"
   places the current map as an image on a User layer (remove it with "Remove overlay").

Mouse: wheel = zoom, right-drag or toolbar = pan, Home = fit.
Keys: Enter = Solve (OK in dialogs), Esc = cancel the tool or dialog, Delete / Backspace = remove the selected
source or sink, F5 = Solve, Ctrl+1 / Ctrl+2 = add source / sink, Ctrl+P = add pads from the list.
"""

DOCS = """KiCad Current Density – model, assumptions and limits

PHYSICAL MODEL
• Steady-state DC conduction in the copper:  J = −σ ∇V,  ∇·J = 0 away from contacts.
• Each copper layer is a thin sheet of thickness t; sheet resistance R_s = 1/(σ t) [Ω/□].
• Copper as built is read from KiCad: tracks (with width), arcs, the actual zone FILL polygons
  (thermal reliefs, clearances and islands included), pads and graphic copper of the net.
• Finite-volume discretisation on a square grid of size h: each cell has coverage f (supersampled);
  cell sheet conductance g = f σ t; neighbour conductance G = 2 g1 g2 / (g1 + g2).
• Vias and plated through-holes are vertical resistors between the layers they span:
  R = L / (σ π (r_o² − r_i²)),  r_o = drill/2, r_i = r_o − plating thickness, L = layer spacing
  from the stackup. Blind/buried/micro vias span only their layer pair.
• Contacts are footprint pads and use the pad's real copper. "Equipotential" contacts model a soldered
  lead or terminal; "uniform" contacts inject current evenly over their area.
• Sparse linear system (Kirchhoff current law) solved with SuperLU (direct) or AMG-preconditioned CG.

CONDUCTIVITY
• σ0 = 5.8×10⁷ S/m at 20 °C (ρ0 = 1.724×10⁻⁸ Ω·m, IACS annealed copper).
• σ(T) = σ0 / (1 + α (T − 20)), α = 0.00393 /°C, T in °C (uniform; −50…100 °C).
• 1 oz/ft² ≈ 35 µm (editable).

OUTPUTS
• Voltage drop map (mV above the lowest point), |J| in A/mm² (= sheet current / t), current per width
  in A/mm, power density, per-via currents, contact voltages, total R (ΔV/I and P/I²), total power,
  hotspots. Peak |J| excludes the cells under/adjacent to ideal contacts (their edges are singular)
  and is labelled mesh-dependent: at a sharp inner corner it grows as the grid is refined.
• Warnings: disc-averaged |J| (default 0.5 mm radius, configurable) > 15 A/mm² caution, > 30 A/mm²
  danger. The banner also shows the 99th-percentile |J| and the grid size h. Raw peak |J| remains in
  the report but does not trip the warning, because it is not mesh-robust.

ASSUMPTIONS & LIMITS
• DC only: no skin/proximity effect, no inductance. No electro-thermal coupling (uniform temperature).
• 2.5-D: current is uniform through each copper thickness; vias are 1-D resistors (no current crowding
  inside the barrel, no via-in-pad fill unless 'filled' is set); plating thickness is a setting.
• Grid error near features narrower than ~3 cells; sub-cell coverage reduces but does not remove it.
  Run a convergence check (halve the cell size) for numbers you will rely on.
• Solder, component leads, bus bars and wires are not modelled unless drawn as copper.
• Unfilled or stale zone fills give wrong answers: refill zones (B) before solving.
• Current-carrying capacity / temperature rise is a separate question: use IPC-2152 and thermal
  analysis. A low |J| does not guarantee a safe design, and this tool is not a safety certification.

Lineage: constants, palettes and warning thresholds follow the TraceHeat single-layer tool; this plugin
extends them to real multilayer KiCad copper with vias.
"""


SHORTCUTS = """Keyboard shortcuts

Solve and edit
  F5                      Solve
  Enter                   In a number field: save the value and go to the next field (Shift+Enter: previous)
                          Elsewhere: Solve
  Tab / Shift+Tab         Next / previous control
  Esc                     Cancel the active tool (place, move, probe) or deselect
  Delete / Backspace      Remove the selected source or sink (not while typing in a field)
  Ctrl+1 / Ctrl+2         Add a source / a sink: then click a footprint pad on the map
  Right-click a pad       Menu: add as source / sink (or remove, lock, switch source/sink)
  Right-click a list row  Menu: remove, flip source ↔ sink, lock / unlock (all selected rows)
  Ctrl+P                  Add pads from the list
  Ctrl+Z                  Undo (inside a text field: undo the typing)
  Ctrl+Y, Ctrl+Shift+Z    Redo
  Alt+L                   Lock / unlock the selected contact

In the map
  Toolbar icons           Zoom, pan, back / forward, save the view

Buttons with an underlined letter can be pressed with Alt + that letter.
"""
