"""怪物本体预制体（model.json 的 bundle.prefabs 里替换 ModelFile 的那个：写了 motion 的键是 motion 号，从零的模型是 body 角色）的离线核对：
游戏按组件 / 节点名 / 层与 tag / Animator 参数名认怪物，
不按骨架（约定与依据：modkit/docs/monster_modeling.md、modkit/docs/research/monster_custom_model.md 第 1、6 节）。

  check_prefab_data(pf, tag_manager, keep_ragdoll=True) -> (错误, 提示, 信息)   纯逻辑；pf 是 herocheck_body.read_prefab 的结果
  check_monster_prefab(bundle_path, prefab_name, keep_ragdoll=True)            读包（UnityPy）+ 读工程里游戏的 TagManager，再调上面那个

错误 = 实机会空引用或打不中（构建失败）；提示 = 对应的表现缺失（只提示）。信息 = 作者 controller 的 Trigger 参数与各状态所在的层，
gfmod build 用它核对 monster_anim 的 trigger / state（词表换成作者自己的 controller）。
tag / 层的名字表取 Unity 工程 ProjectSettings/TagManager.asset：它是游戏 TagManager 的拷贝（GFModAssets 工程换成游戏的 tag / layer 列表时放进去的），
作者用平台的工程打包，预制体里的 tag 序号与游戏一致。
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

TAG_MANAGER_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                "unity", "GFModAssets", "ProjectSettings", "TagManager.asset")

# Unity 内置 tag 的序号（每个工程都有）；自定义 tag 的序号 = 20000 + 在 TagManager.tags 里的下标（herobody.TAG_NAMES 同一约定）
BUILTIN_TAGS = {0: "Untagged", 1: "Respawn", 2: "Finish", 3: "EditorOnly", 5: "MainCamera", 6: "Player", 7: "GameController"}
CUSTOM_TAG_BASE = 20000

HIT_LAYER = "Monster"            # 命中碰撞体的层（11）：游戏射线掩码 0xC0111811 含它，2101 的命中胶囊都在这层（调研 1.4）
AIM_LAYER = "AimatCollider"      # aimat 的层（17）：辅助瞄准 / 吸附，不在射线掩码里
MOVE_LAYER = "MoveCollider"      # move 的层（15）：NMCom 取胶囊半径作移动半径
COLLIDERS = ("BoxCollider", "SphereCollider", "CapsuleCollider", "MeshCollider")
RENDERERS = ("SkinnedMeshRenderer", "MeshRenderer")

# Mon_Hit_Part.HPDict（IDA Mon_Hit_Part..cctor 0x1810ff850）：下标就是逻辑层的 MONSTER_PART_*（CL cl_cscommondef/cs_fight.py:700-727）
HIT_PART_TAGS = ("Monster_SpecialWeakness", "Untagged", "Monster_Weakness", "Monster_UpperLeft", "Monster_UpperRight", "Monster_UpperBody",
                 "Monster_UnderLeft", "Monster_UnderRight", "Monster_Shield", "Monster_Boom", "Monster_ElbowLeft", "Monster_ElbowRight",
                 "Monster_Stomach", "Monster_Hardness", "Monster_LeftGun", "Monster_RightGun", "Monster_PartAttach", "Monster_PartWeakness",
                 "Water", "Monster_PartHardness", "Monster_PartSeckill", "Barriar", "Flaw", "Weakness_Flaw", "EnergyShieldLeft",
                 "EnergyShieldRight", "S6ChallangePfShield")

ROOT_SHAKE = ("HitedShakeCtrl", "HeadShakeCtrl")   # OCHitedShake.HitedShake 两者都取不到时空引用（IDA 0x1807f5c00）
HP_NODE = "MonsterHp"            # 血条挂点：OCBloodBar.IsUpdatePos 每帧解引用（IDA 0x180e3d7d0）
SLAY_PART = "Bip001 Head"        # CreateNoColRagdoll 的缺省部位（RagdollModelFile / UnbalanceRagdollModelFile 非空时，IDA 0x181904170）
RESET_STATE = "DefaultResetState"

PTYPE = {1: "Float", 3: "Int", 4: "Bool", 9: "Trigger"}
# 游戏代码按名字设的 Animator 参数（调研 1.5；类型：1 Float / 4 Bool / 9 Trigger）。缺了只是对应动作不播（AnimCtrl.Awake 关了 logWarnings）
PARAMS = {"IsMove": 4, "Speed": 1, "MoveDir": 1, "MoveDirX": 1, "MoveDirY": 1, "Patrol": 4, "Run": 4, "Sprint": 4, "IsWarning": 4,
          "Jump": 4, "LightHit": 9, "HitWeakness": 9, "HitUpperBody": 9, "HitUpperLeft": 9, "HitUpperRight": 9, "HitUnderLeft": 9,
          "HitUnderRight": 9, "RepelBack": 9, "IsAlive": 4, "Die": 9}
TURN_PARAMS = {"Turn": 4, "TurnDir": 1}            # 只在 AnimCtrl.HasTurnParam = true 时设（TurnDirCtrl.SetTurnDir 0x181822d60）


def parse_tag_manager(text: str) -> Tuple[List[str], List[str]]:
    """TagManager.asset（Unity YAML）-> (tags, layers)。layers 保留空槽（下标就是层号）。"""
    tags: List[str] = []
    layers: List[str] = []
    cur = None
    for line in text.splitlines():
        s = line.rstrip()
        if s in ("  tags:", "  layers:"):
            cur = tags if s == "  tags:" else layers
            continue
        if cur is not None and s.startswith("  - "):
            cur.append(s[4:].strip())
        elif cur is not None and s == "  -":
            cur.append("")
        elif cur is not None and not s.startswith("  - "):
            cur = None
    return tags, layers


def load_tag_manager(path: str = TAG_MANAGER_PATH) -> Tuple[List[str], List[str]]:
    with open(path, encoding="utf-8") as f:
        return parse_tag_manager(f.read())


def tag_name(tag: int, tags: List[str]) -> Optional[str]:
    """预制体里的 tag 序号 -> 名字；不在游戏 TagManager 里返回 None。"""
    if tag in BUILTIN_TAGS:
        return BUILTIN_TAGS[tag]
    i = tag - CUSTOM_TAG_BASE
    return tags[i] if 0 <= i < len(tags) else None


def _walk(n: dict):
    yield n
    for c in n["children"]:
        yield from _walk(c)


def _classes(node: dict) -> List[str]:
    return [c.get("class") if c["type"] == "MonoBehaviour" else c["type"] for c in node["components"]]


def _comp(node: dict, cls: str) -> Optional[dict]:
    for c in node["components"]:
        if (c.get("class") if c["type"] == "MonoBehaviour" else c["type"]) == cls:
            return c
    return None


def _find(root: dict, name: str) -> Optional[dict]:
    """GOUtility.GetTransformByName 的找法：先找直接子节点，再深度优先找第一个同名节点。"""
    for c in root["children"]:
        if c["name"] == name:
            return c
    for n in _walk(root):
        if n is not root and n["name"] == name:
            return n
    return None


def _label(n: dict) -> str:
    return n["path"] or "<根>"


def controller_info(an: Optional[dict]) -> dict:
    """根上 Animator 的 controller -> {"triggers": [Trigger 参数], "params": {名字: 类型}, "states": {状态名: [层号]}, "layers": [层名]}。"""
    ctrl = (an or {}).get("controller")
    if not ctrl:
        return {"triggers": [], "params": {}, "states": {}, "layers": []}
    params = {k: v["type"] for k, v in ctrl["params"].items()}
    states: Dict[str, List[int]] = {}
    for i, layer in enumerate(ctrl["layers"]):
        for st in layer["states"]:
            states.setdefault(st["name"], [])
            if i not in states[st["name"]]:
                states[st["name"]].append(i)
    return {"triggers": sorted(k for k, t in params.items() if t == 9), "params": params, "states": states,
            "layers": [layer["name"] or "" for layer in ctrl["layers"]]}


def check_prefab_data(pf: dict, tag_manager: Tuple[List[str], List[str]], keep_ragdoll: bool = True) -> Tuple[List[str], List[str], dict]:
    tags, layers = tag_manager
    errs: List[str] = []
    notes: List[str] = []
    root = pf["root"]
    rc = _classes(root)
    hit_layer = layers.index(HIT_LAYER)
    aim_layer, move_layer = layers.index(AIM_LAYER), layers.index(MOVE_LAYER)

    # ---- 根上的组件（调研 1.2）
    root_anim = next((a for a in pf["animators"] if a["node"] == ""), None)
    if root_anim is None:
        errs.append("根上没有 Animator（OCMonster 构造、AnimCtrl.Awake 都取根上的 Animator，没有就所有动作都不播）")
    elif not root_anim["controller"]:
        errs.append("根上的 Animator 没有 controller")
    if "AnimCtrl" not in rc:
        errs.append("根上没有 AnimCtrl（OCServerMoveNS.NMCom 构造取它，为空时打 MonsterModelError 后马上解引用 → 空引用，怪物动不了）")
    shake = next((_comp(root, c) for c in ROOT_SHAKE if _comp(root, c) is not None), None)
    if shake is None:
        errs.append("根上没有 HitedShakeCtrl（或 HeadShakeCtrl）：受击晃动时空引用（OCHitedShake.HitedShake）")
    elif "refs" in shake and shake["refs"].get("Head") is None:
        notes.append("%s.Head 为空：受击晃动转的是这个节点，指向头骨或胸骨【推断：晃动作用在 Head 上】" % shake.get("class"))
    mc = _comp(root, "MaterialCtrl")
    renderers = [n for n in _walk(root) if any(t in _classes(n) for t in RENDERERS)]
    if mc is None:
        notes.append("根上没有 MaterialCtrl：受击闪光、描边、隐身、死亡溶解（死亡方式 0）都不生效")
    elif "refs" in mc:
        listed = set(p for p in (mc["refs"].get("renderList") or []) if p is not None)
        miss = [_label(n) for n in renderers if n["path"] not in listed]
        if miss:
            notes.append("MaterialCtrl.renderList 没列这些渲染器（它们没有受击闪光 / 溶解）: %s" % ", ".join(miss[:8]))

    # ---- 按名字找的节点（调研 1.3）
    hp = _find(root, HP_NODE)
    if hp is None:
        errs.append("没有 %s 节点（血条挂点，OCBloodBar 每帧取它的位置，不判空）：在根下建一个空节点放在头顶上方" % HP_NODE)
    elif hp not in root["children"]:
        notes.append("%s 在 %s，建议作为根的直接子节点（OCBloodBar 先 Find 直接子节点再递归）" % (HP_NODE, hp["path"]))
    if _find(root, "CenterPoint") is None:
        notes.append("没有 CenterPoint（胸口位置：状态特效、锁定界面用，缺了退到根，即脚下）")
    aim = next((c for c in root["children"] if c["name"] == "aimat"), None)
    if aim is None:
        notes.append("根下没有 aimat（辅助瞄准 / 吸附点：层 %d %s、tag AccAim、CapsuleCollider；缺了退到根）" % (aim_layer, AIM_LAYER))
    else:
        bad = []
        if aim["layer"] != aim_layer:
            bad.append("层 %d（应为 %d %s）" % (aim["layer"], aim_layer, AIM_LAYER))
        if tag_name(aim["tag"], tags) != "AccAim":
            bad.append("tag %s（应为 AccAim）" % (tag_name(aim["tag"], tags) or aim["tag"]))
        if "CapsuleCollider" not in _classes(aim):
            bad.append("没有 CapsuleCollider")
        if bad:
            notes.append("aimat：%s" % "，".join(bad))
    move = next((c for c in root["children"] if c["name"] == "move"), None)
    if move is None:
        notes.append("根下没有 move（层 %d %s 的 CapsuleCollider，半径 = 移动半径；缺了用缺省半径）" % (move_layer, MOVE_LAYER))
    elif move["layer"] != move_layer or "CapsuleCollider" not in _classes(move):
        notes.append("move：应为层 %d %s、带 CapsuleCollider（现在层 %d%s）" % (
            move_layer, MOVE_LAYER, move["layer"], "" if "CapsuleCollider" in _classes(move) else "、没有 CapsuleCollider"))
    if keep_ragdoll and _find(root, SLAY_PART) is None:
        notes.append("没有 %s 节点：斩杀 / 失衡布娃娃（RagdollModelFile / UnbalanceRagdollModelFile）非空时 CreateNoColRagdoll 按它找部位会空引用；"
                     "不需要布娃娃的话，写了 motion 的在 model.json 写 \"client\": {\"ragdoll\": false}，从零的模型去掉 bundle.prefabs 的 slay / unbalance" % SLAY_PART)

    # ---- 层与 tag（调研 1.4、6.3）
    bad_tags = [(_label(n), n["tag"]) for n in _walk(root) if tag_name(n["tag"], tags) is None]
    if bad_tags:
        errs.append("这些节点的 tag 不在游戏的 TagManager 里（序号 %s）：用平台的 Unity 工程（ProjectSettings/TagManager.asset 是游戏的 tag 表）重新设 tag 再打包" % (
            ", ".join("%s=%d" % x for x in bad_tags[:8])))
    hits = [n for n in _walk(root) if n["layer"] == hit_layer and any(c in _classes(n) for c in COLLIDERS)]
    if not hits:
        errs.append("没有层 %d（%s）的碰撞体：子弹打不中、没有爆头。命中碰撞体挂在骨骼上，层设成 %s，tag 按部位（弱点 Monster_Weakness、躯干 Monster_UpperBody …）"
                    % (hit_layer, HIT_LAYER, HIT_LAYER))
    else:
        names = [tag_name(n["tag"], tags) for n in hits]
        if "Monster_Weakness" not in names:
            notes.append("命中碰撞体里没有 tag Monster_Weakness 的（没有弱点 / 爆头）")
        odd = sorted(set("%s(%s)" % (_label(n), nm) for n, nm in zip(hits, names) if nm is not None and nm not in HIT_PART_TAGS))
        if odd:
            notes.append("这些命中碰撞体的 tag 不是怪物部位（Mon_Hit_Part.HPDict 里没有，部位号对不上）: %s" % ", ".join(odd[:8]))

    # ---- Animator 参数（调研 1.5、6.4）
    info = controller_info(root_anim)
    if root_anim is not None and root_anim["controller"]:
        params = info["params"]
        want = dict(PARAMS)
        ac = _comp(root, "AnimCtrl")
        if ac is not None and (ac.get("data") or {}).get("HasTurnParam"):
            want.update(TURN_PARAMS)
        miss = [k for k in want if k not in params]
        if miss:
            notes.append("controller 缺这些参数（游戏按名字设，对应的动作不播）: %s" % ", ".join(miss))
        wrong = ["%s 是 %s（应为 %s）" % (k, PTYPE.get(params[k], params[k]), PTYPE[t]) for k, t in want.items() if k in params and params[k] != t]
        if wrong:
            notes.append("controller 参数类型不对（设不上）: %s" % "；".join(wrong))
        no_reset = [name or str(i) for i, name in enumerate(info["layers"]) if RESET_STATE not in
                    [s["name"] for s in root_anim["controller"]["layers"][i]["states"]]]
        if no_reset:
            notes.append("这些层没有 %s 状态（原版每层都有一个，读取方没查清，照抄更稳）: %s" % (RESET_STATE, ", ".join(no_reset)))
    return errs, notes, info


def check_monster_prefab(bundle_path: str, prefab_name: str, keep_ragdoll: bool = True) -> Tuple[List[str], List[str], dict]:
    from .herocheck_body import read_prefab
    try:
        pf = read_prefab(bundle_path, prefab_name)
    except Exception as e:      # 读包失败也是核对结果（作者的包坏了 / 地址不对），报给作者
        return ["读包失败：%s: %s" % (type(e).__name__, e)], [], controller_info(None)
    return check_prefab_data(pf, load_tag_manager(), keep_ragdoll)
