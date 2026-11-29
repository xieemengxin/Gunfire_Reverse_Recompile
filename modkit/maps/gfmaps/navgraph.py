"""导航多边形的连通性：用瓦片内的 neis（内部边）+ 瓦片边界入口边的几何配对建图，返回连通块。
用于烘焙结果自检（出生点到刷怪点是否连通）与对照分析。
"""
from collections import defaultdict

from .navmesh import NavMesh


def build_graph(nm):
    """节点 = (tile_index, poly_index)；返回 adjacency dict 与每个多边形的顶点列表。"""
    polys = {}
    adj = defaultdict(set)
    portals = []   # (tile, poly, edge, a, b) 入口边
    for ti, t in enumerate(nm.tiles):
        for pi, p in enumerate(t.polys):
            if (p[5] >> 6) != 0:
                continue
            n = p[4]
            vs = [t.verts[i] for i in p[1][:n]]
            polys[(ti, pi)] = vs
            for e in range(n):
                nei = p[2][e]
                if nei == 0:
                    continue
                if nei & 0x8000:
                    portals.append((ti, pi, e, vs[e], vs[(e + 1) % n]))
                else:
                    adj[(ti, pi)].add((ti, nei - 1))
    # 入口边配对：共线重叠且 y 相近
    byx = defaultdict(list)
    for ent in portals:
        a, b = ent[3], ent[4]
        key = ('x', round(a[0], 2)) if abs(a[0] - b[0]) < 1e-3 else ('z', round(a[2], 2)) if abs(a[2] - b[2]) < 1e-3 else None
        if key:
            byx[key].append(ent)
    for key, lst in byx.items():
        ax = 2 if key[0] == 'x' else 0
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                if lst[i][0] == lst[j][0]:
                    continue
                a1, a2 = sorted((lst[i][3][ax], lst[i][4][ax])); b1, b2 = sorted((lst[j][3][ax], lst[j][4][ax]))
                if min(a2, b2) - max(a1, b1) > 0.05:
                    ya = (lst[i][3][1] + lst[i][4][1]) / 2; yb = (lst[j][3][1] + lst[j][4][1]) / 2
                    if abs(ya - yb) < 0.9:
                        adj[lst[i][:2]].add(lst[j][:2]); adj[lst[j][:2]].add(lst[i][:2])
    return polys, adj


def components(polys, adj):
    seen, out = set(), []
    for k in polys:
        if k in seen:
            continue
        comp, st = [], [k]
        seen.add(k)
        while st:
            c = st.pop(); comp.append(c)
            for n in adj.get(c, ()):
                if n not in seen and n in polys:
                    seen.add(n); st.append(n)
        out.append(comp)
    out.sort(key=len, reverse=True)
    return out


def poly_area_xz(vs):
    a = 0.0
    for i in range(len(vs)):
        a += vs[i][0] * vs[(i + 1) % len(vs)][2] - vs[(i + 1) % len(vs)][0] * vs[i][2]
    return abs(a) / 2


def find_poly(polys, x, y, z, ytol=1.0):
    """包含 (x,z) 且高度最接近 y 的多边形，返回 (key, dy)；没有返回 None。"""
    best = None
    for k, vs in polys.items():
        xs = [v[0] for v in vs]; zs = [v[2] for v in vs]
        if x < min(xs) - 1e-6 or x > max(xs) + 1e-6 or z < min(zs) - 1e-6 or z > max(zs) + 1e-6:
            continue
        if _inside(vs, x, z):
            ys = sum(v[1] for v in vs) / len(vs)
            if abs(ys - y) <= ytol and (best is None or abs(ys - y) < best[1]):
                best = (k, abs(ys - y))
    return best


def _inside(vs, x, z):
    s = 0
    for i in range(len(vs)):
        x1, z1 = vs[i][0], vs[i][2]; x2, z2 = vs[(i + 1) % len(vs)][0], vs[(i + 1) % len(vs)][2]
        c = (x2 - x1) * (z - z1) - (z2 - z1) * (x - x1)
        if c < -1e-6:
            if s > 0:
                return False
            s = -1
        elif c > 1e-6:
            if s < 0:
                return False
            s = 1
    return True


def surface_gaps(nm, verts, tris):
    """每个导航多边形顶点到碰撞几何的竖直距离：取 (x, z) 处所有三角形里高度最接近该顶点的表面，返回 |dy| 列表；
    顶点下方（xz 上）没有任何三角形的算作 None。"""
    import numpy as np
    V = np.array(verts, dtype=float)
    T = np.array(tris, dtype=int)
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    out = []
    for t in nm.tiles:
        for p in t.polys:
            if (p[5] >> 6) != 0:
                continue
            for i in p[1][:p[4]]:
                x, y, z = t.verts[i]
                den = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
                ok = np.abs(den) > 1e-12
                den = np.where(ok, den, 1.0)
                l1 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / den
                l2 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / den
                l3 = 1 - l1 - l2
                m = ok & (l1 >= -1e-6) & (l2 >= -1e-6) & (l3 >= -1e-6)
                if not m.any():
                    out.append(None)
                    continue
                ys = l1[m] * a[m, 1] + l2[m] * b[m, 1] + l3[m] * c[m, 1]
                out.append(float(np.min(np.abs(ys - y))))
    return out
