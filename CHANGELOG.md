# Changelog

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
