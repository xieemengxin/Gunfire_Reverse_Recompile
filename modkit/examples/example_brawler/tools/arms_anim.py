"""拳师（英雄 540）技能手的动作：关键姿势（相机空间的手腕目标 + 拳的朝向）+ 缓动，逐帧解 IK 得到 68 根骨的姿态。

全部参数在这里改：POSES（关键姿势）、STATES（状态：时长、是否循环、关键帧与缓动、叠加的晃动）。
相机空间：x 右、y 上、z 前（技能手根 = 主相机）；拳朝向 fist = Hand 骨 -X（指根方向），palm = 掌心方向（Hand +Y），
pole = 肘的朝向提示，reach = 肩向目标前探的比例（0..1）。
"""
import math

import numpy as np

import arms_rig as R

FPS = 60          # 全部状态时长都是 1/60 秒的整数倍（0.25、0.15、0.35 ……），clip 首尾帧都落在采样点上
GAUNTLET = "pugilist_gauntlet_R"
HAND_R = "hero_fpp_%d_A_R"


def T(pos, fist, palm, pole, reach=0.0):
    return R.ArmTarget(pos, fist, palm, pole, reach)


FIST = {"fingers": (70, 80, 50), "thumb": (40, 25, 30)}
OPEN = {"fingers": (-4, -18, -6), "thumb": (-10, -5, -5), "spread": 6}
POLE_R, POLE_L = (1.0, -1.0, -0.2), (-1.0, -1.0, -0.2)

POSES = {
    # 架势：右拳套在画面右下、拳面朝前，左拳护在左下
    "idle": {"R": T((0.25, -0.23, 0.84), (-0.12, 0.32, 1), (-0.45, -0.88, 0.15), POLE_R),
             "L": T((-0.29, -0.27, 0.80), (0.2, 0.36, 1), (0.5, -0.85, 0.15), POLE_L)},
    # 画面外的低位（进场起点 / 退场终点）
    "low": {"R": T((0.40, -0.86, 0.48), (0.15, 0.85, 0.5), (-0.8, -0.2, -0.5), POLE_R),
            "L": T((-0.42, -0.88, 0.45), (-0.15, 0.85, 0.5), (0.8, -0.2, -0.5), POLE_L)},
    # 炮口后坐：拳往回顶、拳面上扬
    "recoil": {"R": T((0.29, -0.29, 0.70), (0.02, 0.58, 1), (-0.55, -0.83, 0.25), POLE_R),
               "L": T((-0.31, -0.39, 0.79), (0.18, 0.3, 1), (0.6, -0.78, 0.05), POLE_L)},
    # 蓄力：右拳后拉到肩前，左手前护
    "charge": {"R": T((0.34, -0.22, 0.58), (-0.08, 0.3, 1), (-0.5, -0.86, 0.0), (1.0, -0.6, -0.8)),
               "L": T((-0.24, -0.31, 0.86), (0.25, 0.35, 1), (0.6, -0.78, 0.05), POLE_L)},
    # 直拳打出：拳打向画面中央前方
    "punch": {"R": T((0.09, -0.17, 1.24), (-0.04, 0.06, 1), (-0.3, -0.95, 0.0), (1.0, -0.8, 0.1), 1.0),
              "L": T((-0.34, -0.43, 0.62), (0.15, 0.4, 1), (0.6, -0.78, 0.05), POLE_L)},
    # 上勾拳：先沉到右下，再自下而上勾到画面中上
    "upper_low": {"R": T((0.24, -0.52, 0.70), (0.05, 0.9, 0.45), (-0.25, 0.1, -1), (1.0, -0.6, -0.3)),
                  "L": T((-0.31, -0.36, 0.82), (0.18, 0.3, 1), (0.6, -0.78, 0.05), POLE_L)},
    "upper_top": {"R": T((0.08, 0.02, 0.92), (-0.05, 1, 0.3), (-0.2, 0.0, -1), (1.0, -0.6, 0.1), 0.8),
                  "L": T((-0.33, -0.42, 0.70), (0.15, 0.4, 1), (0.6, -0.78, 0.05), POLE_L)},
    # 砸地：双拳并拢举过头，再自上而下砸到前下方
    "slam_up": {"R": T((0.13, 0.15, 0.84), (-0.1, 0.8, 0.8), (-1, 0.0, 0.1), (0.6, -1.0, 0.2), 1.0),
                "L": T((-0.13, 0.15, 0.84), (0.1, 0.8, 0.8), (1, 0.0, 0.1), (-0.6, -1.0, 0.2), 1.0)},
    "slam_down": {"R": T((0.16, -0.31, 1.02), (0.0, -0.8, 1), (-1, 0.0, 0.0), (1.0, -0.6, 0.0), 1.0),
                  "L": T((-0.16, -0.31, 1.02), (0.0, -0.8, 1), (1, 0.0, 0.0), (-1.0, -0.6, 0.0), 1.0)},
    # 大招：升空蓄势（右拳套收到肩上方、左手张开前伸）-> 悬停 -> 俯冲（双拳朝前下）-> 落地冲击
    "ult_cock": {"R": T((0.33, -0.06, 0.74), (-0.1, 1, 0.45), (-0.85, 0.0, -0.5), (1.0, -0.8, -0.3), 0.3),
                 "L": T((-0.40, -0.26, 0.82), (-0.25, 0.25, 1), (0.25, -1, 0.1), POLE_L)},
    "ult_dive": {"R": T((0.20, -0.30, 1.02), (0.0, -0.45, 1), (-0.4, -0.9, 0.0), (1.0, -0.4, 0.0), 0.8),
                 "L": T((-0.22, -0.32, 0.98), (0.0, -0.45, 1), (0.4, -0.9, 0.0), (-1.0, -0.4, 0.0), 0.8)},
    "ult_land": {"R": T((0.18, -0.34, 1.0), (0.0, -0.6, 1), (-0.5, -0.5, -0.7), (1.0, -0.5, 0.0), 1.0),
                 "L": T((-0.20, -0.34, 0.97), (0.0, -0.6, 1), (0.5, -0.5, -0.7), (-1.0, -0.5, 0.0), 1.0)},
}


