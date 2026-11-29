"""地图自检（需要 numpy；不需要 Windows 工具，读的是 maps/temple/logic 里的预构建导航与 map.json 的碰撞几何）：
  1. 导航只有一个连通块；
  2. 出生点 / 每个线路里的刷怪点 / 传送门都落在这个连通块的多边形里（高度差 <= 1m）；
  3. 导航贴合碰撞：每个多边形顶点到碰撞表面（xz 处所有三角形里高度最接近的一个）的竖直距离统计；
  4. 可走范围内没有"脚下无碰撞"的洞：对每个多边形随机取点，向下找碰撞面，必须在导航高度附近（±0.35m）找到。
用法：python3 check_map.py [线路 json ...]       （缺省检查 levels/*.json 与 layout.SPAWNS）
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', '..', 'maps')))
from gfmaps import build_map, navgraph  # noqa: E402
from gfmaps.navmesh import NavMesh  # noqa: E402

MAPDIR = os.path.normpath(os.path.join(HERE, '..', 'maps', 'temple'))


def line_points(path):
    d = json.load(open(path, encoding='utf-8'))
    for i, b in enumerate(d.get('bornpos') or []):
        yield '%s bornpos[%d]' % (os.path.basename(path), i), b['Pos']
    sp = d.get('monsterspawn') or []
    for s in sp:
        for j, p in enumerate(s.get('SpawnPos') or []):
            yield '%s spawn[Index=%s][%d]' % (os.path.basename(path), s.get('Index'), j), p
    for k in ('npc', 'transfer'):
        for i, n in enumerate((d.get('scenenpc') or {}).get(k) or []):
            yield '%s %s[%d]' % (os.path.basename(path), k, i), n['Pos']


def ray_down(V, T, x, z, y_from):
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    den = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    ok = np.abs(den) > 1e-12
    den = np.where(ok, den, 1.0)
    l1 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / den
    l2 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / den
    l3 = 1 - l1 - l2
    m = ok & (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
    return l1[m] * a[m, 1] + l2[m] * b[m, 1] + l3[m] * c[m, 1]


def main():
    desc = json.load(open(os.path.join(MAPDIR, 'map.json'), encoding='utf-8'))
    spec = build_map.MapSpec(desc, MAPDIR)
    nm = NavMesh.load(os.path.join(MAPDIR, 'logic', 'map.map3dnavmesh'))
    polys, adj = navgraph.build_graph(nm)
    comps = navgraph.components(polys, adj)
    ok = True
    print('tiles %d, polys %d, connected components %d' % (len(nm.tiles), len(polys), len(comps)))
    ok &= len(comps) == 1
    main_set = set(comps[0])
    # 2. 点
    files = sorted(glob.glob(os.path.join(HERE, '..', 'levels', '*.json'))) if len(sys.argv) < 2 else sys.argv[1:]
    pts = [('layout.SPAWNS[%d]' % i, p) for i, p in enumerate(json.load(open(os.path.join(MAPDIR, 'spawns.json')))['spawns'])] if os.path.exists(os.path.join(MAPDIR, 'spawns.json')) else []
    for f in files:
        pts += list(line_points(f))
    bad = 0
    for name, p in pts:
        h = navgraph.find_poly(polys, p[0], p[1], p[2], 1.0)
        if h is None or h[0] not in main_set:
            print('  NOT ON MAIN NAV:', name, p, h)
            bad += 1
    print('points checked %d, off the main component: %d' % (len(pts), bad))
    ok &= bad == 0
    # 探测点（殿内、门洞、桥面……）必须在主连通块上：出生点可达
    import importlib
    sys.path.insert(0, HERE)
    L = importlib.import_module('layout')
    for name, p in L.PROBES.items():
        h = navgraph.find_poly(polys, p[0], p[1], p[2], 1.0)
        good = h is not None and h[0] in main_set
        print('  probe %-18s %s -> %s' % (name, p, 'reachable from spawn (main component)' if good else 'NOT REACHABLE'))
        ok &= good
    # 3 / 4. 碰撞贴合
    blocks = build_map.collision_blocks(spec)
    V, T = [], []
    for _, v, t in blocks:
        T.append(np.array(t) + len(V)); V.extend(v)
    V = np.array(V, float); T = np.concatenate(T)
    gaps = navgraph.surface_gaps(nm, V, T)
    g = np.array([x for x in gaps if x is not None])
    print('nav vertices %d: no collision below %d; |dy| median %.3f  p95 %.3f  max %.3f' % (
        len(gaps), sum(1 for x in gaps if x is None), np.median(g), np.percentile(g, 95), g.max()))
    ok &= sum(1 for x in gaps if x is None) == 0
    rng = np.random.default_rng(1)
    holes = 0
    nsamp = 0
    worst = []
    for k, vs in polys.items():
        vs = np.array(vs)
        for _ in range(4):
            w = rng.dirichlet(np.ones(len(vs)))
            q = (w[:, None] * vs).sum(0)
            hs = ray_down(V, T, q[0], q[2], q[1])
            nsamp += 1
            d = np.min(np.abs(hs - q[1])) if len(hs) else 9.9
            if d > 0.35:
                holes += 1
                worst.append((round(float(d), 2), [round(float(c), 2) for c in q]))
    print('walkable samples %d, without collision surface within 0.35m: %d %s' % (nsamp, holes, sorted(worst, reverse=True)[:5]))
    ok &= holes == 0
    print('RESULT', 'OK' if ok else 'PROBLEMS')
    return 0 if ok else 1


sys.exit(main())
