"""定位点：识别规则、网格空间换算（合成数据）、glb 里的写读、真实 1002 的一致性检查（不可用时 skip）。"""
import json
import os
import subprocess

import pytest

from gfassets import export_weapon, glb, index, locators as L, paths


def node(name, path, pos=(0, 0, 0), rot=(0, 0, 0, 1), scale=(1, 1, 1), comps=(), children=()):
    return {"name": name, "path": path, "local": {"position": list(pos), "rotation": list(rot), "scale": list(scale)},
            "components": list(comps), "children": list(children)}


def fpp_tree():
    """仿 1002 第一人称：root/Arm/Home 下有 muzzle(+FireLight)、骨骼、渲染器、Bip 与 hero_ 节点、骨骼下的 Att。"""
    home = node("Home", "r/Arm/Home", children=[
        node("muzzle", "r/Arm/Home/muzzle", children=[node("FireLight", "r/Arm/Home/muzzle/FireLight", comps=[{"type": "Light"}])]),
        node("B7", "r/Arm/Home/B7", children=[node("B1", "r/Arm/Home/B7/B1"), node("Att", "r/Arm/Home/B7/Att")]),
        node("gun", "r/Arm/Home/gun", comps=[{"type": "SkinnedMeshRenderer", "bones": ["r/Arm/Home/B7", "r/Arm/Home/B7/B1"],
                                               "root_bone": "r/Arm/Home/B7"}]),
        node("Bip001", "r/Arm/Home/Bip001", children=[node("Bip001 Hand", "r/Arm/Home/Bip001/Bip001 Hand")]),
        node("hero_fpp_A", "r/Arm/Home/hero_fpp_A", comps=[{"type": "SkinnedMeshRenderer", "bones": ["r/Arm/Home/Bip001/Bip001 Hand"],
                                                           "root_bone": "r/Arm/Home/Bip001/Bip001 Hand"}]),
        node("Scope", "r/Arm/Home/Scope"),
    ])
    other = node("Other", "r/Other", children=[node("muzzle", "r/Other/muzzle")])    # 别的武器：不在范围内
    return node("r", "r", children=[node("Arm", "r/Arm", children=[home]), other])


def test_locator_nodes_identified_and_top_level_only():
    ix = L.PrefabIndex(fpp_tree())
    got = L.find_locator_nodes(ix, "r/Arm/Home/B7")
    assert sorted(got) == ["r/Arm/Home/Scope", "r/Arm/Home/muzzle"]     # 无 FireLight（子节点）、无 Att（骨骼下）、无 Home（容器）


def test_locator_scope_when_anchor_is_direct_child_uses_prefab_root():
    root = node("r", "r", children=[node("gun", "r/gun", comps=[{"type": "MeshFilter"}]), node("muzzle", "r/muzzle")])
    assert L.find_locator_nodes(L.PrefabIndex(root), "r/gun") == ["r/muzzle"]


def test_tpp_like_locator_is_sibling_of_skin_container():
    root = node("t", "t", children=[node("Pos", "t/Pos", children=[
        node("muzzle", "t/Pos/muzzle"),
        node("Skin", "t/Pos/Skin", children=[node("B7", "t/Pos/Skin/B7"), node("gun", "t/Pos/Skin/gun", comps=[
            {"type": "SkinnedMeshRenderer", "bones": ["t/Pos/Skin/B7"], "root_bone": "t/Pos/Skin/B7"}])])])])
    assert L.find_locator_nodes(L.PrefabIndex(root), "t/Pos/Skin/B7") == ["t/Pos/muzzle"]


def test_no_locators_without_candidates():
    root = node("r", "r", children=[node("Arm", "r/Arm", children=[node("B7", "r/Arm/B7"), node("g", "r/Arm/g", comps=[
        {"type": "SkinnedMeshRenderer", "bones": ["r/Arm/B7"], "root_bone": "r/Arm/B7"}])])])
    assert L.find_locator_nodes(L.PrefabIndex(root), "r/Arm/B7") == []


