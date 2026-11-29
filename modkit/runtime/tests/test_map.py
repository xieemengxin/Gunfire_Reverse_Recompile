import importlib
import json
import os

import pytest

import C_logic  # noqa: F401  由 conftest 把 fakegame 放进路径；每个用例前后模块会被清掉，所以在用例里再 import


def make_map(root, mod, mid=8000101, areas=(1, 99), pack='logic.ab12cd34', info=None, entries=None):
    d = os.path.join(str(root), mod, 'maps', str(mid))
    os.makedirs(d, exist_ok=True)
    man = {'format': 1, 'id': mid, 'areas': list(areas), 'pack': pack, 'like': 1230111, 'mapinfo': 'mapinfo.json',
           'entries': entries if entries is not None else ['%d.pxsc' % mid, '%d.map3dnavmesh' % mid, '%d.hidepos' % mid]}
    with open(os.path.join(d, 'map.json'), 'w') as f:
        json.dump(man, f)
    with open(os.path.join(d, 'mapinfo.json'), 'w') as f:
        json.dump(info if info is not None else {'newconfig': 1, 'eventpos': {'1': [{'Area': 1, 'Pos': [1, 0, 1]}]}}, f)
    with open(os.path.join(d, pack + '.fls'), 'wb') as f:
        f.write(b'FLS0')
    (os.path.join(str(root), mod, 'lines'))
    ld = os.path.join(str(root), mod, 'lines')
    os.makedirs(ld, exist_ok=True)
    with open(os.path.join(ld, 'room.json'), 'w') as f:
        json.dump({'area': 1, 'monsterspawn': {}, 'SpawnRule': [], 'tag': 'room'}, f)
    return d


def declare(game, root, mod='alpha', mid=8000101, level_id=8100102, **kw):
    game.gfmod._registry.set_mod_dirs([{'id': mod, 'dir': os.path.join(str(root), mod)}])
    ns = {'__name__': 'gfmods.%s.stages' % mod, 'game_map': game.gfmod.game_map, 'level': game.gfmod.level}
    src = 'game_map(id=%d, dir="maps/room")\n' % mid
    if level_id:
        args = dict(id=level_id, map=mid, rooms=[(1, 'lines/room.json')], layer=1, slot=1, weight=1000, like=1101177)
        args.update(kw)
        src += 'level(**args)\n'
        exec(src, ns, {'args': args})
    else:
        exec(src, ns)


def apply(game):
    return game.gfmod._registry.apply()


def hooks(game):
    importlib.import_module('gfmod._hooks').reinstall()


def base_table(game):
    d = {'residx.txt': 'data0'}
    for k, v in game.lib_load.DATA[('', 'residx')].items():
        k = k.replace('/', '.')
        d[k.replace('json', 'txt') if 'json' in k else k] = v
    return d


def table():
    return importlib.import_module('C_logic').g_Table


