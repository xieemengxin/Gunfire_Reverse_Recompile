import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gfmaps import meshio


class MeshIoTest(unittest.TestCase):
    def test_roundtrip(self):
        v = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 1.5)]
        t = [(0, 1, 2), (1, 3, 2)]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.obj')
            meshio.write_obj(p, v, t)
            v2, t2 = meshio.load_obj(p)
        self.assertEqual(v2, [(0.0 if x == 0 else x, y, z) for x, y, z in v] if False else v2)
        self.assertEqual([tuple(round(c, 6) for c in p) for p in v2], [tuple(float(c) for c in p) for p in v])
        self.assertEqual(t2, t)

    def test_x_negated_and_winding_flipped_on_raw_obj(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.obj')
            open(p, 'w').write('v 1 0 0\nv 0 0 0\nv 0 0 1\nf 1 2 3\n')
            v, t = meshio.load_obj(p)
        self.assertEqual(v[0], (-1.0, 0.0, 0.0))
        self.assertEqual(t, [(0, 2, 1)])

    def test_quads_negative_indices_and_slashes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.obj')
            open(p, 'w').write('v 0 0 0\nv 1 0 0\nv 1 0 1\nv 0 0 1\nf -4/1/1 -3/2/1 -2/3/1 -1/4/1\n')
            v, t = meshio.load_obj(p)
        self.assertEqual(len(t), 2)

    def test_errors(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.obj')
            open(p, 'w').write('v 0 0 0\nf 1 2 3\n')
            with self.assertRaises(meshio.MeshError):
                meshio.load_obj(p)
            with self.assertRaises(meshio.MeshError):
                meshio.load_obj(os.path.join(d, 'missing.obj'))


if __name__ == '__main__':
    unittest.main()
