"""第一人称手臂（技能手 / 武器手）的骨架常量与纯 Python 几何工具（不依赖 UnityPy / numpy）。

- WEAPON_FPP_BONES：全部第一人称武器预制体 `<外形号>_Right|_Left/Home/Bip001` 子树与 101 技能手共用的 68 根 Biped 骨（先序）。
  换武器时游戏（HeroHandSkinCtrl.ChangeHandSkin）按骨骼**名字**在武器的 Home/Bip001 下找同名节点组成新的骨骼数组，
  找不到的骨被跳过（数组错位），所以英雄手臂网格 `hero_fpp_<Career>_A_L/R` 只能蒙这些骨。
- 矩阵是行主序 16 元列表（与 glb.mat_* 一致），四元数 [x, y, z, w]，Unity 左手系、局部变换 = T·R·S。
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence

from . import animclip, glb

HAND_LAYER = 8          # 第一人称武器相机 WeaponCam 只渲染第 8 层

WEAPON_FPP_BONES = (
    "Bip001", "Bip001 Footsteps", "Bip001 Pelvis", "Bip001 L Thigh", "Bip001 L Calf", "Bip001 L Foot",
    "Bip001 L Toe0", "Bip001 L Toe0Nub", "Bip001 R Thigh", "Bip001 R Calf", "Bip001 R Foot", "Bip001 R Toe0",
    "Bip001 R Toe0Nub", "Bip001 Spine", "Bip001 Spine1", "Bip001 Neck", "Bip001 Head", "Bip001 HeadNub",
    "Bip001 L Clavicle", "Bip001 L UpperArm", "Bip001 L Forearm", "Bip001 L Hand", "Bip001 L Finger0",
    "Bip001 L Finger01", "Bip001 L Finger02", "Bip001 L Finger0Nub", "Bip001 L Finger1", "Bip001 L Finger11",
    "Bip001 L Finger12", "Bip001 L Finger1Nub", "Bip001 L Finger2", "Bip001 L Finger21", "Bip001 L Finger22",
    "Bip001 L Finger2Nub", "Bip001 L Finger3", "Bip001 L Finger31", "Bip001 L Finger32", "Bip001 L Finger3Nub",
    "Bip001 L ForeTwist", "Bip001 L ForeTwist1", "Bip001 LUpArmTwist", "Bip001 LUpArmTwist1", "Bip001 R Clavicle",
    "Bip001 R UpperArm", "Bip001 R Forearm", "Bip001 R Hand", "Bip001 R Finger0", "Bip001 R Finger01",
    "Bip001 R Finger02", "Bip001 R Finger0Nub", "Bip001 R Finger1", "Bip001 R Finger11", "Bip001 R Finger12",
    "Bip001 R Finger1Nub", "Bip001 R Finger2", "Bip001 R Finger21", "Bip001 R Finger22", "Bip001 R Finger2Nub",
    "Bip001 R Finger3", "Bip001 R Finger31", "Bip001 R Finger32", "Bip001 R Finger3Nub", "Bip001 R ForeTwist",
    "Bip001 R ForeTwist1", "Bip001 RUpArmTwist", "Bip001 RUpArmTwist1", "Bip001 Prop1", "Bip001 Prop2",
)
WEAPON_FPP_BONE_SET = frozenset(WEAPON_FPP_BONES)

IDENTITY = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def is_bone(name: str) -> bool:
    return name.startswith("Bip001")


def qnorm(q: Sequence[float]) -> List[float]:
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return [v / n for v in q]


def trs(p: Sequence[float], q: Sequence[float], s: Sequence[float]) -> List[float]:
    """局部变换矩阵（四元数先归一化：原版数据里有模长 0.999 的四元数，Unity 播放时也会归一化）。"""
    return glb.mat_trs(p, qnorm(q), s)


def translation(m: Sequence[float]) -> List[float]:
    return [m[3], m[7], m[11]]


def max_abs_diff(a: Sequence[float], b: Sequence[float]) -> float:
    return max(abs(x - y) for x, y in zip(a, b))


# ---------------------------------------------------------------- 预制体层级 -> 节点表
def tree_to_nodes(root: dict) -> List[dict]:
    """预制体层级树（export_core 的 prefabs/*.json 的 root 形式）-> 节点表（先序，不含根自身）。

    每项 {path, name, parent, position, rotation, scale, layer, active, bone}；path/parent 相对根（根的直接子节点 parent 为 ""）。
    """
    out: List[dict] = []
    rp = root["path"]

    def rel(p: str) -> str:
        return p[len(rp) + 1:] if p.startswith(rp + "/") else ""

    def walk(n: dict, parent: str):
        for c in n["children"]:
            r = rel(c["path"])
            loc = c["local"]
            out.append({"path": r, "name": c["name"], "parent": parent, "position": list(loc["position"]),
                        "rotation": list(loc["rotation"]), "scale": list(loc["scale"]), "layer": c.get("layer", 0),
                        "active": bool(c.get("active", True)), "bone": is_bone(c["name"])})
            walk(c, r)

    walk(root, "")
    return out


def world_matrices(nodes: Iterable[dict], overrides: Optional[Dict[str, dict]] = None) -> Dict[str, List[float]]:
    """节点表（先序）-> {相对根的路径: 相对根的世界矩阵}；overrides: 路径 -> {position/rotation/scale}（缺的分量用节点默认）。"""
    overrides = overrides or {}
    W: Dict[str, List[float]] = {}
    for n in nodes:
        o = overrides.get(n["path"]) or {}
        M = trs(o.get("position", n["position"]), o.get("rotation", n["rotation"]), o.get("scale", n["scale"]))
        W[n["path"]] = glb.mat_mul(W[n["parent"]], M) if n["parent"] else M
    return W


def sample_locals(clip: animclip.Clip, t: float) -> Dict[str, dict]:
    """clip（路径已反查）在 t 时刻的 Transform 局部分量：路径 -> {position/rotation/scale}（只含 clip 覆盖的分量）。"""
    out: Dict[str, dict] = {}
    for c in clip.curves:
        if c.path is None or c.type_id != animclip.TYPE_TRANSFORM or c.kind not in ("position", "rotation", "scale"):
            continue
        out.setdefault(c.path, {})[c.kind] = animclip.sample_curve(c, t)
    return out


def full_locals(nodes: Iterable[dict], partial: Dict[str, dict], bones_only: bool = True) -> Dict[str, dict]:
    """把 clip 的局部分量补全成每根骨的完整局部 TRS（clip 没覆盖的取预制体默认；四元数归一化）。"""
    out: Dict[str, dict] = {}
    for n in nodes:
        if bones_only and not n["bone"]:
            continue
        o = partial.get(n["path"]) or {}
        out[n["path"]] = {"position": [float(v) for v in o.get("position", n["position"])],
                          "rotation": qnorm(o.get("rotation", n["rotation"])),
                          "scale": [float(v) for v in o.get("scale", n["scale"])]}
    return out


def bindpose_errors(W: Dict[str, List[float]], smr_path: str, bone_paths: Sequence[Optional[str]],
                    bindposes: Sequence[Sequence[float]]) -> List[float]:
    """每根骨 bindpose 与 inv(骨骼世界)·渲染器世界（预制体静止姿态）的最大元素差；骨骼路径缺失记 inf。"""
    errs = []
    Ws = W.get(smr_path, IDENTITY)
    for p, bp in zip(bone_paths, bindposes):
        if p is None or p not in W:
            errs.append(float("inf"))
            continue
        exp = glb.mat_mul(glb.mat_inv(W[p]), Ws)
        errs.append(max_abs_diff(exp, bp))
    return errs
