# Designing an intuitive tool: a UI study of the current-density viewer

This is a study of the plugin window as it stands after the Enter-to-commit change. Part 1 lists established
practices. Part 2 audits the window against them, control by control. Part 3 is a prioritised fix list. Only the
Enter-to-commit behaviour and the system/KiCad colour work described below are implemented; everything else is a
proposal.

## 1. Established practices

**Nielsen's 10 usability heuristics**
1. *Visibility of system status.* Always show what is happening (solving, balanced, invalid input) close to where the user acts.
2. *Match between system and the real world.* Use the user's words and units (A, mm, µm, °C), not internal names.
3. *User control and freedom.* Undo/redo, Cancel, Esc to leave a tool.
4. *Consistency and standards.* Same widget behaviour everywhere; follow platform conventions (Enter = commit, Tab = next).
5. *Error prevention.* Constrain inputs, confirm destructive actions, keep locked values safe.
6. *Recognition rather than recall.* Show options and units; don't make users remember formats.
7. *Flexibility and efficiency of use.* Shortcuts, keyboard flow, sensible defaults for experts.
8. *Aesthetic and minimalist design.* Remove redundant controls; group related ones.
9. *Help users recognise, diagnose and recover from errors.* Plain-language messages that say what to do.
10. *Help and documentation.* Short, searchable, task-oriented.

**Keyboard flow and tab order.** Tab and Enter should move through fields in reading order (top to bottom, left to
right). Enter in a field commits and advances; Enter on a button presses it. Focus must be visible.

**Undo/redo.** Every user edit is one undo step, including side effects it triggers (such as automatic balancing).

**Sensible defaults.** The default state should be the common case (auto-balance on, automatic grid), and it should be
visible, not hidden.

**Progressive disclosure.** Show the common path first; put rarely used options behind a fold or a secondary panel.

**Inline validation.** Validate when the user commits, next to the field, with the reason and the allowed range. Never
discard typed text silently.

**Consistent units and labels.** Put the unit in the label (`Selected current [A]`), use the same unit everywhere for
the same quantity, and use the same word for the same thing.

**Status and progress feedback.** Long operations show progress and can be cancelled; short confirmations use the
status line, not modal dialogs.

**Accessibility.** Text contrast of at least 4.5:1 (3:1 for large text); visible focus; names that a screen reader can
read (labels associated with fields); never rely on colour alone (pair colour with text or symbols such as ✓ / ✗).

**Theming.** Follow the host application's colours (light, dark, custom themes) instead of a fixed palette, so the
dialog looks native.

**Layout grids and alignment.** Align labels and fields on a grid; equal button widths in a row; consistent spacing.

**Discoverability and tooltips.** Tooltips explain what a control does and its shortcut, but must be short and not
cover the control they describe.

**Error prevention and expert speed.** Few clicks for the common task: add contacts → set current → balance → solve.
Keyboard-only completion should be possible.

## 2. Audit of the current window

### Left tabs: *Net & copper*
- **Net filter (`net_filter`) and net list (`net_list`).** Good: filter plus checklist. Gap: no "select all on this net"
  hint; the list gives no count of selected nets.
- **Default copper (`oz`, `um`).** Two linked fields for one quantity. Consistent linking, but two fields for one value
  is redundant; the unit is a separate label (`oz`, `µm`) rather than in the field.
- **Temperature, Via plating, Grid cell, Warning disc.** Units are separate labels to the right of the field, so the
  label and unit are split across the row. Labels are not column-aligned with the fields in a strict grid.
- **`Use board stackup thickness when present`.** Clear, but the consequence is only in the tooltip/info text below.

### Left tabs: *Sources & sinks*
- **Add source / Add sink / Add pads from list.** Clear verbs. The toggle buttons for placement mode do not show a
  strong "active" state in light themes.
- **Contact list (`clist`).** Columns: Contact, I [A], Layer, Ø mm, Mode, Lock. The list is not editable (no editable
  current column). Column headers are explained only in the list tooltip. The header is light-coloured in light GTK
  themes. Sources are red and sinks blue: the sign is also shown (`+4`, `−4`), so colour is not the only cue.
- **Selected contact: `Selected current [A]`, `Ø [mm]`, Layer, Mode.** Now commits on Enter and moves on (see 2.1).
  The Ø spin arrows are clipped in narrow windows.
- **Lock / unlock selected.** Toggles; the button text does not say which state the selection is in.
- **Balance row (`bal_follow`, `bal_split`).** One row replaced six controls. Good. But "Remainder" needs a selected
  contact and nothing says so until it fails. Typing a current on the side that follows locks that contact without
  the user asking for it.
- **Balance status line (`balance_lbl`).** "Sources 4 A · Sinks −4 A ✓ balanced". Good: text plus symbol.
- **Undo / Redo / Save setup / Load setup.** Four buttons in one row; fine, but Save/Load are not edits and sit among
  edit controls.
