"""mod 自带地图的打包：读地图目录（map.json 等），生成逻辑层原生数据的 FLS 包、mapinfo、运行时清单，并带上客户端的两个资源包。
产物布局与 client.json 里的 "maps" 项见 modkit/docs/map_format.md。
"""
import hashlib
import json
import os
import sys

from .errors import BuildError
from .extract import DeclarationError

MAP_ID_RANGE = (8000000, 8999999)
MAP_FORMAT = 1
BUNDLE_PREFIX_MAGIC = bytes.fromhex("7c6d7972277a73783f")   # 游戏自己的资源包前 9 字节恒为此魔数，随后 41 字节任意
BUNDLE_PREFIX_LEN = 50


def _gfmaps():
    here = os.path.dirname(os.path.abspath(__file__))
    maps_dir = os.path.normpath(os.path.join(here, "..", "..", "maps"))
    tools_dir = os.path.normpath(os.path.join(here, "..", "..", "..", "tools"))
    for d in (maps_dir, tools_dir):
        if os.path.isdir(d) and d not in sys.path:
            sys.path.insert(0, d)
    try:
        from gfmaps import build_map, flspack
    except ImportError as e:
        raise BuildError("无法加载地图生成工具（%s）。它在仓库的 modkit/maps/gfmaps，依赖 numpy 与 tools/fls0_repack.py" % e)
    return build_map, flspack


def _bundle_prefix(data):
    # 50 字节：9 字节魔数 + 41 字节由内容派生的填充（游戏只是跳过这 50 字节）
    pad = hashlib.sha256(data).digest() + hashlib.sha256(data[::-1]).digest()
    return BUNDLE_PREFIX_MAGIC + pad[:BUNDLE_PREFIX_LEN - len(BUNDLE_PREFIX_MAGIC)]


def prefab_paths(map_id, areas):
    """客户端预制体的资源路径（与场景里 ScenePrefabComponent.PrefabPath 一致），资源包里的地址是它们的小写。"""
    return (["Res/ArtMapRootPrefab/%d/Area%d" % (map_id, a) for a in areas]
            + ["Res/MapRootPrefab/%d/AirWall/AirWall" % map_id, "Res/SceneEffects/%d/EffectRoot" % map_id])


def _inside(base, rel, what):
    if not isinstance(rel, str) or not rel or os.path.isabs(rel) or rel.startswith(("/", "\\")):
        raise BuildError("%s 必须是相对路径: %r" % (what, rel))
    norm = os.path.normpath(rel).replace(os.sep, "/")
    if norm == ".." or norm.startswith("../") or norm == ".":
        raise BuildError("%s 不能超出地图目录: %s" % (what, rel))
    real_base = os.path.realpath(base)
    real = os.path.realpath(os.path.join(base, norm))
    if real != real_base and not real.startswith(real_base + os.sep):
        raise BuildError("%s 不能超出地图目录: %s" % (what, rel))
    return norm


def load_map_source(map_dir):
    """读 map.json：返回 (描述 dict, MapSpec)。格式错误抛 BuildError。"""
    build_map, _ = _gfmaps()
    path = os.path.join(map_dir, "map.json")
    try:
        with open(path, encoding="utf-8") as f:
            desc = json.load(f)
    except FileNotFoundError:
        raise BuildError("找不到地图描述 %s" % path)
    except (ValueError, OSError) as e:
        raise BuildError("无法读取 %s: %s" % (path, e))
    if not isinstance(desc, dict):
        raise BuildError("%s 必须是 JSON 对象" % path)
    if desc.get("format", MAP_FORMAT) != MAP_FORMAT:
        raise BuildError("%s 的 format 必须是 %d" % (path, MAP_FORMAT))
    unknown = sorted(set(desc) - {"format", "name", "like", "areas", "walkable", "boxes", "meshes", "visuals", "materials", "nav", "prebuilt", "scene", "client", "levelinfo"})
    if unknown:
        raise BuildError("%s 里有不认识的键: %s" % (path, ", ".join(unknown)))
    try:
        spec = build_map.MapSpec(desc, map_dir)
    except build_map.MapError as e:
        raise BuildError("%s: %s" % (path, e))
    return desc, spec


