# Changelog

## 1.5.1 (2026-12-15)
- **Faster map viewer.** Pad hover is blitted over a cached copy of the map instead of repainting the whole figure.
  A redraw paints once (the colour bar is aligned before the paint, not after it). Changing layer, scale, palette or an
  overlay replaces only the plotted artists and keeps the axes, rulers and colour bar; a switch between the net
  preview, a solved map and the empty view still rebuilds the figure. Mouse-wheel ticks that arrive faster than a paint
  share one repaint (the view limits still update on every tick). Vias are one collection rather than one patch each.
- **Tests.** New GUI tests for the single paint, in-place redraws matching a full rebuild pixel for pixel, hover
  blitting and its fallback, and wheel coalescing.

## 1.5.0 (2026-12-10)
- **Right-click menus open at the click.** The pad menu on the map and the contact-list menu open where the user clicked
  (the position comes from the click event), not at a fixed spot.
- **Warning text matches Results.** The CAUTION / DANGER banner uses the same words and units as the Results text:
  *Disc-avg |J|*, *99th-pct |J|*, *Peak |J|* and A/mm².
- ***Copper & material* on one grid.** Label, field and unit per row (*Default copper* oz, *= thickness* µm,
  *Temperature* °C, *Via plating* µm, *Grid cell*, *Warning disc radius* mm); *Temperature* is no longer clipped.
- **Shorter tooltips.** The five tooltips over 160 characters are cut to two short lines.
- **Scroll margin** under the last item of the right panel (*Help*).
- **Tests.** The version is checked to live in one place; one tab-label test accepts wx 3.3's escaped "Net && copper".

## 1.4.0 (2026-12-08)
- **Sources and sinks are footprint pads and vias only.** Free-point placement is gone: the *Ø [mm]* field, the *Ø [mm]* list
  column and the round point contact created by clicking bare copper. With *Add source* / *Add sink* active, a click
  on a footprint pad adds it; a click on bare copper adds nothing and the status bar says "Click a pad to add it as a
  source / sink". The pad under the cursor is outlined on hover. *Add pads from list…* is unchanged. Enter-commit tab
  order: *Selected current [A]* → *Target ΔT*.
- **Right-click a pad** on the map for a menu: *Add as source* / *Add as sink*, or, if the pad is already a contact,
  *Remove*, *Lock / unlock* and *Switch to source / sink*. Each action is one undo step and goes through the live
  Balance. Right-click on bare copper does nothing.
- **Contact list right-click.** Right-clicking a row in the *Sources & sinks* list opens *Remove*, *Flip …
  to sink / source* and *Lock / unlock*. A right-clicked row that was not selected becomes the selection; with several
  rows selected the menu acts on all of them. It shares its action code (`padpick.apply_contact_action`) with the
  map's pad menu; each action is one undo step and the live Balance runs afterwards.
- **Landing page.** The plugin always opens on the *Net & copper* tab. Loading a setup does not switch tabs.
- **Old setups and CLI specs with point contacts** load without crashing: a point on a pad becomes that pad (keeping
  current, lock and mode); a point not on a pad is dropped and listed in a dialog and the status bar. The command-line
  `@x,y` spec is snapped to the pad under the point, or rejected with a message naming a pad instead.
- **Exports match the view.** The heat-map PNG, the HTML report, the new PDF maps and the board overlay now use exactly
  what the viewer shows: map type, layer, linear / log scale, palette (colour, *White-hot* = white is dense,
  *Black-hot* = black is dense, red-hot, viridis, monochrome red) and the flow-arrow, via and copper-outline toggles.
  One `report.ViewState` feeds the viewer and all exporters (`ViewerFrame.view_state()`). *Light print background* only
  changes background and text and keeps the palette and scale (it used to change the *Monochrome red* colours as well).
  The HTML report puts the viewed map and layer first and states the style; plots keep a white background. Figure
  titles now name the scale and palette. The command line gained `--palette`.
- **UI study fixes.** Inline red error line under an invalid field; a visible lock cue under *Selected current* for a
  locked contact; the Display check boxes in a 2 × 2 grid (the *KiCad colours* box was clipped); list
  columns named `I [A]`; export buttons in three labelled groups; *PDF maps…* button; *Shortcuts* button.
  Status of every item is in `docs/ui_study.md`.
