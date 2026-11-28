"""生成试作三型的示例资源：

- 图：以原版 1002 的主贴图和图标为底，整体色相旋转并提高饱和度（保留明暗和 alpha）。
- 网格：读导出的 meshes/weapon_1002.glb，把枪管方向上最前端 15% 的顶点沿枪管轴再向前推，使整支枪长度增加 30%
  （只改顶点位置，蒙皮权重、骨骼、法线等一概不动），写到 assets/proto3/meshes/weapon_1002.glb；
  glb 里的枪口定位点（locator_muzzle）同方向挪同样距离，打包时自动换算成各预制体里 muzzle 节点的新位置。

不属于 mod 产物。底图来自 `gfmod export weapon 1002 -o <目录>` 或
`python3 modkit/assets/gfassets.py export weapon 1002` 的导出；用法:

    python3 make_proto3.py [导出目录]
"""
import json
import os
import struct
import sys

from PIL import Image

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "assets")))
from gfassets import glb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)
DEFAULT_SRC = os.path.normpath(os.path.join(MOD, "..", "..", "dev", "build", "assets", "export", "weapon_1002"))

HUE_SHIFT = 0.30       # 色相旋转（圈的比例），铁骑偏暖色 -> 品红/青色系
SAT_GAIN = 1.5
FRONT_FRACTION = 0.15   # 取枪管方向上最前端 15% 的顶点
STRETCH = 0.30          # 整支枪沿枪管方向增长 30%


def recolor(img):
    img = img.convert("RGBA")
    r, g, b, a = img.split()
    hsv = Image.merge("RGB", (r, g, b)).convert("HSV")
    h, s, v = hsv.split()
    shift = int(round(HUE_SHIFT * 255))
    h = h.point(lambda x: (x + shift) % 256)
    s = s.point(lambda x: min(255, int(x * SAT_GAIN + 40)))
    out = Image.merge("HSV", (h, s, v)).convert("RGB")
    out.putalpha(a)
    return out


def stretch_barrel(src_dir, dst):
    with open(os.path.join(src_dir, "meshes", "weapon_1002.glb"), "rb") as f:
        gltf, binary = glb.read_glb(f.read())
    prim = gltf["meshes"][0]["primitives"][0]
    acc_i = prim["attributes"]["POSITION"]
    acc = gltf["accessors"][acc_i]
    bv = gltf["bufferViews"][acc["bufferView"]]
    if bv.get("byteStride"):
        raise SystemExit("POSITION 不是紧密排列，脚本不处理")
    pos = glb.read_accessor(gltf, binary, acc_i)
    lo = [min(p[i] for p in pos) for i in range(3)]
    hi = [max(p[i] for p in pos) for i in range(3)]
    axis = max(range(3), key=lambda i: hi[i] - lo[i])           # 包围盒最长轴 = 枪管轴
    length = hi[axis] - lo[axis]
    muzzle = glb.flip_vec3(glb.read_locators(glb.write_glb(gltf, binary))["muzzle"])   # 导出的 glb 里的定位点（glTF 网格空间）
    sign = 1.0 if muzzle[axis] - (lo[axis] + hi[axis]) / 2 > 0 else -1.0     # 枪口在轴的哪一端，哪一端就是“前”
    cut = (hi[axis] - FRONT_FRACTION * length) if sign > 0 else (lo[axis] + FRONT_FRACTION * length)
    push = sign * STRETCH * length
    out, moved = [], 0
    for p in pos:
        front = p[axis] >= cut if sign > 0 else p[axis] <= cut
        if front:
            p = tuple(p[i] + (push if i == axis else 0.0) for i in range(3))
            moved += 1
        out.append(p)
    # 定位点跟着前端一起前移：网格空间位移 -> 世界位移（乘 C），加到 locator_muzzle 节点上
    delta = [push if i == axis else 0.0 for i in range(3)]
    c = glb.mesh_world_matrix(gltf, binary)
    loc = next(n for n in gltf["nodes"] if n.get("name") == glb.LOCATOR_PREFIX + "muzzle")
    loc["translation"] = [loc["translation"][r] + sum(c[r * 4 + k] * delta[k] for k in range(3)) for r in range(3)]
    buf = bytearray(binary)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    buf[start:start + 12 * len(out)] = struct.pack("<%df" % (3 * len(out)), *[x for p in out for x in p])
    acc["min"] = [min(p[i] for p in out) for i in range(3)]
    acc["max"] = [max(p[i] for p in out) for i in range(3)]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(glb.write_glb(gltf, bytes(buf)))
    print("枪口定位点移到", [round(x, 4) for x in glb.read_locators(glb.write_glb(gltf, bytes(buf)))["muzzle"]])
    print("写出", dst, "（轴 %s，前端 %d/%d 个顶点前移 %.3f）" % ("xyz"[axis], moved, len(out), push))


def main(src_dir):
    jobs = [("textures/weapon_1002_c.png", "textures/weapon_1002_c.png"), ("icon.png", "icon.png")]
    for src_rel, dst_rel in jobs:
        dst = os.path.join(MOD, "assets", "proto3", dst_rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        recolor(Image.open(os.path.join(src_dir, src_rel))).save(dst)
        print("写出", dst)
    stretch_barrel(src_dir, os.path.join(MOD, "assets", "proto3", "meshes", "weapon_1002.glb"))
    # model.json：定位点换算关系取自导出的 model.json（不再手写 nodes）；其余内容保持
    mj = os.path.join(MOD, "assets", "proto3", "model.json")
    with open(mj, encoding="utf-8") as f:
        doc = json.load(f)
    with open(os.path.join(src_dir, "model.json"), encoding="utf-8") as f:
        doc["locators"] = {"muzzle": json.load(f)["locators"]["muzzle"]}
    doc.pop("nodes", None)
    with open(mj, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("更新", mj)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC)
