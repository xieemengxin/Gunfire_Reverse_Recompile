"""把 mod 源码目录编译成可分发的 mod 文件夹。"""
import hashlib
import json
import os
import re
import shutil
import tempfile

from . import mesh
from . import game_ids
from .errors import BuildError
from .extract import DeclarationError, read_declarations

__all__ = ["BuildError", "WEAPON_SID_RANGE", "ATTACK_SID_RANGE", "SKILL_SID_RANGE", "MONSTER_SID_RANGE", "HERO_SID_RANGE", "MONSTER_MODEL_OFFSET", "LEVEL_ID_RANGE", "MAP_ID_RANGE", "ID_RE", "build",
           "load_mod_json"]

# 客户端按 1001 <= id <= 1999 判断是不是武器，所以只能用这个范围；是否与游戏现有武器冲突在加载时检查
WEAPON_SID_RANGE = (1001, 1999)
BASE_WEAPON_SID = 1202        # 原版唯一的基础武器（初始武器位）：熔炉
ATTACK_SID_RANGE = (9000, 9999)
# @skill（从零写的主动技能）：与 @attack 共用技能号，号段内 9001 起（见 skillspec.SKILL_SID_MIN）
SKILL_SID_RANGE = (9001, 9999)
# 逻辑层英雄 SID 在网络里是 2 字节；官方英雄 201–223，mod 英雄取 500–999（加载器 ModScanner、运行时 _hero 同值）
HERO_SID_RANGE = (500, 999)
# 游戏现有怪物实例 SID 最大 39992；mod 怪物 SID 取 40010–49999，沿用 base 的 DataSID（种类编号），所以只要求 SID 不冲突
MONSTER_SID_RANGE = (40010, 49999)
# 游戏现有关 id 首位只有 1、7、9；第 2 位是幕号，百位是游戏类型。mod 关用首位 8：8 幕 x x 类型 x x
LEVEL_ID_RANGE = (8000000, 8999999)
# mod 自带的地图号：7 位（经 4 字节字段发给客户端），原版地图号首位只有 1、2、9，场景包名 data<地图号> 也都在这三类里，所以取首位 8
MAP_ID_RANGE = (8000000, 8999999)
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")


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
    if "name" not in meta:
        meta["name"] = mid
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
    ranges = {"weapon": ("武器", WEAPON_SID_RANGE), "attack": ("攻击技能", ATTACK_SID_RANGE), "skill": ("主动技能", SKILL_SID_RANGE),
              "patch_weapon": ("武器", WEAPON_SID_RANGE), "hero": ("英雄", HERO_SID_RANGE), "monster": ("怪物", MONSTER_SID_RANGE),
              "level": ("关卡", LEVEL_ID_RANGE), "game_map": ("地图", MAP_ID_RANGE)}
    seen = {"weapon": {}, "attack": {}, "hero": {}, "monster": {}, "level": {}, "game_map": {}}
    seen["skill"] = seen["attack"]        # @skill 与 @attack 共用技能号：两边不能重号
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
        label, (lo, hi) = ranges[d["kind"]]
        where = "%s:%s" % (d["path"], d["lineno"])
        if not _is_int(d["sid"]):
            raise DeclarationError(d["path"], d["lineno"], "%s必须是整数" % {"level": "关 id", "game_map": "地图号"}.get(d["kind"], "sid"))
        what = {"level": "关 id", "game_map": "地图号"}.get(d["kind"], "sid")
        if not lo <= d["sid"] <= hi:
            raise DeclarationError(d["path"], d["lineno"],
                                   "%s %d 超出%s区间 [%d, %d]" % (what, d["sid"], label, lo, hi))
        if d["kind"] == "patch_weapon":
            continue        # 同一 mod 内可对同一 sid 写多个 patch，按声明顺序叠加
        if d["kind"] in ("skill", "attack"):
            occupied = game_ids.skill_sids()
            if occupied is None:
                raise BuildError("缺少游戏已占用技能号清单 %s（python3 -m gfmod_sdk.game_ids --src <反编译目录>/clientlogic 生成）" % game_ids.DATA_PATH)
            if d["sid"] in occupied:
                raise DeclarationError(d["path"], d["lineno"], "技能号 %d 已被游戏占用（游戏的 g_PerformPath / 技能模块里有它），请换一个空号" % d["sid"])
        if d["kind"] not in ("level", "game_map", "skill") and not _is_int(d["base"]):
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
    by_sid = {d["sid"]: d for d in decls if d["kind"] == "weapon"}
    for d in decls:
        if d["kind"] == "weapon" and d.get("inscribable"):
            # 基础武器（初始武器位）带铭刻：base 链必须通到 1202（原版唯一的基础武器），中途的 mod 武器也要是基础武器
            cur, hops = d, 0
            while cur is not None and cur["base"] in by_sid and hops < 64:
                cur, hops = by_sid[cur["base"]], hops + 1
            if cur is None or cur["base"] != BASE_WEAPON_SID:
                raise DeclarationError(d["path"], d["lineno"],
                                       "weapon %d 声明了 inscribable，但它的 base 链没有通到 %d（只有基础武器能这样用）" % (d["sid"], BASE_WEAPON_SID))
    _check_extra_skills(decls)
    _check_modes(decls)
    _check_resources(decls)
    for d in decls:
        if d["kind"] == "patch_weapon" and d["sid"] in seen["weapon"]:
            raise DeclarationError(d["path"], d["lineno"],
                                   "sid %d 是本 mod 新增的武器（另一处在 %s），新增的武器直接在它自己的声明里写，不用 patch_weapon"
                                   % (d["sid"], seen["weapon"][d["sid"]]))


