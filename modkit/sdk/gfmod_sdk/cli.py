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
  "name": {"SimpleCN": "%(id)s", "English": "%(id)s"},
  "version": "0.1.0",
  "author": "",
  "description": {"SimpleCN": "", "English": ""},
  "homepage": "",
  "requires": []
}
'''

_GUNS = '''from gfmod import W, node, skill, weapon


# 每开一枪的技能：一条直线弹（射程 / 弹速取武器属性）。开火按键、射速、弹匣与换弹交给原版的射击方式类（fire 槽的 trigger）
@skill(sid=9851, kind="shoot", name={"SimpleCN": "试作射击", "English": "Prototype Shot"})
class PrototypeShot:
    class Ray(node.RayCast):
        distance = W("AttDis")
        speed = W("BulletSpeed")


# 从零的武器：原版铁骑（1002）只当外形 / 动作 / 准星模板，数值与开火方式都写在这里（docs/weapon_fire.md）
@weapon(sid=1901, template="rifle",
        name={"SimpleCN": "试作一型", "English": "Prototype I"},
        desc={"SimpleCN": "示例武器", "English": "Example weapon"},
        fire={0: {"skill": 9851, "trigger": "TRIGGER_AUTO"}},
        stats={"Att": 20000, "AttSpeed": 300})
class Prototype1:
    pass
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
    if getattr(args, "csharp", False):
        from . import csharp
        asm = csharp.new_plugin(target, args.id)
        print("C# 插件工程：%s/plugin/%s.csproj（先 gfmod sdk-refs <引用目录>，再 dotnet build %s/plugin -p:GFModRefs=<引用目录>，产物进 csharp/）"
              % (target, asm, target))
    return 0


def cmd_sdk_refs(args):
    from . import csharp
    try:
        n = csharp.sdk_refs(args.out, args.game)
    except BuildError as e:
        return _fail("错误: %s" % e)
    print("已收集 %d 个编译用引用程序集到 %s（只给编译用：interop 是从你本机的游戏生成的，不要分发）" % (n, args.out))
    return 0


def cmd_csharp_reload(args):
    from . import csharp
    game = args.game or os.environ.get("GFMOD_GAME_DIR")
    if not game:
        return _fail("错误: 需要 --game <游戏目录>（或环境变量 GFMOD_GAME_DIR）")
    try:
        text = csharp.request_reload(game, args.mod_ids, args.timeout)
    except BuildError as e:
        return _fail("错误: %s" % e)
    if text is None:
        return _fail("等不到结果（%s 秒）：游戏没在运行、整套 mod 没启用，或没有带 C# 插件的 mod 加载着" % args.timeout)
    print(text.rstrip())
    return 0 if all(l.startswith("ok ") for l in text.splitlines() if l.strip()) else 1


def cmd_csharp_check(args):
    from . import csharp
    if args.obfuscation:
        return csharp.obfuscation_check(args.dlls)
    return csharp.stripped_check(args.dlls)


def cmd_build_model(args):
    from . import modelbuild
    try:
        result = modelbuild.build_model(args.model_dir, args.out, name=args.name, career=args.career,
                                        hero_sid=args.hero_sid, blender=args.blender, prepare_only=args.prepare_only)
    except BuildError as e:
        return _fail("错误: %s" % e)
    print("模型%s：%s（视图 %s；构建日志 %s）" % ("准备完毕" if result["prepared"] else "构建完毕", result["output"],
                                                ", ".join(result["views"]), result["work"]))
    return 0


def cmd_build(args):
    src = args.src_dir
    out = args.out or os.path.join(src, "build")
    try:
        meta = build(src, out)
        with open(os.path.join(out, meta["id"], "client.json"), encoding="utf-8") as f:
            client = json.load(f)
        sids = [w["sid"] for w in client["weapons"]]
        new_skills = [k["sid"] for k in client.get("skills", [])]
        modes = [m["id"] for m in client.get("modes", [])]
        resources = [r["id"] for r in client.get("resources", [])]
        patched = sorted({p["sid"] for p in client["patches"]})
        heroes = [h["sid"] for h in client.get("heroes", [])]
        awakens = [a["sid"] for a in client.get("awakens", [])]
        states = [s["sid"] for s in client.get("states", [])]
        monsters = [m["sid"] for m in client.get("monsters", [])]
        levels = [lv["id"] for lv in client.get("levels", [])]
        game_maps = [m["id"] for m in client.get("maps", [])]
    except (DeclarationError, BuildError) as e:
        return _fail(str(e))
    print("产物: %s" % os.path.join(out, meta["id"]))
    print("武器 sid: %s" % (", ".join(str(s) for s in sids) or "(无)"))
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
    if awakens:
        print("觉醒 sid: %s" % ", ".join(str(s) for s in awakens))
    if states:
        print("状态 sid: %s" % ", ".join(str(s) for s in states))
    if monsters:
        print("怪物 sid: %s" % ", ".join(str(s) for s in monsters))
    if levels:
        print("关卡 id: %s" % ", ".join(str(s) for s in levels))
    if game_maps:
        print("地图号: %s" % ", ".join(str(s) for s in game_maps))
    print("需要加载器: ≥ %s（功能表推算，写进产物 mod.json 的 min_loader）" % meta.get("min_loader"))
    if getattr(args, "preview_materials", False):
        try:
            for f in preview_materials(os.path.join(out, meta["id"]), client, os.path.join(out, "preview", meta["id"])):
                print("材质预览: %s" % f)
        except BuildError as e:
            return _fail(str(e))
    return 0


