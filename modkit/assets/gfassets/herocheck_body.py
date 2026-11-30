"""离线核对英雄第三人称身体 / 展示模型的资源包（GFModHeroBodyBuild.cs 打的包）是否满足游戏代码的硬要求。

check_body_prefab(bundle_path, role, prefab_name) -> 错误清单（空 = 通过）。role：
  teammate    队友 / 本地 TPSModel（NewPlayerObject.CreateModel 实例化 TeamModelFile）：
              OC3rdPlayer.InitTransCom 递归按名找 "Bip001 Prop1" / "Bip001 Prop2" / "Bip001 Head" / "Bip001"，
              GetComponent<MaterialCtrl/Animator>；OC3rdMove 取 AnimCtrl、CapsuleCollider、Find("LookRoot")；TeamIcon 挂名字标记。
              根 layer 13、tag 20022（游戏 TagManager 的 "Third person"）。
  body        组队大厅 / 赛季页（ModelFile）：根上要有 CapsuleCollider（读 height）与 Animator。
  show        结算（GalleryModelFile）：WarEndPanel.ShowModelOnWarEnd 取 GetChild(0) 的 Animator 设 Trigger Win / Lose。
  show_home / selecthome   主界面 / 选人：单状态循环即可（根或第 0 个子节点上有 Animator，默认状态有动作）。
所有角色还检查：Animator 的 controller 默认状态有动作（能站立）；controller 用到的每个 clip 的每条曲线路径都能在
Animator 节点下找到；每个 SkinnedMeshRenderer 的 bindpose 与预制体默认姿势自洽、权重合法。

读包用 UnityPy（包是 Unity 2018.4 原样输出，没有游戏包的 50 字节前缀）。read_prefab() 也给预览脚本用。
"""
from __future__ import annotations

import math
import json
import zlib
from typing import Dict, List, Optional, Sequence

from . import animclip
from .glb import mat_apply_point as mat_apply

ROLES = ("teammate", "body", "show", "show_home", "selecthome")
TEAMMATE_LAYER = 13
TEAMMATE_TAG = 20022
TEAMMATE_BONES = ("Bip001 Prop1", "Bip001 Prop2", "Bip001 Head", "Bip001")
TEAMMATE_ROOT_COMPONENTS = ("Animator", "AnimCtrl", "MaterialCtrl", "CapsuleCollider")
TEAMMATE_PARAMS = {"IsMove": 4, "Fire": 9, "MoveDir": 1, "Speed": 1, "WeaponType": 3, "Reload": 9, "IsDW": 4, "Down": 9,
                   "ReliveHelp": 9, "Die": 9, "Help": 9, "ReliveDiamond": 9, "Throw": 9, "MoveDirX": 1, "MoveDirY": 1,
                   "Rescuing": 4, "SKill": 9, "IsAlive": 4, "Fire1": 9, "Fire2": 9, "Fire3": 9, "ForceShot": 9,
                   "ForceSaving": 4, "Hurricane": 9, "Saving": 9, "IsPulling": 4, "Fire01": 9, "Fire02": 9, "Fire03": 9,
                   "Jump": 4, "ShotCnt": 3}
PTYPE = {1: "Float", 3: "Int", 4: "Bool", 9: "Trigger"}
BINDPOSE_TOL = 1e-3
FOOT_JOINTS = ("Bip001 L Foot", "Bip001 R Foot", "Bip001 L Toe0", "Bip001 R Toe0")
TOE_JOINTS = ("Bip001 L Toe0", "Bip001 R Toe0")
SELECT_FEET_TOL = 0.05     # 选人：脚点离根原点（米）
SELECT_YAW_TOL = 5.0       # 选人：头朝向偏离 +Z（度）


# ---------------------------------------------------------------- 4x4（行主序 16 元）
def mat_mul(a: Sequence[float], b: Sequence[float]) -> List[float]:
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]


def mat_trs(p: Sequence[float], q: Sequence[float], s: Sequence[float]) -> List[float]:
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    R = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [R[0][0] * s[0], R[0][1] * s[1], R[0][2] * s[2], p[0],
            R[1][0] * s[0], R[1][1] * s[1], R[1][2] * s[2], p[1],
            R[2][0] * s[0], R[2][1] * s[1], R[2][2] * s[2], p[2],
            0.0, 0.0, 0.0, 1.0]


