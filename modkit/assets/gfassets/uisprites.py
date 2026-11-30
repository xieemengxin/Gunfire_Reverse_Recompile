"""游戏界面精灵清单（mod 自定义界面 `game:<精灵名>` 的依据）。

只读游戏资源包：找出 container 在 `res/atlas/` 下的 SpriteAtlas（游戏运行时取图集精灵的唯一入口是
`DYResourceManager.LoadSubSpriteInAtlas("<图集路径>/<精灵名>")`：Load(图集路径, SpriteAtlas) 再 GetSprite(名字)，
取不到会记"资源缺失"并触发大厅的完整性提示——所以 mod 只能引用清单里有的名字，SDK 构建期查），
逐个解析图集里打包的精灵（多半在依赖包里），记下尺寸、九宫格边距与所在图集。

用法（开发机）：
    python3 modkit/assets/gfassets.py ui-sprites                       # 写 modkit/sdk/gfmod_sdk/data/game_sprites.json
    python3 modkit/assets/gfassets.py ui-sprites --preview <目录>       # 另导出每张精灵的 PNG 与 index.html 预览页（不入库）

清单格式（format 1）：
    {"format": 1, "atlases": {"<图集短名>": "<运行时图集路径>"},
     "sprites": {"<精灵名>": [{"atlas": "<图集短名>", "w": 宽, "h": 高, "border": [左, 下, 右, 上]}, ...]}}
同名精灵可能在多个图集里出现（列表）；mod 里写 `game:<名字>` 取第一个，写 `game:<图集短名>/<名字>` 指定图集。
"""
from __future__ import annotations

import html
import json
import os
from typing import Dict, List, Optional

from . import paths

FORMAT = 1
# 不收的图集：表情（聊天用，上千张）、烘了文字的美术字（按语言分图集，不适合当通用控件）
SKIP_ATLASES = ("emoji", "arttext")
DEFAULT_OUT = os.path.join(paths.MODKIT_ROOT, "sdk", "gfmod_sdk", "data", "game_sprites.json")


def atlas_bundles(ix) -> Dict[str, str]:
    """container 在 res/atlas/<名>/ 下的包：{包名: container}（每个图集一个包）。"""
    out = {}
    for name, rec in sorted(ix.bundles.items()):
        for c in rec.get("container", ()):
            parts = c.split("/")
            if len(parts) >= 4 and parts[0] == "res" and parts[1] == "atlas" and parts[2] not in SKIP_ATLASES:
                out[name] = c
    return out


def runtime_path(container: str, atlas_name: str) -> str:
    """container（小写，如 res/atlas/common/common）-> 游戏代码里的写法 Res/Atlas/Common/Common（图集对象名的大小写）。
    游戏按目录小写找包、包内按名字取资源（不区分大小写），大小写只为与原版表里的路径一致。"""
    parts = container.split("/")
    tail = [atlas_name if p == atlas_name.lower() else p for p in parts[2:]]
    return "/".join(["Res", "Atlas"] + tail)


def scan(ix, store, preview_dir: Optional[str] = None, log=print) -> dict:
    atlases: Dict[str, str] = {}
    sprites: Dict[str, List[dict]] = {}
    bundles = atlas_bundles(ix)
    for i, (bname, container) in enumerate(sorted(bundles.items())):
        try:
            env = store.load_bundle(bname)
        except Exception as e:           # 坏包 / 读不了：记下继续
            log("skip %s: %s" % (bname, e))
            continue
        for o in env.objects:
            if o.type.name != "SpriteAtlas":
                continue
            a = o.read()
            short = container.split("/")[2]
            atlases[short] = runtime_path(container, a.m_Name)
            sf = o.assets_file
            for nm, p in zip(a.m_PackedSpriteNamesToIndex, a.m_PackedSprites):
                r = store.resolve(sf, p)
                if r is None:
                    continue
                _, obj = r
                s = obj.read()
                b = s.m_Border
                e = {"atlas": short, "w": int(round(s.m_Rect.width)), "h": int(round(s.m_Rect.height)),
                     "border": [int(round(b.x)), int(round(b.y)), int(round(b.z)), int(round(b.w))]}
                lst = sprites.setdefault(nm, [])
                if not any(x["atlas"] == short for x in lst):
                    lst.append(e)
                if preview_dir:
                    d = os.path.join(preview_dir, short)
                    os.makedirs(d, exist_ok=True)
                    try:
                        s.image.save(os.path.join(d, nm + ".png"))
                    except Exception as ex:
                        log("preview %s/%s: %s" % (short, nm, ex))
        if (i + 1) % 10 == 0:
            log("%d/%d atlases, %d sprites" % (i + 1, len(bundles), len(sprites)))
    doc = {"format": FORMAT, "source": "gfassets ui-sprites (res/atlas/* SpriteAtlas, packed sprites)",
           "atlases": dict(sorted(atlases.items())), "sprites": dict(sorted(sprites.items()))}
    if preview_dir:
        write_preview_html(doc, preview_dir)
    return doc


def write_preview_html(doc: dict, preview_dir: str) -> str:
    rows = []
    for short in sorted(doc["atlases"]):
        cells = []
        for nm, lst in doc["sprites"].items():
            for e in lst:
                if e["atlas"] != short:
                    continue
                b = e["border"]
                tag = " slice" if any(b) else ""
                cells.append('<figure class="c%s"><img src="%s/%s.png" loading="lazy"><figcaption>%s<br><small>%dx%d%s</small></figcaption></figure>'
                             % (tag, html.escape(short), html.escape(nm), html.escape(nm), e["w"], e["h"],
                                (" border %s" % ",".join(map(str, b))) if any(b) else ""))
        rows.append('<h2 id="%s">%s <small>%s</small></h2><div class="g">%s</div>'
                    % (html.escape(short), html.escape(short), html.escape(doc["atlases"][short]), "".join(cells)))
    page = ("<!doctype html><meta charset=utf-8><title>game sprites</title><style>"
            "body{font:12px sans-serif;background:#222;color:#ddd}.g{display:flex;flex-wrap:wrap;gap:6px}"
            "figure{margin:0;width:140px;text-align:center;background:#333;padding:4px}figure.slice{outline:1px solid #c9a04a}"
            "img{max-width:128px;max-height:96px;background:repeating-conic-gradient(#444 0 25%,#555 0 50%) 0 0/16px 16px}"
            "</style><p>金框 = 有九宫格边距（适合拉伸）。mod 里写 <code>game:&lt;名字&gt;</code> 或 <code>game:&lt;图集&gt;/&lt;名字&gt;</code>。</p>"
            + "".join(rows))
    path = os.path.join(preview_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path


def main(out: str = DEFAULT_OUT, preview_dir: Optional[str] = None, index_path: str = paths.INDEX_PATH,
         cache_dir: str = paths.CACHE_DIR) -> int:
    from .export_core import Store
    from .index import Index
    ix = Index.load(index_path)
    store = Store(ix, cache_dir)
    doc = scan(ix, store, preview_dir)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=0, sort_keys=True)
        f.write("\n")
    print("写入 %s：%d 个图集，%d 个精灵名%s" % (out, len(doc["atlases"]), len(doc["sprites"]),
                                         ("；预览 %s" % os.path.join(preview_dir, "index.html")) if preview_dir else ""))
    return 0
