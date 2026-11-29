"""拳师 18 个觉醒的图标（程序生成）：深色圆底 + 所在树的颜色环 + 觉醒名的首字 + 右下角的类别标记。输出 assets/icons/awakens/<觉醒号>.png（128²）。

  树：1 拳劲 橙、2 炮火 青、3 怒意 红。类别标记：A（一级的新机制）菱形、B（三级、满级质变）三个点、C（三级纯数值）一道横条。
用法：python3 make_awaken_icons.py [输出目录]（需要 Pillow；首字用系统的黑体，找不到字体时画一个实心圆代替）。
选择面板 / 觉醒树 / 背包 / 结算页都用这些图（@awaken(icon=) -> icondata 9300000 + 觉醒号，加载器补行）。
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "icons", "awakens")
SIZE = 128
SS = 4
TREE_COLOR = {1: (247, 121, 26), 2: (64, 196, 205), 3: (226, 64, 52)}
BG0, BG1 = (30, 33, 40), (48, 44, 48)
FONTS = ["/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/PingFang.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "C:/Windows/Fonts/msyhbd.ttc"]

# 觉醒号 -> (树, 类别, 图上的字)；与 logic/brawler.py 的 AWK 一致
AWAKENS = {
    18513: (1, "A", "借"), 18514: (1, "A", "回"), 18501: (1, "B", "崩"), 18515: (1, "B", "连"), 18502: (1, "C", "息"), 18504: (1, "C", "裂"),
    18516: (2, "A", "爆"), 18517: (2, "A", "填"), 18505: (2, "B", "仓"), 18518: (2, "B", "源"), 18506: (2, "C", "速"), 18507: (2, "C", "密"),
    18519: (3, "A", "钟"), 18511: (3, "A", "烬"), 18520: (3, "B", "衫"), 18509: (3, "B", "怒"), 18510: (3, "C", "崩"), 18512: (3, "C", "溢"),
}


def _font(px):
    for p in FONTS:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, px)
            except OSError:
                continue
    return None


def make(tree, kind, glyph):
    S = SIZE * SS
    col = TREE_COLOR[tree]
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        gd.line([(0, y), (S, y)], fill=tuple(int(BG0[i] * (1 - t) + BG1[i] * t) for i in range(3)) + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([3 * SS, 3 * SS, S - 3 * SS, S - 3 * SS], fill=255)
    im.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(im)
    d.ellipse([3 * SS, 3 * SS, S - 3 * SS, S - 3 * SS], outline=col + (255,), width=6 * SS)
    d.ellipse([12 * SS, 12 * SS, S - 12 * SS, S - 12 * SS], outline=tuple(c // 2 for c in col) + (255,), width=2 * SS)
    font = _font(64 * SS)
    if font is not None:
        box = d.textbbox((0, 0), glyph, font=font)
        w, h = box[2] - box[0], box[3] - box[1]
        d.text(((S - w) / 2 - box[0], (S - h) / 2 - box[1] - 4 * SS), glyph, font=font, fill=col + (255,))
    else:
        d.ellipse([40 * SS, 36 * SS, 88 * SS, 84 * SS], fill=col + (255,))
    cx, cy = 98 * SS, 98 * SS          # 右下角的类别标记（深色底片 + 树色图形）
    d.ellipse([cx - 15 * SS, cy - 15 * SS, cx + 15 * SS, cy + 15 * SS], fill=(20, 22, 26, 255), outline=col + (255,), width=2 * SS)
    light = tuple(min(255, c + 70) for c in col) + (255,)
    if kind == "A":
        r = 9 * SS
        d.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=light)
    elif kind == "B":
        for k, dx in enumerate((-8, 0, 8)):
            rr = 3 * SS if k < 2 else 4 * SS
            d.ellipse([cx + dx * SS - rr, cy - rr, cx + dx * SS + rr, cy + rr], fill=light if k == 2 else col + (255,))
    else:
        d.rounded_rectangle([cx - 9 * SS, cy - 3 * SS, cx + 9 * SS, cy + 3 * SS], 2 * SS, fill=light)
    return im.resize((SIZE, SIZE), Image.LANCZOS)


def main(out=OUT):
    os.makedirs(out, exist_ok=True)
    for sid, (tree, kind, glyph) in sorted(AWAKENS.items()):
        path = os.path.join(out, "%d.png" % sid)
        make(tree, kind, glyph).save(path)
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
