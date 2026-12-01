"""静态提取 mod 源码里的声明（ast，不执行作者代码）。"""
import ast
import re

from . import effects
from . import ui
from . import skillspec as S


class DeclarationError(Exception):
    def __init__(self, path, lineno, message):
        self.path = str(path)
        self.lineno = lineno
        self.message = message
        Exception.__init__(self, "%s:%s: %s" % (self.path, lineno, message))


_WEAPON_PARAMS = ("sid", "base", "name", "desc", "effects", "model", "inscribable", "start_inscriptions", "tags",
                  "template", "fire", "stats", "ammo", "drop", "fundamental")      # 与运行时 gfmod.weapon 的参数次序相同
WEAPON_BASE_REMOVED = ("weapon 的 base=（复制一把原版武器换号的写法）已删除：新武器从零写——@weapon(sid, template=<原版武器，只当外形 / 动作 / 准星 / 开镜的模板>, "
                       "name=…, fire={槽: {\"skill\": @skill(kind=\"shoot\" …), \"trigger\": …}}, stats={\"Att\": …, \"AttSpeed\": …})，"
                       "初始武器位再写 fundamental=True，见 modkit/docs/weapon_fire.md")
ATTACK_REMOVED = ("@attack（以原版技能为底、换号克隆的派生技能）已删除：技能用 @skill 从零写——英雄技能 kind=\"active\"（缺省）、"
                  "武器开火技能 kind=\"shoot\" / \"charge\" / \"continuous\"、怪物技能 host=\"monster\"，"
                  "见 modkit/docs/skill_from_scratch.md 与 modkit/docs/weapon_fire.md")
_PATCH_PARAMS = ("sid", "name", "desc", "skills", "effects")
_MONSTER_PARAMS = ("sid", "base", "name", "model", "skeleton", "attrs", "elite", "scale", "exp", "passives", "tier", "flaw")   # 与运行时 gfmod.monster 的参数次序相同
_AI_USE_PARAMS = ("sid", "weight", "dist", "repeat", "when")              # gfmod.ai.use
_AI_PHASE_PARAMS = ("hp_below", "add", "cooldown_scale", "on_enter")     # gfmod.ai.phase
_HERO_PARAMS = ("sid", "base", "name", "desc", "start_weapon", "extra_skills", "modes", "keys",
                "career", "shape", "model", "slots", "attrs", "defend", "career_skills", "trees", "passives", "default_mode")   # 与运行时 gfmod.hero 的参数次序相同（base 只用来报错）
HERO_BASE_REMOVED = ("hero 的 base=（以原版英雄为底的克隆写法）已删除：新英雄从零写——不写 base，"
                     '自己的 slots={"Career": @skill, "Throw": @skill}、model=（英雄模型目录）与 attrs=，见 modkit/docs/hero_from_scratch.md')
_AWAKEN_PARAMS = ("sid", "hero", "name", "desc", "icon", "max_level", "weight", "tree", "desc_max")   # 与运行时 gfmod.awaken 的参数次序相同
_GRADE_PARAMS = ("sid", "hero", "level", "name", "desc")                                 # 与运行时 gfmod.grade 的参数次序相同
_MODE_PARAMS = ("id", "enter", "keys", "exit_key", "forbid", "show", "crosshair")   # 与运行时 gfmod.mode 的参数次序相同
_LEVEL_PARAMS = ("id", "map", "rooms", "layer", "slot", "weight", "exclusive", "like", "info", "topology", "name", "insert_before")
_GAME_MAP_PARAMS = ("id", "dir")
_SKILL_PARAMS = ("sid", "key", "name", "cooldown", "desc", "icon", "hold", "charge_time", "charges", "interval", "cost", "aim", "blocking", "cancel_by",
                 "hold_move_scale", "kind", "category", "host", "range", "interruptible", "backswing", "repeat_from", "bounds_check", "gauges",
                 "timeout", "hold_exclusive")
_RESOURCE_PARAMS = ("id", "max", "gain", "only_in_mode", "decay", "decay_delay", "reset_on_death", "name")   # 与运行时 gfmod.resource 的参数次序相同   # 与运行时 gfmod.skill 的参数次序相同
_EXTRA_KEY_RESERVED = S.KEY_RESERVED      # 规格在 skillspec（platform_spec.json 的 keys 节）
_EXTRA_KEY_RE = re.compile(S.KEY_RE)


def _deco_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


_CONSTS = {}       # 当前文件模块顶层的常量（NAME = 字面量 / 常量表达式），声明里可以引用：T["dash_speed"]、SPEED * 2


class _NotConst(Exception):
    pass


def _const(node):
    """受限的常量求值：字面量、模块顶层常量名、对常量的下标、+ - * / 与取负。"""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _CONSTS:
            return _CONSTS[node.id]
        raise _NotConst()
    if isinstance(node, (ast.List, ast.Tuple)):
        items = [_const(e) for e in node.elts]
        return items if isinstance(node, ast.List) else tuple(items)
    if isinstance(node, ast.Dict):
        if any(k is None for k in node.keys):
            raise _NotConst()
        return {_const(k): _const(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Subscript):
        index = node.slice.value if hasattr(ast, "Index") and isinstance(node.slice, ast.Index) else node.slice
        try:
            return _const(node.value)[_const(index)]
        except (KeyError, IndexError, TypeError):
            raise _NotConst()
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _const(node.operand)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise _NotConst()
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _const(node.left), _const(node.right)
        if isinstance(node.op, ast.Add) and isinstance(a, list) and isinstance(b, list):
            return a + b  # 作者可把声音步骤表接到动作时间线；与逻辑层的普通 Python 列表相加一致
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in (a, b)):
            raise _NotConst()
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if b == 0:
            raise _NotConst()
        return a / b
    raise _NotConst()


def _literal(node, path, lineno, what):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        pass
    try:
        return _const(node)
    except (_NotConst, RecursionError):
        raise DeclarationError(path, lineno, "参数 %s 必须是字面量（或文件顶层定义的常量 / 常量表达式）" % what)


def _text_map(value, path, lineno, what):
    if isinstance(value, str):
        return {"default": value}
    if not isinstance(value, dict):
        raise DeclarationError(path, lineno, "%s 必须是 str 或 {语言: 文本} 字典" % what)
    for k, v in value.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise DeclarationError(path, lineno, "%s 的键和值都必须是 str" % what)
    return dict(value)


def _parse_args(kind, params, required, call, path, lineno):
    args = {}
    if kind == "weapon" and any(k.arg == "look" for k in call.keywords):
        raise DeclarationError(path, lineno, "weapon 的 look 参数已改为 model=（模型目录），"
                                             "用 gfmod export weapon <外形号> -o <目录> 导出后声明 model=\"<目录>\"")
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        raise DeclarationError(path, lineno, "%s 参数不能使用 * / ** 展开" % kind)
    if len(call.args) > len(params):
        raise DeclarationError(path, lineno, "%s 位置参数过多" % kind)
    for pname, node in zip(params, call.args):
        args[pname] = _literal(node, path, lineno, pname)
    for kw in call.keywords:
        if kw.arg not in params:
            raise DeclarationError(path, lineno, "%s 没有参数 %s" % (kind, kw.arg))
        if kw.arg in args:
            raise DeclarationError(path, lineno, "%s 参数 %s 重复" % (kind, kw.arg))
        args[kw.arg] = _literal(kw.value, path, lineno, kw.arg)
    for req in required:
        if req not in args:
            raise DeclarationError(path, lineno, "%s 缺少参数 %s" % (kind, req))
    return args


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _skills(value, path, lineno):
    if not isinstance(value, dict):
        raise DeclarationError(path, lineno, "skills 必须是 {槽号: {...}} 字典")
    out = {}
    for slot, entry in value.items():
        if not _is_int(slot) or slot < 0:
            raise DeclarationError(path, lineno, "skills 的槽号必须是 >= 0 的整数，实际为 %r" % (slot,))
        if not isinstance(entry, dict):
            raise DeclarationError(path, lineno, "skills 槽 %d 的值必须是字典" % slot)
        for k in entry:
            if k not in ("skill", "trigger"):
                raise DeclarationError(path, lineno, "skills 槽 %d 有未知的键 %r" % (slot, k))
        if "skill" not in entry:
            raise DeclarationError(path, lineno, "skills 槽 %d 缺少键 skill" % slot)
        if not _is_int(entry["skill"]):
            raise DeclarationError(path, lineno, "skills 槽 %d 的 skill 必须是整数" % slot)
        trigger = entry.get("trigger")
        if "trigger" in entry:
            _spec_call(path, lineno, S.check_trigger, "skills 槽 %d" % slot, trigger)      # 白名单：客户端 createAttInfo 认得的值（与 kind 的配合在 build 时查）
        out[slot] = {"skill": entry["skill"], "trigger": trigger}
    return out


def _inscribe_fields(args, path, lineno):
    # 基础武器带铭刻的三个参数；规则与运行时 _inscribe.check_meta 相同
    insc = args.get("inscribable")
    if insc is not None and not isinstance(insc, bool):
        raise DeclarationError(path, lineno, "weapon 的 inscribable 必须是 True 或 False")
    start = args.get("start_inscriptions")
    if start is not None and (not _is_int(start) or not 0 <= start <= 6):
        raise DeclarationError(path, lineno, "weapon 的 start_inscriptions 必须是 0–6 的整数")
    if start is not None and not insc:
        raise DeclarationError(path, lineno, "weapon 的 start_inscriptions 只在 inscribable=True 时有意义")
    tags = args.get("tags")
    if tags is not None and (not isinstance(tags, (list, tuple)) or not tags or any(not _is_int(t) or t <= 0 for t in tags)):
        raise DeclarationError(path, lineno, "weapon 的 tags 必须是正整数的非空列表")
    return {"inscribable": bool(insc), "start_inscriptions": start, "tags": None if tags is None else list(tags)}