- **Enter-to-commit.** In the numeric fields (default copper oz / µm, temperature, via plating, warning disc,
  *Selected current [A]*, Ø, target ΔT) Enter commits the typed value and moves the focus to the next field in the
  panel flow, switching the left tab when needed; leaving a field commits it too. Invalid input is not committed: the
  field is highlighted red and the status bar says why. Enter on the Solve button and F5 still solve. New module `entry`.
- **Colours follow the system.** The dialog colours are derived from `wx.SystemSettings` (light or dark) instead of a
  fixed dark palette. A *KiCad colours* check box lets the map use the active KiCad user colour theme (board background
  and copper colours) when it is stored as a file; built-in KiCad themes are compiled in and fall back to the system
  palette. New module `kicad_theme`.
- **UI study.** `docs/ui_study.md`: design practices, an audit of the window and a prioritised fix list.

## 1.3.3 (2026-12-08)
- **Streamlined left panel.** Flow is now top to bottom: add contacts, *Selected contact* (one *Selected current [A]* field
  plus Ø / layer / mode, *Lock / unlock*), *Balance*, Undo / Redo / Save / Load, then Solve. Controls on the
  *Sources & sinks* tab: 26 → 20 (buttons 18 → 13, fields 3 → 2, check box 1 → 0, dropdowns 3 → 4).
- **One Balance row** replaces *Auto-balance* check box, split dropdown, *Match totals*, *Balance now*, *Balance to sinks*,
  *Balance to sources*, *Use selected as floating sink* and *Total current A*: mode *Off / Sinks follow sources / Sources
  follow sinks* and split *Equal / By pad area / Remainder*, applied live (new `balance.apply_follow`, built on
  `balance_side`). Locked contacts are kept; impossible targets show a status message and change nothing; an edit and
  its balancing are one undo step. The balance line is read-only: *Sources 4 A · Sinks −4 A ✓ balanced*.
- **Selected current [A]** edits the selected contact(s) in place (multi-select in the list); a current typed on the
  following side locks that contact.
- **Setups from before 1.3.3 still load:** `auto` / `mode` / `total_current_a` are migrated (auto on → sinks follow
  sources, off → Off; floating → Remainder); new files also keep the old keys for older versions.
- **Tooltips** on every button, field, dropdown, checkbox and list (with shortcuts); composite widgets carry the tip on
  their inner windows, and the contact list's tip explains its columns.
- Includes the CI fix that skips the solver progress test where `pcbnew` is not installed.

## 1.3.2 (2026-12-08)
- **Balance to sinks / Balance to sources.** Two buttons under the Auto-balance row. *Balance to sinks* sets the
  source currents so the source total equals the total sink current; *Balance to sources* sets the sink currents so the
  sink total equals the total source current. Both use the selected split mode (equal / pad area / remainder), keep
  locked contacts, change nothing (with a status message) if the target side is empty or all locked, and are one undo
  step per click. New pure function `balance.balance_side`.
- **Dropdown text.** The left panel's Layer and Mode dropdowns are read-only combo boxes, so their text is visible in a
  light GTK theme.
- **Dark-theme contrast.** New `theme` helper: text-entry and list controls (TextCtrl, SpinCtrlDouble, Choice,
  ComboBox, SearchCtrl, ListCtrl and their inner text windows) whose background is dark get explicit white text, in
  the viewer and the dialogs. Light backgrounds are unchanged.
- **Solve progress.** A progress gauge and Cancel button under *Solve*, with the stage text (meshing, assembling,
  solving, post-processing) and a stage-based percent in the status label and status bar. The solver reports stage
  percents through its existing `progress` callback (older one-argument callbacks still work) and accepts a `cancel`
  callback checked between stages. The direct sparse solve itself cannot be interrupted mid-factorisation.

## 1.3.1 (2026-12-08)
- **Fix: "No module named wx.svg_nanosvg".** Matplotlib's wx backend imports `wx.svg`, which fails in KiCad-bundled
  wxPython builds that lack the compiled `_nanosvg` extension, so the plugin could not open. The plugin now probes
  `wx.svg` and, if it is missing or broken, installs a placeholder so Matplotlib imports. The navigation toolbar then
  uses pre-rendered 24 px PNG icons shipped in `resources/toolbar` (rendered from Matplotlib's own toolbar SVGs);
  buttons, tooltips and callbacks are unchanged.

## 1.3.0 (2026-12-07)
- **Window height.** The viewer opens at 1600 x 1000 at most and is shrunk to the display's client area (title bar
  included), so it fits a 1000 px tall screen; it stays resizable, and the side panels and the Results box scroll.
