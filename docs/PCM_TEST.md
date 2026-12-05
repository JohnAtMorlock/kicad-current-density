# PCM install test

**Result: worked in KiCad 10.0.8** (official AppImage, Linux, private HOME, private Xvfb display, Dec 5 2026).
KiCad 9 was **not** run through the PCM path (only the drop-in install was tested in 9.0.2 earlier). Windows and macOS are untested.

## Setup
- Fresh HOME with no plugin installed (`~/.local/share/kicad/10.0/3rdparty` did not exist). Only KiCad's config and the
  Python dependencies (numpy, scipy, matplotlib, Pillow, wxPython wheels for the AppImage's Python 3.11) were copied
  in, because the AppImage does not ship numpy/scipy/matplotlib. PCM does not install those dependencies for a SWIG plugin.
- Repository URL entered: `https://raw.githubusercontent.com/JohnAtMorlock/kicad-current-density/main/pcm/repository.json`
- Package source: GitHub release v1.0.0 asset `kicad-current-density-pcm-1.0.0.zip`
  (62,811 bytes, sha256 `52c1eb0b6de209541e89c360bafb66fcfe06a22615abab8671cf12f5a83a17a9`, same as `pcm/packages.json`).
- Before the GUI test: raw `repository.json` and `packages.json` returned HTTP 200, the `packages.json` sha256 matched
  `repository.json`, the asset URL resolved (HTTP 200 after redirect) and its sha256 matched `packages.json`.

## Steps and screenshots (real KiCad 10.0.8 captures, 1920×1200, `docs/screenshots/`)
1. `pcm_k10_01_project_manager.png`: KiCad project manager (first-run wizard cancelled, defaults).
2. `pcm_k10_02_pcm_open.png`: Plugin and Content Manager, official repository (156 packages).
3. `pcm_k10_03_manage_repositories.png`: *Manage…*
4. `pcm_k10_04_add_repository_url.png`: URL typed in the *Add Repository* dialog.
5. `pcm_k10_05_repository_added_dialog.png`, `pcm_k10_06_repository_in_dropdown.png`: the repository appears in the dropdown as "KiCad Current Density (John-Mark Phillips)", its name read from `repository.json`.
6. `pcm_k10_07_package_listed.png`: the package, with the description and identifier `com.weeklyjohn.kicad-current-density`.
7. `pcm_k10_08_install_pending.png`, `pcm_k10_09_install_completed.png`: *Install* then *Apply Pending Changes*: "Downloaded 63/63 kB … Installing package 'KiCad Current Density' … All operations completed successfully."
8. `pcm_k10_10_installed_tab.png`: Installed (1).
9. Installed files: `3rdparty/plugins/com_weeklyjohn_kicad-current-density/` (`__init__.py`, `kicad_current_density/`, icons, LICENSE, README.txt).
10. KiCad restarted (processes killed, pcbnew started on `examples/kcd_test_board`): `pcm_k10_11_restart_tools_menu_plugin_from_pcm.png` shows *Tools → External Plugins → Current Density / IR Drop*.
11. `pcm_k10_12_plugin_viewer_from_pcm_install.png`: the plugin window opens on the board's nets.
12. `pcm_k10_13_viewer_testboard_VIA25_solved_from_pcm_install.png`: net VIA25 ticked, source and sink placed by clicking the two pads in the plugin's own viewer (no KiCad selection used), 4 A, solved in 1.2 s: **ΔV 30.29 mV, R 7.571 mΩ, 121.1 mW, peak 31.45 A/mm² (B.Cu)**. This equals the headless numbers in `docs/testboard_table.md`.

## Not tested
- PCM install on KiCad 9, Windows or macOS; PCM *update* flow; uninstalling.
- The IPC package (not in the repository, only a release asset).
- Selecting pads in KiCad before launching the plugin (clicking pads in pcbnew opens "Clarify Selection" popups; not scripted).
- The Python dependencies must be present in the KiCad Python; PCM does not provide them.
