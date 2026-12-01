import copy
import importlib
import json
import os

import pytest

from test_boot import add_mods, session


@pytest.fixture
def moddir(tmp_path):
    d = tmp_path / 'alpha'
    (d / 'lines').mkdir(parents=True)
    for name, area in (('a', 11), ('b', 9), ('c', 2)):
        (d / 'lines' / (name + '.json')).write_text(json.dumps({'area': area, 'monsterspawn': {}, 'SpawnRule': [], 'tag': name}))
    (d / 'info.json').write_text(json.dumps({'Difficult': 7, 'SpawnRule': [{'Action': [{'func': 1, 'param': [5]}], 'Cond': {}}]}))
    return str(d)


def level(game, moddir, **kw):
    args = dict(id=8100101, map=1110103, rooms=[(11, 'lines/a.json'), (9, 'lines/b.json')], layer=1, slot=1)
    args.update(kw)
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': moddir}])
    ns = {'__name__': 'gfmods.alpha.stages', 'level': game.gfmod.level}
    exec('level(**args)', ns, {'args': args})


def apply(game):
    return game.gfmod._registry.apply()


def hooks(game):
    importlib.import_module('gfmod._hooks').reinstall()


def pool(game, layer=1, slot=1):
    return game.wm.CLevelCtrlElement.m_LevelCtrlConf[layer]['CtrlInfo'][slot]


def snapshot(game):
    L = game.load
    C = game.wm.CLevelCtrlElement
    return {'conf': dict(L.g_LevelConfig), 'm2l': {k: list(v) for k, v in L.g_Map2Level.items()},
            'ctrl': C.m_LevelCtrlConf, 'pools': {(l, s): p for l, d in C.m_LevelCtrlConf.items() for s, p in d['CtrlInfo'].items()}}


def test_apply_registers_everywhere(game, moddir):
    level(game, moddir, weight=77)
    assert apply(game) == [8100101]
    L = game.load
    conf = L.g_LevelConfig[8100101]
    assert conf['map'] == 1110103 and conf['topology'] == [[11, 9]] and 'roundfilter' not in conf
    names = {a: list(v) for a, v in conf['arealine'].items()}
    assert names == {11: ['gfmod_alpha_lines_a'], 9: ['gfmod_alpha_lines_b'], 99: []}      # 99 沿用 like 关的占位区域
    assert conf['arealine'][11] == {'gfmod_alpha_lines_a': 100}
    assert 8100101 in L.g_Map2Level[1110103] and 1101177 in L.g_Map2Level[1110103]
    p = pool(game)
    assert p['NormalStore'] == (1101177, 1101178, 8100101)
    assert p['LevelChooseWeight'][8100101] == 77 and p['LevelChooseWeight'][1101177] == 10
    assert p['NormalFilter'][8100101] == {'PlayerCnt': 0, 'RoundInfo': {}, 'UnSpawnRuleInfo': [], 'ChooseAction': None}
    assert pool(game, 1, 2)['NormalStore'] == (1101178,)
    assert 8100101 not in game.wm.CLevelCtrlElement.m_LevelCtrlConf[2]['CtrlInfo'][1]['NormalStore']


def test_like_auto_pick_prefers_matching_areas(game, moddir):
    level(game, moddir, rooms=[(2, 'lines/c.json')])
    apply(game)
    assert game.gfmod._level.g_Own[8100101]['like'] == 1101178
    game.gfmod._registry.clear()
    level(game, moddir, like=1101178, rooms=[(2, 'lines/c.json')])
    apply(game)
    assert game.gfmod._level.g_Own[8100101]['like'] == 1101178


def test_lines_and_info_reach_the_game(game, moddir):
    level(game, moddir)
    apply(game)
    hooks(game)
    L = game.load
    data = L.GetLevelConfData(8100101)
    assert data['line']['gfmod_alpha_lines_a']['tag'] == 'a' and data['line']['gfmod_alpha_lines_b']['tag'] == 'b'
    assert data['level']['Difficult'] == 1 and data['level']['arealine'][9] == {'gfmod_alpha_lines_b': 100}
    assert data['level']['SpawnRule'][0]['Action'][0]['param'] == (1, 2)       # like 关的 levelinfo，变换过一次
    # 原版关不受影响
    orig = L.GetLevelConfData(1101178)
    assert orig['level']['arealine'] == {2: {'2_a': 100}, 99: {}}


