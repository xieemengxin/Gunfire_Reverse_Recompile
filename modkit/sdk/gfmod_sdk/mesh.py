"""glb -> .gfmesh：作者在 Blender 里改完导出的 glb，打包时转成加载器易读的二进制（格式见 modkit/docs/gfmesh_format.md）。

只依赖标准库；glb 的读取与坐标系转换复用 modkit/assets/gfassets/glb.py（不会导入 UnityPy）。
"""
import math
import os
import struct
import sys

from .errors import BuildError

MAGIC = b"GFMESH1\x00"
F_NORMAL, F_TANGENT, F_UV0, F_UV1, F_COLOR, F_SKIN = 1, 2, 4, 8, 16, 32
MAX_BONES = 65535


class MeshError(BuildError):
    pass


def _load_glb():
    here = os.path.dirname(os.path.abspath(__file__))
    assets = os.path.normpath(os.path.join(here, "..", "..", "assets"))
    if os.path.isdir(os.path.join(assets, "gfassets")) and assets not in sys.path:
        sys.path.insert(0, assets)
    from gfassets import glb
    return glb


glb = _load_glb()


# ====================================================================== glb -> MeshData（Unity 坐标系）

def _node_tables(gltf):
    nodes = gltf.get("nodes") or []
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            if not isinstance(c, int) or not 0 <= c < len(nodes):
                raise MeshError("节点 %d 的 children 引用了不存在的节点 %r" % (i, c))
            parent[c] = i
    return nodes, parent


def _world_matrix(nodes, parent, i):
    chain = []
    seen = set()
    while i is not None:
        if i in seen:
            raise MeshError("节点层级里有环")
        seen.add(i)
        chain.append(i)
        i = parent.get(i)
    m = list(glb.IDENTITY)
    for i in reversed(chain):
        m = glb.mat_mul(m, glb.node_local_matrix(nodes[i]))
    return m


def _scene_node_ids(gltf, nodes, parent):
    """场景里可达的节点编号。"""
    scenes = gltf.get("scenes")
    if scenes:
        roots = scenes[gltf.get("scene", 0)].get("nodes", [])
    else:
        roots = [i for i in range(len(nodes)) if i not in parent]
    out, stack, seen = [], list(roots), set()
    while stack:
        i = stack.pop()
        if i in seen:
            continue
        seen.add(i)
        out.append(i)
        stack.extend(nodes[i].get("children", []))
    return sorted(out)


def _acc(gltf, bin_data, idx, as_float=False):
    try:
        return glb.read_accessor(gltf, bin_data, idx, as_float=as_float)
    except glb.GlbError as e:
        raise MeshError(str(e))


def _vec_attr(gltf, bin_data, prim, name, ncomp):
    if name not in prim["attributes"]:
        return None
    vals = _acc(gltf, bin_data, prim["attributes"][name], as_float=True)
    if vals and (not isinstance(vals[0], tuple) or len(vals[0]) != ncomp):
        raise MeshError("属性 %s 的类型不对（需要 %d 分量）" % (name, ncomp))
    return vals


def _influences(gltf, bin_data, prim, n):
    """每顶点的 [(骨骼下标, 权重)]（JOINTS_0.. / WEIGHTS_0.. 全部合并），丢掉 0 权重。"""
    attrs = prim["attributes"]
    sets = []
    k = 0
    while "JOINTS_%d" % k in attrs:
        if "WEIGHTS_%d" % k not in attrs:
            raise MeshError("有 JOINTS_%d 但没有 WEIGHTS_%d" % (k, k))
        j = _acc(gltf, bin_data, attrs["JOINTS_%d" % k])
        acc = gltf["accessors"][attrs["WEIGHTS_%d" % k]]
        w = _acc(gltf, bin_data, attrs["WEIGHTS_%d" % k], as_float=True)
        if acc["componentType"] != 5126 and not acc.get("normalized"):
            div = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0, 5125: 4294967295.0}[acc["componentType"]]
            w = [tuple(x / div for x in t) for t in w]
        if len(j) != n or len(w) != n:
            raise MeshError("JOINTS_%d / WEIGHTS_%d 的数量与顶点数不一致" % (k, k))
        sets.append((j, w))
        k += 1
    out = []
    for v in range(n):
        inf = []
        for j, w in sets:
            for a, b in zip(j[v], w[v]):
                if b > 0.0:
                    inf.append((a, b))
        out.append(inf)
    return out


