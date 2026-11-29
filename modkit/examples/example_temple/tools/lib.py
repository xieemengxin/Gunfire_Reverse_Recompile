"""示例寺庙地图的几何工具：读转换好的模型（npz，Unity 坐标）、摆放变换、程序化几何（地面 / 台阶 / 斜坡）、碰撞盒推导、合并成 .gfvm。"""
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))
MODELS_DIR = os.path.join(ROOT, 'models')


class Mesh:
    """pos/nrm (n,3)、uv (n,2)、tris (k,3)、tri_mat (k,)、mats [贴图名]（空串 = 无贴图）。"""

    def __init__(self, pos, nrm, uv, tris, tri_mat, mats):
        self.pos = np.asarray(pos, np.float32); self.nrm = np.asarray(nrm, np.float32); self.uv = np.asarray(uv, np.float32)
        self.tris = np.asarray(tris, np.int32); self.tri_mat = np.asarray(tri_mat, np.int32); self.mats = list(mats)

    def bounds(self):
        return self.pos.min(0), self.pos.max(0)


_cache = {}


def load_model(key):
    if key not in _cache:
        d = np.load(os.path.join(MODELS_DIR, key + '.npz'))
        _cache[key] = Mesh(d['pos'], d['nrm'], d['uv'], d['tris'], d['tri_mat'], [str(m) for m in d['mats']])
    return _cache[key]


def yaw_matrix(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], np.float64)       # Quaternion.Euler(0, deg, 0)：(0,0,1) -> (sin, 0, cos)


def transform(mesh, pos=(0, 0, 0), yaw=0.0, scale=1.0, mirror_x=False):
    """缩放 -> 绕 Y 转 yaw 度 -> 平移。scale 可以是数或 3 元组（必须为正）。"""
    sc = np.array([scale] * 3 if np.isscalar(scale) else scale, np.float64)
    R = yaw_matrix(yaw)
    p = (mesh.pos.astype(np.float64) * sc) @ R.T + np.array(pos, np.float64)
    n = (mesh.nrm.astype(np.float64) / sc) @ R.T
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    return Mesh(p, n, mesh.uv, mesh.tris, mesh.tri_mat, mesh.mats)


# ----------------------------------------------------------------------------------------------------------------
# 程序化几何
# ----------------------------------------------------------------------------------------------------------------

def _quad(p0, p1, p2, p3, uv0, uv1, uv2, uv3, nrm):
    """四边形（四点按绕 nrm 的逆时针 = 从 nrm 一侧看逆时针给出）-> (pos, nrm, uv, tris)；Unity 绕序：cross(b-a, c-a) 与 nrm 同向。"""
    pos = np.array([p0, p1, p2, p3], np.float32)
    uv = np.array([uv0, uv1, uv2, uv3], np.float32)
    nn = np.tile(np.array(nrm, np.float32), (4, 1))
    tris = np.array([[0, 1, 2], [0, 2, 3]], np.int32)
    c = np.cross(pos[1] - pos[0], pos[2] - pos[0])
    if np.dot(c, nrm) < 0:
        tris = tris[:, [0, 2, 1]]
    return pos, nn, uv, tris


def _join(parts, mat_index=0):
    P, N, U, T, off = [], [], [], [], 0
    for pos, nn, uv, tris in parts:
        P.append(pos); N.append(nn); U.append(uv); T.append(tris + off); off += len(pos)
    return np.concatenate(P), np.concatenate(N), np.concatenate(U), np.concatenate(T)


def flat_rect(x0, z0, x1, z1, y, tex, tile=4.0, down=False):
    """水平矩形，UV 按 tile 米一个重复。down=True 朝下。"""
    pos, nn, uv, tris = _quad((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1),
                              (x0 / tile, z0 / tile), (x1 / tile, z0 / tile), (x1 / tile, z1 / tile), (x0 / tile, z1 / tile),
                              (0, -1 if down else 1, 0))
    return Mesh(pos, nn, uv, tris, np.zeros(len(tris), np.int32), [tex])


def vertical_rect(p0, p1, y0, y1, nrm, tex, tile=4.0):
    """竖直矩形：水平边 p0->p1 (x, z)，高度 y0..y1，朝向 nrm（水平单位向量）。"""
    L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    pos, nn, uv, tris = _quad((p0[0], y0, p0[1]), (p1[0], y0, p1[1]), (p1[0], y1, p1[1]), (p0[0], y1, p0[1]),
                              (0, y0 / tile), (L / tile, y0 / tile), (L / tile, y1 / tile), (0, y1 / tile), (nrm[0], 0, nrm[1]))
    return Mesh(pos, nn, uv, tris, np.zeros(len(tris), np.int32), [tex])


