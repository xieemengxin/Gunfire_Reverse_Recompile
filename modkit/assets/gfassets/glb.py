"""glTF 二进制（.glb）的读写与 Unity <-> glTF 坐标系转换。只用标准库（json + struct），不依赖 UnityPy。

坐标系约定（Unity 左手系 <-> glTF 右手系）：沿 X 轴镜像，即
  位置/法线：x 取反；切线：x 取反且 w 取反；三角形下标 (a,b,c) -> (c,b,a)；UV：v -> 1 - v；
  节点平移：x 取反；节点旋转四元数 (x,y,z,w) -> (x,-y,-z,w)；4x4 矩阵 M -> S·M·S（S = diag(-1,1,1,1)）。
这些变换都是对合（做两次回到原值），所以 Unity -> glTF 与 glTF -> Unity 是同一组函数。

矩阵一律用 16 个 float 的行主序 list（m00 m01 m02 m03 m10 ...，列向量约定，平移在 m03 m13 m23），
与 Unity 的 Matrix4x4（e_ij，i 行 j 列）一致。glTF 文件里的矩阵是列主序，进出文件时才转置。
"""
from __future__ import annotations

import json
import math
import struct
from typing import Dict, List, Optional, Sequence, Tuple

GLB_MAGIC = b"glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

# componentType -> (struct 格式字符, 字节数)
COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
TYPE_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}

UNSUPPORTED_EXTENSIONS = {
    "KHR_draco_mesh_compression": "Draco 压缩",
    "EXT_meshopt_compression": "meshopt 压缩",
    "KHR_mesh_quantization": None,   # 量化只是整数 + normalized 的 accessor，读得了
}


class GlbError(ValueError):
    pass


# ====================================================================== 容器


def read_glb(data: bytes) -> Tuple[dict, bytes]:
    """解析 .glb 字节，返回 (gltf JSON 字典, BIN 块字节)。没有 BIN 块时第二项为 b""。"""
    if len(data) < 12 or data[:4] != GLB_MAGIC:
        raise GlbError("不是 glb 文件（缺少 glTF 魔数）")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise GlbError("只支持 glTF 2.0，文件版本是 %d" % version)
    if length > len(data):
        raise GlbError("glb 文件被截断（头部声明 %d 字节，实际 %d）" % (length, len(data)))
    pos = 12
    gltf = None
    bin_chunk = b""
    while pos + 8 <= length:
        clen, ctype = struct.unpack_from("<II", data, pos)
        pos += 8
        if pos + clen > length:
            raise GlbError("glb 数据块越界")
        body = data[pos:pos + clen]
        pos += clen
        if ctype == CHUNK_JSON and gltf is None:
            try:
                gltf = json.loads(body.decode("utf-8"))
            except ValueError as e:
                raise GlbError("glb 的 JSON 块无法解析: %s" % e)
        elif ctype == CHUNK_BIN and not bin_chunk:
            bin_chunk = bytes(body)
    if not isinstance(gltf, dict):
        raise GlbError("glb 里没有 JSON 块")
    check_supported(gltf)
    return gltf, bin_chunk


def write_glb(gltf: dict, bin_data: bytes = b"") -> bytes:
    """打包成 .glb。JSON 块用空格补齐、BIN 块用 0 补齐到 4 字节。"""
    j = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    j += b" " * (-len(j) % 4)
    chunks = struct.pack("<II", len(j), CHUNK_JSON) + j
    if bin_data:
        b = bytes(bin_data) + b"\x00" * (-len(bin_data) % 4)
        chunks += struct.pack("<II", len(b), CHUNK_BIN) + b
    return GLB_MAGIC + struct.pack("<II", 2, 12 + len(chunks)) + chunks


def check_supported(gltf: dict) -> None:
    for name in list(gltf.get("extensionsRequired", [])) + list(gltf.get("extensionsUsed", [])):
        if name in UNSUPPORTED_EXTENSIONS and UNSUPPORTED_EXTENSIONS[name]:
            raise GlbError("不支持 %s（%s）。请在导出 glb 时关闭压缩" % (UNSUPPORTED_EXTENSIONS[name], name))


# ====================================================================== accessor 读取