def preview_materials(mod_out, client, dest, vanilla="res/characters/hero/101/101_show_home"):
    """gfmod build --preview-materials：每个资源包里的预制体按游戏角色 shader 的公式离线渲染一张对比图（gfassets.matpreview，需要 UnityPy / numpy）。
    英雄：大厅展示（show_home，没有就 show / body）与原版 101 并排；武器 / 怪物的资源包：只画 mod 的。返回生成的图片路径。"""
    here = os.path.dirname(os.path.abspath(__file__))
    assets_dir = os.path.normpath(os.path.join(here, "..", "..", "assets"))
    if os.path.isdir(os.path.join(assets_dir, "gfassets")) and assets_dir not in sys.path:
        sys.path.insert(0, assets_dir)
    try:
        import numpy  # noqa: F401
        import UnityPy  # noqa: F401
        from gfassets import matpreview
    except ImportError as e:
        raise BuildError("材质预览需要仓库里的 modkit/assets/gfassets、UnityPy 与 numpy（pip install UnityPy numpy）：%s" % e)
    jobs = []
    for h in client.get("heroes", []):
        for b in (h.get("model") or {}).get("bundles", []):
            pf = b.get("prefabs") or {}
            role = next((r for r in ("show_home", "show", "body", "teammate") if r in pf), None)
            if role:
                jobs.append(("hero_%s_%s" % (h["sid"], role), b, pf[role], vanilla, "hero"))
    for kind in ("weapons", "monsters"):
        for w in client.get(kind, []):
            b = (w.get("model") or {}).get("bundle")
            for tpl, name in sorted(((b or {}).get("prefabs") or {}).items()):
                jobs.append(("%s_%s_%s" % (kind[:-1], w["sid"], tpl), b, name, None, kind[:-1]))
    out = []
    for tag, b, prefab, van, owner in jobs:
        bundle = os.path.join(mod_out, b["file"])
        if not os.path.exists(bundle):
            continue                                       # optional 的包不在
        models = [("mod " + prefab, matpreview.load_model(bundle, prefab, b, owner=owner))]
        if van:
            try:
                models.append(("vanilla " + van.rsplit("/", 1)[-1], matpreview.load_vanilla(van)))
            except (SystemExit, Exception) as e:          # 没有游戏资源索引：只画 mod 的
                print("材质预览：原版对照读不了（%s），只画 mod 的" % e)
        out.append(matpreview.render_sheet(models, os.path.join(dest, tag + ".png")))
    return out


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
    """gfassets 在仓库的 modkit/assets 下，且依赖 UnityPy；只在导出时才导入。what 是 "weapon" / "monster" / "hand"，返回 (gfassets 里对应的导出模块, paths)。"""
    here = os.path.dirname(os.path.abspath(__file__))
    assets_dir = os.path.normpath(os.path.join(here, "..", "..", "assets"))
    if os.path.isdir(os.path.join(assets_dir, "gfassets")) and assets_dir not in sys.path:
        sys.path.insert(0, assets_dir)
    try:
        import UnityPy  # noqa: F401  gfassets 的导出模块在函数里才导入它，这里先查，缺了给中文提示
        from gfassets import export_hand, export_monster, export_weapon, paths
    except ImportError as e:
        raise BuildError("无法加载导出工具（%s）。导出需要仓库里的 modkit/assets/gfassets 和 UnityPy，"
                         "请先安装: pip install UnityPy" % e)
    return {"weapon": export_weapon, "monster": export_monster, "hand": export_hand}[what], paths


def cmd_export(args):
    out = args.output
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        return _fail("错误: 目录已存在且非空: %s" % out)
    try:
        exporter, paths = _load_gfassets(args.what)
    except BuildError as e:
        return _fail("错误: %s" % e)
    rc = exporter.run(str(args.model), out, paths.INDEX_PATH, paths.CACHE_DIR)
    if rc == 0 and args.what == "hand":
        print("技能手参考: %s（skeleton.json 骨架描述、poses.json 参考姿态、blender_skeleton.py 是 Blender 起始脚本；"
              "做法见 modkit/examples/example_brawler/tools/README_arms.md）" % out)
    elif rc == 0:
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


