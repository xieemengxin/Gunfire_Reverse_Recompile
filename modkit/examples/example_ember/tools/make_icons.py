"""生成示例的状态图标（64x64 RGBA PNG，只用标准库）：灼烧 = 橙红火苗，余烬护体 = 金色盾。
运行：python3 modkit/examples/example_ember/tools/make_icons.py（输出到 ../assets/icons/，已入库，改了样式再跑）。"""
import math
import os
import struct
import zlib

SIZE = 64
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "icons")


def png(path, pixel):
    rows = []
    for y in range(SIZE):
        row = bytearray([0])
        for x in range(SIZE):
            row.extend(pixel((x + 0.5) / SIZE, (y + 0.5) / SIZE))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(data)


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def flame(u, v):
    # 底部宽、顶端尖的火苗：|x| < 宽度(y)，中心偏黄、边缘偏红；外面透明，带一圈深色底
    x = (u - 0.5) * 2
    y = 1.0 - v
    w = 0.62 * math.sin(math.pi * min(1.0, y * 1.15)) * (1.0 - 0.55 * y) + 0.04 * math.sin(9 * y)
    d = abs(x) / max(w, 1e-3)
    bg = (40, 18, 10, 210) if (u - 0.5) ** 2 + (v - 0.5) ** 2 < 0.24 else (0, 0, 0, 0)
    if y < 0.06 or y > 0.95 or d > 1.0:
        return bg
    core = mix((255, 236, 120, 255), (255, 120, 30, 255), d * 1.2 + y * 0.3)
    return mix(core, (200, 40, 20, 255), (d - 0.75) * 4)


def shield(u, v):
    x = (u - 0.5) * 2
    y = v
    w = 0.78 if y < 0.55 else 0.78 * math.cos((y - 0.55) / 0.42 * math.pi / 2)
    inside = 0.12 < y < 0.97 and abs(x) < w
    bg = (20, 20, 30, 210) if (u - 0.5) ** 2 + (v - 0.5) ** 2 < 0.24 else (0, 0, 0, 0)
    if not inside:
        return bg
    edge = abs(x) > w - 0.12 or y < 0.2
    return (250, 200, 80, 255) if edge else mix((255, 150, 40, 255), (180, 60, 20, 255), y)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    png(os.path.join(OUT, "burn.png"), flame)
    png(os.path.join(OUT, "ember_guard.png"), shield)
    print("wrote", OUT)
