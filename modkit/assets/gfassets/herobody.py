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
  python3 -m gfassets.herobody clips --body body.json -o <目录> [--model 110] [--prefix pugilist] [--roles a,b,...]
      按 body.json（骨架与骨盆高度）把模板 clip 按角色转好、对齐站位（ROLE_SPECS），写成 <目录>/<前缀>_<角色>_<键>.anim，
      并写 <目录>/manifest.json（含每个角色站位修正前后的脚点与朝向）。
      外部动作覆盖同名 clip（herobody_anim；没给的键照旧用转换的）：
        --anim <动作.fbx>     Blender 起始场景里做的动作（每个键一个 Action），Blender 无界面烘焙
        --anim-dir <目录>     现成的 .anim（<键>.anim 或 <角色>.<键>.anim；例如 Unity 2018.4 里做的）
  python3 -m gfassets.herobody start --body body.json -o <目录> [--refs pistol_stand,pistol_run_f] [--no-blender]
      动画师的起始素材：Blender 起始场景 body_start.blend（骨架 + 参考网格 + 参考动作）、blender_body.py（导出 / 烘焙）、
      clip_keys.json（键表）、anim/<键>.anim（每个键转换好、未做站位修正的 clip，Unity 作者的起点）。见 modkit/docs/hero_animation.md。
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
from . import herocheck_body as _hc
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

_TEAMMATE_KEYS = [k for k in CLIP_KEYS if k not in ("show_win", "show_lose", "show_lose_loop", "idle")]

# 每种预制体：controller 里用哪些 clip、拿哪个当站位参考（第 0 帧）、站位目标。
#   target "template"：角色在预制体父节点下的脚点 / 朝向与模板英雄（用它自己这个角色的 clip）一致。
#                      原版的根 / Animator 节点偏移是和它自己的 clip 里的位移配套的（例如 110_Show_Home 的
#                      Bip001 常量位移、110_Select_Home+ 的补偿位移），换了 clip 就必须重新对齐。
#   target "origin"  ：脚点在根的原点、脸朝根的 +Z（选人：加载器自己建槽位，把预制体根放在脚点、朝向镜头）。
#   target None      ：不修正（站位就是转换后 clip 本身的）。
#   zero_root_pos    ：根的位置由代码定（队友），模板站位按"相对根"取。
# 对齐的修正是一个常量刚体变换，叠进该角色全部 clip 的 All_Root 曲线（原版展示 clip 本来就用 All_Root 摆放角色），
# 所以同一个 controller 内各 clip 之间的衔接不变；预制体节点的变换照 layout。
ROLE_SPECS = {
    "teammate": {"keys": _TEAMMATE_KEYS, "ref": "pistol_stand", "tpl_clip": "{m}_Pistol_Stand", "target": "template",
                 "zero_root_pos": True},
    "body": {"keys": ["idle"], "ref": "idle", "tpl_clip": "{m}_Show_02", "target": "template"},
    "show": {"keys": ["show_win", "show_lose", "show_lose_loop"], "ref": "show_win", "tpl_clip": "{m}_Show_Stand",
             "target": "template"},
    "show_home": {"keys": ["idle"], "ref": "idle", "tpl_clip": "{m}_Show_Home", "target": "template"},
    "selecthome": {"keys": ["idle"], "ref": "idle", "tpl_clip": None, "target": "origin"},
}
TOE_JOINTS = _hc.TOE_JOINTS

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
            if ROLE_SPECS[role].get("zero_root_pos"):
                ent["pos"] = [0.0, 0.0, 0.0]    # 队友：原版 (0,0,-2.145) 是摆放残留；实例化时由代码定位
            if ROLE_SPECS[role]["target"] == "origin":
                # 选人：原版根偏移 (-1.282,-0.304,0.137) yaw -90° 是和 110_Select_Home+ 里的补偿位移配套的；
                # 加载器自己建槽位，所以根与 Animator 节点都是单位变换，站位交给 clip 的 All_Root（见 ROLE_SPECS）
                ent.update(pos=[0.0, 0.0, 0.0], rot=[0.0, 0.0, 0.0, 1.0], childPos=[0.0, 0.0, 0.0], childRot=[0.0, 0.0, 0.0, 1.0])
            out.append(ent)
        order = list(ROLE_PREFABS)
        out.sort(key=lambda e: order.index(e["role"]))
        return out

    def rest_toe_height(self) -> float:
        """绑定姿势下脚趾关节离地高度（模板自身尺寸，未乘预制体缩放）。"""
        sk = self.skeleton()
        w = world_transforms(sk)
        return min(w[i][0][1] for i, b in enumerate(sk) if b["name"] in TOE_JOINTS)

    def stance(self, role: str) -> Tuple[List[float], float]:
        """模板英雄在该角色预制体里、用它自己这个角色的 clip（第 0 帧）时的站位：(脚点, 头朝向 yaw 度)，预制体父节点坐标。"""
        spec = ROLE_SPECS[role]
        tree = copy.deepcopy(self.trees[role])
        if spec.get("zero_root_pos"):
            tree["local"]["position"] = [0.0, 0.0, 0.0]
        anim = tree if _has(tree, "Animator") else tree["children"][0]
        clip = self.clips[spec["tpl_clip"].format(m=self.model)]
        W = _hc.world_matrices(tree, _sample(clip, 0.0), anim["path"])
        scale = float(tree["local"]["scale"][0]) * (1.0 if anim is tree else float(anim["local"]["scale"][0]))
        return _stance(W, self.rest_toe_height() * scale)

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


