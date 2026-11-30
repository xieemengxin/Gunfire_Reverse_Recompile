"""@passive / @state 的静态提取、构建期校验与 client.json 的 states 项（ast，不执行作者代码）。

与运行时同值（测试核对）：事件名 = gfmod._events.EVENTS 的键；属性名 = gfmod._effect.KNOWN_ATTRS；号段 = _passive / _state 的 SID_MIN / SID_MAX。
被动只在逻辑层运行：类体里的 @on / @every 回调是任意 Python，这里只核对事件名、周期秒数、attrs 字面量（以及 A.add / A.pct / A.mul / A.dealt / A.taken 写法）。
状态要进客户端（statedata 行 / 图标）：name / desc / icon / kind / show / max_stacks / effect / weight 必须是字面量。见 modkit/docs/passive_and_state.md。
"""
import ast
import os

PASSIVE_PARAMS = ("sid", "name", "desc", "icon", "max_level", "active_while_dead")          # 与运行时 gfmod.passive 的参数次序相同
STATE_PARAMS = ("sid", "name", "desc", "icon", "kind", "duration", "stack", "max_stacks", "show", "die_remove", "dying_remove", "save",
                "tags", "effect", "weight", "broadcast", "attrs_per_stack")                  # 与运行时 gfmod.state 的参数次序相同
PASSIVE_SID_RANGE = (18500, 19999)      # 被动号段（与 @awaken / @grade 共用；perform 号在网络里 2 字节）
STATE_SID_RANGE = (50000, 65535)        # 状态号在网络里 2 字节（dn_cl_state_net.py:21）；游戏用到 45225
# 平台给 skeleton 怪物生成的阶段 / 体型被动（运行时 gfmod._ai.GEN_SID_MIN / MAX，按怪物 sid 依次取空号）：不能声明；
# 原版 g_PerformPath 与 p<号>.py 在 34217–38010 整段没有技能号
GENERATED_PASSIVE_SID_RANGE = (35000, 37999)
KINDS = ("buff", "debuff", "special")
STACKS = ("refresh", "extend", "replace", "keep", "independent")
MAX_LEVELS = 5
MAX_STACKS = 999
EVENT_NAMES = ("assist_kill", "before_die", "cast", "cast_end", "cost_bullet", "crit", "deal_damage", "dealt_damage", "die", "dying",
               "enter_level", "enter_scene", "fire", "heal_received", "hp_change", "kill", "level_cleared", "pickup", "relife", "reload",
               "reload_end", "room_cleared", "shield_broken", "skill_hit", "state_added", "switch_weapon", "take_damage", "took_damage",
               "weapon_hit")
HERO_ATTRS = ("HPMax", "RHP", "ArmorMax", "ShieldMax", "RShield", "ShieldRecoverTime", "EnergyMax", "REnergy", "MoveSpeed", "Toughness", "AdsorbDis",
              "SaveTime", "MaxDeviceEnergy", "RDeviceEnergy", "DebuffFactor", "FireAbnormalFactor", "ThunderAbnormalFactor", "CorrisionAbnormalFactor",
              "ChargeSpeed", "JumpHeight", "BurstCount", "ChargeLevelMul", "BurstIntervalProb")
MONSTER_ATTRS = ("HPMax", "RHP", "ArmorMax", "ShieldMax", "RShield", "ShieldRecoverTime", "CrazyEff", "Att", "MoveSpeed", "AttSpeed", "Toughness", "TurnSpeed",
                 "StruckIgnoreFrame", "AccuracyProb", "DefThump", "ThumpFrame", "DefKnockBack", "KnockBackFrame", "HardEff", "TurnThresholdAngle",
                 "TurnInterval", "DodgeProb", "IntervalTime", "EnergyMax", "REnergy", "SpecialMHPWeight")
DAMAGE_ATTRS = ("damage_dealt", "damage_taken")
KNOWN_ATTRS = tuple(sorted(set(HERO_ATTRS) | set(MONSTER_ATTRS) | set(DAMAGE_ATTRS)))
HOOKS = {"passive": ("on_gain", "on_lose"), "state": ("on_enter", "on_leave", "on_stack")}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
KINDS_HERE = ("passive", "state")


