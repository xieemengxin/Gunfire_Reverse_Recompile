"""加载器功能表（data/loader_features.json）：版本号的唯一来源，与"mod 用到的功能 -> 需要的最低加载器版本"的推算。

  * loader_version / api_version / structure：加载器版本（[BepInPlugin]、CsharpRules.LoaderVersion、Workshop 的 User-Agent）、
    GFMod.Api 的程序集版本（ApiInfo.Version）、mod.json "gfmod" 结构版本——加载器与 GFMod.Api 编译时由 loader/GFModVersion.props 从这份文件生成，不在别处另写。
  * features：某个功能（client.json 的键 / 取值、mod.json 的键、逻辑层用到的 gfmod 接口、C# 插件引用的 GFMod.Api 成员）从哪个加载器版本起才有。
    没列出的已知功能按 floor（发布了版本号以后的第一个基线）。
  * client：client.json 的已知结构（keys：规范化后的路径；maps：键是名字的对象；values：枚举取值；opaque：不细分的子树）。
    构建出的 client.json 里有没登记的路径 / 取值 = 平台新增了字段却没登记进功能表：缺省按本 SDK 对应的加载器版本算并警告；
    GFMOD_STRICT_FEATURES=1（SDK 测试里设）时直接报错——新增接口或 client.json 字段必须递增 loader_version 并更新这份表（tests/test_loader_features.py 对表做快照）。

gfmod build 用 required() 算出需要的最低加载器版本写进产物 mod.json 顶层的 min_loader（作者写得更高用作者的，写低了报错并列出是哪些功能要求的）；
gfmod pack 取同一个值（for_build_dir）。加载器对所有 mod 检查顶层 min_loader 与 gfmod（loader/LoaderCompat.cs）。
"""
import ast
import json
import os
import re

from .errors import BuildError

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE_PATH = os.path.join(HERE, "data", "loader_features.json")
VERSION_RE = re.compile(r"^\d+(\.\d+)*$")
STRICT_ENV = "GFMOD_STRICT_FEATURES"

_cache = {}


def load(path=TABLE_PATH):
    if path not in _cache:
        with open(path, encoding="utf-8") as f:
            _cache[path] = json.load(f)
    return _cache[path]


def loader_version():
    return load()["loader_version"]


def api_version():
    return load()["api_version"]


def structure():
    return int(load()["structure"])