# ---------------------------------------------------------------- 读包
def _v(d: dict, keys: str) -> List[float]:
    return [float(d[k]) for k in keys]


def _ptr_id(p) -> int:
    return int(p["m_PathID"]) if isinstance(p, dict) else int(p.path_id)


def _decode_controller(tr: dict, clip_objs: List[Optional[animclip.Clip]]) -> dict:
    d = lambda x: x.get("data", x) if isinstance(x, dict) else x  # noqa: E731
    tos = {int(h): n for h, n in tr.get("m_TOS", [])}
    ctrl = tr["m_Controller"]
    vals = d(ctrl["m_Values"])["m_ValueArray"]
    dv = d(ctrl["m_DefaultValues"])
    params = {}
    for v in vals:
        t = v["m_Type"]
        pool = {1: "m_FloatValues", 3: "m_IntValues", 4: "m_BoolValues", 9: "m_BoolValues"}.get(t)
        default = dv[pool][v["m_Index"]] if pool and v["m_Index"] < len(dv[pool]) else None
        params[tos.get(int(v["m_ID"]), "hash:%d" % v["m_ID"])] = {"type": t, "default": default}
    layers = []
    sms = ctrl["m_StateMachineArray"]
    for layer in ctrl["m_LayerArray"]:
        ld = d(layer)
        sm = d(sms[ld["m_StateMachineIndex"]])
        states = []
        for s in sm["m_StateConstantArray"]:
            sd = d(s)
            motions = []
            for bt in sd["m_BlendTreeConstantArray"]:
                for n in d(bt)["m_NodeArray"]:
                    nd = d(n)
                    cid = nd.get("m_ClipID", 0xFFFFFFFF)
                    if not nd.get("m_ChildIndices") and cid != 0xFFFFFFFF and 0 <= cid < len(clip_objs):
                        motions.append(cid)
            states.append({"name": tos.get(int(sd["m_NameID"]), "hash:%d" % sd["m_NameID"]), "clips": motions})
        layers.append({"name": tos.get(int(ld["m_Binding"])), "default_state": int(sm["m_DefaultState"]), "states": states})
    return {"params": params, "layers": layers, "clips": clip_objs}


