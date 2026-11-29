"""贴合碰撞提取（gfmaps.fitcol）的测试：纯 Python + numpy。"""
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import fitcol


def box_mesh(x0, x1, y0, y1, z0, z1):
    v = np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    t = []
    for q in quads:
        t += [(q[0], q[1], q[2]), (q[0], q[2], q[3])]
    return v, np.array(t)


def join(*ms):
    V, T, off = [], [], 0
    for v, t in ms:
        V.append(v); T.append(t + off); off += len(v)
    return np.concatenate(V), np.concatenate(T)


def hall():
    """前墙有 2m 门洞的"殿"：左右前墙、后墙、两侧墙，高 3m，屋顶板在 4..5m（悬挑 1m）。"""
    parts = [box_mesh(0, 4, 0, 3, 0, 0.3), box_mesh(6, 10, 0, 3, 0, 0.3),          # 前墙（门洞 x 4..6）
             box_mesh(0, 10, 0, 3, 7.7, 8), box_mesh(0, 0.3, 0, 3, 0, 8), box_mesh(9.7, 10, 0, 3, 0, 8),
             box_mesh(-1, 11, 4, 5, -1, 9)]
    return join(*parts)


class RectsTest(unittest.TestCase):
    def test_merge_covers_exactly(self):
        g = np.zeros((8, 8), bool)
        g[1:6, 1:3] = True; g[1:3, 3:7] = True              # L 形
        rects = fitcol.merge_rects(g)
        cover = np.zeros_like(g)
        for i0, i1, j0, j1 in rects:
            self.assertFalse(cover[i0:i1 + 1, j0:j1 + 1].any())   # 不重叠
            cover[i0:i1 + 1, j0:j1 + 1] = True
        np.testing.assert_array_equal(cover, g)
        self.assertLessEqual(len(rects), 2)

    def test_fill_holes_only_fills_enclosed(self):
        g = np.zeros((7, 7), bool)
        g[1:6, 1:6] = True; g[3, 3] = False                  # 实心块中间一个洞 -> 补上
        self.assertTrue(fitcol.fill_holes(g)[3, 3])
        ring = np.zeros((7, 7), bool)
        ring[1:6, 1:6] = True; ring[2:5, 2:5] = False; ring[3, 1] = False   # 环有缺口（门）-> 里面保持空
        self.assertFalse(fitcol.fill_holes(ring)[3, 3])


class FitBoxesTest(unittest.TestCase):
    def setUp(self):
        self.v, self.t = hall()

    def test_walls_are_solid_door_is_open_roof_is_filled(self):
        boxes = fitcol.fit_parts(self.v, self.t, [dict(y=(0.5, 3.0), cell=0.25), dict(y=(3.0, 4.0), cell=0.25), dict(y=(4.0, None), step=2.0, cell=0.5, fill=True)])
        low = [b for b in boxes if b[1] - b[4] / 2 < 0.1]            # 贴地的盒子
        self.assertTrue(low)

        def hits(x, z, y):                                           # 点是否在某个盒子里
            return any(abs(x - b[0]) < b[3] / 2 and abs(y - b[1]) < b[4] / 2 and abs(z - b[2]) < b[5] / 2 for b in boxes)
        self.assertTrue(hits(2, 1.5 - 1.35, 1.0))                    # 前墙 x 0..4 处（z 0.15）是实的
        self.assertTrue(hits(2, 0.15, 1.0)); self.assertTrue(hits(8, 0.15, 1.0))
        for x in (4.5, 5.0, 5.5):
            self.assertFalse(hits(x, 0.15, 1.0))                     # 门洞里没有碰撞
            self.assertFalse(hits(x, 0.15, 2.0))
        self.assertFalse(hits(5, 4.0, 1.0))                          # 殿内空
        self.assertTrue(hits(5, 4.0, 4.5))                           # 屋顶实心
        self.assertFalse(hits(-0.8, 0.0, 1.0))                       # 屋檐悬挑下面（地面高度）没有看不见的墙
        self.assertTrue(hits(-0.8, 0.0, 4.5))

    def test_bottom_boxes_reach_the_floor(self):
        boxes = fitcol.fit_parts(self.v, self.t, [dict(y=(0.5, 3.0), cell=0.25)])
        self.assertTrue(all(abs(b[1] - b[4] / 2) < 1e-6 for b in boxes))       # 从 y=0 起
        self.assertTrue(all(abs(b[1] + b[4] / 2 - 3.0) < 1e-6 for b in boxes))

    def test_vertical_merge(self):
        v, t = box_mesh(0, 2, 0, 6, 0, 2)
        boxes = fitcol.fit_boxes(v, t, [(0, 2, True), (2, 4, True), (4, 6, True)], cell=0.5)
        self.assertEqual(len(boxes), 1)
        self.assertAlmostEqual(boxes[0][4], 6.0)


class PrismTest(unittest.TestCase):
    def vol(self, V, T):
        V = np.array(V, float)
        return sum(float(np.dot(V[a], np.cross(V[b], V[c]))) / 6 for a, b, c in T)

    def test_cube_prism_is_outward_and_tight(self):
        v, t = box_mesh(0, 2, 0, 3, 0, 2)
        V, T = fitcol.fit_prism_stack(v, t, step=1.0, cell=0.25)
        self.assertGreater(self.vol(V, T), 0)                         # 绕序朝外
        self.assertAlmostEqual(self.vol(V, T), 12.0, delta=4.0)       # 格子保守外扩（最多一格）
        self.assertEqual(len(T) // 12, 1)                             # 三层完全相同 -> 合成一个棱柱（12 个三角形的盒）

    def test_first_layer_is_not_climbable(self):
        """底座第一级高于 agent 的爬升上限 0.5：宝塔式收分的第一个台阶不会被导航当成能爬上去的台阶。"""
        v, t = join(box_mesh(0, 4, 0, 1, 0, 4), box_mesh(1, 3, 1, 3, 1, 3))
        V, T = fitcol.fit_prism_stack(v, t, step=0.3, cell=0.25)
        ys = sorted({round(float(p[1]), 3) for p in V})
        self.assertGreaterEqual(ys[1] - ys[0], 0.6 - 1e-6)

    def test_two_pieces_two_prisms(self):
        v, t = join(box_mesh(0, 1, 0, 2, 0, 1), box_mesh(4, 5, 0, 2, 0, 1))
        V, T = fitcol.fit_prism_stack(v, t, step=2.0, cell=0.25)
        xs = np.array(V)[:, 0]
        self.assertTrue(((xs < 1.6) | (xs > 3.4)).all())              # 两块之间的空隙没有碰撞

    def test_simplify_hull_limits_vertices(self):
        ang = np.linspace(0, 2 * np.pi, 40, endpoint=False)
        h = fitcol.convex_hull([(np.cos(a), np.sin(a)) for a in ang])
        self.assertEqual(len(fitcol.simplify_hull(h, 8)), 8)


if __name__ == '__main__':
    unittest.main()
