# KiCad Current Density

**DC current-density and IR-drop heat maps for real KiCad copper: tracks, zone fills and vias across all copper layers.**

KiCad Current Density reads your board the way the fab will build it, including every zone fill, thermal spoke, via
barrel and blind via. It solves Kirchhoff's laws for DC on a fine grid and paints the answer back onto the copper.
Pick two pads, set the current, press Solve, and the hot neck, the starved via or the plane slot shows up in red.

![Current-density maps of six circular spiral copper traces whose width narrows and widens periodically, all solved at 1 A on a 0.05 mm grid: (a) 5 lobes per turn giving 5 hot spokes, (b) 6 lobes per turn giving 6 hot spokes, (c) 8 lobes per turn giving 8 hot spokes, (d) 6.25 lobes per turn and (e) 6.5 lobes per turn, where the hot bands wind into spiral arms, and (f) 12 turns with 6 lobes per turn, denser, with 6 spokes; the narrow necks glow red to orange and the wider parts stay blue, with the 1 A source at pad SRC.1 on the outer end and the −1 A sink at pad SNK.1 in the centre of each spiral](docs/figures/spiral_variants_hero_light.png)

*|J| current density on six circular spiral traces whose width narrows and widens periodically (F.Cu, 1 A from `SRC.1` on the outer end to `SNK.1` in the centre, 0.05 mm grid), exported by KiCad Current Density 1.5.1. With a whole number of width changes per turn the narrow necks line up from turn to turn into spokes: 5, 6 or 8 spokes for 5, 6 or 8 lobes per turn, and 6 spokes on the denser 12-turn spiral. With 6.25 or 6.5 lobes per turn the hot bands wind into spiral arms.*

![Current-density map of a Hilbert-curve copper trace: the trace glows red and orange at the inside corners of each bend and stays green along the straight runs, with the 1 A source at pad HA.1 and the −1 A sink at pad HB.1, and a colour bar from 0 to 117 A/mm²](docs/figures/hilbert_j_hero_light.png)

*|J| current density on a Hilbert-curve test board (F.Cu, 1 A from `HA.1` to `HB.1`, 0.05 mm grid), exported by KiCad Current Density 1.5.1. Current crowds at the inside of every bend.*

Version 1.5.1 · License: MIT · KiCad 9.0 – 10.x (SWIG plugin, tested in 9.0.2 and 10.0.8) · IPC-API entry for KiCad 11 (built, **not yet run in KiCad**)

## Features
- **Copper as built:** track widths and arcs, the *filled* zone polygons (thermal reliefs, clearances, islands), pads,
  graphic copper, through / blind / buried / micro vias and plated holes.
- **Stackup aware:** every copper layer's thickness and the layer spacing come from Board Setup > Physical Stackup (35 µm =
  1 oz manual fallback only for a layer the stackup has no thickness for, with a visible warning naming the layer). The
  viewer, the data reports and the PNG exports state each layer's value source.
- **Vias from the board's own definitions:** each via's actual drill, pad diameter, type (through, blind, buried, micro)
  and start/end layers; netclass and Board Setup via sizes are reported; plating is labelled *assumed* unless you set it.
- **Sources and sinks:** footprint pads and vias only. Select pads or footprints in KiCad before launching, click a pad on the
  viewer map, right-click a pad for a menu (*Add as source* / *Add as sink*), or use *Add pads from list…*.
  Right-click a row of the contact list for *Remove*, *Flip* (source ↔ sink) and *Lock / unlock*.
  The *Balance* row keeps the source and sink totals equal; a clear error is shown when there is no conductive path.
- **2.5-D finite-volume solver** (SciPy sparse, direct or AMG-CG). A 4-layer board with 600 k unknowns solves in about 10 s.
- **Outputs:** voltage drop (mV), current density |J| (A/mm²), current per width, power density, per-via currents, contact
  voltages, total R, ΔV, power and hotspots. Warnings above 15 A/mm² (caution) and 30 A/mm² (danger) use the maximum
  disc-averaged |J| (default 0.5 mm radius, configurable), not the raw peak; the 99th-percentile |J| and the grid size h
  are shown beside those numbers. Raw peak |J| is still reported and is labelled mesh-dependent.
- **Viewer:** per-layer maps auto-zoomed to the copper extents with a small margin, four palettes plus viridis,
  linear/log scale, colour bar always shown, hover readout in mm and mil, pinned probes, flow arrows, built-in help and
  documentation panel.
