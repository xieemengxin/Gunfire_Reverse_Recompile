#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pycdc 反编译质量回归：pyc -> pycdc -> py -> 回编译 -> convert -> 语义 / 控制流比对。

要回答的只有一个问题：**反编译出来的源码编回去，逻辑和控制流还是不是原来那份**。
行号、常量表布局、指令的具体编码都不比——那些取决于源码怎么排版、peephole 做没做，
和代码怎么执行无关。

    python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1
    python3 tools/pycdc_roundtrip_check.py --in-dir converted/converted_data1 \
        --work out/rtcheck --keep --report out/rtcheck.json

三个数字（都应为 0）：
  * decompile warnings —— pycdc 自己报出的问题文件
  * recompile failures —— 反编译出的源码编不回去
  * semantic diff      —— **每个文件**都用 tools/pyc_semantic_diff.py 比：两边各自强制优化
                          到底、跳转换成「最终落到哪条指令」、删掉执行不到的指令之后，
                          指令流（常量按值、名字按名）是否相同

（以前只对「操作码序列不同」的文件做语义比对，操作码一样、跳转去向不同的错误——比如把
`if a:` 套 `if b:` 再带 else 还原成 `if a and b: ... else:`——就漏过去了。）

这是改 pycdc / recompiler 时用的回归，不是解包 / 回包流程的一环。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent.parent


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
                msg = err.strip() or "pycdc 退出码 %d（无输出，多半是崩溃）" % rc
                warned.append({"rel": rel, "rc": rc, "err": msg})
    return len(jobs_list), warned


# 在 python3.6 子进程里跑：读 3.6 的 marshal、调 3.6 自己的 peephole 做归一化。
_SEMANTIC_SRC = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import pyc_semantic_diff as SD
orig_root, rec_root, files_json, out_json = sys.argv[2:6]
out = []
for rel in json.load(open(files_json)):
    try:
        pairs = list(SD.pair_walk(SD.load('%s/%s' % (orig_root, rel)),
                                  SD.load('%s/%s' % (rec_root, rel))))
    except Exception as ex:
        out.append({"rel": rel, "objects": ["<load error: %s>" % ex]})
        continue
    bad = []
    for p, a, b in pairs:
        msgs = SD.compare_code(a, b)
        if msgs:
            bad.append("%s: %s" % (p, msgs[0]))
    if bad:
        out.append({"rel": rel, "objects": bad})
json.dump(out, open(out_json, "w"), indent=1, ensure_ascii=False)
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-dir", required=True,
                    help="标准 pyc 目录（第 2 步 convert 的产物，如 converted/converted_data1）")
    ap.add_argument("--work", help="中间产物目录（默认用临时目录，跑完删除）")
    ap.add_argument("--keep", action="store_true", help="保留中间产物")
    ap.add_argument("--pycdc", default=str(ROOT / "pycdc" / "build" / "pycdc"))
    ap.add_argument("--python36", help="标准 CPython 3.6 可执行文件")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--top", type=int, default=25, help="最多列出多少个语义不一致的文件")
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
    py1, custom, std = work / "py1", work / "pyc_custom", work / "pyc_std"
    for d in (py1, custom, std):
        shutil.rmtree(d, ignore_errors=True)

    try:
        print("[1/4] 反编译 %s" % in_dir)
        total, warned = decompile_tree(str(pycdc), in_dir, py1, args.jobs)
        print("      %d 个文件，%d 个带告警" % (total, len(warned)))
        for w in warned[:10]:
            print("      ! %s: %s" % (w["rel"], w["err"].splitlines()[0]))

        print("[2/4] 用魔改解释器回编译")
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "m1logic_compile_custom_pyc.py"),
                            "--src", str(py1), "--out", str(custom), "--keep-going", "--quiet",
                            "--dfile-from-header"],
                           capture_output=True, text=True)
        fails = [ln for ln in r.stdout.splitlines() if ln.startswith("[fail]")]
        print("      %s" % (r.stdout.strip().splitlines() or ["(no output)"])[-1])
        for ln in fails[:10]:
            print("      ! %s" % ln)

        print("[3/4] convert 回标准 opcode")
        r = subprocess.run([py36, str(ROOT / "tools" / "gunfire_pyc_convert.py"), "convert-dir",
                            "--in-dir", str(custom), "--out-dir", str(std),
                            "--map-json", str(ROOT / "tools" / "opcode_map.json"),
                            "--jobs", "8", "--progress-every", "1000000"],
                           capture_output=True, text=True, check=False)
        if r.returncode != 0:
            sys.stderr.write(r.stdout[-4000:] + r.stderr[-4000:])
            sys.exit("convert-dir 失败（返回码 %d）" % r.returncode)

        print("[4/4] 语义 / 控制流比对（全部文件）")
        rels = sorted(str(p.relative_to(in_dir)) for p in in_dir.rglob("*.pyc")
                      if (std / p.relative_to(in_dir)).exists())
        missing = total - len(rels)
        sem_script = work / "_semantic.py"
        sem_script.write_text(_SEMANTIC_SRC, encoding="utf-8")
        chunks = [rels[i::args.jobs] for i in range(args.jobs)]

        def run_chunk(item):
            idx, chunk = item
            fin, fout = work / ("sem_in_%d.json" % idx), work / ("sem_out_%d.json" % idx)
            fin.write_text(json.dumps(chunk), encoding="utf-8")
            rr = subprocess.run([py36, str(sem_script), str(ROOT / "tools"), str(in_dir),
                                 str(std), str(fin), str(fout)], capture_output=True, text=True)
            if rr.returncode != 0 or not fout.exists():
                sys.stderr.write(rr.stdout[-2000:] + rr.stderr[-2000:])
                sys.exit("语义比对失败（返回码 %d）" % rr.returncode)
            return json.loads(fout.read_text(encoding="utf-8"))

        semantic = []
        with ThreadPoolExecutor(max_workers=args.jobs) as ex:
            for part in ex.map(run_chunk, list(enumerate(chunks))):
                semantic.extend(part)
        semantic.sort(key=lambda x: x["rel"])
        for item in semantic[:args.top]:
            print("        %s" % item["rel"])
            for obj in item["objects"][:3]:
                print("            %s" % obj[:200])

        print()
        print("=" * 60)
        print("decompile warnings : %d" % len(warned))
        print("recompile failures : %d" % len(fails))
        print("semantic diff      : %d / %d%s" % (len(semantic), total,
                                                  "（另有 %d 个没编出来）" % missing if missing else ""))
        print("=" * 60)
        if args.report:
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(json.dumps(
                {"warnings": warned, "recompile_failures": fails, "semantic": semantic},
                indent=1, ensure_ascii=False), encoding="utf-8")
            print("完整报告: %s" % args.report)
        return 0 if not (warned or fails or semantic) else 1
    finally:
        if not args.keep and not args.work:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