def read_prefab(bundle_path: str, prefab_name: str) -> dict:
    """包里地址为 prefab_name 的预制体 -> {root: 节点树, nodes: {路径: 节点}, animators: [...], smrs: [...]}。
    节点：name/path（相对根，根为 ""）/layer/tag/local(pos,rot,scale)/components[{type, class}]/children。"""
    import UnityPy
    from . import meshdata

    env = UnityPy.load(bundle_path)
    cont = {}
    for o in env.objects:
        if o.type.name == "AssetBundle":
            for path, info in o.read_typetree()["m_Container"]:
                cont[path.lower()] = (o.assets_file, info["asset"]["m_PathID"])
    key = prefab_name.lower()
    if key not in cont:
        raise KeyError("包里没有地址 %s（有：%s）" % (prefab_name, ", ".join(sorted(cont))))
    sf, gid = cont[key]
    objs = sf.objects
    script_names: Dict[int, str] = {}

    def script_class(mb_tree) -> str:
        sid = _ptr_id(mb_tree["m_Script"])
        if sid not in script_names:
            so = objs.get(sid)
            script_names[sid] = so.read_typetree().get("m_ClassName", "?") if so is not None else "?"
        return script_names[sid]

    nodes: Dict[str, dict] = {}
    animators, smrs = [], []
    clip_cache: Dict[int, animclip.Clip] = {}
    tid_path: Dict[int, str] = {}
    go_path: Dict[int, str] = {}

    def build(go_id: int, prefix: Optional[str]) -> dict:
        gt = objs[go_id].read_typetree()
        name = gt["m_Name"]
        path = "" if prefix is None else (name if prefix == "" else prefix + "/" + name)
        comps, tr = [], None
        for c in gt["m_Component"]:
            co = objs[_ptr_id(c["component"])]
            if co.type.name in ("Transform", "RectTransform"):
                tr = co.read_typetree()
                tid_path[co.path_id] = path
                continue
            ent = {"type": co.type.name, "path_id": co.path_id}
            if co.type.name == "MonoBehaviour":
                try:
                    t = co.read_typetree()
                    ent["class"] = script_class(t)
                    ent["data"] = t
                except Exception as e:  # 没有 typetree
                    ent["class"] = "?"
                    ent["error"] = str(e)
            comps.append(ent)
        go_path[go_id] = path
        node = {"name": name, "path": path, "layer": int(gt["m_Layer"]), "tag": int(gt["m_Tag"]),
                "active": bool(gt["m_IsActive"]),
                "local": {"position": _v(tr["m_LocalPosition"], "xyz"), "rotation": _v(tr["m_LocalRotation"], "xyzw"),
                          "scale": _v(tr["m_LocalScale"], "xyz")},
                "components": comps, "children": []}
        nodes[path] = node
        for ch in tr["m_Children"]:
            cgo = objs[_ptr_id(ch)].read_typetree()["m_GameObject"]
            node["children"].append(build(_ptr_id(cgo), path))
        return node

    root = build(gid, None)

    for path, node in nodes.items():
        for c in node["components"]:
            o = objs[c["path_id"]]
            if c["type"] == "Animator":
                t = o.read_typetree()
                cid = _ptr_id(t["m_Controller"])
                ent = {"node": path, "controller": None, "avatar": _ptr_id(t["m_Avatar"]) != 0}
                if cid:
                    ct = objs[cid].read_typetree()
                    clips = []
                    for cp in ct["m_AnimationClips"]:
                        pid = _ptr_id(cp)
                        if pid not in clip_cache:
                            ctr = objs[pid].read_typetree()
                            clip_cache[pid] = animclip.decode_clip(ctr)
                        clips.append(clip_cache[pid])
                    ent["controller"] = _decode_controller(ct, clips)
                    ent["controller"]["name"] = ct["m_Name"]
                animators.append(ent)
            elif c["type"] == "SkinnedMeshRenderer":
                t = o.read_typetree()
                mid = _ptr_id(t["m_Mesh"])
                md = meshdata.from_unity_mesh(objs[mid].read()) if mid else None
                smrs.append({"node": path, "bones": [tid_path.get(_ptr_id(b)) for b in t["m_Bones"]],
                             "root_bone": tid_path.get(_ptr_id(t["m_RootBone"])),
                             "materials": [_ptr_id(m) for m in t["m_Materials"]], "mesh": md})
    # MonoBehaviour 里的 GameObject / Transform 引用 -> 节点路径（只解析本包内的）
    for node in nodes.values():
        for c in node["components"]:
            if "data" in c:
                c["refs"] = _refs(c["data"], go_path, tid_path)
    result = {"root": root, "nodes": nodes, "animators": animators, "smrs": smrs}
    if "gfmod_skeleton_contract" in cont:
        csf, cid = cont["gfmod_skeleton_contract"]
        result["skeleton_contract"] = json.loads(csf.objects[cid].read().m_Script)
    return result


def _refs(data, go_path, tid_path) -> Dict[str, object]:
    out = {}
    for k, v in data.items():
        if isinstance(v, dict) and "m_PathID" in v:
            pid = int(v["m_PathID"])
            out[k] = go_path.get(pid, tid_path.get(pid)) if pid else None
        elif isinstance(v, list) and v and isinstance(v[0], dict) and "m_PathID" in v[0]:
            out[k] = [go_path.get(int(x["m_PathID"]), tid_path.get(int(x["m_PathID"]))) for x in v]
    return out


def world_matrices(root: dict, overrides: Optional[Dict[str, dict]] = None, base: str = "") -> Dict[str, List[float]]:
    """节点路径 -> 相对预制体根的世界矩阵。overrides：{相对 base 节点的路径: {position/rotation/scale}}（clip 采样结果）。"""
    out: Dict[str, List[float]] = {}
    ov = overrides or {}

    def rec(n: dict, parent: Optional[List[float]]):
        L = n["local"]
        rel = n["path"][len(base) + 1:] if base and n["path"].startswith(base + "/") else (n["path"] if not base else None)
        o = ov.get(rel) if rel is not None else None
        p, q, s = L["position"], L["rotation"], L["scale"]
        if o:
            p, q, s = o.get("position", p), o.get("rotation", q), o.get("scale", s)
        M = mat_trs(p, q, s)
        W = M if parent is None else mat_mul(parent, M)
        out[n["path"]] = W
        for c in n["children"]:
            rec(c, W)
    rec(root, None)
    return out


