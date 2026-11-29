import copy
import importlib

import pytest

from test_level import apply, hooks, install_filter, level, moddir, pool, snapshot  # noqa: F401


def ins(game, moddir, k=1, **kw):
    args = dict(slot=None, insert_before=k, id=8100101, weight=50, rooms=[(11, 'lines/a.json'), (9, 'lines/b.json')])
    args.update(kw)
    level(game, moddir, **args)


def conf(game, layer=1):
    return game.wm.CLevelCtrlElement.m_LevelCtrlConf[layer]


def tables(game):
    W = game.wm
    return {'conf': dict(W.CLevelCtrlElement.m_LevelCtrlConf), 'item': W.CLevelCtrlElement.m_ChooseItem,
            'map': W.CLevelCtrlElement.m_LayerAndLevelMap, 'super': W.CMonsterSuperElement.m_SuperConfig,
            'relic': W.CMonsterRelicElement.m_Config, 'conquer': W.CConquerElement.m_Config,
            'regroup': W.CRegroupRelicElement.m_Config, 'bag': W.CBackpackElement.m_Config, 'dice': W.CDiceElement.m_Config,
            'snap': snapshot(game)}


def same(a, b):
    return all(a[k] is b[k] or a[k] == b[k] for k in a if k not in ('snap', 'conf')) and \
        all(a['conf'][k] is b['conf'][k] for k in a['conf']) and a['conf'].keys() == b['conf'].keys() and a['snap'] == b['snap']


def test_insert_before_first_shifts_layer(game, moddir):
    orig = conf(game)
    p1, p2 = orig['CtrlInfo'][1], orig['CtrlInfo'][2]
    ins(game, moddir, 1)
    apply(game)
    c = conf(game)
    assert c['CtrlSize'] == 3 and sorted(c['CtrlInfo']) == [1, 2, 3]
    assert c['CtrlInfo'][2] is p1 and c['CtrlInfo'][3] is p2
    new = c['CtrlInfo'][1]
    assert new['NormalStore'] == (8100101,) and new['MediumStore'] == () and new['LevelChooseWeight'] == {8100101: 50}
    assert new['NormalWeight'] == p1['NormalWeight'] and new['Ratio'] == p1['Ratio']
    assert conf(game, 2) is game.wm.CLevelCtrlElement.m_LevelCtrlConf[2] and conf(game, 2)['CtrlSize'] == 1
    assert game.load.g_LevelConfig[8100101]['map'] == 1110103


def test_slot_keyed_tables_follow(game, moddir):
    ins(game, moddir, 1)
    apply(game)
    c = conf(game)
    grade = c['BaseGrade'][0]
    assert grade[3] == {1: (1, 0), 2: (1, 0), 3: (3, 0)} and grade[4] == {1: (2, 0), 2: (2, 0), 3: (4, 0)}
    assert grade[1] == (0, 0) and grade[2] == (10, 0)
    assert c['MonsterAttAdjust'][0][3] == {1: ['f1'], 2: ['f1'], 3: ['f2']} and c['MonsterAttAdjust'][0][1] == ['h']
    assert c['EliteAttAdjust'][0][3] == {1: ['e1'], 2: ['e1'], 3: ['e2']}
    lc = c['LayerChoose'][1]
    assert lc[10][4] == {1: 0, 2: 10, 3: 20} and lc[10][5] == {1: 0, 2: 1, 3: 1} and lc[10][:4] == (2.0, 1.0, 0, 99)
    assert lc[11][4] == {} and lc[11][5] == {}
    W = game.wm
    assert W.CLevelCtrlElement.m_ChooseItem[1001] == {(1, 1): {'W': 'a'}, (1, 2): {'W': 'a'}, (1, 3): {'W': 'b'}}
    assert W.CLevelCtrlElement.m_ChooseItem[1002] == {(2, 1): {'W': 'c'}}
    assert W.CMonsterSuperElement.m_SuperConfig['Default'][3][1]['LevelConfig'] == {1: {'L': 'one'}, 2: {'L': 'one'}, 3: {'L': 'two'}}
    assert W.CMonsterSuperElement.m_SuperConfig['Default'][3][2]['LevelConfig'] == {1: {'L': 'x'}}
    assert W.CMonsterRelicElement.m_Config['LevelDropLimit'] == {(1, 3): 2, (2, 1): 3} and W.CMonsterRelicElement.m_Config['Other'] == 1
    assert W.CConquerElement.m_Config['PlusLevel'] == {(1, 3): 1, (2, 1): 1}
    assert W.CConquerElement.m_Config['EndlessLevel'] == {(1, 2): 1}
    assert W.CConquerElement.m_Config['LevelMonster'] == {(0, 1, 3): [1], (0, 2, 1): [2]}
    assert W.CRegroupRelicElement.m_Config['ExtLotteryNpc'] == [(1, 3), (2, 1)]
    assert W.CBackpackElement.m_Config['ExtraS7ShopNpc'] == {1: {3: 1}, 2: {1: 1}}
    assert W.CDiceElement.m_Config['ExtraDiceShop'] == {1: {2: 1}, 2: {1: 1}}
    assert W.CLevelCtrlElement.m_LayerAndLevelMap == {(1, 1): (1, 1), (1, 2): (1, 1), (1, 3): (1, 2), (1, 4): (1, 3)}
    cl = W.CLevelCtrlElement
    assert cl.m_LayerAndLevelMap[(1, 3)] == (1, 2)


