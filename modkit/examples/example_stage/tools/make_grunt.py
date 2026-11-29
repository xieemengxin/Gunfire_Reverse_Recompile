"""生成"试作兵"的示例模型（assets/grunt）：异色 + 大头。

- 图：以原版 2101 的主贴图（_MainTex）为底，整体换成高饱和异色（本体品红、护盾橙），保留明暗细节与 alpha。
  凡是 `_MainTex` 槽用到的贴图都改（本体 monster_body_2002_1_c、护盾 monster_body_2002_2_c），
  所以主预制体 / 图鉴预制体 / 两种 ragdoll 里的所有材质（2101、2101_model、2101_die、2101_slay、…_shield*）自动一致。
- 网格：读导出的 meshes/*.glb，凡带 `Bip001 Head` 骨骼的蒙皮网格（2101 只有 monster_body_2002_11 一张，主预制体、图鉴、两种 ragdoll
  里的蒙皮身体都是它），把头部骨骼权重 > 0 的顶点绕头部骨骼原点放大：缩放系数 = 1 + (K - 1) * 头骨权重，K = 2.5
  （权重为 1 的顶点放大到 2.5 倍，颈部过渡的顶点按权重渐变，不撕裂）。只改顶点位置：权重、骨骼、法线（均匀缩放不变）、UV 一概不动。
  死亡后的碎尸（2101_Ragdoll）用的是另一套按碎块切开的静态网格，没有蒙皮权重可选，保持原样。

不属于 mod 产物。底图来自 `gfmod export monster 2101 -o <目录>` 或 `python3 modkit/assets/gfassets.py export monster 2101`；用法:

    python3 make_grunt.py [导出目录]
"""
import colorsys
import json
import os
import struct
import sys

from PIL import Image

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "assets")))
from gfassets import glb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)
OUT = os.path.join(MOD, "assets", "grunt")
DEFAULT_SRC = os.path.normpath(os.path.join(MOD, "..", "..", "dev", "build", "assets", "export", "monster_2101"))

HEAD_BONE = "Bip001 Head"
HEAD_SCALE = 2.5
# 贴图文件 -> (色相 0..1, 饱和度 0..1)
TINTS = {"monster_body_2002_1_c.png": (0.88, 0.92),     # 本体：品红
         "monster_body_2002_2_c.png": (0.07, 0.95)}     # 护盾：亮橙
VALUE_FLOOR = 0.25                                       # 最暗处抬到这个亮度，免得异色被压成黑


def tint(img, hue, sat):
    img = img.convert("RGBA")
    r, g, b, a = img.split()
    hsv = Image.merge("RGB", (r, g, b)).convert("HSV")
    _, _, v = hsv.split()
    h = Image.new("L", img.size, int(round(hue * 255)))
    s = Image.new("L", img.size, int(round(sat * 255)))
    v = v.point(lambda x: int(round((VALUE_FLOOR + (1 - VALUE_FLOOR) * x / 255.0) * 255)))
    out = Image.merge("HSV", (h, s, v)).convert("RGB")
    out.putalpha(a)
    return out


def enlarge_head(src, dst):
    """返回 (总顶点数, 头骨权重 > 0 的顶点数, 权重 >= 0.5 的顶点数)；没有头骨时返回 None（不写文件）。"""
    with open(src, "rb") as f:
        gltf, binary = glb.read_glb(f.read())
    if not gltf.get("skins"):
        return None
    skin = gltf["skins"][0]
    names = [gltf["nodes"][j].get("name") for j in skin["joints"]]
    if HEAD_BONE not in names:
        return None
    head = names.index(HEAD_BONE)
    prim = gltf["meshes"][0]["primitives"][0]
    pos_i = prim["attributes"]["POSITION"]
    acc = gltf["accessors"][pos_i]
    bv = gltf["bufferViews"][acc["bufferView"]]
    if bv.get("byteStride"):
        raise SystemExit("POSITION 不是紧密排列，脚本不处理")
    pos = glb.read_accessor(gltf, binary, pos_i)
    joints = glb.read_accessor(gltf, binary, prim["attributes"]["JOINTS_0"])
    weights = glb.read_accessor(gltf, binary, prim["attributes"]["WEIGHTS_0"], as_float=True)
    # 头骨原点（网格空间）= 头骨 inverseBindMatrix 的逆的平移
    ibm = glb.read_accessor(gltf, binary, skin["inverseBindMatrices"])[head]
    inv = glb.mat_inv(glb.gltf_matrix_to_rows(ibm))
    origin = (inv[3], inv[7], inv[11])
    out, touched, dominant = [], 0, 0
    for p, js, ws in zip(pos, joints, weights):
        w = sum(wt for j, wt in zip(js, ws) if j == head)
        if w > 0:
            k = 1.0 + (HEAD_SCALE - 1.0) * min(w, 1.0)
            p = tuple(origin[i] + (p[i] - origin[i]) * k for i in range(3))
            touched += 1
            dominant += w >= 0.5
        out.append(p)
    buf = bytearray(binary)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    buf[start:start + 12 * len(out)] = struct.pack("<%df" % (3 * len(out)), *[x for p in out for x in p])
    acc["min"] = [min(p[i] for p in out) for i in range(3)]
    acc["max"] = [max(p[i] for p in out) for i in range(3)]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(glb.write_glb(gltf, bytes(buf)))
    return len(pos), touched, dominant


def main(src_dir):
    with open(os.path.join(src_dir, "model.json"), encoding="utf-8") as f:
        src = json.load(f)
    doc = {"format": src["format"], "motion": src["motion"], "icon": None, "materials": {}, "textures": {}, "meshes": {}}

    # 贴图：_MainTex 槽用到的、在 TINTS 里的贴图
    tinted = 0
    for mat, entry in sorted(src["materials"].items()):
        rel = entry["textures"].get("_MainTex")
        if rel and os.path.basename(rel) in TINTS:
            doc["materials"][mat] = {"textures": {"_MainTex": rel}}
            doc["textures"][rel] = {"srgb": src["textures"][rel]["srgb"]}
    for rel in sorted(doc["textures"]):
        hue, sat = TINTS[os.path.basename(rel)]
        dst = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tint(Image.open(os.path.join(src_dir, rel)), hue, sat).save(dst)
        tinted += 1
        print("写出", dst)

    # 网格：带头骨的蒙皮网格
    heads = []
    for key, rel in sorted(src["meshes"].items()):
        r = enlarge_head(os.path.join(src_dir, rel), os.path.join(OUT, rel))
        if r is None:
            continue
        doc["meshes"][key] = rel
        heads.append((key, r))
        print("写出", os.path.join(OUT, rel), "（顶点 %d，头骨权重 > 0 的 %d 个，其中 >= 0.5 的 %d 个，放大到 %.1f 倍）" % (r + (HEAD_SCALE,))[:4])

    mj = os.path.join(OUT, "model.json")
    with open(mj, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("写出", mj)
    print("汇总：贴图 %d 张（%d 个材质的 _MainTex 槽），网格 %d 张（头骨 %s）" % (tinted, len(doc["materials"]), len(heads), HEAD_BONE))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC)
