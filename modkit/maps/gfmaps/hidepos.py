"""`.hidepos`（怪物掩体点/攻击点 + 可见性栅格）读写。

文件布局（小端，确认）：
    u32 ver_len(=2) | MapVersion(protobuf, proto_version=101) | { u32 body_len | HidePosData(protobuf) } × 1..N 条记录
proto 见 ../proto/HidePos.proto（自 m1logic4.dll 内嵌描述符还原）。
HidePosData：id(=地图号) bounds(世界包围盒, y 方向很大) row_interval=column_interval=2.0(米)
  row/column 栅格尺寸：row 沿 x、column 沿 z（1110306 实测 44×26 与 bounds 87m×52m/2m 吻合）
  hide_pos[] 与 att_pos[] 等长成对（掩体点 k 对应攻击点 k，二者相距约 2~4 米）
  byteSize = ceil(N/8)，N = 掩体点数；grid_info = row*column 个 byteSize 字节小端位集，
  下标 = row*column_count + col；位 k 置位含义 [推断]：站在该格的目标"看不见/未暴露于"掩体点 k
  （掩体点自身所在格该位为 0；不可行走格全 1）。
没有掩体点的图（1210303）：byteSize=0、grid_info 为空。
读→写逐字节相同（字段保序）。
"""
import struct
from . import pb


class HidePos:
    def __init__(self):
        self.version = []
        self.records = []   # 文件可含多条记录（每条 u32 长度 + HidePosData），多数图只有 1 条
        self.tail = b''
        self.fields = []    # 第一条记录（便捷访问）

    @classmethod
    def from_bytes(cls, b):
        h = cls()
        vl = struct.unpack_from('<I', b, 0)[0]
        h.version = pb.decode(b[4:4 + vl])
        o = 4 + vl
        h.records = []
        h.tail = b''
        while o < len(b):
            bl = struct.unpack_from('<I', b, o)[0]
            if o + 4 + bl > len(b):
                h.tail = bytes(b[o:])   # 150 张图里有 2 张（1110401/1120233）首条记录之后还有未识别的数据，原样保留
                break
            try:
                h.records.append(pb.decode(b[o + 4:o + 4 + bl]))
            except ValueError:
                h.tail = bytes(b[o:]); break
            o += 4 + bl
        h.fields = h.records[0] if h.records else []
        return h

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.from_bytes(f.read())

    def to_bytes(self):
        v = pb.encode(self.version)
        out = struct.pack('<I', len(v)) + v
        for r in self.records:
            body = pb.encode(r)
            out += struct.pack('<I', len(body)) + body
        return out + self.tail

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.to_bytes())

    @staticmethod
    def _v3(raw):
        f = pb.decode(raw)
        return tuple(pb.f32(pb.get(f, i, b'\0\0\0\0')) for i in (1, 2, 3))

    @property
    def map_id(self): return pb.get(self.fields, 1)
    @property
    def bounds(self):
        b = pb.decode(pb.get(self.fields, 2))
        return self._v3(pb.get(b, 1)), self._v3(pb.get(b, 2))
    @property
    def row_interval(self): return pb.f32(pb.get(self.fields, 3))
    @property
    def column_interval(self): return pb.f32(pb.get(self.fields, 4))
    @property
    def rows(self): return pb.get(self.fields, 5)
    @property
    def columns(self): return pb.get(self.fields, 6)
    @property
    def byte_size(self): return pb.get(self.fields, 7)
    @property
    def hide_pos(self): return [self._v3(v) for n, _, v in self.fields if n == 8]
    @property
    def att_pos(self): return [self._v3(v) for n, _, v in self.fields if n == 9]
    @property
    def grid(self): return pb.get(self.fields, 10, b'')

    def cell(self, row, col):
        bs = self.byte_size
        o = (row * self.columns + col) * bs
        return int.from_bytes(self.grid[o:o + bs], 'little')
