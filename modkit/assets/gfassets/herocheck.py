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

import math
import os
from typing import Dict, List, Optional, Tuple

from . import animclip, glb, handskel
from .bundle import strip_prefix
from .export_core import parse_mono_header

HAND_ROLE = "hand"
BINDPOSE_TOLERANCE = 1e-3
SCALE_TOLERANCE = 0.02          # 手臂骨 / 渲染器的世界缩放、动作里的骨骼缩放与 1 的允许偏差
CLIP_LENGTH_TOLERANCE = 2e-3    # 动作里手臂骨（肩以下）局部位置与静止姿态的允许偏差（米；骨长不能变）

# 材质规则只有一份：sdk/gfmod_sdk/data/material_rules.json（加载器编进 dll）。同义属性：源 shader 的属性名 -> M1/Character 的属性名，贴图为 True
RULES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "sdk", "gfmod_sdk", "data", "material_rules.json")


def _load_rules():
    import json
    with open(RULES_PATH, encoding="utf-8") as f:
        return json.load(f)


MATERIAL_RULES = _load_rules()
PROPERTY_MOVES = tuple((m["from"], m["to"], m["texture"]) for m in MATERIAL_RULES["property_moves"])
DEFAULT_SHADER = "Lightweight Render Pipeline/M1/Character"
MOD_SHADER_PREFIX = "GFMod/"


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


def check_hand_bundle(bundle_path: str, prefab_name: str, career, states: List[str], rig=None) -> List[str]:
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
        errs.extend(_check_animator(b, anim[0][0], anim[0][1], paths, states, nodes if rig is None else None))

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
        if rig is None:
            errs.extend(_check_weapon_hand_scale(nm, child["path"], bone_names, nodes, W))
            outside = [x for x in bone_names if x not in bone_set]
            if outside:
                errs.append("%s 蒙了武器骨架名单之外的骨（换武器时找不到，骨骼数组会错位）: %s" % (nm, ", ".join(outside)))
        else:
            from . import handrig_check
            csf, co = smr[0]
            bone_paths = []
            for ptr in co.read_typetree()["m_Bones"]:
                ref = b.resolve(csf, ptr)
                bone_paths.append(tid_path.get((ref[0].name, ref[1].path_id)) if ref else None)
            errs.extend(handrig_check.skin_paths(rig, bone_paths, side))
    if rig is not None:
        from . import handrig_check
        errs.extend(handrig_check.check(b, root, rig))
    # 其余渲染器（只在技能手里显示的部件）：骨骼与 bindpose 自洽即可
    for n in _walk(root):
        if n["name"] in ("hero_fpp_%s_A_L" % career, "hero_fpp_%s_A_R" % career):
            continue
        for t, csf, o in n["components"]:
            if t == "SkinnedMeshRenderer":
                errs.extend(_check_smr(b, csf, o, n["name"], n["path"], tid_path, W)[0])
    return errs


def _col_scales(m: List[float]) -> List[float]:
    return [(m[c] ** 2 + m[4 + c] ** 2 + m[8 + c] ** 2) ** 0.5 for c in range(3)]


