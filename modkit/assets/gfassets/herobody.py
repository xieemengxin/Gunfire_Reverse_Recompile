"""第三人称英雄身体：从原版模板英雄（默认 110 千岁）取骨架、预制体布局与动画 clip，把 clip 转成"只搬旋转"的版本。

背景（modkit/dev/build/research_shell/body/NOTES.md）：
  - 原版第三人称预制体的骨架是 3ds Max Biped（`All_Root`(绕 Z -90°) / `Bip001` / ...），骨轴是局部 -X；
  - 原版 clip 给每根骨都打了常量位置曲线（= 该英雄自己的骨长，Q 版比例），真正在动的位置只有 `Bip001`（重心起伏）、
    `Bip001 Prop1/Prop2`（武器握持偏移）和 `All_Root`（展示用 clip 拿它摆放角色）；
  - 所以给"人类比例"的新骨架用原版动作的办法是：新骨架每根骨的局部旋转（绑定姿势）照抄模板，骨长用自己的；
    clip 只保留旋转曲线，`Bip001` 的位置按骨盆高度比 k 缩放，`Prop1/Prop2` 与 `All_Root` 的位置原样保留，其余位置、全部缩放丢掉。
  - 模板必须是非马腿（没有 HorseLink）的英雄：102、110、111、114、117、118、121；默认 110（本体自带，绑定姿势 = 预制体默认姿势）。

纯 Python（不依赖 numpy）；读游戏资源包用 gfassets 的索引与缓存（先跑 `gfassets.py index`）。
四元数一律 [x, y, z, w]，Unity 左手系，世界 = 父 × 局部。

命令行（作者机器上，读本地游戏资源包）：
  python3 -m gfassets.herobody template [--model 110] -o template.json
      模板骨架（All_Root 及以下的 Bip001* 节点，局部变换 = 绑定姿势）、骨盆高度、5 种第三人称预制体的布局、可用 clip。
  python3 -m gfassets.herobody clips --body body.json -o <目录> [--model 110] [--prefix pugilist] [--keys a,b,...]
      按 body.json（骨架与骨盆高度）把模板 clip 转好写成 <目录>/<前缀>_<键>.anim，并写 <目录>/manifest.json。
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import posixpath
import sys
import tempfile
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import animclip, export_core, paths
from .index import Index

TEMPLATE_DEFAULT = "110"
HORSE_LEG = "HorseLink"

# 第三人称的 5 种预制体（modeldata 的字段）：角色 -> 模板预制体名
ROLE_PREFABS = {
    "teammate": "{m}_Teammate",      # TeamModelFile：队友 / 本地隐藏的 TPSModel
    "body": "{m}_Body",              # ModelFile：组队大厅 / 赛季页
    "show": "{m}_Show",              # GalleryModelFile：结算（根下第 0 个子节点上的 Animator 收 Win/Lose）
    "show_home": "{m}_Show_Home",    # "{HandModelFile}_Show_Home"：主界面
    "selecthome": "{m}_Selecthome",  # "{HandModelFile}_Selecthome"：选人
}

# 逻辑 clip 键 -> 模板 clip 名（{m} = 模板号）。名字取自 110 的 controller（ctrl_dump.py data1799）：
#   110_teammate 第 0 层 GunPose（Pistol / AR / SwordMove 的 2D 混合树：Run_F/R/B/L + Stand）、
#   第 12 层 All Override_Die（down -> dying -> crawl / ReliveHelp，以及救人 helpstart/loop/end）；
#   110_warend 的 win / fail / fail_stand；110（_Body）的 110_Show_Stand 状态播的是 110_Show_02。
CLIP_KEYS: Dict[str, str] = {
    "pistol_stand": "{m}_Pistol_Stand", "pistol_run_f": "{m}_Pistol_Run_F", "pistol_run_r": "{m}_Pistol_Run_R",
    "pistol_run_b": "{m}_Pistol_Run_B", "pistol_run_l": "{m}_Pistol_Run_L",
    "ar_stand": "{m}_AR_Stand", "ar_run_f": "{m}_AR_Run_F", "ar_run_r": "{m}_AR_Run_R",
    "ar_run_b": "{m}_AR_Run_B", "ar_run_l": "{m}_AR_Run_L",
    "melee_stand": "{m}_Melee_Stand", "melee_run_f": "{m}_Melee_Remove_F", "melee_run_r": "{m}_Melee_Remove_R",
    "melee_run_b": "{m}_Melee_Remove_B", "melee_run_l": "{m}_Melee_Remove_L",
    "down": "{m}_Down", "dying": "{m}_Dying", "rise": "{m}_Rise",
    "crawl_f": "{m}_Crawl_F", "crawl_b": "{m}_Crawl_B", "crawl_r": "{m}_Crawl_R", "crawl_l": "{m}_Crawl_L",
    "help_start": "{m}_Help_Start", "help_loop": "{m}_Help_Loop", "help_end": "{m}_Help _End",
    "show_win": "{m}_Show_Stand", "show_lose": "{m}_Show_Fail", "show_lose_loop": "{m}_Show_Fail_Stand",
    "idle": "{m}_Show_02",
}

KEEP_POSITION_NAMES = ("Bip001 Prop1", "Bip001 Prop2")   # 武器握持偏移：位置曲线原样保留
ROOT_NAME = "All_Root"
HIP_NAME = "Bip001"

# 游戏 TagManager 的自定义 tag 序号（20000 + 列表下标，见 ProjectSettings/TagManager.asset）
TAG_NAMES = {0: "Untagged", 20022: "Third person", 20075: "Untagged"}


# ---------------------------------------------------------------- 四元数 / 变换（Unity 约定）
def qmul(a: Sequence[float], b: Sequence[float]) -> List[float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def qnorm(q: Sequence[float]) -> List[float]:
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return [v / n for v in q]


def qinv(q: Sequence[float]) -> List[float]:
    x, y, z, w = qnorm(q)
    return [-x, -y, -z, w]


def qrot(q: Sequence[float], v: Sequence[float]) -> List[float]:
    x, y, z, w = qnorm(q)
    vx, vy, vz = v
    # v' = q v q*，展开式
    tx = 2 * (y * vz - z * vy)
    ty = 2 * (z * vx - x * vz)
    tz = 2 * (x * vy - y * vx)
    return [vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx)]


def qaxis(axis: Sequence[float], deg: float) -> List[float]:
    n = math.sqrt(sum(a * a for a in axis)) or 1.0
    s = math.sin(math.radians(deg) / 2)
    return [axis[0] / n * s, axis[1] / n * s, axis[2] / n * s, math.cos(math.radians(deg) / 2)]


def world_transforms(bones: Sequence[dict]) -> List[Tuple[List[float], List[float]]]:
    """bones: [{parent: 下标或 None, pos, rot}]（父在子前）-> 每根骨在模型空间（Animator 节点局部）的 (位置, 旋转)。忽略缩放。"""
    out: List[Tuple[List[float], List[float]]] = []
    for b in bones:
        p = b.get("parent")
        if p is None or p < 0:
            out.append((list(b["pos"]), qnorm(b["rot"])))
        else:
            pp, pr = out[p]
            wp = qrot(pr, b["pos"])
            out.append(([pp[0] + wp[0], pp[1] + wp[1], pp[2] + wp[2]], qnorm(qmul(pr, b["rot"]))))
    return out


# ---------------------------------------------------------------- 读模板
class _Ex(export_core.Exporter):
    LOCATORS = False

    def prefab_dirs(self):
        return []

    def export_glbs(self):
        return {}, {}, {}


class Template:
    """一个原版英雄的第三人称预制体（5 种）、它们 controller 用到的全部 clip（路径已反查）。"""

    def __init__(self, model: str, trees: Dict[str, dict], clips: Dict[str, animclip.Clip], controllers: Dict[str, dict]):
        self.model = str(model)
        self.trees = trees            # 角色 -> 预制体层级（hierarchy 结构）
        self.clips = clips            # clip 名 -> Clip
        self.controllers = controllers

    # -- 骨架
    def skeleton(self) -> List[dict]:
        """队友预制体里 All_Root 及其下的 Bip001* 节点（先序，父在子前）。路径相对预制体根（= Animator 节点）。"""
        tree = self.trees["teammate"]
        root_path = tree["path"]
        all_root = next((c for c in tree["children"] if c["name"] == ROOT_NAME), None)
        if all_root is None:
            raise ValueError("模板 %s_Teammate 下没有 %s" % (self.model, ROOT_NAME))
        out: List[dict] = []

        def rec(n: dict, parent: Optional[int]):
            if n is not all_root and not n["name"].startswith("Bip001"):
                return
            if HORSE_LEG in n["name"]:
                raise ValueError("模板 %s 是马腿骨架（%s），只搬旋转搬不到人腿上；换一个非马腿模板" % (self.model, n["name"]))
            L = n["local"]
            i = len(out)
            out.append({"name": n["name"], "path": n["path"][len(root_path) + 1:], "parent": parent,
                        "pos": [float(v) for v in L["position"]], "rot": [float(v) for v in L["rotation"]],
                        "scale": [float(v) for v in L["scale"]]})
            for c in n["children"]:
                rec(c, i)
        rec(all_root, None)
        return out

    def pelvis_height(self) -> float:
        sk = self.skeleton()
        w = world_transforms(sk)
        i = next(i for i, b in enumerate(sk) if b["name"] == HIP_NAME)
        return float(w[i][0][1])

    # -- 布局
    def layout(self) -> List[dict]:
        """5 种预制体各自的根 / Animator 节点变换、层、tag（取自模板；缩放一律 1：新身体自己是真人尺寸）。"""
        out = []
        for role, tree in self.trees.items():
            anim_child = None
            if not _has(tree, "Animator"):
                c0 = tree["children"][0] if tree["children"] else None
                if c0 is None or not _has(c0, "Animator"):
                    raise ValueError("%s：根和第 0 个子节点都没有 Animator" % tree["name"])
                anim_child = {"pos": c0["local"]["position"], "rot": c0["local"]["rotation"]}
            L = tree["local"]
            ent = {"role": role, "template": tree["name"], "layer": int(tree["layer"]),
                   "tag": TAG_NAMES.get(int(tree["tag"]), "Untagged"),
                   "pos": [float(v) for v in L["position"]], "rot": [float(v) for v in L["rotation"]],
                   "hasAnimatorChild": anim_child is not None,
                   "childPos": [float(v) for v in (anim_child or {}).get("pos", [0, 0, 0])],
                   "childRot": [float(v) for v in (anim_child or {}).get("rot", [0, 0, 0, 1])]}
            if role == "teammate":
                ent["pos"] = [0.0, 0.0, 0.0]    # 原版 (0,0,-2.145) 是摆放残留；实例化时由代码定位
            out.append(ent)
        order = list(ROLE_PREFABS)
        out.sort(key=lambda e: order.index(e["role"]))
        return out

    def to_json(self) -> dict:
        sk = self.skeleton()
        return {"format": 1, "model": self.model, "pelvis_height": self.pelvis_height(), "skeleton": sk,
                "layout": self.layout(),
                "clips": {k: _clip_brief(self.clips.get(v.format(m=self.model))) for k, v in CLIP_KEYS.items()}}


def _has(node: dict, ctype: str) -> bool:
    return any(c.get("type") == ctype for c in node.get("components", []))


def _clip_brief(c: Optional[animclip.Clip]) -> Optional[dict]:
    if c is None:
        return None
    return {"name": c.name, "length": round(c.length, 4), "loop": bool(int(c.settings.get("m_LoopTime", 0)))}


def load_template(model: str = TEMPLATE_DEFAULT, workdir: Optional[str] = None, index_path: str = paths.INDEX_PATH,
                  cache_dir: str = paths.CACHE_DIR) -> Template:
    """导出模板英雄的 5 种第三人称预制体（与其 controller、clip）。workdir 放导出器的参考输出（默认临时目录）。"""
    model = str(model)
    idx = Index.load(index_path)
    tmp = workdir or tempfile.mkdtemp(prefix="gf_herobody_")
    ex = _Ex(model, tmp, idx, cache_dir)
    os.makedirs(ex.ref, exist_ok=True)
    d = "res/characters/hero/%s" % model
    entries = {posixpath.basename(norm): (norm, raw, b) for norm, raw, b in idx.entries_in_dir(d)}
    trees: Dict[str, dict] = {}
    for role, pat in ROLE_PREFABS.items():
        name = pat.format(m=model)
        e = entries.get(name.lower())
        if e is None:
            raise FileNotFoundError("索引里没有 %s/%s（先跑 gfassets.py index）" % (d, name))
        ex.export_prefab(*e)
        trees[role] = ex.prefab_trees[next(k for k in ex.prefab_trees if k.lower() == name.lower())]
    cands = set()
    for tree in trees.values():
        cands.update(animclip.candidate_paths_from_tree(tree))
    clips: Dict[str, animclip.Clip] = {}
    for k, clip in ex.clip_objs.items():
        animclip.resolve_paths(clip, cands, ex.avatar_tos)
        clips.setdefault(clip.name, clip)
    ctrls = {v.get("name"): v for v in ex.controllers.values() if v}
    return Template(model, trees, clips, ctrls)


# ---------------------------------------------------------------- clip 转换
def convert_clip(clip: animclip.Clip, target_paths: Iterable[str], k: float, name: Optional[str] = None,
                 keep_events: bool = False) -> Tuple[animclip.Clip, dict]:
    """原版 clip -> 新骨架用的 clip（只搬旋转）。

    target_paths：新骨架里存在的节点路径（相对 Animator 节点，如 "All_Root/Bip001/Bip001 Pelvis"）。不在里面的曲线丢掉
    （原版的头发 / 披风 / 道具骨、反查不到的哈希、SMR 节点与 GameObject 开关曲线）。
    k：骨盆高度比（新 / 模板），只乘到 Bip001 的位置上。
    事件默认丢掉：接收函数在原版预制体的其它组件上（MAEvent 等），新预制体没有时 Unity 会报 "no receiver"。
    """
    targets = set(target_paths)
    out = animclip.Clip(name=name or clip.name, legacy=False, sample_rate=clip.sample_rate, wrap_mode=clip.wrap_mode,
                        start_time=clip.start_time, stop_time=clip.stop_time, settings=dict(clip.settings),
                        events=list(clip.events) if keep_events else [])
    rep = {"source": clip.name, "rotation": 0, "position": [], "dropped": {}}

    def drop(why: str):
        rep["dropped"][why] = rep["dropped"].get(why, 0) + 1

    for c in clip.curves:
        if c.path is None:
            drop("路径哈希反查不到")
            continue
        if c.type_id != animclip.TYPE_TRANSFORM:
            drop("非 Transform 曲线")
            continue
        if c.path not in targets:
            drop("新骨架里没有的节点")
            continue
        base = c.path.rsplit("/", 1)[-1]
        if c.kind == "rotation":
            out.curves.append(copy.deepcopy(c))
            rep["rotation"] += 1
        elif c.kind == "position":
            if base == HIP_NAME:
                nc = copy.deepcopy(c)
                for keys in nc.comps:
                    for key in keys:
                        key.value *= k
                        if math.isfinite(key.in_slope):
                            key.in_slope *= k
                        if math.isfinite(key.out_slope):
                            key.out_slope *= k
                out.curves.append(nc)
                rep["position"].append(base + " ×k")
            elif base in KEEP_POSITION_NAMES or c.path == ROOT_NAME:
                out.curves.append(copy.deepcopy(c))
                rep["position"].append(base)
            else:
                drop("位置曲线（骨长）")
        elif c.kind == "scale":
            drop("缩放曲线")
        else:
            drop("欧拉旋转曲线")   # 选用的 110 clip 里没有；有的话这根骨停在绑定姿势，报告里能看到
    return out, rep


def body_paths(body: dict) -> List[str]:
    """body.json 的骨架 -> 节点路径（相对 Animator 节点）。"""
    bones = body["bones"]
    out = []
    for b in bones:
        p = b["parent"]
        out.append(b["name"] if p < 0 else out[p] + "/" + b["name"])
    return out


def write_clips(tpl: Template, body: dict, outdir: str, prefix: str, keys: Optional[Sequence[str]] = None) -> dict:
    """把 keys（默认 CLIP_KEYS 全部）对应的模板 clip 转好写成 .anim；返回清单（也写到 outdir/manifest.json）。"""
    os.makedirs(outdir, exist_ok=True)
    k = float(body["pelvis_height"]) / tpl.pelvis_height()
    targets = body_paths(body)
    man = {"format": 1, "template": tpl.model, "k": k, "clips": [], "missing": []}
    for key in (keys or list(CLIP_KEYS)):
        src_name = CLIP_KEYS[key].format(m=tpl.model)
        src = tpl.clips.get(src_name)
        if src is None:
            man["missing"].append({"key": key, "source": src_name})
            continue
        name = "%s_%s" % (prefix, key)
        clip, rep = convert_clip(src, targets, k, name)
        text, skipped = animclip.write_anim(clip, name)
        if skipped:
            raise ValueError("%s 有写不出的曲线: %s" % (name, skipped[:3]))
        fname = name + ".anim"
        with open(os.path.join(outdir, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        man["clips"].append({"key": key, "name": name, "file": fname, "source": src_name, "length": round(clip.length, 4),
                             "loop": bool(int(clip.settings.get("m_LoopTime", 0))), "curves": len(clip.curves),
                             "report": rep})
    with open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    return man


# ---------------------------------------------------------------- 命令行
def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m gfassets.herobody", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("template", help="导出模板骨架、布局与可用 clip 清单")
    a.add_argument("--model", default=TEMPLATE_DEFAULT)
    a.add_argument("-o", "--out", required=True)
    a.add_argument("--workdir", default=None)
    b = sub.add_parser("clips", help="按 body.json 转换模板 clip 并写 .anim")
    b.add_argument("--model", default=TEMPLATE_DEFAULT)
    b.add_argument("--body", required=True)
    b.add_argument("-o", "--out", required=True)
    b.add_argument("--prefix", default=None, help="clip 名前缀（默认取 body.json 的 name）")
    b.add_argument("--keys", default=None, help="逗号分隔的逻辑键（默认全部）")
    b.add_argument("--workdir", default=None)
    args = ap.parse_args(argv)
    tpl = load_template(args.model, args.workdir)
    if args.cmd == "template":
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(tpl.to_json(), f, ensure_ascii=False, indent=1)
        print("template %s: %d 骨, 骨盆高 %.4f -> %s" % (tpl.model, len(tpl.skeleton()), tpl.pelvis_height(), args.out))
        return 0
    with open(args.body, encoding="utf-8") as f:
        body = json.load(f)
    keys = args.keys.split(",") if args.keys else None
    man = write_clips(tpl, body, args.out, args.prefix or body["name"], keys)
    print("clips: %d 个（k=%.4f），缺 %d 个 -> %s" % (len(man["clips"]), man["k"], len(man["missing"]), args.out))
    for m in man["missing"]:
        print("  缺 %s（%s）" % (m["key"], m["source"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
