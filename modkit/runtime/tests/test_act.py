import importlib

import pytest

from test_level import apply, hooks, install_filter, level, moddir, snapshot  # noqa: F401
from test_insert import ins, tables, same  # noqa: F401


def act(game, mod='alpha', **kw):
    args = dict(id='trial', after=1, like=1, hall=1100001, slots=[[8100103], [(8100102, 7), 1101177]], boss=1101177)
    args.update(kw)
    ns = {'__name__': 'gfmods.%s.acts' % mod, 'act': game.gfmod.act}
    exec('act(**args)', ns, {'args': args})


def free_levels(game, moddir):
    level(game, moddir, id=8100103, layer=None, slot=None, rooms=[(11, 'lines/a.json'), (9, 'lines/b.json')])
    level(game, moddir, id=8100102, layer=None, slot=None, rooms=[(2, 'lines/c.json')])


def conf(game):
    return game.wm.CLevelCtrlElement.m_LevelCtrlConf


def test_act_after_first(game, moddir):
    orig = dict(conf(game))
    free_levels(game, moddir)
    act(game, grade_offset=3)
    apply(game)
    c = conf(game)
    assert sorted(c) == [1, 2, 3] and c[1] is orig[1] and c[3] is orig[2]
    a = c[2]
    assert a['CtrlSize'] == 2 and a['HallInfo'] == 1100001
    assert a['CtrlInfo'][1]['NormalStore'] == (8100103,) and a['CtrlInfo'][2]['NormalStore'] == (8100102, 1101177)
    assert a['CtrlInfo'][2]['LevelChooseWeight'] == {8100102: 7, 1101177: 10}
    assert a['BossInfo']['BossStore'] == {1101177: 10} and a['BossInfo']['BossExtra'] == {1101177: (None, None)}
    bg = a['BaseGrade'][0]
    assert bg[1] == (3, 0) and bg[2] == (13, 0)                       # HALL / BOSS 也加偏移
    assert bg[3] == {1: (4, 0), 2: (6, 0)} and bg[4] == {1: (5, 0), 2: (7, 0)}
    assert a['MonsterAttAdjust'][0][3] == {1: ['f1'], 2: ['f2']} and a['LayerChoose'][1][10][4] == {1: 10, 2: 20}
    assert 8100103 in game.load.g_LevelConfig and game.load.g_LevelConfig[8100103]['map'] == 1110103
    info = game.gfmod._act.inspect_act('trial')
    assert info['found'] and info['layer'] == 2 and info['like'] == 1 and info['layers'] == [1, 2, 3] and info['routes'] == {'3': [1, 2, 3], '4': [1, 2, 3]}


def test_act_at_end_keeps_original_layers(game, moddir):
    orig = dict(conf(game))
    free_levels(game, moddir)
    act(game, after='end', like=2)
    apply(game)
    c = conf(game)
    assert sorted(c) == [1, 2, 3] and c[1] is orig[1] and c[2] is orig[2] and c[3]['CtrlSize'] == 2
    assert c[3]['BaseGrade'][0][3] == {1: (1, 0), 2: (1, 0)}           # like=2 只有 1 个关序，第 2 个取它


def test_layer_keyed_tables_follow(game, moddir):
    free_levels(game, moddir)
    act(game)
    apply(game)
    W = game.wm
    assert W.CLevelCtrlElement.m_ChooseItem[1002] == {(3, 1): {'W': 'c'}} and W.CLevelCtrlElement.m_ChooseItem[1001][(1, 2)] == {'W': 'b'}
    assert W.CMonsterSuperElement.m_SuperConfig['Default'][3] == {1: {'ChooseRatio': 1, 'LevelConfig': {1: {'L': 'one'}, 2: {'L': 'two'}}},
                                                                 3: {'ChooseRatio': 1, 'LevelConfig': {1: {'L': 'x'}}}}
    assert W.CMonsterRelicElement.m_Config['LevelDropLimit'] == {(1, 2): 2, (3, 1): 3}
    assert W.CConquerElement.m_Config['PlusLevel'] == {(1, 2): 1, (3, 1): 1}
    assert W.CRegroupRelicElement.m_Config['ExtLotteryNpc'] == [(1, 2), (3, 1)]
    assert W.CBackpackElement.m_Config['ExtraS7ShopNpc'] == {1: {2: 1}, 3: {1: 1}}
    assert W.CDiceElement.m_Config['ExtraDiceShop'] == {1: {1: 1}, 3: {1: 1}}


