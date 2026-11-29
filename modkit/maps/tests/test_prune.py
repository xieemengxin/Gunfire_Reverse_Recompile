"""导航孤岛剔除（navgraph.prune_unreachable / nav.keep_connected_from）与渲染网格（.gfvm）读写的测试。纯 Python，不需要外部工具。"""
import os
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from gfmaps import navgraph, visual
from gfmaps.build_map import MapError, MapSpec, NavQuery, build_map, build_navmesh, verify
from gfmaps.navmesh import NavMesh
from test_navbuild import cover_map


def two_islands():
    """被一道墙隔开的两半（flat 导航）：左半 x<14.4 里有出生点，右半是"孤岛"。"""
    d = cover_map(False)
    d['boxes'].append({'name': 'wall', 'kind': 'wall', 'area': 1, 'center': [14.4, 2, 14.4], 'size': [1, 4, 40]})
    return d


class PruneTest(unittest.TestCase):
    def setUp(self):
        self.spec = MapSpec(two_islands())
        nm, _ = build_navmesh(self.spec)
        self.nm = NavMesh.from_bytes(nm.to_bytes())

    def comps(self, nm):
        polys, adj = navgraph.build_graph(nm)
        return polys, navgraph.components(polys, adj)

    def test_prune_removes_the_other_piece(self):
        polys, comps = self.comps(self.nm)
        self.assertEqual(len(comps), 2)
        rep = navgraph.prune_unreachable(self.nm, [(3.0, 0.0, 3.0)])
        polys2, comps2 = self.comps(self.nm)
        self.assertEqual(len(comps2), 1)
        self.assertEqual(rep['polys_after'], len(polys2))
        for vs in polys2.values():
            self.assertTrue(all(v[0] < 14.4 for v in vs))               # 剩下的全在左半
        self.assertLess(rep['polys_after'], rep['polys_before'])

    def test_result_is_a_valid_map(self):
        navgraph.prune_unreachable(self.nm, [(3.0, 0.0, 3.0)])
        navgraph.drop_orphan_cache_tiles(self.nm)
        raw = self.nm.to_bytes()
        again = NavMesh.from_bytes(raw)
        self.assertEqual(again.to_bytes(), raw)                         # 读写回环
        self.assertEqual(len(again.cache_tiles), len(again.tiles))      # 缓存层与瓦片一一对应
        q = NavQuery(again)
        for ref in q.polys:                                             # 链接对称、指向存在的多边形
            for n in q.neighbors(ref):
                self.assertIn(n, q.polys)
                self.assertIn(ref, set(q.neighbors(n)))
        self.assertEqual(len(q.components()), 1)
        for t in again.tiles:                                           # 压紧后的各段长度一致
            self.assertEqual(len(t.detailMeshes), len(t.polys))
            self.assertEqual(sum(m[3] for m in t.detailMeshes), len(t.detailTris))
            for p in t.polys:
                for i in p[1][:p[4]]:
                    self.assertLess(i, len(t.verts))
                for e in range(p[4]):
                    if p[2][e] and not p[2][e] & 0x8000:
                        self.assertLessEqual(p[2][e], len(t.polys))

    def test_tiles_that_become_empty_are_dropped(self):
        before = len(self.nm.tiles)
        rep = navgraph.prune_unreachable(self.nm, [(3.0, 0.0, 3.0)])
        self.assertLess(len(self.nm.tiles), before)
        self.assertEqual(rep['tiles_after'], len(self.nm.tiles))
        self.assertEqual(len(self.nm.cache_tiles), len(self.nm.tiles))

    def test_seed_off_the_mesh_is_an_error(self):
        with self.assertRaises(ValueError):
            navgraph.prune_unreachable(self.nm, [(200.0, 0.0, 200.0)])

    def test_both_seeds_keep_both_pieces(self):
        _, comps = self.comps(self.nm)
        navgraph.prune_unreachable(self.nm, [(3.0, 0.0, 3.0), (25.0, 0.0, 25.0)])
        self.assertEqual(len(self.comps(self.nm)[1]), 2)


