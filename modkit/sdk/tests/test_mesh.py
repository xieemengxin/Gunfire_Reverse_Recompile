import math
import struct

import pytest
from glbhelpers import QUAD_IDX, QUAD_NRM, QUAD_POS, QUAD_UV, glb, make_glb, prim_attrs, quad_prim

from gfmod_sdk.mesh import MeshError, glb_to_gfmesh, glb_to_meshdata, parse_gfmesh, read_gfmesh, write_gfmesh


def near(a, b, tol=1e-6):
    assert len(a) == len(b)
    for x, y in zip(a, b):
        assert all(abs(p - q) <= tol for p, q in zip(x, y)), (x, y)


# ---- 往返：Unity MeshData -> glb -> MeshData ----

def sample_md(skinned):
    n = 5
    md = {"name": "m", "positions": [(0.1 * i, 0.2 * i - 1, -0.3 * i) for i in range(n)],
          "normals": [(0, 0, -1.0), (1, 0, 0), (0, 1, 0), (0, -1, 0), (0.6, 0.0, 0.8)],
          "tangents": [(1, 0, 0, -1.0), (0, 1, 0, 1.0)] + [(0, 0, 1, -1.0)] * 3,
          "uv0": [(0.1 * i, 0.9 - 0.1 * i) for i in range(n)], "uv1": [(0.5, 0.25)] * n,
          "colors": [(0.0, 0.5, 1.0, 1.0)] * n,
          "bone_indices": None, "bone_weights": None, "bones": [],
          "submeshes": [[0, 1, 2, 2, 3, 4], [4, 3, 0]]}
    if skinned:
        md["bone_indices"] = [(1, 0, 0, 0), (0, 2, 0, 0), (2, 1, 0, 0), (0, 1, 2, 0), (2, 0, 0, 0)]
        md["bone_weights"] = [(1.0, 0, 0, 0), (0.25, 0.75, 0, 0), (0.5, 0.5, 0, 0), (0.5, 0.25, 0.25, 0), (1.0, 0, 0, 0)]
        md["bones"] = [{"name": "b%d" % i, "bindpose": [float(i + 1) * 0.5 + 0.01 * k for k in range(16)]} for i in range(3)]
    return md


@pytest.mark.parametrize("skinned", [False, True])
def test_unity_glb_unity_roundtrip(skinned):
    md = sample_md(skinned)
    back = glb_to_meshdata(glb.mesh_to_glb(md))
    near(back["positions"], md["positions"])
    near(back["normals"], md["normals"])
    near(back["tangents"], md["tangents"])
    near(back["uv0"], md["uv0"])
    near(back["uv1"], md["uv1"])
    near(back["colors"], md["colors"])
    assert back["submeshes"] == md["submeshes"]
    if skinned:
        assert [b["name"] for b in back["bones"]] == ["b0", "b1", "b2"]
        for a, b in zip(back["bones"], md["bones"]):
            near([a["bindpose"]], [b["bindpose"]])
        near(back["bone_weights"], md["bone_weights"])
        # 权重为 0 的槽位下标不作要求；有权重的槽位必须一致
        for ids, ws, rids, rws in zip(back["bone_indices"], back["bone_weights"], md["bone_indices"], md["bone_weights"]):
            assert [(i, w) for i, w in zip(ids, ws) if w > 0] == [(i, w) for i, w in zip(rids, rws) if w > 0]
    else:
        assert back["bones"] == [] and back["bone_weights"] is None


def test_gfmesh_write_read_identity(tmp_path):
    md = glb_to_meshdata(glb.mesh_to_glb(sample_md(True)))
    p = tmp_path / "x.gfmesh"
    p.write_bytes(write_gfmesh(md))
    r = read_gfmesh(str(p))
    assert r["vertex_count"] == 5 and r["flags"] == 0b111111
    for k in ("positions", "normals", "tangents", "uv0", "uv1", "bone_weights"):
        near(r[k], [tuple(map(lambda x: struct.unpack("<f", struct.pack("<f", x))[0], v)) for v in md[k]], 1e-9)
    assert r["bone_indices"] == md["bone_indices"]
    assert [b["name"] for b in r["bones"]] == [b["name"] for b in md["bones"]]
    near([b["bindpose"] for b in r["bones"]], [b["bindpose"] for b in md["bones"]], 1e-5)
    assert r["submeshes"] == md["submeshes"]
    near(r["colors"], [(0.0, 128 / 255, 1.0, 1.0)] * 5, 1e-9)


