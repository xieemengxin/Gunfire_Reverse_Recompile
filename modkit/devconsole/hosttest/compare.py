#!/usr/bin/env python3
"""把宿主（Windows 测试机上 host.exe）编出的 marshal 字节，与开发机上同一 recompiler（macOS 版）的产物逐字节比对。
用法：python3 compare.py <host 输出目录 out> [cases 目录]
参考产物：mac 版 m1logic_python3.6 用同样的环境（M1LOGIC_CUSTOM_MARSHAL=1、PYTHONHASHSEED=0）对 cases/*.py 做 compile(src, '<name>.py', mode) + marshal.dumps；
mode 由文件名前缀决定：single_ -> single，eval_ -> eval，其余 exec；bad_ 开头的是应当编译失败的用例（比对 .err 里的错误文本摘要）。"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
COMPILER = ROOT / "tools" / "m1logic_python3.6_macos"
HOME = ROOT / "m1logic_recompiler"

HELPER = r'''
import marshal, sys
name, mode, src_path, out = sys.argv[1:5]
src = open(src_path, encoding="utf-8").read()
if mode != "exec" and not src.endswith("\n"):
    src += "\n"
try:
    code = compile(src, name + ".py", mode)
    open(out, "wb").write(marshal.dumps(code, 4))
except SyntaxError as e:
    open(out + ".err", "w", encoding="utf-8").write("%s|%s|%s" % (type(e).__name__, e.msg, e.lineno))
'''


def reference(case, workdir):
    name = case.stem
    mode = "single" if name.startswith("single_") else "eval" if name.startswith("eval_") else "exec"
    out = workdir / (name + ".ref")
    env = dict(os.environ, M1LOGIC_CUSTOM_MARSHAL="1", PYTHONHASHSEED="0", PYTHONHOME=str(HOME), PYTHONPATH=str(HOME / "Lib"), PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([str(COMPILER), "-S", "-", name, mode, str(case), str(out)], input=HELPER, text=True, env=env, check=True)
    return out


def flagref_only(x, y):
    """长度相同、且所有不同的字节都只差 0x80（marshal 类型字节的 FLAG_REF 位）-> 说明文字；否则 None。
    FLAG_REF 取决于对象的引用计数，驻留字符串（如 'open'）的计数随进程里已加载的模块而变，所以两个进程可能不同；
    每个流自身的引用编号是自洽的，语义相同（tools/m1logic_python3.6_win64/README.md 记过同一现象）。"""
    if len(x) != len(y):
        return None
    d = [i for i in range(len(x)) if x[i] != y[i]]
    if all((x[i] ^ y[i]) == 0x80 for i in d):
        return "identical except %d FLAG_REF marker(s)" % len(d)
    return None


def main(argv):
    host_out = Path(argv[1])
    cases = Path(argv[2]) if len(argv) > 2 else Path(__file__).parent / "cases"
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for case in sorted(cases.glob("*.py")):
            ref = reference(case, Path(td))
            name = case.stem
            if name.startswith("bad_"):
                err = host_out / (name + ".err")
                refe = Path(str(ref) + ".err")
                ok = err.exists() and refe.exists()
                if ok:
                    kind, msg, line = refe.read_text(encoding="utf-8").split("|")
                    text = err.read_text(encoding="utf-8")
                    ok = text.endswith("%s: %s" % (kind, msg)) and ('line %s' % line) in text
                print("%s  %s (error text)" % ("same" if ok else "DIFF", name))
            else:
                a, b = (host_out / (name + ".bin")), ref
                ok, how = a.exists() and b.exists(), "missing"
                if ok:
                    x, y = a.read_bytes(), b.read_bytes()
                    how = "identical" if x == y else flagref_only(x, y)
                    ok = how is not None
                print("%s  %s (%s)" % ("same" if ok else "DIFF", name, how if ok else (how or "bytes differ")))
            bad += 0 if ok else 1
    print("ALL OK" if not bad else "%d DIFFERENT" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
