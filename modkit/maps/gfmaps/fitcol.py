"""从渲染网格自动提取贴合的碰撞盒（"叠层体素外壳"）。

输入是三角网格（顶点 (n,3)、三角形 (k,3)，Unity 坐标、y 向上，通常是模型局部坐标，原点在底面）。
做法：把高度切成若干层（slab）；每一层里，凡是与该层相交的三角形（先按层的上下界裁剪）都把它的水平投影盖到的格子标成"实心"；
需要时把被围住的洞补成实心（`fill`：从外面灌水灌不到的格子，用于屋顶、塔身这类整块实体）；再把每层的实心格子贪心合并成最少的矩形；
上下相邻层里完全相同的矩形合并成一个更高的盒子。结果是一组轴对齐（局部坐标）的盒子，贴着建筑的墙、柱、屋顶外轮廓：
门洞、柱间距、墙上的洞（落在某一层里没有三角形的地方）都是空的，人和怪能走过去；屋檐下沿高于人头顶的层不挡地面。

典型用法（建筑）：地面层 [0, 2.4]（人身体能碰到的高度，只有墙 / 柱 / 门槛，不填洞——殿内是空的）+ 其上每米一层（屋顶之前不填洞，屋顶之后填洞）。
典型用法（塔、佛像等实心摆件）：每 0.5m 一层，全部填洞。
"""
import numpy as np


def _clip_poly(poly, axis_y, y, keep_above):
    """多边形（顶点列表）按水平面 y 裁剪，保留 y>=平面（keep_above）或 y<=平面的一侧。"""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        da = (a[1] - y) if keep_above else (y - a[1])
        db = (b[1] - y) if keep_above else (y - b[1])
        if da >= 0:
            out.append(a)
        if (da >= 0) != (db >= 0):
            t = da / (da - db)
            out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
    return out


def _mark_polygon(grid, poly, x0, z0, cell):
    """把凸多边形（xz 投影）盖到的格子标 True（保守：与格子矩形有重叠就算）。"""
    xs = np.array([p[0] for p in poly]); zs = np.array([p[2] for p in poly])
    i0 = max(int(np.floor((xs.min() - x0) / cell)), 0); i1 = min(int(np.floor((xs.max() - x0) / cell)), grid.shape[0] - 1)
    j0 = max(int(np.floor((zs.min() - z0) / cell)), 0); j1 = min(int(np.floor((zs.max() - z0) / cell)), grid.shape[1] - 1)
    if i1 < i0 or j1 < j0:
        return
    if len(poly) < 3 or (i1 == i0 and j1 == j0):
        grid[i0:i1 + 1, j0:j1 + 1] = True
        return
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
    cx0 = x0 + ii * cell; cz0 = z0 + jj * cell
    ok = np.ones(ii.shape, bool)
    P = np.stack([xs, zs], 1)
    n = len(P)
    # 分离轴：多边形各条边的法线（格子轴 x、z 已由包围盒范围保证）
    area2 = sum(P[i, 0] * P[(i + 1) % n, 1] - P[(i + 1) % n, 0] * P[i, 1] for i in range(n))
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        e = b - a
        if abs(e[0]) + abs(e[1]) < 1e-12:
            continue
        nx, nz = -e[1], e[0]
        if area2 < 0:
            nx, nz = -nx, -nz                      # 统一朝外
        # 格子四角在法线上的最小投影 > 多边形的最大投影 -> 分离
        d_poly = nx * a[0] + nz * a[1]
        cmin = np.minimum(nx * cx0, nx * (cx0 + cell)) + np.minimum(nz * cz0, nz * (cz0 + cell))
        ok &= ~(cmin > d_poly + 1e-9)
        if not ok.any():
            return
    grid[ii[ok], jj[ok]] = True


def footprint(pos, tris, y0, y1, x0, z0, nx, nz, cell):
    """与高度层 [y0, y1] 相交的三角形的水平投影格子（bool (nx, nz)）。"""
    grid = np.zeros((nx, nz), bool)
    P = pos[tris]                                   # (k,3,3)
    sel = (P[:, :, 1].max(1) >= y0) & (P[:, :, 1].min(1) <= y1)
    for t in P[sel]:
        poly = [tuple(v) for v in t]
        poly = _clip_poly(poly, 1, y0, True)
        if len(poly) >= 3:
            poly = _clip_poly(poly, 1, y1, False)
        if len(poly) >= 1:
            _mark_polygon(grid, poly, x0, z0, cell)
    return grid


def fill_holes(grid):
    """从格子外面灌水（4 邻域），灌不到的空格子补成实心。"""
    nx, nz = grid.shape
    out = np.zeros((nx + 2, nz + 2), bool)
    solid = np.zeros_like(out)
    solid[1:-1, 1:-1] = grid
    stack = [(0, 0)]
    out[0, 0] = True
    while stack:
        i, j = stack.pop()
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a, b = i + di, j + dj
            if 0 <= a < nx + 2 and 0 <= b < nz + 2 and not out[a, b] and not solid[a, b]:
                out[a, b] = True
                stack.append((a, b))
    return ~out[1:-1, 1:-1]


