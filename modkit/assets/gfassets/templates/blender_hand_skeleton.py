"""Blender 起始脚本（gfmod export hand 生成）：按 skeleton.json 建第一人称技能手的骨架，并提供姿态换算与 FBX 导出。

用法：
  无界面：Blender -b --factory-startup -P blender_skeleton.py -- skeleton.json [--poses poses.json --pose ready] [--save out.blend]
  有界面：在 Blender 的文本编辑器里打开本文件运行（读同目录的 skeleton.json / poses.json）。
  当模块用：sys.path 加入本文件所在目录后 `import blender_skeleton as bs`，用 bs.build_armature / bs.Rig / bs.export_fbx。

约定（与 Unity 侧的 GFModHeroHandBuild 配套，见 modkit/examples/example_brawler/tools/README_arms.md）：
- 坐标：Unity 点 (x,y,z) <-> Blender (-x,-z,y)（FBX 导出 axis_forward=-Z, axis_up=Y，Unity 导入时 X 镜像）。
- 骨骼：Blender 里用"自然"的骨骼（头在关节、尾指向主子骨、roll 对齐），不复刻 3ds Max Biped 的局部轴；只要求骨骼名与
  静止姿态的关节位置与 skeleton.json 一致。Unity 侧按"静止姿态下两套参考系的常量偏移"把动画换回 Biped 局部轴。
- 动画：每个动作一个 take；导出时自动加一个静止 take `0Rest`（名字排最前，Unity 用它取 FBX 骨骼的静止参考系）。
- 扭转骨（ForeTwist / UpArmTwist 及其 1 号）要跟着 Forearm / UpperArm 打帧：原版手臂网格蒙的是扭转骨。
"""
import json
import math
import os
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

C4 = Matrix(((-1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))     # Unity -> Blender
S4 = Matrix(((-1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)))      # Biped 骨骼沿局部 -X
REST_ACTION = "0Rest"
JOINT_TOLERANCE = 1e-3


def utrs(p, q, s):
    """Unity 局部 TRS（q 为 xyzw）-> mathutils 矩阵。"""
    qq = Quaternion((q[3], q[0], q[1], q[2]))
    qq.normalize()
    return Matrix.Translation(Vector(p)) @ qq.to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Rig:
    """skeleton.json 的骨架：Unity 侧的静止世界矩阵、与 Blender 骨骼参考系之间的换算。"""

    def __init__(self, skel):
        self.skel = skel
        self.bones = [n for n in skel["nodes"] if n["bone"]]
        self.by_path = {n["path"]: n for n in self.bones}
        self.name_of = {n["path"]: n["name"] for n in self.bones}
        self.path_of = {n["name"]: n["path"] for n in self.bones}
        self.parent = {n["path"]: (n["parent"] if n["parent"] in self.by_path else None) for n in self.bones}
        self.children = {}
        for n in self.bones:
            self.children.setdefault(n["parent"], []).append(n)
        self.u_rest = self.fk({})
        self.r_rest = None          # Blender 骨骼静止矩阵（骨架空间），build_armature 之后才有
        self.ofs = None

    def fk(self, locals_):
        """locals_: 路径 -> Unity 局部 TRS dict；返回 路径 -> Unity 世界矩阵（相对预制体根）。"""
        W = {}
        for n in self.bones:
            L = locals_.get(n["path"]) or n
            M = utrs(L["position"], L["rotation"], L["scale"])
            par = self.parent[n["path"]]
            W[n["path"]] = (W[par] @ M) if par else M
        return W

    # Unity 世界矩阵（Biped 参考系） <-> Blender 骨骼姿态矩阵（骨架空间）
    def blender_pose(self, W):
        return {r: C4 @ W[r] @ S4 @ self.ofs[r] for r in W}

    def unity_from_blender(self, P):
        return {r: C4.inverted() @ (Pm @ self.ofs[r].inverted()) @ S4.inverted() for r, Pm in P.items()}

    def basis_from_pose(self, P):
        out = {}
        for r, Pm in P.items():
            pr = self.parent[r]
            if pr is None:
                out[r] = self.r_rest[r].inverted() @ Pm
            else:
                out[r] = (self.r_rest[pr].inverted() @ self.r_rest[r]).inverted() @ (P[pr].inverted() @ Pm)
        return out


def build_armature(skel, name="HandRig", collection=None):
    """建 armature（物体名 = 数据名 = name），返回 (物体, Rig)。"""
    rig = Rig(skel)
    scene = bpy.context.scene
    data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, data)
    (collection or scene.collection).objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb_of = {}
    for n in rig.bones:
        r = n["path"]
        U = rig.u_rest[r]
        head = (C4 @ U).to_translation()
        best = None
        for k in rig.children.get(r, []):
            d = (C4 @ rig.u_rest[k["path"]]).to_translation() - head
            if best is None or d.length > best.length:
                best = d
        if best is None or best.length < 1e-4:
            par = rig.parent[r]
            if par and par in eb_of:
                pe = eb_of[par]
                best = (pe.tail - pe.head).normalized() * 0.03
            else:
                best = Vector((0, 0, 0.05))
        length = min(max(best.length, 0.02), 0.6)
        eb = data.edit_bones.new(n["name"])
        eb.head = head
        eb.tail = head + best.normalized() * length
        F = C4 @ U @ S4
        eb.align_roll(F.to_3x3() @ Vector((0, 0, 1)))
        eb.use_connect = False
        if rig.parent[r]:
            eb.parent = eb_of[rig.parent[r]]
        eb_of[r] = eb
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.r_rest = {r: data.bones[rig.name_of[r]].matrix_local.copy() for r in rig.name_of}
    f_rest = {r: C4 @ rig.u_rest[r] @ S4 for r in rig.name_of}
    rig.ofs = {r: f_rest[r].inverted() @ rig.r_rest[r] for r in rig.name_of}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return arm, rig