def _err(path, lineno, msg):
    from .extract import DeclarationError
    return DeclarationError(path, lineno, msg)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _deco(node):
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Name):
            return f.id, node
        if isinstance(f, ast.Attribute):
            return f.attr, node
    return None, None


# ---- attrs 字面量 ----
def _attr_item(node, path, lineno):
    """attrs 的一项：字典字面量，或 A.add(名, 值) / A.pct / A.mul / A.dealt / A.taken。"""
    from .extract import _literal
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "A":
        fn = node.func.attr
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            raise _err(path, lineno, "A.%s(...) 只能写位置参数" % fn)
        args = [_literal(a, path, lineno, "A.%s 的参数" % fn) for a in node.args]
        if fn in ("add", "pct", "mul") and len(args) == 2:
            name, v = args
            if fn == "mul":
                v = (v - 1.0) * 100.0 if _num(v) else [(x - 1.0) * 100.0 for x in v] if isinstance(v, (list, tuple)) and all(_num(x) for x in v) else v
                return {"attr": name, "pct": v}
            return {"attr": name, fn: v}
        if fn in ("dealt", "taken") and len(args) == 1:
            return {"attr": "damage_dealt" if fn == "dealt" else "damage_taken", "pct": args[0]}
        raise _err(path, lineno, "A.%s 的写法：A.add(属性, 值) / A.pct(属性, 百分比) / A.mul(属性, 倍数) / A.dealt(百分比) / A.taken(百分比)" % fn)
    return _literal(node, path, lineno, "attrs 的一项")


def _series(v, n, what, path, lineno):
    if v is None:
        return [0.0] * n
    if _num(v):
        return [float(v)] * n
    if isinstance(v, (list, tuple)) and len(v) == n and all(_num(x) for x in v):
        return [float(x) for x in v]
    raise _err(path, lineno, "%s 必须是一个数或 %d 个数（每级一个），实际为 %r" % (what, n, v))


def check_attrs(items, levels, path, lineno, where):
    out = []
    for i, a in enumerate(items):
        w = "%s 的 attrs[%d]" % (where, i)
        if not isinstance(a, dict) or not isinstance(a.get("attr"), str) or set(a) - {"attr", "add", "pct"} or ("add" not in a and "pct" not in a):
            raise _err(path, lineno, '%s 必须是 {"attr": 属性名, "add": 加值 和 / 或 "pct": 百分比}（或 A.add / A.pct / A.mul / A.dealt / A.taken）' % w)
        if a["attr"] not in KNOWN_ATTRS:
            raise _err(path, lineno, "%s 的属性 %r 不认识（英雄：%s；怪物另有：%s；伤害：%s）" % (
                w, a["attr"], " / ".join(HERO_ATTRS), " / ".join(sorted(set(MONSTER_ATTRS) - set(HERO_ATTRS))), " / ".join(DAMAGE_ATTRS)))
        if a["attr"] in DAMAGE_ATTRS and a.get("add"):
            raise _err(path, lineno, "%s：%s 只能写 pct（伤害的百分比）" % (w, a["attr"]))
        pct = _series(a.get("pct"), levels, w + " 的 pct", path, lineno)
        if any(p <= -100 for p in pct):
            raise _err(path, lineno, "%s 的 pct 必须大于 -100" % w)
        out.append({"attr": a["attr"], "add": _series(a.get("add"), levels, w + " 的 add", path, lineno), "pct": pct})
    return out


