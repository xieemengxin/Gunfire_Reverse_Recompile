#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FLS0 包（data0 / mdataN）的读写工具：替换、新增、删除包内条目。

FLS0 布局（全部小端）：

    +0   4  魔数 "0SLF"
    +4   4  条目数 count
    +8   4  TOC 偏移 toc_off
    +12  ..  数据区，各条目首尾相接，从偏移 12 开始
    toc_off  count*16  TOC，且 TOC 就在文件末尾（toc_off + count*16 == 文件大小）

TOC 每条 16 字节 `<u32 file_hash><u32 enc_unk><u32 enc_size><u32 enc_offset>`，
按条目下标 i 加密：

    enc_unk    = (i * 0x0E7C83D2 + file_hash)                 # 实测全部包的 dec_unk 恒为 0
    enc_size   = size   ^ (file_hash * enc_unk + 0x0DF25E)
    enc_offset = offset ^ (enc_size  * i * 0xF718FE + 0x0D59D16C)

TOC 按 file_hash 升序排列（游戏侧应是二分查找），数据区的物理顺序与 TOC 顺序无关。

条目内容：走 `C_frscene.ReadFile` 的**文本资源（json/txt）带一层 XOR**，key 由
file_hash 派生；navmesh / pxsc / hidepos / flynav 这些引擎直读的二进制资源是明文。
本工具按扩展名自动判断，也可以用 --xor / --no-xor 强制。

条目名 = `namehash_pure.name_hash(文件名.upper())`，规则见 tools/unpack_levelconf.py 文件头。

用法：
    # 看包里有什么
    python3 tools/fls0_repack.py list fls/mdata1.fls

    # 解包成 0x<HASH>.json/.bin，改完原样塞回去（往返逐字节一致）
    python3 tools/fls0_repack.py dump fls/mdata1.fls --out work/mdata1
    python3 tools/fls0_repack.py pack fls/mdata1.fls --src work/mdata1 --out out/mdata1.fls

    # 用一个目录里的同名文件替换（1_0203001.json -> name_hash("1_0203001.txt")）
    python3 tools/fls0_repack.py pack fls/mdata1.fls --src extracted/levelconf/1010101 \\
        --out out/mdata1.fls

    # 精确指定：把某个文件写成某个资源名
    python3 tools/fls0_repack.py pack fls/mdata1.fls --out out/mdata1.fls \\
        --set mapinfo.txt=my_mapinfo.json --set 1_0203001.txt=my_line.json

    # 自检：原样重打包应当与原文件逐字节相同
    python3 tools/fls0_repack.py verify fls/mdata1.fls
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from namehash_pure import name_hash  # noqa: E402

FLS0_MAGIC = 0x464C5330
HEADER_SIZE = 12
TOC_ENTRY_SIZE = 16
M32 = 0xFFFFFFFF

UNK_STEP = 0x0E7C83D2
SIZE_CONST = 0x0DF25E
OFFSET_MUL = 0xF718FE
OFFSET_CONST = 0x0D59D16C
XOR_ADD = 9581739
XOR_KEY = 0x937F4912

# 走 ReadFile 的文本资源才加 XOR
TEXT_SUFFIXES = (".txt", ".json")