- **Exports:** PNG (with rulers, scale bar and metadata), PDF maps, grid CSV, data report, probe report, and a single
  self-contained **HTML report** (see [HTML report](#html-report)). Plot exports match the viewer (see *Exports follow the view*).
- **Temperature-rise estimate (IPC-2152 curve fit):** per-trace ΔT at the narrowest section and the maximum current for a
  chosen ΔT. A chart-based estimate, not a thermal simulation (see [Temperature-rise estimate](#temperature-rise-estimate-ipc-2152-curve-fit)).
- **Overlay in KiCad:** isolines with mV labels, outlines of |J| ≥ 15 A/mm² and via-current labels on `User.9`
  (group `KCD_overlay`, removable with one click).
- **Command line:** `python -m kicad_current_density solve board.kicad_pcb --net +5V -c J1=+5 -c U3.4=-5 --cell 0.1 --out results/`

## Install

### Option A: KiCad Plugin and Content Manager (custom repository)
1. In KiCad, open *Plugin and Content Manager → Manage…* and add the repository
   `https://raw.githubusercontent.com/JohnAtMorlock/kicad-current-density/main/pcm/repository.json`
2. Pick that repository in the drop-down, select **KiCad Current Density** in the *Plugins* tab, click *Install*, then
   *Apply Pending Changes*.
3. Restart the PCB editor. The plugin is under *Tools → External Plugins → Current Density / IR Drop*.

![KiCad 10 Plugin and Content Manager showing KiCad Current Density installed from the custom repository, with its description and an Uninstall button](docs/screenshots/pcm_install_completed_kicad10.png)

Tested on KiCad 10.0.8 (Linux AppImage); see [docs/PCM_TEST.md](docs/PCM_TEST.md). The package is also attached to the
[GitHub release](https://github.com/JohnAtMorlock/kicad-current-density/releases/tag/v1.5.1).

**If the repository does not appear after you add it.** *Manage… → +* fetches the URL at once. If that fetch is cancelled
or fails, KiCad may close the dialog without adding the repository and without a clear error. Try adding the same URL
again. If it still does not appear, quit KiCad and add the entry to `pcm.repositories` in KiCad's `kicad.json` (KiCad 10:
`~/.config/kicad/10.0/kicad.json` on Linux, `Documents/KiCad/10.0/kicad.json` under your user folder on Windows and macOS),
then restart KiCad:

```json
{
  "name": "KiCad Current Density",
  "url": "https://raw.githubusercontent.com/JohnAtMorlock/kicad-current-density/main/pcm/repository.json"
}
```

Put that object in the `pcm.repositories` array next to the official repository. This is the same list the Manage
Repositories dialog writes (it is `kicad.json`, not `kicad_common.json`).

### Option B: drop-in folder
Download `kicad-current-density-dropin-1.5.1.zip` from the release and unzip it into KiCad's scripting plugins folder, then
*Tools → External Plugins → Refresh Plugins*:
- Linux: `~/.local/share/kicad/<9.0|10.0>/scripting/plugins/`
- Windows: `%USERPROFILE%\Documents\KiCad\<ver>\scripting\plugins\`
- macOS: `~/Documents/KiCad/<ver>/scripting/plugins/`

### Python packages: nothing to install by hand
The solver needs numpy, scipy and matplotlib. KiCad's Python usually lacks some of them: the Linux AppImage and macOS
builds ship none, and Windows ships numpy only. **You do not need to install anything yourself.**

The first time you open the plugin, if those packages are missing, it downloads about 77 MB of wheels from PyPI. That
needs an internet connection once (to `pypi.org` and `files.pythonhosted.org`). A progress dialog with a *Cancel* button
is shown. Every file is checked against PyPI's SHA-256 and unpacked into a private folder used only by this plugin:
- Linux: `~/.cache/kicad-current-density/python-deps/` (or `$XDG_CACHE_HOME/...`)
- Windows: `%LOCALAPPDATA%\kicad-current-density\python-deps\`
- macOS: `~/Library/Caches/kicad-current-density/python-deps/`

Each KiCad Python version gets its own sub-folder (`cp311-linux-x86_64`, ...). Nothing is written into KiCad's install or
your system Python. Later starts use the folder directly and need no network. If KiCad already has all three packages
(for example a distribution KiCad with `python3-scipy` installed), nothing is downloaded.

If the download fails, the plugin shows the reason; fix the connection and open it again.

**Offline install.** On a machine with the same OS and the same Python version as KiCad, and with network access, run
`python -m kicad_current_density.deps --install DIR` from the plugin folder, then copy `DIR` to the folder above (or
set the environment variable `KCD_DEPS_DIR` to it). Deleting the folder makes the plugin fetch the packages again.
pyamg is optional (very large grids) and is not fetched.

**IPC package (KiCad 9+/11):** KiCad builds a venv from `plugin/requirements.txt` itself, but only when *Preferences →
Plugins → Enable KiCad API* is switched on (it is off by default), and on Linux it needs a system Python with `venv`.
That package is therefore not the zero-step option; it is built and schema-valid but **not yet run in KiCad**.

### Packages
| Release asset | Runtime | KiCad | Status |
|---|---|---|---|
| `kicad-current-density-pcm-1.5.1.zip` | SWIG ActionPlugin | 9.0 – 10.x | built like 1.1.0; a PCM install of 1.1.0 was tested in KiCad 10.0.8 |
| `kicad-current-density-dropin-1.5.1.zip` | both entries in one folder | 9 / 10 | 1.1.0 drop-in tested in 10.0.8; 9.0.2 was tested with earlier releases |
| `kicad-current-density-ipc-pcm-1.5.1.zip` | IPC API (`plugin.json`, kicad-python) | 9.0+ incl. 11 | built, schema-valid, not run in KiCad |

Package metadata is validated against the official PCM schema (`packaging/`); `pcm/` holds the repository files that
`scripts/build_pcm_repository.py` generates (sha256, sizes and timestamps).

## Usage
1. Open the board and **refill zones** (B). The plugin offers to refill unfilled zones.
2. Optionally select the source and sink pads, footprints or vias. A selected footprint becomes one equipotential
   terminal made of its pads on the net.
3. *Tools → External Plugins → Current Density / IR Drop* (or the toolbar button).
4. In the viewer:
   - tick the net(s); pours are listed first
   - check the copper, temperature, plating and grid settings
   - add contacts with *Add source (+)* / *Add sink (−)*, then click a footprint pad on the map, or right-click a
     pad and choose *Add as source* / *Add as sink* (see **Pads as sources or sinks**)
   - select a contact and set *Selected current [A]*, choose how to *Balance*, then **Solve**
5. Choose the map, layer, palette and scale. Hover to read values, and click to pin probes.
6. Export PNG, CSV or reports, or use *Overlay on board* (*Remove overlay* undoes it).

**Keyboard.** *Enter* solves (or presses the focused button; inside a dialog it is OK), *Esc* cancels the current tool
(placement, then pan/zoom, then the contact selection; in a dialog it cancels the dialog), *Delete* or *Backspace*
removes the selected source or sink (they keep editing text while a text field has the focus). *F5* also solves,
*Ctrl+1* / *Ctrl+2* start adding a source / sink, *Ctrl+P* opens the pad list. Every button has a tooltip
and an Alt-accelerator (underlined letter: Add **s**ource, Add s**i**nk, **R**emove, S**o**lve, Add **p**ads).

**Pads as sources or sinks.** Click a pad in the map while adding a source or sink, or press *Add pads from list…* and
pick `REF.PAD` entries from a list with a filter (words must all match reference, pad, net, `SMD`/`THT` or a layer name;
Ctrl/Shift-click selects several). Inside KiCad, *Select KiCad selection* in that dialog ticks the pads you selected in
the PCB editor. A pad contact uses the pad's own copper polygon on every layer it is flashed on, as read from the board:
an SMD pad sits on its layer only; a through-hole pad has its ring on each layer it has copper on and reaches the
other layers through its plated barrel (drill and layers from the board, like any via). A pad that is already a contact is
not added twice. The CLI `-c U1.3=+2` form uses the same pad copper.

**Balance (one row).** Two dropdowns under the contact list: *Off / Sinks follow sources / Sources follow sinks* (default:
sinks follow sources) and the split *Equal / By pad area / Remainder*. It is applied live whenever contacts or currents
change, so there is no separate *Match totals*, *Balance now* or *Total current* any more: to carry a given total, set
the source currents and let the sinks follow (or the reverse). *Equal* shares the following side's total equally, *By pad
area* by copper area (the pad's copper area), *Remainder* lets the selected contact on that
side take what the others leave (otherwise the last unlocked one). *Lock / unlock selected* marks contacts as a manual
override; locked contacts (`L` in the list, `F` = remainder contact) are never changed, and a current typed on the side
that follows locks that contact. If the totals cannot be met (nothing to follow, everything locked, locked contacts above
the target) the status line says so and nothing changes. An edit and the balancing it causes are one undo step. The line
below the dropdowns is read-only: *Sources 4 A · Sinks −4 A ✓ balanced* (red with the imbalance otherwise), and *Solve*
asks *Balance and solve* / *Solve anyway* / *Cancel* when the currents do not match.

**Selected current.** One field, *Selected current [A]* (sources +, sinks −), edits the selected contact(s) in place;
Ctrl/Shift+click selects several contacts in the list. The layer and mode of the selected pad are next to it.

**Tooltips.** Every button, field, dropdown, checkbox and list has a hover tip, with the keyboard shortcut where there is
one (for example *Solve (Enter / F5)*); the list's tip also explains its columns.

| | | |
|---|---|---|
| ![The Sources & sinks tab in the light theme: Add source, Add sink and Add pads from list buttons, the contact list with V25A.1 at +4 A and V25B.1 at −4 A, the Selected current field, the Balance row reading balanced, undo, redo and setup buttons, and Solve](docs/screenshots/sources_panel_light_v151.png) | ![The same Sources & sinks tab in the dark theme](docs/screenshots/sources_panel_dark_v151.png) | ![The Sources & sinks tab with the tooltip of the Selected current field open: current of the selected contacts in A, sources positive and sinks negative, press Enter to apply](docs/screenshots/sources_panel_tooltip_v151.png) |
| Light theme | Dark theme | Tooltip of *Selected current* |

**Power dissipation.** The map list has *Power density [W/mm²]* (next to the existing W/cm² entry). *Power report*
shows a per-layer and total I²R table (copper thickness, mW, share), the via / plated-barrel dissipation, and a check
line comparing the total with I·ΔV, followed by the vias / barrels with the largest dissipation (current, barrel
resistance, mW). The data report (TXT and JSON) contains the same table. In KiCad, *Power overlay on board* puts the
power density of the displayed layer on a User layer (iso-lines with mW/mm² labels in the ActionPlugin version, the
colour image in the IPC version) with the via dissipation labels and the layer / total power text; *Remove power
overlay* deletes it.

**Layout.** The left side has two tabs: *Net & copper* (nets, copper and material) and *Sources & sinks* (contacts,
balancing, undo/redo, setups and Solve), so the lock, balance and setup controls are reachable without scrolling
at a typical window size.

**Undo / redo.** Every source and sink edit (add, remove, move, current, lock, mode, balance, loading a setup) is
recorded. *Undo* / *Redo* buttons, *Ctrl+Z* and *Ctrl+Y* / *Ctrl+Shift+Z*. *Move*: select a contact, press *Move*, click
the new position on the map (Esc cancels). A moved pad contact keeps its copper shape, shifted.

**Setups.** *Save setup…* writes a JSON file (`<board>.kcd-setup.json` next to the `.kicad_pcb` by default) with the
contacts (currents, locks, mode, pad copper), the checked nets, the balance options (follow mode, split, remainder contact; files from before 1.3.3 with `auto` / `mode` / `total` are migrated: auto on → *Sinks follow sources*, off → *Off*, floating → *Remainder*),
the solver settings and the grid choice, and the board file name and SHA-256. *Load setup…* restores it and warns if the
board file changed since the setup was saved (different hash) or has another name.

**Probe.** *Probe tool* (section 7): click the map to read the local |J| (A/mm²), the voltage relative to the sink (mV),
the power density (W/mm² and W/cm²), the layer and x/y. Each click pins a probe in the list, which now has a power column.
The hover readout is also shown in the status bar. Esc exits the probe tool.

Command line (no GUI): `python -m kicad_current_density solve board.kicad_pcb --net +5V -c J1=+5 -c U3.4=-5 --cell 0.1 --out results/`
(also `nets`, `pads`, `view`, `snapshot`; contact spec `U1.3=+2`, `J1=-2`, `@x,y,F.Cu,1.5=+1`).

## Settings
| Setting | Default | Notes |
|---|---|---|
| Copper thickness | per layer from the stackup; manual 35 µm = 1 oz only where the stackup has none | oz ↔ µm at 35 µm/oz (editable); "use stackup" toggle; see [Copper thickness and via data](#copper-thickness-and-via-data-where-each-number-comes-from) |
| Temperature | 25 °C | −50…100 °C; σ(T) = σ0/(1+0.00393(T−20)), σ0 = 5.8×10⁷ S/m |
| Via plating | 25 µm, shown as *assumed* | barrel wall thickness (KiCad stores none); `filled` vias use a solid barrel |
| Grid cell | Auto (≈3 M cells budget) | 0.05–0.5 mm; halve it to check convergence |
| Contact mode | equipotential | `uniform` spreads current evenly over the contact area |

## Copper thickness and via data: where each number comes from
**Copper thickness (per layer).** The plugin reads the thickness of every copper layer from the board's physical
stackup (Board Setup > Physical Stackup), so a 2-, 4- or 8-layer board with heavier outer copper and lighter inner copper
(for example 70 / 17.5 / 35 / 70 µm) is solved with each layer's own value. Layers are matched by name, and renamed
layers by their standard name. Layer spacing (the via barrel length) is the copper-centre-to-centre distance in that same
stackup. Every output states the source of each layer's value:

| Source label | Meaning |
|---|---|
| `stackup` | taken from the board stackup (the default) |
| `manual (no stackup thickness)` | the stackup has no thickness for this layer (or the board has no stackup); the manual default is used and a **WARNING naming the layer** is shown in the viewer (red text under the copper settings and in the warning box), in the data report and in the JSON |
| `manual (stackup ignored)` | you unticked "Use board stackup thickness when present" |
| `manual (override)` | a per-layer override in the settings (API/CLI) |

The viewer lists "F.Cu: 70 µm (2.00 oz) stackup" for every layer. The PNG export footer reads, for example,
`Copper: F.Cu 70 µm (2.00 oz, stackup), In1.Cu 17.5 µm (0.50 oz, stackup), …   via plating 25 µm (assumed)`. The `.txt`
and `.json` reports carry `thickness_source`, `plating` and the warnings. The SWIG adapter reads the stackup from the saved
`.kicad_pcb` (KiCad 9 SWIG does not wrap `BOARD_STACKUP`) and warns when the board has unsaved changes; the IPC adapter
reads the live stackup.

**Vias.** Every via is solved with its own definition from the board: drill, pad diameter, type (through, blind, buried
or micro, from the via type and its layer span) and start and end layers. The barrel is a chain of resistors, one per
copper-to-copper step of the span, with R = L/(σπ(r_o² − r_i²)). Plated through-hole pads use their drill and layer set.
Also read, for reporting: the netclass via and microvia sizes and the Board Setup pre-defined via sizes (from the
`.kicad_pro` next to the board). The report states how many solved vias use a netclass or pre-defined size (the solver
always uses the via's own size). **Plating thickness:** KiCad stores none (the board file only has `copper_finish` and an
edge-plating flag), so the plugin uses a manual value, 25 µm by default, and labels it `assumed` in the viewer, the reports
and the export metadata until you change it (then `manual entry`).

**Tested** (`tests/test_stackup_vias.py`, boards generated with pcbnew scripting; each check runs the real plugin loader
and solver):
- 2-, 4-, 6- and 8-layer boards with odd stackups (inner weights different from outer): every layer's trace R equals
  ρL/(wt) for that layer's own thickness, and the reported source is `stackup`
- edit the stackup of the real test board: halving F.Cu from 35 to 17.5 µm doubles trace R, ΔV and power, and peak J
- a layer without a thickness in the stackup, and a board without a stackup, fall back to the manual value with a warning
  that names the layer and a `manual (no stackup thickness)` source; "stackup ignored" and per-layer overrides are labelled
- vias of 0.2, 0.3 and 0.4 mm drill: reported drill and pad diameter match the board, barrel R follows the formula exactly,
  and total R and ΔV change by the barrel difference (within funnelling effects)
- plating 25 → 50 µm changes barrel R in the exact (r_o² − r_i²) ratio, and the label changes from `assumed` to `manual entry`
- via type and span (through, blind F→In1, buried In1→In2, micro) are reported as the board defines them, with the barrel R
  of that span only; changing a dielectric thickness in the stackup changes the barrel length and R proportionally
- change the drill of the test board's own VIA1 vias (0.3 → 0.2 mm) and check the barrel R and ΔV follow

## How the solver works
- Steady DC: **J = −σ∇V, ∇·J = 0**.
- Each copper layer is a sheet of thickness t, so R_s = 1/(σt). Each grid cell of size h gets a coverage fraction f
  from 3×3 supersampling. Its sheet conductance is g = fσt, and neighbours are joined by G = 2g₁g₂/(g₁+g₂).
- **Vias and PTH** are vertical resistors between consecutive copper layers of their span:
  R = L/(σπ(r_o² − r_i²)), with r_o = drill/2, r_i = r_o − plating, and L the copper-to-copper spacing from the stackup.
  Each barrel node ties to the cells under the via pad.
- **Contacts:** an equipotential contact is a super-node tied to its cells (current injected there). A uniform contact
  injects current in proportion to area.
- **Solve:** KCL gives a sparse SPD system. One node per connected region is grounded (the largest sink). Regions
  without contacts are reported as islands. Region current sums are checked, which gives the *no conductive path* error.
- **Post-processing:**
  - face currents give the current per width K (A/mm) and J = K/(t·max(f, 0.25)) in A/mm²
  - P = ΣG ΔV², and an energy check compares ΣV·I against P
  - peak |J| leaves out cells at or next to ideal contacts, where the contact edge is singular
- A full report lists everything, including hotspots.

## Validation (`pytest tests/`: 186 tests; 183 pass on KiCad 10.0.8 with the GUI and pcbnew tests enabled, 2 skip without the optional scikit-fem package and network access, 1 via-type test needs the KiCad 9 pcbnew API)
| Check | Result |
|---|---|
| 1 mm × 30 mm trace vs ρL/(wt) (13.060 mΩ) | +0.97 % @0.25 mm, +0.39 % @0.1, +0.19 % @0.05, +0.10 % @0.025 (first order); +8.8 % @0.4 mm (trace only 2.5 cells wide) |
| Annulus, a = 1 mm, b = 8 mm vs ln(b/a)/(2πσt) (0.16623 mΩ) | 1.6 % @0.4, 1.0 % @0.2, 0.58 % @0.1, 0.06 % @0.05 |
| Two parallel traces | R/2 within 1 % |
| Via barrel | exact formula; pad-to-pad R within 3 % of the barrel R; via current = 1.000 A |
| Independent FEM (scikit-fem P1, L-shaped conductor) | within 3 % |
| Conservation | energy-balance error < 1e-6 (typ. 1e-9), relative residual < 1e-8 |
| Temperature | R(100 °C)/R(20 °C) = 1.3144 exactly |
| Real KiCad file (ex1, through pcbnew) | 15.596 mΩ vs 15.57 mΩ analytic (0.2 %) |
| Test board (below) | straight traces and the 10 mm zone within 0.3 % of ρL/(wt); vias, necks and corners differ for explained reasons |
| Error paths | imbalance, normalisation, no path, islands, contact off copper |

## The reference test board (`examples/kcd_test_board/`)
A 100 × 100 mm, 4-layer board scripted with pcbnew (`scripts/make_testboard.py`), **DRC clean** (KiCad 9.0.2
`kicad-cli pcb drc --severity-all --all-track-errors`: 0 violations, 0 unconnected; report in the folder). Stackup,
as written to the file and printed on the board: **F.Cu 35 µm (1 oz), In1 17.5 µm (0.5 oz), In2 17.5 µm (0.5 oz),
B.Cu 35 µm (1 oz)**, FR4 0.2 / 1.095 / 0.2 mm, 1.6 mm. Every test is its own net with a source pad and a sink pad:

![Front layout of the reference test board: straight traces S0.25 to S5, NECK, CORNER, STEP, the 10 mm wide ZONE10 pour, and the via tests VIA1, VIA4, VIA25 and VIA4B, each labelled with its width and test current](docs/figures/kcd_test_board_layout_front.png)

- **S0.25 … S5:** F.Cu traces 0.25, 0.5, 1, 2 and 5 mm wide, 40 mm pad-centre to pad-centre (38 mm edge to edge).
  The currents (1, 2, 4, 8, 20 A) are 4 A per mm of width, so every trace has the same J and ΔV.
- **NECK** (2 mm → 0.5 mm × 4 mm → 2 mm), **STEP** (3 mm → 1 mm) and **CORNER** (2 mm, 90°): 3 A each. NECK and STEP are
  sharp-cornered filled polygons; CORNER is two round-capped tracks.
- **ZONE10:** a 10 mm × 98 mm filled F.Cu zone with full-width 4 × 10 mm pads, 20 A.
- **VIA1 / VIA4 / VIA25:** 5 mm F.Cu trace → through vias (0.3 mm drill, 0.6 mm pad) → 5 mm B.Cu trace → vias → F.Cu,
  with 1, 2 × 2 (1.5 mm pitch) or 5 × 5 (1 mm pitch) vias at each end, 4 A. **VIA4B:** 2 × 2 *blind* vias F.Cu → In1.Cu
  (0.5 oz) and back. The test currents are numerical, not design values: 4 A through one 0.3 mm via is about 185 A/mm².

Hand calculation (25 °C, ρ = 1.758×10⁻⁸ Ω·m): R = ρL/(wt), summed per segment; the corner square is counted as 0.56
square; via barrel R = L/(σπ(r_o² − r_i²)) with 25 µm plating and L the copper-centre-to-centre distance (1.565 mm F↔B,
0.226 mm F↔In1); parallel vias divide by N; the zone is a 10 mm wide trace. Via tests add the F.Cu and B.Cu (or In1)
segments from pad edge to via centre. Plugin: 0.025–0.1 mm grids (see table), `scripts/make_testboard_analysis.py`.

| Test | I (A) | R plugin (mΩ) | R hand (mΩ) | diff | ΔV plugin (mV) | peak J plugin (A/mm²) | nominal J (A/mm²) | peak/nominal |
|---|---|---|---|---|---|---|---|---|
| S0.25 | 1 | 76.399 | 76.348 | +0.1 % | 76.40 | 114 | 114 | 1.00 |
| S0.5 | 2 | 38.225 | 38.174 | +0.1 % | 76.45 | 114 | 114 | 1.00 |
| S1 | 4 | 19.112 | 19.087 | +0.1 % | 76.45 | 114 | 114 | 1.00 |
| S2 | 8 | 9.569 | 9.544 | +0.3 % | 76.55 | 114 | 114 | 1.00 |
| S5 | 20 | 3.828 | 3.817 | +0.3 % | 76.55 | 114 | 114 | 1.00 |
| NECK | 3 | 12.406 | 12.055 | +2.9 % | 37.22 | 221 | 171 | 1.29 |
| CORNER | 3 | 9.351 | 9.323 | +0.3 % | 28.05 | 111 | 43 | 2.60 |
| STEP | 3 | 9.180 | 9.041 | +1.5 % | 27.54 | 136 | 86 | 1.59 |
| ZONE10 | 20 | 4.325 | 4.320 | +0.1 % | 86.50 | 57 | 57 | 1.00 |
| VIA1 | 4 | 10.940 | 10.584 | +3.4 % | 43.76 | 76 | 23 | 3.33 |
| VIA4 | 4 | 8.543 | 8.674 | -1.5 % | 34.17 | 44 | 23 | 1.91 |
| VIA25 | 4 | 7.571 | 8.139 | -7.0 % | 30.29 | 31 | 23 | 1.38 |
| VIA4B | 4 | 13.143 | 13.353 | -1.6 % | 52.57 | 90 | 46 | 1.97 |

| Via test | I (A) | N per end | I per via ideal (A) | I per via max (A) | max/ideal | barrel R plugin/hand (mΩ) | via drop plugin/hand (mV, both ends) | total R, refined hand (mΩ) / diff |
|---|---|---|---|---|---|---|---|---|
| VIA1 | 4 | 1 | 4.000 | 4.000 | 1.00 | 1.274 / 1.274 | 10.19 / 10.19 | 10.584 / +3.4 % |
| VIA4 | 4 | 4 | 1.000 | 1.000 | 1.00 | 1.274 / 1.274 | 2.55 / 2.55 | 8.573 / -0.3 % |
| VIA25 | 4 | 25 | 0.160 | 0.220 | 1.38 | 1.274 / 1.274 | 0.41 / 0.41 | 7.871 / -3.8 % |
| VIA4B | 4 | 4 | 1.000 | 1.181 | 1.18 | 0.184 / 0.184 | 0.37 / 0.37 | 13.202 / -0.4 % |

The table's "peak J" column is the raw cell maximum (pad-edge cells excluded). That value is **mesh-dependent** at
sharp inner corners and is no longer what trips the CAUTION/DANGER banner. The banner uses the maximum of |J|
averaged over a disc of radius 0.5 mm (configurable), and the report also lists the 99th-percentile |J|, both with
the grid size h. "Nominal" is I/(w·t) of the narrowest straight section.
For the via tests it is the J in the 5 mm trace. The barrel R rows agree by construction (same formula); the independent
check there is the total R. The *refined* hand value for the via tests replaces "all current enters at the via centre"
by uniform pick-up over the array width a (F and B each shorten by a/3 per two ends).

**Where and why they differ**
- **Straight traces and the zone (+0.07 … +0.27 %):** only first-order grid error. Peak J equals I/(wt) to 4 digits.
- **NECK (+2.9 %, peak 1.3× nominal):** the squares count assumes 1-D flow. The funnelling into and out of the 0.5 mm
  neck adds about 0.35 mΩ (≈ 0.7 square). Peak J sits at the re-entrant corners and is **grid dependent**
  (206 / 253 / 221 / 276 A/mm² at 0.2 / 0.1 / 0.05 / 0.025 mm): a sharp re-entrant corner is a singularity, so use a
  fillet and read the value as "at least 1.3×". R itself is stable (12.14 / 12.40 / 12.41 / 12.39 mΩ).
- **STEP (+1.5 %, peak 1.6×)** and **CORNER (+0.3 %, peak 2.6×):** R is close to the squares count (corner rule works), but
  the inner corner is a singularity again: CORNER raw peak J grows 88.1 → 111.4 → 140.7 → 177.3 A/mm² as h goes 0.2 → 0.025 mm, STEP
  93 → 109 → 136 → 171. The resistance barely moves (CORNER 9.382 → 9.330 mΩ). Crowding raises the *local* heating, not the ΔV.
  The disc-averaged |J| (0.5 mm radius) on CORNER is 59.9 → 61.2 → 62.1 → 62.5 A/mm² over the same grids (max/min = 1.04,
  against 2.01 for the raw peak); the 99th-percentile |J| sits at 50.1–50.2 A/mm². The banner keys on the disc average,
  so it stays DANGER at every h rather than changing with the mesh. The 99th percentile and h are printed beside it.
- **VIA1 (+3.4 %):** all 4 A funnel from the 5 mm trace into one 0.6 mm pad on each layer at each end. The barrels take
  10.2 of the 43.8 mV (both ends), and the barrel itself runs at 185 A/mm². Peak J in copper is 3.3× the trace J around the pad.
- **VIA4 (−1.5 %, −0.3 % refined):** four vias share 1 A each (symmetric); via drop 2.55 mV.
- **VIA25 (−7.0 %, −3.8 % refined):** the 4 mm wide array picks up the current over its width, so the effective copper path
  is shorter than centre-to-centre. The vias on the entry edge carry **0.220 A against an ideal 0.160 A (1.38×)**, so
  a "25 vias" rule of thumb overstates the benefit of the far vias. The total only drops 10.9 → 8.5 → 7.6 mΩ from
  1 → 4 → 25 vias because the 5 mm traces dominate; the barrel drop falls 10.2 → 2.55 → 0.41 mV. The residual −3.8 % is
  not separated further (pad and trace-end effects); across 0.1 / 0.05 / 0.025 mm grids R moves only 7.606 / 7.571 / 7.540 mΩ,
  so it is physics of the model, not mesh error.
  At the published 0.05 mm grid the raw peak is 31.45 A/mm², which used to trip the DANGER banner (threshold 30).
  The 0.5 mm disc average is 23.22 A/mm² and the 99th percentile is 23.10 A/mm², so the banner is now CAUTION only;
  23 A/mm² is the nominal J in the 5 mm, 1 oz trace.
- **VIA4B (−1.6 %, −0.4 % refined):** the blind barrel is only 0.184 mΩ, but the 0.5 oz In1 track is twice the sheet
  resistance of the outer layers, so In1 carries 46 A/mm² nominal and 90 A/mm² at the via edge (max/ideal via current 1.18).

Sample figures (light print style, 300 dpi):

| | |
|---|---|
| ![Current density around the 5 by 5 via array of VIA25: the vias on the entry edge run hotter than the vias behind them](docs/figures/tb_via25_j_zoom.png) | ![Current density around the single via of VIA1: current funnels from the 5 mm trace into the via pad](docs/figures/tb_via1_j_zoom.png) |
| VIA25: current sharing across the 5×5 via array | VIA1: funnelling into one via |
| ![Current density of the NECK test: hot spots at the re-entrant corners where the 2 mm trace narrows to 0.5 mm](docs/figures/tb_neck_j_zoom.png) | ![Voltage drop along the 10 mm wide ZONE10 pour, falling steadily from the +20 A source pad to the −20 A sink pad](docs/figures/tb_zone10_drop.png) |
| NECK: crowding at the re-entrant corners | ZONE10: voltage drop along the pour |

## Example boards (own designs, `examples/`)
- **ex1:** straight trace (analytic check).
- **ex2:** 2-layer 2 oz buck output with a neck and a bottom-side load. 10 A gives 6.4 mV and peak 53 A/mm² at the neck.
- **ex3:** 4-layer, PTH input connector, In2 plane with a slot, blind via. 8 A gives 28 mV, peak 162 A/mm² in the
  **In2.Cu thermal spokes of the input connector**, and 2.5 A through one 0.2 mm blind via.
- **ex4_battery_power_path:** 80 × 50 mm, 4 layers (2 oz outer / 1 oz inner), 8 mm plated-hole terminals, a 30 mm wide
  BAT− pour on every layer stitched with 0.4/0.8 mm vias (2 mm pitch), slots on the outer layers leaving an 8 mm neck.
  **50 A: ΔV 9.41 mV, 188 µΩ, 470 mW (1.7 mW in vias), peak 32.6 A/mm²** at the slot corners (0.2 mm grid; 0.1 mm gives
  8.96 mV, 179 µΩ). DRC clean. Own design, no third-party board; the bus-bar / shunt itself is not modelled.

![Current density on F.Cu of the battery power path example at 50 A: blue over most of the stitched pours and yellow to red at the 8 mm neck between the slots](docs/figures/ex4_j_F_Cu.png)

*ex4_battery_power_path, F.Cu, 50 A: the current crowds at the 8 mm neck left by the slots.*

## Limitations
- **DC only:** no skin or proximity effect and no inductance. Uniform temperature, with no electro-thermal coupling (no
  iterative resistivity update yet).
- **2.5-D:** current is uniform through the copper thickness. Vias are 1-D resistors, so there is no current crowding
  inside barrels or at the barrel-to-pad junction, which is resolved only at grid scale. Plating thickness is not stored
  by KiCad, so it is a manual setting labelled *assumed*.
- **Grid error** near features narrower than about 3 cells (see the 0.4 mm row above). Use a smaller cell or check
  convergence. Very large boards at fine grids hit the cell budget.
- **Ideal contacts:** equipotential pads give singular |J| at their edges, which the peak value excludes. Solder,
  component leads, bus bars and wires are not modelled.
- **Zone fills:** uses the saved/current fill. Stale fills give wrong answers. The SWIG adapter reads the stackup from
  the *saved* file, because KiCad 9 SWIG does not wrap BOARD_STACKUP (a warning appears when the board has unsaved changes).
- **Via pads:** the IPC adapter assumes via pads on every spanned layer ("remove unconnected layers" is ignored there).
- **GUI capture coverage:** only the generated boards in `examples/` were captured in the GUI.

## Screenshots
| | |
|---|---|
| ![The Tools menu of the KiCad 10.0.8 PCB editor with External Plugins expanded to show Current Density / IR Drop](docs/screenshots/plugin_menu_kicad10.png) | ![The ex3 board in the KiCad 10.0.8 PCB editor with the plugin overlay: voltage isolines with mV labels and outlines where the current density is high](docs/screenshots/overlay_ex3_kicad10.png) |
| *Tools → External Plugins (KiCad 10.0.8)* | *Overlay on the board: isolines, \|J\| outlines (KiCad 10.0.8)* |
| ![The KiCad Current Density 1.5.1 viewer showing the solved current density of the Hilbert-curve trace, with the Net & copper tab on the left and Display, Results, Probes and Export on the right](docs/screenshots/viewer_hilbert_v151.png) | ![The Temperature rise (IPC-2152 chart estimate) dialog listing each trace segment with its width, current, temperature rise and current at 10 degrees rise](docs/screenshots/ipc2152_dialog_v151.png) |
| *The 1.5.1 viewer after solving the Hilbert-curve trace* | *Temp. rise (IPC-2152): the chart-estimate dialog (1.5.1)* |

## Temperature-rise estimate (IPC-2152 curve fit)
*Temp. rise (IPC-2152)* gives a **chart-based estimate, not a thermal simulation**. IPC-2152 itself only publishes charts;
the tool uses the published curve fit of D. G. Brooks and J. Adam, "Trace Currents and Temperatures Revisited"
(UltraCAD Design, April 2015), Eq. 3-2 and Table 3-1, the same coefficients as KiCad's PCB Calculator:

`ΔT = K · I^a · W^b · Th^c` (ΔT in °C, I in A, W trace width and Th copper thickness in mils)

| Trace | K | a | b | c |
|---|---|---|---|---|
| External | 215.3 | 2.0 | -1.15 | -1.0 |
| Internal, 0.5 oz | 120 | 2.0 | -1.10 | -1.52 |
| Internal, 1 oz | 200 | 1.9 | -1.10 | -1.52 |
| Internal, 2 oz | 300 | 2.0 | -1.15 | -1.52 |
| Internal, 3 oz | 262.5 | 1.9 | -1.15 | -1.52 |

- External = first or last copper layer; internal = any other, using the coefficient set of the nearest nominal weight
  (copper thickness itself still comes from the board stackup).
- Current per segment is the solved |K| integrated across the track width (median of three cuts along the segment), so
  it follows the solved current split. The table lists each segment's ΔT and the current at the chosen ΔT
  (default 10 °C, adjustable); the headline is the worst (narrowest, hottest) segment.
- **Validity.** The paper states no numeric limits. The tool flags results outside the window it labels as its own:
  ΔT 1-100 °C, width 5-400 mil, copper 0.5-4.5 mil, board 1.0-2.4 mm, and segments shorter than twice their width.
- **Not applied:** board-thickness, plane, adjacent-trace and altitude modifiers. A plane close to the trace lowers ΔT
  substantially (the paper's own simulation: 94.7 °C falls to 33.7 °C with a plane 10 mil below), so the estimate is
  conservative near planes. The fit also assumes a single straight trace in still air, ambient-referenced.
- Check: 4 A in the 5 mm, 1 oz external trace gives ΔT = 5.75 °C and 5.28 A at 10 °C (hand formula 5.75 °C / 5.27 A).

## HTML report
*HTML report…* writes one self-contained file (inline CSS and base64 PNG maps, no external assets): board and net,
stackup copper with value sources, contacts and currents, solver settings and grid h, ΔV, R, P, per-layer power table, J
metrics (disc-averaged, 99th percentile, raw peak labelled mesh-dependent), the IPC-2152 estimates, maps and probes.
An example for VIA25 is in `docs/example_report_via25.html`.

### Exports follow the view
What you see is what you get: the *Heat-map PNG*, the *HTML report*, the *PDF maps* and *Overlay on board* use the
viewer's current settings: map type, layer, **Linear / Log** scale, **palette** (*Red-hot / blue-cold*, *White-hot*:
white is dense, *Black-hot*: black is dense, *Monochrome red*, *Viridis*) and the *Flow arrows*, *Vias* and
*Copper outline* toggles. The HTML report and the PDF start with the viewed map and layer and add the other maps (|J|,
ΔV, power) in the same scale and palette. *Light print background (PNG, 300 dpi)* only changes the background, text and
grid colours to white and dark: **the palette and the linear / log scale are never changed by it** (the HTML report and
the PDF always use the white print background). From the command line, `solve --palette "Black-hot" --log` does the same.
Screenshots: [viewer and PNG side by side](docs/screenshots/export_match_viewer_vs_png.png).

## Safety and the IPC-2152 note
This tool estimates conduction loss and current crowding. Its IPC-2152 figure is a chart-based estimate only; it does
**not** rate current capacity: use IPC-2152, thermal analysis and measurement for that. A low |J| is not a safety approval, and a high |J| at a sharp
corner may be a numerical singularity. Mains or high-energy designs need qualified review.

## Credits
Constants (σ₀ = 5.8×10⁷ S/m, 0.393 %/°C), palettes and the 15/30 A/mm² warnings follow the TraceHeat single-layer tool.

## Development
- `pip install numpy scipy matplotlib scikit-fem pytest` then `pytest tests/` (the scikit-fem cross-check is skipped without it).
- Layout: `src/kicad_current_density/` (core, adapters, viewer) · `plugin/` (KiCad entry files) · `scripts/` (package, PCM
  repository, example-board and figure generators) · `examples/` (boards built with pcbnew) · `tests/` · `pcm/` ·
  `docs/` · `packaging/` (official schemas).
- Rebuild packages: `python scripts/build_packages.py && python scripts/build_pcm_repository.py` (needs `jsonschema`).
- See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License
MIT, see [LICENSE](LICENSE).
