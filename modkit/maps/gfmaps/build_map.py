"""由一份简单的地图描述（map.json 的 boxes / walkable / areas）生成逻辑层的三个原生文件：
    <地图号>.pxsc            盒子碰撞（BLOCK / AIRWALL）
    <地图号>.map3dnavmesh    多瓦片导航（7.2m 瓦片，agent 半径 0.6 内缩，areaindex）
    <地图号>.hidepos         空掩体点
格式依据与游戏里的验证情况见 modkit/docs/map_format.md。导航的写法对照真实地图的瓦片总结了一组不变量，
tests/test_navbuild.py 在生成结果上逐条断言；链接（dtLink）由 navlink.link_tiles 按 addTile 顺序模拟，
对 1210303 的真实数据逐项相同。

只做"单层平面"：同一张地图所有可行走矩形共用一个地面高度（`y`），一个格子在平面里只有一层。
接口留的位置：walkable 条目以后可以加 `layer` / 台阶；boxes 以后可以加 mesh 类型。
"""
import math

import numpy as np

from . import pb, fastlz
from .hidepos import HidePos
from .navlink import f32, link_tiles
from .navmesh import (CacheTile, DT_TILECACHE_MAGIC, DT_NAVMESH_MAGIC, MeshTile, NavMesh)
from .pxscene import PxScene, enc_v3, enc_v4

import struct

CS = 0.1            # 体素（格子）边长
TILE_CELLS = 72     # 每瓦片格数
TILE_W = f32(TILE_CELLS * f32(CS))   # 瓦片边长（米）：真实文件里是 72*0.1f = 7.2000003（不是最接近 7.2 的 7.1999998）
AGENT_R = 0.6
AGENT_H = 1.8
AGENT_CLIMB = 0.5
GROUND_AREA = 63    # 缓存层里可行走格的 area（Recast 的 RC_WALKABLE_AREA）
MODES = {'BLOCK': 1, 'AIRWALL': 2, 'IMPENETRABLE': 3}
NAV_VERSION, NAV_MAGIC2, NAV_FLAG = 103, 1414743380, 2    # NavSceneHeader 的三个常量字段（取自真实文件）
# pxsc 里的第一个材质条目（摩擦 0.6 / 0.6、弹性 0；hashid 在各图里相同），取自真实文件
MATERIAL = bytes.fromhex('080210e3dad780beb5d0a3161a130d9a99193f159a99193f1d0000000020002800')
MATERIAL_ID = 2


class MapError(ValueError):
    pass


# ----------------------------------------------------------------------------------------------------------------
# 描述的校验与归一化
# ----------------------------------------------------------------------------------------------------------------