def version_key(v):
    """点分数字版本 -> 可比较的元组（与 MarketRules.CompareVersions 对纯数字版本的结果相同；缺的段按 0）。"""
    parts = [int(p) if p.isdigit() else 0 for p in str(v).strip().lstrip("vV").split("-")[0].split("+")[0].split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def vmax(*vs):
    best = None
    for v in vs:
        if v and (best is None or version_key(v) > version_key(best)):
            best = v
    return best


# ---------------------------------------------------------------- client.json 的规范化路径

def _map_rule(table, path):
    """path 是"键是名字"的对象：返回 (True, 已知键列表或 None)；否则 (False, None)。"""
    maps = table["client"]["maps"]
    if path in maps:
        return True, maps[path]
    for pat, known in maps.items():
        if pat.startswith("**.") and (path == pat[3:] or path.endswith("." + pat[3:])):
            return True, known
    return False, None


def observe(client, table=None):
    """遍历 client.json：返回 (paths, map_keys, values)。
    paths：规范化路径集合（数组项记 "[]"，maps 里的对象的子键记 "*"）；map_keys：{(map 路径, 实际键)}；values：{(路径, 取值)}（只记 values 里登记的路径）。"""
    table = table or load()
    opaque = set(table["client"]["opaque"])
    value_paths = {p for v in table["client"]["values"] for p in v["paths"]}
    paths, map_keys, values = set(), set(), set()

    def walk(v, path):
        if path in opaque:
            return
        if isinstance(v, dict):
            is_map, _ = _map_rule(table, path) if path else (False, None)
            for k, x in v.items():
                if is_map:
                    map_keys.add((path, k))
                    p = path + ".*"
                else:
                    p = (path + "." + k) if path else k
                paths.add(p)
                walk(x, p)
        elif isinstance(v, list):
            for x in v:
                walk(x, path + "[]")
        elif path in value_paths and isinstance(v, (str, int, float)) and not isinstance(v, bool):
            values.add((path, str(v)))

    walk(client, "")
    return paths, map_keys, values


def unknown(client, table=None):
    """client.json 里没登记进功能表的路径 / map 键 / 取值（平台新增了字段却没登记）。返回说明文字列表。"""
    table = table or load()
    paths, map_keys, values = observe(client, table)
    known = set(table["client"]["keys"])
    out = ["client.json 路径 %s" % p for p in sorted(paths - known)]
    for mp, k in sorted(map_keys):
        _, names = _map_rule(table, mp)
        if names is not None and k not in names:
            out.append("client.json %s 的键 %r" % (mp, k))
    allowed = {}
    for v in table["client"]["values"]:
        for p in v["paths"]:
            allowed.setdefault(p, set()).update(v["known"])
    for p, val in sorted(values):
        if val not in allowed.get(p, ()):
            out.append("client.json %s 的取值 %r" % (p, val))
    return out


# ---------------------------------------------------------------- 逻辑层与 C# 插件用到的接口

def logic_names(sources):
    """逻辑层源码用到的 gfmod 接口名：gfmod.X / gfmod.sub.X、from gfmod import X、from gfmod.sub import X（只看名字，不执行）。"""
    names = set()
    for full in sources:
        try:
            with open(full, encoding="utf-8") as f:
                tree = ast.parse(f.read(), full)
        except (OSError, SyntaxError, ValueError):
            continue
        aliases = {}           # 局部名 -> gfmod 下的前缀（"" = gfmod 本身，"fx" = gfmod.fx）
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name == "gfmod" or a.name.startswith("gfmod."):
                        if a.asname:
                            aliases[a.asname] = a.name[len("gfmod"):].lstrip(".")
                        else:
                            aliases["gfmod"] = ""
            elif isinstance(node, ast.ImportFrom) and node.module and (node.module == "gfmod" or node.module.startswith("gfmod.")):
                sub = node.module[len("gfmod"):].lstrip(".")
                for a in node.names:
                    full = (sub + "." if sub else "") + a.name
                    names.add(full)
                    aliases[a.asname or a.name] = full
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            chain = []
            cur = node
            while isinstance(cur, ast.Attribute):
                chain.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name) and cur.id in aliases:
                parts = [p for p in aliases[cur.id].split(".") if p] + list(reversed(chain))
                for i in range(1, len(parts) + 1):
                    names.add(".".join(parts[:i]))
    return names


def api_refs(dll_paths):
    """C# 插件程序集引用的 GFMod.Api：返回 (引用的版本 "主.次" 或 None, {"类型::成员", "类型"})。"""
    from .dotnet_meta import Metadata, MetadataError
    ver, members = None, set()
    for p in dll_paths:
        try:
            with open(p, "rb") as f:
                m = Metadata(f.read())
            refs = m.assembly_refs()
        except (OSError, MetadataError):
            continue
        for name, v in refs:
            if name == "GFMod.Api":
                s = "%d.%d" % (v[0], v[1])
                ver = vmax(ver, s)
        members |= m.member_refs_of("GFMod.Api")
    return ver, members


# ---------------------------------------------------------------- 推算

def _feature_hits(table, client, meta, logic, api_ver, api_members):
    paths, map_keys, values = observe(client or {}, table)
    concrete = paths | {"%s.%s" % (mp, k) for mp, k in map_keys}
    hits = []
    for f in table["features"]:
        where, path, since = f["where"], f["path"], f["since"]
        if where == "client":
            ok = (path, str(f["value"])) in values if "value" in f else path in concrete
        elif where == "mod":
            ok = isinstance(meta, dict) and meta.get(path) not in (None, [], {}, "")
        elif where == "logic":
            ok = path in logic
        elif where == "api":
            ok = path in api_members
        else:
            ok = False
        if ok:
            hits.append((f, since))
    if api_ver:
        need = table["api"].get(api_ver)
        if need is None:      # 比表里任何一个都新的接口版本：按本 SDK 对应的加载器版本
            need = table["loader_version"] if version_key(api_ver) > max(version_key(k) for k in table["api"]) else table["floor"]
        hits.append(({"what": "C# 插件编译时引用的 GFMod.Api %s" % api_ver, "path": "GFMod.Api %s" % api_ver, "where": "api"}, need))
    return hits


