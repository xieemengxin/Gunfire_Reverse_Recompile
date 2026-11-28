import math
import struct

import pytest

from gfassets import glb
from gfassets.glb import GlbBuilder, GlbError


def approx(a, b, tol=1e-6):
    return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))


# ---- 容器 ----

def test_write_read_glb_inverse_and_padding():
    g = {"asset": {"version": "2.0"}, "extra": "中文"}
    data = glb.write_glb(g, b"\x01\x02\x03")
    assert data[:4] == b"glTF" and len(data) % 4 == 0
    assert struct.unpack_from("<I", data, 8)[0] == len(data)
    g2, b2 = glb.read_glb(data)
    assert g2 == g and b2 == b"\x01\x02\x03\x00"       # BIN 补零到 4 字节


def test_read_glb_without_bin_chunk():
    g2, b2 = glb.read_glb(glb.write_glb({"asset": {"version": "2.0"}}))
    assert b2 == b""


@pytest.mark.parametrize("bad,msg", [(b"", "glTF"), (b"nope" + b"\0" * 20, "glTF")])
def test_read_glb_rejects_garbage(bad, msg):
    with pytest.raises(GlbError) as e:
        glb.read_glb(bad)
    assert msg in str(e.value)


def test_read_glb_rejects_truncated_and_version():
    data = glb.write_glb({"asset": {"version": "2.0"}}, b"1234")
    with pytest.raises(GlbError):
        glb.read_glb(data[:-4])
    with pytest.raises(GlbError):
        glb.read_glb(data[:4] + struct.pack("<I", 1) + data[8:])


@pytest.mark.parametrize("ext,word", [("KHR_draco_mesh_compression", "Draco"), ("EXT_meshopt_compression", "meshopt")])
def test_compressed_files_rejected(ext, word):
    with pytest.raises(GlbError) as e:
        glb.read_glb(glb.write_glb({"asset": {"version": "2.0"}, "extensionsRequired": [ext]}))
    assert word in str(e.value)


# ---- accessor ----

def build(values, ct, type_, normalized=False):
    b = GlbBuilder()
    i = b.add_accessor(values, ct, type_, normalized=normalized)
    g, binary = b.finish()
    return g, binary, i


@pytest.mark.parametrize("ct,vals", [(5121, [0, 7, 255]), (5123, [0, 65535, 3]), (5125, [0, 70000, 4294967295]),
                                     (5122, [-3, 4]), (5120, [-128, 127])])
def test_scalar_component_types(ct, vals):
    g, binary, i = build(vals, ct, "SCALAR")
    assert glb.read_accessor(g, binary, i) == vals


def test_vec_and_mat_accessors_and_bounds():
    b = GlbBuilder()
    i = b.add_accessor([(1.0, 2.0, 3.0), (-1.0, 5.0, 0.5)], 5126, "VEC3", with_bounds=True)
    m = b.add_accessor([tuple(range(16))], 5126, "MAT4")
    g, binary = b.finish()
    assert glb.read_accessor(g, binary, i) == [(1.0, 2.0, 3.0), (-1.0, 5.0, 0.5)]
    assert g["accessors"][i]["min"] == [-1.0, 2.0, 0.5] and g["accessors"][i]["max"] == [1.0, 5.0, 3.0]
    assert glb.read_accessor(g, binary, m) == [tuple(float(x) for x in range(16))]


def test_normalized_conversion():
    g, binary, i = build([(255, 0, 51, 255)], 5121, "VEC4", normalized=True)
    assert glb.read_accessor(g, binary, i) == [(255, 0, 51, 255)]
    assert approx(glb.read_accessor(g, binary, i, as_float=True)[0], (1.0, 0.0, 0.2, 1.0))
    g, binary, i = build([(65535, 32768)], 5123, "VEC2", normalized=True)
    assert approx(glb.read_accessor(g, binary, i, as_float=True)[0], (1.0, 32768 / 65535))
    g, binary, i = build([-32768, 32767], 5122, "SCALAR", normalized=True)
    assert approx(glb.read_accessor(g, binary, i, as_float=True), (-1.0, 1.0))


def test_byte_stride_interleaved():
    # 两个顶点交错存放：每 20 字节 = 3 个 float 位置 + 2 个 float 别的
    raw = struct.pack("<5f5f", 1, 2, 3, 9, 9, 4, 5, 6, 9, 9)
    g = {"bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 40, "byteStride": 20}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "VEC3"},
                       {"bufferView": 0, "byteOffset": 12, "componentType": 5126, "count": 2, "type": "VEC2"}]}
    assert glb.read_accessor(g, raw, 0) == [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]
    assert glb.read_accessor(g, raw, 1) == [(9.0, 9.0), (9.0, 9.0)]


