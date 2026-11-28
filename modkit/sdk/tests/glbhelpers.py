"""合成 glb 的小工具（模拟 Blender 导出的各种形态）。"""
import os
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "assets")))
from gfassets import glb  # noqa: E402
from gfassets.glb import GlbBuilder  # noqa: E402

QUAD_POS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]     # glTF 坐标，逆时针看向 +z
QUAD_IDX = [0, 1, 2, 0, 2, 3]
QUAD_NRM = [(0, 0, 1)] * 4
QUAD_UV = [(0, 1), (1, 1), (1, 0), (0, 0)]


def prim_attrs(b, pos=QUAD_POS, normals=QUAD_NRM, uv=QUAD_UV, tangents=None, colors=None, uv1=None,
               joints=None, weights=None, joints_ct=5123, weights_ct=5126, weights_normalized=False):
    a = {"POSITION": b.add_accessor(pos, 5126, "VEC3", with_bounds=True)}
    if normals is not None:
        a["NORMAL"] = b.add_accessor(normals, 5126, "VEC3")
    if tangents is not None:
        a["TANGENT"] = b.add_accessor(tangents, 5126, "VEC4")
    if uv is not None:
        a["TEXCOORD_0"] = b.add_accessor(uv, 5126, "VEC2")
    if uv1 is not None:
        a["TEXCOORD_1"] = b.add_accessor(uv1, 5126, "VEC2")
    if colors is not None:
        a["COLOR_0"] = b.add_accessor(colors, 5126, "VEC%d" % len(colors[0]))
    if joints is not None:
        a["JOINTS_0"] = b.add_accessor(joints, joints_ct, "VEC4")
        a["WEIGHTS_0"] = b.add_accessor(weights, weights_ct, "VEC4", normalized=weights_normalized)
    return a


def make_glb(build_prims, nodes=None, scene_nodes=None, skin=None, extra=None):
    """build_prims(b) -> [primitive 字典...]；nodes 是除网格节点外的额外节点（先放）；默认一个网格节点在场景根。"""
    b = GlbBuilder()
    prims = build_prims(b)
    b.gltf["meshes"] = [{"name": "M", "primitives": prims}]
    for n in nodes or []:
        b.add_node(n)
    mesh_node = {"name": "obj", "mesh": 0}
    if skin is not None:
        mesh_node.update(skin(b) if callable(skin) else {})
    mi = b.add_node(mesh_node)
    b.gltf["scenes"][0]["nodes"] = scene_nodes(mi) if scene_nodes else [mi]
    if extra:
        extra(b)
    g, binary = b.finish()
    return glb.write_glb(g, binary)


def quad_prim(b, index_ct=5123, **kw):
    a = prim_attrs(b, **kw)
    return {"attributes": a, "indices": b.add_accessor(QUAD_IDX, index_ct, "SCALAR"), "mode": 4}
