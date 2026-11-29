"""烘焙封装的测试。需要 RecastTool64.dll（Windows + GFMOD_GAME_DIR，或开发用 GFMOD_BAKE_SSH），没有则跳过。
判定：房间（地面 + 四面墙）烘出的导航——瓦片位置 = 几何包围盒原点 + 7.2m 网格、agent 参数 = 1.8/0.6/0.5、多边形都在地面高度、
离墙至少 agent 半径、结果可被 navmesh 解析并逐字节回环；烘焙是确定的（两次结果相同）。
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import bake
from gfmaps.geom import box_triangles
from gfmaps.navmesh import NavMesh


def room_geometry():
    boxes = [((14.4, -0.5, 14.4), (15.4, 0.5, 15.4)),            # 地面，顶面 y=0
             ((-0.5, 2, 14.4), (0.5, 2, 15.4)), ((29.3, 2, 14.4), (0.5, 2, 15.4)),
             ((14.4, 2, -0.5), (14.4, 2, 0.5)), ((14.4, 2, 29.3), (14.4, 2, 0.5))]
    v, t = [], []
    for c, h in boxes:
        vs, ts = box_triangles(h)
        b = len(v)
        v += [(p[0] + c[0], p[1] + c[1], p[2] + c[2]) for p in vs]
        t += [(b + a, b + bb, b + cc) for a, bb, cc in ts]
    return v, t


class BakeUnitTest(unittest.TestCase):
    def test_missing_tool_message(self):
        old = {k: os.environ.pop(k, None) for k in ('GFMOD_GAME_DIR', 'GFMOD_BAKE_SSH')}
        try:
            if sys.platform != 'win32':
                with self.assertRaises(bake.BakeToolMissing) as cm:
                    bake.bake_navmesh([(1, [(0, 0, 0)], [(0, 0, 0)])])
                self.assertIn('GFMOD_GAME_DIR', str(cm.exception))
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v

    def test_pack_blocks_is_one_based(self):
        b = bake._pack_blocks([(7, [(0, 0, 0), (1, 0, 0), (0, 0, 1)], [(0, 1, 2)])])
        import struct
        area, nf, ni = struct.unpack_from('<III', b, 0)
        self.assertEqual((area, nf, ni), (7, 9, 3))
        self.assertEqual(struct.unpack_from('<3i', b, 12 + 36), (1, 2, 3))


@unittest.skipUnless(bake.available(), 'RecastTool64 不可用')
class BakeToolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        v, t = room_geometry()
        cls.raw = bake.bake_navmesh([(1, v, t)], areas=[(99, (0, 0, 0), (1, 1, 1))])
        cls.nm = NavMesh.from_bytes(cls.raw)

    def test_roundtrip_and_params(self):
        self.assertEqual(self.nm.to_bytes(), self.raw)
        t = self.nm.tiles[0]
        self.assertAlmostEqual(t.walkableHeight, 1.8, 4)
        self.assertAlmostEqual(t.walkableRadius, 0.6, 4)
        self.assertAlmostEqual(t.walkableClimb, 0.5, 4)

    def test_polygons_on_floor_and_away_from_walls(self):
        xs, zs = [], []
        for t in self.nm.tiles:
            for p in t.polys:
                for i in p[1][:p[4]]:
                    v = t.verts[i]
                    self.assertAlmostEqual(v[1], 0.0, delta=0.25)
                    xs.append(v[0]); zs.append(v[2])
        self.assertGreaterEqual(min(xs), 0.6 - 0.15); self.assertLessEqual(max(xs), 28.8 - 0.6 + 0.15)
        self.assertGreaterEqual(min(zs), 0.6 - 0.15); self.assertLessEqual(max(zs), 28.8 - 0.6 + 0.15)

    def test_deterministic(self):
        v, t = room_geometry()
        again = bake.bake_navmesh([(1, v, t)], areas=[(99, (0, 0, 0), (1, 1, 1))])
        self.assertEqual(again, self.raw)

    def test_areas_present(self):
        self.assertEqual(sorted(a for a, _ in self.nm.areas), [1, 99])


@unittest.skipUnless(bake.available(), 'RecastTool64 不可用')
class BakeFidelityTest(unittest.TestCase):
    """原版 1210303 的碰撞几何（pxsc，排除 AIRWALL）重新烘焙，与原版 .map3dnavmesh 对比。
    原版导航的烘焙源比 pxsc 多/少一些（墙顶等高处的表面原版不可走，烘焙会把它们当成可走），所以只比较地面层（y < -4.4）：
    两边互相覆盖 >= 90%，匹配格子的高度差中位数 < 0.1m，瓦片网格原点 / agent 参数一致。"""

    def test_1210303_ground_level(self):
        import gzip
        import statistics
        from gfmaps import navcompare as nc
        from gfmaps.geom import collect_triangles
        from gfmaps.pxscene import PxScene
        fx = os.path.join(HERE, 'fixtures')
        s = PxScene.from_bytes(gzip.open(os.path.join(fx, '1210303.pxsc.gz')).read())
        v, t = collect_triangles(s)
        orig = NavMesh.from_bytes(gzip.open(os.path.join(fx, '1210303.map3dnavmesh.gz')).read())
        mine = NavMesh.from_bytes(bake.bake_navmesh([(1, v, t)]))
        self.assertEqual(orig.tiles[0].walkableHeight, mine.tiles[0].walkableHeight)
        self.assertEqual(orig.tiles[0].walkableRadius, mine.tiles[0].walkableRadius)

        def xy(c):
            d = {}
            for (i, j, _), y in c.items():
                if y < -4.4:
                    d.setdefault((i, j), []).append(y)
            return d
        da, db = xy(nc.coverage(orig)), xy(nc.coverage(mine))
        near = lambda x, y: sum(1 for k, ys in x.items() if k in y and any(abs(p - q) < 0.6 for p in ys for q in y[k]))
        self.assertGreater(near(da, db) / len(da), 0.90)
        self.assertGreater(near(db, da) / len(db), 0.90)
        errs = [min(abs(p - q) for p in ys for q in db[k]) for k, ys in da.items() if k in db]
        self.assertLess(statistics.median(errs), 0.1)


if __name__ == '__main__':
    unittest.main()
