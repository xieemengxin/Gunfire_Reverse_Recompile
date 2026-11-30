"""创意工坊市场（接口约定见 modkit/docs/workshop_api.md）的 SDK 一侧：
  gfmod pack <构建产物目录> -o <市场目录>     产出符合约定的 zip + ModVersion JSON（size / sha256 / declares / fingerprint 自动算）
  gfmod market-index <市场目录>              把一批 pack 产物汇成静态索引（index.json / mods/<id>.json / tags.json）
  gfmod market-serve <市场目录> [--port]     只监听 127.0.0.1 的开发用模拟服务端（标准库实现，GET 接口 + 搜索 / 筛选 / 分页）

市场目录布局：
  files/<id>/<version>/<id>-<version>.zip          压缩包（根目录恰好一个 <id>/，内容即 BepInEx/mods/<id>/ 的布局）
  files/<id>/<version>/<id>-<version>.version.json ModVersion
  files/<id>/<id>.meta.json                        展示信息（名称 / 简介 / 作者 / 标签 / 更新时间 …）
  thumbs/<id>.png                                  缩略图（取 mod 目录的 preview.png）
  index.json  mods/<id>.json  tags.json            market-index 生成
"""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import features
from .errors import BuildError

ALLOWED_EXT = {".json", ".pyc", ".bundle", ".png", ".jpg", ".jpeg", ".txt", ".md", ".fls", ".gfmesh", ".wav", ".ogg", ".mp3", ".bank", ".ttf", ".otf"}
PROTOCOL = 1                      # 与 ModScanner.Protocol 同值：指纹的开头行（单个 mod 的内容指纹，不带平台前缀）
# ModVersion.min_loader 不再写死缺省值：取产物 mod.json 的 min_loader（gfmod build 按功能表 data/loader_features.json 推算，features.for_build_dir）
TAGS = [  # 标签 id -> 显示名（declares 的种类自动映射成标签）
    ("weapons", {"SimpleCN": "武器", "English": "Weapons"}), ("skills", {"SimpleCN": "技能", "English": "Skills"}),
    ("heroes", {"SimpleCN": "英雄", "English": "Heroes"}), ("monsters", {"SimpleCN": "怪物", "English": "Monsters"}),
    ("levels", {"SimpleCN": "关卡", "English": "Levels"}), ("maps", {"SimpleCN": "地图", "English": "Maps"}),
    ("acts", {"SimpleCN": "幕", "English": "Acts"}), ("awakens", {"SimpleCN": "觉醒", "English": "Awakenings"}),
    ("modes", {"SimpleCN": "形态", "English": "Modes"}), ("gameplay", {"SimpleCN": "玩法", "English": "Gameplay"}),
    ("ui", {"SimpleCN": "界面", "English": "UI"}),
]
TAG_IDS = [t for t, _ in TAGS]
KIND_TO_TAG = {"weapons": "weapons", "patches": "weapons", "skills": "skills", "heroes": "heroes", "monsters": "monsters",
               "levels": "levels", "maps": "maps", "acts": "acts", "awakens": "awakens", "modes": "modes"}
SORTS = ("updated", "downloads", "rating", "name")


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def declares_of(client):
    """client.json 里每个顶层数组的编号（条目有 sid 或 id；统一成字符串）——与 loader 的 Declares.FromClientJson 同一规则。"""
    out = {}
    for key in sorted(client):
        v = client[key]
        if not isinstance(v, list):
            continue
        ids = []
        for item in v:
            if not isinstance(item, dict):
                continue
            for k in ("sid", "id"):
                x = item.get(k)
                if isinstance(x, (int, str)) and not isinstance(x, bool):
                    ids.append(str(x))
                    break
        if ids:
            out[key] = ids
    return out


def _optional_files(client):
    """英雄模型里标了 optional 的资源包不进指纹（与 ModScanner.Fingerprint 同一规则）。"""
    opt = set()
    for h in client.get("heroes") or []:
        model = h.get("model") if isinstance(h, dict) else None
        for b in (model or {}).get("bundles") or []:
            if isinstance(b, dict) and b.get("optional") and b.get("file"):
                opt.add(str(b["file"]).replace("\\", "/"))
    return opt


def mod_files(mod_dir):
    out = []
    for root, dirs, files in os.walk(mod_dir):
        dirs.sort()
        for name in files:
            full = os.path.join(root, name)
            out.append((os.path.relpath(full, mod_dir).replace(os.sep, "/"), full))
    out.sort(key=lambda t: t[0])
    return out


