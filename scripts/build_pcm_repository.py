"""Write the custom KiCad PCM repository files into ./pcm/ and validate them against the official PCM schema.

  pcm/packages.json    package metadata + versions with download_url (GitHub release asset), sha256, sizes
  pcm/repository.json  repository descriptor pointing at packages.json (raw.githubusercontent URL, sha256, timestamp)

Add this URL in KiCad's Plugin and Content Manager:
  https://raw.githubusercontent.com/JohnAtMorlock/kicad-current-density/main/pcm/repository.json
Run scripts/build_packages.py first (the zip's sha256 is computed from packages/).
"""
import datetime, hashlib, json, os, sys, zipfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
from kicad_current_density import __version__ as V

OWNER, REPO_NAME, TAG = "JohnAtMorlock", "kicad-current-density", "v" + V
RAW = f"https://raw.githubusercontent.com/{OWNER}/{REPO_NAME}/main/pcm"
ZIP = f"kicad-current-density-pcm-{V}.zip"
ASSET_URL = f"https://github.com/{OWNER}/{REPO_NAME}/releases/download/{TAG}/{ZIP}"


def main():
    import jsonschema
    schema = json.load(open(os.path.join(ROOT, "packaging", "pcm.v1.schema.json")))
    zp = os.path.join(ROOT, "packages", ZIP)
    data = open(zp, "rb").read()
    z = zipfile.ZipFile(zp)
    md = json.loads(z.read("metadata.json"))
    install_size = sum(i.file_size for i in z.infolist() if not i.is_dir() and i.filename != "metadata.json")
    ver = md["versions"][0]
    ver.update({"download_url": ASSET_URL, "download_sha256": hashlib.sha256(data).hexdigest(),
                "download_size": len(data), "install_size": install_size})
    out = os.path.join(ROOT, "pcm"); os.makedirs(out, exist_ok=True)
    pk = {"packages": [md]}
    pk_bytes = (json.dumps(pk, indent=2) + "\n").encode()
    open(os.path.join(out, "packages.json"), "wb").write(pk_bytes)
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    repo = {
        "$schema": "https://gitlab.com/kicad/code/kicad/-/raw/master/kicad/pcm/schemas/pcm.v1.schema.json#/definitions/Repository",
        "name": "KiCad Current Density (John-Mark Phillips)",
        "maintainer": {"name": "John-Mark Phillips", "contact": {"web": f"https://github.com/{OWNER}/{REPO_NAME}"}},
        "packages": {"url": f"{RAW}/packages.json", "sha256": hashlib.sha256(pk_bytes).hexdigest(),
                     "update_timestamp": int(now.timestamp()), "update_time_utc": now.strftime("%Y-%m-%d %H:%M:%S")},
    }
    open(os.path.join(out, "repository.json"), "w").write(json.dumps(repo, indent=2) + "\n")
    # validate against the official schema (Repository / PackageArray definitions of pcm.v1.schema.json)
    base = schema["$id"]
    for doc, ref in ((repo, "#/definitions/Repository"), (pk, "#/definitions/PackageArray")):
        d = {k: v for k, v in doc.items() if k != "$schema"}
        jsonschema.validate(d, {"$ref": ref, "definitions": schema["definitions"]})
    print("wrote pcm/packages.json + pcm/repository.json; validated against packaging/pcm.v1.schema.json")
    print("zip", ZIP, len(data), "bytes sha256", ver["download_sha256"], "install_size", install_size)
    print("repository URL:", f"{RAW}/repository.json")
    print("asset URL:", ASSET_URL)


if __name__ == "__main__":
    main()
