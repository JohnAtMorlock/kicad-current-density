"""Build the drop-in folder and the PCM package zips into ./packages/ and validate metadata.

  packages/kicad_current_density_plugin/                 drop-in folder (SWIG ActionPlugin + IPC plugin.json)
  packages/kicad-current-density-dropin-<v>.zip          same folder zipped
  packages/kicad-current-density-pcm-<v>.zip             PCM package (runtime swig, KiCad 9.0-10.x)
  packages/kicad-current-density-ipc-pcm-<v>.zip         PCM package (runtime ipc, KiCad 9.0+ incl. 11)
"""
import hashlib, json, os, shutil, sys, zipfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
from kicad_current_density import __version__ as V

REPO = "https://github.com/JohnAtMorlock/kicad-current-density"
OUT = os.path.join(ROOT, "packages")
DROP = os.path.join(OUT, "kicad_current_density_plugin")


def copy_plugin(dst):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(os.path.join(ROOT, "plugin"), dst, ignore=shutil.ignore_patterns("__pycache__", "*.log"))
    shutil.copytree(os.path.join(ROOT, "src", "kicad_current_density"), os.path.join(dst, "kicad_current_density"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(ROOT, "LICENSE"), dst)
    # the full README lives in the repository (its text changes more often than the package); ship a pointer only
    with open(os.path.join(dst, "README.txt"), "w") as f:
        f.write("KiCad Current Density " + V + "\nDC current-density / IR-drop heat maps for KiCad copper.\n"
                "Docs, equations, validation and limits: " + REPO + "\nLicense: MIT (LICENSE)\n")


def zipdir(src, zpath, arc_prefix=""):
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in sorted(files):
                full = os.path.join(base, f)
                z.write(full, os.path.join(arc_prefix, os.path.relpath(full, src)))


DESC_FULL = (
    "Finds where current crowds in your copper. KiCad Current Density reads the board as built - tracks, arcs, "
    "the actual zone fill polygons, pads and vias across all copper layers - rasterises the selected net(s) and "
    "solves a 2.5-D finite-volume resistive network (sheet resistance per layer from the stackup, vias as barrel "
    "resistors). Place current sources and sinks on pads/footprints/vias selected in KiCad or by clicking in the "
    "viewer, then inspect voltage-drop and current-density heat maps per layer, per-via currents, total resistance, "
    "power and hotspots. Exports publication-quality PNGs, CSV grids and reports.\n\n"
    "No manual setup: on first use the plugin fetches numpy, scipy and matplotlib for KiCad's Python from PyPI "
    "(about 77 MB once, SHA-256 checked) into a private per-user folder, unless KiCad already has them.\n\n"
    "DC only; see the README for assumptions and limits. Temperature rise / current capacity must be checked "
    "separately (IPC-2152)."
)


def metadata(runtime, ident, name, kmin, kmax=None, size=None, sha=None, isize=None):
    ver = {"version": V, "status": "testing", "kicad_version": kmin, "runtime": runtime,
           "platforms": ["linux", "windows", "macos"]}
    if kmax:
        ver["kicad_version_max"] = kmax
    return {
        "$schema": "https://go.kicad.org/pcm/schemas/v1",
        "name": name,
        "description": "DC current density and IR drop heat maps for traces, pours and vias (2.5-D solver)",
        "description_full": DESC_FULL,
        "identifier": ident,
        "type": "plugin",
        "author": {"name": "JohnAtMorlock", "contact": {"github": "https://github.com/JohnAtMorlock"}},
        "license": "MIT",
        "resources": {"homepage": REPO, "repository": REPO + ".git"},
        "tags": ["analysis", "current-density", "ir-drop", "power", "pdn", "simulation"],
        "versions": [ver],
    }


def build_pcm(runtime, ident, name, kmin, kmax, zname):
    stage = os.path.join(OUT, "_stage_" + runtime)
    if os.path.exists(stage):
        shutil.rmtree(stage)
    os.makedirs(os.path.join(stage, "resources"))
    copy_plugin(os.path.join(stage, "plugins"))
    if runtime == "swig":
        # keep only the SWIG entry; the IPC entry ships in its own package
        for f in ("plugin.json", "ipc_main.py", "requirements.txt"):
            os.remove(os.path.join(stage, "plugins", f))
    else:
        # IPC package: plugin.json at the top of plugins/, no SWIG registration
        with open(os.path.join(stage, "plugins", "__init__.py"), "w") as f:
            f.write("# IPC package: the SWIG ActionPlugin is disabled here (see ipc_main.py)\n")
    shutil.copy(os.path.join(ROOT, "resources", "icon.png"), os.path.join(stage, "resources", "icon.png"))
    md = metadata(runtime, ident, name, kmin, kmax)
    with open(os.path.join(stage, "metadata.json"), "w") as f:
        json.dump(md, f, indent=2)
    zp = os.path.join(OUT, zname)
    zipdir(stage, zp)
    validate(md)
    # repository entry (with sha/size) for a custom PCM repository
    isize = sum(os.path.getsize(os.path.join(b, f)) for b, _, fs in os.walk(stage) for f in fs)
    sha = hashlib.sha256(open(zp, "rb").read()).hexdigest()
    md_repo = json.loads(json.dumps(md))
    md_repo["versions"][0].update({"download_sha256": sha, "download_size": os.path.getsize(zp), "install_size": isize,
                                   "download_url": "https://example.invalid/" + zname})
    validate(md_repo)
    shutil.rmtree(stage)
    return zp, sha


def validate(md):
    import jsonschema
    schema = json.load(open(os.path.join(ROOT, "packaging", "pcm.v1.schema.json")))
    d = dict(md); d.pop("$schema", None)
    jsonschema.validate(d, schema)


def validate_plugin_json():
    import jsonschema
    schema = json.load(open(os.path.join(ROOT, "packaging", "ipc_plugin.v1.schema.json")))
    d = json.load(open(os.path.join(ROOT, "plugin", "plugin.json"))); d.pop("$schema", None)
    jsonschema.validate(d, schema)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    copy_plugin(DROP)
    zipdir(DROP, os.path.join(OUT, f"kicad-current-density-dropin-{V}.zip"), "kicad_current_density_plugin")
    a = build_pcm("swig", "com.github.johnatmorlock.kicad-current-density", "KiCad Current Density", "9.0", "10.99",
                  f"kicad-current-density-pcm-{V}.zip")
    b = build_pcm("ipc", "com.github.johnatmorlock.kicad-current-density-ipc", "KiCad Current Density (IPC API)", "9.0", None,
                  f"kicad-current-density-ipc-pcm-{V}.zip")
    validate_plugin_json()
    print("built:", a, b)
    print("metadata.json validated against", "packaging/pcm.v1.schema.json; plugin.json against packaging/ipc_plugin.v1.schema.json")