def _template_fields(args, path, lineno):
    """@weapon(template=...)：从零的武器数据（模板只给外形 / 动作）。fire 里技能 kind 与 trigger 的配合在 build 时查（要看到全部 @skill）。"""
    where = "weapon %s" % args.get("sid")
    fund = args.get("fundamental")
    if fund is not None and not isinstance(fund, bool):
        raise DeclarationError(path, lineno, "weapon 的 fundamental 必须是 True 或 False（做成基础武器：初始武器位，类型 / 组件照原版 1202）")
    if args.get("inscribable") and not fund:
        raise DeclarationError(path, lineno, "weapon 的 inscribable 只用于基础武器（初始武器位）：要写 fundamental=True")
    for req in ("fire", "stats"):
        if req not in args:
            raise DeclarationError(path, lineno, "template 武器必须写 %s=" % req)
    template = _spec_call(path, lineno, S.check_template, where, args["template"])
    stats = _spec_call(path, lineno, S.check_stats, where, args["stats"])
    fire = _spec_call(path, lineno, S.check_fire, where, args["fire"], lambda sid: None)
    ammo = _spec_call(path, lineno, S.check_ammo, where, args["ammo"]) if args.get("ammo") is not None else None
    return {"template": template, "fire": fire, "stats": stats, "ammo": ammo, "fundamental": bool(fund)}


def _weapon(call, cls, path, lineno):
    args = _parse_args("weapon", _WEAPON_PARAMS, ("sid", "name"), call, path, lineno)
    if args.get("base") is not None:
        raise DeclarationError(path, lineno, WEAPON_BASE_REMOVED)
    if "template" not in args:
        raise DeclarationError(path, lineno, "weapon 缺少参数 template（原版武器只当外形 / 动作模板，武器本身从零生成；见 modkit/docs/weapon_fire.md）")
    tpl = _template_fields(args, path, lineno)
    drop = args.get("drop")
    if drop is not None and not isinstance(drop, bool):
        raise DeclarationError(path, lineno, "weapon 的 drop 必须是 True 或 False（进不进掉落池；缺省不进）")
    desc = args.get("desc")
    out = dict({
        "kind": "weapon",
        "drop": bool(drop),
        "sid": args["sid"],
        "base": None,
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
        "effects": _effects(args.get("effects"), path, lineno),
        "model": _model(args.get("model"), path, lineno, "weapon"),
        "class_name": cls.name,
        "lineno": lineno,
    }, **_inscribe_fields(args, path, lineno))
    out.update(tpl)
    return out


def _patch_weapon(call, cls, path, lineno):
    # 修改一把原版武器；name / desc 缺省为 None（不改），与 weapon 缺省成 {} 不同
    args = _parse_args("patch_weapon", _PATCH_PARAMS, ("sid",), call, path, lineno)
    name = args.get("name")
    desc = args.get("desc")
    return {
        "kind": "patch_weapon",
        "sid": args["sid"],
        "name": None if name is None else _text_map(name, path, lineno, "name"),
        "desc": None if desc is None else _text_map(desc, path, lineno, "desc"),
        "skills": _skills(args["skills"], path, lineno) if "skills" in args else {},
        "effects": _effects(args.get("effects"), path, lineno),
        "class_name": cls.name,
        "lineno": lineno,
    }


def _model(value, path, lineno, kind):
    # 模型目录：相对 mod 根目录的目录路径，里面有 model.json（内容由 build 校验）
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise DeclarationError(path, lineno, "%s 的 model 必须是模型目录的路径字符串（相对 mod 根目录）" % kind)
    return value


def _effects(value, path, lineno):
    # 命中特效沿用哪把武器的（客户端有几张按武器 ID 查的特效表）；缺省即沿用 base
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise DeclarationError(path, lineno, "weapon 的 effects 必须是一把现有武器的 SID（int）")
    return value


def _hero(call, cls, path, lineno):
    args = _parse_args("hero", _HERO_PARAMS, ("sid", "name"), call, path, lineno)
    if args.get("base") is not None:
        raise DeclarationError(path, lineno, HERO_BASE_REMOVED)
    desc = args.get("desc")
    weapon = args.get("start_weapon")
    if weapon is not None and not _is_int(weapon):
        raise DeclarationError(path, lineno, "hero 的 start_weapon 必须是武器 SID（整数）")
    extra = args.get("extra_skills")
    extra_out = []
    if extra is not None:
        if not isinstance(extra, (list, tuple)):
            raise DeclarationError(path, lineno, 'hero 的 extra_skills 必须是 @skill 技能 SID 的列表（每项也可写 {"skill": SID, "key": 键名}）')
        keys = []
        for one in extra:
            if _is_int(one):
                sid, key = one, None
            elif isinstance(one, dict) and "skill" in one and set(one) <= {"key", "skill"} and _is_int(one["skill"]):
                sid, key = one["skill"], one.get("key")
            else:
                raise DeclarationError(path, lineno, 'extra_skills 的每一项必须是 @skill 的技能 SID 或 {"skill": SID, "key": 键名}，实际为 %r' % (one,))
            if key is not None:
                if not isinstance(key, str) or not _EXTRA_KEY_RE.match(key) or key in _EXTRA_KEY_RESERVED:
                    raise DeclarationError(path, lineno, "extra_skills 的键 %r 不可用（除 %s 外的字母、F1-F12、Mouse3-6、Keypad0-9、Alpha5-9）"
                                           % (key, "/".join(_EXTRA_KEY_RESERVED)))
                if key in keys:
                    raise DeclarationError(path, lineno, "extra_skills 的键 %r 重复" % key)
                keys.append(key)
            extra_out.append({"key": key, "skill": sid})       # key 为 None：取 @skill 的 key（build 里补上）
    for item in cls.body:
        if (isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                and item.targets[0].id in ("m_SID", "m_Shape", "m_Career")):
            raise DeclarationError(path, item.lineno, "hero 不能在类体里设置 %s（用 @hero 的 career= / shape=）" % item.targets[0].id)
        if (isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                and item.targets[0].id == "m_BaseAttr"):
            raise DeclarationError(path, item.lineno, "hero 用 attrs= 设置属性，不要在类体里写 m_BaseAttr")
    return {
        "kind": "hero",
        "sid": args["sid"],
        "base": None,
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
        "start_weapon": weapon,
        "extra_skills": extra_out,
        "modes": _hero_modes(args.get("modes"), path, lineno),
        "default_mode": _hero_default_mode(args.get("default_mode"), _hero_modes(args.get("modes"), path, lineno), path, lineno),
        "keys": _hero_keys(args.get("keys"), path, lineno),
        **({"passives": effects.hero_passives(args.get("passives"), path, lineno)} if args.get("passives") is not None else {}),
        "class_name": cls.name,
        "lineno": lineno,
        **_scratch_fields(args, path, lineno),
    }


SCRATCH_SLOTS = ("Career", "Throw")       # 英雄必填的展示技能位（运行时 _hero.SLOT_NAMES 同值）
DEFEND_TRENDS = {"shield": 1, "armor": 2, "none": 0}   # 运行时 _hero.DEFEND_TRENDS 同值


def _scratch_fields(args, path, lineno):
    slots = args.get("slots")
    if not isinstance(slots, dict) or set(slots) != set(SCRATCH_SLOTS) or not all(_is_int(v) for v in slots.values()):
        raise DeclarationError(path, lineno, 'hero 必须写 slots={"Career": @skill 的 SID, "Throw": @skill 的 SID}'
                                             "（客户端选人 / 技能面板按这两个位取技能表行）")
    for k in ("career", "shape"):
        if args.get(k) is not None and not _is_int(args[k]):
            raise DeclarationError(path, lineno, "hero 的 %s 必须是整数" % k)
    attrs = args.get("attrs")
    if attrs is not None and (not isinstance(attrs, dict) or not all(isinstance(k, str) and not isinstance(v, bool) and isinstance(v, (int, float))
                                                                     for k, v in attrs.items())):
        raise DeclarationError(path, lineno, "hero 的 attrs 必须是 {属性名: 数字}")
    defend = args.get("defend", "shield")
    if defend not in DEFEND_TRENDS:
        raise DeclarationError(path, lineno, "hero 的 defend 必须是 %s 之一" % " / ".join(sorted(DEFEND_TRENDS)))
    cs = args.get("career_skills")
    if cs is not None and (not isinstance(cs, (list, tuple)) or not all(_is_int(x) for x in cs)):
        raise DeclarationError(path, lineno, "hero 的 career_skills 必须是 @skill SID 的列表")
    model = args.get("model")
    if model is not None and (not isinstance(model, str) or not model):
        raise DeclarationError(path, lineno, "hero 的 model 必须是模型目录（相对 mod 根的路径字符串）")
    return {"career": args.get("career"), "shape": args.get("shape"), "model": model, "slots": dict(slots),
            "attrs": dict(attrs or {}), "defend": defend, "career_skills": list(cs or []), "trees": _trees(args.get("trees"), path, lineno)}


