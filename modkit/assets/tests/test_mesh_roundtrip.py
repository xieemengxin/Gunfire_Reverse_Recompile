"""核心验收：导出真实 1002 -> glb -> gfmesh -> 读回，与 UnityPy 直接读出的原始网格比较。

依赖真实游戏文件（索引 + 本地缓存或网络盘）；不可用时 skip。加 -s 可看到实际比较的规模与最大误差。
"""
import json
import os
import sys

import pytest

from gfassets import export_weapon, glb, index, paths

SDK = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sdk"))
sys.path.insert(0, SDK)
from gfmod_sdk import mesh as sdkmesh  # noqa: E402

TOL = 1e-4
HAVE = os.path.exists(paths.INDEX_PATH) and (os.path.exists(os.path.join(paths.CACHE_DIR, "data244"))
                                              or os.path.isdir(paths.DEFAULT_BUNDLES))
pytestmark = pytest.mark.skipif(not HAVE, reason="真实游戏资源（索引/缓存）不可用")

STATS = {}


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt") / "m"
    ex = export_weapon.Exporter("1002", str(out), index.Index.load(), paths.CACHE_DIR)
    man = ex.run()
    return {"out": str(out), "man": man, "ex": ex}


def reference(ex, key_record):
    """直接用 UnityPy 读出原始网格（不经过 gfassets.meshdata）。"""
    from UnityPy.helpers.MeshHelper import MeshHandler
    env = ex.store.load_bundle(key_record["bundle"])
    obj = None
    for sf in env.cabs.values():
        if key_record["path_id"] in sf.objects:
            obj = sf.objects[key_record["path_id"]]
    m = obj.read()
    h = MeshHandler(m)
    h.process()
    return m, h


def mesh_record(man, key):
    for r in man["meshes"]:
        if r.get("key") == key:
            return r
    raise AssertionError("manifest 里没有键 %s" % key)


def to_gfmesh(out, key, tmp_path):
    with open(os.path.join(out, "meshes", "%s.glb" % key), "rb") as f:
        data = sdkmesh.glb_to_gfmesh(f.read())
    p = tmp_path / "x.gfmesh"
    p.write_bytes(data)
    return sdkmesh.read_gfmesh(str(p))


def maxdiff(a, b):
    assert len(a) == len(b)
    return max((abs(x - y) for u, v in zip(a, b) for x, y in zip(u, v)), default=0.0)


