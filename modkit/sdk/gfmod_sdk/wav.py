"""mod 自带声音的 WAV 文件：构建期核对（纯函数，只读文件头）。

规则只有一份：格式 / 声道 / 采样率 / 时长的界限在 skillspec 的 WAV_*（经 spec_export 进加载器 Spec.Sound）；加载器 WavDecode 用同一套规则解码，
两层用同一组样本（tests/data/wav_vectors.json，由 tests/data/make_wav_vectors.py 生成）核对结果一致：每个样本是"能用（声道 / 采样率 / 帧数）"或同一个错误代号。
单个 mod 的总量上限（WAV_MOD_MAX_MB）只在构建期查（要看全部文件）。
"""
import struct

from . import skillspec as S

FORMAT_PCM = 1
FORMAT_FLOAT = 3
FORMAT_EXTENSIBLE = 0xFFFE

# 错误代号 -> 说明（加载器 WavDecode 返回同样的代号，日志 GFDIAG sound mod … result=clip-error reason=<代号>）
ERRORS = {
    "not-riff": "不是 RIFF 文件（开头不是 RIFF）",
    "not-wave": "RIFF 的类型不是 WAVE",
    "no-fmt": "没有 fmt 块",
    "no-data": "没有 data 块",
    "truncated": "块的长度超出文件（文件被截断？）",
    "format": "编码不支持（只收整数 PCM %s 位、IEEE 浮点 %s 位，含 WAVE_FORMAT_EXTENSIBLE 的这两种）"
              % (" / ".join(str(b) for b in S.WAV_PCM_BITS), " / ".join(str(b) for b in S.WAV_FLOAT_BITS)),
    "channels": "声道数不支持（只收 %s 声道）" % " / ".join(str(c) for c in S.WAV_CHANNELS),
    "rate": "采样率不在 %d–%d Hz 内" % (S.WAV_RATE_MIN, S.WAV_RATE_MAX),
    "empty": "没有采样（data 块是空的）",
    "too-long": "时长超过 %g 秒（工具链的上限：运行时解成 float32 常驻内存）" % S.WAV_MAX_SECONDS,
}


class WavError(ValueError):
    def __init__(self, code, detail=""):
        self.code = code
        ValueError.__init__(self, "%s%s" % (ERRORS[code], ("：" + detail) if detail else ""))


def parse(data):
    """WAV 字节 -> {"channels", "rate", "bits", "float", "frames", "seconds", "decoded_bytes"}；不能用时抛 WavError（代号见 ERRORS）。
    块按 RIFF 规则逐个走（奇数长度的块后面有一个填充字节）；fmt / data 的先后不限，其余块跳过。"""
    if len(data) < 12 or data[0:4] != b"RIFF":
        raise WavError("not-riff")
    if data[8:12] != b"WAVE":
        raise WavError("not-wave")
    fmt = None
    body = None
    pos = 12
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        start = pos + 8
        if start + size > len(data):
            raise WavError("truncated", "块 %r 声明 %d 字节，文件只剩 %d" % (cid.decode("latin-1"), size, len(data) - start))
        if cid == b"fmt " and fmt is None:
            fmt = data[start:start + size]
        elif cid == b"data" and body is None:
            body = (start, size)
        pos = start + size + (size & 1)
    if fmt is None:
        raise WavError("no-fmt")
    if body is None:
        raise WavError("no-data")
    if len(fmt) < 16:
        raise WavError("format", "fmt 块只有 %d 字节" % len(fmt))
    tag, channels, rate, _, block_align, bits = struct.unpack_from("<HHIIHH", fmt, 0)
    if tag == FORMAT_EXTENSIBLE:
        if len(fmt) < 26:      # cbSize(2) + validBits(2) + channelMask(4) + 子格式 GUID 的前两字节
            raise WavError("format", "WAVE_FORMAT_EXTENSIBLE 的 fmt 块只有 %d 字节" % len(fmt))
        tag = struct.unpack_from("<H", fmt, 24)[0]
    if tag == FORMAT_PCM:
        is_float = False
        ok_bits = S.WAV_PCM_BITS
    elif tag == FORMAT_FLOAT:
        is_float = True
        ok_bits = S.WAV_FLOAT_BITS
    else:
        raise WavError("format", "编码 0x%04X" % tag)
    if bits not in ok_bits:
        raise WavError("format", "%s %d 位" % ("浮点" if is_float else "整数 PCM", bits))
    if channels not in S.WAV_CHANNELS:
        raise WavError("channels", "%d 声道" % channels)
    if block_align != channels * bits // 8:
        raise WavError("format", "块对齐 %d 与 %d 声道 × %d 位不符" % (block_align, channels, bits))
    if not S.WAV_RATE_MIN <= rate <= S.WAV_RATE_MAX:
        raise WavError("rate", "%d Hz" % rate)
    frames = body[1] // block_align
    if frames == 0:
        raise WavError("empty")
    seconds = frames / float(rate)
    if seconds > S.WAV_MAX_SECONDS:
        raise WavError("too-long", "%.2f 秒" % seconds)
    return {"channels": channels, "rate": rate, "bits": bits, "float": is_float, "frames": frames,
            "seconds": seconds, "decoded_bytes": frames * channels * 4}


def mod_limit_bytes():
    return S.WAV_MOD_MAX_MB * 1024 * 1024
