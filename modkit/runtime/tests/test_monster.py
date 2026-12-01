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


def only_mod_entries_differ(game, snap, sid=40011):
    # mod 怪物只写自己号下的项：实例、按 SID 的被动排除、种类模板缓存、按档位的属性分类（破绽没声明就不写）
    after = snapshot(game)
    for k in ('monster_data', 'excl', 'cache', 'cls'):
        after[k].pop(sid, None)
    return after == snap


def test_variant_has_its_own_kind(game):
    declare_monster(game, attrs={'m_RunSpeedUpMul': 8000, 'm_BaseAttrInfo': {1: {'HPMax': 9999}}})
    snap = snapshot(game)
    assert apply(game) == [40011]
    cls = war(game).GetMonsterData(40011)
    base = war(game).GetMonsterData(21013)
    assert cls is not base and issubclass(cls, base)
    # 种类号 = 自己的 sid（不再沿用 base 的 2101）；模板 = base 模板的子类，登记在自己的号下，GetMonsterData 走游戏自己的 InitBaseData
    assert cls.m_SID == 40011 and cls.m_DataSID == 40011 and base.m_DataSID == 2101 and cls.m_Name == 'Proto'
    top = importlib.import_module('cl_platformdata')
    tpl = top.GetMonsterConfig(40011)
    assert issubclass(tpl, top.GetMonsterConfig(2101)) and tpl.m_DataSID == 40011 and not game.pc.ValidMonsterConfig(40011)
    assert game.pc.g_MonsterAttrClassify[40011] == 3                    # base 是普通档：按档位自动登记
    assert cls.m_RunSpeedUpMul == 8000 and base.m_RunSpeedUpMul == 5000
    assert cls.m_BaseAttrInfo == {1: {'HPMax': 9999, 'MoveSpeed': 100}}
    assert base.m_BaseAttrInfo == {1: {'HPMax': 1000, 'MoveSpeed': 100}}
    assert cls.m_Shape == 2101 and cls.m_PerformList == (38011, 38021)
    # 按种类的表只多出自己号的项（原版的行不动）；不进 m_BaseMonsterMap（否则会混进原版关卡的刷怪）
    assert only_mod_entries_differ(game, snap)
    assert 40011 not in game.cl_wardata.CWarData.m_BaseMonsterMap[2101]
    assert game.cl_wardata.CWarData.m_MonsterExcludePassive[40011] == {(3, 10): (5323,)}
    assert 'InitBaseData' not in cls.__dict__


def test_config_gives_private_template_under_own_kind(game):
    declare_monster(game, config={'m_PerformList': (38011, 9002), 'm_Shape': 3083})
    top = importlib.import_module('cl_platformdata')
    snap = snapshot(game)
    apply(game)
    cls = war(game).GetMonsterData(40011)
    base = war(game).GetMonsterData(21013)
    assert cls.m_DataSID == 40011 and 'InitBaseData' not in cls.__dict__        # 不再覆盖读模板的类方法：游戏按自己的种类号取到私有模板
    assert cls.m_PerformList == (38011, 9002) and cls.m_Shape == 3083
    assert base.m_PerformList == (38011, 38021) and base.m_Shape == 2101
    assert top.GetMonsterConfig(2101).m_PerformList == (38011, 38021)       # base 的模板没动
    assert cls.GetCreateDelayFrame() == 0 and cls.GetCreateEffect() == 0
    assert only_mod_entries_differ(game, snap)
    info = game.gfmod._monster.inspect_monster(40011)
    assert info['kind']['registered'] and info['perform_list'] == [38011, 9002] and info['shape'] == 3083


def test_cannot_change_data_sid(game):
    declare_monster(game, attrs={'m_DataSID': 4001})
    with pytest.raises(ValueError, match='m_DataSID'):
        apply(game)


