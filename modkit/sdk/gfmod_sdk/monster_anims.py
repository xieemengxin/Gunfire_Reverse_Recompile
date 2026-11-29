"""怪物骨架的动画触发器词表（构建期核对 @skill(host="monster") 的 monster_anim trigger 用）。

离线没有 Animator 数据（AnimatorController 在资源包里），所以词表只收"原版代码确实对这个骨架的 Animator 设过的触发器"：
  * 每个原版怪物技能的客户端代码（CAction<技能号> / CEnd / CHalt / Cartoon<技能号><节点>）里 CActionBase.Animator_SetTrigger 的字符串参数
    （IDA 从 GameAssembly.dll 导出，只取目标类型 0 = 施放者 / 无法判定的调用；目标是技能手 / 武器的不算），入库在 data/monster_anim_triggers.json 的 skill_triggers；
  * 怪物用哪些技能：w3001/monster.py（SID -> DataSID）-> monsterconfig/c<DataSID>.py（m_Shape、m_AttPerform、m_PerformList、m_AIConfig 的 PFAI）
    -> pfai/pfai<号>.py（m_GroupOfPF / m_PFGroup 的技能号）；
  * 同一个模型号（m_Shape，Animator 跟着模型走）的所有种类合并，得到这个模型的词表；骨架（怪物 SID）的词表 = 它的模型的词表。
没被原版代码设过、但 AnimatorController 里存在的触发器不在词表里（会报错）；这种情况改用 state=（Animator 状态名，不核对）。
CActionBase.Animator_SetTrigger 自己的规则（IDA 核对）："Hit" 直接丢掉（什么也不做），"attack" 换成 "Attack"。

重新生成（要反编译目录与 IDA 导出的 skill_triggers；省略 --ida 时沿用入库文件里的 skill_triggers）：
    python3 -m gfmod_sdk.monster_anims --src <反编译目录>/clientlogic [--ida <导出.json>]
IDA 导出（只读，IDAPython）：遍历 SkillBolt.CActionBase$$Animator_SetTrigger 的调用点，所在函数名按 CAction/CEnd/CHalt<号> 或 Cartoon<号><两位节点>
取技能号，向前找 rdx 的 STR_<n>_<名字> 与 r8d 的目标类型，写成 {技能号: {触发器: [目标类型…]}}。
"""
import argparse
import json
import os
import re

DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "monster_anim_triggers.json")
IGNORED = ("Hit",)                 # Animator_SetTrigger 遇到 "Hit" 直接返回（什么也不做）
ALIASES = {"attack": "Attack"}     # Animator_SetTrigger 把 "attack" 换成 "Attack"
CASTER_TARGETS = ("0", "None")     # 目标类型 0 = 施放者（Attack）；None = 静态没判定出来（绝大多数也是 0）

_cache = None


def load():
    """入库的词表；文件缺失时返回 None。"""
    global _cache
    if _cache is None:
        if not os.path.isfile(DATA_PATH):
            return None
        with open(DATA_PATH, encoding="utf-8") as f:
            _cache = json.load(f)
    return _cache


def canonical(trigger):
    return ALIASES.get(trigger, trigger)


def triggers_for(skeleton=None, shape=None):
    """骨架（怪物 SID）或模型号的触发器词表（排好序的列表）；没有记录（不是原版怪物、或原版代码没对它设过触发器）返回 None。"""
    data = load()
    if data is None:
        return None
    if shape is None and skeleton is not None:
        row = data["skeletons"].get(str(skeleton))
        if row is None:
            return None
        shape = row["shape"]
    if shape is None:
        return None
    lst = data["shapes"].get(str(shape))
    return list(lst) if lst else None


def skeleton_info(skeleton):
    data = load()
    return None if data is None else data["skeletons"].get(str(skeleton))


# ---- 生成 ----
def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _monsters(src):
    """w3001/monster.py：{SID: (DataSID, 名字)}。"""
    text = _read(os.path.join(src, "cl_wardata", "w3001", "monster.py"))
    out = {}
    for block in re.split(r"^class ", text, flags=re.M)[1:]:
        m_sid = re.search(r"^\s+m_SID = (\d+)", block, re.M)
        m_ds = re.search(r"^\s+m_DataSID = (\d+)", block, re.M)
        if not (m_sid and m_ds):
            continue
        m_name = re.search(r"^\s+m_Name = '([^']*)'", block, re.M)
        out[int(m_sid.group(1))] = (int(m_ds.group(1)), m_name.group(1) if m_name else "")
    return out


