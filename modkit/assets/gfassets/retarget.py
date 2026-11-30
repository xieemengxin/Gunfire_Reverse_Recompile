"""自定义骨架的纯数学部分（Unity 空间，四元数 xyzw）。不依赖 Blender / UnityPy。

矩阵和已有四元数运算复用 handskel / rigmath；本模块只增加静止骨向对齐和解析两段 IK。
运行时 C# 将使用同一组输入输出向量核对，不在渲染回调里求解（custom_skeleton.md §6）。
"""
from __future__ import annotations

import math

from .rigmath import qmul, qrot, qinv


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def add(a, b):
    return [x + y for x, y in zip(a, b)]


def sub(a, b):
    return [x - y for x, y in zip(a, b)]


def mul(a, k):
    return [x * k for x in a]


def length(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = length(a)
    if n <= 1e-12:
        raise ValueError("方向向量长度为 0")
    return mul(a, 1 / n)


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def qnorm(q):
    n = length(q)
    if n <= 1e-12:
        raise ValueError("四元数长度为 0")
    return mul(q, 1 / n)


def between(a, b, antiparallel_axis):
    """最短摆动；180° 时使用明确给定的静止平面，不随机挑一根世界轴。"""
    a, b = unit(a), unit(b)
    c = max(-1.0, min(1.0, dot(a, b)))
    if c < -1 + 1e-10:
        axis = unit(sub(antiparallel_axis, mul(a, dot(antiparallel_axis, a))))
        return axis + [0.0]
    return qnorm(cross(a, b) + [1 + c])


def rest_offset(template_rotation, author_rotation, author_axis, author_normal, template_direction, template_normal):
    """骨向 + 掌面双轴对齐；作者轴在骨局部、模板方向在模型空间，返回 O。

    只有一根骨向不能确定扭转（拇指可能反向）；第二轴必须来自静止关节 / 掌面，不猜局部 Y。
    """
    swing = between(qrot(author_rotation, author_axis), template_direction, template_normal)
    direction = unit(template_direction)
    an = qrot(swing, qrot(author_rotation, author_normal))
    an = unit(sub(an, mul(direction, dot(an, direction))))
    tn = unit(sub(template_normal, mul(direction, dot(template_normal, direction))))
    angle = math.atan2(dot(direction, cross(an, tn)), max(-1.0, min(1.0, dot(an, tn))))
    twist = mul(direction, math.sin(angle / 2)) + [math.cos(angle / 2)]
    aligned = qmul(twist, qmul(swing, author_rotation))
    return qnorm(qmul(qinv(template_rotation), aligned))


def two_bone(shoulder, target, upper, lower, normal, rest_direction, stretch=0.0):
    """在确定的肘铰链平面求解；返回肘、腕、有效段长和不可达残差。

    拉伸先增加前臂有效长度，再算余弦，不能仅把 d 上限放到 a+b 之外（否则 cosα>1）。
    允许增加量 = 原总臂长 × stretch；输出给烘焙 / 驱动端以位置偏移实现，不写骨骼缩放。
    """
    values = list(shoulder) + list(target) + list(normal) + list(rest_direction) + [upper, lower, stretch]
    if not all(math.isfinite(x) for x in values) or upper <= 0 or lower <= 0 or stretch < 0:
        raise ValueError("IK 输入必须有限、段长必须大于 0、stretch 必须不小于 0")
    delta = sub(target, shoulder)
    distance = length(delta)
    direction = unit(delta if distance > 1e-10 else rest_direction)
    # 非模板调用也必须给出合法的弯曲平面；平面退化不是用任意世界轴掩盖的正常情况。
    bend = unit(cross(normal, direction))
    effective_lower = lower + min(max(distance - upper - lower, 0.0), (upper + lower) * stretch)
    minimum, maximum = abs(upper - effective_lower), upper + effective_lower
    d = min(max(distance, minimum), maximum)
    if d <= 1e-10:
        elbow = add(shoulder, mul(bend, upper))
        wrist = list(shoulder)
    else:
        c = max(-1.0, min(1.0, (upper * upper + d * d - effective_lower * effective_lower) / (2 * upper * d)))
        # 海伦乘积在 d=a+b 时严格为零；1-c*c 会把余弦舍入差放大成可见的肘抖动。
        h = math.sqrt(max(0.0, (upper + effective_lower - d) * (upper + effective_lower + d)
                          * (d + upper - effective_lower) * (d - upper + effective_lower))) / (2 * d)
        elbow = add(shoulder, add(mul(direction, upper * c), mul(bend, h)))
        wrist = add(shoulder, mul(direction, d))
    return {"elbow": elbow, "wrist": wrist, "upper": upper, "lower": effective_lower,
            "extension": effective_lower - lower, "error": length(sub(target, wrist))}


def world_matrices(nodes):
    from .handskel import world_matrices as existing
    return existing(nodes)
