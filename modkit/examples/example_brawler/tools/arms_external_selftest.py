"""外部来源技能手入口（arms_external.py）的离线自测：不经 Unity。

  python3 arms_external_selftest.py [--ref <技能手参考目录>] [--work <工作目录>] [--blender <Blender>]

1. 跑脚本版（arms_blender.py）得到标准 FBX 与真值；
2. 造一份"外部"动作 FBX：同名同关节、但骨骼朝向完全不同（全部竖直、roll 0）的骨架，把脚本版 13 个状态的动作搬上去，
   动作名改成 anim_<状态>（构建描述里用 take 映射），故意缺 UltHover / UltDive / Exit；
3. 三种组合走 arms_external.py：
   a. 外部动作 + 网格来自另一个 FBX（脚本版的 FBX）+ --fill-missing script：13 个状态的逐帧骨骼世界矩阵要与脚本版真值一致（< 1e-4），
      缺的 3 个来自脚本版；
   b. 同样的外部动作、不加 --fill-missing：必须失败，并列出缺的 3 个状态；
   c. 只给网格（动作全用脚本版）：16 个状态都是 script；
   d. 外部动作把右手整段前推 12 cm（骨长被拉长）：输出只转骨骼、骨长取模板，与脚本版真值一致，每个拉长的状态一条警告。
全部通过退出码 0。Unity 构建与 arms_check.py 的包级核对在测试机上跑（build_arms.sh --fbx ...）。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DROP = ("UltHover", "UltDive", "Exit")


# ---------------------------------------------------------------- Blender 一侧：造外部 FBX
STRETCH = 0.12           # 自测 d：外部动作把右手整段往前推 12 cm（骨长被拉长，"手伸得很远"的样子）


def make_foreign(ref, truth_path, out, stretch=False):
    import importlib.util

    import bpy
    from mathutils import Matrix, Vector

    spec = importlib.util.spec_from_file_location("blender_skeleton", os.path.join(ref, "blender_skeleton.py"))
    bs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bs)
    skel = bs.load_json(os.path.join(ref, "skeleton.json"))
    truth = bs.load_json(truth_path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = truth["fps"]
    rig = bs.Rig(skel)
    data = bpy.data.armatures.new("ForeignRig")
    arm = bpy.data.objects.new("ForeignRig", data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb_of = {}
    for n in rig.bones:
        r = n["path"]
        head = (bs.C4 @ rig.u_rest[r]).to_translation()
        eb = data.edit_bones.new(n["name"])
        eb.head, eb.tail, eb.roll = head, head + Vector((0, 0, 0.04)), 0.0     # 与标准骨架完全不同的骨轴
        if rig.parent[r]:
            eb.parent = eb_of[rig.parent[r]]
        eb_of[r] = eb
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.r_rest = {r: data.bones[rig.name_of[r]].matrix_local.copy() for r in rig.name_of}
    rig.ofs = {r: (bs.C4 @ rig.u_rest[r] @ bs.S4).inverted() @ rig.r_rest[r] for r in rig.name_of}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    frame_end = 1
    for st, tc in truth["clips"].items():
        if st in DROP:
            continue
        frames = [(f, {p: Matrix(M) for p, M in W.items()}) for f, W in zip(tc["frames"], tc["world"])]
        if stretch:
            for _, W in frames:
                for p, M in W.items():
                    if "Bip001 R Hand" in p:
                        M[2][3] += STRETCH
        bs.key_action(arm, rig, "anim_" + st, frames)
        frame_end = max(frame_end, frames[-1][0])
    os.makedirs(out, exist_ok=True)
    takes = bs.export_fbx(os.path.join(out, "foreign_anim_stretch.fbx" if stretch else "foreign_anim.fbx"), arm, rig, [], frame_end)
    print("SELFTEST made foreign fbx takes=%d" % len(takes))


# ---------------------------------------------------------------- 外侧：编排与对比
def run(cmd, expect_ok=True):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = [l for l in p.stdout.splitlines() if l.startswith(("ARMS", "SELFTEST", "Error", "Traceback")) or "SystemExit" in l
             or "缺这些状态" in l]
    if expect_ok and (p.returncode != 0 or any(l.startswith(("Error", "Traceback")) for l in lines)):
        print("\n".join(p.stdout.splitlines()[-30:]))
        raise SystemExit("命令失败: %s" % " ".join(cmd[:6]))
    return p.returncode, p.stdout, lines


def max_err(a, b):
    import numpy as np
    mp = mr = 0.0
    for Wa, Wb in zip(a["world"], b["world"]):
        for p, M in Wa.items():
            A, B = np.array(M), np.array(Wb[p])
            mp = max(mp, float(np.abs(A[:3, 3] - B[:3, 3]).max()))
            mr = max(mr, float(np.abs(A[:3, :3] - B[:3, :3]).max()))
    return mp, mr


def main(argv):
    ref = argv[argv.index("--ref") + 1] if "--ref" in argv else os.path.join(MODKIT, "dev/build/pugilist_arms/ref_hand101")
    work = argv[argv.index("--work") + 1] if "--work" in argv else os.path.join(MODKIT, "dev/build/pugilist_arms/selftest")
    blender = argv[argv.index("--blender") + 1] if "--blender" in argv else os.environ.get("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")
    sys.path.insert(0, HERE)
    import arms_build as B
    bl = [blender, "-b", "--factory-startup", "--disable-autoexec", "-P"]
    script = os.path.join(work, "script")
    run(bl + [os.path.join(HERE, "arms_blender.py"), "--", ref, script])
    script_truth = json.load(open(os.path.join(script, "pugilist_arms_truth.json"), encoding="utf-8"))
    inp = os.path.join(work, "input")
    run(bl + [os.path.abspath(__file__), "--", "make", ref, os.path.join(script, "pugilist_arms_truth.json"), inp])
    with open(os.path.join(ref, "skeleton.json"), encoding="utf-8") as f:
        desc = B.make_build(540, json.load(f)["model"])
    for st in desc["controller"]["states"]:
        st["take"] = "anim_" + st["name"]
    B.material_list(desc)[0]["textures"] = {"_MainTex": "pugilist_arms_c.png"}
    desc_path = os.path.join(inp, "foreign_build.json")
    with open(desc_path, "w", encoding="utf-8") as f:
        json.dump(desc, f, ensure_ascii=False, indent=1)
    # 贴图：描述里写的是文件名（相对描述目录）；自测用一张占位图
    from PIL import Image
    Image.new("RGB", (16, 16), (90, 90, 90)).save(os.path.join(inp, "pugilist_arms_c.png"))
    ext = os.path.join(HERE, "arms_external.py")
    fails = []

    # a. 外部动作 + 另一个 FBX 的网格 + 补缺
    out_a = os.path.join(work, "case_a")
    run(bl + [ext, "--", ref, out_a, "--fbx", os.path.join(inp, "foreign_anim.fbx"), "--mesh", os.path.join(script, "pugilist_arms.fbx"),
              "--build", desc_path, "--fill-missing", "script"])
    ta = json.load(open(os.path.join(out_a, "pugilist_arms_truth.json"), encoding="utf-8"))
    ba = json.load(open(os.path.join(out_a, "pugilist_arms_build.json"), encoding="utf-8"))
    src = ta["source"]["states"]
    if sorted(k for k, v in src.items() if v == "script") != sorted(DROP):
        fails.append("a: 补缺的状态不对：%s" % src)
    if ta["source"]["mesh"] != "fbx":
        fails.append("a: 网格来源应为 fbx")
    worst = 0.0
    for st, tc in ta["clips"].items():
        mp, mr = max_err(tc, script_truth["clips"][st])
        worst = max(worst, mp)
        if len(tc["frames"]) != len(script_truth["clips"][st]["frames"]) or mp > 1e-4 or mr > 1e-4:
            fails.append("a: %s 与脚本版真值不一致（帧数 %d/%d，位置 %.2e，旋转 %.2e）" % (
                st, len(tc["frames"]), len(script_truth["clips"][st]["frames"]), mp, mr))
    if any(s["take"] != s["name"] for s in ba["controller"]["states"]):
        fails.append("a: 输出描述的 take 应改回状态名")
    if not os.path.exists(os.path.join(out_a, "pugilist_arms_c.png")):
        fails.append("a: 贴图没拷到输出目录")
    print("a: 13 个外部状态与脚本版真值最大位置误差 %.2e m；补缺 %s" % (worst, sorted(DROP)))

    # b. 不补缺：必须失败并列出缺的状态
    rc, outb, _ = run(bl + [ext, "--", ref, os.path.join(work, "case_b"), "--fbx", os.path.join(inp, "foreign_anim.fbx"),
                            "--mesh", os.path.join(script, "pugilist_arms.fbx"), "--build", desc_path], expect_ok=False)
    msg = next((l for l in outb.splitlines() if "缺这些状态" in l), "")
    if not msg or not all(d in msg for d in DROP):
        fails.append("b: 没有清楚地报出缺的状态（输出：%s）" % msg)
    print("b: %s" % msg.strip())

    # c. 只换网格
    out_c = os.path.join(work, "case_c")
    run(bl + [ext, "--", ref, out_c, "--mesh", os.path.join(script, "pugilist_arms.fbx")])
    tcj = json.load(open(os.path.join(out_c, B.EXT_BUNDLE + "_truth.json"), encoding="utf-8"))   # 没给描述：模板的包名
    if set(tcj["source"]["states"].values()) != {"script"} or tcj["source"]["mesh"] != "fbx":
        fails.append("c: 只给网格时动作应全是脚本版：%s" % tcj["source"])
    print("c: 动作全部 script，网格 fbx")

    # d. 外部动作拉长了骨（右手整段前推）：输出只转骨骼、骨长取模板，与脚本版真值一致，并给出警告
    run(bl + [os.path.abspath(__file__), "--", "make", ref, os.path.join(script, "pugilist_arms_truth.json"), inp, "stretch"])
    out_d = os.path.join(work, "case_d")
    _, outd, _ = run(bl + [ext, "--", ref, out_d, "--fbx", os.path.join(inp, "foreign_anim_stretch.fbx"),
                           "--mesh", os.path.join(script, "pugilist_arms.fbx"), "--build", desc_path, "--fill-missing", "script"])
    td = json.load(open(os.path.join(out_d, "pugilist_arms_truth.json"), encoding="utf-8"))
    worst = 0.0
    for st, tc in td["clips"].items():
        mp, mr = max_err(tc, script_truth["clips"][st])
        worst = max(worst, mp)
        if mp > 1e-4 or mr > 1e-4:
            fails.append("d: %s 去掉拉长后与脚本版真值不一致（位置 %.2e，旋转 %.2e）" % (st, mp, mr))
    warned = [l for l in outd.splitlines() if "只转骨骼" in l]
    if len(warned) != 13:
        fails.append("d: 应对 13 个拉长的外部状态各给一条警告，实际 %d 条" % len(warned))
    print("d: 外部动作前推右手 %.2f m -> 骨长取模板，与脚本版真值最大位置误差 %.2e m，警告 %d 条" % (STRETCH, worst, len(warned)))

    if fails:
        print("自测失败：")
        for f in fails:
            print("  ! " + f)
        return 1
    print("自测通过")
    return 0


if __name__ == "__main__":
    if "--" in sys.argv and sys.argv[sys.argv.index("--") + 1:][:1] == ["make"]:
        a = sys.argv[sys.argv.index("--") + 2:]
        make_foreign(a[0], a[1], a[2], stretch=a[3:4] == ["stretch"])
    else:
        sys.exit(main(sys.argv[1:]))