def _skin_of(inf_list, nbones):
    """每顶点取最大的 4 个影响并归一化；没有任何权重的顶点绑到骨骼 0。返回 (indices, weights)。"""
    idx_out, w_out = [], []
    for v, infl in enumerate(inf_list):
        inf = infl
        for a, _ in inf:
            if a >= nbones:
                raise MeshError("顶点 %d 引用了不存在的骨骼 %d（skin 只有 %d 个关节）" % (v, a, nbones))
        if len(inf) > 4:
            inf = sorted(inf, key=lambda t: -t[1])[:4]
        s = sum(w for _, w in inf)
        if s <= 0.0:
            inf, s = [(0, 1.0)], 1.0
        ids = [a for a, _ in inf] + [0] * (4 - len(inf))
        ws = [w / s for _, w in inf] + [0.0] * (4 - len(inf))
        idx_out.append(tuple(ids))
        w_out.append(tuple(ws))
    return idx_out, w_out


def _normalized(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n) if n > 0 else v


def _xform_point(m, p):
    return (m[0] * p[0] + m[1] * p[1] + m[2] * p[2] + m[3],
            m[4] * p[0] + m[5] * p[1] + m[6] * p[2] + m[7],
            m[8] * p[0] + m[9] * p[1] + m[10] * p[2] + m[11])


def _xform_dir(m, d):
    return (m[0] * d[0] + m[1] * d[1] + m[2] * d[2],
            m[4] * d[0] + m[5] * d[1] + m[6] * d[2],
            m[8] * d[0] + m[9] * d[1] + m[10] * d[2])


def _normal_matrix(m):
    """法线用的逆转置 3x3，放进 16 元素行主序里（只用前 3x3）。"""
    inv = glb.mat_inv(m)
    return [inv[0], inv[4], inv[8], 0, inv[1], inv[5], inv[9], 0, inv[2], inv[6], inv[10], 0, 0, 0, 0, 1]