def test_base_layer_and_max_layer_hooks(game, moddir):
    free_levels(game, moddir)
    act(game)
    apply(game)
    hooks(game)
    mgr = importlib.import_module('cl_warmgr.mobject').CWarManager()
    assert [mgr.GetBaseLayer(x) for x in (1, 2, 3)] == [1, 1, 2] and mgr.GetMaxLayer() == 3      # 最大层数 3：路线 [1, 2, 3]（原版 1、mod 幕、原版 2）的最后一层
    mgr.m_MaxLayer = 999999
    assert mgr.GetMaxLayer() == 999999


def test_report_for_client(game, moddir):
    A = game.gfmod._act
    assert A.report() == {}                                  # 没有幕：回报为空
    free_levels(game, moddir)
    act(game, name={'English': 'Trial', 'SimpleCN': '试炼之幕'})
    apply(game)
    r = A.report()
    assert r['layer_count'] == 3 and sorted(r['layers']) == ['1', '2', '3']
    assert r['layers']['1'] == {'mod': False, 'orig': 1}
    assert r['layers']['2'] == {'mod': True, 'id': 'trial', 'name': {'English': 'Trial', 'SimpleCN': '试炼之幕'}, 'like': 1, 'orig': 1, 'after': 1}
    assert r['layers']['3'] == {'mod': False, 'orig': 2}     # 被顺延的原版第 2 幕
    import json
    json.dumps(r)
    game.gfmod._registry.clear()
    apply(game)
    assert A.report() == {}


def test_restore_and_idempotent(game, moddir):
    before = tables(game)
    free_levels(game, moddir)
    act(game)
    apply(game)
    apply(game)
    assert sorted(conf(game)) == [1, 2, 3]
    game.gfmod._registry.clear()
    apply(game)
    assert same(tables(game), before) and game.gfmod._act.g_Layout == {}
    hooks(game)
    mgr = importlib.import_module('cl_warmgr.mobject').CWarManager()
    assert mgr.GetBaseLayer(2) == 2 and mgr.GetMaxLayer() == 3


def test_game_rebuilds_tables_recovers(game, moddir):
    free_levels(game, moddir)
    act(game)
    apply(game)
    importlib.reload(importlib.import_module('cl_wardata.wm3001'))
    game.wm = importlib.import_module('cl_wardata.wm3001')
    assert sorted(conf(game)) == [1, 2]
    apply(game)
    assert sorted(conf(game)) == [1, 2, 3]