def _num(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise MapError('%s must be a finite number, got %r' % (what, v))
    return float(v)


def _vec(v, n, what):
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise MapError('%s must be a list of %d numbers, got %r' % (what, n, v))
    return tuple(_num(x, what) for x in v)


def euler_to_quat(rot):
    """Unity 的欧拉角（度，Z→X→Y 的顺序）转四元数 (x, y, z, w)。"""
    rx, ry, rz = (math.radians(a) / 2 for a in rot)
    qx = (math.sin(rx), 0.0, 0.0, math.cos(rx))
    qy = (0.0, math.sin(ry), 0.0, math.cos(ry))
    qz = (0.0, 0.0, math.sin(rz), math.cos(rz))

    def mul(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)
    return mul(mul(qy, qx), qz)


def _quat_matrix(q):
    x, y, z, w = q
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
            (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
            (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))


class Box:
    def __init__(self, d, idx):
        w = 'boxes[%d]' % idx
        if not isinstance(d, dict):
            raise MapError('%s must be an object' % w)
        self.index = idx
        self.name = str(d.get('name', 'box%d' % idx))
        self.center = _vec(d.get('center'), 3, w + '.center')
        self.size = _vec(d.get('size'), 3, w + '.size')
        if min(self.size) <= 0:
            raise MapError('%s.size must be positive' % w)
        self.rotation = _vec(d.get('rotation', [0, 0, 0]), 3, w + '.rotation')
        mode = d.get('mode', 'BLOCK')
        if mode not in MODES:
            raise MapError('%s.mode must be one of %s, got %r' % (w, sorted(MODES), mode))
        self.mode = mode
        self.area = d.get('area', 1)
        if isinstance(self.area, bool) or not isinstance(self.area, int) or self.area <= 0:
            raise MapError('%s.area must be a positive integer' % w)
        self.kind = d.get('kind', 'wall')
        if self.kind not in ('floor', 'wall', 'cover'):
            raise MapError('%s.kind must be floor/wall/cover, got %r' % (w, self.kind))
        self.nav = bool(d.get('nav', True))
        self.quat = euler_to_quat(self.rotation)

    @property
    def half(self):
        return tuple(s / 2 for s in self.size)

    def corners(self):
        m = _quat_matrix(self.quat)
        hx, hy, hz = self.half
        out = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    p = (sx * hx, sy * hy, sz * hz)
                    out.append(tuple(self.center[i] + sum(m[i][j] * p[j] for j in range(3)) for i in range(3)))
        return out

    def aabb(self):
        c = self.corners()
        return tuple(min(p[i] for p in c) for i in range(3)), tuple(max(p[i] for p in c) for i in range(3))

    def yaw_only(self):
        return abs(self.rotation[0] % 360) < 1e-6 and abs(self.rotation[2] % 360) < 1e-6

    def blocks_nav(self, floor_y):
        """盒子是否挡住站在 floor_y 平面上的 agent：竖直范围与 [floor+爬升, floor+身高] 相交。"""
        if not self.nav:
            return False
        lo, hi = self.aabb()
        return hi[1] > floor_y + AGENT_CLIMB + 1e-6 and lo[1] < floor_y + AGENT_H - 1e-6

    def contains_xz(self, xs, zs):
        """格子中心（numpy 网格）是否落在盒子的水平投影里。纯偏航旋转用精确的有向矩形，否则用外接矩形。"""
        if self.yaw_only():
            a = math.radians(self.rotation[1])
            ca, sa = math.cos(a), math.sin(a)
            dx, dz = xs - self.center[0], zs - self.center[2]
            lx = ca * dx - sa * dz
            lz = sa * dx + ca * dz
            return (np.abs(lx) <= self.half[0] + 1e-9) & (np.abs(lz) <= self.half[2] + 1e-9)
        lo, hi = self.aabb()
        return (xs >= lo[0]) & (xs <= hi[0]) & (zs >= lo[2]) & (zs <= hi[2])


class Walk:
    def __init__(self, d, idx):
        w = 'walkable[%d]' % idx
        if not isinstance(d, dict):
            raise MapError('%s must be an object' % w)
        self.area = d.get('area', 1)
        if isinstance(self.area, bool) or not isinstance(self.area, int) or self.area <= 0:
            raise MapError('%s.area must be a positive integer' % w)
        r = _vec(d.get('rect'), 4, w + '.rect')
        self.x0, self.z0, self.x1, self.z1 = min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])
        if self.x1 - self.x0 < 2 * AGENT_R + CS or self.z1 - self.z0 < 2 * AGENT_R + CS:
            raise MapError('%s.rect is smaller than the agent (needs more than %.1f m each way)' % (w, 2 * AGENT_R))
        self.y = _num(d.get('y', 0.0), w + '.y')


