"""mod 自定义界面（gfmod.ui）的构建期部分：静态求值 @ui.screen 类的 layout / defaults、核对事件方法、
核对并登记 game: / mod: 资源引用，产出 client.json 的 "ui"。规格与运行时同一份（uispec.py == runtime/gfmod/_uispec.py）。

不执行作者代码：layout 只能由 ui.<控件>(...) 调用、字面量、模块顶层常量（含模块顶层的控件常量）与 + 组成。
资源引用：逻辑代码里**任何**形如（其它写法的 mod: 字符串——如技能表现的 "mod:<包>.bundle#<资源>"——不归这里管） "game:<名字>" / "game:<图集>/<名字>" / "mod:<路径>.png|jpg" 的字符串字面量都在这里核对（数据里要用的图标也算），
游戏精灵查 data/game_sprites.json（gfassets ui-sprites 生成），mod 图片查文件并随产物带上。见 modkit/docs/mod_ui.md。
同名精灵在多个图集里（清单里约 190 个名字，如 1001 同时在 pet / monster / weaponicon）：写了图集按图集取、图集写错报错；
没写图集时取清单里的第一个并警告（列出候选图集）。登记进 client.json 的条目总带图集路径，加载器按"图集路径/名字"精确取。
"""
import ast
import json
import os
import re
import struct

from . import uispec as U

SPRITES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "game_sprites.json")
GAME_REF_RE = re.compile(r"^game:([A-Za-z0-9_]+/)?[A-Za-z0-9_.\-]+$")
MOD_REF_RE = re.compile(r"^mod:[^\s:*?\"<>|]+\.(png|jpg|jpeg)$", re.I)
SCREEN_PARAMS = ("id", "modal", "dim", "esc_close", "close_on_death", "layer", "on_error")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
# 平台自己用到的默认精灵（控件缺省皮肤，加载器 ModUiWidgets.Defaults 同名）：构建时总是登记
DEFAULT_SPRITES = ("UIbase", "btn_common2", "btn_common2_selected", "btn_common_close", "toggle_common", "icon_checkmark", "bg_inframe_1",
                   "bg_weaponitem_frame", "frame_selected", "img_itemframe_2px", "slider_bg_setting", "slider_bar_setting",
                   "slider_btn_setting", "btn_dropdown", "btn_dropdown_arrow", "tab_selected", "bg_bar_common")

_catalog = None


def _err(path, lineno, msg):
    from .extract import DeclarationError
    return DeclarationError(path, lineno, msg)


def catalog():
    global _catalog
    if _catalog is None:
        try:
            with open(SPRITES_PATH, encoding="utf-8") as f:
                _catalog = json.load(f)
        except (OSError, ValueError):
            _catalog = {"atlases": {}, "sprites": {}}
    return _catalog


def resolve_sprite(ref):
    """'game:名字' / 'game:图集/名字' -> (client.json 的精灵条目或 None, 问题或 None)。
    问题：("missing",) 清单里没有这个名字；("unknown-atlas", 图集, 候选图集) 写的图集不在清单里；("wrong-atlas", 图集, 候选图集) 那个图集里没有这个名字；
    ("ambiguous", 候选图集) 名字在多个图集里重名、又没写图集（条目取清单里的第一个）。
    加载器按条目里的"图集路径/名字"经 LoadSubSpriteInAtlas 精确取（同名精灵按名字取会取错图集，见 mod_ui.md §4）。"""
    body = ref[len("game:"):]
    atlas, _, name = body.rpartition("/")
    cat = catalog()
    hits = cat["sprites"].get(name, ())
    where = [e["atlas"] for e in hits]

    def entry(e):
        return {"atlas": cat["atlases"][e["atlas"]], "name": name, "w": e["w"], "h": e["h"], "border": e["border"]}

    if atlas:
        key = atlas.lower()
        if key not in cat["atlases"]:
            return None, ("unknown-atlas", atlas, where)
        for e in hits:
            if e["atlas"] == key:
                return entry(e), None
        return None, ("wrong-atlas", atlas, where)
    if not hits:
        return None, ("missing",)
    return entry(hits[0]), (("ambiguous", where) if len(hits) > 1 else None)


def lookup_sprite(ref):
    """'game:名字' / 'game:图集/名字' -> client.json 的精灵条目；没有返回 None（重名不写图集时取清单里的第一个）。"""
    return resolve_sprite(ref)[0]


def _warn(msg):
    import sys
    print("警告: %s" % msg, file=sys.stderr)


