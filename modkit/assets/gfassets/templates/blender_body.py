"""Blender 脚本（gfassets.herobody 生成 / 调用）：第三人称身体的骨架起始场景、动作导出与 FBX 动作烘焙。

起始场景（作者用）：python3 -m gfassets.herobody blender-start --body <spec>/body.json -o <目录> [--blender ...]
  产出 <目录>/body_start.blend：Biped 骨架 BodyRig（骨骼名与静止关节 = body.json）、参考网格（有 mesh.bin 时）、
  参考动作 ref_<键>（模板转换来的 clip，未做站位修正；复制一份改名成 <键> 再改，ref_ 开头的动作烘焙时忽略）。
  本脚本也作为文本块存进 .blend：做完动作后在 Blender 的文本编辑器里打开 blender_body.py 点"运行脚本"，
  导出 <.blend 所在目录>/body_anim.fbx（固定参数，自动加静止 take 0Rest，删掉不属于骨架的动作）。
无界面：
  Blender -b --factory-startup -P blender_body.py -- start <body.json> [--refs reference_actions.json] [--mesh] [--save x.blend]
  Blender -b --factory-startup --disable-autoexec -P blender_body.py -- bake <body.json> <动作.fbx> <输出.json> [--fps 30]
  Blender -b <x.blend> -P blender_body.py -- export <输出.fbx>
约定（与 gfassets.herobody 配套，见 modkit/docs/hero_animation.md）：
- 坐标：Unity 点 (x,y,z) <-> Blender (-x,-z,y)（同技能手；FBX 导出 axis_forward=-Z, axis_up=Y）。
- 骨骼：Blender 里用"自然"朝向（头在关节、尾指向主子骨），不复刻 3ds Max Biped 的局部轴；只要求骨骼名与静止关节位置与 body.json 一致。
  烘焙时按"相对静止姿态的世界变换"换回 Biped 局部轴：W_Unity = C⁻¹·(B_世界·B_静止⁻¹)·C·W_静止，与骨骼朝向无关。
- 每个动作一个 Action，名字 = clip 键（pistol_stand、down、show_win……，全表见 clip_keys.json）。
"""
import json
import math
import os
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

C4 = Matrix(((-1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))     # Unity -> Blender
REST_ACTION = "0Rest"
RIG_NAME = "BodyRig"
JOINT_TOLERANCE = 5e-3


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def utrs(p, q, s):
    qq = Quaternion((q[3], q[0], q[1], q[2]))
    qq.normalize()
    return Matrix.Translation(Vector(p)) @ qq.to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))


class Body:
    """body.json 的骨架：路径、父子、Unity 静止世界矩阵（相对 Animator 节点）。"""

    def __init__(self, body):
        self.body = body
        self.bones = body["bones"]
        self.paths = []
        for b in self.bones:
            p = b["parent"]
            self.paths.append(b["name"] if p < 0 else self.paths[p] + "/" + b["name"])
        self.name_of = {p: b["name"] for p, b in zip(self.paths, self.bones)}
        self.parent = {p: (self.paths[b["parent"]] if b["parent"] >= 0 else None) for p, b in zip(self.paths, self.bones)}
        self.children = {}
        for p in self.paths:
            self.children.setdefault(self.parent[p], []).append(p)
        self.u_rest = {}
        for p, b in zip(self.paths, self.bones):
            M = utrs(b["pos"], b["rot"], b.get("scale") or (1, 1, 1))
            par = self.parent[p]
            self.u_rest[p] = (self.u_rest[par] @ M) if par else M
        self.r_rest = None


def build_armature(body, name=RIG_NAME):
    rig = Body(body)
    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb_of = {}
    for p in rig.paths:
        head = (C4 @ rig.u_rest[p]).to_translation()
        best = None
        for k in rig.children.get(p, []):
            d = (C4 @ rig.u_rest[k]).to_translation() - head
            if best is None or d.length > best.length:
                best = d
        if best is None or best.length < 1e-3:
            par = rig.parent[p]
            if par and par in eb_of:
                pe = eb_of[par]
                best = (pe.tail - pe.head).normalized() * 0.05
            else:
                best = Vector((0, 0, 0.1))
        eb = data.edit_bones.new(rig.name_of[p])
        eb.head = head
        eb.tail = head + best.normalized() * min(max(best.length, 0.03), 0.6)
        eb.use_connect = False
        if rig.parent[p]:
            eb.parent = eb_of[rig.parent[p]]
        eb_of[p] = eb
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.r_rest = {p: data.bones[rig.name_of[p]].matrix_local.copy() for p in rig.paths}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return arm, rig