def test_info_file_replaces_like_record(game, moddir):
    level(game, moddir, info='info.json')
    apply(game)
    hooks(game)
    data = game.load.GetLevelConfData(8100101)
    assert data['level']['Difficult'] == 7 and data['level']['SpawnRule'][0]['Action'][0]['param'] == (5,)


def test_release_and_reload_map_keep_mod_lines(game, moddir):
    level(game, moddir)
    apply(game)
    hooks(game)
    L = game.load
    L.GetLevelConfData(8100101)
    L.ReleaseLevelConfig(8100101)            # g_AutoDelMapRes：整张地图的配置被丢掉
    assert 1110103 not in L.g_MapConfig
    data = L.GetLevelConfData(8100101)
    assert data['line']['gfmod_alpha_lines_a']['tag'] == 'a'
    assert data['level']['SpawnRule'][0]['Action'][0]['param'] == (1, 2)
    L.ReloadMap(1110103)                      # 整表重建 g_LevelConfig / g_Map2Level
    assert 8100101 in L.g_LevelConfig and 8100101 in L.g_Map2Level[1110103]
    L.GetLevelConfData(8100101)
    L.ReloadLine(1110103, 'gfmod_alpha_lines_a')
    assert L.g_MapConfig[1110103]['line']['gfmod_alpha_lines_a']['tag'] == 'a'


def test_init_rebuild_restores(game, moddir):
    level(game, moddir)
    apply(game)
    hooks(game)
    game.load.Init()
    assert 8100101 in game.load.g_LevelConfig and 8100101 in game.load.g_Map2Level[1110103]
    assert game.load.GetLevelConfData(8100101)['line']['gfmod_alpha_lines_b']['tag'] == 'b'
    assert 8100101 in pool(game)['NormalStore']


def test_apply_twice_stable(game, moddir):
    level(game, moddir)
    apply(game)
    first = pool(game)
    apply(game)
    assert pool(game) == first and pool(game)['NormalStore'] == (1101177, 1101178, 8100101)
    assert game.load.g_Map2Level[1110103].count(8100101) == 1


def test_game_rebuilds_pools_recovers(game, moddir):
    level(game, moddir)
    apply(game)
    C = game.wm.CLevelCtrlElement
    fresh = importlib.reload(importlib.import_module('cl_wardata.wm3001')).CLevelCtrlElement
    assert 8100101 not in fresh.m_LevelCtrlConf[1]['CtrlInfo'][1]['NormalStore']
    game.wm = importlib.import_module('cl_wardata.wm3001')
    apply(game)
    assert 8100101 in pool(game)['NormalStore'] and pool(game)['NormalStore'].count(8100101) == 1


def test_exclusive_pool(game, moddir):
    level(game, moddir, exclusive=True)
    apply(game)
    p = pool(game)
    assert p['NormalStore'] == (8100101,) and p['MediumStore'] == () and p['HardStore'] == ()
    assert pool(game, 1, 2)['NormalStore'] == (1101178,)           # 别的池不受影响


def test_two_exclusive_levels_share_pool(game, moddir):
    level(game, moddir, exclusive=True)
    level(game, moddir, id=8100102, exclusive=True, rooms=[(2, 'lines/c.json')])
    apply(game)
    assert pool(game)['NormalStore'] == (8100101, 8100102)


def test_exclusive_and_normal_mix_rejected(game, moddir):
    snap = snapshot(game)
    level(game, moddir, exclusive=True)
    level(game, moddir, id=8100102, rooms=[(2, 'lines/c.json')])
    with pytest.raises(ValueError, match='exclusive'):
        apply(game)
    assert snapshot(game) == snap


def test_removing_the_declaration_restores_pool(game, moddir):
    orig_pool = pool(game)
    snap = snapshot(game)
    level(game, moddir, exclusive=True)
    apply(game)
    assert pool(game) is not orig_pool
    game.gfmod._registry.clear()
    apply(game)
    assert pool(game) is orig_pool
    assert game.load.g_LevelConfig == snap['conf'] and 8100101 not in game.load.g_Map2Level[1110103]
    assert snapshot(game)['pools'] == snap['pools']


