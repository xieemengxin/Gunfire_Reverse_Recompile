#!/usr/bin/env python3
"""按模块看 GFDIAG 诊断行（开发机工具）。

用法：
  grep_diag.py <日志>... [-k 关键字]... [--samples N] [--all]
  例：grep_diag.py LogOutput.log runtime.log -k skill -k fire       # 只看 GFDIAG skill… / GFDIAG fire…
      grep_diag.py LogOutput.log --all -k res-miss                   # 逐行打印
不给 -k 时按"GFDIAG 后的前两个词"汇总全部诊断：条数 + 最后 N 条样例。日志按 UTF-8 读，读不了按 GBK。
关键字与判据见 gfmod-debug 的 SKILL.md（按模块的总表）与各 modkit/docs/*.md 的「诊断」一节。
"""
import argparse
import collections
import re
import sys

RX = re.compile(r"GFDIAG (\S+)(?: (\S+))?")


def read_lines(path):
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc).splitlines()
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace").splitlines()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("logs", nargs="+")
    p.add_argument("-k", "--key", action="append", default=[], help="GFDIAG 后第一个词的前缀（可多次）")
    p.add_argument("--samples", type=int, default=2)
    p.add_argument("--all", action="store_true", help="逐行打印匹配的行，不汇总")
    a = p.parse_args(argv)
    groups = collections.OrderedDict()
    for path in a.logs:
        for line in read_lines(path):
            m = RX.search(line)
            if not m or (a.key and not any(m.group(1).startswith(k) for k in a.key)):
                continue
            if a.all:
                print(line[m.start():].strip()[:400])
                continue
            second = m.group(2) or ""
            second = second if re.match(r"^[a-zA-Z][\w.-]*$", second) and "=" not in second else ""
            groups.setdefault((m.group(1), second), []).append(line[m.start():].strip())
    if a.all:
        return 0
    for (k1, k2), lines in groups.items():
        print("%5d  GFDIAG %s %s" % (len(lines), k1, k2))
        for l in lines[-a.samples:]:
            print("         " + l[:300])
    if not groups:
        print("没有匹配的 GFDIAG 行")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
