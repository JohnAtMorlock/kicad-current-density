import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# CI (and anyone testing the first-run setup) can point the tests at a folder filled by
# `python -m kicad_current_density.deps --install DIR`, so numpy/scipy/matplotlib come from there.
if os.environ.get("KCD_DEPS_DIR"):
    from kicad_current_density import deps as _deps
    if not _deps.activate(os.environ["KCD_DEPS_DIR"]):
        raise RuntimeError("KCD_DEPS_DIR is set but holds no complete install")