def cmd_run(args):
    from . import devrun
    if args.code is not None and args.script:
        return _fail("错误: 脚本文件与 -c 只能给一个")
    if args.code is None and not args.script:
        return _fail("错误: 需要 <脚本.py> 或 -c \"<一行代码>\"")
    try:
        game_dir = devrun.resolve_game_dir(args.game)
        if args.code is not None:
            source = devrun.source_for_code(args.code)
        else:
            with open(args.script, encoding="utf-8") as f:
                source = f.read()
        name = devrun.deliver(game_dir, source, args=args.script_args)
    except (BuildError, OSError) as e:
        return _fail("错误: %s" % e)
    if not os.path.isfile(os.path.join(devrun.exec_dir(game_dir), "enabled")):
        print("提示: exec/enabled 不存在（开发控制台没有开启过）；若游戏正在启动会照常执行。", file=sys.stderr)
    text = devrun.wait_result(game_dir, name, args.timeout)
    if text is None:
        withdraw = devrun.withdraw(game_dir, name)
        print(devrun.TIMEOUT_HINT % game_dir, file=sys.stderr)
        if withdraw:
            print("（已撤回本次投递）", file=sys.stderr)
        return 2
    output, ok = devrun.split_result(text)
    if output:
        print(output)
    return 0 if ok else 1


def cmd_install_devtools(args):
    from . import devtools
    try:
        dest = devtools.install_devtools(args.game_dir, args.plugin_dir)
    except BuildError as e:
        return _fail("错误: %s" % e)
    print("已安装开发控制台插件到 %s（BepInEx 配置 Dev.Console = true 或放标记文件 BepInEx/gfmod/dev_console，重启游戏后按 F8）" % dest)
    return 0


def cmd_game_ids(args):
    from . import game_ids
    try:
        game_ids.main(["--src", args.src])
    except (OSError, ValueError) as e:
        return _fail(str(e))
    return 0


def cmd_skills_install(args):
    from . import skills
    try:
        dest, names, agents_md = skills.install(args.target, args.agent)
    except BuildError as e:
        return _fail("错误: %s" % e)
    print("已安装 %d 个 skill 到 %s：%s" % (len(names), dest, ", ".join(names)))
    if agents_md:
        print("已更新 %s（GFMod skills 一段，指向各 SKILL.md）" % agents_md)
    return 0


def cmd_skills_list(args):
    from . import skills
    try:
        for name, desc, d in skills.list_skills():
            print("%s  %s\n    %s" % (name, d, desc))
    except BuildError as e:
        return _fail("错误: %s" % e)
    return 0


