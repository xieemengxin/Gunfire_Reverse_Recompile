"""`.map3dnavmesh` 读写。

文件布局（全部小端，确认）：
    u32 hdr_len | NavSceneHeader(protobuf, hdr_len 字节) | u32 data_len | NavSceneData(protobuf)
NavSceneData：
    1 tilecachetile  dtTileCacheTileData{tileref:u32, data}   —— DetourTileCache 的压缩层（运行时动态障碍重建用）
    2 navmeshtile    dtNavMeshTileData{tileref:u64, data}     —— 标准 Detour 瓦片（DT_POLYREF64，dtLink 16 字节）
    3 offmeshcon     dtOffMeshConnectData                     —— 跳点（另有一份写进了对应瓦片里）
    4 areaindex      dtAreaTilesIndex{area, tidx[]}           —— 每种 area 涉及的瓦片下标
proto 定义见 ../proto/NavScene.proto（自 m1logic4.dll 内嵌描述符还原）。

瓦片（navmeshtile.data）= Detour 7 的 dtMeshHeader(100B)，后接各段（每段 4 字节对齐）：
    verts f32x3 | polys dtPoly(32B) | links dtLink(16B) | detailMeshes(12B) | detailVerts f32x3 |
    detailTris u8x4 | bvTree(16B) | offMeshCons(40B，标准 Detour 是 36B，这里在 rad 后多一个 float offset)

读→写逐字节相同：所有 protobuf 字段按原顺序保留，瓦片各段原样结构化后重新排布，
尾部若有多余字节则原样保留在 tile.tail。
"""
import struct
from . import pb

DT_NAVMESH_MAGIC = 0x444E4156   # 'VAND'
DT_NAVMESH_VERSION = 7
DT_TILECACHE_MAGIC = 0x44544C52  # 'DTLR'（Detour 的 DT_TILECACHE_MAGIC = 'D'<<24|'T'<<16|'L'<<8|'R'，样本实测；游戏验证：写成 0x444C5452 导航网格加载失败）
DT_TILECACHE_VERSION = 1
DT_POLYTYPE_GROUND, DT_POLYTYPE_OFFMESH = 0, 1
DT_NULL_LINK = 0xFFFFFFFF

_HDR = struct.Struct('<15i3f3f3ff')   # 15 ints, walkable h/r/c, bmin, bmax, bvQuantFactor


def _a4(n):
    return (n + 3) & ~3


