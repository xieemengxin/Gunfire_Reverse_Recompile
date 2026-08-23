#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Python 源码编译成游戏能直接 exec 的 payload。

游戏把 compile() 阉割了，但 marshal.loads 和 exec 都还在 ——
clc_version.UpdateLogicScriptByteCode 本身就是这么干的：

    sCode = base64.b64decode(sCode)
    sCode = marshal.loads(sCode)
    exec(sCode)

所以不需要在游戏里编译。主机侧用 recompiler 编出游戏认的 code object，
按它的自定义 marshal 序列化，base64 一下就能塞进去跑。

这条路的可行性不是推测：fls_repack_v1.py 已经用同一个 recompiler 把补丁
编译进 data1/data3 并成功加载，说明我们生成的 marshal 格式游戏吃得下。
本工具只是把产物从「写进 fls」改成「直接喂给 exec」。

pyc 布局（CPython 3.6）：
    [0:4]   magic 0x0A0D0D33
    [4:8]   mtime
    [8:12]  source size
    [12:]   marshal.dumps(code)   <- 我们要的就是这段

用法：
    python3 tools/make_exec_payload.py -c "print('hi')"
    python3 tools/make_exec_payload.py --src gm/spawn.py --dfile GMSpawnv1.py
    python3 tools/make_exec_payload.py -c "..." --verify        # 走 pycdc 还原核对
    python3 tools/make_exec_payload.py -c "..." --raw --out p.bin
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PYC_MAGIC_36 = b"\x33\x0d\x0d\x0a"
PYC_HEADER_LEN = 12

DEFAULT_COMPILER = ROOT / "tools" / "m1logic_python3.6_macos"
DEFAULT_PYHOME = ROOT / "m1logic_recompiler"

# 跟 m1logic_repack_v1.run_compile 走同一条编译路径，
# 保证 payload 和打进 fls 的补丁是同一个产物形态。
HELPER_CODE = r"""
import json, os, py_compile, sys
manifest = json.load(open(os.path.abspath(sys.argv[1]), "r", encoding="utf-8"))
optimize = int(sys.argv[2])
rc = 0
for item in manifest:
    out_dir = os.path.dirname(item["out_path"])
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    try:
        py_compile.compile(item["src_path"], cfile=item["out_path"],
                           dfile=item.get("dfile"), doraise=True, optimize=optimize)
    except Exception as exc:
        sys.stderr.write("compile failed %s: %r\n" % (item["src_path"], exc))
        rc = 1
sys.exit(rc)
"""


def compile_to_pyc(src: Path, out: Path, dfile: str, optimize: int,
                   compiler: Path, pyhome: Path) -> None:
    """M1LOGIC_CUSTOM_MARSHAL=1 是关键：没有它编出来的是标准 marshal，
    游戏那份改过的 marshal.loads 认不出来。"""
    env = os.environ.copy()
    env["M1LOGIC_CUSTOM_MARSHAL"] = "1"
    env["PYTHONHOME"] = str(pyhome)
    env["PYTHONPATH"] = str(pyhome / "Lib")
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    manifest = [{"src_path": str(src), "out_path": str(out), "dfile": dfile}]
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json",
                                     delete=False) as fh:
        json.dump(manifest, fh, ensure_ascii=False)
        mpath = Path(fh.name)
    try:
        r = subprocess.run([str(compiler), "-S", "-", str(mpath), str(optimize)],
                           input=HELPER_CODE, text=True, env=env)
        if r.returncode != 0:
            raise RuntimeError("recompiler 编译失败，返回码 %d" % r.returncode)
    finally:
        mpath.unlink(missing_ok=True)


