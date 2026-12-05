# PCM install test (KiCad 10.0.8)

**Result: worked.** Official KiCad 10.0.8 Linux AppImage, a fresh private HOME, and a private Xvfb display, 5 December 2026 (America/Denver). After the custom repository was available in Plugin and Content Manager, installing **v1.1.0**, restarting the PCB editor, and opening the plugin, first-run setup fetched numpy/scipy/matplotlib by itself (no manual pip). The plugin then solved the VIA25 case on the reference test board.

The Add Repository dialog itself did not add the URL in this run (see below). The repository was pre-seeded in KiCad 10's `kicad.json`, and every step after that — selecting the repo, Install, Apply, restart, first-run setup, and the VIA25 solve — was done in the Content Manager and PCB editor GUIs.

KiCad 9 was not run through the PCM path (only earlier drop-in installs were tested in 9.0.2). Windows and macOS are untested. The PCM *update* flow from an older identifier or version was not tested.

## Setup
- Repository URL: `https://raw.githubusercontent.com/JohnAtMorlock/kicad-current-density/main/pcm/repository.json`
- Package source: GitHub release v1.1.0 asset `kicad-current-density-pcm-1.1.0.zip` (71,533 bytes, sha256 `61401042fd3b23ad7715a333923f856265fab6253f5b4d8d6a2397082c21666a`)
- Identifier: `com.github.johnatmorlock.kicad-current-density` (installed under `~/.local/share/kicad/10.0/3rdparty/plugins/com_github_johnatmorlock_kicad-current-density/`, with `__version__ = "1.1.0"` and `deps.py` present)
- Fresh HOME: only `.config/kicad` was copied in. No plugin, no `3rdparty` directory, no `site-packages`, and no plugin `python-deps` cache beforehand. `PYTHONNOUSERSITE=1` was set. First-run wizard cancelled (defaults).

## Adding the repository
Typing and pasting the repository URL into *Manage… → Add Repository* (the pasted URL was checked with Home and started with `https://raw.githubusercontent.com/…`) closed the dialog but left only the official repository in the list, with no error dialog and nothing in the KiCad log. The official repository had already loaded (156 packages), so the machine had network. The same GitHub URL later fetched successfully when the repo was chosen from the dropdown.

KiCad 10.0.8's Add Repository path calls `FetchRepository` with a nested progress reporter; if that transfer is aborted, KiCad can fail to add the row and emit no `wxLogError`. That is the most likely cause here (not a bad index or a general outage).

The repository was therefore pre-seeded in `~/.config/kicad/10.0/kicad.json` under `pcm.repositories` (in KiCad 10 this is `kicad.json` / `KICAD_SETTINGS`, not `kicad_common.json`). After a restart, *Plugin and Content Manager* listed **KiCad Current Density** in the repository drop-down.

## Steps and screenshots (`docs/screenshots/`)
1. Select **KiCad Current Density** in the repository drop-down: the package is listed, and the description includes the first-run PyPI download (about 77 MB once, SHA-256 checked).
2. *Install*, then *Apply Pending Changes*: "Downloaded 72/72 kB" from `…/releases/download/v1.1.0/kicad-current-density-pcm-1.1.0.zip`, "Installing package 'KiCad Current Density'.", "All operations completed successfully." (`pcm_apply_changes_kicad10.png`)
3. PCM shows the package installed, with an *Uninstall* button and *Installed (1)* (`pcm_install_completed_kicad10.png`).
4. Restart pcbnew on `examples/kcd_test_board`. *Tools → External Plugins → Current Density / IR Drop* is present (`plugin_menu_kicad10.png`).
5. The first time the plugin is opened, a progress dialog "KiCad Current Density – first-run setup" appears ("Looking up packages on PyPI…") and fetches the wheels into `~/.cache/kicad-current-density/python-deps/cp311-linux-x86_64/` (`pcm_first_run_setup_kicad10.png`). This run installed numpy 2.4.6, scipy 1.17.1 and matplotlib 3.11.2 (about 267 MB on disk). No packages were pip-installed by hand.
6. The plugin window opens at v1.1.0. With "Use board stackup thickness when present" ticked, the copper list reads F.Cu 35 µm (1.00 oz) stackup, In1.Cu 17.5 µm (0.50 oz) stackup, In2.Cu 17.5 µm (0.50 oz) stackup, B.Cu 35 µm (1.00 oz) stackup, and via plating 25.0 µm (assumed) (`viewer_stackup_sources_kicad10.png`).
7. Net VIA25 ticked, source and sink placed on the two end pads in the plugin's own viewer (4 A, totals balanced). Solved in 2.9 s at 0.05 mm (direct): **ΔV 30.29 mV, R 7.571 mΩ, 121.1 mW, peak |J| 31.45 A/mm² (B.Cu)** (`viewer_testboard_via25_kicad10.png`). These match the headless numbers in `docs/testboard_table.md` and the v1.0.2 PCM run.

`viewer_stackup_manual_kicad10.png` (unticking the stackup checkbox, every layer labelled `MANUAL (stackup ignored)`) and `overlay_ex3_kicad10.png` (overlay on `examples/ex3_4layer_pdn`) are from earlier KiCad 10.0.8 sessions, not this v1.1.0 PCM run.

## Not tested
- PCM install on KiCad 9, Windows or macOS; the PCM update or uninstall flow.
- Adding the custom repository with only the Add Repository dialog in this v1.1.0 run (the URL was pre-seeded; see above).
- Selecting pads in pcbnew before launching the plugin (clicking pads in pcbnew opens "Clarify Selection" popups; not scripted).
- The missing-layer stackup warning in the GUI (covered by tests; this board has a complete stackup). The "stackup ignored" labels were captured in an earlier session, as above.
- The IPC API entry, run inside KiCad.
- KiCad's bundled Python or GUI on Windows or macOS (solver tests plus first-run setup run in CI on those OSes, without KiCad).
