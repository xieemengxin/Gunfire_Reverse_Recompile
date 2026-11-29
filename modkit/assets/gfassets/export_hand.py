"""导出一个英雄的第一人称技能手（modeldata.HandModelFile = res/characters/hero/<N>/<N>），给做新英雄手臂的人当起点。

产出目录（不是可直接打包的模型目录，英雄的 model.json 由作者自己写）：
  skeleton.json         完整骨架描述：全部节点（相对根的路径、父、Unity 局部 TRS、层、是否 Bip 骨）、挂点（SimLineStart 等）、
                        左右手臂 SkinnedMeshRenderer 的骨骼顺序与 rootBone、根上的组件与脚本字段、Animator 的状态与 clip
  poses.json            参考姿态（每根骨的 Unity 局部 TRS）：hide = controller 默认状态（藏手，如 101_default）t=0；
                        ready = 举手的静止姿态（所有技能手 controller 都有的 52009_charge 状态的 clip，101 上是 112_skill_pre_loop_0）t=0；
                        clips = controller 里每个 clip 的 t=0
  blender_skeleton.py   Blender 起始脚本：按 skeleton.json 建同名、同层级、关节位置一致的 armature（Blender 里用"自然"的骨骼朝向），
                        并带 FBX 导出（固定参数、自动加 0Rest 静止 take）与 Unity<->Blender 姿态换算
  meshes/*.glb          原版手臂网格（参照）
  textures/*.png        原版贴图（参照）
  reference/            预制体层级、controller / clip 清单、.anim、manifest.json、model_export.json（武器式的贴图/网格清单，仅供参考）
通用部分见 export_core.py。
"""
from __future__ import annotations

import json
import os
import posixpath
import shutil
import struct
from typing import Dict, List, Optional

from . import export_core, handskel
from .export_core import get_tree, parse_mono_header

HERO_DIR = "res/characters/hero/%s"
SKELETON_FORMAT = 1
READY_STATE = "52009_charge"      # 所有技能手 controller 都有的举手静止姿态（赛季技能"连城激光"的蓄力状态）
TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "blender_hand_skeleton.py")


def _pptrs(raw: bytes, p: int, n: int):
    out = []
    for _ in range(n):
        fid, pid = struct.unpack_from("<iq", raw, p)
        out.append({"m_FileID": fid, "m_PathID": pid})
        p += 12
    return out, p


def parse_skill_hand_controller(raw: bytes) -> List[dict]:
    """SkillHandController 的序列化数据（dump.cs: SimLineStart, SimLineMid, ThrowLineStart, ThrowLineMid, Sheild_1314，都是 Transform）。"""
    h = parse_mono_header(raw)
    p = h["total"] - h["data_size"]
    refs, _ = _pptrs(raw, p, 5)
    return refs


SKILL_HAND_FIELDS = ("SimLineStart", "SimLineMid", "ThrowLineStart", "ThrowLineMid", "Sheild_1314")


def parse_material_ctrl(raw: bytes) -> dict:
    """MaterialCtrl：renderList(GameObject[]) matList(Material[]) fresnelAnimCurve outlineAnimCurve OutLineInfluence isOctopusSet
    dissolveAmount NoElementEffects(int[]) DefaultAlpha。AnimationCurve = 关键帧数 + 每帧 7 个 4 字节 + 3 个 int。"""
    h = parse_mono_header(raw)
    p = h["total"] - h["data_size"]
    (n,) = struct.unpack_from("<i", raw, p)
    render, p = _pptrs(raw, p + 4, n)
    (n,) = struct.unpack_from("<i", raw, p)
    mats, p = _pptrs(raw, p + 4, n)
    curves = []
    for _ in range(2):
        (k,) = struct.unpack_from("<i", raw, p)
        curves.append(k)
        p += 4 + k * 28 + 12
    outline, = struct.unpack_from("<f", raw, p)
    p += 4
    octo = raw[p]
    p += 4
    dissolve, = struct.unpack_from("<f", raw, p)
    p += 4
    (n,) = struct.unpack_from("<i", raw, p)
    effects = list(struct.unpack_from("<%di" % n, raw, p + 4))
    p += 4 + 4 * n
    alpha, = struct.unpack_from("<f", raw, p)
    p += 4
    if p != len(raw):
        raise ValueError("MaterialCtrl 字段长度不符：读到 %d / %d 字节" % (p, len(raw)))
    return {"renderList": render, "matList": mats, "curve_keys": curves, "OutLineInfluence": outline,
            "isOctopusSet": bool(octo), "dissolveAmount": dissolve, "NoElementEffects": effects, "DefaultAlpha": alpha}


