"""生成 WAV 样本 wav_vectors.json：SDK 的构建期核对（gfmod_sdk/wav.py）与加载器的解码（loader/WavDecode.cs，loader.tests AudioTests）用同一组样本，
核对两层对同一个文件给出同样的结果（能用：声道 / 采样率 / 位数 / 帧数相同，加载器另核对前几个采样值；不能用：同一个错误代号）。

    python3 modkit/sdk/tests/data/make_wav_vectors.py          # 重新生成（入库）；sdk/tests/test_sound.py 核对入库的与这里生成的一致

每个样本：name、b64（文件字节；pad > 0 时文件末尾再补 pad 个 0 字节，避免把几百 KB 的静音写进 json）、expect：
{"error": 代号} 或 {"channels", "rate", "bits", "float", "frames", "samples": 前几个采样（交错，按构造时的整数值算出的期望浮点）}。
全部是程序构造的数据，不含任何外部素材。
"""
import base64
import json
import os
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "wav_vectors.json")
GUID_TAIL = b"\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"     # KSDATAFORMAT_SUBTYPE_* 的后 14 字节


def chunk(cid, body, size=None):
    n = len(body) if size is None else size
    return cid + struct.pack("<I", n) + body + (b"\x00" if len(body) % 2 else b"")


def fmt(tag, channels, rate, bits, align=None, ext_tag=None, ext_len=None):
    align = channels * bits // 8 if align is None else align
    body = struct.pack("<HHIIHH", tag, channels, rate, rate * align, align, bits)
    if ext_tag is not None:
        ext = struct.pack("<HHI", 22, bits, 3 if channels == 2 else 4) + struct.pack("<H", ext_tag) + GUID_TAIL
        body += ext[:ext_len] if ext_len is not None else ext
    return chunk(b"fmt ", body)


def riff(*chunks, kind=b"WAVE"):
    body = kind + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def pcm(bits, values):
    if bits == 8:
        return bytes(v + 128 for v in values)
    if bits == 16:
        return struct.pack("<%dh" % len(values), *values)
    if bits == 24:
        return b"".join(struct.pack("<i", v)[:3] for v in values)
    return struct.pack("<%di" % len(values), *values)


def ok(name, data, channels, rate, bits, is_float, frames, samples, pad=0):
    return {"name": name, "b64": base64.b64encode(data).decode("ascii"), "pad": pad,
            "expect": {"channels": channels, "rate": rate, "bits": bits, "float": is_float, "frames": frames, "samples": samples}}


def bad(name, data, code, pad=0):
    return {"name": name, "b64": base64.b64encode(data).decode("ascii"), "pad": pad, "expect": {"error": code}}