def fingerprint(mod_dir, mod_id, version, client):
    """单个 mod 的指纹（与 loader 的 ModScanner.Fingerprint 对只有这一个 mod 时的结果相同）。"""
    optional = _optional_files(client)
    lines = ["gfmod:%d" % PROTOCOL, "%s@%s" % (mod_id, version)]
    for rel, full in mod_files(mod_dir):
        if rel in optional:
            continue
        with open(full, "rb") as f:
            lines.append("%s:%s" % (rel, hashlib.sha256(f.read()).hexdigest().upper()))
    return hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()


def csharp_dll(rel):
    """市场唯一放行的可执行文件：mod 的 C# 插件 csharp/<文件>.dll（只在这个目录，不能有子目录；与 MarketRules.CsharpDll 同一规则）。"""
    parts = rel.split("/")
    return len(parts) == 2 and parts[0] == "csharp" and parts[1].lower().endswith(".dll") and len(parts[1]) > 4


def _check_files(mod_dir):
    bad = []
    for rel, _ in mod_files(mod_dir):
        ext = os.path.splitext(rel)[1].lower()
        if ext not in ALLOWED_EXT and not csharp_dll(rel):
            bad.append(rel)
    if bad:
        raise BuildError("构建产物里有市场不允许的文件类型（只允许 %s）: %s" % (" ".join(sorted(ALLOWED_EXT)), ", ".join(bad[:10])))


def _check_obfuscation(mod_dir):
    """混淆的 C# 插件不允许上传：csharp/*.dll 命中任何一条混淆规则（data/csharp_obfuscation_rules.json，服务端审核同一份）就拒绝打包。"""
    from . import csharp
    dlls = [rel.split("/", 1)[1] for rel, _ in mod_files(mod_dir) if csharp_dll(rel)]
    found = csharp.obfuscation_hits(os.path.join(mod_dir, "csharp"), dlls)
    if found:
        raise BuildError("C# 插件疑似混淆，市场不收混淆的插件（规则见 gfmod_sdk/data/csharp_obfuscation_rules.json）：\n" + csharp.obfuscation_report(found))


def _zip_bytes(mod_dir, mod_id):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, full in mod_files(mod_dir):
            info = zipfile.ZipInfo("%s/%s" % (mod_id, rel), date_time=(1980, 1, 1, 0, 0, 0))   # 固定时间戳：同样的内容得到同样的包
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            with open(full, "rb") as f:
                z.writestr(info, f.read())
    return buf.getvalue()


def _loc(v, default):
    if isinstance(v, str):
        return {"": v}
    if isinstance(v, dict) and v:
        return dict(v)
    return {"": default}


def pack(mod_dir, out_dir, now=None):
    """打包一个构建产物目录（gfmod build 的输出 build/<id>）。返回 (zip 路径, ModVersion 字典)。"""
    mod_dir = os.path.abspath(str(mod_dir))
    meta = _read_json(os.path.join(mod_dir, "mod.json"))
    mid, ver = meta.get("id"), meta.get("version")
    if not isinstance(mid, str) or not re.match(r"^[a-z][a-z0-9_]*$", mid or ""):
        raise BuildError("mod.json: id 不合法: %r" % (mid,))
    if not isinstance(ver, str) or not ver:
        raise BuildError("mod.json: version 必须是非空字符串")
    if not os.path.isfile(os.path.join(mod_dir, "client.json")):
        raise BuildError("没有 client.json：先用 gfmod build 构建，再对 build/<id> 打包")
    _check_files(mod_dir)
    _check_obfuscation(mod_dir)
    client = _read_json(os.path.join(mod_dir, "client.json"))
    data = _zip_bytes(mod_dir, mid)
    vdir = os.path.join(out_dir, "files", mid, ver)
    os.makedirs(vdir, exist_ok=True)
    zpath = os.path.join(vdir, "%s-%s.zip" % (mid, ver))
    with open(zpath, "wb") as f:
        f.write(data)
    declares = declares_of(client)
    has_csharp = any(csharp_dll(rel) for rel, _ in mod_files(mod_dir))
    # 与 gfmod build 同一个值：产物 mod.json 顶层的 min_loader（功能表推算）；旧 SDK 打的产物没有它时按产物重新推算（features.for_build_dir）
    min_loader = features.for_build_dir(mod_dir)
    version = {
        "version": ver,
        "download": "files/%s/%s/%s-%s.zip" % (mid, ver, mid, ver),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "min_loader": min_loader,
        "has_csharp": has_csharp,
        "conflicts": list(meta.get("conflicts") or []),   # mod.json 的 conflicts：客户端下载前据此判冲突（与已装且启用的 mod 双向）                  # 安装前客户端要求使用者确认（可执行代码），装好后启用前还要再确认
        "game_versions": list(meta.get("game_versions") or []),
        "requires": [{"id": r} if isinstance(r, str) else r for r in meta.get("requires") or []],
        "declares": declares,
        "fingerprint": fingerprint(mod_dir, mid, ver, client),
        "changelog": meta.get("changelog") or "",
    }
    _write_json(os.path.join(vdir, "%s-%s.version.json" % (mid, ver)), version)
    tags = sorted({KIND_TO_TAG[k] for k in declares if k in KIND_TO_TAG}) or ["gameplay"]
    desc = _loc(meta.get("description"), "")
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _write_json(os.path.join(out_dir, "files", mid, "%s.meta.json" % mid), {
        "id": mid, "name": _loc(meta.get("name"), mid), "summary": desc, "description": desc, "author": meta.get("author") or "",
        "homepage": meta.get("homepage") or "", "tags": tags, "downloads": 0, "rating": 0, "updated_at": stamp,
    })
    prev = os.path.join(mod_dir, meta.get("preview") or "preview.png")
    if os.path.isfile(prev):
        os.makedirs(os.path.join(out_dir, "thumbs"), exist_ok=True)
        shutil.copyfile(prev, os.path.join(out_dir, "thumbs", mid + os.path.splitext(prev)[1].lower()))
    return zpath, version