def state_clips(tr: dict, clip_names: List[Optional[str]]) -> List[dict]:
    """AnimatorController 每层每个状态播放的 clip：[{layer, state, clip, default}]（混合树取第一个 clip）。"""
    d = lambda x: x.get("data", x) if isinstance(x, dict) else x  # noqa: E731
    tos = {int(h): n for h, n in tr.get("m_TOS", [])}
    ctrl = tr["m_Controller"]
    out = []
    for li, layer in enumerate(ctrl["m_LayerArray"]):
        ld = d(layer)
        sm = d(ctrl["m_StateMachineArray"][ld["m_StateMachineIndex"]])
        for si, s in enumerate(sm["m_StateConstantArray"]):
            sd = d(s)
            clips = [clip_names[d(nd)["m_ClipID"]] for tree in sd["m_BlendTreeConstantArray"] for nd in d(tree)["m_NodeArray"]
                     if 0 <= d(nd)["m_ClipID"] < len(clip_names)]
            out.append({"layer": li, "state": tos.get(sd["m_NameID"], "hash:%s" % sd["m_NameID"]),
                        "clip": clips[0] if clips else None, "default": si == sm["m_DefaultState"],
                        "speed": float(sd.get("m_Speed", 1.0)), "loop": bool(sd.get("m_Loop", False))})
    return out