def check_joints(arm, rig, tol=JOINT_TOLERANCE):
    probs = []
    names = {b.name for b in arm.data.bones}
    worst = 0.0
    for p in rig.paths:
        nm = rig.name_of[p]
        if nm not in names:
            if not nm.endswith("Nub"):
                probs.append("缺骨 %s" % nm)
            continue
        got = arm.matrix_world @ arm.data.bones[nm].head_local
        d = (got - (C4 @ rig.u_rest[p]).to_translation()).length
        worst = max(worst, d)
        if d > tol:
            probs.append("关节 %s 偏差 %.4f m" % (nm, d))
    return probs, worst


def key_world(arm, rig, action_name, frames_W):
    """frames_W: [(帧号, {路径: Unity 世界矩阵})] -> 新动作（BodyRig 全部骨骼打 loc/rot/scale；缺的骨取静止）。"""
    act = bpy.data.actions.new(action_name)
    act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = act
    Ci = C4.inverted()
    prev_q = {}
    for f, W in frames_W:
        P = {}
        for p in rig.paths:
            Wp = W.get(p, rig.u_rest[p])
            P[p] = C4 @ Wp @ rig.u_rest[p].inverted() @ Ci @ rig.r_rest[p]
        for p in rig.paths:
            par = rig.parent[p]
            if par is None:
                Bm = rig.r_rest[p].inverted() @ P[p]
            else:
                Bm = (rig.r_rest[par].inverted() @ rig.r_rest[p]).inverted() @ (P[par].inverted() @ P[p])
            pb = arm.pose.bones[rig.name_of[p]]
            loc, rot, sc = Bm.decompose()
            if p in prev_q and prev_q[p].dot(rot) < 0:
                rot = -rot
            prev_q[p] = rot
            pb.location, pb.rotation_quaternion, pb.scale = loc, rot, sc
            pb.keyframe_insert("location", frame=f, group=pb.name)
            pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            pb.keyframe_insert("scale", frame=f, group=pb.name)
    arm.animation_data.action = None
    return act


def export_fbx(path, arm, frame_end=1):
    """固定参数导出（只导骨架与动作）：自动（重）建静止 take 0Rest、删掉不属于骨架的动作、导出前复位姿态。"""
    for a in [a for a in bpy.data.actions if a.name == REST_ACTION]:
        bpy.data.actions.remove(a)
    act = bpy.data.actions.new(REST_ACTION)
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
        for f in (0, 1):
            pb.keyframe_insert("location", frame=f, group=pb.name)
            pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            pb.keyframe_insert("scale", frame=f, group=pb.name)
    arm.animation_data.action = None
    names = {b.name for b in arm.data.bones}
    for a in list(bpy.data.actions):
        groups = {g.name for g in getattr(a, "groups", [])}
        if a.name != REST_ACTION and groups and not groups & names:
            bpy.data.actions.remove(a)
    for ob in bpy.data.objects:
        if ob is not arm and ob.animation_data:
            ob.animation_data_clear()
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    for ob in bpy.context.scene.objects:
        ob.select_set(ob is arm)
    bpy.context.view_layer.objects.active = arm
    scene = bpy.context.scene
    ends = [int(math.ceil(a.frame_range[1])) for a in bpy.data.actions]
    scene.frame_start, scene.frame_end = 0, max([1, int(frame_end)] + ends)
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"ARMATURE"},
                             axis_forward="-Z", axis_up="Y", apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
                             global_scale=1.0, bake_space_transform=False, add_leaf_bones=False,
                             primary_bone_axis="Y", secondary_bone_axis="X", armature_nodetype="NULL",
                             use_armature_deform_only=False, bake_anim=True, bake_anim_use_all_bones=True,
                             bake_anim_use_nla_strips=False, bake_anim_use_all_actions=True,
                             bake_anim_force_startend_keying=True, bake_anim_step=1.0, bake_anim_simplify_factor=0.0,
                             path_mode="AUTO", embed_textures=False)
    return sorted(a.name for a in bpy.data.actions)