def verify(marshal_blob: bytes, workdir: Path) -> bool:
    """补回 pyc 头，走 convert + pycdc，看能不能还原成源码。

    这不证明游戏一定 exec 得了，但能证明字节码结构合法、opcode 用的是
    游戏那套打乱后的编号 —— 编号错了 convert 或 pycdc 会直接失败。
    """
    pdir = workdir / "verify_in"
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "payload.pyc").write_bytes(PYC_MAGIC_36 + b"\x00" * 8 + marshal_blob)

    conv, out = workdir / "verify_conv", workdir / "verify_out"
    r1 = subprocess.run(
        ["env", "PYENV_VERSION=3.6.15", "pyenv", "exec", "python",
         str(ROOT / "tools" / "gunfire_pyc_convert.py"), "convert-dir",
         "--in-dir", str(pdir), "--out-dir", str(conv),
         "--map-json", str(ROOT / "tools" / "opcode_map.json")],
        capture_output=True, text=True)
    if r1.returncode != 0 or "ok=1" not in r1.stdout:
        print("  [verify] opcode 还原失败:\n%s%s" % (r1.stdout, r1.stderr))
        return False

    r2 = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "pycdc_decompile_dir.py"),
         "--in-dir", str(conv), "--out-dir", str(out)],
        capture_output=True, text=True)
    src = out / "payload.py"
    if not src.exists():
        print("  [verify] pycdc 没有产出:\n%s%s" % (r2.stdout, r2.stderr))
        return False

    text = src.read_text(encoding="utf-8", errors="replace")
    body = "\n".join(l for l in text.splitlines() if not l.startswith("#")).strip()
    print("  [verify] 反编译回读：")
    for line in body.splitlines():
        print("      %s" % line)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(
        description="把 Python 源码编译成游戏 exec 用的 payload")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--src", help="源文件")
    g.add_argument("-c", "--code", help="直接给一段源码")
    ap.add_argument("--dfile", default="gm_payload.py",
                    help="code object 的 co_filename（服务器下发的长 FixGM2v1.py 这样）")
    ap.add_argument("--out", help="输出到文件，不给就打到 stdout")
    ap.add_argument("--raw", action="store_true", help="输出原始 marshal 而非 base64")
    ap.add_argument("--verify", action="store_true", help="走 pycdc 还原核对")
    ap.add_argument("--optimize", type=int, default=-1, choices=[-1, 0, 1, 2])
    ap.add_argument("--compiler", default=str(DEFAULT_COMPILER))
    ap.add_argument("--python-home", default=str(DEFAULT_PYHOME))
    opt = ap.parse_args()

    compiler, pyhome = Path(opt.compiler).resolve(), Path(opt.python_home).resolve()
    if not compiler.is_file():
        ap.error("找不到 recompiler: %s" % compiler)
    if not (pyhome / "Lib").is_dir():
        ap.error("python home 下没有 Lib: %s" % pyhome)

    with tempfile.TemporaryDirectory(prefix="m1logic_payload_") as td:
        work = Path(td)
        if opt.code is not None:
            src = work / "payload.py"
            src.write_text(opt.code if opt.code.endswith("\n") else opt.code + "\n",
                           encoding="utf-8")
        else:
            src = Path(opt.src).resolve()
            if not src.is_file():
                ap.error("源文件不存在: %s" % src)

        pyc = work / "payload.pyc"
        compile_to_pyc(src, pyc, opt.dfile, opt.optimize, compiler, pyhome)

        blob = pyc.read_bytes()
        if blob[:4] != PYC_MAGIC_36:
            raise RuntimeError("pyc magic 不对: %s（期望 %s）"
                               % (blob[:4].hex(), PYC_MAGIC_36.hex()))
        marshal_blob = blob[PYC_HEADER_LEN:]

        print("源码 %d 字节 -> marshal %d 字节  co_filename=%s"
              % (src.stat().st_size, len(marshal_blob), opt.dfile), file=sys.stderr)
        print("  marshal 首字节 0x%02X（TYPE_CODE|FLAG_REF 应为 0xE3）"
              % marshal_blob[0], file=sys.stderr)

        if opt.verify and not verify(marshal_blob, work):
            return 1

        if opt.raw:
            if not opt.out:
                ap.error("--raw 必须配 --out，二进制不往终端打")
            Path(opt.out).write_bytes(marshal_blob)
            print("已写入 %s（%d 字节原始 marshal）" % (opt.out, len(marshal_blob)),
                  file=sys.stderr)
        else:
            b64 = base64.b64encode(marshal_blob).decode()
            if opt.out:
                Path(opt.out).write_text(b64, encoding="utf-8")
                print("已写入 %s（%d 字符 base64）" % (opt.out, len(b64)), file=sys.stderr)
            else:
                sys.stdout.write(b64 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
