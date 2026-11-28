"""依赖真实游戏文件的可选集成测试；网络盘不可用或索引未建立时 skip。"""
import json
import os

import pytest

from gfassets import bundle, export_weapon, index, paths

BUNDLES = paths.DEFAULT_BUNDLES
pytestmark = pytest.mark.skipif(not os.path.isdir(BUNDLES), reason="游戏资源包目录不可用")


def test_real_prefix_and_container():
    p = os.path.join(BUNDLES, "data2")
    with open(p, "rb") as f:
        bundle.check_prefix(f.read(64))
    cont = bundle.read_container(p)
    assert cont and all(isinstance(c, str) for c in cont)
    info = bundle.read_bundle_info(p)
    assert info["mode"] in ("partial", "full")


@pytest.mark.skipif(not os.path.exists(paths.INDEX_PATH), reason="尚未建立索引")
def test_real_export_weapon_1002(tmp_path):
    idx = index.Index.load()
    assert idx.bundle_for("Res/Characters/Weapons/1002/1002") is not None
    ex = export_weapon.Exporter("1002", str(tmp_path / "m"), idx, paths.CACHE_DIR)
    man = ex.run()
    out = tmp_path / "m"
    assert (out / "icon.png").exists()
    names = {p["name"] for p in man["prefabs"]}
    assert {"1002", "1002_Drop", "1002_Drop_Show"} <= names
    assert man["problems"] == []
    anims = json.load(open(out / "reference" / "animations.json"))["clips"]
    fire = [c for c in anims if c["name"] == "(1002_Fire)--1002_Fire"][0]
    assert fire["bindings"] == 240 and not fire["unresolved_paths"] and "1102_Bone007" in fire["paths"]
    assert (out / "reference" / fire["file"]).exists()
    assert json.load(open(out / "reference" / "materials.json"))["materials"]
    model = json.load(open(out / "model.json"))
    assert model["format"] == 1 and model["motion"] == 1002 and model["icon"] == "icon.png"
    assert "_MainTex" in model["materials"]["1002"]["textures"]