def _version_key(v):
    parts = re.split(r"[.\-+]", v.lstrip("vV"))
    nums = []
    for p in parts:
        nums.append(int(p) if p.isdigit() else -1)
    return nums


def build_index(market_dir):
    """汇总 files/<id>/**.version.json 与 <id>.meta.json，写 index.json / mods/<id>.json / tags.json。返回条目数。"""
    items = []
    files_dir = os.path.join(market_dir, "files")
    if not os.path.isdir(files_dir):
        raise BuildError("市场目录里没有 files/（先用 gfmod pack 产出）: %s" % market_dir)
    for mid in sorted(os.listdir(files_dir)):
        mdir = os.path.join(files_dir, mid)
        meta_path = os.path.join(mdir, mid + ".meta.json")
        if not os.path.isfile(meta_path):
            continue
        meta = _read_json(meta_path)
        versions = []
        for ver in os.listdir(mdir):
            vp = os.path.join(mdir, ver, "%s-%s.version.json" % (mid, ver))
            if os.path.isfile(vp):
                versions.append(_read_json(vp))
        if not versions:
            continue
        versions.sort(key=lambda v: _version_key(v["version"]), reverse=True)
        thumb = None
        for ext in (".png", ".jpg", ".jpeg"):
            if os.path.isfile(os.path.join(market_dir, "thumbs", mid + ext)):
                thumb = "thumbs/%s%s" % (mid, ext)
        summary = {"id": mid, "name": meta["name"], "summary": meta["summary"], "author": meta["author"], "tags": meta["tags"], "thumbnail": thumb or "",
                   "latest": versions[0], "downloads": meta.get("downloads", 0), "rating": meta.get("rating", 0), "updated_at": meta["updated_at"]}
        detail = dict(summary)
        detail.update({"description": meta["description"], "screenshots": [], "versions": versions, "homepage": meta.get("homepage", "")})
        _write_json(os.path.join(market_dir, "mods", mid + ".json"), detail)
        items.append(summary)
    _write_json(os.path.join(market_dir, "index.json"), {"total": len(items), "page": 1, "page_size": len(items), "items": items})
    _write_json(os.path.join(market_dir, "tags.json"), {"tags": [{"id": t, "name": n} for t, n in TAGS]})
    return len(items)


# ---------------------------------------------------------------- 模拟服务端

def _name_text(m, lang="SimpleCN"):
    return m.get(lang) or m.get("English") or m.get("") or next(iter(m.values()), "")


def query_mods(items, q="", tag="", sort="updated", page=1, page_size=20):
    """搜索（id / 名称 / 简介 / 作者包含，不分大小写）、标签筛选、排序、分页。返回 (total, 本页条目)。"""
    q = (q or "").strip().lower()
    out = []
    for it in items:
        hay = " ".join([it["id"], it.get("author", "")] + list(it["name"].values()) + list(it.get("summary", {}).values())).lower()
        if q and q not in hay:
            continue
        if tag and tag not in it.get("tags", []):
            continue
        out.append(it)
    if sort == "downloads":
        out.sort(key=lambda i: -i.get("downloads", 0))
    elif sort == "rating":
        out.sort(key=lambda i: -i.get("rating", 0))
    elif sort == "name":
        out.sort(key=lambda i: _name_text(i["name"]).lower())
    else:
        out.sort(key=lambda i: i.get("updated_at", ""), reverse=True)
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    return len(out), out[(page - 1) * page_size: page * page_size]


