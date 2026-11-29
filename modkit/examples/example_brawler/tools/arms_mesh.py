"""拳师（英雄 540）第一人称手臂网格（原创设计，粗模）：纯 numpy 生成，Blender 脚本与离线预览共用。

三块网格（都蒙在 101 技能手 / 武器手共用的 Bip001 骨架上，刚性蒙皮：每个部件整块跟一根骨）：
- hero_fpp_540_A_L：左手 = 战术手套 + 细护臂 + 一点左前臂装甲（会被复制到所有武器上，体积贴近原版手臂）；
- hero_fpp_540_A_R：右手 = 同款手套 + 细护臂（武器上用；技能手里拳套出现时它被关掉）；
- pugilist_gauntlet_R：大号机械拳套 = 前臂护甲筒（两道发光环）+ 手背装甲板 + 四个粗大指节块 + 拳面中央的炮口，只在技能手里显示。
部件在各骨的 Biped 局部空间里定义（骨骼沿局部 -X；手：-X 指向手指、+Y 掌心、+Z 食指侧），按静止姿态换到技能手根空间。
UV：每个面铺满它所属材质格子（贴图是 4x4 格子图集，见 CELLS / arms_textures.py）。
"""
import math

import numpy as np

ATLAS = 512
GRID = 4
CELLS = {"armor": 0, "armor_mid": 1, "glow": 2, "glove": 3, "cloth": 4, "rubber": 5, "bore": 6, "bolt": 7,
         "plate": 8, "glow_dim": 9}
INSET = 4.0 / ATLAS


def cell_rect(cell):
    i = CELLS[cell]
    cx, cy = i % GRID, i // GRID
    u0, u1 = cx / GRID + INSET, (cx + 1) / GRID - INSET
    v1, v0 = 1 - cy / GRID - INSET, 1 - (cy + 1) / GRID + INSET          # 第 0 行在图片顶部
    return u0, v0, u1, v1


class Part:
    __slots__ = ("bone", "polys", "cell")

    def __init__(self, bone, polys, cell):
        self.bone, self.polys, self.cell = bone, polys, cell


def _orient(poly, center):
    """多边形顶点顺序：Unity 里正面 = cross(b-a, c-a) 朝外（左手系顺时针）。"""
    a, b, c = poly[0], poly[1], poly[2]
    n = np.cross(b - a, c - a)
    if np.dot(n, np.mean(poly, axis=0) - center) < 0:
        return poly[::-1]
    return poly


def prism(x0, x1, r0, r1, sides=8, c0=(0.0, 0.0), c1=None, phase=None, caps=(True, True), squash=1.0):
    """沿局部 X 的正 n 棱柱（截面椭圆 r*(1, squash)）；c0/c1 是两端截面中心的 (y, z)。返回多边形列表。"""
    c1 = c0 if c1 is None else c1
    phase = math.pi / sides if phase is None else phase
    ring = []
    for x, r, c in ((x0, r0, c0), (x1, r1, c1)):
        ring.append([np.array([x, c[0] + r * math.cos(phase + 2 * math.pi * k / sides) * squash,
                               c[1] + r * math.sin(phase + 2 * math.pi * k / sides)]) for k in range(sides)])
    polys = []
    for k in range(sides):
        k2 = (k + 1) % sides
        polys.append(np.array([ring[0][k], ring[1][k], ring[1][k2], ring[0][k2]]))
    if caps[0]:
        polys.append(np.array(ring[0]))
    if caps[1]:
        polys.append(np.array(ring[1]))
    center = np.array([(x0 + x1) / 2, (c0[0] + c1[0]) / 2, (c0[1] + c1[1]) / 2])
    return [_orient(p, center) for p in polys]