def read_accessor(gltf: dict, bin_data: bytes, index: int, as_float: bool = False):
    """读一个 accessor。SCALAR 返回数值 list，其余返回 tuple 的 list（MAT 为 16/9/4 个数的 tuple，列主序原样）。

    as_float=True 时，整数且 normalized 的分量转成 [0,1] / [-1,1] 的浮点。
    不支持 sparse。
    """
    accs = gltf.get("accessors") or []
    if not isinstance(index, int) or not 0 <= index < len(accs):
        raise GlbError("accessor 下标 %r 不存在" % (index,))
    a = accs[index]
    if "sparse" in a:
        raise GlbError("不支持稀疏 accessor（sparse，accessor %d）；请在导出 glb 时不要使用稀疏存储/形态键" % index)
    ct = a.get("componentType")
    if ct not in COMPONENT:
        raise GlbError("accessor %d 的 componentType %r 不认识" % (index, ct))
    ncomp = TYPE_COMPONENTS.get(a.get("type"))
    if ncomp is None:
        raise GlbError("accessor %d 的 type %r 不认识" % (index, a.get("type")))
    count = a.get("count", 0)
    fmt, csize = COMPONENT[ct]
    elem = ncomp * csize
    if "bufferView" not in a:
        vals = [0] * (count * ncomp)
        return _group(vals, count, ncomp, a, ct, as_float)
    views = gltf.get("bufferViews") or []
    bv = views[a["bufferView"]]
    if bv.get("buffer", 0) != 0:
        raise GlbError("只支持 glb 内嵌的单个 BIN 缓冲区（bufferView %d 引用了 buffer %r）" % (a["bufferView"], bv.get("buffer")))
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride") or elem
    if count and start + stride * (count - 1) + elem > len(bin_data):
        raise GlbError("accessor %d 越出 BIN 块" % index)
    vals: List = []
    if stride == elem and count:
        vals = list(struct.unpack_from("<%d%s" % (count * ncomp, fmt), bin_data, start))
    else:
        one = struct.Struct("<%d%s" % (ncomp, fmt))
        for i in range(count):
            vals.extend(one.unpack_from(bin_data, start + i * stride))
    return _group(vals, count, ncomp, a, ct, as_float)


def _group(vals, count, ncomp, a, ct, as_float):
    if as_float and a.get("normalized") and ct != 5126:
        div = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0, 5125: 4294967295.0}[ct]
        vals = [max(v / div, -1.0) if ct in (5120, 5122) else v / div for v in vals]
    if ncomp == 1:
        return vals
    return [tuple(vals[i * ncomp:(i + 1) * ncomp]) for i in range(count)]


# ====================================================================== 写出

class GlbBuilder:
    """逐个追加 accessor 的小工具，最后 finish() 得到 (gltf, bin)。"""

    def __init__(self):
        self.gltf: dict = {"asset": {"version": "2.0", "generator": "gfassets"}, "scene": 0,
                           "scenes": [{"nodes": []}], "nodes": [], "buffers": [], "bufferViews": [], "accessors": []}
        self.bin = bytearray()

    def add_accessor(self, values: Sequence, component_type: int, type_: str, normalized: bool = False,
                     target: Optional[int] = None, with_bounds: bool = False) -> int:
        """values 是 tuple 的 list（SCALAR 时是数值 list）。返回 accessor 下标。"""
        ncomp = TYPE_COMPONENTS[type_]
        fmt = COMPONENT[component_type][0]
        if ncomp == 1:
            flat = list(values)
        else:
            flat = [x for v in values for x in v]
        count = len(values)
        pad = -len(self.bin) % 4
        self.bin.extend(b"\x00" * pad)
        offset = len(self.bin)
        self.bin.extend(struct.pack("<%d%s" % (len(flat), fmt), *flat))
        bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(self.bin) - offset}
        if target:
            bv["target"] = target
        self.gltf["bufferViews"].append(bv)
        acc = {"bufferView": len(self.gltf["bufferViews"]) - 1, "componentType": component_type,
               "count": count, "type": type_}
        if normalized:
            acc["normalized"] = True
        if with_bounds and count:
            cols = [flat[i::ncomp] for i in range(ncomp)]
            acc["min"] = [min(c) for c in cols]
            acc["max"] = [max(c) for c in cols]
        self.gltf["accessors"].append(acc)
        return len(self.gltf["accessors"]) - 1

    def add_node(self, node: dict) -> int:
        self.gltf["nodes"].append(node)
        return len(self.gltf["nodes"]) - 1

    def finish(self) -> Tuple[dict, bytes]:
        g = self.gltf
        if self.bin:
            g["buffers"] = [{"byteLength": len(self.bin)}]
        else:
            for k in ("buffers", "bufferViews", "accessors"):
                g.pop(k, None)
        return g, bytes(self.bin)


# ====================================================================== 坐标系转换（Unity <-> glTF，对合）


def flip_vec3(v):
    return (-v[0], v[1], v[2])


