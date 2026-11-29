"""示例地图（examples/example_stage/maps/room）的产物自检——只用入库的预构建文件，不需要外部工具：
pxsc / 导航能被解析器读回；导航多边形贴合碰撞面（顶点到最近碰撞面的竖直距离）；从出生点到高台上的刷怪点在导航网格上连通。"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import build_map, navgraph
from gfmaps.navmesh import NavMesh
from gfmaps.pxscene import PxScene, MODE_NAMES, decode_tmesh

ROOM = os.path.normpath(os.path.join(HERE, '..', '..', 'examples', 'example_stage', 'maps', 'room'))
ID = 8000101


def load():
    import json
    with open(os.path.join(ROOM, 'map.json'), encoding='utf-8') as f:
        desc = json.load(f)
    spec = build_map.MapSpec(desc, ROOM)
    files = build_map.build_map(spec, ID)
    return spec, files


class ExampleRoomTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.files = load()
        cls.nm = NavMesh.from_bytes(cls.files['%d.map3dnavmesh' % ID])
        cls.px = PxScene.from_bytes(cls.files['%d.pxsc' % ID])

    def test_pxsc_has_mesh_collider(self):
        kinds = [c.kind for a in self.px.areas for c in a.colliders]
        self.assertEqual(kinds.count('triangle_meshes'), 1)
        self.assertEqual(kinds.count('boxes'), 8)
        self.assertEqual(self.px.scene_name, str(ID))
        (sd,) = self.px.tmesh_prefabs.values()
        v, t, info = decode_tmesh(sd)
        self.assertEqual((info['version'], info['flags']), (15, 2))
        self.assertEqual(len(v), 8)

    def test_nav_polygons_sit_on_collision_surfaces(self):
        verts, tris = [], []
        for a, V, T in build_map.collision_blocks(self.spec):
            b = len(verts); verts += V; tris += [(b + i, b + j, b + k) for i, j, k in T]
        gaps = navgraph.surface_gaps(self.nm, verts, tris)
        self.assertTrue(gaps)
        self.assertEqual([g for g in gaps if g is None], [])
        self.assertLess(max(gaps), 0.25)          # 体素 0.1m：烘焙的高度与表面差不超过两个体素

    def test_spawn_connected_to_platform(self):
        polys, adj = navgraph.build_graph(self.nm)
        spawn = navgraph.find_poly(polys, 5.0, 0.0, 5.0)
        top = navgraph.find_poly(polys, 25.0, 2.0, 3.0)
        ramp = navgraph.find_poly(polys, 18.0, 1.0, 3.0)
        self.assertIsNotNone(spawn); self.assertIsNotNone(top); self.assertIsNotNone(ramp)
        comp = next(c for c in navgraph.components(polys, adj) if spawn[0] in c)
        self.assertIn(top[0], comp)
        self.assertIn(ramp[0], comp)

    def test_platform_height_is_on_navmesh(self):
        polys, _ = navgraph.build_graph(self.nm)
        k, dy = navgraph.find_poly(polys, 25.0, 2.0, 3.0)
        vs = polys[k]
        self.assertAlmostEqual(sum(v[1] for v in vs) / len(vs), 2.0, delta=0.15)


if __name__ == '__main__':
    unittest.main()