def _check_weapon_hand_scale(label: str, smr_path: str, bone_names: List[str], nodes: List[dict], W: dict) -> List[str]:
    """会被复制到武器上的手（hero_fpp_<C>_A_L/R）：渲染器与所蒙的骨在静止姿态的世界缩放必须是 1（原版 101 / 110 全是 1）。

    换武器时游戏把网格与 bindpose 原样交给武器 Home/Bip001 下的同名骨，武器动作每帧把这些骨的缩放写成 ±1、位置写成模板骨长
    （武器 clip 约 80 根骨都带 scale / position 曲线，值恒为模板的）。静止姿态里骨骼缩放 s ≠ 1 时 bindpose 带着 1/s，
    在技能手里被 s 抵消、看着正常，套到武器上就只剩 1/s：s > 1 的手持枪时变细变小，s < 1 的变粗。"""
    errs = []
    sw = _col_scales(W.get(smr_path, handskel.IDENTITY))
    if any(abs(v - 1) > SCALE_TOLERANCE for v in sw):
        errs.append("%s 渲染器节点的世界缩放是 %s，必须是 1（换武器时网格交给武器上的手臂节点，缩放不会跟过去）" % (
            label, "/".join("%.3f" % v for v in sw)))
    path_of = {}
    for n in nodes:
        path_of.setdefault(n["name"], n["path"])
    bad = []
    for nm in bone_names:
        p = path_of.get(nm)
        if p is None or p not in W:
            continue
        sc = _col_scales(W[p])
        if any(abs(v - 1) > SCALE_TOLERANCE for v in sc):
            bad.append("%s %s" % (nm, "/".join("%.3f" % v for v in sc)))
    if bad:
        errs.append("%s 蒙的骨在静止姿态里带缩放（必须是 1）：%s。持枪时武器动作把这些骨的缩放写回 1，手会按缩放的倒数变细或变粗；"
                    "导出前在 Blender 里对骨架和网格 Apply Scale（Ctrl+A），不要用骨骼缩放调手臂粗细" % (label, ", ".join(bad[:6])))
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


def _arm_bone_paths(nodes: List[dict]) -> Dict[str, dict]:
    """肩（Clavicle）以下的手臂骨：路径 -> 节点。武器动作里这些骨只转不移、缩放恒为 1（骨长 = 模板骨长）。"""
    out = {}
    for n in nodes:
        if n["bone"] and ("Clavicle/" in n["path"]) and not n["name"].endswith("Clavicle"):
            out[n["path"]] = n
    return out


def _check_clip_lengths(clip, arm: Dict[str, dict]) -> Optional[str]:
    """技能手动作里手臂骨的局部位置与缩放必须等于静止姿态（只转骨骼）。返回错误说明或 None。"""
    worst_p, worst_s = (0.0, ""), (0.0, "")
    n = 8
    for c in clip.curves:
        if c.path not in arm or c.kind not in ("position", "scale"):
            continue
        node = arm[c.path]
        rest = node["position"] if c.kind == "position" else node["scale"]
        for k in range(n + 1):
            v = animclip.sample_curve(c, clip.length * k / n)
            if c.kind == "position":
                d = max(abs(x - y) for x, y in zip(v, rest))
                if d > worst_p[0]:
                    worst_p = (d, node["name"])
            else:
                d = max(abs(abs(x) - abs(y)) for x, y in zip(v, rest))
                if d > worst_s[0]:
                    worst_s = (d, node["name"])
    parts = []
    if worst_p[0] > CLIP_LENGTH_TOLERANCE:
        parts.append("骨 %s 的位置偏离静止姿态 %.3f m（骨长变了）" % (worst_p[1], worst_p[0]))
    if worst_s[0] > SCALE_TOLERANCE:
        parts.append("骨 %s 的缩放偏离 %.3f" % (worst_s[1], worst_s[0]))
    if not parts:
        return None
    return ("clip %s：%s。手臂骨（肩以下）在动作里只能转、不能移动或缩放：持枪时武器动作把骨长和缩放固定成模板值，"
            "技能手里被拉长 / 放大的手臂换到枪上会变短变细，砸地等动作里手也会被甩出去。动作要做在模板骨架上（gfmod export hand 101），"
            "只 key 旋转" % (clip.name, "；".join(parts)))


def _check_animator(b: _Bundle, sf, o, paths: set, states: List[str], nodes: Optional[List[dict]] = None) -> List[str]:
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
        if nodes:
            e = _check_clip_lengths(clip, _arm_bone_paths(nodes))
            if e:
                errs.append(e)
    return errs


# ---------------------------------------------------------------- 材质（所有角色）
def shader_for(entry: Optional[dict], material: str) -> str:
    """同加载器 HeroModelSpec.ShaderFor：materials 按材质名 > 包的 shader > 缺省角色 shader。"""
    entry = entry or {}
    return (entry.get("materials") or {}).get(material) or entry.get("shader") or DEFAULT_SHADER