- **IPC-2152 temperature-rise estimate** (button *Temp. rise (IPC-2152)*, new module `ipc2152`): Brooks & Adam (UltraCAD,
  2015) curve fit, external and internal by nominal copper weight, per-segment ΔT at solved current, max current for a
  chosen ΔT. Labelled as a chart-based estimate, not a thermal simulation; results outside the fit window are flagged;
  board-thickness, plane and altitude modifiers are not applied. 4 A in a 5 mm 1 oz external trace: 5.75 °C, 5.28 A at 10 °C.
- **HTML report** (*HTML report…*, new module `report_html`): single self-contained file with stackup sources, contacts,
  settings, ΔV / R / P, per-layer power, J metrics, IPC-2152 estimates, inline maps and probes.
- **Fixes.** The right column no longer runs off a 820 px-high window (the map has a small minimum size and the panel
  scrolls). Ctrl+Z / Ctrl+Y inside a focused text field now use the field's own undo instead of the contact undo.
- Smoke-tested as a drop-in in the KiCad 10.0.8 AppImage with a fresh profile: two pads, auto-balance, solve
  (30.29 mV / 7.571 mΩ / 121.1 mW), HTML export.
- **Layout.** The left panel is split into two tabs, *Net & copper* and *Sources & sinks*, so the lock, floating-sink
  and setup buttons are visible without scrolling.
- **Undo / redo** for source and sink edits (add, remove, move, current, lock, mode, balance): Undo / Redo buttons,
  Ctrl+Z, Ctrl+Y / Ctrl+Shift+Z. New *Move* tool for the selected contact.
- **Save / load setups** (JSON: contacts, currents, locks, balance options, solver settings, nets, board name and
  SHA-256); loading warns if the board file changed. Default file next to the board.
- **Probe tool**: click-to-read |J|, voltage relative to the sink, power density, layer and x/y; hover readout also in
  the status bar; Esc exits.
- **Automatic balancing.** *Auto-balance sinks* keeps the sinks equal to the sources (or to a *Total current* that also
  scales the unlocked sources). Modes: split equally, split by pad area, one floating sink that takes the remainder.
  Locked contacts are a manual override (typing a current locks the contact). The imbalance is shown in red in A, and
  *Solve* asks before solving unbalanced currents. Several sink pads added at once now share the load instead of each
  taking the whole remainder. New module `balance`.
- **Power dissipation.** New *Power density [W/mm²]* map, *Power report* (per-layer and total I²R table, via / barrel
  dissipation, check against I·ΔV) also included in the data report, and *Power overlay on board* (User layer).
  VIA25 at 4 A: total 121.1 mW = I·ΔV.
- **Buttons and keys.** Clear *Add source (+)*, *Add sink (−)*, *Remove*, *Solve* and *Add pads from list…* buttons with
  tooltips and Alt-accelerators. Enter solves (OK in dialogs), Escape cancels the current tool or dialog, Delete or
  Backspace removes the selected source or sink (text fields keep their keys); F5 solves, Ctrl+1 / Ctrl+2 / Ctrl+P start
  adding a source, a sink or pads. The key rules are a pure function (`keys.key_action`) with unit tests.
- **Pads as sources and sinks.** Click a pad in the map or pick `REF.PAD` entries from a filtered list (SMD / THT, net,
  layers); in KiCad the list can tick the pads selected in the PCB editor. Pad contacts use the pad's real copper polygon
  on its own layers (SMD: its layer; THT: its ring on every flashed layer, other layers through the barrel). Pads in
  the map are picked on the displayed layer, the smallest pad wins where pads overlap; duplicates are skipped. New module
  `padpick`; no new dependencies. VIA25 at 4 A with picked pads still gives 30.29 mV / 7.571 mΩ (0.05 mm grid).

## 1.2.0 (2026-12-05)
- **Warnings use a mesh-robust |J| metric.** The DANGER (30 A/mm²) and CAUTION (15 A/mm²) banner is based on the
  maximum, over the solved copper, of |J| averaged over a disc of configurable radius (default 0.5 mm), not on the raw
  peak. Sharp inner corners are singularities: on the CORNER test, raw peak |J| roughly doubles as the grid is refined
  from 0.2 mm to 0.025 mm (88 → 177 A/mm², ratio 2.01) while the 0.5 mm disc average only moves 59.9 → 62.5 A/mm²
  (ratio 1.04). On VIA25 at 4 A the raw peak of 31.45 A/mm² used to trip DANGER; the disc average is 23.22 A/mm²
  (CAUTION only). The 99th-percentile |J| is reported with the disc average, and the grid size h is shown next to both
  in the banner, the results panel and the data report. The raw peak remains in the report, labelled mesh-dependent.
