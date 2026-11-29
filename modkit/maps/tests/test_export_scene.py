"""Unity 场景导出（GFModMapExport.SelfTest 在 Windows 上的 Unity 2018.4 里导出的 fixtures/export_scene）能被地图描述读回，
几何与场景里搭的一致（网格的世界包围盒按 Unity 的变换算：父节点偏移、旋转、缩放；球 / 胶囊用内置网格 + 缩放近似）。"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps.build_map import MapSpec

D = os.path.join(HERE, 'fixtures', 'export_scene')


def aabb(vs):
    return [min(v[i] for v in vs) for i in range(3)], [max(v[i] for v in vs) for i in range(3)]


class ExportSceneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(D, 'map.json'), encoding='utf-8') as f:
            cls.desc = json.load(f)
        cls.spec = MapSpec(cls.desc, D)

    def test_counts_and_modes(self):
        self.assertEqual(sorted((b.name, b.mode) for b in self.spec.boxes), [('airwall', 'AIRWALL'), ('floor_main', 'BLOCK')])
        self.assertEqual(sorted(m.name for m in self.spec.meshes), ['ball', 'pillar', 'ramp'])      # 触发器没有导出
        self.assertEqual(self.spec.nav_mode, 'bake')

    def test_floor_box_world_values(self):
        b = next(b for b in self.spec.boxes if b.name == 'floor_main')
        self.assertEqual((b.center, b.size), ((10.0, -0.5, 0.0), (20.0, 1.0, 20.0)))

    def test_ramp_world_bounds(self):
        m = next(m for m in self.spec.meshes if m.name == 'ramp')
        lo, hi = aabb(m.world_geometry()[0])
        # 局部 x∈[15,28.2] y∈[0,2] z∈[1,5]，缩放 2，绕 Y 转 90°（x→-z、z→x），位置 (11,0,2)
        for got, want in zip(lo + hi, [13, 0, -54.4, 21, 4, -28]):
            self.assertAlmostEqual(got, want, delta=1e-3)

    def test_sphere_and_capsule_approximations(self):
        ball = next(m for m in self.spec.meshes if m.name == 'ball')
        lo, hi = aabb(ball.world_geometry()[0])
        self.assertAlmostEqual(hi[0] - lo[0], 3.0, delta=0.05)           # 半径 1.5
        pillar = next(m for m in self.spec.meshes if m.name == 'pillar')
        lo, hi = aabb(pillar.world_geometry()[0])
        self.assertAlmostEqual(hi[1] - lo[1], 4.0, delta=0.05)           # 高 4
        self.assertAlmostEqual(hi[0] - lo[0], 1.0, delta=0.05)           # 直径 1


if __name__ == '__main__':
    unittest.main()
