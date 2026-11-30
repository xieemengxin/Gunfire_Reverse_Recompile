"""map.json 顶层键只有 build_map.MAP_KEYS 一份：MapSpec 读到的每个键都要在表里（漏了的话 SDK 会把合法的 map.json 当成不认识的键拒收）。"""
import ast
import inspect
import textwrap

from gfmaps import build_map


def _const(n):
    return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None


def _keys_read_by_mapspec():
    tree = ast.parse(textwrap.dedent(inspect.getsource(build_map.MapSpec.__init__)))
    keys = set()
    for n in ast.walk(tree):
        # d.get('键') / d['键']（d 是 map.json 的顶层对象）
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'get' and \
                isinstance(n.func.value, ast.Name) and n.func.value.id == 'd' and n.args and _const(n.args[0]):
            keys.add(_const(n.args[0]))
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == 'd':
            sl = n.slice if isinstance(n.slice, ast.Constant) else getattr(n.slice, 'value', None)
            if sl is not None and _const(sl):
                keys.add(_const(sl))
    return keys


def test_mapspec_keys_are_in_map_keys():
    keys = _keys_read_by_mapspec()
    assert {'boxes', 'meshes', 'walkable', 'bounds', 'nav', 'prebuilt', 'areas'} <= keys
    assert keys <= set(build_map.MAP_KEYS), sorted(keys - set(build_map.MAP_KEYS))


def test_map_keys_unique():
    assert len(set(build_map.MAP_KEYS)) == len(build_map.MAP_KEYS)
