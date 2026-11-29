"""拳师图标（程序生成，原创）：拳套剪影 + 底色。输出到 assets/pugilist/icons/。

  head.png 256²（头像）  head_big.png 512²  head_locked.png 256²（灰度）
  addition.png / benediction.png / talent1..3.png 128²（圆形底 + 拳套 + 各自的标记）
用法：python3 make_icons.py [输出目录]（需要 Pillow）
"""
from __future__ import annotations

import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "pugilist", "icons")
SS = 4                                   # 超采样倍数（画大再缩，边缘平滑）

ORANGE = (247, 121, 26, 255)
ORANGE_D = (186, 78, 12, 255)
CUFF = (44, 47, 54, 255)
WHITE = (255, 244, 230, 255)
BG0 = (34, 37, 44)
BG1 = (74, 52, 40)


def glove_layer(size: int, angle: float = 0.0) -> Image.Image:
    """拳套剪影（拳面朝上、拇指在左、护腕在下），画在 size² 的透明层上，再整体旋转 angle 度（逆时针）。"""
    S = size * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = S / 2.0

    def P(x, y):                         # 以中心为原点、半边长为 1 的坐标
        return u + x * u, u + y * u

    def ell(cx, cy, rx, ry, fill):
        x0, y0 = P(cx - rx, cy - ry)
        x1, y1 = P(cx + rx, cy + ry)
        d.ellipse([x0, y0, x1, y1], fill=fill)

    def rrect(x0, y0, x1, y1, r, fill):
        a, b = P(x0, y0)
        c, e = P(x1, y1)
        d.rounded_rectangle([a, b, c, e], radius=r * u, fill=fill)

    # 轮廓：同形状放大一圈的深色
    for grow, col in ((0.07, CUFF), (0.0, None)):
        fist = ORANGE if col is None else col
        ell(0.05, -0.18, 0.52 + grow, 0.55 + grow, fist)                 # 拳头
        ell(-0.45, 0.12, 0.2 + grow, 0.3 + grow, fist if col else ORANGE_D)   # 拇指
        rrect(-0.38 - grow, 0.22 - grow, 0.46 + grow, 0.78 + grow, 0.12, col or CUFF)   # 护腕
    ell(-0.45, 0.1, 0.15, 0.24, ORANGE)
    rrect(-0.38, 0.38, 0.46, 0.5, 0.03, ORANGE)                          # 护腕上的橙条
    # 拳面高光与指缝
    ell(0.18, -0.45, 0.2, 0.12, (255, 190, 120, 255))
    w = max(2, int(0.035 * u))
    for x in (-0.12, 0.12, 0.34):
        d.line([P(x, -0.62), P(x + 0.02, -0.42)], fill=ORANGE_D, width=w)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC)
    return im.resize((size, size), Image.LANCZOS)


def radial_bg(size: int, c0, c1, circle: bool) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = im.load()
    r0 = size / 2.0
    for y in range(size):
        for x in range(size):
            t = min(1.0, math.hypot(x - r0 + 0.5, y - r0 * 0.8) / (r0 * 1.25))
            col = tuple(int(c0[i] * (1 - t) + c1[i] * t) for i in range(3))
            px[x, y] = col + (255,)
    if circle:
        mask = Image.new("L", (size * SS, size * SS), 0)
        ImageDraw.Draw(mask).ellipse([SS * 2, SS * 2, size * SS - SS * 2, size * SS - SS * 2], fill=255)
        im.putalpha(mask.resize((size, size), Image.LANCZOS))
    return im


def ring(im: Image.Image, width_frac: float, color):
    size = im.size[0]
    S = size * SS
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    w = int(width_frac * S)
    ImageDraw.Draw(lay).ellipse([SS * 2 + w // 2, SS * 2 + w // 2, S - SS * 2 - w // 2, S - SS * 2 - w // 2], outline=color, width=w)
    im.alpha_composite(lay.resize((size, size), Image.LANCZOS))


def paste(base: Image.Image, layer: Image.Image, cx: float, cy: float):
    x = int(cx * base.size[0] - layer.size[0] / 2)
    y = int(cy * base.size[1] - layer.size[1] / 2)
    tmp = Image.new("RGBA", base.size, (0, 0, 0, 0))
    tmp.paste(layer, (x, y), layer)
    base.alpha_composite(tmp)


def shadow(layer: Image.Image, blur: float) -> Image.Image:
    a = layer.split()[3].filter(ImageFilter.GaussianBlur(blur))
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: int(v * 0.6)))
    return sh


def overlay(size: int, draw_fn) -> Image.Image:
    S = size * SS
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(lay), S)
    return lay.resize((size, size), Image.LANCZOS)