def _trees(value, path, lineno):
    """觉醒的三棵树（herodata.TalentIconInfo 1–3）：[{"name": 文本, "desc": 文本}, …]，最多 3 项；没写的树名字为空。"""
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or len(value) > 3:
        raise DeclarationError(path, lineno, 'hero 的 trees 必须是最多 3 项的列表：[{"name": …, "desc": …}, …]（觉醒树 1–3）')
    out = []
    for i, t in enumerate(value):
        if not isinstance(t, dict) or "name" not in t or set(t) - {"name", "desc"}:
            raise DeclarationError(path, lineno, 'hero 的 trees[%d] 必须是 {"name": 文本, "desc": 文本}' % i)
        out.append({"name": _text_map(t["name"], path, lineno, "trees[%d].name" % i),
                    "desc": _text_map(t["desc"], path, lineno, "trees[%d].desc" % i) if t.get("desc") is not None else {}})
    return out


def _hero_modes(value, path, lineno):
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise DeclarationError(path, lineno, "hero 的 modes 必须是 @mode id（字符串）的列表")
    return list(value)


def _hero_default_mode(value, modes, path, lineno):
    """缺省形态（常驻形态）：必须是这个英雄 modes 里的一个。"""
    if value is None:
        return None
    if not isinstance(value, str) or value not in modes:
        raise DeclarationError(path, lineno, "hero 的 default_mode %r 必须是它 modes 里的一个形态 id（modes=%r）" % (value, modes))
    return value


def _hero_keys(value, path, lineno):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise DeclarationError(path, lineno, "hero 的 keys 必须是 {键: @skill SID 或 None}")
    return {k: _spec_call(path, lineno, S.check_key_binding, "hero 的 keys", k, v, True) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}


def _cost(value, path, lineno):
    if value is None:
        return {}
    if not isinstance(value, dict) or not value:
        raise DeclarationError(path, lineno, "skill 的 cost 必须是 {资源 id: \"full\" 或正数}")
    out = {}
    for k, v in sorted(value.items(), key=lambda kv: str(kv[0])):
        if not isinstance(k, str):
            raise DeclarationError(path, lineno, "skill 的 cost 的键必须是 @resource 的 id")
        if v == "full":
            out[k] = "full"
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            out[k] = float(v)
        else:
            raise DeclarationError(path, lineno, "skill 的 cost[%r] 必须是 \"full\" 或正数" % k)
    return out


def _resource(call, cls, path, lineno):
    args = _parse_args("resource", _RESOURCE_PARAMS, ("id", "max"), call, path, lineno)
    rid = args["id"]
    if not isinstance(rid, str) or not re.match(r"^[a-z][a-z0-9_]{0,23}$", rid):
        raise DeclarationError(path, lineno, "resource 的 id 必须是小写字母开头的小写字母 / 数字 / 下划线（1–24 个字符）")
    mx = args["max"]
    if not _is_int(mx) or not 1 <= mx <= 100000:
        raise DeclarationError(path, lineno, "resource 的 max 必须是 [1, 100000] 内的整数")
    gain = args.get("gain") or {}
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not isinstance(gain, dict) or any(k not in ("damage", "kill") for k in gain) or any(not num(v) or v < 0 for v in gain.values()):
        raise DeclarationError(path, lineno, "resource 的 gain 必须是 {\"damage\": 每点伤害加多少, \"kill\": 每次击杀加多少}（非负数）")
    decay, delay = args.get("decay", 0.0), args.get("decay_delay", 3.0)
    if not num(decay) or decay < 0 or not num(delay) or delay < 0:
        raise DeclarationError(path, lineno, "resource 的 decay / decay_delay 必须是非负数")
    mode = args.get("only_in_mode")
    if mode is not None and not isinstance(mode, str):
        raise DeclarationError(path, lineno, "resource 的 only_in_mode 必须是 @mode 的 id")
    reset = args.get("reset_on_death", True)
    if not isinstance(reset, bool):
        raise DeclarationError(path, lineno, "resource 的 reset_on_death 必须是 True / False")
    name = args.get("name")
    if name is not None and not isinstance(name, (str, dict)):
        raise DeclarationError(path, lineno, "resource 的 name 必须是字符串或 {语言: 文本}")
    return {
        "kind": "resource",
        "sid": rid,
        "base": None,
        "max": mx,
        "gain": {k: float(v) for k, v in sorted(gain.items())},
        "only_in_mode": mode,
        "decay": float(decay),
        "decay_delay": float(delay),
        "reset_on_death": reset,
        "name": ({"SimpleCN": name} if isinstance(name, str) else name) or {},
        "class_name": cls.name,
        "lineno": lineno,
    }


# 形态准星（@mode(crosshair=...)，只有客户端用）：参数、缺省值与范围（与加载器 CrosshairModel 相同）。
# 常驻样式、空仓反馈的取值与 pips 样式的整套参数表在规格里（skillspec.CROSSHAIR_* / PIPS_*，加载器读生成的 Spec.Crosshair）；ring 的参数表还在这里
_CROSSHAIR_STYLES = S.CROSSHAIR_STYLES
_CROSSHAIR_EMPTY = S.CROSSHAIR_EMPTY
_CROSSHAIR_MAX_SEGMENTS = 12
_CROSSHAIR_RANGES = {"size": (8, 80, 22.0), "thickness": (1, 8, 2.0), "gap": (0, 30, 8.0), "dot": (0, 12, 3.0), "outline": (0, 3, 1.0),
                     "spread": (0, 30, 5.0), "recover": (0.02, 1.0, 0.15)}
_CROSSHAIR_COLORS = {"color": ("auto", True), "hit_color": ("auto", True), "empty_color": ("#FFFFFF38", False),
                     "outline_color": ("#000000A0", False), "warn_color": ("#FF5040", False)}     # 参数 -> (缺省, 能不能写 auto)
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
# 按技能状态换上的准星（crosshair={"default": 圆环, "while": {"<SID>:aim" | "<SID>:charge": {...}}}），与加载器 CrosshairModel 同值
_CROSSHAIR_STATE_STYLES = ("value", "progress")
_CROSSHAIR_PHASES = ("aim", "charge")
_CROSSHAIR_BASES = ("dim", "keep", "hide")
# 什么时候离开（until）：release = 松开 / 取消即回到常驻（缺省）；land = 松开释放后数定格、一直显示到本次施放的最后一个位移节点
# （skillspec.DISPLACEMENT_KINDS）结束（落地）；end = 一直到技能结束。任何一种都在技能结束 / 打断 / 死亡时离开。与加载器 CrosshairModel.Untils 同值
_CROSSHAIR_UNTILS = ("release", "land", "end")
_CROSSHAIR_MAX_TICKS = 8
_CROSSHAIR_MAX_STATES = 8
_CROSSHAIR_STATE_RANGES = {     # 样式 -> {参数: (下限, 上限, 缺省)}
    "value": {"scale": (0.001, 10000, 1.0), "font_size": (12, 96, 34.0), "outline": (0, 3, 1.0)},
    "progress": {"size": (8, 80, 30.0), "thickness": (1, 8, 3.0), "scale": (0.001, 10000, 1.0), "font_size": (12, 96, 26.0), "outline": (0, 3, 1.0)},
}
_CROSSHAIR_STATE_COLORS = {"color": ("auto", True), "full_color": ("#FFF2C8", False), "empty_color": ("#FFFFFF38", False), "outline_color": ("#000000A0", False)}
_CROSSHAIR_FORMAT_RE = re.compile(r"^[^{}]*\{(:\.[0-3]f|:d)?\}[^{}]*$")


def _crosshair(value, mid, keys, path, lineno):
    """@mode(crosshair=...) -> 补齐缺省值的字典（client.json 原样带上）。两种写法：
    单个圆环 {"style": "ring", "skill": SID, ...}（输出不变）；分状态 {"default": 圆环, "while": {"<SID>:aim" | "<SID>:charge": 数值 / 进度}}。"""
    if value is None:
        return None
    where = "mode %s 的 crosshair" % mid
    if isinstance(value, dict) and ("default" in value or "while" in value):
        extra = sorted(set(value) - {"default", "while"})
        if extra:
            raise DeclarationError(path, lineno, "%s 分状态的写法只有 default / while，多了 %s" % (where, "、".join(extra)))
        if "default" not in value:
            raise DeclarationError(path, lineno, "%s 分状态的写法必须有 default（常驻的圆环 ring / 充能条 pips）" % where)
        out = {"default": _crosshair_ring(value["default"], where + " 的 default", keys, path, lineno)}
        states = value.get("while") or {}
        if not isinstance(states, dict):
            raise DeclarationError(path, lineno, "%s 的 while 必须是 {\"<SID>:aim\" | \"<SID>:charge\": {...}}" % where)
        if len(states) > _CROSSHAIR_MAX_STATES:
            raise DeclarationError(path, lineno, "%s 的 while 最多 %d 个" % (where, _CROSSHAIR_MAX_STATES))
        out["while"] = {k: _crosshair_state(k, states[k], where, keys, path, lineno) for k in sorted(states, key=str)}
        return out
    return _crosshair_ring(value, where, keys, path, lineno)


