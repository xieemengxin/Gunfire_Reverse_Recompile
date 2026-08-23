#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pycdc 反编译质量回归：pyc -> pycdc -> py -> 回编译 -> convert -> 字节码比对。

这条链路把「反编译出来的源码能不能编回去、编回去还是不是同一份逻辑」变成一个
可重复的数字，用来验证 pycdc 的改动有没有引入回归。

三个指标（越小越好）：
  * decompile warnings —— pycdc 自己报出的问题文件（栈跟踪失败等），必须为 0 或已知
  * bytecode diff      —— 原始 pyc 与「反编译再编译」出来的 pyc 指令流不一致的文件数
  * source instability —— 第一遍反编译与第二遍反编译的源码不一致的文件数

bytecode diff 不可能归零：游戏发行包的编译器与本地 recompiler 的 peephole 输出略有
差异（JUMP_FORWARD/JUMP_ABSOLUTE 编码、JUMP_IF_*_OR_POP 折叠、死代码 return 等），
这些是等价变换。关注的是**趋势**和**新出现的签名**。

用法：
    python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1
    python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1 \
        --work out/rtcheck --keep --top 30
"""

from __future__ import annotations

import argparse
import collections
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent.parent

HEADER_PREFIXES = ("# Path:", "# RelativePath:", "# Source Generated", "# File:")

# 在 python3.6 子进程里跑的比对脚本：把每个 code object 归一化成指令流后比较。
# 嵌套 code object 按父级 LOAD_CONST 出现顺序编号，这样常量去重（同一个 lambda
# 被复用两次）不会让两边错位。
_COMPARE_SRC = r'''
import collections, difflib, dis, json, marshal, os, sys, types

A, B, OUT = sys.argv[1], sys.argv[2], sys.argv[3]

def load(p):
    with open(p, 'rb') as f:
        return marshal.loads(f.read()[12:])

def stream(co):
    out = []
    for i in dis.get_instructions(co):
        if i.opname == 'EXTENDED_ARG':
            continue
        if i.opcode in dis.hasjabs or i.opcode in dis.hasjrel:
            out.append('%s <jump>' % i.opname)
        elif i.opname == 'LOAD_CONST':
            v = i.argval
            if isinstance(v, types.CodeType):
                out.append('%s <code:%s>' % (i.opname, v.co_name))
            else:
                out.append('%s %r' % (i.opname, v))
        else:
            out.append('%s %s' % (i.opname, i.argrepr))
    return out

def walk(co, path, acc):
    acc[path] = (stream(co), co.co_varnames, co.co_names, co.co_freevars,
                 co.co_cellvars, co.co_argcount, co.co_kwonlyargcount,
                 co.co_flags & ~0x20000)
    n = 0
    for i in dis.get_instructions(co):
        if i.opname == 'LOAD_CONST' and isinstance(i.argval, types.CodeType):
            walk(i.argval, path + '/' + i.argval.co_name + '#' + str(n), acc)
            n += 1

rels = []
for dp, _, fs in os.walk(A):
    for n in fs:
        if n.endswith('.pyc'):
            rels.append(os.path.relpath(os.path.join(dp, n), A))
rels.sort()

sigs = collections.Counter()
examples = {}
files = set()
errs = []
for rel in rels:
    pb = os.path.join(B, rel)
    if not os.path.exists(pb):
        errs.append({'rel': rel, 'err': 'missing after recompile'})
        continue
    try:
        aa, bb = {}, {}
        walk(load(os.path.join(A, rel)), '<m>', aa)
        walk(load(pb), '<m>', bb)
    except Exception as exc:
        errs.append({'rel': rel, 'err': '%s: %s' % (type(exc).__name__, exc)})
        continue
    for k in sorted(set(aa) | set(bb)):
        va, vb = aa.get(k), bb.get(k)
        if va == vb:
            continue
        files.add(rel)
        if va is None or vb is None:
            key = ('CODEOBJ_ADDED',) if va is None else ('CODEOBJ_REMOVED',)
            sigs[key] += 1
            examples.setdefault(key, [rel, k, ''])
            continue
        if va[0] != vb[0]:
            d = list(difflib.unified_diff(va[0], vb[0], 'orig', 'new', n=1, lineterm=''))
            changed = [x for x in d if x[:1] in '+-' and x[:3] not in ('---', '+++')]
            key = tuple(sorted(set(x[0] + x[1:].strip().split(' ')[0] for x in changed)))
        else:
            names = ['varnames', 'names', 'freevars', 'cellvars',
                     'argcount', 'kwonly', 'flags']
            key = ('META',) + tuple(names[i - 1] for i in range(1, 8) if va[i] != vb[i])
            d = ['%r' % (va[1:],), '%r' % (vb[1:],)]
        sigs[key] += 1
        examples.setdefault(key, [rel, k, '\n'.join(d[:60])])

json.dump({'total': len(rels), 'files': sorted(files), 'errs': errs,
           'sigs': [[list(k), v] for k, v in sigs.most_common()],
           'examples': {str(k): v for k, v in examples.items()}},
          open(OUT, 'w'), indent=1)
print('%d %d' % (len(rels), len(files)))
'''


def _runs_as_36(exe: str) -> bool:
    """pyenv 的 shim 可能存在但跑不起来，所以真正执行一次再认。"""
    try:
        r = subprocess.run([exe, "-c", "import sys; print(sys.version_info[:2])"],
                           capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    return r.returncode == 0 and r.stdout.strip() == "(3, 6)"


def find_python36() -> str:
    """标准 CPython 3.6，用来反序列化 3.6 pyc（不是回编译用的魔改解释器）。"""
    candidates = []
    found = shutil.which("python3.6")
    if found:
        candidates.append(found)
    for base in sorted(Path.home().joinpath(".pyenv/versions").glob("3.6.*"), reverse=True):
        candidates.append(str(base / "bin" / "python3.6"))
    for exe in candidates:
        if _runs_as_36(exe):
            return exe
    sys.exit("找不到可用的 Python 3.6（需要它来读取 3.6 pyc），请用 --python36 指定")


def decompile_tree(pycdc: str, in_dir: Path, out_dir: Path, jobs: int):
    jobs_list = []
    for dp, _, fs in os.walk(in_dir):
        for n in fs:
            if n.endswith(".pyc"):
                p = Path(dp) / n
                jobs_list.append((p, p.relative_to(in_dir)))
    jobs_list.sort(key=lambda x: str(x[1]))

    def run(job):
        src, rel = job
        dst = out_dir / rel.with_suffix(".py")
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            r = subprocess.run([pycdc, "-o", str(dst), str(src)],
                               capture_output=True, timeout=180)
            return str(rel), r.returncode, r.stderr.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            return str(rel), -99, "TIMEOUT"

    warned = []
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        for rel, rc, err in ex.map(run, jobs_list):
            if rc != 0 or err.strip():
                warned.append({"rel": rel, "rc": rc, "err": err.strip()})
    return len(jobs_list), warned


def strip_header(path: Path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    i = 0
    while i < len(lines) and (lines[i].startswith(HEADER_PREFIXES) or not lines[i].strip()):
        i += 1
    return lines[i:]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-dir", required=True,
                    help="标准 pyc 目录（第 2 步 convert 的产物，如 converted/converted_data1）")
    ap.add_argument("--work", help="中间产物目录（默认用临时目录，跑完删除）")
    ap.add_argument("--keep", action="store_true", help="保留中间产物")
    ap.add_argument("--pycdc", default=str(ROOT / "pycdc" / "build" / "pycdc"))
    ap.add_argument("--python36", help="标准 CPython 3.6 可执行文件")
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--top", type=int, default=25, help="打印前 N 个差异签名")
    ap.add_argument("--report", help="把完整报告写到这个 json")
    args = ap.parse_args()

    in_dir = Path(args.in_dir).resolve()
    if not in_dir.is_dir():
        sys.exit("输入目录不存在: %s" % in_dir)
    pycdc = Path(args.pycdc).resolve()
    if not pycdc.is_file():
        sys.exit("找不到 pycdc，请先 cmake --build pycdc/build: %s" % pycdc)
    py36 = args.python36 or find_python36()

    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="rtcheck-"))
    work.mkdir(parents=True, exist_ok=True)
    py1, custom, std, py2 = work / "py1", work / "pyc_custom", work / "pyc_std", work / "py2"
    for d in (py1, custom, std, py2):
        shutil.rmtree(d, ignore_errors=True)

    try:
        print("[1/5] 反编译 %s" % in_dir)
        total, warned = decompile_tree(str(pycdc), in_dir, py1, args.jobs)
        print("      %d 个文件，%d 个带告警" % (total, len(warned)))
        for w in warned[:10]:
            print("      ! %s: %s" % (w["rel"], w["err"].splitlines()[0]))

        print("[2/5] 用魔改解释器回编译")
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "m1logic_compile_custom_pyc.py"),
                            "--src", str(py1), "--out", str(custom), "--keep-going", "--quiet"],
                           capture_output=True, text=True)
        fails = [ln for ln in r.stdout.splitlines() if ln.startswith("[fail]")]
        print("      %s" % (r.stdout.strip().splitlines() or ["(no output)"])[-1])
        for ln in fails[:10]:
            print("      ! %s" % ln)

        print("[3/5] convert 回标准 opcode")
        r = subprocess.run([py36, str(ROOT / "tools" / "gunfire_pyc_convert.py"), "convert-dir",
                            "--in-dir", str(custom), "--out-dir", str(std),
                            "--map-json", str(ROOT / "tools" / "opcode_map.json"),
                            "--jobs", "8", "--progress-every", "1000000"],
                           capture_output=True, text=True, check=False)
        if r.returncode != 0:
            sys.stderr.write(r.stdout[-4000:] + r.stderr[-4000:])
            sys.exit("convert-dir 失败（返回码 %d）" % r.returncode)

        print("[4/5] 字节码比对")
        cmp_script = work / "_compare.py"
        cmp_script.write_text(_COMPARE_SRC, encoding="utf-8")
        cmp_json = work / "bytecode_diff.json"
        r = subprocess.run([py36, str(cmp_script), str(in_dir), str(std), str(cmp_json)],
                           capture_output=True, text=True, check=False)
        if r.returncode != 0 or not cmp_json.exists():
            sys.stderr.write(r.stdout[-4000:] + r.stderr[-4000:])
            sys.exit("字节码比对失败（返回码 %d）" % r.returncode)
        bc = json.loads(cmp_json.read_text(encoding="utf-8"))
        print("      %d 个文件字节码不一致 / 共 %d" % (len(bc["files"]), bc["total"]))
        for key, cnt in bc["sigs"][:args.top]:
            print("        %5d  %s" % (cnt, " ".join(key)))

        print("[5/5] 源码稳定性（第一遍 vs 第二遍反编译）")
        _, warned2 = decompile_tree(str(pycdc), std, py2, args.jobs)
        unstable = []
        for dp, _, fs in os.walk(py1):
            for n in fs:
                if not n.endswith(".py"):
                    continue
                a = Path(dp) / n
                rel = a.relative_to(py1)
                b = py2 / rel
                if not b.exists():
                    unstable.append({"rel": str(rel), "kind": "missing"})
                    continue
                la, lb = strip_header(a), strip_header(b)
                if la != lb:
                    d = list(difflib.unified_diff(la, lb, "r1", "r2", n=2))
                    unstable.append({"rel": str(rel), "kind": "diff",
                                     "nlines": sum(1 for x in d if x[:1] in "+-"
                                                   and x[:3] not in ("---", "+++")),
                                     "diff": "".join(d[:200])})
        unstable.sort(key=lambda x: -x.get("nlines", 0))
        print("      %d 个文件两遍反编译结果不同" % len(unstable))

        print()
        print("=" * 60)
        print("decompile warnings : %d" % len(warned))
        print("recompile failures : %d" % len(fails))
        print("bytecode diff      : %d / %d" % (len(bc["files"]), bc["total"]))
        print("source instability : %d / %d" % (len(unstable), total))
        print("=" * 60)

        if args.report:
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(json.dumps(
                {"warnings": warned, "recompile_failures": fails,
                 "bytecode": bc, "unstable": unstable}, indent=1, ensure_ascii=False),
                encoding="utf-8")
            print("完整报告: %s" % args.report)

        return 1 if warned or fails else 0
    finally:
        if not args.keep and not args.work:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
