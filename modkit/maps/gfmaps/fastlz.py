"""FastLZ（level 1/2）解压：DetourTileCache 的压缩层默认用它（Recast Demo 的 FastLZCompressor）。
注意：这里只是按 Recast Demo 的实现推断，游戏是否用 FastLZ 由 `decompress` 能否得到正确长度来验证。"""


def decompress(src, maxout):
    ip, n = 0, len(src)
    out = bytearray()
    level = (src[0] >> 5) + 1
    ctrl = src[ip] & 31
    ip += 1
    while True:
        if ctrl >= 32:
            ln = (ctrl >> 5) - 1
            ofs = (ctrl & 31) << 8
            if level == 1:
                if ln == 6:
                    ln += src[ip]; ip += 1
                ref = len(out) - ofs - src[ip] - 1; ip += 1
            else:
                if ln == 6:
                    while True:
                        c = src[ip]; ip += 1
                        ln += c
                        if c != 255:
                            break
                code = src[ip]; ip += 1
                ref = len(out) - ofs - code - 1
                if code == 255 and ofs == (31 << 8):
                    ofs = (src[ip] << 8) + src[ip + 1]; ip += 2
                    ref = len(out) - ofs - 8191 - 1
            ln += 3
            if ref < 0:
                raise ValueError('bad ref')
            for _ in range(ln):
                out.append(out[ref]); ref += 1
        else:
            ctrl += 1
            out += src[ip:ip + ctrl]; ip += ctrl
        if ip >= n:
            break
        ctrl = src[ip]; ip += 1
        if len(out) > maxout:
            raise ValueError('overflow')
    return bytes(out)


def compress_literal(src):
    """只用字面量块的 FastLZ level-1 流（每块最多 32 字节）。不压缩但任何标准 FastLZ 解码器都能解开。
    （注：真实文件是 FastLZ 正常压缩的；游戏是否接受这种“未压缩”流未经验证，理论上解压器不关心。）"""
    out = bytearray()
    for i in range(0, len(src), 32):
        c = src[i:i + 32]
        out.append(len(c) - 1)
        out += c
    return bytes(out)
