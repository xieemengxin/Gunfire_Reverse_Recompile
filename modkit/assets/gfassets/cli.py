from __future__ import annotations

import argparse
import os
import sys

from . import paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gfassets", description="Gunfire Reborn 离线资源索引与导出（只读）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("index", help="扫描资源包，建立索引")
    pi.add_argument("--bundles", default=paths.DEFAULT_BUNDLES, help="资源包目录")
    pi.add_argument("--index", default=paths.INDEX_PATH, help="索引文件位置")
    pi.add_argument("--only", help="只保留 container 路径含该子串的包（其余记为跳过桩）")
    pi.add_argument("--workers", type=int, default=16)

    pe = sub.add_parser("export", help="导出资源")
    esub = pe.add_subparsers(dest="what", required=True)
    pw = esub.add_parser("weapon", help="导出一把武器")
    pw.add_argument("model", help="外形号，如 1002")
    pw.add_argument("-o", "--output", default=None, help="模型目录（默认 %s/weapon_<外形号>）" % paths.EXPORT_DIR)
    pw.add_argument("--index", default=paths.INDEX_PATH)
    pw.add_argument("--cache", default=paths.CACHE_DIR, help="本地缓存目录（整包拷贝到这里再处理）")

    pm = esub.add_parser("monster", help="导出一只怪物的模型")
    pm.add_argument("model", help="模型号（modeldata 里 ModelFile 所在目录的编号），如 2101")
    pm.add_argument("-o", "--output", default=None, help="模型目录（默认 %s/monster_<模型号>）" % paths.EXPORT_DIR)
    pm.add_argument("--index", default=paths.INDEX_PATH)
    pm.add_argument("--cache", default=paths.CACHE_DIR, help="本地缓存目录（整包拷贝到这里再处理）")

    ph = esub.add_parser("hand", help="导出一个英雄的第一人称技能手（骨架描述、参考姿态、Blender 起始脚本、原版手臂网格）")
    ph.add_argument("model", help="技能手模型号（modeldata 里 HandModelFile 所在目录的编号），如 101")
    ph.add_argument("-o", "--output", default=None, help="输出目录（默认 %s/hand_<模型号>）" % paths.EXPORT_DIR)
    ph.add_argument("--index", default=paths.INDEX_PATH)
    ph.add_argument("--cache", default=paths.CACHE_DIR, help="本地缓存目录（整包拷贝到这里再处理）")

    pu = sub.add_parser("ui-sprites", help="导出游戏界面精灵清单（mod 自定义界面的 game:<名字> 依据），可选导出预览图")
    pu.add_argument("-o", "--output", default=None, help="清单文件（默认 modkit/sdk/gfmod_sdk/data/game_sprites.json）")
    pu.add_argument("--preview", default=None, help="同时把每张精灵导出成 PNG + index.html 预览页到这个目录（不入库）")
    pu.add_argument("--index", default=paths.INDEX_PATH)
    pu.add_argument("--cache", default=paths.CACHE_DIR, help="本地缓存目录（整包拷贝到这里再处理）")

    a = ap.parse_args(argv)
    if a.cmd == "ui-sprites":
        from . import uisprites

        return uisprites.main(a.output or uisprites.DEFAULT_OUT, a.preview, a.index, a.cache)
    if a.cmd == "index":
        from . import index

        try:
            st = index.scan(a.bundles, a.index, a.only, a.workers)
        except KeyboardInterrupt:
            return 130
        print("完成:", st)
        return 0
    if a.cmd == "export" and a.what == "weapon":
        from . import export_weapon

        out = a.output or os.path.join(paths.EXPORT_DIR, "weapon_%s" % a.model)
        return export_weapon.run(a.model, out, a.index, a.cache)
    if a.cmd == "export" and a.what == "monster":
        from . import export_monster

        out = a.output or os.path.join(paths.EXPORT_DIR, "monster_%s" % a.model)
        return export_monster.run(a.model, out, a.index, a.cache)
    if a.cmd == "export" and a.what == "hand":
        from . import export_hand

        out = a.output or os.path.join(paths.EXPORT_DIR, "hand_%s" % a.model)
        return export_hand.run(a.model, out, a.index, a.cache)
    return 2