def box_visual(cx, cy, cz, sx, sy, sz, tex, tile=4.0, top=True, bottom=False, sides=(True, True, True, True)):
    """长方体（可去掉顶 / 底 / 某些侧面），UV 按世界米数平铺。sides = (-x, +x, -z, +z)。"""
    x0, x1, y0, y1, z0, z1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2, cz - sz / 2, cz + sz / 2
    parts = []
    if top:
        parts.append(flat_rect(x0, z0, x1, z1, y1, tex, tile))
    if bottom:
        parts.append(flat_rect(x0, z0, x1, z1, y0, tex, tile, down=True))
    # 侧面：法线朝外，点序按"从外侧看逆时针"
    if sides[0]:
        parts.append(_vert((x0, z1), (x0, z0), y0, y1, (-1, 0), tex, tile))
    if sides[1]:
        parts.append(_vert((x1, z0), (x1, z1), y0, y1, (1, 0), tex, tile))
    if sides[2]:
        parts.append(_vert((x0, z0), (x1, z0), y0, y1, (0, -1), tex, tile))
    if sides[3]:
        parts.append(_vert((x1, z1), (x0, z1), y0, y1, (0, 1), tex, tile))
    return merge(parts)


def _vert(p0, p1, y0, y1, nrm, tex, tile):
    return vertical_rect(p0, p1, y0, y1, nrm, tex, tile)


def stairs_visual(x0, z0, x1, z1, y0, y1, direction, steps, tex, side_tex=None, tile=4.0):
    """台阶：在矩形 [x0,x1]x[z0,z1] 内沿 direction（'+z' '-z' '+x' '-x'，上行方向）从 y0 升到 y1，steps 级。含两侧与前脸，不含背面。"""
    parts = []
    horiz_z = direction in ('+z', '-z')
    L = (z1 - z0) if horiz_z else (x1 - x0)
    d = L / steps
    for i in range(steps):
        top = y0 + (y1 - y0) * (i + 1) / steps
        lo = i * d
        if direction == '+z':
            a, b = z0 + lo, z0 + lo + d
            box = (x0, a, x1, b)
        elif direction == '-z':
            a, b = z1 - lo - d, z1 - lo
            box = (x0, a, x1, b)
        elif direction == '+x':
            a, b = x0 + lo, x0 + lo + d
            box = (a, z0, b, z1)
        else:
            a, b = x1 - lo - d, x1 - lo
            box = (a, z0, b, z1)
        bx0, bz0, bx1, bz1 = box
        # 踏面 + 立面（朝下行方向）+ 两侧
        parts.append(flat_rect(bx0, bz0, bx1, bz1, top, tex, tile))
        riser_h0 = top - (y1 - y0) / steps
        if direction == '+z':
            parts.append(_vert((bx1, bz0), (bx0, bz0), riser_h0, top, (0, -1), tex, tile))
            sides = [((bx0, bz1), (bx0, bz0), (-1, 0)), ((bx1, bz0), (bx1, bz1), (1, 0))]
        elif direction == '-z':
            parts.append(_vert((bx0, bz1), (bx1, bz1), riser_h0, top, (0, 1), tex, tile))
            sides = [((bx0, bz1), (bx0, bz0), (-1, 0)), ((bx1, bz0), (bx1, bz1), (1, 0))]
        elif direction == '+x':
            parts.append(_vert((bx0, bz1), (bx0, bz0), riser_h0, top, (-1, 0), tex, tile))
            sides = [((bx0, bz0), (bx1, bz0), (0, -1)), ((bx1, bz1), (bx0, bz1), (0, 1))]
        else:
            parts.append(_vert((bx1, bz0), (bx1, bz1), riser_h0, top, (1, 0), tex, tile))
            sides = [((bx0, bz0), (bx1, bz0), (0, -1)), ((bx1, bz1), (bx0, bz1), (0, 1))]
        for p0, p1, n in sides:
            parts.append(_vert(p0, p1, y0, top, n, side_tex or tex, tile))
    return merge(parts)