def _crosshair_state(key, value, where, keys, path, lineno):
    """while 里的一项：键 "<SID>:aim"（按住瞄准）/ "<SID>:charge"（按住蓄力），SID 必须绑在形态的 keys 里；值是 value / progress 样式，
    until 决定什么时候离开（release / land / end）。技能有没有那个阶段、仪表量在不在、until="land" 的技能有没有位移节点，
    由构建时的跨声明检查（build._check_crosshair_states）核对。"""
    w = "%s 的 while[%r]" % (where, key)
    m = re.match(r"^(\d+):(aim|charge)$", key) if isinstance(key, str) else None
    if not m:
        raise DeclarationError(path, lineno, "%s：键必须是 \"<SID>:aim\"（按住瞄准）或 \"<SID>:charge\"（按住蓄力）" % w)
    sid = int(m.group(1))
    bound = sorted({b["skill"] for b in keys.values() if b.get("skill") is not None})
    if sid not in bound:
        raise DeclarationError(path, lineno, "%s：技能 %d 不在这个形态的 keys 里（%s）" % (w, sid, "、".join(str(x) for x in bound) or "keys 为空"))
    if not isinstance(value, dict):
        raise DeclarationError(path, lineno, "%s 必须是字典：{\"style\": \"value\" | \"progress\", ...}" % w)
    style = value.get("style")
    if style not in _CROSSHAIR_STATE_STYLES:
        raise DeclarationError(path, lineno, "%s 的 style 必须是 %s 之一" % (w, " / ".join(_CROSSHAIR_STATE_STYLES)))
    ranges = _CROSSHAIR_STATE_RANGES[style]
    known = {"style", "value", "format", "base", "until"} | set(ranges) | set(_CROSSHAIR_STATE_COLORS) | ({"ticks"} if style == "value" else set())
    for k in value:
        if k not in known:
            raise DeclarationError(path, lineno, "%s 没有参数 %r（%s 样式可用：%s）" % (w, k, style, "、".join(sorted(known))))
    out = {"style": style}
    gauge = value.get("value")
    if style == "value" and gauge is None:
        raise DeclarationError(path, lineno, "%s：value 样式必须写 value（技能的仪表量名字，@skill(gauges=)）" % w)
    if gauge is not None:
        if not isinstance(gauge, str):
            raise DeclarationError(path, lineno, "%s 的 value 必须是技能的仪表量名字" % w)
        out["value"] = gauge
    fmt = value.get("format", "{:.0f}")
    if not isinstance(fmt, str) or len(fmt) > 24 or not _CROSSHAIR_FORMAT_RE.match(fmt):
        raise DeclarationError(path, lineno, "%s 的 format 只能有一个 {} / {:.Nf}（N = 0–3）/ {:d}，前后可带文字（最多 24 个字符）" % w)
    out["format"] = fmt
    for k, (lo, hi, dv) in sorted(ranges.items()):
        v = value.get(k, dv)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise DeclarationError(path, lineno, "%s 的 %s 必须是 [%s, %s] 内的数" % (w, k, lo, hi))
        out[k] = float(v)
    if style == "value":
        ticks = value.get("ticks", 5)
        if not _is_int(ticks) or not 0 <= ticks <= _CROSSHAIR_MAX_TICKS:
            raise DeclarationError(path, lineno, "%s 的 ticks 必须是 0–%d 的整数（每边几个箭头）" % (w, _CROSSHAIR_MAX_TICKS))
        out["ticks"] = ticks
    base = value.get("base", "dim")
    if base not in _CROSSHAIR_BASES:
        raise DeclarationError(path, lineno, "%s 的 base 必须是 %s 之一（这期间常驻圆环：变淡 / 照常 / 隐藏）" % (w, " / ".join(_CROSSHAIR_BASES)))
    out["base"] = base
    until = value.get("until", "release")
    if until not in _CROSSHAIR_UNTILS:
        raise DeclarationError(path, lineno, "%s 的 until 必须是 %s 之一（release 松开即离开 / land 松开后定格显示到落地 / end 显示到技能结束）"
                               % (w, " / ".join(_CROSSHAIR_UNTILS)))
    out["until"] = until
    for k, (dv, auto) in sorted(_CROSSHAIR_STATE_COLORS.items()):
        v = value.get(k, dv)
        if not (auto and v == "auto") and not (isinstance(v, str) and _COLOR_RE.match(v)):
            raise DeclarationError(path, lineno, "%s 的 %s 必须是 \"#RRGGBB\" / \"#RRGGBBAA\"%s" % (w, k, " 或 \"auto\"（原版准星设置里的颜色）" if auto else ""))
        out[k] = v
    return out


def _crosshair_ring(value, where, keys, path, lineno):
    """常驻的那一项（旧写法的整个 crosshair，或分状态写法的 default）：圆环 ring，或 pips（中心点 + 下方横杠上的一排充能段，
    整套校验在规格里：skillspec.check_crosshair_pips，运行时与加载器同一份）。"""
    if not isinstance(value, dict):
        raise DeclarationError(path, lineno, "%s 必须是字典：{\"style\": \"ring\" | \"pips\", \"skill\": SID, ...}" % where)
    if value.get("style") == "pips":
        return _spec_call(path, lineno, S.check_crosshair_pips, where, value, [b.get("skill") for b in keys.values()])
    known = {"style", "skill", "segments", "hit", "empty"} | set(_CROSSHAIR_RANGES) | set(_CROSSHAIR_COLORS)
    for k in value:
        if k not in known:
            raise DeclarationError(path, lineno, "%s 没有参数 %r（可用：%s）" % (where, k, "、".join(sorted(known))))
    style = value.get("style", "ring")
    if style not in _CROSSHAIR_STYLES:
        raise DeclarationError(path, lineno, "%s 的 style 必须是 %s 之一" % (where, " / ".join(_CROSSHAIR_STYLES)))
    sid = value.get("skill")
    bound = sorted({b["skill"] for b in keys.values() if b.get("skill") is not None})
    if not _is_int(sid) or sid not in bound:
        raise DeclarationError(path, lineno, "%s 的 skill 必须是这个形态 keys 里绑定的技能（%s）" % (where, "、".join(str(x) for x in bound) or "keys 为空"))
    seg = value.get("segments", "charges")
    if seg != "charges" and not (_is_int(seg) and 1 <= seg <= _CROSSHAIR_MAX_SEGMENTS):
        raise DeclarationError(path, lineno, "%s 的 segments 必须是 \"charges\"（跟随技能当前的充能格数）或 1–%d 的整数" % (where, _CROSSHAIR_MAX_SEGMENTS))
    out = {"style": style, "skill": sid, "segments": seg}
    for k, (lo, hi, dv) in sorted(_CROSSHAIR_RANGES.items()):
        v = value.get(k, dv)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise DeclarationError(path, lineno, "%s 的 %s 必须是 [%s, %s] 内的数" % (where, k, lo, hi))
        out[k] = float(v)
    hit = value.get("hit", True)
    if not isinstance(hit, bool):
        raise DeclarationError(path, lineno, "%s 的 hit 必须是 True / False（命中时中心闪光）" % where)
    out["hit"] = hit
    empty = value.get("empty", "both")
    if empty not in _CROSSHAIR_EMPTY:
        raise DeclarationError(path, lineno, "%s 的 empty 必须是 %s 之一（没有充能时按键的反馈）" % (where, " / ".join(_CROSSHAIR_EMPTY)))
    out["empty"] = empty
    for k, (dv, auto) in sorted(_CROSSHAIR_COLORS.items()):
        v = value.get(k, dv)
        if not (auto and v == "auto") and not (isinstance(v, str) and _COLOR_RE.match(v)):
            raise DeclarationError(path, lineno, "%s 的 %s 必须是 \"#RRGGBB\" / \"#RRGGBBAA\"%s" % (where, k, " 或 \"auto\"（原版准星设置里的颜色）" if auto else ""))
        out[k] = v
    return out


def _mode(call, cls, path, lineno):
    args = _parse_args("mode", _MODE_PARAMS, ("id",), call, path, lineno)
    mid = args["id"]
    if not isinstance(mid, str) or not re.match(r"^[a-z][a-z0-9_]{0,23}$", mid):
        raise DeclarationError(path, lineno, "mode 的 id 必须是小写字母开头的小写字母 / 数字 / 下划线（1–24 个字符）")
    enter = args.get("enter")           # 不写 = 没有切换技能，只能作英雄的缺省形态（build._check_modes 查）
    if enter is not None and not _is_int(enter):
        raise DeclarationError(path, lineno, "mode 的 enter 必须是 @skill 的 SID（进入 / 退出的切换技能）；不写 enter 的形态只能作英雄的 default_mode")
    exit_key = args.get("exit_key")
    if enter is None and exit_key is not None:
        raise DeclarationError(path, lineno, "mode %s 没有 enter（切换技能），不能写 exit_key（退出键放的就是 enter 技能）" % mid)
    if exit_key is not None and not S.key_ok(exit_key, True):
        raise DeclarationError(path, lineno, "mode 的 exit_key %r 不可用" % (exit_key,))
    keys = args.get("keys") or {}
    if not isinstance(keys, dict):
        raise DeclarationError(path, lineno, "mode 的 keys 必须是 {键: SID 或 {\"skill\": SID, \"fallback\": ...}}")
    out_keys = {k: _spec_call(path, lineno, S.check_key_binding, "mode %s" % mid, k, v) for k, v in sorted(keys.items(), key=lambda kv: str(kv[0]))}
    if exit_key is not None and exit_key in out_keys:
        raise DeclarationError(path, lineno, "mode %s 的退出键 %s 同时绑在 keys 里" % (mid, exit_key))
    for k, b in out_keys.items():
        if b["skill"] == enter:
            raise DeclarationError(path, lineno, "mode %s 的键 %s 绑的是 enter 技能（退出用 exit_key）" % (mid, k))
    return {
        "kind": "mode",
        "sid": mid,
        "base": None,
        "enter": enter,
        "exit_key": exit_key,
        "keys": out_keys,
        "forbid": _spec_call(path, lineno, S.check_mode_forbid, "mode %s" % mid, args.get("forbid")),
        "show": _spec_call(path, lineno, S.check_show, "mode %s" % mid, args.get("show"), S.MODE_SHOW_EVENTS),
        "crosshair": _crosshair(args.get("crosshair"), mid, out_keys, path, lineno),
        "class_name": cls.name,
        "lineno": lineno,
    }


