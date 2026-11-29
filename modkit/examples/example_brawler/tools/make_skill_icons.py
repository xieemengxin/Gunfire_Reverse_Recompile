"""拳师各技能的图标（程序生成，原创几何图形）：深色圆角底 + 橙色图形。输出到 assets/icons/skills/<技能号>.png（128²）。

  9090 拳法形态：拳套 + 环    9091 手炮：炮口 + 三道弹线    9081 崩拳：向前的冲击楔形
  9082 砸地：下砸箭头 + 地面冲击弧    9083 冲天拳：向上的拳与升空线    9084 毁天灭地：俯冲星爆
用法：python3 make_skill_icons.py [输出目录]（需要 Pillow）。游戏的技能栏、选人 / 背包技能页都用这些图（icondata 行由加载器补）。
"""
import math
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "icons", "skills")
SIZE = 128
SS = 4
ORANGE = (247, 121, 26, 255)
ORANGE_L = (255, 186, 110, 255)
BG0 = (30, 33, 40, 255)
BG1 = (58, 44, 36, 255)
EDGE = (96, 70, 50, 255)


def canvas():
    S = SIZE * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = 22 * SS
    # 竖直渐变底：逐行画，再用圆角遮罩裁
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        gd.line([(0, y), (S, y)], fill=tuple(int(BG0[i] * (1 - t) + BG1[i] * t) for i in range(3)) + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([2 * SS, 2 * SS, S - 2 * SS, S - 2 * SS], r, fill=255)
    im.paste(grad, (0, 0), mask)
    d.rounded_rectangle([2 * SS, 2 * SS, S - 2 * SS, S - 2 * SS], r, outline=EDGE, width=3 * SS)
    return im, d


def P(x, y):
    return (x * SS, y * SS)


def poly(d, pts, fill=ORANGE):
    d.polygon([P(x, y) for x, y in pts], fill=fill)


def line(d, a, b, w, fill=ORANGE):
    d.line([P(*a), P(*b)], fill=fill, width=int(w * SS))


def fist(d, cx, cy, s, fill=ORANGE):
    """方块拳套：拳身 + 四个指节 + 护腕。"""
    d.rounded_rectangle([P(cx - 18 * s, cy - 14 * s), P(cx + 18 * s, cy + 16 * s)], int(6 * s * SS), fill=fill)
    for i in range(4):
        x0 = cx - 18 * s + i * 9 * s
        d.rounded_rectangle([P(x0 + 1 * s, cy - 22 * s), P(x0 + 8 * s, cy - 12 * s)], int(2 * s * SS), fill=ORANGE_L)
    d.rectangle([P(cx - 14 * s, cy + 16 * s), P(cx + 14 * s, cy + 26 * s)], fill=(120, 60, 20, 255))


def icon_stance(d):
    fist(d, 64, 66, 1.2)
    d.ellipse([P(18, 18), P(110, 110)], outline=ORANGE_L, width=4 * SS)


def icon_cannon(d):
    d.ellipse([P(22, 46), P(58, 82)], fill=ORANGE)
    d.ellipse([P(31, 55), P(49, 73)], fill=(20, 20, 24, 255))
    for k, dy in enumerate((-16, 0, 16)):
        line(d, (62, 64 + dy * 0.4), (108, 64 + dy * 1.4), 5 - k % 2)


def icon_punch(d):
    poly(d, [(18, 48), (70, 48), (70, 34), (112, 64), (70, 94), (70, 80), (18, 80)])
    for y in (40, 64, 88):
        line(d, (8, y), (22, y), 4, ORANGE_L)


def icon_slam(d):
    poly(d, [(50, 14), (78, 14), (78, 52), (96, 52), (64, 84), (32, 52), (50, 52)])
    d.arc([P(14, 78), P(114, 122)], 190, 350, fill=ORANGE_L, width=5 * SS)
    for a in (-60, -30, 0, 30, 60):
        r = math.radians(a - 90)
        line(d, (64 + 30 * math.cos(r), 100 + 14 * math.sin(r)), (64 + 46 * math.cos(r), 100 + 22 * math.sin(r)), 3, ORANGE_L)


def icon_uppercut(d):
    fist(d, 64, 46, 0.95)
    for x in (44, 64, 84):
        line(d, (x, 80), (x, 114), 4, ORANGE_L)


def icon_ult(d):
    cx, cy = 64, 72
    pts = []
    for i in range(16):
        r = 46 if i % 2 == 0 else 20
        a = math.radians(i * 22.5 - 90)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    poly(d, pts)
    poly(d, [(56, 8), (72, 8), (72, 40), (82, 40), (64, 60), (46, 40), (56, 40)], ORANGE_L)


ICONS = {9090: icon_stance, 9091: icon_cannon, 9081: icon_punch, 9082: icon_slam, 9083: icon_uppercut, 9084: icon_ult}


def main(out=OUT):
    os.makedirs(out, exist_ok=True)
    for sid, fn in sorted(ICONS.items()):
        im, d = canvas()
        fn(d)
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
        path = os.path.join(out, "%d.png" % sid)
        im.save(path)
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