def fls0_xor(raw: bytes, file_hash: int) -> bytes:
    """自逆变换：4 字节一组异或 key，尾巴不足 4 字节按字节异或。"""
    out = bytearray(raw)
    key = ((file_hash + XOR_ADD) ^ XOR_KEY) & M32
    key_bytes = struct.pack("<I", key)
    for pos in range(0, len(out) - 3, 4):
        value = struct.unpack_from("<I", out, pos)[0]
        struct.pack_into("<I", out, pos, value ^ key)
    tail = (len(out) // 4) * 4
    for i in range(len(out) % 4):
        out[tail + i] ^= key_bytes[i]
    return bytes(out)


class Fls0:
    """一个 FLS0 包。entries 保持数据区的物理顺序，重打包时沿用，方便逐字节自检。"""

    def __init__(self, path: Path | None = None):
        self.entries: list[dict] = []   # {hash, data}
        if path is not None:
            self.load(path)

    def load(self, path: Path):
        blob = path.read_bytes()
        if len(blob) < HEADER_SIZE or struct.unpack_from("<I", blob, 0)[0] != FLS0_MAGIC:
            raise ValueError("不是 FLS0 包: %s" % path)
        count, toc_off = struct.unpack_from("<II", blob, 4)
        if toc_off + count * TOC_ENTRY_SIZE != len(blob):
            raise ValueError("TOC 长度对不上: %s" % path)
        raw = []
        for i in range(count):
            base = toc_off + i * TOC_ENTRY_SIZE
            file_hash, enc_unk, enc_size, enc_offset = struct.unpack_from("<4I", blob, base)
            offset = (enc_offset ^ ((enc_size * i * OFFSET_MUL + OFFSET_CONST) & M32)) & M32
            size = (enc_size ^ ((file_hash * enc_unk + SIZE_CONST) & M32)) & M32
            dec_unk = (enc_unk ^ ((i * UNK_STEP + file_hash) & M32)) & M32
            if dec_unk != 0:
                print("[warn] 条目 0x%08X 的 unk 字段不是 0（%d），重打包会把它写成 0"
                      % (file_hash, dec_unk), file=sys.stderr)
            if offset + size > len(blob):
                raise ValueError("条目 0x%08X 越界" % file_hash)
            raw.append({"hash": file_hash, "offset": offset,
                        "data": blob[offset:offset + size]})
        raw.sort(key=lambda e: e["offset"])          # 保持物理顺序
        self.entries = [{"hash": e["hash"], "data": e["data"]} for e in raw]

    def index_of(self, file_hash: int):
        for i, e in enumerate(self.entries):
            if e["hash"] == file_hash:
                return i
        return None

    def put(self, file_hash: int, data: bytes) -> str:
        i = self.index_of(file_hash)
        if i is None:
            self.entries.append({"hash": file_hash, "data": data})
            return "added"
        old = len(self.entries[i]["data"])
        self.entries[i]["data"] = data
        return "same" if old == len(data) else "resized"

    def drop(self, file_hash: int) -> bool:
        i = self.index_of(file_hash)
        if i is None:
            return False
        self.entries.pop(i)
        return True

    def build(self) -> bytes:
        out = bytearray(b"\x00" * HEADER_SIZE)
        placed = []
        for entry in self.entries:
            placed.append({"hash": entry["hash"], "offset": len(out), "size": len(entry["data"])})
            out += entry["data"]
        toc_off = len(out)

        # TOC 按 hash 升序；加密字段依赖的 i 是 TOC 下标，不是物理顺序
        for i, meta in enumerate(sorted(placed, key=lambda m: m["hash"])):
            file_hash = meta["hash"]
            enc_unk = (i * UNK_STEP + file_hash) & M32
            enc_size = (meta["size"] ^ ((file_hash * enc_unk + SIZE_CONST) & M32)) & M32
            enc_offset = (meta["offset"] ^ ((enc_size * i * OFFSET_MUL + OFFSET_CONST) & M32)) & M32
            out += struct.pack("<4I", file_hash, enc_unk, enc_size, enc_offset)

        struct.pack_into("<I", out, 0, FLS0_MAGIC)
        struct.pack_into("<II", out, 4, len(placed), toc_off)
        return bytes(out)


def is_text_resource(resource_name: str) -> bool:
    return resource_name.lower().endswith(TEXT_SUFFIXES)


HASH_NAME_RE = re.compile(r"0x([0-9A-Fa-f]{8})")


def hash_from_filename(path: Path):
    """dump 出来的 0x<HASH>.json / 0x<HASH>.bin，直接按 hash 回写，不需要知道原名。"""
    m = HASH_NAME_RE.search(path.stem)
    return int(m.group(1), 16) if m else None


def resource_name_for(path: Path) -> str:
    """本地文件名 -> 包内资源名。json 在包里一律是 .txt（逻辑层强制换的后缀）。"""
    if path.suffix.lower() == ".json":
        return path.stem + ".txt"
    return path.name


def cmd_list(args) -> int:
    pkg = Fls0(Path(args.fls))
    names = {}
    if args.names:
        for line in Path(args.names).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                names[name_hash(line)] = line
    print("%d 个条目（按数据区顺序）" % len(pkg.entries))
    for e in pkg.entries:
        head = e["data"][:4]
        guess = names.get(e["hash"], "")
        print("  0x%08X  %-9d  %-24s 原始头=%s" % (e["hash"], len(e["data"]), guess, head))
    return 0


def cmd_pack(args) -> int:
    pkg = Fls0(Path(args.fls))
    changes = []

    def apply(resource: str, payload: bytes, force_xor):
        file_hash = name_hash(resource)
        encrypt = is_text_resource(resource) if force_xor is None else force_xor
        blob = fls0_xor(payload, file_hash) if encrypt else payload
        how = pkg.put(file_hash, blob)
        changes.append((resource, "0x%08X" % file_hash, how, len(payload),
                        "xor" if encrypt else "raw"))

    force = None if not (args.xor or args.no_xor) else bool(args.xor)

    if args.src:
        src = Path(args.src)
        if not src.is_dir():
            raise SystemExit("--src 不是目录: %s" % src)
        known = {e["hash"] for e in pkg.entries}
        for path in sorted(src.iterdir()):
            if not path.is_file() or path.name.startswith("manifest"):
                continue
            file_hash = hash_from_filename(path)
            if file_hash is not None:
                # 按 hash 直接回写（dump 或通用解包器的产物）
                encrypt = (path.suffix.lower() in (".json", ".txt")) if force is None else force
                blob = fls0_xor(path.read_bytes(), file_hash) if encrypt else path.read_bytes()
                if not args.allow_new and file_hash not in known:
                    print("[skip] 0x%08X 在原包里不存在（要新增请加 --allow-new）" % file_hash)
                    continue
                how = pkg.put(file_hash, blob)
                changes.append(("0x%08X" % file_hash, "0x%08X" % file_hash, how,
                                path.stat().st_size, "xor" if encrypt else "raw"))
                continue
            resource = resource_name_for(path)
            if not args.allow_new and name_hash(resource) not in known:
                print("[skip] %s 在原包里不存在（要新增请加 --allow-new）" % resource)
                continue
            apply(resource, path.read_bytes(), force)

    for item in args.set or ():
        if "=" not in item:
            raise SystemExit("--set 要写成 资源名=本地文件，比如 mapinfo.txt=my.json")
        resource, local = item.split("=", 1)
        apply(resource, Path(local).read_bytes(), force)

    for resource in args.delete or ():
        if pkg.drop(name_hash(resource)):
            changes.append((resource, "0x%08X" % name_hash(resource), "deleted", 0, "-"))
        else:
            print("[skip] 包里没有 %s" % resource)

    if not changes:
        print("没有任何改动")
        return 1

    blob = pkg.build()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)

    for resource, h, how, size, mode in changes:
        print("  %-9s %-24s %s  %d 字节 (%s)" % (how, resource, h, size, mode))
    print("写出 %s：%d 个条目，%d 字节" % (out, len(pkg.entries), len(blob)))
    return 0


