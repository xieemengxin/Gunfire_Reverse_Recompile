#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""legacy FLS（data0~data3）包内 entry 名的哈希算法。

包里每条 entry 的名字不是路径，而是两个 64 位哈希拼出来的十六进制串：

    name = "%llx%llx" % (H(prefix_key), H(path_key))

逆向自 m1logic4.dll 里改过的 `Modules/zipimport.c`（`zipimporter.find_module`
附近，VA 0x1801C97C7；格式串 "%llx%llx" 在 0x1807B16F0）。原始 zipimport 是拿
路径字符串直接查 `self->_files`，这个版本改成先算哈希再查。

两个 key 的构造（对应 DLL 里那段 PyUnicode_FromFormat）：

    prefix 为空:  prefix_key = ""
                  path_key   = "/" + <相对包根的路径>
    prefix 非空:  prefix_key = "/" + prefix          （prefix 自带结尾 "/"）
                  path_key   = <相对 prefix 的路径>   （无前导 "/"）

哈希本身是「SAX 移位异或」和「乘法哈希」两路并行，再拼成 64 位：

    h1 = 0x4E67C6A7 ; h2 = 0
    每个字节 c（'\\' 先换成 '/'，然后按 **有符号** 扩展成 int32）：
        h1 ^= (h1 << 5) + c + (h1 >> 2)      # >> 是算术右移
        h2  = h2 * 0x1003F + c
    结果 = ((h1 << 32) | sign_extend64(h2)) ^ 0x7FFFFFFFFFFFFFFF

`sign_extend64(h2)` 是汇编里的 `movsxd rax, r9d` + `or`：h2 为负时高 32 位被
按位或成全 1，异或后变成 0x80000000 —— 这就是包里约一半 entry 名中间出现
`80000000` 的原因。`%llx` 不补零，所以名字长度是 29~32 不等，写包时别硬补成 32。

注意这里**不做大小写折叠**，和 FLS0/mdata 用的 `namehash_pure.py`（会先转大写、
返回 32 位）是两套完全不同的算法。

用法：
    # 算某个模块在包里的 entry 名
    python3 tools/fls_entry_name.py name cl_formula.pyc
    python3 tools/fls_entry_name.py name clclient/clc_cmd.pyc --prefix clinterface/

    # 列出包的 TOC
    python3 tools/fls_entry_name.py list fls/data1.fls --limit 10

    # 用解包出来的 pyc 的 co_filename 反推并校验整包
    python3 tools/fls_entry_name.py verify fls/data1.fls --names names1.txt --strip 1
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

M32 = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF

CENTRAL_DIR_MAGIC = 0x87F2017C
END_OF_DIR_MAGIC = 0xA1985237
TOC_ENTRY_SIZE = 28
TOC_NAME_XOR_KEY = 0xA5

H1_SEED = 0x4E67C6A7
H2_MUL = 0x1003F
FINAL_XOR = 0x7FFFFFFFFFFFFFFF


def _i32(value: int) -> int:
    value &= M32
    return value - 0x100000000 if value & 0x80000000 else value


def fls_hash64(text) -> int:
    """entry 名的一个 64 位半边。text 可以是 str（按 UTF-8）或 bytes。"""
    data = text.encode("utf-8") if isinstance(text, str) else text
    h1 = H1_SEED
    h2 = 0
    for byte in data:
        char = 0x2F if byte == 0x5C else byte          # '\' -> '/'
        value = char - 256 if char >= 0x80 else char   # movsx：字节按有符号扩展
        mixed = _i32((_i32(h1) << 5) & M32) + value + (_i32(h1) >> 2)
        h1 = (h1 ^ (mixed & M32)) & M32
        h2 = ((h2 * H2_MUL) + value) & M32
    low = (h2 - 0x100000000) & M64 if h2 & 0x80000000 else h2
    return (((h1 & M32) << 32) | low) ^ FINAL_XOR


def entry_name(path: str, prefix: str = "") -> str:
    """算包内 entry 名。

    path   —— prefix 非空时是相对 prefix 的路径，否则是相对包根的路径
    prefix —— zipimporter 的 prefix（形如 "clinterface/"），一般为空
    """
    path = path.replace("\\", "/").lstrip("/")
    if prefix:
        prefix_key = "/" + prefix
        path_key = path
    else:
        prefix_key = ""
        path_key = "/" + path
    # %llx 不补零
    return "%x%x" % (fls_hash64(prefix_key), fls_hash64(path_key))


