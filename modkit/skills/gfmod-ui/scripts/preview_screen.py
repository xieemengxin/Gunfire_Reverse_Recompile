#!/usr/bin/env python3
"""离线预览 mod 界面：读构建产物的 client.json，按与加载器相同的规则（数据绑定 / repeat / 锚点 / 横竖网格排列 / 放不下时等比缩小，ModUiModel.cs）
算出每个控件的矩形，写成一个画布大小（高 1080 单位，宽按 --screen-size 的比例）的 HTML 页（浏览器打开即看）。只看版面与文字，不是游戏里的真实观感；
给了 --sprites（gfassets ui-sprites --preview 导出的目录）时，game: 精灵用导出的 PNG 画，mod: 图片取产物里的文件。

    gfmod build modkit/examples/example_boons -o /tmp/out
    python3 modkit/skills/gfmod-ui/scripts/preview_screen.py /tmp/out/example_boons pick --data cards.json -o /tmp/pick.html
    python3 modkit/skills/gfmod-ui/scripts/preview_screen.py /tmp/out/example_boons --list

--data：一份 JSON（界面数据，同逻辑层 ui.open 的 data）；不给时只用 defaults。--lang：SimpleCN（缺省）/ English …
"""
import argparse
import html
import json
import os
import re
import sys

REF_W, REF_H = 1920.0, 1080.0
WINDOW_PADDING, WINDOW_TITLE, TAB_HEADER = 36.0, 72.0, 64.0
DEFAULT_SIZE = {"panel": (400, 300), "window": (800, 600), "image": (64, 64), "text": (300, 40), "button": (220, 60), "checkbox": (300, 40),
                "toggle": (300, 40), "radio": (400, 40), "slider": (320, 40), "input": (320, 50), "dropdown": (320, 50), "scroll": (400, 300),
                "tabs": (600, 400), "progress": (300, 20), "icon": (64, 64), "card": (300, 420), "countdown": (200, 40), "spacer": (10, 10)}
ANCHORS = {"center": (0.5, 0.5), "top": (0.5, 1.0), "bottom": (0.5, 0.0), "left": (0.0, 0.5), "right": (1.0, 0.5),
           "top_left": (0.0, 1.0), "top_right": (1.0, 1.0), "bottom_left": (0.0, 0.0), "bottom_right": (1.0, 0.0)}
COLORS = {"white": "#ffffff", "black": "#000000", "gold": "#f2cc75", "cream": "#f8edcc", "red": "#ff6b5e", "green": "#7ff09a",
          "blue": "#6fb6ff", "purple": "#c08bff", "orange": "#ffa64d", "gray": "#a0a4ab", "dim": "#ccd1db"}


# 语言回退：与加载器 LangFallback / SDK skillspec.lang_chain 同一条链（platform_spec.json 的 lang 节；本脚本要能单独拷走，所以抄一份，SDK 测试核对）
LANG_REGIONAL = {"TraditionCN": "SimpleCN"}
LANG_NEUTRAL = ("default", "")
LANG_TAIL = ("English", "SimpleCN")


def lang_chain(lang):
    out = []
    for k in [lang or None, LANG_REGIONAL.get(lang)] + list(LANG_NEUTRAL) + list(LANG_TAIL):
        if k is not None and k not in out:
            out.append(k)
    return out


def text_of(v, lang):
    if isinstance(v, dict):
        for k in lang_chain(lang):
            if v.get(k) not in (None, ""):
                return text_of(v[k], lang)
        return text_of(next((x for x in v.values() if x not in (None, "")), next(iter(v.values()), "")), lang)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def is_binding(s):
    return isinstance(s, str) and len(s) >= 3 and s[0] == "{" and s[-1] == "}" and s[1] != "{" and "{" not in s[1:-1] and "}" not in s[1:-1]


class Scope(object):
    def __init__(self, data, item=None, index=-1, parent=None):
        self.data, self.item, self.index, self.parent = data, item, index, parent

    def lookup(self, path):
        s = self
        while s is not None:
            if s.index >= 0:
                if path == "index":
                    return s.index
                if path == "n":
                    return s.index + 1
                if path == "item":
                    return s.item
                ok, v = _get(s.item, path)
                if ok:
                    return v
            ok, v = _get(s.data, path)
            if ok:
                return v
            s = s.parent
        return None