def flip_tangent(t):
    return (-t[0], t[1], t[2], -t[3])


def flip_quat(q):
    return (q[0], -q[1], -q[2], q[3])


def flip_uv(uv):
    return (uv[0], 1.0 - uv[1])


def flip_triangle(a, b, c):
    return (c, b, a)


def flip_matrix(m: Sequence[float]) -> List[float]:
    """S·M·S（行主序）：第 (i,j) 个元素乘 sx[i]*sx[j]，sx = (-1,1,1,1)。"""
    sx = (-1.0, 1.0, 1.0, 1.0)
    return [m[i * 4 + j] * sx[i] * sx[j] for i in range(4) for j in range(4)]


# ====================================================================== 矩阵（行主序 16 元素）

IDENTITY = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def mat_mul(a: Sequence[float], b: Sequence[float]) -> List[float]:
    return [sum(a[i * 4 + k] * b[k * 4 + j] for k in range(4)) for i in range(4) for j in range(4)]


def mat_apply_point(m: Sequence[float], v: Sequence[float]) -> List[float]:
    return [sum(m[r * 4 + c] * v[c] for c in range(3)) + m[r * 4 + 3] for r in range(3)]


def mat_inv(m: Sequence[float]) -> List[float]:
    """一般 4x4 求逆（高斯-约当，部分主元）。奇异时抛 GlbError。"""
    a = [list(map(float, m[i * 4:(i + 1) * 4])) + [1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    for c in range(4):
        p = max(range(c, 4), key=lambda r: abs(a[r][c]))
        if abs(a[p][c]) < 1e-30:
            raise GlbError("矩阵不可逆")
        a[c], a[p] = a[p], a[c]
        d = a[c][c]
        a[c] = [x / d for x in a[c]]
        for r in range(4):
            if r != c and a[r][c] != 0.0:
                f = a[r][c]
                a[r] = [x - f * y for x, y in zip(a[r], a[c])]
    return [a[i][4 + j] for i in range(4) for j in range(4)]


def mat_det3(m: Sequence[float]) -> float:
    return (m[0] * (m[5] * m[10] - m[6] * m[9]) - m[1] * (m[4] * m[10] - m[6] * m[8])
            + m[2] * (m[4] * m[9] - m[5] * m[8]))


def mat_trs(t: Sequence[float], q: Sequence[float], s: Sequence[float]) -> List[float]:
    """T·R·S，q 为 (x,y,z,w)。"""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    r = [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
         2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
         2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]
    return [r[0] * s[0], r[1] * s[1], r[2] * s[2], t[0],
            r[3] * s[0], r[4] * s[1], r[5] * s[2], t[1],
            r[6] * s[0], r[7] * s[1], r[8] * s[2], t[2],
            0.0, 0.0, 0.0, 1.0]


def gltf_matrix_to_rows(a: Sequence[float]) -> List[float]:
    """glTF 的列主序 16 个数 -> 行主序。"""
    return [a[c * 4 + r] for r in range(4) for c in range(4)]


def rows_to_gltf_matrix(m: Sequence[float]) -> List[float]:
    return [m[r * 4 + c] for c in range(4) for r in range(4)]


def node_local_matrix(node: dict) -> List[float]:
    """glTF 节点的局部矩阵（行主序，仍在 glTF 坐标系里）。"""
    if "matrix" in node:
        if len(node["matrix"]) != 16:
            raise GlbError("节点 matrix 必须是 16 个数")
        return gltf_matrix_to_rows(node["matrix"])
    return mat_trs(node.get("translation", (0, 0, 0)), node.get("rotation", (0, 0, 0, 1)), node.get("scale", (1, 1, 1)))


# ====================================================================== 网格 -> glb（导出方向）
#
# MeshData（Unity 坐标系、纯 Python 数据）：
#   name; positions[(x,y,z)]; normals|None; tangents[(x,y,z,w)]|None; uv0|None; uv1|None; colors[(r,g,b,a) 0..1]|None;
#   bone_indices[(i0..i3)]|None; bone_weights[(w0..w3)]|None; bones[{"name", "bindpose": 行主序16}]; submeshes[[下标...]]
# skeleton：{"nodes": [树根节点...], "joints": [与 bones 一一对应的树节点或 None]}；
#   树节点 {"name", "position", "rotation", "scale", "children": [...]}，变换是 Unity 的局部变换。


LOCATOR_PREFIX = "locator_"


def _tree_world_matrices(skeleton: dict) -> Dict[int, List[float]]:
    """骨架树每个节点（按 id）的 Unity 世界矩阵。"""
    out: Dict[int, List[float]] = {}

    def walk(t, parent):
        m = mat_mul(parent, mat_trs(t["position"], t["rotation"], t["scale"]))
        out[id(t)] = m
        for c in t.get("children", []):
            walk(c, m)

    for r in skeleton["nodes"]:
        walk(r, IDENTITY)
    return out


def mesh_to_glb(md: dict, skeleton: Optional[dict] = None, locators: Optional[Dict[str, Sequence[float]]] = None) -> bytes:
    """MeshData -> glb。locators: {名字: 网格空间位置（Unity 坐标）}，写成场景根下的空节点 `locator_<名字>`。

    定位点节点的位置是它在 glTF 世界里的位置，与蒙皮后顶点所在的世界一致：蒙皮网格的世界位置是
    (关节世界矩阵 × inverseBindMatrix) × 顶点，所以取第 0 个关节算出这个矩阵 C，节点位置 = C × 网格空间位置。
    """
    b = GlbBuilder()
    n = len(md["positions"])
    if n == 0:
        raise GlbError("网格 %r 没有顶点" % md.get("name"))
    attrs: Dict[str, int] = {}
    attrs["POSITION"] = b.add_accessor([flip_vec3(p) for p in md["positions"]], 5126, "VEC3", target=34962, with_bounds=True)
    if md.get("normals"):
        attrs["NORMAL"] = b.add_accessor([flip_vec3(v) for v in md["normals"]], 5126, "VEC3", target=34962)
    if md.get("tangents"):
        attrs["TANGENT"] = b.add_accessor([flip_tangent(v) for v in md["tangents"]], 5126, "VEC4", target=34962)
    if md.get("uv0"):
        attrs["TEXCOORD_0"] = b.add_accessor([flip_uv(v) for v in md["uv0"]], 5126, "VEC2", target=34962)
    if md.get("uv1"):
        attrs["TEXCOORD_1"] = b.add_accessor([flip_uv(v) for v in md["uv1"]], 5126, "VEC2", target=34962)
    if md.get("colors"):
        attrs["COLOR_0"] = b.add_accessor([tuple(c) for c in md["colors"]], 5126, "VEC4", target=34962)
    skinned = bool(md.get("bone_weights")) and bool(md.get("bones"))
    if skinned:
        attrs["JOINTS_0"] = b.add_accessor([tuple(v) for v in md["bone_indices"]], 5123, "VEC4", target=34962)
        attrs["WEIGHTS_0"] = b.add_accessor([tuple(v) for v in md["bone_weights"]], 5126, "VEC4", target=34962)
    prims = []
    idx_type = 5123 if n <= 65535 else 5125
    for sm in md["submeshes"]:
        if len(sm) % 3:
            raise GlbError("子网格下标数不是 3 的倍数")
        flipped = []
        for i in range(0, len(sm), 3):
            flipped.extend(flip_triangle(sm[i], sm[i + 1], sm[i + 2]))
        ai = b.add_accessor(flipped, idx_type, "SCALAR", target=34963)
        prims.append({"attributes": dict(attrs), "indices": ai, "mode": 4})
    b.gltf["meshes"] = [{"name": md.get("name") or "mesh", "primitives": prims}]
    mesh_node = {"name": md.get("name") or "mesh", "mesh": 0}
    scene_nodes = b.gltf["scenes"][0]["nodes"]
    joint_ids: List[int] = []
    if skinned:
        placed: Dict[int, int] = {}

        def emit(t: dict) -> int:
            node = {"name": t["name"]}
            if any(abs(v) > 1e-9 for v in t["position"]):
                node["translation"] = list(flip_vec3(t["position"]))
            if any(abs(a - c) > 1e-9 for a, c in zip(t["rotation"], (0, 0, 0, 1))):
                node["rotation"] = list(flip_quat(t["rotation"]))
            if any(abs(v - 1) > 1e-9 for v in t["scale"]):
                node["scale"] = list(t["scale"])
            i = b.add_node(node)
            placed[id(t)] = i
            kids = [emit(c) for c in t.get("children", [])]
            if kids:
                node["children"] = kids
            return i

        if skeleton:
            for root in skeleton["nodes"]:
                scene_nodes.append(emit(root))
        joints = (skeleton or {}).get("joints") or [None] * len(md["bones"])
        for bone, jt in zip(md["bones"], joints):
            if jt is not None and id(jt) in placed:
                joint_ids.append(placed[id(jt)])
            else:   # 没有预制体信息：平铺在场景根下
                joint_ids.append(b.add_node({"name": bone["name"]}))
                scene_nodes.append(joint_ids[-1])
        ibm = [tuple(rows_to_gltf_matrix(flip_matrix(bone["bindpose"]))) for bone in md["bones"]]
        iba = b.add_accessor(ibm, 5126, "MAT4")
        b.gltf["skins"] = [{"name": md.get("name") or "skin", "joints": joint_ids, "inverseBindMatrices": iba}]
        mesh_node["skin"] = 0
    scene_nodes.append(b.add_node(mesh_node))
    c = IDENTITY
    if locators and skinned:
        jt = ((skeleton or {}).get("joints") or [None])[0]
        world = _tree_world_matrices(skeleton)[id(jt)] if jt is not None and skeleton else IDENTITY
        c = mat_mul(world, md["bones"][0]["bindpose"])
    for lname, lpos in sorted((locators or {}).items()):
        world_pos = (c[0] * lpos[0] + c[1] * lpos[1] + c[2] * lpos[2] + c[3],
                     c[4] * lpos[0] + c[5] * lpos[1] + c[6] * lpos[2] + c[7],
                     c[8] * lpos[0] + c[9] * lpos[1] + c[10] * lpos[2] + c[11])
        scene_nodes.append(b.add_node({"name": LOCATOR_PREFIX + lname, "translation": list(flip_vec3(world_pos))}))
    gltf, binary = b.finish()
    return write_glb(gltf, binary)


# ====================================================================== glb -> 定位点（打包方向）


def _world_fn(gltf: dict):
    nodes = gltf.get("nodes") or []
    parent: Dict[int, int] = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            if isinstance(c, int) and 0 <= c < len(nodes):
                parent[c] = i

    def world(i: int) -> List[float]:
        chain, seen = [], set()
        while i is not None and i not in seen:
            seen.add(i)
            chain.append(i)
            i = parent.get(i)
        m = list(IDENTITY)
        for j in reversed(chain):
            m = mat_mul(m, node_local_matrix(nodes[j]))
        return m

    return world


def mesh_world_matrix(gltf: dict, bin_data: bytes) -> List[float]:
    """网格空间 -> glTF 世界的矩阵 C（行主序）：蒙皮网格取第 0 个关节的 世界矩阵 × inverseBindMatrix，静态网格为单位阵
    （静态网格的节点变换在转 .gfmesh 时已烘进顶点，所以 .gfmesh 的网格空间就是世界）。"""
    world = _world_fn(gltf)
    skins = gltf.get("skins") or []
    for n in gltf.get("nodes") or []:
        if "mesh" in n and n.get("skin") is not None and 0 <= n["skin"] < len(skins):
            skin = skins[n["skin"]]
            if skin.get("joints"):
                ibm0 = (gltf_matrix_to_rows(read_accessor(gltf, bin_data, skin["inverseBindMatrices"])[0])
                        if skin.get("inverseBindMatrices") is not None else IDENTITY)
                return mat_mul(world(skin["joints"][0]), ibm0)
    return list(IDENTITY)


def read_locators(data: bytes) -> Dict[str, Tuple[float, float, float]]:
    """读 glb 里的 `locator_<名字>` 节点，返回 {名字: 网格空间位置（Unity 坐标，与 .gfmesh 的顶点同一空间）}。

    取节点的世界位置（Blender 导出会给场景加整体变换）。网格空间位置 = C^-1 × 世界位置，C 见 mesh_world_matrix。
    没有 locator_ 节点时返回空字典。
    """
    gltf, bin_data = read_glb(data)
    nodes = gltf.get("nodes") or []
    found = {}
    for i, n in enumerate(nodes):
        name = n.get("name") or ""
        if name.startswith(LOCATOR_PREFIX) and len(name) > len(LOCATOR_PREFIX) and "mesh" not in n:
            found[name[len(LOCATOR_PREFIX):]] = i
    if not found:
        return {}
    world = _world_fn(gltf)
    c_inv = mat_inv(mesh_world_matrix(gltf, bin_data))
    out = {}
    for name, i in found.items():
        w = world(i)
        p = (w[3], w[7], w[11])
        p = (c_inv[0] * p[0] + c_inv[1] * p[1] + c_inv[2] * p[2] + c_inv[3],
             c_inv[4] * p[0] + c_inv[5] * p[1] + c_inv[6] * p[2] + c_inv[7],
             c_inv[8] * p[0] + c_inv[9] * p[1] + c_inv[10] * p[2] + c_inv[11])
        out[name] = flip_vec3(p)
    return out