def load_mesh(arm, rig, body, spec_dir):
    """mesh.bin（bodyspec 格式）-> 参考网格（顶点组 = 骨骼名，Armature 修改器），供作者看蒙皮效果。"""
    m = body.get("mesh")
    if not m:
        return None
    path = os.path.join(spec_dir, m.get("file", "mesh.bin"))
    if not os.path.exists(path):
        return None
    n = m["vertexCount"]
    data = open(path, "rb").read()
    off = 0

    def take(fmt, count):
        nonlocal off
        size = struct.calcsize("<%d%s" % (count, fmt))
        vals = struct.unpack_from("<%d%s" % (count, fmt), data, off)
        off += size
        return vals

    pos = take("f", 3 * n)
    take("f", 3 * n)                 # 法线：Blender 自己算
    take("f", 2 * n)                 # UV：参考网格不用
    bi = take("i", 4 * n)
    bw = take("f", 4 * n)
    idx = take("i", sum(m["indexCounts"]))
    verts = [tuple(C4 @ Vector((pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]))) for i in range(n)]
    faces = [(idx[k + 2], idx[k + 1], idx[k]) for k in range(0, len(idx), 3)]      # 镜像变换：顶点顺序反过来
    me = bpy.data.meshes.new("body_reference")
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new("body_reference", me)
    bpy.context.scene.collection.objects.link(ob)
    groups = {}
    bones = m["bones"]
    for i in range(n):
        for k in range(4):
            w = bw[4 * i + k]
            if w <= 0:
                continue
            b = bones[bi[4 * i + k]]
            if b not in groups:
                groups[b] = ob.vertex_groups.new(name=b)
            groups[b].add([i], w, "ADD")
    ob.parent = arm
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    ob.hide_select = True
    return ob


def disconnect(arm):
    """FBX 导入会把"头在父骨尾上"的骨骼连成 use_connect，连上的骨骼的位移通道不起作用（Bip001 的重心位移会丢）。静止姿态不变。"""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for eb in arm.data.edit_bones:
        eb.use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")


def world_now(arm, rig, imp_rest):
    Ci = C4.inverted()
    W = {}
    for p in rig.paths:
        nm = rig.name_of[p]
        if nm not in imp_rest:
            continue
        D = (arm.matrix_world @ arm.pose.bones[nm].matrix) @ imp_rest[nm]
        W[p] = Ci @ D @ C4 @ rig.u_rest[p]
    return W


def local_trs(rig, W):
    """Unity 世界（缺的骨取静止） -> 每骨 Unity 局部 [px,py,pz,qx,qy,qz,qw]（镜像的 *Nub 骨：取 -M 的旋转，同 Unity 的 scale -1）。"""
    full = dict(rig.u_rest)
    full.update(W)
    out = {}
    for p in rig.paths:
        par = rig.parent[p]
        L = (full[par].inverted() @ full[p]) if par else full[p]
        R3 = L.to_3x3()
        if R3.determinant() < 0:
            R3 = R3 * -1.0
        R3.normalize()
        q = R3.to_quaternion()
        t = L.to_translation()
        out[p] = [t.x, t.y, t.z, q.x, q.y, q.z, q.w]
    return out


