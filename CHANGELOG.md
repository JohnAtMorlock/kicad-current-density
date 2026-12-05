# Changelog

## 1.0.1 (2026-12-05)
- **Package identifier changed:** `com.weeklyjohn.kicad-current-density` → `com.github.johnatmorlock.kicad-current-density`
  (IPC package: `…-ipc`). KiCad treats this as a different package, so if you installed 1.0.0 from the PCM, uninstall it
  first and install 1.0.1 from the repository (the repository now lists only the new identifier). A 1.0.0 drop-in install
  is unaffected: replace the folder.
- Package author, repository maintainer and LICENSE copyright are now `JohnAtMorlock`; repository name is "KiCad Current Density".
- README rewritten for users (install, required Python packages, usage, model, validation, limits, IPC-2152 note).
- Repository cleanup: removed non-user documents and scratch scripts, added CONTRIBUTING and issue templates.
- Added the reference test board and `ex4_battery_power_path` example, with hand-calculation comparison and tests
  (these were in the 1.0.0 repository as well).
- Version bumped to 1.0.1; no solver changes.

## 1.0.0 (2026-12-05)
- First release: SWIG plugin (KiCad 9.0 – 10.x), IPC entry (built, not run in KiCad), PCM repository files, examples, tests.