def test_data_sid_cannot_be_written_at_all(game):
    # 种类号就是 sid：写成 base 的号（以前允许"显式沿用"）、写在 Config 里，都报错
    declare_monster(game, attrs={'m_DataSID': 2101})
    with pytest.raises(ValueError, match='m_DataSID'):
        apply(game)
    game.gfmod._registry.clear()
    declare_monster(game, config={'m_DataSID': 40011})
    with pytest.raises(ValueError, match='m_DataSID'):
        apply(game)


def test_apply_twice_is_stable(game):
    declare_monster(game, attrs={'m_RunSpeedUpMul': 8000}, config={'m_Shape': 3083})
    apply(game)
    first = war(game).GetMonsterData(40011)
    snap = snapshot(game)
    apply(game)
    assert war(game).GetMonsterData(40011) is first
    assert snapshot(game) == snap


def test_recovers_after_game_rebuilds_tables(game):
    declare_monster(game)
    apply(game)
    W = game.cl_wardata.CWarData
    W.m_MonsterData = {k: v for k, v in W.m_MonsterData.items() if k < 40000}
    top = importlib.import_module('cl_platformdata')
    top.g_MonsterConfigModule = {}                  # 模板缓存也被清掉（游戏重载模块时的情形）
    apply(game)
    assert war(game).GetMonsterData(40011).m_DataSID == 40011 and top.GetMonsterConfig(40011).m_DataSID == 40011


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


def test_occupied_sid(game):
    W = game.cl_wardata.CWarData
    snap = snapshot(game)

    class Taken(W.m_MonsterData[21013]):
        m_SID = 40011
    W.m_MonsterData = {**W.m_MonsterData, 40011: Taken}
    declare_monster(game, sid=40011)
    with pytest.raises(ValueError, match='already used'):
        apply(game)
    W.m_MonsterData = {k: v for k, v in W.m_MonsterData.items() if k != 40011}
    assert snapshot(game) == snap


def test_monsters_with_same_sid_div_10_coexist(game):
    declare_monster(game, sid=40011)
    declare_monster(game, sid=40012, mod='beta')
    apply(game)
    W = game.cl_wardata.CWarData
    assert (W.m_MonsterData[40011].m_DataSID, W.m_MonsterData[40012].m_DataSID) == (40011, 40012)       # 各自的种类号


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


def test_write_failure_rolls_back(game):
    declare_monster(game)
    snap = snapshot(game)

    def boom():
        raise RuntimeError('boom')
    reg = game.gfmod._registry
    orig = reg.apply

    # 终结器在写表之后执行：它出错时，前面写进去的表要还原
    import gfmod._apply as A
    handler = A.HANDLERS['monster']

    def failing(decl):
        handler(decl)
        raise RuntimeError('boom')
    A.HANDLERS['monster'] = failing
    try:
        with pytest.raises(RuntimeError):
            apply(game)
    finally:
        A.HANDLERS['monster'] = handler
    assert snapshot(game) == snap
    apply(game)
    assert 40011 in game.cl_wardata.CWarData.m_MonsterData


def test_inspect_monster(game):
    declare_monster(game)
    apply(game)
    info = game.gfmod._monster.inspect_monster(40011)
    assert info['found'] and info['data_sid'] == 40011 and info['name'] == 'Proto'
    assert info['kind'] == {'registered': True, 'tier': 'normal', 'attr_class': 3, 'flaw': None, 'flaw_range': [], 'weakness': False, 'share': False,
                            'execute_immune': False}
    assert info['in_base_monster_map'] is False and info['shape'] == 2101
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