def test_gfmesh_layout_exact():
    md = {"positions": [(1, 2, 3)], "normals": [(0, 1, 0)], "tangents": None, "uv0": [(0.25, 0.5)], "uv1": None,
          "colors": [(1, 0, 0, 0.5)], "bone_indices": [(7, 0, 0, 0)], "bone_weights": [(1, 0, 0, 0)],
          "bones": [{"name": "骨", "bindpose": list(range(16))}], "submeshes": [[0, 0, 0]]}
    data = write_gfmesh(md)
    assert data[:8] == b"GFMESH1\0"
    assert struct.unpack_from("<4I", data, 8) == (1, 0b110101, 1, 1)      # normal uv0 color skin
    off = 24
    assert struct.unpack_from("<3f", data, off) == (1, 2, 3)
    off += 12
    assert struct.unpack_from("<3f", data, off) == (0, 1, 0)
    off += 12
    assert struct.unpack_from("<2f", data, off) == (0.25, 0.5)
    off += 8
    assert data[off:off + 4] == bytes([255, 0, 0, 128])
    off += 4
    assert struct.unpack_from("<4H4f", data, off) == (7, 0, 0, 0, 1, 0, 0, 0)
    off += 24
    ln = struct.unpack_from("<H", data, off)[0]
    assert data[off + 2:off + 2 + ln].decode("utf-8") == "骨" and ln == 3
    off += 2 + ln
    assert struct.unpack_from("<16f", data, off) == tuple(float(i) for i in range(16))
    off += 64
    assert struct.unpack_from("<4I", data, off) == (3, 0, 0, 0)
    assert off + 16 == len(data)


def test_parse_gfmesh_errors():
    with pytest.raises(MeshError):
        parse_gfmesh(b"nope" * 10)
    good = write_gfmesh(glb_to_meshdata(glb.mesh_to_glb(sample_md(False))))
    with pytest.raises(MeshError):
        parse_gfmesh(good[:-3])
    with pytest.raises(MeshError):
        parse_gfmesh(good + b"x")


# ---- Blender 常见形态 ----

def test_index_types_u8_u16_u32():
    for ct in (5121, 5123, 5125):
        md = glb_to_meshdata(make_glb(lambda b: [quad_prim(b, index_ct=ct)]))
        # glTF (0,1,2)(0,2,3) -> Unity 反序
        assert md["submeshes"] == [[2, 1, 0, 3, 2, 0]]


def test_missing_indices_means_sequential():
    def prims(b):
        return [{"attributes": prim_attrs(b, pos=QUAD_POS[:3], normals=QUAD_NRM[:3], uv=QUAD_UV[:3]), "mode": 4}]
    assert glb_to_meshdata(make_glb(prims))["submeshes"] == [[2, 1, 0]]


def test_missing_normals_is_error_with_hint():
    with pytest.raises(MeshError) as e:
        glb_to_gfmesh(make_glb(lambda b: [quad_prim(b, normals=None)]))
    assert "法线" in str(e.value) and "勾选" in str(e.value)


def test_missing_tangent_and_uv_clears_flags():
    data = glb_to_gfmesh(make_glb(lambda b: [quad_prim(b)]))
    flags = struct.unpack_from("<I", data, 12)[0]
    assert flags == 0b101                      # 法线 + UV0；无切线、UV1、色、蒙皮
    data = glb_to_gfmesh(make_glb(lambda b: [quad_prim(b, uv=None, tangents=[(1, 0, 0, 1)] * 4)]))
    assert struct.unpack_from("<I", data, 12)[0] == 0b011


def test_uv_v_is_flipped():
    md = glb_to_meshdata(make_glb(lambda b: [quad_prim(b)]))
    assert md["uv0"][0] == (0.0, 0.0) and md["uv0"][2] == (1.0, 1.0)


def test_coordinate_conversion_of_attributes():
    md = glb_to_meshdata(make_glb(lambda b: [quad_prim(b, pos=[(2, 0, 0), (3, 0, 0), (3, 1, 0), (2, 1, 0)],
                                                       normals=[(1, 0, 0)] * 4, tangents=[(0, 1, 0, 1.0)] * 4)]))
    assert md["positions"][0] == (-2.0, 0.0, 0.0) and md["normals"][0] == (-1.0, 0.0, 0.0)
    assert md["tangents"][0] == (-0.0, 1.0, 0.0, -1.0)