# ---------------------------------------------------------------- 静态求值
class _Eval(object):
    def __init__(self, tree, path):
        self.path = path
        self.module = {}
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                self.module[stmt.targets[0].id] = stmt.value
        self.memo = {}
        self.busy = set()

    def fail(self, node, msg):
        return _err(self.path, getattr(node, "lineno", 0), msg)

    def name(self, node):
        n = node.id
        if n in ("True", "False", "None"):
            return {"True": True, "False": False, "None": None}[n]
        if n in self.memo:
            return self.memo[n]
        if n not in self.module or n in self.busy:
            raise self.fail(node, "界面声明里的名字 %r 不是模块顶层的常量（layout 只能用字面量、ui.<控件>(...) 与模块顶层常量）" % n)
        self.busy.add(n)
        try:
            v = self.eval(self.module[n])
        finally:
            self.busy.discard(n)
        self.memo[n] = v
        return v

    def eval(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self.name(node)
        if isinstance(node, (ast.List, ast.Tuple)):
            return [self.eval(e) for e in node.elts]
        if isinstance(node, ast.Dict):
            if any(k is None for k in node.keys):
                raise self.fail(node, "界面声明里的字典不能用 **展开")
            return {self.eval(k): self.eval(v) for k, v in zip(node.keys, node.values)}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = self.eval(node.operand)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise self.fail(node, "只能对数取负")
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = self.eval(node.left), self.eval(node.right)
            try:
                if isinstance(node.op, ast.Add):
                    return a + b
                if isinstance(node.op, ast.Sub):
                    return a - b
                if isinstance(node.op, ast.Mult):
                    return a * b
                return a / b
            except (TypeError, ZeroDivisionError) as e:
                raise self.fail(node, "界面声明里的运算出错: %s" % e)
        if isinstance(node, ast.Subscript):
            index = node.slice.value if hasattr(ast, "Index") and isinstance(node.slice, ast.Index) else node.slice
            try:
                return self.eval(node.value)[self.eval(index)]
            except (KeyError, IndexError, TypeError):
                raise self.fail(node, "界面声明里的下标取不到")
        if isinstance(node, ast.Call):
            fn = node.func
            wname = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
            if wname == "dict" and not node.args:
                return {k.arg: self.eval(k.value) for k in node.keywords}
            if wname not in U.WIDGET_FUNCS:
                raise self.fail(node, "界面声明里只能调用 ui.<控件>(...)（%s），不能调用 %r" % (", ".join(U.WIDGET_FUNCS), wname))
            if node.args:
                raise self.fail(node, "ui.%s(...) 的参数要写成 名字=值" % wname)
            kw = {}
            for k in node.keywords:
                if k.arg is None:
                    raise self.fail(node, "ui.%s(...) 不能用 **展开" % wname)
                kw[k.arg] = self.eval(k.value)
            try:
                return U.widget(wname, **kw)
            except U.SpecError as e:
                raise self.fail(node, "ui.%s: %s" % (wname, e))
        raise self.fail(node, "界面声明里不支持这种写法（%s）：只能用字面量、ui.<控件>(...)、模块顶层常量与 + - * /；列表数据请用 ui.repeat"
                        % type(node).__name__)


def read(deco, cls, path, lineno, tree):
    """@ui.screen(...) 类 -> 声明 dict（kind = "ui_screen"）。"""
    ev = _Eval(tree, path)
    if deco.args:
        raise _err(path, lineno, "ui.screen(...) 的参数要写成 名字=值（id=...）")
    meta = {}
    for k in deco.keywords:
        if k.arg not in SCREEN_PARAMS:
            raise _err(path, lineno, "ui.screen 不认识参数 %r（可用：%s）" % (k.arg, ", ".join(SCREEN_PARAMS)))
        meta[k.arg] = ev.eval(k.value)
    if "id" not in meta:
        raise _err(path, lineno, "ui.screen 必须写 id=")
    layout = defaults = None
    methods = set()
    for stmt in cls.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            if stmt.targets[0].id == "layout":
                layout = ev.eval(stmt.value)
            elif stmt.targets[0].id == "defaults":
                defaults = ev.eval(stmt.value)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.add(stmt.name)
    sid = meta.pop("id")
    meta = {k: v for k, v in meta.items() if v is not None}
    try:
        spec = U.check_screen(sid, meta, layout, defaults)
    except U.SpecError as e:
        raise _err(path, lineno, str(e))
    for name in sorted(U.events(spec["layout"])):
        if name not in methods:
            raise _err(path, lineno, "界面 %s 的事件 %r 在类 %s 里没有同名方法（def %s(cls, ev): ...）" % (sid, name, cls.name, name))
    return {"kind": "ui_screen", "sid": sid, "spec": spec, "lineno": lineno}


# ---------------------------------------------------------------- 资源引用
def _string_literals(full):
    with open(full, "rb") as f:
        tree = ast.parse(f.read(), filename=full)
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n.value, n.lineno


def _image_size(full):
    with open(full, "rb") as f:
        head = f.read(32)
        if head[:8] == PNG_MAGIC:
            w, h = struct.unpack(">II", head[16:24])
            return w, h
        if head[:2] != b"\xff\xd8":
            return None
        f.seek(2)
        while True:
            m = f.read(4)
            if len(m) < 4 or m[0] != 0xFF:
                return 0, 0
            seg_len = struct.unpack(">H", m[2:4])[0]
            if m[1] in (0xC0, 0xC1, 0xC2):
                d = f.read(5)
                h, w = struct.unpack(">HH", d[1:5])
                return w, h
            f.seek(seg_len - 2, 1)


def collect(src_dir, sources, decls, mod_id):
    """-> (client.json 的 "ui" 或 None, 要带进产物的图片相对路径)。"""
    screens = [d for d in decls if d["kind"] == "ui_screen"]
    seen = {}
    for d in screens:
        if d["sid"] in seen:
            raise _err(d["path"], d["lineno"], "界面 id %r 重复，另一处在 %s" % (d["sid"], seen[d["sid"]]))
        seen[d["sid"]] = "%s:%s" % (d["path"], d["lineno"])
    sprites, images, assets = {}, {}, set()
    warned = set()
    for full, _rel in sources:
        for s, line in _string_literals(full):
            if GAME_REF_RE.match(s):
                e, problem = resolve_sprite(s)
                if problem is not None and problem[0] in ("unknown-atlas", "wrong-atlas"):
                    name = s.rpartition("/")[2]
                    has = "；%r 在这些图集里：%s，写成 game:<图集>/%s" % (name, ", ".join(problem[2]), name) if problem[2] else "；清单里也没有叫 %r 的精灵" % name
                    what = "图集 %r 不存在" % problem[1] if problem[0] == "unknown-atlas" else "图集 %r 里没有 %r" % (problem[1], name)
                    raise _err(full, line, "游戏精灵 %r 不在游戏精灵清单里：%s%s（查找：modkit/skills/gfmod-ui/scripts/list_sprites.py <关键字>）" % (s, what, has))
                if e is None:
                    raise _err(full, line, "游戏精灵 %r 不在游戏精灵清单里（modkit/sdk/gfmod_sdk/data/game_sprites.json；"
                                           "查找：modkit/skills/gfmod-ui/scripts/list_sprites.py <关键字>）。引用清单外的名字会让游戏记\"资源缺失\"" % s)
                if problem is not None and problem[0] == "ambiguous" and s not in warned:
                    warned.add(s)
                    name = s[len("game:"):]
                    _warn("%s:%s: 游戏精灵 %r 在 %d 个图集里重名（%s），没写图集时取第一个（%s）；要哪一张就写成 %s"
                          % (full, line, s, len(problem[1]), ", ".join(problem[1]), problem[1][0],
                             " / ".join("game:%s/%s" % (a, name) for a in problem[1])))
                sprites[s] = e
            elif MOD_REF_RE.match(s):
                rel = s[len("mod:"):]
                if os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
                    raise _err(full, line, "mod 图片 %r 必须是 mod 目录里的相对路径" % s)
                norm = os.path.normpath(rel).replace("\\", "/")
                path = os.path.join(src_dir, norm)
                if not os.path.isfile(path):
                    raise _err(full, line, "mod 图片不存在: %s" % rel)
                size = _image_size(path)
                if size is None:
                    raise _err(full, line, "mod 图片不是 PNG / JPG: %s" % rel)
                images[s] = {"path": norm, "w": size[0], "h": size[1]}
                assets.add(norm)
    if not screens and not sprites and not images:
        return None, []
    for name in DEFAULT_SPRITES:
        e = lookup_sprite("game:" + name)
        if e is not None:
            sprites.setdefault("game:" + name, e)
    out = {"screens": [dict(d["spec"]) for d in sorted(screens, key=lambda d: d["sid"])],
           "sprites": dict(sorted(sprites.items())), "images": dict(sorted(images.items()))}
    return out, sorted(assets)