def test_insert_in_the_middle_and_several(game, moddir):
    ins(game, moddir, 2)
    apply(game)
    c = conf(game)
    assert c['CtrlSize'] == 3 and c['CtrlInfo'][1]['NormalStore'] == (1101177, 1101178)
    assert c['CtrlInfo'][2]['NormalStore'] == (8100101,) and c['CtrlInfo'][3]['NormalStore'] == (1101178,)
    game.gfmod._registry.clear()
    ins(game, moddir, 1, id=8100101)
    ins(game, moddir, 2, id=8100102, rooms=[(2, 'lines/c.json')])
    apply(game)
    c = conf(game)
    assert c['CtrlSize'] == 4
    assert [c['CtrlInfo'][s]['NormalStore'] for s in (1, 2, 3, 4)] == [(8100101,), (1101177, 1101178), (8100102,), (1101178,)]
    assert c['BaseGrade'][0][3] == {1: (1, 0), 2: (1, 0), 3: (3, 0), 4: (3, 0)}
    assert game.wm.CLevelCtrlElement.m_LayerAndLevelMap == {(1, 1): (1, 1), (1, 2): (1, 1), (1, 3): (1, 2), (1, 4): (1, 2), (1, 5): (1, 3)}
    game.gfmod._registry.clear()
    ins(game, moddir, 1, id=8100101)
    ins(game, moddir, 1, id=8100102, rooms=[(2, 'lines/c.json')])
    apply(game)
    c = conf(game)
    assert [c['CtrlInfo'][s]['NormalStore'] for s in (1, 2, 3, 4)] == [(8100101,), (8100102,), (1101177, 1101178), (1101178,)]


def test_slot_levels_use_original_numbering(game, moddir):
    ins(game, moddir, 1)
    level(game, moddir, id=8100102, slot=2, rooms=[(2, 'lines/c.json')], weight=77)
    apply(game)
    c = conf(game)
    assert c['CtrlInfo'][1]['NormalStore'] == (8100101,)
    assert c['CtrlInfo'][3]['NormalStore'] == (1101178, 8100102)        # 原第 2 关的池，现在是第 3 个关序
    assert c['CtrlInfo'][3]['LevelChooseWeight'][8100102] == 77


def test_idempotent_and_restores(game, moddir):
    before = tables(game)
    ins(game, moddir, 1)
    apply(game)
    first = conf(game)
    mid = tables(game)
    apply(game)
    assert conf(game)['CtrlInfo'][2] is first['CtrlInfo'][2] or conf(game)['CtrlInfo'][2] == first['CtrlInfo'][2]
    assert tables(game)['conf'][1]['CtrlSize'] == 3 and mid['conf'][1]['CtrlSize'] == 3
    assert game.wm.CLevelCtrlElement.m_LayerAndLevelMap == {(1, 1): (1, 1), (1, 2): (1, 1), (1, 3): (1, 2), (1, 4): (1, 3)}
    game.gfmod._registry.clear()
    apply(game)
    assert same(tables(game), before)
    assert game.gfmod._insert.g_Shift == {}


def test_report_for_client(game, moddir):
    I = game.gfmod._insert
    assert I.report() == {}                       # 没有插入：回报为空，客户端界面保持原版
    ins(game, moddir, 1)
    apply(game)
    r = I.report()
    assert list(r) == ['1']
    assert r['1']['orig_size'] == 2 and r['1']['size'] == 3 and r['1']['inserted'] == [1]
    assert r['1']['to_orig'] == {'0': 0, '1': 1, '2': 1, '3': 2, '4': 3}      # 新关序 -> 原关序（4 是 Boss 位）
    game.gfmod._registry.clear()
    ins(game, moddir, 1, id=8100101)
    ins(game, moddir, 2, id=8100102, rooms=[(2, 'lines/c.json')])
    apply(game)
    r = I.report()['1']
    assert r['size'] == 4 and r['inserted'] == [1, 3]
    import json
    json.dumps(I.report())                        # 能写进回报 JSON
    game.gfmod._registry.clear()
    apply(game)
    assert I.report() == {}


def test_game_rebuilds_tables_recovers(game, moddir):
    ins(game, moddir, 1)
    apply(game)
    importlib.reload(importlib.import_module('cl_wardata.wm3001'))
    game.wm = importlib.import_module('cl_wardata.wm3001')
    assert conf(game)['CtrlSize'] == 2
    apply(game)
    assert conf(game)['CtrlSize'] == 3 and game.wm.CLevelCtrlElement.m_ChooseItem[1001][(1, 3)] == {'W': 'b'}


