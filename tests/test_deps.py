"""First-run dependency provisioning (standard library only; no network unless KCD_NETWORK_TESTS=1)."""
import hashlib
import json
import os
import pathlib
import sys
import zipfile

import pytest

from kicad_current_density import deps


def test_tag_matching_for_this_interpreter():
    me = deps.py_tag()
    assert deps.wheel_ok("six-1.17.0-py2.py3-none-any.whl")
    assert not deps.wheel_ok("foo-1.0-cp27-cp27mu-manylinux1_x86_64.whl")
    assert not deps.wheel_ok("foo-1.0-cp313t-cp313t-win_amd64.whl") or me == "cp313t"
    assert not deps.wheel_ok("foo-1.0.tar.gz")
    plat = {"linux": "manylinux_2_17_x86_64", "win32": "win_amd64", "darwin": "macosx_11_0_arm64"}
    key = "linux" if sys.platform.startswith("linux") else sys.platform
    if key in plat and deps._arch() in ("x86_64", "arm64", "aarch64"):
        tag = plat[key]
        if key == "linux" and deps._arch() == "aarch64":
            tag = "manylinux_2_17_aarch64"
        if key == "darwin" and deps._arch() == "x86_64":
            tag = "macosx_10_9_x86_64"
        assert deps.wheel_ok(f"foo-1.0-{me}-{me}-{tag}.whl")
        assert deps.wheel_ok(f"foo-1.0-cp39-abi3-{tag}.whl") == (sys.version_info >= (3, 9))
    assert not deps.wheel_ok(f"foo-1.0-{me}-{me}-musllinux_1_1_x86_64.whl")


def test_requires_python():
    v = sys.version_info
    assert deps.requires_python_ok(None)
    assert deps.requires_python_ok(f">={v[0]}.{v[1]}")
    assert not deps.requires_python_ok(f">={v[0]}.{v[1] + 1}")
    assert deps.requires_python_ok(f">=3.6, !=3.{v[1] + 5}.*")
    assert not deps.requires_python_ok(f"!={v[0]}.{v[1]}.*")
    assert not deps.requires_python_ok(f"<{v[0]}.{v[1]}")


def _fake_wheel(tmp, name="kcdfake"):
    p = tmp / f"{name}-1.0-py3-none-any.whl"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(f"{name}/__init__.py", "VALUE = 42\n")
        z.writestr(f"{name}-1.0.data/purelib/{name}_extra.py", "X = 1\n")
        z.writestr(f"{name}-1.0.data/scripts/tool", "#!/bin/sh\n")
        z.writestr(f"{name}-1.0.dist-info/METADATA", "Name: x\n")
    data = p.read_bytes()
    return {"name": name, "version": "1.0", "filename": p.name, "url": p.as_uri(),
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def test_install_verifies_and_activates(tmp_path):
    item = _fake_wheel(tmp_path)
    target = tmp_path / "deps" / "cpXY"
    seen = []
    meta = deps.install(str(target), progress=lambda m, f: seen.append(f) or True, items=[item])
    assert (target / "kcdfake" / "__init__.py").exists() and (target / "kcdfake_extra.py").exists()
    assert not (target / "tool").exists()
    assert deps.installed(str(target))["wheels"][0]["sha256"] == item["sha256"] == meta["wheels"][0]["sha256"]
    assert seen[-1] == 1.0
    assert deps.activate(str(target))
    try:
        import kcdfake
        assert kcdfake.VALUE == 42
    finally:
        sys.path.remove(str(target))
        sys.modules.pop("kcdfake", None)


def test_bad_checksum_is_rejected_and_nothing_is_left(tmp_path):
    item = _fake_wheel(tmp_path)
    item["sha256"] = "0" * 64
    target = tmp_path / "deps" / "cpXY"
    with pytest.raises(deps.DepsError, match="SHA-256"):
        deps.install(str(target), items=[item])
    assert not target.exists()
    assert not [p for p in (tmp_path / "deps").iterdir() if p.name.startswith(".")]


def test_cancel(tmp_path):
    item = _fake_wheel(tmp_path)
    with pytest.raises(deps.DepsError, match="cancelled"):
        deps.install(str(tmp_path / "d"), progress=lambda m, f: False, items=[item])


def test_unsafe_paths_are_refused(tmp_path):
    p = tmp_path / "evil-1.0-py3-none-any.whl"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("../escape.py", "x")
    item = {"name": "evil", "version": "1.0", "filename": p.name, "url": p.as_uri(),
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "size": p.stat().st_size}
    with pytest.raises(deps.DepsError, match="unsafe"):
        deps.install(str(tmp_path / "d"), items=[item])
    assert not (tmp_path / "escape.py").exists()


@pytest.mark.skipif(os.environ.get("KCD_NETWORK_TESTS") != "1", reason="set KCD_NETWORK_TESTS=1 (uses PyPI)")
def test_plan_finds_a_wheel_for_every_package():
    items = deps.plan()
    assert [i["name"] for i in items] == deps.PACKAGES
    assert all(deps.wheel_ok(i["filename"]) and len(i["sha256"]) == 64 for i in items)
