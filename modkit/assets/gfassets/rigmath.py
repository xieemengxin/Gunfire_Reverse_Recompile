"""骨架共用的纯四元数运算；从 herobody 提取，供无资源依赖的映射 / IK 使用。"""
import math
from typing import List, Sequence


def qmul(a: Sequence[float], b: Sequence[float]) -> List[float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def qnorm(q: Sequence[float]) -> List[float]:
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return [v / n for v in q]


def qinv(q: Sequence[float]) -> List[float]:
    x, y, z, w = qnorm(q)
    return [-x, -y, -z, w]


def qrot(q: Sequence[float], v: Sequence[float]) -> List[float]:
    x, y, z, w = qnorm(q)
    vx, vy, vz = v
    # v' = q v q*，展开式
    tx = 2 * (y * vz - z * vy)
    ty = 2 * (z * vx - x * vz)
    tz = 2 * (x * vy - y * vx)
    return [vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx)]


def qaxis(axis: Sequence[float], deg: float) -> List[float]:
    n = math.sqrt(sum(a * a for a in axis)) or 1.0
    s = math.sin(math.radians(deg) / 2)
    return [axis[0] / n * s, axis[1] / n * s, axis[2] / n * s, math.cos(math.radians(deg) / 2)]


def matrix_quaternion(M: Sequence[float]) -> List[float]:
    m00, m01, m02, m10, m11, m12, m20, m21, m22 = M[0], M[1], M[2], M[4], M[5], M[6], M[8], M[9], M[10]
    tr = m00 + m11 + m22
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = [(m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, s / 4]
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2
        q = [s / 4, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s]
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2
        q = [(m01 + m10) / s, s / 4, (m12 + m21) / s, (m02 - m20) / s]
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2
        q = [(m02 + m20) / s, (m12 + m21) / s, s / 4, (m10 - m01) / s]
    return qnorm(q)


def decompose_trs(m):
    """保持作者动画的位置 / 旋转 / 缩放；剪切不能伪装成缩放丢掉。"""
    s = [math.sqrt(sum(m[r * 4 + c] ** 2 for r in range(3))) for c in range(3)]
    if min(s) <= 1e-12:
        raise ValueError("动画变换含零缩放")
    from .glb import mat_det3
    if mat_det3(m) < 0:
        s[0] = -s[0]
    r = list(m)
    for i in range(3):
        for j in range(3):
            r[i * 4 + j] /= s[j]
    if any(abs(sum(r[i * 4 + a] * r[i * 4 + b] for i in range(3))) > 1e-5 for a, b in ((0, 1), (0, 2), (1, 2))):
        raise ValueError("动画含无法烘焙成单个 Transform 的剪切")
    return {"position": [m[3], m[7], m[11]], "rotation": matrix_quaternion(r), "scale": s}


