"""由 layout.py 的布局表 + models/ 里转换好的模型生成地图目录 maps/temple/：
    visual/*.gfvm   渲染网格（按 20m 格与材质合并成大块，减少绘制调用）
    textures/*.jpg  用到的主色贴图
    meshes/*.obj    碰撞三角网格（桥面、台阶斜面、坡道及其侧墙）
    map.json        地图描述：boxes / meshes（只碰撞，render:false）、visuals、materials、nav（烘焙 + 只保留出生点可达的连通块）
用法：python3 build_scene.py            （之后：make_prebuilt.py 生成逻辑层，Unity 打包见 README）
"""
import json
import math
import os
import shutil
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', '..', 'maps')))
import lib  # noqa: E402
import layout as L  # noqa: E402
from gfmaps import meshio, visual  # noqa: E402

OUT = os.path.join(lib.ROOT, 'maps', 'temple')
CELL = float(os.environ.get('GFTEMPLE_CELL', 40.0))
boxes, cmeshes, visuals_in = [], [], []     # visuals_in: (group, Mesh, cast_shadow)
stats = {'placed': {}}


def addbox(name, center, size, rot=(0, 0, 0), kind='cover', mode='BLOCK', nav=True):
    boxes.append({'name': name, 'area': 1, 'kind': kind, 'mode': mode, 'center': [round(float(v), 4) for v in center],
                  'size': [round(float(max(v, 0.02)), 4) for v in size], 'rotation': [0, round(float(rot[1]), 4), 0], 'render': False, 'nav': nav})


def addmesh(name, verts, tris, kind='cover'):
    fn = 'meshes/%s.obj' % name
    os.makedirs(os.path.join(OUT, 'meshes'), exist_ok=True)
    meshio.write_obj(os.path.join(OUT, fn), [tuple(float(x) for x in v) for v in verts], tris, name)
    cmeshes.append({'name': name, 'file': fn, 'area': 1, 'kind': kind, 'render': False})


def addvis(group, mesh, cast=True):
    visuals_in.append((group, mesh, cast))