@pytest.mark.parametrize('kw, msg', [
    ({'like': 9}, 'like layer'),
    ({'after': 9}, 'after layer'),
    ({'after': -1}, 'after must be'),
    ({'slots': []}, 'at least one'),
    ({'slots': [[5555555]]}, 'neither a game level'),
    ({'hall': 5555555}, 'neither a game level'),
    ({'boss': 5555555}, 'neither a game level'),
    ({'slots': [[8100103, 8100201]]}, 'neither a game level'),
])
def test_invalid_act_leaves_nothing(game, moddir, kw, msg):
    free_levels(game, moddir)
    snap = tables(game)
    act(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    snap2 = tables(game)
    assert snap2['conf'].keys() == {1, 2} and all(snap2['conf'][k] is game.wm.CLevelCtrlElement.m_LevelCtrlConf[k] for k in (1, 2))
    assert game.gfmod._act.g_Layout == {}


def test_game_type_not_in_slot_pool(game, moddir):
    level(game, moddir, id=8100203, layer=None, slot=None, rooms=[(2, 'lines/c.json')])
    act(game, slots=[[8100203]])
    with pytest.raises(ValueError, match='game type 2'):
        apply(game)


def test_duplicate_and_api(game, moddir):
    act(game)
    with pytest.raises(ValueError, match='duplicate'):
        act(game)
    with pytest.raises(ValueError, match='integer'):
        act(game, mod='beta', id='x', like='1')
    with pytest.raises(ValueError, match='need layer'):
        level(game, moddir, id=8100104, layer=None, slot=1)
    with pytest.raises(ValueError, match='exactly one'):
        level(game, moddir, id=8100104, layer=1, slot=None)


def test_two_acts_and_order(game, moddir):
    free_levels(game, moddir)
    act(game, id='a1', after=1)
    act(game, mod='beta', id='a2', after=1, slots=[[8100103]])
    act(game, mod='beta', id='a3', after='end')
    apply(game)
    c = conf(game)
    assert sorted(c) == [1, 2, 3, 4, 5] and c[2]['CtrlSize'] == 2 and c[3]['CtrlSize'] == 1 and c[5]['CtrlSize'] == 2
    assert game.gfmod._act.to_orig_layer(4) == 2 and game.gfmod._act.to_new_layer(2) == 4
    hooks(game)
    assert importlib.import_module('cl_warmgr.mobject').CWarManager().GetMaxLayer() == 5        # 假战场只有 2 层：全部 5 层都在最大层数 3 的路线上


def test_act_and_insert_before_coexist(game, moddir):
    free_levels(game, moddir)
    ins(game, moddir, 1, id=8100104)
    act(game)
    apply(game)
    c = conf(game)
    assert c[1]['CtrlSize'] == 3 and c[1]['CtrlInfo'][1]['NormalStore'] == (8100104,) and c[2]['CtrlSize'] == 2 and sorted(c) == [1, 2, 3]
    assert game.wm.CLevelCtrlElement.m_LayerAndLevelMap[(1, 2)] == (1, 1)
    game.gfmod._registry.clear()
    apply(game)
    assert conf(game)[1]['CtrlSize'] == 2 and sorted(conf(game)) == [1, 2]


def test_save_record_and_reports(game, moddir):
    free_levels(game, moddir)
    act(game)
    apply(game)
    hooks(game)
    install_filter(game)
    con = importlib.import_module('container.warrecordcon').CWarRecordContainer()
    con.DealRecordReport({'FightIndex': 1, 'SavedRecord': {'Level': {'LevelID': 1101178, 'LayerNum': 3, 'LevelNum': 1}}})
    assert con.m_Records[1]['Level']['LayerNum'] == 2
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Level': {'LevelID': 8100103, 'LayerNum': 2, 'LevelNum': 1}}})
    assert 2 not in con.m_Records                                   # 在 mod 幕里不写存档点
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Level': {'LevelID': 1101177, 'LayerNum': 2, 'LevelNum': 2}}})
    assert 2 not in con.m_Records                                   # mod 幕里用的原版关也一样：位置是 mod 幕的
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Hero': {'SID': 1}}})
    assert 2 not in con.m_Records                                   # 没写的存档点之后的部分更新也不写
    con.DealRecordReport({'FightIndex': 3, 'SavedRecord': {'Hero': {'SID': 1}}})
    assert con.m_Records[3] == {'Hero': {'SID': 1}}
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Level': {'LevelID': 1101178, 'LayerNum': 3, 'LevelNum': 1}}})
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Hero': {'SID': 1}}})
    assert con.m_Records[2] == {'Hero': {'SID': 1}}               # 回到原版幕写了完整存档点：之后的部分更新照常
    ctrl = importlib.import_module('cl_warmgr.levelctrl').CLevelCtrlElement()
    ctrl.Load({'LayerNum': 2, 'LevelNum': 1})
    assert ctrl.m_Saved['LayerNum'] == 3
    ctrl.Load({'LayerNum': 1, 'LevelNum': 1})
    assert ctrl.m_Saved['LayerNum'] == 1
    op = importlib.import_module('roomsub.playerop')
    del op.g_Calls[:]
    op.WarEndReport(0, 1, 2, {'Report': {'Layer': 3, 'LayerLv': (3, 2), 'k': 1}})
    op.WarEndReport(0, 1, 2, {'Report': {'Layer': 2, 'LayerLv': (2, 2), 'Level': 2}})
    op.WarEndReport(0, 1, 2, {'Report': {'Layer': 1, 'LayerLv': (1, 1)}})
    # 结束在 mod 幕里：不写成"前一幕的 Boss 位"，位置是每局都有的起点（不算进度、不触发按层解锁）
    assert [c[1]['Report'] for c in op.g_Calls] == [{'Layer': 2, 'LayerLv': (2, 2), 'k': 1}, {'Layer': 1, 'LayerLv': (1, 0), 'Level': 0},
                                                   {'Layer': 1, 'LayerLv': (1, 1)}]


def test_war_ending_in_mod_act_writes_no_recent_record(game, moddir):
    free_levels(game, moddir)
    act(game)
    apply(game)
    hooks(game)
    install_filter(game)
    recent = importlib.import_module('container.warresultcon').CRecentWarContainer()
    op = importlib.import_module('roomsub.playerop')
    op.g_EndSinks[:] = [recent.WarReport]
    try:
        recent.LevelReport({'FightIndex': 7, 'Hero': 205, 'Weapon': []})           # 局中已建的那条（未完成）
        op.WarEndReport(0, 1, 2, {'FightIndex': 7, 'Hero': 205, 'Report': {'Layer': 2, 'Level': 1, 'CurLv': 1101177}})
        assert 7 not in recent.m_Wars and recent.m_Removed == [(7, 'gfmod')]
        op.WarEndReport(0, 1, 2, {'FightIndex': 8, 'Hero': 205, 'Report': {'Layer': 3, 'Level': 1, 'CurLv': 1101178}})
        assert recent.m_Wars[8].m_Data['LA'] == 2 and recent.m_Wars[8].m_Data['CL'] == 1101178     # 原版幕照常、换回原版编号
    finally:
        op.g_EndSinks[:] = []


def test_played_levels_in_mod_act_are_not_recorded(game, moddir):
    free_levels(game, moddir)
    act(game)
    apply(game)
    hooks(game)
    install_filter(game)
    res = importlib.import_module('container.warresultcon').CWarResultContainer()
    # mod 幕（层 2）里打的原版关：游戏会按 GetBaseLayer 记成 like 幕（层 1）的位置——不写
    res.RecordHistoryLevel({'Report': {'LevelID': 1101177}, 'LayerLv': (2, 2), 'BaseLayer': 1})
    res.UpdateVisit({'Report': {'LevelID': 1101177}, 'LayerLv': (2, 2)})
    assert res.m_LevelRecord == [] and res.m_MainLevelRecord == {} and res.m_VisitInfo is None
    res.RecordHistoryLevel({'Report': {'LevelID': 1101178}, 'LayerLv': (3, 1), 'BaseLayer': 2})
    assert res.m_LevelRecord == [1101178]


def test_save_untouched_without_acts(game, moddir):
    install_filter(game)
    con = importlib.import_module('container.warrecordcon').CWarRecordContainer()
    d = {'LevelID': 1101178, 'LayerNum': 2, 'LevelNum': 1}
    con.DealRecordReport({'FightIndex': 1, 'SavedRecord': {'Level': d}})
    assert con.m_Records[1]['Level'] is d


def test_boot_reports_acts(game, finder_mod, tmp_path, moddir):
    from test_boot import add_mods, session
    src = ('from gfmod import level, act\n'
           'level(id=8100103, map=1110103, rooms=[(11, "lines/a.json"), (9, "lines/b.json")])\n'
           'act(id="trial", after=1, like=1, hall=1100001, slots=[[8100103]], boss=1101177)\n')
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'acts.py': src})])
    mods[0]['dir'] = moddir
    st = game.gfmod._boot(session(mods))
    assert st['ok'] and st['acts'] == ['trial'] and st['inspect_acts']['trial']['layer'] == 2, st['error']
    assert st['act_layers']['layer_count'] == 3 and st['act_layers']['layers']['2']['mod'] and st['act_layers']['layers']['3']['orig'] == 2


