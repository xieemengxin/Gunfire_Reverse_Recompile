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
        desc = json.load(f)
    boxes, meshes = desc["boxes"], desc.get("meshes", [])
    want = sum(1 for b in boxes if b.get("mode", "BLOCK") == "BLOCK")
    assert sum(1 for o in objs if o.type.name == "BoxCollider") == want == 8
    assert sum(1 for o in objs if o.type.name == "MeshCollider") == sum(1 for m in meshes if m.get("mode", "BLOCK") == "BLOCK") == 1
    assert "MonoBehaviour" not in {o.type.name for o in objs}                    # 预制体里没有脚本
    gos = {o.path_id: o.read() for o in objs if o.type.name == "GameObject"}
    for o in objs:
        if o.type.name == "BoxCollider":
            assert gos[o.read_typetree(check_read=False)["m_GameObject"]["m_PathID"]].m_Layer == 0


def _typetrees(env, kind):
    return [o.read_typetree(check_read=False) for o in env.objects if o.type.name == kind]


def test_scene_lighting_and_gi_settings_match_the_originals():
    """光照与渲染设置对齐原版 1230111（实时 GI / 烘焙 GI 的运行时部分关掉）。"""
    env = load("scene.bundle")
    (lm,) = _typetrees(env, "LightmapSettings")
    assert lm["m_GISettings"]["m_EnableRealtimeLightmaps"] is False and lm["m_GISettings"]["m_EnableBakedLightmaps"] is False
    assert lm["m_Lightmaps"] == [] and lm["m_LightProbes"]["m_PathID"] == 0
    assert _typetrees(env, "OcclusionCullingSettings") == []                   # 没有占用剔除数据（原版带烘焙的，这里不需要）
    (rs,) = _typetrees(env, "RenderSettings")
    assert rs["m_AmbientMode"] == 1 and abs(rs["m_AmbientIntensity"] - 4.26) < 1e-4                  # 三色环境光，数值同原版
    assert rs["m_DefaultReflectionMode"] == 1 and rs["m_DefaultReflectionResolution"] == 256          # Custom（不挂 cubemap），同原版
    assert rs["m_Fog"] is True and rs["m_FogMode"] == 1 and rs["m_LinearFogStart"] == 20.0 and rs["m_LinearFogEnd"] == 150.0
    (light,) = _typetrees(env, "Light")                                         # 只有一盏灯：方向光，阴影设置同原版 RealtimeLights
    sh = light["m_Shadows"]
    assert light["m_Type"] == 1 and light["m_Lightmapping"] == 4 and light["m_CullingMask"]["m_Bits"] == 4294967295
    assert (sh["m_Type"], sh["m_Resolution"], sh["m_Strength"]) == (1, 2, 0.5)
    assert abs(sh["m_Bias"] - 0.13) < 1e-6 and sh["m_NormalBias"] == 0.0 and abs(sh["m_NearPlane"] - 0.1) < 1e-6


def test_prefab_renderers_match_the_originals():
    env = load("assets.bundle")
    mrs = _typetrees(env, "MeshRenderer")
    assert len(mrs) == 9                                                        # 8 个盒子 + 1 个网格
    for mr in mrs:
        assert mr["m_CastShadows"] == 1 and mr["m_ReceiveShadows"] == 1
        assert mr["m_LightProbeUsage"] == 0                                    # 原版 1330 个里 1253 个是 Off
        assert mr["m_ReflectionProbeUsage"] == 1 and mr["m_LightmapIndex"] == 65535 and mr["m_StaticBatchInfo"]["subMeshCount"] == 0
    for mat in _typetrees(env, "Material"):
        assert mat["m_ShaderKeywords"] == "" and not mat.get("m_EnableInstancingVariants")


def test_mesh_collider_geometry_matches_the_obj_file():
    """场景工具读 OBJ 的约定（X 取反、绕序反向）与 Python 侧一致：包里网格的包围盒 = gfmaps.meshio 读出的包围盒。"""
    import sys
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "maps")))
    from gfmaps import meshio
    v, t = meshio.load_obj(os.path.join(os.path.dirname(MAP), "meshes", "ramp_platform.obj"))
    lo = [min(p[i] for p in v) for i in range(3)]
    hi = [max(p[i] for p in v) for i in range(3)]
    env = load("assets.bundle")
    meshes = [o.read_typetree(check_read=False) for o in env.objects if o.type.name == "Mesh"]
    got = [m for m in meshes if abs(m["m_LocalAABB"]["m_Center"]["x"] - (lo[0] + hi[0]) / 2) < 1e-3
           and abs(m["m_LocalAABB"]["m_Extent"]["x"] - (hi[0] - lo[0]) / 2) < 1e-3
           and abs(m["m_LocalAABB"]["m_Center"]["y"] - (lo[1] + hi[1]) / 2) < 1e-3
           and abs(m["m_LocalAABB"]["m_Center"]["z"] - (lo[2] + hi[2]) / 2) < 1e-3]
    assert len(got) == 1