def test_accessor_errors():
    g, binary, i = build([1, 2, 3], 5123, "SCALAR")
    with pytest.raises(GlbError):
        glb.read_accessor(g, binary, 5)
    with pytest.raises(GlbError):
        glb.read_accessor(g, binary[:2], i)
    g["accessors"][i]["sparse"] = {"count": 1}
    with pytest.raises(GlbError) as e:
        glb.read_accessor(g, binary, i)
    assert "稀疏" in str(e.value)


# ---- 坐标系转换 ----

def test_flips_are_involutions():
    p, t, q, uv = (1.0, -2.0, 3.0), (0.1, 0.2, 0.3, -1.0), (0.1, -0.2, 0.3, 0.9), (0.25, 0.75)
    assert glb.flip_vec3(glb.flip_vec3(p)) == p
    assert glb.flip_tangent(glb.flip_tangent(t)) == t
    assert glb.flip_quat(glb.flip_quat(q)) == q
    assert glb.flip_uv(glb.flip_uv(uv)) == uv
    assert glb.flip_triangle(*glb.flip_triangle(1, 2, 3)) == (1, 2, 3)
    m = [float(i) + 0.5 for i in range(16)]
    assert glb.flip_matrix(glb.flip_matrix(m)) == m


def test_flip_values():
    assert glb.flip_vec3((1, 2, 3)) == (-1, 2, 3)
    assert glb.flip_tangent((1, 2, 3, 1)) == (-1, 2, 3, -1)
    assert glb.flip_quat((1, 2, 3, 4)) == (1, -2, -3, 4)
    assert glb.flip_uv((0.25, 0.25)) == (0.25, 0.75)
    assert glb.flip_triangle(0, 1, 2) == (2, 1, 0)
    m = glb.flip_matrix(glb.mat_trs((1, 2, 3), (0, 0, 0, 1), (1, 1, 1)))
    assert (m[3], m[7], m[11]) == (-1, 2, 3)


def test_quaternion_flip_matches_matrix_flip():
    q = (0.3, -0.5, 0.2, 0.7)
    t, s = (1.0, -2.0, 0.5), (1.0, 2.0, 3.0)
    direct = glb.flip_matrix(glb.mat_trs(t, q, s))
    via_parts = glb.mat_trs(glb.flip_vec3(t), glb.flip_quat(q), s)
    assert approx(direct, via_parts, 1e-9)


def test_flip_preserves_geometry_orientation():
    """Unity 里顺时针的正面（叉积法线 = 朝向观察者一侧）转到右手系逆时针后，几何法线不变（再按 x 镜像）。"""
    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    def sub(a, b):
        return tuple(x - y for x, y in zip(a, b))

    tri_u = [(0, 0, 0), (0, 1, 0), (1, 0, 0)]
    n_u = cross(sub(tri_u[1], tri_u[0]), sub(tri_u[2], tri_u[0]))
    tri_g = [glb.flip_vec3(p) for p in tri_u]
    order = glb.flip_triangle(0, 1, 2)
    a, b, c = (tri_g[i] for i in order)
    n_g = cross(sub(b, a), sub(c, a))
    assert n_g == glb.flip_vec3(n_u)


def test_mat_inv_and_mul():
    m = glb.mat_trs((1, 2, 3), (0.2, 0.4, -0.1, 0.8), (2, 3, 4))
    p = glb.mat_mul(m, glb.mat_inv(m))
    assert approx(p, glb.IDENTITY, 1e-9)
    with pytest.raises(GlbError):
        glb.mat_inv([0.0] * 16)


def test_gltf_matrix_layout_roundtrip():
    m = [float(i) for i in range(16)]
    assert glb.gltf_matrix_to_rows(glb.rows_to_gltf_matrix(m)) == m
    # 列主序：平移在最后 4 个数里
    arr = glb.rows_to_gltf_matrix(glb.mat_trs((7, 8, 9), (0, 0, 0, 1), (1, 1, 1)))
    assert arr[12:15] == [7, 8, 9]