class _Obj(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Game(object):
    def __init__(self, objs):
        self.m_Objs = objs

    def GetObject(self, i):
        return self.m_Objs.get(i)


def test_mod_monster_kills_never_count_as_the_vanilla_kind(game):
    declare_monster(game)                       # 40011（base 21013），种类号是自己的 40011
    install_filter(game)
    oGame = _Game({1: _Obj(m_SID=21013, m_DataSID=2101, m_Boss=0), 2: _Obj(m_SID=40011, m_DataSID=40011, m_Boss=1),
                   3: _Obj(m_SID=3901, m_DataSID=39, m_Boss=1)})
    rep = importlib.import_module('cl_warmgr.warreport').CWarReportElement(oGame, [5])
    for vid in (1, 2, 2, 3):
        rep.OnKill(None, object(), {'VID': vid})
    d = rep.m_WarReportData.m_PlayerData[5]
    assert d['KillMonster'] == {2101: 1, 39: 1}                   # 按种类号记的：mod 怪物不记（自己的号 40011 也不写进去）
    assert d['Kill'] == 4 and d['KillBoss'] == 3                  # 不带种类号的总数照常
    assert rep.m_UnlockMonster == {2101: 1, 39: 1}                # 图鉴 / 解锁进度的 UnlockMonster 同样不记（SC 存档 KMI 的键里不会出现 40011）
    assert d['KillBossDetail'] == {40011: 2, 3901: 1}             # 按 SID 记的在逻辑层照常，写存档时（AddKillBossDetail）过滤
    trig = importlib.import_module('cl_progressunlock.trigger').CKillTrigger(_Obj(m_Game=oGame), [2101, 40011])
    trig.OnKill({'VID': 2})
    trig.OnKill({'VID': 1})
    assert trig.m_Hits == [2101]                                  # 击杀解锁进度：只有原版的那只（目标表里即使有 40011 也不记）
    info = importlib.import_module('container.warresultcon').CPlayerInfo()
    data = {}
    report = {'KillBossDetail': {3901: 1, 40011: 2}}
    before = copy.deepcopy(report)
    info.AddKillBossDetail(data, report)
    assert data == {3901: 1} and report == before


def test_monster_filter_only_matches_sids(game):
    declare_monster(game)
    sf = importlib.import_module('gfmod._savefilter')
    assert [sf.is_mod_monster(x) for x in (40011, 4001, 2101, 21013, True, '40011', 40010)] == \
        [True, False, False, False, False, False, False]


# ---- 自带模型：模型号 = sid + 10000，沿用 motion 的 cl_modeldefine 定义，带私有模板 ----

def make_model(game, tmp_path, motion=2101, mod='alpha', rel='assets/grunt', doc=None):
    d = tmp_path / mod / rel
    d.mkdir(parents=True)
    body = {'format': 1, 'motion': motion} if doc is None else doc
    (d / 'model.json').write_text(__import__('json').dumps(body), encoding='utf-8')
    game.gfmod._registry.set_mod_dirs([{'id': mod, 'dir': str(tmp_path / mod)}])
    return rel


def declare_model_monster(game, tmp_path, sid=40011, motion=2101, mod='alpha', **kw):
    rel = make_model(game, tmp_path, motion=motion, mod=mod)
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(kw.pop('attrs', {}))
    if 'config' in kw:
        body['Config'] = type('Config', (), dict(kw.pop('config')))
    cls = type('Proto%d' % sid, (object,), body)
    return game.gfmod.monster(sid, 21013, 'Proto', model=rel)(cls)


def test_model_gives_own_shape_without_config(game, tmp_path):
    declare_model_monster(game, tmp_path)
    top = importlib.import_module('cl_platformdata')
    top.GetMonsterConfig(2101)
    apply(game)
    cls = war(game).GetMonsterData(40011)
    base = war(game).GetMonsterData(21013)
    assert cls.m_Shape == 50011 and base.m_Shape == 2101
    assert cls.m_DataSID == 40011                                   # 自己的种类号
    assert cls.m_PerformList == base.m_PerformList == (38011, 38021)
    assert top.GetMonsterConfig(2101).m_Shape == 2101               # base 的模板没动
    assert top.GetMonsterConfig(40011).m_Shape == 50011
    D = game.cl_modeldefine
    assert D.GetModelDefine(50011, 'Physx') == D.GetModelDefine(2101, 'Physx') == (0.3, 0.7)
    assert D.IsValidModelShape(50011) and D.g_ModelDefine[50011] is not D.g_ModelDefine[2101]
    info = game.gfmod._monster.inspect_monster(40011)
    assert info['shape'] == 50011 and info['kind']['registered'] and info['model_defined']


def test_model_motion_picks_the_definition(game, tmp_path):
    declare_model_monster(game, tmp_path, motion=3083)
    apply(game)
    assert game.cl_modeldefine.GetModelDefine(50011, 'Physx') == (0.9, 1.9)


def test_model_with_config_keeps_template_overrides(game, tmp_path):
    declare_model_monster(game, tmp_path, config={'m_PerformList': (38011,)})
    apply(game)
    cls = war(game).GetMonsterData(40011)
    assert cls.m_Shape == 50011 and cls.m_PerformList == (38011,)


def test_model_apply_twice_is_stable(game, tmp_path):
    declare_model_monster(game, tmp_path)
    apply(game)
    first = war(game).GetMonsterData(40011)
    before = dict(game.cl_modeldefine.g_ModelDefine)
    apply(game)
    assert war(game).GetMonsterData(40011) is first
    assert game.cl_modeldefine.g_ModelDefine == before


def test_model_recovers_after_game_rebuilds_tables(game, tmp_path):
    declare_model_monster(game, tmp_path)
    apply(game)
    D = game.cl_modeldefine
    D.g_ModelDefine = {k: v for k, v in D.g_ModelDefine.items() if k < 50000}
    apply(game)
    assert D.GetModelDefine(50011, 'NavMesh') == (0.3, 0.7)


def test_model_conflicts_with_config_shape(game, tmp_path):
    declare_model_monster(game, tmp_path, config={'m_Shape': 3083})
    with pytest.raises(ValueError, match='m_Shape'):
        apply(game)


def test_model_unknown_motion(game, tmp_path):
    snap = snapshot(game)
    before = dict(game.cl_modeldefine.g_ModelDefine)
    declare_model_monster(game, tmp_path, motion=9999)
    with pytest.raises(ValueError, match='motion'):
        apply(game)
    assert snapshot(game) == snap and game.cl_modeldefine.g_ModelDefine == before


def test_model_number_used_by_game(game, tmp_path):
    game.cl_modeldefine.g_ModelDefine[50011] = {'Physx': (1, 1)}
    declare_model_monster(game, tmp_path)
    with pytest.raises(ValueError, match='model number'):
        apply(game)


@pytest.mark.parametrize('doc, msg', [({'format': 1}, 'motion'), ({'format': 1, 'motion': '2101'}, 'motion')])
def test_model_json_without_motion(game, tmp_path, doc, msg):
    rel = make_model(game, tmp_path, doc=doc)
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model=rel)(cls)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_model_missing_dir_or_escape(game, tmp_path):
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': str(tmp_path)}])
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model='assets/none')(cls)
    with pytest.raises(ValueError, match='cannot read'):
        apply(game)