def test_color_vec3_and_normalized_u8():
    md = glb_to_meshdata(make_glb(lambda b: [quad_prim(b, colors=[(1.0, 0.5, 0.0)] * 4)]))
    assert md["colors"][0] == (1.0, 0.5, 0.0, 1.0)


def test_multiple_primitives_separate_vertices_are_appended_and_relocated():
    def prims(b):
        p1 = quad_prim(b)
        p2 = quad_prim(b, pos=[(5, 0, 0), (6, 0, 0), (6, 1, 0), (5, 1, 0)])
        return [p1, p2]
    md = glb_to_meshdata(make_glb(prims))
    assert len(md["positions"]) == 8 and len(md["submeshes"]) == 2
    assert md["submeshes"][0] == [2, 1, 0, 3, 2, 0]
    assert md["submeshes"][1] == [6, 5, 4, 7, 6, 4]
    assert md["positions"][4] == (-5.0, 0.0, 0.0)


def test_primitives_sharing_accessors_share_vertices():
    def prims(b):
        a = prim_attrs(b)
        return [{"attributes": a, "indices": b.add_accessor([0, 1, 2], 5123, "SCALAR")},
                {"attributes": dict(a), "indices": b.add_accessor([0, 2, 3], 5123, "SCALAR")}]
    md = glb_to_meshdata(make_glb(prims))
    assert len(md["positions"]) == 4 and md["submeshes"] == [[2, 1, 0], [3, 2, 0]]


def test_inconsistent_primitive_attributes_error():
    def prims(b):
        return [quad_prim(b), quad_prim(b, uv=None)]
    with pytest.raises(MeshError) as e:
        glb_to_meshdata(make_glb(prims))
    assert "UV0" in str(e.value)


# ---- 蒙皮 ----

def skin_of(names=("a", "b", "c"), ibm=True):
    def f(b):
        ids = [b.add_node({"name": n}) for n in names]
        sk = {"joints": ids}
        if ibm:
            sk["inverseBindMatrices"] = b.add_accessor(
                [tuple(glb.rows_to_gltf_matrix(glb.mat_trs((i, 0, 0), (0, 0, 0, 1), (1, 1, 1)))) for i in range(len(names))],
                5126, "MAT4")
        b.gltf["skins"] = [sk]
        return {"skin": 0}
    return f


def skinned_glb(joints, weights, joints_ct=5123, weights_ct=5126, normalized=False, names=("a", "b", "c"), ibm=True, **kw):
    def prims(b):
        return [quad_prim(b, joints=joints, weights=weights, joints_ct=joints_ct, weights_ct=weights_ct,
                          weights_normalized=normalized, **kw)]
    return make_glb(prims, skin=skin_of(names, ibm))


J = [(0, 1, 0, 0)] * 4


def test_joints_u8_u16_and_weights_float_or_normalized_int():
    w = [(0.25, 0.75, 0, 0)] * 4
    for jct in (5121, 5123):
        md = glb_to_meshdata(skinned_glb(J, w, joints_ct=jct))
        assert md["bone_indices"][0][:2] == (0, 1)
        near(md["bone_weights"], [(0.25, 0.75, 0, 0)] * 4)
    wn = [(64, 192, 0, 0)] * 4
    md = glb_to_meshdata(skinned_glb(J, wn, weights_ct=5121, normalized=True))
    near(md["bone_weights"], [(64 / 255 / (256 / 255), 192 / 255 / (256 / 255), 0, 0)] * 4, 1e-6)
    wn16 = [(16384, 49151, 0, 0)] * 4
    md = glb_to_meshdata(skinned_glb(J, wn16, weights_ct=5123, normalized=True))
    assert abs(sum(md["bone_weights"][0]) - 1) < 1e-6
    assert abs(md["bone_weights"][0][0] - 0.25) < 1e-3


def test_weights_are_normalized():
    md = glb_to_meshdata(skinned_glb(J, [(2.0, 6.0, 0, 0)] * 4))
    near(md["bone_weights"], [(0.25, 0.75, 0, 0)] * 4)


def test_vertex_without_weights_binds_to_bone_zero():
    md = glb_to_meshdata(skinned_glb(J, [(0, 0, 0, 0)] * 4))
    assert md["bone_indices"][0][0] == 0 and md["bone_weights"][0] == (1.0, 0, 0, 0)


