#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按游戏自身的加载机制还原关卡配置（levelconf / mapinfo / levelinfo / line）。

机制（逆向自 `cllib/lib_load.py` + `cl_wardata/levelconf/load.py` + m1logic4.dll）：

    C_logic.SetResourcePackage({ "<包key>": "<flsName>" })
    C_frscene.ReadFile(sRealFile, sResource)
        包    = dResPackage["<sResource>.<sRealFile 的后缀>"]，sResource 为空时 key 就是 sRealFile
        条目  = FLS0 包里 file_hash == name_hash(sRealFile.upper())

    lib_load.LoadResource(sResource, sFile, sSuffix)
        sSuffix == 'json' 时真实文件名是 "<sFile>.txt"（逻辑层强制），否则 "<sFile>.<sSuffix>"

启动顺序：

    1. 硬编码 {"residx.txt": "data0"}，读出 residx
    2. residx 的 key "<mapid>/<type>" 换成 "<mapid>.<type>"，其中 json -> txt，
       合并进包表 → 之后按 mapid 就能定位到 mdataN
    3. levelconf.txt（也在 data0）给出 关卡 -> {map, arealine, topology, roundfilter}
    4. 进某关时按 arealine 的 key 取 line 名，依次读
       "<mapid>" 资源组下的 mapinfo.txt / levelinfo.txt / <line>.txt

所以包内 entry 名 = `name_hash(("mapinfo"|"levelinfo"|<line名>) + ".txt")`，
非 json 资源（hidepos / pxsc / map3dnavmesh / flynav）= `name_hash("<mapid>.<后缀>")`。

用法：
    python3 tools/fls_unpacker_improved.py fls/data0.fls -o extracted/extracted_data0
    python3 tools/unpack_levelconf.py                       # 还原 json，输出 extracted/levelconf
    python3 tools/unpack_levelconf.py --verify              # 只校验命中率，不落盘
    python3 tools/unpack_levelconf.py --with-binary         # 连 navmesh/pxsc/hidepos 一起导出