def read_toc(fls_path: Path):
    """读 legacy FLS 的中央目录。返回 [(name, compress, crc?, mtime?, csize, usize, offset)]。"""
    data = fls_path.read_bytes()
    if len(data) < 8 or struct.unpack_from("<I", data, len(data) - 4)[0] != END_OF_DIR_MAGIC:
        raise ValueError("不是 legacy FLS（尾部魔数不匹配），FLS0 包请用 fls_unpacker_improved.py")
    cursor = struct.unpack_from("<I", data, len(data) - 8)[0]
    entries = []
    while cursor + TOC_ENTRY_SIZE <= len(data):
        if struct.unpack_from("<I", data, cursor)[0] != CENTRAL_DIR_MAGIC:
            break
        compress = struct.unpack_from("<H", data, cursor + 4)[0]
        mtime, crc = struct.unpack_from("<II", data, cursor + 6)
        csize, usize, offset = struct.unpack_from("<III", data, cursor + 14)
        name_len = struct.unpack_from("<H", data, cursor + 26)[0]
        cursor += TOC_ENTRY_SIZE
        raw = data[cursor:cursor + name_len]
        cursor += name_len
        name = bytes(b ^ TOC_NAME_XOR_KEY for b in raw).decode("utf-8", "replace")
        entries.append({
            "name": name, "compress": compress, "mtime": mtime, "crc": crc,
            "csize": csize, "usize": usize, "offset": offset,
        })
    return entries


def cmd_name(args) -> int:
    print(entry_name(args.path, args.prefix))
    return 0


def cmd_hash(args) -> int:
    print("%016x" % fls_hash64(args.text))
    return 0


def cmd_list(args) -> int:
    entries = read_toc(Path(args.fls))
    print("共 %d 条" % len(entries))
    for e in entries[:args.limit] if args.limit else entries:
        print("%-32s comp=%d csize=%-8d usize=%-8d off=0x%08X mtime=%d crc=%08x"
              % (e["name"], e["compress"], e["csize"], e["usize"], e["offset"],
                 e["mtime"], e["crc"]))
    return 0


def cmd_verify(args) -> int:
    """用 `gunfire_pyc_convert.py list-names` 的输出反推每条 entry 的逻辑路径并校验。"""
    entries = read_toc(Path(args.fls))
    paths = {}
    for line in Path(args.names).read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[0].startswith("file_"):
            paths[int(parts[0][5:-4])] = parts[1]

    ok = bad = 0
    misses = []
    for index, entry in enumerate(entries):
        path = paths.get(index)
        if path is None:
            continue
        rel = "/".join(path.split("/")[args.strip:])
        if entry_name(rel, args.prefix) == entry["name"]:
            ok += 1
        else:
            bad += 1
            if len(misses) < 5:
                misses.append((index, path, entry["name"], entry_name(rel, args.prefix)))
    print("匹配 %d / 不匹配 %d（strip=%d prefix=%r）" % (ok, bad, args.strip, args.prefix))
    for m in misses:
        print("   idx=%d %s\n      包内=%s\n      算出=%s" % m)
    return 0 if bad == 0 else 1


def cmd_selftest(args) -> int:
    checks = [
        ("", 0x31983958FFFFFFFF),
        ("/clinterface/", 0x301B9CD1821CEE11),
        ("/cl_achievement/mobile/s1092.pyc", 0x29916045AF2C420E),
        ("clclient/clc_cmd.pyc", 0xEC19B2859E6D2359),
    ]
    failed = 0
    for text, expect in checks:
        got = fls_hash64(text)
        flag = "ok " if got == expect else "FAIL"
        if got != expect:
            failed += 1
        print("%s H(%-34r) = %016x  期望 %016x" % (flag, text, got, expect))
    # 真实包里取到的完整 entry 名
    name = entry_name("cl_achievement/mobile/s1092.pyc")
    expect_name = "31983958ffffffff29916045af2c420e"
    print("%s entry_name('cl_achievement/mobile/s1092.pyc') = %s"
          % ("ok " if name == expect_name else "FAIL", name))
    failed += name != expect_name
    name = entry_name("clclient/clc_cmd.pyc", prefix="clinterface/")
    expect_name = "301b9cd1821cee11ec19b2859e6d2359"
    print("%s entry_name('clclient/clc_cmd.pyc', prefix='clinterface/') = %s"
          % ("ok " if name == expect_name else "FAIL", name))
    failed += name != expect_name
    print("self-check", "ok" if not failed else "FAILED")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.required = True

    p = sub.add_parser("name", help="算一个逻辑路径的包内 entry 名")
    p.add_argument("path")
    p.add_argument("--prefix", default="", help='zipimporter prefix，如 "clinterface/"')
    p.set_defaults(func=cmd_name)

    p = sub.add_parser("hash", help="算单个字符串的 64 位哈希")
    p.add_argument("text")
    p.set_defaults(func=cmd_hash)

    p = sub.add_parser("list", help="列出 legacy FLS 的中央目录")
    p.add_argument("fls")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("verify", help="拿 list-names 输出校验整包")
    p.add_argument("fls")
    p.add_argument("--names", required=True,
                   help="gunfire_pyc_convert.py list-names 的输出（file_N.pyc<TAB>co_filename）")
    p.add_argument("--strip", type=int, default=1, help="co_filename 要去掉的前导目录层数")
    p.add_argument("--prefix", default="")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("selftest", help="用真实包里取到的值自检")
    p.set_defaults(func=cmd_selftest)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