def make_parser():
    p = argparse.ArgumentParser(prog="gfmod", description="gfmod 打包工具")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    n = sub.add_parser("new", help="生成 mod 骨架")
    n.add_argument("id")
    n.add_argument("--dir")
    n.add_argument("--csharp", action="store_true", help="同时生成 C# 插件模板工程（plugin/）与用自定义节点的技能（docs/csharp_plugins.md）")
    n.set_defaults(fn=cmd_new)
    sr = sub.add_parser("sdk-refs", help="收集编译 C# 插件用的引用程序集（GFMod.Api、BepInEx 核心、本机 interop）到一个目录")
    sr.add_argument("out", help="输出目录")
    sr.add_argument("--game", help="装了 BepInEx 与 GFMod 加载器的游戏目录（缺省用仓库的 modkit/dev 与已构建的加载器）")
    sr.set_defaults(fn=cmd_sdk_refs)
    cr = sub.add_parser("csharp-reload", help="开发用：让运行中的游戏卸载并重新加载某些 mod 的 C# 插件（先 gfmod install 新的产物）")
    cr.add_argument("mod_ids", nargs="+", help="mod id；* = 全部带插件的 mod")
    cr.add_argument("--game", help="游戏目录（缺省取环境变量 GFMOD_GAME_DIR）")
    cr.add_argument("--timeout", type=float, default=10.0)
    cr.set_defaults(fn=cmd_csharp_reload)
    cc = sub.add_parser("csharp-check", help="C# 插件的检查：缺省是被裁剪方法检查（对照 Il2CppDumper 的 dump.cs）；--obfuscation 是混淆检测（市场不收混淆的插件）")
    cc.add_argument("dlls", nargs="+")
    cc.add_argument("--obfuscation", action="store_true", help="只做混淆检测（规则 gfmod_sdk/data/csharp_obfuscation_rules.json，gfmod pack 与服务端审核同一份）")
    cc.set_defaults(fn=cmd_csharp_check)
    b = sub.add_parser("build", help="构建 mod")
    b.add_argument("src_dir", nargs="?", default=".")
    b.add_argument("-o", "--out")
    b.add_argument("--preview-materials", action="store_true",
                   help="构建后按游戏角色 shader 的公式离线渲染资源包模型（大厅 / 局内两种光照，英雄与原版 101 并排），图在 <产物>/preview/<mod id>/")
    b.set_defaults(fn=cmd_build)
    hm = sub.add_parser("build-model", help="把英雄模型源文件按 skeleton 映射转换并打包（先支持 rebind）")
    hm.add_argument("model_dir", help="包含 model.json 与模型源文件的目录")
    hm.add_argument("-o", "--out", required=True, help="输出模型目录（必须为空，不覆写输入素材）")
    hm.add_argument("--name", help="产物前缀，缺省模型目录名")
    hm.add_argument("--career", type=int, help="自己的英雄 Career，或使用 fpp.build 中的 career")
    hm.add_argument("--hero-sid", type=int, default=0, help="自己的英雄 SID，供展示模型控制器使用")
    hm.add_argument("--blender", help="Blender 可执行文件")
    hm.add_argument("--prepare-only", action="store_true", help="仅输出转换后的 FBX / 身体规格与报告，不运行 Unity，不产出可发布 model.json")
    hm.set_defaults(fn=cmd_build_model)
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
    eh = esub.add_parser("hand", help="导出一个英雄的第一人称技能手（骨架描述、参考姿态、Blender 起始脚本、原版手臂网格）")
    eh.add_argument("model", type=int, help="技能手模型号（modeldata 里 HandModelFile 所在目录的编号），如 101")
    eh.add_argument("-o", "--output", required=True, help="输出目录")
    eh.set_defaults(fn=cmd_export)
    el = esub.add_parser("level", help="导出一个原版关的记录、levelinfo 与线路 JSON")
    el.add_argument("level", type=int, help="关 id，如 1101177")
    el.add_argument("-o", "--output", required=True, help="输出目录")
    el.add_argument("--extracted", help="解包数据目录（缺省为仓库里的 extracted/）")
    el.set_defaults(fn=cmd_export_level)
    idt = sub.add_parser("install-devtools", help="安装开发控制台插件（GFMod.DevConsole + recompiler 库 + 最小标准库）到游戏目录")
    idt.add_argument("game_dir")
    idt.add_argument("--plugin-dir", help="已构建的插件目录（缺省 modkit/devconsole/out/plugins/GFMod.DevConsole，由 devconsole/build.sh 生成）")
    idt.set_defaults(fn=cmd_install_devtools)
    r = sub.add_parser("run", help="开发用：在运行中的游戏逻辑层执行一段脚本（需安装并开启开发控制台，见 docs/dev_console.md）")
    r.add_argument("script", nargs="?", help="脚本 .py")
    r.add_argument("-c", dest="code", help="直接给一行代码（是表达式就打印它的值）")
    r.add_argument("--game", help="游戏目录（缺省取环境变量 GFMOD_GAME_DIR）")
    r.add_argument("--timeout", type=float, default=30.0, help="等结果的秒数（缺省 30）")
    r.add_argument("script_args", nargs="*", metavar="参数",
                   help="传给脚本的参数，写在 -- 之后：gfmod run 脚本.py --game <目录> -- 40101 count=3；脚本里用 arg(0, 缺省) / arg(\"count\", 缺省) 或 ARGS 读")
    r.set_defaults(fn=cmd_run)
    g = sub.add_parser("game-ids", help="从反编译的逻辑层目录重新生成游戏已占用技能号清单（入库，构建期检查用）")
    g.add_argument("--src", required=True, help="反编译目录下的 clientlogic")
    g.set_defaults(fn=cmd_game_ids)
    sk = sub.add_parser("skills", help="给编码代理用的 GFMod skills（modkit/skills/）")
    sksub = sk.add_subparsers(dest="skills_cmd")
    sksub.required = True
    ski = sksub.add_parser("install", help="把 skills 复制到目标项目的 .claude/skills/，并（codex / all）在 AGENTS.md 里写一段指向它们的说明")
    ski.add_argument("target", help="目标项目目录")
    ski.add_argument("--agent", choices=("claude", "codex", "all"), default="all",
                     help="claude：只复制到 .claude/skills/；codex / all：另外生成 / 更新 AGENTS.md 里的 GFMod skills 一段（缺省 all）")
    ski.set_defaults(fn=cmd_skills_install)
    skl = sksub.add_parser("list", help="列出可用的 skills")
    skl.set_defaults(fn=cmd_skills_list)
    from . import market as _market
    _market.register(sub)
    return p


def main(argv=None):
    args = make_parser().parse_args(argv)
    return args.fn(args)
