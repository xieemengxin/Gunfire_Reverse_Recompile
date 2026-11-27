#!/usr/bin/env python3
"""Compile Python source into M1Logic custom pyc files on macOS.

这是**唯一**的编译入口：`fls_repack_v1.py`（回包）、`m1logic_repack_v1.py`、
`make_exec_payload.py`、`pycdc_roundtrip_check.py` 都走这里的 `compile_jobs()`。
以前三处各有一份辅助脚本，编译进程里加载的模块、定义的全局名不同，编出来的 marshal 引用标记
也就不同——对拍用的那条路径和回包用的不是一个产物。
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TOOLS_DIR = Path(__file__).resolve().parent
DEFAULT_COMPILER = TOOLS_DIR / "m1logic_python3.6_macos"
DEFAULT_PYTHON_HOME = TOOLS_DIR.parent / "m1logic_recompiler"

# 在魔改解释器里跑的辅助脚本。读一份「源文件 \t 输出 \t dfile」的清单逐个编译。
HELPER_CODE = r"""
import os
import py_compile
import sys

_m1_opt = int(sys.argv[2])
_m1_keep = sys.argv[3] == "1"
_m1_quiet = sys.argv[4] == "1"
_m1_n_ok = 0
_m1_n_fail = 0

with open(sys.argv[1], encoding="utf-8") as _m1_fh:
    _m1_jobs = _m1_fh.read().split("\n")

for _m1_job in _m1_jobs:
    if not _m1_job:
        continue
    _m1_src, _m1_out, _m1_dfile = _m1_job.split("\t")
    _m1_dir = os.path.dirname(_m1_out)
    if _m1_dir and not os.path.isdir(_m1_dir):
        os.makedirs(_m1_dir)
    try:
        py_compile.compile(_m1_src, cfile=_m1_out, dfile=_m1_dfile or None,
                           doraise=True, optimize=_m1_opt)
        _m1_n_ok += 1
        if not _m1_quiet:
            print("[ok]", _m1_src, "->", _m1_out)
    except Exception as _m1_exc:
        _m1_n_fail += 1
        print("[fail]", _m1_src, _m1_exc)
        if not _m1_keep:
            raise

print("[done] compiled=%d failed=%d" % (_m1_n_ok, _m1_n_fail))
if _m1_n_fail:
    sys.exit(2)
"""


def header_co_filename(src_path) -> str | None:
    """pycdc 写的 "# CoFilename:" 头（原始 co_filename；可能在文件首或尾）。"""
    try:
        lines = Path(src_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines[:8] + lines[-8:]:
        if line.startswith("# CoFilename: "):
            return line[len("# CoFilename: "):]
    return None


def compile_jobs(jobs, compiler=DEFAULT_COMPILER, python_home=DEFAULT_PYTHON_HOME,
                 optimize=-1, keep_going=False, quiet=True, capture=False):
    """jobs: [(源文件, 输出 pyc, dfile 或 None), ...]。返回 CompletedProcess。

    dfile 是写进 code object 的 co_filename。输出是带 12 字节头的 custom pyc。
    """
    python_home = Path(python_home)
    env = os.environ.copy()
    env["M1LOGIC_CUSTOM_MARSHAL"] = "1"
    env["PYTHONHOME"] = str(python_home)
    env["PYTHONPATH"] = str(python_home / "Lib")
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    lines = []
    for src, out, dfile in jobs:
        fields = (str(src), str(out), dfile or "")
        if any("\t" in f or "\n" in f for f in fields):
            raise ValueError("path contains a tab/newline: %r" % (fields,))
        lines.append("\t".join(fields))
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".tsv", delete=False) as fh:
        fh.write("\n".join(lines))
        jobs_path = Path(fh.name)
    try:
        cmd = [str(compiler), "-S", "-", str(jobs_path), str(optimize),
               "1" if keep_going else "0", "1" if quiet else "0"]
        return subprocess.run(cmd, input=HELPER_CODE, text=True, env=env,
                              capture_output=capture)
    finally:
        jobs_path.unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compile Python source to M1Logic custom pyc with the local macOS compiler."
    )
    parser.add_argument("--src", required=True, help="Python file or source directory")
    parser.add_argument("--out", required=True, help="Output .pyc file or output directory")
    parser.add_argument("--compiler", default=str(DEFAULT_COMPILER),
                        help="Path to the compiled M1Logic Python 3.6.3 executable")
    parser.add_argument("--python-home", default=str(DEFAULT_PYTHON_HOME),
                        help="Path to the m1logic_recompiler source tree")
    parser.add_argument("--dfile-prefix", default="./",
                        help="Prefix used to build co_filename when not using absolute dfile")
    parser.add_argument("--use-abs-dfile", action="store_true",
                        help="Keep the absolute source path in co_filename")
    parser.add_argument("--optimize", type=int, default=-1, choices=(-1, 0, 1, 2),
                        help="py_compile optimize level")
    parser.add_argument("--dfile-from-header", action="store_true",
                        help="Use the '# CoFilename:' header pycdc writes (original co_filename) when present")
    parser.add_argument("--keep-going", action="store_true",
                        help="Continue compiling remaining files after a failure")
    parser.add_argument("--quiet", action="store_true",
                        help="Only print failures and the final summary")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    src_path = Path(args.src).resolve()
    out_path = Path(args.out).resolve()
    compiler_path = Path(args.compiler).resolve()
    python_home = Path(args.python_home).resolve()

    if not src_path.exists():
        parser.error("source path does not exist: {}".format(src_path))
    if not compiler_path.is_file():
        parser.error("compiler executable not found: {}".format(compiler_path))
    if not (python_home / "Lib").is_dir():
        parser.error("Lib directory not found under python home: {}".format(python_home / "Lib"))

    prefix = args.dfile_prefix.replace("\\", "/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"

    def dfile_for(src: Path, rel: str) -> str | None:
        dfile = None
        if not args.use_abs_dfile:
            dfile = prefix + rel.replace("\\", "/")
        if args.dfile_from_header:
            dfile = header_co_filename(src) or dfile
        return dfile

    jobs = []
    if src_path.is_file():
        out = out_path / (src_path.stem + ".pyc") if out_path.is_dir() else out_path
        jobs.append((src_path, out, dfile_for(src_path, src_path.name)))
    else:
        for root, _dirs, files in os.walk(src_path):
            for name in sorted(files):
                if not name.endswith(".py"):
                    continue
                src = Path(root) / name
                rel = os.path.relpath(src, src_path)
                jobs.append((src, out_path / (os.path.splitext(rel)[0] + ".pyc"), dfile_for(src, rel)))

    return compile_jobs(jobs, compiler_path, python_home, args.optimize,
                        args.keep_going, args.quiet).returncode


if __name__ == "__main__":
    sys.exit(main())
