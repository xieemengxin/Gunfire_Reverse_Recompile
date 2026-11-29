"""用 Blender 把选好的 glb 转成"Unity 坐标的紧凑网格"（npz）+ 主色贴图（jpg）。
用法：Blender -b --python convert_models.py -- --src <素材根> --out <models 目录> [key ...]
每个模型：导入 glb（Blender 的 glTF 导入器已把 Y 上转成 Z 上）→ 合并成一个网格 → 减面到目标三角数（Collapse，按材质分界）→ 原点归一化 →
按"角点"导出顶点 / 法线 / UV / 三角形 / 材质序号，转成 Unity 坐标 (x, y, z)_unity = (-x, z, -y)_blender（与 meshio 约定一致：Blender Y 上 OBJ 里的 x 取反）。
贴图：每个材质取 Principled BSDF 的 Base Color 贴图，缩到 <= 目标边长，存 jpg（不透明）。法线 / 金属度 / 遮挡贴图不用。
输出：<out>/<key>.npz（pos, nrm, uv, tris, tri_mat, mats[名字]）、<out>/tex/<材质>.jpg、<out>/convert_report.json（原始 / 处理后三角数、原始包围盒）。
"""
import json
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from models import MODELS  # noqa: E402


def args():
    a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    opts, keys, i = {}, [], 0
    while i < len(a):
        if a[i] in ('--src', '--out'):
            opts[a[i][2:]] = a[i + 1]; i += 2
        else:
            keys.append(a[i]); i += 1
    return opts, keys


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def base_image(mat):
    if not mat or not mat.use_nodes:
        return None, (1, 1, 1, 1)
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            inp = n.inputs['Base Color']
            col = tuple(inp.default_value)
            for l in inp.links:
                src = l.from_node
                if src.type == 'TEX_IMAGE' and src.image:
                    return src.image, col
                # 经过 Mix / 乘色节点：往上找一层
                for i2 in src.inputs:
                    for l2 in i2.links:
                        if l2.from_node.type == 'TEX_IMAGE' and l2.from_node.image:
                            return l2.from_node.image, col
            return None, col
    return None, (1, 1, 1, 1)


