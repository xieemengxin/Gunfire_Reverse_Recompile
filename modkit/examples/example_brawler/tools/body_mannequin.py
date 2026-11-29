"""拳师第三人称身体"基础版"：脚本生成的原创简易人偶（各骨刚性绑定的方块，深灰 + 橙色色块），写成构建规格目录（bodyspec）。

骨架：Biped 命名与每骨局部旋转照抄模板（gfassets.herobody template 导出的 template.json，默认 110 千岁），
骨长取下面手写的一组通用 1.8 m 人体比例（不从任何第三方模型派生）。原版 clip 只搬旋转，所以局部旋转与模板逐骨相同、
骨长是自己的，就能直接套原版动作。

用法：python3 body_mannequin.py <template.json> <输出目录> [--name pugilist] [--stature 1.80]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bodyspec as bs  # noqa: E402

# ---------------------------------------------------------------- 手写的人体比例（米），左侧；右侧自动镜像
# ("len", L)：方向取模板该骨的局部偏移方向，长度换成 L（骨链上的骨：偏移就是沿父骨轴 -X）
# ("local", v)：父骨局部坐标下的偏移（右侧 z 取反：Biped 左右骨的局部坐标互为 z 镜像）
# ("world", v)：模型空间里的偏移（x 是角色右侧；右侧 x 取反），按父骨（模板绑定姿势）的世界朝向换成局部
# 没列出的（Bip001、Footsteps、Pelvis、Prop1/2）：模板局部偏移 × 骨盆高度比 k
PROPORTIONS = {
    "Bip001 L Thigh": ("len", 0.09),          # 半髋宽
    "Bip001 L Calf": ("len", 0.45),           # 大腿
    "Bip001 L Foot": ("len", 0.44),           # 小腿
    "Bip001 L Toe0": ("world", [0.0, -0.065, 0.125]),   # 踝 -> 前脚掌
    "Bip001 L Toe0Nub": ("len", 0.06),
    "Bip001 Spine": ("len", 0.10),
    "Bip001 Spine1": ("len", 0.17),
    "Bip001 Neck": ("len", 0.27),
    "Bip001 Head": ("len", 0.09),
    "Bip001 HeadNub": ("len", None),          # 由身高定：头顶 = stature
    "Bip001 L Clavicle": ("world", [-0.025, 0.215, 0.0]),
    "Bip001 L UpperArm": ("len", 0.15),       # 锁骨
    "Bip001 LUpArmTwist": ("len", 0.15),
    "Bip001 L Forearm": ("len", 0.29),        # 上臂
    "Bip001 L ForeTwist": ("len", 0.29),
    "Bip001 LUpArmTwist1": ("len", 0.145),
    "Bip001 L Hand": ("len", 0.26),           # 前臂
    "Bip001 L ForeTwist1": ("len", 0.13),
    "Bip001 L Finger0": ("local", [-0.025, 0.02, -0.03]),
    "Bip001 L Finger01": ("len", 0.035),
    "Bip001 L Finger0Nub": ("len", 0.03),
    "Bip001 L Finger1": ("local", [-0.095, 0.0, -0.026]),
    "Bip001 L Finger11": ("len", 0.042),
    "Bip001 L Finger1Nub": ("len", 0.042),
    "Bip001 L Finger2": ("local", [-0.097, 0.0, 0.0]),
    "Bip001 L Finger21": ("len", 0.046),
    "Bip001 L Finger2Nub": ("len", 0.046),
    "Bip001 L Finger3": ("local", [-0.088, 0.0, 0.027]),
    "Bip001 L Finger31": ("len", 0.04),
    "Bip001 L Finger3Nub": ("len", 0.04),
}
SOLE = 0.015          # 前脚掌关节离地高度

GRAY, ORANGE = 0, 1
COLORS = [(0.20, 0.21, 0.23), (0.98, 0.47, 0.08)]

# 部件：("prism", 骨, 底中心, 顶中心, (hx0, hz0), (hx1, hz1), 色)  —— 水平截面（模型空间 x/z），用于躯干、头、脚
#       ("seg", 骨, 起点关节, 终点关节, (hy0, hz0), (hy1, hz1), 色, 前后延伸 e0, e1, 截面中心偏移 (cy, cz))
#       截面用骨的局部 y/z 轴；起终点可写成 ("joint", 名) 或 ("along", 名, 距离)（沿该骨 -X 轴）
# 底中心 / 顶中心写成 ("j", 关节名, [dx, dy, dz])：关节位置 + 模型空间偏移


def mirror_name(n: str) -> str:
    return n.replace(" L ", " R ").replace("LUpArm", "RUpArm")


def proportion(name: str):
    if name in PROPORTIONS:
        return PROPORTIONS[name], False
    ln = name.replace(" R ", " L ").replace("RUpArm", "LUpArm")
    if ln != name and ln in PROPORTIONS:
        return PROPORTIONS[ln], True
    return None, False


def build_skeleton(tpl: dict, stature: float):
    sk = tpl["skeleton"]
    tw = bs.world_transforms([{"parent": b["parent"], "pos": b["pos"], "rot": b["rot"]} for b in sk])
    tpel = float(tpl["pelvis_height"])

    def make(k: float, head_len: float):
        bones = []
        for i, b in enumerate(sk):
            spec, right = proportion(b["name"])
            tp = b["pos"]
            if b["parent"] is None:
                pos = [0.0, 0.0, 0.0]
            elif spec is None:
                pos = bs.mul(tp, k)
            elif spec[0] == "len":
                L = head_len if spec[1] is None else spec[1]
                pos = bs.mul(bs.unit(tp), L) if bs.norm(tp) > 1e-6 else [0.0, 0.0, 0.0]
            elif spec[0] == "local":
                v = list(spec[1])
                pos = [v[0], v[1], -v[2]] if right else v
            else:
                v = list(spec[1])
                if right:
                    v[0] = -v[0]
                pos = bs.qrot(bs.qinv(tw[b["parent"]][1]), v)
            scale = [(-1.0 if s < 0 else 1.0) if abs(abs(s) - 1) < 1e-4 else float(s) for s in b["scale"]]
            bones.append({"name": b["name"], "parent": -1 if b["parent"] is None else b["parent"],
                          "pos": [round(v, 6) for v in pos], "rot": [float(v) for v in b["rot"]], "scale": scale})
        return bones

    names = [b["name"] for b in sk]
    # 先按 k=1 算出脚掌相对骨盆的高度差，再定骨盆高度让前脚掌关节离地 SOLE
    w = bs.world_transforms(make(1.0, 0.2))
    hip = w[names.index("Bip001")][0][1]
    toe = min(w[names.index(n)][0][1] for n in ("Bip001 L Toe0", "Bip001 R Toe0"))
    pel = (hip - toe) + SOLE
    k = pel / tpel
    w = bs.world_transforms(make(k, 0.2))
    hi = names.index("Bip001 Head")
    axis_y = bs.qrot(w[hi][1], [-1.0, 0.0, 0.0])[1]
    head_len = (stature - w[hi][0][1]) / axis_y
    bones = make(k, head_len)
    return bones, pel, k


def build_mesh(bones, mesh_bones):
    W = bs.world_transforms(bones)
    by = {b["name"]: i for i, b in enumerate(bones)}
    bidx = {n: i for i, n in enumerate(mesh_bones)}
    _, _, _, uvs = bs.palette_texture(COLORS)
    m = bs.MeshBuilder()

    def J(n):
        return W[by[n]][0]

    def axes(n):
        q = W[by[n]][1]
        return bs.qrot(q, [-1, 0, 0]), bs.qrot(q, [0, 1, 0]), bs.qrot(q, [0, 0, 1])

    def box(bone, corners, color):
        """corners: 8 个点，0-3 底面、4-7 顶面（同序环绕）。每面 4 个独立顶点（平面法线）。"""
        c = [sum(p[i] for p in corners) / 8 for i in range(3)]
        faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        bi = bidx[bone]
        for f in faces:
            P = [corners[i] for i in f]
            fc = [sum(p[i] for p in P) / 4 for i in range(3)]
            out = bs.sub(fc, c)
            nrm = bs.unit(bs.cross(bs.sub(P[1], P[0]), bs.sub(P[2], P[0])))
            if bs.dot(nrm, out) < 0:
                nrm = bs.mul(nrm, -1)
            vs = [m.vertex(p, nrm, uvs[color], [(bi, 1.0)]) for p in P]
            m.tri(vs[0], vs[1], vs[2], out)
            m.tri(vs[0], vs[2], vs[3], out)

    def prism(bone, p0, p1, h0, h1, color):
        X, Z = [1, 0, 0], [0, 0, 1]
        cs = []
        for p, (hx, hz) in ((p0, h0), (p1, h1)):
            for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                cs.append(bs.add(p, bs.add(bs.mul(X, sx * hx), bs.mul(Z, sz * hz))))
        box(bone, cs, color)

    def seg(bone, a, b, h0, h1, color, e0=0.0, e1=0.0, cyz=(0.0, 0.0), frame=None):
        _, Y, Z = axes(frame or bone)
        u = bs.unit(bs.sub(b, a))
        a = bs.sub(a, bs.mul(u, e0))
        b = bs.add(b, bs.mul(u, e1))
        off = bs.add(bs.mul(Y, cyz[0]), bs.mul(Z, cyz[1]))
        cs = []
        for p, (hy, hz) in ((a, h0), (b, h1)):
            for sy, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                cs.append(bs.add(bs.add(p, off), bs.add(bs.mul(Y, sy * hy), bs.mul(Z, sz * hz))))
        box(bone, cs, color)

    def along(n, d):
        X, _, _ = axes(n)
        return bs.add(J(n), bs.mul(X, d))

    def off(p, d):
        return bs.add(p, d)

    pel, spn, sp1, nck, hed, top = (J("Bip001 Pelvis"), J("Bip001 Spine"), J("Bip001 Spine1"), J("Bip001 Neck"),
                                    J("Bip001 Head"), J("Bip001 HeadNub"))
    # 躯干（水平截面，模型空间）
    prism("Bip001 Pelvis", off(pel, [0, -0.11, -0.01]), off(spn, [0, 0, -0.01]), (0.16, 0.105), (0.15, 0.10), GRAY)
    prism("Bip001 Pelvis", off(spn, [0, -0.035, -0.01]), off(spn, [0, 0.0, -0.01]), (0.158, 0.108), (0.158, 0.108), ORANGE)  # 腰带
    prism("Bip001 Spine", off(spn, [0, 0, -0.01]), off(sp1, [0, 0, -0.005]), (0.15, 0.10), (0.16, 0.105), GRAY)
    prism("Bip001 Spine1", off(sp1, [0, 0, -0.005]), off(nck, [0, -0.03, 0.0]), (0.16, 0.105), (0.19, 0.11), GRAY)
    prism("Bip001 Spine1", off(sp1, [0, 0.12, 0.10]), off(sp1, [0, 0.17, 0.12]), (0.13, 0.012), (0.15, 0.012), ORANGE)  # 胸前条
    prism("Bip001 Neck", off(nck, [0, -0.02, 0]), off(hed, [0, 0.02, 0]), (0.055, 0.055), (0.05, 0.055), GRAY)
    # 头：绑定姿势下竖直（模板头骨轴前倾约 23°，所以不沿骨轴摆），中心在头骨关节（颅底）前方 3 cm，顶到身高
    hc = [hed[0], 0.0, hed[2] + 0.03]
    prism("Bip001 Head", [hc[0], hed[1] - 0.01, hc[2]], [hc[0], top[1], hc[2]], (0.085, 0.10), (0.08, 0.095), GRAY)
    prism("Bip001 Head", [hc[0], hed[1] + 0.08, hc[2] + 0.10], [hc[0], hed[1] + 0.115, hc[2] + 0.11], (0.072, 0.012), (0.072, 0.012), ORANGE)  # 面罩
    for S in ("L", "R"):
        upa, fra, hnd = J("Bip001 %s UpperArm" % S), J("Bip001 %s Forearm" % S), J("Bip001 %s Hand" % S)
        seg("Bip001 %s Clavicle" % S, along("Bip001 %s Clavicle" % S, 0.06), upa, (0.07, 0.05), (0.075, 0.06), ORANGE, 0, 0.05)
        seg("Bip001 %s UpperArm" % S, upa, fra, (0.055, 0.055), (0.045, 0.045), GRAY, 0.02, 0.01)
        seg("Bip001 %s Forearm" % S, fra, hnd, (0.045, 0.045), (0.035, 0.038), GRAY, 0.01, 0.0)
        seg("Bip001 %s Hand" % S, hnd, along("Bip001 %s Hand" % S, 0.10), (0.024, 0.045), (0.022, 0.048), ORANGE, 0.015, 0.0)
        for f, w in (("0", 0.012), ("1", 0.011), ("2", 0.011), ("3", 0.018)):
            a, b, c = ("Bip001 %s Finger%s" % (S, f), "Bip001 %s Finger%s1" % (S, f), "Bip001 %s Finger%sNub" % (S, f))
            seg(a, J(a), J(b), (w, w), (w, w), ORANGE, 0.005, 0.0)
            seg(b, J(b), J(c), (w, w), (w * 0.9, w * 0.9), ORANGE, 0.0, 0.0)
        thi, clf, fot, toe, nub = (J("Bip001 %s Thigh" % S), J("Bip001 %s Calf" % S), J("Bip001 %s Foot" % S),
                                   J("Bip001 %s Toe0" % S), J("Bip001 %s Toe0Nub" % S))
        seg("Bip001 %s Thigh" % S, thi, clf, (0.08, 0.08), (0.06, 0.06), GRAY, 0.04, 0.01)
        seg("Bip001 %s Calf" % S, clf, fot, (0.06, 0.06), (0.045, 0.045), GRAY, 0.01, 0.0)
        # 脚：后跟到前脚掌（水平），绑脚骨；脚尖：前脚掌到趾尖，绑 Toe0（橙色鞋头）
        heel_z, ball_z = fot[2] - 0.06, toe[2]
        prism("Bip001 %s Foot" % S, [fot[0], 0.0, (heel_z + ball_z) / 2], [fot[0], fot[1] + 0.02, (heel_z + ball_z) / 2],
              (0.05, (ball_z - heel_z) / 2), (0.045, (ball_z - heel_z) / 2), GRAY)
        prism("Bip001 %s Toe0" % S, [toe[0], 0.0, (toe[2] + nub[2]) / 2], [toe[0], toe[1] + 0.03, (toe[2] + nub[2]) / 2],
              (0.05, (nub[2] - toe[2]) / 2), (0.045, (nub[2] - toe[2]) / 2), ORANGE)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("template")
    ap.add_argument("out")
    ap.add_argument("--name", default="pugilist")
    ap.add_argument("--stature", type=float, default=1.80)
    a = ap.parse_args()
    with open(a.template, encoding="utf-8") as f:
        tpl = json.load(f)
    bones, pel, k = build_skeleton(tpl, a.stature)
    mesh_bones = [b["name"] for b in bones if b["name"] != "All_Root"]
    mesh = build_mesh(bones, mesh_bones)
    w, h, rgba, _ = bs.palette_texture(COLORS)
    tex = a.name + "_body_basic.png"
    body = {"format": 1, "name": a.name, "variant": "basic", "template": tpl["model"], "pelvis_height": pel, "k": k,
            "stature": a.stature, "bones": bones,
            "mesh": {"name": a.name + "_body", "bones": mesh_bones, "rootBone": "Bip001"},
            "materials": [{"name": a.name + "_body", "texture": tex}]}
    path = bs.write_spec(a.out, body, mesh, {tex: (w, h, rgba)})
    ys = [p[1] for p in mesh.pos]
    print("mannequin: %d 骨, %d 顶点, %d 三角形, 骨盆高 %.3f (k=%.3f), 网格高 %.3f..%.3f -> %s"
          % (len(bones), mesh.vertex_count, len(mesh.idx) // 3, pel, k, min(ys), max(ys), path))


if __name__ == "__main__":
    main()