def test_mesh_to_parent_skinned_static_pose_and_rotated_bone():
    # 父 P 在 (0,0,1)；根骨骼 B 在 P 下，局部绕 z 转 90 度并平移 (1,0,0)；bindpose 单位
    q = (0, 0, 0.7071067811865476, 0.7071067811865476)
    root = node("r", "r", children=[node("P", "r/P", pos=(0, 0, 1), children=[node("B", "r/P/B", pos=(1, 0, 0), rot=q)])])
    ix = L.PrefabIndex(root)
    m = L.mesh_to_parent(ix, "r/P", {"root_bone": "r/P/B"}, [glb.IDENTITY], ["r/P/B"], None)
    p = L.xform_point(m, (1, 0, 0))                    # 绕 z 转 90 度：(1,0,0)->(0,1,0)，再平移 (1,0,0)
    assert p == pytest.approx((1, 1, 0), abs=1e-6)
    # 参考姿态覆盖骨骼局部位置
    m2 = L.mesh_to_parent(ix, "r/P", {"root_bone": "r/P/B"}, [glb.IDENTITY], ["r/P/B"], {"r/P/B": {"position": [5, 0, 0]}})
    assert L.xform_point(m2, (0, 0, 0)) == pytest.approx((5, 0, 0))


def test_mesh_to_parent_static_mesh():
    root = node("r", "r", children=[node("P", "r/P", scale=(2, 2, 2), children=[node("g", "r/P/g", pos=(1, 0, 0))])])
    m = L.mesh_to_parent(L.PrefabIndex(root), "r/P", {"node": "r/P/g", "root_bone": None}, None, None, None)
    assert L.xform_point(m, (0, 0, 0)) == pytest.approx((1, 0, 0))


def test_compute_consistency_synthetic_two_mirrored_targets():
    def tree(sign):
        return node("w%s" % sign, "w%s" % sign, children=[node("Arm", "w%s/Arm" % sign, children=[node("Home", "w%s/Arm/Home" % sign, children=[
            node("muzzle", "w%s/Arm/Home/muzzle" % sign, pos=(sign * 1.0, 0, 3)),
            node("B", "w%s/Arm/Home/B" % sign, pos=(sign * 1.0, 0, 0)),
            node("g", "w%s/Arm/Home/g" % sign, comps=[{"type": "SkinnedMeshRenderer", "bones": ["w%s/Arm/Home/B" % sign],
                                                       "root_bone": "w%s/Arm/Home/B" % sign}])])])])
    trees = {"w1": tree(1), "w-1": tree(-1)}
    us = [{"prefab": p, "node": p + "/Arm/Home/g", "bones": [p + "/Arm/Home/B"], "root_bone": p + "/Arm/Home/B"} for p in trees]
    out = L.compute_mesh_locators(trees, us, [glb.IDENTITY], lambda a: None)
    assert out["muzzle"]["origin"] == pytest.approx([0, 0, 3])
    assert out["muzzle"]["spread"] < 1e-9 and len(out["muzzle"]["targets"]) == 2
    assert out["muzzle"]["targets"][0]["matrix"] == pytest.approx(glb.IDENTITY and [1, 0, 0, 0, 1, 0, 0, 0, 1])


# ---- glb 里的定位点 ----

def md_quad(bones=False):
    md = {"name": "m", "positions": [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], "normals": [(0, 0, 1)] * 4,
          "tangents": None, "uv0": [(0, 0)] * 4, "uv1": None, "colors": None, "submeshes": [[0, 1, 2, 0, 2, 3]],
          "bone_indices": None, "bone_weights": None, "bones": []}
    if bones:
        md["bone_indices"] = [(0, 0, 0, 0)] * 4
        md["bone_weights"] = [(1.0, 0, 0, 0)] * 4
        md["bones"] = [{"name": "B", "bindpose": glb.mat_trs((0.5, 0, 0), (0, 0, 0.7071067811865476, 0.7071067811865476), (1, 1, 1))}]
    return md


def test_static_glb_locator_roundtrip():
    data = glb.mesh_to_glb(md_quad(), None, {"muzzle": (1.5, -2, 3)})
    g, _ = glb.read_glb(data)
    assert [n["name"] for n in g["nodes"] if "mesh" not in n] == ["locator_muzzle"]
    assert next(n for n in g["nodes"] if n["name"] == "locator_muzzle")["translation"] == [-1.5, -2, 3]                   # Unity -> glTF：x 取反
    assert glb.read_locators(data)["muzzle"] == pytest.approx((1.5, -2, 3))
    assert glb.read_locators(glb.mesh_to_glb(md_quad())) == {}