def build_map_product(src_dir, decl):
    """为一个 game_map 声明生成产物。返回 {"files": {产物内相对路径: 字节}, "client": client.json 里的项, "spec": MapSpec, "nav": NavMesh, "areas": [...]}。"""
    from .build import _is_int
    build_map, flspack = _gfmaps()
    mid = decl["sid"]
    where = (decl["path"], decl["lineno"])
    lo, hi = MAP_ID_RANGE
    if not lo <= mid <= hi:
        raise DeclarationError(*where, "地图号 %d 超出 mod 地图区间 [%d, %d]" % (mid, lo, hi))
    try:
        rel = _inside(src_dir, decl["dir"], "game_map 的 dir")
    except BuildError as e:
        raise DeclarationError(*where, str(e))
    map_dir = os.path.join(src_dir, rel)
    if not os.path.isdir(map_dir):
        raise DeclarationError(*where, "地图目录不存在: %s" % decl["dir"])
    try:
        desc, spec = load_map_source(map_dir)
    except BuildError as e:
        raise DeclarationError(*where, str(e))
    like = desc.get("like")
    if not _is_int(like) or like <= 0:
        raise DeclarationError(*where, "%s/map.json 的 like 必须是一张原版地图的地图号（客户端各表克隆它的行）" % rel)
    name = desc.get("name", {})
    if isinstance(name, str):
        name = {"default": name}
    if not isinstance(name, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in name.items()):
        raise DeclarationError(*where, "%s/map.json 的 name 必须是 str 或 {语言: 文本}" % rel)

    try:
        files = build_map.build_map(spec, mid)
        from gfmaps.navmesh import NavMesh
        nm = NavMesh.from_bytes(files["%d.map3dnavmesh" % mid])
    except build_map.MapError as e:
        raise DeclarationError(*where, "地图 %d 的逻辑层数据生成失败: %s" % (mid, e))
    entries = sorted(files)
    pack_bytes = flspack.pack(files)
    fp = hashlib.sha1(b"".join(n.encode() + b"\0" + files[n] for n in entries)).hexdigest()[:8]
    pack_name = "logic.%s" % fp

    info_path = os.path.join(map_dir, "mapinfo.json")
    if os.path.isfile(info_path):
        try:
            with open(info_path, encoding="utf-8") as f:
                mapinfo = json.load(f)
        except (ValueError, OSError) as e:
            raise DeclarationError(*where, "无法读取 %s/mapinfo.json: %s" % (rel, e))
        if not isinstance(mapinfo, dict):
            raise DeclarationError(*where, "%s/mapinfo.json 必须是 JSON 对象" % rel)
    else:
        mapinfo = build_map.default_mapinfo(spec, nm)

    client_cfg = desc.get("client") or {}
    if not isinstance(client_cfg, dict) or set(client_cfg) - {"scene", "assets"}:
        raise DeclarationError(*where, "%s/map.json 的 client 只能有 scene、assets 两项（Unity 工具打出的包的路径）" % rel)
    bundles = {}
    for key, default in (("scene", "client/scene.bundle"), ("assets", "client/assets.bundle")):
        try:
            norm = _inside(map_dir, client_cfg.get(key, default), "client.%s" % key)
        except BuildError as e:
            raise DeclarationError(*where, str(e))
        full = os.path.join(map_dir, norm)
        if not os.path.isfile(full):
            raise DeclarationError(*where, "缺少客户端%s包 %s/%s：用 Unity 工具生成（modkit/unity/README.md「地图」一节）" % (
                "场景" if key == "scene" else "资源", rel, norm))
        with open(full, "rb") as f:
            data = f.read()
        if not data.startswith(b"UnityFS"):
            raise DeclarationError(*where, "%s/%s 不是 Unity 资源包（缺少 UnityFS 魔数）" % (rel, norm))
        bundles[key] = data

    base = "maps/%d" % mid
    # 游戏用 LoadFromFileAsync(路径, 0, 50) 加载场景包（偏移 50：原版包都带 50 字节前缀），所以场景包要补上同样长度的前缀
    scene_file = _bundle_prefix(bundles["scene"]) + bundles["scene"]
    assert len(scene_file) == len(bundles["scene"]) + BUNDLE_PREFIX_LEN
    manifest = {"format": MAP_FORMAT, "id": mid, "areas": list(spec.areas), "like": like, "pack": pack_name,
                "entries": entries, "mapinfo": "mapinfo.json"}
    out = {
        base + "/" + pack_name + ".fls": pack_bytes,
        base + "/map.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        base + "/mapinfo.json": (json.dumps(mapinfo, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        base + "/scene.bundle": scene_file,
        base + "/assets.bundle": bundles["assets"],
    }
    client = {"id": mid, "like": like, "name": name, "areas": list(spec.areas),
              "scene": base + "/scene.bundle", "assets": base + "/assets.bundle", "prefabs": prefab_paths(mid, spec.areas)}
    return {"files": out, "client": client, "spec": spec, "nav": nm, "areas": list(spec.areas)}


