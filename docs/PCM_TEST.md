# PCM install test (KiCad 10.0.8)

**Result: worked.** Official KiCad 10.0.8 Linux AppImage, a fresh private HOME, and a private Xvfb display, 5 December 2026 (America/Denver). After adding the custom repository, installing **v1.0.2**, and restarting the PCB editor, the plugin appeared under *Tools → External Plugins* and solved the VIA25 case on the reference test board.

KiCad 9 was not run through the PCM path (only the drop-in install was tested in 9.0.2 earlier). Windows and macOS are untested. The PCM *update* flow from an older identifier or version was not tested.

## Setup
- Repository URL: `https://raw.githubusercontent.com/JohnAtMorlock/kicad-current-density/main/pcm/repository.json`
- Package source: GitHub release v1.0.2 asset `kicad-current-density-pcm-1.0.2.zip` (65,373 bytes, sha256 `687caa156c5f6888b6008766eb29f365046be615db446a95f6ef36d6912dc57e`)
- Identifier: `com.github.johnatmorlock.kicad-current-density` (installed under `~/.local/share/kicad/10.0/3rdparty/plugins/com_github_johnatmorlock_kicad-current-density/`, with `__version__ = "1.0.2"`)
- Fresh HOME: no plugin and no `3rdparty` directory beforehand. KiCad config and the AppImage Python 3.11 third-party packages already present in that HOME were copied in; this test did not install those packages as a PCM step.
- First-run wizard cancelled (defaults).

## Steps and screenshots (`docs/screenshots/`)
1. *Plugin and Content Manager → Manage…*: add the repository URL above. The repository appears in the drop-down as **KiCad Current Density**.
2. Select that repository: the package is listed with identifier `com.github.johnatmorlock.kicad-current-density`.
3. *Install*, then *Apply Pending Changes*: "Downloaded 66/66 kB … Installing package 'KiCad Current Density' … All operations completed successfully." (`pcm_apply_changes_kicad10.png`)
4. PCM shows the package installed, with an *Uninstall* button (`pcm_install_completed_kicad10.png`).
5. Restart pcbnew on `examples/kcd_test_board`. *Tools → External Plugins → Current Density / IR Drop* is present (`plugin_menu_kicad10.png`).
6. The plugin window opens at v1.0.2. With "Use board stackup thickness when present" ticked, the copper list reads F.Cu 35 µm (1.00 oz) stackup, In1.Cu 17.5 µm (0.50 oz) stackup, In2.Cu 17.5 µm (0.50 oz) stackup, B.Cu 35 µm (1.00 oz) stackup, and via plating 25.0 µm (assumed) (`viewer_stackup_sources_kicad10.png`). Unticking the checkbox relabels every layer `MANUAL (stackup ignored)` (`viewer_stackup_manual_kicad10.png`).
7. Net VIA25 ticked, source and sink placed on the two end pads in the plugin's own viewer (4 A, totals balanced). Solved in 1.2 s at 0.05 mm (direct): **ΔV 30.29 mV, R 7.571 mΩ, 121.1 mW, peak |J| 31.45 A/mm² (B.Cu)** (`viewer_testboard_via25_kicad10.png`). These match the headless numbers in `docs/testboard_table.md`.

`overlay_ex3_kicad10.png` is a KiCad 10.0.8 overlay capture on `examples/ex3_4layer_pdn` from an earlier drop-in session (isolines and |J| outlines). It is not from this PCM install run.

## Not tested
- PCM install on KiCad 9, Windows or macOS; the PCM update or uninstall flow.
- Selecting pads in pcbnew before launching the plugin (clicking pads in pcbnew opens "Clarify Selection" popups; not scripted).
- The missing-layer stackup warning in the GUI (covered by tests; this board has a complete stackup). The "stackup ignored" labels were captured as above.
- The IPC API entry, run inside KiCad.
