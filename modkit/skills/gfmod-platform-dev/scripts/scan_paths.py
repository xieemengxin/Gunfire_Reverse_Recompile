#!/usr/bin/env python3
"""发布前检查：产物里不得出现开发机的绝对路径 / 用户名（含 dll 内嵌的压缩 pdb）。

用法：python3 scan_paths.py <目录或文件>... [--needle 额外关键字 ...]
缺省关键字：当前用户名、家目录路径。命中任何一个就列出并以 1 退出。
"""
import getpass, os, sys, zlib


def needles(extra):
    words = [getpass.getuser(), os.path.expanduser("~")] + extra
    out = []
    for w in words:
        if w:
            out += [w.encode("utf-8"), w.encode("utf-16-le")]
    return out


def embedded_pdbs(data):
    i = data.find(b"MPDB")
    while i != -1:
        size = int.from_bytes(data[i + 4:i + 8], "little")
        try:
            yield zlib.decompressobj(-15).decompress(data[i + 8:], size + 16)
        except zlib.error:
            pass
        i = data.find(b"MPDB", i + 4)


def hits(path, ns):
    data = open(path, "rb").read()
    found = [n for n in ns if n in data]
    for pdb in embedded_pdbs(data):
        if any(n in pdb for n in ns):
            found.append(b"<embedded pdb>")
    return found


def main(argv):
    extra = []
    if "--needle" in argv:
        k = argv.index("--needle")
        extra, argv = argv[k + 1:], argv[:k]
    ns = needles(extra)
    bad = 0
    for root in argv:
        files = [root] if os.path.isfile(root) else [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs]
        for p in files:
            h = hits(p, ns)
            if h:
                bad += 1
                print("含开发机路径:", p, sorted({x.decode("utf-8", "replace") for x in h}))
    print("命中文件数:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
