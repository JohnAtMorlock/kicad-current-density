"""First-run provisioning of numpy, scipy and matplotlib for KiCad's own Python (standard library only).

KiCad's bundled Python does not ship scipy or matplotlib on any OS, and numpy is missing on macOS and in the Linux
AppImage. The Plugin and Content Manager cannot install Python packages for a SWIG plugin, and IPC plugins (which do
get a managed venv) only run after the user enables the API server, which is off by default. So the plugin provisions
its own dependencies on first use, with no user action:

* the newest release of each package that has a wheel for *this* interpreter and platform is picked from PyPI's
  JSON API (https, certificate-verified);
* each wheel is checked against the SHA-256 published by PyPI before it is unpacked;
* everything goes into a private per-user folder (one per Python version and platform), never into KiCad's install,
  and is put first on ``sys.path`` only for this plugin's process.

Nothing here imports numpy/scipy/matplotlib or wx, so it can be tested on its own (``python -m
kicad_current_density.deps --install DIR``).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shutil
import ssl
import sys
import tempfile
import time
import urllib.request
import zipfile
from typing import Callable, Dict, List, Optional, Tuple

# matplotlib's runtime dependencies are listed explicitly (no resolver needed). Order: install order.
PACKAGES = ["numpy", "scipy", "packaging", "pyparsing", "cycler", "six", "python-dateutil", "kiwisolver",
            "contourpy", "fonttools", "pillow", "matplotlib"]
IMPORTS = ("numpy", "scipy", "matplotlib")
SCHEMA = 1
PYPI = "https://pypi.org/pypi/{name}/json"
USER_AGENT = "kicad-current-density-deps/1"

_CA_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem",
             "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem", "/etc/ssl/cert.pem", "/usr/local/etc/openssl/cert.pem",
             "/opt/homebrew/etc/openssl@3/cert.pem")


class DepsError(Exception):
    pass


# ---------------------------------------------------------------- where
def py_tag() -> str:
    return f"cp{sys.version_info[0]}{sys.version_info[1]}"


def platform_key() -> str:
    return f"{sys.platform}-{platform.machine().lower() or 'unknown'}"


def cache_root() -> str:
    env = os.environ.get("KCD_DEPS_DIR")
    if env:
        return env
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "kicad-current-density", "python-deps")


def deps_dir() -> str:
    return os.path.join(cache_root(), f"{py_tag()}-{platform_key()}")


def _marker(d: str) -> str:
    return os.path.join(d, "kcd-deps.json")


def installed(d: Optional[str] = None) -> Optional[dict]:
    d = d or deps_dir()
    try:
        with open(_marker(d)) as f:
            m = json.load(f)
        return m if m.get("schema") == SCHEMA else None
    except (OSError, ValueError):
        return None


def activate(d: Optional[str] = None) -> bool:
    """Put the private folder first on sys.path if it holds a complete install."""
    d = d or deps_dir()
    if not installed(d):
        return False
    if d in sys.path:
        sys.path.remove(d)
    sys.path.insert(0, d)
    return True


def missing() -> List[str]:
    """Packages that cannot be found. Uses find_spec so nothing is imported (a numpy imported from KiCad's own folder
    could not be swapped for the private one later in the same process)."""
    import importlib.util
    out = []
    for m in IMPORTS:
        try:
            if importlib.util.find_spec(m) is None:
                out.append(m)
        except (ImportError, ValueError):
            out.append(m)
    return out


def import_check() -> List[str]:
    """Really import the packages (after activate); returns those that fail."""
    bad = []
    for m in ("numpy", "scipy.sparse.linalg", "matplotlib"):
        try:
            __import__(m)
        except Exception:
            bad.append(m)
    return bad


# ---------------------------------------------------------------- wheel selection
def _glibc() -> Tuple[int, int]:
    try:
        v = os.confstr("CS_GNU_LIBC_VERSION").split()[1]
    except (AttributeError, ValueError, OSError, IndexError):
        v = platform.libc_ver()[1] or "0.0"
    p = v.split(".")
    return int(p[0]), int(p[1]) if len(p) > 1 else 0


def _macos() -> Tuple[int, int]:
    v = platform.mac_ver()[0] or "10.9"
    p = [int(x) for x in v.split(".")[:2]] + [0]
    return p[0], p[1]


def _arch() -> str:
    m = platform.machine().lower()
    return {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64" if sys.platform.startswith("linux") else "arm64"}.get(m, m)


def platform_ok(tag: str) -> bool:
    if tag == "any":
        return True
    arch = _arch()
    if sys.platform.startswith("linux"):
        m = re.match(r"manylinux_(\d+)_(\d+)_(\w+)$", tag)
        legacy = {"manylinux1": (2, 5), "manylinux2010": (2, 12), "manylinux2014": (2, 17)}
        if m:
            need, a = (int(m.group(1)), int(m.group(2))), m.group(3)
        else:
            m = re.match(r"(manylinux1|manylinux2010|manylinux2014)_(\w+)$", tag)
            if not m:
                return False
            need, a = legacy[m.group(1)], m.group(2)
        return a == arch and _glibc() >= need
    if sys.platform.startswith("win"):
        want = {"x86_64": "win_amd64", "arm64": "win_arm64", "aarch64": "win_arm64"}.get(arch, "win32")
        if sys.maxsize <= 2 ** 32:
            want = "win32"
        return tag == want
    if sys.platform == "darwin":
        m = re.match(r"macosx_(\d+)_(\d+)_(\w+)$", tag)
        if not m:
            return False
        need, a = (int(m.group(1)), int(m.group(2))), m.group(3)
        mine = "arm64" if arch in ("arm64", "aarch64") else "x86_64"
        return (a == mine or a == "universal2") and _macos() >= need
    return False


def wheel_ok(filename: str) -> bool:
    """True if the wheel's python/abi/platform tags suit this interpreter."""
    if not filename.endswith(".whl"):
        return False
    parts = filename[:-4].split("-")
    if len(parts) < 5:
        return False
    pys, abis, plats = parts[-3].split("."), parts[-2].split("."), parts[-1].split(".")
    me = py_tag()
    minor = sys.version_info[1]
    py_ok = False
    for p in pys:
        if p == me or p in ("py3", "py2.py3"):
            py_ok = True
        m = re.match(r"cp3(\d+)$", p)
        if m and "abi3" in abis and int(m.group(1)) <= minor:
            py_ok = True
    if not py_ok:
        return False
    if not any(a in (me, "abi3", "none") for a in abis):
        return False
    return any(platform_ok(t) for t in plats)