_PRIMITIVE_BASES = tuple(sorted(set(S.PRIMITIVES) | set(S.RESERVED_PRIMITIVES)))


def _is_node_attr(func, name):
    return (isinstance(func, ast.Attribute) and func.attr == name
            and ((isinstance(func.value, ast.Name) and func.value.id == "node")
                 or (isinstance(func.value, ast.Attribute) and func.value.attr == "node")))


def _custom_base(item, path):
    """节点类继承 node.Custom("名字", **参数)（C# 插件实现的节点）：返回 (名字, 参数)；不是这种写法返回 None。"""
    if len(item.bases) != 1 or not isinstance(item.bases[0], ast.Call) or not _is_node_attr(item.bases[0].func, "Custom"):
        return None
    call = item.bases[0]
    if len(call.args) != 1 or any(k.arg is None for k in call.keywords) or any(isinstance(a, ast.Starred) for a in call.args):
        raise DeclarationError(path, item.lineno, "节点类 %s 的 node.Custom 写法是 node.Custom(\"名字\", 参数=字面量, ...)" % item.name)
    name = _literal(call.args[0], path, item.lineno, "node.Custom 的名字")
    args = {}
    for kw in call.keywords:
        args[kw.arg] = _literal(kw.value, path, item.lineno, "node.Custom 的参数 %s" % kw.arg)
    return name, args


def _node_kind(item, path):
    # 节点类的基类必须是 node.<原语>（也接受 gfmod.node.<原语>），或 node.Custom("名字", ...)
    if len(item.bases) != 1 or item.keywords:
        raise DeclarationError(path, item.lineno, "节点类 %s 必须只继承一个 node.WinkPos / node.DirectPos / node.Timer" % item.name)
    base = item.bases[0]
    if isinstance(base, ast.Attribute) and base.attr == "Custom" and _is_node_attr(base, "Custom"):
        raise DeclarationError(path, item.lineno, "节点类 %s：自定义节点要写成 node.Custom(\"名字\", 参数=…)（名字是 mod.json csharp.nodes 里登记的）" % item.name)
    if _custom_base(item, path) is not None:
        return "Custom"
    if (isinstance(base, ast.Attribute) and base.attr in _PRIMITIVE_BASES
            and ((isinstance(base.value, ast.Name) and base.value.id == "node")
                 or (isinstance(base.value, ast.Attribute) and base.value.attr == "node"))):
        return base.attr
    raise DeclarationError(path, item.lineno, "内部类 %s 必须继承节点原语 node.WinkPos / node.DirectPos / node.Timer" % item.name)


def _assign_name(item):
    if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
        return item.targets[0].id
    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name) and item.value is not None:
        return item.target.id
    return None


def _spec_call(path, lineno, fn, *args):
    try:
        return fn(*args)
    except S.SpecError as e:
        raise DeclarationError(path, lineno, str(e))


def _w_call(node, path, lineno, what):
    """节点参数写成 W("属性", scale=…, add=…, default=…)（gfmod.W 绑定武器属性）：返回 {"w": …, …}；不是 W 调用返回 None。"""
    if not isinstance(node, ast.Call) or _call_name(node) != "W":
        return None
    if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords) or len(node.args) > 4:
        raise DeclarationError(path, lineno, "%s = W(...) 的参数必须是 W(\"属性\", scale=, add=, default=)" % what)
    names = ("w", "scale", "add", "default")
    out = {}
    for name, a in zip(names, node.args):
        out[name] = _literal(a, path, lineno, "%s 的 W(...)" % what)
    for kw in node.keywords:
        if kw.arg not in names[1:] or kw.arg in out:
            raise DeclarationError(path, lineno, "%s = W(...) 没有参数 %s（可用 scale / add / default）" % (what, kw.arg))
        out[kw.arg] = _literal(kw.value, path, lineno, "%s 的 W(...)" % what)
    if "w" not in out:
        raise DeclarationError(path, lineno, "%s = W(...) 要写武器属性名" % what)
    return out


def _skill_node(item, index, sid, path, host="hero", skill_kind="active"):
    kind = _node_kind(item, path)
    where = "skill %d 的节点 %s" % (sid, item.name)
    spec = _spec_call(path, item.lineno, S.node_param_names, kind, host, where)
    params, charge, show, callbacks = {}, None, None, []
    for stmt in item.body:
        name = _assign_name(stmt)
        if name is not None:
            if name == "charge":
                charge = _literal(stmt.value, path, stmt.lineno, "%s.charge" % item.name)
            elif name == "show":
                show = _literal(stmt.value, path, stmt.lineno, "%s.show" % item.name)
            elif name in spec:
                w = _w_call(stmt.value, path, stmt.lineno, "%s.%s" % (item.name, name))
                params[name] = w if w is not None else _literal(stmt.value, path, stmt.lineno, "%s.%s" % (item.name, name))
            elif kind in S.PRIMITIVES:
                raise DeclarationError(path, stmt.lineno, "%s 没有参数 %r（%s 的参数：%s）" % (where, name, kind, " / ".join(sorted(spec))))
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name in S.NODE_CALLBACKS:
                callbacks.append(stmt.name)
        elif isinstance(stmt, ast.ClassDef):
            raise DeclarationError(path, stmt.lineno, "%s 里不能再嵌套类" % where)
    fixed, charge = _spec_call(path, item.lineno, S.check_node, where, kind, params, charge, host)
    show = _spec_call(path, item.lineno, S.check_show, where, show, S.SHOW_EVENTS_NODE, host, kind, skill_kind)
    out = {"index": index, "name": item.name, "kind": kind, "params": fixed, "charge": charge, "show": show,
           "callbacks": sorted(callbacks), "lineno": item.lineno}
    if kind == "Custom":
        name, args = _custom_base(item, path)
        out["custom"], out["args"] = _spec_call(path, item.lineno, S.check_custom, where, name, args)
    elif "CustomEvent" in callbacks:
        raise DeclarationError(path, item.lineno, "%s：CustomEvent 只用于 node.Custom(...) 节点" % where)
    return out


