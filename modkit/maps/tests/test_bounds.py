"""逻辑层"安全盒"（pxsc 区域包围盒）的计算：缺省余量、显式 bounds、校验错误、写进 pxsc 的值、示例地图的预构建文件。"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import build_map
from gfmaps.pxscene import PxScene

EXAMPLES = os.path.normpath(os.path.join(HERE, '..', '..', 'examples'))


def desc(**extra):
    d = {'boxes': build_map.room([0, 0, 28, 28], wall_height=4.0, wall_thickness=1.0),
         'walkable': [{'area': 1, 'rect': [1, 1, 27, 27]}], 'areas': [1]}
    d.update(extra)
    return d


def spec(**extra):
    return build_map.MapSpec(desc(**extra))


class BoundsTest(unittest.TestCase):
    def test_default_top_margin(self):
        s = spec()
        lo, hi = s.world_aabb()
        blo, bhi = s.safe_box()
        self.assertEqual(blo, (lo[0] - 1, lo[1] - 1, lo[2] - 1))
        self.assertEqual((bhi[0], bhi[2]), (hi[0] + 1, hi[2] + 1))
        self.assertEqual(bhi[1], hi[1] + 30.0)
        self.assertGreaterEqual(build_map.DEFAULT_TOP_MARGIN, 20.0)

    def test_explicit_bounds(self):
        s = spec(bounds={'margin': 3, 'top_margin': 12, 'bottom_margin': 0})
        lo, hi = s.world_aabb()
        blo, bhi = s.safe_box()
        self.assertEqual(blo, (lo[0] - 3, lo[1], lo[2] - 3))
        self.assertEqual(bhi, (hi[0] + 3, hi[1] + 12, hi[2] + 3))
        s = spec(bounds={'top': 99.5})
        self.assertEqual(s.safe_box()[1][1], 99.5)
        s = spec(bounds={'margin': 0.0})
        self.assertEqual(s.safe_box()[0][0], s.world_aabb()[0][0])

    def test_errors(self):
        for b, msg in (({'top': 1.0}, 'below the highest geometry'), ({'top': 50, 'top_margin': 5}, 'mutually exclusive'),
                       ({'margin': -1}, '>= 0'), ({'top_margin': True}, 'finite number'), ({'margin': 'x'}, 'finite number'),
                       ({'height': 3}, 'unknown keys'), ([1], 'must be an object'), ({'margin': float('inf')}, 'finite number')):
            with self.assertRaises(build_map.MapError) as e:
                spec(bounds=b)
            self.assertIn(msg, str(e.exception))

    def test_hash_covers_bounds(self):
        self.assertNotEqual(spec().source_hash(), spec(bounds={'top_margin': 5}).source_hash())
        self.assertEqual(spec().source_hash(), spec(bounds={'top_margin': 30}).source_hash())

    def test_pxsc_area_bounds_match(self):
        s = spec(bounds={'top_margin': 25})
        px = PxScene.from_bytes(build_map.build_pxsc(s, 8000999, cooked={}))
        lo, hi = s.safe_box()
        for a in px.areas:
            self.assertEqual([round(x, 3) for x in a.bounds[0]], [round(x, 3) for x in lo])
            self.assertEqual([round(x, 3) for x in a.bounds[1]], [round(x, 3) for x in hi])

    def test_examples_prebuilt_boxes(self):
        for rel, scale in (('example_stage/maps/room', 'room'), ('example_temple/maps/temple', 'temple')):
            root = os.path.join(EXAMPLES, rel)
            with open(os.path.join(root, 'map.json'), encoding='utf-8') as f:
                s = build_map.MapSpec(json.load(f), root)
            px = PxScene.load(os.path.join(root, 'logic', 'map.pxsc'))
            lo, hi = s.safe_box()
            top = max(a.bounds[1][1] for a in px.areas)
            self.assertAlmostEqual(top, hi[1], places=2, msg=scale)
            self.assertGreaterEqual(top - s.world_aabb()[1][1], 20.0, scale)


if __name__ == '__main__':
    unittest.main()