# ---- 线路里的坐标是否落在可行走区域 ----

def _points(line):
    """线路 JSON 里要求落在导航网格上的坐标：(说明, [x, y, z])。"""
    for i, b in enumerate(line.get("bornpos") or []):
        yield "bornpos[%d]" % i, b.get("Pos")
    for i, b in enumerate(line.get("relifepos") or []):
        yield "relifepos[%d]" % i, b.get("Pos")
    spawns = line.get("monsterspawn") or []
    if isinstance(spawns, dict):
        spawns = list(spawns.values())
    for s in spawns:
        for j, p in enumerate(s.get("SpawnPos") or []):
            yield "monsterspawn[Index=%s].SpawnPos[%d]" % (s.get("Index"), j), p
    npcs = line.get("scenenpc") or {}
    for key in ("npc", "transfer"):
        for i, n in enumerate(npcs.get(key) or []):
            yield "scenenpc.%s[%d]" % (key, i), n.get("Pos")


def check_line_points(product, line, line_name):
    """线路里的出生点、刷怪点、NPC / 传送位置都必须落在这张地图的导航网格上（xz 在多边形里，y 与地面相差不超过 1m）。返回问题列表。"""
    build_map, _ = _gfmaps()
    q = build_map.NavQuery(product["nav"])
    spec = product["spec"]
    floor_y = spec.floor_y
    if floor_y is None:                      # 烘焙导航：多边形有高低，按点所在多边形的高度判断
        from gfmaps import navgraph
        polys, _ = navgraph.build_graph(product["nav"])
    bad = []
    for what, pos in _points(line):
        if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in pos)):
            bad.append("%s 的坐标格式不对: %r" % (what, pos))
        elif floor_y is None:
            if navgraph.find_poly(polys, pos[0], pos[1], pos[2], 1.0) is None:
                bad.append("%s = (%.2f, %.2f, %.2f) 不在可行走区域里（xz 在多边形内且高度相差不超过 1m）" % (what, pos[0], pos[1], pos[2]))
        elif q.poly_at(pos[0], pos[2]) is None:
            bad.append("%s = (%.2f, %.2f, %.2f) 不在可行走区域里" % (what, pos[0], pos[1], pos[2]))
        elif abs(pos[1] - floor_y) > 1.0:
            bad.append("%s 的高度 %.2f 离地面 %.2f 超过 1m" % (what, pos[1], floor_y))
    return ["%s: %s" % (line_name, b) for b in bad]
