"""Blender 胶水：任意骨架源文件 <-> Unity 空间快照 / 规范 FBX。只由 heromodel 构建入口调用。

  Blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P blender_model.py -- inspect <请求.json>
  Blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P blender_model.py -- export <请求.json>
"""
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

ASSETS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ASSETS))
from gfassets.templates import blender_hand_skeleton as canonical

C = canonical.C4
CI = C.inverted()


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, allow_nan=False)


def trs(m):
    p, q, s = m.decompose()
    if max(abs((Matrix.LocRotScale(p, q, s) - m)[i][j]) for i in range(4) for j in range(4)) > 1e-5:
        raise ValueError("骨架变换包含剪切，无法表示成 Unity TRS")
    return {"position": list(p), "rotation": [q.x, q.y, q.z, q.w], "scale": list(s)}


def rigid(m):
    """源缩放烘进关节位置 / 网格；每根骨取世界刚性姿态后再求局部，避免非等比父缩放累积剪切。

    已有身体模板的 Spine 含 1.0000187 的非等比缩放，若直接保留到多层 FK，合法输入也会被误判。
    """
    q = m.to_quaternion()
    q.normalize()
    return Matrix.LocRotScale(m.to_translation(), q, Vector((1, 1, 1)))


def bone_paths(arm):
    paths = {}
    for b in arm.data.bones:
        chain = []
        while b and b.name not in paths:
            chain.append(b)
            b = b.parent
        for node in reversed(chain):
            paths[node.name] = (paths[node.parent.name] + "/" if node.parent else "") + node.name
    return paths


def import_source(path):
    ext = Path(path).suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path, use_anim=True, anim_offset=0.0, automatic_bone_orientation=False,
                                ignore_leaf_bones=False, force_connect_children=False, use_custom_props=False,
                                use_image_search=False, axis_forward="-Z", axis_up="Y", global_scale=1.0)
    elif ext in (".gltf", ".glb", ".vrm"):
        bpy.ops.import_scene.gltf(filepath=path)
    else:
        raise ValueError("不支持的骨架源格式: " + ext)
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise ValueError("骨架源必须正好有一套 armature，实际 %d 套" % len(arms))
    return arms[0]


