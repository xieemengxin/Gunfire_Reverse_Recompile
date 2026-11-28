"""静态提取 mod 源码里的声明（ast，不执行作者代码）。"""
import ast


class DeclarationError(Exception):
    def __init__(self, path, lineno, message):
        self.path = str(path)
        self.lineno = lineno
        self.message = message
        Exception.__init__(self, "%s:%s: %s" % (self.path, lineno, message))


_WEAPON_PARAMS = ("sid", "base", "name", "desc")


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


def _weapon(call, cls, path, lineno):
    args = {}
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        raise DeclarationError(path, lineno, "weapon 参数不能使用 * / ** 展开")
    if len(call.args) > len(_WEAPON_PARAMS):
        raise DeclarationError(path, lineno, "weapon 位置参数过多")
    for pname, node in zip(_WEAPON_PARAMS, call.args):
        args[pname] = _literal(node, path, lineno, pname)
    for kw in call.keywords:
        if kw.arg not in _WEAPON_PARAMS:
            raise DeclarationError(path, lineno, "weapon 没有参数 %s" % kw.arg)
        if kw.arg in args:
            raise DeclarationError(path, lineno, "weapon 参数 %s 重复" % kw.arg)
        args[kw.arg] = _literal(kw.value, path, lineno, kw.arg)
    for req in ("sid", "base", "name"):
        if req not in args:
            raise DeclarationError(path, lineno, "weapon 缺少参数 %s" % req)
    desc = args.get("desc")
    return {
        "kind": "weapon",
        "sid": args["sid"],
        "base": args["base"],
        "name": _text_map(args["name"], path, lineno, "name"),
        "desc": {} if desc is None else _text_map(desc, path, lineno, "desc"),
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
    result.sort(key=lambda d: d["lineno"])
    return result
