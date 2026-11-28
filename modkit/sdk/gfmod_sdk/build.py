"""把 mod 源码目录编译成可分发的 mod 文件夹。"""
import json
import os
import re
import shutil
import tempfile

from .errors import BuildError
from .extract import DeclarationError, read_declarations

__all__ = ["BuildError", "WEAPON_SID_RANGE", "ATTACK_SID_RANGE", "ID_RE", "build", "load_mod_json"]

# 客户端按 1001 <= id <= 1999 判断是不是武器，所以只能用这个范围；是否与游戏现有武器冲突在加载时检查
WEAPON_SID_RANGE = (1001, 1999)
ATTACK_SID_RANGE = (9000, 9999)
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
    ranges = {"weapon": ("武器", WEAPON_SID_RANGE), "attack": ("攻击技能", ATTACK_SID_RANGE),
              "patch_weapon": ("武器", WEAPON_SID_RANGE)}
    seen = {"weapon": {}, "attack": {}}
    for d in decls:
        label, (lo, hi) = ranges[d["kind"]]
        where = "%s:%s" % (d["path"], d["lineno"])
        if not _is_int(d["sid"]):
            raise DeclarationError(d["path"], d["lineno"], "sid 必须是整数")
        if not lo <= d["sid"] <= hi:
            raise DeclarationError(d["path"], d["lineno"],
                                   "sid %d 超出%s区间 [%d, %d]" % (d["sid"], label, lo, hi))
        if d["kind"] == "patch_weapon":
            continue        # 同一 mod 内可对同一 sid 写多个 patch，按声明顺序叠加
        if not _is_int(d["base"]):
            raise DeclarationError(d["path"], d["lineno"], "base 必须是整数")
        if d["sid"] in seen[d["kind"]]:
            raise DeclarationError(d["path"], d["lineno"],
                                   "sid %d 重复，另一处在 %s" % (d["sid"], seen[d["kind"]][d["sid"]]))
        seen[d["kind"]][d["sid"]] = where
    for d in decls:
        if d["kind"] == "patch_weapon" and d["sid"] in seen["weapon"]:
            raise DeclarationError(d["path"], d["lineno"],
                                   "sid %d 是本 mod 新增的武器（另一处在 %s），新增的武器直接在它自己的声明里写，不用 patch_weapon"
                                   % (d["sid"], seen["weapon"][d["sid"]]))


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


def _collect_assets(src_dir, decls):
    """声明里引用的资源文件（相对 mod 根目录、用 / 分隔），校验存在且是 PNG；并把声明里的路径规范化成同一写法。"""
    out = []
    for d in decls:
        look = d.get("look")
        if not look:
            continue
        refs = [("textures", k) for k in look["textures"]] + ([("icon", None)] if look["icon"] else [])
        for field, key in refs:
            raw = look["textures"][key] if field == "textures" else look["icon"]
            rel = os.path.normpath(raw).replace(os.sep, "/")
            if os.path.isabs(raw) or rel.startswith("../") or rel == "..":
                raise DeclarationError(d["path"], d["lineno"], "look 引用的文件必须在 mod 目录内: %s" % raw)
            full = os.path.join(src_dir, rel)
            if not os.path.isfile(full):
                raise DeclarationError(d["path"], d["lineno"], "look 引用的文件不存在: %s" % raw)
            with open(full, "rb") as f:
                if f.read(8) != PNG_MAGIC:
                    raise DeclarationError(d["path"], d["lineno"], "look 引用的文件不是 PNG: %s" % raw)
            if field == "textures":
                look["textures"][key] = rel
            else:
                look["icon"] = rel
            if rel not in out:
                out.append(rel)
    return sorted(out)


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
             "effects": d["effects"], "look": d["look"]}
            for d in sorted((d for d in decls if d["kind"] == "weapon"), key=lambda d: d["sid"])
        ],
    }

    assets = _collect_assets(src_dir, decls)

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
