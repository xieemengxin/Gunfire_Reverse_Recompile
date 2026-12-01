"""把 mod 源码目录编译成可分发的 mod 文件夹。"""
import hashlib
import json
import os
import re
import shutil
import tempfile

from . import mesh
from . import game_ids
from . import monster_anims
from . import monstermodel as MM
from . import monsterkind as MK
from . import modmeta
from . import materials as MAT
from . import csharp
from . import effects
from . import features
from . import shaders as SH
from . import skillspec as S
from . import ui as uimod
from . import wav
from .errors import BuildError
from .extract import DeclarationError, read_declarations

__all__ = ["BuildError", "WEAPON_SID_RANGE", "SKILL_SID_RANGE", "MONSTER_SID_RANGE", "HERO_SID_RANGE", "MONSTER_MODEL_OFFSET", "LEVEL_ID_RANGE", "MAP_ID_RANGE", "ID_RE", "build",
           "load_mod_json"]

# 客户端按 1001 <= id <= 1999 判断是不是武器，所以只能用这个范围；是否与游戏现有武器冲突在加载时检查
WEAPON_SID_RANGE = (1001, 1999)
BASE_WEAPON_SID = 1202        # 原版唯一的基础武器（初始武器位）：熔炉
# @skill（从零写的主动技能）：号段内 9001 起（见 skillspec.SKILL_SID_MIN）
SKILL_SID_RANGE = (9001, 9999)
ATTACK_SID_RANGE = (9000, 9999)     # @attack 已删除；只为 skills/gfmod-workflow/scripts/list_ids.py 还读它而保留
# @skill(host="monster")（怪物 AI 施放的技能）：原版没有用到的 46000–49999（见 skillspec.MONSTER_SKILL_SID_MIN）
MONSTER_SKILL_SID_RANGE = (S.MONSTER_SKILL_SID_MIN, S.MONSTER_SKILL_SID_MAX)
AWAKEN_SID_RANGE = (S.AWAKEN_SID_MIN, S.AWAKEN_SID_MAX)   # @awaken / @grade：被动号段（不占玩家可施放技能的 9001–9999）
# 逻辑层英雄 SID 在网络里是 2 字节；官方英雄 201–223，mod 英雄取 500–999（加载器 ModScanner、运行时 _hero 同值）
HERO_SID_RANGE = (500, 999)
# 游戏现有怪物实例 SID 最大 39992；mod 怪物 SID 取 40010–49999。种类号（DataSID）就是 sid 自己（原版种类号 1019–4000，不相交；monsterkind.py），
# 所以只要求 SID 不冲突
MONSTER_SID_RANGE = (40010, 49999)
# 游戏现有关 id 首位只有 1、7、9；第 2 位是幕号，百位是游戏类型。mod 关用首位 8：8 幕 x x 类型 x x
LEVEL_ID_RANGE = (8000000, 8999999)
# mod 自带的地图号：7 位（经 4 字节字段发给客户端），原版地图号首位只有 1、2、9，场景包名 data<地图号> 也都在这三类里，所以取首位 8
MAP_ID_RANGE = (8000000, 8999999)
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# ---- 英雄（从零：@hero 不写 base），依据见 modkit/docs/hero_from_scratch.md；下列值与运行时 gfmod._hero 同值（测试断言） ----
HERO_SHAPE_OFFSET = 10000            # 模型号缺省 = SID + 10000
HERO_SHAPE_RANGE = (8000, 49999)
HERO_CAREER_RANGE = (500, 65535)
HERO_START_WEAPON = 1202
HERO_DASH_SKILL = 1310               # 客户端 herodata.Skill[""]：全体英雄共用的冲刺
SCRATCH_BASE_ATTR = {
    "HPMax": 6500, "RHP": 0, "ArmorMax": 0, "ShieldMax": 6500, "RShield": 10, "ShieldRecoverTime": 300, "AccuracyProb": 0,
    "StruckIgnoreFrame": 0, "DefKnockBack": 0, "KnockBackFrame": 0, "DefThump": 0, "ThumpFrame": 0, "Att": 0, "MoveSpeed": 500,
    "AttSpeed": 0, "Toughness": 0, "TurnSpeed": 0, "TurnThresholdAngle": 0, "TurnInterval": 0, "AdsorbDis": 500, "HardEff": 0,
    "SaveTime": 300, "DodgeProb": 0, "IntervalTime": 0, "EnergyMax": 0, "REnergy": 0, "SpecialMHPWeight": 0, "MaxDeviceEnergy": 0,
    "RDeviceEnergy": 0,
}
# 客户端 herodata.BaseAttr（选人界面显示、移动速度换算）的字段 <- 逻辑层属性
CLIENT_BASE_ATTR = (("Hp", "HPMax"), ("Shield", "ShieldMax"), ("ShieldRate", "RShield"), ("ShieldInterval", "ShieldRecoverTime"),
                    ("MoveSpeed", "MoveSpeed"), ("Armor", "ArmorMax"))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def load_mod_json(src_dir):
    path = os.path.join(str(src_dir), "mod.json")
    try:
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
    except FileNotFoundError:
        raise BuildError("找不到 %s" % path)
    except (ValueError, OSError) as e:
        raise BuildError("无法读取 %s: %s" % (path, e))
    if not isinstance(meta, dict):
        raise BuildError("%s 必须是 JSON 对象" % path)
    mid = meta.get("id")
    if not isinstance(mid, str) or not ID_RE.match(mid):
        raise BuildError("mod.json: id 必须匹配 ^[a-z][a-z0-9_]*$，实际为 %r" % (mid,))
    ver = meta.get("version")
    if not isinstance(ver, str) or not ver:
        raise BuildError("mod.json: version 必须是非空字符串")
    req = meta.setdefault("requires", [])
    if not isinstance(req, list) or not all(isinstance(r, str) for r in req):
        raise BuildError("mod.json: requires 必须是字符串列表")
    for key in ("load_after", "load_before", "conflicts"):
        # 顺序与冲突声明（docs/csharp_plugins.md「多个 mod 补丁同一个函数」）：只影响加载顺序 / 同时启用时整套不启用；目标未安装时加载器忽略
        v = meta.get(key)
        if v is None:
            continue
        if not isinstance(v, list) or not all(isinstance(x, str) and ID_RE.match(x) for x in v):
            raise BuildError("mod.json: %s 必须是 mod id 的列表（^[a-z][a-z0-9_]*$），实际为 %r" % (key, v))
        if mid in v:
            raise BuildError("mod.json: %s 里不能写自己（%s）" % (key, mid))
    both = set(meta.get("conflicts") or ()) & (set(req) | set(meta.get("load_after") or ()) | set(meta.get("load_before") or ()))
    if both:
        raise BuildError("mod.json: %s 同时写在 conflicts 与 requires / load_after / load_before 里" % ", ".join(sorted(both)))
    if set(meta.get("load_after") or ()) & set(meta.get("load_before") or ()):
        raise BuildError("mod.json: %s 同时写在 load_after 与 load_before 里" % ", ".join(sorted(set(meta["load_after"]) & set(meta["load_before"]))))
    if "name" not in meta:
        meta["name"] = mid
    modmeta.validate(meta, src_dir)
    return meta


def _collect_sources(logic_dir):
    found = []
    for root, dirs, files in os.walk(logic_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name.endswith(".py"):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, logic_dir).replace(os.sep, "/")
                found.append((full, rel))
    return found