def stance_of(W: Dict[str, List[float]], rest_toe: float):
    """世界矩阵表 -> (脚点, 头朝向 yaw 度)。脚点 = 双脚踝与双脚趾关节的水平中点、地面高度（最低脚趾关节 - 绑定姿势脚趾离地高度）；
    朝向 = 头骨局部 +Y（Biped 模板绑定姿势里是角色正前方）在水平面上的方向，yaw = atan2(x, z)（0 = +Z）。"""
    by = {p.rsplit("/", 1)[-1]: M for p, M in W.items()}
    fs = [by[n] for n in FOOT_JOINTS]
    x = sum(M[3] for M in fs) / len(fs)
    z = sum(M[11] for M in fs) / len(fs)
    y = min(by[n][7] for n in TOE_JOINTS) - rest_toe
    H = by["Bip001 Head"]
    return [x, y, z], math.degrees(math.atan2(H[1], H[9]))


def default_clip(an: dict):
    """Animator 第 0 层默认状态的第一个 clip（混合树取第一个子 clip）。"""
    ctrl = an.get("controller")
    if not ctrl or not ctrl["layers"]:
        return None
    l0 = ctrl["layers"][0]
    st = l0["states"][l0["default_state"]] if 0 <= l0["default_state"] < len(l0["states"]) else None
    return ctrl["clips"][st["clips"][0]] if st and st["clips"] else None


def prefab_stance(pf: dict, t: float = 0.0):
    """预制体用自己 Animator 默认状态的 clip（时刻 t）时，角色在预制体父节点坐标里的站位 (脚点, 头朝向 yaw)。"""
    an = pf["animators"][0]
    base = an["node"]
    rel = {}
    for p in pf["nodes"]:
        r = p if base == "" else (p[len(base) + 1:] if p.startswith(base + "/") else None)
        if r:
            rel[zlib.crc32(r.encode("utf-8")) & 0xFFFFFFFF] = r
    ov: Dict[str, dict] = {}
    clip = default_clip(an)
    if clip is not None:
        for c in clip.curves:
            r = rel.get(c.path_hash)
            if r is not None and c.type_id == animclip.TYPE_TRANSFORM and c.kind in ("position", "rotation", "scale"):
                ov.setdefault(r, {})[c.kind] = animclip.sample_curve(c, t)
    rest = world_matrices(pf["root"])
    anim_w = rest[base]
    inv_y = lambda M: M[7] - anim_w[7]  # noqa: E731  绑定姿势下脚趾离 Animator 节点所在地面的高度
    rest_toe = min(inv_y(M) for p, M in rest.items() if p.rsplit("/", 1)[-1] in TOE_JOINTS)
    return stance_of(world_matrices(pf["root"], ov, base), rest_toe)


def find_by_name(root: dict, name: str) -> Optional[dict]:
    """Transform 递归按名找（深度优先，自身先）。"""
    if root["name"] == name:
        return root
    for c in root["children"]:
        r = find_by_name(c, name)
        if r is not None:
            return r
    return None


def _classes(node: dict) -> List[str]:
    return [c.get("class") if c["type"] == "MonoBehaviour" else c["type"] for c in node["components"]]


def _comp(node: dict, cls: str) -> Optional[dict]:
    for c in node["components"]:
        if (c.get("class") if c["type"] == "MonoBehaviour" else c["type"]) == cls:
            return c
    return None