def merge_rects(grid):
    """贪心：逐行取最长连续段，与上一行完全相同的段向上合并。返回 [(i0, i1, j0, j1)]（含端点，i 是第一维）。"""
    nx, nz = grid.shape
    rects, open_ = [], {}
    for j in range(nz + 1):
        runs = set()
        if j < nz:
            i = 0
            while i < nx:
                if grid[i, j]:
                    k = i
                    while k + 1 < nx and grid[k + 1, j]:
                        k += 1
                    runs.add((i, k)); i = k + 1
                else:
                    i += 1
        for r in list(open_):
            if r not in runs:
                rects.append((r[0], r[1], open_.pop(r), j - 1))
        for r in runs:
            if r not in open_:
                open_[r] = j
    return rects


def fit_boxes(pos, tris, slabs, cell=0.25, fill=False, min_cells=1):
    """slabs：[(y0, y1, fill 或 None)] 高度层（fill=None 取参数 fill）。返回局部坐标盒子 [(cx, cy, cz, sx, sy, sz)]。"""
    pos = np.asarray(pos, float); tris = np.asarray(tris)
    lo, hi = pos.min(0), pos.max(0)
    x0, z0 = lo[0] - cell, lo[2] - cell
    nx = int(np.ceil((hi[0] - x0) / cell)) + 2
    nz = int(np.ceil((hi[2] - z0) / cell)) + 2
    layers = []
    for s in slabs:
        y0, y1 = s[0], s[1]
        f = fill if len(s) < 3 or s[2] is None else s[2]
        g = footprint(pos, tris, y0, y1, x0, z0, nx, nz, cell)
        if f:
            g = fill_holes(g)
        layers.append((y0, y1, set(merge_rects(g))))
    # 上下相邻层里相同的矩形合并成更高的盒子
    boxes = []
    active = {}                                    # rect -> y0
    prev_y1 = None
    for y0, y1, rects in layers:
        for r in list(active):
            if r not in rects or prev_y1 is None or abs(prev_y1 - y0) > 1e-6:
                boxes.append((r, active.pop(r), prev_y1))
        for r in rects:
            if r not in active:
                active[r] = y0
        prev_y1 = y1
    for r, ya in active.items():
        boxes.append((r, ya, prev_y1))
    out = []
    for (i0, i1, j0, j1), ya, yb in boxes:
        if (i1 - i0 + 1) * (j1 - j0 + 1) < min_cells:
            continue
        xa, xb = x0 + i0 * cell, x0 + (i1 + 1) * cell
        za, zb = z0 + j0 * cell, z0 + (j1 + 1) * cell
        out.append(((xa + xb) / 2, (ya + yb) / 2, (za + zb) / 2, xb - xa, yb - ya, zb - za))
    return out


def ascii_footprint(grid):
    """调试用：把格子画成文字（行 = z 从大到小）。"""
    return '\n'.join(''.join('#' if grid[i, j] else '.' for i in range(grid.shape[0])) for j in range(grid.shape[1] - 1, -1, -1))


# ----------------------------------------------------------------------------------------------------------------
# 凸多边形棱柱叠层（实心摆件：塔、佛像、石灯……）：每层的实心格子按 8 邻域分成连通块，每块取凸包（简化到 max_verts 个顶点）拉成棱柱
# ----------------------------------------------------------------------------------------------------------------

def label_components(grid):
    """8 邻域连通块标号：返回 [(格子下标列表)]。"""
    nx, nz = grid.shape
    seen = np.zeros_like(grid, bool)
    out = []
    for i0 in range(nx):
        for j0 in range(nz):
            if grid[i0, j0] and not seen[i0, j0]:
                comp, st = [], [(i0, j0)]
                seen[i0, j0] = True
                while st:
                    i, j = st.pop(); comp.append((i, j))
                    for di in (-1, 0, 1):
                        for dj in (-1, 0, 1):
                            a, b = i + di, j + dj
                            if 0 <= a < nx and 0 <= b < nz and grid[a, b] and not seen[a, b]:
                                seen[a, b] = True; st.append((a, b))
                out.append(comp)
    return out


