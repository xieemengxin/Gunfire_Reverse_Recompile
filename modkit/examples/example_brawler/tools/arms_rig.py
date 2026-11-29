"""拳师（英雄 540）第一人称手臂：骨架、正向运动学、两段式 IK（纯 numpy，Blender 内外都能用）。

坐标：Unity 的技能手根空间 = 主相机空间（x 右、y 上、z 前），矩阵 4x4、列向量，局部变换 T·R·S，四元数 [x,y,z,w]。
Biped 骨骼沿局部 -X 方向；肘是绕 UpperArm 局部 Z 的铰链（原版 Forearm 的局部旋转只有 Z 分量）。
手的局部系：-X 指向手指、+Y 是掌心方向（手指绕 Z 负方向弯曲时朝 +Y 收）、+Z 朝食指一侧。
"""
import json
import math

import numpy as np

SIDES = ("L", "R")


# ---------------------------------------------------------------- 四元数 / 矩阵
def qmat(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_q(m):
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = math.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4, (m[1, 0] - m[0, 1]) / s)
    q = np.array(q)
    return q / np.linalg.norm(q)


def trs(p, q, s):
    M = np.eye(4)
    M[:3, :3] = qmat(q) * np.asarray(s, float)[None, :]
    M[:3, 3] = p
    return M


def decompose(M):
    """4x4 -> (p, q, s)。行列式为负（原版 *Nub 骨的 scale -1）时取 -M 的旋转、缩放取负（同 Unity 侧）。"""
    p = M[:3, 3].copy()
    c = M[:3, :3].copy()
    s = np.linalg.norm(c, axis=0)
    if np.linalg.det(c) < 0:
        c, s = -c, -s
    return p, mat_q(c / np.abs(s)[None, :]), s


def axis_angle(axis, ang):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    x, y, z = a
    c, s = math.cos(ang), math.sin(ang)
    C = 1 - c
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])


def rot_between(a, b):
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    s = np.linalg.norm(v)
    c = float(np.dot(a, b))
    if s < 1e-9:
        return np.eye(3)
    return axis_angle(v, math.atan2(s, c))


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def rot4(R, p):
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = p
    return M


# ---------------------------------------------------------------- 骨架
class Skeleton:
    """skeleton.json（gfmod export hand 的产物）里的 Bip001 骨架。"""

    def __init__(self, skel_doc, poses_doc=None):
        self.doc = skel_doc
        self.bones = [n for n in skel_doc["nodes"] if n["bone"]]
        self.paths = [n["path"] for n in self.bones]
        self.by_name = {n["name"]: n["path"] for n in self.bones}
        self.name_of = {n["path"]: n["name"] for n in self.bones}
        self.parent = {n["path"]: (n["parent"] or None) for n in self.bones}
        self.rest_local = {n["path"]: trs(n["position"], n["rotation"], n["scale"]) for n in self.bones}
        self.rest_world = self.world(self.rest_local)
        self.poses = {}
        if poses_doc:
            for k, v in poses_doc["poses"].items():
                self.poses[k] = {p: trs(L["position"], L["rotation"], L["scale"]) for p, L in v["locals"].items()}

    @classmethod
    def load(cls, skel_path, poses_path=None):
        with open(skel_path, encoding="utf-8") as f:
            s = json.load(f)
        p = None
        if poses_path:
            with open(poses_path, encoding="utf-8") as f:
                p = json.load(f)
        return cls(s, p)

    def p(self, name):
        return self.by_name[name]

    def world(self, local):
        W = {}
        for r in self.paths:
            L = local.get(r, self.rest_local[r])
            par = self.parent[r]
            W[r] = W[par] @ L if par else L.copy()
        return W

    def locals_from_world(self, W):
        out = {}
        for r in self.paths:
            par = self.parent[r]
            out[r] = np.linalg.inv(W[par]) @ W[r] if par else W[r].copy()
        return out

    def bone_len(self, name):
        return float(np.linalg.norm(self.rest_local[self.p(name)][:3, 3]))


# ---------------------------------------------------------------- 手臂 IK
FINGERS = {"index": 1, "middle": 2, "ring": 3}


