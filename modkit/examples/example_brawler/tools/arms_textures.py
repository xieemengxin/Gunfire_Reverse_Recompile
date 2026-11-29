"""拳师手臂贴图（程序生成）：512x512 的 4x4 格子图集，格子定义见 arms_mesh.CELLS。

深灰装甲 + 橙色发光条的配色；每格自带面板倒角高光、分缝线、铆钉、磨损噪点之类的细节。
写给 `Lightweight Render Pipeline/M1/Character` 的 `_MainTex`（RGBA，alpha 恒 255，同原版手臂贴图）；
加 --emission <输出.png> 时另写自发光贴图（`_EmissionMap`：发光条两格照抄颜色，其余全黑）。
用法：python3 arms_textures.py <输出.png> [--emission <自发光.png>] [--seed N]
"""
import sys

import numpy as np

import arms_mesh as M

C = M.ATLAS // M.GRID


def rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255.0


def noise(rng, scale=1.0):
    n = rng.random((C, C)).astype(np.float32)
    k = np.ones(5, np.float32) / 5
    n = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 1, n)
    n = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 0, n)
    return (n - n.mean()) * scale


def bevel(tile, light=0.10, dark=0.10, w=4):
    tile[:w, :] += light
    tile[:, :w] += light * 0.6
    tile[-w:, :] -= dark
    tile[:, -w:] -= dark * 0.6
    return tile


def metal(rng, base, streak=0.04, panel=True, rivets=True):
    t = np.ones((C, C, 3), np.float32) * rgb(base)
    t += noise(rng, 0.25)[..., None]
    t += (rng.random((C, 1)) - 0.5).astype(np.float32)[..., None] * streak        # 拉丝
    if panel:
        for y in (C // 3, 2 * C // 3):
            t[y:y + 2, 8:-8] -= 0.07
            t[y + 2:y + 3, 8:-8] += 0.04
    if rivets:
        for cx in (12, C - 13):
            for cy in (12, C - 13):
                yy, xx = np.ogrid[:C, :C]
                d = (yy - cy) ** 2 + (xx - cx) ** 2
                t[d < 10] = rgb("#8a9098")
                t[(d >= 10) & (d < 16)] -= 0.08
    # 边角磨损：亮点
    wear = rng.random((C, C)) > 0.985
    t[wear] += 0.12
    return bevel(t)


def glow(core, edge):
    y = np.linspace(-1, 1, C, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, C, dtype=np.float32)[None, :]
    k = np.clip(1 - np.maximum(np.abs(y), np.abs(x)) ** 2, 0, 1)
    return rgb(edge) + (rgb(core) - rgb(edge)) * k[..., None] + np.zeros((C, C, 3), np.float32)


def glove(rng):
    t = np.ones((C, C, 3), np.float32) * rgb("#2a2420")
    t += noise(rng, 0.18)[..., None]
    for y in (10, C - 11):                       # 缝线
        t[y:y + 2, ::6] = rgb("#5a4a3a")
    return bevel(t, 0.06, 0.06)


def cloth(rng):
    t = np.ones((C, C, 3), np.float32) * rgb("#262c40")
    yy, xx = np.mgrid[:C, :C]
    t += (((yy + xx) % 4 < 2).astype(np.float32) * 0.025)[..., None]           # 斜纹
    t += noise(rng, 0.12)[..., None]
    return t


def bore():
    yy, xx = np.mgrid[:C, :C].astype(np.float32)
    d = np.sqrt((yy - C / 2) ** 2 + (xx - C / 2) ** 2) / (C / 2)
    v = np.clip(d, 0, 1) ** 2 * 0.18 + 0.01
    return np.repeat(v[..., None], 3, -1)


def make(seed=540):
    rng = np.random.default_rng(seed)
    img = np.ones((M.ATLAS, M.ATLAS, 3), np.float32) * 0.5
    tiles = {
        "armor": metal(rng, "#30353c"),
        "armor_mid": metal(rng, "#5b626b", streak=0.06),
        "plate": metal(rng, "#454b53", panel=False),
        "glow": glow("#ffd27a", "#ff6a10"),
        "glow_dim": glow("#ff9a40", "#a8400c"),
        "glove": glove(rng),
        "cloth": cloth(rng),
        "rubber": np.ones((C, C, 3), np.float32) * rgb("#161616") + noise(rng, 0.05)[..., None],
        "bore": bore(),
        "bolt": metal(rng, "#9a7a48", streak=0.03, panel=False, rivets=False),
    }
    for name, t in tiles.items():
        i = M.CELLS[name]
        cx, cy = i % M.GRID, i // M.GRID
        img[cy * C:(cy + 1) * C, cx * C:(cx + 1) * C] = t
    out = np.concatenate([np.clip(img, 0, 1) * 255, np.full((M.ATLAS, M.ATLAS, 1), 255.0)], -1)
    return out.astype(np.uint8)


GLOW_CELLS = ("glow", "glow_dim")


def emission(albedo):
    """自发光贴图：发光条的格子照抄颜色，其余全黑（RGB，alpha 255）。"""
    out = np.zeros_like(albedo)
    out[..., 3] = 255
    for name in GLOW_CELLS:
        i = M.CELLS[name]
        cx, cy = i % M.GRID, i // M.GRID
        out[cy * C:(cy + 1) * C, cx * C:(cx + 1) * C, :3] = albedo[cy * C:(cy + 1) * C, cx * C:(cx + 1) * C, :3]
    return out


def main(argv):
    from PIL import Image

    seed = 540
    if "--seed" in argv:
        seed = int(argv[argv.index("--seed") + 1])
    img = make(seed)
    Image.fromarray(img, "RGBA").save(argv[0])
    print(argv[0])
    if "--emission" in argv:
        e = argv[argv.index("--emission") + 1]
        Image.fromarray(emission(img), "RGBA").save(e)
        print(e)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