- **Solve (`b_solve`), progress gauge, Cancel.** Solve is prominent. The gauge is light-coloured in light themes.
  Progress is stage-based only, and Cancel cannot interrupt the direct solve.

### Right column
- **Display: Map, Layer, Palette, Scale, check boxes.** Clear. The `KiCad colours` check box can be cut off at the right
  edge in narrow windows.
- **Results text.** Read-only monospaced text; long lines.
- **Probes.** Probe tool and list; fine.
- **Export.** Eight buttons in a grid with similar visual weight; no grouping of "image / data / report".

### 2.1 What was implemented in this batch
- **Enter-to-commit.** In the numeric fields (`oz`, `um`, `temp`, `plating`, `j_disc`, `c_cur`, `c_dia`, `target_dt`),
  Enter commits the value and moves focus to the next field in that order (wrapping; it switches the left tab when the
  next field is on the other tab). Leaving a field also commits it. Invalid input is not committed: the field turns
  red and the status bar explains why. Enter on the Solve button and F5 still solve.
- **Theming.** See section 4.

### 2.2 Known rough edges carried over (state after the second pass: section 3)
- Light-theme list header and progress gauge (improved by the system palette, still native-drawn).
- Ø spin arrows clipped in narrow windows.
- Long tooltips overflowing.
- Typing a current on a following-side contact locks it.
- No editable I column in the list.
- Clicking pads directly in the PCB editor does not register.
- Progress is stage-only; Cancel cannot interrupt the solve.
- HTML report only, no PDF.

### 2.3 Gaps by heuristic
| Heuristic | Gap in this window |
|---|---|
| Status visibility | Solve status is a small label; the balance state is good but far from the list when the panel scrolls. |
| Real-world match | Units are split from labels; "Ø mm" vs "Ø [mm]" differ between list and field. |
| Control and freedom | Cancel cannot stop the solve; undo does not cover display options (fine) but the lock side effect of typing is surprising. |
| Consistency | Enter now commits in numeric fields, but dropdowns and check boxes have no keyboard convention documented. |
| Error prevention | Following-side typing locks contacts silently apart from a status message. |
| Recognition | Tooltips carry a lot of explanation; the columns of the list are only explained there. |
| Flexibility | No keyboard shortcut list in the window; multi-select exists but is not advertised. |
| Minimalism | Right-column export grid has eight similar buttons. |
| Error recovery | Invalid field is flagged, but the message is only in the status bar. |
| Help | Help and Documentation buttons exist. |

## 3. Prioritised fix list

Status after the second pass (done / partial / not done).

| Priority | Fix | Effort | Status | Note |
|---|---|---|---|---|
| P1 | Inline error text under an invalid field (in addition to the status bar and red background) | S | **Done** | A red line under the field's row ("… enter a number – not saved"), hidden again when the value is valid; all eight numeric fields (`_field_err`, GUI test). |
| P1 | Stop silently locking a contact when a current is typed on the following side | S–M | **Done** (as a cue) | The lock stays (it protects a hand-typed value) but is now visible: a yellow line "🔒 Locked: Balance keeps this current. Alt+L releases it." under *Selected current* while a locked contact is selected, plus the *L* in the list and the status message. |
| P1 | Make the list header and progress gauge follow the palette on GTK | M | **Not done** | Both are drawn by the GTK theme and ignore wx colours; the system palette already makes them readable. Would need owner-drawn widgets. |
| P2 | Editable I [A] column in the contact list | M | **Not done** | Needs an in-place editor in a wx.ListCtrl; *Selected current [A]* covers the need. |
| P2 | Units inside labels consistently and label/field alignment on a grid | S | **Done** | *Copper & material* is one grid, label · field · unit, one quantity per row (*Default copper* oz, *= thickness* µm, *Temperature* °C, *Via plating* µm, *Grid cell*, *Warning disc radius* mm), so the label column no longer clips *Temperature*. List columns read `I [A]`. |
| P2 | Shorten tooltips | S | **Done** | The five tips over 160 characters (contact list, Balance mode, *KiCad colours*, *Selected current*, *Light print background*) are cut to two short lines; none is over 150 characters now. |
| P2 | Fix clipped Ø spin arrows in narrow windows | S | **Done** | Ø spin is 100 px wide (was 80) and the *Display* check boxes are now a 2 × 2 grid, which also fixes the clipped *KiCad colours* box. |
| P2 | Pad picking by clicking in the PCB editor | M–L | **Not done** | Needs the PCB editor's selection events (IPC API); a large change. *Select KiCad selection* and the pad list cover it. |
| P3 | Real progress / interruptible solve | L | **Not done** | `spsolve` is one blocking call; an iterative solver or chunked work is a rewrite. |
| P3 | PDF report | S–M | **Done** | *PDF maps…* writes the maps of every layer to one PDF in the viewer's scale and palette (`write_pdf_maps`). |
| P3 | Group export buttons and add a shortcut list | S | **Done** | Export is three labelled groups (*Images and reports*, *Data and analysis*, *On the PCB*); a *Shortcuts* button lists the keys. |
| P3 | Follow KiCad themes for built-in themes | M | **Not done** | They are compiled into KiCad and not available as files (section 4). |

