"""第三人称身体的"构建规格"（body spec）读写，供人偶生成脚本、Blender 改绑脚本与 Unity 构建脚本（GFModHeroBodyBuild.cs）共用。

只依赖标准库（Blender 自带的 Python 也能 import）。坐标一律 Unity（左手系，y 上，角色朝 +z，+x 是角色右侧），
四元数 [x, y, z, w]，世界 = 父 × 局部。

规格目录：
  body.json   骨架（每骨局部 TRS，局部旋转 = 模板绑定姿势）、网格元信息、材质、骨盆高度
  mesh.bin    顶点数据（小端）：float32 pos[3n] nrm[3n] uv[2n]，int32 boneIndex[4n]，float32 boneWeight[4n]，int32 indices[...]
              顶点在"模型空间"（Animator 节点局部；All_Root 在原点、绕 Z -90°），即绑定姿势下的位置
  <材质>.png  贴图
另外两份由别的步骤写入：layout.json（gfassets.herobody template 的 layout 段）、clips/manifest.json（gfassets.herobody clips）。
"""
from __future__ import annotations

import json
import math
import os
import struct
import zlib
from typing import Dict, List, Sequence, Tuple


# ---------------------------------------------------------------- 四元数
def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def qnorm(q):
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return [v / n for v in q]


def qinv(q):
    x, y, z, w = qnorm(q)
    return [-x, -y, -z, w]


def qrot(q, v):
    x, y, z, w = qnorm(q)
    vx, vy, vz = v
    tx = 2 * (y * vz - z * vy)
    ty = 2 * (z * vx - x * vz)
    tz = 2 * (x * vy - y * vx)
    return [vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx)]