def ramp_visual(x0, z0, x1, z1, y0, y1, direction, tex, side_tex=None, tile=4.0):
    """斜坡（楔形）：与台阶同参数。顶面斜，两侧与前脸竖直。"""
    horiz_z = direction in ('+z', '-z')
    L = (z1 - z0) if horiz_z else (x1 - x0)
    W = (x1 - x0) if horiz_z else (z1 - z0)
    ln = math.hypot(L, y1 - y0)
    # 局部：沿上行方向坐标 s in [0, L]，高度 y0 + (y1-y0) s/L
    def pt(s, w, y):
        if direction == '+z':
            return (x0 + w, y, z0 + s)
        if direction == '-z':
            return (x1 - w, y, z1 - s)
        if direction == '+x':
            return (x0 + s, y, z1 - w)
        return (x1 - s, y, z0 + w)
    parts = []
    # 顶面法线
    sl = (y1 - y0) / L
    horiz_dir = {'+z': (0, 1), '-z': (0, -1), '+x': (1, 0), '-x': (-1, 0)}[direction]
    n = np.array([-horiz_dir[0] * sl, 1, -horiz_dir[1] * sl]); n /= np.linalg.norm(n)
    uvs = [(0, 0), (W / tile, 0), (W / tile, ln / tile), (0, ln / tile)]
    pos = [pt(0, 0, y0), pt(0, W, y0), pt(L, W, y1), pt(L, 0, y1)]
    parts.append(_quad(*pos, *uvs, n))
    # 两侧
    for w, outn in ((0, None), (W, None)):
        a, b, c, d = pt(0, w, y0), pt(L, w, y0), pt(L, w, y1), pt(0, w, y0)
        quadp = [pt(0, w, y0), pt(L, w, y0), pt(L, w, y1)]
        sn = np.cross(np.array(quadp[1]) - np.array(quadp[0]), np.array(quadp[2]) - np.array(quadp[0]))
        # 该侧面的外法线 = 水平垂直方向，指向远离坡体的一侧
        other = np.array(pt(L / 2, W - w if w == 0 else 0, y0))
        centre = np.array(pt(L / 2, w, y0))
        out = centre - np.array(pt(L / 2, W / 2, y0)); out[1] = 0; out /= np.linalg.norm(out)
        tri = [pt(0, w, y0), pt(L, w, y0), pt(L, w, y1)]
        P = np.array(tri, np.float32)
        t = np.array([[0, 1, 2]], np.int32)
        if np.dot(np.cross(P[1] - P[0], P[2] - P[0]), out) < 0:
            t = t[:, [0, 2, 1]]
        parts.append((P, np.tile(out.astype(np.float32), (3, 1)), np.array([(0, 0), (L / tile, 0), (L / tile, (y1 - y0) / tile)], np.float32), t))
    # 前脸（下端）：高度为 0，不需要
    return merge([Mesh(p, nn, uv, tr, np.zeros(len(tr), np.int32), [tex]) for p, nn, uv, tr in parts])


def merge(meshes):
    """合并若干 Mesh，材质表并集。"""
    mats, idx = [], {}
    P, N, U, T, M, off = [], [], [], [], [], 0
    for m in meshes:
        remap = []
        for t in m.mats:
            if t not in idx:
                idx[t] = len(mats); mats.append(t)
            remap.append(idx[t])
        P.append(m.pos); N.append(m.nrm); U.append(m.uv); T.append(m.tris + off)
        M.append(np.array(remap, np.int32)[m.tri_mat] if len(m.tri_mat) else m.tri_mat); off += len(m.pos)
    return Mesh(np.concatenate(P), np.concatenate(N), np.concatenate(U), np.concatenate(T), np.concatenate(M), mats)


def to_subs(mesh):
    """按材质拆子网格：[(贴图名, tris)]；空贴图名换成 'default'。"""
    out = []
    for i, t in enumerate(mesh.mats):
        sel = mesh.tris[mesh.tri_mat == i]
        if len(sel):
            out.append((t or 'default', sel))
    return out