class MeshTile:
    """一个 Detour 导航瓦片。字段名同 Detour 的 dtMeshHeader / dtPoly 等。"""

    def __init__(self):
        self.tileref = 0
        self.x = self.y = self.layer = 0
        self.userId = 0
        self.walkableHeight = self.walkableRadius = self.walkableClimb = 0.0
        self.bmin = (0.0, 0.0, 0.0)
        self.bmax = (0.0, 0.0, 0.0)
        self.bvQuantFactor = 0.0
        self.offMeshBase = 0
        self.verts = []        # [(x,y,z)]
        self.polys = []        # [(firstLink, verts6, neis6, flags, vertCount, areaAndType)]
        self.links = []        # [(ref, next, edge, side, bmin, bmax)]
        self.detailMeshes = []  # [(vertBase, triBase, vertCount, triCount)]
        self.detailVerts = []
        self.detailTris = []   # [(a,b,c,flags)]
        self.bvTree = []       # [(bmin3, bmax3, i)]
        self.offMeshCons = []  # [(pos6, rad, offset, poly, flags, side, userId)]  40 字节：比标准 Detour(36) 多一个 offset(f32)
        self.tail = b''
        self.version = DT_NAVMESH_VERSION
        self.magic = DT_NAVMESH_MAGIC

    @property
    def maxLinkCount(self):
        return len(self.links)

    @staticmethod
    def poly_area(p):
        return p[5] & 0x3F

    @staticmethod
    def poly_type(p):
        return p[5] >> 6

    @classmethod
    def parse(cls, data, tileref=0):
        t = cls()
        t.tileref = tileref
        h = _HDR.unpack_from(data, 0)
        (t.magic, t.version, t.x, t.y, t.layer, t.userId, pc, vc, mlc, dmc, dvc, dtc, bvn, omc,
         t.offMeshBase) = h[:15]
        t.walkableHeight, t.walkableRadius, t.walkableClimb = h[15:18]
        t.bmin, t.bmax, t.bvQuantFactor = h[18:21], h[21:24], h[24]
        o = _a4(_HDR.size)

        def seg(fmt, n, size):
            nonlocal o
            r = list(struct.iter_unpack(fmt, data[o:o + n * size])) if n else []
            o += _a4(n * size)
            return r
        t.verts = seg('<3f', vc, 12)
        raw = seg('<I6H6HHBB', pc, 32)
        t.polys = [(r[0], r[1:7], r[7:13], r[13], r[14], r[15]) for r in raw]
        t.links = seg('<QIBBBB', mlc, 16)
        t.detailMeshes = seg('<IIBBxx', dmc, 12)
        t.detailVerts = seg('<3f', dvc, 12)
        t.detailTris = seg('<4B', dtc, 4)
        raw = seg('<3H3Hi', bvn, 16)
        t.bvTree = [(r[0:3], r[3:6], r[6]) for r in raw]
        raw = seg('<6fffHBBI', omc, 40)
        t.offMeshCons = [(r[0:6], r[6], r[7], r[8], r[9], r[10], r[11]) for r in raw]
        t.tail = bytes(data[o:])
        return t

    def to_bytes(self):
        out = bytearray()
        h = _HDR.pack(self.magic, self.version, self.x, self.y, self.layer, self.userId,
                      len(self.polys), len(self.verts), len(self.links), len(self.detailMeshes),
                      len(self.detailVerts), len(self.detailTris), len(self.bvTree),
                      len(self.offMeshCons), self.offMeshBase,
                      self.walkableHeight, self.walkableRadius, self.walkableClimb,
                      *self.bmin, *self.bmax, self.bvQuantFactor)
        out += h
        out += b'\0' * (_a4(len(h)) - len(h))

        def put(fmt, rows):
            n0 = len(out)
            for r in rows:
                out.extend(struct.pack(fmt, *r))
            out.extend(b'\0' * (_a4(len(out) - n0) - (len(out) - n0)))
        put('<3f', self.verts)
        put('<I6H6HHBB', [(p[0], *p[1], *p[2], p[3], p[4], p[5]) for p in self.polys])
        put('<QIBBBB', self.links)
        put('<IIBBxx', self.detailMeshes)
        put('<3f', self.detailVerts)
        put('<4B', self.detailTris)
        put('<3H3Hi', [(*b[0], *b[1], b[2]) for b in self.bvTree])
        put('<6fffHBBI', [(*c[0], *c[1:]) for c in self.offMeshCons])
        out += self.tail
        return bytes(out)


class CacheTile:
    """DetourTileCache 的一个压缩层（dtTileCacheLayerHeader 56B + 压缩的 heights/areas/cons）。"""
    _H = struct.Struct('<5i3f3f2H6B2x')

    def __init__(self, tileref, data):
        self.tileref = tileref
        self.data = data

    @property
    def header(self):
        h = self._H.unpack_from(self.data, 0)
        keys = ('magic version tx ty tlayer bminx bminy bminz bmaxx bmaxy bmaxz hmin hmax '
                'width height minx maxx miny maxy').split()
        return dict(zip(keys, h))