def _config(src, data_sid):
    """monsterconfig/c<DataSID>.py：(m_Shape, [技能号], [PFAI 号])；文件不在时 None。"""
    path = os.path.join(src, "cl_platformdata", "pc", "monsterconfig", "c%d.py" % data_sid)
    if not os.path.isfile(path):
        return None
    text = _read(path)
    m_shape = re.search(r"^\s+m_Shape = (\d+)", text, re.M)
    skills = []
    m_att = re.search(r"^\s+m_AttPerform = (\d+)", text, re.M)
    if m_att:
        skills.append(int(m_att.group(1)))
    m_list = re.search(r"^\s+m_PerformList = \(([^)]*)\)", text, re.M)
    if m_list:
        skills += [int(x) for x in re.findall(r"\d+", m_list.group(1))]
    m_ai = re.search(r"^\s+m_AIConfig = \{(.*?)\n\s*\n", text, re.M | re.S)
    pfais = sorted(set(int(x) for x in re.findall(r"'PFAI': (\d+)", m_ai.group(1)))) if m_ai else []
    return (int(m_shape.group(1)) if m_shape else data_sid), skills, pfais


def _pfai_skills(src, pfai):
    path = os.path.join(src, "cl_platformdata", "pc", "pfai", "pfai%d.py" % pfai)
    if not os.path.isfile(path):
        return []
    text = _read(path)
    m = re.search(r"^\s+m_PFGroup = (\{.*)$", text, re.M)
    return [int(x) for x in re.findall(r"[\[(]\s*(\d+)\s*,\s*\d+\s*,", m.group(1))] if m else []


def generate(src, skill_triggers):
    """-> 词表文档：shapes {模型号: [触发器]}、skeletons {怪物 SID: {data_sid, shape, name, skills, triggers}}、skill_triggers（原样带上）。"""
    per_skill = {}
    for sid, names in skill_triggers.items():
        keep = sorted(canonical(n) for n, tars in names.items() if any(str(t) in CASTER_TARGETS for t in tars) and n not in IGNORED)
        if keep:
            per_skill[int(sid)] = keep
    shapes, kinds = {}, {}
    for msid, (ds, name) in sorted(_monsters(src).items()):
        conf = _config(src, ds)
        if conf is None:
            continue
        shape, skills, pfais = conf
        for p in pfais:
            skills += _pfai_skills(src, p)
        skills = sorted(set(skills))
        kinds[msid] = {"data_sid": ds, "shape": shape, "name": name, "skills": skills}
        shapes.setdefault(shape, set()).update(t for s in skills for t in per_skill.get(s, ()))
    for row in kinds.values():
        row["triggers"] = sorted(shapes[row["shape"]])
    return {
        "comment": "怪物骨架的动画触发器词表（monster_anim trigger 的构建期核对），由 gfmod_sdk.monster_anims 生成，勿手改",
        "ignored": list(IGNORED), "aliases": dict(ALIASES),
        "shapes": {str(k): sorted(v) for k, v in sorted(shapes.items()) if v},
        "skeletons": {str(k): v for k, v in sorted(kinds.items())},
        "skill_triggers": {str(k): v for k, v in sorted(skill_triggers.items(), key=lambda kv: int(kv[0]))},
    }


def write(doc, path=DATA_PATH, source=""):
    doc = dict(doc, source=source)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=0, sort_keys=True)
        f.write("\n")


def main(argv=None):
    p = argparse.ArgumentParser(description="生成怪物骨架的动画触发器词表")
    p.add_argument("--src", required=True, help="反编译目录下的 clientlogic")
    p.add_argument("--ida", help="IDA 导出的 {技能号: {触发器: [目标类型]}}（缺省沿用入库文件里的 skill_triggers）")
    p.add_argument("--out", default=DATA_PATH)
    a = p.parse_args(argv)
    if a.ida:
        with open(a.ida, encoding="utf-8") as f:
            skill_triggers = json.load(f)
    else:
        old = load()
        if old is None:
            p.error("没有入库的词表可沿用，要给 --ida")
        skill_triggers = old["skill_triggers"]
    doc = generate(a.src, skill_triggers)
    write(doc, a.out, source=os.path.basename(os.path.dirname(os.path.abspath(a.src))) + "/clientlogic + GameAssembly.dll（IDA）")
    print("写入 %s：%d 个模型、%d 个原版怪物" % (a.out, len(doc["shapes"]), len(doc["skeletons"])))


if __name__ == "__main__":
    main()
