#!/usr/bin/env python3
"""用游戏里真实的 MonoBehaviour 原始数据验证桩的字段布局。

做法：按 stubmodel 推出的序列化字段列表，自己写的解码器顺序读 MonoBehaviour 的原始字节
（头：m_GameObject(12) m_Enabled(1+pad) m_Script(12) m_Name(string)，其后就是脚本字段），
判据：1) 恰好消耗完全部字节；2) 值合理（float 有限、bool 为 0/1、字符串可解码、枚举值在定义内、
本文件内的对象引用能找到且类型符合字段类型）。

用法：python3 verify_layout.py [--weapons 1002,1202,1404] [--dirs res/characters/monsters/common/2101] [--types ...] [--dump ...] [--json 结果.json]
需要：gfassets 索引（modkit/dev/build/assets/index.json）与对应武器包已缓存到 build/assets/cache。
--dirs：额外按资源目录取包（怪物预制体上的 HitedShakeCtrl / FlawInfo 等桩用原版怪物的实例核对；--weapons "" 只查这些目录）。
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(MODKIT, "assets"))
from stubmodel import PRIMS, Kind, TypeDB  # noqa: E402

WORK = os.path.join(MODKIT, "dev", "build", "stubs", "work")

# 字段类型名 -> 允许的 Unity 对象类名
OBJ_CLASSES = {
    "GameObject": {"GameObject"},
    "Transform": {"Transform", "RectTransform"},
    "RectTransform": {"RectTransform"},
    "Material": {"Material"},
    "Animator": {"Animator"},
    "Camera": {"Camera"},
    "Light": {"Light"},
    "Mesh": {"Mesh"},
    "AudioClip": {"AudioClip"},
    "Renderer": {"MeshRenderer", "SkinnedMeshRenderer", "ParticleSystemRenderer", "TrailRenderer", "LineRenderer", "SpriteRenderer"},
    "ParticleSystem": {"ParticleSystem"},
    "Collider": {"BoxCollider", "SphereCollider", "CapsuleCollider", "MeshCollider"},
    "Rigidbody": {"Rigidbody"},
    "AudioSource": {"AudioSource"},
    "Texture": {"Texture2D", "RenderTexture", "Cubemap"},
    "Texture2D": {"Texture2D"},
    "Sprite": {"Sprite"},
    "RuntimeAnimatorController": {"AnimatorController", "AnimatorOverrideController"},
}


WITH_TYPENAME = False


class Bad(Exception):
    pass


class Reader:
    def __init__(self, db: TypeDB, sf, buf: bytes, start: int, script_class_of):
        self.db = db
        self.sf = sf
        self.b = buf
        self.p = start
        self.script_class_of = script_class_of
        self.warn = []
        self.with_typename = WITH_TYPENAME
        self.nvals = 0
        self.nrefs_local = 0
        self.nrefs_ext = 0
        self.nrefs_null = 0

    def need(self, n):
        if self.p + n > len(self.b):
            raise Bad("越界：位置 %d 需要 %d 字节，总长 %d" % (self.p, n, len(self.b)))

    def align(self):
        self.p = (self.p + 3) & ~3

    def u(self, fmt, size):
        self.need(size)
        v = struct.unpack_from("<" + fmt, self.b, self.p)[0]
        self.p += size
        return v

    def read(self, k: Kind, path: str, in_array=False):
        t = k.tag
        self.nvals += 1
        if t == "prim":
            v = self.u(k.fmt, k.size)
            if k.fmt == "?" and self.b[self.p - 1] not in (0, 1):
                raise Bad("%s: bool=%d" % (path, self.b[self.p - 1]))
            if k.fmt in "fd" and not math.isfinite(v):
                raise Bad("%s: 非有限浮点 %r" % (path, v))
            if k.fmt in "fd" and abs(v) > 1e12:
                self.warn.append("%s: 浮点过大 %r" % (path, v))
            if k.size < 4 and not in_array:
                self.align()
            return v
        if t == "string":
            n = self.u("i", 4)
            if n < 0 or self.p + n > len(self.b):
                raise Bad("%s: 字符串长度 %d 不合理" % (path, n))
            raw = self.b[self.p:self.p + n]
            self.p += n
            try:
                s = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise Bad("%s: 字符串不是 UTF-8" % path)
            if any(ord(c) < 32 and c not in "\t\r\n" for c in s):
                raise Bad("%s: 字符串含控制字符" % path)
            self.align()
            return s
        if t == "enum":
            sz = k.size
            fmt = {1: "B", 2: "h", 4: "i", 8: "q"}[sz]
            v = self.u(fmt, sz)
            vals = {int(f["const"]) for f in k.td["fields"] if f["literal"] and f["const"] is not None}
            if v not in vals:
                # [Flags] 组合：每一位都应是某个已定义值的位
                bits = 0
                for x in vals:
                    bits |= x
                if v & ~bits:
                    self.warn.append("%s: 枚举 %s 值 %d 不在定义内" % (path, k.td["name"], v))
            if sz < 4 and not in_array:
                self.align()
            return v
        if t == "obj":
            fid = self.u("i", 4)
            pid = self.u("q", 8)
            if pid == 0:
                self.nrefs_null += 1
                return None
            if fid == 0:
                o = self.sf.objects.get(pid)
                if o is None:
                    raise Bad("%s: 引用的 path_id %d 不在本文件" % (path, pid))
                self.nrefs_local += 1
                self.check_ref_type(k, o, path)
            else:
                if not (0 < fid <= len(self.sf.externals)):
                    raise Bad("%s: file_id %d 越界" % (path, fid))
                self.nrefs_ext += 1
            return (fid, pid)
        if t == "inline":
            return {n: self.read(fk, path + "." + n) for n, fk, _ in k.fields}
        if t == "array":
            n = self.u("i", 4)
            if n < 0 or n > len(self.b) - self.p + 1 and k.elem.tag != "inline":
                raise Bad("%s: 数组长度 %d 不合理" % (path, n))
            if n > len(self.b):
                raise Bad("%s: 数组长度 %d 不合理" % (path, n))
            out = [self.read(k.elem, "%s[%d]" % (path, i), True) for i in range(n)]
            self.align()
            return out
        if t == "special":
            return self.read_special(k, path)
        raise Bad("未知种类 " + t)

    def read_special(self, k, path):
        if k.name == "AnimationCurve":
            n = self.u("i", 4)
            if n < 0 or n * 28 > len(self.b) - self.p:
                raise Bad("%s: 曲线关键帧数 %d 不合理" % (path, n))
            for i in range(n):
                vals = struct.unpack_from("<4fi2f", self.b, self.p)
                self.p += 28
                if not all(math.isfinite(x) or math.isinf(x) for x in vals[:4] + vals[5:]):
                    raise Bad("%s: 关键帧含 NaN" % path)
            self.align()
            pre, post, order = struct.unpack_from("<3i", self.b, self.p) if self.p + 12 <= len(self.b) else (None,) * 3
            self.need(12)
            self.p += 12
            if pre not in range(0, 8) or post not in range(0, 8):
                raise Bad("%s: 曲线 pre/post=%s/%s 不合理" % (path, pre, post))
            return ("curve", n)
        if k.name == "UnityEvent":
            # UnityEventBase：m_PersistentCalls{m_Calls[PersistentCall]} + m_TypeName（2018.4）
            n = self.u("i", 4)
            if n < 0 or n > 1000:
                raise Bad("%s: UnityEvent 回调数 %d 不合理" % (path, n))
            for i in range(n):
                self.u("i", 4); self.u("q", 8)                    # m_Target
                self.read(Kind("string"), path + ".m_MethodName")
                self.u("i", 4)                                     # m_Mode
                self.u("i", 4); self.u("q", 8)                    # m_ObjectArgument
                self.read(Kind("string"), path + ".m_ObjectArgumentAssemblyTypeName")
                self.u("i", 4); self.u("f", 4)                    # m_IntArgument m_FloatArgument
                self.read(Kind("string"), path + ".m_StringArgument")
                self.u("B", 1); self.align()                       # m_BoolArgument
                self.u("i", 4)                                     # m_CallState
            if self.with_typename:
                self.read(Kind("string"), path + ".m_TypeName")
            return ("event", n)
        if k.name == "Color32":
            self.u("I", 4)
            return None
        if k.name == "Gradient":
            # 2018.4：key0..7（每个 4 个 float）+ ctime0..7/atime0..7（uint16）+ m_Mode(int) + 两个 uint8 + 对齐
            self.need(8 * 16 + 16 * 2 + 4 + 2)
            self.p += 8 * 16 + 16 * 2 + 4 + 2
            self.align()
            return "gradient"
        raise Bad("未处理的特殊类型 " + k.name)

    def check_ref_type(self, k: Kind, o, path):
        want = k.td["name"]
        actual = o.type.name
        if k.td["asm"].startswith("UnityEngine") or k.td["asm"] in ("mscorlib",):
            if want == "Object":
                return
            allowed = OBJ_CLASSES.get(want)
            if allowed is not None and actual not in allowed:
                raise Bad("%s: 字段类型 %s 却引用了 %s" % (path, want, actual))
        else:
            if actual != "MonoBehaviour":
                raise Bad("%s: 字段类型 %s 却引用了 %s" % (path, want, actual))
            cls = self.script_class_of(self.sf, o)
            if cls is not None:
                names = {c["name"] for c in self.db.chain_by_name(cls)} if hasattr(self.db, "chain_by_name") else None
                if names is not None and want not in names:
                    raise Bad("%s: 字段类型 %s 却引用了脚本 %s" % (path, want, cls))


def mono_header(raw: bytes):
    p = 12
    p += 4
    fid, pid = struct.unpack_from("<iq", raw, p)
    p += 12
    (n,) = struct.unpack_from("<I", raw, p)
    p += 4 + ((n + 3) & ~3)
    return (fid, pid), p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weapons", default="1002,1202,1404")
    ap.add_argument("--dirs", default="")
    ap.add_argument("--types", default=os.path.join(WORK, "types_all.json"))
    ap.add_argument("--dump", default=os.path.join(WORK, "dump", "dump.cs"))
    ap.add_argument("--json")
    ap.add_argument("--control", choices=["no-serializefield", "all-fields", "no-align"],
                    help="负对照：故意用错误规则，应当出现不吻合，用来证明验证有区分力")
    a = ap.parse_args()

    from gfassets.index import Index
    from gfassets.export_weapon import Store
    from gfassets import paths

    db = TypeDB(a.types, a.dump)
    # 按名字取类型链（用于引用类型检查）
    by_name = collections.defaultdict(list)
    for t in db.types:
        if not t["decl"] and not db.is_game(t) is False:
            by_name[t["name"]].append(t)

    def chain_by_name(n):
        ts = by_name.get(n)
        return db.chain(ts[0]) if ts else []

    db.chain_by_name = chain_by_name

    if a.control == "no-serializefield":
        db.has_serialize_field = lambda td, f: False
    elif a.control == "all-fields":
        db.has_serialize_field = lambda td, f: True
    elif a.control == "no-align":
        Reader.align = lambda self: None
    idx = Index.load()
    store = Store(idx, paths.CACHE_DIR)

    # 收集武器预制体所在的包
    bundles = collections.OrderedDict()
    for w in [x for x in a.weapons.split(",") if x]:
        for _, _, b in idx.entries_in_dir("res/characters/weapons/" + w):
            bundles.setdefault(b, set()).add(w)
    for d in [x for x in a.dirs.split(",") if x]:
        for _, _, b in idx.entries_in_dir(d.lower()):
            bundles.setdefault(b, set()).add(d)
    print("包：", {b: sorted(ws) for b, ws in bundles.items()})

    script_cache = {}

    def script_info(sf, o):
        raw = o.get_raw_data()
        (fid, pid), _ = mono_header(raw)
        r = store.resolve(sf, {"m_FileID": fid, "m_PathID": pid})
        if r is None:
            return None
        key = (r[0].name, r[1].path_id)
        if key not in script_cache:
            tr = r[1].read_typetree()
            script_cache[key] = (tr.get("m_ClassName"), tr.get("m_Namespace") or "", (tr.get("m_AssemblyName") or "").replace(".dll", ""))
        return script_cache[key]

    def script_class_of(sf, o):
        i = script_info(sf, o)
        return i[0] if i else None

    results = collections.OrderedDict()  # (asm, ns, cls) -> dict
    for b in bundles:
        env = store.load_bundle(b)
        for cab, sf in env.cabs.items():
            if not hasattr(sf, "objects"):
                continue
            for pid, o in sf.objects.items():
                if o.type.name != "MonoBehaviour":
                    continue
                raw = o.get_raw_data()
                info = script_info(sf, o)
                if info is None:
                    continue
                cls, ns, asm = info
                key = (asm, ns, cls)
                r = results.setdefault(key, {"n": 0, "ok": 0, "sizes": [], "used": [], "fields": None, "errors": collections.Counter(), "warns": collections.Counter(),
                                              "refs": [0, 0, 0], "nvals": 0, "weapons": set(bundles[b])})
                r["n"] += 1
                td = db.by_asm_full.get((asm, (ns + "." if ns else "") + cls))
                if td is None:
                    r["errors"]["类型不在元数据里"] += 1
                    continue
                fields = db.serialized_fields(td)
                r["fields"] = len(fields)
                (_, _), start = mono_header(raw)
                total = len(raw) - start
                r["sizes"].append(total)
                rd = Reader(db, sf, raw, start, script_class_of)
                try:
                    for n, k, _ in fields:
                        rd.read(k, n)
                    used = rd.p - start
                    r["used"].append(used)
                    if used == total:
                        r["ok"] += 1
                    else:
                        r["errors"]["未消耗完：用 %d / 共 %d" % (used, total)] += 1
                except Bad as e:
                    r["used"].append(rd.p - start)
                    r["errors"][str(e)] += 1
                for w in rd.warn:
                    r["warns"][w] += 1
                r["refs"][0] += rd.nrefs_local
                r["refs"][1] += rd.nrefs_ext
                r["refs"][2] += rd.nrefs_null
                r["nvals"] += rd.nvals

    print()
    print("%-28s %5s %6s %-13s %-13s %s" % ("脚本类", "字段", "实例", "原始字节", "消耗字节", "吻合"))
    allok = True
    for (asm, ns, cls), r in sorted(results.items(), key=lambda kv: kv[0][2]):
        sz = sorted(set(r["sizes"]))
        us = sorted(set(r["used"]))
        fm = lambda xs: (str(xs[0]) if len(xs) == 1 else "%d..%d" % (xs[0], xs[-1])) if xs else "-"
        flag = "OK %d/%d" % (r["ok"], r["n"]) if r["ok"] == r["n"] else "FAIL %d/%d" % (r["ok"], r["n"])
        allok &= r["ok"] == r["n"]
        name = (ns + "." if ns else "") + cls
        print("%-28s %5s %6d %-13s %-13s %s  引用 本地/外部/空 %d/%d/%d%s" % (
            name[:28], r["fields"], r["n"], fm(sz), fm(us), flag, *r["refs"], "" if asm == "Assembly-CSharp" else "  [%s]" % asm))
        for e, c in r["errors"].items():
            print("      错误 x%d: %s" % (c, e))
        for e, c in list(r["warns"].items())[:3]:
            print("      警告 x%d: %s" % (c, e))
    print("\n全部吻合" if allok else "\n存在不吻合项")
    if db.warnings:
        print("模型警告：", sorted(set(db.warnings))[:10])
    if a.json:
        out = {"%s|%s|%s" % k: {"fields": v["fields"], "n": v["n"], "ok": v["ok"], "sizes": sorted(set(v["sizes"])), "used": sorted(set(v["used"])),
                                "errors": dict(v["errors"]), "warns": dict(v["warns"]), "weapons": sorted(v["weapons"])} for k, v in results.items()}
        json.dump(out, open(a.json, "w"), ensure_ascii=False, indent=1)
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
