#!/usr/bin/env python3
"""解 Duoyi 的 "EncryptedJson" 配置表。

名字叫 Encrypted，实际只是 **gzip**：

    DataHelper.DataMgr.GetDepressString(path)          # GameAssembly.dll 0x1808BD510
      -> DYResourceManager.Load(path, typeof(TextAsset))
      -> new MemoryStream(textAsset.bytes)
      -> new GZipStream(ms, CompressionMode.Decompress)
      -> new StreamReader(gz).ReadToEnd()
      -> JsonConvert.DeserializeObject<...>(str)

没有密钥、没有异或。所以从 AssetBundle 里把 TextAsset 的 raw bytes 抠出来，
gunzip 一下就是明文 JSON。

用法：

    # 已经拿到 TextAsset 的原始字节
    python3 tools/dy_config_decode.py decode scanruledata.bytes -o scanruledata.json

    # 不想拆 bundle：直接在 assets/bundle 二进制里扫 gzip 块
    python3 tools/dy_config_decode.py scan resources.assets -o out/configs

配置表在哪：AssetBundle 的 asset 名就是代码里的 path，
bundle 按 `Path.GetDirectoryName(path.ToLower())` 索引（见 DetectAssetBundle）：

    Res/Configs/EncryptedJson/scanruledata   -> bundle key "res/configs/encryptedjson"
    Res/Configs/Json/scanruledata            -> bundle key "res/configs/json"（未压缩的明文版，正式包里通常不带）
"""
import argparse
import gzip
import io
import zlib
import json
import os
import sys

GZIP_MAGIC = b"\x1f\x8b\x08"


def gunzip(data):
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as fh:
        return fh.read()


def as_json(text):
    """能解析成 JSON 就返回对象，否则 None。"""
    try:
        return json.loads(text)
    except Exception:
        return None


def cmd_decode(opt):
    raw = open(opt.src, "rb").read()
    # TextAsset 在 assets 文件里常带 4 字节长度前缀，容忍一下
    start = raw.find(GZIP_MAGIC)
    if start < 0:
        sys.exit("[error] 没找到 gzip 头，%s 可能不是 EncryptedJson" % opt.src)
    if start:
        print("[info] 跳过前 %d 字节（长度前缀/对齐）" % start)
    text = gunzip(raw[start:]).decode("utf-8", "replace")
    obj = as_json(text)
    out = opt.out or (os.path.splitext(opt.src)[0] + ".json")
    with open(out, "w", encoding="utf-8") as fh:
        if obj is None:
            print("[warn] 解出来不是合法 JSON，按原文保存")
            fh.write(text)
        else:
            json.dump(obj, fh, ensure_ascii=False, indent=2)
    print("[done] %s -> %s（%d 字节 -> %d 字符%s）"
          % (opt.src, out, len(raw), len(text),
             "，顶层 %d 项" % len(obj) if isinstance(obj, (dict, list)) else ""))


def _iter_gzip_blocks(data):
    """扫出所有 gzip 成员。

    不能用 GzipFile：它读完一个成员后会继续找下一个成员头，assets 里 gzip 块
    后面跟着的是别的数据，它会抛异常，连已经解出来的内容一起丢掉。
    zlib 的 decompressobj(wbits=31) 遇到流尾就停，剩下的放 unused_data。
    """
    pos = 0
    while True:
        i = data.find(GZIP_MAGIC, pos)
        if i < 0:
            return
        try:
            d = zlib.decompressobj(31)
            blob = d.decompress(data[i:])
            if not d.eof:          # 截断的流，不要
                raise zlib.error("truncated")
        except zlib.error:
            pos = i + 1
            continue
        if blob:
            yield i, blob
        pos = i + 1


def cmd_scan(opt):
    targets = []
    if os.path.isdir(opt.src):
        for dirpath, _d, files in os.walk(opt.src):
            for name in files:
                targets.append(os.path.join(dirpath, name))
    else:
        targets.append(opt.src)

    os.makedirs(opt.out, exist_ok=True)
    found = 0
    for path in targets:
        try:
            data = open(path, "rb").read()
        except OSError:
            continue
        for off, blob in _iter_gzip_blocks(data):
            try:
                text = blob.decode("utf-8")
            except UnicodeDecodeError:
                continue
            obj = as_json(text)
            if obj is None and not opt.all:
                continue
            found += 1
            base = "%s_0x%X" % (os.path.basename(path), off)
            dst = os.path.join(opt.out, base + (".json" if obj is not None else ".txt"))
            with open(dst, "w", encoding="utf-8") as fh:
                if obj is None:
                    fh.write(text)
                else:
                    json.dump(obj, fh, ensure_ascii=False, indent=2)
            hint = ""
            if isinstance(obj, dict):
                # 猜一下是哪张表：拿第一条记录的字段名
                first = next(iter(obj.values()), None)
                if isinstance(first, dict):
                    hint = "  字段=%s" % ",".join(list(first)[:6])
            print("  %-40s @0x%-8X %7d 字节%s" % (os.path.basename(path), off, len(blob), hint))
    print("[done] 命中 %d 个 gzip 块 -> %s" % (found, opt.out))
    if not found:
        print("       （AssetBundle 整体是 LZ4/LZMA 压缩的话扫不到，"
              "先用 AssetStudio/AssetRipper/UnityPy 导出 TextAsset 再用 decode）")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("decode", help="解一个 TextAsset 的原始字节")
    d.add_argument("src")
    d.add_argument("-o", "--out")
    d.set_defaults(func=cmd_decode)

    s = sub.add_parser("scan", help="在二进制里扫 gzip 配置块")
    s.add_argument("src", help="文件或目录")
    s.add_argument("-o", "--out", default="out/dyconfig")
    s.add_argument("--all", action="store_true", help="非 JSON 的 gzip 块也保存")
    s.set_defaults(func=cmd_scan)

    opt = ap.parse_args()
    opt.func(opt)


if __name__ == "__main__":
    main()