def _version_key(v: str):
    out = []
    for p in re.split(r"[.+-]", v):
        out.append((0, int(p), "") if p.isdigit() else (1, 0, p))
    return out


def requires_python_ok(spec: Optional[str]) -> bool:
    if not spec:
        return True
    me = sys.version_info[:3]
    for clause in spec.split(","):
        clause = clause.strip()
        m = re.match(r"(>=|<=|==|!=|>|<|~=)\s*([0-9.*]+)$", clause)
        if not m:
            continue
        op, ver = m.groups()
        if "*" in ver:
            pre = tuple(int(x) for x in ver.replace(".*", "").split("."))
            hit = me[:len(pre)] == pre
            if (op == "==" and not hit) or (op == "!=" and hit):
                return False
            continue
        v = tuple(int(x) for x in ver.split("."))
        v = v + (0,) * (3 - len(v))
        if op == "~=":
            op = ">="
        ok = {">=": me >= v, "<=": me <= v, ">": me > v, "<": me < v, "==": me == v, "!=": me != v}[op]
        if not ok:
            return False
    return True


def _is_prerelease(v: str) -> bool:
    return bool(re.search(r"(a|b|rc|dev)\d*", v))


# ---------------------------------------------------------------- network
def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    paths = ssl.get_default_verify_paths()
    have = (paths.cafile and os.path.exists(paths.cafile)) or (paths.capath and os.path.isdir(paths.capath)
                                                               and os.listdir(paths.capath))
    if not have or sys.platform.startswith("linux") or sys.platform == "darwin":
        for f in _CA_FILES:
            if os.path.exists(f):
                try:
                    ctx.load_verify_locations(cafile=f)
                except ssl.SSLError:
                    pass
    return ctx


def _open(url: str, timeout: float = 60.0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())


def _get_json(url: str) -> dict:
    with _open(url) as r:
        return json.loads(r.read().decode("utf-8"))


def pick(name: str) -> dict:
    """Newest non-prerelease file of `name` that installs on this interpreter."""
    d = _get_json(PYPI.format(name=name))
    for ver in sorted(d.get("releases", {}), key=_version_key, reverse=True):
        if _is_prerelease(ver):
            continue
        files = [f for f in d["releases"][ver] if not f.get("yanked") and f.get("packagetype") == "bdist_wheel"
                 and wheel_ok(f["filename"]) and requires_python_ok(f.get("requires_python"))]
        if files:
            # prefer a specific wheel (cpXY, platform) over abi3 and pure ones
            files.sort(key=lambda f: (py_tag() not in f["filename"], "none-any" in f["filename"]))
            f = files[0]
            return {"name": name, "version": ver, "filename": f["filename"], "url": f["url"],
                    "sha256": f["digests"]["sha256"], "size": int(f.get("size") or 0)}
    raise DepsError(f"no wheel of {name} for Python {sys.version.split()[0]} on {platform_key()}")