class ArmTarget:
    """一只手的目标（相机空间）：腕（Hand 骨原点）位置、拳的朝向（指根方向 = Hand -X）、掌心朝向（Hand +Y）、肘的朝向提示、肩前探比例。"""

    __slots__ = ("pos", "fist", "palm", "pole", "reach")

    def __init__(self, pos, fist, palm, pole, reach=0.0):
        self.pos = np.asarray(pos, float)
        self.fist = unit(fist)
        self.palm = unit(palm)
        self.pole = unit(pole)
        self.reach = float(reach)

    def frame(self):
        """手的朝向矩阵（列 = Hand 的局部 X/Y/Z 在相机空间的方向）。"""
        xh = -self.fist
        yh = unit(self.palm - np.dot(self.palm, xh) * xh)
        return np.column_stack([xh, yh, np.cross(xh, yh)])

    def lerp(self, o, s):
        """位置线性插值；手的朝向整体做四元数球面插值（角速度均匀，不会像分别插值拳向 / 掌向那样中途突然甩过去）。"""
        q = slerp(mat_q(self.frame()), mat_q(o.frame()), s)
        Rm = qmat(q)
        return ArmTarget(self.pos + (o.pos - self.pos) * s, -Rm[:, 0], Rm[:, 1],
                         nlerp(self.pole, o.pole, s), self.reach + (o.reach - self.reach) * s)

    def moved(self, dp=(0, 0, 0), fist_rot=None):
        f, pa = self.fist, self.palm
        if fist_rot is not None:
            f, pa = fist_rot @ f, fist_rot @ pa
        return ArmTarget(self.pos + np.asarray(dp, float), f, pa, self.pole, self.reach)


def slerp(q0, q1, s):
    q0, q1 = np.asarray(q0, float), np.asarray(q1, float)
    d = float(np.dot(q0, q1))
    if d < 0:
        q1, d = -q1, -d
    if d > 0.9995:
        q = q0 + (q1 - q0) * s
        return q / np.linalg.norm(q)
    th = math.acos(d)
    return (math.sin((1 - s) * th) * q0 + math.sin(s * th) * q1) / math.sin(th)


def nlerp(a, b, s):
    v = a + (b - a) * s
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else a


class Poser:
    """在基础姿态（ready）上按目标解两只手臂，产出 68 根骨的局部矩阵。"""

    def __init__(self, sk: Skeleton, base="ready"):
        self.sk = sk
        self.base = dict(sk.poses.get(base) or sk.rest_local)
        n = sk.p
        self.chain = {}
        for s in SIDES:
            tw = "Bip001 %sUpArmTwist" % s
            self.chain[s] = {
                "clav": n("Bip001 %s Clavicle" % s), "upper": n("Bip001 %s UpperArm" % s),
                "fore": n("Bip001 %s Forearm" % s), "hand": n("Bip001 %s Hand" % s),
                "uptw": n(tw), "uptw1": n(tw + "1"), "fotw": n("Bip001 %s ForeTwist" % s),
                "fotw1": n("Bip001 %s ForeTwist1" % s),
            }
        self.la = sk.bone_len("Bip001 R Forearm")      # 上臂长（UpperArm -> Forearm）
        self.lb = sk.bone_len("Bip001 R Hand")         # 前臂长（Forearm -> Hand）
        R = sk.rest_world
        self.tw_ofs = {}
        for s, c in self.chain.items():
            self.tw_ofs[s] = {"uptw": np.linalg.inv(R[c["upper"]]) @ R[c["uptw"]],
                              "fotw": np.linalg.inv(R[c["fore"]]) @ R[c["fotw"]]}

    def pose(self, targets, curls=None, base_local=None):
        """targets: {"L"/"R": ArmTarget}；curls: {"L"/"R": FingerCurl 或 dict}。返回 (局部矩阵 dict, 世界矩阵 dict, 诊断)。"""
        L = dict(base_local or self.base)
        W = self.sk.world(L)
        diag = {}
        for s, tg in targets.items():
            diag[s] = self._arm(L, W, s, tg)
            W = self.sk.world(L)
        for s, cu in (curls or {}).items():
            finger_curl(self.sk, L, s, cu)
        W = self.sk.world(L)
        return L, W, diag

    def _arm(self, L, W, s, tg):
        c = self.chain[s]
        sk = self.sk
        par = sk.parent
        # 锁骨：朝目标方向转一点（肩前探），绕锁骨关节
        Wc = W[c["clav"]]
        cpos = Wc[:3, 3]
        sh = (Wc @ L[c["upper"]])[:3, 3]
        if tg.reach:
            d0 = unit(sh - cpos)
            d1 = nlerp(d0, unit(tg.pos - cpos), min(max(tg.reach, 0.0), 1.0) * 0.35)
            Rc = rot_between(d0, d1)
            Wc = rot4(Rc @ Wc[:3, :3], cpos)
            L[c["clav"]] = np.linalg.inv(W[par[c["clav"]]]) @ Wc
            sh = (Wc @ L[c["upper"]])[:3, 3]
        a, b = self.la, self.lb
        D = tg.pos - sh
        dist = float(np.linalg.norm(D))
        Dh = D / dist
        dmax = (a + b) * 0.995
        dmin = abs(a - b) + 0.02
        clamped = dist > dmax or dist < dmin
        dist = min(max(dist, dmin), dmax)
        T = sh + Dh * dist
        p = tg.pole - np.dot(tg.pole, Dh) * Dh
        if np.linalg.norm(p) < 1e-6:
            p = np.cross(Dh, [0, 0, 1.0])
        p = unit(p)
        ca = (a * a + dist * dist - b * b) / (2 * a * dist)
        al = math.acos(min(max(ca, -1.0), 1.0))
        E = sh + a * (math.cos(al) * Dh + math.sin(al) * p)
        z = unit(np.cross(p, Dh))                        # 肘铰链轴 = UpperArm / Forearm 的局部 Z
        xu = -unit(E - sh)
        Ru = np.column_stack([xu, np.cross(z, xu), z])
        xf = -unit(T - E)
        Rf = np.column_stack([xf, np.cross(z, xf), z])
        xh = -tg.fist
        yh = unit(tg.palm - np.dot(tg.palm, xh) * xh)
        Rh = np.column_stack([xh, yh, np.cross(xh, yh)])
        Wu, Wf, Wh = rot4(Ru, sh), rot4(Rf, E), rot4(Rh, T)
        Wcl = Wc
        L[c["upper"]] = np.linalg.inv(Wcl) @ Wu
        L[c["fore"]] = np.linalg.inv(Wu) @ Wf
        L[c["hand"]] = np.linalg.inv(Wf) @ Wh
        # 扭转骨：同位同父，按静止相对关系跟 UpperArm / Forearm 走；1 号保持静止局部
        L[c["uptw"]] = np.linalg.inv(Wcl) @ (Wu @ self.tw_ofs[s]["uptw"])
        L[c["fotw"]] = np.linalg.inv(Wu) @ (Wf @ self.tw_ofs[s]["fotw"])
        L[c["uptw1"]] = self.sk.rest_local[c["uptw1"]]
        L[c["fotw1"]] = self.sk.rest_local[c["fotw1"]]
        wrist_bend = math.degrees(math.acos(min(1.0, max(-1.0, float(np.dot(-xf, tg.fist))))))
        return {"clamped": clamped, "elbow": E, "shoulder": sh, "wrist": T, "wrist_bend": wrist_bend}


