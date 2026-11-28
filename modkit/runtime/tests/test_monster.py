import copy
import importlib

import pytest

from test_boot import add_mods, session


def declare_monster(game, sid=40011, base=21013, mod='alpha', attrs=None, config=None, name='Proto'):
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    if config is not None:
        body['Config'] = type('Config', (), dict(config))
    cls = type('Proto%d' % sid, (object,), body)
    return game.gfmod.monster(sid, base, name)(cls)


def apply(game):
    return game.gfmod._registry.apply()


def snapshot(game):
    P, W, top = game.pc, game.cl_wardata.CWarData, importlib.import_module('cl_platformdata')
    for ds in (2101, 2102):
        top.GetMonsterConfig(ds)        # 惰性缓存先暖好：只比较 mod 造成的变化
    P.GetMonsterFlaw()
    return {
        'monster_data': dict(W.m_MonsterData), 'bmm': {k: list(v) for k, v in W.m_BaseMonsterMap.items()},
        'excl': dict(W.m_MonsterExcludePassive), 'cfg': tuple(P.g_MonsterConfigModule),
        'cache': dict(top.g_MonsterConfigModule), 'cls': dict(P.g_MonsterAttrClassify),
        'ranges': {k: list(v) for k, v in P.g_MonsterFlawRange.items()}, 'weak': list(P.g_WeaknessFlawMonster),
        'immune': list(P.g_ImmuneExecuteMonster), 'flaw': dict(P.g_MonsterFlaw),
    }


def war(game):
    return game.cl_wardata.CWarData()


def test_apply_monster(game):
    declare_monster(game, attrs={'m_RunSpeedUpMul': 8000, 'm_BaseAttrInfo': {1: {'HPMax': 9999}}},
                    config={'m_PerformList': (38011, 9002)})
    assert apply(game) == [40011]
    cls = war(game).GetMonsterData(40011)
    base = war(game).GetMonsterData(21013)
    assert cls is not base and issubclass(cls, base)
    assert cls.m_SID == 40011 and cls.m_DataSID == 4001 and cls.m_Name == 'Proto'
    assert cls.m_RunSpeedUpMul == 8000 and base.m_RunSpeedUpMul == 5000
    assert cls.m_BaseAttrInfo == {1: {'HPMax': 9999, 'MoveSpeed': 100}}
    assert base.m_BaseAttrInfo == {1: {'HPMax': 1000, 'MoveSpeed': 100}}
    tpl = importlib.import_module('cl_platformdata').GetMonsterConfig(4001)
    base_tpl = importlib.import_module('cl_platformdata').GetMonsterConfig(2101)
    assert tpl is not base_tpl and issubclass(tpl, base_tpl)
    assert tpl.m_DataSID == 4001 and tpl.m_PerformList == (38011, 9002) and base_tpl.m_PerformList == (38011, 38021)
    assert cls.m_Shape == 2101 and cls.m_PerformList == (38011, 9002)      # InitBaseData 读的是新模板
    assert base.m_PerformList == (38011, 38021)


def test_tables_registered(game):
    declare_monster(game)
    apply(game)
    P, W = game.pc, game.cl_wardata.CWarData
    assert 4001 in P.g_MonsterConfigModule and 2101 in P.g_MonsterConfigModule
    assert P.g_MonsterAttrClassify[4001] == 3
    assert W.m_BaseMonsterMap[4001] == [40011] and W.m_BaseMonsterMap[2101] == [21013]
    assert W.m_MonsterExcludePassive[40011] == {(3, 10): (5323,)}
    assert P.g_MonsterFlaw[4001]['KillLine'] == 5000
    assert 4001 in P.g_MonsterFlawRange[45] and 4001 not in P.g_MonsterFlawRange[30]
    assert 4001 in P.g_WeaknessFlawMonster and 4001 not in P.g_ImmuneExecuteMonster
    assert P.ValidMonsterConfig(4001)


def test_base_without_classify_or_flaw(game):
    declare_monster(game, base=21021)
    apply(game)
    P = game.pc
    assert 4001 not in P.g_MonsterAttrClassify and 4001 not in P.g_MonsterFlaw
    assert 4001 in P.g_MonsterFlawRange[45] and 4001 in P.g_MonsterFlawRange[30] and 4001 in P.g_ImmuneExecuteMonster
    assert 4001 not in P.g_WeaknessFlawMonster