WHITE_MEAN = 0.85              # 底色贴图在网格用到的区域里平均亮度超过它：游戏里看着就是白的


def _renderer_uvs(b: "_Bundle", sf, renderer, node: dict) -> List[Tuple[float, float]]:
    """渲染器的网格的 UV0（SkinnedMeshRenderer 的 m_Mesh，MeshRenderer 取同节点的 MeshFilter）。读不了返回空表。"""
    try:
        t = renderer.read_typetree()
        ptr = t.get("m_Mesh")
        if ptr is None:
            for ty, csf, co in node["components"]:
                if ty == "MeshFilter":
                    ptr = co.read_typetree().get("m_Mesh")
                    sf = csf
        r = b.resolve(sf, ptr) if ptr else None
        if r is None:
            return []
        from UnityPy.helpers.MeshHelper import MeshHandler
        h = MeshHandler(r[1].read())
        h.process()
        return [tuple(uv[:2]) for uv in (h.m_UV0 or [])]
    except Exception:
        return []


def shading_channel_cos(normals, channel) -> Optional[float]:
    """通道向量与法线的平均余弦（同加载器 ShadingNormals.MeanCos）；通道为空返回 None。"""
    if not channel or not normals:
        return None
    total, n = 0.0, min(len(channel), len(normals))
    for a, b in zip(channel[:n], normals[:n]):
        la = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        lb = math.sqrt(b[0] * b[0] + b[1] * b[1] + b[2] * b[2])
        if la > 1e-6 and lb > 1e-6:
            total += (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (la * lb)
    return total / n


def shading_normal_notes(b: "_Bundle", sf, renderer, node: dict, shaders: List[str]) -> List[str]:
    """游戏角色 shader 的着色法线不取 NORMAL：M1/Character 取切线、TempCharacter 取顶点色（规则 shading_normal）。网格的这个通道不像法线时
    加载器会写一份平滑法线（要求网格可读）；不可读时提示。"""
    rules = MATERIAL_RULES["shading_normal"]
    need = sorted({rules["channels"][s] for s in shaders if s in rules["channels"]})
    if not need:
        return []
    try:
        t = renderer.read_typetree()
        ptr = t.get("m_Mesh")
        if ptr is None:
            for ty, csf, co in node["components"]:
                if ty == "MeshFilter":
                    ptr, sf = co.read_typetree().get("m_Mesh"), csf
        r = b.resolve(sf, ptr) if ptr else None
        if r is None:
            return []
        from UnityPy.helpers.MeshHelper import MeshHandler
        mt = r[1].read_typetree()
        h = MeshHandler(r[1].read())
        h.process()
    except Exception:
        return []
    normals = [tuple(v[:3]) for v in (h.m_Normals or [])]
    out = []
    for ch in need:
        vecs = [tuple(v[:3]) for v in (h.m_Tangents or [])] if ch == "tangent" else \
            [(c[0] * 2 - 1, c[1] * 2 - 1, c[2] * 2 - 1) for c in (h.m_Colors or [])]
        cos = shading_channel_cos(normals, vecs)
        if cos is not None and cos >= rules["keep_if_mean_cos_above"]:
            continue
        what = "切线" if ch == "tangent" else "顶点色"
        state = "没有%s" % what if cos is None else "%s与法线的平均余弦是 %.2f（Unity 的切线与法线垂直）" % (what, cos)
        if not mt.get("m_IsReadable", True):
            out.append("网格 %s：游戏角色 shader 从%s取光照法线，这个网格%s，而且不可读（导入时没开 Read/Write），加载器写不了——游戏里会是一层平的亮色。"
                       "导入时开 Read/Write 重新打包" % (mt.get("m_Name", "?"), what, state))
        else:
            out.append("网格 %s：游戏角色 shader 从%s取光照法线，这个网格%s；加载器会写一份平滑法线（GFDIAG mat … shading_normals=[…]），不用改素材" % (
                mt.get("m_Name", "?"), what, state))
    return out


def _texture_mean(b: "_Bundle", sf, te: dict, uvs: List[Tuple[float, float]]) -> Optional[Tuple[List[float], dict]]:
    """贴图在这些 UV 处的平均颜色（0–1，sRGB 存储值）与贴图信息；没有 UV 时取整张图的平均。解不了返回 None。"""
    r = b.resolve(sf, te.get("m_Texture") or {})
    if r is None or r[1].type.name != "Texture2D":
        return None
    try:
        tex = r[1].read()
        im = tex.image.convert("RGB")
    except Exception:
        return None
    try:
        tt = r[1].read_typetree()
    except Exception:
        tt = {}
    ts = tt.get("m_TextureSettings") or {}
    info = {"name": getattr(tex, "m_Name", "?"), "w": im.width, "h": im.height,
            "srgb": getattr(tex, "m_ColorSpace", 1) != 0, "mips": tt.get("m_MipCount", 1), "format": tt.get("m_TextureFormat"),
            "wrap": ts.get("m_WrapU", ts.get("m_WrapMode", 0)), "filter": ts.get("m_FilterMode", 1)}
    sc = te.get("m_Scale") or {"x": 1, "y": 1}
    of = te.get("m_Offset") or {"x": 0, "y": 0}
    pts = uvs[:: max(1, len(uvs) // 4000)] if uvs else []
    if not pts:
        small = im.resize((32, 32))
        px = [small.getpixel((x, y)) for y in range(32) for x in range(32)]
    else:
        px = []
        for u, v in pts:
            u = (u * sc["x"] + of["x"]) % 1.0
            v = (v * sc["y"] + of["y"]) % 1.0
            px.append(im.getpixel((min(im.width - 1, int(u * im.width)), min(im.height - 1, int((1 - v) * im.height)))))
    if not px:
        return None
    return [sum(p[i] for p in px) / len(px) / 255.0 for i in range(3)], info


def material_value_notes(b: "_Bundle", sf, mt: dict, uvs: List[Tuple[float, float]], entry: Optional[dict] = None) -> List[str]:
    """换成游戏角色 shader 后会让模型"整体发白"的材质取值（M1/Character 前向 pass 的片元程序，data468 D3D11 反汇编）：
    底色 = _MainTex × _Color；_EnableShield 不为 0 时整个模型叠加 _EdgeColor ×（1 + 边缘）——这一项不看光照，原版只在护盾时开；
    开了 _EMISSION 的加 _EmissionMap × _EmissionColor（没接贴图时是白贴图）。另查底色贴图是不是按线性导入（sRGB 关 -> 颜色发白发灰）、
    在网格用到的区域里是不是几乎全白。entry 是 model.json 的包条目：其中的 material_props 覆盖与 normalize.shield_off（缺省开，加载器会把
    _EnableShield 写 0）已经处理了的取值不再提示。返回提示（中文）。"""
    out: List[str] = []
    name = mt.get("m_Name", "?")
    sp = mt.get("m_SavedProperties") or {}
    fl = dict(sp.get("m_Floats") or [])
    co = {k: [v.get(c, 0.0) for c in "rgba"] for k, v in (sp.get("m_Colors") or [])}
    tex = {k: v for k, v in (sp.get("m_TexEnvs") or []) if (v.get("m_Texture") or {}).get("m_PathID")}
    kws = str(mt.get("m_ShaderKeywords") or "").split()
    entry = entry or {}
    props = dict((entry.get("material_props") or {}).get("*") or {}, **((entry.get("material_props") or {}).get(name) or {}))
    for k, v in props.items():                             # json 里的覆盖以它为准（加载器最后写）
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fl[k] = v
        elif isinstance(v, list) and len(v) == 4:
            co[k] = list(v)
    for k, on in (props.get("keywords") or {}).items():
        kws = [x for x in kws if x != k] + ([k] if on else [])
    shield_off = (entry.get("normalize") or {}).get("shield_off", MATERIAL_RULES["defaults"]["shield_off"])
    fix = "（也可以不回 Unity：在 model.json 这个包条目的 material_props 里写 {\"%s\": {…}}）" % name
    if abs(fl.get("_EnableShield", 0.0)) > 1e-4 and not shield_off:
        e = co.get("_EdgeColor", [0, 1.2, 6, 0])
        out.append("材质 %s 的 _EnableShield=%g（护盾边缘光常开）：整个模型叠加 _EdgeColor %s，不受光照影响，看起来是一层发亮的剪影。"
                   "原版只在护盾时由游戏打开，材质上要是 0；去掉包条目里的 normalize.shield_off=false（缺省加载器写 0）" % (
                       name, fl["_EnableShield"], "/".join("%.2f" % x for x in e[:3])))
    c = co.get("_Color")
    if c and max(c[:3]) > 1.0 + 1e-3:
        out.append("材质 %s 的 _Color=%s 超过 1（HDR）：底色被整体放大，模型发白。底色用贴图表达，_Color 保持 (1,1,1)%s" % (
            name, "/".join("%.2f" % x for x in c[:3]), fix))
    packed = MATERIAL_RULES["packed_map"]
    if shader_for(entry, name) in packed["shaders"]:
        # 角色 shader 只采样打包贴图 _OcclusionMap（R 金属、G 遮蔽、B 自发光遮罩、A 光滑）；_EmissionMap / _MetallicGlossMap 不采样
        if "_EmissionMap" in tex and "_OcclusionMap" not in tex:
            out.append("材质 %s 接了 _EmissionMap：游戏角色 shader 不采样它，自发光取打包贴图 _OcclusionMap 的 B 通道（遮罩，颜色 = 底色 × _EmissionColor 的 b）。"
                       "用 python3 -m gfassets.pbr 在构建前把自发光转成打包贴图（或 material_props 关掉 _EMISSION）" % name)
        if "_EMISSION" in kws and "_OcclusionMap" not in tex and "_EMISSION" not in ((props.get("keywords") or {})):
            out.append("材质 %s 开了 _EMISSION 但没有打包贴图 _OcclusionMap：B 遮罩取缺省白贴图 = 整个模型按底色自发光；加载器会关掉它（GFDIAG mat … normalized=[…_EMISSION:on->off]）" % name)
    else:
        em = co.get("_EmissionColor")
        if "_EMISSION" in kws and em and max(em[:3]) > 0.5 and "_EmissionMap" not in tex:
            out.append("材质 %s 开了 _EMISSION、_EmissionColor=%s 却没有自发光贴图：缺省白贴图 × 这个颜色，整个模型自发光。"
                       "不要自发光就关掉 _EMISSION 或把 _EmissionColor 设成黑色，要局部发光就接 _EmissionMap%s" % (
                           name, "/".join("%.2f" % x for x in em[:3]), fix))
    if "_MainTex" in tex:
        got = _texture_mean(b, sf, tex["_MainTex"], uvs)
        if got:
            mean, info = got
            if not info["srgb"]:
                out.append("材质 %s 的底色贴图 %s 是按线性导入的（sRGB 关）：游戏按线性空间渲染，颜色会整体发白发灰。"
                           "底色 / 自发光贴图导入时勾 sRGB（Color Texture），只有法线 / 金属度 / 遮蔽这类数据贴图才关" % (name, info["name"]))
            ti = MATERIAL_RULES["texture_import"]
            if max(info["w"], info["h"]) > ti["palette_max_size"]:
                bad = []
                if info["mips"] <= 1 and max(info["w"], info["h"]) >= ti["min_mip_size"]:
                    bad.append("没有 mip")
                if info["wrap"] == 1:
                    bad.append("Clamp")
                if info["filter"] == 0:
                    bad.append("点采样")
                if bad:
                    out.append("材质 %s 的底色贴图 %s（%d×%d）导入设置是 %s——这是色板贴图的导入方式：原版角色贴图是 DXT1/DXT5、有 mip、Repeat、双线性；"
                               "没有 mip 的大贴图缩小时闪烁、颗粒感重、颜色偏亮。用平台的 Unity 入口重新打包（只有不超过 %d 像素的色板才按点采样导入），"
                               "自己的 Unity 工程里导入时勾 Generate Mip Maps、Wrap Mode 选 Repeat、Filter 选 Bilinear" % (
                                   name, info["name"], info["w"], info["h"], "、".join(bad), ti["palette_max_size"]))
            lum = 0.2126 * mean[0] + 0.7152 * mean[1] + 0.0722 * mean[2]
            if lum > WHITE_MEAN:
                out.append("材质 %s 的底色贴图 %s 在网格用到的区域平均颜色是 %s（几乎白色）：游戏里模型就是白的。"
                           "检查 UV 是不是对到了贴图的空白处、贴图是不是导出成了白底 / 只有遮蔽图" % (
                               name, info["name"], "/".join("%.2f" % x for x in mean)))
    return out


def _cab_names(path: str) -> set:
    try:
        return {sf.name.lower() for sf in _Bundle(path).files}
    except Exception:
        return set()


def check_materials(bundle_path: str, prefab_name: str, entry: Optional[dict] = None,
                    other_bundles: Optional[Dict[str, str]] = None) -> Tuple[List[str], List[str]]:
    """预制体里每个渲染器材质的贴图。返回 (错误, 提示)。

    错误：贴图引用落在这个包之外（运行时引用是断的，材质用缺省白贴图）。other_bundles（文件名 -> 路径）是同一模型目录的别的包，
    落在它们里面的同样算错（加载器只载这个预制体所在的包与 mod shader 的包）。
    提示（换成游戏 shader 的材质）：_MainTex 为空——M1/Character 只认 _MainTex，空着就是纯 _Color 色（缺省白色）；
    贴图挂在 _BaseMap 一类同义属性上的另行说明（源 shader 随包打进来时加载器会搬，替身 / 断开时搬不了）。"""
    errs: List[str] = []
    notes: List[str] = []
    try:
        b = _Bundle(bundle_path)
    except Exception:
        return errs, notes                 # 读不了由别的检查报
    hit = b.find_prefab(prefab_name)
    if hit is None:
        return errs, notes
    root = b.build_tree(*hit)
    seen = set()
    others = None
    for n in _walk(root):
        for t, csf, o in n["components"]:
            if t not in ("SkinnedMeshRenderer", "MeshRenderer") or o is None:
                continue
            shaders = []
            for mp in o.read_typetree().get("m_Materials") or []:
                rm = b.resolve(csf, mp)
                if rm is not None:
                    shaders.append(shader_for(entry, rm[1].read_typetree().get("m_Name", "?")))
            notes.extend(shading_normal_notes(b, csf, o, n, shaders))
            for mp in o.read_typetree().get("m_Materials") or []:
                r = b.resolve(csf, mp)
                if r is None or (r[0].name, r[1].path_id) in seen:
                    continue
                seen.add((r[0].name, r[1].path_id))
                msf, mo = r
                mt = mo.read_typetree()
                mname = mt.get("m_Name", "?")
                texs = {}
                for slot, te in (mt.get("m_SavedProperties") or {}).get("m_TexEnvs") or []:
                    ptr = te.get("m_Texture") or {}
                    if not ptr.get("m_PathID"):
                        continue
                    if b.resolve(msf, ptr) is not None:
                        texs[slot] = True
                        continue
                    try:
                        cab = msf.externals[ptr["m_FileID"] - 1].path.replace("\\", "/").rsplit("/", 1)[-1].lower()
                    except (IndexError, KeyError):
                        cab = "?"
                    if others is None:
                        others = {f: _cab_names(p) for f, p in (other_bundles or {}).items()}
                    where = [f for f, cabs in others.items() if cab in cabs]
                    errs.append("材质 %s 的贴图 %s 不在这个包里（在 %s）：运行时引用是断的，材质显示成缺省白色。每个包要自带它的材质用到的贴图"
                                "（打包时不要给贴图单独设 AssetBundle 名，也不要让几个包共用一张贴图资源）" % (
                                    mname, slot, ("模型目录的另一个包 " + where[0]) if where else "别的包 " + cab))
                    texs[slot] = False
                if shader_for(entry, mname).startswith(MOD_SHADER_PREFIX):
                    continue
                notes.extend(material_value_notes(b, msf, mt, _renderer_uvs(b, csf, o, n), entry))
                if texs.get("_MainTex"):
                    continue
                alias = [f for f, to, tex in PROPERTY_MOVES if tex and to == "_MainTex" and texs.get(f)]
                if alias:
                    notes.append("材质 %s 的底色贴图在 %s 上、_MainTex 是空的：游戏角色 shader 只认 _MainTex。源 shader 随包打进来时加载器会搬过去"
                                 "（日志 shader-props moved=），用替身 shader 打的包搬不了、显示成白色——把贴图接到 _MainTex" % (mname, alias[0]))
                elif "_MainTex" not in texs:
                    notes.append("材质 %s 没有底色贴图（_MainTex 为空）：游戏里显示成纯 _Color 色（缺省白色）。有贴图的话接到 _MainTex"
                                 "（构建描述 materials[].textures 的槽名 / 身体规格的 texture）" % mname)
    return errs, notes


# ---------------------------------------------------------------- 整个英雄模型
def _body_checker():
    try:
        from . import herocheck_body
    except ModuleNotFoundError as e:
        if e.name and e.name.endswith("herocheck_body"):
            return None
        raise
    return getattr(herocheck_body, "check_body_prefab", None)


def check_hero_model(model_dir: str, doc: dict, career, notes: Optional[List[str]] = None) -> List[str]:
    """model.json（kind hero）的 bundles：每个文件、每个 role 调对应检查。返回错误清单（只含真错误）；notes 给了就把提示追加进去。"""
    errs: List[str] = []
    present = {}
    for bd in doc.get("bundles") or []:
        f = bd.get("file")
        if f and os.path.isfile(os.path.join(model_dir, f)):
            present[f] = os.path.join(model_dir, f)
    hand = doc.get("hand") or {}
    states = list(hand.get("states") or [])
    for key in ("default", "form_idle"):
        if hand.get(key) and hand[key] not in states:
            errs.append("model.json 的 hand.%s=%r 不在 hand.states 里" % (key, hand[key]))
    body = None
    body_loaded = False
    # 同一角色按登记顺序后面的覆盖前面的（加载器同一规则）：生效的技能手是最后一个文件存在、登记了 hand 的包；
    # 被覆盖的不会被用到，不按 hand.states 查缺状态（作者自己的手臂可以多提供技能里标了 optional 的状态，示例手臂不必有）
    hand_at = [i for i, bd in enumerate(doc.get("bundles") or [])
               if HAND_ROLE in (bd.get("prefabs") or {}) and bd.get("file") and bd["file"] in present]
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
            me, mn = check_materials(path, prefab, bd, {k: v for k, v in present.items() if k != f})
            errs.extend("%s[%s]: %s" % (f, prefab, e) for e in me)
            if notes is not None:
                notes.extend("%s[%s]: %s" % (f, prefab, n) for n in mn)
            if role == HAND_ROLE:
                if not states:
                    errs.append("%s: model.json 没有 hand.states，没法核对技能手的 controller" % f)
                effective = not hand_at or i == hand_at[-1]
                errs.extend("%s[%s]: %s" % (f, prefab, e) for e in check_hand_bundle(path, prefab, career, states if effective else [], bd.get("hand_rig")))
                continue
            if not body_loaded:
                body, body_loaded = _body_checker(), True
            if body is not None:
                errs.extend("%s[%s]: %s" % (f, prefab, e) for e in body(path, role, prefab))
    return errs