def convert(key, spec, src, out):
    clear()
    bpy.ops.import_scene.gltf(filepath=os.path.join(src, spec['glb']))
    objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    for o in bpy.context.scene.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    # 应用世界变换后合并
    for o in objs:
        o.data.transform(o.matrix_world)
        o.parent = None
        o.matrix_world.identity()
    if len(objs) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    me = ob.data
    orig_tris = sum(len(p.vertices) - 2 for p in me.polygons)
    v = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get('co', v)
    v = v.reshape(-1, 3)
    orig_bb = (v.min(0).tolist(), v.max(0).tolist())
    # 减面
    if orig_tris > spec['tris'] * 1.05:
        bpy.ops.object.mode_set(mode='OBJECT')
        md = ob.modifiers.new('dec', 'DECIMATE')
        md.decimate_type = 'COLLAPSE'
        md.ratio = max(0.01, spec['tris'] / orig_tris)
        md.delimit = {'MATERIAL'}
        md.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier='dec')
        me = ob.data
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    tl = np.empty(nt * 3, dtype=np.int32); me.loop_triangles.foreach_get('loops', tl); tl = tl.reshape(-1, 3)
    tm = np.empty(nt, dtype=np.int32); me.loop_triangles.foreach_get('material_index', tm)
    lv = np.empty(len(me.loops), dtype=np.int32); me.loops.foreach_get('vertex_index', lv)
    co = np.empty(len(me.vertices) * 3, dtype=np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3)
    nrm = np.empty(len(me.loops) * 3, dtype=np.float32); me.corner_normals.foreach_get('vector', nrm); nrm = nrm.reshape(-1, 3)
    uvl = me.uv_layers.active
    if uvl is None:
        uv = np.zeros((len(me.loops), 2), np.float32)
    else:
        uv = np.empty(len(me.loops) * 2, dtype=np.float32); uvl.uv.foreach_get('vector', uv); uv = uv.reshape(-1, 2)
    # 原点
    lo, hi = co.min(0), co.max(0)
    shift = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2] if spec['pivot'] == 'base' else (lo[2] + hi[2]) / 2], np.float32)
    co = co - shift
    # Blender (x,y,z) -> Unity (-x, z, -y)；三角形绕序反向（Blender 右手 -> Unity 左手）
    def to_u(a):
        return np.stack([-a[:, 0], a[:, 2], -a[:, 1]], 1)
    cl = tl.reshape(-1)                       # 每个三角形的 3 个角点（loop 下标）
    pos = to_u(co[lv[cl]]); n = to_u(nrm[cl]); t = uv[cl]
    tris = np.arange(len(cl), dtype=np.int32).reshape(-1, 3)[:, [0, 2, 1]]
    # 合并相同角点
    key_arr = np.concatenate([np.round(pos, 4), np.round(n, 3), np.round(t, 4)], 1)
    _, first, inv = np.unique(key_arr, axis=0, return_index=True, return_inverse=True)
    pos, n, t = pos[first], n[first], t[first]
    tris = inv.reshape(-1)[tris.reshape(-1)].reshape(-1, 3).astype(np.int32)
    # 材质与贴图
    mats, texinfo = [], []
    for m in me.materials:
        img, col = base_image(m)
        name = m.name if m else 'none'
        texname = None
        if img is not None:
            texname = (img.name.rsplit('_BaseColor', 1)[0] if '_BaseColor' in img.name else img.name)
            if not texname.isascii() or not all(c.isalnum() or c == '_' for c in texname):
                import hashlib
                texname = 'tex_%s_%s' % (''.join(c for c in texname if c.isascii() and (c.isalnum() or c == '_')), hashlib.md5(texname.encode()).hexdigest()[:6])
            path = os.path.join(out, 'tex', texname + '.jpg')
            if not os.path.exists(path):
                w, h = img.size
                s = spec['tex']
                if max(w, h) > s:
                    f = s / max(w, h)
                    img.scale(max(4, int(w * f)), max(4, int(h * f)))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                sc = bpy.context.scene
                sc.render.image_settings.file_format = 'JPEG'
                sc.render.image_settings.quality = 88
                sc.render.image_settings.color_mode = 'RGB'
                img.save_render(path, scene=sc)
        mats.append(texname or '')
        texinfo.append({'material': name, 'texture': texname, 'color': [round(c, 4) for c in col]})
    tm = np.clip(tm, 0, max(0, len(mats) - 1)).astype(np.int32)
    np.savez_compressed(os.path.join(out, key + '.npz'), pos=pos.astype(np.float32), nrm=n.astype(np.float32), uv=t.astype(np.float32),
                        tris=tris, tri_mat=tm, mats=np.array(mats), colors=np.array([x['color'] for x in texinfo], np.float32))
    size = (hi - lo)
    return {'orig_tris': orig_tris, 'tris': int(len(tris)), 'verts': int(len(pos)), 'orig_size_blender_xyz': [round(float(x), 3) for x in size],
            'materials': texinfo}


def main():
    opts, keys = args()
    src, out = opts['src'], opts['out']
    os.makedirs(out, exist_ok=True)
    rp = os.path.join(out, 'convert_report.json')
    report = json.load(open(rp)) if os.path.exists(rp) else {}
    for key in (keys or list(MODELS)):
        report[key] = convert(key, MODELS[key], src, out)
        r = report[key]
        print('CONVERTED %s: %d -> %d tris, %d verts, mats %s, size %s' % (key, r['orig_tris'], r['tris'], r['verts'],
              [m['texture'] for m in r['materials']], r['orig_size_blender_xyz']), flush=True)
        json.dump(report, open(rp, 'w'), ensure_ascii=False, indent=1)


main()