def _module_name(rel):
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _validate(decls):
    ranges = {"weapon": ("武器", WEAPON_SID_RANGE), "skill": ("主动技能", SKILL_SID_RANGE),
              "awaken": ("觉醒", AWAKEN_SID_RANGE), "grade": ("英雄等级被动", AWAKEN_SID_RANGE),
              "patch_weapon": ("武器", WEAPON_SID_RANGE), "hero": ("英雄", HERO_SID_RANGE), "monster": ("怪物", MONSTER_SID_RANGE),
              "level": ("关卡", LEVEL_ID_RANGE), "game_map": ("地图", MAP_ID_RANGE)}
    seen = {"weapon": {}, "skill": {}, "hero": {}, "monster": {}, "level": {}, "game_map": {}}
    seen["awaken"] = seen["skill"]        # 觉醒 / 等级被动也是技能模块（同一个技能号命名空间；号段不同，见 AWAKEN_SID_RANGE）
    seen["grade"] = seen["skill"]
    acts = {}
    modes = {}
    for d in decls:
        if d["kind"] == "resource":
            if d["sid"] in modes:
                raise DeclarationError(d["path"], d["lineno"], "id %r 与另一处的形态 / 资源重复（%s）" % (d["sid"], modes[d["sid"]]))
            modes[d["sid"]] = "%s:%s" % (d["path"], d["lineno"])
            continue
        if d["kind"] == "mode":
            if d["sid"] in modes:
                raise DeclarationError(d["path"], d["lineno"], "mode id %r 重复，另一处在 %s" % (d["sid"], modes[d["sid"]]))
            modes[d["sid"]] = "%s:%s" % (d["path"], d["lineno"])
            continue
        if d["kind"] == "act":
            if d["sid"] in acts:
                raise DeclarationError(d["path"], d["lineno"], "幕 id %r 重复，另一处在 %s" % (d["sid"], acts[d["sid"]]))
            acts[d["sid"]] = "%s:%s" % (d["path"], d["lineno"])
            continue
        if d["kind"] in effects.KINDS_HERE:
            continue                 # @passive / @state：effects.validate 查
        if d["kind"] == "ui_screen":
            continue                 # @ui.screen：ui.collect 查
        label, (lo, hi) = ranges[d["kind"]]
        if d["kind"] == "skill" and d.get("host") == "monster":
            label, (lo, hi) = "怪物技能", MONSTER_SKILL_SID_RANGE
        where = "%s:%s" % (d["path"], d["lineno"])
        if not _is_int(d["sid"]):
            raise DeclarationError(d["path"], d["lineno"], "%s必须是整数" % {"level": "关 id", "game_map": "地图号"}.get(d["kind"], "sid"))
        what = {"level": "关 id", "game_map": "地图号"}.get(d["kind"], "sid")
        if not lo <= d["sid"] <= hi:
            raise DeclarationError(d["path"], d["lineno"],
                                   "%s %d 超出%s区间 [%d, %d]" % (what, d["sid"], label, lo, hi))
        if d["kind"] == "patch_weapon":
            continue        # 同一 mod 内可对同一 sid 写多个 patch，按声明顺序叠加
        if d["kind"] in ("skill", "awaken", "grade"):
            occupied = game_ids.skill_sids()
            if occupied is None:
                raise BuildError("缺少游戏已占用技能号清单 %s（python3 -m gfmod_sdk.game_ids --src <反编译目录>/clientlogic 生成）" % game_ids.DATA_PATH)
            if d["sid"] in occupied:
                raise DeclarationError(d["path"], d["lineno"], "技能号 %d 已被游戏占用（游戏的 g_PerformPath / 技能模块里有它），请换一个空号" % d["sid"])
        if (d["kind"] not in ("level", "game_map", "skill", "awaken", "grade", "weapon") and not _is_int(d["base"]) and not (d["kind"] == "hero" and d["base"] is None)
                and not (d["kind"] == "monster" and d["base"] is None and d.get("skeleton") is not None)):
            raise DeclarationError(d["path"], d["lineno"], "base 必须是整数")
        if d["sid"] in seen[d["kind"]]:
            raise DeclarationError(d["path"], d["lineno"],
                                   "%s %d 重复，另一处在 %s" % (what, d["sid"], seen[d["kind"]][d["sid"]]))
        seen[d["kind"]][d["sid"]] = where
        if d["kind"] == "hero" and d["start_weapon"] is not None and not WEAPON_SID_RANGE[0] <= d["start_weapon"] <= WEAPON_SID_RANGE[1]:
            raise DeclarationError(d["path"], d["lineno"], "start_weapon %d 超出武器区间 [%d, %d]" % ((d["start_weapon"],) + WEAPON_SID_RANGE))
        if d["kind"] == "level":
            layer = d["layer"]
            if layer is None:
                if not 1 <= d["sid"] // 100000 % 10 <= 9:
                    raise DeclarationError(d["path"], d["lineno"], "关 id %d 的第 2 位必须是 1–9（刷怪池所在的幕）" % d["sid"])
                layer = d["sid"] // 100000 % 10
            if not 1 <= layer <= 9:
                raise DeclarationError(d["path"], d["lineno"], "layer 必须是 1–9 的整数（幕号）")
            if d["sid"] // 100000 % 10 != layer:
                raise DeclarationError(d["path"], d["lineno"],
                                       "关 id %d 的第 2 位（%d）必须等于 layer（%d）" % (d["sid"], d["sid"] // 100000 % 10, layer))
            if d.get("slot") is not None and d["slot"] < 1:
                raise DeclarationError(d["path"], d["lineno"], "slot（关序）必须 >= 1")
            if d["insert_before"] is not None and d["insert_before"] < 1:
                raise DeclarationError(d["path"], d["lineno"], "insert_before（在原第几关之前）必须 >= 1")
            if d["sid"] // 100 % 10 == 0:
                raise DeclarationError(d["path"], d["lineno"],
                                       "关 id %d 的百位是游戏类型，0 表示准备室 / 无类型，主线战斗关请用 1（歼灭）等" % d["sid"])
            areas = [a for a, _ in d["rooms"]]
            if len(set(areas)) != len(areas):
                raise DeclarationError(d["path"], d["lineno"], "rooms 里区域号重复: %r" % (areas,))
            if d["topology"] is not None:
                for a in d["topology"][0]:
                    if a not in areas:
                        raise DeclarationError(d["path"], d["lineno"], "topology 里的区域 %r 不在 rooms 里" % (a,))
    for d in decls:
        if d["kind"] == "weapon" and d["template"] == BASE_WEAPON_SID and not d["fundamental"]:
            raise DeclarationError(d["path"], d["lineno"], "weapon %d 的模板 %d 是基础武器（初始武器位）：要做基础武器写 fundamental=True，"
                                   "否则换一把主武器当模板" % (d["sid"], BASE_WEAPON_SID))
    _check_start_weapons(decls)
    _check_monster_skills(decls)
    _check_extra_skills(decls)
    _check_weapon_skills(decls)
    _check_scratch_heroes(decls)
    _check_modes(decls)
    _check_crosshair_states(decls)
    _check_resources(decls)
    _check_awakens(decls)
    _skill_max_times(decls)
    effects.validate(decls, seen["skill"])       # 被动与技能 / 觉醒共用 perform 号命名空间
    _check_monsters(decls)
    for d in decls:
        if d["kind"] == "patch_weapon" and d["sid"] in seen["weapon"]:
            raise DeclarationError(d["path"], d["lineno"],
                                   "sid %d 是本 mod 新增的武器（另一处在 %s），新增的武器直接在它自己的声明里写，不用 patch_weapon"
                                   % (d["sid"], seen["weapon"][d["sid"]]))


def _check_start_weapons(decls):
    """英雄的 start_weapon 是本 mod 的 template 武器时，它必须是基础武器（fundamental=True）；别的号（原版 1202、别的 mod 的武器）运行时再查类型。"""
    weapons = {d["sid"]: d for d in decls if d["kind"] == "weapon"}
    for d in decls:
        if d["kind"] != "hero" or d.get("start_weapon") not in weapons:
            continue
        w = weapons[d["start_weapon"]]
        if not w["fundamental"]:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的 start_weapon %d 不是基础武器（初始武器位）：在它的 @weapon 上写 fundamental=True（%s:%s）"
                                   % (d["sid"], w["sid"], w["path"], w["lineno"]))


def _check_monster_skills(decls):
    """怪物技能（@skill(host="monster")）只给怪物 AI 用：英雄的额外技能 / 按键 / 技能位 / 职业技能、形态、武器槽、觉醒修正都不能引用它
    （怪物引用它由 @monster 那边核对）。"""
    monster = {d["sid"] for d in decls if d["kind"] == "skill" and d.get("host") == "monster"}
    if not monster:
        return
    refs = []
    for d in decls:
        if d["kind"] == "hero":
            refs += [(d, "extra_skills", one["skill"]) for one in d.get("extra_skills") or []]
            refs += [(d, "keys", b["skill"]) for b in (d.get("keys") or {}).values() if b.get("skill") is not None]
            refs += [(d, "slots", v) for v in (d.get("slots") or {}).values()]
            refs += [(d, "career_skills", v) for v in d.get("career_skills") or []]
        elif d["kind"] == "mode":
            if d["enter"] is not None:
                refs.append((d, "enter", d["enter"]))
            refs += [(d, "keys", b["skill"]) for b in (d.get("keys") or {}).values() if isinstance(b, dict) and b.get("skill") is not None]
        elif d["kind"] in ("weapon", "patch_weapon"):
            refs += [(d, "skills", e["skill"]) for e in (d.get("skills") or {}).values() if isinstance(e, dict)]
            refs += [(d, "fire", e.get("skill")) for e in (d.get("fire") or {}).values() if isinstance(e, dict)]
        elif d["kind"] in ("awaken", "grade"):
            refs += [(d, "mods", m.get("skill")) for m in d.get("mods_raw") or [] if isinstance(m, dict)]
    for d, where, sid in refs:
        if sid in monster:
            raise DeclarationError(d["path"], d["lineno"], "%s %s 的 %s 引用了怪物技能 %d（host=\"monster\"）：它只给怪物 AI 用，英雄 / 形态 / 武器 / 觉醒不能引用"
                                   % (d["kind"], d["sid"], where, sid))


def _check_extra_skills(decls):
    """英雄的 extra_skills 只能是 @skill（非生涯类型，按键与技能栏由加载器负责）。
    引用本 mod 的 @skill 时，没写键就取它的 key。引用别的 mod 的技能只能在加载时核对（键缺省也由加载器按那个 @skill 补）。"""
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill"}
    for d in decls:
        if d["kind"] != "hero":
            continue
        keys = {}
        for one in d["extra_skills"]:
            sid = one["skill"]
            if one["key"] is None and sid in skills:
                one["key"] = skills[sid]["key"]
                if one["key"] is None:
                    raise DeclarationError(d["path"], d["lineno"], "extra_skills 里的 %d 没有按键（在这里写 \"key\"，或给它的 @skill 写 key=）" % sid)
            key = one["key"]
            if key is not None:
                if key in keys:
                    raise DeclarationError(d["path"], d["lineno"], "extra_skills 的键 %r 重复（技能 %d 与 %d）" % (key, keys[key], sid))
                keys[key] = sid


def _check_weapon_skills(decls):
    """武器技能（@skill(kind=shoot / charge / continuous)）与武器槽的配合：
    * 武器槽（@weapon 的 fire= / @patch_weapon 的 skills=）里放本 mod 的 @skill 时它必须是武器技能，trigger 要与它的 kind 相配
      （@patch_weapon 没写 trigger 时沿用原版槽的，无法静态核对）；
    * 英雄的按键 / 额外技能 / 展示位、形态的按键与 enter 不能引用武器技能（它没有按键与冷却，由武器的射击方式类驱动）。"""
    kinds = {d["sid"]: d.get("skill_kind", "active") for d in decls if d["kind"] == "skill"}

    def kind_of(sid):
        return kinds.get(sid)

    for d in decls:
        if d["kind"] == "weapon":
            d["fire"] = _spec_call_decl(d, S.check_fire, "weapon %d" % d["sid"], d["fire"], kind_of)
        elif d["kind"] == "patch_weapon":
            for slot, entry in sorted(d["skills"].items()):
                k = kind_of(entry["skill"])
                if k == "active":
                    raise DeclarationError(d["path"], d["lineno"], "weapon %d 槽 %d 的技能 %d 是英雄技能（kind=\"active\"），武器槽要用 kind=\"shoot\" / \"charge\" / \"continuous\" 的 @skill"
                                           % (d["sid"], slot, entry["skill"]))
                if k is not None and entry["trigger"] is None:
                    raise DeclarationError(d["path"], d["lineno"], "weapon %d 槽 %d 放的是武器技能 %d：要写 trigger（与它的 kind=\"%s\" 相配）" % (d["sid"], slot, entry["skill"], k))
                if k is not None:
                    _spec_call_decl(d, S.check_trigger, "weapon %d 槽 %d" % (d["sid"], slot), entry["trigger"], k)
    refs = []
    for d in decls:
        if d["kind"] == "hero":
            refs += [(d, "extra_skills", one["skill"]) for one in d.get("extra_skills") or []]
            refs += [(d, "keys", b["skill"]) for b in (d.get("keys") or {}).values() if b.get("skill") is not None]
            refs += [(d, "slots", v) for v in (d.get("slots") or {}).values()]
            refs += [(d, "career_skills", v) for v in d.get("career_skills") or []]
        elif d["kind"] == "mode":
            if d["enter"] is not None:
                refs.append((d, "enter", d["enter"]))
            refs += [(d, "keys", b["skill"]) for b in (d.get("keys") or {}).values() if isinstance(b, dict) and b.get("skill") is not None]
    for d, where, sid in refs:
        if kind_of(sid) in S.WEAPON_KINDS:
            raise DeclarationError(d["path"], d["lineno"], "%s %s 的 %s 引用了武器技能 %d（kind=\"%s\"）：武器技能只能放进 @weapon 的槽" % (d["kind"], d["sid"], where, sid, kind_of(sid)))


def _collect_skill_bundles(src_dir, decls):
    """@skill 节点的 visual / trail 与 effect 步骤里的 mod:<相对路径>.bundle#<资源名>：资源包文件必须在 mod 目录里，原样带进产物。"""
    out = set()

    def refs_of(show):
        for steps in (show or {}).values():
            for st in steps:
                if st.get("do") == "effect":
                    yield st.get("path")

    for d in decls:
        if d["kind"] != "skill":
            continue
        values = list(refs_of(d["show"]))
        for n in d["nodes"]:
            values += [n["params"].get(k) for k in ("visual", "trail")]
            values += list(refs_of(n["show"]))
        for v in values:
            ref = S.mod_bundle_of(v)
            if ref is None:
                continue
            try:
                norm = _inside(src_dir, ref[0], "资源包", "mod 目录")
            except _ModelError as e:
                raise DeclarationError(d["path"], d["lineno"], str(e))
            if not os.path.isfile(os.path.join(src_dir, norm)):
                raise DeclarationError(d["path"], d["lineno"], "skill %d 引用的资源包不存在: %s" % (d["sid"], ref[0]))
            out.add(norm)
    return sorted(out)


def _collect_skill_sounds(src_dir, decls):
    """sound 步骤里 mod 自带的声音（规范化后的 wav 键）：文件必须在 mod 目录里、是能用的 WAV（gfmod_sdk.wav），原样带进产物（随 mod 进联机指纹）；
    整个 mod 解码后的总量不超过 skillspec.WAV_MOD_MAX_MB。"""
    seen = {}

    def steps_of(show):
        for steps in (show or {}).values():
            for st in steps:
                if st.get("do") == "sound" and "wav" in st:
                    yield st["wav"]

    for d in decls:
        if d["kind"] != "skill":
            continue
        rels = list(steps_of(d["show"]))
        for n in d["nodes"]:
            rels += list(steps_of(n["show"]))
        for rel in rels:
            try:
                norm = _inside(src_dir, rel, "声音文件", "mod 目录")
            except _ModelError as e:
                raise DeclarationError(d["path"], d["lineno"], "skill %d：%s" % (d["sid"], e))
            if norm in seen:
                continue
            full = os.path.join(src_dir, norm)
            if not os.path.isfile(full):
                raise DeclarationError(d["path"], d["lineno"], "skill %d 引用的声音文件不存在: %s" % (d["sid"], rel))
            with open(full, "rb") as f:
                data = f.read()
            try:
                seen[norm] = wav.parse(data)
            except wav.WavError as e:
                raise DeclarationError(d["path"], d["lineno"], "skill %d 的声音文件 %s 不能用：%s" % (d["sid"], rel, e))
    total = sum(info["decoded_bytes"] for info in seen.values())
    if total > wav.mod_limit_bytes():
        biggest = sorted(seen.items(), key=lambda kv: -kv[1]["decoded_bytes"])[:5]
        raise BuildError("mod 自带的声音解码后共 %.1f MB，超过上限 %d MB（运行时解成 float32 常驻内存；缩短、降采样率或改单声道）。最大的几个：%s"
                         % (total / 1048576.0, S.WAV_MOD_MAX_MB,
                            "、".join("%s（%.1f 秒，%.1f MB）" % (k, v["seconds"], v["decoded_bytes"] / 1048576.0) for k, v in biggest)))
    return sorted(seen)


def _weapon_client(d):
    """client.json 的武器行：template（加载器按它克隆外形行、缺省照抄它的命中特效行，行号是武器自己的）、
    fire（ItemSkillInfo 每槽的 HitSkill / HitSkillType / ContMaxCnt / ContCD / TriggerName）、ammo（BulletInfo 的弹种 / 弹匣 / 换弹时长）与 fly（BulletFlyInfo 的 BulletSpeed / AttDis）。"""
    row = {"sid": d["sid"], "name": d["name"], "desc": d["desc"],
           "effects": d["effects"], "model": d.get("model_data"),
           **({"inscribable": True} if d.get("inscribable") else {}), **({"fundamental": True} if d.get("fundamental") else {})}
    row["template"] = d["template"]
    row["fire"] = {str(k): dict(v, cont_cd=S.burst_cd(v["burst_interval"])[0]) for k, v in sorted(d["fire"].items())}
    if d.get("ammo") is not None:
        a = d["ammo"]
        row["ammo"] = {"type": a["type"], "clip": a["clip"], "fill_time": int(round(a["reload_time"] * 100)),
                       "reload_skill": S.RELOAD_SKILL, "dual_reload_skill": S.DUAL_RELOAD_SKILL}
    row["fly"] = {"bullet_speed": d["stats"]["BulletSpeed"], "att_dis": d["stats"]["AttDis"]}
    return row


def _custom_name(decls, sid, index):
    for d in decls:
        if d["kind"] == "skill" and d["sid"] == sid:
            return d["nodes"][index]["custom"]
    raise KeyError(sid)


def _skill_client(d):
    """client.json 的技能行（节点图、按键、冷却、图标）。武器技能多 kind / per_trajectory / bullet_use；英雄技能的行与以前相同。"""
    row = {"sid": d["sid"], "key": d["key"], "name": d["name"], "desc": d["desc"], "icon": d["icon"], "cooldown": d["cooldown"],
           "hold": d["hold"], "charge_time": d["charge_time"], "charges": d["charges"], "interval": d["interval"],
           **({"cost": {k: (-1 if v == "full" else v) for k, v in d["cost"].items()}} if d["cost"] else {}),
           **({"aim": d["aim"]} if d["aim"] else {}),
           **({"gauges": d["gauges"]} if d.get("gauges") else {}),            # 没写仪表量的技能行保持不变
           "blocking": d["blocking"], "cancel_by": d["cancel_by"], "hold_move_scale": d["hold_move_scale"],
           "forbid_rule": d["forbid_rule"], "show": d["show"],
           "max_time": d.get("max_time"),                                     # 两层的超时按它算（None = 按住决定时长、不超时；skillspec.skill_timeout）
           **({"timeout": d["timeout"]} if d.get("timeout") is not None else {}),
           **({"hold_exclusive": d["hold_exclusive"]} if d.get("hold_exclusive", "refuse") != "refuse" else {}),
           "nodes": [dict({"index": n["index"], "name": n["name"], "kind": n["kind"], "params": S.client_node_params(n["params"]), "charge": n["charge"],
                           "show": n["show"]}, **({"args": n["args"]} if n["kind"] == "Custom" else {}))
                     for n in d["nodes"]]}
    if d.get("skill_kind", "active") != "active":
        row["kind"] = d["skill_kind"]
        row["per_trajectory"] = d["per_trajectory"]
        row["bullet_use"] = d["bullet_use"]
        row["pf_type"] = S.KIND_PF_TYPE[d["skill_kind"]]
    if d.get("host") == "monster":
        # 怪物技能多五项（英雄技能的行不变）；节点 params 里另有 at / toward / offset / casting（Projectile 还有 lob），步骤的 for 缺省 all
        row["host"] = "monster"
        row["range"] = list(d["range"])
        row["interruptible"] = d["interruptible"]
        row["backswing"] = d["backswing"]
        row["repeat_from"] = d["repeat_from"]
    return row


def hero_career(d):
    return d["sid"] if d.get("career") is None else d["career"]


def hero_shape(d):
    return d["sid"] + HERO_SHAPE_OFFSET if d.get("shape") is None else d["shape"]


def _check_scratch_heroes(decls):
    """英雄：Career / 模型号的区间与唯一性；attrs 的属性名必须认识。"""
    careers, shapes = {}, {}
    for d in decls:
        if d["kind"] != "hero":
            continue
        c, sh = hero_career(d), hero_shape(d)
        if not HERO_CAREER_RANGE[0] <= c <= HERO_CAREER_RANGE[1]:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的 career %d 超出区间 [%d, %d]（原版 Career 是 101–150 与 201）" % ((d["sid"], c) + HERO_CAREER_RANGE))
        if not HERO_SHAPE_RANGE[0] <= sh <= HERO_SHAPE_RANGE[1]:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的 shape（模型号）%d 超出区间 [%d, %d]" % ((d["sid"], sh) + HERO_SHAPE_RANGE))
        if c in careers:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的 career %d 与英雄 %d 重复" % (d["sid"], c, careers[c]))
        if sh in shapes:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的模型号 %d 与英雄 %d 重复" % (d["sid"], sh, shapes[sh]))
        careers[c], shapes[sh] = d["sid"], d["sid"]
        unknown = sorted(set(d["attrs"]) - set(SCRATCH_BASE_ATTR))
        if unknown:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的 attrs 里有不认识的属性: %s（可用：%s）"
                                   % (d["sid"], ", ".join(unknown), ", ".join(sorted(SCRATCH_BASE_ATTR))))
        if d["start_weapon"] is None:
            d["start_weapon"] = HERO_START_WEAPON
        if d.get("model") is None:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 必须写 model=（英雄模型目录：技能手、第三人称身体；见 docs/hero_from_scratch.md）" % d["sid"])