def test_skinned_glb_locator_sits_in_vertex_world_and_roundtrips():
    skel = {"nodes": [{"name": "Root", "position": [1, 2, 3], "rotation": [0, 0.7071067811865476, 0, 0.7071067811865476],
                       "scale": [1, 1, 1], "children": [{"name": "B", "position": [0.5, 0, 0], "rotation": [0, 0, 0, 1],
                                                          "scale": [1, 1, 1], "children": []}]}]}
    skel["joints"] = [skel["nodes"][0]["children"][0]]
    md = md_quad(bones=True)
    # 让 关节世界 × bindpose 成为非单位的整体变换
    data = glb.mesh_to_glb(md, skel, {"muzzle": (0.25, 0.5, 0.75)})
    gltf, b = glb.read_glb(data)
    nodes = gltf["nodes"]
    i = next(i for i, n in enumerate(nodes) if n["name"] == "locator_muzzle")
    assert i in gltf["scenes"][0]["nodes"]                                  # 在场景根下，不受骨架变换影响
    assert glb.read_locators(data)["muzzle"] == pytest.approx((0.25, 0.5, 0.75), abs=1e-6)
    # 世界位置 = C × 网格空间位置，与蒙皮顶点（关节世界 × ibm × 顶点）同一空间
    ibm = glb.gltf_matrix_to_rows(glb.read_accessor(gltf, b, gltf["skins"][0]["inverseBindMatrices"])[0])
    j = gltf["skins"][0]["joints"][0]
    parent = next(k for k, n in enumerate(nodes) if j in n.get("children", []))
    chain = glb.mat_mul(glb.node_local_matrix(nodes[parent]), glb.node_local_matrix(nodes[j]))
    c = glb.mat_mul(chain, ibm)
    v = glb.flip_vec3((0.25, 0.5, 0.75))
    world = (c[0] * v[0] + c[1] * v[1] + c[2] * v[2] + c[3], c[4] * v[0] + c[5] * v[1] + c[6] * v[2] + c[7],
             c[8] * v[0] + c[9] * v[1] + c[10] * v[2] + c[11])
    assert nodes[i]["translation"] == pytest.approx(list(world), abs=1e-6)


# ---- 真实 1002 ----

HAVE = os.path.exists(paths.INDEX_PATH) and (os.path.exists(os.path.join(paths.CACHE_DIR, "data244"))
                                              or os.path.isdir(paths.DEFAULT_BUNDLES))
real = pytest.mark.skipif(not HAVE, reason="真实游戏资源（索引/缓存）不可用")


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    out = tmp_path_factory.mktemp("loc") / "m"
    ex = export_weapon.Exporter("1002", str(out), index.Index.load(), paths.CACHE_DIR)
    man = ex.run()
    return {"out": str(out), "man": man, "ex": ex, "model": json.load(open(os.path.join(str(out), "model.json"), encoding="utf-8"))}


@real
def test_real_1002_locator_targets_and_consistency(exported):
    loc = exported["model"]["locators"]
    assert list(loc) == ["muzzle"] and loc["muzzle"]["mesh"] == "weapon_1002"
    nodes = sorted(t["node"] for t in loc["muzzle"]["targets"])
    assert nodes == ["1002/1002_Left/Home/muzzle", "1002/1002_Right/Home/muzzle", "1002_TPP/Pos/muzzle"]
    info = exported["man"]["locators"]["muzzle"]
    pts = [t["mesh_position"] for t in info["targets"]]
    assert info["spread"] < 1e-3, info
    assert max(L.dist(a, b) for a in pts for b in pts) == pytest.approx(info["spread"])
    # 落在网格包围盒的枪管那一端附近（枪管轴 = 包围盒最长轴）
    md = exported["ex"].mesh_data
    pos = next(m["positions"] for m in md.values() if m and m["bones"])
    o = loc["muzzle"]["origin"]
    axis = max(range(3), key=lambda i: max(p[i] for p in pos) - min(p[i] for p in pos))
    lo, hi = min(p[axis] for p in pos), max(p[axis] for p in pos)
    assert min(abs(o[axis] - lo), abs(o[axis] - hi)) < 0.1 * (hi - lo)
    # 参考姿态来自待机片段
    poses = {t["node"]: t["pose"] for t in info["targets"]}
    assert "(1002_Pose)--1002_Pose" in poses["1002/1002_Right/Home/muzzle"]
    assert "(1002_L_Pose)--1002_L_Pose" in poses["1002/1002_Left/Home/muzzle"]
    assert poses["1002_TPP/Pos/muzzle"] == "静态姿态"


