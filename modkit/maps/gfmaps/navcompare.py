"""导航网格的比较与统计：把多边形按 0.2m 的格子栅格化（按层，高度量化到 0.5m），比较两张网格的覆盖。
用法（命令行）：python3 -m gfmaps.navcompare <a.map3dnavmesh[.gz]> <b.map3dnavmesh[.gz]>
"""
import gzip
import sys

import numpy as np

from .navmesh import NavMesh

CELL = 0.2


def load(path):
    if path.endswith('.gz'):
        return NavMesh.from_bytes(gzip.open(path).read())
    return NavMesh.load(path)


def polygons(nm):
    """[(顶点列表[(x,y,z)])]，只含地面多边形。"""
    out = []
    for t in nm.tiles:
        for p in t.polys:
            if (p[5] >> 6) != 0:
                continue
            out.append([t.verts[i] for i in p[1][:p[4]]])
    return out


def polygon_area_xz(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, _, z1 = poly[i]
        x2, _, z2 = poly[(i + 1) % len(poly)]
        a += x1 * z2 - x2 * z1
    return abs(a) / 2


def coverage(nm):
    """返回 {(ix, iz, ylayer): y}：被多边形覆盖的格子中心及高度。"""
    cells = {}
    for poly in polygons(nm):
        xs = [p[0] for p in poly]; zs = [p[2] for p in poly]
        i0, i1 = int(np.floor(min(xs) / CELL)), int(np.ceil(max(xs) / CELL))
        j0, j1 = int(np.floor(min(zs) / CELL)), int(np.ceil(max(zs) / CELL))
        if len(poly) < 3:
            continue
        # 扇形三角形，用重心坐标插值高度
        for k in range(1, len(poly) - 1):
            a, b, c = poly[0], poly[k], poly[k + 1]
            den = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
            if abs(den) < 1e-9:
                continue
            ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
            px = (ii + 0.5) * CELL; pz = (jj + 0.5) * CELL
            l1 = ((b[2] - c[2]) * (px - c[0]) + (c[0] - b[0]) * (pz - c[2])) / den
            l2 = ((c[2] - a[2]) * (px - c[0]) + (a[0] - c[0]) * (pz - c[2])) / den
            l3 = 1 - l1 - l2
            m = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
            y = l1 * a[1] + l2 * b[1] + l3 * c[1]
            for i, j, yy in zip(ii[m], jj[m], y[m]):
                cells[(int(i), int(j), int(np.floor(yy / 0.5)))] = float(yy)
    return cells


def compare(a, b):
    ca, cb = coverage(a), coverage(b)
    ka, kb = set(ca), set(cb)
    # 层键相差一档（量化边界）也算同一格：按 (i,j) 取高度最近
    def by_xy(c):
        d = {}
        for (i, j, _), y in c.items():
            d.setdefault((i, j), []).append(y)
        return d
    da, db = by_xy(ca), by_xy(cb)
    matched_a = sum(1 for k, ys in da.items() if k in db and any(abs(y - z) < 0.6 for y in ys for z in db[k]))
    matched_b = sum(1 for k, ys in db.items() if k in da and any(abs(y - z) < 0.6 for y in ys for z in da[k]))
    ar = CELL * CELL
    na, nb = sum(len(v) for v in da.values()), sum(len(v) for v in db.values())
    return dict(area_a=na * ar, area_b=nb * ar, matched_a=matched_a * ar, matched_b=matched_b * ar,
                a_covered_by_b=matched_a / max(1, len(da)), b_covered_by_a=matched_b / max(1, len(db)),
                polys_a=len(polygons(a)), polys_b=len(polygons(b)),
                tiles_a=len(a.tiles), tiles_b=len(b.tiles))


if __name__ == '__main__':
    r = compare(load(sys.argv[1]), load(sys.argv[2]))
    for k, v in r.items():
        print('%-16s %s' % (k, round(v, 3) if isinstance(v, float) else v))
