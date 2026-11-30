"""C# 插件的混淆检测（规则在 data/csharp_obfuscation_rules.json，市场服务端审核复用同一份）。
只读元数据与 IL（dotnet_meta.py，纯标准库），不执行程序集。check(path) -> [(规则 id, 说明, 证据)]，空列表 = 没有命中。
gfmod pack 命中即失败；gfmod build 只警告；gfmod csharp-check --obfuscation 单独检查。"""
import json
import os

from .dotnet_meta import Metadata, MetadataError, opcodes

RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "csharp_obfuscation_rules.json")


def load_rules(path=RULES_PATH):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    return {r["id"]: r for r in doc["rules"]}


def _bad_char(c, ranges):
    o = ord(c)
    return any(lo <= o <= hi for lo, hi in ranges)


def _random_like(name, r):
    """随机名：只有字母数字、不是纯十六进制（编译器的 <PrivateImplementationDetails> 字段是哈希）、大小写 / 字母数字切换频繁（驼峰单词每 5–8 个字符才切一次）。"""
    if not name.isalnum() or not name.isascii():
        return not name.isascii()
    if all(c in "0123456789abcdefABCDEF" for c in name):
        return False

    def cls(c):
        return 0 if c.isdigit() else 1 if c.isupper() else 2
    flips = sum(1 for a, b in zip(name, name[1:]) if cls(a) != cls(b))
    return flips >= r.get("min_flip_ratio", 0.35) * len(name)


def check(path, rules=None):
    rules = rules or load_rules()
    with open(path, "rb") as f:
        data = f.read()
    hits = []

    def hit(rid, evidence):
        hits.append((rid, rules[rid]["desc"], evidence))

    try:
        m = Metadata(data)
    except MetadataError as e:
        if "metadata-anomaly" in rules:
            hit("metadata-anomaly", str(e))
        return hits

    # 名字：类型 / 方法 / 字段（读不出来 = 元数据异常）
    try:
        type_names = [(m.string(r[2]), m.string(r[1])) for r in m.rows("TypeDef")]
        method_names = [m.string(r[3]) for r in m.rows("MethodDef")]
        field_names = [m.string(r[1]) for r in m.rows("Field")]
        ref_names = m.typeref_full_names()
    except MetadataError as e:
        hit("metadata-anomaly", str(e))
        return hits
    defs = [(ns + "." + n) if ns else n for ns, n in type_names]
    simple = [n for _, n in type_names] + method_names + field_names

    r = rules.get("obfuscator-marker")
    if r:
        seen = set(defs) | set(ref_names) | set(n for _, n in type_names)
        found = sorted(x for x in r["names"] if x in seen or any(s.startswith(x + ".") for s in seen))
        if found:
            hit("obfuscator-marker", ", ".join(found))

    r = rules.get("unprintable-names")
    if r:
        bad = [n for n in simple + [ns for ns, _ in type_names] if any(_bad_char(c, r["ranges"]) for c in n)]
        if len(bad) >= r["min_count"]:
            hit("unprintable-names", "%d 个名字，例如 %s" % (len(bad), ", ".join(repr(x) for x in bad[:3])))

    r = rules.get("random-long-names")
    if r:
        longs = [n for n in simple if len(n) >= r["min_length"] and not any(k in n for k in r["compiler_markers"]) and _random_like(n, r)]
        if len(longs) >= r["min_count"]:
            hit("random-long-names", "%d 个长度 >= %d 的名字，例如 %r" % (len(longs), r["min_length"], longs[0][:40] + "…"))

    r = rules.get("module-methods")
    if r and type_names and type_names[0][1] == "<Module>":
        a, b = m.methods_of_type(0)
        if b - a > r["max_methods"]:
            hit("module-methods", "<Module> 有 %d 个方法：%s" % (b - a, ", ".join(repr(x) for x in method_names[a:min(b, a + 4)])))

    r = rules.get("metadata-anomaly")
    if r:
        why = []
        extra = [s for s in m.stream_names if s not in r["allowed_streams"]]
        if extra:
            why.append("多余的元数据流 %s" % extra)
        if len(m.stream_names) != len(set(m.stream_names)):
            why.append("重复的元数据流 %s" % m.stream_names)
        nested = set(row[0] - 1 for row in m.rows("NestedClass"))
        top = [defs[i] for i, (ns, _) in enumerate(type_names) if i not in nested and i > 0]
        dup = sorted(set(x for x in top if top.count(x) > 1))
        if dup:
            why.append("重名的类型 %s" % dup[:3])
        if why:
            hit("metadata-anomaly", "；".join(why))

    r = rules.get("encrypted-strings")
    if r:
        try:
            us = [s for s in m.user_strings() if s]
        except Exception:
            us = []
        rng = rules.get("unprintable-names", {}).get("ranges", [[0, 31], [57344, 63743]])
        weird = [s for s in us if sum(1 for c in s if _bad_char(c, rng) or 0xE000 <= ord(c) <= 0xF8FF) * 2 > len(s)]
        if len(us) >= r["min_strings"] and len(weird) >= r["min_fraction"] * len(us):
            hit("encrypted-strings", "%d / %d 个用户字符串不可读" % (len(weird), len(us)))

    r = rules.get("calli")
    if r:
        n = 0
        for row in m.rows("MethodDef"):
            try:
                il = m.method_il(row[0])
            except (MetadataError, IndexError):
                continue
            if il:
                n += sum(1 for op, _ in opcodes(il) if op == 0x29)
        if n >= r["min_count"]:
            hit("calli", "%d 处 calli" % n)
    return hits


def format_hits(path, hits):
    return "\n".join("  %s：[%s] %s（%s）" % (os.path.basename(path), rid, desc, ev) for rid, desc, ev in hits)