def box(mn, mx, taper=(1.0, 1.0), taper_axis=0, toward_min=True):
    """轴对齐盒（局部空间）；taper：沿 taper_axis 一端的另外两个方向缩放（做出收口的装甲块）。"""
    mn, mx = np.asarray(mn, float), np.asarray(mx, float)
    c = (mn + mx) / 2
    pts = []
    for ix in (0, 1):
        for iy in (0, 1):
            for iz in (0, 1):
                p = np.array([(mn, mx)[ix][0], (mn, mx)[iy][1], (mn, mx)[iz][2]])
                end = (ix, iy, iz)[taper_axis]
                if (end == 0) == toward_min:
                    others = [a for a in range(3) if a != taper_axis]
                    for t, a in zip(taper, others):
                        p[a] = c[a] + (p[a] - c[a]) * t
                pts.append(p)
    P = lambda ix, iy, iz: pts[ix * 4 + iy * 2 + iz]  # noqa: E731
    faces = [[P(0, 0, 0), P(0, 1, 0), P(0, 1, 1), P(0, 0, 1)], [P(1, 0, 0), P(1, 0, 1), P(1, 1, 1), P(1, 1, 0)],
             [P(0, 0, 0), P(0, 0, 1), P(1, 0, 1), P(1, 0, 0)], [P(0, 1, 0), P(1, 1, 0), P(1, 1, 1), P(0, 1, 1)],
             [P(0, 0, 0), P(1, 0, 0), P(1, 1, 0), P(0, 1, 0)], [P(0, 0, 1), P(0, 1, 1), P(1, 1, 1), P(1, 0, 1)]]
    return [_orient(np.array(f), c) for f in faces]


def chamfer_box(mn, mx, ch):
    """倒角盒：12 条棱都切掉 ch（26 面体的凸包近似：6 个主面 + 12 个斜面 + 8 个角三角形）。"""
    mn, mx = np.asarray(mn, float), np.asarray(mx, float)
    c = (mn + mx) / 2
    h = (mx - mn) / 2
    ch = min(ch, *(h * 0.45))
    polys = []
    # 主面
    for a in range(3):
        b, d = [x for x in range(3) if x != a]
        for sgn in (-1, 1):
            q = []
            for sb, sd in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = c.copy()
                p[a] += sgn * h[a]
                p[b] += sb * (h[b] - ch)
                p[d] += sd * (h[d] - ch)
                q.append(p)
            polys.append(np.array(q))
    # 斜面（每条棱）
    for a in range(3):
        b, d = [x for x in range(3) if x != a]
        for sb in (-1, 1):
            for sd in (-1, 1):
                q = []
                for sa in (-1, 1):
                    p1 = c.copy()
                    p1[a] += sa * (h[a] - ch)
                    p1[b] += sb * h[b]
                    p1[d] += sd * (h[d] - ch)
                    p2 = c.copy()
                    p2[a] += sa * (h[a] - ch)
                    p2[b] += sb * (h[b] - ch)
                    p2[d] += sd * h[d]
                    q += [p1, p2] if sa < 0 else [p2, p1]
                polys.append(np.array(q))
    # 角
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                s = np.array([sx, sy, sz], float)
                tri = []
                for a in range(3):
                    p = c + s * (h - ch)
                    p[a] += s[a] * ch
                    tri.append(p)
                polys.append(np.array(tri))
    return [_orient(p, c) for p in polys]


def _seg(sk, bone, default=0.03):
    """骨的长度（到最远子骨的局部 X 距离）；末节手指取 Nub。"""
    best = 0.0
    for r, par in sk.parent.items():
        if par == sk.p(bone):
            best = max(best, abs(float(sk.rest_local[r][0, 3])))
    return best or default


# ---------------------------------------------------------------- 设计参数
GLOVE = dict(up_r=(0.064, 0.056), fore_r=(0.052, 0.045), bracer_r=(0.055, 0.049), palm_th=(-0.030, 0.026),
             palm_z=(-0.086, 0.072), finger_r=0.0165, thumb_r=0.019)
GAUNTLET = dict(fore_r=(0.088, 0.104), cuff_r=0.118, fist=(-0.205, -0.085, 0.078), knuckle_x=(-0.19, -0.262),
                muzzle_x=(-0.25, -0.34), muzzle_r=0.043, bore_r=0.026)


