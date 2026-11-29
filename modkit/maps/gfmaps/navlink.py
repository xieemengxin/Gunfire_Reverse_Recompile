"""按 Detour `dtNavMesh::addTile` 的顺序给一组 MeshTile 建立多边形间的 dtLink（瓦片内邻接 + 瓦片间邻接）。

真实文件里存的就是"所有瓦片依次 addTile 之后"的状态，所以这里逐瓦片模拟 addTile：
    connectIntLinks(tile)                         瓦片内部：每个多边形的边从最后一条往前扫，新链接插到链表头
    对 side = 0..7：对每个邻接位置上的瓦片 n（该位置的各层，后加入的在链首）
        connectExtLinks(tile, n, side)            本瓦片的 neis == 0x8000|side 的边，去 n 里找相对一侧的边
        connectExtLinks(n, tile, opposite(side))  对方瓦片同理
链接槽按分配顺序从 0 开始占用，没占用的槽 ref=0、next=下一槽、最后一个 next=0xFFFFFFFF（空闲链）。
maxLinkCount = 边数 + 2 * 入口边数（dtCreateNavMeshData 的算式）。
这套模拟对 1210303（132 瓦片、多层）的真实数据逐项相同（见 tests/test_navbuild.py），不含 offmesh 连接。
"""
import struct

DT_EXT_LINK = 0x8000
DT_NULL_LINK = 0xFFFFFFFF
# side: 0=+x 1=+x+z 2=+z 3=-x+z 4=-x 5=-x-z 6=-z 7=+x-z
_OFFSETS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def opposite(side):
    return (side + 4) & 7


def poly_ref(tile_index, poly_index):
    # DT_POLYREF64：salt(16) | tile(28) | poly(20)，salt 恒为 1
    return (1 << 48) | (tile_index << 20) | poly_index


def max_link_count(tile):
    edges = sum(p[4] for p in tile.polys)
    portals = 0
    for p in tile.polys:
        for j in range(p[4]):
            n = p[2][j]
            if n & DT_EXT_LINK and (n & 0xFF) != 0xF:
                portals += 1
    return edges + 2 * portals


def _slab_coord(v, side):
    return v[0] if side in (0, 4) else v[2]


def _slab_ends(va, vb, side):
    if side in (0, 4):
        lo, hi = (va, vb) if va[2] < vb[2] else (vb, va)
        return (lo[2], lo[1]), (hi[2], hi[1])
    lo, hi = (va, vb) if va[0] < vb[0] else (vb, va)
    return (lo[0], lo[1]), (hi[0], hi[1])


def _overlap_slabs(amin, amax, bmin, bmax, px, py):
    minx = max(amin[0], bmin[0]) + px
    maxx = min(amax[0], bmax[0]) - px
    if minx > maxx:
        return False
    ad = (amax[1] - amin[1]) / (amax[0] - amin[0])
    ak = amin[1] - ad * amin[0]
    bd = (bmax[1] - bmin[1]) / (bmax[0] - bmin[0])
    bk = bmin[1] - bd * bmin[0]
    dmin = (bk + bd * minx) - (ak + ad * minx)
    dmax = (bk + bd * maxx) - (ak + ad * maxx)
    if dmin * dmax < 0:
        return True
    thr = (py * 2) ** 2
    return dmin * dmin <= thr or dmax * dmax <= thr


class _T:
    """链接构建时的瓦片包装：持有可变的 links / firstLink。"""

    def __init__(self, tile, index):
        self.tile = tile
        self.index = index
        self.first = [DT_NULL_LINK] * len(tile.polys)
        self.max = max_link_count(tile)
        self.links = [[0, i + 1 if i < self.max - 1 else DT_NULL_LINK, 0, 0, 0, 0] for i in range(self.max)]
        self.free = 0 if self.max else DT_NULL_LINK

    def alloc(self):
        i = self.free
        if i == DT_NULL_LINK:
            return DT_NULL_LINK
        self.free = self.links[i][1]
        return i


