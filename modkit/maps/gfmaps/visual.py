"""渲染网格（.gfvm）：地图里"只画不碰"的视觉模型，由 Unity 工具 GFModMapGen 读入生成 MeshFilter + MeshRenderer（见 docs/map_format.md 的 `visuals`）。

二进制（小端）：
    'GFVM' | u32 版本=1 | u32 顶点数 n | u32 子网格数 s
    pos  float32[n*3]   Unity 局部坐标（不再做 OBJ 那样的 X 取反），
    nrm  float32[n*3]
    uv   float32[n*2]   Unity 约定（原点在左下）
    s 个子网格：u16 名字长度 | 名字（utf-8，材质名，对应 map.json `materials`） | u32 索引数 | u32 索引[索引数]
三角形绕序按 Unity：顺时针为正面（cross(b-a, c-a) 与法线反向时 Unity 才认为是正面——即 Unity 的"左手系 + 顺时针"，写入前由调用方保证）。
"""
import struct

import numpy as np

MAGIC = b'GFVM'


def write(path, pos, nrm, uv, subs):
    """subs: [(材质名, int 数组 (k,3))]"""
    pos = np.ascontiguousarray(pos, dtype='<f4')
    nrm = np.ascontiguousarray(nrm, dtype='<f4')
    uv = np.ascontiguousarray(uv, dtype='<f4')
    n = len(pos)
    if not (pos.shape == (n, 3) and nrm.shape == (n, 3) and uv.shape == (n, 2)):
        raise ValueError('bad array shapes')
    with open(path, 'wb') as f:
        f.write(MAGIC + struct.pack('<III', 1, n, len(subs)))
        f.write(pos.tobytes()); f.write(nrm.tobytes()); f.write(uv.tobytes())
        for name, idx in subs:
            idx = np.ascontiguousarray(idx, dtype='<u4').reshape(-1)
            if len(idx) and int(idx.max()) >= n:
                raise ValueError('index out of range in submesh %r' % name)
            nb = name.encode('utf-8')
            f.write(struct.pack('<H', len(nb)) + nb + struct.pack('<I', len(idx)) + idx.tobytes())


def read(path):
    with open(path, 'rb') as f:
        b = f.read()
    if b[:4] != MAGIC:
        raise ValueError('not a GFVM file')
    ver, n, s = struct.unpack_from('<III', b, 4)
    if ver != 1:
        raise ValueError('unsupported GFVM version %d' % ver)
    o = 16
    pos = np.frombuffer(b, '<f4', n * 3, o).reshape(n, 3); o += n * 12
    nrm = np.frombuffer(b, '<f4', n * 3, o).reshape(n, 3); o += n * 12
    uv = np.frombuffer(b, '<f4', n * 2, o).reshape(n, 2); o += n * 8
    subs = []
    for _ in range(s):
        (ln,) = struct.unpack_from('<H', b, o); o += 2
        name = b[o:o + ln].decode('utf-8'); o += ln
        (k,) = struct.unpack_from('<I', b, o); o += 4
        idx = np.frombuffer(b, '<u4', k, o).reshape(-1, 3); o += k * 4
        subs.append((name, idx))
    if o != len(b):
        raise ValueError('trailing bytes in GFVM file')
    return pos, nrm, uv, subs
