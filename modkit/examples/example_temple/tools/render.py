"""Blender 渲染：把 .gfvm 视觉网格（Unity 坐标）与 map.json 的碰撞盒画出来，出俯视图 / 斜视图，用来自查布局。
用法：Blender -b --python render.py -- --tex <贴图目录> --out <输出目录前缀> [--map map.json] [--views top,az45,az135 ...] [--res 1400] <x.gfvm ...>
Unity (x, y, z) -> Blender (-x, -z, y)（行列式 -1，等价于 Unity 的左手系，外观一致）；俯视图的相机转 180 度使 +x 向右、+z 向上。
视图："top" 俯视；"p:<方位角>,<仰角>[,<距离>[,tx,ty,tz]]" 透视（方位角 0 = 从 -z 往 +z 看，90 = 从 -x 往 +x 看……）。
"""
import json
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', '..', 'maps')))
from gfmaps import visual  # noqa: E402


def parse():
    a = sys.argv[sys.argv.index('--') + 1:]
    o = {'files': [], 'views': ['top'], 'res': 1400, 'tex': '', 'out': 'render', 'map': None, 'target': None, 'ortho': None, 'collision': False}
    i = 0
    while i < len(a):
        k = a[i]
        if k == '--collision':
            o['collision'] = True; i += 1; continue
        if k in ('--tex', '--out', '--map', '--res', '--views', '--target', '--ortho'):
            v = a[i + 1]
            o[k[2:]] = int(v) if k == '--res' else (v.split(';') if k == '--views' else v)
            i += 2
        else:
            o['files'].append(k); i += 1
    return o


def to_b(p):
    return np.stack([-p[:, 0], -p[:, 2], p[:, 1]], 1)


mat_cache = {}


def material(name, texdir, color=None):
    if name in mat_cache:
        return mat_cache[name]
    m = bpy.data.materials.new(name or 'default')
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes['Principled BSDF']
    p = os.path.join(texdir, name + '.jpg') if name else ''
    if name and os.path.exists(p):
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(p)
        nt.links.new(t.outputs['Color'], bsdf.inputs['Base Color'])
        m.diffuse_color = (0.6, 0.6, 0.6, 1)
    else:
        col = (0.10, 0.27, 0.30, 1) if name == 'water' else (0.55, 0.55, 0.55, 1)
        bsdf.inputs['Base Color'].default_value = col
        m.diffuse_color = col
        mat_cache[name] = m
        return m
        bsdf.inputs['Base Color'].default_value = (0.55, 0.55, 0.55, 1)
        m.diffuse_color = (0.55, 0.55, 0.55, 1)
    mat_cache[name] = m
    return m


