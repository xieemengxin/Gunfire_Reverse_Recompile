"""cooking 封装的测试。需要 gfcook.exe（GFMOD_COOK 或 GFMOD_COOK_SSH，见 gfmaps/cook.py），没有则跳过。
判定标准：把原版 1210303.pxsc 里的三角网格按原始三角形顺序重新 cook，结果与原版 cooked 流逐字节相同（PhysX 4.0 + BVH33 + eFORCE_32BIT_INDICES）；
凸包只要求几何一致（输入本身就是凸包顶点，顶点顺序/末位浮点可能不同）。
"""
import gzip
import os
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import cook
from gfmaps.pxscene import PxScene, decode_convex, decode_tmesh


def load():
    with gzip.open(os.path.join(HERE, 'fixtures', '1210303.pxsc.gz'), 'rb') as f:
        return PxScene.from_bytes(f.read())


def original_order(sd):
    verts, tris, info = decode_tmesh(sd)
    remap = info['remap']
    n = (max(remap) + 1) if remap else len(tris)
    orig = [(0, 0, 0)] * n          # cooking 会删退化三角形，空位用退化三角形填回
    for i, t in enumerate(tris):
        orig[remap[i] if remap else i] = t
    return verts, orig


@unittest.skipUnless(cook.available(), 'gfcook 不可用')
class CookTest(unittest.TestCase):
    def test_meshes_byte_identical(self):
        s = load()
        keys = sorted(s.tmesh_prefabs)
        reqs = [('mesh',) + original_order(s.tmesh_prefabs[k]) for k in keys]
        outs = cook.cook_many(reqs)
        bad = [k for k, o in zip(keys, outs) if o != s.tmesh_prefabs[k]]
        self.assertEqual(bad, [])
        self.assertGreater(len(keys), 10)

    def test_convex_geometry_equal(self):
        s = load()
        for k, sd in s.convex_prefabs.items():
            v, f = decode_convex(sd)
            v2, f2 = decode_convex(cook.cook_convex(v))
            r = lambda vs: sorted(tuple(round(c, 4) for c in p) for p in vs)
            self.assertEqual(r(v), r(v2))
            self.assertEqual(len(f), len(f2))

    def test_bad_input_raises(self):
        with self.assertRaises(cook.CookError):
            cook.cook_mesh([(0, 0, 0)], [(0, 0, 0)])


class DiscoveryTest(unittest.TestCase):
    def test_missing_tool_message(self):
        old = {k: os.environ.pop(k, None) for k in ('GFMOD_COOK', 'GFMOD_COOK_SSH')}
        try:
            if sys.platform != 'win32' or not os.path.isfile(cook.DIST):
                with self.assertRaises(cook.CookToolMissing) as cm:
                    cook.command()
                self.assertIn('GFMOD_COOK', str(cm.exception))
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v


if __name__ == '__main__':
    unittest.main()