def material_desc(mat, output, model_dir):
    """标准 PBR 走已有转换器；不把无法解释的自定义节点树悄悄变成一张白材质。"""
    desc = {"name": mat.name, "colors": {"_Color": list(mat.diffuse_color)}, "floats": {}, "textures": {}}
    if not mat.use_nodes:
        return desc
    bsdfs = [n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"]
    if len(bsdfs) != 1:
        raise ValueError("材质 %s 不是单一 Principled PBR；在视图 build 描述里提供材料贴图槽" % mat.name)
    node = bsdfs[0]
    for socket, slot in (("Base Color", "_BaseColor"), ("Metallic", "_Metallic"), ("Roughness", "_Roughness"),
                         ("Normal", "_Normal"), ("Emission Color", "_Emission")):
        inp = node.inputs.get(socket)
        if inp is None:
            continue
        if not inp.is_linked:
            if socket == "Base Color":
                desc["colors"]["_Color"] = list(inp.default_value)
            elif socket == "Metallic":
                desc["floats"]["_Metallic"] = float(inp.default_value)
            elif socket == "Roughness":
                desc["floats"]["_Glossiness"] = 1.0 - float(inp.default_value)
            continue
        upstream = inp.links[0].from_node
        if upstream.type == "NORMAL_MAP":
            color = upstream.inputs["Color"]
            if not color.is_linked:
                raise ValueError("材质 %s 的 Normal Map 没有颜色输入" % mat.name)
            upstream = color.links[0].from_node
        if upstream.type != "TEX_IMAGE" or upstream.image is None:
            raise ValueError("材质 %s 的 %s 不是直接贴图；在 build 描述里提供转换后的贴图槽" % (mat.name, socket))
        image = upstream.image
        name = "%s_%s.png" % (mat.name.replace("/", "_"), slot.strip("_"))
        target = os.path.join(output, name)
        if image.packed_file:
            copy = image.copy()
            copy.filepath_raw = target
            copy.file_format = "PNG"
            copy.save()
            bpy.data.images.remove(copy)
        else:
            import shutil
            path = os.path.realpath(bpy.path.abspath(image.filepath))
            if os.path.commonpath((os.path.realpath(model_dir), path)) != os.path.realpath(model_dir):
                raise ValueError("材质 %s 的贴图不在模型目录内: %s" % (mat.name, image.name))
            # 保留输入格式；PBR 转换器负责读取，不通过视图变换烘焙颜色。
            name = "%s_%s%s" % (mat.name.replace("/", "_"), slot.strip("_"), Path(path).suffix)
            shutil.copyfile(path, os.path.join(output, name))
        desc["textures"][slot] = name
    return desc


def inspect(request):
    arm = import_source(request["source"])
    paths = bone_paths(arm)
    arm.animation_data_clear()
    bpy.context.view_layer.update()
    raw_world = {b.name: CI @ arm.matrix_world @ b.matrix_local @ C for b in arm.data.bones}
    world = {name: rigid(matrix) for name, matrix in raw_world.items()}
    nodes = []
    for b in arm.data.bones:
        parent = b.parent.name if b.parent else None
        local = world[parent].inverted() @ world[b.name] if parent else world[b.name]
        value = trs(local)
        value["scale"] = [1, 1, 1]
        nodes.append(dict(value, name=b.name, path=paths[b.name], parent=paths[parent] if parent else "", bone=True))
    meshes, materials = [], {}
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH" or not any(m.type == "ARMATURE" and m.object == arm for m in ob.modifiers):
            continue
        data = ob.data
        if not data.uv_layers.active:
            raise ValueError("网格 %s 没有 UV0" % ob.name)
        groups = {g.index: g.name for g in ob.vertex_groups}
        data.calc_loop_triangles()
        wm = CI @ ob.matrix_world
        normal_matrix = wm.to_3x3().inverted().transposed()
        positions, normals, uv0, weights = [], [], [], []
        slots = [m.name for m in data.materials]
        if not slots:
            raise ValueError("网格 %s 没有材质槽" % ob.name)
        for mat in data.materials:
            if mat.name not in materials:
                materials[mat.name] = {"name": mat.name} if request["declared_materials"] else material_desc(mat, request["output_dir"], request["model_dir"])
        subs, cache = [[] for _ in slots], {}
        for tri in data.loop_triangles:
            corners = []
            for loop_id in tri.loops:
                vi = data.loops[loop_id].vertex_index
                v = data.vertices[vi]
                uv = tuple(data.uv_layers.active.data[loop_id].uv)
                normal = tuple(data.corner_normals[loop_id].vector)
                key = (vi, uv, normal)
                if key not in cache:
                    cache[key] = len(positions)
                    positions.append(list(wm @ v.co))
                    normals.append(list((normal_matrix @ Vector(normal)).normalized()))
                    uv0.append(list(uv))
                    influence = []
                    for g in v.groups:
                        name = groups[g.group]
                        if g.weight > 0:
                            if name not in paths:
                                raise ValueError("网格 %s 顶点 %d 的权重组 %s 不在骨架里" % (ob.name, vi, name))
                            influence.append([paths[name], g.weight])
                    weights.append(influence)
                corners.append(cache[key])
            # C 是反射矩阵，镜像换系必须同时翻面；物体自身镜像与换系相消时不翻。
            if wm.to_3x3().determinant() < 0:
                corners.reverse()
            subs[tri.material_index].extend(corners)
        meshes.append({"name": ob.name, "positions": positions, "normals": normals, "uv0": uv0, "weights": weights,
                       "materials": slots, "submeshes": subs})
    if not meshes:
        raise ValueError("骨架源没有蒙皮网格")
    actions = {}
    fps = request["fps"]
    scene = bpy.context.scene
    fps_in = scene.render.fps / scene.render.fps_base
    for act in list(bpy.data.actions):
        name = act.name.rsplit("|", 1)[-1]
        if name not in request["actions"]:
            continue
        if name in actions:
            raise ValueError("源动作短名重复: " + name)
        f0, f1 = act.frame_range
        duration = (f1 - f0) / fps_in
        frames = []
        ad = arm.animation_data_create()
        ad.action = act
        if hasattr(act, "slots") and act.slots:
            slots = [slot for slot in act.slots if slot.target_id_type == "OBJECT" and slot.name_display == arm.name]
            if not slots and len(act.slots) == 1:
                slots = list(act.slots)
            if len(slots) != 1:
                raise ValueError("源动作 %s 的骨架槽不唯一" % name)
            ad.action_slot = slots[0]
        for i in range(max(1, round(duration * fps)) + 1):
            f = f0 + min(i / fps, duration) * fps_in
            scene.frame_set(math_floor(f), subframe=f - math_floor(f))
            row = {}
            for pb in arm.pose.bones:
                matrix = CI @ arm.matrix_world @ pb.matrix @ C
                value = trs(rigid(matrix))
                if request.get("preserve_animation_trs"):
                    matrix = matrix @ raw_world[pb.name].inverted() @ world[pb.name]
                    value["matrix"] = [matrix[r][c] for r in range(4) for c in range(4)]
                row[paths[pb.name]] = value
            frames.append(row)
        actions[name] = {"fps": fps, "length": (len(frames) - 1) / fps, "frames": frames}
    baked = [paths[name] for name, matrix in raw_world.items() if any(abs(v - 1) > 1e-5 for v in matrix.to_scale())]
    save(request["output"], {"format": 1, "nodes": nodes, "meshes": meshes, "materials": list(materials.values()), "actions": actions,
                             "normalized": {"world_scale_baked": baked}})


def math_floor(x):
    import math
    return math.floor(x)


def export(request):
    data = load(request["data"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    arm, rig = canonical.build_armature({"nodes": data["nodes"]})
    mesh_objects = []
    for desc in data["meshes"]:
        positions = [C @ Vector(v) for v in desc["positions"]]
        faces, material_ids = [], []
        for mi, sub in enumerate(desc["submeshes"]):
            for j in range(0, len(sub), 3):
                faces.append(list(reversed(sub[j:j + 3])))
                material_ids.append(mi)
        mesh = bpy.data.meshes.new(desc["name"])
        mesh.from_pydata(positions, [], faces)
        mesh.update()
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            uv.data[loop.index].uv = desc["uv0"][loop.vertex_index]
        ns = [(C.to_3x3() @ Vector(n)).normalized() for n in desc["normals"]]
        mesh.normals_split_custom_set_from_vertices(ns)
        for material in desc["materials"]:
            mesh.materials.append(bpy.data.materials.get(material) or bpy.data.materials.new(material))
        for poly, material_id in zip(mesh.polygons, material_ids):
            poly.material_index = material_id
            poly.use_smooth = True
        ob = bpy.data.objects.new(desc["name"], mesh)
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = arm
        groups = {}
        for vi, influences in enumerate(desc["weights"]):
            for path, weight in influences:
                name = path.rsplit("/", 1)[-1]
                if name not in groups:
                    groups[name] = ob.vertex_groups.new(name=name)
                groups[name].add([vi], weight, "REPLACE")
        ob.modifiers.new("Armature", "ARMATURE").object = arm
        mesh_objects.append(ob)
    for name, action in data["actions"].items():
        frames = [(i, {p: Matrix([m[r * 4:(r + 1) * 4] for r in range(4)]) for p, m in row.items()})
                  for i, row in enumerate(action["frames"])]
        canonical.key_action(arm, rig, name, frames)
    bpy.context.scene.render.fps = data["fps"]
    canonical.export_fbx(request["output"], arm, rig, mesh_objects)
    print("GFMod model export OK", request["output"])


if __name__ == "__main__":
    if bpy.app.version < (4, 2, 0):
        raise RuntimeError("通用模型源构建需要 Blender 4.2 或更新版本")
    mode, path = sys.argv[sys.argv.index("--") + 1:]
    {"inspect": inspect, "export": export}[mode](load(path))