def glb_to_meshdata(data):
    """glb 字节 -> MeshData 字典（Unity 坐标系；结构见 gfmesh_format.md 与 glb.py 注释）。"""
    try:
        gltf, bin_data = glb.read_glb(data)
    except glb.GlbError as e:
        raise MeshError(str(e))
    nodes, parent = _node_tables(gltf)
    ids = _scene_node_ids(gltf, nodes, parent)
    mesh_nodes = [i for i in ids if "mesh" in nodes[i]]
    if not mesh_nodes:
        raise MeshError("glb 里没有网格节点")
    if len(mesh_nodes) > 1:
        raise MeshError("glb 里有 %d 个网格节点（%s），一个 .glb 只能放一个网格；请在 Blender 里先合并成一个对象再导出"
                        % (len(mesh_nodes), "、".join(repr(nodes[i].get("name", i)) for i in mesh_nodes)))
    ni = mesh_nodes[0]
    node = nodes[ni]
    meshes = gltf.get("meshes") or []
    if not isinstance(node["mesh"], int) or not 0 <= node["mesh"] < len(meshes):
        raise MeshError("网格节点引用了不存在的 mesh")
    mesh = meshes[node["mesh"]]
    prims = mesh.get("primitives") or []
    if not prims:
        raise MeshError("网格没有 primitive")

    # ---- 逐 primitive 读取；共享同一组属性 accessor 的 primitive 共用一份顶点
    blocks, block_of = [], {}
    submeshes = []
    names = ("normals", "tangents", "uv0", "uv1", "colors")
    for pi, prim in enumerate(prims):
        if prim.get("mode", 4) != 4:
            raise MeshError("primitive %d 不是三角形列表（mode=%r）" % (pi, prim.get("mode")))
        if prim.get("targets") or mesh.get("weights"):
            raise MeshError("不支持形态键（morph target）；请在导出 glb 时关闭形态键，或先应用/删除形态键")
        if "extensions" in prim and "KHR_draco_mesh_compression" in prim["extensions"]:
            raise MeshError("不支持 Draco 压缩；请在导出 glb 时关闭压缩")
        attrs = prim.get("attributes", {})
        if "POSITION" not in attrs:
            raise MeshError("primitive %d 缺少 POSITION" % pi)
        key = tuple(sorted(attrs.items()))
        if key not in block_of:
            pos = _vec_attr(gltf, bin_data, prim, "POSITION", 3)
            blk = {"base": sum(len(b["pos"]) for b in blocks), "pos": pos}
            blk["normals"] = _vec_attr(gltf, bin_data, prim, "NORMAL", 3)
            blk["tangents"] = _vec_attr(gltf, bin_data, prim, "TANGENT", 4)
            blk["uv0"] = _vec_attr(gltf, bin_data, prim, "TEXCOORD_0", 2)
            blk["uv1"] = _vec_attr(gltf, bin_data, prim, "TEXCOORD_1", 2)
            col = None
            if "COLOR_0" in attrs:
                col = _acc(gltf, bin_data, attrs["COLOR_0"], as_float=True)
                if col and len(col[0]) == 3:
                    col = [c + (1.0,) for c in col]
                elif col and len(col[0]) != 4:
                    raise MeshError("COLOR_0 必须是 VEC3 或 VEC4")
            blk["colors"] = col
            for nm in names:
                if blk[nm] is not None and len(blk[nm]) != len(pos):
                    raise MeshError("属性 %s 的数量与顶点数不一致" % nm)
            blk["inf"] = _influences(gltf, bin_data, prim, len(pos)) if "JOINTS_0" in attrs else None
            block_of[key] = len(blocks)
            blocks.append(blk)
        blk = blocks[block_of[key]]
        n = len(blk["pos"])
        if "indices" in prim:
            idx = _acc(gltf, bin_data, prim["indices"])
        else:
            idx = list(range(n))
        if len(idx) % 3:
            raise MeshError("primitive %d 的下标数 %d 不是 3 的倍数" % (pi, len(idx)))
        if idx and (max(idx) >= n):
            raise MeshError("primitive %d 的下标 %d 超出顶点数 %d" % (pi, max(idx), n))
        submeshes.append([blk["base"] + i for i in idx])

    for nm in names + ("inf",):
        have = [b[nm] is not None for b in blocks]
        if any(have) and not all(have):
            label = {"inf": "蒙皮权重", "normals": "法线", "tangents": "切线", "uv0": "UV0", "uv1": "UV1", "colors": "顶点色"}[nm]
            raise MeshError("各 primitive 的属性不一致：只有部分 primitive 有%s（导出时请保证每个材质的网格都带有）" % label)
    if not blocks[0]["normals"]:
        raise MeshError("glb 里没有法线（NORMAL）。请在导出 glb 时勾选法线（Blender：导出对话框 Data > Mesh > Normals）")

    def cat(nm):
        if blocks[0][nm] is None:
            return None
        return [x for b in blocks for x in b[nm]]

    pos, normals, tangents = cat("pos"), cat("normals"), cat("tangents")
    uv0, uv1, colors = cat("uv0"), cat("uv1"), cat("colors")
    skinned = blocks[0]["inf"] is not None
    if skinned and node.get("skin") is None:
        raise MeshError("网格带有 JOINTS/WEIGHTS，但网格节点没有 skin")

    md = {"name": mesh.get("name") or node.get("name") or "mesh", "bones": []}
    if skinned:
        skins = gltf.get("skins") or []
        if not isinstance(node["skin"], int) or not 0 <= node["skin"] < len(skins):
            raise MeshError("网格节点引用了不存在的 skin")
        skin = skins[node["skin"]]
        joints = skin.get("joints") or []
        if not joints:
            raise MeshError("skin 没有关节")
        if len(joints) > MAX_BONES:
            raise MeshError("关节数 %d 超过上限 %d" % (len(joints), MAX_BONES))
        if skin.get("inverseBindMatrices") is not None:
            ibm = _acc(gltf, bin_data, skin["inverseBindMatrices"])
            if len(ibm) != len(joints):
                raise MeshError("inverseBindMatrices 数量 %d 与关节数 %d 不一致" % (len(ibm), len(joints)))
        else:
            ibm = [tuple(glb.rows_to_gltf_matrix(glb.IDENTITY))] * len(joints)
        seen = set()
        for ji, (j, m) in enumerate(zip(joints, ibm)):
            if not isinstance(j, int) or not 0 <= j < len(nodes):
                raise MeshError("skin 的关节 %r 不存在" % (j,))
            name = nodes[j].get("name") or "joint_%d" % j
            if name in seen:
                raise MeshError("骨骼名重复: %r（加载时按名字对应骨骼，必须唯一）" % name)
            if len(name.encode("utf-8")) > 65535:
                raise MeshError("骨骼名过长")
            seen.add(name)
            md["bones"].append({"name": name, "bindpose": glb.flip_matrix(glb.gltf_matrix_to_rows(m))})
        inf = [x for b in blocks for x in b["inf"]]
        md["bone_indices"], md["bone_weights"] = _skin_of(inf, len(joints))
        # glTF：蒙皮网格忽略网格节点自身的变换
    else:
        md["bone_indices"] = md["bone_weights"] = None
        w = _world_matrix(nodes, parent, ni)
        if w != glb.IDENTITY:
            nm = _normal_matrix(w)
            pos = [_xform_point(w, p) for p in pos]
            normals = [_normalized(_xform_dir(nm, v)) for v in normals]
            if tangents:
                tangents = [_normalized(_xform_dir(w, t[:3])) + (t[3],) for t in tangents]
            if glb.mat_det3(w) < 0:     # 镜像变换会翻转朝向
                for sm in submeshes:
                    for i in range(0, len(sm), 3):
                        sm[i + 1], sm[i + 2] = sm[i + 2], sm[i + 1]
                if tangents:
                    tangents = [(t[0], t[1], t[2], -t[3]) for t in tangents]

    md["positions"] = [glb.flip_vec3(p) for p in pos]
    md["normals"] = [glb.flip_vec3(v) for v in normals]
    md["tangents"] = [glb.flip_tangent(t) for t in tangents] if tangents else None
    md["uv0"] = [glb.flip_uv(u) for u in uv0] if uv0 else None
    md["uv1"] = [glb.flip_uv(u) for u in uv1] if uv1 else None
    md["colors"] = colors
    md["submeshes"] = []
    for sm in submeshes:
        out = []
        for i in range(0, len(sm), 3):
            out.extend(glb.flip_triangle(sm[i], sm[i + 1], sm[i + 2]))
        md["submeshes"].append(out)
    return md