def plan(names=PACKAGES) -> List[dict]:
    return [pick(n) for n in names]


def _download(item: dict, dest: str, progress: Callable[[int], None]) -> str:
    path = os.path.join(dest, item["filename"])
    h = hashlib.sha256()
    with _open(item["url"], timeout=120.0) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            progress(len(chunk))
    if h.hexdigest() != item["sha256"]:
        raise DepsError(f"SHA-256 mismatch for {item['filename']}; download rejected")
    return path


def _unpack(wheel: str, target: str):
    with zipfile.ZipFile(wheel) as z:
        for n in z.namelist():
            p = n.split("/")
            if p[0].endswith(".data") and len(p) > 2:
                if p[1] not in ("purelib", "platlib"):
                    continue
                rel = "/".join(p[2:])
            else:
                rel = n
            if not rel or rel.endswith("/"):
                continue
            out = os.path.normpath(os.path.join(target, rel))
            if not out.startswith(os.path.normpath(target) + os.sep):
                raise DepsError(f"unsafe path in {os.path.basename(wheel)}: {n}")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(n) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            mode = (z.getinfo(n).external_attr >> 16) & 0o777
            if mode:
                os.chmod(out, mode | 0o600)


def install(d: Optional[str] = None, progress: Optional[Callable[[str, float], bool]] = None,
            items: Optional[List[dict]] = None) -> dict:
    """Download, verify and unpack the wheels into `d` (atomic: staged next to it, then renamed).

    progress(message, fraction 0..1) may return False to cancel.
    """
    d = d or deps_dir()
    cb = progress or (lambda msg, frac: True)
    if cb("Looking up packages on PyPI…", 0.0) is False:
        raise DepsError("cancelled")
    items = items or plan()
    total = sum(i["size"] for i in items) or 1
    done = [0]
    root = os.path.dirname(d)
    os.makedirs(root, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".stage-", dir=root)
    dl = tempfile.mkdtemp(prefix=".dl-", dir=root)
    try:
        for it in items:
            label = f"Downloading {it['name']} {it['version']} ({it['size'] / 1e6:.1f} MB)…"

            def tick(n, label=label):
                done[0] += n
                if cb(label, min(done[0] / total, 0.999) * 0.9) is False:
                    raise DepsError("cancelled")
            whl = _download(it, dl, tick)
            cb(f"Unpacking {it['name']}…", min(done[0] / total, 0.999) * 0.9)
            _unpack(whl, stage)
            os.remove(whl)
        meta = {"schema": SCHEMA, "python": sys.version.split()[0], "platform": platform_key(),
                "installed": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "wheels": [{k: i[k] for k in ("name", "version", "filename", "sha256", "size")} for i in items]}
        with open(_marker(stage), "w") as f:
            json.dump(meta, f, indent=1)
        if os.path.isdir(d):
            old = d + f".old-{int(time.time())}"
            os.rename(d, old)
            shutil.rmtree(old, ignore_errors=True)
        os.rename(stage, d)
        cb("Done", 1.0)
        return meta
    finally:
        shutil.rmtree(dl, ignore_errors=True)
        if os.path.isdir(stage):
            shutil.rmtree(stage, ignore_errors=True)


def ensure(progress=None) -> bool:
    """Make numpy/scipy/matplotlib importable: use what is there, else the private folder, else install it."""
    if not missing():
        return True
    if activate() and not missing():
        return True
    install(progress=progress)
    activate()
    return not missing() and not import_check()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="print the wheels that would be installed")
    ap.add_argument("--install", metavar="DIR", help="install into DIR (default: the per-user folder)", nargs="?",
                    const="")
    a = ap.parse_args()
    if a.plan:
        for i in plan():
            print(f"{i['name']:<16} {i['version']:<10} {i['size'] / 1e6:7.1f} MB  {i['filename']}")
    if a.install is not None:
        target = a.install or deps_dir()
        m = install(target, progress=lambda msg, f: print(f"{f * 100:5.1f}%  {msg}") or True)
        print("installed", len(m["wheels"]), "wheels into", target)