def test_skinned_weapon_1002_roundtrip(exported, tmp_path):
    out, man, ex = exported["out"], exported["man"], exported["ex"]
    got = to_gfmesh(out, "weapon_1002", tmp_path)
    rec = mesh_record(man, "weapon_1002")
    m, h = reference(ex, rec)
    ref_bones = [p.rsplit("/", 1)[-1] for p in rec["skinned_bones"]]
    st = {"vertices": len(h.m_Vertices)}

    assert got["vertex_count"] == len(h.m_Vertices) == 3574
    st["pos"] = maxdiff(got["positions"], h.m_Vertices)
    st["nrm"] = maxdiff(got["normals"], h.m_Normals)
    st["tan"] = maxdiff(got["tangents"], h.m_Tangents)
    st["uv"] = maxdiff(got["uv0"], h.m_UV0)
    assert got["uv1"] is None and got["colors"] is None
    for k in ("pos", "nrm", "tan", "uv"):
        assert st[k] < TOL, (k, st[k])

    # 骨骼：名字、bindpose
    assert [b["name"] for b in got["bones"]] == ref_bones
    ref_bind = [[getattr(b, "e%d%d" % (r, c)) for r in range(4) for c in range(4)] for b in m.m_BindPose]
    st["bones"] = len(ref_bones)
    st["bind"] = maxdiff([b["bindpose"] for b in got["bones"]], ref_bind)
    assert st["bind"] < TOL

    # 每顶点权重按骨骼名字比较
    worst = 0.0
    influences = 0
    for v in range(len(h.m_Vertices)):
        ref = {}
        for i, w in zip(h.m_BoneIndices[v], h.m_BoneWeights[v]):
            if w > 0:
                ref[ref_bones[i]] = ref.get(ref_bones[i], 0.0) + w
        new = {}
        for i, w in zip(got["bone_indices"][v], got["bone_weights"][v]):
            if w > 0:
                new[got["bones"][i]["name"]] = new.get(got["bones"][i]["name"], 0.0) + w
        assert set(ref) == set(new), (v, ref, new)
        influences += len(ref)
        worst = max(worst, max(abs(ref[k] - new[k]) for k in ref))
    st["weight"] = worst
    st["influences"] = influences
    assert worst < TOL

    # 三角形：顶点与顺序完全相同
    ref_tris = [[i for t in sm for i in t] for sm in h.get_triangles()]
    assert got["submeshes"] == ref_tris
    st["submeshes"] = len(ref_tris)
    st["triangles"] = sum(len(s) // 3 for s in ref_tris)
    assert st["triangles"] == 2394
    STATS["skinned"] = st
    print("\n[roundtrip skinned]", st)


def test_static_show_mesh_roundtrip(exported, tmp_path):
    out, man, ex = exported["out"], exported["man"], exported["ex"]
    key = "weapon_1002@1002_Show"
    got = to_gfmesh(out, key, tmp_path)
    m, h = reference(ex, mesh_record(man, key))
    assert got["vertex_count"] == len(h.m_Vertices) == 3621
    assert got["flags"] & sdkmesh.F_SKIN == 0 and got["bones"] == []
    st = {"vertices": len(h.m_Vertices), "pos": maxdiff(got["positions"], h.m_Vertices), "nrm": maxdiff(got["normals"], h.m_Normals),
          "tan": maxdiff(got["tangents"], h.m_Tangents), "uv": maxdiff(got["uv0"], h.m_UV0),
          "color": maxdiff(got["colors"], h.m_Colors)}
    assert max(st[k] for k in ("pos", "nrm", "tan", "uv")) < TOL
    assert st["color"] <= 0.5 / 255 + 1e-6            # gfmesh 的顶点色是 u8
    ref_tris = [[i for t in sm for i in t] for sm in h.get_triangles()]
    assert got["submeshes"] == ref_tris
    st["triangles"] = sum(len(s) // 3 for s in ref_tris)
    STATS["static"] = st
    print("\n[roundtrip static]", st)


def test_gfmesh_agrees_with_unitypy_obj_export(exported, tmp_path):
    """交叉验证对 Unity 数据的理解：UnityPy 自己的 OBJ 导出（x 取反、三角形反序）应与 gfmesh 对上。"""
    out = exported["out"]
    got = to_gfmesh(out, "weapon_1002", tmp_path)
    obj = os.path.join(out, "reference", "meshes", "weapon_1002.obj")
    vs, fs = [], []
    for ln in open(obj, encoding="utf-8"):
        if ln.startswith("v "):
            vs.append(tuple(float(x) for x in ln.split()[1:4]))
        elif ln.startswith("f "):
            fs.extend(int(tok.split("/")[0]) - 1 for tok in ln.split()[1:])
    assert maxdiff([(-x, y, z) for x, y, z in got["positions"]], vs) < TOL
    flipped = []
    for s in got["submeshes"]:
        for i in range(0, len(s), 3):
            flipped.extend((s[i + 2], s[i + 1], s[i]))
    assert flipped == fs


def test_exported_skeleton_matches_bindposes(exported):
    """glb 里骨骼节点的世界矩阵 × inverseBindMatrix 对所有骨骼应相同（= 渲染器的世界矩阵），即 Blender 里骨架形状与蒙皮一致。"""
    out = exported["out"]
    with open(os.path.join(out, "meshes", "weapon_1002.glb"), "rb") as f:
        g, binary = glb.read_glb(f.read())
    nodes = g["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

    def world(i):
        chain = []
        while i is not None:
            chain.append(i)
            i = parent.get(i)
        m = list(glb.IDENTITY)
        for j in reversed(chain):
            m = glb.mat_mul(m, glb.node_local_matrix(nodes[j]))
        return m

    skin = g["skins"][0]
    ibms = glb.read_accessor(g, binary, skin["inverseBindMatrices"])
    prods = [glb.mat_mul(world(j), glb.gltf_matrix_to_rows(ib)) for j, ib in zip(skin["joints"], ibms)]
    assert len(prods) == 7
    for p in prods[1:]:
        assert maxdiff([p], [prods[0]]) < 1e-4
    names = [nodes[j]["name"] for j in skin["joints"]]
    assert names == ["1102_Bone003", "1102_Bone007", "1102_Bone004", "1102_Bone009", "Bone001", "1102_Bone001", "1102_Bone002"]
    # 骨骼节点的祖先链一直到预制体根
    j = skin["joints"][1]
    chain = []
    while j is not None:
        chain.append(nodes[j]["name"])
        j = parent.get(j)
    assert chain == ["1102_Bone007", "Home", "1002_Right", "1002"]


def test_manifest_and_model_json_mesh_entries(exported):
    out, man = exported["out"], exported["man"]
    model = json.load(open(os.path.join(out, "model.json"), encoding="utf-8"))
    assert model["meshes"] == {"weapon_1002": "meshes/weapon_1002.glb",
                               "weapon_1002@1002_Show": "meshes/weapon_1002@1002_Show.glb"}
    assert set(model["mesh_origins"]) == set(model["meshes"].values())
    import hashlib
    for rel, sha in model["mesh_origins"].items():
        assert hashlib.sha1(open(os.path.join(out, rel), "rb").read()).hexdigest() == sha
    mk = man["mesh_keys"]
    assert mk["weapon_1002"]["skinned"] and not mk["weapon_1002@1002_Show"]["skinned"]
    assert {"prefab": "1002_Show", "node": "1002_Show/weapon_1002", "renderer": "MeshFilter"} in mk["weapon_1002@1002_Show"]["usages"]
    assert {"prefab": "1002", "node": "1002/1002_Right/Home/weapon_1002", "renderer": "SkinnedMeshRenderer"} in mk["weapon_1002"]["usages"]
    assert os.path.exists(os.path.join(out, "reference", "meshes", "weapon_1002.obj"))
    on_disk = json.load(open(os.path.join(out, "reference", "manifest.json"), encoding="utf-8"))
    assert on_disk["mesh_keys"].keys() == mk.keys()


# ---- Blender 冒烟：无界面导入导出后再转 gfmesh ----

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


def bone_local_vertex_keys(md):
    """每个顶点：(主要影响骨骼的名字, 该骨骼局部空间里的位置)。Blender 会重排顶点、改骨骼顺序、把网格空间旋转到 Z 向上再转回，
    但 bindpose × 位置（骨骼局部位置）不随之改变，所以用它做比较。"""
    keys = []
    for v, p in enumerate(md["positions"]):
        i = max(range(4), key=lambda k: md["bone_weights"][v][k])
        bi = md["bone_indices"][v][i]
        m = md["bones"][bi]["bindpose"]
        q = tuple(round(m[r * 4] * p[0] + m[r * 4 + 1] * p[1] + m[r * 4 + 2] * p[2] + m[r * 4 + 3], 3) + 0.0 for r in range(3))
        keys.append((md["bones"][bi]["name"],) + q)
    return keys


def triangle_multiset(md, keys):
    import collections
    c = collections.Counter()
    for sm in md["submeshes"]:
        for i in range(0, len(sm), 3):
            c[tuple(sorted(keys[j] for j in sm[i:i + 3]))] += 1
    return c


@pytest.mark.skipif(find_blender() is None, reason="本机没有 Blender")
def test_blender_headless_roundtrip_keeps_bone_space_geometry(exported, tmp_path):
    import subprocess
    out = exported["out"]
    script = tmp_path / "rt.py"
    script.write_text(BLENDER_SCRIPT)
    dst = tmp_path / "blender_out.glb"
    r = subprocess.run([find_blender(), "--background", "--python", str(script), "--",
                        os.path.join(out, "meshes", "weapon_1002.glb"), str(dst)], capture_output=True, text=True, timeout=300)
    assert dst.exists(), r.stdout[-2000:] + r.stderr[-2000:]
    a = sdkmesh.glb_to_meshdata(open(os.path.join(out, "meshes", "weapon_1002.glb"), "rb").read())
    b = sdkmesh.glb_to_meshdata(dst.read_bytes())
    sdkmesh.glb_to_gfmesh(dst.read_bytes())                      # 转换本身不报错
    assert sorted(x["name"] for x in a["bones"]) == sorted(x["name"] for x in b["bones"])
    ka, kb = bone_local_vertex_keys(a), bone_local_vertex_keys(b)
    assert set(ka) == set(kb)
    assert triangle_multiset(a, ka) == triangle_multiset(b, kb)
    print("\n[blender smoke] 顶点 %d -> %d（Blender 按法线/UV 接缝拆点），骨骼 %d，三角形 %d，骨骼局部顶点集合一致"
          % (len(a["positions"]), len(b["positions"]), len(b["bones"]), sum(len(s) // 3 for s in b["submeshes"])))