def make_handler(market_dir):
    class Handler(BaseHTTPRequestHandler):
        server_version = "GFModMarketDev/1"

        def log_message(self, fmt, *args):
            sys.stderr.write("[market] %s\n" % (fmt % args))

        def _send(self, status, body, ctype="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status, code, message):
            self._send(status, {"error": {"code": code, "message": message}})

        def do_GET(self):
            url = urlparse(self.path)
            path = unquote(url.path)
            qs = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if path == "/api/v1/mods":
                    index = _read_json(os.path.join(market_dir, "index.json"))
                    sort = qs.get("sort") or "updated"
                    if sort not in SORTS:
                        return self._error(400, "bad_sort", "sort 只能是 %s" % "|".join(SORTS))
                    try:
                        page, size = int(qs.get("page") or 1), int(qs.get("page_size") or 20)
                    except ValueError:
                        return self._error(400, "bad_page", "page / page_size 必须是整数")
                    total, items = query_mods(index["items"], qs.get("q", ""), qs.get("tag", ""), sort, page, size)
                    return self._send(200, {"total": total, "page": max(1, page), "page_size": max(1, min(100, size)), "items": items})
                if path == "/api/v1/tags":
                    return self._send(200, _read_json(os.path.join(market_dir, "tags.json")))
                m = re.match(r"^/api/v1/mods/([a-z][a-z0-9_]*)$", path)
                if m:
                    f = os.path.join(market_dir, "mods", m.group(1) + ".json")
                    if not os.path.isfile(f):
                        return self._error(404, "not_found", "没有这个 mod: " + m.group(1))
                    return self._send(200, _read_json(f))
                if path.startswith("/files/") or path.startswith("/thumbs/"):
                    root = os.path.realpath(market_dir)
                    f = os.path.realpath(os.path.join(root, path.lstrip("/")))
                    if not f.startswith(root + os.sep) or not os.path.isfile(f):
                        return self._error(404, "not_found", "没有这个文件")
                    ctype = {".zip": "application/zip", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".json": "application/json"}.get(os.path.splitext(f)[1].lower(), "application/octet-stream")
                    with open(f, "rb") as fh:
                        return self._send(200, fh.read(), ctype)
                return self._error(404, "not_found", "未知接口: " + path)
            except Exception as e:  # 开发用服务端：任何内部错误都按约定的错误体返回
                return self._error(500, "internal", str(e))

        def do_POST(self):
            self._error(405, "method_not_allowed", "只支持 GET")

        do_PUT = do_DELETE = do_POST

    return Handler


def make_server(market_dir, port=0):
    """只监听 127.0.0.1。port=0 取空闲端口。"""
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(os.path.abspath(market_dir)))


# ---------------------------------------------------------------- 命令行

def cmd_pack(args):
    try:
        for d in args.mod_dirs:
            zpath, v = pack(d, args.out)
            print("已打包 %s  size=%d sha256=%s" % (os.path.relpath(zpath), v["size"], v["sha256"][:16]))
        n = build_index(args.out)
        print("索引已更新：%d 个 mod（%s）" % (n, os.path.join(args.out, "index.json")))
        return 0
    except BuildError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 1


def cmd_index(args):
    try:
        print("索引已生成：%d 个 mod" % build_index(args.market_dir))
        return 0
    except BuildError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 1


def cmd_serve(args):
    if not os.path.isfile(os.path.join(args.market_dir, "index.json")):
        print("错误: 没有 index.json，先运行 gfmod market-index", file=sys.stderr)
        return 1
    srv = make_server(args.market_dir, args.port)
    print("市场模拟服务端 http://127.0.0.1:%d （只监听本机；Workshop.ServerUrl=http://127.0.0.1:%d）  Ctrl+C 停止" % (srv.server_port, srv.server_port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def register(sub):
    p = sub.add_parser("pack", help="把构建产物打成市场 zip + ModVersion JSON，并更新索引（见 docs/workshop_api.md）")
    p.add_argument("mod_dirs", nargs="+", help="gfmod build 的输出目录（build/<id>）")
    p.add_argument("-o", "--out", required=True, help="市场目录")
    p.set_defaults(fn=cmd_pack)
    i = sub.add_parser("market-index", help="把市场目录里的 pack 产物汇成静态索引")
    i.add_argument("market_dir")
    i.set_defaults(fn=cmd_index)
    s = sub.add_parser("market-serve", help="开发用：只监听 127.0.0.1 的市场模拟服务端")
    s.add_argument("market_dir")
    s.add_argument("--port", type=int, default=8787)
    s.set_defaults(fn=cmd_serve)