def convex_hull(points):
    """二维凸包（单调链），逆时针，不含重复点。"""
    pts = sorted(set((round(float(x), 6), round(float(y), 6)) for x, y in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo = []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    up = []
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def simplify_hull(poly, max_verts):
    """逐个去掉"三角形面积最小"的顶点，直到不超过 max_verts（凸多边形去点后仍凸）。"""
    poly = list(poly)
    while len(poly) > max_verts:
        n = len(poly)
        best, bi = None, 0
        for i in range(n):
            a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
            ar = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
            if best is None or ar < best:
                best, bi = ar, i
        poly.pop(bi)
    return poly


def fit_prisms(pos, tris, slabs, cell=0.2, fill=True, max_verts=10, min_cells=2):
    """slabs：[(y0, y1, fill 或 None)]。返回 (verts, tris)：局部坐标的棱柱叠层三角网格（Unity 绕序：cross 与外法线同向）。
    相邻两层的多边形完全相同时合并成一个更高的棱柱。"""
    pos = np.asarray(pos, float); tris = np.asarray(tris)
    lo, hi = pos.min(0), pos.max(0)
    x0, z0 = lo[0] - cell, lo[2] - cell
    nx = int(np.ceil((hi[0] - x0) / cell)) + 2
    nz = int(np.ceil((hi[2] - z0) / cell)) + 2
    layers = []
    for s in slabs:
        f = fill if len(s) < 3 or s[2] is None else s[2]
        g = footprint(pos, tris, s[0], s[1], x0, z0, nx, nz, cell)
        if f:
            g = fill_holes(g)
        polys = []
        for comp in label_components(g):
            if len(comp) < min_cells:
                continue
            pts = []
            for i, j in comp:
                for di in (0, 1):
                    for dj in (0, 1):
                        pts.append((x0 + (i + di) * cell, z0 + (j + dj) * cell))
            h = simplify_hull(convex_hull(pts), max_verts)
            if len(h) >= 3:
                polys.append(tuple(h))
        layers.append((s[0], s[1], polys))
    prisms, active, prev = [], {}, None
    for y0, y1, polys in layers:
        for p in list(active):
            if p not in polys or prev is None or abs(prev - y0) > 1e-6:
                prisms.append((p, active.pop(p), prev))
        for p in polys:
            if p not in active:
                active[p] = y0
        prev = y1
    for p, ya in active.items():
        prisms.append((p, ya, prev))
    V, T = [], []
    for poly, ya, yb in prisms:
        n = len(poly)
        base = len(V)
        for y in (ya, yb):
            for x, z in poly:
                V.append((x, y, z))
        for k in range(1, n - 1):
            T.append((base, base + k, base + k + 1))                  # 下底
            T.append((base + n, base + n + k, base + n + k + 1))      # 上底
        for i in range(n):
            j = (i + 1) % n
            T.append((base + i, base + j, base + n + j)); T.append((base + i, base + n + j, base + n + i))
        # 绕序按外法线校正
        cx = sum(p[0] for p in poly) / n; cz = sum(p[1] for p in poly) / n; cy = (ya + yb) / 2
        for t in range(len(T) - (2 * (n - 2) + 2 * n), len(T)):
            a, b, c = (np.array(V[i]) for i in T[t])
            nrm = np.cross(b - a, c - a)
            if np.dot(nrm, (a + b + c) / 3 - np.array([cx, cy, cz])) < 0:
                T[t] = (T[t][0], T[t][2], T[t][1])
    return V, T


# ----------------------------------------------------------------------------------------------------------------
# 高层接口
# ----------------------------------------------------------------------------------------------------------------

def _slabs(a, b, step, fill):
    out, y = [], a
    step = step or (b - a)
    while y < b - 1e-6:
        y1 = min(y + step, b)
        out.append((y, y1, fill)); y = y1
    return out


def fit_parts(pos, tris, parts):
    """建筑：parts = [dict(y=(下, 上或 None=模型顶), step=None（整段一层）, cell=0.25, fill=False, min_cells=2)]，各部分按自己的格子 / 层厚取盒子后拼起来。
    典型：地面层（人身体够得到的高度，墙 / 柱，门洞与柱间是空的）、中段（檐，高于头顶，不填洞）、屋顶（每 2.5m 一层、粗格子、填洞）。
    下界 <= 0.6 的最下面一层的盒子向下延伸到 y=0（模型原点在底面）。返回局部坐标盒子 [(cx, cy, cz, sx, sy, sz)]。"""
    pos = np.asarray(pos, float)
    top = float(pos[:, 1].max())
    out = []
    for p in parts:
        a, b = p['y']
        b = top if b is None else min(b, top)
        if b <= a:
            continue
        res = fit_boxes(pos, tris, _slabs(a, b, p.get('step'), p.get('fill', False)), cell=p.get('cell', 0.25), fill=p.get('fill', False),
                        min_cells=p.get('min_cells', 2))
        if a <= 0.6:
            res = [(cx, cy - a / 2, cz, sx, sy + a, sz) if abs(cy - sy / 2 - a) < 1e-6 else (cx, cy, cz, sx, sy, sz) for cx, cy, cz, sx, sy, sz in res]
        out += res
    return out


def fit_prism_stack(pos, tris, step=1.0, cell=0.2, fill=True, max_verts=10, y0=0.0, first=0.6):
    """实心摆件：从 y0 到模型顶的凸包棱柱叠层，返回局部坐标 (verts, tris)。
    最下面一层厚 first（缺省 0.6 米，大于 agent 的爬升上限 0.5）：这样底座的第一级台阶高于可爬升高度，导航不会爬上摆件的基座，
    也不会生成跨过细密台阶的、与碰撞面对不上的大多边形；其上每 step 米一层。"""
    pos = np.asarray(pos, float)
    top = float(pos[:, 1].max())
    slabs = [(y0, min(y0 + first, top), fill)]
    if slabs[0][1] < top - 1e-6:
        slabs += _slabs(slabs[0][1], top, step, fill)
    return fit_prisms(pos, tris, slabs, cell=cell, fill=fill, max_verts=max_verts)