def test_act_before_first_act(game, moddir):
    orig = dict(conf(game))
    free_levels(game, moddir)
    act(game, after=0)
    apply(game)
    c = conf(game)
    assert sorted(c) == [1, 2, 3] and c[2] is orig[1] and c[3] is orig[2] and c[1]['HallInfo'] == 1100001
    assert game.gfmod._act.to_orig_layer(1) == 1 and game.gfmod._act.to_orig_layer(2) == 1 and game.gfmod._act.to_orig_layer(3) == 2
    assert game.gfmod._act.to_new_layer(1) == 2
    rep = game.gfmod._act.report()
    assert rep['layer_count'] == 3 and rep['layers']['1']['mod'] and rep['layers']['1']['like'] == 1 and rep['layers']['1']['after'] == 0
    assert rep['layers']['2'] == {'mod': False, 'orig': 1} and rep['layers']['3'] == {'mod': False, 'orig': 2}
    hooks(game)
    mgr = importlib.import_module('cl_warmgr.mobject').CWarManager()
    assert [mgr.GetBaseLayer(x) for x in (1, 2, 3)] == [1, 1, 2] and mgr.GetMaxLayer() == 3
    W = game.wm
    assert W.CLevelCtrlElement.m_ChooseItem[1001] == {(2, 1): {'W': 'a'}, (2, 2): {'W': 'b'}}


