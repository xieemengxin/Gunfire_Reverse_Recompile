"""静态提取 mod 源码里的声明（ast，不执行作者代码）。"""
import ast
import re


class DeclarationError(Exception):
    def __init__(self, path, lineno, message):
        self.path = str(path)
        self.lineno = lineno
        self.message = message
        Exception.__init__(self, "%s:%s: %s" % (self.path, lineno, message))


_WEAPON_PARAMS = ("sid", "base", "name", "desc", "skills", "effects", "model")
_ATTACK_PARAMS = ("sid", "base", "name")
_PATCH_PARAMS = ("sid", "name", "desc", "skills", "effects")
_MONSTER_PARAMS = ("sid", "base", "name")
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


def _weapon(call, cls, path, lineno):
    args = _parse_args("weapon", _WEAPON_PARAMS, ("sid", "base", "name"), call, path, lineno)
    desc = args.get("desc")
    return {
        "kind": "weapon",
        "sid": args["sid"],
        "base": args["base"],
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
        "skills": _skills(args["skills"], path, lineno) if "skills" in args else {},
        "effects": _effects(args.get("effects"), path, lineno),
        "model": _model(args.get("model"), path, lineno),
        "class_name": cls.name,
        "lineno": lineno,
    }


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


def _model(value, path, lineno):
    # 模型目录：相对 mod 根目录的目录路径，里面有 model.json（内容由 build 校验）
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise DeclarationError(path, lineno, "weapon 的 model 必须是模型目录的路径字符串（相对 mod 根目录）")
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
    return {
        "kind": "monster",
        "sid": args["sid"],
        "base": args["base"],
        "name": {} if name is None else _text_map(name, path, lineno, "name"),
        "shape": shape,
        "class_name": cls.name,
        "lineno": lineno,
    }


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
        if not isinstance(node, ast.ClassDef):
            continue
        for deco in node.decorator_list:
            if isinstance(deco, ast.Call) and _deco_name(deco.func) == "weapon":
                result.append(_weapon(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "patch_weapon":
                result.append(_patch_weapon(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "attack":
                result.append(_attack(deco, node, py_path, deco.lineno))
            elif isinstance(deco, ast.Call) and _deco_name(deco.func) == "monster":
                result.append(_monster(deco, node, py_path, deco.lineno))
    result.sort(key=lambda d: d["lineno"])
    return result
