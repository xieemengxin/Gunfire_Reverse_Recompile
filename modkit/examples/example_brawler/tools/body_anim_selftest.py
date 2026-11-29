"""第三人称身体"外部动作覆盖"的离线自测（不经 Unity）。需要本地游戏资源包索引（模板 110）与 Blender。

  python3 body_anim_selftest.py [--spec <身体规格目录>] [--work <工作目录>] [--blender <Blender>]

1. `herobody start`：起始素材（Blender 起始场景 body_start.blend、参考 .anim、键表）；
2. 在起始场景里（Blender 无界面）造"动画师的作品"并用起始场景自带的导出（blender_body.export_fbx）导出 FBX：
     pistol_stand  = 参考动作 ref_pistol_stand 原样复制（验证整条链：起始场景 -> FBX -> 烘焙 -> .anim 与转换的 clip 一致）
     idle          = ref_pistol_stand 的复制，右上臂多抬 25°（看得出的改动，三个展示预制体共用这个键）
3. `herobody clips --anim <FBX> --anim-dir <目录>`，目录里放 show.show_win.anim（参考 .anim 原样，只覆盖结算预制体）：
     a. pistol_stand 覆盖与转换的 clip 逐帧一致（局部旋转 / 位置 < 2e-4）；
     b. 没覆盖的 clip 与不带覆盖时语义一致（< 1e-4；站位修正由覆盖后的站位参考重算，只有浮点级差别）；
     c. idle 覆盖到 body / show_home / selecthome 三个角色，且与转换的不同；show_win 只覆盖 show；
     d. 同一个键同时出现在 FBX 与目录里要报错；不认识的 Action 名要报错。
全部通过退出码 0。打包与预览：build_body.sh --basic --anim <FBX> --anim-dir <目录>。
"""
import json
import math
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
RAISE_DEG = 25.0


# ---------------------------------------------------------------- Blender 一侧
def blender_make(kit, out_fbx, bad_fbx):
    import importlib.util

    import bpy
    from mathutils import Matrix, Quaternion

    spec = importlib.util.spec_from_file_location("blender_body", os.path.join(kit, "blender_body.py"))
    bb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bb)
    arm = bpy.data.objects[bb.RIG_NAME]
    scene = bpy.context.scene
    ref = bpy.data.actions["ref_pistol_stand"]

    def assign(act):
        ad = arm.animation_data or arm.animation_data_create()
        ad.action = act
        slots = getattr(act, "slots", None)
        if slots and hasattr(ad, "action_slot") and ad.action_slot is None:
            ad.action_slot = slots[0]

    f0, f1 = (int(round(x)) for x in ref.frame_range)
    assign(ref)
    basis = {}
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        basis[f] = {pb.name: pb.matrix_basis.copy() for pb in arm.pose.bones}
    lift = Quaternion((1, 0, 0), math.radians(RAISE_DEG)).to_matrix().to_4x4()

    def make(name, mod):
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        assign(act)
        for f, B in basis.items():
            for pb in arm.pose.bones:
                pb.matrix_basis = mod(pb.name, B[pb.name])
                pb.keyframe_insert("location", frame=f, group=pb.name)
                pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
                pb.keyframe_insert("scale", frame=f, group=pb.name)
        arm.animation_data.action = None
        return act

    make("pistol_stand", lambda n, M: M)
    make("idle", lambda n, M: (M @ lift) if n == "Bip001 R UpperArm" else M)
    print("SELFTEST takes=%s" % bb.export_fbx(out_fbx, arm))
    make("not_a_key", lambda n, M: M)
    print("SELFTEST bad takes=%s" % bb.export_fbx(bad_fbx, arm))


# ---------------------------------------------------------------- 外侧
def run(cmd, env=None, expect_ok=True):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, env=env)
    if expect_ok and p.returncode != 0:
        print(p.stdout[-3000:])
        raise SystemExit("命令失败: %s" % " ".join(cmd[:6]))
    return p.returncode, p.stdout


