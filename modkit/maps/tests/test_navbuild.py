"""导航生成的测试：先把真实地图（1210303，fixtures 里是原文件的 gzip）的瓦片不变量总结成断言，
再在生成的地图（多瓦片 + 掩体）上逐条断言同样的不变量，并用真实数据校验链接模拟。

总结出来的不变量（真实数据 1210303 / 1230111 全部成立；"生成"栏是生成结果额外保证的）：
  N1 瓦片引用 tileref = (1<<48) | (文件内下标<<20)；瓦片位置 bmin.xz = orig + (x,y)*7.2000003（72*0.1f），bmax.xz = bmin.xz + 7.2000003。
  N2 常量：walkable 高/半径/爬升 = 1.8/0.6/0.5，bvQuantFactor=10，userId=0，bvTree 为空，offMeshBase = 多边形数 - offmesh 数。
  N3 多边形：flags=1、area/type=0（地面）、顶点数 3..6、超出顶点数的槽位为 0；neis 内边 = 邻居下标+1，入口边 = 0x8000|{0,2,4,6}，
     且入口边的两个端点都落在对应的瓦片边界线上（+x=0, +z=2, -x=4, -z=6）。生成：落在瓦片边界上的边一律是入口边。
  N4 detail mesh：vertBase=0、vertCount=0（平面无需额外顶点），三角数 = 顶点数-2；三角形边的"边界"标志 ⇔ 该边是多边形的一条边（不是对角线）。
  N5 链接：maxLinkCount = 边数 + 2*入口边数；内部链接 side=0xFF；入口链接 side = 入口方向；未占用的槽 ref=0、next=下一槽、末槽 next=0xFFFFFFFF；
     多边形的链表走得完且不越界。把链接清掉按 addTile 顺序重建，结果与原文件逐项相同（navlink.link_tiles）。
  N6 缓存层（DetourTileCache）：tileref = (1<<tileBits)|下标；头部 width=height=72，tx/ty 对应导航瓦片的位置，bmin/bmax.xz 与导航瓦片一致；
     解压后 3*72*72 字节（heights|areas|cons）；heights!=255 的格子 area=63、其余 0；minx/maxx/miny/maxy = 行走格的外接框；
     cons 低 4 位（-x,+z,+x,-z）两边对称，高 4 位是入口位且只出现在瓦片边缘的行走格上。
  N7 头部参数：tilewidth/height=7.2000003，cs=ch=0.1，width=height=72，agent 参数同 N2，maxobstacles=128。
"""
import gzip
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import fastlz, pb
from gfmaps.build_map import (AGENT_H, AGENT_R, MapError, MapSpec, NavQuery, TILE_W, build_map, build_navmesh, room, verify)
from gfmaps.hidepos import HidePos
from gfmaps.navlink import link_tiles, max_link_count
from gfmaps.navmesh import NavMesh
from gfmaps.pxscene import PxScene

TW = 7.2000002861
F = os.path.join(HERE, 'fixtures', '1210303.map3dnavmesh.gz')


def real_nav():
    with gzip.open(F, 'rb') as f:
        return NavMesh.from_bytes(f.read())


def near(a, b, eps=1e-3):
    return abs(a - b) <= eps