def _skill(call, cls, path, lineno):
    args = _parse_args("skill", _SKILL_PARAMS, ("sid", "name"), call, path, lineno)
    sid = args["sid"]
    if not _is_int(sid):
        raise DeclarationError(path, lineno, "skill 的 sid 必须是整数")
    host = _spec_call(path, lineno, S.check_host, "skill %d" % sid, args.get("host", "hero"))
    host_meta = _spec_call(path, lineno, S.check_skill_host_meta, "skill %d" % sid, host, args)   # 怪物技能不能写的参数先查
    kind = _spec_call(path, lineno, S.check_kind, "skill %d" % sid, args.get("kind", "active"))
    category = _spec_call(path, lineno, S.check_category, "skill %d" % sid, args.get("category", "skill"), kind)
    weapon_kind = kind in S.WEAPON_KINDS
    if weapon_kind:
        _spec_call(path, lineno, S.check_weapon_meta, "skill %d" % sid, kind, args)     # 先查不许写的参数；节点规则在下面
    elif "cooldown" not in args:
        raise DeclarationError(path, lineno, "skill 缺少参数 cooldown")
    key = args.get("key")
    if key is not None and (not isinstance(key, str) or not re.match(S.KEY_RE, key) or key in S.KEY_RESERVED):
        raise DeclarationError(path, lineno, "skill 的键 %r 不可用（除 %s 外的字母、F1-F12、Mouse3-6、Keypad0-9、Alpha5-9）"
                               % (key, "/".join(S.KEY_RESERVED)))
    cooldown = args.get("cooldown", 0.01)
    if not weapon_kind and (isinstance(cooldown, bool) or not isinstance(cooldown, (int, float)) or not 0 < cooldown <= 600):
        raise DeclarationError(path, lineno, "skill 的 cooldown 必须是 (0, 600] 内的秒数")
    hold = args.get("hold", False)
    if not isinstance(hold, bool):
        raise DeclarationError(path, lineno, "skill 的 hold 必须是 True 或 False")
    charge_time = args.get("charge_time", 1.0)
    if isinstance(charge_time, bool) or not isinstance(charge_time, (int, float)) or not 0.1 <= charge_time <= 10:
        raise DeclarationError(path, lineno, "skill 的 charge_time 必须是 [0.1, 10] 内的秒数")
    charges = args.get("charges", 1)
    if not _is_int(charges) or not 1 <= charges <= 20:
        raise DeclarationError(path, lineno, "skill 的 charges 必须是 [1, 20] 内的整数（充能格数）")
    interval = args.get("interval", 0.0)
    if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not 0 <= interval <= 10:
        raise DeclarationError(path, lineno, "skill 的 interval 必须是 [0, 10] 内的秒数（两次使用的最小间隔）")
    cost = _cost(args.get("cost"), path, lineno)
    aim = _spec_call(path, lineno, S.check_aim, "skill %s" % sid, args.get("aim"))
    blocking, cancel_by = _spec_call(path, lineno, S.check_blocking, "skill %s" % sid, args.get("blocking", True), args.get("cancel_by"))
    hold_move_scale = _spec_call(path, lineno, S.check_move_scale, "skill %s" % sid, args.get("hold_move_scale", 1.0))
    bounds_check = _spec_call(path, lineno, S.check_bounds_check, "skill %s" % sid, args.get("bounds_check", False))   # 只在逻辑层用，不进 client.json
    gauges = _spec_call(path, lineno, S.check_gauges, "skill %s" % sid, args.get("gauges"))     # 仪表量：两层同一条曲线（客户端准星显示、逻辑层结算）
    timeout = _spec_call(path, lineno, S.check_timeout, "skill %s" % sid, args.get("timeout", "auto"))      # 两层的收尾秒数（auto = 按节点算）
    hold_exclusive = _spec_call(path, lineno, S.check_hold_exclusive, "skill %s" % sid, args.get("hold_exclusive", "refuse"),
                                bool(hold) or aim is not None)        # 按住它时再按别的按住类技能：refuse / replace（只有客户端用）
    icon = args.get("icon")
    if icon is not None and (not isinstance(icon, str) or not icon.lower().endswith(".png")):
        raise DeclarationError(path, lineno, "skill 的 icon 必须是 mod 目录里的 PNG 路径（相对 mod 根目录）")
    forbid = S.WEAPON_FORBID_RULE if weapon_kind else S.MONSTER_FORBID_RULE if host == "monster" else S.DEFAULT_FORBID_RULE
    nodes, show, base_attr, callbacks = [], None, {}, []
    per_trajectory, bullet_use = False, 1
    for item in cls.body:
        name = _assign_name(item)
        if isinstance(item, ast.ClassDef):
            nodes.append(_skill_node(item, len(nodes), sid, path, host, kind))
        elif name == "show":
            show = _literal(item.value, path, item.lineno, "show")
        elif name == "per_trajectory":
            per_trajectory = _literal(item.value, path, item.lineno, "per_trajectory")
        elif name == "m_BulletUse":
            bullet_use = _literal(item.value, path, item.lineno, "m_BulletUse")
            if not _is_int(bullet_use) or not 0 <= bullet_use <= 100:
                raise DeclarationError(path, item.lineno, "m_BulletUse 必须是 0–100 的整数（每发扣的子弹，客户端 attackdata.EatBullet 同值）")
        elif name in ("m_SID", "m_PFType", "m_ActionInfo", "m_HaltActionInfo", "m_EndActionInfo", "m_ExtPerform", "m_Name"):
            raise DeclarationError(path, item.lineno, "skill 不能设置 %s（由 @skill 决定）" % name)
        elif name == "m_ForbidRule":
            forbid = _literal(item.value, path, item.lineno, "m_ForbidRule")
            if not _is_int(forbid) or forbid < 0:
                raise DeclarationError(path, item.lineno, "m_ForbidRule 必须是 >= 0 的整数（禁止规则号）")
        elif name == "m_BaseAttrData":
            try:
                base_attr = _const(item.value)
            except (_NotConst, RecursionError):
                base_attr = None          # 不是常量：运行时照样合并，SDK 只是拿不到 ColdTime
            if base_attr is not None and not isinstance(base_attr, dict):
                raise DeclarationError(path, item.lineno, "m_BaseAttrData 必须是字典")
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in S.SKILL_CALLBACKS:
            callbacks.append(item.name)
    if not nodes:
        raise DeclarationError(path, lineno, "skill %d 至少要有一个节点（继承 node.WinkPos / node.DirectPos / node.Timer 的内部类）" % sid)
    if len(nodes) > S.MAX_NODES:
        raise DeclarationError(path, lineno, "skill %d 最多 %d 个节点" % (sid, S.MAX_NODES))
    if nodes[0]["params"].get("center") == "prev_end":
        raise DeclarationError(path, nodes[0]["lineno"], "skill %d 的第一个节点不能写 center=\"prev_end\"（它前面没有节点）" % sid)
    for i, n in enumerate(nodes):
        if n["kind"] == "JumpAttack" and n["params"].get("toward") == "mark" and aim is None and \
                not any(m["kind"] == "Timer" and m["params"].get("mark", 0) > 0 for m in nodes[:i]):
            raise DeclarationError(path, n["lineno"], "skill %d 的节点 %s 写了 toward=\"mark\"，但技能没有 aim=、前面也没有 mark > 0 的 Timer 节点（落点圈）" % (sid, n["name"]))
    if nodes[0]["params"].get("when") == "after_hit":
        raise DeclarationError(path, nodes[0]["lineno"], "skill %d 的第一个节点不能写 when=\"after_hit\"（它前面没有节点）" % sid)
    plain = [(n["name"], n["kind"], n["params"], n["charge"]) for n in nodes]
    if weapon_kind:
        _spec_call(path, lineno, S.check_weapon_skill, "skill %d" % sid, kind, args, plain, per_trajectory)
    else:
        _spec_call(path, lineno, S.check_active_nodes, "skill %d" % sid, plain)
        if per_trajectory is not False:
            raise DeclarationError(path, lineno, "skill %d 的 per_trajectory 只用于武器技能（kind=\"shoot\" / \"charge\"）" % sid)
    if not hold and not weapon_kind:
        for n in nodes:
            if n["charge"]:
                raise DeclarationError(path, n["lineno"], "skill %d 的节点 %s 写了 charge，但 @skill 没有 hold=True" % (sid, n["name"]))
    show = _spec_call(path, lineno, S.check_show, "skill %d" % sid, show, S.SHOW_EVENTS_SKILL, host, None, kind)
    _spec_call(path, lineno, S.check_hold_show, "skill %d" % sid, show, bool(hold) or aim is not None, host)
    if host == "monster":
        _spec_call(path, lineno, S.check_monster_nodes, "skill %d" % sid, [(n["name"], n["kind"], n["params"]) for n in nodes],
                   host_meta["repeat_from"])
    max_time = S.skill_max_seconds(sid, plain, host_meta["backswing"])     # 构建时再按本 mod 的觉醒修正算一遍（build._skill_max_times）
    _spec_call(path, lineno, S.check_max_time, "skill %d" % sid, max_time, timeout)
    if isinstance(base_attr, dict) and "ColdTime" in base_attr:
        if not _is_int(base_attr["ColdTime"]) or base_attr["ColdTime"] <= 0:
            raise DeclarationError(path, lineno, "m_BaseAttrData 的 ColdTime 必须是正整数（1/100 秒）")
        cooldown = base_attr["ColdTime"] / 100.0        # 类体覆盖了冷却：客户端显示也按它
    desc = args.get("desc")
    for n in nodes:
        del n["lineno"]
    return {
        "kind": "skill",
        "sid": sid,
        "base": None,
        "key": key,
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
        "icon": icon,
        "cooldown": float(cooldown),
        "hold": hold,
        "charge_time": float(charge_time),
        "charges": charges,
        "interval": float(interval),
        "cost": cost,
        "aim": aim,
        "blocking": blocking,
        "cancel_by": cancel_by,
        "hold_move_scale": hold_move_scale,
        "bounds_check": bounds_check,
        "gauges": gauges,
        "timeout": timeout,
        "max_time": max_time,
        "hold_exclusive": hold_exclusive,
        "forbid_rule": forbid,
        "show": show,
        "nodes": nodes,
        "skill_kind": kind,
        "category": category,
        "per_trajectory": bool(per_trajectory),
        "bullet_use": bullet_use,
        "host": host,
        "range": None if host_meta["range"] is None else list(host_meta["range"]),
        "interruptible": host_meta["interruptible"],
        "backswing": host_meta["backswing"],
        "repeat_from": host_meta["repeat_from"],
        "callbacks": sorted(callbacks),
        "class_name": cls.name,
        "lineno": lineno,
    }


def _awaken_desc(value, max_level, path, lineno):
    """desc：文本（每级相同）、{语言: 文本}，或 {语言: [每级一条]}。返回 {语言: [max_level 条]}。"""
    if value is None:
        return {}
    if isinstance(value, str):
        value = {"default": value}
    if not isinstance(value, dict):
        raise DeclarationError(path, lineno, "awaken 的 desc 必须是文本、{语言: 文本} 或 {语言: [每级一条]}")
    out = {}
    for lang, v in value.items():
        if isinstance(v, str):
            out[lang] = [v] * max_level
        elif isinstance(v, (list, tuple)) and len(v) == max_level and all(isinstance(x, str) for x in v):
            out[lang] = list(v)
        else:
            raise DeclarationError(path, lineno, "awaken 的 desc[%r] 必须是文本或 %d 条文本（每级一条）" % (lang, max_level))
    return out


