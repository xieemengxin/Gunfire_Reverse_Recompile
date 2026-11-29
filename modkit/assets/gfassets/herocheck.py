"""英雄模型资源包的离线核对（UnityPy 读包，不需要 Unity / 游戏）。

- check_hand_bundle(bundle_path, prefab_name, career, states)：第一人称技能手预制体（modeldata.HandModelFile 的替代）。
- check_hero_model(model_dir, doc, career)：按 model.json（kind hero）里 bundles 的每个文件、每个 role 调对应检查；
  body 类角色（teammate / body / show ...）交给 herocheck_body.check_body_prefab（模块不存在时跳过）。
两者都返回错误清单（中文，空表示通过）。

技能手的硬性要求来自游戏代码（IDA）：
- HeroHandSkinCtrl.Init 实例化后挂到 MainCamera 下，根上取 MaterialCtrl、SkillHandController；
  Transform.Find("hero_fpp_<Career>_A_L/R")（根的直接子节点）取 SkinnedMeshRenderer。
- 换武器时 ChangeHandSkin 按骨骼名字在武器 Home/Bip001 下找同名节点（handskel.WEAPON_FPP_BONES），把网格与材质赋给武器上的手臂。
- 第一人称武器相机只渲染第 8 层。
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

from . import animclip, glb, handskel
from .bundle import strip_prefix
from .export_core import parse_mono_header

HAND_ROLE = "hand"
BINDPOSE_TOLERANCE = 1e-3


class _Bundle:
    """自己打的资源包（标准 UnityFS，或带游戏的 50 字节前缀）里的对象解析（只解析包内引用）。"""

    def __init__(self, path: str):
        import UnityPy

        with open(path, "rb") as f:
            data = f.read()
        if not data.startswith(b"UnityFS"):
            data = strip_prefix(data)
        self.env = UnityPy.load(data)
        self.files = [sf for sf in self.env.cabs.values() if hasattr(sf, "objects")]

    def resolve(self, sf, pptr) -> Optional[Tuple[object, object]]:
        if not pptr:
            return None
        fid, pid = pptr["m_FileID"], pptr["m_PathID"]
        if pid == 0:
            return None
        if fid == 0:
            o = sf.objects.get(pid)
            return (sf, o) if o is not None else None
        try:
            cab = sf.externals[fid - 1].path.replace("\\", "/").rsplit("/", 1)[-1].lower()
        except IndexError:
            return None
        for sf2 in self.files:
            if sf2.name.lower() == cab:
                o = sf2.objects.get(pid)
                return (sf2, o) if o is not None else None
        return None             # 外部包（替身 shader 等）：不在这里

    def container(self) -> Dict[str, Tuple[object, dict]]:
        out = {}
        for sf in self.files:
            for o in sf.objects.values():
                if o.type.name == "AssetBundle":
                    for addr, info in o.read_typetree()["m_Container"]:
                        out.setdefault(addr.lower(), (sf, info["asset"]))
        return out

    def find_prefab(self, name: str):
        hit = self.container().get(name.lower())
        if hit:
            r = self.resolve(*hit)
            if r and r[1].type.name == "GameObject":
                return r
        for sf in self.files:                       # 退一步：名字等于 name 的根 GameObject
            for o in sf.objects.values():
                if o.type.name == "GameObject" and o.peek_name() == name:
                    for c in o.read_typetree()["m_Component"]:
                        r = self.resolve(sf, c["component"])
                        if r and r[1].type.name == "Transform" and r[1].read_typetree()["m_Father"]["m_PathID"] == 0:
                            return sf, o
        return None

    def script_class(self, sf, mono) -> Optional[str]:
        h = parse_mono_header(mono.get_raw_data())
        r = self.resolve(sf, {"m_FileID": h["script_ref"][0], "m_PathID": h["script_ref"][1]})
        return r[1].read_typetree().get("m_ClassName") if r else None

    def build_tree(self, sf, go, parent_path: str = "", tid_path=None) -> dict:
        """GameObject -> {name, path(相对根，根为 ""), layer, local, components[(type, sf, obj)], children}。"""
        tid_path = {} if tid_path is None else tid_path
        g = go.read_typetree()
        node = {"name": g["m_Name"], "layer": g["m_Layer"], "components": [], "children": []}
        tf = None
        for c in g["m_Component"]:
            r = self.resolve(sf, c["component"])
            if r is None:
                node["components"].append(("?", None, None))
                continue
            if r[1].type.name == "Transform":
                tf = r
            else:
                node["components"].append((r[1].type.name, r[0], r[1]))
        node["path"] = parent_path
        t = tf[1].read_typetree()
        node["local"] = {"position": [t["m_LocalPosition"][k] for k in "xyz"],
                         "rotation": [t["m_LocalRotation"][k] for k in "xyzw"],
                         "scale": [t["m_LocalScale"][k] for k in "xyz"]}
        tid_path[(tf[0].name, tf[1].path_id)] = parent_path
        for ch in t["m_Children"]:
            rc = self.resolve(tf[0], ch)
            if rc is None:
                continue
            rg = self.resolve(rc[0], rc[1].read_typetree()["m_GameObject"])
            name = rg[1].peek_name()
            child = self.build_tree(rg[0], rg[1], parent_path + "/" + name if parent_path else name, tid_path)
            node["children"].append(child)
        node["_tid_path"] = tid_path
        return node


def _walk(n: dict):
    yield n
    for c in n["children"]:
        yield from _walk(c)


def _nodes_table(root: dict) -> List[dict]:
    out = []
    for n in _walk(root):
        if n is root:
            continue
        parent = n["path"].rsplit("/", 1)[0] if "/" in n["path"] else ""
        out.append({"path": n["path"], "name": n["name"], "parent": parent, "bone": handskel.is_bone(n["name"]), **n["local"]})
    return out


def _bindposes(mesh_obj) -> List[List[float]]:
    m = mesh_obj.read()
    return [[float(getattr(b, "e%d%d" % (r, c))) for r in range(4) for c in range(4)] for b in (m.m_BindPose or [])]


def _mesh_vertex_count(mesh_obj) -> int:
    m = mesh_obj.read()
    vc = getattr(m, "m_VertexData", None)
    return int(getattr(vc, "m_VertexCount", 0) or 0) if vc is not None else 0


def check_hand_bundle(bundle_path: str, prefab_name: str, career, states: List[str]) -> List[str]:
    """第一人称技能手预制体的核对，返回错误清单。"""
    errs: List[str] = []
    try:
        b = _Bundle(bundle_path)
    except Exception as e:
        return ["读不了资源包 %s: %s: %s" % (bundle_path, type(e).__name__, e)]
    hit = b.find_prefab(prefab_name)
    if hit is None:
        return ["资源包里没有预制体 %s" % prefab_name]
    sf, go = hit
    root = b.build_tree(sf, go)
    tid_path = root["_tid_path"]
    nodes = _nodes_table(root)
    paths = {n["path"] for n in nodes}
    W = handskel.world_matrices(nodes)
    W[""] = list(handskel.IDENTITY)

    # 层
    bad_layer = [n["path"] or "<根>" for n in _walk(root) if n["layer"] != handskel.HAND_LAYER]
    if bad_layer:
        errs.append("这些节点不在第 %d 层（第一人称武器相机只渲染第 8 层）: %s%s" % (
            handskel.HAND_LAYER, ", ".join(bad_layer[:8]), " 等 %d 个" % len(bad_layer) if len(bad_layer) > 8 else ""))

    # 根上的组件
    comps = root["components"]
    scripts = [b.script_class(csf, o) for t, csf, o in comps if t == "MonoBehaviour"]
    for need in ("MaterialCtrl", "SkillHandController"):
        if need not in scripts:
            errs.append("根节点缺少脚本 %s（HeroHandSkinCtrl.Init 从根上取它）" % need)
    anim = [(csf, o) for t, csf, o in comps if t == "Animator"]
    if not anim:
        errs.append("根节点没有 Animator")
    else:
        errs.extend(_check_animator(b, anim[0][0], anim[0][1], paths, states))

    # 手臂渲染器
    bone_set = handskel.WEAPON_FPP_BONE_SET
    for side in ("L", "R"):
        nm = "hero_fpp_%s_A_%s" % (career, side)
        child = next((c for c in root["children"] if c["name"] == nm), None)
        if child is None:
            deep = [n["path"] for n in nodes if n["name"] == nm]
            errs.append("根下没有直接子节点 %s（游戏用 Transform.Find 取根的直接子节点）%s" % (
                nm, "；它在 %s" % deep[0] if deep else ""))
            continue
        smr = [(csf, o) for t, csf, o in child["components"] if t == "SkinnedMeshRenderer"]
        if not smr:
            errs.append("%s 上没有 SkinnedMeshRenderer" % nm)
            continue
        e2, bone_names = _check_smr(b, smr[0][0], smr[0][1], nm, child["path"], tid_path, W)
        errs.extend(e2)
        outside = [x for x in bone_names if x not in bone_set]
        if outside:
            errs.append("%s 蒙了武器骨架名单之外的骨（换武器时找不到，骨骼数组会错位）: %s" % (nm, ", ".join(outside)))
    # 其余渲染器（只在技能手里显示的部件）：骨骼与 bindpose 自洽即可
    for n in _walk(root):
        if n["name"] in ("hero_fpp_%s_A_L" % career, "hero_fpp_%s_A_R" % career):
            continue
        for t, csf, o in n["components"]:
            if t == "SkinnedMeshRenderer":
                errs.extend(_check_smr(b, csf, o, n["name"], n["path"], tid_path, W)[0])
    return errs


def _check_smr(b: _Bundle, sf, o, label: str, smr_path: str, tid_path: dict, W: dict):
    errs: List[str] = []
    t = o.read_typetree()
    bone_paths: List[Optional[str]] = []
    for p in t["m_Bones"]:
        r = b.resolve(sf, p)
        bone_paths.append(tid_path.get((r[0].name, r[1].path_id)) if r else None)
    names = [p.rsplit("/", 1)[-1] if p else None for p in bone_paths]
    if None in bone_paths:
        errs.append("%s 有 %d 根骨骼引用不在预制体里" % (label, bone_paths.count(None)))
    rb = b.resolve(sf, t["m_RootBone"])
    if rb is None or (rb[0].name, rb[1].path_id) not in tid_path:
        errs.append("%s 没有 rootBone 或 rootBone 不在预制体里" % label)
    mr = b.resolve(sf, t["m_Mesh"])
    if mr is None:
        errs.append("%s 没有网格（换武器时游戏把这个网格赋给武器上的手臂）" % label)
        return errs, [n for n in names if n]
    if not t.get("m_Materials") or all(b.resolve(sf, m) is None and m.get("m_PathID", 0) == 0 for m in t["m_Materials"]):
        errs.append("%s 没有材质" % label)
    bps = _bindposes(mr[1])
    if len(bps) != len(bone_paths):
        errs.append("%s 的 bindpose 数 %d 与骨骼数 %d 不一致" % (label, len(bps), len(bone_paths)))
    else:
        e = handskel.bindpose_errors(W, smr_path, bone_paths, bps)
        bad = [(names[i], v) for i, v in enumerate(e) if v > BINDPOSE_TOLERANCE]
        if bad:
            errs.append("%s 的 bindpose 与预制体静止姿态不自洽（应为 inv(骨骼世界)·渲染器世界）: %s" % (
                label, ", ".join("%s %.4f" % (n, v) for n, v in bad[:6])))
    return errs, [n for n in names if n]


def _check_animator(b: _Bundle, sf, o, paths: set, states: List[str]) -> List[str]:
    from .export_hand import state_clips

    errs: List[str] = []
    t = o.read_typetree()
    rc = b.resolve(sf, t["m_Controller"])
    if rc is None:
        return ["Animator 没有 controller（或 controller 不在包里）"]
    csf, co = rc
    if co.type.name != "AnimatorController":
        return ["Animator 的 controller 是 %s，应为 AnimatorController" % co.type.name]
    ctr = co.read_typetree()
    clip_objs = []
    for p in ctr.get("m_AnimationClips", []):
        r = b.resolve(csf, p)
        clip_objs.append(r)
    names = [r[1].peek_name() if r else None for r in clip_objs]
    have = {s["state"] for s in state_clips(ctr, names)}
    miss = [s for s in states if s not in have]
    if miss:
        errs.append("controller 缺少状态: %s" % ", ".join(miss))
    cands = sorted(paths)
    for r in clip_objs:
        if r is None:
            errs.append("controller 引用的 clip 不在包里")
            continue
        clip = animclip.decode_clip(r[1].read_typetree())
        if clip.legacy:
            errs.append("clip %s 是 legacy（Animator 不播放）" % clip.name)
        unresolved = animclip.resolve_paths(clip, cands)
        if unresolved:
            errs.append("clip %s 有 %d 条曲线的路径不是预制体里的节点（路径应相对技能手根，如 Bip001/...）" % (clip.name, len(unresolved)))
    return errs


# ---------------------------------------------------------------- 整个英雄模型
def _body_checker():
    try:
        from . import herocheck_body
    except ModuleNotFoundError as e:
        if e.name and e.name.endswith("herocheck_body"):
            return None
        raise
    return getattr(herocheck_body, "check_body_prefab", None)


def check_hero_model(model_dir: str, doc: dict, career) -> List[str]:
    """model.json（kind hero）的 bundles：每个文件、每个 role 调对应检查。返回错误清单（只含真错误）。"""
    errs: List[str] = []
    hand = doc.get("hand") or {}
    states = list(hand.get("states") or [])
    for key in ("default", "form_idle"):
        if hand.get(key) and hand[key] not in states:
            errs.append("model.json 的 hand.%s=%r 不在 hand.states 里" % (key, hand[key]))
    body = None
    body_loaded = False
    for i, bd in enumerate(doc.get("bundles") or []):
        f = bd.get("file")
        if not f:
            errs.append("bundles[%d] 没有 file" % i)
            continue
        path = os.path.join(model_dir, f)
        if not os.path.isfile(path):
            if not bd.get("optional"):
                errs.append("资源包不存在: %s" % f)
            continue
        for role, prefab in sorted((bd.get("prefabs") or {}).items()):
            if role == HAND_ROLE:
                if not states:
                    errs.append("%s: model.json 没有 hand.states，没法核对技能手的 controller" % f)
                errs.extend("%s[%s]: %s" % (f, prefab, e) for e in check_hand_bundle(path, prefab, career, states))
                continue
            if not body_loaded:
                body, body_loaded = _body_checker(), True
            if body is not None:
                errs.extend("%s[%s]: %s" % (f, prefab, e) for e in body(path, role, prefab))
    return errs
