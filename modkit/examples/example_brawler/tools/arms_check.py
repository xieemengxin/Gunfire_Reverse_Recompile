"""拳师技能手资源包的离线核对（构建后跑；不需要 Unity / 游戏）。

  python3 arms_check.py <pugilist_arms.bundle> <pugilist_arms_truth.json> [--model-dir <模型目录>]

1. gfassets.herocheck：model.json（模型目录里有就用它，没有就按真值里的状态拼一个只含 hand 的）逐项核对；
2. 端到端：包里的 clip 在包里的预制体上做 FK，对照 Blender 侧的真值（每个状态每帧、68 根骨的世界矩阵）；
3. 动作抽查：Punch 拳套在相机前方（z>0.4）且向前推进、Uppercut 拳有自下而上的单调上升段、SlamLand 拳自上而下、
   各状态的渲染开关、可见状态里网格不穿到近裁面（不在相机后面露出来）、相邻帧没有翻转跳变。
全部通过返回 0，否则打印问题并返回 1。
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(MODKIT, "assets"))
import arms_render as RD  # noqa: E402
import handbundle as HB  # noqa: E402
from gfassets import herocheck  # noqa: E402

PREFAB = "pugilist_hand"
CAREER = 540
GAUNTLET = "pugilist_gauntlet_R"
TOL_POS = 2e-3
TOL_ROT = 5e-3
JUMP_DEG = 45.0          # 1/60 秒内手的朝向转过这么多就当作翻转（砸地最快一帧约 33°）


def rot_angle(a, b):
    R = a[:3, :3].T @ b[:3, :3]
    return math.degrees(math.acos(min(1.0, max(-1.0, (np.trace(R) - 1) / 2))))


def main(argv):
    bundle, truth_path = argv[0], argv[1]
    model_dir = argv[argv.index("--model-dir") + 1] if "--model-dir" in argv else os.path.dirname(bundle)
    truth = json.load(open(truth_path, encoding="utf-8"))
    states = list(truth["clips"])
    errs = []
    notes = []

    # 1. herocheck
    mj = os.path.join(model_dir, "model.json")
    if os.path.exists(mj):
        doc = json.load(open(mj, encoding="utf-8"))
        notes.append("herocheck: 用 %s" % mj)
    else:
        doc = {"format": 1, "kind": "hero", "bundles": [{"file": os.path.basename(bundle), "prefabs": {"hand": PREFAB}}],
               "hand": {"states": states, "default": "Hidden", "form_idle": "FormIdle"}}
        notes.append("herocheck: 模型目录没有 model.json，只核对 hand")
    he = herocheck.check_hero_model(model_dir, doc, CAREER)
    errs += ["herocheck: " + e for e in he]

    hb = HB.HandBundle(bundle, PREFAB)
    by_state = dict(hb.state_clips())
    hand_r = next(n["path"] for n in hb.nodes if n["name"] == "Bip001 R Hand")
    hand_l = next(n["path"] for n in hb.nodes if n["name"] == "Bip001 L Hand")

    # 2. 端到端对真值
    worst = (0.0, 0.0, "")
    for st, tc in truth["clips"].items():
        clip = by_state.get(st)
        if clip is None:
            errs.append("包里没有状态 %s" % st)
            continue
        if abs(clip.length - tc["length"]) > 1e-3:
            errs.append("%s: clip 长度 %.4f 与设计 %.4f 不符" % (st, clip.length, tc["length"]))
        mp = mr = 0.0
        for f, Wt in zip(tc["frames"], tc["world"]):
            W, _ = hb.pose(clip, min(f / truth["fps"], clip.length))
            for p, M in Wt.items():
                A, B = np.array(M), W[p]
                mp = max(mp, float(np.abs(A[:3, 3] - B[:3, 3]).max()))
                mr = max(mr, float(np.abs(A[:3, :3] - B[:3, :3]).max()))
        if mp > worst[0]:
            worst = (mp, mr, st)
        if mp > TOL_POS or mr > TOL_ROT:
            errs.append("%s: 包里的 clip 与真值相差 位置 %.4f m / 旋转矩阵元素 %.4f" % (st, mp, mr))
        notes.append("端到端 %-12s 位置最大误差 %.2e m，旋转矩阵元素最大误差 %.2e" % (st, mp, mr))

    def track(st, node, t0=None, t1=None, step=1 / 60.0):
        clip = by_state[st]
        t0 = 0.0 if t0 is None else t0
        t1 = clip.length if t1 is None else t1
        ts = list(np.arange(t0, t1 + 1e-9, step))
        return ts, [hb.pose(clip, t)[0][node][:3, 3] for t in ts]

    # 3. 动作抽查
    gaunt = next(s for s in hb.smrs if s["name"] == GAUNTLET)
    ts, pr = track("Punch", hand_r)
    peak = max(range(len(ts)), key=lambda i: pr[i][2])
    W, en = hb.pose(by_state["Punch"], ts[peak])
    gv = hb.skin(gaunt, W)
    main_bone = np.array([gaunt["bones"][i].rsplit("/", 1)[-1] for i in gaunt["bi"][np.arange(len(gv)), gaunt["bw"].argmax(1)]])
    fist = gv[main_bone == "Bip001 R Hand"]
    notes.append("Punch: 右手 z %.3f -> 峰值 %.3f（t=%.3f），峰值时拳套的拳（蒙在 R Hand 上的顶点）z %.3f..%.3f，整块拳套 z 最小 %.3f（上臂袖子）"
                 % (pr[0][2], pr[peak][2], ts[peak], fist[:, 2].min(), fist[:, 2].max(), gv[:, 2].min()))
    if not (pr[peak][2] > 0.4 and len(fist) and fist[:, 2].min() > 0.4 and en.get(gaunt["path"], False)):
        errs.append("Punch: 出拳峰值时拳套的拳不在相机前方 z>0.4 或没显示")
    if not pr[peak][2] > pr[0][2] + 0.3:
        errs.append("Punch: 拳没有向前（z 增大）推出")
    ts, ur = track("Uppercut", hand_r, 0.12, 0.24)
    ys = [p[1] for p in ur]
    mono = all(b >= a - 1e-5 for a, b in zip(ys, ys[1:]))
    notes.append("Uppercut: 0.12..0.24 s 右手 y %.3f -> %.3f，单调上升=%s" % (ys[0], ys[-1], mono))
    if not (mono and ys[-1] - ys[0] > 0.3):
        errs.append("Uppercut: 0.12..0.24 s 右手 y 不是单调上升 0.3 m 以上")
    for side, node in (("右", hand_r), ("左", hand_l)):
        ts, sr = track("SlamLand", node, 0.0, 0.09)
        ys = [p[1] for p in sr]
        down = all(b <= a + 1e-5 for a, b in zip(ys, ys[1:]))
        notes.append("SlamLand: 0..0.09 s %s手 y %.3f -> %.3f，单调下降=%s" % (side, ys[0], ys[-1], down))
        if not (down and ys[0] - ys[-1] > 0.3):
            errs.append("SlamLand: %s拳不是自上而下砸" % side)
    for st, tc in truth["clips"].items():
        clip = by_state.get(st)
        if clip is None:
            continue
        _, en = hb.pose(clip, 0.0)
        want = tc["renderers"]
        got = {k.rsplit("/", 1)[-1]: int(v) for k, v in en.items()}
        if got != want:
            errs.append("%s: 渲染开关 %s，应为 %s" % (st, got, want))
        # 近裁面 / 相机后方、相邻帧跳变
        cuts = 0
        jump = 0.0
        prevW = None
        n = max(2, int(round(clip.length * 60)) + 1)
        for i in range(n):
            t = min(i / 60.0, clip.length)
            W, en = hb.pose(clip, t)
            if prevW is not None:
                for p in (hand_r, hand_l):
                    jump = max(jump, rot_angle(prevW[p], W[p]))
            prevW = W
            if st == "Hidden" or i % 3:
                continue
            fr = RD.Frame(160, 90)
            for smr in hb.smrs:
                if en.get(smr["path"], smr["enabled"]):
                    fr.draw(hb.skin(smr, W)[smr["tris"]])
            cuts += fr.nearcut
        if cuts:
            errs.append("%s: 有 %d 个三角形穿过近裁面被看见（手臂到了相机跟前 / 后面）" % (st, cuts))
        if jump > JUMP_DEG:
            errs.append("%s: 手的朝向在相邻两帧（1/60 s）间转了 %.1f°（疑似翻转）" % (st, jump))
        notes.append("%-12s 近裁面切面 %d，手朝向相邻帧最大转角 %.1f°" % (st, cuts, jump))

    for n in notes:
        print("  " + n)
    print("端到端最大误差：位置 %.2e m（%s）" % (worst[0], worst[2]))
    if errs:
        print("核对失败：")
        for e in errs:
            print("  ! " + e)
        return 1
    print("核对通过")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