def chunk_of(mesh):
    lo, hi = mesh.bounds()
    return 'c%d_%d' % (int(((lo[0] + hi[0]) / 2) // CELL), int(((lo[2] + hi[2]) / 2) // CELL))


_fit_files = {}


def place_model(name, key, at, yaw=0.0, scale=1.0, col='default'):
    m = lib.load_model(key)
    t = lib.transform(m, at, yaw, scale)
    addvis(chunk_of(t), t)
    stats['placed'][key] = stats['placed'].get(key, 0) + 1
    spec = L.COLLIDERS.get(key) if col == 'default' else col
    if isinstance(spec, tuple) and spec[0] == 'fitprism':
        if key not in _fit_files:
            V, T = lib.fit_prism_mesh(m, **spec[1])
            fn = 'meshes/fit_%s.obj' % key
            meshio.write_obj(os.path.join(OUT, fn), [tuple(float(x) for x in v) for v in V], T, 'fit_' + key)
            _fit_files[key] = (fn, len(V), len(T))
        fn = _fit_files[key][0]
        sc = [scale] * 3 if np.isscalar(scale) else list(scale)
        cmeshes.append({'name': name, 'file': fn, 'area': 1, 'kind': 'cover', 'render': False,
                        'position': [round(float(v), 4) for v in at], 'rotation': [0, round(float(yaw), 4), 0], 'scale': [float(v) for v in sc]})
        return
    sc = np.array([scale] * 3 if np.isscalar(scale) else scale, float)
    R = lib.yaw_matrix(yaw)
    for i, (cx, cy, cz, sx, sy, sz) in enumerate(lib.collision_boxes(m, spec)):
        c = np.array(at, float) + R @ (np.array([cx, cy, cz]) * sc)
        addbox('%s_%d' % (name, i), c, (sx * sc[0], sy * sc[1], sz * sc[2]), (0, yaw, 0))


def do_ground(it):
    x0, z0, x1, z1 = it['rect']
    y = it['y']
    addvis('ground', lib.flat_rect(x0, z0, x1, z1, y, it['tex'], it.get('tile', 4.0)), False)
    addbox(it['name'], ((x0 + x1) / 2, y - 1.5, (z0 + z1) / 2), (x1 - x0, 3.0, z1 - z0), kind='floor')


def do_platform(it):
    x0, z0, x1, z1 = it['rect']
    y = it['y']
    addvis('ground', lib.flat_rect(x0, z0, x1, z1, y, it['tex'], it.get('tile', 4.0)), False)
    for a, b in it['faces']:
        addvis('ground', lib.vertical_rect((b, z0), (a, z0), 0.0, y, (0, -1), it['face_tex'], 3.5), True)
    addbox(it['name'], ((x0 + x1) / 2, y / 2, (z0 + z1) / 2), (x1 - x0, y, z1 - z0), kind='floor')


def do_ditch(it):
    z0, z1 = it['z']
    bed, wy = it['bed'], it['water']
    addvis('water', lib.flat_rect(0, z0, L.W, z1, wy, 'water', 8.0), False)
    addvis('ground', lib.vertical_rect((L.W, z0), (0, z0), bed, 0.0, (0, 1), it['tex'], 2.74), True)
    addvis('ground', lib.vertical_rect((0, z1), (L.W, z1), bed, 0.0, (0, -1), it['tex'], 2.74), True)
    addbox('ditch_bed', (L.W / 2, bed - 0.5, (z0 + z1) / 2), (L.W, 1.0, z1 - z0), kind='floor', nav=False)
    # 壕沟两岸与桥两侧的空气墙（玩家与怪不会掉进沟里）
    bx = L.BRIDGE_X
    for i, (a, b) in enumerate(((0.0, bx - 1.75), (bx + 1.75, L.W))):
        for j, z in enumerate((z0 + 0.1, z1 - 0.1)):
            addbox('airedge_%d_%d' % (i, j), ((a + b) / 2, 2.0, z), (b - a, 4.0, 0.2), mode='AIRWALL')
    for j, x in enumerate((bx - 1.75, bx + 1.75)):
        addbox('airbridge_%d' % j, (x, 2.0, (z0 + z1) / 2), (0.2, 4.0, z1 - z0), mode='AIRWALL')


def do_run(it):
    (xa, za), (xb, zb) = it['frm'], it['to']
    length = math.hypot(xb - xa, zb - za)
    n = max(1, int(round(length / it['step'])))
    d = ((xb - xa) / length, (zb - za) / length)
    fx, fz = it['face']
    yaw = math.degrees(math.atan2(fx, fz)) + it.get('flip', 0)
    # 模型本地 x 沿墙长：yaw 之后本地 x -> (cos, -sin)；要求与 d 平行（垂直于 face）
    sc = length / (n * it['step'])
    for k in range(n):
        c = (xa + d[0] * (k + 0.5) * length / n, za + d[1] * (k + 0.5) * length / n)
        t = lib.transform(lib.load_model(it['m']), (c[0], it['y'], c[1]), yaw, (sc, it.get('sy', 1.0), 1.0))
        addvis(chunk_of(t), t)
    stats['placed'][it['m']] = stats['placed'].get(it['m'], 0) + n
    if it.get('col'):
        _, h, th = it['col']
        cin = it.get('col_in', th / 2)
        mid = ((xa + xb) / 2 - fx * (th / 2 - cin), (za + zb) / 2 - fz * (th / 2 - cin))
        size_x, size_z = (length, th) if abs(d[0]) > 0.5 else (th, length)
        addbox(it['name'], (mid[0], it['y'] + h / 2, mid[1]), (size_x, h, size_z), kind='wall')


def do_bridge(it):
    x, zc = it['x'], it['z']
    t = lib.transform(lib.load_model(it['m']), (x, L.DITCH_BED, zc), 90.0)
    addvis(chunk_of(t), t)
    stats['placed']['bridge'] = 1
    # 桥面碰撞：沿桥长的高度剖面（光线检测得到的桥面高度减去桥端高度 2.743）
    half = [(0.0, 1.26), (1.5, 1.24), (3.0, 0.955), (4.5, 0.55), (5.5, 0.29), (6.2, 0.0), (7.375, 0.0)]
    prof = [(-u, h) for u, h in reversed(half[1:])] + half
    z0 = zc - 7.375
    top = [(u + 7.375, h) for u, h in prof]
    V, T = lib.strip_solid(top, L.DITCH_BED, (x, z0), (0, 1), 3.3, centered=True)
    addmesh('bridge_deck', V, T)


def do_stairs(it):
    x0, z0, x1, z1 = it['rect']
    y0, y1 = it['y0'], it['y1']
    m = lib.stairs_visual(x0, z0, x1, z1, y0, y1, it['dir'], it['steps'], it['tex'])
    addvis(chunk_of(m), m)
    assert it['dir'] == '+z'
    Ln = z1 - z0
    V, T = lib.prism([(0, y0 - 0.5), (Ln, y0 - 0.5), (Ln, y1), (0, y0)], (x1, z0), (0, 1), x1 - x0)
    addmesh(it['name'], V, T)


def do_lane(it):
    x0, x1, z0, z1, y1 = it['x0'], it['x1'], it['z0'], it['z1'], it['y1']
    m = lib.ramp_visual(x0, z0, x1, z1, 0.0, y1, '+z', it['tex'])
    addvis(chunk_of(m), m)
    Ln = z1 - z0
    V, T = lib.prism([(0, -0.5), (Ln, -0.5), (Ln, y1), (0, 0.0)], (x1, z0), (0, 1), x1 - x0)
    addmesh(it['name'], V, T)
    wx, wd, th, wh = it['wall_x'], it['wall_dir'], 0.4, 1.3
    xa = wx if wd > 0 else wx - th
    Vw, Tw = lib.prism([(0, -0.5), (Ln, -0.5), (Ln, y1 + wh), (0, wh)], (xa + th, z0), (0, 1), th)
    addmesh(it['name'] + '_wall', Vw, Tw, kind='wall')
    addvis(chunk_of(m), lib.planar_uv_mesh(Vw, Tw, L.BRICK, 3.5))


def do_outer(it):
    h = it['height']
    for i, (c, s) in enumerate((((L.W / 2, h / 2, -1.2), (L.W + 4, h, 0.4)), ((L.W / 2, h / 2, L.D + 1.2), (L.W + 4, h, 0.4)),
                                ((-1.2, h / 2, L.D / 2), (0.4, h, L.D + 4)), ((L.W + 1.2, h / 2, L.D / 2), (0.4, h, L.D + 4)))):
        addbox('air_outer_%d' % i, c, s, mode='AIRWALL')
    addbox('air_roof', (L.W / 2, h, L.D / 2), (L.W + 4, 0.4, L.D + 4), mode='AIRWALL')


def main():
    for d in ('visual', 'textures', 'meshes'):
        shutil.rmtree(os.path.join(OUT, d), ignore_errors=True)
        os.makedirs(os.path.join(OUT, d))
    for it in L.items:
        t = it['t']
        if t == 'place':
            place_model(it['name'], it['m'], it['at'], it.get('yaw', 0.0), it.get('scale', 1.0), it.get('col', 'default'))
        else:
            {'ground': do_ground, 'platform': do_platform, 'ditch': do_ditch, 'run': do_run, 'bridge': do_bridge,
             'stairs': do_stairs, 'lane': do_lane, 'airwalls_outer': do_outer}[t](it)
    # 合并：同一组（20m 格 / ground / water）里所有网格合成一块
    groups = {}
    for g, m, cast in visuals_in:
        groups.setdefault((g, cast), []).append(m)
    vis, used = [], set()
    tot_tris = 0
    for (g, cast), ms in sorted(groups.items()):
        mm = lib.merge(ms)
        subs = lib.to_subs(mm)
        fn = 'visual/%s%s.gfvm' % (g, '' if cast else '_ns')
        visual.write(os.path.join(OUT, fn), mm.pos, mm.nrm, mm.uv, subs)
        lo, hi = mm.bounds()
        vis.append({'name': g + ('' if cast else '_ns'), 'area': 1, 'file': fn, 'shadows': bool(cast)})
        tot_tris += len(mm.tris)
        stats.setdefault('chunks', []).append({'name': vis[-1]['name'], 'tris': int(len(mm.tris)), 'verts': int(len(mm.pos)), 'materials': len(subs)})
        used |= {s for s, _ in subs}
    mats = {}
    for n in sorted(used):
        if n in ('default', 'water'):
            mats[n] = {'color': [0.55, 0.55, 0.55, 1.0] if n == 'default' else [0.10, 0.27, 0.30, 1.0]}
        else:
            shutil.copy(os.path.join(lib.MODELS_DIR, 'tex', n + '.jpg'), os.path.join(OUT, 'textures', n + '.jpg'))
            mats[n] = {'texture': 'textures/%s.jpg' % n}
    desc = {
        'format': 1,
        'name': {'SimpleCN': '古寺庭院', 'English': 'Temple Courtyard'},
        'like': 1230111,
        'areas': [1, 99],
        'nav': {'mode': 'bake', 'areas': {'99': [0, -3, 0, L.W, 30, L.D]},
                'keep_connected_from': [L.SPAWNS[0]]},
        'prebuilt': 'logic',
        'boxes': boxes, 'meshes': cmeshes, 'visuals': vis, 'materials': mats, 'scene': {},
    }
    with open(os.path.join(OUT, 'map.json'), 'w', encoding='utf-8') as f:
        json.dump(desc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    stats['fit_meshes'] = {k: {'file': v[0], 'verts': v[1], 'tris': v[2]} for k, v in _fit_files.items()}
    stats['render_tris'] = tot_tris
    stats['boxes'] = len(boxes); stats['collision_meshes'] = len(cmeshes); stats['materials'] = len(mats)
    json.dump(stats, open(os.path.join(OUT, 'build_stats.json'), 'w'), indent=1)
    print('draw calls (submeshes) per pass: %d' % sum(c['materials'] for c in stats['chunks']))
    print('visual chunks %d, render tris %d, materials %d, boxes %d, collision meshes %d' % (len(vis), tot_tris, len(mats), len(boxes), len(cmeshes)))


main()