def required(meta, client, logic=(), api_ver=None, api_members=(), table=None):
    """按 mod 实际用到的功能算出需要的最低加载器版本。返回 (版本, [(功能说明, 版本)] 按版本从高到低, 未登记的说明列表)。
    未登记的路径 / 取值按本 SDK 对应的加载器版本算（功能表漏登记时宁可要求更新的加载器）。"""
    table = table or load()
    need = table["floor"]
    reasons = []
    for f, since in _feature_hits(table, client, meta, set(logic), api_ver, set(api_members)):
        reasons.append(("%s（%s）" % (f.get("what") or f["path"], f["path"]), since))
        need = vmax(need, since)
    bad = unknown(client or {}, table)
    if bad:
        need = vmax(need, table["loader_version"])
        reasons += [("未登记进功能表的 " + b, table["loader_version"]) for b in bad]
    reasons.sort(key=lambda r: version_key(r[1]), reverse=True)
    return need, reasons, bad


def check_declared(meta, need, reasons, where="mod.json"):
    """作者在 mod.json 写的 min_loader（顶层，或旧写法 csharp.min_loader）：写得更高用作者的；写低了报错并列出要求更高版本的功能。返回最终的版本。"""
    declared = []
    top = meta.get("min_loader")
    if top is not None:
        if not isinstance(top, str) or not VERSION_RE.match(top):
            raise BuildError("%s: min_loader 必须是点分数字版本，如 \"%s\"，实际为 %r" % (where, loader_version(), top))
        declared.append(("min_loader", top))
    cs = meta.get("csharp")
    if isinstance(cs, dict) and cs.get("min_loader") is not None:
        declared.append(("csharp.min_loader", cs["min_loader"]))
    final = need
    for key, v in declared:
        if version_key(v) < version_key(need):
            hi = [r for r in reasons if version_key(r[1]) > version_key(v)]
            raise BuildError("%s: %s 写的是 %s，但这个 mod 用到的功能至少需要加载器 %s（删掉 %s 让 SDK 自动推算，或写到 %s 以上）：\n%s"
                             % (where, key, v, need, key, need, "\n".join("  %s 需要 %s" % (w, s) for w, s in hi[:20])))
        final = vmax(final, v)
    return final


def strict():
    return os.environ.get(STRICT_ENV, "") not in ("", "0")


def for_build_dir(mod_dir):
    """构建产物目录需要的最低加载器版本（gfmod pack 用）：产物 mod.json 顶层的 min_loader 与按产物重新推算的取高（旧 SDK 打的产物没有顶层 min_loader）。"""
    with open(os.path.join(mod_dir, "mod.json"), encoding="utf-8") as f:
        meta = json.load(f)
    client = {}
    cp = os.path.join(mod_dir, "client.json")
    if os.path.isfile(cp):
        with open(cp, encoding="utf-8") as f:
            client = json.load(f)
    cs = meta.get("csharp") if isinstance(meta.get("csharp"), dict) else None
    dlls = [os.path.join(mod_dir, "csharp", a) for a in (cs or {}).get("assemblies") or []]
    api_ver, members = api_refs([d for d in dlls if os.path.isfile(d)])
    need, _, _ = required(meta, client, (), api_ver, members)
    return vmax(need, meta.get("min_loader"), (cs or {}).get("min_loader"))


def table_digest(table=None):
    """快照用：功能表去掉 loader_version 与说明文字后的规范化内容的 sha256。功能 / 已知键 / 取值 / 接口表任何变化都会改变它。"""
    import hashlib
    t = dict(table or load())
    for k in ("loader_version", "_doc"):
        t.pop(k, None)
    t["features"] = sorted(({k: v for k, v in f.items() if k != "what"} for f in t["features"]), key=lambda f: json.dumps(f, sort_keys=True))
    c = dict(t["client"])
    c["keys"] = sorted(c["keys"])
    c["values"] = sorted(({"paths": sorted(v["paths"]), "known": sorted(v["known"])} for v in c["values"]), key=lambda v: json.dumps(v, sort_keys=True))
    c["maps"] = {k: (sorted(v) if isinstance(v, list) else v) for k, v in c["maps"].items()}
    t["client"] = c
    return hashlib.sha256(json.dumps(t, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
