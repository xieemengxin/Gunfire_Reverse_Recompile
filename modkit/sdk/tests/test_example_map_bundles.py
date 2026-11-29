"""示例地图的两个 Unity 包（examples/example_stage/maps/room/client）的结构自检：用 UnityPy 打开（没装就跳过）。"""
import json
import os
import collections

import pytest

UnityPy = pytest.importorskip("UnityPy")
HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT = os.path.normpath(os.path.join(HERE, "..", "..", "examples", "example_stage", "maps", "room", "client"))
MAP = os.path.normpath(os.path.join(CLIENT, "..", "map.json"))


def load(name):
    return UnityPy.load(os.path.join(CLIENT, name))


def test_scene_bundle_has_one_scene_and_four_prefab_nodes():
    env = load("scene.bundle")
    objs = list(env.objects)
    kinds = collections.Counter(o.type.name for o in objs)
    assert kinds["MonoScript"] == 1 and kinds["MonoBehaviour"] == 4 and kinds["GameObject"] == 6
    assert "Mesh" not in kinds and "Material" not in kinds                      # 场景包里只有场景
    ab = [o for o in objs if o.type.name == "AssetBundle"][0].read_typetree()
    assert [k for k, _ in ab["m_Container"]] == ["Assets/GFMapGen/8000101/scene/8000101.unity"]
    script = [o for o in objs if o.type.name == "MonoScript"][0].read()
    assert (script.m_ClassName, script.m_Namespace, script.m_AssemblyName) == ("ScenePrefabComponent", "", "Assembly-CSharp.dll")
    got = {}
    for o in objs:
        if o.type.name == "MonoBehaviour":
            tt = o.read_typetree(check_read=False)
            got[tt["PrefabPath"]] = tt["AreaID"]
    assert got == {"Res/ArtMapRootPrefab/8000101/Area1": 1, "Res/ArtMapRootPrefab/8000101/Area99": 99,
                   "Res/MapRootPrefab/8000101/AirWall/AirWall": -1, "Res/SceneEffects/8000101/EffectRoot": -1}
    layers = {o.read().m_Name: o.read().m_Layer for o in objs if o.type.name == "GameObject"}
    assert layers["AirWall"] == 24 and layers["Area1"] == 0


def test_assets_bundle_prefabs_and_colliders_match_map_json():
    env = load("assets.bundle")
    objs = list(env.objects)
    ab = [o for o in objs if o.type.name == "AssetBundle"][0].read_typetree()
    assert sorted(k for k, _ in ab["m_Container"]) == [
        "res/artmaprootprefab/8000101/area1", "res/artmaprootprefab/8000101/area99",
        "res/maprootprefab/8000101/airwall/airwall", "res/sceneeffects/8000101/effectroot"]
    with open(MAP, encoding="utf-8") as f:
        boxes = json.load(f)["boxes"]
    want = sum(1 for b in boxes if b.get("mode", "BLOCK") == "BLOCK")
    assert sum(1 for o in objs if o.type.name == "BoxCollider") == want == 8
    assert "MonoBehaviour" not in {o.type.name for o in objs}                    # 预制体里没有脚本
    gos = {o.path_id: o.read() for o in objs if o.type.name == "GameObject"}
    for o in objs:
        if o.type.name == "BoxCollider":
            assert gos[o.read_typetree(check_read=False)["m_GameObject"]["m_PathID"]].m_Layer == 0