def _sample(clip: animclip.Clip, t: float) -> Dict[str, dict]:
    ov: Dict[str, dict] = {}
    for c in clip.curves:
        if c.path is None or c.type_id != animclip.TYPE_TRANSFORM or c.kind not in ("position", "rotation", "scale"):
            continue
        ov.setdefault(c.path, {})[c.kind] = animclip.sample_curve(c, t)
    return ov


def _stance(W: Dict[str, List[float]], rest_toe: float) -> Tuple[List[float], float]:
    return _hc.stance_of(W, rest_toe)


def body_tree(body: dict, le: dict) -> Tuple[dict, str]:
    """body.json 的骨架 + layout 的根 / Animator 节点 -> 预制体层级（herocheck_body.world_matrices 能吃的结构）与 Animator 节点路径。"""
    def node(name, path, pos, rot, scale=(1.0, 1.0, 1.0)):
        return {"name": name, "path": path, "children": [],
                "local": {"position": list(pos), "rotation": list(rot), "scale": list(scale)}}
    root = node("root", "root", le["pos"], le["rot"])
    anim = root
    if le.get("hasAnimatorChild"):
        anim = node("anim", "root/anim", le["childPos"], le["childRot"])
        root["children"].append(anim)
    made: List[dict] = []
    for b in body["bones"]:
        par = anim if b["parent"] < 0 else made[b["parent"]]
        n = node(b["name"], par["path"] + "/" + b["name"], b["pos"], b["rot"], b.get("scale") or (1, 1, 1))
        par["children"].append(n)
        made.append(n)
    return root, anim["path"]


def body_rest_toe(body: dict) -> float:
    w = world_transforms([{"parent": None if b["parent"] < 0 else b["parent"], "pos": b["pos"], "rot": b["rot"]}
                          for b in body["bones"]])
    return min(w[i][0][1] for i, b in enumerate(body["bones"]) if b["name"] in TOE_JOINTS)


def _rigid(q: Sequence[float], t: Sequence[float]) -> List[float]:
    return _hc.mat_trs(t, q, [1.0, 1.0, 1.0])


def _rigid_inv(M: Sequence[float]) -> List[float]:
    R = [[M[0], M[1], M[2]], [M[4], M[5], M[6]], [M[8], M[9], M[10]]]
    t = [M[3], M[7], M[11]]
    Rt = [[R[c][r] for c in range(3)] for r in range(3)]
    ti = [-sum(Rt[r][c] * t[c] for c in range(3)) for r in range(3)]
    return [Rt[0][0], Rt[0][1], Rt[0][2], ti[0], Rt[1][0], Rt[1][1], Rt[1][2], ti[1],
            Rt[2][0], Rt[2][1], Rt[2][2], ti[2], 0.0, 0.0, 0.0, 1.0]