def _hero_client(d):
    """client.json 里一个英雄的条目：客户端从零构造 herodata / modeldata 行所需的全部字段。"""
    attrs = dict(SCRATCH_BASE_ATTR)
    attrs.update(d["attrs"])
    return {"sid": d["sid"], "name": d["name"], "desc": d["desc"], "start_weapon": d["start_weapon"],
            "extra_skills": d["extra_skills"], **({"modes": d["modes"]} if d["modes"] else {}), **({"keys": d["keys"]} if d["keys"] else {}),
            **({"default_mode": d["default_mode"]} if d["default_mode"] is not None else {}),
            "career": hero_career(d), "shape": hero_shape(d),
            "slots": {"Career": d["slots"]["Career"], "Throw": d["slots"]["Throw"], "": HERO_DASH_SKILL},
            "base_attr": {k: attrs[v] for k, v in CLIENT_BASE_ATTR},
            "defend": {"shield": 1, "armor": 2, "none": 0}[d["defend"]],
            "career_skills": list(d["career_skills"]),
            "model": d.get("hero_model"),
            "trees": d.get("trees") or [],
            "grades": [_grade_client(g) for g in sorted(d.get("grade_decls") or [], key=lambda g: g["level"])]}


AWAKEN_TREE_MAX = 6          # 原版每棵树 6 个普通觉醒（树面板按格子摆）
AWAKEN_HERO_MIN = 3          # 金杯一次给 3 个候选：少于 3 个抽不满


# 属性加值的面板单位：这几个属性游戏内部是面板数 ×100（逻辑层同步给客户端时 TYPE_LONGD100 发 (v+99)//100，CL/cs_propdata.py:54/57/69；
# 原版天赋 2030 "生命上限+20" 写的是 CommonChangeAttr('HPMax', 0, 2000)，cl_platformdata/pc/talent/p2030.py:20）。
# attrs 的 add 写内部单位（与 @hero(attrs=) / m_BaseAttr 相同），desc 的 {attr_addN} 按面板数显示，{attr_rawN} 是写下的原数。
PANEL_DIV = {"HPMax": 100, "ShieldMax": 100, "ArmorMax": 100}


def _num_text(v):
    v = round(v, 2)
    return ("%d" % v) if v == int(v) else ("%g" % v)


# desc_max（满级多出的效果）在每一级说明里单独占一行：不到满级时灰色、标"3 级解锁"，满级时金色。
# 选择面板（PCTalentChoose.SetInfo）主文本显示目标等级的 Desc、下面三行等级槽各显示那一级的 BriefDesc；觉醒树 / 头像浮窗显示满级的 Desc
# （modkit/dev/build/awaken/client/NOTES.md §2.1、§2.5）——所以每一级都带上这一行，玩家在 1、2 级就能看到满级会多什么。TMP 富文本（<color>）。
MAX_LINE_COLOR = {"locked": "#8C8C8C", "unlocked": "#E8B04A"}
MAX_LINE_TEXT = {      # 语言 -> (未到满级, 满级)；{text} 是 desc_max 渲染后的文本
    "SimpleCN": ("满级（3 级解锁）：{text}", "满级：{text}"),
    "TraditionCN": ("滿級（3 級解鎖）：{text}", "滿級：{text}"),
    "default": ("满级（3 级解锁）：{text}", "满级：{text}"),
}
MAX_LINE_OTHER = ("Max level (unlocks at Lv 3): {text}", "Max level: {text}")     # 其它语言（English 等）


def _pick_lang(texts, lang):
    return S.pick_text(texts, lang)          # 与加载器 LangFallback、运行时同一条回退链


VALS_RE = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
VALS_RESERVED = re.compile(r"^(level|(mul|add|attr_add|attr_pct|attr_raw)[0-9]+)$")


def _check_vals(d):
    """类体 vals = {名字: 数 | [每级一个]}：只给 desc / desc_max 的 {名字} 占位符用（回调里的数值放在文件顶部的表里，desc 引用同一份）。"""
    vals = d.get("vals_raw")
    if vals is None:
        return {}
    where = "%s %d 的 vals" % (d["kind"], d["sid"])
    if not isinstance(vals, dict):
        raise DeclarationError(d["path"], d["lineno"], '%s 必须是 {名字: 数 或 每级一个数的列表}' % where)
    out = {}
    for k, v in vals.items():
        if not isinstance(k, str) or not VALS_RE.match(k) or VALS_RESERVED.match(k):
            raise DeclarationError(d["path"], d["lineno"], "%s 的名字 %r 不行（小写字母开头的 [a-z0-9_]，不能和 level / mulN / addN / attr_* 重名）" % (where, k))
        out[k] = _spec_call_decl(d, S._mod_series, where, k, v, d["max_level"], 0.0)
    return out


def _desc_vals(d, i):
    """第 i 级（下标）的占位符取值：{mulN} = 第 N 条修正的百分比变化（带符号，如 +15）、{addN} = 加量（带符号），
    {attr_addN} / {attr_pctN} = 第 N 条属性的加值（面板数：HPMax / ShieldMax / ArmorMax 是 add ÷ 100）/ 百分比，{attr_rawN} = add 原数，{level} = 等级。"""
    vals = {"level": str(i + 1)}
    for n, m in enumerate(d["mods"]):
        vals["mul%d" % n] = "%+g" % round((m["mul"][i] - 1) * 100, 2)
        vals["add%d" % n] = ("+" if m["add"][i] >= 0 else "") + _num_text(m["add"][i])
    for n, a in enumerate(d["attrs"]):
        fPanel = a["add"][i] / float(PANEL_DIV.get(a["attr"], 1))
        vals["attr_add%d" % n] = ("+" if fPanel >= 0 else "") + _num_text(fPanel)
        vals["attr_raw%d" % n] = ("+" if a["add"][i] >= 0 else "") + _num_text(a["add"][i])
        vals["attr_pct%d" % n] = "%+g" % round(a["pct"][i], 2)
    for k, series in (d.get("vals") or {}).items():
        vals[k] = _num_text(series[i])
    return vals


def _format_desc(d, text, vals, what="desc"):
    try:
        return text.format(**vals)
    except (KeyError, IndexError, ValueError) as e:
        raise DeclarationError(d["path"], d["lineno"], "%s %d 的 %s 占位符不对（%s）：%r；可用 %s"
                               % (d["kind"], d["sid"], what, e, text, " ".join("{%s}" % k for k in sorted(vals))))


def _render_desc(d):
    """desc 里的占位符按每级的 mods / attrs 渲染（见 _desc_vals）。desc_max（只给 3 级的觉醒）按 3 级的数值渲染后，作为单独一行接在每一级后面：
    1、2 级是灰色的"满级（3 级解锁）：…"，3 级是金色的"满级：…"。"""
    dMax = d.get("desc_max") or {}
    lLangs = list(d["desc"]) + [k for k in dMax if k not in d["desc"]]
    out = {}
    for lang in lLangs:
        texts = d["desc"][lang] if lang in d["desc"] else (_pick_lang(d["desc"], lang) if d["desc"] else [""] * d["max_level"])
        lst = [_format_desc(d, text, _desc_vals(d, i)) for i, text in enumerate(texts)]
        if dMax:
            sMax = _format_desc(d, _pick_lang(dMax, lang), _desc_vals(d, d["max_level"] - 1), "desc_max")
            sLocked, sOpen = MAX_LINE_TEXT.get(lang, MAX_LINE_OTHER)
            for i in range(len(lst)):
                bOpen = i == d["max_level"] - 1
                sLine = "<color=%s>%s</color>" % (MAX_LINE_COLOR["unlocked" if bOpen else "locked"], (sOpen if bOpen else sLocked).format(text=sMax))
                lst[i] = (lst[i] + "\n" + sLine) if lst[i] else sLine
        out[lang] = lst
    return out


def _check_attrs_decl(d):
    attrs = d["attrs_raw"]
    if attrs is None:
        return []
    where = "%s %d 的 attrs" % (d["kind"], d["sid"])
    if not isinstance(attrs, (list, tuple)):
        raise DeclarationError(d["path"], d["lineno"], '%s 必须是 [{"attr": 英雄属性, "add": …, "pct": …}]' % where)
    out = []
    for i, a in enumerate(attrs):
        if not isinstance(a, dict) or a.get("attr") not in SCRATCH_BASE_ATTR or set(a) - {"attr", "add", "pct"} or ("add" not in a and "pct" not in a):
            raise DeclarationError(d["path"], d["lineno"], '%s[%d] 必须是 {"attr": %s 之一, "add": 加值 和 / 或 "pct": 百分比}'
                                   % (where, i, " / ".join(sorted(SCRATCH_BASE_ATTR))))
        out.append({"attr": a["attr"], "add": _spec_call_decl(d, S._mod_series, where, "add", a.get("add"), d["max_level"], 0.0),
                    "pct": _spec_call_decl(d, S._mod_series, where, "pct", a.get("pct"), d["max_level"], 0.0)})
        iDiv = PANEL_DIV.get(a["attr"])
        if iDiv and any(0 < abs(v) < iDiv for v in out[-1]["add"]):
            raise DeclarationError(d["path"], d["lineno"], '%s[%d]：%s 的 add 是游戏内部单位（面板数 ×%d），%r 不到面板 1 点；面板 +N 请写 N×%d'
                                   % (where, len(out) - 1, a["attr"], iDiv, out[-1]["add"], iDiv))
    return out


# ---- 怪物（@monster 的 skeleton 形态：属性 / 招式 / 阶段；与运行时 _monster / _ai 同规则） ----
MONSTER_SKILL_RANGE = (7102, 39328)      # 原版怪物技能号的范围（cl_platformdata/pc/monsterpf/p<号>.py，7102–39328）
MONSTER_SCALE_RANGE = (0.1, 10.0)
AI_SENSE_KEYS = ("view", "angle", "guard", "search")
AI_TREE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$")
AI_MAX_PHASES = 8


def _warn(msg):
    import sys
    print("警告: %s" % msg, file=sys.stderr)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _pair(v, ints=False):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all((_is_int(x) if ints else _num(x)) for x in v)


def _check_monster_skill(d, sid, skills, where):
    """招式的技能：本 mod 的 @skill(host="monster")，或原版怪物技能号。"""
    if not _is_int(sid) or sid <= 0:
        raise DeclarationError(d["path"], d["lineno"], "%s 的技能号必须是整数，得到 %r" % (where, sid))
    if sid in skills:
        if skills[sid].get("host") != "monster":
            raise DeclarationError(d["path"], d["lineno"], "%s 的技能 %d 是英雄技能（@skill 没有 host=\"monster\"），怪物招式要用 @skill(host=\"monster\")" % (where, sid))
        return
    occupied = game_ids.skill_sids()
    lo, hi = MONSTER_SKILL_RANGE
    if occupied is None:
        if not lo <= sid <= hi:
            raise DeclarationError(d["path"], d["lineno"], "%s 的技能 %d 不是本 mod 的 @skill(host=\"monster\")，也不在原版怪物技能号范围 [%d, %d]" % (where, sid, lo, hi))
        _warn("%s:%s: %s 的技能 %d 当作原版怪物技能（缺少游戏技能号清单，无法核对）" % (d["path"], d["lineno"], where, sid))
        return
    if sid not in occupied:
        raise DeclarationError(d["path"], d["lineno"], "%s 的技能 %d 既不是本 mod 的 @skill(host=\"monster\")，也不是游戏里已有的技能号" % (where, sid))
    if not lo <= sid <= hi:
        _warn("%s:%s: %s 的技能 %d 不在原版怪物技能号范围 [%d, %d]，可能不是怪物技能（运行时会按 m_PFType 再查）" % (d["path"], d["lineno"], where, sid, lo, hi))


def _check_move(d, m, skills, where):
    _check_monster_skill(d, m["sid"], skills, where)
    w = "%s 的 ai.use(%r)" % (where, m["sid"])
    weight = m.get("weight", 10)
    if not _is_int(weight) or weight <= 0:
        raise DeclarationError(d["path"], m["lineno"], "%s：weight 必须是正整数，得到 %r" % (w, weight))
    dist = m.get("dist", (0, 99))
    if not _pair(dist) or not 0 <= dist[0] < dist[1]:
        raise DeclarationError(d["path"], m["lineno"], "%s：dist 必须是 (近, 远)，0 <= 近 < 远，得到 %r" % (w, dist))
    rep = m.get("repeat", (1, 1))
    if not _pair(rep, ints=True) or not 1 <= rep[0] <= rep[1]:
        raise DeclarationError(d["path"], m["lineno"], "%s：repeat 必须是整数 (下限, 上限)，1 <= 下限 <= 上限，得到 %r" % (w, rep))


def _check_monster_ai(d, skills):
    ai = d["ai"]
    where = "monster %d 的 AI" % d["sid"]
    for m in ai["moves"]:
        _check_move(d, m, skills, "%s.moves" % where)
    if len(ai["phases"]) > AI_MAX_PHASES:
        raise DeclarationError(d["path"], ai["lineno"], "%s.phases 最多 %d 个阶段" % (where, AI_MAX_PHASES))
    last = 100
    for i, p in enumerate(ai["phases"]):
        w = "%s 的第 %d 阶段" % (where, i + 2)
        hp = p["hp_below"]
        if not _num(hp) or not 0 < hp < 1:
            raise DeclarationError(d["path"], p["lineno"], "%s：hp_below 必须是 0–1 之间的数（血量比例），得到 %r" % (w, hp))
        pct = int(round(hp * 100))
        if not 1 <= pct < last:
            raise DeclarationError(d["path"], p["lineno"], "%s：各阶段的 hp_below 必须严格递减（按整百分比），得到 %r" % (w, hp))
        last = pct
        cd = p.get("cooldown_scale")
        if cd is not None and (not _num(cd) or cd <= 0):
            raise DeclarationError(d["path"], p["lineno"], "%s：cooldown_scale 必须是正数（冷却乘的倍数）或 None，得到 %r" % (w, cd))
        for m in p.get("add", []):
            _check_move(d, m, skills, "%s 的 add" % w)
    sense = ai["sense"]
    if sense is not None:
        if not isinstance(sense, dict):
            raise DeclarationError(d["path"], ai["lineno"], "%s.sense 必须是字典 {view / angle / guard / search: 数}" % where)
        for k, v in sense.items():
            if k not in AI_SENSE_KEYS:
                raise DeclarationError(d["path"], ai["lineno"], "%s.sense 没有键 %r（可用：%s）" % (where, k, " / ".join(AI_SENSE_KEYS)))
            if not _num(v) or v <= 0 or (k == "angle" and v > 360):
                raise DeclarationError(d["path"], ai["lineno"], "%s.sense[%r] 必须是正数%s，得到 %r" % (where, k, "（<= 360）" if k == "angle" else "", v))
    keep = ai["keep_distance"]
    if keep is not None and (not _pair(keep) or not 0 <= keep[0] <= keep[1]):
        raise DeclarationError(d["path"], ai["lineno"], "%s.keep_distance 必须是 (近, 远)，0 <= 近 <= 远，得到 %r" % (where, keep))
    tree = ai["tree"]
    if tree is not None and (not isinstance(tree, str) or not AI_TREE_RE.match(tree)):
        raise DeclarationError(d["path"], ai["lineno"], "%s.tree 必须是原版行为树名（cl_betreedata 下，如 \"MonsterNear.SmallNearFsm\"），得到 %r" % (where, tree))