Left open on purpose (each needs owner-drawn widgets, a new editor or a rewrite, not a small fix): list header and
progress gauge colours on GTK, the editable *I [A]* list column, picking pads by clicking in the PCB editor, an
interruptible solve, and built-in KiCad theme colours.

Context menus (pad, contact list) open at the click position: the position is taken from the mouse event and passed to
`PopupMenu`, not read from the pointer.

### 3.1 Exports match the view
All plot exports use one `report.ViewState` built from the viewer controls (`ViewerFrame.view_state()`): map type,
layer, linear / log scale, palette (colour, *White-hot* = white is dense, *Black-hot* = black is dense, …) and the
overlay toggles (flow arrows, vias, copper outline). The map itself, *Heat-map PNG*, *HTML report*, *PDF maps* and
the board overlay read the same values. *Light print background* is the only exception and changes only the
background, text and grid colours, never the palette or the scale.

## 4. Theming

**What is possible.**
- The widget colours of the dialog can follow the desktop / KiCad widget theme through `wx.SystemSettings`
  (window background, text, button face, highlight) and `wx.SystemAppearance.IsDark()`. This is implemented:
  `theme.system_palette` derives background, panel, field, text, muted, accent, status colours and the invalid-field
  colours from those system colours, for light and dark. Nothing in the palette is a fixed dark colour any more.
- KiCad's *board* colour themes are JSON files in the user configuration folder `…/kicad/<version>/colors/*.json`.
  The active one is named in `pcbnew.json` under `appearance.color_theme`. A user theme file can be read: the
  board background is `board.background` and copper colours are `board.copper.f` / `board.copper.b`
  (`rgb(r, g, b)` strings; theme file `meta.version` 5 seen on the box for KiCad 9).

**What is fragile.**
- The built-in themes (`_builtin_default`, `_builtin_classic`) are compiled into KiCad and are not files, so they
  cannot be read. On the box the active theme is `_builtin_default`, so the map falls back to the system palette.
- The location of the configuration folder differs by OS and KiCad version (`~/.config/kicad/<ver>` on Linux); the
  code scans version folders, newest first.
- The JSON schema changed across KiCad versions (older files used a flat list); only the `board` layout is handled.
- The Python API (`pcbnew`) does not expose the theme colours directly in a stable way; the IPC API has colour
  messages but they are not a documented way to read the theme. Neither was used.
- GTK draws some native parts (list header, gauge, spin arrows) itself, so wx colour settings do not always apply.

**What was implemented.**
- `kicad_theme.py`: parse `rgb()` / `#rrggbb`, parse a theme file, find the configuration folders, read the active
  theme name, load it, and return `None` with a reason for built-in, missing or garbled files.
- `theme.system_palette` and `theme.plot_theme`: UI palette and map colours.
- A `KiCad colours` check box in the Display section turns the KiCad theme off; when off (or unavailable) the system
  palette is used. The map uses the theme's board background and copper colours when a readable user theme exists.
- Not done: dialog chrome colours are not taken from a KiCad board theme (a board theme has no widget colours), and
  overlays drawn on the board were not themed.


## 5. Sources and sinks are footprint pads and vias only
The free-point contact (click anywhere on copper, *Ø [mm]* diameter) was removed. Why it helps: one kind of contact,
so the contact list needs no *Ø* column, the *Selected contact* group loses a field, and a click can no longer create a
contact that is not a real terminal. The cost is that a user who wants to inject current in the middle of a pour must
place a pad there in KiCad.

- *Add source (+)* / *Add sink (−)*: press, then click a footprint pad. Bare copper: status "Click a pad to add it as a
  source / sink".
- The pad under the cursor is outlined while the pointer moves over the map (hit-test of the pads, only the outline
  artist is redrawn).
- Right-click on a pad: context menu, *Add as source* / *Add as sink*; for a pad that is already a contact: *Remove*,
  *Lock / unlock*, *Switch to source / sink*. Bare copper: no menu.
- Old setups: point contacts are snapped to the pad they sit on or dropped, with a message that lists them.
- Rough edges left: the *Move* tool can still shift a pad contact's copper away from its footprint; the *Layer*
  drop-down next to the selected contact is now display-only (disabled). Vias selected in KiCad are still added as
  contacts (kept on purpose), so the contacts are footprint pads and vias, not arbitrary points.
- Contact list: right-click a row for *Remove*, *Flip* (source ↔ sink) and *Lock / unlock*. An unselected row is
  selected first; a multi-selection is kept and the menu acts on all selected rows. Same action code as the pad menu.
- Landing page: the window always opens on *Net & copper*; a saved setup does not restore a tab (setups store none).