def test_model_path_escape_rejected(game, tmp_path):
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': str(tmp_path)}])
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model='../x')(cls)
    with pytest.raises(ValueError, match='escapes'):
        apply(game)


def test_model_write_failure_rolls_back_modeldefine(game, tmp_path):
    declare_model_monster(game, tmp_path)
    before = dict(game.cl_modeldefine.g_ModelDefine)
    import gfmod._apply as A
    handler = A.HANDLERS['monster']

    def failing(decl):
        handler(decl)
        raise RuntimeError('boom')
    A.HANDLERS['monster'] = failing
    try:
        with pytest.raises(RuntimeError):
            apply(game)
    finally:
        A.HANDLERS['monster'] = handler
    assert game.cl_modeldefine.g_ModelDefine == before
    assert 40011 not in game.cl_wardata.CWarData.m_MonsterData


def test_model_motion_comes_from_client_json_in_built_product(game, tmp_path):
    # 打包产物里没有 model.json，只有 client.json；运行时必须能从它得到动作模板的模型号
    mod_dir = tmp_path / 'alpha'
    mod_dir.mkdir()
    (mod_dir / 'client.json').write_text(__import__('json').dumps(
        {'monsters': [{'sid': 40012, 'model': {'motion': 9999}},
                      {'sid': 40011, 'base': 21013, 'model': {'motion': 2101, 'materials': {}}}]}), encoding='utf-8')
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': str(mod_dir)}])
    from gfmod import _monster
    decl = {'sid': 40011, 'mod_id': 'alpha', 'meta': {'model': 'assets/grunt'}}
    assert _monster._read_motion(decl) == 2101
    # client.json 里没有这只怪、也没有 model.json：报错而不是静默
    decl2 = {'sid': 40013, 'mod_id': 'alpha', 'meta': {'model': 'assets/grunt'}}
    with pytest.raises(ValueError):
        _monster._read_motion(decl2)