def _get(root, path):
    cur = root
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def bind(v, sc, lang):
    if isinstance(v, str):
        if is_binding(v):
            return sc.lookup(v[1:-1].strip())
        out = re.sub(r"\{\{|\}\}|\{([^{}]*)\}", lambda m: "{" if m.group(0) == "{{" else "}" if m.group(0) == "}}" else text_of(sc.lookup(m.group(1).strip()), lang), v)
        return out
    if isinstance(v, dict):
        return dict((k, bind(x, sc, lang)) for k, x in v.items())
    if isinstance(v, list):
        return [bind(x, sc, lang) for x in v]
    return v


def truthy(v):
    """同加载器 UiJson.Bool（缺省 True）：布尔取值、数非 0、字符串非空且不是 "false" / "0"。"""
    if v is None:
        return True
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v not in ("", "false", "0")
    return True


def expand(t, sc, lang, into):
    if t["type"] == "repeat":
        items = sc.lookup(t["items"])
        for i, it in enumerate(items if isinstance(items, list) else []):
            expand(t["template"], Scope(None, it, i, sc), lang, into)
        return
    if "visible" in t and not truthy(bind(t["visible"], sc, lang)):
        return
    n = {"type": t["type"], "p": {}, "children": [], "tabs": []}
    for k, v in t.items():
        if k not in ("type", "children", "tabs", "visible"):
            n["p"][k] = bind(v, sc, lang)
    for c in t.get("children") or []:
        expand(c, sc, lang, n["children"])
    for tab in t.get("tabs") or []:
        kids = []
        for c in tab.get("children") or []:
            expand(c, sc, lang, kids)
        n["tabs"].append((text_of(bind(tab["text"], sc, lang), lang), kids))
    into.append(n)


def num(v, d):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else d


def size_in(n, pw, ph):
    dw, dh = DEFAULT_SIZE.get(n["type"], (100, 40))
    s = n["p"].get("size")
    w, h = (num(s[0], dw), num(s[1], dh)) if isinstance(s, list) and len(s) == 2 else (dw, dh)
    return (max(0.0, pw + w) if w <= 0 else w), (max(0.0, ph + h) if h <= 0 else h)


def anchor(v, d):
    if isinstance(v, str) and v in ANCHORS:
        return ANCHORS[v]
    if isinstance(v, list) and len(v) == 2:
        return num(v[0], 0.5), num(v[1], 0.5)
    return d


def place(n, pw, ph):
    a = anchor(n["p"].get("anchor"), (0.5, 0.5))
    p = anchor(n["p"].get("pivot"), a)
    pos = n["p"].get("pos")
    dx, dy = (num(pos[0], 0), num(pos[1], 0)) if isinstance(pos, list) and len(pos) == 2 else (0.0, 0.0)
    n["x"] = a[0] * pw + dx - p[0] * n["w"]
    n["y"] = (1 - a[1]) * ph - dy - (1 - p[1]) * n["h"]


def inner(n):
    pad = num(n["p"].get("padding"), WINDOW_PADDING if n["type"] == "window" else 0.0)
    top = pad + (WINDOW_TITLE if n["type"] == "window" and n["p"].get("title") is not None else 0) + (TAB_HEADER if n["type"] == "tabs" else 0)
    return pad, top, max(0.0, n["w"] - 2 * pad), max(0.0, n["h"] - top - pad)


def layout(n):
    l, t, iw, ih = inner(n)
    if n["type"] == "tabs":
        n["tab"] = max(0, min(len(n["tabs"]) - 1, int(num(n["p"].get("value"), 0))))
        for _, kids in n["tabs"]:
            children(n, kids, l, t, iw, ih, "none")
        return
    children(n, n["children"], l, t, iw, ih, n["p"].get("layout") or "none")


