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

### 2.2 Known rough edges carried over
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

| Priority | Fix | Effort |
|---|---|---|
| P1 | Inline error text under an invalid field (in addition to the status bar and red background) | S (0.5 day) |
| P1 | Stop silently locking a contact when a current is typed on the following side; ask or show a lock icon next to the field | S–M (0.5–1 day) |
| P1 | Make the list header and progress gauge follow the palette on GTK (native drawing overrides wx colours) | M (1 day) |
| P2 | Editable I [A] column in the contact list, with the same validation | M (1–1.5 days) |
| P2 | Put units inside labels consistently (`Ø [mm]`, `Temperature [°C]`) and align label/field columns on a grid | S (0.5 day) |
| P2 | Shorten tooltips to one or two lines; move detail to Help | S (0.5 day) |
| P2 | Fix clipped Ø spin arrows in narrow windows (minimum width) | S (0.25 day) |
| P2 | Pad picking by clicking in the PCB editor | M–L (1–2 days) |
| P3 | Real progress / interruptible solve (iterative solver or chunked work) | L (2–3 days) |
| P3 | PDF report | S–M (0.5–1 day) |
| P3 | Group export buttons (image / data / report) and add a shortcut list | S (0.5 day) |
| P3 | Follow KiCad themes for built-in themes (they are compiled in, see section 4) | M (1 day) |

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