class MapSpec:
    def __init__(self, d):
        if not isinstance(d, dict):
            raise MapError('map description must be an object')
        self.boxes = [Box(b, i) for i, b in enumerate(d.get('boxes') or [])]
        self.walk = [Walk(w, i) for i, w in enumerate(d.get('walkable') or [])]
        if not self.walk:
            raise MapError('walkable must have at least one rect')
        ys = {w.y for w in self.walk}
        if len(ys) != 1:
            raise MapError('walkable: all rects must share one ground height y (single-plane navigation), got %r' % sorted(ys))
        self.floor_y = ys.pop()
        areas = d.get('areas')
        if areas is None:
            areas = sorted({w.area for w in self.walk} | {99})
        if not isinstance(areas, list) or not areas or any(isinstance(a, bool) or not isinstance(a, int) or a <= 0 for a in areas):
            raise MapError('areas must be a non-empty list of positive integers')
        if len(set(areas)) != len(areas):
            raise MapError('areas has duplicates: %r' % (areas,))
        self.areas = list(areas)
        for w in self.walk:
            if w.area not in self.areas:
                raise MapError('walkable area %d is not declared in areas %r' % (w.area, self.areas))
        for b in self.boxes:
            if b.area not in self.areas:
                raise MapError('box %r area %d is not declared in areas %r' % (b.name, b.area, self.areas))
        if not any(b.mode == 'BLOCK' for b in self.boxes):
            raise MapError('boxes needs at least one BLOCK box (the floor)')

    def world_aabb(self):
        pts = [c for b in self.boxes for c in b.corners()]
        lo = tuple(min(p[i] for p in pts) for i in range(3))
        hi = tuple(max(p[i] for p in pts) for i in range(3))
        return lo, hi


def room(rect, y=0.0, wall_height=4.0, wall_thickness=1.0, area=1, name='room'):
    """一个矩形房间的 5 个盒子：地面（顶面在 y）与四面墙（高 wall_height，向外加厚 wall_thickness）。供示例和脚本用。"""
    x0, z0, x1, z1 = rect
    cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    w, d, t = x1 - x0, z1 - z0, wall_thickness
    return [
        {'name': name + '_floor', 'area': area, 'kind': 'floor', 'center': [cx, y - t / 2, cz], 'size': [w + 2 * t, t, d + 2 * t]},
        {'name': name + '_wall_w', 'area': area, 'kind': 'wall', 'center': [x0 - t / 2, y + wall_height / 2, cz], 'size': [t, wall_height, d + 2 * t]},
        {'name': name + '_wall_e', 'area': area, 'kind': 'wall', 'center': [x1 + t / 2, y + wall_height / 2, cz], 'size': [t, wall_height, d + 2 * t]},
        {'name': name + '_wall_s', 'area': area, 'kind': 'wall', 'center': [cx, y + wall_height / 2, z0 - t / 2], 'size': [w, wall_height, t]},
        {'name': name + '_wall_n', 'area': area, 'kind': 'wall', 'center': [cx, y + wall_height / 2, z1 + t / 2], 'size': [w, wall_height, t]},
    ]


# ----------------------------------------------------------------------------------------------------------------
# pxsc
# ----------------------------------------------------------------------------------------------------------------

def build_pxsc(spec, map_id):
    lo, hi = spec.world_aabb()
    bounds = pb.encode([(1, 2, enc_v3((lo[0] - 1, lo[1] - 1, lo[2] - 1))), (2, 2, enc_v3((hi[0] + 1, hi[1] + 1, hi[2] + 1)))])
    area_msgs = []
    cid = 0
    for a in spec.areas:
        f = [(1, 0, a), (2, 2, b'Area%d' % a)]
        for b in spec.boxes:
            if b.area != a:
                continue
            cid += 1
            f.append((5, 2, pb.encode([(1, 0, cid), (2, 0, 3), (3, 0, MODES[b.mode]), (4, 2, enc_v3(b.half)),
                                       (5, 2, enc_v3(b.center)), (6, 2, enc_v4(b.quat)), (7, 0, MATERIAL_ID)])))
        f.append((9, 2, bounds))
        area_msgs.append((6, 2, pb.encode(f)))
    ps = PxScene()
    ps.version = [(1, 0, 104), (2, 0, 140), (3, 0, 104)]
    ps.fields = [(2, 2, str(map_id).encode()), (3, 2, MATERIAL)] + area_msgs
    return ps.to_bytes()


# ----------------------------------------------------------------------------------------------------------------
# 导航
# ----------------------------------------------------------------------------------------------------------------

def _erode(mask, r):
    """方形结构元（边长 2r+1）腐蚀，格子外一律视为不可走。"""
    h, w = mask.shape
    p = np.zeros((h + 2 * r, w + 2 * r), dtype=bool)
    p[r:r + h, r:r + w] = mask
    out = mask.copy()
    for dz in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out &= p[r + dz:r + dz + h, r + dx:r + dx + w]
    return out


