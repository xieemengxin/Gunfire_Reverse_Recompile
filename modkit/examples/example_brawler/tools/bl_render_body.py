"""Blender（-b --factory-startup）：把 body_preview.py 摆好的姿势网格（poses.json，Blender 坐标）渲成正面 / 侧面 PNG。
用法：Blender -b --factory-startup -P bl_render_body.py -- <poses.json> <输出目录>
输出 <输出目录>/<序号>_front.png、<序号>_side.png。Workbench、正交相机、开背面剔除（绕序错了会缺面）。"""
import json
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
POSES, OUT = argv[0], argv[1]
data = json.load(open(POSES))

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.show_backface_culling = True
scene.render.resolution_x = 420
scene.render.resolution_y = 560
scene.world = bpy.data.worlds.new("w")
scene.world.color = (0.93, 0.93, 0.95)
cam_data = bpy.data.cameras.new("cam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = 2.5
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
floor = bpy.data.meshes.new("floor")
floor.from_pydata([(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)], [], [(0, 1, 2, 3)])
fo = bpy.data.objects.new("floor", floor)
scene.collection.objects.link(fo)
fm = bpy.data.materials.new("floor")
fm.diffuse_color = (0.55, 0.6, 0.55, 1)
floor.materials.append(fm)

mats = {}


def mat_for(c):
    key = tuple(round(v, 3) for v in c[:3])
    if key not in mats:
        m = bpy.data.materials.new("c%d" % len(mats))
        m.diffuse_color = (key[0], key[1], key[2], 1)
        mats[key] = m
    return mats[key]


for i, p in enumerate(data["poses"]):
    me = bpy.data.meshes.new("pose%d" % i)
    me.from_pydata([tuple(v) for v in p["verts"]], [], [tuple(f) for f in p["faces"]])
    me.update()
    ob = bpy.data.objects.new("pose%d" % i, me)
    scene.collection.objects.link(ob)
    keys = []
    for c in p["colors"]:
        m = mat_for(c)
        if m.name not in [x.name for x in me.materials]:
            me.materials.append(m)
        keys.append([x.name for x in me.materials].index(m.name))
    for poly, k in zip(me.polygons, keys):
        poly.material_index = k
    zc = 0.92
    xs = [v[0] for v in p["verts"]]
    ys = [v[1] for v in p["verts"]]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2     # 水平方向对准包围盒中心（倒地等会往前移）
    for view in ("front", "side"):
        if view == "front":
            cam.location = (cx, -8, zc)
            cam.rotation_euler = (math.radians(90), 0, 0)
        else:
            cam.location = (8, cy, zc)
            cam.rotation_euler = (math.radians(90), 0, math.radians(90))
        scene.render.filepath = os.path.join(OUT, "%02d_%s.png" % (i, view))
        bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(ob, do_unlink=True)
print("rendered", len(data["poses"]))