def arm_parts(sk, side, kind):
    """kind: "glove"（普通手套 + 细护臂）或 "gauntlet"（机械拳套）。返回 Part 列表。"""
    s = side
    up, up1 = "Bip001 %sUpArmTwist" % s, "Bip001 %sUpArmTwist1" % s
    ft, ft1 = "Bip001 %s ForeTwist" % s, "Bip001 %s ForeTwist1" % s
    hand = "Bip001 %s Hand" % s
    g = GLOVE
    parts = []
    lu = _seg(sk, up)            # 0.276：UpArmTwist -> UpArmTwist1
    lf = _seg(sk, ft)            # 0.224：ForeTwist -> ForeTwist1
    # 上臂：作战服袖子（两段）
    parts.append(Part(up, prism(0.02, -lu - 0.01, g["up_r"][0], g["up_r"][0] * 0.97, 8), "cloth"))
    parts.append(Part(up1, prism(0.0, -0.29, g["up_r"][0] * 0.97, g["up_r"][1], 8), "cloth"))
    if kind == "glove":
        # 前臂近肘一半：袖子；近腕一半：细护臂（深灰装甲 + 一道发光条）
        parts.append(Part(ft, prism(0.03, -lf - 0.005, g["up_r"][1] * 0.95, g["fore_r"][0], 8), "cloth"))
        parts.append(Part(ft1, prism(0.01, -0.205, g["bracer_r"][0], g["bracer_r"][1], 8, phase=0.0), "armor"))
        parts.append(Part(ft1, prism(-0.15, -0.172, g["bracer_r"][1] + 0.004, g["bracer_r"][1] + 0.004, 8, phase=0.0), "glow"))
        if s == "L":            # 左手多一块前臂装甲板（外侧）
            parts.append(Part(ft1, chamfer_box((-0.19, -0.02, 0.040), (-0.02, 0.03, 0.066), 0.008), "armor_mid"))
            parts.append(Part(ft1, box((-0.165, -0.008, 0.064), (-0.05, 0.012, 0.070)), "glow"))
        # 手：腕口 + 手掌 + 手背护板 + 12 节手指
        parts.append(Part(hand, prism(0.035, -0.035, 0.05, 0.046, 8, squash=0.75), "glove"))
        parts.append(Part(hand, box((-0.168, g["palm_th"][0], g["palm_z"][0]), (-0.02, g["palm_th"][1], g["palm_z"][1]),
                                    taper=(0.85, 0.92), taper_axis=0, toward_min=True), "glove"))
        parts.append(Part(hand, chamfer_box((-0.15, g["palm_th"][0] - 0.012, -0.07), (-0.045, g["palm_th"][0] + 0.004, 0.058),
                                            0.006), "plate"))
        for i in range(4):
            for j, suf in enumerate(("", "1", "2")):
                b = "Bip001 %s Finger%d%s" % (s, i, suf)
                ln = _seg(sk, b, 0.05)
                r = (g["thumb_r"] if i == 0 else g["finger_r"]) * (1.0 - 0.1 * j)
                parts.append(Part(b, prism(0.006, -ln - (0.006 if j == 2 else -0.004), r, r * 0.92, 6), "glove"))
    else:
        G = GAUNTLET
        parts.append(Part(ft, prism(0.075, -0.02, 0.07, 0.078, 8), "armor_mid"))                     # 肘护
        parts.append(Part(ft, prism(-0.01, -lf - 0.004, G["fore_r"][0], G["fore_r"][0] * 1.07, 8, phase=0.0), "armor"))
        parts.append(Part(ft, prism(-0.11, -0.13, G["fore_r"][0] * 1.06, G["fore_r"][0] * 1.06, 8, phase=0.0), "glow"))
        parts.append(Part(ft1, prism(0.002, -0.20, G["fore_r"][0] * 1.07, G["fore_r"][1], 8, phase=0.0), "armor"))
        parts.append(Part(ft1, prism(-0.085, -0.105, G["fore_r"][1] * 0.97 + 0.004, G["fore_r"][1] * 0.97 + 0.004, 8,
                                     phase=0.0), "glow"))
        parts.append(Part(ft1, prism(-0.192, -0.235, G["cuff_r"], G["cuff_r"] * 1.04, 8, phase=0.0), "armor_mid"))   # 腕口外翻环
        for k in range(4):            # 前臂四根液压杆
            ang = math.pi / 4 + k * math.pi / 2
            y, z = math.cos(ang) * (G["fore_r"][0] + 0.012), math.sin(ang) * (G["fore_r"][0] + 0.012)
            y2, z2 = math.cos(ang) * (G["fore_r"][1] + 0.012), math.sin(ang) * (G["fore_r"][1] + 0.012)
            parts.append(Part(ft1, prism(-0.01, -0.18, 0.011, 0.011, 6, c0=(y, z), c1=(y2, z2)), "bolt"))
        fx, fy, fz = G["fist"]
        # 拳身（整块跟 Hand 走，手指不参与）
        parts.append(Part(hand, chamfer_box((fx, -0.07, -0.098), (0.02, 0.072, fz + 0.012), 0.018), "armor"))
        # 手背装甲板 + 发光嵌条
        parts.append(Part(hand, chamfer_box((-0.185, -0.098, -0.09), (-0.01, -0.062, 0.082), 0.012), "plate"))
        parts.append(Part(hand, box((-0.16, -0.104, -0.014), (-0.04, -0.094, 0.014)), "glow"))
        # 四个粗大指节块（拳峰），拳面朝 -X
        kx0, kx1 = G["knuckle_x"]
        zs = [(0.047, 0.094), (0.0, 0.043), (-0.047, -0.004), (-0.096, -0.051)]
        for z0, z1 in zs:
            parts.append(Part(hand, chamfer_box((kx1, -0.075, z0), (kx0, 0.052, z1), 0.011), "armor_mid"))
            parts.append(Part(hand, box((kx1 + 0.01, -0.083, z0 + 0.012), (kx0 - 0.012, -0.073, z1 - 0.012)), "bolt"))
        # 拇指护块（食指侧、掌心侧）
        parts.append(Part(hand, chamfer_box((-0.17, 0.02, 0.07), (-0.03, 0.085, 0.118), 0.012), "armor_mid"))
        # 炮口：拳面中央向前伸出的八棱管，管口一圈发光，内膛黑
        mx0, mx1 = G["muzzle_x"]
        c = (-0.012, -0.001)
        parts.append(Part(hand, prism(mx0, mx1, G["muzzle_r"] * 1.12, G["muzzle_r"], 8, c0=c, phase=0.0), "armor_mid"))
        parts.append(Part(hand, prism(mx1 + 0.012, mx1 - 0.004, G["muzzle_r"] + 0.004, G["muzzle_r"] + 0.004, 8, c0=c,
                                      phase=0.0), "glow"))
        parts.append(Part(hand, prism(mx1 + 0.03, mx1 - 0.0055, G["bore_r"], G["bore_r"], 8, c0=c, phase=0.0,
                                      caps=(False, True)), "bore"))
    return parts