def _check_extra_skills(decls):
    """英雄的 extra_skills 只能是 @skill（非生涯类型，按键与技能栏由加载器负责）。引用本 mod 的 @attack 直接报错（生涯类型的 MAIN 技能会在客户端抢 E 位）；
    引用本 mod 的 @skill 时，没写键就取它的 key。引用别的 mod 的技能只能在加载时核对（键缺省也由加载器按那个 @skill 补）。"""
    skills = {d["sid"]: d for d in decls if d["kind"] == "skill"}
    attacks = {d["sid"]: d for d in decls if d["kind"] == "attack"}
    for d in decls:
        if d["kind"] != "hero":
            continue
        keys = {}
        for one in d["extra_skills"]:
            sid = one["skill"]
            if sid in attacks:
                raise DeclarationError(d["path"], d["lineno"],
                                       "extra_skills 里的 %d 是 @attack 派生的技能：额外技能只能用 @skill 声明（@attack 派生的技能请放进 skills= 的槽位）" % sid)
            if one["key"] is None and sid in skills:
                one["key"] = skills[sid]["key"]
                if one["key"] is None:
                    raise DeclarationError(d["path"], d["lineno"], "extra_skills 里的 %d 没有按键（在这里写 \"key\"，或给它的 @skill 写 key=）" % sid)
            key = one["key"]
            if key is not None:
                if key in keys:
                    raise DeclarationError(d["path"], d["lineno"], "extra_skills 的键 %r 重复（技能 %d 与 %d）" % (key, keys[key], sid))
                keys[key] = sid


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