def max_diff(a, b, n=25, fps=None, only=None, skip=None):
    """两个 clip 的语义差：同名曲线在 n 个均匀时刻（或 fps 的每一帧）的采样值最大差（四元数归一化、按半球对齐）；曲线集合或长度不同记为 inf。"""
    from gfassets import animclip
    ka = {(c.path, c.kind): c for c in a.curves}
    kb = {(c.path, c.kind): c for c in b.curves}
    if set(ka) != set(kb) or abs(a.length - b.length) > 1e-4:
        return float("inf")
    worst = 0.0
    ts = ([a.start_time + i / fps for i in range(int(round(a.length * fps)) + 1)] if fps
          else [a.start_time + a.length * i / (n - 1) for i in range(n)])
    for k, ca in ka.items():
        base = k[0].rsplit("/", 1)[-1]
        if (only and base != only) or (skip and base in skip):
            continue
        cb = kb[k]
        for t in ts:
            va, vb = animclip.sample_curve(ca, t), animclip.sample_curve(cb, t)
            if k[1] == "rotation":             # Unity 逐分量插值四元数、用时再归一化：比归一化后的
                na, nb = math.sqrt(sum(x * x for x in va)) or 1.0, math.sqrt(sum(x * x for x in vb)) or 1.0
                va, vb = [x / na for x in va], [x / nb for x in vb]
                if sum(x * y for x, y in zip(va, vb)) < 0:
                    vb = [-x for x in vb]
            worst = max(worst, max(abs(x - y) for x, y in zip(va, vb)))
    return worst