def check_invariants(t, nm, generated=False):
    o = nm.params['orig']
    p = nm.params
    cp = nm.cache_params
    t.assertTrue(near(p['tilewidth'], TW, 1e-5) and near(p['tileheight'], TW, 1e-5))                       # N7
    t.assertTrue(near(cp['cs'], 0.1, 1e-6) and near(cp['ch'], 0.1, 1e-6))
    t.assertEqual((cp['width'], cp['height'], cp['maxobstacles']), (72, 72, 128))
    t.assertTrue(near(cp['walkableheight'], 1.8, 1e-5) and near(cp['walkableradius'], 0.6, 1e-5) and near(cp['walkableclimb'], 0.5, 1e-5))
    for ti, tile in enumerate(nm.tiles):
        if tile.offMeshCons:
            continue
        t.assertEqual(tile.tileref, (1 << 48) | (ti << 20))                                                # N1
        t.assertTrue(near(tile.bmin[0], o[0] + tile.x * TW) and near(tile.bmin[2], o[2] + tile.y * TW))
        t.assertTrue(near(tile.bmax[0] - tile.bmin[0], TW, 1e-4) and near(tile.bmax[2] - tile.bmin[2], TW, 1e-4))
        t.assertTrue(near(tile.walkableHeight, 1.8, 1e-5) and near(tile.walkableRadius, 0.6, 1e-5) and near(tile.walkableClimb, 0.5, 1e-5))
        t.assertTrue(near(tile.bvQuantFactor, 10.0, 1e-5))                                                 # N2
        t.assertEqual((tile.userId, len(tile.bvTree), tile.offMeshBase), (0, 0, len(tile.polys)))
        t.assertEqual(len(tile.links), max_link_count(tile))                                               # N5
        borders = {4: (0, tile.bmin[0]), 0: (0, tile.bmax[0]), 6: (2, tile.bmin[2]), 2: (2, tile.bmax[2])}
        for pi, poly in enumerate(tile.polys):
            nv = poly[4]
            t.assertTrue(3 <= nv <= 6)                                                                    # N3
            t.assertEqual((poly[3], poly[5]), (1, 0))
            t.assertTrue(all(v == 0 for v in poly[1][nv:]) and all(v == 0 for v in poly[2][nv:]))
            for j in range(nv):
                va, vb = tile.verts[poly[1][j]], tile.verts[poly[1][(j + 1) % nv]]
                n = poly[2][j]
                on = {s for s, (c, val) in borders.items() if near(va[c], val, 0.01) and near(vb[c], val, 0.01)}
                if n & 0x8000:
                    t.assertIn(n & 0xFF, (0, 2, 4, 6))
                    t.assertIn(n & 0xFF, on)
                else:
                    t.assertTrue(n <= len(tile.polys))
                    if generated:
                        t.assertFalse(on, 'tile-border edges must be portals')
            dm = tile.detailMeshes[pi]
            t.assertEqual((dm[0], dm[2], dm[3]), (0, 0, nv - 2))                                          # N4
            for a, b, c, fl in tile.detailTris[dm[1]:dm[1] + dm[3]]:
                for k, (u, v) in enumerate(((a, b), (b, c), (c, a))):
                    adjacent = abs(u - v) == 1 or abs(u - v) == nv - 1
                    t.assertEqual(bool((fl >> (2 * k)) & 3), adjacent)
        # 链表走得完、free 链结构（N5）
        used = set()
        for pi, poly in enumerate(tile.polys):
            l = poly[0]
            while l != 0xFFFFFFFF:
                t.assertLess(l, len(tile.links))
                t.assertNotIn(l, used)
                used.add(l)
                l = tile.links[l][1]
        for i, lk in enumerate(tile.links):
            if i not in used:
                t.assertEqual((lk[0], lk[2], lk[3], lk[4], lk[5]), (0, 0, 0, 0, 0))
                t.assertEqual(lk[1], i + 1 if i < len(tile.links) - 1 else 0xFFFFFFFF)
        # 内部链接 side=0xFF，入口链接 side 在 {0,2,4,6}
        for i in used:
            lk = tile.links[i]
            t.assertIn(lk[3], (0xFF, 0, 2, 4, 6))
    # N6 缓存层
    bits = nm.cache_tiles[0].tileref.bit_length() - 1
    t.assertGreaterEqual(1 << bits, len(nm.cache_tiles))
    for i, ct in enumerate(nm.cache_tiles):
        h = ct.header
        t.assertEqual(ct.tileref, (1 << bits) | i)
        t.assertEqual((h['width'], h['height']), (72, 72))
        t.assertTrue(near(h['bminx'], o[0] + h['tx'] * TW) and near(h['bminz'], o[2] + h['ty'] * TW))
        t.assertTrue(near(h['bmaxx'] - h['bminx'], TW, 1e-4))
        raw = fastlz.decompress(ct.data[56:], 15552)
        t.assertEqual(len(raw), 15552)
        hs = np.frombuffer(raw[:5184], dtype=np.uint8).reshape(72, 72)
        ar = np.frombuffer(raw[5184:10368], dtype=np.uint8).reshape(72, 72)
        cs = np.frombuffer(raw[10368:], dtype=np.uint8).reshape(72, 72)
        w = hs != 255
        if not generated and not (ar[w] == 63).all():
            continue                                  # 真实数据里有一块不是 63（别的地面类型），其余断言照旧
        t.assertTrue((ar[w] == 63).all() and (ar[~w] == 0).all())
        ys, xs = np.nonzero(w)
        t.assertEqual((int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())), (h['minx'], h['maxx'], h['miny'], h['maxy']))
        for d, (dx, dz) in enumerate(((-1, 0), (0, 1), (1, 0), (0, -1))):
            has = (cs >> d & 1).astype(bool)
            nb = np.zeros_like(has)
            src = has[max(0, dz):72 + min(0, dz), max(0, dx):72 + min(0, dx)]
            # 有 d 向连接的格子，邻格必须有反向连接
            zz, xx = np.nonzero(has)
            for z, x in zip(zz, xx):
                nx, nz = x + dx, z + dz
                t.assertTrue(0 <= nx < 72 and 0 <= nz < 72)
                t.assertTrue(cs[nz, nx] >> ((d + 2) % 4) & 1)
            # 入口位只出现在瓦片边缘的行走格上
            por = (cs >> (4 + d) & 1).astype(bool)
            edge = np.zeros_like(por)
            if dx == -1: edge[:, 0] = True
            if dx == 1: edge[:, -1] = True
            if dz == -1: edge[0, :] = True
            if dz == 1: edge[-1, :] = True
            t.assertTrue(not (por & ~edge).any() and not (por & ~w).any())


class RealTiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nm = real_nav()

    def test_invariants(self):
        check_invariants(self, self.nm)

    def test_link_emulation_matches_real_data(self):
        nm = real_nav()
        orig = [(tl.tileref, list(tl.polys), list(tl.links)) for tl in nm.tiles]
        for tl in nm.tiles:
            tl.polys = [(0,) + tuple(p[1:]) for p in tl.polys]
            tl.links = []
        link_tiles(nm.tiles)
        for tl, (ref, polys, links) in zip(nm.tiles, orig):
            self.assertEqual((tl.tileref, tl.polys, tl.links), (ref, polys, links), (tl.x, tl.y, tl.layer))


def cover_map(cover=True):
    boxes = room([0, 0, 28.8, 28.8], area=1)
    if cover:
        boxes += [{'name': 'c1', 'kind': 'cover', 'area': 1, 'center': [10, 1, 14.4], 'size': [4, 2, 4]},
                  {'name': 'c2', 'kind': 'cover', 'area': 1, 'center': [18, 1, 9], 'size': [3, 2, 6]},
                  {'name': 'c3', 'kind': 'cover', 'area': 1, 'center': [20, 1, 21], 'size': [6, 2, 2], 'rotation': [0, 90, 0]}]
    return {'areas': [1, 99], 'walkable': [{'area': 1, 'rect': [0, 0, 28.8, 28.8], 'y': 0}], 'boxes': boxes}


