"""生成示例「秘纹」的强化图标（96x96 RGBA PNG，只用标准库，全部原创的几何图形）。
每个图标 = 圆形底（按稀有度着色的径向渐变 + 金属描边）+ 一个白色符号。
运行：python3 modkit/examples/example_boons/tools/make_icons.py（输出到 ../assets/icons/，已入库，改了样式再跑）。"""
import math
import os
import struct
import zlib

SIZE = 96
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "icons")
RARITY = {"common": ((92, 120, 140), (30, 42, 54)), "rare": ((70, 130, 230), (18, 34, 80)), "legendary": ((240, 176, 70), (90, 46, 12))}


def png(path, pixel):
    rows = []
    for y in range(SIZE):
        row = bytearray([0])
        for x in range(SIZE):
            row.extend(pixel((x + 0.5) / SIZE * 2 - 1, 1 - (y + 0.5) / SIZE * 2))
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(data)


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


# ---- 符号：返回到形状边界的有符号距离（< 0 在里面），坐标 -1..1，y 向上 ----
def circle(x, y, cx, cy, r):
    return math.hypot(x - cx, y - cy) - r


def box(x, y, cx, cy, hw, hh):
    dx, dy = abs(x - cx) - hw, abs(y - cy) - hh
    return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0)


def seg(x, y, ax, ay, bx, by, r):
    px, py, vx, vy = x - ax, y - ay, bx - ax, by - ay
    t = max(0.0, min(1.0, (px * vx + py * vy) / (vx * vx + vy * vy)))
    return math.hypot(px - vx * t, py - vy * t) - r


def poly(x, y, pts):
    # 凸多边形（逆时针）
    d = -1e9
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        l = math.hypot(ex, ey)
        d = max(d, ((x - ax) * ey - (y - ay) * ex) / l)
    return d


def star(x, y, r, k=5, inner=0.45):
    a = math.atan2(y, x)
    rr = math.hypot(x, y)
    seg_a = 2 * math.pi / k
    t = abs(((a + math.pi / 2) % seg_a) / seg_a - 0.5) * 2      # 0 = 尖，1 = 凹
    return rr - r * (inner + (1 - inner) * (1 - t) ** 1.6)


SYMBOLS = {
    "sturdy": lambda x, y: min(box(x, y, 0, 0.05, 0.36, 0.30), poly(x, y, [(0, -0.62), (0.36, -0.24), (-0.36, -0.24)])),   # 盾
    "swift": lambda x, y: min(seg(x, y, -0.45, -0.3, 0.1, 0.0, 0.07), seg(x, y, -0.45, 0.3, 0.1, 0.0, 0.07),
                              seg(x, y, -0.05, -0.3, 0.5, 0.0, 0.07), seg(x, y, -0.05, 0.3, 0.5, 0.0, 0.07)),         # 双箭头
    "mend": lambda x, y: min(box(x, y, 0, 0, 0.12, 0.42), box(x, y, 0, 0, 0.42, 0.12)),                               # 十字
    "ward": lambda x, y: max(circle(x, y, 0, 0, 0.45), -circle(x, y, 0, 0, 0.3)),                                     # 圆环
    "edge": lambda x, y: poly(x, y, [(0, 0.62), (-0.16, -0.2), (0, -0.6), (0.16, -0.2)]),                             # 刃
    "chain": lambda x, y: min(max(circle(x, y, -0.2, 0.12, 0.26), -circle(x, y, -0.2, 0.12, 0.14)),
                              max(circle(x, y, 0.2, -0.12, 0.26), -circle(x, y, 0.2, -0.12, 0.14))),                # 链环
    "echo": lambda x, y: min(max(circle(x, y, -0.15, 0, 0.5), -circle(x, y, -0.15, 0, 0.38), -x - 0.05),
                             max(circle(x, y, -0.15, 0, 0.28), -circle(x, y, -0.15, 0, 0.17), -x - 0.05), circle(x, y, -0.15, 0, 0.08)),   # 声波
    "aegis": lambda x, y: star(x, y, 0.55, 6, 0.6),   # 六角星
    "burst": lambda x, y: star(x, y, 0.62, 8, 0.38),                                                                  # 爆裂
    "undying": lambda x, y: min(poly(x, y, [(0, 0.6), (-0.3, -0.05), (0.3, -0.05)]), circle(x, y, 0, -0.25, 0.3)),    # 火种
    "hunt": lambda x, y: min(max(circle(x, y, 0, 0, 0.5), -circle(x, y, 0, 0, 0.4)), box(x, y, 0, 0, 0.04, 0.62), box(x, y, 0, 0, 0.62, 0.04),
                             circle(x, y, 0, 0, 0.1)),                                                                 # 准心
    "bounty": lambda x, y: star(x, y, 0.58, 4, 0.42),                                                                 # 四芒星
}

BOONS = [("b18701", "sturdy", "common"), ("b18702", "swift", "common"), ("b18703", "mend", "common"), ("b18704", "ward", "common"),
         ("b18705", "edge", "rare"), ("b18706", "chain", "rare"), ("b18707", "echo", "rare"), ("b18708", "aegis", "rare"),
         ("b18709", "burst", "legendary"), ("b18710", "undying", "legendary"), ("b18711", "hunt", "legendary"), ("b18712", "bounty", "legendary")]


def icon(symbol, rarity):
    hi, lo = RARITY[rarity]

    def px(x, y):
        r = math.hypot(x, y)
        if r > 0.98:
            return (0, 0, 0, 0)
        if r > 0.88:                                       # 金属描边
            c = mix((235, 220, 180), hi, (r - 0.88) / 0.1)
            return tuple(int(v) for v in c) + (255,)
        base = mix(hi, lo, r / 0.88 + 0.25 * y)
        d = SYMBOLS[symbol](x, y)
        a = max(0.0, min(1.0, 0.5 - d * SIZE / 2))         # 抗锯齿
        glow = max(0.0, min(1.0, 0.5 - (d - 0.06) * SIZE / 6)) * 0.35
        c = mix(base, (255, 250, 235), max(a, glow))
        return tuple(int(v) for v in c) + (255,)
    return px


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, symbol, rarity in BOONS:
        png(os.path.join(OUT, name + ".png"), icon(symbol, rarity))
    print("wrote %d icons to %s" % (len(BOONS), os.path.normpath(OUT)))


if __name__ == "__main__":
    main()