def test_apply_twice_is_stable(game):
    declare_monster(game, attrs={'m_RunSpeedUpMul': 8000})
    apply(game)
    first = war(game).GetMonsterData(40011)
    snap = snapshot(game)
    apply(game)
    assert war(game).GetMonsterData(40011) is first
    assert snapshot(game) == snap


def test_recovers_after_game_rebuilds_tables(game):
    declare_monster(game)
    apply(game)
    top = importlib.import_module('cl_platformdata')
    W = game.cl_wardata.CWarData
    W.m_MonsterData = {k: v for k, v in W.m_MonsterData.items() if k < 40000}
    W.m_BaseMonsterMap = {2101: [21013], 2102: [21021]}
    top.g_MonsterConfigModule = {}
    apply(game)
    assert war(game).GetMonsterData(40011).m_DataSID == 4001
    assert top.GetMonsterConfig(4001).m_DataSID == 4001
    assert W.m_BaseMonsterMap[4001] == [40011]


def test_game_changes_base_class_rebuilds(game):
    declare_monster(game)
    apply(game)
    W = game.cl_wardata.CWarData

    class NewBase(W.m_MonsterData[21013]):
        m_RunSpeedUpMul = 1
    W.m_MonsterData = {**W.m_MonsterData, 21013: NewBase}
    apply(game)
    assert issubclass(W.m_MonsterData[40011], NewBase) and W.m_MonsterData[40011].m_RunSpeedUpMul == 1


@pytest.mark.parametrize('kw, msg', [
    ({'sid': 40009}, 'out of range'),
    ({'sid': 50000}, 'out of range'),
    ({'sid': 21014}, 'out of range'),
    ({'base': 99999}, 'base monster'),
    ({'config': {'m_PerformList': (99999,)}}, 'skill'),
    ({'config': {'m_AttPerform': 99999}}, 'skill'),
])
def test_invalid_declaration_leaves_nothing(game, kw, msg):
    snap = snapshot(game)
    declare_monster(game, **kw)
    with pytest.raises(ValueError) as e:
        apply(game)
    assert msg in str(e.value)
    assert snapshot(game) == snap


def test_occupied_sid_and_data_sid(game):
    W = game.cl_wardata.CWarData
    snap = snapshot(game)

    class Taken(W.m_MonsterData[21013]):
        m_SID = 40011
        m_DataSID = 4333
    W.m_MonsterData = {**W.m_MonsterData, 40011: Taken}
    declare_monster(game, sid=40011)
    with pytest.raises(ValueError, match='already used'):
        apply(game)
    game.gfmod._registry.clear()
    W.m_MonsterData = dict((k, v) for k, v in W.m_MonsterData.items() if k != 40011)

    class OtherDS(W.m_MonsterData[21013]):
        m_SID = 39999
        m_DataSID = 4002
    W.m_MonsterData = {**W.m_MonsterData, 39999: OtherDS}
    declare_monster(game, sid=40021)
    with pytest.raises(ValueError, match='data sid 4002 is already used'):
        apply(game)
    game.gfmod._registry.clear()
    W.m_MonsterData = dict((k, v) for k, v in W.m_MonsterData.items() if k != 39999)
    assert snapshot(game) == snap


def test_data_sid_taken_by_game_template(game):
    game.pc.g_MonsterConfigModule = game.pc.g_MonsterConfigModule + (4001,) if game.stable is False else game.pc.g_MonsterConfigModule + [4001]
    declare_monster(game)
    with pytest.raises(ValueError, match='data sid 4001 is already used'):
        apply(game)


def test_two_monsters_cannot_share_data_sid(game):
    declare_monster(game, sid=40011)
    declare_monster(game, sid=40012, mod='beta')
    snap = snapshot(game)
    with pytest.raises(ValueError, match='share data sid 4001'):
        apply(game)
    assert snapshot(game) == snap