- **Viewer auto-zooms to the copper extents** (with a small margin) instead of the whole grid window, so a long thin
  net such as VIA25 fills the map rather than a sliver of a square canvas. Exported figures use the same framing.
- New tests: CORNER disc-average vs raw peak at h = 0.2, 0.1, 0.05 and 0.025 mm; VIA25 banner decision; copper view
  limits. CLI flag `--j-avg-disc` and a "Warning disc" control in the viewer set the radius.

## 1.1.0 (2026-12-05)
- **Install through the PCM with no manual steps on any OS.** numpy, scipy and matplotlib are no longer a manual pip step:
  on first use the plugin uses KiCad's own packages when they are all present, otherwise it downloads the matching wheels
  for KiCad's Python and OS from PyPI (about 77 MB once, HTTPS, every file checked against PyPI's SHA-256) into a private per-user folder,
  with a progress dialog. New module `kicad_current_density.deps` (standard library only), also usable from the command
  line (`--plan`, `--install DIR`) for offline machines.
- CI (GitHub Actions) runs the solver tests on Windows, macOS and Linux with Python 3.11 and 3.12 (and 3.9 on macOS), with
  the packages provided by that same first-run setup.
- README: install section rewritten (no manual package step; first run downloads about 77 MB from PyPI and needs internet once; offline install is documented); the IPC package's need for *Enable KiCad API* is stated.
- Data reports (`.txt` and `.json`) are written as UTF-8, so characters such as Δ, µm and Ω no longer fail on Windows.
- Solver physics is unchanged.

## 1.0.2 (2026-12-05)
- **Copper thickness from the board stackup for every layer** (Board Setup > Physical Stackup), by default. Layers the stackup
  has no thickness for fall back to the manual value, with a visible warning naming the layer. Each layer's value source
  (`stackup`, `manual (no stackup thickness)`, `manual (stackup ignored)`, `manual (override)`) is shown in the viewer, the
  data reports (`.txt`, `.json`) and the PNG export footer.
- **Via data from the board:** the reports list each via's drill, pad diameter, type and layer span; the netclass and Board
  Setup pre-defined via sizes are read from the project file and reported. KiCad stores no plating thickness, so plating is
  a manual value (25 µm default) labelled `assumed` in the viewer, reports and metadata.
- A warning appears when the board has unsaved changes (the SWIG adapter reads the stackup from the saved file).
- New tests (`tests/test_stackup_vias.py`): 2/4/6/8-layer odd stackups, changed stackup thickness and via definitions
  (drill, type, layer span, plating) with R, ΔV and sources checked. 50 tests in total.
- Solver physics is unchanged.

## 1.0.1 (2026-12-05)
- **Package identifier changed:** `com.weeklyjohn.kicad-current-density` → `com.github.johnatmorlock.kicad-current-density`
  (IPC package: `…-ipc`). KiCad treats this as a different package, so if you installed 1.0.0 from the PCM, uninstall it
  first and install the current version from the repository (the identifier changed; KiCad will not treat it as an upgrade).
  A 1.0.0 drop-in install is unaffected: replace the folder.
- Package author, repository maintainer and LICENSE copyright are now `JohnAtMorlock`; repository name is "KiCad Current Density".
- README rewritten for users (install, required Python packages, usage, model, validation, limits, IPC-2152 note).
- Repository cleanup: removed non-user documents and scratch scripts, added CONTRIBUTING and issue templates.
- Added the reference test board and `ex4_battery_power_path` example, with hand-calculation comparison and tests
  (these were in the 1.0.0 repository as well).
- Version bumped to 1.0.1; no solver changes.

## 1.0.0 (2026-12-05)
- First release: SWIG plugin (KiCad 9.0 – 10.x), IPC entry (built, not run in KiCad), PCM repository files, examples, tests.

### Known limits (1.3.0)
- Clicking pads directly in the PCB editor does not register as a selection for the plugin; pick the pads from the
  plugin's pad list instead.
- The IPC-2152 temperature-rise estimate does not apply plane or board-thickness modifiers, so it is conservative near
  planes. It is a chart-based estimate, not a thermal simulation.
- Reports: HTML report only; no PDF report.
- Auto-balance is on by default.
- In KiCad 10.0.8 the *Add Repository* dialog may fail silently; the README describes the pre-seed workaround
  (add the repository entry to `pcm.repositories` in `kicad.json`).