def _body(cls, path, kind, levels):
    """类体：attrs、@on / @every 的事件与秒数、钩子必须是 classmethod、不能写 m_*。返回 (attrs, events, timers)。"""
    from .extract import _literal
    where = "%s %s" % (kind, cls.name)
    attrs, events, timers = [], [], []
    for item in cls.body:
        if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
            name = item.targets[0].id
            if name == "attrs":
                if not isinstance(item.value, (ast.List, ast.Tuple)):
                    raise _err(path, item.lineno, "%s 的 attrs 必须是列表字面量" % where)
                attrs = check_attrs([_attr_item(e, path, item.lineno) for e in item.value.elts], levels, path, item.lineno, where)
            elif name.startswith("m_"):
                raise _err(path, item.lineno, "%s 不能在类体里设置 %s（模块由平台生成；效果用 attrs / @on / @every）" % (where, name))
        elif isinstance(item, ast.FunctionDef):
            decos = [_deco(d) for d in item.decorator_list]
            names = [d.id if isinstance(d, ast.Name) else d.attr if isinstance(d, ast.Attribute) else _deco(d)[0] for d in item.decorator_list]
            for dname, call in decos:
                if dname == "on":
                    if call.args:
                        ev = _literal(call.args[0], path, item.lineno, "@on 的事件")
                        if ev not in EVENT_NAMES:
                            raise _err(path, item.lineno, "%s 的 @on %s：事件 %r 不认识（可用：%s；其它游戏消息写 @on(msg=\"MSG_WAR_...\")）"
                                       % (where, item.name, ev, " / ".join(EVENT_NAMES)))
                        events.append(ev)
                    else:
                        msg = None
                        for kw in call.keywords:
                            if kw.arg == "msg":
                                msg = _literal(kw.value, path, item.lineno, "@on 的 msg")
                        if not isinstance(msg, str) or not msg.startswith("MSG_"):
                            raise _err(path, item.lineno, "%s 的 @on %s：要么写事件名，要么写 msg=\"MSG_...\"" % (where, item.name))
                        events.append(msg)
                    for kw in call.keywords:
                        if kw.arg == "cooldown":
                            v = _literal(kw.value, path, item.lineno, "cooldown")
                            if not _num(v) or not 0 <= v <= 3600:
                                raise _err(path, item.lineno, "%s 的 @on %s：cooldown 必须是 [0, 3600] 秒" % (where, item.name))
                        elif kw.arg == "cooldown_group":
                            v = _literal(kw.value, path, item.lineno, "cooldown_group")
                            if not isinstance(v, str) or not v:
                                raise _err(path, item.lineno, "%s 的 @on %s：cooldown_group 必须是非空字符串（同组的处理器共用内置冷却）" % (where, item.name))
                        elif kw.arg == "chance":
                            v = _literal(kw.value, path, item.lineno, "chance")
                            if not _num(v) or not 0 < v <= 1:
                                raise _err(path, item.lineno, "%s 的 @on %s：chance 必须在 (0, 1] 内" % (where, item.name))
                elif dname == "every":
                    if not call.args:
                        raise _err(path, item.lineno, "%s 的 @every %s 要写秒数" % (where, item.name))
                    v = _literal(call.args[0], path, item.lineno, "@every 的秒数")
                    if not _num(v) or not 0.04 <= v <= 3600:
                        raise _err(path, item.lineno, "%s 的 @every %s：秒数必须在 [0.04, 3600] 内" % (where, item.name))
                    timers.append(float(v))
            if item.name in HOOKS[kind] and "classmethod" not in names:
                raise _err(path, item.lineno, "%s 的 %s 必须是 @classmethod" % (where, item.name))
    return attrs, events, timers


def _text_map_opt(v, path, lineno, what):
    from .extract import _text_map
    return {} if v is None else _text_map(v, path, lineno, what)