def test_more_than_four_influences_keeps_largest_four_and_normalizes():
    names = tuple("j%d" % i for i in range(6))

    def prims(b):
        a = prim_attrs(b, joints=[(0, 1, 2, 3)] * 4, weights=[(0.05, 0.3, 0.2, 0.1)] * 4)
        a["JOINTS_1"] = b.add_accessor([(4, 5, 0, 0)] * 4, 5123, "VEC4")
        a["WEIGHTS_1"] = b.add_accessor([(0.25, 0.1, 0, 0)] * 4, 5126, "VEC4")
        return [{"attributes": a, "indices": b.add_accessor(QUAD_IDX, 5123, "SCALAR")}]
    md = glb_to_meshdata(make_glb(prims, skin=skin_of(names)))
    # 权重：j0 .05, j1 .3, j2 .2, j3 .1, j4 .25, j5 .1 -> 取 j1 .3, j4 .25, j2 .2, 以及 j3/j5 之一 (.1)
    ids, ws = md["bone_indices"][0], md["bone_weights"][0]
    assert ids[:3] == (1, 4, 2) and ids[3] in (3, 5)
    assert abs(sum(ws) - 1.0) < 1e-6
    assert abs(ws[0] - 0.3 / 0.85) < 1e-6


def test_bindposes_come_from_inverse_bind_matrices_and_are_flipped():
    md = glb_to_meshdata(skinned_glb(J, [(1, 0, 0, 0)] * 4))
    assert [b["name"] for b in md["bones"]] == ["a", "b", "c"]
    # glTF 里骨骼 i 的 IBM 平移为 (i,0,0)；转 Unity 后 x 取反
    for i, b in enumerate(md["bones"]):
        assert (b["bindpose"][3], b["bindpose"][7], b["bindpose"][11]) == (-float(i), 0.0, 0.0)


def test_missing_inverse_bind_matrices_defaults_to_identity():
    md = glb_to_meshdata(skinned_glb(J, [(1, 0, 0, 0)] * 4, ibm=False))
    assert md["bones"][1]["bindpose"] == glb.IDENTITY


def test_skinned_mesh_ignores_mesh_node_transform():
    g_plain = skinned_glb(J, [(1, 0, 0, 0)] * 4)
    base = glb_to_meshdata(g_plain)
    gltf, binary = glb.read_glb(g_plain)
    gltf["nodes"][-1]["translation"] = [10, 20, 30]
    gltf["nodes"][-1]["scale"] = [3, 3, 3]
    moved = glb_to_meshdata(glb.write_glb(gltf, binary))
    assert moved["positions"] == base["positions"]


def test_duplicate_bone_names_are_rejected():
    with pytest.raises(MeshError) as e:
        glb_to_meshdata(skinned_glb(J, [(1, 0, 0, 0)] * 4, names=("a", "a", "c")))
    assert "重复" in str(e.value)


def test_joint_index_out_of_range():
    with pytest.raises(MeshError):
        glb_to_meshdata(skinned_glb([(5, 0, 0, 0)] * 4, [(1, 0, 0, 0)] * 4))


# ---- 静态网格：节点变换烘进顶点 ----

def test_static_mesh_bakes_root_and_node_transforms():
    def scene(mi):
        return [0]

    root = {"name": "root", "translation": [1, 2, 3], "scale": [2, 2, 2], "children": [1]}

    def prims(b):
        return [quad_prim(b)]
    b_data = make_glb(prims, nodes=[root], scene_nodes=lambda mi: [0])
    gltf, binary = glb.read_glb(b_data)
    # nodes: [root, obj]; root 已经以 children=[1] 指向网格节点
    md = glb_to_meshdata(glb.write_glb(gltf, binary))
    # glTF 顶点 (1,0,0) -> (1*2+1, 0*2+2, 0*2+3) = (3,2,3) -> Unity x 取反
    assert md["positions"][1] == (-3.0, 2.0, 3.0)
    # 法线只旋转/缩放方向后归一化：(0,0,1) 不变
    assert md["normals"][0] == (0.0, 0.0, 1.0)


def test_static_mesh_with_rotation_node():
    s = math.sqrt(0.5)
    root = {"name": "root", "rotation": [0, 0, s, s], "children": [1]}     # 绕 z 轴转 90 度：(1,0,0)->(0,1,0)
    gltf, binary = glb.read_glb(make_glb(lambda b: [quad_prim(b)], nodes=[root], scene_nodes=lambda mi: [0]))
    md = glb_to_meshdata(glb.write_glb(gltf, binary))
    near([md["positions"][1]], [(0.0, 1.0, 0.0)], 1e-6)
    near([md["normals"][1]], [(0.0, 0.0, 1.0)], 1e-6)


