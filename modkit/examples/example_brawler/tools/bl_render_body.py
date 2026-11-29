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


def marker_objects():
    """地上的根原点标记：红十字（原点）+ 蓝箭头（根的 +Z；Unity +Z = Blender -Y）。"""
    objs = []

    def box(name, x0, x1, y0, y1, color):
        me = bpy.data.meshes.new(name)
        z = 0.003
        me.from_pydata([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], [], [(0, 1, 2, 3)])
        m = bpy.data.materials.new(name)
        m.diffuse_color = color
        me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        scene.collection.objects.link(ob)
        objs.append(ob)
    red, blue = (0.9, 0.1, 0.1, 1), (0.1, 0.3, 0.95, 1)
    box("mk_x", -0.3, 0.3, -0.008, 0.008, red)
    box("mk_y", -0.008, 0.008, -0.3, 0.3, red)
    box("mk_z", -0.012, 0.012, -0.75, -0.02, blue)
    me = bpy.data.meshes.new("mk_tip")
    me.from_pydata([(-0.05, -0.75, 0.004), (0.05, -0.75, 0.004), (0, -0.86, 0.004)], [], [(0, 1, 2)])
    m = bpy.data.materials.new("mk_tip")
    m.diffuse_color = blue
    me.materials.append(m)
    ob = bpy.data.objects.new("mk_tip", me)
    scene.collection.objects.link(ob)
    objs.append(ob)
    return objs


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
    marks = []
    if p.get("marker"):
        cx = cy = 0.0                                                # 带原点标记的：对准原点，看脚点偏不偏
        marks = marker_objects()
    for view in p.get("views", ("front", "side")):
        if view == "front":
            cam.location = (cx, -8, zc)
            cam.rotation_euler = (math.radians(90), 0, 0)
        elif view == "side":
            cam.location = (8, cy, zc)
            cam.rotation_euler = (math.radians(90), 0, math.radians(90))
        else:                                                        # 俯视：画面上方 = 根的 +Z（Blender -Y）
            cam.location = (cx, cy, 8)
            cam.rotation_euler = (0, 0, math.radians(180))
        scene.render.filepath = os.path.join(OUT, "%02d_%s.png" % (i, view))
        bpy.ops.render.render(write_still=True)
    for mk in marks:
        bpy.data.objects.remove(mk, do_unlink=True)
    bpy.data.objects.remove(ob, do_unlink=True)
print("rendered", len(data["poses"]))
