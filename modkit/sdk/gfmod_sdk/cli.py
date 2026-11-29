import argparse
import json
import os
import shutil
import sys

from .build import ID_RE, build, load_mod_json
from .errors import BuildError
from .extract import DeclarationError
from .export_level import export_level

_MOD_JSON = '''{
  "id": "%(id)s",
  "name": "%(id)s",
  "version": "0.1.0",
  "requires": []
}
'''

_GUNS = '''from gfmod import weapon


@weapon(sid=1901, base=1002,
        name={"SimpleCN": "试作一型", "English": "Prototype I"},
        desc={"SimpleCN": "示例武器", "English": "Example weapon"})
class Prototype1:
    m_ItemAttr = {'Att': 20000}
'''


def _fail(msg):
    print(msg, file=sys.stderr)
    return 1


def cmd_new(args):
    if not ID_RE.match(args.id):
        return _fail("错误: id 必须匹配 ^[a-z][a-z0-9_]*$: %r" % args.id)
    target = args.dir or args.id
    if os.path.exists(target) and (not os.path.isdir(target) or os.listdir(target)):
        return _fail("错误: 目录已存在且非空: %s" % target)
    os.makedirs(os.path.join(target, "logic"), exist_ok=True)
    with open(os.path.join(target, "mod.json"), "w", encoding="utf-8") as f:
        f.write(_MOD_JSON % {"id": args.id})
    with open(os.path.join(target, "logic", "guns.py"), "w", encoding="utf-8") as f:
        f.write(_GUNS)
    print("已创建 %s" % target)
    return 0


def cmd_build(args):
    src = args.src_dir
    out = args.out or os.path.join(src, "build")
    try:
        meta = build(src, out)
        with open(os.path.join(out, meta["id"], "client.json"), encoding="utf-8") as f:
            client = json.load(f)
        sids = [w["sid"] for w in client["weapons"]]
        skill_sids = [a["sid"] for a in client["attacks"]]
        new_skills = [k["sid"] for k in client.get("skills", [])]
        modes = [m["id"] for m in client.get("modes", [])]
        resources = [r["id"] for r in client.get("resources", [])]
        patched = sorted({p["sid"] for p in client["patches"]})
        heroes = [h["sid"] for h in client.get("heroes", [])]
        monsters = [m["sid"] for m in client.get("monsters", [])]
        levels = [lv["id"] for lv in client.get("levels", [])]
        game_maps = [m["id"] for m in client.get("maps", [])]
    except (DeclarationError, BuildError) as e:
        return _fail(str(e))
    print("产物: %s" % os.path.join(out, meta["id"]))
    print("武器 sid: %s" % (", ".join(str(s) for s in sids) or "(无)"))
    if skill_sids:
        print("技能 sid: %s" % ", ".join(str(s) for s in skill_sids))
    if new_skills:
        print("主动技能 sid: %s" % ", ".join(str(s) for s in new_skills))
    if modes:
        print("形态: %s" % ", ".join(modes))
    if resources:
        print("资源: %s" % ", ".join(resources))
    if patched:
        print("修改武器 sid: %s" % ", ".join(str(s) for s in patched))
    if heroes:
        print("英雄 sid: %s" % ", ".join(str(s) for s in heroes))
    if monsters:
        print("怪物 sid: %s" % ", ".join(str(s) for s in monsters))
    if levels:
        print("关卡 id: %s" % ", ".join(str(s) for s in levels))
    if game_maps:
        print("地图号: %s" % ", ".join(str(s) for s in game_maps))
    return 0


def cmd_build_map(args):
    """只生成地图的逻辑层数据（pxsc / 导航 / 掩体点），并打印自检报告。用来调地图描述，不需要 mod 目录。
    --prebuilt：把 pxsc 与导航存成地图目录里的预构建文件。"""
    from .mapbuild import MAP_ID_RANGE, _gfmaps, load_map_source
    if not args.out and not args.prebuilt:
        return _fail("错误: 需要 -o <输出目录> 或 --prebuilt")
    try:
        build_map, _ = _gfmaps()
        _, spec = load_map_source(args.map_dir)
        if args.prebuilt:
            if not spec.prebuilt:
                return _fail("错误: map.json 没有 prebuilt（预构建文件所在的相对目录）")
            data = build_map.write_prebuilt(spec, args.id, args.game_dir)
            d = os.path.join(args.map_dir, spec.prebuilt)
            os.makedirs(d, exist_ok=True)
            for name, b in data.items():
                with open(os.path.join(d, name), "wb") as f:
                    f.write(b)
            print("已写入预构建文件 %s：%s" % (d, ", ".join(sorted(data))))
            spec.prebuilt = None            # 下面的自检用刚生成的（等价于重新走一遍预构建读取，更严：这里直接用真实结果）
            files = {"%s.pxsc" % args.id: data[build_map.PREBUILT_PXSC], "%s.map3dnavmesh" % args.id: data[build_map.PREBUILT_NAV],
                     "%s.hidepos" % args.id: build_map.build_hidepos(spec, args.id)}
        else:
            files = build_map.build_map(spec, args.id, args.game_dir)
        report = build_map.verify(files, spec, args.id)
    except BuildError as e:
        return _fail("错误: %s" % e)
    except ValueError as e:                  # MapError 是 ValueError 的子类
        return _fail("错误: %s" % e)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        for name, data in files.items():
            with open(os.path.join(args.out, name), "wb") as f:
                f.write(data)
        print("已生成 %s：%s" % (args.out, ", ".join(sorted(files))))
    print("导航：%d 个瓦片、%d 个多边形，连通块 %d" % (report["tiles"], report["polys"], report["components"]))
    for w in report["warnings"]:
        print("警告: %s" % w)
    if not MAP_ID_RANGE[0] <= args.id <= MAP_ID_RANGE[1]:
        print("警告: 地图号 %d 不在 mod 地图区间 %r 内" % (args.id, MAP_ID_RANGE))
    return 0