def test_static_mesh_with_mirroring_root_flips_winding_and_tangent_w():
    root = {"name": "root", "scale": [-1, 1, 1], "children": [1]}
    gltf, binary = glb.read_glb(make_glb(lambda b: [quad_prim(b, tangents=[(1, 0, 0, 1.0)] * 4)],
                                         nodes=[root], scene_nodes=lambda mi: [0]))
    md = glb_to_meshdata(glb.write_glb(gltf, binary))
    # 镜像后 glTF x -> -x，再转 Unity 又取反：顶点回到原 x；绕序在镜像时多翻一次
    assert md["positions"][1] == (1.0, 0.0, 0.0)
    base = glb_to_meshdata(make_glb(lambda b: [quad_prim(b, tangents=[(1, 0, 0, 1.0)] * 4)]))
    assert base["submeshes"][0] == [2, 1, 0, 3, 2, 0]
    assert md["submeshes"][0] == [1, 2, 0, 2, 3, 0]          # 每个三角形的朝向与不镜像时相反
    assert md["tangents"][0][3] == -base["tangents"][0][3]


def test_node_with_matrix_property():
    m = glb.rows_to_gltf_matrix(glb.mat_trs((0, 5, 0), (0, 0, 0, 1), (1, 1, 1)))
    root = {"name": "root", "matrix": m, "children": [1]}
    gltf, binary = glb.read_glb(make_glb(lambda b: [quad_prim(b)], nodes=[root], scene_nodes=lambda mi: [0]))
    md = glb_to_meshdata(glb.write_glb(gltf, binary))
    assert md["positions"][0] == (-0.0, 5.0, 0.0)


# ---- 无法处理的情形 ----

def test_sparse_accessor_error():
    def prims(b):
        p = quad_prim(b)
        b.gltf["accessors"][p["attributes"]["POSITION"]]["sparse"] = {"count": 1}
        return [p]
    with pytest.raises(MeshError) as e:
        glb_to_meshdata(make_glb(prims))
    assert "稀疏" in str(e.value)


def test_draco_error():
    def extra(b):
        b.gltf["extensionsRequired"] = ["KHR_draco_mesh_compression"]
    with pytest.raises(MeshError) as e:
        glb_to_meshdata(make_glb(lambda b: [quad_prim(b)], extra=extra))
    assert "Draco" in str(e.value)


def test_morph_target_error():
    def prims(b):
        p = quad_prim(b)
        p["targets"] = [{"POSITION": p["attributes"]["POSITION"]}]
        return [p]
    with pytest.raises(MeshError) as e:
        glb_to_meshdata(make_glb(prims))
    assert "形态键" in str(e.value)


def test_non_triangle_mode_error():
    def prims(b):
        p = quad_prim(b)
        p["mode"] = 1
        return [p]
    with pytest.raises(MeshError):
        glb_to_meshdata(make_glb(prims))


def test_two_mesh_nodes_error():
    def extra(b):
        b.gltf["scenes"][0]["nodes"].append(b.add_node({"name": "second", "mesh": 0}))
    with pytest.raises(MeshError) as e:
        glb_to_meshdata(make_glb(lambda b: [quad_prim(b)], extra=extra))
    assert "合并" in str(e.value)


def test_no_mesh_error_and_not_a_glb():
    with pytest.raises(MeshError):
        glb_to_meshdata(glb.write_glb({"asset": {"version": "2.0"}, "nodes": [{"name": "x"}], "scenes": [{"nodes": [0]}]}))
    with pytest.raises(MeshError):
        glb_to_meshdata(b"not a glb at all")


def test_garbage_structure_becomes_mesh_error():
    gltf, binary = glb.read_glb(make_glb(lambda b: [quad_prim(b)]))
    gltf["meshes"][0]["primitives"][0]["attributes"]["POSITION"] = 99
    with pytest.raises(MeshError):
        glb_to_gfmesh(glb.write_glb(gltf, binary))
    gltf["meshes"][0]["primitives"] = [{"mode": 4}]
    with pytest.raises(MeshError):
        glb_to_gfmesh(glb.write_glb(gltf, binary))


def test_mesh_module_does_not_import_unitypy():
    import os
    import subprocess
    import sys
    sdk = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = "import gfmod_sdk.mesh, sys; sys.exit(1 if any(m.split('.')[0] == 'UnityPy' for m in sys.modules) else 0)"
    r = subprocess.run([sys.executable, "-c", code], cwd=sdk, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