def test_node_local_matrix_trs_and_matrix():
    n = {"translation": [1, 2, 3], "rotation": [0, math.sin(0.5), 0, math.cos(0.5)], "scale": [1, 2, 1]}
    assert approx(glb.node_local_matrix(n), glb.mat_trs(n["translation"], n["rotation"], n["scale"]), 1e-12)
    n2 = {"matrix": glb.rows_to_gltf_matrix(glb.node_local_matrix(n))}
    assert approx(glb.node_local_matrix(n2), glb.node_local_matrix(n), 1e-12)


# ---- 网格 -> glb 的结构 ----

def tiny_mesh(skinned=False):
    md = {"name": "m", "positions": [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)],
          "normals": [(0, 0, -1)] * 4, "tangents": [(1, 0, 0, -1.0)] * 4,
          "uv0": [(0, 0), (1, 0), (0, 1), (1, 1)], "uv1": None, "colors": None,
          "bone_indices": None, "bone_weights": None, "bones": [], "submeshes": [[0, 2, 1], [1, 2, 3]]}
    if skinned:
        md["bone_indices"] = [(0, 1, 0, 0)] * 4
        md["bone_weights"] = [(0.5, 0.5, 0, 0)] * 4
        md["bones"] = [{"name": "a", "bindpose": list(glb.IDENTITY)}, {"name": "b", "bindpose": list(glb.IDENTITY)}]
    return md


def test_mesh_to_glb_structure_static():
    g, binary = glb.read_glb(glb.mesh_to_glb(tiny_mesh()))
    prims = g["meshes"][0]["primitives"]
    assert len(prims) == 2                                    # 每个子网格一个 primitive
    assert set(prims[0]["attributes"]) == {"POSITION", "NORMAL", "TANGENT", "TEXCOORD_0"}
    assert prims[0]["attributes"] == prims[1]["attributes"]     # 共享同一份顶点
    assert "skins" not in g and "skin" not in g["nodes"][-1]
    pos = glb.read_accessor(g, binary, prims[0]["attributes"]["POSITION"])
    assert pos[1] == (-1.0, 0.0, 0.0)                         # x 取反
    assert glb.read_accessor(g, binary, prims[0]["attributes"]["TEXCOORD_0"])[2] == (0.0, 1.0 - 1.0)
    assert glb.read_accessor(g, binary, prims[0]["attributes"]["TANGENT"])[0] == (-1.0, 0.0, 0.0, 1.0)
    assert glb.read_accessor(g, binary, prims[0]["indices"]) == [1, 2, 0]    # (0,2,1) 反序


def test_mesh_to_glb_skin_and_skeleton_hierarchy():
    md = tiny_mesh(skinned=True)
    root = {"name": "root", "position": [1, 2, 3], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "children": []}
    a = {"name": "a", "position": [0, 0, 0], "rotation": [0, 0.6, 0, 0.8], "scale": [1, 1, 1], "children": []}
    b = {"name": "b", "position": [0, 1, 0], "rotation": [0, 0, 0, 1], "scale": [2, 2, 2], "children": []}
    root["children"] = [a]
    a["children"] = [b]
    g, binary = glb.read_glb(glb.mesh_to_glb(md, {"nodes": [root], "joints": [a, b]}))
    nodes = g["nodes"]
    skin = g["skins"][0]
    assert [nodes[j]["name"] for j in skin["joints"]] == ["a", "b"]
    r = nodes[g["scenes"][0]["nodes"][0]]
    assert r["name"] == "root" and r["translation"] == [-1, 2, 3]       # x 取反
    an = nodes[r["children"][0]]
    assert an["rotation"] == [0, -0.6, 0, 0.8]                             # y z 取反
    assert nodes[an["children"][0]]["scale"] == [2, 2, 2]
    assert nodes[g["scenes"][0]["nodes"][-1]]["skin"] == 0
    prim = g["meshes"][0]["primitives"][0]["attributes"]
    assert "JOINTS_0" in prim and "WEIGHTS_0" in prim
    assert len(glb.read_accessor(g, binary, skin["inverseBindMatrices"])) == 2


def test_mesh_to_glb_skin_without_skeleton_makes_flat_joints():
    g, _ = glb.read_glb(glb.mesh_to_glb(tiny_mesh(skinned=True)))
    assert [g["nodes"][j]["name"] for j in g["skins"][0]["joints"]] == ["a", "b"]


def test_mesh_to_glb_rejects_empty():
    md = tiny_mesh()
    md["positions"] = []
    with pytest.raises(GlbError):
        glb.mesh_to_glb(md)