def column_hits(mesh, x, z):
    """(x, z) 处竖直射线与网格三角形的交点高度（升序，含朝上与朝下的面）；返回 [(y, 法线y 符号)]。"""
    p = mesh.pos.astype(np.float64)
    a, b, c = p[mesh.tris[:, 0]], p[mesh.tris[:, 1]], p[mesh.tris[:, 2]]
    den = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    ok = np.abs(den) > 1e-12
    den = np.where(ok, den, 1.0)
    l1 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / den
    l2 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / den
    l3 = 1 - l1 - l2
    m = ok & (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
    ys = l1[m] * a[m, 1] + l2[m] * b[m, 1] + l3[m] * c[m, 1]
    nrm = np.cross(b[m] - a[m], c[m] - a[m])
    # Unity 绕序下 cross 与外法线同向（见 _quad）
    sg = np.sign(nrm[:, 1])
    o = np.argsort(ys)
    return [(round(float(ys[i]), 3), int(sg[i])) for i in o]


# ----------------------------------------------------------------------------------------------------------------
# 凸棱柱（斜坡 / 带坡度的墙 / 台基）：轮廓 (s, y) 沿水平方向 dir 展开，横向宽度 w
# ----------------------------------------------------------------------------------------------------------------

def prism(profile, origin, direction, width, centered=False):
    """profile：凸多边形 [(s, y)]（s 为沿 direction 的距离，y 为世界高度），逆时针或顺时针均可。
    origin：(x, z) 起点，direction：水平单位向量 (dx, dz)；横向取 perp = (-dz, dx)·w（w 从 0 到 width；centered 时 -width/2..width/2）。
    返回 (verts[(x,y,z)], tris)，绕序按 Unity（cross 与外法线同向）。"""
    dx, dz = direction
    px, pz = -dz, dx
    w0, w1 = (-width / 2, width / 2) if centered else (0.0, width)
    n = len(profile)
    V = []
    for w in (w0, w1):
        for s, y in profile:
            V.append((origin[0] + dx * s + px * w, y, origin[1] + dz * s + pz * w))
    T = []
    for k in range(1, n - 1):
        T.append((0, k, k + 1)); T.append((n, n + k, n + k + 1))
    for i in range(n):
        j = (i + 1) % n
        T.append((i, j, n + j)); T.append((i, n + j, n + i))
    c = np.mean(np.array(V), axis=0)
    out = []
    for a, b, d in T:
        A, B, C = (np.array(V[i]) for i in (a, b, d))
        nrm = np.cross(B - A, C - A)
        out.append((a, b, d) if np.dot(nrm, (A + B + C) / 3 - c) > 0 else (a, d, b))
    return V, out


def planar_uv_mesh(verts, tris, tex, tile=4.0):
    """给顶点 / 三角形生成"按三角形主法线轴平面投影"的 UV 与平直法线（每个三角形独立顶点）。"""
    V = np.array(verts, np.float64)
    P, N, U, T = [], [], [], []
    for a, b, c in tris:
        A, B, C = V[a], V[b], V[c]
        n = np.cross(B - A, C - A)
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n /= ln
        ax = int(np.argmax(np.abs(n)))
        base = len(P)
        for p in (A, B, C):
            uv = (p[0] / tile, p[2] / tile) if ax == 1 else ((p[2] / tile, p[1] / tile) if ax == 0 else (p[0] / tile, p[1] / tile))
            P.append(p); N.append(n); U.append(uv)
        T.append((base, base + 1, base + 2))
    return Mesh(P, N, U, T, np.zeros(len(T), np.int32), [tex])


# ----------------------------------------------------------------------------------------------------------------
# 碰撞盒推导（局部坐标，未缩放 / 旋转前）
# ----------------------------------------------------------------------------------------------------------------

def collision_boxes(mesh, spec):
    """spec：None / 'box' / ('slices', n) / ('low', ymax) / ('clusters', ymax, gap) / ('boxes', [(cx,cy,cz,sx,sy,sz)...])。
    返回局部坐标的盒子列表 [(cx, cy, cz, sx, sy, sz)]（模型原点在底面中心，所以 y >= 0）。"""
    if spec is None or spec == 'none':
        return []
    if isinstance(spec, str):
        spec = (spec,)
    kind = spec[0]
    p = mesh.pos.astype(np.float64)
    if kind == 'boxes':
        return [tuple(b) for b in spec[1]]
    if kind == 'fitbox':
        return fit_parts(mesh, spec[1])

    def aabb(sel, y0=None, y1=None):
        q = p[sel]
        lo, hi = q.min(0), q.max(0)
        if y0 is not None:
            lo[1], hi[1] = y0, y1
        c, s = (lo + hi) / 2, np.maximum(hi - lo, 0.05)
        return (c[0], c[1], c[2], s[0], s[1], s[2])
    lo, hi = p.min(0), p.max(0)
    if kind == 'box':
        return [aabb(slice(None))]
    if kind == 'slices':
        n = spec[1]
        out = []
        edges = np.linspace(lo[1], hi[1], n + 1)
        for i in range(n):
            sel = (p[:, 1] >= edges[i] - 1e-6) & (p[:, 1] <= edges[i + 1] + 1e-6)
            if sel.any():
                out.append(aabb(sel, edges[i], edges[i + 1]))
        return out
    if kind == 'low':
        ymax = spec[1]
        sel = p[:, 1] <= ymax
        return [aabb(sel, lo[1], ymax)]
    if kind == 'clusters':
        ymax, gap = spec[1], spec[2]
        sel = np.where(p[:, 1] <= ymax)[0]
        xs = np.sort(p[sel, 0])
        # 沿 x 切簇
        cuts = [xs[0]]
        groups = []
        start = xs[0]
        prev = xs[0]
        for x in xs[1:]:
            if x - prev > gap:
                groups.append((start, prev)); start = x
            prev = x
        groups.append((start, prev))
        out = []
        for g0, g1 in groups:
            if g1 - g0 < 0.3:            # 细杆（门槛、挂件）不算障碍
                continue
            s2 = sel[(p[sel, 0] >= g0 - 1e-6) & (p[sel, 0] <= g1 + 1e-6)]
            out.append(aabb(s2, lo[1], ymax))
        return out
    raise ValueError('unknown collision spec %r' % (spec,))


def strip_solid(top, y_bottom, origin, direction, width, centered=True):
    """沿 direction 展开的"顶面起伏、底面平"的实体（顶面轮廓 top=[(s, y)]，可凹凸，如拱桥面）。返回 (verts, tris)，Unity 绕序。"""
    dx, dz = direction
    px, pz = -dz, dx
    w0, w1 = (-width / 2, width / 2) if centered else (0.0, width)

    def P(s, y, w):
        return (origin[0] + dx * s + px * w, y, origin[1] + dz * s + pz * w)
    n = len(top)
    V = []
    for s, y in top:
        for w in (w0, w1):
            V.append(P(s, y, w))
    for s, y in top:
        for w in (w0, w1):
            V.append(P(s, y_bottom, w))
    # 顶点：顶面 2k(左) 2k+1(右)；底面 2n+2k(左) 2n+2k+1(右)
    T = []
    for k in range(n - 1):
        tl0, tr0, tl1, tr1 = 2 * k, 2 * k + 1, 2 * k + 2, 2 * k + 3
        bl0, br0, bl1, br1 = 2 * n + 2 * k, 2 * n + 2 * k + 1, 2 * n + 2 * k + 2, 2 * n + 2 * k + 3
        T += [(tl0, tr0, tr1), (tl0, tr1, tl1)]          # 顶
        T += [(bl0, br1, br0), (bl0, bl1, br1)]          # 底
        T += [(tl0, bl0, bl1), (tl0, bl1, tl1)]          # w0 侧
        T += [(tr0, tr1, br1), (tr0, br1, br0)]          # w1 侧
    # 两端
    T += [(0, 2 * n, 2 * n + 1), (0, 2 * n + 1, 1)]
    e = 2 * (n - 1)
    T += [(e, e + 1, 2 * n + e + 1), (e, 2 * n + e + 1, 2 * n + e)]
    return V, _orient(V, T, n)


def _orient(V, T, n):
    """顶面三角形法线朝上、底面朝下、侧面 / 端面远离几何中心（对拱桥这类"顶面可凹凸、整体仍可用中心判据于侧面"的实体足够）。"""
    Vn = np.array(V)
    c = Vn.mean(0)
    out = []
    top_idx = set(range(2 * n)); bot_idx = set(range(2 * n, 4 * n))
    for a, b, d in T:
        A, B, C = Vn[a], Vn[b], Vn[d]
        nrm = np.cross(B - A, C - A)
        if {a, b, d} <= top_idx:
            ok = nrm[1] > 0
        elif {a, b, d} <= bot_idx:
            ok = nrm[1] < 0
        else:
            ok = np.dot(nrm, (A + B + C) / 3 - c) > 0
        out.append((a, b, d) if ok else (a, d, b))
    return out


_fit_cache = {}


def fit_parts(mesh, parts):
    """建筑用贴合碰撞盒（gfmaps.fitcol.fit_parts），带缓存。"""
    from gfmaps import fitcol
    key = (id(mesh), repr(parts))
    if key not in _fit_cache:
        _fit_cache[key] = fitcol.fit_parts(mesh.pos, mesh.tris, parts)
    return _fit_cache[key]


def fit_prism_mesh(mesh, step=1.0, cell=0.2, fill=True, max_verts=10, y0=0.0, first=0.6):
    """实心摆件用的凸包棱柱叠层网格（gfmaps.fitcol.fit_prism_stack），带缓存。"""
    from gfmaps import fitcol
    key = (id(mesh), 'prism', step, cell, fill, max_verts, y0, first)
    if key not in _fit_cache:
        _fit_cache[key] = fitcol.fit_prism_stack(mesh.pos, mesh.tris, step, cell, fill, max_verts, y0, first)
    return _fit_cache[key]
