#!/usr/bin/env python3
"""检查并打包 GMScripts/New_Python，给 Windows 上的 GM 用。

检查三件事：
  1. 每个 .py 能用 Python 3.6 编译（游戏和 GM 都是 3.6，新语法在这儿查出来）
  2. Utils.py 能单独执行、重跑不炸，模块级不往 globals 漏临时名字
  3. 长度与字符：
       - 旧版 GuGuMod 面板会把脚本截到 16000 字符（UniverseLib 给 Unity InputField
         设的 characterLimit），2026-08-27 改过的 GMProPanel.cs 已经没有这条限制，
         所以超长只提醒不拦。
       - 面板按 LPStr（ANSI 代码页，中文系统是 GBK）传字符串，GBK 里没有的字符会变 '?'。

用法：
    python3 tools/pack_gm_scripts.py             # 检查 + 打包
    python3 tools/pack_gm_scripts.py --check     # 只检查
    python3 tools/pack_gm_scripts.py --out x.zip # 指定输出
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "GMScripts", "New_Python")
DEFAULT_OUT = os.path.join(SRC_DIR, "枪火脚本新.zip")

OLD_PANEL_LIMIT = 16000     # 旧版面板 UniverseLib MAX_INPUTFIELD_CHARS；新面板无此限制

# 在 Python 3.6 里跑的检查脚本：逐个 compile，再把 Utils.py 跑两遍。
HELPER = r'''
import contextlib, glob, io, json, os, sys
src_dir = sys.argv[1]
out = {"compile": {}, "utils": None, "version": sys.version.split()[0]}
for path in sorted(glob.glob(os.path.join(src_dir, "*.py"))):
    name = os.path.basename(path)
    text = io.open(path, encoding="utf-8").read()
    try:
        compile(text, name, "exec")
        out["compile"][name] = None
    except SyntaxError as e:
        out["compile"][name] = "%s (line %s)" % (e.msg, e.lineno)

def run(g):
    path = os.path.join(src_dir, "Utils.py")
    exec(compile(io.open(path, encoding="utf-8").read(), "Utils.py", "exec"), g)

g = {"__builtins__": __builtins__}
try:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        run(g)
        run(g)          # 重跑一遍也得正常
    methods = sorted(k for k in vars(g["Utils"]) if not k.startswith("_"))
    out["utils"] = {
        "count": len(methods),
        "leaked": [k for k in g if k.startswith("_") and k != "__builtins__"],
        "log": buf.getvalue().strip().splitlines(),
    }
except Exception as e:
    out["utils"] = {"error": "%s: %s" % (type(e).__name__, e)}
print(json.dumps(out, ensure_ascii=False))
'''


def find_python36():
    cands = [shutil.which("python3.6")]
    cands += sorted(glob.glob(os.path.expanduser("~/.pyenv/versions/3.6.*/bin/python3.6")),
                    reverse=True)
    for c in cands:
        if not c:
            continue
        try:
            v = subprocess.run([c, "-c", "import sys;print(sys.version_info[:2])"],
                               capture_output=True, text=True, timeout=20)
            if v.returncode == 0 and "(3, 6)" in v.stdout:
                return c
        except Exception:
            continue
    return None


def check(src_dir):
    problems, warnings = [], []
    rows = []
    for path in sorted(glob.glob(os.path.join(src_dir, "*.py"))):
        name = os.path.basename(path)
        raw = open(path, "rb").read()
        if raw.startswith(b"\xef\xbb\xbf"):
            warnings.append("%s: 带 UTF-8 BOM（GM 会跳过，但没必要留）" % name)
            raw = raw[3:]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            problems.append("%s: 不是合法 UTF-8（%s）" % (name, e))
            continue
        chars = len(text)
        # Windows 上被编辑器另存成 CRLF 后每行多 1 个字符，按最坏情况算
        chars_crlf = chars + text.count("\n") - text.count("\r\n")
        rows.append((name, len(raw), chars, chars_crlf))
        if chars_crlf >= OLD_PANEL_LIMIT:
            warnings.append("%s: %d 字符（CRLF 后 %d）>= %d，旧版面板会截断；新面板不受影响"
                            % (name, chars, chars_crlf, OLD_PANEL_LIMIT))
        bad = []
        for ln, line in enumerate(text.split("\n"), 1):
            try:
                line.encode("gbk")
            except UnicodeEncodeError as e:
                bad.append("行 %d %r" % (ln, line[e.start:e.end]))
        if bad:
            warnings.append("%s: 有 GBK 里没有的字符，面板传给 dll 时会变 '?'：%s"
                            % (name, "; ".join(bad[:5])))

    print("%-20s %8s %8s %10s" % ("文件", "字节", "字符", "CRLF后字符"))
    for name, nb, nc, ncc in rows:
        print("%-20s %8d %8d %10d%s" % (name, nb, nc, ncc,
                                        "  <- 旧面板会截断" if ncc >= OLD_PANEL_LIMIT else ""))
    print()

    py = find_python36()
    if not py:
        warnings.append("没找到 Python 3.6，语法检查用的是 %s；3.6 不认的新语法查不出来"
                        % sys.executable)
        py = sys.executable
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as fh:
        fh.write(HELPER)
        helper = fh.name
    try:
        r = subprocess.run([py, "-S", helper, src_dir], capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(helper)
    if r.returncode != 0:
        problems.append("检查脚本自己挂了：%s" % (r.stderr.strip() or r.stdout.strip()))
        return problems, warnings
    res = json.loads(r.stdout.strip().splitlines()[-1])
    print("语法检查（Python %s）：" % res["version"])
    for name, err in res["compile"].items():
        print("  %-20s %s" % (name, err or "OK"))
        if err:
            problems.append("%s: 编译失败 %s" % (name, err))
    u = res["utils"]
    print("Utils.py 执行：")
    if "error" in u:
        problems.append("Utils.py 执行失败：%s" % u["error"])
        print("  失败：%s" % u["error"])
    else:
        for line in u["log"]:
            print("  " + line)
        print("  跑两遍后共 %d 个方法" % u["count"])
        if u["count"] == 0:
            problems.append("Utils 上一个方法都没有")
        if u["leaked"]:
            warnings.append("Utils.py 往 globals 里漏了临时名字：%s" % u["leaked"])
    return problems, warnings


def pack(src_dir, out_path):
    names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(src_dir, "*.py")))
    names += [n for n in ("README.md",) if os.path.exists(os.path.join(src_dir, n))]
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for n in names:
            zf.write(os.path.join(src_dir, n), n)   # 平铺，不带 __MACOSX / 目录层
    print("\n已打包 %s（%d 个文件，%d 字节）："
          % (out_path, len(names), os.path.getsize(out_path)))
    for n in names:
        print("  " + n)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=SRC_DIR)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="只检查不打包")
    args = ap.parse_args()

    problems, warnings = check(args.src)
    for w in warnings:
        print("提醒: " + w)
    if problems:
        for p in problems:
            print("错误: " + p)
        print("\n有 %d 个问题，没有打包。" % len(problems))
        sys.exit(1)
    if args.check:
        print("\n检查通过。")
        return
    pack(args.src, args.out)


if __name__ == "__main__":
    main()
