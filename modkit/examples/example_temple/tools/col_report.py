"""碰撞体前后对比报告：每个摆件模型的旧做法（整体盒 / 切片叠盒）与新做法（贴合碰撞）的 盒子数 / 三角面数，以及两个贴合度指标：
  * 体积比 = 碰撞体积 / 渲染包围盒（AABB）体积（<= 1，越小越贴；空心的建筑 / 镂空的钟架本来就该小）；
  * "空气墙距离"：碰撞体竖直侧面（人身体高度 0.3..2.2m 内）上的点到最近渲染表面的距离（P50 / P90 / 最大，米）——就是"离模型还有多远就被挡住"。
    渲染表面用面积加权随机采样 8 万点；碰撞侧面按 5cm 间距采样。
用法：python3 col_report.py          结果同时写进 maps/temple/col_report.json"""
import json
import os
import sys

import numpy as np
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', '..', 'maps')))
import lib  # noqa: E402
import layout as L  # noqa: E402


def sample_surface(pos, tris, n, rng):
    P = pos[tris].astype(float)
    a = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) / 2
    idx = rng.choice(len(tris), size=n, p=a / a.sum())
    r1, r2 = rng.random(n), rng.random(n)
    s = np.sqrt(r1)
    return (1 - s)[:, None] * P[idx, 0] + (s * (1 - r2))[:, None] * P[idx, 1] + (s * r2)[:, None] * P[idx, 2]


def boxes_to_tris(bs):
    V, T = [], []
    for cx, cy, cz, sx, sy, sz in bs:
        hx, hy, hz = sx / 2, sy / 2, sz / 2
        b = len(V)
        for i in range(8):
            V.append((cx + (hx if i & 4 else -hx), cy + (hy if i & 2 else -hy), cz + (hz if i & 1 else -hz)))
        for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            T.append((b + q[0], b + q[1], b + q[2])); T.append((b + q[0], b + q[2], b + q[3]))
    return np.array(V, float), np.array(T)


def wall_samples(V, T, rng, band=(0.3, 2.2), spacing=0.05):
    """竖直侧面（法线 |ny| < 0.3）上、高度在 band 内的采样点。"""
    P = V[T]
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    ok = (ln > 1e-9)
    nrm = nrm / np.where(ln > 0, ln, 1)[:, None]
    ok &= np.abs(nrm[:, 1]) < 0.3
    pts = []
    for t, l in zip(P[ok], ln[ok] / 2):
        k = max(1, int(l / spacing ** 2 / 4)) if l > 0 else 1
        k = min(k, 4000)
        r1, r2 = rng.random(k), rng.random(k)
        s = np.sqrt(r1)
        q = (1 - s)[:, None] * t[0] + (s * (1 - r2))[:, None] * t[1] + (s * r2)[:, None] * t[2]
        pts.append(q[(q[:, 1] >= band[0]) & (q[:, 1] <= band[1])])
    return np.concatenate(pts) if pts else np.zeros((0, 3))


def mesh_vol(V, T):
    V = np.array(V, float)
    return sum(float(np.dot(V[a], np.cross(V[b], V[c]))) / 6 for a, b, c in T)


def box_vol(bs):
    return sum(b[3] * b[4] * b[5] for b in bs)


def dist_stats(tree, pts):
    if len(pts) == 0:
        return None
    d, _ = tree.query(pts)
    return [float(np.percentile(d, 50)), float(np.percentile(d, 90)), float(d.max())]


rng = np.random.default_rng(7)
rows = []
for key in sorted(L.COLLIDERS):
    if not os.path.exists(os.path.join(lib.MODELS_DIR, key + '.npz')):
        continue
    m = lib.load_model(key)
    lo, hi = m.bounds()
    aabb = float(np.prod(hi - lo))
    tree = cKDTree(sample_surface(m.pos, m.tris, 80000, rng))
    ob = lib.collision_boxes(m, L.OLD_COLLIDERS.get(key))
    Vo, To = boxes_to_tris(ob)
    spec_new = L.COLLIDERS[key]
    if isinstance(spec_new, tuple) and spec_new[0] == 'fitprism':
        V, T = lib.fit_prism_mesh(m, **spec_new[1])
        Vn, Tn = np.array(V, float), np.array(T)
        n_desc, vol_new = '1 网格', mesh_vol(V, T)
        tri_new = len(T)
    else:
        nb = lib.collision_boxes(m, spec_new)
        Vn, Tn = boxes_to_tris(nb)
        n_desc, vol_new, tri_new = '%d 盒' % len(nb), box_vol(nb), len(nb) * 12
    rows.append(dict(model=key, old_boxes=len(ob), old_tris=len(ob) * 12, old_vol_aabb=box_vol(ob) / aabb,
                     old_air=dist_stats(tree, wall_samples(Vo, To, rng)), new=n_desc, new_tris=tri_new, new_vol_aabb=vol_new / aabb,
                     new_air=dist_stats(tree, wall_samples(Vn, Tn, rng))))
fmt = lambda a: ('%4.2f/%4.2f/%4.2f' % tuple(a)) if a else '    -    '
print('%-14s | %4s %6s %14s %20s | %-7s %6s %6s %20s' % ('模型', '旧盒', '旧/AABB', '', '旧 空气墙距离 P50/P90/最大', '新', '新三角', '新/AABB', '新 空气墙距离 P50/P90/最大'))
for r in rows:
    print('%-14s | %4d %6.2f %14s %20s | %-7s %6d %6.2f %20s' % (r['model'], r['old_boxes'], r['old_vol_aabb'], '', fmt(r['old_air']), r['new'], r['new_tris'], r['new_vol_aabb'], fmt(r['new_air'])))
json.dump(rows, open(os.path.join(HERE, '..', 'maps', 'temple', 'col_report.json'), 'w'), ensure_ascii=False, indent=1)
