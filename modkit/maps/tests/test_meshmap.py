"""map.json 的 meshes / nav.mode / prebuilt：描述校验、pxsc 里的三角网格碰撞体、预构建文件的过期检测，以及（有外部工具时）完整的 cook + 烘焙流程。"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gfmaps import bake, build_map, cook, meshio
from gfmaps.build_map import MapError, MapSpec
from gfmaps.pxscene import PxScene

ROOM = os.path.normpath(os.path.join(HERE, '..', '..', 'examples', 'example_stage', 'maps', 'room'))


def tmp_room():
    d = tempfile.mkdtemp(prefix='gfroom_')
    shutil.copytree(ROOM, os.path.join(d, 'room'), ignore=shutil.ignore_patterns('client'))
    return d, os.path.join(d, 'room')


def desc_of(path):
    with open(os.path.join(path, 'map.json'), encoding='utf-8') as f:
        return json.load(f)


class SpecValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp, self.room = tmp_room()
        self.desc = desc_of(self.room)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_example_spec_loads(self):
        spec = MapSpec(self.desc, self.room)
        self.assertEqual(spec.nav_mode, 'bake')
        self.assertIsNone(spec.floor_y)
        self.assertEqual(len(spec.meshes), 1)
        self.assertEqual(spec.prebuilt, 'logic')
        lo, hi = spec.world_aabb()
        self.assertGreaterEqual(hi[0], 28.2)

    def test_flat_mode_rejects_meshes(self):
        d = dict(self.desc, nav={'mode': 'flat'}, walkable=[{'area': 1, 'rect': [0, 0, 28.8, 28.8], 'y': 0}])
        with self.assertRaises(MapError) as cm:
            MapSpec(d, self.room)
        self.assertIn('bake', str(cm.exception))

    def test_bake_mode_rejects_walkable(self):
        d = dict(self.desc, walkable=[{'area': 1, 'rect': [0, 0, 28.8, 28.8], 'y': 0}])
        with self.assertRaises(MapError):
            MapSpec(d, self.room)

    def test_bad_nav_mode_and_unknown_keys(self):
        for nav in ({'mode': 'magic'}, {'mode': 'bake', 'bogus': 1}):
            with self.assertRaises(MapError):
                MapSpec(dict(self.desc, nav=nav), self.room)

    def test_mesh_path_must_stay_inside(self):
        for f in ('/etc/passwd', '../x.obj', 'a/../../x.obj', ''):
            d = json.loads(json.dumps(self.desc))
            d['meshes'][0]['file'] = f
            with self.assertRaises(MapError):
                MapSpec(d, self.room)

    def test_mesh_area_must_be_declared_and_scale_positive(self):
        d = json.loads(json.dumps(self.desc)); d['meshes'][0]['area'] = 5
        with self.assertRaises(MapError):
            MapSpec(d, self.room)
        d = json.loads(json.dumps(self.desc)); d['meshes'][0]['scale'] = [1, -1, 1]
        with self.assertRaises(MapError):
            MapSpec(d, self.room)

    def test_missing_mesh_file_is_a_map_error(self):
        d = json.loads(json.dumps(self.desc)); d['meshes'][0]['file'] = 'meshes/none.obj'
        spec = MapSpec(d, self.room)
        with self.assertRaises(MapError):
            spec.world_aabb()


class PxscMeshTest(unittest.TestCase):
    def test_mesh_collider_in_pxsc(self):
        spec = MapSpec(desc_of(ROOM), ROOM)
        fake = b'NXS\x01MESH' + b'\x00' * 20
        data = build_map.build_pxsc(spec, 8000101, cooked={'meshes/ramp_platform.obj': fake})
        ps = PxScene.from_bytes(data)
        self.assertEqual(ps.tmesh_prefabs, {1: fake})
        (c,) = [c for a in ps.areas for c in a.colliders if c.kind == 'triangle_meshes']
        self.assertEqual((c.type, c.mode, c.mesh, c.scale, c.position), (5, 1, 1, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)))
        self.assertEqual(data, PxScene.from_bytes(data).to_bytes())


class PrebuiltTest(unittest.TestCase):
    def setUp(self):
        self.tmp, self.room = tmp_room()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_prebuilt_used_without_tools(self):
        spec = MapSpec(desc_of(self.room), self.room)
        files = build_map.build_map(spec, 8000555)             # 换一个地图号：pxsc 内嵌的地图号被改写
        ps = PxScene.from_bytes(files['8000555.pxsc'])
        self.assertEqual(ps.scene_name, '8000555')

    def test_stale_prebuilt_is_rejected(self):
        with open(os.path.join(self.room, 'meshes', 'ramp_platform.obj'), 'a') as f:
            f.write('# edited\n')
        spec = MapSpec(desc_of(self.room), self.room)
        with self.assertRaises(MapError) as cm:
            build_map.build_map(spec, 8000101)
        self.assertIn('out of date', str(cm.exception))

    def test_stale_when_json_changes(self):
        d = desc_of(self.room)
        d['boxes'][5]['center'][0] += 1
        with self.assertRaises(MapError):
            build_map.build_map(MapSpec(d, self.room), 8000101)

    def test_missing_prebuilt_files(self):
        shutil.rmtree(os.path.join(self.room, 'logic'))
        with self.assertRaises(MapError):
            build_map.build_map(MapSpec(desc_of(self.room), self.room), 8000101)

    def test_without_prebuilt_and_tools_error_is_actionable(self):
        d = desc_of(self.room); d.pop('prebuilt')
        old = {k: os.environ.pop(k, None) for k in ('GFMOD_COOK', 'GFMOD_COOK_SSH', 'GFMOD_BAKE_SSH', 'GFMOD_GAME_DIR')}
        try:
            if sys.platform != 'win32':
                with self.assertRaises(MapError) as cm:
                    build_map.build_map(MapSpec(d, self.room), 8000101)
                self.assertIn('GFMOD', str(cm.exception))
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v


@unittest.skipUnless(cook.available() and bake.available(), 'gfcook / RecastTool64 不可用')
class FullPipelineTest(unittest.TestCase):
    def test_regenerated_files_equal_the_committed_prebuilt(self):
        """重新 cook + 烘焙得到的 pxsc / 导航与入库的预构建文件逐字节相同（工具链是确定的）。"""
        spec = MapSpec(desc_of(ROOM), ROOM)
        data = build_map.write_prebuilt(spec, 8000101)
        for name in (build_map.PREBUILT_PXSC, build_map.PREBUILT_NAV, build_map.PREBUILT_META):
            with open(os.path.join(ROOM, 'logic', name), 'rb') as f:
                self.assertEqual(data[name], f.read(), name)


if __name__ == '__main__':
    unittest.main()