def test_act_first_save_and_reports(game, moddir):
    free_levels(game, moddir)
    act(game, after=0)
    apply(game)
    hooks(game)
    install_filter(game)
    con = importlib.import_module('container.warrecordcon').CWarRecordContainer()
    con.DealRecordReport({'FightIndex': 1, 'SavedRecord': {'Level': {'LevelID': 8100103, 'LayerNum': 1, 'LevelNum': 1}}})
    assert con.m_Records == {}                                      # 开局就在 mod 幕里：不写存档点，也没有旧的存档点可丢
    con.DealRecordReport({'FightIndex': 2, 'SavedRecord': {'Level': {'LevelID': 1101178, 'LayerNum': 3, 'LevelNum': 1}}})
    assert con.m_Records[2]['Level']['LayerNum'] == 2
    op = importlib.import_module('roomsub.playerop')
    del op.g_Calls[:]
    op.WarEndReport(0, 1, 2, {'Report': {'Layer': 1, 'LayerLv': (1, 2), 'Level': 2}})
    assert op.g_Calls[0][1]['Report'] == {'Layer': 1, 'LayerLv': (1, 0), 'Level': 0}      # 起点位置：不算进度、不触发解锁


def test_act_first_with_insert_before_and_end(game, moddir):
    free_levels(game, moddir)
    ins(game, moddir, 1, id=8100104)
    act(game, after=0)
    act(game, mod='beta', id='tail', after='end', slots=[[8100103]])
    apply(game)
    c = conf(game)
    assert sorted(c) == [1, 2, 3, 4] and c[2]['CtrlSize'] == 3 and c[2]['CtrlInfo'][1]['NormalStore'] == (8100104,)
    assert c[1]['CtrlSize'] == 2 and c[4]['CtrlSize'] == 1
    assert game.gfmod._act.g_Layout['acts'][1]['after'] == 0 and game.gfmod._act.g_Layout['acts'][4]['after'] == 'end'


