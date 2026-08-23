#!/usr/bin/env python3
"""批量用 pycdc 反编译一棵 pyc 目录树，输出带来源标注的 .py。

    python3 tools/pycdc_decompile_dir.py \
        --in-dir converted/converted_data2 \
        --out-dir decompiled_data2_full

pycdc 已被改造为在输出头部写：
    # Path: <传给 pycdc 的 pyc 路径>
    # RelativePath: <相对包根的 pyc 路径>
便于回编译/回包时定位，本脚本不再重复写头。
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def disp_path(path):
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path
DEFAULT_PYCDC = os.path.join(ROOT, "pycdc", "build", "pycdc")

# pycdc 反编译失败时会把这些标记写进输出
FAIL_MARKERS = (
    "Unsupported opcode",
    "Unsupported argument",
    "Error decompyling",
    "unsupported node type",
)


def _job(args):
    pycdc, in_dir, out_dir, rel, timeout = args
    src = os.path.join(in_dir, rel)
    dst = os.path.join(out_dir, rel[:-4] + ".py")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        proc = subprocess.run(
            [pycdc, src], capture_output=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return rel, "timeout", ""
    body = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace").strip()

    # pycdc 自身已经会输出 "# Path:" / "# RelativePath:" 头，这里不再重复添加
    if proc.returncode != 0 and not body.strip():
        # pycdc 崩了且什么都没吐出来。留个空文件会被误当成"这个模块是空的"，
        # 所以写清楚发生了什么。
        body = (
            "# Path: %s\n# RelativePath: %s\n"
            "# !! pycdc 反编译失败（退出码 %d），本文件没有内容。\n"
            "# !! stderr: %s\n"
        ) % (disp_path(src), rel, proc.returncode, err.replace("\n", " ")[:300] or "(无)")
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(body)

    if proc.returncode != 0:
        return rel, "exit%d" % proc.returncode, err
    for marker in FAIL_MARKERS:
        if marker in body:
            return rel, "partial", marker
    if err:
        return rel, "warn", err
    return rel, "ok", ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pycdc", default=DEFAULT_PYCDC)
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--progress-every", type=int, default=200)
    opt = ap.parse_args()

    if not os.path.isfile(opt.pycdc):
        sys.exit("[error] 找不到 pycdc: %s（先 cmake --build pycdc/build）" % opt.pycdc)

    rels = []
    for dirpath, _dirnames, filenames in os.walk(opt.in_dir):
        for name in filenames:
            if name.endswith(".pyc"):
                full = os.path.join(dirpath, name)
                rels.append(os.path.relpath(full, opt.in_dir))
    rels.sort()
    if not rels:
        sys.exit("[error] %s 下没有 pyc" % opt.in_dir)

    print("[info] %d 个 pyc -> %s（%d 并发）" % (len(rels), opt.out_dir, opt.jobs))
    jobs = [(opt.pycdc, opt.in_dir, opt.out_dir, r, opt.timeout) for r in rels]

    tally = {}
    problems = []
    done = 0
    with ProcessPoolExecutor(max_workers=opt.jobs) as pool:
        for rel, status, detail in pool.map(_job, jobs, chunksize=8):
            tally[status] = tally.get(status, 0) + 1
            if status != "ok":
                problems.append((status, rel, detail))
            done += 1
            if opt.progress_every and done % opt.progress_every == 0:
                print("[progress] %d/%d %s" % (done, len(rels), tally))

    print("[done] %d/%d %s" % (done, len(rels), tally))
    if problems:
        print("[problems] 共 %d 个：" % len(problems))
        for status, rel, detail in problems[:60]:
            print("  %-8s %s %s" % (status, rel, ("| " + detail[:120]) if detail else ""))
        if len(problems) > 60:
            print("  ... 还有 %d 个" % (len(problems) - 60))
    return 0 if not problems else 0


if __name__ == "__main__":
    sys.exit(main())