def add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def mul(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def norm(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = norm(a) or 1.0
    return [a[0] / n, a[1] / n, a[2] / n]


def world_transforms(bones: Sequence[dict]) -> List[Tuple[List[float], List[float]]]:
    """bones: [{parent: 下标（-1/None 为根）, pos, rot}]，父在子前 -> [(世界位置, 世界旋转)]（模型空间，忽略缩放）。"""
    out = []
    for b in bones:
        p = b.get("parent")
        if p is None or p < 0:
            out.append((list(b["pos"]), qnorm(b["rot"])))
        else:
            pp, pr = out[p]
            out.append((add(pp, qrot(pr, b["pos"])), qnorm(qmul(pr, b["rot"]))))
    return out


# ---------------------------------------------------------------- 网格累加器
class MeshBuilder:
    """按"顶点 + 4 骨权重"累积三角形；add_tri 按给定的外法线自动定绕序（Unity：cross(b-a, c-a) 指向外侧为正面）。"""

    def __init__(self):
        self.pos: List[List[float]] = []
        self.nrm: List[List[float]] = []
        self.uv: List[List[float]] = []
        self.bidx: List[List[int]] = []
        self.bw: List[List[float]] = []
        self.idx: List[int] = []

    def vertex(self, p, n, uv, bones: Sequence[Tuple[int, float]]) -> int:
        bs = sorted(bones, key=lambda x: -x[1])[:4]
        tot = sum(w for _, w in bs) or 1.0
        bi = [b for b, _ in bs] + [0] * (4 - len(bs))
        bw = [w / tot for _, w in bs] + [0.0] * (4 - len(bs))
        self.pos.append([float(v) for v in p])
        self.nrm.append([float(v) for v in n])
        self.uv.append([float(v) for v in uv])
        self.bidx.append(bi)
        self.bw.append(bw)
        return len(self.pos) - 1

    def tri(self, a: int, b: int, c: int, outward=None):
        if outward is not None:
            pa, pb, pc = self.pos[a], self.pos[b], self.pos[c]
            if dot(cross(sub(pb, pa), sub(pc, pa)), outward) < 0:
                b, c = c, b
        self.idx += [a, b, c]

    @property
    def vertex_count(self) -> int:
        return len(self.pos)


def write_spec(outdir: str, body: dict, mesh: MeshBuilder, textures: Dict[str, Tuple[int, int, bytes]]) -> str:
    """写 body.json、mesh.bin 与贴图（{文件名: (宽, 高, RGBA 字节)}）。body["mesh"] 的计数由这里补。

    body["materials"][i]：name、texture（_MainTex）；可选 textures（[{slot, file}]，其余贴图槽，如 _EmissionMap，文件已在规格目录里）、
    shader（缺省游戏角色 shader；mod 自带的另在 body["shader_sources"] 列源文件）、colors（[{name, value}]）、floats（[{name, value}]）、keywords。
    构建入口 GFModHeroBodyBuild 按 GFModMaterials 的规则建材质（接了 _EmissionMap 自动开 _EMISSION 等）。"""
    os.makedirs(outdir, exist_ok=True)
    n = mesh.vertex_count
    with open(os.path.join(outdir, "mesh.bin"), "wb") as f:
        f.write(struct.pack("<%df" % (3 * n), *[v for p in mesh.pos for v in p]))
        f.write(struct.pack("<%df" % (3 * n), *[v for p in mesh.nrm for v in p]))
        f.write(struct.pack("<%df" % (2 * n), *[v for p in mesh.uv for v in p]))
        f.write(struct.pack("<%di" % (4 * n), *[v for p in mesh.bidx for v in p]))
        f.write(struct.pack("<%df" % (4 * n), *[v for p in mesh.bw for v in p]))
        f.write(struct.pack("<%di" % len(mesh.idx), *mesh.idx))
    body["mesh"].update({"file": "mesh.bin", "vertexCount": n, "indexCounts": [len(mesh.idx)]})
    for name, (w, h, rgba) in textures.items():
        with open(os.path.join(outdir, name), "wb") as f:
            f.write(png_bytes(w, h, rgba))
    # 材质的其余贴图槽（textures: [{slot, file}]，例如 _EmissionMap）：只接规格目录里存在的文件，没有的去掉并提示
    for m in body.get("materials", []):
        keep = []
        for t in m.get("textures") or []:
            if os.path.isfile(os.path.join(outdir, t["file"])):
                keep.append(t)
            else:
                print("bodyspec: 材质 %s 的 %s 贴图 %s 不存在，不接" % (m["name"], t["slot"], t["file"]))
        if "textures" in m:
            m["textures"] = keep
    path = os.path.join(outdir, "body.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    return path


def read_mesh_bin(path: str, vertex_count: int, index_counts: Sequence[int]) -> dict:
    n = vertex_count
    with open(path, "rb") as f:
        data = f.read()
    off = 0

    def take(fmt_char, count):
        nonlocal off
        size = struct.calcsize("<%d%s" % (count, fmt_char))
        v = struct.unpack_from("<%d%s" % (count, fmt_char), data, off)
        off += size
        return list(v)
    pos = take("f", 3 * n); nrm = take("f", 3 * n); uv = take("f", 2 * n)
    bidx = take("i", 4 * n); bw = take("f", 4 * n)
    subs = [take("i", c) for c in index_counts]
    if off != len(data):
        raise ValueError("mesh.bin 长度不对：读了 %d，文件 %d" % (off, len(data)))
    return {"pos": [pos[i * 3:i * 3 + 3] for i in range(n)], "nrm": [nrm[i * 3:i * 3 + 3] for i in range(n)],
            "uv": [uv[i * 2:i * 2 + 2] for i in range(n)], "bidx": [bidx[i * 4:i * 4 + 4] for i in range(n)],
            "bw": [bw[i * 4:i * 4 + 4] for i in range(n)], "subs": subs}


# ---------------------------------------------------------------- 贴图
def png_bytes(w: int, h: int, rgba: bytes) -> bytes:
    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def palette_texture(colors: Sequence[Sequence[float]], cell: int = 8) -> Tuple[int, int, bytes, List[List[float]]]:
    """横排色块贴图：返回 (宽, 高, RGBA, 每个颜色的 UV 中心)。Unity 里按 Point 过滤、不要 mipmap 导入（构建脚本这么设）。"""
    w, h = cell * len(colors), cell
    px = bytearray()
    for _y in range(h):
        for x in range(w):
            c = colors[x // cell]
            px += bytes(int(round(max(0.0, min(1.0, v)) * 255)) for v in (list(c) + [1.0])[:4])
    uvs = [[(i + 0.5) / len(colors), 0.5] for i in range(len(colors))]
    return w, h, bytes(px), uvs