@pytest.mark.parametrize('kw, msg', [
    ({'id': 7100101}, 'out of range'),
    ({'id': 9100101}, 'out of range'),
    ({'id': 8200101}, '2nd digit'),
    ({'id': 1101177}, 'out of range'),
    ({'map': 4040404}, 'does not exist'),
    ({'slot': 9}, 'no slot'),
    ({'layer': 7, 'id': 8700101}, 'does not exist'),
    ({'id': 8100201}, 'game type 2'),
    ({'rooms': [(11, 'lines/missing.json')]}, 'cannot read'),
    ({'rooms': [(11, 'lines/b.json')]}, 'area 9'),
    ({'rooms': [(11, '../x.json')]}, 'escapes'),
    ({'rooms': [(11, 'lines/a.json'), (11, 'lines/a.json')]}, 'twice'),
    ({'like': 1201001}, 'not a game level on map'),
    ({'like': 5555555}, 'not a game level on map'),
    ({'topology': [[11, 5]]}, 'area 5'),
    ({'info': 'nope.json'}, 'cannot read'),
])
def test_invalid_level_leaves_nothing(game, moddir, kw, msg):
    snap = snapshot(game)
    level(game, moddir, **kw)
    with pytest.raises(ValueError) as e:
        apply(game)
    assert msg in str(e.value)
    assert snapshot(game) == snap


def test_bad_json_files(game, moddir):
    open(os.path.join(moddir, 'lines', 'bad.json'), 'w').write('{nope')
    open(os.path.join(moddir, 'lines', 'list.json'), 'w').write('[1]')
    for rel, msg in (('lines/bad.json', 'not valid JSON'), ('lines/list.json', 'JSON object')):
        game.gfmod._registry.clear()
        level(game, moddir, rooms=[(11, rel)])
        with pytest.raises(ValueError, match=msg):
            apply(game)


def test_no_mod_dir_in_session(game):
    game.gfmod._registry.clear()
    ns = {'__name__': 'gfmods.alpha.s', 'level': game.gfmod.level}
    exec("level(id=8100101, map=1110103, rooms=[(11, 'a.json')], layer=1, slot=1)", ns)
    with pytest.raises(ValueError, match='no directory'):
        apply(game)


def test_ratio_zero_pool_needs_exclusive(game, moddir):
    C = game.wm.CLevelCtrlElement
    p = dict(pool(game), Ratio=(0, 50, 50))
    C.m_LevelCtrlConf = {**C.m_LevelCtrlConf, 1: {**C.m_LevelCtrlConf[1], 'CtrlInfo': {**C.m_LevelCtrlConf[1]['CtrlInfo'], 1: p}}}
    level(game, moddir)
    with pytest.raises(ValueError, match='never picks normal'):
        apply(game)
    game.gfmod._registry.clear()
    level(game, moddir, exclusive=True)
    apply(game)


def test_level_declaration_api_validation(game, moddir):
    for kw in ({'weight': 0}, {'id': True}, {'rooms': []}, {'rooms': [(1,)]}, {'rooms': [(1, {'a.json': 0})]},
               {'rooms': [('x', 'a.json')]}, {'rooms': [(1, {'a.json': -1})]}):
        with pytest.raises(ValueError):
            level(game, moddir, **kw)
    ns = {'__name__': 'somewhere.else', 'level': game.gfmod.level}
    with pytest.raises(ValueError, match='gfmods'):
        exec("level(id=8100101, map=1, rooms=[(1, 'a.json')], layer=1, slot=1)", ns)
    level(game, moddir)
    with pytest.raises(ValueError, match='duplicate'):
        level(game, moddir)


def test_inspect_level(game, moddir):
    level(game, moddir, weight=33)
    apply(game)
    hooks(game)
    game.load.GetLevelConfData(8100101)
    info = game.gfmod._level.inspect_level(8100101)
    assert info['found'] and info['own'] and info['in_pool'] and info['weight'] == 33 and info['like'] == 1101177
    assert info['in_map2level'] and info['unit_loaded'] and info['has_info']
    assert info['lines_loaded'] == ['gfmod_alpha_lines_a', 'gfmod_alpha_lines_b']
    assert info['layer'] == 1 and info['slot'] == 1
    assert game.gfmod._level.inspect_level(8100199) == {'found': False}


STAGE = '''
from gfmod import level

level(id=8100101, map=1110103, rooms=[(11, 'lines/a.json'), (9, 'lines/b.json')], layer=1, slot=1, exclusive=True)
'''