def test_second_bad_declaration_writes_nothing_for_first(game):
    snap = snapshot(game)
    declare_monster(game, sid=40011)
    declare_monster(game, sid=40021, config={'m_PerformList': (99999,)})
    with pytest.raises(ValueError):
        apply(game)
    assert snapshot(game) == snap


def test_base_cannot_be_mod_monster(game):
    declare_monster(game, sid=40011)
    declare_monster(game, sid=40021, base=40011)
    with pytest.raises(ValueError, match='base'):
        apply(game)


def test_duplicate_sid_across_mods_rejected(game):
    declare_monster(game, sid=40011, mod='alpha')
    with pytest.raises(ValueError, match='duplicate'):
        declare_monster(game, sid=40011, mod='beta')


def test_write_failure_rolls_back(game, monkeypatch):
    declare_monster(game)
    snap = snapshot(game)
    from importlib import import_module
    mon = import_module('gfmod._monster')
    orig = mon._clone_membership

    def boom(*a):
        raise RuntimeError('boom')
    monkeypatch.setattr(mon, '_clone_membership', boom)
    with pytest.raises(RuntimeError):
        apply(game)
    monkeypatch.setattr(mon, '_clone_membership', orig)
    assert snapshot(game) == snap
    apply(game)
    assert 40011 in game.cl_wardata.CWarData.m_MonsterData


def test_inspect_monster(game):
    declare_monster(game, config={'m_PerformList': (9002,)})
    apply(game)
    info = game.gfmod._monster.inspect_monster(40011)
    assert info['found'] and info['data_sid'] == 4001 and info['name'] == 'Proto'
    assert info['base_monster_map'] == [40011] and info['config_valid'] and info['attr_classify'] == 3
    assert info['template']['shape'] == 2101 and info['template']['perform_list'] == [9002]
    assert game.gfmod._monster.inspect_monster(40099) == {'found': False}


MON = '''
from gfmod import monster

@monster(sid=%d, base=21013, name={'SimpleCN': 'X', 'English': 'Y'})
class M(object):
    m_RunSpeedUpMul = 7000
'''


def test_boot_reports_monsters(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'mons.py': MON % 40011})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'] and st['monsters'] == [40011] and st['levels'] == []
    assert st['inspect_monsters']['40011']['name'] == 'X'
    assert war(game).GetMonsterData(40011).m_RunSpeedUpMul == 7000


def test_boot_failure_for_monster_touches_nothing(game, finder_mod, tmp_path):
    snap = snapshot(game)
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'mons.py': MON % 40005})])
    st = game.gfmod._boot(session(mods))
    assert not st['ok'] and 'out of range' in st['error']
    assert snapshot(game) == snap


# ---- 存档过滤 ----

def install_filter(game):
    importlib.import_module('gfmod._hooks').install_game_hooks()


def test_kill_stats_skip_mod_monsters(game):
    declare_monster(game)
    install_filter(game)
    illus = importlib.import_module('container.illustration').CMonsterIllustration()
    report = {2101: 3, 4001: 2, 40011: 1}
    before = copy.deepcopy(report)
    illus.UpdateWarBackData(report)
    assert illus.m_Killed == {2101: 3, 40011: 1} or illus.m_Killed == {2101: 3}
    assert 4001 not in illus.m_Killed
    assert report == before


def test_unlock_progress_and_boss_detail_skip_mod_monsters(game):
    declare_monster(game)
    install_filter(game)
    con = importlib.import_module('container.unlockprogresscon').CUnlockProgressContainer()
    con.LevelReport2(None, {2101: {1: {0: 2}}, 4001: {1: {0: 9}}})
    assert con.m_AllKillMonsterInfo == {2101: {1: {0: 2}}}
    info = importlib.import_module('container.warresultcon').CPlayerInfo()
    data = {}
    report = {'KillBossDetail': {3901: 1, 40011: 2}}
    before = copy.deepcopy(report)
    info.AddKillBossDetail(data, report)
    assert data == {3901: 1} and report == before


def test_monster_filter_keeps_game_ids(game):
    declare_monster(game)
    sf = importlib.import_module('gfmod._savefilter')
    assert [sf.is_mod_monster(x) for x in (40011, 4001, 21013, 2101, True, '40011', 4000, 40010)] == \
        [True, True, False, False, False, False, False, False]