def _check_modes(decls):
    """形态引用的技能（enter、keys）若在本 mod，必须是 @skill；英雄的 modes 必须是本 mod 声明的形态，keys 里的技能同理。"""
    skills = {d["sid"] for d in decls if d["kind"] == "skill"}
    attacks = {d["sid"] for d in decls if d["kind"] == "attack"}
    modes = {d["sid"]: d for d in decls if d["kind"] == "mode"}
    enters = {}
    for d in modes.values():
        for sid in [d["enter"]] + [b["skill"] for b in d["keys"].values()]:
            if sid in attacks:
                raise DeclarationError(d["path"], d["lineno"], "mode %s 引用的 %d 是 @attack 派生的技能，形态只能用 @skill" % (d["sid"], sid))
        if d["enter"] in enters:
            raise DeclarationError(d["path"], d["lineno"], "技能 %d 已经是形态 %s 的 enter 技能" % (d["enter"], enters[d["enter"]]))
        enters[d["enter"]] = d["sid"]
    for d in decls:
        if d["kind"] != "hero":
            continue
        for m in d["modes"]:
            if m not in modes:
                raise DeclarationError(d["path"], d["lineno"], "hero %d 的形态 %r 没有在本 mod 里用 @mode 声明" % (d["sid"], m))
        for k, b in d["keys"].items():
            if b["skill"] is not None and b["skill"] in attacks:
                raise DeclarationError(d["path"], d["lineno"], "hero %d 的键 %s 绑的 %d 是 @attack 派生的技能，只能用 @skill" % (d["sid"], k, b["skill"]))
        extra_keys = {o["key"] for o in d["extra_skills"] if o["key"]}
        both = sorted(extra_keys & set(d["keys"]))
        if both:
            raise DeclarationError(d["path"], d["lineno"], "hero %d 的键 %s 同时出现在 extra_skills 和 keys 里" % (d["sid"], "、".join(both)))


