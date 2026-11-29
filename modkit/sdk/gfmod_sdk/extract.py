"""静态提取 mod 源码里的声明（ast，不执行作者代码）。"""
import ast
import re


class DeclarationError(Exception):
    def __init__(self, path, lineno, message):
        self.path = str(path)
        self.lineno = lineno
        self.message = message
        Exception.__init__(self, "%s:%s: %s" % (self.path, lineno, message))


_WEAPON_PARAMS = ("sid", "base", "name", "desc", "skills", "effects", "model", "inscribable", "start_inscriptions", "tags")
_ATTACK_PARAMS = ("sid", "base", "name")
_PATCH_PARAMS = ("sid", "name", "desc", "skills", "effects")
_MONSTER_PARAMS = ("sid", "base", "name", "model")
_HERO_PARAMS = ("sid", "base", "name", "desc", "skills", "start_weapon", "extra_skills", "replace")
_LEVEL_PARAMS = ("id", "map", "rooms", "layer", "slot", "weight", "exclusive", "like", "info", "topology", "name", "insert_before")
_GAME_MAP_PARAMS = ("id", "dir")
_EXTRA_KEY_RESERVED = ("W", "A", "S", "D", "E", "Q", "R", "F")      # 与运行时 _hero.EXTRA_KEY_RESERVED / 加载器同值
_EXTRA_KEY_RE = re.compile(r"^([A-Z]|F([1-9]|1[0-2])|Mouse[3-6]|Keypad[0-9]|Alpha[5-9])$")
_NODE_RE = re.compile(r"^Node([0-9]+)$")


def _deco_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _literal(node, path, lineno, what):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        raise DeclarationError(path, lineno, "参数 %s 必须是字面量" % what)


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
        if "trigger" in entry and (not isinstance(trigger, str) or not trigger.startswith("TRIGGER_")):
            raise DeclarationError(path, lineno, "skills 槽 %d 的 trigger 必须是以 TRIGGER_ 开头的字符串" % slot)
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


def _weapon(call, cls, path, lineno):
    args = _parse_args("weapon", _WEAPON_PARAMS, ("sid", "base", "name"), call, path, lineno)
    desc = args.get("desc")
    return dict({
        "kind": "weapon",
        "sid": args["sid"],
        "base": args["base"],
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
        "skills": _skills(args["skills"], path, lineno) if "skills" in args else {},
        "effects": _effects(args.get("effects"), path, lineno),
        "model": _model(args.get("model"), path, lineno, "weapon"),
        "class_name": cls.name,
        "lineno": lineno,
    }, **_inscribe_fields(args, path, lineno))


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


def _attack(call, cls, path, lineno):
    args = _parse_args("attack", _ATTACK_PARAMS, ("sid", "base"), call, path, lineno)
    nodes = {}
    for item in cls.body:
        if not isinstance(item, ast.ClassDef) or not item.name.startswith("Node"):
            continue
        m = _NODE_RE.match(item.name)
        if not m:
            raise DeclarationError(path, item.lineno, "内部类名 %s 不合法，应为 Node 加十进制整数" % item.name)
        num = int(m.group(1))
        if num in nodes:
            raise DeclarationError(path, item.lineno, "节点号 %d 重复（%s），另一处在第 %d 行"
                                   % (num, item.name, nodes[num]))
        nodes[num] = item.lineno
    name = args.get("name")
    return {
        "kind": "attack",
        "sid": args["sid"],
        "base": args["base"],
        "name": {} if name is None else _text_map(name, path, lineno, "name"),
        "class_name": cls.name,
        "lineno": lineno,
        "nodes": sorted(nodes),
    }


def _hero(call, cls, path, lineno):
    args = _parse_args("hero", _HERO_PARAMS, ("sid", "base", "name"), call, path, lineno)
    desc = args.get("desc")
    skills = args.get("skills")
    if skills is not None:
        if not isinstance(skills, dict):
            raise DeclarationError(path, lineno, "hero 的 skills 必须是 {技能槽: 技能 SID} 字典")
        for slot, sid in skills.items():
            if not isinstance(slot, str):
                raise DeclarationError(path, lineno, "hero 的 skills 的槽名必须是字符串（Career / Throw / Left / Right / Space / Reload），实际为 %r" % (slot,))
            if not _is_int(sid):
                raise DeclarationError(path, lineno, "hero 的 skills 槽 %r 的值必须是技能 SID（整数）" % slot)
    weapon = args.get("start_weapon")
    if weapon is not None and not _is_int(weapon):
        raise DeclarationError(path, lineno, "hero 的 start_weapon 必须是武器 SID（整数）")
    replace = args.get("replace")
    if replace is not None:
        if not isinstance(replace, dict) or not all(_is_int(k) and _is_int(v) for k, v in replace.items()):
            raise DeclarationError(path, lineno, "hero 的 replace 必须是 {base 技能 SID: 自己的技能 SID} 字典（都是整数）")
    extra = args.get("extra_skills")
    if extra is not None:
        if not isinstance(extra, (list, tuple)):
            raise DeclarationError(path, lineno, 'hero 的 extra_skills 必须是 [{"key": 键名, "skill": 技能 SID}] 列表')
        keys = []
        for one in extra:
            if not isinstance(one, dict) or set(one) != {"key", "skill"}:
                raise DeclarationError(path, lineno, 'extra_skills 的每一项必须是 {"key": 键名, "skill": 技能 SID}，实际为 %r' % (one,))
            key = one["key"]
            if not isinstance(key, str) or not _EXTRA_KEY_RE.match(key) or key in _EXTRA_KEY_RESERVED:
                raise DeclarationError(path, lineno, "extra_skills 的键 %r 不可用（除 %s 外的字母、F1-F12、Mouse3-6、Keypad0-9、Alpha5-9）"
                                       % (key, "/".join(_EXTRA_KEY_RESERVED)))
            if key in keys:
                raise DeclarationError(path, lineno, "extra_skills 的键 %r 重复" % key)
            keys.append(key)
            if not _is_int(one["skill"]):
                raise DeclarationError(path, lineno, "extra_skills 键 %s 的 skill 必须是技能 SID（整数）" % key)
    for item in cls.body:
        if (isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                and item.targets[0].id in ("m_SID", "m_Shape", "m_Career")):
            raise DeclarationError(path, item.lineno, "hero 不能设置 %s（模型与职业沿用 base 英雄）" % item.targets[0].id)
    return {
        "kind": "hero",
        "sid": args["sid"],
        "base": args["base"],
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
        "skills": {} if skills is None else dict(skills),
        "start_weapon": weapon,
        "extra_skills": [] if extra is None else [{"key": o["key"], "skill": o["skill"]} for o in extra],
        "replace": {} if replace is None else dict(replace),
        "class_name": cls.name,
        "lineno": lineno,
    }


def _monster(call, cls, path, lineno):
    args = _parse_args("monster", _MONSTER_PARAMS, ("sid", "base"), call, path, lineno)
    name = args.get("name")
    shape = None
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
        "base": args["base"],
        "name": {} if name is None else _text_map(name, path, lineno, "name"),
        "shape": shape,
        "model": model,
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
    args = _parse_args("act", ("id", "after", "like", "hall", "slots", "boss", "name", "grade_offset"),
                       ("id", "after", "like", "hall", "slots", "boss"), call, path, lineno)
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
            "slots": out, "grade_offset": args.get("grade_offset", 0),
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
                result.append(_attack(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "hero":
                result.append(_hero(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "monster":
                result.append(_monster(deco, node, py_path, deco.lineno))
    result.sort(key=lambda d: d["lineno"])
    return result