def _awaken(call, cls, path, lineno):
    args = _parse_args("awaken", _AWAKEN_PARAMS, ("sid", "hero", "name"), call, path, lineno)
    if not _is_int(args["hero"]):
        raise DeclarationError(path, lineno, "awaken 的 hero 必须是英雄 SID")
    mx = args.get("max_level", 1)
    if mx not in S.AWAKEN_LEVELS or isinstance(mx, bool):
        raise DeclarationError(path, lineno, "awaken 的 max_level 只能是 %s（客户端选择面板每个选项只有 3 个等级槽，2 级时动画按 3 级播）"
                               % " 或 ".join(str(x) for x in S.AWAKEN_LEVELS))
    weight = args.get("weight", 10)
    if not _is_int(weight) or not 1 <= weight <= 1000:
        raise DeclarationError(path, lineno, "awaken 的 weight 必须是 [1, 1000] 内的整数（金杯三选一里被抽到的相对权重）")
    tree = args.get("tree", 1)
    if not _is_int(tree) or not 1 <= tree <= 3:
        raise DeclarationError(path, lineno, "awaken 的 tree 必须是 1、2 或 3（英雄 trees= 里的第几棵树）")
    icon = args.get("icon")
    if icon is not None and (not isinstance(icon, str) or not icon.lower().endswith(".png")):
        raise DeclarationError(path, lineno, "awaken 的 icon 必须是 mod 目录里的 PNG 路径（相对 mod 根目录）")
    desc_max = args.get("desc_max")
    if desc_max is not None:
        if isinstance(desc_max, str):
            desc_max = {"default": desc_max}
        if not isinstance(desc_max, dict) or not desc_max or not all(isinstance(k, str) and isinstance(v, str) for k, v in desc_max.items()):
            raise DeclarationError(path, lineno, "awaken 的 desc_max 必须是文本或 {语言: 文本}（满级多出的效果，渲染成每一级说明里单独的一行）")
        if mx != 3:
            raise DeclarationError(path, lineno, "awaken 的 desc_max 只给 max_level=3 的觉醒（满级才有的效果）")
    mods, attrs, vals = _passive_body(cls, path, "awaken")
    return {
        "kind": "awaken",
        "sid": args["sid"],
        "base": None,
        "hero": args["hero"],
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": _awaken_desc(args.get("desc"), mx, path, lineno),
        "desc_max": desc_max,
        "icon": icon,
        "max_level": mx,
        "weight": weight,
        "tree": tree,
        "mods_raw": mods,              # build 时对照 @skill / @resource 校验成规范形式（S.check_mods）
        "attrs_raw": attrs,
        "vals_raw": vals,              # desc 的 {名字} 占位符（build 时按等级展开）
        "class_name": cls.name,
        "lineno": lineno,
    }


def _passive_body(cls, path, what):
    """@awaken / @grade 的类体：mods、attrs、vals 三个字面量（其余是逻辑层代码：on_gain / on_lose 等）；不能写 m_*。
    vals = {名字: 数 | [每级一个]}：回调里自己用的数值（不经 mods 的效果），只给 desc / desc_max 的 {名字} 占位符用。"""
    mods = attrs = vals = None
    for item in cls.body:
        if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
            name = item.targets[0].id
            if name == "mods":
                mods = _literal(item.value, path, item.lineno, "%s 的 mods" % what)
            elif name == "attrs":
                attrs = _literal(item.value, path, item.lineno, "%s 的 attrs" % what)
            elif name == "vals":
                vals = _literal(item.value, path, item.lineno, "%s 的 vals" % what)
            elif name.startswith("m_"):
                raise DeclarationError(path, item.lineno, "%s 不能在类体里设置 %s（模块由平台生成；效果用 mods / attrs / on_gain）" % (what, name))
    return mods, attrs, vals


def _grade(call, cls, path, lineno):
    args = _parse_args("grade", _GRADE_PARAMS, ("sid", "hero", "level", "name"), call, path, lineno)
    if not _is_int(args["hero"]):
        raise DeclarationError(path, lineno, "grade 的 hero 必须是英雄 SID")
    if args["level"] not in (1, 2, 3, 4, 5):
        raise DeclarationError(path, lineno, "grade 的 level 必须是 1–5（英雄等级）")
    mods, attrs, vals = _passive_body(cls, path, "grade")
    return {
        "kind": "grade",
        "sid": args["sid"],
        "base": None,
        "hero": args["hero"],
        "level": args["level"],
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": _awaken_desc(args.get("desc"), 1, path, lineno),
        "max_level": 1,
        "icon": None,
        "mods_raw": mods,
        "attrs_raw": attrs,
        "vals_raw": vals,
        "class_name": cls.name,
        "lineno": lineno,
    }


def _is_none(node):
    return isinstance(node, ast.Constant) and node.value is None


def _ai_call(node, fname, params, path, what):
    """ai.use(...) / ai.phase(...)：字面量参数；when / on_enter 是可调用对象，只记有没有（逻辑层代码，不进 client.json）。"""
    lineno = getattr(node, "lineno", 0)
    if not isinstance(node, ast.Call) or _deco_name(node.func) != fname:
        raise DeclarationError(path, lineno, "%s 里只能写 ai.%s(...)" % (what, fname))
    if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
        raise DeclarationError(path, lineno, "ai.%s 参数不能使用 * / ** 展开" % fname)
    if len(node.args) > len(params):
        raise DeclarationError(path, lineno, "ai.%s 位置参数过多" % fname)
    raw = dict(zip(params, node.args))
    for kw in node.keywords:
        if kw.arg not in params:
            raise DeclarationError(path, lineno, "ai.%s 没有参数 %s" % (fname, kw.arg))
        if kw.arg in raw:
            raise DeclarationError(path, lineno, "ai.%s 参数 %s 重复" % (fname, kw.arg))
        raw[kw.arg] = kw.value
    out = {"lineno": lineno}
    for p, v in raw.items():
        if p in ("when", "on_enter"):
            out["has_" + p] = not _is_none(v)
        elif p == "add":
            if not isinstance(v, (ast.List, ast.Tuple)):
                raise DeclarationError(path, lineno, "ai.phase 的 add 必须是 [ai.use(...), ...] 列表")
            out["add"] = [_ai_call(e, "use", _AI_USE_PARAMS, path, "ai.phase 的 add") for e in v.elts]
        else:
            out[p] = _literal(v, path, lineno, "ai.%s 的 %s" % (fname, p))
    return out


def _monster_ai(item, path):
    """嵌套类 AI(ai.Brain)：sense / keep_distance / tree 是字面量，moves / phases 是 ai.use / ai.phase 调用的列表。"""
    ai = {"sense": None, "keep_distance": None, "tree": None, "moves": [], "phases": [], "lineno": item.lineno}
    for stmt in item.body:
        if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)):
            continue
        name = stmt.targets[0].id
        if name in ("sense", "keep_distance", "tree"):
            ai[name] = _literal(stmt.value, path, stmt.lineno, "AI.%s" % name)
        elif name in ("moves", "phases"):
            if not isinstance(stmt.value, (ast.List, ast.Tuple)):
                raise DeclarationError(path, stmt.lineno, "AI.%s 必须是列表" % name)
            fname, params = ("use", _AI_USE_PARAMS) if name == "moves" else ("phase", _AI_PHASE_PARAMS)
            ai[name] = [_ai_call(e, fname, params, path, "AI.%s" % name) for e in stmt.value.elts]
    for m in ai["moves"] + [m for p in ai["phases"] for m in p.get("add", [])]:
        if "sid" not in m:
            raise DeclarationError(path, m["lineno"], "ai.use 缺少技能号")
    for p in ai["phases"]:
        if "hp_below" not in p:
            raise DeclarationError(path, p["lineno"], "ai.phase 缺少参数 hp_below")
    return ai


def _ai_skills(ai):
    out = []
    for m in (ai["moves"] + [m for p in ai["phases"] for m in p.get("add", [])]) if ai else []:
        if m["sid"] not in out:
            out.append(m["sid"])
    return out


def _monster(call, cls, path, lineno):
    args = _parse_args("monster", _MONSTER_PARAMS, ("sid",), call, path, lineno)
    if args.get("base") is None and args.get("skeleton") is None:
        raise DeclarationError(path, lineno, "monster 缺少参数 base（原版怪物的变体）或 skeleton（借原版怪物模型的全新种类）")
    if args.get("base") is not None and args.get("skeleton") is not None:
        raise DeclarationError(path, lineno, "monster 的 base 和 skeleton 只能写一个（base = 原版怪物的变体，skeleton = 只借模型 / 动画的全新怪物；两种的种类号都是 sid 自己）")
    name = args.get("name")
    shape = None
    ai = None
    has_config = False
    for item in cls.body:
        if isinstance(item, ast.ClassDef) and item.name == "AI":
            ai = _monster_ai(item, path)
        if isinstance(item, ast.ClassDef) and item.name == "Config":
            has_config = True
    skeleton = args.get("skeleton")
    if skeleton is not None:
        if has_config:
            raise DeclarationError(path, lineno, "skeleton 形态的怪物不能写 Config（模板由 attrs / AI / elite / scale 全量生成）")
        if ai is None or not ai["moves"]:
            raise DeclarationError(path, lineno, "skeleton 形态的怪物必须写嵌套类 AI(ai.Brain)，且 moves 里至少一个 ai.use(...)")
    else:
        for key in ("attrs", "scale", "exp"):
            if args.get(key) is not None:
                raise DeclarationError(path, lineno, "monster 的 %s 只用于 skeleton 形态（base 变体请在类体 / Config 里改）" % key)
        if ai is not None:
            raise DeclarationError(path, ai["lineno"], "嵌套类 AI 只用于 skeleton 形态（base 变体沿用 base 的 AI，用 Config 改）")
    for item in cls.body:
        if isinstance(item, ast.ClassDef) and item.name == "Config":
            for stmt in item.body:
                if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
                        and stmt.targets[0].id == "m_Shape"):
                    value = _literal(stmt.value, path, stmt.lineno, "Config.m_Shape")
                    if not _is_int(value):
                        raise DeclarationError(path, stmt.lineno, "Config.m_Shape 必须是整数（模型号）")
                    shape = value
    model = _model(args.get("model"), path, lineno, "monster")
    if model is not None and shape is not None:
        raise DeclarationError(path, lineno, "monster 不能同时写 model 和 Config.m_Shape（声明了 model 就有自己的模型号）")
    return {
        "kind": "monster",
        "sid": args["sid"],
        "base": args.get("base"),
        "name": {} if name is None else _text_map(name, path, lineno, "name"),
        "shape": shape,
        "model": model,
        "skeleton": skeleton,
        "attrs": args.get("attrs"),
        "elite": args.get("elite"),
        "tier": args.get("tier"),
        "flaw": args.get("flaw"),
        "scale": args.get("scale"),
        "exp": args.get("exp"),
        "passives": args.get("passives"),
        "ai": ai,
        "skills": _ai_skills(ai),
        "class_name": cls.name,
        "lineno": lineno,
    }


