"""`.flynav`（飞行寻路体素）读写。魔数 'VSPJ'。小端。

布局（实测两张图；字段含义里标 [推断] 的没有被代码证实）：
    +0   4  'VSPJ'
    +4   4  version = 1
    +8  24  origin   3×f64 （体素网格最小角，世界坐标；x 与 navmesh 原点同量级）
    +32 12  dims     3×u32 (nx, ny, nz)
    +44  8  voxel    f64   体素边长（0.8，由 float 0.8 提升而来）
    +52  n  grid     nx*ny*nz 个 u8，下标 = (z*ny + y)*nx + x（x 最快）[推断：按 3D 连续性选出，两图一致]
                     取值只有 0 / 100('d') / 120('x')   [含义推断：0=不可飞，100/120 两类可飞空间]
    之后尾部（所有字段都已按实测拆分）：
       f32 a=0.6, f32 b=1.6      [推断：飞行单位半径/高度]
       u32 c=1
       f32 y0, f32 y1            实测 y0=origin.y, y1=y0+10             [推断：可飞行高度范围]
       u8  d=1
       u32 npts, npts × (f32 x,y,z)   区域边界多边形/外框顶点（1110306 为矩形四角，位于体素网格的 x/z 边缘）
       8 字节 extra（两图里是 2×f32 [0.5?]，原样保留）
读→写逐字节相同。
"""
import struct

HEAD = struct.Struct('<4sI3d3Id')


class FlyNav:
    def __init__(self):
        self.version = 1
        self.origin = (0.0, 0.0, 0.0)
        self.dims = (0, 0, 0)
        self.voxel = 0.8
        self.grid = b''
        self.a = 0.6
        self.b = 1.6
        self.c = 1
        self.y0 = 0.0
        self.y1 = 0.0
        self.d = 1
        self.points = []
        self.extra = b''
        self.raw = None   # 退化文件（如 9100102.flynav，仅 64 字节、维度异常）无法按体素解析时原样保存

    @classmethod
    def from_bytes(cls, b):
        f = cls()
        magic, f.version, ox, oy, oz, nx, ny, nz, f.voxel = HEAD.unpack_from(b, 0)
        if magic != b'VSPJ':
            raise ValueError('不是 flynav')
        f.origin = (ox, oy, oz)
        f.dims = (nx, ny, nz)
        o = HEAD.size
        n = nx * ny * nz
        if o + n + 25 > len(b):
            f.raw = bytes(b)
            return f
        f.grid = bytes(b[o:o + n]); o += n
        f.a, f.b, f.c, f.y0, f.y1, f.d, npts = struct.unpack_from('<2fI2fBI', b, o); o += 25
        f.points = list(struct.iter_unpack('<3f', b[o:o + 12 * npts])); o += 12 * npts
        f.extra = bytes(b[o:])
        return f

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as fh:
            return cls.from_bytes(fh.read())

    def to_bytes(self):
        if self.raw is not None:
            return self.raw
        out = bytearray(HEAD.pack(b'VSPJ', self.version, *self.origin, *self.dims, self.voxel))
        out += self.grid
        out += struct.pack('<2fI2fBI', self.a, self.b, self.c, self.y0, self.y1, self.d, len(self.points))
        for p in self.points:
            out += struct.pack('<3f', *p)
        out += self.extra
        return bytes(out)

    def save(self, path):
        with open(path, 'wb') as fh:
            fh.write(self.to_bytes())

    def at(self, x, y, z):
        return self.grid[(z * self.dims[1] + y) * self.dims[0] + x]

    def to_obj(self, path, values=(100, 120)):
        """每个非零体素导出一个小立方体中心点（OBJ 点云，v 行）。"""
        nx, ny, nz = self.dims
        s = self.voxel
        with open(path, 'w') as fh:
            for z in range(nz):
                for y in range(ny):
                    for x in range(nx):
                        if self.at(x, y, z) in values:
                            fh.write('v %.3f %.3f %.3f\n' % (self.origin[0] + (x + .5) * s, self.origin[1] + (y + .5) * s,
                                                          self.origin[2] + (z + .5) * s))
