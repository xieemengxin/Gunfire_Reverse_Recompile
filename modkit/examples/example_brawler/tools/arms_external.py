"""Blender 脚本：外部来源的技能手（动画师做好的骨骼动画 / 用户的网格）-> 与脚本版同格式的 FBX + 真值 + 构建描述。

用法（无界面；build_arms.sh --fbx / --mesh 会调它）：
  Blender -b --factory-startup --disable-autoexec -P arms_external.py -- <技能手参考目录> <输出目录>
      [--fbx <动作.fbx>] [--mesh <网格.fbx> | --mesh script] [--build <描述.json>] [--fill-missing script] [--career 540]

来源可以混用：
  动作：--fbx 给的 FBX 里每个状态一个动作（take）；没给 --fbx 时全部用脚本版（arms_anim.py）。
        FBX 里缺的状态默认报错并列出；--fill-missing script 用脚本版补上。
  网格：--mesh <FBX>（可以就是动作那个文件）；--mesh script 用脚本版（arms_mesh.py）；不写时用动作 FBX 里的网格。
外部 FBX 的约定（见 modkit/docs/hero_animation.md）：
  骨架是 `gfmod export hand 101` 的 blender_skeleton.py 建的 68 根骨（名字与静止关节位置一致；骨骼朝向不限）；
  每个状态一个动作，名字 = 状态名，或在构建描述的 controller.states[].take 里写映射；60 fps（别的帧率按时间重采样）；
  用 blender_skeleton.export_fbx 导出（自动 0Rest）。
做法：在本脚本里按 skeleton.json 重建一套标准骨架（与脚本版同一套朝向），把外部骨骼每一帧的"相对静止姿态的世界变换"
搬到标准骨架上（W_Unity = C⁻¹·(B_世界·B_静止⁻¹)·C·W_静止，与骨骼朝向无关），网格的顶点组与蒙皮原样接到标准骨架；
导出的 FBX / 真值 / 描述与 arms_blender.py 的产物同格式，Unity 构建、离线核对、联系表都不用改。
输出（<输出目录>/<包名>.*；包名取描述的 bundle，没给描述时 pugilist_ext_arms）：.fbx、.blend、_truth.json（逐帧骨骼世界矩阵 + 每个状态的来源）、
_build.json、描述里的贴图。
"""
import json
import os
import shutil
import sys

import bpy
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import arms_anim as A  # noqa: E402
import arms_blender as AB  # noqa: E402
import arms_build as B  # noqa: E402
import arms_rig as R  # noqa: E402

JOINT_TOL = 2e-3          # 外部骨架的静止关节与 skeleton.json 的允许偏差（米；Unity 侧 GFModHeroHandBuild 也按 2e-3 拒绝）
LENGTH_TOL = 2e-3          # 动作里手臂骨局部位置与模板的允许偏差（米；herocheck.CLIP_LENGTH_TOLERANCE 同值）
SCALE_TOL = 0.02           # 动作里手臂骨缩放的允许偏差（herocheck.SCALE_TOLERANCE 同值）
LOOP_TOL_POS = 1e-3
LOOP_TOL_DEG = 0.5


def log(msg):
    print("ARMS " + msg)


