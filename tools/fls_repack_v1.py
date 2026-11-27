#!/usr/bin/env python3
"""把改过的 .py 回包进 legacy FLS（data1 / data2 / data3）。

`--src` 给的每个源文件都编译，编出来和包里原件不同的就**整个文件**替换对应条目；
没给的、或者编出来与原件相同的条目原封不动（连压缩数据都不重做）。pyc 头保留原件的。

    # 改了哪个文件就传哪个文件（也可以传一个只放改动文件的目录）
    python3 tools/fls_repack_v1.py --fls fls/data1.fls \
        --src decompiled_data1_full/clientlogic/cl_formula.py \
        --source-root decompiled_data1_full --out-fls out/data1.fls

    # 只看会改到什么，不写包
    python3 tools/fls_repack_v1.py ... --dry-run

回包不做「这个函数到底改没改」之类的判定，也不依赖 pycdc / 标准 Python：反编译出的源码
编回去在语义和控制流上与原件一致（tools/pycdc_roundtrip_check.py 全量验证），所以整文件
替换是安全的；没必要换的文件，不传给 --src 就是了。
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import struct
import sys
import tempfile
import zlib

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from fls_unpacker_improved import LegacyFLSUnpacker
from gunfire_pyc_convert import CustomCode, MarshalReader, _co_filename_to_relpath
from m1logic_repack_v1 import build_manifest, run_compile
from fls_entry_name import entry_name as fls_entry_name, fls_hash64

ROOT = SCRIPT_DIR.parent


@dataclass
class LegacyEntryRecord:
    index: int
    compress: int
    central_flags: int
    crc32_plain: int
    compressed_size: int
    uncompressed_size: int
    local_offset: int
    decoded_name: str
    encoded_name_hex: str
    relative_pyc: str | None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compile modified Python sources and replace the matching pyc entries in a legacy FLS archive."
    )
    parser.add_argument("--fls", required=True, help="Original legacy .fls file")
    parser.add_argument("--src", required=True, help="Modified Python file or source directory")
    parser.add_argument("--out-fls", help="Output repacked .fls path")
    parser.add_argument(
        "--source-root",
        help="Source tree root used when decompiled files do not have # RelativePath headers",
    )
    parser.add_argument(
        "--manifest-out",
        help="Optional JSON manifest path describing source-to-entry replacements",
    )
    parser.add_argument(
        "--compiler",
        default=str(Path(__file__).resolve().with_name("m1logic_python3.6_macos")),
        help="Path to the compiled M1Logic Python 3.6.3 executable",
    )
    parser.add_argument(
        "--python-home",
        default=str(Path(__file__).resolve().parent.parent / "m1logic_recompiler"),
        help="Path to the m1logic_recompiler source tree",
    )
    parser.add_argument(
        "--optimize",
        type=int,
        default=-1,
        choices=(-1, 0, 1, 2),
        help="py_compile optimize level",
    )
    parser.add_argument("--keep-going", action="store_true", help="Skip files that fail to compile or match")
    parser.add_argument(
        "--allow-add",
        action="store_true",
        help="Allow adding new pyc entries when no matching FLS entry exists",
    )
    parser.add_argument("--quiet", action="store_true", help="Only print failures and final summary")
    parser.add_argument("--dry-run", action="store_true",
                        help="Compile and report what would change, do not write output fls")
    return parser


def extract_co_filename(pyc_data: bytes) -> str | None:
    if len(pyc_data) < 12:
        return None
    try:
        reader = MarshalReader(pyc_data[12:])
        root = reader.read_object()
    except Exception:
        return None
    if not isinstance(root, CustomCode):
        return None
    return root.co_filename


def extract_relative_pyc_from_bytes(pyc_data: bytes) -> str | None:
    co_filename = extract_co_filename(pyc_data)
    return _co_filename_to_relpath(co_filename) if co_filename else None


def deflate_raw(data: bytes) -> bytes:
    comp = zlib.compressobj(level=9, wbits=-15)
    return comp.compress(data) + comp.flush()


def encode_legacy_toc_name(path_text: str) -> bytes:
    normalized = path_text.replace("\\", "/").encode("utf-8")
    return bytes(byte ^ LegacyFLSUnpacker.TOC_NAME_XOR_KEY for byte in normalized)


def parse_legacy_entries(fls_path: Path) -> tuple[bytes, list[dict]]:
    unpacker = LegacyFLSUnpacker(fls_path)
    data = fls_path.read_bytes()
    toc_entries = unpacker.read_directory_entries()
    if not toc_entries:
        raise ValueError(f"{fls_path} does not look like a legacy FLS archive")

    first_local_offset = min(entry.local_offset for entry in toc_entries)
    prefix = data[:first_local_offset]

    cd_offset = struct.unpack_from("<I", data, len(data) - 8)[0]
    cursor = cd_offset
    records = []

    for index, entry in enumerate(toc_entries):
        sig = struct.unpack_from("<I", data, cursor)[0]
        if sig != LegacyFLSUnpacker.CENTRAL_DIR_MAGIC:
            raise ValueError(f"bad central dir magic at {cursor:#x}: {sig:#x}")

        compress = struct.unpack_from("<H", data, cursor + 4)[0]
        central_flags = struct.unpack_from("<I", data, cursor + 6)[0]
        crc32_plain = struct.unpack_from("<I", data, cursor + 10)[0]
        compressed_size = struct.unpack_from("<I", data, cursor + 14)[0]
        uncompressed_size = struct.unpack_from("<I", data, cursor + 18)[0]
        local_offset = struct.unpack_from("<I", data, cursor + 22)[0]
        name_len = struct.unpack_from("<H", data, cursor + 26)[0]
        encoded_name = data[cursor + 28: cursor + 28 + name_len]
        cursor += 28 + name_len

        local_magic = struct.unpack_from("<I", data, local_offset)[0]
        if local_magic != LegacyFLSUnpacker.LOCAL_HEADER_MAGIC:
            raise ValueError(f"bad local header magic at {local_offset:#x}: {local_magic:#x}")

        local_crc = struct.unpack_from("<I", data, local_offset + 6)[0]
        local_compressed_size = struct.unpack_from("<I", data, local_offset + 10)[0]
        local_uncompressed_size = struct.unpack_from("<I", data, local_offset + 14)[0]
        if (
            local_crc != crc32_plain
            or local_compressed_size != compressed_size
            or local_uncompressed_size != uncompressed_size
        ):
            raise ValueError(f"header mismatch for entry {index}")

        payload_start = local_offset + LegacyFLSUnpacker.LOCAL_HEADER_SIZE
        payload = data[payload_start: payload_start + compressed_size]
        plain, _ = unpacker._inflate_known_payload(payload, compressed=bool(compress))

        records.append(
            {
                "index": index,
                "compress": compress,
                "central_flags": central_flags,
                "crc32_plain": crc32_plain,
                "compressed_size": compressed_size,
                "uncompressed_size": uncompressed_size,
                "local_offset": local_offset,
                "decoded_name": entry.decoded_name,
                "encoded_name": encoded_name,
                "payload": payload,
                "plain": plain,
                "co_filename": extract_co_filename(plain),
            }
        )
        co_filename = records[-1]["co_filename"]
        records[-1]["relative_pyc"] = _co_filename_to_relpath(co_filename) if co_filename else None

    if cursor != len(data) - 8:
        raise ValueError("unexpected central directory tail layout")

    return prefix, records


def build_entry_map(records: list[dict]) -> dict[str, dict]:
    mapping: dict[str, dict] = {}
    for record in records:
        rel = record["relative_pyc"]
        if not rel:
            continue
        if rel in mapping:
            raise ValueError(f"duplicate relative pyc path in FLS: {rel}")
        mapping[rel] = record
    return mapping


def _candidate_conventions(rel: str):
    """(strip, prefix) 候选：包内 entry 名是相对某个挂载点的，挂载点未知就枚举。

    见 docs/fls_entry_name.md：name = "%llx%llx" % (H(prefix_key), H(path_key))，
    prefix 为空时 path_key 带前导 '/'，非空时 prefix_key = "/" + prefix。
    """
    parts = rel.replace("\\", "/").strip("/").split("/")
    for strip in range(1, len(parts)):
        yield strip, ""
        if strip >= 2:
            yield strip, "/".join(parts[1:strip]) + "/"


def detect_name_conventions(records: list[dict]):
    """反推每条已有 entry 用的是哪套 (strip, prefix)。

    返回 (每个目录用哪套, 全包最常见的那套, 没对上的条数)。
    新增文件必须跟同目录的邻居用同一套，否则游戏按 hash 查不到。
    """
    by_dir: dict[str, tuple[int, str]] = {}
    tally: dict[tuple[int, str], int] = {}
    unmatched = 0
    for record in records:
        rel = record.get("relative_pyc")
        if not rel:
            continue
        actual = bytes(b ^ LegacyFLSUnpacker.TOC_NAME_XOR_KEY
                       for b in record["encoded_name"]).decode("utf-8", "replace")
        hit = None
        for strip, prefix in _candidate_conventions(rel):
            parts = rel.replace("\\", "/").strip("/").split("/")
            if fls_entry_name("/".join(parts[strip:]), prefix) == actual:
                hit = (strip, prefix)
                break
        if hit is None:
            unmatched += 1
            continue
        tally[hit] = tally.get(hit, 0) + 1
        by_dir.setdefault(rel.rsplit("/", 1)[0] if "/" in rel else "", hit)
    dominant = max(tally, key=tally.get) if tally else (1, "")
    return by_dir, dominant, unmatched, tally


def convention_for(rel: str, by_dir: dict, dominant):
    """新文件用哪套：先找同目录，再逐级往上找，都没有就用全包最常见的那套。"""
    directory = rel.rsplit("/", 1)[0] if "/" in rel else ""
    while True:
        if directory in by_dir:
            return by_dir[directory]
        if not directory:
            return dominant
        directory = directory.rsplit("/", 1)[0] if "/" in directory else ""


def choose_template_record(records: list[dict]) -> dict:
    for record in records:
        if record.get("relative_pyc"):
            return record
    if records:
        return records[0]
    raise ValueError("cannot add new entry to an empty legacy fls archive")


def make_new_record(rel: str, plain: bytes, records: list[dict], template: dict | None = None,
                    convention: tuple[int, str] | None = None) -> dict:
    if template is None:
        template = choose_template_record(records)
    if convention is None:
        by_dir, dominant, _unmatched, _tally = detect_name_conventions(records)
        convention = convention_for(rel, by_dir, dominant)
    strip, name_prefix = convention
    parts = rel.replace("\\", "/").strip("/").split("/")
    toc_name = fls_entry_name("/".join(parts[strip:]), name_prefix)
    encoded_name = bytes(b ^ LegacyFLSUnpacker.TOC_NAME_XOR_KEY for b in toc_name.encode("utf-8"))
    payload = deflate_raw(plain) if template["compress"] else plain
    return {
        "index": len(records),
        "compress": template["compress"],
        "central_flags": template["central_flags"],
        "crc32_plain": zlib.crc32(plain) & 0xFFFFFFFF,
        "compressed_size": len(payload),
        "uncompressed_size": len(plain),
        "local_offset": 0,
        "decoded_name": toc_name,
        "encoded_name": encoded_name,
        "payload": payload,
        "plain": plain,
        "relative_pyc": rel,
    }


def rebuild_legacy_fls(prefix: bytes, records: list[dict]) -> bytes:
    out = bytearray(prefix)
    rewritten: list[dict] = []

    for record in records:
        local_offset = len(out)
        out.extend(struct.pack("<I", LegacyFLSUnpacker.LOCAL_HEADER_MAGIC))
        out.extend(struct.pack("<H", record["compress"]))
        out.extend(struct.pack("<I", record["crc32_plain"]))
        out.extend(struct.pack("<I", record["compressed_size"]))
        out.extend(struct.pack("<I", record["uncompressed_size"]))
        out.extend(record["payload"])

        copied = dict(record)
        copied["local_offset"] = local_offset
        rewritten.append(copied)

    cd_offset = len(out)
    for record in rewritten:
        encoded_name = record["encoded_name"]
        out.extend(struct.pack("<I", LegacyFLSUnpacker.CENTRAL_DIR_MAGIC))
        out.extend(struct.pack("<H", record["compress"]))
        out.extend(struct.pack("<I", record["central_flags"]))
        out.extend(struct.pack("<I", record["crc32_plain"]))
        out.extend(struct.pack("<I", record["compressed_size"]))
        out.extend(struct.pack("<I", record["uncompressed_size"]))
        out.extend(struct.pack("<I", record["local_offset"]))
        out.extend(struct.pack("<H", len(encoded_name)))
        out.extend(encoded_name)

    out.extend(struct.pack("<I", cd_offset))
    out.extend(struct.pack("<I", LegacyFLSUnpacker.END_OF_DIR_MAGIC))
    return bytes(out)


def verify_output(out_fls: Path, records: list[dict]) -> None:
    """重新读一遍写出的包：每个条目解出来都必须等于预期内容。"""
    _prefix, written = parse_legacy_entries(out_fls)
    if len(written) != len(records):
        raise ValueError("verification failed: entry count %d != %d" % (len(written), len(records)))
    for got, want in zip(written, records):
        if got["encoded_name"] != want["encoded_name"] or got["plain"] != want["plain"]:
            raise ValueError("verification failed for %s" % (want.get("relative_pyc") or want["decoded_name"]))


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    fls_path = Path(args.fls).resolve()
    src_path = Path(args.src).resolve()
    out_fls = Path(args.out_fls).resolve() if args.out_fls else fls_path.with_name(f"{fls_path.stem}_repacked.fls")
    source_root = Path(args.source_root).resolve() if args.source_root else (src_path if src_path.is_dir() else src_path.parent)
    compiler_path = Path(args.compiler).resolve()
    python_home = Path(args.python_home).resolve()
    manifest_out = Path(args.manifest_out).resolve() if args.manifest_out else None

    if not fls_path.is_file():
        parser.error(f"fls file not found: {fls_path}")
    if not src_path.exists():
        parser.error(f"source path not found: {src_path}")

    prefix, records = parse_legacy_entries(fls_path)
    entry_map = build_entry_map(records)
    by_dir, dominant, unmatched, tally = detect_name_conventions(records)
    template_record = choose_template_record(records)
    if not args.quiet:
        print("[name] entry 名约定: %s；未对上 %d 条"
              % ({"strip=%d prefix=%r" % k: v for k, v in tally.items()}, unmatched))

    tempdir = tempfile.TemporaryDirectory(prefix="fls_repack_")
    work = Path(tempdir.name)
    try:
        # 1. 编译所有源文件。co_filename 一律用原件的（报错栈与原版一致）。
        manifest = build_manifest(src_path=src_path, out_root=work / "user",
                                  source_root=source_root, use_header_paths=False)
        for item in manifest:
            record = entry_map.get(item["relative_pyc"])
            if record is not None and record["co_filename"]:
                item["dfile"] = record["co_filename"]
        rc = run_compile(manifest=manifest, compiler_path=compiler_path, python_home=python_home,
                         optimize=args.optimize, keep_going=args.keep_going, quiet=True)
        if rc != 0 and not args.keep_going:
            raise RuntimeError(f"custom pyc compile failed with code {rc}")

        # 2. 分类：与原件相同 / 要替换 / 新增
        results = []            # 每个源文件一条
        candidates = []
        for item in manifest:
            rel = item["relative_pyc"]
            out_pyc = Path(item["out_path"])
            entry = {"relative_pyc": rel, "src_path": item["src_path"], "status": None}
            results.append(entry)
            if not out_pyc.is_file():
                entry["status"] = "compile-failed"
                continue
            user = out_pyc.read_bytes()
            record = entry_map.get(rel)
            if record is None:
                if not args.allow_add:
                    message = f"no matching FLS entry for {rel}"
                    if args.keep_going:
                        print("[warn]", message)
                        entry["status"] = "no-entry"
                        continue
                    raise KeyError(message)
                convention = convention_for(rel, by_dir, dominant)
                record = make_new_record(rel, user, records, template_record, convention)
                records.append(record)
                entry_map[rel] = record
                entry.update(status="added", toc_name=record["decoded_name"],
                             convention="strip=%d prefix=%r" % convention)
                continue
            if user[12:] == record["plain"][12:]:
                entry["status"] = "untouched"
                continue
            candidates.append({"rel": rel, "record": record, "user": user, "entry": entry})

        # 3. 编出来和原件不同的：整个文件换成新编译的（pyc 头保留原件的）
        for cand in candidates:
            record, entry = cand["record"], cand["entry"]
            plain = record["plain"][:12] + cand["user"][12:]
            payload = deflate_raw(plain) if record["compress"] else plain
            record.update(plain=plain, payload=payload,
                          crc32_plain=zlib.crc32(plain) & 0xFFFFFFFF,
                          compressed_size=len(payload), uncompressed_size=len(plain))
            entry.update(status="replaced", fls_index=record["index"], toc_name=record["decoded_name"])

        # 4. 报告
        tally = {}
        for entry in results:
            tally[entry["status"]] = tally.get(entry["status"], 0) + 1
        print("[repack] 源文件 %d：与原件相同 %d，替换 %d，新增 %d，失败 %d"
              % (len(results), tally.get("untouched", 0), tally.get("replaced", 0),
                 tally.get("added", 0),
                 tally.get("compile-failed", 0) + tally.get("no-entry", 0)))
        if not args.quiet:
            for entry in results:
                if entry["status"] == "replaced":
                    print("[replace] %s" % entry["relative_pyc"])
                elif entry["status"] == "added":
                    print("[add] %s -> entry %s (%s)" % (entry["relative_pyc"], entry["toc_name"], entry["convention"]))
        for entry in results:
            if entry["status"] == "compile-failed":
                print("[fail] %s 编译失败，条目保持原样" % entry["relative_pyc"])

        if manifest_out:
            manifest_out.parent.mkdir(parents=True, exist_ok=True)
            manifest_out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

        if args.dry_run:
            print("[dry-run] 未写出")
            return 0

        out_fls.parent.mkdir(parents=True, exist_ok=True)
        out_fls.write_bytes(rebuild_legacy_fls(prefix, records))
        verify_output(out_fls, records)
        same = out_fls.read_bytes() == fls_path.read_bytes()
        print("[done] output=%s%s" % (out_fls, "（与原包逐字节相同）" if same else ""))
        return 0 if not (tally.get("compile-failed") and not args.keep_going) else 2
    finally:
        tempdir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