def test_boot_reports_levels(game, finder_mod, tmp_path, moddir):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'stage.py': STAGE})])
    mods[0]['dir'] = moddir                       # mod 目录里放着线路 JSON
    mods[0]['logic'] = None
    st = game.gfmod._boot(session(mods))
    assert st['ok'] and st['levels'] == [8100101], st['error']
    assert st['inspect_levels']['8100101']['in_pool']
    assert pool(game)['NormalStore'] == (8100101,)
    assert 'gfmod.level' not in st['wraps'] and any(w.endswith('LoadLineResource') for w in st['wraps'])


def test_boot_failure_for_level_touches_nothing(game, finder_mod, tmp_path, moddir):
    snap = snapshot(game)
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'stage.py': STAGE.replace('8100101', '8200101')})])
    mods[0]['dir'] = moddir
    st = game.gfmod._boot(session(mods))
    assert not st['ok'] and '2nd digit' in st['error']
    assert snapshot(game) == snap


# ---- 存档：mod 关 id 不进存档 ----

def install_filter(game):
    importlib.import_module('gfmod._hooks').install_game_hooks()


def test_mod_level_predicate(game, moddir):
    level(game, moddir)
    apply(game)
    sf = importlib.import_module('gfmod._savefilter')
    assert [sf.is_mod_level(x) for x in (8100101, 1101177, 1101178, None, True, '8100101')] == [True, False, False, False, False, False]
    assert not hasattr(sf, 'save_level_id')                      # 不再有"换成 like 关"的换号


def test_save_point_on_mod_level_is_not_written(game, moddir):
    level(game, moddir)
    apply(game)
    install_filter(game)
    con = importlib.import_module('container.warrecordcon').CWarRecordContainer()
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Level': {'LevelID': 1101178, 'LayerNum': 1, 'LevelNum': 0}, 'Hero': {'SID': 1}}})
    old = copy.deepcopy(con.m_Records[2])
    info = {'FightIndex': 2, 'SavedRecord': {'Level': {'LevelID': 8100101, 'LayerNum': 1, 'LevelNum': 1},
                                            'Drop': {'LEVEL': 8100101, 'WP': []}, 'Hero': {'SID': 1}}}
    before = copy.deepcopy(info)
    con.DealRecordReport(info)
    assert con.m_Records[2] == old and info == before            # 上一个存档点原样保留；原对象不动
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Drop': {'LEVEL': 8100101, 'WP': [1]}}})
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Hero': {'SID': 2}}})
    assert con.m_Records[2] == old                               # 那个没写的存档点的部分更新也不写
    con.DealRecordReport({'FightIndex': 4, 'SavedRecord': {'Drop': {'LEVEL': 8100101}}})
    assert 4 not in con.m_Records                                # 部分更新本身带着 mod 关：不写
    con.DealRecordReport({'FightIndex': 4, 'SavedRecord': {'Hero': {'SID': 2}}})
    assert con.m_Records[4] == {'Hero': {'SID': 2}}
    for rec in con.m_Records.values():                           # 存档里没有任何换成原版号的 mod 关
        assert 1101177 not in (rec.get('Level', {}).get('LevelID'), rec.get('Drop', {}).get('LEVEL'))


def level_info(level_id, layer=1, slot=1):
    return {'Report': {'LevelID': level_id, 'LevelType': 1}, 'LayerLv': (layer, slot), 'BaseLayer': layer}


def test_played_levels_drop_mod_levels(game, moddir):
    level(game, moddir)
    apply(game)
    install_filter(game)
    res = importlib.import_module('container.warresultcon').CWarResultContainer()
    res.RecordHistoryLevel(level_info(1101178, slot=2))
    res.UpdateVisit(level_info(1101178, slot=2))
    res.RecordHistoryLevel(level_info(8100101, slot=3))
    res.UpdateVisit(level_info(8100101, slot=3))
    assert res.m_LevelRecord == [1101178] and res.m_MainLevelRecord == {1: {2: 1101178}}
    assert res.m_VisitInfo == (1, 2, 1101178)                    # 到过的最远处停在原版关上，不写成 mod 关 / like 关
    op = importlib.import_module('roomsub.playerop')
    del op.g_Calls[:]
    rep = {'Report': {1: {'LevelID': 8100101, 'x': 1}, 2: {'LevelID': 1101178}}, 'Type': 3}
    op.WarLevelReport(0, 1, 2, rep)
    assert op.g_Calls[0][1] is rep                               # 关卡结束战报不再整体换号：统计照常，只有写关 id 的地方过滤


