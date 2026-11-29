"""碰撞几何 → 三角形（烘焙导航的输入，也用于自检）。

collect_triangles(scene, modes)：把 PxScene 里所选 mode 的碰撞体按世界位姿展开成 (verts, tris)，
盒子 12 个三角形、三角网格按缩放与位姿变换、凸包按面扇形展开；球 / 胶囊用包围盒近似（原版导航里它们不是行走面，只是障碍）。
所有三角形的绕序统一成"法线朝外"（Recast 用法线判断可行走：法线与 +Y 夹角小于最大坡度）。
"""
from .pxscene import MODE_NAMES, decode_convex, decode_tmesh, quat_rotate

# 盒子 8 个角（下标 = x高位<<2 | y<<1 | z）的 12 个三角形，法线朝外
_BOX_TRIS = [(0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3),   # -x? 以下统一用叉积校正，见 _fix_winding
             (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5),
             (0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6)]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def box_triangles(half):
    """局部坐标的盒子：返回 (8 顶点, 12 三角形)，法线朝外。"""
    vs = [(-half[0] if i & 4 == 0 else half[0], -half[1] if i & 2 == 0 else half[1], -half[2] if i & 1 == 0 else half[2])
          for i in range(8)]
    tris = []
    for t in _BOX_TRIS:
        a, b, c = (vs[i] for i in t)
        n = _cross(_sub(b, a), _sub(c, a))
        centroid = tuple((a[k] + b[k] + c[k]) / 3 for k in range(3))
        tris.append(t if _dot(n, centroid) > 0 else (t[0], t[2], t[1]))   # 盒子中心在原点：质心方向 = 外法线
    return vs, tris


def collect_triangles(scene, modes=('BLOCK', 'IMPENETRABLE'), keep=None):
    tm = {k: decode_tmesh(v) for k, v in scene.tmesh_prefabs.items()}
    cm = {k: decode_convex(v) for k, v in scene.convex_prefabs.items()}
    verts, tris = [], []
    for a in scene.areas:
        for c in a.colliders:
            if MODE_NAMES.get(c.mode) not in modes:
                continue
            if keep is not None and not keep(a, c):
                continue
            sc = (1.0, 1.0, 1.0)
            if c.kind == 'boxes':
                vs, ts = box_triangles(c.half_extents)
            elif c.kind == 'triangle_meshes':
                vs, ts, _ = tm[c.mesh]; sc = c.scale
                ts = [tuple(t) for t in ts]
            elif c.kind == 'convex_meshes':
                vs, faces = cm[c.mesh]; sc = c.scale
                ts = [(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)]
            elif c.kind == 'spheres':
                r = c.radius
                vs, ts = box_triangles((r, r, r))
            else:
                r, hh = c.radius, c.half_height
                vs, ts = box_triangles((hh + r, r, r))
            q = getattr(c, 'orientation', (0.0, 0.0, 0.0, 1.0))
            base = len(verts)
            for x, y, z in vs:
                p = quat_rotate(q, (x * sc[0], y * sc[1], z * sc[2]))
                verts.append((p[0] + c.position[0], p[1] + c.position[1], p[2] + c.position[2]))
            neg = sc[0] * sc[1] * sc[2] < 0
            for t in ts:
                tris.append((base + t[0], base + t[2], base + t[1]) if neg else (base + t[0], base + t[1], base + t[2]))
    return verts, tris