def add_gfvm(path, texdir):
    pos, nrm, uv, subs = visual.read(path)
    me = bpy.data.meshes.new(os.path.basename(path))
    tris = []
    midx = []
    mats = []
    for si, (name, idx) in enumerate(subs):
        mats.append(material(name, texdir))
        tris.append(idx[:, [0, 2, 1]])           # 回到 Blender 的右手绕序
        midx.append(np.full(len(idx), si, np.int32))
    tris = np.concatenate(tris) if tris else np.zeros((0, 3), np.int32)
    midx = np.concatenate(midx) if midx else np.zeros(0, np.int32)
    me.vertices.add(len(pos)); me.vertices.foreach_set('co', to_b(pos).astype(np.float32).reshape(-1))
    me.loops.add(len(tris) * 3); me.loops.foreach_set('vertex_index', tris.reshape(-1).astype(np.int32))
    me.polygons.add(len(tris))
    me.polygons.foreach_set('loop_start', np.arange(len(tris), dtype=np.int32) * 3)
    me.polygons.foreach_set('loop_total', np.full(len(tris), 3, np.int32))
    me.polygons.foreach_set('material_index', midx)
    me.update(calc_edges=True)
    uvl = me.uv_layers.new(name='uv')
    uvl.uv.foreach_set('vector', uv[tris.reshape(-1)].astype(np.float32).reshape(-1))
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(me.name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def add_boxes(mj):
    import math as m
    d = json.load(open(mj))
    base = os.path.dirname(mj)
    for b in d.get('boxes', []):
        if b.get('mode', 'BLOCK') == 'AIRWALL':
            continue
        c, s = b['center'], b['size']
        bpy.ops.mesh.primitive_cube_add(size=1)
        ob = bpy.context.active_object
        ob.dimensions = (s[0], s[2], s[1])
        ry = b.get('rotation', [0, 0, 0])[1]
        ob.location = (-c[0], -c[2], c[1])
        ob.rotation_euler = (0, 0, m.radians(ry))
        _wire(ob, c[1] + s[1] / 2)
    for mm in d.get('meshes', []):
        ob = _obj(os.path.join(base, mm['file']), mm)
        _wire(ob, max(v.co.z for v in ob.data.vertices))


def _obj(path, mm):
    from gfmaps import meshio
    from gfmaps.build_map import euler_to_quat, _quat_matrix
    v, t = meshio.load_obj(path)
    q = _quat_matrix(euler_to_quat(mm.get('rotation', [0, 0, 0])))
    sc = mm.get('scale', 1.0)
    sc = (sc,) * 3 if isinstance(sc, (int, float)) else sc
    pp = mm.get('position', [0, 0, 0])
    w = []
    for p in v:
        q0 = (p[0] * sc[0], p[1] * sc[1], p[2] * sc[2])
        w.append(tuple(pp[i] + sum(q[i][j] * q0[j] for j in range(3)) for i in range(3)))
    w = np.array(w)
    me = bpy.data.meshes.new('c')
    me.from_pydata(to_b(w).tolist(), [], [tuple(x[::-1]) for x in t])
    me.update()
    ob = bpy.data.objects.new('c', me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _wire(ob, top):
    # 碰撞体：实心、按顶面高度着色（低 = 蓝、高 = 红），供俯视图检查
    t = min(1.0, max(0.0, top / 9.0))
    ob.color = (t, 0.35, 1 - t, 1)


def setup(res, o_collision=False):
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.image_settings.file_format = 'PNG'
    sh = sc.display.shading
    sh.light = 'STUDIO' if o_collision else 'FLAT'
    sh.color_type = 'OBJECT' if o_collision else 'TEXTURE'
    sh.show_shadows = False
    sh.studio_light = 'Default' if 'Default' in [s.name for s in bpy.context.preferences.studio_lights] else sh.studio_light
    sc.display.shading.background_type = 'WORLD'
    w = bpy.data.worlds.new('w'); w.color = (0.55, 0.62, 0.7); sc.world = w
    sc.view_settings.view_transform = 'Standard'


def render(view, o, bb):
    sc = bpy.context.scene
    cam = bpy.data.cameras.new('cam')
    co = bpy.data.objects.new('cam', cam)
    sc.collection.objects.link(co)
    sc.camera = co
    lo, hi = bb
    ctr = (lo + hi) / 2
    if o['target']:
        ctr = np.array([float(x) for x in o['target'].split(',')])
    ext = float(np.max(hi - lo))
    if view == 'top':
        cam.type = 'ORTHO'
        cam.ortho_scale = float(o['ortho'] or max(hi[0] - lo[0], hi[1] - lo[1]) * 1.08)
        co.location = (ctr[0], ctr[1], ctr[2] + 200)
        co.rotation_euler = (0, 0, math.pi)
        cam.clip_end = 1000
    else:
        az, el, *rest = [float(x) for x in view[2:].split(',')]
        dist = rest[0] if rest else ext * 1.2
        if len(rest) >= 4:
            ctr = np.array(rest[1:4])
        a, e = math.radians(az), math.radians(el)
        # Unity 方位角：相机在 target 的 (-sin az, +, -cos az)（az=0 时在 -z 侧看向 +z）；换到 Blender：x、y 取反
        dx, dz = -math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e)
        cam_u = np.array([ctr[0] + dx * dist, ctr[1] + math.sin(e) * dist, ctr[2] + dz * dist])
        cb = np.array([-cam_u[0], -cam_u[2], cam_u[1]])
        co.location = tuple(cb)
        tb = np.array([-ctr[0], -ctr[2], ctr[1]])
        d = tb - cb
        co.rotation_euler = d_to_euler(d)
        cam.clip_end = 2000
        cam.lens = 35
    return co


def d_to_euler(d):
    from mathutils import Vector
    return Vector(d.tolist()).to_track_quat('-Z', 'Y').to_euler()


def main():
    o = parse()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    setup(o['res'], o['collision'])
    lo = np.array([1e9] * 3); hi = np.array([-1e9] * 3)
    if not o['collision']:
        for f in o['files']:
            add_gfvm(f, o['tex'])
    if o['map'] and o['collision']:
        add_boxes(o['map'])
    # 范围（Unity 坐标，取所有物体的包围盒再转回）
    pts = []
    for ob in bpy.data.objects:
        if ob.type == 'MESH':
            for c in ob.bound_box:
                w = ob.matrix_world @ __import__('mathutils').Vector(c)
                pts.append((-w.x, w.z, -w.y))
    pts = np.array(pts)
    lo, hi = pts.min(0), pts.max(0)
    # top 视图用 Blender 坐标的 x,y 范围
    bb_b = (np.array([-hi[0], -hi[2], lo[1]]), np.array([-lo[0], -lo[2], hi[1]]))
    for v in o['views']:
        for ob in [x for x in bpy.data.objects if x.type == 'CAMERA']:
            bpy.data.objects.remove(ob)
        if v == 'top':
            co = render('top', o, bb_b)
        else:
            co = render(v, o, (lo, hi))
        # 沿用 render 里对中心点的约定：非俯视图以 Unity 坐标 ctr 为中心
        bpy.context.scene.render.filepath = '%s_%s.png' % (o['out'], v.replace(':', '').replace(',', '_'))
        bpy.ops.render.render(write_still=True)
        print('RENDERED', bpy.context.scene.render.filepath, flush=True)


main()
