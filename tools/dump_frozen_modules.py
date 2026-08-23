#!/usr/bin/env python3
"""从 m1logic4.dll 里抠出 frozen 模块的字节码。

C 实现的内置模块（C_logic / zipimport / marshal …）是原生代码，没有字节码可拿；
但 frozen 模块（_frozen_importlib 等）是编译好的 code object 直接以 marshal
字节数组内嵌在 DLL 里，可以整块导出。

    python3 tools/dump_frozen_modules.py reverse_bin/m1logic4_dump.dll -o out/frozen

产物是 .pyc（补上 12 字节 3.6 头），可直接进后续流水线：

    python3.6 tools/gunfire_pyc_convert.py convert-dir --in-dir out/frozen \
        --out-dir out/frozen_conv --map-json tools/opcode_map.json
    python3 tools/pycdc_decompile_dir.py --in-dir out/frozen_conv --out-dir out/frozen_py

原理：CPython 的 `struct _frozen { const char *name; const unsigned char *code; int size; }`
排成一张以 {0,0,0} 结尾的数组（x64 下每条 24 字节，size 为负表示 package）。
本脚本先在 PE 里找到 "_frozen_importlib" 字符串的 VA，再扫 .rdata/.data
找指向它的 8 字节指针，即为表头。
"""
import argparse
import os
import struct
import sys

PYC_MAGIC_36 = b"\x33\x0d\x0d\x0a"     # Python 3.6 = 3379
ENTRY_SIZE = 24                        # {ptr, ptr, int32} + 4 字节对齐


class PE:
    def __init__(self, data):
        self.data = data
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("不是 PE 文件")
        nsec = struct.unpack_from("<H", data, pe + 6)[0]
        optsz = struct.unpack_from("<H", data, pe + 20)[0]
        magic = struct.unpack_from("<H", data, pe + 24)[0]
        if magic != 0x20B:
            raise ValueError("只支持 PE32+（64 位）")
        self.base = struct.unpack_from("<Q", data, pe + 24 + 24)[0]
        self.secs = []
        off = pe + 24 + optsz
        for i in range(nsec):
            name, vsz, va, rsz, ro = struct.unpack_from("<8sIIII", data, off + i * 40)
            self.secs.append((name.rstrip(b"\0").decode("latin1"), va, vsz, ro, rsz))

    def off_of_va(self, va):
        rva = va - self.base
        for _n, sva, vsz, ro, rsz in self.secs:
            if sva <= rva < sva + max(vsz, rsz):
                return ro + (rva - sva)
        return None

    def va_of_off(self, off):
        for _n, sva, vsz, ro, rsz in self.secs:
            if ro <= off < ro + rsz:
                return self.base + sva + (off - ro)
        return None

    def cstring(self, va):
        off = self.off_of_va(va)
        if off is None:
            return None
        end = self.data.find(b"\0", off)
        return self.data[off:end].decode("latin1")


def find_frozen_table(pe, anchor=b"_frozen_importlib\0"):
    """返回所有看起来像 _PyImport_FrozenModules 的文件偏移。"""
    data = pe.data
    anchor_vas = []
    i = data.find(anchor)
    while i != -1:
        va = pe.va_of_off(i)
        if va is not None:
            anchor_vas.append(va)
        i = data.find(anchor, i + 1)

    hits = []
    for va in anchor_vas:
        needle = struct.pack("<Q", va)
        j = data.find(needle)
        while j != -1:
            if pe.va_of_off(j) is not None and _looks_like_table(pe, j):
                hits.append(j)
            j = data.find(needle, j + 1)
    return hits


def _looks_like_table(pe, off):
    """第一条能解析出名字和非空 code 指针，且 8 条以内出现 sentinel。"""
    try:
        for k in range(8):
            nptr, cptr, size = struct.unpack_from("<QQi", pe.data, off + k * ENTRY_SIZE)
            if nptr == 0 and cptr == 0 and size == 0:
                return k > 0
            if pe.off_of_va(nptr) is None or pe.off_of_va(cptr) is None:
                return False
            if not 0 < abs(size) < (1 << 24):
                return False
    except struct.error:
        return False
    return False


def read_table(pe, off):
    out = []
    for k in range(64):
        nptr, cptr, size = struct.unpack_from("<QQi", pe.data, off + k * ENTRY_SIZE)
        if nptr == 0 and cptr == 0 and size == 0:
            break
        name = pe.cstring(nptr)
        start = pe.off_of_va(cptr)
        blob = pe.data[start:start + abs(size)]
        out.append((name, size, blob))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll")
    ap.add_argument("-o", "--out-dir", default="out/frozen")
    ap.add_argument("--raw", action="store_true", help="额外保存未加 pyc 头的 .marshal")
    ap.add_argument("--table-offset", type=lambda x: int(x, 0),
                    help="直接指定表的文件偏移，跳过自动搜索")
    opt = ap.parse_args()

    pe = PE(open(opt.dll, "rb").read())
    print("[info] ImageBase = 0x%X" % pe.base)

    if opt.table_offset is not None:
        offs = [opt.table_offset]
    else:
        offs = find_frozen_table(pe)
        if not offs:
            sys.exit("[error] 没找到 frozen 模块表")
        print("[info] frozen 表 @ file 0x%X (VA 0x%X)" % (offs[0], pe.va_of_off(offs[0])))

    os.makedirs(opt.out_dir, exist_ok=True)
    entries = read_table(pe, offs[0])
    for name, size, blob in entries:
        pyc = os.path.join(opt.out_dir, name + ".pyc")
        with open(pyc, "wb") as fh:
            fh.write(PYC_MAGIC_36 + b"\0" * 8 + blob)
        if opt.raw:
            with open(os.path.join(opt.out_dir, name + ".marshal"), "wb") as fh:
                fh.write(blob)
        print("  %-28s %7d 字节  package=%-5s  marshal 首字节=0x%02X"
              % (name, abs(size), size < 0, blob[0] if blob else 0))
    print("[done] %d 个 -> %s" % (len(entries), opt.out_dir))


if __name__ == "__main__":
    main()
