"""生成试作三型的示例图：以原版 1002 的主贴图和图标为底，整体色相旋转并提高饱和度（保留明暗和 alpha）。

不属于 mod 产物。底图来自 `gfmod export weapon 1002 -o <目录>` 或
`python3 modkit/assets/gfassets.py export weapon 1002` 的导出；用法:

    python3 make_proto3.py [导出目录]
"""
import colorsys
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)
DEFAULT_SRC = os.path.normpath(os.path.join(MOD, "..", "..", "dev", "build", "assets", "export", "weapon_1002"))

HUE_SHIFT = 0.30       # 色相旋转（圈的比例），铁骑偏暖色 -> 品红/青色系
SAT_GAIN = 1.5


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


def main(src_dir):
    jobs = [("textures/weapon_1002_c.png", "textures/weapon_1002_c.png"), ("icon.png", "icon.png")]
    for src_rel, dst_rel in jobs:
        dst = os.path.join(MOD, "assets", "proto3", dst_rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        recolor(Image.open(os.path.join(src_dir, src_rel))).save(dst)
        print("写出", dst)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC)
