"""最小 protobuf 线格式编解码（保序、可逐字节还原），不依赖 google.protobuf。

decode(buf) -> list[(field_no, wire_type, value)]
  wire 0: value 为 int（原样无符号 varint，最长 10 字节）
  wire 1/5: value 为 bytes（8/4 字节，原样）
  wire 2: value 为 bytes
encode(fields) 重新编码；varint 一律最短编码——游戏数据实测全是最短编码，
解析器的读写回环测试会验证这一点。
"""
import struct


def read_varint(b, i):
    r = 0
    s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        if not c & 0x80:
            return r, i
        s += 7


def put_varint(v):
    v &= (1 << 64) - 1
    out = bytearray()
    while True:
        c = v & 0x7F
        v >>= 7
        if v:
            out.append(c | 0x80)
        else:
            out.append(c)
            return bytes(out)


def decode(b):
    i, n, out = 0, len(b), []
    while i < n:
        key, i = read_varint(b, i)
        no, wt = key >> 3, key & 7
        if wt == 0:
            v, i = read_varint(b, i)
        elif wt == 1:
            v = bytes(b[i:i + 8]); i += 8
        elif wt == 5:
            v = bytes(b[i:i + 4]); i += 4
        elif wt == 2:
            ln, i = read_varint(b, i)
            v = bytes(b[i:i + ln]); i += ln
        else:
            raise ValueError('wire type %d at %d' % (wt, i))
        if i > n:
            raise ValueError('truncated')
        out.append((no, wt, v))
    return out


def encode(fields):
    out = bytearray()
    for no, wt, v in fields:
        out += put_varint((no << 3) | wt)
        if wt == 0:
            out += put_varint(v)
        elif wt == 2:
            out += put_varint(len(v)); out += v
        else:
            out += v
    return bytes(out)


def get(fields, no, default=None):
    for n, _, v in fields:
        if n == no:
            return v
    return default


def getall(fields, no):
    return [v for n, _, v in fields if n == no]


def f32(raw):
    return struct.unpack('<f', raw)[0]


def pf32(x):
    return struct.pack('<f', x)


def s32(v):
    """varint 里存的 int32（负数是 10 字节符号扩展）还原成有符号。"""
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def u_from_s32(x):
    return x & 0xFFFFFFFFFFFFFFFF if x < 0 else x