def _connect_int(t):
    tile = t.tile
    base = poly_ref(t.index, 0)
    for i, p in enumerate(tile.polys):
        for j in range(p[4] - 1, -1, -1):
            n = p[2][j]
            if n == 0 or n & DT_EXT_LINK:
                continue
            idx = t.alloc()
            if idx == DT_NULL_LINK:
                continue
            t.links[idx] = [base | (n - 1), t.first[i], j, 0xFF, 0, 0]
            t.first[i] = idx


def _find_connecting(va, vb, tgt, side):
    tile = tgt.tile
    amin, amax = _slab_ends(va, vb, side)
    apos = _slab_coord(va, side)
    m = DT_EXT_LINK | side
    out = []
    base = poly_ref(tgt.index, 0)
    for i, p in enumerate(tile.polys):
        nv = p[4]
        for j in range(nv):
            if p[2][j] != m:
                continue
            vc = tile.verts[p[1][j]]
            vd = tile.verts[p[1][(j + 1) % nv]]
            if abs(apos - _slab_coord(vc, side)) > 0.01:
                continue
            bmin, bmax = _slab_ends(vc, vd, side)
            if not _overlap_slabs(amin, amax, bmin, bmax, 0.01, tile.walkableClimb):
                continue
            if len(out) < 4:
                out.append((base | i, max(amin[0], bmin[0]), min(amax[0], bmax[0])))
            break
    return out


def _connect_ext(t, tgt, side):
    tile = t.tile
    for i, p in enumerate(tile.polys):
        nv = p[4]
        for j in range(nv):
            n = p[2][j]
            if not n & DT_EXT_LINK:
                continue
            d = n & 0xFF
            if d != side:
                continue
            va = tile.verts[p[1][j]]
            vb = tile.verts[p[1][(j + 1) % nv]]
            for ref, lo, hi in _find_connecting(va, vb, tgt, opposite(d)):
                idx = t.alloc()
                if idx == DT_NULL_LINK:
                    continue
                bmin = bmax = 0
                if d in (0, 4):
                    c = 2
                elif d in (2, 6):
                    c = 0
                else:
                    c = None
                if c is not None:
                    den = f32(vb[c] - va[c])
                    tmin = f32(f32(lo - va[c]) / den)
                    tmax = f32(f32(hi - va[c]) / den)
                    if tmin > tmax:
                        tmin, tmax = tmax, tmin
                    bmin = int(min(max(tmin, 0.0), 1.0) * 255.0)
                    bmax = int(min(max(tmax, 0.0), 1.0) * 255.0)
                t.links[idx] = [ref, t.first[i], j, d, bmin, bmax]
                t.first[i] = idx


def link_tiles(tiles):
    """tiles：MeshTile 列表（按文件顺序，也就是 addTile 的顺序）。就地改写每个瓦片的 polys[*][0]（firstLink）与 links，
    并把 tileref 设成 (1<<48)|(下标<<20)。返回 tiles。"""
    for tile in tiles:
        if tile.offMeshCons or any((p[5] >> 6) == 1 for p in tile.polys):
            raise ValueError('link_tiles 不支持 offmesh 连接')
    wrapped = []
    lookup = {}          # (x, y) -> [_T]，后加入的在前（Detour 的哈希链头插）
    for idx, tile in enumerate(tiles):
        t = _T(tile, idx)
        wrapped.append(t)
        _connect_int(t)
        # 同位置其他层：入口边只会指向相对一侧，不会连上，这里与 Detour 一样走一遍（side=-1 的情形无链接产生）
        lookup.setdefault((tile.x, tile.y), []).insert(0, t)
        for side in range(8):
            dx, dy = _OFFSETS[side]
            for n in lookup.get((tile.x + dx, tile.y + dy), ()):
                _connect_ext(t, n, side)
                _connect_ext(n, t, opposite(side))
    for t in wrapped:
        tile = t.tile
        tile.tileref = poly_ref(t.index, 0)
        tile.polys = [(t.first[i],) + tuple(p[1:]) for i, p in enumerate(tile.polys)]
        tile.links = [tuple(l) for l in t.links]
    return tiles