class NavMesh:
    def __init__(self):
        self.header = []          # NavSceneHeader 的 (no, wt, val) 列表
        self.cache_tiles = []     # [CacheTile]
        self.tiles = []           # [MeshTile]
        self.offmesh = []         # [(spos, epos, rad, flags, dir, area, offset)] 原样字段列表
        self.area_index = []      # [(area, [tidx])]
        self._offmesh_raw = []
        self._area_raw = []

    # --- 头部便捷访问 ---
    def _sub(self, no):
        return pb.decode(pb.get(self.header, no))

    @property
    def params(self):
        """dtNavMeshParams: orig, tilewidth, tileheight, maxtiles, maxpolys"""
        f = self._sub(4)
        v = pb.decode(pb.get(f, 1))
        orig = tuple(pb.f32(pb.get(v, i)) for i in (1, 2, 3))
        return dict(orig=orig, tilewidth=pb.f32(pb.get(f, 2)), tileheight=pb.f32(pb.get(f, 3)),
                    maxtiles=pb.get(f, 4), maxpolys=pb.get(f, 5))

    @property
    def cache_params(self):
        f = self._sub(5)
        v = pb.decode(pb.get(f, 1))
        d = dict(orig=tuple(pb.f32(pb.get(v, i)) for i in (1, 2, 3)))
        names = {2: 'cs', 3: 'ch', 6: 'walkableheight', 7: 'walkableradius', 8: 'walkableclimb',
                 11: 'maxsimplificationerror', 13: 'volumeradius'}
        for no, wt, val in f:
            if no in names:
                d[names[no]] = pb.f32(val)
            elif no in (4, 5, 9, 10, 12):
                d[{4: 'width', 5: 'height', 9: 'maxobstacles', 10: 'maxtiles', 12: 'volumetype'}[no]] = val
        return d

    # --- 读写 ---
    @classmethod
    def from_bytes(cls, b):
        nm = cls()
        hl = struct.unpack_from('<I', b, 0)[0]
        nm.header = pb.decode(b[4:4 + hl])
        dl = struct.unpack_from('<I', b, 4 + hl)[0]
        body = b[8 + hl:8 + hl + dl]
        if len(body) != dl or 8 + hl + dl != len(b):
            raise ValueError('data_len 与文件长度不符')
        for no, wt, v in pb.decode(body):
            if no == 1:
                f = pb.decode(v)
                nm.cache_tiles.append(CacheTile(pb.get(f, 1), pb.get(f, 2)))
            elif no == 2:
                f = pb.decode(v)
                nm.tiles.append(MeshTile.parse(pb.get(f, 2), pb.get(f, 1)))
            elif no == 3:
                nm._offmesh_raw.append(pb.decode(v))
            elif no == 4:
                nm._area_raw.append(pb.decode(v))
            else:
                raise ValueError('未知 NavSceneData 字段 %d' % no)
        return nm

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.from_bytes(f.read())

    def to_bytes(self):
        hdr = pb.encode(self.header)
        body = bytearray()
        for ct in self.cache_tiles:
            body += pb.encode([(1, 2, pb.encode([(1, 0, ct.tileref), (2, 2, ct.data)]))])
        for t in self.tiles:
            body += pb.encode([(2, 2, pb.encode([(1, 0, t.tileref), (2, 2, t.to_bytes())]))])
        for f in self._offmesh_raw:
            body += pb.encode([(3, 2, pb.encode(f))])
        for f in self._area_raw:
            body += pb.encode([(4, 2, pb.encode(f))])
        return struct.pack('<I', len(hdr)) + hdr + struct.pack('<I', len(body)) + bytes(body)

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.to_bytes())

    # --- 解码后的便捷视图 ---
    @property
    def offmesh_cons(self):
        out = []
        for f in self._offmesh_raw:
            def v3(no):
                s = pb.decode(pb.get(f, no))
                return tuple(pb.f32(pb.get(s, i, b'\0\0\0\0')) for i in (1, 2, 3))
            out.append(dict(spos=v3(1), epos=v3(2), rad=pb.f32(pb.get(f, 3)), flags=pb.get(f, 4),
                            dir=pb.get(f, 5), area=pb.get(f, 6), offset=pb.f32(pb.get(f, 7))))
        return out

    @property
    def areas(self):
        return [(pb.get(f, 1), pb.getall(f, 2)) for f in self._area_raw]

    # --- 导出 ---
    def to_obj(self, path, detail=False):
        """导出 OBJ：多边形扇形三角化（或 detail 三角网）。Detour 坐标 y 向上，原样输出。"""
        lines, base = [], 1
        for ti, t in enumerate(self.tiles):
            lines.append('o tile_%d_%d_%d' % (t.x, t.y, t.layer))
            if detail:
                for pi, p in enumerate(t.polys):
                    if (p[5] >> 6) == DT_POLYTYPE_OFFMESH:
                        continue
                    dm = t.detailMeshes[pi]
                    pv = [t.verts[i] for i in p[1][:p[4]]]
                    vs = pv + t.detailVerts[dm[0]:dm[0] + dm[2]]
                    for v in vs:
                        lines.append('v %.5f %.5f %.5f' % v)
                    for tri in t.detailTris[dm[1]:dm[1] + dm[3]]:
                        lines.append('f %d %d %d' % tuple(base + k for k in tri[:3]))
                    base += len(vs)
            else:
                for v in t.verts:
                    lines.append('v %.5f %.5f %.5f' % v)
                for p in t.polys:
                    if (p[5] >> 6) == DT_POLYTYPE_OFFMESH:
                        continue
                    for k in range(1, p[4] - 1):
                        lines.append('f %d %d %d' % (base + p[1][0], base + p[1][k], base + p[1][k + 1]))
                base += len(t.verts)
        with open(path, 'w') as f:
            f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    import sys
    nm = NavMesh.load(sys.argv[1])
    print(nm.params, nm.cache_params)
    print(len(nm.cache_tiles), len(nm.tiles), len(nm.offmesh_cons), nm.areas and [(a, len(t)) for a, t in nm.areas])
    assert nm.to_bytes() == open(sys.argv[1], 'rb').read()
    print('roundtrip OK')
    if len(sys.argv) > 2:
        nm.to_obj(sys.argv[2])