def children(n, kids, l, t, iw, ih, mode):
    sp = num(n["p"].get("spacing"), 0.0)
    for c in kids:
        c["w"], c["h"] = size_in(c, iw, ih)
    align, justify = n["p"].get("align") or "center", n["p"].get("justify") or "start"
    off = lambda how, free: free / 2 if how == "center" else free if how == "end" else 0
    if mode in ("h", "v"):
        hz = mode == "h"
        total = sum(c["w"] if hz else c["h"] for c in kids) + sp * max(0, len(kids) - 1)
        main = 0 if n["type"] == "scroll" else off(justify, (iw if hz else ih) - total)
        for c in kids:
            if hz:
                c["x"], c["y"] = l + main, t + off(align, ih - c["h"])
                main += c["w"] + sp
            else:
                c["x"], c["y"] = l + off(align, iw - c["w"]), t + main
                main += c["h"] + sp
    elif mode == "grid":
        cell = n["p"].get("cell")
        cw, chh = (num(cell[0], 64), num(cell[1], 64)) if isinstance(cell, list) else ((kids[0]["w"], kids[0]["h"]) if kids else (64, 64))
        cols = int(num(n["p"].get("cols"), 0)) or max(1, int((iw + sp) // max(1, cw + sp)))
        x0 = l + off(justify, iw - (cols * cw + (cols - 1) * sp))
        for i, c in enumerate(kids):
            c["x"] = x0 + i % cols * (cw + sp) + (cw - c["w"]) / 2
            c["y"] = t + i // cols * (chh + sp) + (chh - c["h"]) / 2
    else:
        for c in kids:
            place(c, iw, ih)
            c["x"] += l
            c["y"] += t
    for c in kids:
        layout(c)


def fit(n, cw, ch, margin=16.0):
    """同加载器 UiLayout.Fit：放不下时等比缩小并按锚点重新定位，再夹在画布内。"""
    f = 1.0
    if n["w"] > 0 and n["h"] > 0:
        f = min(1.0, max(1.0, cw - 2 * margin) / n["w"], max(1.0, ch - 2 * margin) / n["h"])
    if f < 1.0:
        a = anchor(n["p"].get("anchor"), (0.5, 0.5))
        p = anchor(n["p"].get("pivot"), a)
        pos = n["p"].get("pos")
        dx, dy = (num(pos[0], 0), num(pos[1], 0)) if isinstance(pos, list) and len(pos) == 2 else (0.0, 0.0)
        n["x"] = a[0] * cw + dx - p[0] * n["w"] * f
        n["y"] = (1 - a[1]) * ch - dy - (1 - p[1]) * n["h"] * f
    n["x"] = max(0.0, min(n["x"], cw - n["w"] * f))
    n["y"] = max(0.0, min(n["y"], ch - n["h"] * f))
    n["scale"] = f


def canvas_size(sw, sh):
    """画布按高度匹配（加载器 UiScale.Match = 1）：高 1080 单位，宽按屏幕比例。"""
    return 1080.0 * sw / sh, 1080.0


def color(v, d):
    v = COLORS.get(v, v)
    if isinstance(v, str) and re.match(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$", v):
        if len(v) == 9:
            return "rgba(%d,%d,%d,%.2f)" % (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16), int(v[7:9], 16) / 255.0)
        return v
    return d


class Render(object):
    def __init__(self, ui, mod_dir, sprites_dir, lang):
        self.ui, self.mod_dir, self.sprites_dir, self.lang = ui, mod_dir, sprites_dir, lang

    def src(self, ref):
        if not isinstance(ref, str):
            return None
        if ref.startswith("mod:") and ref in self.ui.get("images", {}):
            return "file://" + os.path.abspath(os.path.join(self.mod_dir, self.ui["images"][ref]["path"]))
        if ref.startswith("game:") and self.sprites_dir:
            e = self.ui.get("sprites", {}).get(ref)
            name = ref[5:].rpartition("/")[2]
            if e:
                atlas = e["atlas"].split("/")[2].lower()
                p = os.path.join(self.sprites_dir, atlas, name + ".png")
                if os.path.exists(p):
                    return "file://" + os.path.abspath(p)
        return None

    def node(self, n):
        p, t = n["p"], n["type"]
        style = "left:%.0fpx;top:%.0fpx;width:%.0fpx;height:%.0fpx;" % (n["x"], n["y"], n["w"], n["h"])
        if n.get("scale", 1.0) < 1.0:
            style += "transform:scale(%.4f);transform-origin:0 0;" % n["scale"]
        inner_html = []
        cls = "w " + t
        tip = text_of(p.get("tooltip"), self.lang)
        if t in ("panel", "window", "scroll") and (p.get("bg") or p.get("color") or t == "window"):
            style += "background:%s;" % color(p.get("color"), "rgba(15,18,26,.92)")
        if t == "window" and p.get("title") is not None:
            inner_html.append('<div class="title">%s</div>' % html.escape(text_of(p["title"], self.lang)))
        if t in ("image", "icon"):
            s = self.src(p.get("src"))
            inner_html.append('<img src="%s">' % s if s else '<div class="ph">%s</div>' % html.escape(str(p.get("src"))))
            if p.get("badge"):
                inner_html.append('<span class="badge">%s</span>' % html.escape(text_of(p["badge"], self.lang)))
            if t == "icon":
                style += "border:2px solid %s;" % color(p.get("color"), "#ccc")
        if t == "text" or t == "countdown":
            al = p.get("align") or ("center" if t == "countdown" else "left")
            style += "color:%s;font-size:%.0fpx;text-align:%s;font-weight:%s;" % (color(p.get("color"), "#f8edcc"), num(p.get("font_size"), 26), al,
                                                                                   "bold" if p.get("bold") else "normal")
            inner_html.append(html.escape(text_of(p.get("text") if t == "text" else (p.get("format") or "$s").replace("$s", text_of(p.get("seconds"), self.lang)), self.lang)))
        if t == "button":
            en = p.get("enabled", True) is not False
            inner_html.append('<div class="btn%s">%s</div>' % ("" if en else " off", html.escape(text_of(p.get("text"), self.lang))))
        if t in ("checkbox", "toggle"):
            inner_html.append('<span class="box">%s</span> %s' % ("✔" if p.get("value") else "", html.escape(text_of(p.get("text"), self.lang))))
        if t in ("radio", "dropdown"):
            opts = [text_of(o.get("text"), self.lang) for o in p.get("options") or [] if isinstance(o, dict)]
            inner_html.append(html.escape(" / ".join(opts)))
        if t == "progress":
            frac = num(p.get("value"), 0) / max(1e-6, num(p.get("max"), 1))
            inner_html.append('<div class="fill" style="width:%.0f%%;background:%s"></div>' % (max(0, min(1, frac)) * 100, color(p.get("color"), "#f2cc75")))
        if t == "slider":
            inner_html.append('<div class="track"></div>')
        if t == "input":
            inner_html.append(html.escape(text_of(p.get("text") or p.get("placeholder"), self.lang)))
        if t == "card":
            c = color(p.get("color"), "#ffffff")
            style += "border:4px solid %s;" % c
            if p.get("badge"):
                inner_html.append('<div class="cbadge" style="color:%s">%s</div>' % (c, html.escape(text_of(p["badge"], self.lang))))
            s = self.src(p.get("icon"))
            if s:
                inner_html.append('<img class="cicon" src="%s">' % s)
            inner_html.append('<div class="ctitle">%s</div><div class="cdesc">%s</div>' % (html.escape(text_of(p.get("title"), self.lang)),
                                                                                         html.escape(text_of(p.get("desc"), self.lang))))
        if t == "tabs":
            inner_html.append('<div class="tabs">%s</div>' % "".join('<span class="%s">%s</span>' % ("sel" if i == n.get("tab") else "", html.escape(x))
                                                                    for i, (x, _) in enumerate(n["tabs"])))
            kids = n["tabs"][n["tab"]][1] if n["tabs"] else []
        else:
            kids = n["children"]
        inner_html.extend(self.node(c) for c in kids)
        title = ' title="%s"' % html.escape(tip) if tip else ""
        ident = p.get("id")
        return '<div class="%s" data-id="%s" style="%s"%s>%s</div>' % (cls, html.escape(str(ident or "")), style, title, "".join(inner_html))


CSS = ("body{margin:0;background:#202630;font-family:'Noto Serif SC',serif}#stage{position:relative;width:1920px;height:1080px;overflow:hidden;"
       "background:linear-gradient(#3a4250,#1b1f27)}.w{position:absolute;box-sizing:border-box}.dim{position:absolute;inset:0;background:#000}"
       ".window{border:3px solid #8d7445}.title{position:absolute;top:44px;left:0;right:0;text-align:center;color:#f2cc75;font-size:40px;font-weight:bold}"
       ".w img{width:100%;height:100%;object-fit:contain}.ph{width:100%;height:100%;outline:1px dashed #999;color:#999;font-size:11px}"
       ".btn{width:100%;height:100%;display:flex;align-items:center;justify-content:center;background:#151515;border:2px solid #8d7445;color:#f8edcc;"
       "font-size:26px;font-weight:bold}.btn.off{opacity:.5}.box{display:inline-block;width:28px;height:28px;border:2px solid #c9a04a;color:#7fe07f;"
       "text-align:center}.checkbox,.toggle,.radio,.dropdown,.input{color:#f8edcc;font-size:24px;display:flex;align-items:center}"
       ".progress{background:#111}.fill{height:100%}.track{height:8px;margin-top:16px;background:#555}.card{background:rgba(15,18,26,.95)}"
       ".cbadge{text-align:center;font-weight:bold;margin-top:18px;font-size:22px}.cicon{display:block;width:120px!important;height:120px!important;margin:10px auto}"
       ".ctitle{color:#fff;text-align:center;font-size:30px;font-weight:bold;margin:8px 16px}.cdesc{color:#ccd1db;font-size:22px;margin:10px 22px}"
       ".badge{position:absolute;right:2px;bottom:0;color:#f8edcc;font-weight:bold;font-size:18px;text-shadow:1px 1px #000}"
       ".tabs span{display:inline-block;width:200px;height:56px;color:#ccd1db;font-size:24px;text-align:center}.tabs .sel{color:#f2cc75;border-bottom:2px solid #f2cc75}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="离线预览 mod 界面（读构建产物的 client.json，写 HTML）")
    ap.add_argument("mod_dir", help="构建产物里的 mod 目录（含 client.json）")
    ap.add_argument("screen", nargs="?", help="界面 id")
    ap.add_argument("--data", help="界面数据 JSON 文件")
    ap.add_argument("--lang", default="SimpleCN")
    ap.add_argument("--sprites", help="gfassets ui-sprites --preview 导出的目录（game: 精灵用它的 PNG）")
    ap.add_argument("--list", action="store_true", help="列出这个 mod 的界面")
    ap.add_argument("--screen-size", default="1920x1080", help="模拟的屏幕分辨率（如 2560x1440、3440x1440、1600x1200）：画布按高度匹配，页面按画布单位画")
    ap.add_argument("-o", "--output", help="HTML 输出路径（缺省 <界面 id>.html）")
    a = ap.parse_args(argv)
    with open(os.path.join(a.mod_dir, "client.json"), encoding="utf-8") as f:
        ui = json.load(f).get("ui") or {}
    screens = dict((s["id"], s) for s in ui.get("screens", []))
    if a.list or not a.screen:
        for sid, s in sorted(screens.items()):
            print("%-24s modal=%s esc_close=%s hash=%s" % (sid, s["modal"], s["esc_close"], s["hash"]))
        return 0
    if a.screen not in screens:
        print("没有界面 %r（有：%s）" % (a.screen, ", ".join(sorted(screens))), file=sys.stderr)
        return 1
    s = screens[a.screen]
    data = dict(s.get("defaults") or {})
    if a.data:
        with open(a.data, encoding="utf-8") as f:
            data.update(json.load(f))
    sw, sh = (float(x) for x in a.screen_size.lower().split("x"))
    cw, ch = canvas_size(sw, sh)
    out = []
    expand(s["layout"], Scope(data), a.lang, out)
    body = ""
    if s["modal"]:
        body += '<div class="dim" style="opacity:%.2f"></div>' % s["dim"]
    if out:
        root = out[0]
        root["w"], root["h"] = size_in(root, cw, ch)
        place(root, cw, ch)
        layout(root)
        fit(root, cw, ch)
        body += Render(ui, a.mod_dir, a.sprites, a.lang).node(root)
    page = ("<!doctype html><meta charset=utf-8><title>%s</title><style>%s</style><div id=stage style=\"width:%.0fpx;height:%.0fpx\">%s</div>"
            % (html.escape(a.screen), CSS, cw, ch, body))
    path = a.output or a.screen + ".html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    print("写入 %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
