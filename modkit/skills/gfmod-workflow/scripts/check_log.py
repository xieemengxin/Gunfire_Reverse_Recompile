#!/usr/bin/env python3
"""读启动回报与日志，按 GFMod 的判据给出结论（开发机工具，不在游戏里跑）。

用法：
  check_log.py --dir <取回日志的目录> [--mods id1,id2]
  check_log.py --report report.json --log LogOutput.log [--runtime runtime.log] [--mods ...]

--dir 下认这几个文件名：report.json、LogOutput.log、runtime.log（deploy.sh 会把它们从测试机取到一个临时目录）。
判据（gfmod-workflow / gfmod-debug 的 SKILL.md）：
  - report.json 存在且 ok 为 true（false 时打印 stage 与 error 原文）；
  - LogOutput.log 里没有 PATCHFAIL、[Error；
  - 没有属于这些 mod 的 GFDIAG res-miss（owner=<mod id>）、没有 shader-missing / bundle-failed；
  - 没有 GFDIAG scan skip（扫描阶段被剔出的 mod：解析失败 / 需要更新的加载器；给了 --mods 时只算这些 mod）；
  - runtime.log 里没有 logic-error / Traceback。
退出码：0 全部通过；1 有问题；2 缺文件（回报还没写出来）。
"""
import argparse
import json
import os
import re
import sys

ERROR_PATTERNS = (
    ("PATCHFAIL", re.compile(r"PATCHFAIL")),
    ("[Error", re.compile(r"\[Error")),
    ("shader-missing", re.compile(r"GFDIAG \S* ?shader-missing|shader-missing")),
    ("bundle-failed", re.compile(r"bundle-failed")),
)
RUNTIME_PATTERNS = (
    ("logic-error", re.compile(r"logic-error")),
    ("Traceback", re.compile(r"Traceback \(most recent call last\)")),
)


def read_text(path):
    if not path or not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace")


def scan(lines, patterns, limit=8):
    out = []
    for label, rx in patterns:
        hits = [l for l in lines if rx.search(l)]
        if hits:
            out.append((label, hits[:limit], len(hits)))
    return out


def res_miss(lines, mods):
    hits = [l for l in lines if "GFDIAG res-miss" in l]
    if mods:
        hits = [l for l in hits if any(("owner=%s" % m) in l for m in mods)]
    return hits


def scan_skips(lines, mods):
    """GFDIAG scan skip folder=<目录> id=<id> status=…：扫描阶段被剔出的 mod（其它 mod 照常加载）。"""
    hits = [l for l in lines if "GFDIAG scan skip" in l]
    if mods:
        hits = [l for l in hits if any(re.search(r"\b(folder|id)=%s\b" % re.escape(m), l) for m in mods)]
    return hits


_TS = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ")


def this_session(lines, lead=120):
    """runtime.log 是追加写的，跨多次启动。只取本次启动的部分：最后一条 "boot " 行的时间往前 lead 秒（登记阶段的输出）起，
    之后的全部行（没有时间戳的行，如 Traceback 的续行，跟随它前面最近的带时间戳的行）。找不到 boot 行时原样返回。"""
    import datetime
    boot = None
    for l in lines:
        m = _TS.match(l)
        if m and " boot " in l:
            boot = m.group(1)
    if boot is None:
        return lines
    fmt = "%Y-%m-%d %H:%M:%S"
    start = datetime.datetime.strptime(boot, fmt) - datetime.timedelta(seconds=lead)
    out, keep = [], False
    for l in lines:
        m = _TS.match(l)
        if m:
            try:
                keep = datetime.datetime.strptime(m.group(1), fmt) >= start
            except ValueError:
                pass
        if keep:
            out.append(l)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--dir")
    p.add_argument("--report")
    p.add_argument("--log")
    p.add_argument("--runtime")
    p.add_argument("--mods", default="", help="逗号分隔的 mod id：res-miss 只算属于它们的（缺省全部算）")
    a = p.parse_args(argv)
    if a.dir:
        a.report = a.report or os.path.join(a.dir, "report.json")
        a.log = a.log or os.path.join(a.dir, "LogOutput.log")
        a.runtime = a.runtime or os.path.join(a.dir, "runtime.log")
    mods = [m for m in a.mods.split(",") if m]
    problems = 0

    report = read_text(a.report)
    if report is None:
        print("report.json：没有（逻辑层还没回报：游戏没进到登录后、或引导代码没送进去；看 LogOutput.log）")
        return 2
    try:
        r = json.loads(report)
    except ValueError:
        print("report.json：不是 JSON（可能正在写）：%r" % report[:200])
        return 2
    if r.get("ok") is True:
        keys = [k for k in ("mods", "weapons", "skills", "heroes", "monsters", "levels", "maps") if r.get(k)]
        print("report.json：ok=true  " + "  ".join("%s=%s" % (k, r[k]) for k in keys))
    else:
        problems += 1
        print("report.json：ok=%s stage=%s" % (r.get("ok"), r.get("stage")))
        print("  error:\n" + "\n".join("    " + l for l in str(r.get("error", "")).splitlines()[-25:]))

    log = read_text(a.log)
    if log is None:
        print("LogOutput.log：没有")
        problems += 1
    else:
        lines = log.splitlines()
        found = scan(lines, ERROR_PATTERNS)
        miss = res_miss(lines, mods)
        if miss:
            found.append(("res-miss" + (" (owner=%s)" % ",".join(mods) if mods else ""), miss[:8], len(miss)))
        skips = scan_skips(lines, mods)
        if skips:
            found.append(("scan skip（这些 mod 没加载，其它照常）", skips[:8], len(skips)))
        if not found:
            print("LogOutput.log：没有 PATCHFAIL / [Error / res-miss / shader-missing / bundle-failed / scan skip")
        for label, hits, n in found:
            problems += 1
            print("LogOutput.log：%s × %d" % (label, n))
            for l in hits:
                print("    " + l.strip()[:300])

    rt = read_text(a.runtime)
    if rt is not None:
        found = scan(this_session(rt.splitlines()), RUNTIME_PATTERNS)
        if not found:
            print("runtime.log：没有 logic-error / Traceback")
        for label, hits, n in found:
            problems += 1
            print("runtime.log：%s × %d" % (label, n))
            for l in hits:
                print("    " + l.strip()[:300])
    print("结论：%s" % ("通过" if not problems else "有 %d 类问题（排查见 gfmod-debug 的 SKILL.md）" % problems))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
