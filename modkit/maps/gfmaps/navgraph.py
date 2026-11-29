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


def reachable_keys(nm, seeds, ytol=1.5):
    """从 seeds（世界坐标 (x, y, z)）所在的多边形出发可达的多边形集合 {(tile, poly)}。种子不在任何多边形里抛 ValueError。"""
    polys, adj = build_graph(nm)
    comps = components(polys, adj)
    keep = set()
    for s in seeds:
        hit = find_poly(polys, s[0], s[1], s[2], ytol)
        if hit is None:
            raise ValueError('seed point (%.2f, %.2f, %.2f) is not on any navigation polygon (within %.1f m height)' % (s[0], s[1], s[2], ytol))
        for comp in comps:
            if hit[0] in set(comp):
                keep.update(comp)
                break
    return keep, polys


def prune_unreachable(nm, seeds, ytol=1.5):
    """就地删除"从 seeds 出发走不到"的多边形（屋顶、摆件顶面等孤岛），返回报告 dict。
    每个瓦片：保留多边形重新编号（内部邻接 neis 重映射，入口边原样），顶点 / 细节网格 / 细节三角形压紧，dtLink 用 navlink.link_tiles 重建；
    整块被删空的瓦片连同它的缓存层（tile cache 的压缩层）一起去掉。areaindex 是按区域包围盒列出的瓦片坐标，与是否有多边形无关，保持不变。
    本工具烘出的瓦片没有 BV 树（bvTree 为空）；若有则报错（需要重建，尚未实现）。"""
    from .navlink import link_tiles
    keep, polys = reachable_keys(nm, seeds, ytol)
    before = len(polys)
    new_tiles, kept_idx = [], []
    for ti, t in enumerate(nm.tiles):
        if t.bvTree:
            raise ValueError('tile has a BV tree; pruning would need to rebuild it')
        if t.offMeshCons:
            raise ValueError('tiles with off-mesh connections are not supported by prune_unreachable')
        old2new = {}
        for pi, p in enumerate(t.polys):
            if (ti, pi) in keep:
                old2new[pi] = len(old2new)
        if not old2new:
            continue
        used = sorted({i for pi in old2new for i in t.polys[pi][1][:t.polys[pi][4]]})
        vmap = {v: k for k, v in enumerate(used)}
        t.verts = [t.verts[i] for i in used]
        np_, ndm, ndv, ndt = [], [], [], []
        for pi in sorted(old2new):
            p = t.polys[pi]
            n = p[4]
            vs = tuple(vmap[i] for i in p[1][:n]) + tuple(p[1][n:])
            neis = []
            for e in range(6):
                nei = p[2][e]
                if e < n and nei != 0 and not nei & 0x8000:
                    if nei - 1 not in old2new:
                        raise ValueError('internal link from a kept polygon to a removed one')
                    nei = old2new[nei - 1] + 1
                neis.append(nei)
            np_.append((p[0], vs, tuple(neis), p[3], p[4], p[5]))
            if t.detailMeshes:
                vb, tb, vc, tc = t.detailMeshes[pi]
                ndm.append((len(ndv), len(ndt), vc, tc))
                ndv.extend(t.detailVerts[vb:vb + vc]); ndt.extend(t.detailTris[tb:tb + tc])
        t.polys, t.detailMeshes, t.detailVerts, t.detailTris = np_, ndm, ndv, ndt
        new_tiles.append(t)
        kept_idx.append(ti)
    gone = {(nm.tiles[i].x, nm.tiles[i].y, nm.tiles[i].layer) for i in range(len(nm.tiles)) if i not in set(kept_idx)}
    nm.tiles = link_tiles(new_tiles)
    nm.cache_tiles = [c for c in nm.cache_tiles
                      if (c.header['tx'], c.header['ty'], c.header['tlayer']) not in gone]
    return {'polys_before': before, 'polys_after': sum(len(t.polys) for t in nm.tiles), 'tiles_before': len(nm.tiles) + len(gone),
            'tiles_after': len(nm.tiles)}


def drop_orphan_cache_tiles(nm):
    """烘焙偶尔产出没有对应导航瓦片的缓存层（该层没有可走多边形）。原版文件里缓存层与导航瓦片一一对应，这里去掉多余的缓存层；返回去掉的个数。"""
    have = {(t.x, t.y, t.layer) for t in nm.tiles}
    keep = [c for c in nm.cache_tiles if (c.header['tx'], c.header['ty'], c.header['tlayer']) in have]
    n = len(nm.cache_tiles) - len(keep)
    nm.cache_tiles = keep
    return n