def _mat_quat(M: Sequence[float]) -> List[float]:
    m00, m01, m02, m10, m11, m12, m20, m21, m22 = M[0], M[1], M[2], M[4], M[5], M[6], M[8], M[9], M[10]
    tr = m00 + m11 + m22
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = [(m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, s / 4]
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2
        q = [s / 4, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s]
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2
        q = [(m01 + m10) / s, s / 4, (m12 + m21) / s, (m02 - m20) / s]
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2
        q = [(m02 + m20) / s, (m12 + m21) / s, s / 4, (m10 - m01) / s]
    return qnorm(q)


def _map_curve(c: animclip.Curve, fv, fs) -> animclip.Curve:
    """对一条向量曲线逐关键帧做线性 / 仿射变换：fv 作用于值，fs 作用于切线（同一套关键帧时刻，分段三次 Hermite 精确保持）。"""
    times = animclip._union_times(c.comps)
    rows = [[animclip.eval_keys_with_slopes(keys, t) for keys in c.comps] for t in times]
    n = len(c.comps)
    out = [[] for _ in range(n)]
    for t, row in zip(times, rows):
        v = fv([r[0] for r in row])
        ins = [r[1] for r in row]
        outs = [r[2] for r in row]
        vi = fs(ins) if all(math.isfinite(x) for x in ins) else [math.inf] * n
        vo = fs(outs) if all(math.isfinite(x) for x in outs) else [math.inf] * n
        for d in range(n):
            out[d].append(animclip.Key(t, v[d], vi[d], vo[d]))
    nc = copy.deepcopy(c)
    nc.comps = out
    return nc


def fold_root(clip: animclip.Clip, q: Sequence[float], t: Sequence[float], rest: Tuple[List[float], List[float]]) -> None:
    """把常量刚体变换 (q, t)（Animator 节点坐标）叠到 clip 的 All_Root 曲线上：All_Root' = C · All_Root(t)。缺曲线时按绑定姿势补常量。"""
    for kind, attr, n, val in (("position", animclip.ATTR_POSITION, 3, rest[0]), ("rotation", animclip.ATTR_ROTATION, 4, rest[1])):
        c = next((x for x in clip.curves if x.path == ROOT_NAME and x.kind == kind), None)
        if c is None:
            c = animclip.Curve(path_hash=animclip.path_hash(ROOT_NAME), attribute=attr,
                               comps=[[animclip.Key(clip.start_time, float(v))] for v in val[:n]])
            c.path = ROOT_NAME
            clip.curves.append(c)
        if kind == "position":
            nc = _map_curve(c, lambda v: [a + b for a, b in zip(qrot(q, v), t)], lambda s: qrot(q, s))
        else:
            nc = _map_curve(c, lambda v: qmul(q, v), lambda s: qmul(q, s))
        clip.curves[clip.curves.index(c)] = nc


def write_clips(tpl: Template, body: dict, outdir: str, prefix: str, roles: Optional[Sequence[str]] = None,
                overrides: Optional[Dict[str, Tuple[animclip.Clip, str]]] = None) -> dict:
    """按角色把模板 clip 转好、对齐站位、写成 <prefix>_<角色>_<键>.anim；返回清单（也写到 outdir/manifest.json）。

    overrides：{"<键>" 或 "<角色>.<键>": (作者的 clip, 来源)}（herobody_anim 读入）。覆盖的键用作者的 clip（过 check_override），
    之后与转换的 clip 一样叠站位修正；站位参考键被覆盖时，站位按作者的 clip 第 0 帧对齐。
    """
    os.makedirs(outdir, exist_ok=True)
    overrides = overrides or {}
    used = set()
    k = float(body["pelvis_height"]) / tpl.pelvis_height()
    targets = body_paths(body)
    layout = {e["role"]: e for e in tpl.layout()}
    rest_toe = body_rest_toe(body)
    rest_root = (list(body["bones"][0]["pos"]), list(body["bones"][0]["rot"]))
    man = {"format": 2, "template": tpl.model, "k": k, "clips": [], "missing": [], "placement": {}}
    for role in (roles or list(ROLE_SPECS)):
        spec = ROLE_SPECS[role]
        conv = {}
        for key in spec["keys"]:
            src_name = CLIP_KEYS[key].format(m=tpl.model)
            src = tpl.clips.get(src_name)
            ov = role + "." + key if role + "." + key in overrides else (key if key in overrides else None)
            if ov is not None:
                from . import herobody_anim as _ha
                oclip, osrc = overrides[ov]
                clip, rep = _ha.prepare_override(oclip, targets, "%s_%s_%s" % (prefix, role, key), src)
                errs, stats = _ha.check_override(body, clip, bool(int(clip.settings.get("m_LoopTime", 0))))
                if errs:
                    raise ValueError("%s（%s）没通过检查：\n  %s" % (ov, osrc, "\n  ".join(errs)))
                rep["checks"] = stats
                rep["override"] = ov
                used.add(ov)
                conv[key] = (clip, rep, osrc)
                continue
            if src is None:
                man["missing"].append({"role": role, "key": key, "source": src_name})
                continue
            conv[key] = convert_clip(src, targets, k, "%s_%s_%s" % (prefix, role, key)) + (src_name,)
        if spec["ref"] not in conv:
            raise ValueError("%s：站位参考 clip %s 不存在" % (role, spec["ref"]))
        tree, anim_path = body_tree(body, layout[role])
        ref = conv[spec["ref"]][0]
        before = _stance(_hc.world_matrices(tree, _sample(ref, 0.0), anim_path), rest_toe)
        if spec["target"] == "template":
            target = tpl.stance(role)
        elif spec["target"] == "origin":
            target = ([0.0, 0.0, 0.0], 0.0)
        else:                       # None：不修正，站位就是 clip 本身的（节点变换照 layout）
            target = before
        # 父节点坐标里的修正：绕脚点转 Δyaw，再把脚点挪到目标
        Cp = _hc.mat_mul(_rigid([0, 0, 0, 1], target[0]),
                         _hc.mat_mul(_rigid(qaxis([0, 1, 0], target[1] - before[1]), [0, 0, 0]),
                                     _rigid([0, 0, 0, 1], [-v for v in before[0]])))
        N = _hc.world_matrices(tree)[anim_path]
        CA = _hc.mat_mul(_rigid_inv(N), _hc.mat_mul(Cp, N))
        cq, ct = _mat_quat(CA), [CA[3], CA[7], CA[11]]
        for key, (clip, rep, src_name) in conv.items():
            fold_root(clip, cq, ct, rest_root)
            text, skipped = animclip.write_anim(clip, clip.name)
            if skipped:
                raise ValueError("%s 有写不出的曲线: %s" % (clip.name, skipped[:3]))
            fname = clip.name + ".anim"
            with open(os.path.join(outdir, fname), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            man["clips"].append({"role": role, "key": key, "name": clip.name, "file": fname, "source": src_name,
                                 "override": "override" in rep,
                                 "length": round(clip.length, 4), "loop": bool(int(clip.settings.get("m_LoopTime", 0))),
                                 "curves": len(clip.curves), "report": rep})
        after = _stance(_hc.world_matrices(tree, _sample(conv[spec["ref"]][0], 0.0), anim_path), rest_toe)
        err = max(abs(a - b) for a, b in zip(after[0], target[0]))
        dyaw = (after[1] - target[1] + 180.0) % 360.0 - 180.0
        if err > 1e-3 or abs(dyaw) > 0.05:
            raise ValueError("%s 站位对齐失败：脚点差 %.4f，朝向差 %.3f°" % (role, err, dyaw))
        r3 = lambda v: [round(x, 4) for x in v]  # noqa: E731
        man["placement"][role] = {"target_kind": spec["target"], "reference": spec["ref"],
                                  "before": {"feet": r3(before[0]), "yaw": round(before[1], 2)},
                                  "target": {"feet": r3(target[0]), "yaw": round(target[1], 2)},
                                  "after": {"feet": r3(after[0]), "yaw": round(after[1], 2)},
                                  "correction": {"rotation": r3(cq), "translation": r3(ct)}}
    if overrides:
        man["overrides"] = {n: overrides[n][1] for n in sorted(used)}
        unused = sorted(set(overrides) - used)
        if unused:
            man["unused_overrides"] = unused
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
    b.add_argument("--roles", default=None, help="逗号分隔的角色（默认全部）")
    b.add_argument("--workdir", default=None)
    b.add_argument("--anim", default=None, help="外部动作 FBX（Blender 起始场景导出；每个键一个 Action）")
    b.add_argument("--anim-dir", default=None, help="现成 .anim 的目录（<键>.anim / <角色>.<键>.anim）")
    b.add_argument("--blender", default=None)
    c = sub.add_parser("start", help="动画师的起始素材（Blender 起始场景、键表、未做站位修正的参考 .anim）")
    c.add_argument("--model", default=TEMPLATE_DEFAULT)
    c.add_argument("--body", required=True)
    c.add_argument("-o", "--out", required=True)
    c.add_argument("--refs", default=",".join(("pistol_stand", "pistol_run_f")), help="放进起始场景的参考动作（逗号分隔的键）")
    c.add_argument("--blender", default=None)
    c.add_argument("--no-blender", action="store_true", help="不生成 body_start.blend（没有 Blender 时）")
    c.add_argument("--workdir", default=None)
    args = ap.parse_args(argv)
    tpl = load_template(args.model, args.workdir)
    if args.cmd == "start":
        from . import herobody_anim as _ha
        res = _ha.make_start_kit(tpl, args.body, args.out, [r for r in args.refs.split(",") if r], args.blender,
                                 not args.no_blender)
        print("start: %d 个参考 .anim、键表 %d 项 -> %s%s" % (res["anim"], res["keys"], args.out,
                                                     "；Blender 起始场景 %s" % res["blend"] if res["blend"] else ""))
        return 0
    if args.cmd == "template":
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(tpl.to_json(), f, ensure_ascii=False, indent=1)
        print("template %s: %d 骨, 骨盆高 %.4f -> %s" % (tpl.model, len(tpl.skeleton()), tpl.pelvis_height(), args.out))
        return 0
    with open(args.body, encoding="utf-8") as f:
        body = json.load(f)
    roles = args.roles.split(",") if args.roles else None
    overrides = {}
    if args.anim or args.anim_dir:
        from . import herobody_anim as _ha
        srcs = []
        if args.anim:
            srcs.append(_ha.bake_fbx(args.body, args.anim, args.blender))
        if args.anim_dir:
            srcs.append(_ha.load_anim_dir(args.anim_dir))
        overrides = _ha.merge(*srcs)
    man = write_clips(tpl, body, args.out, args.prefix or body["name"], roles, overrides)
    print("clips: %d 个（k=%.4f），缺 %d 个 -> %s" % (len(man["clips"]), man["k"], len(man["missing"]), args.out))
    for c in man["clips"]:
        if c["override"]:
            ck = c["report"]["checks"]
            print("  覆盖 %-10s %-15s <- %-28s %.3f s%s Bip001 最远 %.2f m%s%s" % (
                c["role"], c["key"], c["source"], c["length"], "（循环）" if c["loop"] else "", ck["hip_range"],
                "，首末帧差 %.2f°" % ck["loop_rot"] if "loop_rot" in ck else "",
                "；" + "；".join(c["report"]["notes"]) if c["report"].get("notes") else ""))
    for n in man.get("unused_overrides", []):
        print("  没用上的覆盖 %s（--roles 没包含它的角色）" % n)
    for m in man["missing"]:
        print("  缺 %s/%s（%s）" % (m["role"], m["key"], m["source"]))
    for role, pl in man["placement"].items():
        print("  站位 %-10s 参考 %-12s 脚点 %s yaw %.1f -> %s yaw %.1f（目标 %s）" % (
            role, pl["reference"], pl["before"]["feet"], pl["before"]["yaw"], pl["after"]["feet"], pl["after"]["yaw"],
            pl["target_kind"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