# ====================================================================== gfmesh 读写

def _q8(x):
    return max(0, min(255, int(round(x * 255.0))))


def write_gfmesh(md):
    n = len(md["positions"])
    skinned = bool(md.get("bone_weights"))
    flags = 0
    for key, bit in (("normals", F_NORMAL), ("tangents", F_TANGENT), ("uv0", F_UV0), ("uv1", F_UV1), ("colors", F_COLOR)):
        if md.get(key):
            flags |= bit
    if skinned:
        flags |= F_SKIN
    bones = md.get("bones") or [] if skinned else []
    out = [MAGIC, struct.pack("<4I", n, flags, len(md["submeshes"]), len(bones))]

    def floats(vals):
        flat = [x for v in vals for x in v]
        out.append(struct.pack("<%df" % len(flat), *flat))

    floats(md["positions"])
    if flags & F_NORMAL:
        floats(md["normals"])
    if flags & F_TANGENT:
        floats(md["tangents"])
    if flags & F_UV0:
        floats(md["uv0"])
    if flags & F_UV1:
        floats(md["uv1"])
    if flags & F_COLOR:
        out.append(bytes(_q8(x) for c in md["colors"] for x in c))
    if skinned:
        rec = struct.Struct("<4H4f")
        for ids, ws in zip(md["bone_indices"], md["bone_weights"]):
            out.append(rec.pack(*ids, *ws))
        for b in bones:
            name = b["name"].encode("utf-8")
            out.append(struct.pack("<H", len(name)) + name + struct.pack("<16f", *b["bindpose"]))
    for sm in md["submeshes"]:
        out.append(struct.pack("<I%dI" % len(sm), len(sm), *sm))
    return b"".join(out)