def cmd_dump(args) -> int:
    """解包成 0x<HASH>.json / 0x<HASH>.bin，可直接被 `pack --src` 吃回去。"""
    pkg = Fls0(Path(args.fls))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    names = {}
    if args.names:
        for line in Path(args.names).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                names[name_hash(line)] = line

    text = binary = 0
    for entry in pkg.entries:
        file_hash = entry["hash"]
        plain = fls0_xor(entry["data"], file_hash)
        # 解出来像文本就是文本资源（json/txt 才加 XOR），否则是引擎直读的二进制
        looks_text = plain[:1] in (b"{", b"[") or plain[:4] in (b"\xef\xbb\xbf{", b"\xef\xbb\xbf[")
        if looks_text:
            payload, suffix = plain, ".json"
            text += 1
        else:
            payload, suffix = entry["data"], ".bin"
            binary += 1
        stem = "0x%08X" % file_hash
        if file_hash in names:
            stem += "_" + names[file_hash].rsplit(".", 1)[0]
        (out / (stem + suffix)).write_bytes(payload)
    print("%d 个条目 -> %s（文本 %d 已解密写成 .json，二进制 %d 原样写成 .bin）"
          % (len(pkg.entries), out, text, binary))
    print("改完用: python3 tools/fls0_repack.py pack %s --src %s --out <新包>" % (args.fls, out))
    return 0


def cmd_verify(args) -> int:
    """原样重打包应当与原文件逐字节一致——这是对写入端的完整验证。"""
    paths = [Path(p) for p in args.fls]
    ok = bad = skipped = 0
    for path in paths:
        try:
            pkg = Fls0(path)
        except ValueError as exc:
            skipped += 1
            if args.verbose:
                print("  [skip] %s: %s" % (path.name, exc))
            continue
        rebuilt = pkg.build()
        original = path.read_bytes()
        if rebuilt == original:
            ok += 1
        else:
            bad += 1
            print("  [FAIL] %s  原 %d 字节 / 重建 %d 字节" % (path.name, len(original), len(rebuilt)))
            for i in range(min(len(rebuilt), len(original))):
                if rebuilt[i] != original[i]:
                    print("         首个不同字节 @0x%X" % i)
                    break
    print("逐字节一致 %d，不一致 %d，跳过 %d" % (ok, bad, skipped))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.required = True

    p = sub.add_parser("list", help="列出包内条目")
    p.add_argument("fls")
    p.add_argument("--names", help="一行一个候选资源名，用来把 hash 反标成名字")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("pack", help="替换/新增/删除条目后写出新包")
    p.add_argument("fls", help="原包")
    p.add_argument("--out", required=True, help="输出包（别覆盖原包）")
    p.add_argument("--src", help="源目录：按文件名匹配包内资源（*.json -> *.txt）")
    p.add_argument("--set", action="append", metavar="资源名=本地文件",
                   help="精确指定一条，可重复")
    p.add_argument("--delete", action="append", metavar="资源名", help="删除一条，可重复")
    p.add_argument("--allow-new", action="store_true", help="允许 --src 引入原包没有的资源")
    p.add_argument("--xor", action="store_true", help="强制加 XOR")
    p.add_argument("--no-xor", action="store_true", help="强制不加 XOR")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("dump", help="解包成 0x<HASH>.json/.bin，可被 pack --src 直接吃回去")
    p.add_argument("fls")
    p.add_argument("--out", required=True)
    p.add_argument("--names", help="一行一个候选资源名，命中的会把名字附在文件名后面")
    p.set_defaults(func=cmd_dump)

    p = sub.add_parser("verify", help="原样重打包并与原文件逐字节比对")
    p.add_argument("fls", nargs="+")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=cmd_verify)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