def _rooms(value, path, lineno):
    if not isinstance(value, (list, tuple)) or not value:
        raise DeclarationError(path, lineno, "rooms 必须是非空列表 [(区域号, 线路文件 或 {文件: 权重}), ...]")
    out = []
    for room in value:
        if not isinstance(room, (list, tuple)) or len(room) != 2 or not _is_int(room[0]):
            raise DeclarationError(path, lineno, "rooms 的每一项必须是 (区域号, 线路文件 或 {文件: 权重})，实际为 %r" % (room,))
        area, lines = room
        if isinstance(lines, str):
            lines = {lines: 100}
        if not isinstance(lines, dict) or not lines:
            raise DeclarationError(path, lineno, "区域 %r 需要线路文件路径或非空的 {文件: 权重}" % (area,))
        for f, w in lines.items():
            if not isinstance(f, str) or not f or not _is_int(w) or w < 0:
                raise DeclarationError(path, lineno, "区域 %r 的线路 %r：文件必须是路径字符串，权重必须是 >= 0 的整数" % (area, f))
        if not any(lines.values()):
            raise DeclarationError(path, lineno, "区域 %r 至少要有一条权重大于 0 的线路" % (area,))
        out.append((area, dict(lines)))
    return out


def _level(call, path, lineno):
    args = _parse_args("level", _LEVEL_PARAMS, ("id", "map", "rooms"), call, path, lineno)
    if "slot" in args and "insert_before" in args:
        raise DeclarationError(path, lineno, "level 只能给 slot（加进关卡池）或 insert_before（在原第 k 关之前插入新关序）之一")
    if ("layer" in args) != ("slot" in args or "insert_before" in args):
        raise DeclarationError(path, lineno, "level 的 layer 必须与 slot / insert_before 一起给（都不给表示这一关只由 act 引用）")
    for key in ("id", "map", "layer", "slot", "insert_before"):
        if key in args and not _is_int(args[key]):
            raise DeclarationError(path, lineno, "level 的 %s 必须是整数" % key)
    weight = args.get("weight", 100)
    if not _is_int(weight) or weight <= 0:
        raise DeclarationError(path, lineno, "level 的 weight 必须是大于 0 的整数")
    exclusive = args.get("exclusive", False)
    if not isinstance(exclusive, bool):
        raise DeclarationError(path, lineno, "level 的 exclusive 必须是 True / False")
    like = args.get("like")
    if like is not None and not _is_int(like):
        raise DeclarationError(path, lineno, "level 的 like 必须是一个原版关的 id（整数）")
    info = args.get("info")
    if info is not None and (not isinstance(info, str) or not info):
        raise DeclarationError(path, lineno, "level 的 info 必须是 mod 目录内的 JSON 文件路径")
    topology = args.get("topology")
    if topology is not None and (not isinstance(topology, (list, tuple)) or not topology
                                 or not all(isinstance(r, (list, tuple)) and all(_is_int(a) for a in r) for r in topology)):
        raise DeclarationError(path, lineno, "level 的 topology 必须是 [[区域号, ...]] 形式")
    name = args.get("name")
    return {
        "kind": "level",
        "sid": args["id"],
        "map": args["map"],
        "rooms": _rooms(args["rooms"], path, lineno),
        "layer": args.get("layer"),
        "slot": args.get("slot"),
        "insert_before": args.get("insert_before"),
        "weight": weight,
        "exclusive": exclusive,
        "like": like,
        "info": info,
        "topology": None if topology is None else [list(r) for r in topology],
        "name": {} if name is None else _text_map(name, path, lineno, "name"),
        "lineno": lineno,
    }


def _game_map(call, path, lineno):
    args = _parse_args("game_map", _GAME_MAP_PARAMS, ("id", "dir"), call, path, lineno)
    if not _is_int(args["id"]):
        raise DeclarationError(path, lineno, "game_map 的 id 必须是整数")
    if not isinstance(args["dir"], str) or not args["dir"]:
        raise DeclarationError(path, lineno, "game_map 的 dir 必须是 mod 目录内的地图目录路径")
    return {"kind": "game_map", "sid": args["id"], "dir": args["dir"], "lineno": lineno}


def _call_name(node):
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "gfmod":
        return func.attr
    return None


def _act(call, path, lineno):
    args = _parse_args("act", ("id", "after", "like", "hall", "slots", "boss", "name", "grade_offset", "require_unlocked"),
                       ("id", "after", "like", "hall", "slots", "boss"), call, path, lineno)
    if not isinstance(args.get("require_unlocked", True), bool):
        raise DeclarationError(path, lineno, "act 的 require_unlocked 必须是 True / False（True：前一幕解锁了才进；False：最大层数之外也能进，跳过锁着的原版层）")
    if not isinstance(args["id"], str) or not args["id"]:
        raise DeclarationError(path, lineno, "act 的 id 必须是非空字符串")
    after = args["after"]
    if after != "end" and not (_is_int(after) and after >= 0):
        raise DeclarationError(path, lineno, 'act 的 after 必须是 >= 0 的整数（0 = 排在原版第 1 幕之前，k = 原版第 k 幕之后）或 "end"')
    for key in ("like", "hall", "boss"):
        if not _is_int(args[key]):
            raise DeclarationError(path, lineno, "act 的 %s 必须是整数" % key)
    if not _is_int(args.get("grade_offset", 0)):
        raise DeclarationError(path, lineno, "act 的 grade_offset 必须是整数")
    slots = args["slots"]
    if not isinstance(slots, (list, tuple)) or not slots:
        raise DeclarationError(path, lineno, "act 的 slots 必须是非空列表（每个关序一项）")
    out = []
    for s in slots:
        entries = list(s.items()) if isinstance(s, dict) else list(s) if isinstance(s, (list, tuple)) else None
        if not entries:
            raise DeclarationError(path, lineno, "act 的每个关序必须是非空的 [关id 或 (关id, 权重)] 列表")
        norm = []
        for e in entries:
            if isinstance(e, (list, tuple)) and len(e) == 2 and _is_int(e[0]) and _is_int(e[1]) and e[1] > 0:
                norm.append((e[0], e[1]))
            elif _is_int(e):
                norm.append((e, 10))
            else:
                raise DeclarationError(path, lineno, "act 的关序项必须是关 id 或 (关 id, 权重 > 0)，实际为 %r" % (e,))
        out.append(norm)
    name = args.get("name")
    return {"kind": "act", "sid": args["id"], "after": after, "like": args["like"], "hall": args["hall"], "boss": args["boss"],
            "slots": out, "grade_offset": args.get("grade_offset", 0), "require_unlocked": args.get("require_unlocked", True),
            "name": {} if name is None else _text_map(name, path, lineno, "name"), "lineno": lineno}


def _is_level_call(node):
    return _call_name(node) == "level"


def read_declarations(py_path):
    with open(str(py_path), "rb") as f:
        source = f.read()
    try:
        tree = ast.parse(source, filename=str(py_path))
    except SyntaxError as e:
        raise DeclarationError(py_path, e.lineno or 0, "语法错误: %s" % e.msg)
    except ValueError as e:
        raise DeclarationError(py_path, 0, "无法解析: %s" % e)
    result = []
    _CONSTS.clear()
    for stmt in tree.body:                      # 模块顶层的常量（按顺序，后面的可以引用前面的）
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            try:
                _CONSTS[stmt.targets[0].id] = _const(stmt.value)
            except (_NotConst, RecursionError):
                pass
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and _is_level_call(node.value):
            result.append(_level(node.value, py_path, node.lineno))
            continue
        if isinstance(node, ast.Expr) and _call_name(node.value) == "act":
            result.append(_act(node.value, py_path, node.lineno))
            continue
        if isinstance(node, ast.Expr) and _call_name(node.value) == "game_map":
            result.append(_game_map(node.value, py_path, node.lineno))
            continue
        if not isinstance(node, ast.ClassDef):
            continue
        for deco in node.decorator_list:
            if isinstance(deco, ast.Call) and _deco_name(deco.func) == "weapon":
                result.append(_weapon(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "patch_weapon":
                result.append(_patch_weapon(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "attack":
                raise DeclarationError(py_path, deco.lineno, ATTACK_REMOVED)
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "hero":
                result.append(_hero(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "resource":
                result.append(_resource(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "mode":
                result.append(_mode(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "skill":
                result.append(_skill(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "awaken":
                result.append(_awaken(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "grade":
                result.append(_grade(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) in effects.KINDS_HERE:      # @passive / @state（gfmod_sdk.effects）
                result.append(effects.read(_deco_name(deco.func), deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "monster":
                result.append(_monster(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "screen":      # @ui.screen（gfmod_sdk.ui）
                result.append(ui.read(deco, node, py_path, deco.lineno, tree))
    result.sort(key=lambda d: d["lineno"])
    return result