def test_war_ending_on_mod_level_writes_no_recent_record(game, moddir):
    level(game, moddir)
    apply(game)
    install_filter(game)
    recent = importlib.import_module('container.warresultcon').CRecentWarContainer()
    op = importlib.import_module('roomsub.playerop')
    op.g_EndSinks[:] = [recent.WarReport]
    del op.g_Calls[:]
    try:
        rep = {'FightIndex': 5, 'Hero': 205, 'Report': {'CurLv': 8100101, 'k': 1}}
        op.WarEndReport(0, 1, 2, rep)
        assert op.g_Calls[0][1]['Report'] == {'CurLv': 8100101, 'k': 1}     # 结算界面看到的是真实的关（客户端有它的 levelconfigdata 行）
        assert 5 not in recent.m_Wars                                        # 近期战绩的 CL 是必填：整条不写，不记成 like 关
        op.WarEndReport(0, 1, 2, {'FightIndex': 6, 'Hero': 205, 'Report': {'CurLv': 1101178}})
        assert recent.m_Wars[6].m_Data['CL'] == 1101178
    finally:
        op.g_EndSinks[:] = []


def test_example_stage_declarations_apply(game):
    """示例 mod 的源码原样执行一遍（目录用打包产物 examples/build/example_stage：线路、地图清单都在里面），用假游戏里同名地图 / 关卡 / 怪物走完登记。"""
    exs = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'examples')
    ex = os.path.join(exs, 'example_stage')
    game.gfmod._registry.set_mod_dirs([{'id': 'example_stage', 'dir': os.path.join(exs, 'build', 'example_stage')}])
    for name in ('monsters', 'stages'):
        with open(os.path.join(ex, 'logic', name + '.py'), encoding='utf-8') as f:
            src = f.read()
        exec(compile(src, name + '.py', 'exec'), {'__name__': 'gfmods.example_stage.' + name})
    assert game.gfmod._registry.apply() == [40011, 8000101, 8100101, 8100102]
    cls = game.cl_wardata.CWarData.m_MonsterData[40011]
    assert cls.m_BaseAttrInfo[1]['HPMax'] == 120000 and cls.m_BaseAttrInfo[1]['MoveSpeed'] == 240 and cls.m_RunSpeedUpMul == 12000 and cls.m_DataSID == 40011
    assert game.pc.g_MonsterFlaw[40011][importlib.import_module('cl_commondefines').FLAW_SIZE] == 80 and 40011 in game.pc.g_MonsterFlawRange[45]   # 声明的破绽
    assert game.cl_wardata.CWarData().GetMonsterData(40011).m_Shape == 50011 and game.cl_modeldefine.GetModelDefine(50011, 'Physx') == game.cl_modeldefine.GetModelDefine(2101, 'Physx')
    # 试炼房间插在第 1 幕第 1 关之前：关序整体后移，原第 1 关的池（含 8100101，权重 10 与原版关相同）变成第 2 个关序
    c = game.wm.CLevelCtrlElement.m_LevelCtrlConf[1]
    assert c['CtrlSize'] == 3 and c['CtrlInfo'][1]['NormalStore'] == (8100102,)
    assert 8100101 in c['CtrlInfo'][2]['NormalStore'] and c['CtrlInfo'][2]['LevelChooseWeight'][8100101] == 10
    assert 1101177 in c['CtrlInfo'][2]['NormalStore']
    assert game.load.g_LevelConfig[8100101]['topology'] == [[11, 9]]
    hooks(game)
    data = game.load.GetLevelConfData(8100101)
    spawns = data['line']['gfmod_example_stage_levels_9_1100001']['monsterspawn']
    sids = {ai['MonsterSID'] for e in spawns for b, ai in e['CustomAI'].items() if b == '2101'}
    assert sids == {40011}
    room = game.load.GetLevelConfData(8100102)
    assert game.load.g_LevelConfig[8100102]['map'] == 8000101 and sorted(game.load.g_LevelConfig[8100102]['arealine']) == [1, 99]
    spawn = room['line']['gfmod_example_stage_levels_room']['monsterspawn']
    assert {ai['MonsterSID'] for e in spawn for ai in e['CustomAI'].values()} == {40011}
    assert room['map']['newconfig'] == 1