def _check_monsters(decls):
    """@monster：skeleton 形态的骨架号、属性、体型 / 经验、招式与阶段；两种形态的 passives 必须是本 mod 的 @passive；
    两种形态的档位（tier / elite）与破绽（flaw）按 monsterkind 的规则（与运行时 _monsterkind 同一份）解析，结果给 client.json。"""
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill"}
    passives = {d["sid"] for d in decls if d["kind"] == "passive"}
    for d in decls:
        if d["kind"] != "monster":
            continue
        where = "monster %d" % d["sid"]
        try:
            d["kind_tier"] = MK.resolve_tier(where, d.get("tier"), d.get("elite"))
            d["kind_flaw"] = MK.resolve_flaw(where, d.get("flaw"), d["kind_tier"])
        except MK.KindError as e:
            raise DeclarationError(d["path"], d["lineno"], str(e))
        if d.get("passives") is not None:
            if not isinstance(d["passives"], (list, tuple)):
                raise DeclarationError(d["path"], d["lineno"], "%s 的 passives 必须是 @passive 号的列表" % where)
            for sid in d["passives"]:
                if sid not in passives:
                    raise DeclarationError(d["path"], d["lineno"], "%s 的 passives 里的 %r 不是本 mod 的 @passive" % (where, sid))
        if d.get("skeleton") is None:
            continue
        if not _is_int(d["skeleton"]) or d["skeleton"] <= 0:
            raise DeclarationError(d["path"], d["lineno"], "%s 的 skeleton 必须是原版怪物的 SID（整数）" % where)
        if MONSTER_SID_RANGE[0] <= d["skeleton"] <= MONSTER_SID_RANGE[1]:
            raise DeclarationError(d["path"], d["lineno"], "%s 的 skeleton %d 在 mod 怪物号段里，骨架必须是原版怪物" % (where, d["skeleton"]))
        attrs = d.get("attrs")
        if attrs is not None:
            if not isinstance(attrs, dict):
                raise DeclarationError(d["path"], d["lineno"], "%s 的 attrs 必须是 {属性: 值} 字典（内部单位：HPMax / ArmorMax / ShieldMax = 面板 × 100）" % where)
            for k, v in attrs.items():
                if k not in effects.MONSTER_ATTRS:
                    raise DeclarationError(d["path"], d["lineno"], "%s 的 attrs 没有怪物属性 %r（可用：%s）" % (where, k, " / ".join(effects.MONSTER_ATTRS)))
                if not _num(v) or v < 0:
                    raise DeclarationError(d["path"], d["lineno"], "%s 的 attrs[%r] 必须是非负数，得到 %r" % (where, k, v))
        scale = d.get("scale")
        if scale is not None and (not _num(scale) or not MONSTER_SCALE_RANGE[0] <= scale <= MONSTER_SCALE_RANGE[1]):
            raise DeclarationError(d["path"], d["lineno"], "%s 的 scale 必须是 %g–%g 之间的数（1.0 = 原大），得到 %r" % ((where,) + MONSTER_SCALE_RANGE + (scale,)))
        exp = d.get("exp")
        if exp is not None and (not _is_int(exp) or exp < 0):
            raise DeclarationError(d["path"], d["lineno"], "%s 的 exp 必须是非负整数（击杀经验），得到 %r" % (where, exp))
        _check_monster_ai(d, skills)


def _anim_steps(sk):
    """技能（技能级时间线与每个节点的时间线）里的 monster_anim 步骤：[(位置说明, 步骤)]。"""
    out = []
    for ev, steps in sorted((sk.get("show") or {}).items()):
        out += [("show[%s]" % ev, st) for st in steps if st.get("do") == "monster_anim"]
    for n in sk.get("nodes", ()):
        for ev, steps in sorted((n.get("show") or {}).items()):
            out += [("%s.show[%s]" % (n["name"], ev), st) for st in steps if st.get("do") == "monster_anim"]
    return out


def _own_controller(d):
    """换了本体预制体（自带 controller）的怪物：动作不再跟 motion 走。从零的模型（没有 motion）本体总是资源包的。"""
    model = d.get("model_data")
    return bool(model) and MM.main_prefab(model) in MM.prefab_map(model)


def _anim_vocab(d):
    """骨架怪物的 Animator 触发器词表：换了本体预制体时是资源包 controller 的 Trigger 参数（_check_monster_models 读出来的；没读包时为 None），
    声明了 model 时按 model.json 的 motion（动画跟着它），否则按骨架。返回 (词表或 None, 说明)。"""
    if _own_controller(d):
        info = d.get("model_anim")
        return (info["triggers"] if info is not None else None), "资源包 controller（%s）" % MM.prefab_map(d["model_data"])[MM.main_prefab(d["model_data"])]
    motion = (d.get("model_data") or {}).get("motion")
    if motion is not None:
        return monster_anims.triggers_for(shape=motion), "模型 %d（model 的 motion）" % motion
    info = monster_anims.skeleton_info(d["skeleton"])
    what = "骨架 %d%s" % (d["skeleton"], "（%s，模型 %d）" % (info["name"], info["shape"]) if info else "")
    return monster_anims.triggers_for(d["skeleton"]), what


def _check_state(sk, at, st, d):
    """自带 controller 的怪物的 monster_anim state：状态要在 controller 里；layer 没写时取状态所在的层（只在一层时），写了要对得上。
    解析出的非 0 层写回步骤（client.json 的 layer；加载器按它 CrossFade，MonsterSkillRun.MonsterAnim）。"""
    name = st["state"]
    layers = d["model_anim"]["states"].get(name)
    where = "%s：monster_anim 的 state %r" % (at, name)
    if not layers:
        raise DeclarationError(sk["path"], sk["lineno"], "%s 不在资源包 controller 的状态里（有：%s）" % (where, " / ".join(sorted(d["model_anim"]["states"])) or "无"))
    if "layer" in st:
        if st["layer"] not in layers:
            raise DeclarationError(sk["path"], sk["lineno"], "%s 在第 %s 层，与 layer=%d 不符（一个技能被几只怪用时层要一致）"
                                   % (where, " / ".join(map(str, layers)), st["layer"]))
    elif len(layers) > 1:
        raise DeclarationError(sk["path"], sk["lineno"], "%s 在第 %s 层都有，写 layer 指明播哪一层" % (where, " / ".join(map(str, layers))))
    elif layers[0] != 0:
        st["layer"] = layers[0]


def _check_monster_anims(decls):
    """monster_anim 的 trigger 对骨架的动画触发器词表（monster_anims：原版代码对这个模型的 Animator 设过的触发器）：
    有词表时词表外的名字报错（CActionBase.Animator_SetTrigger 设一个不存在的触发器什么也不发生）；"Hit" 被 Animator_SetTrigger 直接丢掉，报错；
    没有词表的骨架、state=（Animator 状态名，离线没有数据）给警告。一个技能被几只怪物用时按每只怪物的骨架分别核对。
    换了本体预制体的怪物：词表是资源包 controller 的 Trigger 参数，state 按 controller 的状态核对并定层（_check_state）；没读包时只警告。"""
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill" and d.get("host") == "monster"}
    for d in sorted((d for d in decls if d["kind"] == "monster" and d.get("skeleton") is not None), key=lambda d: d["sid"]):
        vocab, what = _anim_vocab(d)
        for sid in d.get("skills") or ():
            sk = skills.get(sid)
            if sk is None:
                continue
            for where, st in _anim_steps(sk):
                at = "monster %d 的技能 %d 的 %s" % (d["sid"], sid, where)
                if st.get("trigger"):
                    name = st["trigger"]
                    if name in monster_anims.IGNORED:
                        raise DeclarationError(sk["path"], sk["lineno"], "%s：monster_anim 的 trigger %r 会被游戏丢掉（CActionBase.Animator_SetTrigger 遇到 \"Hit\" 直接返回）" % (at, name))
                    if vocab is None:
                        _warn("%s:%s: %s：%s 没有动画触发器词表，monster_anim 的 trigger %r 没核对（名字不对时实机什么也不发生）"
                              % (sk["path"], sk["lineno"], at, what, name))
                    elif monster_anims.canonical(name) not in vocab and _own_controller(d):
                        raise DeclarationError(sk["path"], sk["lineno"], "%s：monster_anim 的 trigger %r 不是%s的 Trigger 参数（有：%s）"
                                               % (at, name, what, " / ".join(vocab) or "无"))
                    elif monster_anims.canonical(name) not in vocab:
                        raise DeclarationError(sk["path"], sk["lineno"], "%s：monster_anim 的 trigger %r 不在%s的动画触发器里（%s）；"
                                               "词表来自原版代码设过的触发器（sdk/gfmod_sdk/data/monster_anim_triggers.json），别的名字请用 state=（Animator 状态名）"
                                               % (at, name, what, " / ".join(vocab)))
                elif st.get("state") and d.get("model_anim") is not None:
                    _check_state(sk, at, st, d)
                elif st.get("state"):
                    _warn("%s:%s: %s：monster_anim 的 state %r 不核对（离线没有%s的 Animator 状态数据，名字不对时实机日志 skill monster_anim … state= 照打、动作不变）"
                          % (sk["path"], sk["lineno"], at, st["state"], what))


def _monster_client(d):
    # shape：模型号。声明了 model 的怪物是 sid + 10000（自己的），否则取 Config.m_Shape（可为 null，沿用 base / 骨架的）
    # skeleton / skills / move_speed / scale：全新种类（skeleton 形态）给客户端的；变体形态是 null / []
    # data_sid：种类号 = sid（加载器把 monsterdata 行的 DataSID 写成它、核对它等于 sid）；tier：档位（null = 克隆来的行的档位，同 base / 骨架）；
    # flaw：声明了破绽时客户端 monsterflawdata[种类号] 的两项（null = 不登记破绽）。三项都是加载器 0.10.0 起认的（功能表）
    attrs = d.get("attrs") or {}
    speed = attrs.get("MoveSpeed")
    return {"sid": d["sid"], "data_sid": d["sid"], "base": d["base"], "name": d["name"],
            "shape": d["sid"] + MONSTER_MODEL_OFFSET if d.get("model") else d["shape"], "model": d.get("model_data"),
            "skeleton": d.get("skeleton"), "skills": list(d.get("skills") or []),
            "move_speed": speed if _is_int(speed) else None, "tier": d["kind_tier"],
            "scale": float(d["scale"]) if d.get("scale") is not None else None, "flaw": MK.client_flaw(d["kind_flaw"])}


def _check_awakens(decls):
    """觉醒 / 等级被动：hero 必须是本 mod 的英雄（按它自己的 Career 归属）；修正表对照本 mod 的 @skill / @resource 规范化；
    每个英雄至少 3 个觉醒（金杯抽不满）、每棵树最多 6 个（树面板的格子）、每个等级只有一条等级被动。desc 的占位符按每级数值渲染。"""
    heroes = {d["sid"]: d for d in decls if d["kind"] == "hero"}
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill"}
    res = {d["sid"] for d in decls if d["kind"] == "resource"}

    def kinds_of(sid):
        sk = skills.get(sid)
        return None if sk is None else {n["name"]: n["kind"] for n in sk["nodes"]}

    per_hero, per_tree, grade_lv = {}, {}, {}
    for d in decls:
        if d["kind"] not in ("awaken", "grade"):
            continue
        h = heroes.get(d["hero"])
        if h is None:
            raise DeclarationError(d["path"], d["lineno"], "%s %d 的 hero %d 必须是本 mod 的 @hero（按英雄自己的 Career 归属）" % (d["kind"], d["sid"], d["hero"]))
        d["mods"] = _spec_call_decl(d, S.check_mods, "%s %d" % (d["kind"], d["sid"]), d["mods_raw"], d["max_level"], kinds_of, res)
        d["attrs"] = _check_attrs_decl(d)
        d["vals"] = _check_vals(d)
        d["desc"] = _render_desc(d)
        if d["kind"] == "grade":
            if (d["hero"], d["level"]) in grade_lv:
                raise DeclarationError(d["path"], d["lineno"], "hero %d 的 %d 级已经有等级被动 %d" % (d["hero"], d["level"], grade_lv[(d["hero"], d["level"])]))
            grade_lv[(d["hero"], d["level"])] = d["sid"]
            continue
        per_hero.setdefault(d["hero"], []).append(d)
        per_tree.setdefault((d["hero"], d["tree"]), []).append(d)
    for (hero, tree), lst in sorted(per_tree.items()):
        if len(lst) > AWAKEN_TREE_MAX:
            raise DeclarationError(lst[-1]["path"], lst[-1]["lineno"], "hero %d 的觉醒树 %d 有 %d 个觉醒，最多 %d 个（觉醒树面板的格子数）" % (hero, tree, len(lst), AWAKEN_TREE_MAX))
    for hero, lst in sorted(per_hero.items()):
        if len(lst) < AWAKEN_HERO_MIN:
            raise DeclarationError(lst[0]["path"], lst[0]["lineno"], "hero %d 只有 %d 个觉醒，至少要 %d 个（金杯一次给 3 个候选）" % (hero, len(lst), AWAKEN_HERO_MIN))


def _skill_max_times(decls):
    """技能的最长时长按本 mod 的觉醒 / 等级被动修正再算一遍（往变长的方向全算上；运行时 _skill.max_time_of 同一函数、同一组修正），超过上限报错。"""
    mods = [m for d in decls if d["kind"] in ("awaken", "grade") for m in d.get("mods") or ()]
    for d in decls:
        if d["kind"] != "skill":
            continue
        plain = [(n["name"], n["kind"], n["params"], n["charge"]) for n in d["nodes"]]
        d["max_time"] = S.skill_max_seconds(d["sid"], plain, d.get("backswing") or 0.0, mods)
        _spec_call_decl(d, S.check_max_time, "skill %d" % d["sid"], d["max_time"], d.get("timeout"))


def _spec_call_decl(d, fn, *args):
    try:
        return fn(*args)
    except S.SpecError as e:
        raise DeclarationError(d["path"], d["lineno"], str(e))


def _awaken_client(d):
    return {"sid": d["sid"], "hero": d["hero"], "name": d["name"], "desc": d["desc"], "icon": d["icon"], "max_level": d["max_level"],
            "weight": d["weight"], "tree": d["tree"], "mods": d["mods"]}


def _grade_client(d):
    return {"sid": d["sid"], "level": d["level"], "name": d["name"], "desc": d["desc"], "mods": d["mods"]}


def _check_resources(decls):
    """资源的 only_in_mode 必须是本 mod 的形态；技能的 cost 必须引用本 mod 的资源。"""
    modes = {d["sid"] for d in decls if d["kind"] == "mode"}
    res = {d["sid"] for d in decls if d["kind"] == "resource"}
    for d in decls:
        if d["kind"] == "resource" and d["only_in_mode"] is not None and d["only_in_mode"] not in modes:
            raise DeclarationError(d["path"], d["lineno"], "resource %s 的 only_in_mode %r 没有在本 mod 里用 @mode 声明" % (d["sid"], d["only_in_mode"]))
        if d["kind"] == "skill":
            for r in d["cost"]:
                if r not in res:
                    raise DeclarationError(d["path"], d["lineno"], "skill %d 的 cost 用到的资源 %r 没有在本 mod 里用 @resource 声明" % (d["sid"], r))