# ---------------------------------------------------------------- 核对
def _check_smr(pf: dict, smr: dict) -> List[str]:
    errs = []
    md = smr["mesh"]
    nm = smr["node"]
    if md is None or not md["positions"]:
        return ["%s：SkinnedMeshRenderer 没有网格或网格没有顶点" % nm]
    nb = len(smr["bones"])
    if any(b is None for b in smr["bones"]):
        errs.append("%s：bones 里有不在本预制体里的引用" % nm)
    if len(md["bones"]) != nb:
        errs.append("%s：bindpose 数 %d 与 bones 数 %d 不一致" % (nm, len(md["bones"]), nb))
        return errs
    if md["bone_indices"] is None:
        errs.append("%s：网格没有蒙皮权重" % nm)
        return errs
    W = world_matrices(pf["root"])
    smr_w = W[smr["node"]]
    worst, worst_bone = 0.0, None
    for i, bp in enumerate(md["bones"]):
        bpath = smr["bones"][i]
        if bpath is None:
            continue
        prod = mat_mul(W[bpath], bp["bindpose"])
        d = max(abs(a - b) for a, b in zip(prod, smr_w))
        if d > worst:
            worst, worst_bone = d, bpath
    if worst > BINDPOSE_TOL:
        errs.append("%s：bindpose 与预制体默认姿势不自洽（最大偏差 %.4g，骨 %s）" % (nm, worst, worst_bone))
    bad_idx = sum(1 for v in md["bone_indices"] if any(i < 0 or i >= nb for i in v))
    bad_w = sum(1 for v in md["bone_weights"] if abs(sum(v) - 1.0) > 1e-3 or any(w < -1e-6 for w in v))
    if bad_idx:
        errs.append("%s：%d 个顶点的骨序号越界" % (nm, bad_idx))
    if bad_w:
        errs.append("%s：%d 个顶点的权重和不为 1" % (nm, bad_w))
    return errs


def _check_animator(pf: dict, an: dict, label: str) -> List[str]:
    errs = []
    ctrl = an["controller"]
    if ctrl is None:
        return ["%s：Animator 没有 controller" % label]
    base = an["node"]
    rel = set()
    for p in pf["nodes"]:
        if base == "":
            rel.add(p)
        elif p == base:
            rel.add("")
        elif p.startswith(base + "/"):
            rel.add(p[len(base) + 1:])
    hashes = {zlib.crc32(p.encode("utf-8")) & 0xFFFFFFFF: p for p in rel}
    hashes[0] = ""
    for clip in ctrl["clips"]:
        miss = sorted({c.path_hash for c in clip.curves if c.path_hash not in hashes})
        if miss:
            errs.append("%s：clip %s 有 %d 条曲线的路径在 Animator 节点下不存在（哈希 %s…）"
                        % (label, clip.name, len(miss), ", ".join("%08x" % h for h in miss[:3])))
    if not ctrl["layers"]:
        errs.append("%s：controller 没有层" % label)
    else:
        l0 = ctrl["layers"][0]
        st = l0["states"][l0["default_state"]] if 0 <= l0["default_state"] < len(l0["states"]) else None
        if st is None or not st["clips"]:
            errs.append("%s：controller 第 0 层默认状态没有动作（会停在绑定姿势）" % label)
    return errs


def check_body_prefab(bundle_path: str, role: str, prefab_name: str) -> List[str]:
    if role not in ROLES:
        return ["未知角色 %r（应为 %s）" % (role, "/".join(ROLES))]
    try:
        pf = read_prefab(bundle_path, prefab_name)
    except Exception as e:
        return ["读包失败：%s: %s" % (type(e).__name__, e)]
    return check_prefab_data(pf, role, prefab_name)