def cmd_install(args):
    built = args.built_mod_dir
    bepinex = os.path.join(args.game_dir, "BepInEx")
    if not os.path.isdir(bepinex):
        return _fail("错误: 找不到 %s" % bepinex)
    try:
        meta = load_mod_json(built)
    except BuildError as e:
        return _fail(str(e))
    dest = os.path.join(bepinex, "mods", meta["id"])
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copytree(built, dest)
    print("已安装到 %s" % dest)
    return 0


def _load_gfassets(what="weapon"):
    """gfassets 在仓库的 modkit/assets 下，且依赖 UnityPy；只在导出时才导入。what 是 "weapon" 或 "monster"，返回 (gfassets 里对应的导出模块, paths)。"""
    here = os.path.dirname(os.path.abspath(__file__))
    assets_dir = os.path.normpath(os.path.join(here, "..", "..", "assets"))
    if os.path.isdir(os.path.join(assets_dir, "gfassets")) and assets_dir not in sys.path:
        sys.path.insert(0, assets_dir)
    try:
        from gfassets import export_monster, export_weapon, paths
    except ImportError as e:
        raise BuildError("无法加载导出工具（%s）。导出需要仓库里的 modkit/assets/gfassets 和 UnityPy，"
                         "请先安装: pip install UnityPy" % e)
    return {"weapon": export_weapon, "monster": export_monster}[what], paths


def cmd_export(args):
    out = args.output
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        return _fail("错误: 目录已存在且非空: %s" % out)
    try:
        exporter, paths = _load_gfassets(args.what)
    except BuildError as e:
        return _fail("错误: %s" % e)
    rc = exporter.run(str(args.model), out, paths.INDEX_PATH, paths.CACHE_DIR)
    if rc == 0:
        print("模型目录: %s（改里面的图片，然后在 @%s 里声明 model=\"<该目录相对 mod 根的路径>\"）" % (out, args.what))
    return rc


def cmd_export_level(args):
    out = args.output
    try:
        info = export_level(args.level, out, args.extracted)
    except BuildError as e:
        return _fail("错误: %s" % e)
    print("已导出到 %s：线路 %d 个%s，地图 %d" % (out, info["lines"], "、levelinfo" if info["info"] else "", info["map"]))
    print("level_example.py 是可直接改的 level(...) 声明样例（把它放进 logic/ 下，线路与 levelinfo 放在 mod 目录里）")
    return 0


def cmd_game_ids(args):
    from . import game_ids
    try:
        game_ids.main(["--src", args.src])
    except (OSError, ValueError) as e:
        return _fail(str(e))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="gfmod", description="gfmod 打包工具")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    n = sub.add_parser("new", help="生成 mod 骨架")
    n.add_argument("id")
    n.add_argument("--dir")
    n.set_defaults(fn=cmd_new)
    b = sub.add_parser("build", help="构建 mod")
    b.add_argument("src_dir", nargs="?", default=".")
    b.add_argument("-o", "--out")
    b.set_defaults(fn=cmd_build)
    bm = sub.add_parser("build-map", help="只生成地图的逻辑层数据（调地图描述用）")
    bm.add_argument("map_dir", help="地图目录（里面有 map.json）")
    bm.add_argument("id", type=int, help="地图号")
    bm.add_argument("-o", "--out", help="输出目录（生成 pxsc / 导航 / 掩体点三个文件）")
    bm.add_argument("--prebuilt", action="store_true",
                    help="把 pxsc 与导航写成地图目录里的预构建文件（map.json 的 prebuilt 指向的目录），之后没有外部工具也能 gfmod build")
    bm.add_argument("--game-dir", help="游戏目录（烘焙导航要用其中的 RecastTool64.dll；也可设环境变量 GFMOD_GAME_DIR）")
    bm.set_defaults(fn=cmd_build_map)
    i = sub.add_parser("install", help="安装到游戏目录")
    i.add_argument("built_mod_dir")
    i.add_argument("game_dir")
    i.set_defaults(fn=cmd_install)
    e = sub.add_parser("export", help="从游戏资源导出")
    esub = e.add_subparsers(dest="what")
    esub.required = True
    ew = esub.add_parser("weapon", help="把原版武器的外观导出成模型目录")
    ew.add_argument("model", type=int, help="外形号，如 1002")
    ew.add_argument("-o", "--output", required=True, help="模型目录")
    ew.set_defaults(fn=cmd_export)
    em = esub.add_parser("monster", help="把原版怪物的模型导出成模型目录")
    em.add_argument("model", type=int, help="模型号（modeldata 里 ModelFile 所在目录的编号），如 2101")
    em.add_argument("-o", "--output", required=True, help="模型目录")
    em.set_defaults(fn=cmd_export)
    el = esub.add_parser("level", help="导出一个原版关的记录、levelinfo 与线路 JSON")
    el.add_argument("level", type=int, help="关 id，如 1101177")
    el.add_argument("-o", "--output", required=True, help="输出目录")
    el.add_argument("--extracted", help="解包数据目录（缺省为仓库里的 extracted/）")
    el.set_defaults(fn=cmd_export_level)
    g = sub.add_parser("game-ids", help="从反编译的逻辑层目录重新生成游戏已占用技能号清单（入库，构建期检查用）")
    g.add_argument("--src", required=True, help="反编译目录下的 clientlogic")
    g.set_defaults(fn=cmd_game_ids)
    args = p.parse_args(argv)
    return args.fn(args)