def _check_crosshair_states(decls):
    """形态准星按技能状态换上的（while）：本 mod 的 @skill 要有那个阶段（aim = 有 aim=；charge = hold=True 且没有 aim），
    value 引用的仪表量要在那个技能的 gauges 里，until="land" 的技能要有位移节点（WinkPos / JumpAttack / JumpCrash：最后一个结束 = 落地）。
    别的 mod 的技能由加载器在载入时核对（CrosshairModel.Check）。"""
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill"}
    for d in decls:
        if d["kind"] != "mode" or not isinstance(d.get("crosshair"), dict) or "while" not in d["crosshair"]:
            continue
        for key, st in d["crosshair"]["while"].items():
            sid, phase = key.split(":")
            sk = skills.get(int(sid))
            if sk is None:
                continue
            w = "mode %s 的 crosshair 的 while[%r]" % (d["sid"], key)
            if phase == "aim" and not sk["aim"]:
                raise DeclarationError(d["path"], d["lineno"], "%s：技能 %s 没有 aim=（没有按住瞄准的阶段）" % (w, sid))
            if phase == "charge" and (not sk["hold"] or sk["aim"]):
                raise DeclarationError(d["path"], d["lineno"], "%s：技能 %s 不是 hold=True 的按住蓄力技能（有 aim 的技能按住是瞄准，用 :aim）" % (w, sid))
            if st.get("value") is not None and st["value"] not in (sk.get("gauges") or {}):
                raise DeclarationError(d["path"], d["lineno"], "%s：技能 %s 没有仪表量 %r（@skill(gauges=)，已有：%s）"
                                       % (w, sid, st["value"], "、".join(sorted(sk.get("gauges") or {})) or "无"))
            if st.get("until") == "land" and not any(n["kind"] in S.DISPLACEMENT_KINDS for n in sk["nodes"]):
                raise DeclarationError(d["path"], d["lineno"], "%s：技能 %s 没有位移节点（%s），until=\"land\" 无从判断落地（用 \"end\"：显示到技能结束）"
                                       % (w, sid, " / ".join(S.DISPLACEMENT_KINDS)))


def _check_modes(decls):
    """形态的 enter 技能不能被两个形态共用；英雄的 modes 必须是本 mod 声明的形态；没有 enter 的形态只能是挂它的英雄的 default_mode。"""
    modes = {d["sid"]: d for d in decls if d["kind"] == "mode"}
    enters = {}
    defaults = {d["default_mode"] for d in decls if d["kind"] == "hero" and d["default_mode"] is not None}
    for d in modes.values():
        if d["enter"] is None:
            if d["sid"] not in defaults:
                raise DeclarationError(d["path"], d["lineno"], "mode %s 没有 enter（切换技能），必须是某个英雄的 default_mode（@hero(modes=[%r], default_mode=%r)）"
                                       % (d["sid"], d["sid"], d["sid"]))
            continue
        if d["enter"] in enters:
            raise DeclarationError(d["path"], d["lineno"], "技能 %d 已经是形态 %s 的 enter 技能" % (d["enter"], enters[d["enter"]]))
        enters[d["enter"]] = d["sid"]
    for d in decls:
        if d["kind"] != "hero":
            continue
        for m in d["modes"]:
            if m not in modes:
                raise DeclarationError(d["path"], d["lineno"], "hero %d 的形态 %r 没有在本 mod 里用 @mode 声明" % (d["sid"], m))
            if modes[m]["enter"] is None and d["default_mode"] != m:
                raise DeclarationError(d["path"], d["lineno"], "hero %d 的形态 %r 没有 enter（切换技能），只能作这个英雄的 default_mode" % (d["sid"], m))
        extra_keys = {o["key"] for o in d["extra_skills"] if o["key"]}
        both = sorted(extra_keys & set(d["keys"]))
        if both:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的键 %s 同时出现在 extra_skills 和 keys 里" % (d["sid"], "、".join(both)))


def _collect_skill_icons(src_dir, decls):
    """@skill / @awaken 的图标（mod 目录里的 PNG）原样带进产物。"""
    out = set()
    for d in decls:
        if d["kind"] not in ("skill", "awaken") or d["icon"] is None:
            continue
        try:
            norm = _inside(src_dir, d["icon"], "技能图标", "mod 目录")
        except _ModelError as e:
            raise DeclarationError(d["path"], d["lineno"], str(e))
        if not os.path.isfile(os.path.join(src_dir, norm)):
            raise DeclarationError(d["path"], d["lineno"], "技能图标不存在: %s" % d["icon"])
        d["icon"] = norm
        out.add(norm)
    return sorted(out)


