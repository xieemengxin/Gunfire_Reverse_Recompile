"""读→写逐字节相同。依赖真实游戏文件的用例在 fls 包不可用时 skip。
真实文件来源：游戏目录 mdata*.fls 解包（tools/fls0_repack.py），或把样本放在环境变量 GFMAPS_SAMPLES 指向的目录
（文件名 <地图号>.map3dnavmesh 等）。
"""
import os, sys, glob, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps.navmesh import NavMesh
from gfmaps.pxscene import PxScene, decode_tmesh, decode_convex
from gfmaps.hidepos import HidePos
from gfmaps.flynav import FlyNav

SAMPLES = os.environ.get('GFMAPS_SAMPLES') or os.path.normpath(os.path.join(
    HERE, '..', '..', 'dev', 'build', 'research_map', 'samples'))


def files(ext):
    return sorted(glob.glob(os.path.join(SAMPLES, '*.' + ext)))


class RoundTrip(unittest.TestCase):
    def _rt(self, cls, ext):
        fs = files(ext)
        if not fs:
            self.skipTest('没有样本 *.%s（%s）' % (ext, SAMPLES))
        for p in fs:
            raw = open(p, 'rb').read()
            self.assertEqual(cls.from_bytes(raw).to_bytes(), raw, p)

    def test_navmesh(self): self._rt(NavMesh, 'map3dnavmesh')
    def test_pxsc(self): self._rt(PxScene, 'pxsc')
    def test_hidepos(self): self._rt(HidePos, 'hidepos')
    def test_flynav(self): self._rt(FlyNav, 'flynav')

    def test_pxsc_cooked(self):
        fs = files('pxsc')
        if not fs:
            self.skipTest('没有样本')
        s = PxScene.load(fs[0])
        for v in s.tmesh_prefabs.values():
            vv, tt, info = decode_tmesh(v)
            self.assertEqual(info['midphase'], b'RTRE')
            self.assertTrue(all(i < len(vv) for t in tt for i in t))
        for v in s.convex_prefabs.values():
            vv, ff = decode_convex(v)
            self.assertTrue(all(i < len(vv) for f in ff for i in f))


if __name__ == '__main__':
    unittest.main()