def read_passive(call, cls, path, lineno):
    from .extract import _parse_args, _text_map
    args = _parse_args("passive", PASSIVE_PARAMS, ("sid",), call, path, lineno)
    mx = args.get("max_level", 1)
    if not _is_int(mx) or not 1 <= mx <= MAX_LEVELS:
        raise _err(path, lineno, "passive 的 max_level 必须是 [1, %d] 内的整数" % MAX_LEVELS)
    if not isinstance(args.get("active_while_dead", False), bool):
        raise _err(path, lineno, "passive 的 active_while_dead 必须是 True / False")
    icon = args.get("icon")
    if icon is not None and (not isinstance(icon, str) or not icon.lower().endswith(".png")):
        raise _err(path, lineno, "passive 的 icon 必须是 mod 目录里的 PNG 路径（相对 mod 根目录）")
    attrs, events, timers = _body(cls, path, "passive", mx)
    return {"kind": "passive", "sid": args["sid"], "base": None, "name": _text_map_opt(args.get("name"), path, lineno, "name"),
            "desc": _text_map_opt(args.get("desc"), path, lineno, "desc"), "icon": icon, "max_level": mx,
            "active_while_dead": args.get("active_while_dead", False), "attrs": attrs, "events": events, "timers": timers,
            "class_name": cls.name, "lineno": lineno}


def read_state(call, cls, path, lineno):
    from .extract import _parse_args, _text_map
    args = _parse_args("state", STATE_PARAMS, ("sid", "name"), call, path, lineno)
    kind = args.get("kind", "buff")
    if kind not in KINDS:
        raise _err(path, lineno, "state 的 kind 必须是 %s 之一" % " / ".join(KINDS))
    stack = args.get("stack", "refresh")
    if stack not in STACKS:
        raise _err(path, lineno, "state 的 stack 必须是 %s 之一" % " / ".join(STACKS))
    dur = args.get("duration")
    if dur is not None and (not _num(dur) or not 0 <= dur <= 3600):
        raise _err(path, lineno, "state 的 duration 必须是 [0, 3600] 秒或 None（永久）")
    mx = args.get("max_stacks", 1)
    if not _is_int(mx) or not 1 <= mx <= MAX_STACKS:
        raise _err(path, lineno, "state 的 max_stacks 必须是 [1, %d] 内的整数" % MAX_STACKS)
    for k in ("show", "die_remove", "dying_remove", "save", "broadcast", "attrs_per_stack"):
        if not isinstance(args.get(k, True), bool):
            raise _err(path, lineno, "state 的 %s 必须是 True / False" % k)
    if args.get("save") and dur:
        raise _err(path, lineno, "state 的 save=True 只对永久状态有效（游戏只存 STATE_TIME_FOREVER 的状态），不能同时写 duration")
    tags = args.get("tags") or []
    if not isinstance(tags, (list, tuple)) or any(not isinstance(t, str) or not t for t in tags):
        raise _err(path, lineno, "state 的 tags 必须是字符串列表")
    icon = args.get("icon")
    if icon is not None and (not isinstance(icon, str) or not icon.lower().endswith(".png")):
        raise _err(path, lineno, "state 的 icon 必须是 mod 目录里的 PNG 路径（相对 mod 根目录）")
    effect = args.get("effect")
    if effect is not None and (not isinstance(effect, str) or not effect.startswith("Res/")):
        raise _err(path, lineno, "state 的 effect 必须是游戏里现成的特效预制体路径（Res/ 开头），或不写")
    weight = args.get("weight", 0)
    if not _is_int(weight) or not 0 <= weight <= 1000:
        raise _err(path, lineno, "state 的 weight（界面排序）必须是 [0, 1000] 内的整数")
    attrs, events, timers = _body(cls, path, "state", 1)
    return {"kind": "state", "sid": args["sid"], "base": None, "name": _text_map(args["name"], path, lineno, "name"),
            "desc": _text_map_opt(args.get("desc"), path, lineno, "desc"), "icon": icon, "state_kind": kind, "duration": dur, "stack": stack,
            "max_stacks": mx, "show": args.get("show", True), "tags": list(tags), "effect": effect, "weight": weight,
            "attrs": attrs, "events": events, "timers": timers, "class_name": cls.name, "lineno": lineno}


def read(name, call, cls, path, lineno):
    """extract.read_declarations 的分派：是 passive / state 时返回声明，否则 None。"""
    if name == "passive":
        return read_passive(call, cls, path, lineno)
    if name == "state":
        return read_state(call, cls, path, lineno)
    return None