class OptionTest(unittest.TestCase):
    def test_keep_connected_from_is_validated_and_hashed(self):
        d = {'nav': {'mode': 'bake', 'keep_connected_from': [[1, 0, 2]]}, 'boxes': [{'center': [0, -1, 0], 'size': [10, 2, 10]}]}
        a = MapSpec(d)
        self.assertEqual(a.nav_keep_from, [(1.0, 0.0, 2.0)])
        d2 = {'nav': {'mode': 'bake'}, 'boxes': d['boxes']}
        self.assertNotEqual(a.source_hash(), MapSpec(d2).source_hash())
        d3 = {'nav': {'mode': 'bake', 'keep_connected_from': [[1, 0, 3]]}, 'boxes': d['boxes']}
        self.assertNotEqual(a.source_hash(), MapSpec(d3).source_hash())
        for bad in ([], [[1, 2]], 'x'):
            with self.assertRaises(MapError):
                MapSpec({'nav': {'mode': 'bake', 'keep_connected_from': bad}, 'boxes': d['boxes']})
        with self.assertRaises(MapError):                               # 只用于烘焙导航
            MapSpec({'walkable': [{'area': 1, 'rect': [0, 0, 8, 8]}], 'nav': {'keep_connected_from': [[1, 0, 1]]}, 'boxes': d['boxes']})

    def test_hash_unchanged_without_the_option(self):
        """没有这个选项的旧地图指纹不能变（否则入库的预构建文件会"过期"）。"""
        spec = MapSpec(cover_map(False))
        self.assertEqual(len(spec.source_hash()), 64)
        self.assertEqual(spec.nav_keep_from, [])


@unittest.skipUnless(__import__('gfmaps.bake', fromlist=['x']).available(), 'needs the baking tool (see modkit/maps/README.md)')
class BakedIslandTest(unittest.TestCase):
    """真实烘焙：地面 + 一个 4x4x2m 的掩体盒子，盒子顶面被烘成够不到的孤岛；keep_connected_from 把它剔掉。"""

    def desc(self, keep):
        nav = {'mode': 'bake', 'areas': {'99': [0, -1, 0, 20, 5, 20]}}
        if keep:
            nav['keep_connected_from'] = [[2.0, 0.0, 2.0]]
        return {'areas': [1, 99], 'nav': nav, 'boxes': [
            {'name': 'floor', 'area': 1, 'kind': 'floor', 'center': [10, -0.5, 10], 'size': [20, 1, 20]},
            {'name': 'block', 'area': 1, 'kind': 'cover', 'center': [10, 1, 10], 'size': [4, 2, 4]}]}

    def test_island_on_top_of_cover_is_removed(self):
        nm, _ = build_navmesh(MapSpec(self.desc(False)))
        polys, adj = navgraph.build_graph(nm)
        self.assertGreaterEqual(len(navgraph.components(polys, adj)), 2)
        nm2, _ = build_navmesh(MapSpec(self.desc(True)))
        polys2, adj2 = navgraph.build_graph(nm2)
        self.assertEqual(len(navgraph.components(polys2, adj2)), 1)
        self.assertTrue(all(max(v[1] for v in vs) < 1.0 for vs in polys2.values()))     # 没有盒子顶面（y = 2）上的多边形
        self.assertEqual(len(nm2.cache_tiles), len(nm2.tiles))


class VisualTest(unittest.TestCase):
    def test_roundtrip(self):
        pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], np.float32)
        nrm = np.tile(np.array([0, 0, -1], np.float32), (4, 1))
        uv = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], np.float32)
        subs = [('mat_a', np.array([[0, 1, 2]])), ('材质b', np.array([[1, 3, 2]]))]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.gfvm')
            visual.write(p, pos, nrm, uv, subs)
            pos2, nrm2, uv2, subs2 = visual.read(p)
        np.testing.assert_array_equal(pos, pos2); np.testing.assert_array_equal(uv, uv2)
        self.assertEqual([s[0] for s in subs2], ['mat_a', '材质b'])
        np.testing.assert_array_equal(subs2[1][1], [[1, 3, 2]])

    def test_bad_index_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                visual.write(os.path.join(d, 'b.gfvm'), np.zeros((3, 3)), np.zeros((3, 3)), np.zeros((3, 2)), [('m', np.array([[0, 1, 5]]))])


if __name__ == '__main__':
    unittest.main()
