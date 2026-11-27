#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拿服务器真实下发的热更新代码当基准，验证我们的编译链路等价。

思路：把抓到的样本反编译成源码，再用 recompiler 编回去，逐个 code object
比对所有执行语义字段。字节码对得上，就说明我们生成的 payload 游戏 exec 得了 ——
这比任何推测都实在，因为基准是官方编译器的产物。

行号（co_firstlineno / co_lnotab）不参与比对：它只反映源码里空行和注释的
位置，我们手里的源码是 pycdc 还原的，注释头早没了，行号本来就对不上，
而且不影响执行。

用法：
    python3 tools/payload_equivalence_check.py                       # 用 hotfix_dump/raw 里的全部样本
    python3 tools/payload_equivalence_check.py --sample a.pyc b.pyc  # 指定样本
"""
import argparse
import marshal
import subprocess
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYC_MAGIC_36 = b"\x33\x0d\x0d\x0a"

# 决定执行行为的字段。co_firstlineno / co_lnotab 故意不在里面。
SEMANTIC_FIELDS = [
    "co_argcount", "co_kwonlyargcount", "co_nlocals", "co_stacksize",
    "co_flags", "co_code", "co_names", "co_varnames", "co_freevars",
    "co_cellvars", "co_name",
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def to_standard_pyc(pyc_in: Path, outdir: Path) -> Path:
    """游戏打乱的 opcode -> 标准 3.6 opcode，好让本机 marshal 读得懂。"""
    stage = outdir / "std_in"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / pyc_in.name).write_bytes(pyc_in.read_bytes())
    conv = outdir / "std_out"
    r = run(["env", "PYENV_VERSION=3.6.15", "pyenv", "exec", "python",
             str(ROOT / "tools" / "gunfire_pyc_convert.py"), "convert-dir",
             "--in-dir", str(stage), "--out-dir", str(conv),
             "--map-json", str(ROOT / "tools" / "opcode_map.json")])
    if r.returncode != 0:
        raise RuntimeError("opcode 还原失败:\n%s%s" % (r.stdout, r.stderr))
    return conv / pyc_in.name


def decompile(std_pyc: Path, outdir: Path) -> str:
    stage = outdir / "dec_in"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / std_pyc.name).write_bytes(std_pyc.read_bytes())
    out = outdir / "dec_out"
    r = run([sys.executable, str(ROOT / "tools" / "pycdc_decompile_dir.py"),
             "--in-dir", str(stage), "--out-dir", str(out)])
    src = out / (std_pyc.stem + ".py")
    if not src.exists():
        raise RuntimeError("pycdc 没产出:\n%s%s" % (r.stdout, r.stderr))
    text = src.read_text(encoding="utf-8", errors="replace")
    # pycdc 把语句放回原来的行；注释头换成空行而不是删掉，行号才不会整体偏移
    return "\n".join("" if l.startswith("#") else l for l in text.splitlines()).rstrip() + "\n"


def recompile(source: str, dfile: str, outdir: Path) -> bytes:
    src = outdir / "re.py"
    src.write_text(source, encoding="utf-8")
    out = outdir / "re.bin"
    r = run([sys.executable, str(ROOT / "tools" / "make_exec_payload.py"),
             "--src", str(src), "--dfile", dfile, "--raw", "--out", str(out)])
    if r.returncode != 0 or not out.exists():
        raise RuntimeError("重编译失败:\n%s%s" % (r.stdout, r.stderr))
    return out.read_bytes()


def load_code(pyc: Path):
    """在 3.6 下 marshal.load。本函数只在子进程里跑。"""
    with open(pyc, "rb") as fh:
        fh.read(12)
        return marshal.load(fh)


COMPARE_SNIPPET = r'''
import marshal, sys, types, json
def load(p):
    with open(p,"rb") as f:
        f.read(12); return marshal.load(f)
FIELDS = %r
def walk(c, path):
    yield path, c
    for k in c.co_consts:
        if isinstance(k, types.CodeType):
            yield from walk(k, path + "/" + k.co_name)
a, b = load(sys.argv[1]), load(sys.argv[2])
A, B = dict(walk(a, "<module>")), dict(walk(b, "<module>"))
report = {"objects": len(A), "objects_ours": len(B), "items": [], "firstlineno": [a.co_firstlineno, b.co_firstlineno]}
for k in A:
    if k not in B:
        report["items"].append({"name": k, "missing": True}); continue
    x, y = A[k], B[k]
    diff = [f for f in FIELDS if getattr(x, f) != getattr(y, f)]
    ca = tuple(v for v in x.co_consts if not isinstance(v, types.CodeType))
    cb = tuple(v for v in y.co_consts if not isinstance(v, types.CodeType))
    if ca != cb:
        diff.append("co_consts")
    report["items"].append({"name": k, "diff": diff, "code_len": len(x.co_code),
                            "code_same": x.co_code == y.co_code,
                            "lines_same": (x.co_firstlineno, x.co_lnotab)
                                          == (y.co_firstlineno, y.co_lnotab)})
print(json.dumps(report))
''' % (SEMANTIC_FIELDS,)


def read_filename(std_pyc: Path) -> str:
    """读标准化后 pyc 的 co_filename。3.6 的 marshal 只有 3.6 解释器读得了。"""
    r = run(["env", "PYENV_VERSION=3.6.15", "pyenv", "exec", "python", "-c",
             'import marshal,sys\n'
             'f=open(sys.argv[1],"rb"); f.read(12)\n'
             'print(marshal.load(f).co_filename)', str(std_pyc)])
    name = r.stdout.strip()
    return name if r.returncode == 0 and name else "payload.py"


def compare(std_a: Path, std_b: Path) -> dict:
    import json
    r = run(["env", "PYENV_VERSION=3.6.15", "pyenv", "exec", "python", "-c",
             COMPARE_SNIPPET, str(std_a), str(std_b)])
    if r.returncode != 0:
        raise RuntimeError("比对失败:\n%s%s" % (r.stdout, r.stderr))
    return json.loads(r.stdout.strip().splitlines()[-1])


def check_one(sample: Path) -> bool:
    print("=" * 64)
    print("样本 %s (%d 字节)" % (sample.name, sample.stat().st_size))
    with tempfile.TemporaryDirectory(prefix="equiv_") as td:
        work = Path(td)
        std_theirs = to_standard_pyc(sample, work / "theirs")
        source = decompile(std_theirs, work / "theirs")

        # co_filename 直接从 code object 读。别去 marshal 字节流里正则搜 ——
        # 那里的字符串是长度前缀而非 NUL 结尾，搜不准。
        dfile = read_filename(std_theirs)

        mine_raw = recompile(source, dfile, work)
        mine_pyc = work / "mine.pyc"
        mine_pyc.write_bytes(PYC_MAGIC_36 + b"\x00" * 8 + mine_raw)
        std_mine = to_standard_pyc(mine_pyc, work / "mine")

        rep = compare(std_theirs, std_mine)
        raw_same = sample.read_bytes()[12:] == mine_raw

    print("  co_filename=%s   code object %d 个" % (dfile, rep["objects"]))
    ok = rep["objects"] == rep["objects_ours"]
    for it in rep["items"]:
        if it.get("missing"):
            print("  !! 缺少 %s" % it["name"]); ok = False; continue
        d = it["diff"]
        print("  %-30s %-10s co_code %d 字节 %s"
              % (it["name"], "一致" if not d else "差异", it["code_len"],
                 "逐字节相同" if it["code_same"] else "<<< 不同"))
        if d:
            print("      差异字段: %s" % ", ".join(d)); ok = False
    lines_same = all(it.get("lines_same") for it in rep["items"])
    print("  行号表（firstlineno/lnotab）: %s（不参与判定）"
          % ("一致" if lines_same else "不一致，firstlineno 服务器 %d / 我们 %d"
             % tuple(rep["firstlineno"])))
    print("  custom 字节流（marshal 整体）: %s（不参与判定）"
          % ("与服务器逐字节相同" if raw_same else "不同"))
    print("  => %s" % ("等价" if ok else "不等价"))
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", nargs="*", help="样本 pyc，默认取 hotfix_dump/raw/*.pyc")
    opt = ap.parse_args()

    if opt.sample:
        samples = [Path(s).resolve() for s in opt.sample]
    else:
        samples = sorted((ROOT / "hotfix_dump" / "raw").glob("*.pyc"))
    if not samples:
        print("没有样本。先跑一次游戏，让 clc_version 的 dumper 抓几段下来。")
        return 1

    results = [check_one(s) for s in samples]
    print("=" * 64)
    n = sum(results)
    print("汇总: %d/%d 等价" % (n, len(results)))
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