def wave(t, length, cycles, phase=0.0):
    """循环状态里用的周期函数：在 length 内正好 cycles 个周期，首尾无缝。"""
    return math.sin(2 * math.pi * cycles * t / length + phase)


def bob(amp, cycles=1):
    def f(t, length):
        return {"R": (0.0, amp * wave(t, length, cycles), amp * 0.6 * wave(t, length, cycles, 1.2)),
                "L": (0.0, amp * wave(t, length, cycles, 0.7), amp * 0.6 * wave(t, length, cycles, 2.0))}
    return f


def shake(amp, cycles=(5, 7, 11)):
    def f(t, length):
        a, b, c = cycles
        return {"R": (amp * wave(t, length, a, 0.3), amp * wave(t, length, b, 1.1), amp * 0.5 * wave(t, length, c, 2.2)),
                "L": (amp * 0.6 * wave(t, length, b, 0.9), amp * 0.6 * wave(t, length, c, 0.1), amp * 0.4 * wave(t, length, a, 1.7))}
    return f


# 状态：name, length(秒), loop, keys=[(时刻, 姿势名, 到达该帧的缓动)], wobble=叠加位移, next=一次性状态结束后去哪
STATES = [
    {"name": "Hidden", "length": 1.0 / FPS, "loop": True, "hidden": True},
    {"name": "Enter", "length": 0.30, "loop": False, "next": "FormIdle",
     "keys": [(0.0, "low", None), (0.30, "idle", "out_back")]},
    {"name": "FormIdle", "length": 2.0, "loop": True, "keys": [(0.0, "idle", None)], "wobble": bob(0.008)},
    {"name": "CannonFire", "length": 0.25, "loop": False, "next": "FormIdle",
     "keys": [(0.0, "idle", None), (0.035, "recoil", "snap"), (0.25, "idle", "inout")]},
    {"name": "ChargeStart", "length": 0.15, "loop": False, "next": "ChargeLoop",
     "keys": [(0.0, "idle", None), (0.15, "charge", "out")]},
    {"name": "ChargeLoop", "length": 0.5, "loop": True, "keys": [(0.0, "charge", None)], "wobble": shake(0.0045)},
    {"name": "Punch", "length": 0.35, "loop": False, "next": "FormIdle",
     "keys": [(0.0, "charge", None), (0.08, "punch", "snap"), (0.16, "punch", "linear"), (0.35, "idle", "inout")]},
    {"name": "Uppercut", "length": 0.45, "loop": False, "next": "FormIdle",
     "keys": [(0.0, "idle", None), (0.12, "upper_low", "inout"), (0.24, "upper_top", "snap"), (0.30, "upper_top", "linear"),
              (0.45, "idle", "inout")]},
    {"name": "SlamRaise", "length": 0.25, "loop": False, "next": "SlamHold",
     "keys": [(0.0, "idle", None), (0.25, "slam_up", "out")]},
    {"name": "SlamHold", "length": 0.6, "loop": True, "keys": [(0.0, "slam_up", None)], "wobble": shake(0.004, (3, 5, 8))},
    {"name": "SlamLand", "length": 0.35, "loop": False, "next": "FormIdle",
     "keys": [(0.0, "slam_up", None), (0.09, "slam_down", "in"), (0.20, "slam_down", "linear"), (0.35, "idle", "inout")]},
    {"name": "UltRise", "length": 0.5, "loop": False, "next": "UltHover",
     "keys": [(0.0, "idle", None), (0.5, "ult_cock", "inout")]},
    {"name": "UltHover", "length": 1.0, "loop": True, "keys": [(0.0, "ult_cock", None)], "wobble": bob(0.018)},
    {"name": "UltDive", "length": 0.4, "loop": True, "keys": [(0.0, "ult_dive", None)], "wobble": shake(0.006, (4, 6, 10))},
    {"name": "UltLand", "length": 0.5, "loop": False, "next": "FormIdle",
     "keys": [(0.0, "ult_dive", None), (0.07, "ult_land", "snap"), (0.20, "ult_land", "linear"), (0.5, "idle", "inout")]},
    {"name": "Exit", "length": 0.30, "loop": False, "next": "Hidden",
     "keys": [(0.0, "idle", None), (0.30, "low", "in")]},
]