def read_gfmesh(path):
    """读 .gfmesh 成字典（键同 MeshData，另有 flags、vertex_count）；颜色返回 0..1 的 k/255。供测试用。"""
    with open(path, "rb") as f:
        data = f.read()
    return parse_gfmesh(data)


def parse_gfmesh(data):
    if data[:8] != MAGIC:
        raise MeshError("不是 gfmesh（魔数不对）")
    n, flags, nsub, nbone = struct.unpack_from("<4I", data, 8)
    pos = 24

    def take(fmt_count, size_each):
        nonlocal pos
        nb = fmt_count * size_each
        if pos + nb > len(data):
            raise MeshError("gfmesh 被截断")
        chunk = data[pos:pos + nb]
        pos += nb
        return chunk

    def vecs(k):
        vals = struct.unpack("<%df" % (n * k), take(n * k, 4))
        return [tuple(vals[i * k:(i + 1) * k]) for i in range(n)]

    md = {"flags": flags, "vertex_count": n, "positions": vecs(3)}
    md["normals"] = vecs(3) if flags & F_NORMAL else None
    md["tangents"] = vecs(4) if flags & F_TANGENT else None
    md["uv0"] = vecs(2) if flags & F_UV0 else None
    md["uv1"] = vecs(2) if flags & F_UV1 else None
    if flags & F_COLOR:
        raw = take(n * 4, 1)
        md["colors"] = [tuple(raw[i * 4 + k] / 255.0 for k in range(4)) for i in range(n)]
    else:
        md["colors"] = None
    md["bone_indices"] = md["bone_weights"] = None
    md["bones"] = []
    if flags & F_SKIN:
        rec = struct.Struct("<4H4f")
        ids, ws = [], []
        for i in range(n):
            v = rec.unpack(take(1, rec.size))
            ids.append(v[:4])
            ws.append(v[4:])
        md["bone_indices"], md["bone_weights"] = ids, ws
        for _ in range(nbone):
            (ln,) = struct.unpack("<H", take(1, 2))
            name = take(ln, 1).decode("utf-8")
            md["bones"].append({"name": name, "bindpose": list(struct.unpack("<16f", take(16, 4)))})
    md["submeshes"] = []
    for _ in range(nsub):
        (cnt,) = struct.unpack("<I", take(1, 4))
        md["submeshes"].append(list(struct.unpack("<%dI" % cnt, take(cnt, 4))))
    if pos != len(data):
        raise MeshError("gfmesh 末尾有多余数据")
    return md


def glb_to_gfmesh(data):
    try:
        return write_gfmesh(glb_to_meshdata(data))
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, struct.error) as e:
        if isinstance(e, MeshError):
            raise
        raise MeshError("glb 结构不合法（%s: %s）" % (type(e).__name__, e))
