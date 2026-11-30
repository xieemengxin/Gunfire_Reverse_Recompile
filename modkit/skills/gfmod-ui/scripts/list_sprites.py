#!/usr/bin/env python3
"""列出 / 搜索游戏界面精灵清单（mod 自定义界面里 "game:<名字>" 能用的名字）。

    python3 modkit/skills/gfmod-ui/scripts/list_sprites.py check            # 名字含 check 的
    python3 modkit/skills/gfmod-ui/scripts/list_sprites.py --slice frame    # 只看有九宫格边距的（适合拉伸当底板 / 边框）
    python3 modkit/skills/gfmod-ui/scripts/list_sprites.py --atlas common   # 某个图集里的全部

清单是 modkit/sdk/gfmod_sdk/data/game_sprites.json（python3 modkit/assets/gfassets.py ui-sprites 生成；加 --preview <目录> 另出 PNG 与 index.html 预览页）。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG = os.path.normpath(os.path.join(HERE, "..", "..", "..", "sdk", "gfmod_sdk", "data", "game_sprites.json"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="搜索游戏界面精灵清单（game:<名字>）")
    ap.add_argument("pattern", nargs="?", default="", help="名字里包含的子串（不区分大小写；也可以是正则）")
    ap.add_argument("--atlas", help="只看这个图集（短名，如 common / panelsetting / season）")
    ap.add_argument("--slice", action="store_true", help="只看有九宫格边距的")
    ap.add_argument("--min", type=int, default=0, help="宽高都不小于这个像素")
    ap.add_argument("--catalog", default=CATALOG)
    a = ap.parse_args(argv)
    with open(a.catalog, encoding="utf-8") as f:
        doc = json.load(f)
    rx = re.compile(a.pattern, re.I) if a.pattern else None
    n = 0
    for name, entries in sorted(doc["sprites"].items(), key=lambda kv: kv[0].lower()):
        if rx and not rx.search(name):
            continue
        for e in entries:
            if a.atlas and e["atlas"] != a.atlas.lower():
                continue
            if a.slice and not any(e["border"]):
                continue
            if e["w"] < a.min or e["h"] < a.min:
                continue
            ref = "game:%s" % name if len(entries) == 1 else "game:%s/%s" % (e["atlas"], name)
            print("%-44s %4dx%-4d border=%-16s atlas=%s" % (ref, e["w"], e["h"], ",".join(map(str, e["border"])), e["atlas"]))
            n += 1
    print("-- %d 条（图集 %d 个）" % (n, len(doc["atlases"])), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