def head(size: int) -> Image.Image:
    im = radial_bg(size, BG1, BG0, circle=False)
    g = glove_layer(int(size * 0.78), angle=-18)
    paste(im, shadow(g, size * 0.02), 0.53, 0.55)
    paste(im, g, 0.5, 0.52)
    # 外框
    S = size * SS
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle([SS, SS, S - SS, S - SS], radius=S * 0.08, outline=ORANGE, width=int(S * 0.025))
    im.alpha_composite(lay.resize((size, size), Image.LANCZOS))
    return im


def badge(size: int, glove_angle: float, glove_scale: float, glove_pos, marks) -> Image.Image:
    im = radial_bg(size, BG1, BG0, circle=True)
    g = glove_layer(int(size * glove_scale), angle=glove_angle)
    paste(im, g, *glove_pos)
    im.alpha_composite(overlay(size, marks))
    ring(im, 0.035, ORANGE)
    return im


def m_plus(d, S):                                     # 附加：右上角的加号
    cx, cy, r, w = S * 0.74, S * 0.27, S * 0.15, S * 0.07
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)
    d.rectangle([cx - r * 0.6, cy - w / 2, cx + r * 0.6, cy + w / 2], fill=ORANGE_D)
    d.rectangle([cx - w / 2, cy - r * 0.6, cx + w / 2, cy + r * 0.6], fill=ORANGE_D)


def m_star(d, S):                                     # 祝福：右上角的四角星
    def star(cx, cy, r, col):
        pts = []
        for i in range(8):
            a = math.pi / 4 * i - math.pi / 2
            rr = r if i % 2 == 0 else r * 0.3
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=col)
    star(S * 0.73, S * 0.28, S * 0.17, WHITE)
    star(S * 0.3, S * 0.25, S * 0.07, WHITE)


def m_speed(d, S):                                    # 觉醒一（冲拳）：左侧速度线
    w = int(S * 0.035)
    for i, y in enumerate((0.38, 0.5, 0.62)):
        x0 = 0.1 + 0.04 * (i % 2)
        d.line([(S * x0, S * y), (S * (x0 + 0.14), S * y)], fill=WHITE, width=w)


def m_impact(d, S):                                   # 觉醒二（砸地）：底部冲击线
    w = int(S * 0.035)
    cx, cy = S * 0.5, S * 0.83
    for a in (-60, -30, 0, 30, 60):
        t = math.radians(a - 90)
        d.line([(cx + S * 0.1 * math.cos(t), cy + S * 0.1 * math.sin(t)),
                (cx + S * 0.2 * math.cos(t), cy + S * 0.2 * math.sin(t))], fill=WHITE, width=w)
    d.line([(S * 0.24, cy + S * 0.02), (S * 0.76, cy + S * 0.02)], fill=WHITE, width=w)


def m_arrow(d, S):                                    # 觉醒三（上勾拳）：右侧自下而上的弧形箭头
    w = int(S * 0.04)
    cx, cy, r = S * 0.56, S * 0.52, S * 0.3
    d.arc([cx - r, cy - r, cx + r, cy + r], start=-62, end=55, fill=WHITE, width=w)
    th = math.radians(-62)
    tip0 = (cx + r * math.cos(th), cy + r * math.sin(th))
    dx, dy = math.sin(th), -math.cos(th)                  # 逆时针走向的切线（朝左上）
    tip = (tip0[0] + dx * S * 0.08, tip0[1] + dy * S * 0.08)
    nx, ny = -dy, dx
    d.polygon([tip, (tip0[0] + nx * S * 0.07, tip0[1] + ny * S * 0.07), (tip0[0] - nx * S * 0.07, tip0[1] - ny * S * 0.07)],
              fill=WHITE)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    os.makedirs(out, exist_ok=True)
    h = head(256)
    h.save(os.path.join(out, "head.png"))
    head(512).save(os.path.join(out, "head_big.png"))
    g = ImageOps.grayscale(h.convert("RGB")).point(lambda v: int(v * 0.75))
    locked = Image.merge("RGBA", (g, g, g, h.split()[3]))
    locked.save(os.path.join(out, "head_locked.png"))
    icons = {
        "addition.png": badge(128, -15, 0.7, (0.46, 0.55), m_plus),
        "benediction.png": badge(128, -15, 0.7, (0.46, 0.56), m_star),
        "talent1.png": badge(128, -90, 0.64, (0.62, 0.5), m_speed),      # 拳面朝右
        "talent2.png": badge(128, 180, 0.66, (0.5, 0.42), m_impact),    # 拳面朝下
        "talent3.png": badge(128, 10, 0.62, (0.38, 0.54), m_arrow),      # 拳面朝上
    }
    for name, im in icons.items():
        im.save(os.path.join(out, name))
    print("icons ->", os.path.abspath(out), sorted(os.listdir(out)))


if __name__ == "__main__":
    main()