def _json_in_mod(src_dir, rel, what, path, lineno):
    """mod 目录内的 JSON 文件：路径不能逃出 mod 目录，必须能解析成 JSON 对象。返回 (规范化相对路径, 内容)。"""
    try:
        norm = _inside(src_dir, rel, what, "mod 目录")
    except _ModelError as e:
        raise DeclarationError(path, lineno, str(e))
    full = os.path.join(src_dir, norm)
    if not os.path.isfile(full):
        raise DeclarationError(path, lineno, "%s 不存在: %s" % (what, rel))
    try:
        with open(full, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as e:
        raise DeclarationError(path, lineno, "%s 无法解析为 JSON: %s（%s）" % (what, rel, e))
    if not isinstance(data, dict):
        raise DeclarationError(path, lineno, "%s 必须是 JSON 对象: %s" % (what, rel))
    return norm, data


def _collect_levels(src_dir, decls):
    """校验每个 level 声明引用的线路与 levelinfo 文件，原样带进产物。返回要复制的文件（相对 mod 根）。"""
    out = set()
    for d in decls:
        if d["kind"] != "level":
            continue
        rooms = []
        for area, lines in d["rooms"]:
            fixed = {}
            for rel, weight in lines.items():
                norm, data = _json_in_mod(src_dir, rel, "线路文件", d["path"], d["lineno"])
                if "area" in data and data["area"] != area:
                    raise DeclarationError(d["path"], d["lineno"],
                                           "线路文件 %s 里的 area 是 %r，却放在区域 %r 里" % (rel, data["area"], area))
                if norm in fixed:
                    raise DeclarationError(d["path"], d["lineno"], "区域 %r 里线路文件 %s 重复" % (area, rel))
                fixed[norm] = weight
                out.add(norm)
            rooms.append((area, fixed))
        d["rooms"] = rooms
        if d["info"]:
            d["info"], _ = _json_in_mod(src_dir, d["info"], "levelinfo 文件", d["path"], d["lineno"])
            out.add(d["info"])
    return sorted(out)


def _build_maps(src_dir, decls):
    """每个 game_map 声明生成产物（逻辑层数据包、mapinfo、清单、客户端两个包），并检查 mod 地图上的 level：返回 {地图号: 产物}。"""
    maps = [d for d in decls if d["kind"] == "game_map"]
    if not maps:
        return {}
    from . import mapbuild
    products = {}
    for d in maps:
        products[d["sid"]] = mapbuild.build_map_product(src_dir, d)
    for d in decls:
        if d["kind"] != "level" or d["map"] not in products:
            continue
        prod = products[d["map"]]
        if not _is_int(d["like"]):
            raise DeclarationError(d["path"], d["lineno"], "mod 地图 %d 上的关卡必须写 like=<一个原版关的 id>（客户端表克隆它的行，存档里换成它的 id）" % d["map"])
        for area, lines in d["rooms"]:
            if area not in prod["areas"]:
                raise DeclarationError(d["path"], d["lineno"], "区域 %r 不是地图 %d 的区域（map.json 的 areas: %r）" % (area, d["map"], prod["areas"]))
            for rel in sorted(lines):
                with open(os.path.join(src_dir, rel), encoding="utf-8") as f:
                    line = json.load(f)
                bad = mapbuild.check_line_points(prod, line, rel)
                if bad:
                    raise DeclarationError(d["path"], d["lineno"], "线路里有不在可行走区域的坐标：\n  " + "\n  ".join(bad))
    return products


def _default_compile(py_path, pyc_path, dfile):
    from .compiler import compile_file
    compile_file(py_path, pyc_path, dfile)


def _swap_in(tmp_target, final):
    backup = None
    if os.path.lexists(final):
        backup = final + ".old-%d" % os.getpid()
        os.rename(final, backup)
    try:
        os.rename(tmp_target, final)
    except BaseException:
        if backup:
            os.rename(backup, final)
        raise
    if backup:
        shutil.rmtree(backup, ignore_errors=True)


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
GLB_MAGIC = b"glTF"
MODEL_FORMAT = 1
MOTION_RANGES = {"weapon": (1001, 1999), "monster": (2001, 7999)}     # 动作模板（原版外形号 / 怪物模型号）的合法范围
# 自带模型的怪物：模型号 = sid + MONSTER_MODEL_OFFSET（固定映射），50010–59999；游戏的 modeldata 最大只到 7065，网络里模型号 2 字节
MONSTER_MODEL_OFFSET = 10000


class _ModelError(Exception):
    pass


def _inside(base, rel, what, boundary="模型目录"):
    """rel（相对 base 的路径）规范化成 / 写法，必须不逃出 base（含符号链接）。"""
    if not isinstance(rel, str) or not rel:
        raise _ModelError("%s 必须是非空路径字符串" % what)
    if os.path.isabs(rel) or rel.startswith(("/", "\\")) or (len(rel) > 1 and rel[1] == ":"):
        raise _ModelError("%s 必须是相对路径: %s" % (what, rel))
    norm = os.path.normpath(rel).replace(os.sep, "/")
    if norm == ".." or norm.startswith("../") or norm == ".":
        raise _ModelError("%s 不能超出%s: %s" % (what, boundary, rel))
    real_base = os.path.realpath(base)
    real = os.path.realpath(os.path.join(base, norm))
    if real != real_base and not real.startswith(real_base + os.sep):
        raise _ModelError("%s 不能超出%s: %s" % (what, boundary, rel))
    return norm


def _check_png(full, shown, what):
    if not os.path.isfile(full):
        raise _ModelError("%s 引用的文件不存在: %s" % (what, shown))
    with open(full, "rb") as f:
        if f.read(8) != PNG_MAGIC:
            raise _ModelError("%s 引用的文件不是 PNG: %s" % (what, shown))


def _sha1(full):
    with open(full, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def _check_glb(full, shown, what):
    if not os.path.isfile(full):
        raise _ModelError("%s 引用的文件不存在: %s" % (what, shown))
    with open(full, "rb") as f:
        if f.read(4) != GLB_MAGIC:
            raise _ModelError("%s 引用的文件不是 glb（缺少 glTF 魔数）: %s" % (what, shown))


_NODE_FIELDS = {"position": 3, "rotation": 4, "scale": 3}


def _load_nodes(doc, where):
    """model.json 的 nodes：调整模板预制体里某些节点的局部位置 / 旋转(四元数 xyzw) / 缩放。

    键是节点路径，第一段是模板预制体名，写法与导出的 reference/prefabs/*.json 里的 path 一致，
    如 "1002/1002_Right/Home/muzzle"。用于网格改了形状之后把枪口等定位节点挪到新位置。
    """
    nodes = doc.get("nodes", {})
    if not isinstance(nodes, dict):
        raise _ModelError("%s 的 nodes 必须是 {节点路径: {position/rotation/scale}} 字典" % where)
    out = {}
    for path in sorted(nodes, key=str):
        spec = nodes[path]
        if not isinstance(path, str) or path.count("/") < 1 or any(not seg for seg in path.split("/")):
            raise _ModelError("%s 的 nodes 键必须是 \"预制体名/节点/…\" 形式的路径: %r" % (where, path))
        if not isinstance(spec, dict) or not spec:
            raise _ModelError("%s 的 nodes[%r] 必须是非空字典" % (where, path))
        unknown = sorted(set(spec) - set(_NODE_FIELDS))
        if unknown:
            raise _ModelError("%s 的 nodes[%r] 里有不认识的键: %s" % (where, path, ", ".join(map(str, unknown))))
        item = {}
        for field in sorted(spec):
            v = spec[field]
            n = _NODE_FIELDS[field]
            if (not isinstance(v, list) or len(v) != n
                    or any(isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or x in (float("inf"), float("-inf")) for x in v)):
                raise _ModelError("%s 的 nodes[%r].%s 必须是 %d 个有限数字" % (where, path, field, n))
            item[field] = [float(x) for x in v]
        out[path] = item
    return out


def _load_bundle(doc, mdir, mrel, where):
    """model.json 的 bundle：Unity 2018.4 打的资源包，以及用它里面的哪些资源。没声明返回 None。

    animations: {模板里的动画片段名: 资源包里的片段名}，覆盖动作模板的动画；
    prefabs:    {模板预制体名（如 "1002"、"1002_TPP"）: 资源包里的预制体名}，整个替换模板的预制体。
    材质（资源包预制体里的材质，加载器 ModMaterials）：
    shader / materials: 目标游戏 shader（包的 / {材质名: shader}；名字在游戏 shader 表里）；不写时坏掉的材质换成模板的主 shader；
    outline_width / material_props / effect_textures / normalize: 同英雄包条目（gfmod_sdk.materials），角色 = 模板预制体名。
    """
    b = doc.get("bundle")
    if b is None:
        return None
    if not isinstance(b, dict):
        raise _ModelError("%s 的 bundle 必须是字典" % where)
    unknown = sorted(set(b) - {"file", "animations", "prefabs", "shader", "materials"} - set(MAT.DECL_KEYS))
    if unknown:
        raise _ModelError("%s 的 bundle 里有不认识的键: %s" % (where, ", ".join(map(str, unknown))))
    norm = _inside(mdir, b.get("file"), "%s 的 bundle.file" % where)
    full = os.path.join(mdir, norm)
    if not os.path.isfile(full):
        raise _ModelError("%s 的 bundle.file 不存在: %s" % (where, b.get("file")))
    with open(full, "rb") as f:
        if f.read(7) != b"UnityFS":
            raise _ModelError("%s 的 bundle.file 不是 Unity 资源包: %s" % (where, b.get("file")))
    out = {"file": "%s/%s" % (mrel, norm)}
    for key in ("animations", "prefabs"):
        m = b.get(key, {})
        if not isinstance(m, dict) or any(
                not isinstance(k, str) or not k or not isinstance(v, str) or not v for k, v in m.items()):
            raise _ModelError("%s 的 bundle.%s 必须是 {模板里的名字: 资源包里的名字}，都是非空字符串" % (where, key))
        out[key] = {k: m[k] for k in sorted(m)}
    if not out["animations"] and not out["prefabs"]:
        raise _ModelError("%s 的 bundle 至少要有 animations 或 prefabs 之一" % where)
    shader = b.get("shader")
    mats = b.get("materials") or {}
    if shader is not None and (not isinstance(shader, str) or SH.game_shader(shader) is None):
        raise _ModelError("%s 的 bundle.shader=%r 不是游戏 shader（表：sdk/gfmod_sdk/data/game_shaders.json）" % (where, shader))
    if not isinstance(mats, dict) or not all(isinstance(k, str) and k and isinstance(v, str) for k, v in mats.items()):
        raise _ModelError("%s 的 bundle.materials 必须是 {材质名: 游戏 shader 名}" % where)
    for k, v in sorted(mats.items()):
        if SH.game_shader(v) is None:
            hint = SH.suggest(v)
            raise _ModelError("%s 的 bundle.materials[%r]=%r 不是游戏 shader%s" % (where, k, v, "；是不是 %s" % " / ".join(map(repr, hint)) if hint else ""))
    decl = _material_decl(b, "%s 的 bundle" % where, set(out["prefabs"]), shader, mats)
    if decl and not out["prefabs"]:
        raise _ModelError("%s 的 bundle 写了材质声明（%s）但没有 prefabs：材质声明只作用于资源包里的预制体" % (where, ", ".join(sorted(decl))))
    if shader is not None:
        out["shader"] = shader
    if mats:
        out["materials"] = {k: mats[k] for k in sorted(mats)}
    used = sorted(({shader} if shader else set()) | set(mats.values()))
    if used:
        out["shaders"] = {n: {"game": {"bundle": SH.game_shader(n)["bundle"], "asset": SH.game_shader(n)["asset"]}} for n in used}
    out.update(decl)
    return out


LOCATOR_EPS = 1e-5


def _finite_list(v, n):
    return (isinstance(v, list) and len(v) == n
            and all(not isinstance(x, bool) and isinstance(x, (int, float)) and x == x and x not in (float("inf"), float("-inf"))
                    for x in v))


def _load_locators(doc, mdir, where):
    """model.json 的 locators：glb 里的定位点（`locator_<名字>` 节点）被挪动后，换算成各预制体目标节点的新局部位置。

    返回 {节点路径: {"position": [x,y,z]}}。glb 没改（sha1 等于 mesh_origins）、glb 里没有该定位点、位移小于 1e-5 都视为没动。
    """
    locs = doc.get("locators", {})
    if not isinstance(locs, dict):
        raise _ModelError("%s 的 locators 必须是 {定位点名: {mesh, origin, targets}} 字典" % where)
    meshes = doc.get("meshes", {})
    origins = doc.get("mesh_origins", {})
    if not isinstance(meshes, dict) or not isinstance(origins, dict):
        return {}
    origin_by_file = {}
    for k, v in origins.items():
        if isinstance(v, str) and isinstance(k, str):
            origin_by_file[os.path.normpath(k).replace(os.sep, "/")] = v.lower()
    out = {}
    for name in sorted(locs, key=str):
        what = "%s 的 locators[%r]" % (where, name)
        spec = locs[name]
        if not isinstance(name, str) or not name:
            raise _ModelError("%s 的 locators 键必须是非空字符串" % where)
        if not isinstance(spec, dict):
            raise _ModelError("%s 必须是字典" % what)
        unknown = sorted(set(spec) - {"mesh", "origin", "targets"})
        if unknown:
            raise _ModelError("%s 里有不认识的键: %s" % (what, ", ".join(map(str, unknown))))
        mkey = spec.get("mesh")
        if not isinstance(mkey, str) or mkey not in meshes:
            raise _ModelError("%s.mesh 必须是 meshes 里的网格键，实际为 %r" % (what, mkey))
        if not _finite_list(spec.get("origin"), 3):
            raise _ModelError("%s.origin 必须是 3 个有限数字" % what)
        targets = spec.get("targets")
        if not isinstance(targets, list) or not targets:
            raise _ModelError("%s.targets 必须是非空列表" % what)
        for i, t in enumerate(targets):
            tw = "%s.targets[%d]" % (what, i)
            if not isinstance(t, dict):
                raise _ModelError("%s 必须是字典" % tw)
            extra = sorted(set(t) - {"node", "local", "matrix"})
            if extra:
                raise _ModelError("%s 里有不认识的键: %s" % (tw, ", ".join(map(str, extra))))
            node = t.get("node")
            if not isinstance(node, str) or node.count("/") < 1 or any(not seg for seg in node.split("/")):
                raise _ModelError("%s.node 必须是 \"预制体名/节点/…\" 形式的路径: %r" % (tw, node))
            if not _finite_list(t.get("local"), 3):
                raise _ModelError("%s.local 必须是 3 个有限数字" % tw)
            if not _finite_list(t.get("matrix"), 9):
                raise _ModelError("%s.matrix 必须是 9 个有限数字（行主序 3x3）" % tw)
        norm = _inside(mdir, meshes[mkey], "%s 的 meshes[%r]" % (where, mkey))
        full = os.path.join(mdir, norm)
        _check_glb(full, norm, "meshes[%r]" % mkey)
        if origin_by_file.get(norm) == _sha1(full):
            continue
        with open(full, "rb") as f:
            try:
                pos = mesh.glb.read_locators(f.read()).get(name)
            except mesh.glb.GlbError as e:
                raise _ModelError("%s：读取 %s 失败: %s" % (what, norm, e))
        if pos is None:
            continue
        delta = [pos[i] - spec["origin"][i] for i in range(3)]
        if sum(d * d for d in delta) ** 0.5 < LOCATOR_EPS:
            continue
        for t in targets:
            m, loc = t["matrix"], t["local"]
            out[t["node"]] = {"position": [float(loc[r] + m[r * 3] * delta[0] + m[r * 3 + 1] * delta[1] + m[r * 3 + 2] * delta[2])
                                           for r in range(3)]}
    return out


def _load_meshes(doc, mdir, mrel, where):
    """校验并转换 model.json 的 meshes：返回 (键 -> 产物路径, {产物路径: gfmesh 字节})。"""
    meshes = doc.get("meshes", {})
    if not isinstance(meshes, dict):
        raise _ModelError("%s 的 meshes 必须是 {网格键: glb 路径} 字典" % where)
    origins = doc.get("mesh_origins", {})
    if not isinstance(origins, dict):
        raise _ModelError("%s 的 mesh_origins 必须是 {glb 路径: sha1} 字典" % where)
    origin_by_file = {}
    for k, v in origins.items():
        if not isinstance(v, str) or not v:
            raise _ModelError("%s 的 mesh_origins[%r] 必须是 sha1 字符串" % (where, k))
        origin_by_file[_inside(mdir, k, "%s 的 mesh_origins 键" % where)] = v.lower()
    out, generated = {}, {}
    for key in sorted(meshes, key=lambda k: str(k)):
        if not isinstance(key, str) or not key:
            raise _ModelError("%s 的 meshes 键必须是非空字符串" % where)
        what = "meshes[%r]" % key
        norm = _inside(mdir, meshes[key], "%s 的 %s" % (where, what))
        full = os.path.join(mdir, norm)
        _check_glb(full, norm, what)
        if origin_by_file.get(norm) == _sha1(full):
            continue                                            # 没改：沿用模板里的网格
        out_rel = "%s/%s.gfmesh" % (mrel, os.path.splitext(norm)[0])
        with open(full, "rb") as f:
            try:
                generated[out_rel] = mesh.glb_to_gfmesh(f.read())
            except BuildError as e:
                raise _ModelError("%s（%s）转换失败: %s" % (what, norm, e))
        out[key] = out_rel
    return out, generated


def _load_model(src_dir, model_rel, kind="weapon"):
    """读并校验模型目录，返回 (client.json 里的 model 项, 要复制的文件列表（相对 mod 根）, {产物路径: 生成的字节})。

    kind 是 "weapon" 或 "monster"：动作模板的范围不同，怪物没有图标。
    """
    mrel = _inside(src_dir, model_rel, "model", "mod 目录")
    mdir = os.path.join(src_dir, mrel)
    if not os.path.isdir(mdir):
        raise _ModelError("model 目录不存在: %s" % model_rel)
    mj = os.path.join(mdir, "model.json")
    if not os.path.isfile(mj):
        raise _ModelError("找不到 %s/model.json" % mrel)
    try:
        with open(mj, encoding="utf-8") as f:
            doc = json.load(f)
    except (ValueError, OSError) as e:
        raise _ModelError("无法读取 %s/model.json: %s" % (mrel, e))
    where = "%s/model.json" % mrel
    if not isinstance(doc, dict):
        raise _ModelError("%s 必须是 JSON 对象" % where)
    known = {"format", "motion", "icon", "materials", "textures", "meshes", "mesh_origins", "bundle", "nodes", "locators"}
    if kind == "monster":
        known |= {"body", "client"}         # 怪物自己的体型（两层）与 modeldata 行（monstermodel.py）
    unknown = sorted(set(doc) - known)
    if unknown:
        raise _ModelError("%s 里有不认识的键: %s" % (where, ", ".join(unknown)))
    if not _is_int(doc.get("format")) or doc["format"] != MODEL_FORMAT:
        raise _ModelError("%s 的 format 必须是 %d，实际为 %r" % (where, MODEL_FORMAT, doc.get("format")))
    motion = doc.get("motion")
    # 怪物不写 motion = 从零的模型（不借任何原版怪物的模型，monstermodel.check_scratch）；写了的照旧是模板模型（导出原版怪物再改）
    scratch = kind == "monster" and "motion" not in doc
    lo, hi = MOTION_RANGES[kind]
    if not scratch and (not _is_int(motion) or not lo <= motion <= hi):
        raise _ModelError("%s 的 motion 必须是 %d-%d 的整数（沿用哪个原版%s的动作），实际为 %r%s"
                          % (where, lo, hi, "外形号" if kind == "weapon" else "怪物模型号", motion,
                             "；从零的怪物模型不写 motion（modkit/docs/monster_modeling.md）" if kind == "monster" else ""))
    if scratch:
        extra = [k for k in MM.SCRATCH_DOC_FORBIDDEN if k in doc]
        if extra:
            raise _ModelError("%s 没写 motion（从零的模型）：%s 只用于写了 motion 的模板模型（改导出的原版怪物的贴图 / 网格 / 节点），"
                              "从零模型的贴图、网格都在资源包里，去掉它们" % (where, " / ".join(extra)))
    if kind == "monster" and doc.get("icon") is not None:
        raise _ModelError("%s 的 icon 只对武器有意义，怪物的 model.json 里应为 null 或删掉" % where)
    metas = doc.get("textures", {})
    if not isinstance(metas, dict):
        raise _ModelError("%s 的 textures 必须是 {文件: {srgb, origin}} 字典" % where)
    meta_by_file = {}
    for k, v in metas.items():
        nk = _inside(mdir, k, "%s 的 textures 键" % where)
        if not isinstance(v, dict):
            raise _ModelError("%s 的 textures[%r] 必须是字典" % (where, k))
        extra = sorted(set(v) - {"srgb", "origin"})
        if extra:
            raise _ModelError("%s 的 textures[%r] 里有不认识的键: %s" % (where, k, ", ".join(extra)))
        if "srgb" in v and not isinstance(v["srgb"], bool):
            raise _ModelError("%s 的 textures[%r].srgb 必须是 true/false" % (where, k))
        if "origin" in v and (not isinstance(v["origin"], str) or not v["origin"]):
            raise _ModelError("%s 的 textures[%r].origin 必须是 sha1 字符串" % (where, k))
        meta_by_file[nk] = v

    def kept(norm, what):
        full = os.path.join(mdir, norm)
        _check_png(full, norm, what)
        origin = meta_by_file.get(norm, {}).get("origin")
        return origin is None or _sha1(full) != origin.lower()

    files = []
    materials = {}
    mats = doc.get("materials", {})
    if not isinstance(mats, dict):
        raise _ModelError("%s 的 materials 必须是 {材质名: {textures: {...}}} 字典" % where)
    for mname in sorted(mats):
        entry = mats[mname]
        if not isinstance(mname, str) or not mname:
            raise _ModelError("%s 的材质名必须是非空字符串" % where)
        if not isinstance(entry, dict) or set(entry) - {"textures"}:
            raise _ModelError("%s 的材质 %r 必须是只含 textures 的字典" % (where, mname))
        slots = entry.get("textures", {})
        if not isinstance(slots, dict):
            raise _ModelError("%s 的材质 %r 的 textures 必须是 {贴图槽: PNG 路径} 字典" % (where, mname))
        out = {}
        for slot in sorted(slots):
            if not isinstance(slot, str) or not slot:
                raise _ModelError("%s 的材质 %r 的贴图槽名必须是非空字符串" % (where, mname))
            norm = _inside(mdir, slots[slot], "%s 的材质 %r 槽 %s" % (where, mname, slot))
            if kept(norm, "材质 %r 槽 %s" % (mname, slot)):
                path = "%s/%s" % (mrel, norm)
                out[slot] = {"file": path, "srgb": meta_by_file.get(norm, {}).get("srgb", True)}
                files.append(path)
        if out:
            materials[mname] = out
    icon = doc.get("icon")
    icon_path = None
    if icon is not None and kind == "weapon":
        norm = _inside(mdir, icon, "%s 的 icon" % where)
        if kept(norm, "icon"):
            icon_path = "%s/%s" % (mrel, norm)
            files.append(icon_path)
    mesh_files, generated = _load_meshes(doc, mdir, mrel, where)
    result = {"motion": motion, "icon": icon_path, "materials": materials, "meshes": mesh_files}
    nodes = _load_locators(doc, mdir, where)
    for path, spec in _load_nodes(doc, where).items():      # 作者显式写的 nodes 优先
        nodes.setdefault(path, {}).update(spec)
    nodes = {k: nodes[k] for k in sorted(nodes)}
    if nodes:
        result["nodes"] = nodes
    bundle = _load_bundle(doc, mdir, mrel, where)
    if bundle is not None:
        result["bundle"] = bundle
        files.append(bundle["file"])
    for key, load in (("body", MM.load_body), ("client", MM.load_client)):
        if kind == "monster" and key in doc:     # 不写就不出现在 client.json（照抄 motion，产物不变）
            try:
                result[key] = load(doc[key], "%s 的 %s" % (where, key))
            except MM.ModelSpecError as e:
                raise _ModelError(str(e))
    if scratch:
        try:
            roles = MM.check_scratch(result, where)
        except MM.ModelSpecError as e:
            raise _ModelError(str(e))
        # client.json 里从零模型的预制体表写成 bundle.roles（角色 -> 包里的名字），与写了 motion 时的 bundle.prefabs（模板预制体名 -> 包里的名字）分开
        result["bundle"] = dict((("roles", roles) if k == "prefabs" else (k, v)) for k, v in result["bundle"].items() if k != "animations")
    return result, files, generated


HERO_DEFAULT_SHADER = SH.DEFAULT_SHADER   # 英雄模型材质缺省换成的游戏 shader（与加载器 HeroModelSpec.DefaultShader 同值）
HERO_ROLES = ("hand", "teammate", "body", "show", "show_home", "selecthome")     # 加载器 HeroModelSpec.Roles 同值
HERO_REQUIRED_ROLES = ("hand", "teammate")
HERO_FPP_OUTLINE = MAT.hand_outline()   # 技能手材质缺省的描边宽度（原版 101_fpp / 110_fpp；规则 data/material_rules.json，加载器编进 dll）


def _material_decl(entry, where, roles, shader, mats):
    """包的材质声明（outline_width / material_props / effect_textures / normalize，见 gfmod_sdk.materials）。
    shader：包的目标 shader（None = 武器 / 怪物用模板的主 shader，属性按模板 shader 的并集核对）；mats：{材质名: shader}。"""
    base = shader or MAT.TEMPLATE

    def targets_for(key):
        if key != "*" and key in mats:
            return [mats[key]]
        return [base] + (sorted(set(mats.values())) if key == "*" else [])
    try:
        return MAT.validate(entry, where, roles, targets_for)
    except MAT.DeclError as e:
        raise _ModelError(str(e))
HERO_ICON_KEYS = ("head", "head_big", "head_shop", "head_locked", "addition", "benediction")


def _gfassets(module, what):
    """仓库里的 modkit/assets/gfassets 的模块（离线读资源包，需要 UnityPy）；没有就构建失败并说明。"""
    import importlib
    import sys
    assets = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets"))
    if os.path.isdir(os.path.join(assets, "gfassets")) and assets not in sys.path:
        sys.path.insert(0, assets)
    try:
        return importlib.import_module("gfassets." + module)
    except ImportError as e:
        raise BuildError("%s需要仓库里的 modkit/assets/gfassets 与 UnityPy（pip install UnityPy）：%s" % (what, e))


def _default_hero_check(model_dir, doc, career):
    """离线核对英雄资源包（modkit/assets/gfassets/herocheck.py，需要 UnityPy）。返回错误清单。"""
    herocheck = _gfassets("herocheck", "英雄模型的离线核对")
    notes = []
    errs = herocheck.check_hero_model(model_dir, doc, career, notes=notes)
    for n in notes:
        _warn("英雄模型 %s: %s" % (os.path.basename(os.path.normpath(model_dir)), n))
    return errs


def _default_monster_check(bundle_path, prefab_name, keep_ragdoll):
    """离线核对怪物本体预制体（modkit/assets/gfassets/monstercheck.py，需要 UnityPy）。返回 (错误, 提示, controller 信息)。"""
    return _gfassets("monstercheck", "怪物模型的离线核对").check_monster_prefab(bundle_path, prefab_name, keep_ragdoll)


def _default_shader_check(bundle_path, name):
    """读 mod 包里注册的 shader，与游戏角色特效的接口比对（gfmod_sdk.shaders.match）。返回 (错误, 提示)。"""
    try:
        info, versions = SH.read_bundle_shader(bundle_path, name)
    except ImportError as e:
        raise BuildError("mod 自带 shader 的匹配检查需要仓库里的 modkit/assets/gfassets 与 UnityPy（pip install UnityPy）：%s" % e)
    if info is None:
        return ["包 %s 里没有名为 %r 的 shader（构建描述的 shader_sources 带上它的源文件，材质用这个名字）" % (os.path.basename(bundle_path), name)], []
    return SH.match(info, versions)


def _hero_shaders(doc, mdir, mrel, where, mod_id, bundles_in, shader_check):
    """model.json 的 shader 声明：注册的 mod shader（顶层或包条目的 shaders）、各包的 shader / materials 引用。
    返回 (client.json 的 shaders 表 {名字: {"game": {bundle, asset}} | {"mod": 包路径}}, 要复制的额外文件, 提示)。"""
    regs = {}                                               # 名字 -> (file 相对模型目录, 出处)
    decls = [("shaders", doc.get("shaders"))] + [("bundles[%d].shaders" % i, b.get("shaders")) for i, b in enumerate(doc["bundles"])]
    for label, lst in decls:
        if lst is None:
            continue
        if not isinstance(lst, list) or not all(isinstance(x, dict) and set(x) == {"name", "file"} for x in lst):
            raise _ModelError("%s 的 %s 必须是 [{name, file}]（注册 mod 自带的 shader）" % (where, label))
        for x in lst:
            bad = SH.check_mod_name(x["name"], mod_id)
            if bad:
                raise _ModelError("%s 的 %s：%s" % (where, label, bad))
            if x["name"] in regs:
                raise _ModelError("%s：shader %r 注册了两次" % (where, x["name"]))
            regs[x["name"]] = (_inside(mdir, x["file"], "%s 的 %s.file" % (where, label)), label)
    used = {HERO_DEFAULT_SHADER}
    for i, b in enumerate(doc["bundles"]):
        refs = ([("bundles[%d].shader" % i, b["shader"])] if b.get("shader") else []) + \
               [("bundles[%d].materials[%r]" % (i, k), v) for k, v in sorted((b.get("materials") or {}).items())]
        for label, name in refs:
            if SH.game_shader(name) is None and name not in regs:
                hint = SH.suggest(name, regs)
                raise _ModelError("%s 的 %s=%r 既不是游戏 shader（表：sdk/gfmod_sdk/data/game_shaders.json）也不是注册的 mod shader%s"
                                  % (where, label, name, "；是不是 %s" % " / ".join(map(repr, hint)) if hint else ""))
            used.add(name)
    optional = {os.path.normpath(b["file"]): bool(b.get("optional")) for b in doc["bundles"] if isinstance(b.get("file"), str)}
    table, files, notes = {}, [], []
    for name in sorted(used | set(regs)):
        if name not in regs:
            g = SH.game_shader(name)
            table[name] = {"game": {"bundle": g["bundle"], "asset": g["asset"]}}
            continue
        rel, label = regs[name]
        full = os.path.join(mdir, rel)
        if not os.path.isfile(full):
            if optional.get(os.path.normpath(rel)):
                continue                                    # 可选包不在：用到它的材质也不会出现
            raise _ModelError("%s 的 %s：shader %r 所在的包不存在: %s" % (where, label, name, rel))
        if name not in used:
            notes.append("%s：注册的 shader %r 没有材质引用（materials 里写 {材质名: %r}）" % (where, name, name))
        if shader_check is not None:
            errs, warns = shader_check(full, name)
            if errs:
                raise _ModelError("%s：mod shader %r（%s）与游戏角色 shader 的接口不匹配（%d 处）:\n  %s"
                                  % (where, name, rel, len(errs), "\n  ".join(errs)))
            notes += ["%s：shader %r %s" % (where, name, w) for w in warns]
        path = "%s/%s" % (mrel, rel.replace(os.sep, "/"))
        table[name] = {"mod": path}
        if path not in bundles_in:
            files.append(path)
    return table, files, notes


def _load_hero_model(src_dir, model_rel, career, hero_check, mod_id=None, shader_check=_default_shader_check):
    """英雄模型目录（model.json kind: hero）。返回 (client.json 里的 model 项, 要复制的文件（相对 mod 根）)。

    bundles 按顺序登记，后面的包覆盖前面的同名角色；optional 的包不存在时跳过（例如不入库的 Y Bot 身体包）。
    hero_check(model_dir, doc, career) 是资源包的离线核对（骨名、bindpose、clip 路径、层、tag、必需组件），有错就整个构建失败。
    shader_check(包路径, shader 名) 是注册的 mod shader 的匹配检查（None 表示不查），见 gfmod_sdk.shaders。
    """
    mrel = _inside(src_dir, model_rel, "model", "mod 目录")
    mdir = os.path.join(src_dir, mrel)
    mj = os.path.join(mdir, "model.json")
    if not os.path.isfile(mj):
        raise _ModelError("找不到 %s/model.json" % mrel)
    try:
        with open(mj, encoding="utf-8") as f:
            doc = json.load(f)
    except (ValueError, OSError) as e:
        raise _ModelError("无法读取 %s/model.json: %s" % (mrel, e))
    where = "%s/model.json" % mrel
    if not isinstance(doc, dict) or doc.get("kind") != "hero":
        raise _ModelError("%s 必须是 kind 为 \"hero\" 的 JSON 对象" % where)
    unknown = sorted(set(doc) - {"format", "kind", "bundles", "hand", "icons", "shaders"})
    if unknown:
        raise _ModelError("%s 里有不认识的键: %s" % (where, ", ".join(unknown)))
    if doc.get("format") != MODEL_FORMAT:
        raise _ModelError("%s 的 format 必须是 %d" % (where, MODEL_FORMAT))
    files = []
    bundles = []
    roles = set()
    if not isinstance(doc.get("bundles"), list) or not doc["bundles"]:
        raise _ModelError("%s 的 bundles 必须是非空列表" % where)
    for i, b in enumerate(doc["bundles"]):
        if not isinstance(b, dict) or set(b) - {"file", "optional", "prefabs", "shader", "materials", "shaders"} - set(MAT.DECL_KEYS) \
                or not isinstance(b.get("prefabs"), dict) or not b["prefabs"]:
            raise _ModelError("%s 的 bundles[%d] 必须是 {file, prefabs: {角色: 预制体名}, optional?, shader?, materials?, shaders?, %s}"
                              % (where, i, ", ".join(k + "?" for k in MAT.DECL_KEYS)))
        shader = b.get("shader")
        if shader is not None and (not isinstance(shader, str) or not shader):
            raise _ModelError("%s 的 bundles[%d].shader 必须是 shader 名（游戏的或注册的 mod shader；缺省 %s）" % (where, i, HERO_DEFAULT_SHADER))
        mats = b.get("materials")
        if mats is not None and (not isinstance(mats, dict) or not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in mats.items())):
            raise _ModelError("%s 的 bundles[%d].materials 必须是 {材质名: shader 名}" % (where, i))
        norm = _inside(mdir, b.get("file"), "%s 的 bundles[%d].file" % (where, i))
        optional = b.get("optional", False)
        if not isinstance(optional, bool):
            raise _ModelError("%s 的 bundles[%d].optional 必须是 true/false" % (where, i))
        for role, name in b["prefabs"].items():
            if role not in HERO_ROLES:
                raise _ModelError("%s 的 bundles[%d] 有不认识的角色 %r（可用：%s）" % (where, i, role, ", ".join(HERO_ROLES)))
            if not isinstance(name, str) or not name:
                raise _ModelError("%s 的 bundles[%d].prefabs[%r] 必须是预制体名" % (where, i, role))
        decl = _material_decl(b, "%s 的 bundles[%d]" % (where, i), set(b["prefabs"]), shader or HERO_DEFAULT_SHADER, mats or {})
        full = os.path.join(mdir, norm)
        if not os.path.isfile(full):
            if optional:
                continue
            raise _ModelError("%s 的资源包不存在: %s" % (where, norm))
        path = "%s/%s" % (mrel, norm)
        files.append(path)
        roles.update(b["prefabs"])
        entry = {"file": path, "prefabs": dict(sorted(b["prefabs"].items()))}
        if optional:
            entry["optional"] = True
        if shader is not None:
            entry["shader"] = shader
        if mats:
            entry["materials"] = dict(sorted(mats.items()))
        entry.update(decl)
        bundles.append(entry)
    missing = [r for r in HERO_REQUIRED_ROLES if r not in roles]
    if missing:
        raise _ModelError("%s 没有提供角色 %s 的预制体" % (where, ", ".join(missing)))
    hand = doc.get("hand") or {}
    if not isinstance(hand, dict) or set(hand) - {"states", "default", "form_idle"}:
        raise _ModelError("%s 的 hand 必须是 {states, default, form_idle}" % where)
    states = hand.get("states") or []
    if not isinstance(states, list) or not all(isinstance(x, str) and x for x in states) or len(set(states)) != len(states):
        raise _ModelError("%s 的 hand.states 必须是不重复的状态名列表" % where)
    for k in ("default", "form_idle"):
        if hand.get(k) is not None and hand[k] not in states:
            raise _ModelError("%s 的 hand.%s=%r 不在 hand.states 里" % (where, k, hand[k]))
    icons_out = {}
    icons = doc.get("icons") or {}
    if not isinstance(icons, dict) or set(icons) - set(HERO_ICON_KEYS) - {"talent"}:
        raise _ModelError("%s 的 icons 只能有 %s、talent" % (where, "、".join(HERO_ICON_KEYS)))
    for k in HERO_ICON_KEYS:
        if icons.get(k) is None:
            continue
        norm = _inside(mdir, icons[k], "%s 的 icons.%s" % (where, k))
        _check_png(os.path.join(mdir, norm), norm, "icons.%s" % k)
        icons_out[k] = "%s/%s" % (mrel, norm)
        files.append(icons_out[k])
    if icons.get("talent") is not None:
        if not isinstance(icons["talent"], list) or len(icons["talent"]) != 3:
            raise _ModelError("%s 的 icons.talent 必须是 3 张图（觉醒 1–3）" % where)
        icons_out["talent"] = []
        for j, t in enumerate(icons["talent"]):
            norm = _inside(mdir, t, "%s 的 icons.talent[%d]" % (where, j))
            _check_png(os.path.join(mdir, norm), norm, "icons.talent[%d]" % j)
            icons_out["talent"].append("%s/%s" % (mrel, norm))
            files.append(icons_out["talent"][-1])
    errs = list(hero_check(mdir, doc, career) or []) if hero_check is not None else []
    if errs:
        raise _ModelError("%s 的资源包核对没通过（%d 处）:\n  %s" % (where, len(errs), "\n  ".join(errs)))
    shader_table, extra, notes = _hero_shaders(doc, mdir, mrel, where, mod_id, set(files), shader_check)
    files += extra
    for n in notes:
        print("提示：" + n)
    result = {"bundles": bundles, "hand": {"states": list(states), "default": hand.get("default"), "form_idle": hand.get("form_idle")},
              "icons": icons_out, "shaders": shader_table}
    return result, files


def _collect_hero_models(src_dir, decls, hero_check, mod_id=None, shader_check=_default_shader_check):
    out = set()
    for d in decls:
        if d["kind"] != "hero":
            continue
        try:
            d["hero_model"], files = _load_hero_model(src_dir, d["model"], hero_career(d), hero_check, mod_id, shader_check)
        except _ModelError as e:
            raise DeclarationError(d["path"], d["lineno"], str(e))
        out.update(files)
    return out


def _hand_steps(show):
    """时间线里必须存在的 hand_anim 状态（"optional": True 的步骤不算：作者自己的手臂提供，没有时客户端跳过）。"""
    for steps in (show or {}).values():
        for st in steps:
            if st.get("do") == "hand_anim" and not st.get("optional"):
                yield st["state"]


def _check_hand_states(decls):
    """英雄用到的技能 / 形态里的 hand_anim 状态，必须在它的模型 hand.states 里（加载器只认这些状态名）；可选的（optional）不查。"""
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill"}
    modes = {d["sid"]: d for d in decls if d["kind"] == "mode"}
    for h in decls:
        if h["kind"] != "hero" or not h.get("hero_model"):
            continue
        states = set(h["hero_model"]["hand"]["states"])
        used = []                                    # (哪里, 状态)
        sids = set(h["slots"].values()) | set(h["career_skills"]) | {o["skill"] for o in h["extra_skills"]}
        sids |= {b["skill"] for b in h["keys"].values() if b["skill"] is not None}
        for mid in h["modes"]:
            m = modes.get(mid)
            if m is None:
                continue
            sids |= ({m["enter"]} if m["enter"] is not None else set()) | {b["skill"] for b in m["keys"].values()}
            used += [("mode %s" % mid, s) for s in _hand_steps(m["show"])]
        for sid in sorted(sids):
            d = skills.get(sid)
            if d is None:
                continue
            used += [("skill %d" % sid, s) for s in _hand_steps(d["show"])]
            for n in d["nodes"]:
                used += [("skill %d 节点 %s" % (sid, n["name"]), s) for s in _hand_steps(n["show"])]
        bad = sorted(set((w, s) for w, s in used if s not in states))
        if bad:
            raise DeclarationError(h["path"], h["lineno"], "hero %d 的技能手没有这些状态（model.json 的 hand.states：%s）: %s"
                                   % (h["sid"], ", ".join(sorted(states)), "；".join("%s 用了 %r" % x for x in bad)))


def _collect_models(src_dir, decls):
    """给每个声明了 model 的武器 / 怪物读好模型目录，写进 d["model_data"]；返回 (要复制的文件（相对 mod 根）, {产物路径: 生成的字节})。

    同一个模型目录被多个声明引用时各自转换一次（产物是同一批文件，内容相同）。
    """
    out = set()
    generated = {}
    for d in decls:
        if d["kind"] not in ("weapon", "monster") or not d.get("model"):
            continue
        try:
            d["model_data"], files, gen = _load_model(src_dir, d["model"], d["kind"])
        except _ModelError as e:
            raise DeclarationError(d["path"], d["lineno"], str(e))
        out.update(files)
        generated.update(gen)
    return sorted(out), generated


def _monster_model_notes(model):
    """换了本体预制体的怪物：附属预制体（死亡 / 斩杀 / 失衡）仍按 motion 的 modeldata 行取，资源包没提供时显示原版怪（调研 monster_custom_model.md 3.2 第 2 条）。
    从零的模型没有 motion 的行可沿用（附属预制体按角色给、必需的由 check_scratch 核对），不提示。"""
    if MM.is_scratch(model):
        return []
    prefabs = MM.prefab_map(model)
    main = MM.main_prefab(model)
    if main not in prefabs:
        return []
    lower = {k.lower() for k in prefabs}
    client = model.get("client") or {}
    out = []
    if client.get("die_type") != 0 and (main + "_ragdoll").lower() not in lower:
        out.append("死亡方式%s：死亡时实例化 motion 的 DeadModelFile（多为 %s_Ragdoll），资源包没映射就显示原版怪的碎尸 / 布娃娃；"
                   "自有骨架写 \"client\": {\"die_type\": 0}（死亡动作 + 溶解），或在 bundle.prefabs 里映射它"
                   % ("沿用 motion 的" if "die_type" not in client else " %d" % client["die_type"], main))
    if MM.keeps_ragdoll(model) and not {(main + s).lower() for s in ("_slay_ragdoll", "_unbalance_ragdoll")} <= lower:
        out.append("斩杀 / 失衡布娃娃沿用 motion 的（motion 的行里这两项非空时，会显示原版怪的布娃娃并在本体上找 Bip001 Head）；"
                   "不需要就写 \"client\": {\"ragdoll\": false}")
    return out


def _check_monster_models(src_dir, decls, monster_check):
    """换了本体预制体（bundle.prefabs[motion 号]，或从零模型的 body 角色）的怪物：离线核对预制体约定（gfassets.monstercheck），读出作者 controller 的
    Trigger 参数与状态所在的层，存进 d["model_anim"] 给 _check_monster_anims 用。必需项缺失构建失败；建议项只提示。monster_check 为 None 时不读包（不核对）。"""
    cache = {}
    for d in sorted((d for d in decls if d["kind"] == "monster" and d.get("model_data")), key=lambda d: d["sid"]):
        model = d["model_data"]
        prefabs = MM.prefab_map(model)
        if not prefabs:
            continue
        what = "monster %d 的模型 %s" % (d["sid"], d["model"])
        notes = _monster_model_notes(model)
        main = MM.main_prefab(model)
        if main not in prefabs:
            notes.append("bundle.prefabs 没有替换本体 %r（键是 motion 号，与 gfmod export monster 的 <编号>/<编号> 同一约定），没做怪物预制体约定核对" % main)
        elif monster_check is not None:
            key = (model["bundle"]["file"], prefabs[main], MM.keeps_ragdoll(model))
            if key not in cache:
                cache[key] = monster_check(os.path.join(src_dir, key[0]), key[1], key[2])
            errs, more, info = cache[key]
            if errs:
                raise DeclarationError(d["path"], d["lineno"], "%s：本体预制体 %s（%s）的核对没通过（%d 处，约定见 modkit/docs/monster_modeling.md）:\n  %s"
                                       % (what, prefabs[main], key[0], len(errs), "\n  ".join(errs)))
            notes += more
            d["model_anim"] = info
        for n in notes:
            _warn("%s:%s: %s：%s" % (d["path"], d["lineno"], what, n))


def _min_loader(meta, final_meta, client, sources, src_dir, cs_spec):
    """按功能表推算这个 mod 需要的最低加载器（client.json 的键 / 取值、mod.json 的键、逻辑层用到的 gfmod 接口、C# 插件引用的 GFMod.Api 版本与成员）；
    作者在 mod.json 写得更高用作者的，写低了报错并列出要求更高版本的功能。client.json 有没登记进功能表的字段时：
    GFMOD_STRICT_FEATURES=1（SDK 测试）报错，否则警告并按本 SDK 对应的加载器版本算。"""
    dlls = [os.path.join(src_dir, csharp.DIR, a) for a in cs_spec["assemblies"]] if cs_spec else []
    api_ver, members = features.api_refs(dlls)
    need, reasons, bad = features.required(final_meta, client, features.logic_names([full for full, _ in sources]), api_ver, members)
    if bad:
        msg = ("client.json 里有没登记进加载器功能表（gfmod_sdk/data/loader_features.json）的字段 / 取值——平台新增字段要递增 loader_version 并登记：\n"
               + "\n".join("  " + b for b in bad[:20]))
        if features.strict():
            raise BuildError(msg)
        _warn(msg + "\n（按本 SDK 对应的加载器 %s 计）" % features.loader_version())
    final = features.check_declared(meta, need, reasons)
    if features.version_key(final) > features.version_key(features.loader_version()):
        _warn("mod.json 的 min_loader %s 高于本 SDK 对应的加载器 %s：现有的加载器都不会加载这个 mod" % (final, features.loader_version()))
    return final


def build(src_dir, out_dir, compile_file=None, hero_check=_default_hero_check, shader_check=_default_shader_check, *,
          monster_check=_default_monster_check):
    """hero_check：英雄的资源包离线核对（缺省用 gfassets.herocheck；测试可换成桩，None 表示不核对）。
    shader_check：英雄模型注册的 mod shader 的匹配检查（缺省读包比对 gfmod_sdk.shaders 的接口；None 表示不查）。
    monster_check：怪物本体预制体的离线核对（缺省用 gfassets.monstercheck；测试可换成桩，None 表示不核对）。"""
    if compile_file is None:
        compile_file = _default_compile
    src_dir = str(src_dir)
    out_dir = str(out_dir)
    meta = load_mod_json(src_dir)
    mid = meta["id"]

    logic_dir = os.path.join(src_dir, "logic")
    sources = _collect_sources(logic_dir) if os.path.isdir(logic_dir) else []
    if not sources:
        raise BuildError("%s 不存在或其中没有 .py 文件" % logic_dir)

    decls = []
    for full, rel in sources:
        for d in read_declarations(full):
            d["path"] = full
            d["rel"] = rel
            decls.append(d)
    _validate(decls)

    modules = sorted(m for m in (_module_name(rel) for _, rel in sources) if m)
    assets, generated = _collect_models(src_dir, decls)
    assets = sorted(set(assets) | set(_collect_levels(src_dir, decls)) | set(_collect_skill_icons(src_dir, decls)) | set(effects.collect_icons(src_dir, decls)) | set(_collect_skill_bundles(src_dir, decls))
                    | set(_collect_skill_sounds(src_dir, decls))
                    | _collect_hero_models(src_dir, decls, hero_check, mid, shader_check))
    assets = sorted(set(assets) | set(modmeta.validate(meta, src_dir)))   # 预览图随构建带上
    ui_client, ui_assets = uimod.collect(src_dir, sources, decls, mid)     # @ui.screen 与 game: / mod: 资源引用
    assets = sorted(set(assets) | set(ui_assets))
    _check_hand_states(decls)
    _check_monster_models(src_dir, decls, monster_check)    # 要在 _collect_models 之后：读换了本体的怪物的资源包
    _check_monster_anims(decls)          # 要在上一步之后：声明了 model 的骨架怪物按 model 的 motion（或资源包 controller）取词表
    cs_spec = csharp.check(meta, src_dir)                  # C# 插件：mod.json 的 csharp 段、csharp/*.dll（程序集名、与平台同名的拒绝）
    csharp.check_custom_nodes(mid, cs_spec, decls)         # node.Custom 的名字都要登记在 csharp.nodes
    if cs_spec:
        assets = sorted(set(assets) | set("%s/%s" % (csharp.DIR, a) for a in cs_spec["assemblies"]))
        stale = csharp.stale_assemblies(src_dir, cs_spec["assemblies"])
        if stale:          # gfmod build 只复制现成的 dll：源码比 dll 新说明插件没重新编译，装进去的是旧产物
            _warn("C# 插件的程序集比插件工程源码旧（先 dotnet build 再 gfmod build）：\n" + "\n".join(
                "  csharp/%s 早于 %s" % (a, src) for a, src in stale))
        found = csharp.obfuscation_hits(os.path.join(src_dir, csharp.DIR), cs_spec["assemblies"])
        if found:          # 构建只警告（本地开发可以用）；gfmod pack 会拒绝（市场不收混淆的插件）
            _warn("C# 插件疑似混淆，gfmod pack 会拒绝打包：\n" + csharp.obfuscation_report(found))
    map_products = _build_maps(src_dir, decls)
    final_meta = dict(meta)
    if cs_spec:
        final_meta["csharp"] = {"assemblies": cs_spec["assemblies"], "nodes": cs_spec["nodes"], "min_loader": cs_spec["min_loader"]}
    final_meta["modules"] = modules
    client = {
        "patches": [
            {"sid": d["sid"], "name": d["name"], "desc": d["desc"],
             "skills": {str(k): d["skills"][k] for k in sorted(d["skills"])}, "effects": d["effects"]}
            for d in sorted((d for d in decls if d["kind"] == "patch_weapon"),
                            key=lambda d: (d["sid"], d["rel"], d["lineno"]))
        ],
        "weapons": [_weapon_client(d) for d in sorted((d for d in decls if d["kind"] == "weapon"), key=lambda d: d["sid"])],
        "monsters": [_monster_client(d) for d in sorted((d for d in decls if d["kind"] == "monster"), key=lambda d: d["sid"])],
        "acts": [
            {"id": d["sid"], "after": d["after"], "like": d["like"], "name": d["name"]}
            for d in decls if d["kind"] == "act"
        ],
        "levels": [
            {"id": d["sid"], "like": d["like"], "layer": d["layer"] if d["layer"] is not None else d["sid"] // 100000 % 10, "name": d["name"]}
            for d in sorted((d for d in decls if d["kind"] == "level"), key=lambda d: d["sid"])
        ],
    }
    for h in decls:
        if h["kind"] == "hero":
            h["grade_decls"] = [g for g in decls if g["kind"] == "grade" and g["hero"] == h["sid"]]
    heroes = [_hero_client(d) for d in sorted((d for d in decls if d["kind"] == "hero"), key=lambda d: d["sid"])]
    # 客户端那一半：节点图（种类、固定参数、蓄力区间、表现）、按键、冷却、图标。逻辑层回调（Hit 等）不进 client.json
    skills = [_skill_client(d) for d in sorted((d for d in decls if d["kind"] == "skill"), key=lambda d: d["sid"])]
    for row in skills:
        for n in row["nodes"]:
            if n["kind"] == "Custom":
                n["params"] = dict(n["params"], custom="%s:%s" % (mid, _custom_name(decls, row["sid"], n["index"])))   # 加载器按全名找插件注册的节点

    if skills:                             # 没有 @skill 的 mod 的 client.json 保持不变
        client["skills"] = skills
    # 没有 enter 的形态（只作缺省形态）不写 enter 键（不塞假 SID；加载器按"没有这个键"认）
    modes = [dict({"id": d["sid"], **({"enter": d["enter"]} if d["enter"] is not None else {}),
                   "exit_key": d["exit_key"], "keys": d["keys"], "forbid": d["forbid"], "show": d["show"]},
                  **({"crosshair": d["crosshair"]} if d.get("crosshair") else {}))        # 没写准星的形态 client.json 保持不变
             for d in sorted((d for d in decls if d["kind"] == "mode"), key=lambda d: d["sid"])]
    if modes:
        client["modes"] = modes
    resources = [{"id": d["sid"], "max": d["max"], "name": d["name"], "only_in_mode": d["only_in_mode"]}
                 for d in sorted((d for d in decls if d["kind"] == "resource"), key=lambda d: d["sid"])]
    if resources:
        client["resources"] = resources
    awakens = [_awaken_client(d) for d in sorted((d for d in decls if d["kind"] == "awaken"), key=lambda d: d["sid"])]
    if awakens:
        client["awakens"] = awakens
    states = effects.client_states(decls)
    if states:                             # @state：statedata 行与图标（没有状态的 mod 的 client.json 保持不变）
        client["states"] = states
    if heroes:                             # 没有英雄的 mod 的 client.json 保持不变
        client["heroes"] = heroes
    if ui_client:                          # 没有界面的 mod 的 client.json 保持不变
        client["ui"] = ui_client
    if map_products:                       # 没有地图的 mod 的 client.json 保持不变
        client["maps"] = [map_products[k]["client"] for k in sorted(map_products)]

    # 需要的最低加载器（功能表 data/loader_features.json）：按实际用到的功能推算，写进产物 mod.json 顶层的 min_loader 与结构版本 gfmod
    final_meta["min_loader"] = _min_loader(meta, final_meta, client, sources, src_dir, cs_spec)
    final_meta["gfmod"] = features.structure()
    if cs_spec:
        final_meta["csharp"]["min_loader"] = final_meta["min_loader"]     # 旧加载器（0.2.0）只认 csharp.min_loader：同值，让它们也拒绝
    for note in modmeta.lang_notes(final_meta, client):     # 文本缺常用语言：只提示，不报错
        print("提示：" + note)

    created_out = not os.path.isdir(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".gfmod-build-", dir=out_dir)
    ok = False
    try:
        stage = os.path.join(tmp, mid)
        for full, rel in sources:
            pyc = os.path.join(stage, "logic", rel[:-3] + ".pyc")
            os.makedirs(os.path.dirname(pyc), exist_ok=True)
            compile_file(full, pyc, "gfmods/%s/%s" % (mid, rel))
        for rel in assets:
            dst = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(src_dir, rel), dst)
        for prod in map_products.values():
            for rel, data in prod["files"].items():
                dst = os.path.join(stage, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as f:
                    f.write(data)
        for rel in sorted(generated):
            dst = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(generated[rel])
        for name, data in (("mod.json", final_meta), ("client.json", client)):
            with open(os.path.join(stage, name), "w", encoding="utf-8", newline="\n") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
        _swap_in(stage, os.path.join(out_dir, mid))
        ok = True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if not ok and created_out:
            try:
                os.rmdir(out_dir)
            except OSError:
                pass
    return final_meta