@real
def test_real_1002_idle_pose_matches_known_values(exported):
    ex = exported["ex"]
    ix = L.PrefabIndex(ex.prefab_trees["1002"])
    an = [c for c in ix.nodes["1002/1002_Right"]["components"] if c["type"] == "Animator"][0]
    pose = L.reference_pose(ix, "1002/1002_Right", ex._idle_clip(an))["1002/1002_Right/Home/1102_Bone007"]
    assert pose["position"] == pytest.approx([0.2524, -0.2159, 0.5015], abs=1e-3)
    assert pose["rotation"] == pytest.approx([0.7071, 0, -0.7071, 0], abs=1e-3)


@real
def test_real_1002_glb_has_locator_and_matrix_maps_mesh_delta(exported):
    data = open(os.path.join(exported["out"], "meshes", "weapon_1002.glb"), "rb").read()
    got = glb.read_locators(data)["muzzle"]
    assert got == pytest.approx(exported["model"]["locators"]["muzzle"]["origin"], abs=1e-5)
    # 把网格空间枪口位移 d，经 matrix 应与父节点局部位移对应：local_new = M(origin+d)
    t = exported["model"]["locators"]["muzzle"]["targets"][0]
    m = t["matrix"]
    d = (0.0, -0.453, 0.0)
    dl = [m[r * 3] * d[0] + m[r * 3 + 1] * d[1] + m[r * 3 + 2] * d[2] for r in range(3)]
    assert sorted(abs(x) for x in dl) == pytest.approx([0, 0, 0.453], abs=1e-4)      # 纯轴向（枪管沿父节点 +Z）


def find_blender():
    import shutil
    for c in (shutil.which("blender"), "/Applications/Blender.app/Contents/MacOS/Blender"):
        if c and os.path.exists(c):
            return c
    return None


BLENDER_SCRIPT = """
import bpy, sys
src, dst = sys.argv[-2], sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_normals=True, export_tangents=True, export_skins=True)
"""


@real
@pytest.mark.skipif(find_blender() is None, reason="本机没有 Blender")
def test_real_1002_locator_survives_blender_roundtrip(exported, tmp_path):
    src = os.path.join(exported["out"], "meshes", "weapon_1002.glb")
    script = tmp_path / "rt.py"
    script.write_text(BLENDER_SCRIPT)
    dst = tmp_path / "o.glb"
    subprocess.run([find_blender(), "--background", "--python", str(script), "--", src, str(dst)],
                   capture_output=True, text=True, timeout=300)
    assert dst.exists()
    a, b = open(src, "rb").read(), dst.read_bytes()
    la, lb = glb.read_locators(a)["muzzle"], glb.read_locators(b)["muzzle"]
    # 网格空间可能被整体旋转；骨骼局部位置不变
    def bone_local(data, p):
        g, bn = glb.read_glb(data)
        sk = g["skins"][0]
        ibm = glb.read_accessor(g, bn, sk["inverseBindMatrices"])
        i = [g["nodes"][j]["name"] for j in sk["joints"]].index("1102_Bone007")
        m = glb.flip_matrix(glb.gltf_matrix_to_rows(ibm[i]))
        return [m[r * 4] * p[0] + m[r * 4 + 1] * p[1] + m[r * 4 + 2] * p[2] + m[r * 4 + 3] for r in range(3)]
    assert bone_local(b, lb) == pytest.approx(bone_local(a, la), abs=1e-4)