# ---- model.json 的 body：自己模型号的体型（不再整份照抄 motion），没写的键照抄 motion ----

BODY = {'physx': [1.2, 3.4], 'navmesh': [1.0, 3.0], 'jump': [14.0, 1.5, [30, 40, 5]], 'thump': [0.3, 2.5], 'dodge': [12, 34, 56],
        'fixed_top_height': 0.9}


def test_model_body_overrides_the_motion_definition(game, tmp_path):
    rel = make_model(game, tmp_path, doc={'format': 1, 'motion': 2101, 'body': BODY})
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model=rel)(cls)
    apply(game)
    D = game.cl_modeldefine
    got = D.g_ModelDefine[50011]
    # 形状与原版一样：Physx / NavMesh / Thump 两个浮点，Jump (浮点, 浮点, 三个整数)，Dodge 三个整数（cl_movectrl / cl_monster 直接解包）
    assert got == {'Physx': (1.2, 3.4), 'NavMesh': (1.0, 3.0), 'Jump': (14.0, 1.5, (30, 40, 5)), 'Thump': (0.3, 2.5), 'Dodge': (12, 34, 56),
                   'FixedTopHeight': 0.9}
    assert D.g_ModelDefine[2101]['Physx'] == (0.3, 0.7)              # motion 的那一项没动
    before = dict(D.g_ModelDefine)
    apply(game)                                                      # 重复 apply 幂等
    assert D.g_ModelDefine == before


def test_model_body_partial_keeps_the_rest_of_motion(game, tmp_path):
    rel = make_model(game, tmp_path, doc={'format': 1, 'motion': 3083, 'body': {'physx': [0.5, 1.0]}})
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model=rel)(cls)
    apply(game)
    got = game.cl_modeldefine.g_ModelDefine[50011]
    want = dict(game.cl_modeldefine.g_ModelDefine[3083], Physx=(0.5, 1.0))
    assert got == want


def test_model_body_comes_from_client_json_in_built_product(game, tmp_path):
    mod_dir = tmp_path / 'alpha'
    mod_dir.mkdir()
    (mod_dir / 'client.json').write_text(__import__('json').dumps(
        {'monsters': [{'sid': 40011, 'base': 21013, 'model': {'motion': 2101, 'body': {'dodge': [1, 2, 3]}}}]}), encoding='utf-8')
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': str(mod_dir)}])
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model='assets/grunt')(cls)
    apply(game)
    got = game.cl_modeldefine.g_ModelDefine[50011]
    assert got['Dodge'] == (1, 2, 3) and got['Physx'] == (0.3, 0.7)


def test_model_define_pure(game):
    _monster = game.gfmod._monster
    motion = {'Physx': (0.3, 0.7), 'Jump': (12.0, 0.4, (19, 26, 0)), 'Box': (1, 2, 3)}
    out = _monster.model_define(motion, {'jump': [10, 1, [1, 2, 3]]})
    assert out == {'Physx': (0.3, 0.7), 'Jump': (10.0, 1.0, (1, 2, 3)), 'Box': (1, 2, 3)}
    assert isinstance(out['Jump'][0], float) and out is not motion and motion['Jump'] == (12.0, 0.4, (19, 26, 0))
    assert _monster.model_define(motion, {}) == motion


# ---- 从零的模型（model.json 不写 motion）：g_ModelDefine 整项由 body 生成，不借任何原版项 ----

