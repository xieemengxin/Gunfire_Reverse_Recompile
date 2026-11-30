"""保留作者骨架的共用输入转换；FPP / TPP 不另抄权重与动画的归一化规则。"""
from __future__ import annotations

import copy
import math

from . import glb
from .rigmath import decompose_trs


def meshes(source, rename, scale=1):
    result = []
    for m in source:
        if not (len(m["positions"]) == len(m["normals"]) == len(m["uv0"]) == len(m["weights"])):
            raise ValueError("网格 %s 的位置 / 法线 / UV / 权重数量不一致" % m["name"])
        weights = []
        for i, row in enumerate(m["weights"]):
            if not row or any(not math.isfinite(w) or w < 0 or p not in rename for p, w in row):
                raise ValueError("网格 %s 顶点 %d 的骨 / 权重无效" % (m["name"], i))
            active = [(p, w) for p, w in row if w > 0]
            if not active or len(active) > 4:
                raise ValueError("网格 %s 顶点 %d 需要 1–4 个正权重" % (m["name"], i))
            total = sum(w for _, w in active)
            weights.append([[rename[p], w / total] for p, w in active])
        result.append(dict(copy.deepcopy(m), positions=[[v * scale for v in p] for p in m["positions"]], weights=weights))
    return result


def action_frames(action, nodes, rename, scale=1):
    """源归一化世界矩阵 -> 已改名的世界矩阵；只烘焙统一尺度，不吞作者的局部 TRS。"""
    frames = []
    for row in action["frames"]:
        world = {p: list(v["matrix"] if "matrix" in v else glb.mat_trs(v["position"], v["rotation"], v["scale"])) for p, v in row.items()}
        for m in world.values():
            for i in (3, 7, 11):
                m[i] *= scale
        for n in nodes:
            p, parent = n["path"], n["parent"]
            local = glb.mat_mul(glb.mat_inv(world[parent]), world[p]) if parent else world[p]
            try:
                decompose_trs(local)
            except ValueError as e:
                raise ValueError("源动作骨 %s: %s" % (p, e)) from e
        frames.append({rename[p]: m for p, m in world.items()})
    return frames