class NavBuild:
    """导航生成的中间结果，测试和自检用。"""
    pass


def nav_grid(spec):
    """返回 (origin, mask, area_mask)：origin=(ox, oy, oz)；mask[z, x] 是腐蚀后的可行走格；area_masks[area] 是该区域的原始（未腐蚀）矩形格。"""
    x0 = min(w.x0 for w in spec.walk)
    z0 = min(w.z0 for w in spec.walk)
    x1 = max(w.x1 for w in spec.walk)
    z1 = max(w.z1 for w in spec.walk)
    ox, oz = math.floor(x0 / CS + 1e-9) * CS, math.floor(z0 / CS + 1e-9) * CS
    gx, gz = int(math.ceil((x1 - ox) / CS - 1e-9)), int(math.ceil((z1 - oz) / CS - 1e-9))
    xs = ox + (np.arange(gx) + 0.5) * CS
    zs = oz + (np.arange(gz) + 0.5) * CS
    X, Z = np.meshgrid(xs, zs)
    base = np.zeros((gz, gx), dtype=bool)
    area_masks = {}
    for w in spec.walk:
        m = (X >= w.x0) & (X <= w.x1) & (Z >= w.z0) & (Z <= w.z1)
        base |= m
        area_masks[w.area] = area_masks.get(w.area, np.zeros_like(base)) | m
    for b in spec.boxes:
        if b.blocks_nav(spec.floor_y):
            base &= ~b.contains_xz(X, Z)
    r = int(round(AGENT_R / CS))
    return (ox, spec.floor_y, oz), _erode(base, r), area_masks


def _breaks(changed, n):
    out = {0, n}
    out.update(range(0, n, TILE_CELLS))
    out.update(int(c) for c in changed)
    return sorted(out)


