"""Blender 生成脚本：拳师（英雄 540）第一人称手臂 —— 骨架、网格、动作，导出 FBX + 真值 + Unity 构建描述。

用法（无界面，可重跑，输出覆盖）：
  Blender -b --factory-startup -P arms_blender.py -- <技能手参考目录> <输出目录> [--career 540]
技能手参考目录 = `gfmod export hand 101 -o <目录>` 的产物（skeleton.json、poses.json、blender_skeleton.py）。
输出：
  pugilist_arms.fbx         骨架 + 三块网格 + 每个状态一个 take（另有静止 take 0Rest）
  pugilist_arms.blend       同内容的 Blender 文件（作者可以在里面继续改）
  pugilist_arms_truth.json  每个状态逐帧的骨骼世界矩阵（Unity 空间），离线核对用
  pugilist_arms_build.json  给 Unity 构建入口 GFModHeroHandBuild 的描述（预制体、渲染器、材质、状态与转换）
设计数据（网格部件、关键姿势、缓动）在 arms_mesh.py / arms_anim.py 里改。
"""
import importlib.util
import json
import os
import sys

import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arms_anim as A  # noqa: E402
import arms_mesh as M  # noqa: E402
import arms_rig as R  # noqa: E402

PREFAB = "pugilist_hand"
BUNDLE = "pugilist_arms"
MATERIAL = "pugilist_fpp"
TEXTURE = "pugilist_arms_c.png"


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mm(a):
    return Matrix([list(map(float, row)) for row in a])


def make_mesh_object(bs, mesh, arm, mat):
    C4 = bs.C4
    verts = [tuple(C4 @ Vector([float(x) for x in v])) for v in mesh["verts"]]
    # Unity -> Blender 是镜像变换（行列式 -1），面的顶点顺序要反过来才能保持朝外
    faces = [list(reversed(f)) for f in mesh["faces"]]
    uvs = [list(reversed(u)) for u in mesh["uvs"]]
    me = bpy.data.meshes.new(mesh["name"])
    me.from_pydata(verts, [], faces)
    uvl = me.uv_layers.new(name="UVMap")
    for poly, fuv in zip(me.polygons, uvs):
        for k in range(poly.loop_total):
            uvl.data[poly.loop_start + k].uv = fuv[k]
    me.materials.append(mat)
    me.update()
    ob = bpy.data.objects.new(mesh["name"], me)
    bpy.context.scene.collection.objects.link(ob)
    groups = {}
    for i, b in enumerate(mesh["vbone"]):
        groups.setdefault(b, []).append(i)
    for b, idx in groups.items():
        vg = ob.vertex_groups.new(name=b)
        vg.add(idx, 1.0, "REPLACE")
    ob.parent = arm
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    return ob


def main(argv):
    ref, out = argv[0], argv[1]
    career = int(argv[argv.index("--career") + 1]) if "--career" in argv else 540
    os.makedirs(out, exist_ok=True)
    bs = load_module(os.path.join(ref, "blender_skeleton.py"), "blender_skeleton")
    skel = bs.load_json(os.path.join(ref, "skeleton.json"))
    poses = bs.load_json(os.path.join(ref, "poses.json"))
    sk = R.Skeleton(skel, poses)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = A.FPS
    arm, rig = bs.build_armature(skel, "ArmRig")
    probs = bs.check_joints(arm, rig)
    if probs:
        raise SystemExit("骨架与 skeleton.json 不一致: %s" % probs)

    mat = bpy.data.materials.new(MATERIAL)
    meshes = M.build_meshes(sk, career)
    objs = [make_mesh_object(bs, m, arm, mat) for m in meshes]

    truth = {"fps": A.FPS, "career": career, "clips": {}}
    poser = R.Poser(sk, "ready")
    frame_end = 1
    for st in A.STATES:
        frames = A.evaluate(sk, st, poser)
        clamped = sorted({s for _, _, d in frames for s, v in d.items() if v.get("clamped")})
        if clamped:
            print("ARMS warn: %s 里 %s 手的目标超出臂长（已夹到可达）" % (st["name"], clamped))
        bs.key_action(arm, rig, st["name"], [(f, {p: mm(Wm[p]) for p in sk.paths}) for f, Wm, _ in frames])
        frame_end = max(frame_end, frames[-1][0])
        truth["clips"][st["name"]] = {
            "length": st["length"], "loop": st["loop"], "frames": [f for f, _, _ in frames],
            "renderers": A.renderers_for(st, career),
            "world": [{p: [[round(float(x), 6) for x in row] for row in Wm[p]] for p in sk.paths} for _, Wm, _ in frames]}
        print("ARMS state %-12s frames=%d" % (st["name"], len(frames)))

    fbx = os.path.join(out, BUNDLE + ".fbx")
    takes = bs.export_fbx(fbx, arm, rig, objs, frame_end)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, BUNDLE + ".blend"))
    with open(os.path.join(out, BUNDLE + "_truth.json"), "w", encoding="utf-8") as f:
        json.dump(truth, f)
    hand_like = {"L": "hero_fpp_%s_A_L" % skel["model"], "R": "hero_fpp_%s_A_R" % skel["model"]}
    build = {
        "format": 1, "prefab": PREFAB, "bundle": BUNDLE, "career": career, "fps": A.FPS,
        "fbx": BUNDLE + ".fbx", "skeleton": "skeleton.json", "layer": 8,
        "renderers": [
            {"name": "hero_fpp_%d_A_L" % career, "bones_like": hand_like["L"], "enabled": True},
            {"name": "hero_fpp_%d_A_R" % career, "bones_like": hand_like["R"], "enabled": True},
            {"name": A.GAUNTLET, "bones_like": hand_like["R"], "enabled": False},
        ],
        "material": {"name": MATERIAL, "shader": "Lightweight Render Pipeline/M1/Character",
                     "textures": {"_MainTex": TEXTURE, "_BaseMap": TEXTURE}, "colors": {"_Color": [1, 1, 1, 1], "_BaseColor": [1, 1, 1, 1]}},
        "material_ctrl": {"OutLineInfluence": 20.0, "DefaultAlpha": 1.0},
        "skill_hand": {"SimLineStart": "SimLineStart", "SimLineMid": "SimLineMid",
                       "ThrowLineStart": "SimLineStart", "ThrowLineMid": "SimLineMid"},
        "controller": {"default": "Hidden", "transition": 0.06, "triggers": True, "states": A.build_description(career)},
    }
    with open(os.path.join(out, BUNDLE + "_build.json"), "w", encoding="utf-8") as f:
        json.dump(build, f, ensure_ascii=False, indent=1)
    print("ARMS done fbx=%s takes=%s meshes=%s" % (fbx, takes, [(m["name"], len(m["verts"]), len(m["faces"])) for m in meshes]))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
