import json
import pytest

from gfassets import bundle, index, paths


# ---- 前缀
def _fake(prefix_ok=True, body=b"UnityFS\0rest"):
    pre = bytearray(50)
    if prefix_ok:
        pre[:9] = bundle.PREFIX_MAGIC
    return bytes(pre) + body


def test_prefix_ok_and_strip():
    data = _fake()
    assert bundle.strip_prefix(data) == b"UnityFS\0rest"


def test_prefix_bad_magic():
    with pytest.raises(bundle.BundleFormatError, match="魔数"):
        bundle.strip_prefix(_fake(prefix_ok=False))


def test_prefix_missing_unityfs():
    with pytest.raises(bundle.BundleFormatError, match="UnityFS"):
        bundle.strip_prefix(_fake(body=b"NotUnity!!"))


def test_prefix_too_short():
    with pytest.raises(bundle.BundleFormatError, match="过短"):
        bundle.strip_prefix(b"abc")


def test_container_object_parse():
    t = {"m_AssetBundleName": "data9", "m_Container": [("assets/a/b.prefab", {})], "m_Dependencies": ["data1"]}
    assert bundle.parse_container_object(t) == {"ab_name": "data9", "container": ["assets/a/b.prefab"], "deps": ["data1"]}


# ---- 路径
@pytest.mark.parametrize("raw,want", [
    ("assets/Res/Characters/Weapons/1002/1002.prefab", "res/characters/weapons/1002/1002"),
    ("Res\\Characters\\Weapons\\1002\\1002_Drop", "res/characters/weapons/1002/1002_drop"),
    ("assets/res/atlas/weaponicon/weaponicon.png", "res/atlas/weaponicon/weaponicon"),
    ("assetbundlemanifest", "assetbundlemanifest"),
])
def test_normalize(raw, want):
    assert paths.normalize_path(raw) == want


def test_dir_key():
    assert paths.dir_key("Res/Characters/Weapons/1002/1002_Drop") == "res/characters/weapons/1002"


# ---- 索引
def test_needs_read():
    rec = {"size": 10, "mtime_ns": 5}
    assert index.needs_read(None, 10, 5, None)
    assert not index.needs_read(rec, 10, 5, None)
    assert index.needs_read(rec, 11, 5, None)
    assert index.needs_read(rec, 10, 6, None)
    assert index.needs_read({**rec, "error": "x"}, 10, 5, None)
    stub = {**rec, "skipped": True, "only": "weapons"}
    assert not index.needs_read(stub, 10, 5, "weapons")
    assert index.needs_read(stub, 10, 5, None)


def test_build_maps_and_collisions():
    b = {
        "data1": {"container": ["assets/res/x/a.prefab", "assets/res/x/a.mat"]},
        "data2": {"container": ["assets/res/x/a.png", "assets/res/y/b.png"]},
        "data3": {"skipped": True},
    }
    m = index.build_maps(b)
    assert m["path_to_bundle"]["res/x/a"] == "data1"
    assert m["collisions"] == {"res/x/a": ["data1", "data2"]}
    assert m["dir_to_bundles"]["res/x"] == ["data1", "data2"]


def _mkdir(tmp_path, names):
    d = tmp_path / "b"
    d.mkdir()
    for n, content in names.items():
        (d / n).write_bytes(content)
    return str(d)


def test_scan_incremental(tmp_path):
    d = _mkdir(tmp_path, {"data1": b"a", "data2": b"bb"})
    calls = []

    def reader(p):
        calls.append(p)
        n = p[-5:]
        return {"ab_name": n, "container": ["assets/res/w/%s.prefab" % n], "deps": [], "cabs": ["CAB-" + n], "mode": "partial"}

    ip = str(tmp_path / "index.json")
    st = index.scan(d, ip, reader=reader, workers=2, log=lambda *a: None)
    assert st["read"] == 2 and len(calls) == 2
    st = index.scan(d, ip, reader=reader, workers=2, log=lambda *a: None)
    assert st["read"] == 0 and len(calls) == 2  # 全部沿用
    (tmp_path / "b" / "data2").write_bytes(b"changed!")
    st = index.scan(d, ip, reader=reader, workers=2, log=lambda *a: None)
    assert st["read"] == 1 and len(calls) == 3
    ix = index.Index.load(ip)
    assert ix.bundle_for("Res/W/data1") == "data1"
    assert ix.bundle_of_cab("CAB-data2") == "data2"


def test_scan_only_and_error(tmp_path):
    d = _mkdir(tmp_path, {"data1": b"a", "data2": b"b"})

    def reader(p):
        if p.endswith("data2"):
            raise ValueError("boom")
        return {"ab_name": "", "container": ["assets/res/w/1.prefab"], "deps": [], "cabs": []}

    ip = str(tmp_path / "i.json")
    st = index.scan(d, ip, only="nomatch", reader=reader, workers=1, log=lambda *a: None)
    doc = json.load(open(ip))
    assert doc["bundles"]["data1"]["skipped"] and doc["bundles"]["data2"]["error"]
    assert doc["path_to_bundle"] == {}
    st = index.scan(d, ip, only="res/w", reader=reader, workers=1, log=lambda *a: None)
    doc = json.load(open(ip))
    assert doc["path_to_bundle"] == {"res/w/1": "data1"}


def test_deps_transitive():
    ix = index.Index({"bundles_dir": "", "path_to_bundle": {}, "dir_to_bundles": {}, "bundles": {
        "a": {"deps": ["b"]}, "b": {"deps": ["c"]}, "c": {"deps": []}}})
    assert ix.deps_of("a") == ["b", "c"]
    assert ix.deps_of("a", transitive=False) == ["b"]