def test_apply_installs_table_and_clears_cache(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    assert apply(game) == [8100102, 8000101] or sorted(apply(game)) == [8000101, 8100102]
    t = table()
    want = dict(base_table(game))
    for e in ('pxsc', 'map3dnavmesh', 'hidepos'):
        want['8000101.' + e] = t['8000101.' + e]
    assert t == want
    rel = t['8000101.pxsc']
    assert rel.endswith('alpha/maps/8000101/logic.ab12cd34') and not rel.endswith('.fls') and not os.path.isabs(rel)
    assert os.path.normpath(os.path.join(os.path.abspath(game.lib_load.g_ResourcePath), rel)) == \
        os.path.join(str(tmp_path), 'alpha', 'maps', '8000101', 'logic.ab12cd34')
    calls = importlib.import_module('C_logic').CALLS
    assert calls[-1] == ('clear', 'map')


def test_apply_is_idempotent(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    apply(game)
    n = len(importlib.import_module('C_logic').CALLS)
    apply(game)
    assert len(importlib.import_module('C_logic').CALLS) == n          # 内容没变：不再动资源包表
    assert '8000101.pxsc' in table()


def test_removing_the_map_restores_the_table(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    apply(game)
    game.gfmod._registry.clear()
    apply(game)
    assert table() == base_table(game)


def test_set_resource_path_again_restores_mod_entries(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    apply(game)
    hooks(game)
    game.lib_load.SetResourcePath('./somewhere')      # 游戏再次调用：整表被重置，钩子把 mod 的条目补回
    t = table()
    assert all(('8000101.' + e) in t for e in ('pxsc', 'map3dnavmesh', 'hidepos'))
    assert {k: v for k, v in t.items() if not k.startswith('8000101.')} == base_table(game)
    assert game.lib_load.SET_RESOURCE_PATH_CALLS == ['./somewhere']


def test_two_mods_two_maps(game, tmp_path):
    make_map(tmp_path, 'alpha', mid=8000101)
    make_map(tmp_path, 'beta', mid=8000102, pack='logic.ffff0000')
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': str(tmp_path / 'alpha')}, {'id': 'beta', 'dir': str(tmp_path / 'beta')}])
    for mod, mid in (('alpha', 8000101), ('beta', 8000102)):
        ns = {'__name__': 'gfmods.%s.m' % mod, 'game_map': game.gfmod.game_map}
        exec('game_map(id=%d, dir="maps/room")' % mid, ns)
    apply(game)
    t = table()
    assert t['8000101.pxsc'].endswith('alpha/maps/8000101/logic.ab12cd34')
    assert t['8000102.hidepos'].endswith('beta/maps/8000102/logic.ffff0000')


def test_level_on_mod_map_reaches_the_game_without_resources(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    apply(game)
    hooks(game)
    L = game.load
    conf = L.g_LevelConfig[8100102]
    assert conf['map'] == 8000101 and conf['topology'] == [[1]] and 'roundfilter' not in conf
    assert {a: sorted(v) for a, v in conf['arealine'].items()} == {1: ['gfmod_alpha_lines_room'], 99: []}     # 99 来自地图的 areas
    assert 8100102 in L.g_Map2Level[8000101]
    d = L.GetLevelConfData(8100102)                  # 真正走一遍关卡读取：mapinfo / levelinfo / 线路都不经过资源包
    assert d['map']['newconfig'] == 1 and d['line']['gfmod_alpha_lines_room']['tag'] == 'room'
    assert d['level']['Difficult'] == 1               # 默认 levelinfo：取自 like 关的记录
    assert 'TriEvt' not in d['level'] and d['level']['SpawnRule'] == []
    # 地图被释放后再读也行
    L.ReleaseLevelConfig(8100102)
    d = L.GetLevelConfData(8100102)
    assert d['map']['newconfig'] == 1
    p = game.wm.CLevelCtrlElement.m_LevelCtrlConf[1]['CtrlInfo'][1]
    assert 8100102 in p['NormalStore'] and p['LevelChooseWeight'][8100102] == 1000


def test_level_on_mod_map_with_explicit_info(game, tmp_path):
    make_map(tmp_path, 'alpha')
    with open(os.path.join(str(tmp_path), 'alpha', 'info.json'), 'w') as f:
        json.dump({'Difficult': 5, 'SpawnRule': []}, f)
    declare(game, tmp_path, info='info.json')
    apply(game)
    hooks(game)
    assert game.load.GetLevelConfData(8100102)['level']['Difficult'] == 5


def test_survives_load_init(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    apply(game)
    hooks(game)
    game.load.Init()
    game.load.LoadBaseResource()
    assert game.load.g_LevelConfig[8100102]['map'] == 8000101
    assert game.load.GetLevelConfData(8100102)['map']['newconfig'] == 1


@pytest.mark.parametrize('mid', [7999999, 9000000, 1110103])
def test_bad_map_id(game, tmp_path, mid):
    make_map(tmp_path, 'alpha', mid=mid)
    declare(game, tmp_path, mid=mid, level_id=None)
    with pytest.raises(ValueError, match='out of range'):
        apply(game)
    assert table() == {} or table() == base_table(game)


def test_missing_manifest_or_pack(game, tmp_path):
    declare(game, tmp_path, level_id=None)
    with pytest.raises(ValueError, match='cannot read'):
        apply(game)
    d = make_map(tmp_path, 'alpha')
    os.remove(os.path.join(d, 'logic.ab12cd34.fls'))
    game.gfmod._registry.clear()
    declare(game, tmp_path, level_id=None)
    with pytest.raises(ValueError, match='does not exist'):
        apply(game)


def test_bad_manifest_entries(game, tmp_path):
    make_map(tmp_path, 'alpha', entries=['8000101.pxsc'])
    declare(game, tmp_path, level_id=None)
    with pytest.raises(ValueError, match='entries'):
        apply(game)


def test_clash_with_game_resource_leaves_original_table(game, tmp_path):
    make_map(tmp_path, 'alpha')
    game.lib_load.DATA[('', 'residx')]['8000101.pxsc'] = 'data9'
    declare(game, tmp_path, level_id=None)
    with pytest.raises(ValueError, match='already exists'):
        apply(game)
    t = table()
    assert t['8000101.pxsc'] == 'data9' and t['residx.txt'] == 'data0' and 'levelconf.txt' in t
    assert game.gfmod._map.g_Installed == {}
    assert game.gfmod._map.g_Maps == {}


def test_level_errors_on_mod_map(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path, like=None)
    with pytest.raises(ValueError, match='like'):
        apply(game)
    game.gfmod._registry.clear()
    declare(game, tmp_path, like=8100102)
    with pytest.raises(ValueError, match='not a game level'):
        apply(game)
    game.gfmod._registry.clear()
    with open(os.path.join(str(tmp_path), 'alpha', 'lines', 'five.json'), 'w') as f:
        json.dump({'area': 5, 'monsterspawn': {}, 'SpawnRule': []}, f)
    declare(game, tmp_path, rooms=[(5, 'lines/five.json')])
    with pytest.raises(ValueError, match='not an area of map'):
        apply(game)
    assert game.gfmod._map.g_Maps == {} and game.gfmod._map.g_Installed == {}


def test_failure_after_install_rolls_back_the_table(game, tmp_path, monkeypatch):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path, level_id=None)
    real = game.gfmod._map.install_resources

    def bad(*a, **k):
        real(*a, **k)            # 表已经装好了，之后才出错（比如后面的收尾函数抛异常）
        raise RuntimeError('boom')
    monkeypatch.setattr(game.gfmod._map, 'install_resources', bad)
    with pytest.raises(RuntimeError):
        apply(game)
    monkeypatch.setattr(game.gfmod._map, 'install_resources', real)
    assert table() == base_table(game)
    assert game.gfmod._map.g_Maps == {} and game.gfmod._map.g_Installed == {}


def test_inspect_map_and_state(game, tmp_path):
    make_map(tmp_path, 'alpha')
    declare(game, tmp_path)
    apply(game)
    st = game.gfmod._registry.state()
    assert st['maps'] == [8000101] and st['levels'] == [8100102]
    i = game.gfmod._map.inspect_map(8000101)
    assert i['found'] and i['installed'] and i['areas'] == [1, 99] and i['mod'] == 'alpha'
    assert i['readable'] == {'pxsc': 4, 'map3dnavmesh': 4, 'hidepos': 4}
    assert game.gfmod._map.inspect_map(1) == {'found': False}


def test_decl_validation(game):
    ns = {'__name__': 'gfmods.alpha.m', 'game_map': game.gfmod.game_map}
    with pytest.raises(ValueError):
        exec('game_map(id="x", dir="maps/room")', ns)
    with pytest.raises(ValueError):
        exec('game_map(id=8000101, dir="")', ns)
    with pytest.raises(ValueError):
        exec('game_map(id=8000101, dir="a")', {'__name__': 'notamod', 'game_map': game.gfmod.game_map})