def main(argv):
    spec = argv[argv.index("--spec") + 1] if "--spec" in argv else os.path.join(MODKIT, "dev/build/pugilist_body/basic/spec")
    work = argv[argv.index("--work") + 1] if "--work" in argv else os.path.join(MODKIT, "dev/build/pugilist_body/anim_selftest")
    tpl_cache = os.path.join(MODKIT, "dev/build/pugilist_body/tpl_cache")
    blender = argv[argv.index("--blender") + 1] if "--blender" in argv else os.environ.get("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")
    sys.path.insert(0, os.path.join(MODKIT, "assets"))
    from gfassets import animclip
    env = dict(os.environ, PYTHONPATH=os.path.join(MODKIT, "assets"), BLENDER=blender)
    hb = [sys.executable, "-m", "gfassets.herobody"]
    body = os.path.join(spec, "body.json")
    shutil.rmtree(work, ignore_errors=True)
    kit = os.path.join(work, "kit")
    run(hb + ["start", "--body", body, "-o", kit, "--workdir", tpl_cache, "--blender", blender], env)
    fbx, bad = os.path.join(work, "anim.fbx"), os.path.join(work, "bad.fbx")
    run([blender, "-b", os.path.join(kit, "body_start.blend"), "-P", os.path.abspath(__file__), "--", "make", kit, fbx, bad])
    ovdir = os.path.join(work, "anim_dir")
    os.makedirs(ovdir)
    shutil.copyfile(os.path.join(kit, "anim", "show_win.anim"), os.path.join(ovdir, "show.show_win.anim"))
    plain, out = os.path.join(work, "plain"), os.path.join(work, "out")
    run(hb + ["clips", "--body", body, "-o", plain, "--workdir", tpl_cache], env)
    _, log = run(hb + ["clips", "--body", body, "-o", out, "--workdir", tpl_cache, "--anim", fbx, "--anim-dir", ovdir], env)
    print("\n".join(l for l in log.splitlines() if "覆盖" in l or "BODYBAKE done" in l))
    man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    fails = []
    ov = {(c["role"], c["key"]): c["source"] for c in man["clips"] if c["override"]}
    want = {("teammate", "pistol_stand"): "fbx:pistol_stand", ("body", "idle"): "fbx:idle", ("show_home", "idle"): "fbx:idle",
            ("selecthome", "idle"): "fbx:idle", ("show", "show_win"): "anim:show.show_win.anim"}
    if ov != want:
        fails.append("c: 覆盖的角色 / 键不对：%s" % ov)
    # a. 原样复制的 pistol_stand 与转换的 clip 一致（未做站位修正的版本对比：参考 .anim vs 烘焙结果）
    # 参考动作是按 30 fps 逐帧打进 Blender 的：在帧上比（帧之间是两种插值的差，约 1e-3，不算错）
    a_err = max_diff(animclip.load_anim(os.path.join(plain, "pugilist_teammate_pistol_stand.anim")),
                     animclip.load_anim(os.path.join(out, "pugilist_teammate_pistol_stand.anim")), fps=30.0)
    if a_err > 2e-4:
        fails.append("a: pistol_stand 覆盖与转换的 clip 差 %.2e" % a_err)
    # b. 没覆盖的 clip 语义不变
    b_err, b_where = 0.0, ""
    for c in man["clips"]:
        if c["override"]:
            continue
        d = max_diff(animclip.load_anim(os.path.join(plain, c["file"])), animclip.load_anim(os.path.join(out, c["file"])))
        if d > b_err:
            b_err, b_where = d, c["file"]
    if b_err > 2e-4:
        fails.append("b: 没覆盖的 %s 与不带覆盖时差 %.2e" % (b_where, b_err))
    # c. idle 有改动、show_win 与参考一致
    # idle = 抬了右臂的持枪站立：与持枪站立相比只有右上臂变了（All_Root 是各角色自己的站位修正，不比）
    pa = animclip.load_anim(os.path.join(plain, "pugilist_teammate_pistol_stand.anim"))
    pi = animclip.load_anim(os.path.join(out, "pugilist_body_idle.anim"))
    c_err = max_diff(pa, pi, fps=30.0, only="Bip001 R UpperArm")
    c_rest = max_diff(pa, pi, fps=30.0, skip=("Bip001 R UpperArm", "All_Root"))
    if not (0.05 < c_err < 1.0 and c_rest < 2e-4):
        fails.append("c: idle 覆盖不对（右上臂差 %.3f，其余骨差 %.2e）" % (c_err, c_rest))
    w_err = max_diff(animclip.load_anim(os.path.join(plain, "pugilist_show_show_win.anim")),
                     animclip.load_anim(os.path.join(out, "pugilist_show_show_win.anim")))
    if w_err > 1e-4:
        fails.append("c: show.show_win（参考 .anim 原样）与转换的差 %.2e" % w_err)
    print("a: pistol_stand（FBX 原样复制）与转换的差 %.2e；b: 没覆盖的 clip 最大差 %.2e（%s）；c: idle 右上臂改动 %.3f、其余骨 %.2e，"
          "show_win 差 %.2e" % (a_err, b_err, b_where, c_err, c_rest, w_err))
    # d. 冲突与坏名字
    shutil.copyfile(os.path.join(kit, "anim", "idle.anim"), os.path.join(ovdir, "idle.anim"))
    rc, log = run(hb + ["clips", "--body", body, "-o", os.path.join(work, "x"), "--workdir", tpl_cache, "--anim", fbx,
                        "--anim-dir", ovdir], env, expect_ok=False)
    if rc == 0 or "只能给一份" not in log:
        fails.append("d: 同一个键两份没有报错")
    os.remove(os.path.join(ovdir, "idle.anim"))
    rc, log = run(hb + ["clips", "--body", body, "-o", os.path.join(work, "x"), "--workdir", tpl_cache, "--anim", bad], env,
                  expect_ok=False)
    if rc == 0 or "not_a_key" not in log:
        fails.append("d: 不认识的 Action 名没有报错")
    print("d: 冲突与坏名字都报错" if not any(f.startswith("d") for f in fails) else "d: 失败")
    if fails:
        print("自测失败：")
        for f in fails:
            print("  ! " + f)
        return 1
    print("自测通过（FBX：%s；目录：%s）" % (fbx, ovdir))
    return 0


if __name__ == "__main__":
    if "--" in sys.argv and sys.argv[sys.argv.index("--") + 1:][:1] == ["make"]:
        a = sys.argv[sys.argv.index("--") + 2:]
        blender_make(a[0], a[1], a[2])
    else:
        sys.exit(main(sys.argv[1:]))