def hero_passives(value, path, lineno):
    """@hero(passives=[...]) 的规范化。"""
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or any(not _is_int(x) for x in value):
        raise _err(path, lineno, "hero 的 passives 必须是 @passive 的号列表")
    return list(value)


# ---- 构建期 ----
def validate(decls, seen_perform):
    """号段、占用（游戏已占用的技能号 / 状态号清单）、重号、英雄引用的被动必须是本 mod 的 @passive。
    seen_perform：build._validate 的 perform 号命名空间（@skill / @awaken / @grade 共用），被动也登记进去。"""
    from . import game_ids
    states = {}
    for d in decls:
        if d["kind"] not in KINDS_HERE:
            continue
        where = "%s:%s" % (d["path"], d["lineno"])
        lo, hi = PASSIVE_SID_RANGE if d["kind"] == "passive" else STATE_SID_RANGE
        if not _is_int(d["sid"]) or not lo <= d["sid"] <= hi:
            raise _err(d["path"], d["lineno"], "%s 的 sid %r 超出区间 [%d, %d]" % (d["kind"], d["sid"], lo, hi))
        if d["kind"] == "passive":
            occupied = game_ids.skill_sids()
            if occupied is not None and d["sid"] in occupied:
                raise _err(d["path"], d["lineno"], "被动号 %d 已被游戏占用（游戏的 g_PerformPath / 技能模块里有它），请换一个空号" % d["sid"])
            if d["sid"] in seen_perform:
                raise _err(d["path"], d["lineno"], "被动号 %d 与另一处的技能 / 觉醒 / 被动重号（%s）" % (d["sid"], seen_perform[d["sid"]]))
            seen_perform[d["sid"]] = where
        else:
            occupied = game_ids.state_sids()
            if occupied is not None and d["sid"] in occupied:
                raise _err(d["path"], d["lineno"], "状态号 %d 已被游戏占用" % d["sid"])
            if d["sid"] in states:
                raise _err(d["path"], d["lineno"], "状态号 %d 重复，另一处在 %s" % (d["sid"], states[d["sid"]]))
            states[d["sid"]] = where
    passives = {d["sid"] for d in decls if d["kind"] == "passive"}
    for d in decls:
        if d["kind"] == "hero":
            for sid in d.get("passives") or []:
                if sid not in passives:
                    raise _err(d["path"], d["lineno"], "hero %d 的 passives 里的 %r 不是本 mod 的 @passive" % (d["sid"], sid))


def _inside(src_dir, rel, path, lineno, what):
    if not isinstance(rel, str) or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
        raise _err(path, lineno, "%s 必须是 mod 目录里的相对路径: %r" % (what, rel))
    norm = os.path.normpath(rel).replace("\\", "/")
    full = os.path.join(src_dir, norm)
    if not os.path.isfile(full):
        raise _err(path, lineno, "%s 不存在: %s" % (what, rel))
    with open(full, "rb") as f:
        if f.read(8) != PNG_MAGIC:
            raise _err(path, lineno, "%s 不是 PNG: %s" % (what, rel))
    return norm


def collect_icons(src_dir, decls):
    """@state / @passive 的图标（PNG）原样带进产物；返回相对路径列表。"""
    out = set()
    for d in decls:
        if d["kind"] in KINDS_HERE and d.get("icon"):
            d["icon"] = _inside(src_dir, d["icon"], d["path"], d["lineno"], "%s %d 的图标" % (d["kind"], d["sid"]))
            out.add(d["icon"])
    return sorted(out)


def client_states(decls):
    """client.json 的 states：加载器据此补 statedata 行与图标（StateModel.cs 读同样的键）。"""
    return [{"sid": d["sid"], "name": d["name"], "desc": d["desc"], "icon": d["icon"], "kind": d["state_kind"], "show": d["show"],
             "max_stacks": d["max_stacks"], "effect": d["effect"], "weight": d["weight"]}
            for d in sorted((d for d in decls if d["kind"] == "state"), key=lambda d: d["sid"])]