@pytest.mark.parametrize('kw, msg', [
    ({'k': 3}, 'no slot'),
    ({'k': 0}, 'no slot'),
    ({'layer': 7, 'id': 8700101}, 'does not exist'),
    ({'id': 8200101}, '2nd digit'),
    ({'id': 8100201}, 'game type 2'),
])
def test_invalid_insert_leaves_nothing(game, moddir, kw, msg):
    before = tables(game)
    ins(game, moddir, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert same(tables(game), before)


def test_late_failure_rolls_back(game, moddir):
    before = tables(game)
    ins(game, moddir, 1)
    reg = game.gfmod._registry

    def boom():
        raise RuntimeError('boom')
    reg.add_finalizer('zzz', boom)
    orig_apply = reg.apply
    # 终结器在 apply 内部清空重建；这里直接让写表之后的步骤出错
    import gfmod._insert as I
    saved = I.set_state
    I.set_state = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom'))
    try:
        with pytest.raises(RuntimeError):
            orig_apply()
    finally:
        I.set_state = saved
    assert same(tables(game), before)
    assert game.gfmod._insert.g_Shift == {}
    apply(game)
    assert conf(game)['CtrlSize'] == 3


def test_api_slot_and_insert_exclusive(game, moddir):
    with pytest.raises(ValueError, match='exactly one'):
        level(game, moddir, slot=1, insert_before=1)
    with pytest.raises(ValueError, match='exactly one'):
        level(game, moddir, slot=None, insert_before=None)
    with pytest.raises(ValueError, match='insert_before'):
        level(game, moddir, slot=None, insert_before=True)


def test_inspect_level_for_insert(game, moddir):
    ins(game, moddir, 1)
    apply(game)
    info = game.gfmod._level.inspect_level(8100101)
    assert info['found'] and info['insert_before'] == 1 and info['inserted_slot'] == 1 and info['ctrl_size'] == 3 and info['in_pool']


# ---- 存档 ----

def saved_level(game, **kw):
    d = {'LevelID': 8100101, 'LayerNum': 1, 'LevelNum': 1, 'layerhide': {1: 0, 2: 1, 3: 2}, 'LevelCount': {3: 1}}
    d.update(kw)
    return d


def test_save_point_uses_original_numbering_and_load_converts_back(game, moddir):
    ins(game, moddir, 1)
    apply(game)
    hooks(game)
    install_filter(game)
    con = importlib.import_module('container.warrecordcon').CWarRecordContainer()
    for new, orig in ((0, 0), (2, 1), (3, 2), (4, 3)):          # 0 = 准备关，4 = Boss 位
        con.DealRecordReport({'FightIndex': new + 10, 'SavedRecord': {'Level': saved_level(game, LevelNum=new, LevelID=1101177)}})
        rec = con.m_Records[new + 10]['Level']
        assert rec['LevelNum'] == orig
        assert rec['layerhide'] == {1: 1, 2: 2}                 # 插入的关序没有原版对应，去掉；其余换回原关序
        assert rec['LevelID'] == 1101177
        assert rec['LevelCount'] == {3: 1}
    con.DealRecordReport({'FightIndex': 1, 'SavedRecord': {'Level': saved_level(game, LevelNum=1, LevelID=8100101)}})
    con.DealRecordReport({'FightIndex': 9, 'SavedRecord': {'Level': saved_level(game, LevelNum=1, LevelID=1101177)}})
    assert 1 not in con.m_Records and 9 not in con.m_Records    # 存档点在插入的关序上：原版里没有这个位置，不写（不记成它沿用的原第 1 关）
    ins_mod = importlib.import_module('gfmod._insert')
    assert ins_mod.level_to_orig(1, 1) is None and ins_mod.slot_template(1, 1) == 1 and ins_mod.level_to_orig(1, 2) == 1
    ctrl = importlib.import_module('cl_warmgr.levelctrl').CLevelCtrlElement()
    ctrl.Load({'LayerNum': 1, 'LevelNum': 2, 'layerhide': {1: 1, 2: 2}, 'LevelID': 1101178})
    assert ctrl.m_Saved['LevelNum'] == 3 and ctrl.m_Saved['layerhide'] == {2: 1, 3: 2}
    ctrl.Load({'LayerNum': 2, 'LevelNum': 1})                     # 没插关序的幕原样
    assert ctrl.m_Saved == {'LayerNum': 2, 'LevelNum': 1}
    ctrl.Load({})
    assert ctrl.m_Saved == {}


def test_without_mod_save_is_untouched(game, moddir):
    install_filter(game)
    hooks(game)
    con = importlib.import_module('container.warrecordcon').CWarRecordContainer()
    d = {'LevelID': 1101177, 'LayerNum': 1, 'LevelNum': 2, 'layerhide': {1: 1}}
    con.DealRecordReport({'FightIndex': 1, 'SavedRecord': {'Level': d}})
    assert con.m_Records[1]['Level'] is d