def mesh_from_parts(sk, name, parts):
    """部件 -> 网格数据（技能手根空间的静止姿态；每个面自己的顶点，平直着色）。

    返回 {name, verts[N,3], faces[[顶点下标...]], uvs[每个面各角的 (u,v)], vbone[N]（骨骼名）, cells[每面]}。
    """
    verts, faces, uvs, vbone, cells = [], [], [], [], []
    for pt in parts:
        U = sk.rest_world[sk.p(pt.bone)]
        u0, v0, u1, v1 = cell_rect(pt.cell)
        for poly in pt.polys:
            idx = []
            n = np.cross(poly[1] - poly[0], poly[2] - poly[0])
            n = n / (np.linalg.norm(n) or 1)
            e = poly[1] - poly[0]
            e = e / (np.linalg.norm(e) or 1)
            f = np.cross(n, e)
            pu = np.array([np.dot(p - poly[0], e) for p in poly])
            pv = np.array([np.dot(p - poly[0], f) for p in poly])
            su = (pu - pu.min()) / max(pu.max() - pu.min(), 1e-9)
            sv = (pv - pv.min()) / max(pv.max() - pv.min(), 1e-9)
            fuv = []
            for p, a, b in zip(poly, su, sv):
                w = U @ np.array([p[0], p[1], p[2], 1.0])
                idx.append(len(verts))
                verts.append(w[:3])
                vbone.append(pt.bone)
                fuv.append((u0 + (u1 - u0) * a, v0 + (v1 - v0) * b))
            faces.append(idx)
            uvs.append(fuv)
            cells.append(pt.cell)
    return {"name": name, "verts": np.array(verts), "faces": faces, "uvs": uvs, "vbone": vbone, "cells": cells}


def build_meshes(sk, career=540):
    return [mesh_from_parts(sk, "hero_fpp_%d_A_L" % career, arm_parts(sk, "L", "glove")),
            mesh_from_parts(sk, "hero_fpp_%d_A_R" % career, arm_parts(sk, "R", "glove")),
            mesh_from_parts(sk, "pugilist_gauntlet_R", arm_parts(sk, "R", "gauntlet"))]


def skin(sk, mesh, W):
    """按姿态（Unity 世界矩阵）刚性蒙皮：顶点 = W[骨] · inv(静止世界[骨]) · 静止顶点。"""
    out = np.empty_like(mesh["verts"])
    cache = {}
    for i, (v, b) in enumerate(zip(mesh["verts"], mesh["vbone"])):
        if b not in cache:
            r = sk.p(b)
            cache[b] = W[r] @ np.linalg.inv(sk.rest_world[r])
        M = cache[b]
        out[i] = M[:3, :3] @ v + M[:3, 3]
    return out