def _collect_skill_icons(src_dir, decls):
    """@skill 的图标（mod 目录里的 PNG）原样带进产物。"""
    out = set()
    for d in decls:
        if d["kind"] != "skill" or d["icon"] is None:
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
    """
    b = doc.get("bundle")
    if b is None:
        return None
    if not isinstance(b, dict):
        raise _ModelError("%s 的 bundle 必须是字典" % where)
    unknown = sorted(set(b) - {"file", "animations", "prefabs"})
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
    unknown = sorted(set(doc) - {"format", "motion", "icon", "materials", "textures", "meshes", "mesh_origins", "bundle", "nodes", "locators"})
    if unknown:
        raise _ModelError("%s 里有不认识的键: %s" % (where, ", ".join(unknown)))
    if not _is_int(doc.get("format")) or doc["format"] != MODEL_FORMAT:
        raise _ModelError("%s 的 format 必须是 %d，实际为 %r" % (where, MODEL_FORMAT, doc.get("format")))
    motion = doc.get("motion")
    lo, hi = MOTION_RANGES[kind]
    if not _is_int(motion) or not lo <= motion <= hi:
        raise _ModelError("%s 的 motion 必须是 %d-%d 的整数（沿用哪个原版%s的动作），实际为 %r"
                          % (where, lo, hi, "外形号" if kind == "weapon" else "怪物模型号", motion))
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
    return result, files, generated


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


def build(src_dir, out_dir, compile_file=None):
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
    assets = sorted(set(assets) | set(_collect_levels(src_dir, decls)) | set(_collect_skill_icons(src_dir, decls)))
    map_products = _build_maps(src_dir, decls)
    final_meta = dict(meta)
    final_meta["modules"] = modules
    final_meta["gfmod"] = 1
    client = {
        "attacks": [
            {"sid": d["sid"], "base": d["base"], "name": d["name"]}
            for d in sorted((d for d in decls if d["kind"] == "attack"), key=lambda d: d["sid"])
        ],
        "patches": [
            {"sid": d["sid"], "name": d["name"], "desc": d["desc"],
             "skills": {str(k): d["skills"][k] for k in sorted(d["skills"])}, "effects": d["effects"]}
            for d in sorted((d for d in decls if d["kind"] == "patch_weapon"),
                            key=lambda d: (d["sid"], d["rel"], d["lineno"]))
        ],
        "weapons": [
            {"sid": d["sid"], "base": d["base"], "name": d["name"], "desc": d["desc"],
             "skills": {str(k): d["skills"][k] for k in sorted(d["skills"])},
             "effects": d["effects"], "model": d.get("model_data"),
             **({"inscribable": True} if d.get("inscribable") else {})}
            for d in sorted((d for d in decls if d["kind"] == "weapon"), key=lambda d: d["sid"])
        ],
        "monsters": [
            # shape：模型号。声明了 model 的怪物是 sid + 10000（自己的），否则取 Config.m_Shape（可为 null，沿用 base 的）
            {"sid": d["sid"], "base": d["base"], "name": d["name"],
             "shape": d["sid"] + MONSTER_MODEL_OFFSET if d.get("model") else d["shape"], "model": d.get("model_data")}
            for d in sorted((d for d in decls if d["kind"] == "monster"), key=lambda d: d["sid"])
        ],
        "acts": [
            {"id": d["sid"], "after": d["after"], "like": d["like"], "name": d["name"]}
            for d in decls if d["kind"] == "act"
        ],
        "levels": [
            {"id": d["sid"], "like": d["like"], "layer": d["layer"] if d["layer"] is not None else d["sid"] // 100000 % 10, "name": d["name"]}
            for d in sorted((d for d in decls if d["kind"] == "level"), key=lambda d: d["sid"])
        ],
    }
    heroes = [
        {"sid": d["sid"], "base": d["base"], "name": d["name"], "desc": d["desc"],
         "skills": {k: d["skills"][k] for k in sorted(d["skills"])}, "start_weapon": d["start_weapon"],
         "extra_skills": d["extra_skills"], **({"modes": d["modes"]} if d["modes"] else {}), **({"keys": d["keys"]} if d["keys"] else {})}
        for d in sorted((d for d in decls if d["kind"] == "hero"), key=lambda d: d["sid"])
    ]
    skills = [
        # 客户端那一半：节点图（种类、固定参数、蓄力区间、表现）、按键、冷却、图标。逻辑层回调（Hit 等）不进 client.json
        {"sid": d["sid"], "key": d["key"], "name": d["name"], "desc": d["desc"], "icon": d["icon"], "cooldown": d["cooldown"],
         "hold": d["hold"], "charge_time": d["charge_time"], "charges": d["charges"], "interval": d["interval"],
         **({"cost": {k: (-1 if v == "full" else v) for k, v in d["cost"].items()}} if d["cost"] else {}),
         **({"aim": d["aim"]} if d["aim"] else {}),
         "blocking": d["blocking"], "cancel_by": d["cancel_by"], "hold_move_scale": d["hold_move_scale"],
         "forbid_rule": d["forbid_rule"], "show": d["show"],
         "nodes": [{"index": n["index"], "name": n["name"], "kind": n["kind"], "params": n["params"], "charge": n["charge"], "show": n["show"]}
                   for n in d["nodes"]]}
        for d in sorted((d for d in decls if d["kind"] == "skill"), key=lambda d: d["sid"])
    ]
    if skills:                             # 没有 @skill 的 mod 的 client.json 保持不变
        client["skills"] = skills
    modes = [{"id": d["sid"], "enter": d["enter"], "exit_key": d["exit_key"], "keys": d["keys"], "forbid": d["forbid"], "show": d["show"]}
             for d in sorted((d for d in decls if d["kind"] == "mode"), key=lambda d: d["sid"])]
    if modes:
        client["modes"] = modes
    resources = [{"id": d["sid"], "max": d["max"], "name": d["name"], "only_in_mode": d["only_in_mode"]}
                 for d in sorted((d for d in decls if d["kind"] == "resource"), key=lambda d: d["sid"])]
    if resources:
        client["resources"] = resources
    if heroes:                             # 没有英雄的 mod 的 client.json 保持不变
        client["heroes"] = heroes
    if map_products:                       # 没有地图的 mod 的 client.json 保持不变
        client["maps"] = [map_products[k]["client"] for k in sorted(map_products)]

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