"""

from __future__ import annotations

import argparse
import collections
import json
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from namehash_pure import name_hash  # noqa: E402

FLS0_MAGIC = 0x464C5330
M32 = 0xFFFFFFFF

# 每张地图固定会有的两个 json 资源，见 levelconf/load.py 的 LoadMapResource / LoadLevelResource
FIXED_NAMES = ("mapinfo", "levelinfo")
BINARY_SUFFIXES = ("hidepos", "pxsc", "map3dnavmesh", "flynav")


def fls0_read(path: Path):
    """解一个 FLS0 包，返回 (原始数据, {file_hash: (offset, size)})。"""
    data = path.read_bytes()
    if struct.unpack_from("<I", data, 0)[0] != FLS0_MAGIC:
        raise ValueError("不是 FLS0: %s" % path)
    count, toc = struct.unpack_from("<II", data, 4)
    entries = {}
    for i in range(count):
        base = toc + i * 16
        file_hash, enc_unk, enc_size, enc_offset = struct.unpack_from("<4I", data, base)
        offset = (enc_offset ^ ((enc_size * i * 0xF718FE + 0x0D59D16C) & M32)) & M32
        size = (enc_size ^ ((file_hash * enc_unk + 0x0DF25E) & M32)) & M32
        entries[file_hash] = (offset, size)
    return data, entries


def fls0_xor(raw: bytes, file_hash: int) -> bytes:
    """FLS0 的 XOR：按 file_hash 派生 key，4 字节一组，尾巴按字节。自逆。

    只有走 C_frscene.ReadFile 的文本资源（json/txt）加了这层；navmesh / pxsc /
    hidepos / flynav 这些引擎直读的二进制资源是明文，别对它们做这个变换。
    """
    raw = bytearray(raw)
    key = ((file_hash + 9581739) ^ 0x937F4912) & M32
    key_bytes = struct.pack("<I", key)
    for pos in range(0, len(raw) - 3, 4):
        value = struct.unpack_from("<I", raw, pos)[0]
        struct.pack_into("<I", raw, pos, value ^ key)
    tail = (len(raw) // 4) * 4
    for i in range(len(raw) % 4):
        raw[tail + i] ^= key_bytes[i]
    return bytes(raw)


def fls0_entry_bytes(data: bytes, offset: int, size: int, file_hash: int,
                     encrypted: bool = True) -> bytes:
    raw = data[offset:offset + size]
    return fls0_xor(raw, file_hash) if encrypted else raw


def load_data0(data0_dir: Path):
    """从解包好的 data0 里认出 levelconf 和 residx（按 name_hash 认，不靠文件名）。"""
    want = {name_hash("levelconf.txt"): "levelconf", name_hash("residx.txt"): "residx"}
    found = {}
    for path in sorted(data0_dir.glob("*")):
        if not path.is_file():
            continue
        # 解包器把 hash 写进了文件名
        for token in path.stem.replace("_", " ").split():
            if token.lower().startswith("0x"):
                try:
                    key = want.get(int(token, 16))
                except ValueError:
                    continue
                if key:
                    found[key] = json.loads(path.read_text(encoding="utf-8-sig"))
    if len(found) != 2:
        # 退化到按内容认
        for path in sorted(data0_dir.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            sample = next(iter(doc.values()), None)
            if isinstance(sample, str) and sample.startswith("mdata"):
                found["residx"] = doc
            elif isinstance(sample, dict) and "arealine" in sample:
                found["levelconf"] = doc
    missing = {"levelconf", "residx"} - set(found)
    if missing:
        raise SystemExit("在 %s 里没找到 %s，请先解包 data0" % (data0_dir, missing))
    return found["levelconf"], found["residx"]


def map_to_lines(levelconf: dict):
    """mapid(str) -> set(line 名)，来自 levelconf 每关的 arealine。"""
    out = collections.defaultdict(set)
    for info in levelconf.values():
        if not isinstance(info, dict):
            continue
        mapid = str(info.get("map"))
        for weights in info.get("arealine", {}).values():
            out[mapid].update(weights)
    return out


def line_usage(levelconf: dict):
    """(mapid, line 名) -> [(关卡 id, area), ...]，用来在清单里说明这条 line 归谁用。"""
    idx = collections.defaultdict(list)
    for level, info in levelconf.items():
        if not isinstance(info, dict):
            continue
        mapid = str(info.get("map"))
        for area, weights in info.get("arealine", {}).items():
            for name in weights:
                idx[(mapid, name)].append((level, area))
    return idx


def load_extra_lines(path: Path):
    if not path.is_file():
        return set()
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.add(line)
    return names


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data0", default=str(ROOT / "extracted" / "extracted_data0"),
                    help="解包好的 data0 目录")
    ap.add_argument("--fls", default=str(ROOT / "fls"), help="放 mdataN.fls 的目录")
    ap.add_argument("--out", default=str(ROOT / "extracted" / "levelconf"))
    ap.add_argument("--extra-lines", default=str(ROOT / "tools" / "levelconf_extra_lines.txt"),
                    help="levelconf 未引用、靠 hash 反推出来的补充 line 名")
    ap.add_argument("--with-binary", action="store_true",
                    help="连 hidepos / pxsc / map3dnavmesh / flynav 一起导出（几百 MB）")
    ap.add_argument("--verify", action="store_true", help="只统计命中率，不写文件")
    args = ap.parse_args()

    data0_dir = Path(args.data0)
    if not data0_dir.is_dir():
        alt = ROOT / "extracted" / "data0"
        if alt.is_dir():
            data0_dir = alt
        else:
            raise SystemExit("data0 目录不存在: %s\n先跑 tools/fls_unpacker_improved.py fls/data0.fls -o %s"
                             % (args.data0, args.data0))
    fls_dir = Path(args.fls)
    out_dir = Path(args.out)

    levelconf, residx = load_data0(data0_dir)
    m2l = map_to_lines(levelconf)
    usage = line_usage(levelconf)
    extra = load_extra_lines(Path(args.extra_lines))

    # 全局名字表：line 名跨地图复用，直接合成一张表
    all_names = set(FIXED_NAMES) | extra
    for names in m2l.values():
        all_names |= names
    hash2name = {name_hash(n + ".txt"): n for n in all_names}

    print("levelconf: %d 关 / %d 张地图；line 名 %d 个（其中补充 %d 个）；名字表 %d 项"
          % (len(levelconf), len(m2l), len(all_names) - len(FIXED_NAMES), len(extra), len(hash2name)))

    json_pkgs = {}
    binary_pkgs = collections.defaultdict(dict)
    for key, pkg in residx.items():
        if "/" not in key:
            continue
        mapid, kind = key.split("/", 1)
        if kind == "json":
            json_pkgs[mapid] = pkg
        else:
            binary_pkgs[mapid][kind] = pkg

    manifest = []
    total = hit = 0
    unresolved = collections.Counter()
    unresolved_where = {}

    for mapid, pkg in sorted(json_pkgs.items()):
        path = fls_dir / (pkg + ".fls")
        if not path.is_file():
            print("  [skip] 缺包 %s（map %s）" % (path.name, mapid))
            continue
        data, entries = fls0_read(path)
        dst = out_dir / mapid
        if not args.verify:
            dst.mkdir(parents=True, exist_ok=True)
        for file_hash, (offset, size) in sorted(entries.items()):
            total += 1
            name = hash2name.get(file_hash)
            payload = fls0_entry_bytes(data, offset, size, file_hash)
            if name is None:
                unresolved[file_hash] += 1
                unresolved_where.setdefault(file_hash, (mapid, pkg))
                filename = "_unknown_0x%08X.json" % file_hash
            else:
                hit += 1
                filename = name + ".json"
            if not args.verify:
                (dst / filename).write_bytes(payload)
            manifest.append({
                "map": mapid, "package": pkg, "hash": "0x%08X" % file_hash,
                "name": name, "file": filename, "size": len(payload),
                "kind": ("mapinfo" if name == "mapinfo" else
                         "levelinfo" if name == "levelinfo" else
                         "line" if name else "unknown"),
                "levels": ["%s@area%s" % lv for lv in usage.get((mapid, name), ())],
            })

    if args.with_binary and not args.verify:
        for mapid, kinds in sorted(binary_pkgs.items()):
            for kind, pkg in sorted(kinds.items()):
                path = fls_dir / (pkg + ".fls")
                if not path.is_file():
                    continue
                data, entries = fls0_read(path)
                want = name_hash("%s.%s" % (mapid, kind))
                if want not in entries:
                    print("  [warn] %s/%s 在 %s 里找不到 0x%08X" % (mapid, kind, pkg, want))
                    continue
                offset, size = entries[want]
                dst = out_dir / mapid
                dst.mkdir(parents=True, exist_ok=True)
                (dst / ("%s.%s" % (mapid, kind))).write_bytes(
                    fls0_entry_bytes(data, offset, size, want, encrypted=False))

    print("json 条目 %d，按名字还原 %d，未解析 %d（去重 %d）"
          % (total, hit, total - hit, len(unresolved)))
    for file_hash, count in unresolved.most_common(10):
        mapid, pkg = unresolved_where[file_hash]
        print("   0x%08X x%d  首见于 map %s / %s" % (file_hash, count, mapid, pkg))

    if not args.verify:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
        import csv
        with (out_dir / "manifest.csv").open("w", newline="", encoding="utf-8") as fp:
            writer = csv.writer(fp)
            writer.writerow(["map", "package", "hash", "name", "kind", "size", "levels"])
            for row in manifest:
                writer.writerow([row["map"], row["package"], row["hash"], row["name"] or "",
                                 row["kind"], row["size"], ";".join(row["levels"])])
        print("输出: %s" % out_dir)
        print("  manifest.json / manifest.csv：每个文件属于哪张地图、在哪个 mdata 包、"
              "包内 hash、被哪些关卡的哪个 area 引用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