def bake(body_path, fbx, out_json, fps=30.0):
    body = load_json(body_path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = Body(body)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=fbx, use_anim=True, anim_offset=0.0, automatic_bone_orientation=False,
                             ignore_leaf_bones=False, force_connect_children=False, use_custom_props=False,
                             use_image_search=False, axis_forward="-Z", axis_up="Y", global_scale=1.0)
    arms = [o for o in bpy.data.objects if o not in before and o.type == "ARMATURE"]
    if len(arms) != 1:
        raise SystemExit("动作 FBX 里应正好有一套骨架，实际 %d 套" % len(arms))
    arm = arms[0]
    disconnect(arm)
    probs, worst = check_joints(arm, rig)
    if probs:
        raise SystemExit("动作 FBX 的骨架与 body.json 不一致：%s（骨架要用 blender-start 的起始场景，不要改静止姿态）" % "; ".join(probs[:8]))
    scene = bpy.context.scene
    fps_in = scene.render.fps / scene.render.fps_base
    imp_rest = {b.name: (arm.matrix_world @ b.matrix_local).inverted() for b in arm.data.bones}
    out = {"format": 1, "fps": fps, "fps_in": fps_in, "joint_error": worst, "actions": {}}
    ad = arm.animation_data or arm.animation_data_create()
    for act in list(bpy.data.actions):
        take = act.name.rsplit("|", 1)[-1]
        if take == REST_ACTION or take.startswith("ref_"):
            continue
        ad.action = act
        slots = getattr(act, "slots", None)
        if slots and hasattr(ad, "action_slot") and ad.action_slot is None:
            ad.action_slot = slots[0]
        f0, f1 = act.frame_range
        length_in = (f1 - f0) / fps_in
        nfr = max(1, int(round(length_in * fps)))
        frames = []
        for i in range(nfr + 1):
            fr = f0 + min(i / fps, length_in) * fps_in
            scene.frame_set(int(fr), subframe=fr - int(fr))
            frames.append(local_trs(rig, world_now(arm, rig, imp_rest)))
        out["actions"][take] = {"length": nfr / fps, "length_in": length_in, "frames": frames}
        print("BODYBAKE %-16s frames=%d length=%.4f" % (take, len(frames), nfr / fps))
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(out, f)
    print("BODYBAKE done actions=%d joint_error=%.2e fps_in=%.3f" % (len(out["actions"]), worst, fps_in))


def start(body_path, refs=None, with_mesh=False, save=None):
    body = load_json(body_path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    arm, rig = build_armature(body)
    probs, worst = check_joints(arm, rig)
    if with_mesh:
        load_mesh(arm, rig, body, os.path.dirname(os.path.abspath(body_path)))
    if refs:
        doc = load_json(refs)
        scene.render.fps = int(round(doc.get("fps", 30)))
        for key, a in doc["actions"].items():
            frames = [(i, {p: Matrix(M) for p, M in W.items()}) for i, W in enumerate(a["frames"])]
            key_world(arm, rig, "ref_" + key, frames)
            print("BODYSTART reference action ref_%s frames=%d" % (key, len(frames)))
        first = next(iter(doc["actions"]), None)
        if first:
            arm.animation_data.action = bpy.data.actions["ref_" + first]
            scene.frame_end = len(doc["actions"][first]["frames"]) - 1
    me = __file__ if "__file__" in globals() else None
    if me and os.path.exists(me):
        txt = bpy.data.texts.new("blender_body.py")
        txt.from_string(open(me, encoding="utf-8").read())
    print("BODYSTART bones=%d problems=%s" % (len(rig.paths), probs))
    if save:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(save))


def _ui_export():
    """有界面：在打开的起始场景里运行本脚本 -> 导出 <.blend 目录>/body_anim.fbx。"""
    arm = bpy.data.objects.get(RIG_NAME)
    if arm is None:
        raise RuntimeError("场景里没有骨架 %s（要在 blender-start 生成的 body_start.blend 里运行）" % RIG_NAME)
    base = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else os.getcwd()
    path = os.path.join(base, "body_anim.fbx")
    takes = export_fbx(path, arm)
    print("导出 %s：%s" % (path, takes))


def _main(argv):
    if not argv:
        _ui_export()
        return
    mode = argv[0]
    if mode == "bake":
        fps = float(argv[argv.index("--fps") + 1]) if "--fps" in argv else 30.0
        bake(argv[1], argv[2], argv[3], fps)
    elif mode == "start":
        refs = argv[argv.index("--refs") + 1] if "--refs" in argv else None
        save = argv[argv.index("--save") + 1] if "--save" in argv else None
        start(argv[1], refs, "--mesh" in argv, save)
    elif mode == "export":
        arm = bpy.data.objects.get(RIG_NAME)
        print("BODYEXPORT takes=%s" % export_fbx(os.path.abspath(argv[1]), arm))
    else:
        raise SystemExit("未知模式 %s（start / bake / export）" % mode)


if __name__ == "__main__":
    _main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