def check_joints(arm, rig, tol=JOINT_TOLERANCE):
    """骨骼名与静止关节位置对照 skeleton.json；返回问题列表（关节偏差超过 tol 米、缺骨、多骨）。"""
    probs = []
    names = {b.name for b in arm.data.bones}
    for r, nm in rig.name_of.items():
        if nm not in names:
            probs.append("缺骨 %s" % nm)
            continue
        got = arm.data.bones[nm].head_local
        exp = (C4 @ rig.u_rest[r]).to_translation()
        if (got - exp).length > tol:
            probs.append("关节 %s 偏差 %.4f m" % (nm, (got - exp).length))
    extra = names - set(rig.name_of.values())
    if extra:
        probs.append("多余的骨（Unity 侧会忽略）: %s" % ", ".join(sorted(extra)))
    return probs


def set_pose_world(arm, rig, W):
    """把 Unity 世界矩阵（缺的骨取静止）摆到 armature 上（matrix_basis）。"""
    full = dict(rig.u_rest)
    full.update(W)
    B = rig.basis_from_pose(rig.blender_pose(full))
    for r, M in B.items():
        arm.pose.bones[rig.name_of[r]].matrix_basis = M


def key_action(arm, rig, action_name, frames_W):
    """frames_W: [(帧号, {路径: Unity 世界矩阵})] -> 新动作（全部骨骼逐帧打 loc/rot/scale；缺的骨取静止）。"""
    act = bpy.data.actions.new(action_name)
    act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = act
    prev_q = {}
    for f, W in frames_W:
        full = dict(rig.u_rest)
        full.update(W)
        B = rig.basis_from_pose(rig.blender_pose(full))
        for r, M in B.items():
            pb = arm.pose.bones[rig.name_of[r]]
            loc, rot, sc = M.decompose()
            if r in prev_q and prev_q[r].dot(rot) < 0:
                rot = -rot
            prev_q[r] = rot
            pb.location, pb.rotation_quaternion, pb.scale = loc, rot, sc
            pb.keyframe_insert("location", frame=f, group=pb.name)
            pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            pb.keyframe_insert("scale", frame=f, group=pb.name)
    arm.animation_data.action = None
    return act


def export_fbx(path, arm, rig, meshes, frame_end=1):
    """固定参数导出 FBX：自动（重）建静止 take 0Rest、删掉不属于 armature 的动作、导出前复位姿态。返回导出的动作名。"""
    for a in [a for a in bpy.data.actions if a.name == REST_ACTION]:
        bpy.data.actions.remove(a)
    key_action(arm, rig, REST_ACTION, [(0, rig.u_rest), (1, rig.u_rest)])
    bone_names = set(rig.name_of.values())
    for a in list(bpy.data.actions):
        groups = {g.name for g in getattr(a, "groups", [])}
        if a.name != REST_ACTION and groups and not groups & bone_names:
            bpy.data.actions.remove(a)           # IK 目标等空物体的动作：会变成多余的 take
    for ob in bpy.data.objects:
        if ob is not arm and ob.animation_data:
            ob.animation_data_clear()
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    for ob in bpy.context.scene.objects:
        ob.select_set(ob is arm or ob in meshes)
    bpy.context.view_layer.objects.active = arm
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, max(1, int(frame_end))
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"ARMATURE", "MESH"},
                             axis_forward="-Z", axis_up="Y", apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
                             global_scale=1.0, bake_space_transform=False, add_leaf_bones=False,
                             primary_bone_axis="Y", secondary_bone_axis="X", armature_nodetype="NULL",
                             use_armature_deform_only=False, mesh_smooth_type="FACE", use_mesh_modifiers=False,
                             use_tspace=False, bake_anim=True, bake_anim_use_all_bones=True,
                             bake_anim_use_nla_strips=False, bake_anim_use_all_actions=True,
                             bake_anim_force_startend_keying=True, bake_anim_step=1.0, bake_anim_simplify_factor=0.0,
                             path_mode="AUTO", embed_textures=False)
    return sorted(a.name for a in bpy.data.actions)


def _main(argv):
    here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    skel_path = os.path.join(here, "skeleton.json")
    poses_path = os.path.join(here, "poses.json")
    pose = None
    save = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--poses":
            poses_path, i = argv[i + 1], i + 1
        elif a == "--pose":
            pose, i = argv[i + 1], i + 1
        elif a == "--save":
            save, i = argv[i + 1], i + 1
        else:
            skel_path = a
        i += 1
    if bpy.app.background:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    arm, rig = build_armature(load_json(skel_path))
    probs = check_joints(arm, rig)
    if pose:
        doc = load_json(poses_path)
        set_pose_world(arm, rig, rig.fk(doc["poses"][pose]["locals"]))
    print("HANDSKEL bones=%d problems=%s" % (len(rig.bones), probs))
    if save:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(save))


if __name__ == "__main__":
    _main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