def finger_curl(sk, L, side, cu):
    """手指弯曲（度）：cu = {"fingers": [根, 中, 末], "thumb": [根, 中, 末], "spread": 度}；在静止局部上绕 Z 负方向弯（朝掌心）。"""
    fingers = cu.get("fingers", (0, 0, 0))
    thumb = cu.get("thumb", (0, 0, 0))
    spread = cu.get("spread", 0.0)
    for name, i in FINGERS.items():
        for j, suffix in enumerate(("", "1", "2")):
            r = sk.p("Bip001 %s Finger%d%s" % (side, i, suffix))
            R = axis_angle([0, 0, 1], -math.radians(fingers[j] * (1.0 + 0.08 * (i - 2) * (j == 0))))
            if j == 0 and spread:
                R = axis_angle([0, 1, 0], math.radians(spread * (i - 2))) @ R
            L[r] = sk.rest_local[r] @ rot4(R, [0, 0, 0])
    for j, suffix in enumerate(("", "1", "2")):
        r = sk.p("Bip001 %s Finger0%s" % (side, suffix))
        L[r] = sk.rest_local[r] @ rot4(axis_angle([0, 0, 1], -math.radians(thumb[j])), [0, 0, 0])


# ---------------------------------------------------------------- 缓动
def ease(name, s):
    s = min(max(s, 0.0), 1.0)
    if name == "linear":
        return s
    if name == "in":
        return s * s * s
    if name == "out":
        return 1 - (1 - s) ** 3
    if name == "inout":
        return 3 * s * s - 2 * s * s * s
    if name == "out_back":
        c = 1.6
        return 1 + (c + 1) * (s - 1) ** 3 + c * (s - 1) ** 2
    if name == "snap":                  # 很快到位（出拳）
        return 1 - (1 - s) ** 5
    if name == "hold":
        return 0.0
    raise ValueError("未知缓动 %s" % name)