def five_layers(game):
    # 与原版一样 5 层（wm3001.py:661-：1–4 是正常的四幕，5 是无尽的最终层），每层都有 Boss；假战场缺省只有 2 层
    W = game.wm
    c = W.CLevelCtrlElement.m_LevelCtrlConf
    W.CLevelCtrlElement.m_LevelCtrlConf = {
        1: c[1],
        2: W._layer(1, 1200001, {1202001: 10}, {1: W._pool([1201001])}),
        3: W._layer(1, 1300001, {1302001: 10}, {1: W._pool([1301001])}),
        4: W._layer(1, 1400001, {1403001: 10}, {1: W._pool([1401001])}),
        5: W._layer(1, 1500001, {1504001: 10}, {1: W._pool([1501001])}),
    }


def play(game, max_layer, final=False):
    """按 CL levelctrl.py 的推进走一局：每层打到 Boss 关，CheckFinishWar 为真就结束，否则走 GetTransferInfo 给的下一层准备关。返回 (到过的实际层号, 最大层数)。"""
    mgr = importlib.import_module('cl_warmgr.mobject').CWarManager()
    mgr.m_MaxLayer = max_layer
    mgr.m_IsFinalLayer = final
    ctrl = importlib.import_module('cl_warmgr.levelctrl').CLevelCtrlElement(mgr)
    seen = []
    for _ in range(20):
        seen.append(ctrl.m_LayerNum)
        ctrl.m_LevelNum = ctrl.m_LevelCtrlConf[ctrl.m_LayerNum]['CtrlSize'] + 1          # Boss 关
        if ctrl.CheckFinishWar():
            return seen, ctrl.GetMaxLayer()
        [t] = ctrl.GetTransferInfo().values()
        assert t['LevelNum'] == 0 and t['LevelID'] == ctrl.m_LevelCtrlConf[t['LayerNum']]['HallInfo']
        ctrl.m_LayerNum, ctrl.m_LevelNum = t['LayerNum'], 0
    raise AssertionError('war never finished: %r' % seen)


def route(game, seen):
    A = game.gfmod._act
    return ['A' if A.is_mod_layer(n) else 'O%d' % A.to_orig_layer(n) for n in seen]


@pytest.mark.parametrize('after, require_unlocked, max3, max4', [
    # 缺省 require_unlocked=True：前一幕解锁了才进；原版锁着的层（最大层数 3 时的第 4 幕、第 5 层）永远不进
    (0, True, ['A', 'O1', 'O2', 'O3'], ['A', 'O1', 'O2', 'O3', 'O4']),
    (1, True, ['O1', 'A', 'O2', 'O3'], ['O1', 'A', 'O2', 'O3', 'O4']),
    (3, True, ['O1', 'O2', 'O3', 'A'], ['O1', 'O2', 'O3', 'A', 'O4']),
    (4, True, ['O1', 'O2', 'O3'], ['O1', 'O2', 'O3', 'O4', 'A']),
    ('end', True, ['O1', 'O2', 'O3', 'A'], ['O1', 'O2', 'O3', 'O4', 'A']),        # "end" = 玩家可达的最后一幕之后
    # require_unlocked=False：在最大层数之外也能进，但跳过原版锁着的层，不连带解锁
    (4, False, ['O1', 'O2', 'O3', 'A'], ['O1', 'O2', 'O3', 'O4', 'A']),
    ('end', False, ['O1', 'O2', 'O3', 'A'], ['O1', 'O2', 'O3', 'O4', 'A']),
])
def test_act_route_by_max_layer(game, moddir, after, require_unlocked, max3, max4):
    five_layers(game)
    free_levels(game, moddir)
    act(game, after=after, **({} if require_unlocked else {'require_unlocked': False}))      # True 用缺省值
    apply(game)
    hooks(game)
    for iMax, want in ((3, max3), (4, max4)):
        seen, last = play(game, iMax)
        assert route(game, seen) == want, (iMax, seen)
        assert last == seen[-1]                                       # 最大层数 = 这名玩家能走到的最后一层（实际层号）
        assert all(int(r[1:]) <= iMax for r in route(game, seen) if r != 'A')     # 原版锁着的层不进