class Exporter(export_core.Exporter):
    KIND = "技能手"
    LOCATORS = False

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.mono_fields: Dict[str, dict] = {}        # 脚本类名 -> 解析出的字段（只认技能手上的两个脚本）

    def prefab_dirs(self) -> List[str]:
        return [HERO_DIR % self.model]

    def want_prefab(self, norm: str) -> bool:
        return posixpath.basename(norm) == self.model

    def _mono(self, sf, o) -> dict:
        d = super()._mono(sf, o)
        cls = (d.get("script") or {}).get("class")
        raw = o.get_raw_data()
        try:
            if cls == "SkillHandController":
                refs = parse_skill_hand_controller(raw)
                d["fields"] = {k: self._transform_path(sf, r) for k, r in zip(SKILL_HAND_FIELDS, refs)}
            elif cls == "MaterialCtrl":
                mc = parse_material_ctrl(raw)
                mc["renderList"] = [self.store.name_of(sf, r) for r in mc["renderList"]]
                mc["matList"] = [self.store.name_of(sf, r) for r in mc["matList"]]
                d["fields"] = mc
        except Exception as e:
            self.store.problem("脚本 %s 的字段解析失败: %s: %s" % (cls, type(e).__name__, e))
        if cls and "fields" in d:
            self.mono_fields.setdefault(cls, d["fields"])
        return d

    # ---------------------------------------------------------------- 技能手专有产物
    def _controller_tree(self, key: str):
        bname, pid = key.rsplit(":", 1)
        env = self.store.load_bundle(bname)
        for sf in env.cabs.values():
            o = getattr(sf, "objects", {}).get(int(pid))
            if o is not None:
                return sf, o
        return None

    def hand_documents(self):
        tree = self.prefab_trees.get(self.model) or next(iter(self.prefab_trees.values()))
        nodes = handskel.tree_to_nodes(tree)
        root_comps = tree["components"]
        renderers: Dict[str, dict] = {}
        rp = tree["path"]
        rel = lambda p: p[len(rp) + 1:] if p and p.startswith(rp + "/") else p  # noqa: E731
        node_of = {n["path"]: n for n in nodes}
        for n in hierarchy_walk(tree):
            for c in n["components"]:
                if c["type"] == "SkinnedMeshRenderer":
                    r = rel(n["path"])
                    renderers[n["name"]] = {"node": r, "direct_child": node_of[r]["parent"] == "",
                                            "bones": [rel(b) for b in c.get("bones") or []],
                                            "root_bone": rel(c.get("root_bone")), "mesh": c.get("mesh"),
                                            "materials": c.get("materials"), "enabled": c.get("enabled", True),
                                            "glb": None}
        for rec in self.meshes.values():
            for name, r in renderers.items():
                if rec.get("name") == r["mesh"] and rec.get("glb"):
                    r["glb"] = rec["glb"]
        attach = [n["path"] for n in nodes if not n["bone"] and n["path"] not in {r["node"] for r in renderers.values()}
                  and not any(n["path"].startswith(r["node"] + "/") for r in renderers.values())]
        animator = next((c for c in root_comps if c["type"] == "Animator"), None)
        states: List[dict] = []
        if animator and animator.get("controller_key"):
            r = self._controller_tree(animator["controller_key"])
            if r:
                sf, co = r
                ctr = get_tree(co)
                names = [self.store.name_of(sf, c) for c in ctr.get("m_AnimationClips", [])]
                states = state_clips(ctr, names)
        clips = {}
        for c in self.clip_objs.values():
            clips.setdefault(c.name, c)
        bones = [n for n in nodes if n["bone"]]
        missing = [n["name"] for n in bones if n["name"] not in handskel.WEAPON_FPP_BONE_SET]
        if missing:
            self.store.problem("技能手骨架里有武器骨架名单之外的骨: %s" % ", ".join(missing))
        comps = []
        for c in root_comps:
            cc = {k: v for k, v in c.items() if k in ("type", "controller", "avatar", "script", "fields", "name")}
            if (c.get("script") or {}).get("class") == "SkillHandController" and isinstance(c.get("fields"), dict):
                cc["fields"] = {k: rel(v) if v else None for k, v in c["fields"].items()}
            comps.append(cc)
        skel = {
            "format": SKELETON_FORMAT, "model": self.model, "root": tree["name"],
            "nodes": nodes, "attach": attach, "renderers": renderers,
            "components": comps,
            "animator": {"controller": animator.get("controller") if animator else None,
                         "avatar": animator.get("avatar") if animator else None, "states": states},
            "weapon_bones": list(handskel.WEAPON_FPP_BONES),
        }
        poses = {"format": SKELETON_FORMAT, "model": self.model, "poses": {}, "clips": {}}
        default = next((s for s in states if s["layer"] == 0 and s["default"]), None)
        ready = next((s for s in states if s["state"] == READY_STATE and s["clip"]), None)
        if ready is None:
            ready = next((s for s in states if s["layer"] == 0 and not s["default"] and s["clip"]), None)
        for key, st in (("hide", default), ("ready", ready)):
            if st and st["clip"] in clips:
                poses["poses"][key] = {"state": st["state"], "clip": st["clip"], "time": 0.0,
                                       "locals": handskel.full_locals(nodes, handskel.sample_locals(clips[st["clip"]], 0.0))}
            else:
                self.store.problem("取不到参考姿态 %s（controller 里没有对应状态或 clip）" % key)
        for name in sorted({s["clip"] for s in states if s["clip"]}):
            c = clips.get(name)
            if c is None:
                continue
            poses["clips"][name] = {"length": c.length, "states": [s["state"] for s in states if s["clip"] == name],
                                    "t0": handskel.full_locals(nodes, handskel.sample_locals(c, 0.0))}
        return skel, poses

    def write_outputs(self, resources, prefab_results, icon) -> dict:
        man = super().write_outputs(resources, prefab_results, icon)
        mj = os.path.join(self.out, "model.json")
        if os.path.exists(mj):           # 武器式的 model.json 对英雄没有意义，只留作参考
            os.replace(mj, os.path.join(self.ref, "model_export.json"))
        skel, poses = self.hand_documents()
        with open(os.path.join(self.out, "skeleton.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(skel, f, ensure_ascii=False, indent=1)
        with open(os.path.join(self.out, "poses.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(poses, f, ensure_ascii=False, indent=1)
        shutil.copyfile(TEMPLATE, os.path.join(self.out, "blender_skeleton.py"))
        man["hand"] = {"skeleton": "skeleton.json", "poses": sorted(poses["poses"]), "renderers": sorted(skel["renderers"]),
                       "attach": skel["attach"], "states": [s["state"] for s in skel["animator"]["states"]]}
        man["problems"] = self.store.problems
        with open(os.path.join(self.ref, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(man, f, ensure_ascii=False, indent=1)
        return man


def hierarchy_walk(n: dict):
    yield n
    for c in n["children"]:
        yield from hierarchy_walk(c)


def run(model: str, outdir: str, index_path: str, cache_dir: str) -> int:
    return export_core.run_export(Exporter, model, outdir, index_path, cache_dir)