def check_prefab_data(pf: dict, role: str, prefab_name: str) -> List[str]:
    errs: List[str] = []
    root = pf["root"]
    rc = _classes(root)
    label = prefab_name
    anims_by_node = {a["node"]: a for a in pf["animators"]}

    if role == "teammate":
        for nm in TEAMMATE_BONES:
            if find_by_name(root, nm) is None:
                errs.append("%s：缺节点 %s（OC3rdPlayer.InitTransCom 递归按名找）" % (label, nm))
        for nm in ("LookRoot", "TeamIcon"):
            if not any(c["name"] == nm for c in root["children"]):
                errs.append("%s：根下缺子节点 %s" % (label, nm))
        for cls in TEAMMATE_ROOT_COMPONENTS:
            if cls not in rc:
                errs.append("%s：根上缺组件 %s" % (label, cls))
        if root["layer"] != TEAMMATE_LAYER:
            errs.append("%s：根 layer %d（应为 %d）" % (label, root["layer"], TEAMMATE_LAYER))
        if root["tag"] != TEAMMATE_TAG:
            errs.append("%s：根 tag %d（应为 %d = \"Third person\"）" % (label, root["tag"], TEAMMATE_TAG))
        an = anims_by_node.get("")
        if an and an["controller"]:
            ps = an["controller"]["params"]
            for nm, t in TEAMMATE_PARAMS.items():
                if nm not in ps:
                    errs.append("%s：controller 缺参数 %s" % (label, nm))
                elif ps[nm]["type"] != t:
                    errs.append("%s：参数 %s 类型 %s（应为 %s）" % (label, nm, PTYPE.get(ps[nm]["type"]), PTYPE[t]))
            if "WeaponType" in ps and ps["WeaponType"]["default"] != 1201:
                errs.append("%s：WeaponType 默认 %s（应为 1201）" % (label, ps["WeaponType"]["default"]))
            if "IsAlive" in ps and not ps["IsAlive"]["default"]:
                errs.append("%s：IsAlive 默认应为 true（否则一进来就倒地）" % label)
        ac = _comp(root, "AnimCtrl")
        if ac is not None:
            center = ac.get("refs", {}).get("Center")
            if center is None:
                errs.append("%s：AnimCtrl.Center 为空（游戏每帧会解引用）" % label)
            elif center not in pf["nodes"]:
                errs.append("%s：AnimCtrl.Center 不在预制体节点内: %s" % (label, center))
    if role in ("teammate", "body"):
        mc = _comp(root, "MaterialCtrl")
        if mc is None:
            errs.append("%s：根上缺 MaterialCtrl" % label)
        elif "refs" in mc:
            lst = set(p for p in (mc["refs"].get("renderList") or []) if p is not None)
            for s in pf["smrs"]:
                if s["node"] not in lst:
                    errs.append("%s：MaterialCtrl.renderList 没有身体渲染器 %s" % (label, s["node"]))
    if role == "body":
        if "CapsuleCollider" not in rc:
            errs.append("%s：根上缺 CapsuleCollider（组队大厅读 height）" % label)
        if "" not in anims_by_node:
            errs.append("%s：根上缺 Animator" % label)
    if role == "show":
        if not root["children"]:
            errs.append("%s：根下没有子节点（GetChild(0) 会越界）" % label)
        else:
            c0 = root["children"][0]["path"]
            an = anims_by_node.get(c0)
            if an is None:
                errs.append("%s：GetChild(0)（%s）上没有 Animator" % (label, c0))
            elif an["controller"]:
                ps = an["controller"]["params"]
                for nm in ("Win", "Lose"):
                    if ps.get(nm, {}).get("type") != 9:
                        errs.append("%s：GetChild(0) 的 controller 缺 Trigger %s" % (label, nm))
    if role == "selecthome":
        # 加载器自己建选人槽位，把预制体根放在脚点、朝向镜头：根（与带 Animator 的第 0 个子节点）必须是单位变换，
        # 角色用默认 clip 第 0 帧时脚点在根原点、脸朝 +Z
        nodes = [root] + ([root["children"][0]] if root["children"] and root["children"][0]["path"] in anims_by_node else [])
        for n in nodes:
            L = n["local"]
            d = max([abs(v) for v in L["position"]] + [abs(v) for v in L["rotation"][:3]] + [abs(abs(L["rotation"][3]) - 1)]
                    + [abs(v - 1) for v in L["scale"]])
            if d > 1e-4:
                errs.append("%s：%s 不是单位变换（选人槽位由加载器建）" % (label, n["path"] or "根"))
        if pf["animators"] and pf["smrs"]:
            feet, yaw = prefab_stance(pf)
            if max(abs(v) for v in feet) > SELECT_FEET_TOL:
                errs.append("%s：脚点 (%.3f, %.3f, %.3f) 不在根原点" % ((label,) + tuple(feet)))
            if abs(yaw) > SELECT_YAW_TOL:
                errs.append("%s：头朝向 yaw %.1f°，应朝根的 +Z" % (label, yaw))
    if role in ("teammate", "body", "selecthome") and "" not in anims_by_node:
        errs.append("%s：根上缺 Animator" % label)
    if role == "show_home" and not ("" in anims_by_node or (root["children"] and root["children"][0]["path"] in anims_by_node)):
        errs.append("%s：根和第 0 个子节点上都没有 Animator" % label)
    if not pf["animators"]:
        errs.append("%s：没有 Animator" % label)
    for an in pf["animators"]:
        errs += _check_animator(pf, an, "%s[%s]" % (label, an["node"] or "根"))
    if not pf["smrs"]:
        errs.append("%s：没有 SkinnedMeshRenderer" % label)
    for s in pf["smrs"]:
        errs += _check_smr(pf, s)
    contract = pf.get("skeleton_contract")
    if contract is not None:
        if contract.get("format") != 1 or contract.get("mode") != "retarget":
            errs.append("%s：骨架契约格式不正确" % label)
        else:
            names = {n["name"]: n for n in pf["nodes"].values()}
            if role == "teammate" and contract["center"] in names:
                ac = _comp(root, "AnimCtrl")
                if ac is not None and ac.get("refs", {}).get("Center") != names[contract["center"]]["path"]:
                    errs.append("%s：AnimCtrl.Center 没有指向构建契约的胸部挂点" % label)
            author_names = {n["name"] for n in contract["author_nodes"]}
            if contract["center"] not in names:
                errs.append("%s：缺胸部挂点 %s" % (label, contract["center"]))
            for original in contract["author_nodes"]:
                name = original["name"]
                n = names.get(name)
                if n is None:
                    errs.append("%s：缺作者骨 %s" % (label, name))
                    continue
                if n["path"] != original["path"] and not n["path"].endswith("/" + original["path"]):
                    errs.append("%s：作者骨 %s 的层级与构建契约不一致" % (label, name))
                local = n["local"]
                if any(max(abs(a - b) for a, b in zip(local[field], original[field])) > 1e-4 for field in ("position", "scale")) \
                        or abs(sum(a * b for a, b in zip(local["rotation"], original["rotation"]))) < 1 - 1e-5:
                    errs.append("%s：作者骨 %s 的静止变换与构建契约不一致" % (label, name))
            for socket in contract["sockets"]:
                n = names.get(socket["name"])
                if n is None:
                    errs.append("%s：缺构建期挂点 %s" % (label, socket["name"]))
                    continue
                parent = n["path"].rsplit("/", 1)[0] if "/" in n["path"] else ""
                expected = socket["parent"].rsplit("/", 1)[-1]
                actual = pf["nodes"][parent]["name"]
                if actual != expected:
                    errs.append("%s：挂点 %s 父节点 %s（应为 %s）" % (label, socket["name"], actual, expected))
                local = n["local"]
                if max(abs(a - b) for a, b in zip(local["position"], socket["position"])) > 1e-4:
                    errs.append("%s：挂点 %s 的位置与构建契约不一致" % (label, socket["name"]))
                dot = abs(sum(a * b for a, b in zip(local["rotation"], socket["rotation"])))
                if dot < 1 - 1e-5:
                    errs.append("%s：挂点 %s 的朝向与模板校准契约不一致" % (label, socket["name"]))
            for n in pf["nodes"].values():
                if n["name"] in author_names and "CapsuleCollider" in _classes(n):
                    errs.append("%s：作者骨 %s 上不能有 CapsuleCollider" % (label, n["name"]))
    return errs


def check_bundle(bundle_path: str, prefix: str) -> Dict[str, List[str]]:
    """五个角色一起核对：地址 = <prefix>_<role>。"""
    return {role: check_body_prefab(bundle_path, role, "%s_%s" % (prefix, role)) for role in ROLES}


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("用法: python3 -m gfassets.herocheck_body <包> <地址前缀，如 pugilist>")
        sys.exit(2)
    res = check_bundle(sys.argv[1], sys.argv[2])
    bad = 0
    for role, errs in res.items():
        print("%-11s %s" % (role, "OK" if not errs else "%d 个问题" % len(errs)))
        for e in errs:
            print("   - " + e)
        bad += len(errs)
    sys.exit(1 if bad else 0)