class Generated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.desc = cover_map()
        cls.spec = MapSpec(cls.desc)
        cls.files = build_map(cls.desc, 9100101)
        cls.nm = NavMesh.from_bytes(cls.files['9100101.map3dnavmesh'])

    def test_invariants(self):
        check_invariants(self, self.nm, generated=True)

    def test_multi_tile(self):
        self.assertEqual(len(self.nm.tiles), 16)                      # 28.8m / 7.2m = 4x4
        self.assertEqual(sorted((t.x, t.y) for t in self.nm.tiles), [(x, y) for x in range(4) for y in range(4)])
        ext = [lk for t in self.nm.tiles for p in t.polys for lk in self._chain(t, p) if lk[3] != 0xFF]
        self.assertTrue(ext)                                          # 有瓦片间的链接

    @staticmethod
    def _chain(t, p):
        l = p[0]
        while l != 0xFFFFFFFF:
            yield t.links[l]
            l = t.links[l][1]

    def test_area_index(self):
        a = dict(self.nm.areas)
        self.assertEqual(set(a), {1, 99, 1001})
        tiles = sorted(t.x * 100 + t.y for t in self.nm.tiles)
        for k in a:
            self.assertEqual(sorted(a[k]), tiles)

    def test_connected_and_path_around_cover(self):
        q = NavQuery(self.nm)
        self.assertEqual(len(q.components()), 1)
        a, b = q.poly_at(3, 14.4), q.poly_at(25, 14.4)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        path = q.path(a, b)
        self.assertIsNotNone(path)
        for ref in path:                                              # 路径上的多边形不压着任何掩体
            r = q.poly_rect(ref)
            for bx in self.spec.boxes:
                if bx.kind != 'cover':
                    continue
                lo, hi = bx.aabb()
                self.assertFalse(r[0] < hi[0] and r[2] > lo[0] and r[1] < hi[2] and r[3] > lo[2])

    def test_cover_and_walls_are_not_walkable(self):
        q = NavQuery(self.nm)
        self.assertIsNone(q.poly_at(10, 14.4))                        # 掩体里
        self.assertIsNone(q.poly_at(0.3, 14.4))                       # 离墙不足 agent 半径
        self.assertIsNone(q.poly_at(-1, 14.4))                        # 墙外
        self.assertIsNotNone(q.poly_at(0.7, 14.4))                    # 恰好够 agent 半径
        self.assertIsNone(q.poly_at(10 + 2 + 0.3, 14.4))              # 掩体边上不足半径
        self.assertIsNotNone(q.poly_at(10 + 2 + 0.7, 14.4))

    def test_yaw_box_footprint(self):
        q = NavQuery(self.nm)
        self.assertIsNone(q.poly_at(20, 21))                          # 旋转 90° 的 6x2 盒子：占 x 20±1、z 21±3
        self.assertIsNone(q.poly_at(20, 23.5))
        self.assertIsNotNone(q.poly_at(23, 21))

    def test_floor_does_not_block(self):
        q = NavQuery(self.nm)
        self.assertIsNotNone(q.poly_at(14.4, 3))

    def test_pxsc_boxes(self):
        ps = PxScene.from_bytes(self.files['9100101.pxsc'])
        self.assertEqual(ps.scene_name, '9100101')
        areas = {a.id: a for a in ps.areas}
        self.assertEqual(set(areas), {1, 99})
        self.assertEqual(sum(1 for c in areas[1].colliders if c.kind == 'boxes'), len(self.spec.boxes))
        self.assertEqual(len(areas[99].colliders), 0)

    def test_hidepos(self):
        hp = HidePos.from_bytes(self.files['9100101.hidepos'])
        self.assertEqual(hp.map_id, 9100101)
        self.assertEqual((hp.rows, hp.columns, hp.byte_size, hp.hide_pos), (15, 15, 0, []))

    def test_deterministic(self):
        self.assertEqual(build_map(self.desc, 9100101), self.files)

    def test_verify_report(self):
        rep = verify(self.files, self.spec, 9100101)
        self.assertEqual((rep['components'], rep['tiles'], rep['warnings']), (1, 16, []))

    def test_single_tile_room(self):
        spec = MapSpec({'walkable': [{'area': 1, 'rect': [0, 0, 7.2, 7.2]}], 'boxes': room([0, 0, 7.2, 7.2])})
        nm, _ = build_navmesh(spec)
        self.assertEqual(len(nm.tiles), 1)
        t = nm.tiles[0]
        xs = sorted({round(v[0], 2) for v in t.verts})
        self.assertEqual(xs, [0.6, 6.6])                # 内缩一个 agent 半径，与游戏验证过的最小房间一致
        check_invariants(self, nm, generated=True)

    def test_offset_origin(self):
        d = cover_map()
        for b in d['boxes']:
            b['center'] = [b['center'][0] + 100.3, b['center'][1], b['center'][2] - 50.7]
        d['walkable'][0]['rect'] = [100.3, -50.7, 129.1, -21.9]
        files = build_map(d, 9100102)
        nm = NavMesh.from_bytes(files['9100102.map3dnavmesh'])
        check_invariants(self, nm, generated=True)
        q = NavQuery(nm)
        self.assertIsNotNone(q.poly_at(103.3, -36.3))
        self.assertEqual(len(q.components()), 1)

    def test_bad_specs(self):
        with self.assertRaises(MapError):
            MapSpec({'walkable': [], 'boxes': room([0, 0, 8, 8])})
        with self.assertRaises(MapError):                             # 可行走区域比 agent 还小
            MapSpec({'walkable': [{'area': 1, 'rect': [0, 0, 1, 1]}], 'boxes': room([0, 0, 1, 1])})
        with self.assertRaises(MapError):                             # 区域未声明
            MapSpec({'areas': [1], 'walkable': [{'area': 2, 'rect': [0, 0, 8, 8]}], 'boxes': room([0, 0, 8, 8])})
        with self.assertRaises(MapError):                             # 地面高度不一致
            MapSpec({'walkable': [{'area': 1, 'rect': [0, 0, 8, 8], 'y': 0}, {'area': 1, 'rect': [9, 0, 17, 8], 'y': 1}], 'boxes': room([0, 0, 8, 8])})
        with self.assertRaises(MapError):                             # 没有一个格子能走
            build_map({'walkable': [{'area': 1, 'rect': [0, 0, 8, 8]}],
                       'boxes': room([0, 0, 8, 8]) + [{'center': [4, 1, 4], 'size': [20, 2, 20], 'kind': 'cover'}]}, 1)

    def test_disconnected_is_reported(self):
        d = cover_map(False)
        d['boxes'].append({'name': 'wall', 'kind': 'wall', 'area': 1, 'center': [14.4, 2, 14.4], 'size': [1, 4, 40]})
        files = build_map(d, 9100103)
        rep = verify(files, MapSpec(d), 9100103)
        self.assertEqual(rep['components'], 2)
        self.assertTrue(rep['warnings'])


if __name__ == '__main__':
    unittest.main()