def test_scratch_model_define_comes_only_from_body(game, tmp_path):
    rel = make_model(game, tmp_path, doc={'format': 1, 'body': BODY})
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model=rel)(cls)
    D = game.cl_modeldefine
    before = {k: copy.deepcopy(v) for k, v in D.g_ModelDefine.items()}
    apply(game)
    got = D.g_ModelDefine[50011]
    # 只有 body 的六项，形状同原版（cl_movectrl / cl_monster 直接解包）；没有从任何原版项拷来的键（如 Box）
    assert got == {'Physx': (1.2, 3.4), 'NavMesh': (1.0, 3.0), 'Jump': (14.0, 1.5, (30, 40, 5)), 'Thump': (0.3, 2.5), 'Dodge': (12, 34, 56),
                   'FixedTopHeight': 0.9}
    assert all(got is not v for k, v in before.items())
    assert {k: v for k, v in D.g_ModelDefine.items() if k != 50011} == before     # 原版项都没动
    cls = war(game).GetMonsterData(40011)
    assert cls.m_Shape == 50011 and cls.m_DataSID == 40011                          # 种类号是自己的
    snap = dict(D.g_ModelDefine)
    apply(game)                                                                      # 重复 apply 幂等
    assert D.g_ModelDefine == snap


@pytest.mark.parametrize('missing', ['physx', 'navmesh', 'jump', 'thump', 'dodge', 'fixed_top_height'])
def test_scratch_model_needs_the_whole_body(game, tmp_path, missing):
    body = {k: v for k, v in BODY.items() if k != missing}
    rel = make_model(game, tmp_path, doc={'format': 1, 'body': body})
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model=rel)(cls)
    snap = snapshot(game)
    before = dict(game.cl_modeldefine.g_ModelDefine)
    with pytest.raises(ValueError, match=r'motion.*%s' % missing):
        apply(game)
    assert snapshot(game) == snap and game.cl_modeldefine.g_ModelDefine == before   # 建类阶段就报错，什么表都没写


def test_scratch_model_from_client_json_in_built_product(game, tmp_path):
    # 打包产物：client.json 的 model.motion 是 null（从零），body 在 client.json 里
    mod_dir = tmp_path / 'alpha'
    mod_dir.mkdir()
    (mod_dir / 'client.json').write_text(__import__('json').dumps(
        {'monsters': [{'sid': 40011, 'base': 21013, 'model': {'motion': None, 'bundle': {'file': 'assets/m/g.bundle', 'roles': {'body': 'x'}},
                                                                'body': BODY, 'client': {'die_type': 0, 'delay_die': 0, 'delay_destroy': 600}}}]}),
        encoding='utf-8')
    game.gfmod._registry.set_mod_dirs([{'id': 'alpha', 'dir': str(mod_dir)}])
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model='assets/m')(cls)
    apply(game)
    assert game.cl_modeldefine.g_ModelDefine[50011]['Dodge'] == (12, 34, 56)
    from gfmod import _monster
    assert _monster._read_model({'sid': 40011, 'mod_id': 'alpha', 'meta': {'model': 'assets/m'}}) == (None, BODY)


def test_scratch_model_define_pure(game):
    _monster = game.gfmod._monster
    out = _monster.model_define(None, BODY)
    assert out == {'Physx': (1.2, 3.4), 'NavMesh': (1.0, 3.0), 'Jump': (14.0, 1.5, (30, 40, 5)), 'Thump': (0.3, 2.5), 'Dodge': (12, 34, 56),
                   'FixedTopHeight': 0.9}
    assert _monster.scratch_body_missing({'physx': [1, 2]}) == ['navmesh', 'jump', 'thump', 'dodge', 'fixed_top_height']
    with pytest.raises(ValueError, match='from-scratch'):
        _monster.model_define(None, {'physx': [1, 2]})


def test_model_json_with_null_motion_is_an_error(game, tmp_path):
    # model.json 里显式写 "motion": null 不算从零（从零是不写 motion），报错指明
    rel = make_model(game, tmp_path, doc={'format': 1, 'motion': None, 'body': BODY})
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'P', model=rel)(cls)
    with pytest.raises(ValueError, match='leave "motion" out'):
        apply(game)