def vectors():
    i16 = [0, 16384, -16384, 32767, -32768, 1]
    i8 = [0, 127, -128, 64]
    i24 = [0, 4194304, -8388608, 8388607]
    i32 = [0, 1073741824, -2147483648, 2147483647]
    f32 = [0.0, 0.25, -0.75, 1.0]
    out = [
        ok("pcm16-mono-44100", riff(fmt(1, 1, 44100, 16), chunk(b"data", pcm(16, i16))), 1, 44100, 16, False, 6, [v / 32768.0 for v in i16]),
        ok("pcm8-stereo-22050", riff(fmt(1, 2, 22050, 8), chunk(b"data", pcm(8, i8))), 2, 22050, 8, False, 2, [v / 128.0 for v in i8]),
        ok("pcm24-mono-48000", riff(fmt(1, 1, 48000, 24), chunk(b"data", pcm(24, i24))), 1, 48000, 24, False, 4, [v / 8388608.0 for v in i24]),
        ok("pcm32-stereo-8000", riff(fmt(1, 2, 8000, 32), chunk(b"data", pcm(32, i32))), 2, 8000, 32, False, 2, [v / 2147483648.0 for v in i32]),
        ok("float32-mono-44100", riff(fmt(3, 1, 44100, 32), chunk(b"data", struct.pack("<4f", *f32))), 1, 44100, 32, True, 4, f32),
        ok("extensible-pcm16-stereo", riff(fmt(0xFFFE, 2, 32000, 16, ext_tag=1), chunk(b"data", pcm(16, i16[:4]))), 2, 32000, 16, False, 2,
           [v / 32768.0 for v in i16[:4]]),
        ok("extensible-float32-mono", riff(fmt(0xFFFE, 1, 44100, 32, ext_tag=3), chunk(b"data", struct.pack("<4f", *f32))), 1, 44100, 32, True, 4, f32),
        # data 在 fmt 前面、中间夹一个奇数长度的块（后面有填充字节），末尾多一个不完整的帧（按整帧算）
        ok("data-first-odd-chunk", riff(chunk(b"data", pcm(16, i16[:3]) + b"\x01"), chunk(b"LIST", b"abc"), fmt(1, 1, 11025, 16)), 1, 11025, 16, False, 3,
           [v / 32768.0 for v in i16[:3]]),
        # 正好 30 秒（不超过上限）：8 kHz 单声道 16 位 = 480000 字节的静音
        ok("pcm16-30s", riff(fmt(1, 1, 8000, 16), chunk(b"data", b"", size=480000)), 1, 8000, 16, False, 240000, [0.0, 0.0], pad=480000),
        bad("not-riff", b"RIFX" + b"\x00" * 40, "not-riff"),
        bad("short", b"RIFF", "not-riff"),
        bad("not-wave", riff(fmt(1, 1, 44100, 16), kind=b"AVI "), "not-wave"),
        bad("no-fmt", riff(chunk(b"data", pcm(16, i16))), "no-fmt"),
        bad("no-data", riff(fmt(1, 1, 44100, 16)), "no-data"),
        bad("truncated", riff(fmt(1, 1, 44100, 16), chunk(b"data", pcm(16, i16), size=100)), "truncated"),
        bad("adpcm", riff(fmt(2, 1, 44100, 4, align=256), chunk(b"data", b"\x00" * 256)), "format"),
        bad("pcm12", riff(fmt(1, 1, 44100, 12, align=2), chunk(b"data", b"\x00" * 4)), "format"),
        bad("float64", riff(fmt(3, 1, 44100, 64), chunk(b"data", b"\x00" * 16)), "format"),
        bad("fmt-short", riff(chunk(b"fmt ", b"\x01\x00\x01\x00"), chunk(b"data", b"\x00\x00")), "format"),
        bad("extensible-short", riff(fmt(0xFFFE, 1, 44100, 16, ext_tag=1, ext_len=6), chunk(b"data", b"\x00\x00")), "format"),
        bad("extensible-adpcm", riff(fmt(0xFFFE, 1, 44100, 16, ext_tag=2), chunk(b"data", b"\x00\x00")), "format"),
        bad("three-channels", riff(fmt(1, 3, 44100, 16), chunk(b"data", b"\x00" * 6)), "channels"),
        bad("align-mismatch", riff(fmt(1, 2, 44100, 16, align=2), chunk(b"data", b"\x00" * 8)), "format"),
        bad("rate-96k", riff(fmt(1, 1, 96000, 16), chunk(b"data", b"\x00" * 4)), "rate"),
        bad("rate-4k", riff(fmt(1, 1, 4000, 16), chunk(b"data", b"\x00" * 4)), "rate"),
        bad("empty", riff(fmt(1, 1, 44100, 16), chunk(b"data", b"")), "empty"),
        bad("partial-frame-only", riff(fmt(1, 2, 44100, 16), chunk(b"data", b"\x00\x00")), "empty"),
        # 30 秒多一帧
        bad("too-long", riff(fmt(1, 1, 8000, 16), chunk(b"data", b"", size=480002)), "too-long", pad=480002),
    ]
    return out


# mod:<相对路径>.wav 的相对路径规则（skillspec.mod_wav_of 与加载器 SoundRoute.WavPathOk）：rel -> 能不能用
PATHS = [
    ("sounds/a.wav", True), ("a.wav", True), ("sounds/sub-dir/x_1.wav", True), ("./a.wav", True),
    ("../a.wav", False), ("sounds/../../a.wav", False), ("/abs/a.wav", False), ("sounds/a.ogg", False), ("sounds/a.WAV", False),
    ("sounds\\a.wav", False), ("声音/a.wav", False), ("sounds/a b.wav", False), (".wav", False), ("", False),
]


def text():
    return json.dumps({"_doc": "由 make_wav_vectors.py 生成，勿手改", "vectors": vectors(),
                       "paths": [{"rel": r, "ok": ok_} for r, ok_ in PATHS]}, ensure_ascii=False, indent=1) + "\n"


def bytes_of(v):
    """样本的完整文件字节（两层测试同一个规则：b64 解码后补 pad 个 0）。"""
    return base64.b64decode(v["b64"]) + b"\x00" * v["pad"]


if __name__ == "__main__":
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text())
    print("已写 %s（%d 个样本）" % (OUT, len(vectors())))