def build_navmesh(spec):
    """返回 (NavMesh, info)。info 里有 origin/mask/blocks，供自检。"""
    (ox, oy, oz), mask, area_masks = nav_grid(spec)
    gz, gx = mask.shape
    if not mask.any():
        raise MapError('no walkable cell left after eroding by the agent radius %.1f m (walkable rects too small or fully blocked)' % AGENT_R)
    # 全图统一的压缩网格：断点取在"某一行/列的取值发生变化"的位置，加上瓦片边界。这样块内取值一致、相邻块共享整条边，
    # 瓦片间的边界边也一一对应（不会出现一条边接多个邻居）。
    cx = np.nonzero((mask[:, 1:] != mask[:, :-1]).any(axis=0))[0] + 1
    cz = np.nonzero((mask[1:, :] != mask[:-1, :]).any(axis=1))[0] + 1
    bx, bz = _breaks(cx, gx), _breaks(cz, gz)
    blocks = {}   # (i, j) -> (cx0, cz0, cx1, cz1)
    for j in range(len(bz) - 1):
        for i in range(len(bx) - 1):
            if mask[bz[j], bx[i]]:
                blocks[(i, j)] = (bx[i], bz[j], bx[i + 1], bz[j + 1])
    ntx, nty = int(math.ceil(gx / TILE_CELLS)), int(math.ceil(gz / TILE_CELLS))
    by_tile = {}
    for key, b in sorted(blocks.items(), key=lambda kv: (kv[1][1], kv[1][0])):
        by_tile.setdefault((b[0] // TILE_CELLS, b[1] // TILE_CELLS), []).append((key, b))
    tiles, cache = [], []
    tile_keys = sorted(by_tile, key=lambda t: (t[1], t[0]))
    ncache_bits = max(3, (max(len(tile_keys) * 2, 8) - 1).bit_length())
    for (tx, ty) in tile_keys:
        tile = MeshTile()
        tile.x, tile.y, tile.layer = tx, ty, 0
        tile.walkableHeight, tile.walkableRadius, tile.walkableClimb = f32(AGENT_H), f32(AGENT_R), f32(AGENT_CLIMB)
        bminx = f32(ox + tx * TILE_W)
        bminz = f32(oz + ty * TILE_W)
        tile.bmin = (bminx, f32(oy), bminz)
        tile.bmax = (f32(bminx + TILE_W), f32(oy), f32(bminz + TILE_W))
        tile.bvQuantFactor = f32(1 / CS)
        index = {}
        verts = []

        def vert(cxi, czi):
            k = (cxi, czi)
            if k not in index:
                index[k] = len(verts)
                verts.append((f32(bminx + f32((cxi - tx * TILE_CELLS) * CS)), f32(oy), f32(bminz + f32((czi - ty * TILE_CELLS) * CS))))
            return index[k]
        polys, dm, dtris = [], [], []
        local = {key: n for n, (key, _) in enumerate(by_tile[(tx, ty)])}
        for key, (c0x, c0z, c1x, c1z) in by_tile[(tx, ty)]:
            i, j = key
            vi = (vert(c0x, c0z), vert(c0x, c1z), vert(c1x, c1z), vert(c1x, c0z))

            def nei(di, dj, port, edge_cell, at_edge):
                if at_edge:
                    return 0x8000 | port      # 落在瓦片边界上的边都是入口边（与 Recast 一致，邻居是否存在由链接阶段决定）
                return local[(i + di, j + dj)] + 1 if (i + di, j + dj) in local else 0
            neis = (nei(-1, 0, 4, c0x, c0x % TILE_CELLS == 0), nei(0, 1, 2, c1z, c1z % TILE_CELLS == 0),
                    nei(1, 0, 0, c1x, c1x % TILE_CELLS == 0), nei(0, -1, 6, c0z, c0z % TILE_CELLS == 0))
            polys.append((0xFFFFFFFF, vi + (0, 0), neis + (0, 0), 1, 4, 0))
            dm.append((0, len(dtris), 0, 2))
            dtris += [(0, 1, 2, 5), (0, 2, 3, 20)]
        tile.verts, tile.polys = verts, polys
        tile.detailMeshes, tile.detailTris = dm, dtris
        tile.offMeshBase = len(polys)
        tiles.append(tile)
        # 缓存层：72x72 的格子，行走格 = 多边形覆盖的格子
        heights = np.full((TILE_CELLS, TILE_CELLS), 255, dtype=np.uint8)
        walk = np.zeros((TILE_CELLS, TILE_CELLS), dtype=bool)
        sub = mask[ty * TILE_CELLS:(ty + 1) * TILE_CELLS, tx * TILE_CELLS:(tx + 1) * TILE_CELLS]
        walk[:sub.shape[0], :sub.shape[1]] = sub
        heights[walk] = 0
        cons = np.zeros((TILE_CELLS, TILE_CELLS), dtype=np.uint8)
        gfull = np.zeros((gz + 2, gx + 2), dtype=bool)   # 带一圈邻居（跨瓦片的格子取全图掩码）
        gfull[1:-1, 1:-1] = mask
        full = gfull[ty * TILE_CELLS:ty * TILE_CELLS + TILE_CELLS + 2, tx * TILE_CELLS:tx * TILE_CELLS + TILE_CELLS + 2]
        if full.shape != (TILE_CELLS + 2, TILE_CELLS + 2):
            pad = np.zeros((TILE_CELLS + 2, TILE_CELLS + 2), dtype=bool)
            pad[:full.shape[0], :full.shape[1]] = full
            full = pad
        for d, (dx, dz) in enumerate(((-1, 0), (0, 1), (1, 0), (0, -1))):   # 0:-x 1:+z 2:+x 3:-z
            nb = full[1 + dz:1 + dz + TILE_CELLS, 1 + dx:1 + dx + TILE_CELLS]
            inside = np.ones((TILE_CELLS, TILE_CELLS), dtype=bool)
            if dx == -1:
                inside[:, 0] = False
            if dx == 1:
                inside[:, -1] = False
            if dz == -1:
                inside[0, :] = False
            if dz == 1:
                inside[-1, :] = False
            cons |= np.where(walk & nb & inside, 1 << d, 0).astype(np.uint8)
            cons |= np.where(walk & nb & ~inside, 1 << (4 + d), 0).astype(np.uint8)    # 入口位：边上的行走格且对面（相邻瓦片）也能走
        ys, xs = np.nonzero(walk)
        layer_hdr = struct.pack('<5i3f3f2H6B2x', DT_TILECACHE_MAGIC, 1, tx, ty, 0, bminx, f32(oy), bminz,
                                f32(bminx + TILE_W), f32(oy), f32(bminz + TILE_W), 0, 0, TILE_CELLS, TILE_CELLS,
                                int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max()))
        payload = bytes(heights.reshape(-1)) + bytes(np.where(walk, GROUND_AREA, 0).astype(np.uint8).reshape(-1)) + bytes(cons.reshape(-1))
        cache.append(CacheTile((1 << ncache_bits) | len(cache), layer_hdr + fastlz.compress_literal(payload)))
    link_tiles(tiles)
    # 头部
    def v3(x, y, z):
        return pb.encode([(1, 5, pb.pf32(x)), (2, 5, pb.pf32(y)), (3, 5, pb.pf32(z))])
    orig = v3(f32(ox), f32(oy), f32(oz))
    maxtiles = 1 << max(3, (len(tiles) * 2 - 1).bit_length())
    params = pb.encode([(1, 2, orig), (2, 5, pb.pf32(TILE_W)), (3, 5, pb.pf32(TILE_W)), (4, 0, maxtiles), (5, 0, 4096)])
    cparams = pb.encode([(1, 2, orig), (2, 5, pb.pf32(CS)), (3, 5, pb.pf32(CS)), (4, 0, TILE_CELLS), (5, 0, TILE_CELLS),
                         (6, 5, pb.pf32(AGENT_H)), (7, 5, pb.pf32(AGENT_R)), (8, 5, pb.pf32(AGENT_CLIMB)), (9, 0, 128),
                         (10, 0, 1 << ncache_bits), (11, 5, pb.pf32(1.8)), (12, 0, 0), (13, 5, pb.pf32(0.0))])
    nm = NavMesh()
    nm.header = [(1, 0, NAV_VERSION), (2, 0, NAV_MAGIC2), (3, 0, NAV_FLAG), (4, 2, params), (5, 2, cparams)]
    nm.tiles, nm.cache_tiles = tiles, cache
    # areaindex：每个区域涉及的瓦片（x*100+y）；没有可行走矩形的区域（如 99）列全部瓦片；NavAreas 里还会出现 区域+1000
    all_tiles = [t.x * 100 + t.y for t in tiles]
    tile_set = {(t.x, t.y) for t in tiles}
    own = {}
    for a, am in area_masks.items():
        er = np.zeros_like(mask)
        er |= am & mask
        ts = set()
        for (tx, ty) in tile_set:
            if er[ty * TILE_CELLS:(ty + 1) * TILE_CELLS, tx * TILE_CELLS:(tx + 1) * TILE_CELLS].any():
                ts.add(tx * 100 + ty)
        own[a] = sorted(ts)
    ai = []
    for a in spec.areas:
        ai.append((a, own.get(a) or all_tiles))
    for a in spec.areas:
        if a != 99:
            ai.append((a + 1000, own.get(a) or all_tiles))
    nm._area_raw = [[(1, 0, a)] + [(2, 0, t) for t in ts] for a, ts in ai]
    info = NavBuild()
    info.origin, info.mask, info.blocks, info.grid = (ox, oy, oz), mask, blocks, (gx, gz)
    return nm, info


def build_hidepos(spec, map_id):
    lo, hi = spec.world_aabb()
    x0 = min(w.x0 for w in spec.walk)
    z0 = min(w.z0 for w in spec.walk)
    x1 = max(w.x1 for w in spec.walk)
    z1 = max(w.z1 for w in spec.walk)
    y = spec.floor_y

    def v3(x, yy, z):
        return pb.encode([(1, 5, pb.pf32(x)), (2, 5, pb.pf32(yy)), (3, 5, pb.pf32(z))])
    rec = [(1, 0, int(map_id)), (2, 2, pb.encode([(1, 2, v3(x0, y, z0)), (2, 2, v3(x1, y + 4, z1))])),
           (3, 5, pb.pf32(2.0)), (4, 5, pb.pf32(2.0)), (5, 0, int(math.ceil((x1 - x0) / 2))), (6, 0, int(math.ceil((z1 - z0) / 2))),
           (7, 0, 0), (10, 2, b'')]
    hp = HidePos()
    hp.version = [(1, 0, 101)]
    hp.records = [rec]
    hp.fields = rec
    return hp.to_bytes()


def default_mapinfo(spec, nm=None):
    """mapinfo.json 的默认内容（形状同原版小地图 1020101）：每个有可行走区域的 area 一个 eventpos / bossrewardpos（取该区域里能走的、
    离矩形中心最近的点），其余表空。nm 是生成好的 NavMesh（用来找能走的点）；缺省时现算。"""
    if nm is None:
        nm, _ = build_navmesh(spec)
    q = NavQuery(nm)
    info = {'bossrewardpos': {}, 'eventpos': {}, 'hideob': {}, 'hinderob': {}, 'intervalpos': {}, 'newconfig': 1,
            'regrouprelicpos': None, 'rewardpos': {}, 'shoppos': {}, 'staypos': {}, 'supplypos': {}}
    for w in spec.walk:
        cx, cz = (w.x0 + w.x1) / 2, (w.z0 + w.z1) / 2
        best = None
        for ref in q.polys:
            r = q.poly_rect(ref)
            if not (w.x0 <= (r[0] + r[2]) / 2 <= w.x1 and w.z0 <= (r[1] + r[3]) / 2 <= w.z1):
                continue
            px, pz = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            d = (px - cx) ** 2 + (pz - cz) ** 2
            if best is None or d < best[0]:
                best = (d, px, pz)
        if best is None:
            continue
        pos = [round(best[1], 3), round(w.y, 3), round(best[2], 3)]
        key = str(w.area)
        info['eventpos'].setdefault(key, []).append({'Area': w.area, 'Facing': [0.0, 0.0, 1.0], 'Pos': pos})
        info['bossrewardpos'].setdefault(key, []).append({'Area': w.area, 'Facing': [0.0, 0.0, 1.0], 'Pos': pos, 'RangeX': 5.0, 'RangeZ': 5.0})
        if info['regrouprelicpos'] is None:
            info['regrouprelicpos'] = {'Facing': [0.0, 0.0, 1.0], 'Pos': pos}
    if info['regrouprelicpos'] is None:
        del info['regrouprelicpos']
    return info


def build_map(desc, map_id):
    """desc：map.json 里的描述（dict）或 MapSpec。返回 {'<id>.pxsc': bytes, '<id>.map3dnavmesh': bytes, '<id>.hidepos': bytes}，
    并先对结果做自检（verify），有硬错误就抛 MapError。"""
    spec = desc if isinstance(desc, MapSpec) else MapSpec(desc)
    nm, _ = build_navmesh(spec)
    files = {'%s.pxsc' % map_id: build_pxsc(spec, map_id),
             '%s.map3dnavmesh' % map_id: nm.to_bytes(),
             '%s.hidepos' % map_id: build_hidepos(spec, map_id)}
    verify(files, spec, map_id)
    return files


# ----------------------------------------------------------------------------------------------------------------
# 自检与查询
# ----------------------------------------------------------------------------------------------------------------

class NavQuery:
    """在解析回来的 NavMesh 上做最基本的查询：点在哪个多边形、多边形图的连通性与路径。"""

    def __init__(self, nm):
        self.nm = nm
        self.polys = {}     # ref -> (tile, poly index)
        for ti, t in enumerate(nm.tiles):
            for pi in range(len(t.polys)):
                self.polys[(1 << 48) | (ti << 20) | pi] = (t, pi)

    def poly_rect(self, ref):
        t, pi = self.polys[ref]
        vs = [t.verts[i] for i in t.polys[pi][1][:t.polys[pi][4]]]
        return (min(v[0] for v in vs), min(v[2] for v in vs), max(v[0] for v in vs), max(v[2] for v in vs))

    def poly_at(self, x, z, eps=1e-4):
        for ref in self.polys:
            r = self.poly_rect(ref)
            if r[0] - eps <= x <= r[2] + eps and r[1] - eps <= z <= r[3] + eps:
                return ref
        return None

    def neighbors(self, ref):
        t, pi = self.polys[ref]
        l = t.polys[pi][0]
        while l != 0xFFFFFFFF:
            link = t.links[l]
            yield link[0]
            l = link[1]

    def components(self):
        seen, comps = set(), []
        for ref in self.polys:
            if ref in seen:
                continue
            comp, stack = [], [ref]
            seen.add(ref)
            while stack:
                cur = stack.pop()
                comp.append(cur)
                for n in self.neighbors(cur):
                    if n not in seen:
                        seen.add(n)
                        stack.append(n)
            comps.append(comp)
        return comps

    def path(self, a, b):
        """多边形序列（广度优先，最少多边形数）；a、b 是 poly_at 的结果。不连通返回 None。"""
        if a == b:
            return [a]
        prev = {a: None}
        queue = [a]
        while queue:
            nxt = []
            for cur in queue:
                for n in self.neighbors(cur):
                    if n not in prev:
                        prev[n] = cur
                        if n == b:
                            out = [b]
                            while prev[out[-1]] is not None:
                                out.append(prev[out[-1]])
                            return out[::-1]
                        nxt.append(n)
            queue = nxt
        return None


def verify(files, spec, map_id):
    """自检：解析回来、导航不变量、盒子与可行走区域不相交。硬错误抛 MapError；返回报告 dict（含 warnings）。"""
    report = {'warnings': []}
    nav_raw = files['%s.map3dnavmesh' % map_id]
    nm = NavMesh.from_bytes(nav_raw)
    if nm.to_bytes() != nav_raw:
        raise MapError('navmesh does not round-trip')
    PxScene.from_bytes(files['%s.pxsc' % map_id])
    HidePos.from_bytes(files['%s.hidepos' % map_id])
    if len(nm.cache_tiles) != len(nm.tiles):
        raise MapError('cache tile count %d != nav tile count %d' % (len(nm.cache_tiles), len(nm.tiles)))
    q = NavQuery(nm)
    blockers = [b for b in spec.boxes if b.blocks_nav(spec.floor_y)]
    for t in nm.tiles:
        for p in t.polys:
            if p[4] > 6 or p[4] < 3:
                raise MapError('polygon with %d vertices' % p[4])
    for ref in q.polys:
        r = q.poly_rect(ref)
        cxm, czm = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        if not any(w.x0 - 1e-4 <= cxm <= w.x1 + 1e-4 and w.z0 - 1e-4 <= czm <= w.z1 + 1e-4 for w in spec.walk):
            raise MapError('navigation polygon outside every walkable rect at (%.2f, %.2f)' % (cxm, czm))
        for b in blockers:
            lo, hi = b.aabb()
            if b.yaw_only() and b.rotation[1] % 90 == 0 or not b.yaw_only():
                if r[0] < hi[0] - 1e-3 and r[2] > lo[0] + 1e-3 and r[1] < hi[2] - 1e-3 and r[3] > lo[2] + 1e-3:
                    raise MapError('navigation polygon at (%.2f, %.2f) overlaps box %r' % (cxm, czm, b.name))
    comps = q.components()
    report['components'] = len(comps)
    if len(comps) > 1:
        report['warnings'].append('navigation has %d disconnected pieces (sizes %s)' % (len(comps), sorted(len(c) for c in comps)))
    # 链接对称：A 链到 B 时 B 也链到 A
    for ref in q.polys:
        for n in q.neighbors(ref):
            if n not in q.polys:
                raise MapError('link to a polygon that does not exist: %#x' % n)
            if ref not in set(q.neighbors(n)):
                raise MapError('asymmetric link %#x -> %#x' % (ref, n))
    report['tiles'], report['polys'] = len(nm.tiles), len(q.polys)
    return report