def curls_for(state):
    if state["name"] in ("UltRise", "UltHover"):
        return {"R": FIST, "L": OPEN}
    return {"R": FIST, "L": FIST}


def renderers_for(state, career=540):
    """渲染开关（SkinnedMeshRenderer.m_Enabled 常量曲线）：藏手时普通右手开、拳套关；其余状态反过来。"""
    hidden = bool(state.get("hidden"))
    return {GAUNTLET: 0 if hidden else 1, HAND_R % career: 1 if hidden else 0}


def frame_count(state):
    return max(2, int(round(state["length"] * FPS)) + 1)


def targets_at(state, t):
    keys = state["keys"]
    pose = None
    if t <= keys[0][0] or len(keys) == 1:
        pose = {s: POSES[keys[0][1]][s] for s in R.SIDES}
    else:
        for (t0, p0, _), (t1, p1, e) in zip(keys, keys[1:]):
            if t <= t1 + 1e-9:
                s = R.ease(e or "linear", (t - t0) / max(t1 - t0, 1e-9))
                pose = {side: POSES[p0][side].lerp(POSES[p1][side], s) for side in R.SIDES}
                break
        if pose is None:
            pose = {s: POSES[keys[-1][1]][s] for s in R.SIDES}
    wob = state.get("wobble")
    if wob:
        d = wob(t, state["length"])
        pose = {s: pose[s].moved(d[s]) for s in R.SIDES}
    return pose


def evaluate(sk, state, poser=None):
    """-> [(帧号, {骨路径: 4x4 世界矩阵}, 诊断)]（30 fps，含首尾帧；循环状态末帧 = 首帧）。"""
    poser = poser or R.Poser(sk, "ready")
    n = frame_count(state)
    out = []
    if state.get("hidden"):
        W = sk.world(sk.poses["hide"])
        return [(i, W, {}) for i in range(n)]
    for i in range(n):
        t = min(i / FPS, state["length"])
        if state["loop"] and i == n - 1:
            t = 0.0
        _, W, diag = poser.pose(targets_at(state, t), curls_for(state))
        out.append((i, W, diag))
    return out


def build_description(career=540):
    """Unity 构建入口（GFModHeroHandBuild）用的状态描述。"""
    return [{"name": s["name"], "take": s["name"], "loop": bool(s["loop"]), "next": s.get("next"),
             "length": s["length"], "renderers": renderers_for(s, career)} for s in STATES]