def arg(argv, name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


def import_fbx(path):
    """导入 FBX，返回 (新物体, 新动作)。"""
    before_obj, before_act = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.fbx(filepath=path, use_anim=True, anim_offset=0.0, automatic_bone_orientation=False,
                             ignore_leaf_bones=False, force_connect_children=False, use_custom_props=False,
                             use_image_search=False, axis_forward="-Z", axis_up="Y", global_scale=1.0)
    return [o for o in bpy.data.objects if o not in before_obj], [a for a in bpy.data.actions if a not in before_act]


def take_name(action):
    """FBX 导入的动作名是 "<物体>|<物体>|<take>"（旧版本 "<物体>|<take>"），取最后一段。"""
    return action.name.rsplit("|", 1)[-1]


def find_armature(objs, what):
    arms = [o for o in objs if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise SystemExit("%s 里应正好有一套骨架（armature），实际 %d 套：%s" % (what, len(arms), [o.name for o in arms]))
    return arms[0]


def disconnect(arm):
    """FBX 导入会把"头在父骨尾上"的骨骼连成 use_connect，连上的骨骼的位移通道不起作用。静止姿态不变。"""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for eb in arm.data.edit_bones:
        eb.use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")


def check_external(bs, rig, imp, what):
    """外部骨架：68 根骨齐全、静止关节位置与 skeleton.json 一致（世界空间）。"""
    disconnect(imp)
    names = {b.name for b in imp.data.bones}
    missing = sorted(set(rig.name_of.values()) - names)
    if missing:
        raise SystemExit("%s 的骨架缺骨（%d 根）：%s" % (what, len(missing), ", ".join(missing)))
    worst, where = 0.0, ""
    for r, nm in rig.name_of.items():
        got = imp.matrix_world @ imp.data.bones[nm].head_local
        exp = (bs.C4 @ rig.u_rest[r]).to_translation()
        d = (got - exp).length
        if d > worst:
            worst, where = d, nm
    if worst > JOINT_TOL:
        raise SystemExit("%s 的静止关节与 skeleton.json 不一致：%s 差 %.4f m（允许 %.3f）。骨架要用 blender_skeleton.py 建、不要动静止姿态"
                         % (what, where, worst, JOINT_TOL))
    extra = sorted(names - set(rig.name_of.values()))
    log("%s 骨架核对通过：68 根骨，静止关节最大偏差 %.2e m%s" % (what, worst, "；多余的骨（忽略）%s" % extra if extra else ""))


def assign(ob, act):
    ad = ob.animation_data or ob.animation_data_create()
    ad.action = act
    slots = getattr(act, "slots", None)
    if slots and hasattr(ad, "action_slot") and ad.action_slot is None:
        ad.action_slot = slots[0]


def sample_action(bs, rig, imp, act, fps_out):
    """外部动作 -> [(帧号, {路径: Unity 世界矩阵})]（fps_out 采样，含首尾帧）与长度（秒）。"""
    scene = bpy.context.scene
    fps_in = scene.render.fps / scene.render.fps_base
    f0, f1 = act.frame_range
    length_in = (f1 - f0) / fps_in
    n = max(1, int(round(length_in * fps_out)))
    length = n / fps_out
    assign(imp, act)
    C, Ci = bs.C4, bs.C4.inverted()
    rest = {r: (imp.matrix_world @ imp.data.bones[nm].matrix_local).inverted() for r, nm in rig.name_of.items()}
    frames = []
    for i in range(n + 1):
        fr = f0 + min(i / fps_out, length_in) * fps_in
        scene.frame_set(int(fr), subframe=fr - int(fr))
        W = {}
        for r, nm in rig.name_of.items():
            D = (imp.matrix_world @ imp.pose.bones[nm].matrix) @ rest[r]
            W[r] = Ci @ D @ C @ rig.u_rest[r]
        frames.append((i, W))
    imp.animation_data.action = None
    return frames, length, abs(length - length_in)


def arm_paths(sk):
    """肩（Clavicle）以下的手臂骨。武器动作里它们只转不移、缩放恒为 1（骨长 = 模板骨长），技能手的动作也只能这样。"""
    return [p for p in sk.paths if "Clavicle/" in p]


def keep_template_lengths(sk, frames):
    """外部动作里手臂骨的局部位置换回模板的、缩放去掉（只留旋转）。返回 (新帧, 最大骨长偏差 m, 最大缩放偏差)。

    世界变换搬运（sample_action）会把外部动作里的骨长 / 缩放变化原样带过来：技能手里的手臂被拉长或放大，
    持枪时武器动作又把它们写回模板值，结果是"变身时手伸得很远、拿枪时手变细"。这里在标准骨架上逐帧改成只转骨骼。"""
    import numpy as np
    arms = set(arm_paths(sk))
    worst_p = worst_s = 0.0
    out = []
    for f, W in frames:
        Wn = {p: np.array(W[p], dtype=float) for p in sk.paths}
        L = sk.locals_from_world(Wn)
        for p in arms:
            M = L[p]
            rest = sk.rest_local[p]
            worst_p = max(worst_p, float(np.abs(M[:3, 3] - rest[:3, 3]).max()))
            c = M[:3, :3]
            sc = np.linalg.norm(c, axis=0)
            rs = np.linalg.norm(rest[:3, :3], axis=0)
            worst_s = max(worst_s, float(np.abs(sc - rs).max()))
            R0 = c / sc[None, :]
            if np.linalg.det(R0) * np.linalg.det(rest[:3, :3]) < 0:      # 原版 *Nub 骨的 -1 缩放：行列式取与静止同号
                R0 = -R0
            N = np.eye(4)
            N[:3, :3] = R0 @ np.diag(rs)
            N[:3, 3] = rest[:3, 3]
            L[p] = N
        Wo = sk.world(L)
        out.append((f, {p: AB.mm(Wo[p]) for p in sk.paths}))
    return out, worst_p, worst_s


def rot_deg(a, b):
    q = (a.to_3x3().inverted() @ b.to_3x3()).to_quaternion()
    return abs(q.angle) * 57.29577951308232


def loop_gap(frames, paths):
    W0, W1 = frames[0][1], frames[-1][1]
    dp = max((W0[p].to_translation() - W1[p].to_translation()).length for p in paths)
    dr = max(rot_deg(W0[p], W1[p]) for p in paths)
    return dp, dr


def mesh_objects(objs, desc, what):
    """描述里每个渲染器在 FBX 里的网格物体（renderers[].mesh，缺省同名；导入时被改名成 xxx.001 的也认）。"""
    meshes = {o.name: o for o in objs if o.type == "MESH"}
    out = []
    for r in desc["renderers"]:
        want = r.get("mesh", r["name"])
        ob = meshes.get(want) or next((o for n, o in meshes.items() if n.rsplit(".", 1)[0] == want), None)
        if ob is None:
            raise SystemExit("%s 里没有网格 %s（描述 renderers[].name / mesh；FBX 里的网格：%s）。网格在别的文件就加 --mesh <网格.fbx>，"
                             "用脚本版网格就加 --mesh script" % (what, want, sorted(meshes)))
        out.append((r, ob))
    return out


def adopt_mesh(ob, name, arm, mat):
    """外部网格接到标准骨架上：静止姿态下的世界顶点不变，顶点组（= 骨骼名）原样用。"""
    par = ob.parent
    if par is not None and par.type == "ARMATURE":
        par.data.pose_position = "REST"
        bpy.context.view_layer.update()
    M = ob.matrix_world.copy()
    ob.parent = None
    ob.data = ob.data.copy()
    ob.data.transform(M)
    if M.determinant() < 0:
        ob.data.flip_normals()
    ob.matrix_world = Matrix.Identity(4)
    ob.parent = arm
    for m in list(ob.modifiers):
        if m.type == "ARMATURE":
            ob.modifiers.remove(m)
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    ob.name = name
    ob.data.name = name
    return ob


def used_groups(ob):
    names = {g.index: g.name for g in ob.vertex_groups}
    used = set()
    for v in ob.data.vertices:
        for g in v.groups:
            if g.weight > 0 and g.group in names:
                used.add(names[g.group])
    return used


def main(argv):
    ref, out = argv[0], argv[1]
    anim_fbx = arg(argv, "--fbx")
    mesh_src = arg(argv, "--mesh")
    desc_path = arg(argv, "--build")
    fill = arg(argv, "--fill-missing")
    career = int(arg(argv, "--career", 540))
    if fill not in (None, "script"):
        raise SystemExit("--fill-missing 只支持 script")
    if anim_fbx is None and mesh_src in (None, "script"):
        raise SystemExit("动作和网格都是脚本版：用 arms_blender.py（build_arms.sh 不带 --fbx / --mesh）")
    if mesh_src is None:
        mesh_src = anim_fbx
    os.makedirs(out, exist_ok=True)
    bs = AB.load_module(os.path.join(ref, "blender_skeleton.py"), "blender_skeleton")
    skel = bs.load_json(os.path.join(ref, "skeleton.json"))
    poses = bs.load_json(os.path.join(ref, "poses.json"))
    sk = R.Skeleton(skel, poses)

    desc_dir = os.path.dirname(os.path.abspath(desc_path)) if desc_path else None
    if desc_path:
        with open(desc_path, encoding="utf-8") as f:
            desc = json.load(f)
        log("构建描述：%s" % desc_path)
    else:
        desc = B.make_build(career, skel["model"], bundle=B.EXT_BUNDLE)
        log("构建描述：模板（arms_build.make_build，包名 %s）" % B.EXT_BUNDLE)
    script_states = {s["name"]: s for s in A.STATES}
    want_states = [s["name"] for s in desc["controller"]["states"]]
    unknown = [n for n in want_states if n not in script_states]
    if unknown and fill:
        log("warn: 这些状态没有脚本版，缺了也补不上：%s" % unknown)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = A.FPS
    arm, rig = bs.build_armature(skel, "ArmRig")
    probs = bs.check_joints(arm, rig)
    if probs:
        raise SystemExit("骨架与 skeleton.json 不一致: %s" % probs)

    # ---------------- 动作
    frames_of, source, lengths = {}, {}, {}
    imported = []
    if anim_fbx:
        objs, acts = import_fbx(anim_fbx)
        imported += objs
        imp = find_armature(objs, "动作 FBX")
        check_external(bs, rig, imp, "动作 FBX")
        by_take = {}
        for a in acts:
            if a.name.endswith("0Rest") and take_name(a) == bs.REST_ACTION:
                continue
            by_take.setdefault(take_name(a), a)
        fps_in = scene.render.fps / scene.render.fps_base
        if abs(fps_in - A.FPS) > 1e-6:
            log("warn: 动作 FBX 是 %.3f fps，按时间重采样到 %d fps" % (fps_in, A.FPS))
        used = set()
        for st in desc["controller"]["states"]:
            take = st.get("take") or st["name"]
            act = by_take.get(take)
            if act is None:
                continue
            fr, length, drift = sample_action(bs, rig, imp, act, A.FPS)
            fr, dp, ds = keep_template_lengths(sk, fr)
            if dp > LENGTH_TOL or ds > SCALE_TOL:
                log("warn: %s 的动作改了手臂骨的骨长 %.3f m / 缩放 %.3f，已改成只转骨骼、骨长与缩放取模板（持枪时武器动作也是模板值；"
                    "不改的话变身时手伸得远、拿枪时手变细）" % (st["name"], dp, ds))
            if drift > 1e-4:
                log("warn: %s 的长度 %.4f s 不是 1/%d 秒的整数倍，按 %.4f s 采样" % (st["name"], length + drift, A.FPS, length))
            frames_of[st["name"]], source[st["name"]], lengths[st["name"]] = fr, "fbx", length
            used.add(take)
            log("state %-12s <- take %-14s frames=%d length=%.4f" % (st["name"], take, len(fr), length))
        extra = sorted(set(by_take) - used)
        if extra:
            log("warn: FBX 里这些动作没有对应的状态（忽略）：%s" % extra)
        scene.render.fps, scene.render.fps_base = A.FPS, 1.0
    missing = [n for n in want_states if n not in frames_of]
    if missing and anim_fbx and not fill:
        raise SystemExit("动作 FBX 缺这些状态（%d 个）：%s。补做这些动作，或在描述里用 take 映射到已有的动作，"
                         "或加 --fill-missing script 用脚本版补" % (len(missing), ", ".join(missing)))
    poser = R.Poser(sk, "ready")
    for n in missing:
        st = script_states.get(n)
        if st is None:
            raise SystemExit("状态 %s 既不在 FBX 里，也没有脚本版" % n)
        fr = A.evaluate(sk, st, poser)
        frames_of[n] = [(f, {p: AB.mm(Wm[p]) for p in sk.paths}) for f, Wm, _ in fr]
        source[n], lengths[n] = "script", st["length"]
        log("state %-12s <- 脚本版（arms_anim）frames=%d" % (n, len(fr)))

    # 循环状态首末帧
    hand_paths = [p for p in sk.paths if p.rsplit("/", 1)[-1] in ("Bip001 R Hand", "Bip001 L Hand")]
    for st in desc["controller"]["states"]:
        if st.get("loop") and source[st["name"]] == "fbx" and len(frames_of[st["name"]]) > 1:
            dp, dr = loop_gap(frames_of[st["name"]], hand_paths)
            if dp > LOOP_TOL_POS or dr > LOOP_TOL_DEG:
                log("warn: 循环状态 %s 首末帧不一致：手 %.4f m / %.2f°（循环接缝会跳，核对会报错）" % (st["name"], dp, dr))

    # ---------------- 网格
    mat = bpy.data.materials.new(B.material_list(desc)[0]["name"])
    objs_out = []
    if mesh_src == "script":
        meshes = AB.M.build_meshes(sk, career)
        objs_out = [AB.make_mesh_object(bs, m, arm, mat) for m in meshes]
        mesh_kind = "script"
        log("网格 <- 脚本版（arms_mesh）：%s" % [m["name"] for m in meshes])
    else:
        if mesh_src == anim_fbx:
            objs = imported
        else:
            for o in imported:
                if o.type == "MESH":
                    bpy.data.objects.remove(o, do_unlink=True)
            imported = [o for o in imported if o.name in bpy.data.objects]
            objs, _ = import_fbx(mesh_src)
            imported += objs
            mimp = find_armature(objs, "网格 FBX")
            check_external(bs, rig, mimp, "网格 FBX")
        skel_r = skel["renderers"]
        for r, ob in mesh_objects(objs, desc, "网格 FBX"):
            allowed = {p.rsplit("/", 1)[-1] for p in skel_r[r["bones_like"]]["bones"]}
            bad = sorted(used_groups(ob) - allowed)
            if bad:
                raise SystemExit("网格 %s 蒙在 %s 的骨骼名单之外的骨上：%s（只能用这 %d 根：%s）"
                                 % (r["name"], r["bones_like"], bad, len(allowed), sorted(allowed)))
            objs_out.append(adopt_mesh(ob, r["name"], arm, mat))
            r.pop("mesh", None)
            log("网格 %-22s <- %s：%d 顶点 %d 面，骨 %d 根" % (r["name"], os.path.basename(mesh_src), len(ob.data.vertices),
                                                         len(ob.data.polygons), len(used_groups(ob))))
        mesh_kind = "fbx"

    # 外部骨架与它的动作不能留到导出：bake_anim_use_all_actions 会把它们当成标准骨架的 take
    for o in imported:
        if o.name in bpy.data.objects and o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)

    # ---------------- 标准骨架上打帧 + 真值
    truth = {"fps": A.FPS, "career": career, "clips": {}, "source": {"mesh": mesh_kind, "states": source},
             "gauntlet": next((r["name"] for r in desc["renderers"] if not r.get("enabled", True)), None)}
    frame_end = 1
    for st in desc["controller"]["states"]:
        n = st["name"]
        fr = frames_of[n]
        bs.key_action(arm, rig, n, fr)
        frame_end = max(frame_end, fr[-1][0])
        st["take"] = n
        if source[n] == "fbx":
            st["length"] = round(lengths[n], 6)
        truth["clips"][n] = {"length": st["length"], "loop": bool(st.get("loop")), "frames": [f for f, _ in fr],
                             "renderers": st.get("renderers", {}),
                             "world": [{p: [[round(float(x), 6) for x in row] for row in W[p]] for p in sk.paths} for _, W in fr]}
    fbx = os.path.join(out, desc.get("bundle", B.BUNDLE) + ".fbx")
    takes = bs.export_fbx(fbx, arm, rig, objs_out, frame_end)
    name = desc.get("bundle", B.BUNDLE)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, name + ".blend"))
    with open(os.path.join(out, name + "_truth.json"), "w", encoding="utf-8") as f:
        json.dump(truth, f)

    # 贴图：描述里的路径相对描述文件（或绝对）；拷到输出目录，描述里只留文件名
    used_tex = set()
    for md in B.material_list(desc):
        tex = md.get("textures", {})
        for slot, path in list(tex.items()):
            src = path if os.path.isabs(path) else os.path.join(desc_dir or out, path)
            if not os.path.exists(src):
                if os.path.basename(path) in (B.TEXTURE, B.EMISSION):
                    if mesh_kind != "script":
                        log("warn: 网格来自 FBX，贴图仍是脚本版的 %s（UV 对不上）；用 --build 描述的 materials[].textures 换成自己的贴图"
                            % os.path.basename(path))
                    tex[slot] = os.path.basename(path)
                    used_tex.add(tex[slot])
                    continue       # 脚本版贴图由 build_arms.sh 第 1 步生成在输出目录
                raise SystemExit("贴图 %s（%s）不存在" % (path, slot))
            dst = os.path.join(out, os.path.basename(path))
            if os.path.abspath(src) != os.path.abspath(dst):
                shutil.copyfile(src, dst)
            tex[slot] = os.path.basename(path)
            used_tex.add(tex[slot])
    for f in desc.get("shader_sources", []):           # mod 自带 shader 的源文件：相对描述目录，没有就到 tools/shaders/ 找
        src = f if os.path.isabs(f) else os.path.join(desc_dir or out, f)
        if not os.path.exists(src):
            src = os.path.join(B.SHADER_DIR, os.path.basename(f))
        if not os.path.exists(src):
            raise SystemExit("shader 源文件 %s 不存在" % f)
        shutil.copyfile(src, os.path.join(out, os.path.basename(f)))
    desc["shader_sources"] = [os.path.basename(f) for f in desc.get("shader_sources", [])]
    tex = {t: t for t in used_tex}
    desc["fbx"] = name + ".fbx"
    desc["source"] = {"anim": "fbx" if anim_fbx else "script", "mesh": mesh_kind,
                      "states": {k: v for k, v in source.items()}, "fbx": os.path.basename(anim_fbx) if anim_fbx else None,
                      "mesh_file": None if mesh_kind == "script" else os.path.basename(mesh_src)}
    with open(os.path.join(out, name + "_build.json"), "w", encoding="utf-8") as f:
        json.dump(desc, f, ensure_ascii=False, indent=1)
    counts = {"fbx": sum(1 for v in source.values() if v == "fbx"), "script": sum(1 for v in source.values() if v == "script")}
    log("done fbx=%s takes=%d 状态来源 %s 网格 %s textures=%s" % (fbx, len(takes), counts, mesh_kind, sorted(set(tex.values()))))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