def test_act_route_without_acts_is_vanilla(game, moddir):
    five_layers(game)
    hooks(game)
    assert route(game, play(game, 3)[0]) == ['O1', 'O2', 'O3'] and route(game, play(game, 4)[0]) == ['O1', 'O2', 'O3', 'O4']


def test_act_route_two_acts_and_final_layer(game, moddir):
    five_layers(game)
    free_levels(game, moddir)
    act(game, id='early', after=1)
    act(game, mod='beta', id='late', after=4, slots=[[8100103]])
    act(game, mod='beta', id='tail', after='end', slots=[[8100103]])
    apply(game)
    hooks(game)
    A = game.gfmod._act
    names = {n: a['id'] for n, a in A.g_Layout['acts'].items()}
    assert sorted(names.values()) == ['early', 'late', 'tail'] and sorted(game.wm.CLevelCtrlElement.m_LevelCtrlConf) == list(range(1, 9))
    # 全局层号表不随玩家变："end" 仍排在原版全部层（含第 5 层）之后；每局按最大层数走自己的那条路线，跳过锁着的原版层
    assert [names.get(n, 'O%d' % A.to_orig_layer(n)) for n in range(1, 9)] == ['O1', 'early', 'O2', 'O3', 'O4', 'late', 'O5', 'tail']
    assert [names.get(n, 'O%d' % A.to_orig_layer(n)) for n in play(game, 3)[0]] == ['O1', 'early', 'O2', 'O3', 'tail']
    assert [names.get(n, 'O%d' % A.to_orig_layer(n)) for n in play(game, 4)[0]] == ['O1', 'early', 'O2', 'O3', 'O4', 'late', 'tail']
    # 无尽的最终层（IsFinalLayer）：m_MaxLayer 由游戏按实际层号设（NpcSetEndlessFinalLayer = 当前层 + 1），平台不改
    mgr = importlib.import_module('cl_warmgr.mobject').CWarManager()
    mgr.m_MaxLayer, mgr.m_IsFinalLayer = 6, True
    assert mgr.GetMaxLayer() == 6
    mgr.m_MaxLayer, mgr.m_IsFinalLayer = 999999, False
    assert mgr.GetMaxLayer() == 999999
    info = A.inspect_act('tail')
    assert info['routes'] == {'3': [1, 2, 3, 4, 8], '4': [1, 2, 3, 4, 5, 6, 8]} and info['require_unlocked'] is True


def test_act_require_unlocked_must_be_bool(game, moddir):
    free_levels(game, moddir)
    with pytest.raises(ValueError, match='require_unlocked'):
        act(game, require_unlocked=1)


def test_layer_choose_without_candidates_is_empty_not_none(game, moddir):
    # 实机：mod 幕里没有关序能出挑战时抽取结果是 None，进第一关时 "in None" 抛错、进不了图
    free_levels(game, moddir)
    act(game)
    apply(game)
    hooks(game)
    o = importlib.import_module('cl_warmgr.levelctrl').CLayerRandomChoose()
    o.OnLayerStart({'layerchallenge': None, 'layerele': {1: 2}}, {}, 1)
    assert o.m_LayerComonChoose == {'layerchallenge': {}, 'layerele': {1: 2}}
    assert o.GetMainLevelChallengeCnt(1) == 0
