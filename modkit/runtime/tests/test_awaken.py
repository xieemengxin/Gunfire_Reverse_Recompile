"""@awaken / @grade：CTalent / 等级被动模块的生成与登记、觉醒库、金杯抽取表注入、等级与修正（两层同一公式）、技能属性、on_gain / on_lose、等级被动。"""
import importlib

import pytest

from test_hero import apply, install, new_hero_obj
from test_hero_scratch import declare_scratch
from test_skill import declare_skill


def A():
    return importlib.import_module('gfmod._awaken')


def skills(game):
    declare_skill(game, sid=9090, key=None, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9084, key=None, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z', cooldown=6.0, nodes=[('Dash', 'WinkPos', {'distance': 12.0})])


def declare_awaken(game, sid=18501, hero=540, max_level=3, weight=10, tree=1, mods=None, attrs=None, body=None, mod='alpha'):
    d = {'__module__': 'gfmods.%s.x' % mod}
    if mods is not None:
        d['mods'] = mods
    if attrs is not None:
        d['attrs'] = attrs
    d.update(body or {})
    cls = type('Awaken%d' % sid, (object,), d)
    game.gfmod._registry.declare('awaken', mod, sid, None, cls, {'hero': hero, 'name': {'SimpleCN': 'a'}, 'desc': None, 'icon': None,
                                                                  'max_level': max_level, 'weight': weight, 'tree': tree})
    return cls


def declare_grade(game, sid=18521, hero=540, level=1, mods=None, attrs=None, body=None, mod='alpha'):
    d = {'__module__': 'gfmods.%s.x' % mod}
    if mods is not None:
        d['mods'] = mods
    if attrs is not None:
        d['attrs'] = attrs
    d.update(body or {})
    cls = type('Grade%d' % sid, (object,), d)
    game.gfmod._registry.declare('grade', mod, sid, None, cls, {'hero': hero, 'level': level, 'name': 'g', 'desc': None})
    return cls


class Pf(object):
    """假的英雄技能对象：记下属性修正。"""
    def __init__(self, cls):
        self.cls = cls
        self.m_BaseAttrData = cls.m_BaseAttrData
        self.changes = {}

    def AttrChange(self, sAttr, sKey, iRatio, iAdd, iRefresh=1):
        self.changes[(sAttr, sKey)] = (iRatio, iAdd)

    def AttrClear(self, sAttr, sKey, iRefresh=1):
        self.changes.pop((sAttr, sKey), None)


class Talent(object):
    def __init__(self, lvl):
        self.m_Level = lvl


class Con(object):
    def __init__(self):
        self.d = {}

    def GetPerform(self, sid):
        return self.d.get(sid)


def hero_obj(game, levels=None, grade=0):
    h = game.cl_hero.CBaseHero()
    h.m_ID = 7
    h.m_ModHero = 540
    h.m_Grade = grade
    h.m_TalentCon = Con()
    for k, v in (levels or {}).items():
        h.m_TalentCon.d[k] = Talent(v)
    pfs = {}

    def GetPerform(sid):
        if sid not in pfs:
            oCls = game.cl_perform.GetPerformModule(sid)
            pfs[sid] = Pf(oCls) if oCls is not None else None
        return pfs[sid]
    h.GetPerform = GetPerform
    h.calls = []
    h.Call_Out = lambda fn, frames, key: h.calls.append((key, fn))
    return h


DIST = [{'skill': 9081, 'param': 'Dash.distance', 'mul': [1.15, 1.3, 1.5]}]


def test_registers_talent_module_library_and_tables(game):
    skills(game)
    declare_scratch(game)
    declare_awaken(game, mods=DIST, weight=12, tree=2)
    declare_awaken(game, sid=18502, max_level=1)
    apply(game)
    oMod = game.cl_perform.g_PerformModule[18501]
    c = oMod.CPerform
    assert (c.m_SID, c.m_Career, c.m_MaxLevel, c.m_MaxUpgradeTimes, c.m_TalentType, c.m_IsRareTalent, c.m_DieDisable) == (18501, 540, 3, 2, 2, 0, 0)
    assert c.GetMaxUpgradeLevel() == 3 and sorted(c.m_EnableActionInfo) == [1, 2, 3] and sorted(c.m_DisableActionInfo) == [1, 2, 3]
    assert c.__mro__[1] is importlib.import_module('cl_platformdata.pc.talent').CTalent
    assert importlib.import_module('cl_perform.load').g_PerformPath[18501] == 'gfmods_gen.awaken'
    lib = game.pc.g_TalentLibrary
    assert dict(lib[540]) == {18501: 12, 18502: 10} and dict(lib[101]) == {2025: 10, 2026: 10}       # 原版职业的库不动
    assert A().choose_weights(540) == {2: {18501: 12}, 1: {18502: 10}}
    info = A().inspect_awaken(18501)
    assert info['ours'] and info['library_weight'] == 12 and info['tree'] == 2


def test_reapply_is_idempotent(game):
    skills(game)
    declare_scratch(game)
    declare_awaken(game)
    apply(game)
    apply(game)
    assert dict(game.pc.g_TalentLibrary[540]) == {18501: 10}


def test_gold_cup_pool_injected_per_instance(game):
    skills(game)
    declare_scratch(game)
    declare_awaken(game, tree=1)
    declare_awaken(game, sid=18502, tree=3)
    apply(game)
    install(game)
    mg = importlib.import_module('cl_minigame.mg_talent')
    player = hero_obj(game, levels={18502: 3})
    player.m_Career = 540

    class G(object):
        def GetObject(self, i):
            return player
    inst = mg.CRewardChooseTalentGame(G(), 7, {101: {1: {2025: 10}}})
    inst.OnInit()
    assert inst.m_Reward == {18501: 10}                       # 18502 已满级被排除
    assert 540 not in mg.CRewardChooseTalentGame.m_ChooseWeight     # 只改这一局的实例
    other = hero_obj(game)
    other.m_Career = 101
    inst2 = mg.CRewardChooseTalentGame(type('G2', (), {'GetObject': lambda s, i: other})(), 7, {101: {1: {2025: 10}}})
    inst2.OnInit()
    assert inst2.m_Reward == {2025: 10}                       # 原版职业照旧


def test_levels_and_mods_same_formula_as_client(game):
    skills(game)
    declare_scratch(game)
    declare_awaken(game, mods=DIST + [{'skill': 9081, 'param': 'cooldown', 'add': [-1, -2, -3]}, {'skill': 9081, 'param': 'charges', 'add': [1, 2, 3]}])
    declare_awaken(game, sid=18502, mods=[{'skill': 9081, 'param': 'Dash.distance', 'add': [1, 2, 3]}])
    apply(game)
    h = hero_obj(game, levels={18501: 2, 18502: 1})
    a = A()
    assert a.level_of(h, 18501) == 2 and a.level_of(h, 18502) == 1 and a.level_of(h, 18503) == 0
    # 与 loader.tests / sdk test_awaken 同一组数：12 × 1.3 + 1 = 16.6
    assert abs(a.adjust_node(h, 9081, 'Dash', {'distance': 12.0, 'speed': 20.0})['distance'] - 16.6) < 1e-9
    assert a.adjust_node(h, 9081, 'Dash', {'speed': 20.0}) == {'speed': 20.0}
    a.refresh_perform_attrs(h)
    pf = h.GetPerform(9081)
    assert pf.changes[('ColdTime', a.ATTR_KEY)] == (0, -200) and pf.changes[('MaxCover', a.ATTR_KEY)] == (0, 2)
    h.m_TalentCon.d.clear()
    a.refresh_perform_attrs(h)
    assert pf.changes == {}                                   # 没有觉醒时撤掉


def test_node_values_use_mods_at_cast(game):
    skills(game)
    declare_scratch(game)
    declare_awaken(game, mods=DIST)
    apply(game)
    sk = importlib.import_module('gfmod._skill')
    oMod = game.cl_perform.g_PerformModule[9081]
    dash = sk.node_classes(oMod)[0]
    h = hero_obj(game, levels={18501: 3})

    class Skill(object):
        m_Cache = {}
        m_NetReceive = {}

        def GetAttack(self):
            return h
    assert abs(sk.node_values_of(dash, Skill(), 0.0)['distance'] - 18.0) < 1e-9
    h.m_TalentCon.d.clear()
    assert sk.node_values_of(dash, Skill(), 0.0)['distance'] == 12.0


def test_bool_node_params_toggle_by_level(game):
    # 布尔节点参数按 0 / 1 修正（add -1 关掉、+1 打开，夹到 [0, 1]，>= 0.5 为真）：崩拳"满级贯穿"= Dash.stop_on_hit 在 3 级加 -1
    skills(game)
    declare_scratch(game)
    declare_awaken(game, mods=[{'skill': 9081, 'param': 'Dash.stop_on_hit', 'add': [0, 0, -1]}])
    apply(game)
    a = A()
    S = importlib.import_module('gfmod._skillspec')
    m = a.g_Specs[18501]['mods'][0]
    assert (m['type'], m['min'], m['max']) == ('bool', 0.0, 1.0)
    for lvl, want in ((1, True), (2, True), (3, False)):
        h = hero_obj(game, levels={18501: lvl})
        assert a.adjust_node(h, 9081, 'Dash', {'stop_on_hit': True, 'distance': 12.0})['stop_on_hit'] is want
    assert S.mod_value(False, [1.0, 1.0, 'bool', 0.0, 1.0]) is True and S.mod_value(True, [5.0, 1.0, 'bool', 0.0, 1.0]) is True
    with pytest.raises(S.SpecError):
        S.check_mods('x', [{'skill': 9081, 'param': 'Dash.target', 'add': 1}], 3, lambda sid: {'Dash': 'WinkPos'})   # 枚举 / 字符串参数不能修正


def test_enable_disable_callbacks_and_attrs(game):
    seen = []
    skills(game)
    declare_scratch(game)
    declare_awaken(game, attrs=[{'attr': 'HPMax', 'add': [100, 200, 300], 'pct': 0}, {'attr': 'MoveSpeed', 'pct': [5, 6, 7]}], body={
        'on_gain': classmethod(lambda cls, hero, lvl: seen.append(('gain', lvl))),
        'on_lose': classmethod(lambda cls, hero, lvl: seen.append(('lose', lvl)))})
    apply(game)
    act = importlib.import_module('cl_action')
    del act.g_AttrChanges[:]
    c = game.cl_perform.g_PerformModule[18501].CPerform
    h = hero_obj(game, levels={18501: 2})

    class LC(object):
        def Key(self):
            return 'lc2'
    c.m_EnableActionInfo[2](h, LC())
    c.m_DisableActionInfo[2](h, LC())
    assert seen == [('gain', 2), ('lose', 2)]
    assert [(x[1], x[2], x[3]) for x in act.g_AttrChanges] == [('HPMax', 0, 200), ('MoveSpeed', 600, 0)]     # 百分比 -> 万分比
    assert h.calls and h.calls[0][0] == 'gfmod_awaken_refresh'


def test_grades_full_level_and_mods(game):
    skills(game)
    declare_scratch(game)
    declare_grade(game, level=1, attrs=[{'attr': 'HPMax', 'add': 800}])
    declare_grade(game, sid=18523, level=3, mods=[{'skill': 9081, 'param': 'cooldown', 'mul': 0.5}])
    apply(game)
    install(game)
    data = game.cl_hero.GetHeroData(540)
    assert (data.m_InitGrade, data.m_MaxGrade) == (0, 3)
    assert data.m_GradeInfo == {1: {'Perform': 18521, 'Cost': 0, 'NeedPlayerGrade': 0}, 3: {'Perform': 18523, 'Cost': 0, 'NeedPlayerGrade': 0}}
    c = game.cl_perform.g_PerformModule[18521].CPerform
    assert c.__mro__[1] is importlib.import_module('cl_platformdata.pc.herogradepf').CHeroGradePassive and c.m_MaxLevel == 1
    hero = new_hero_obj(game, 540)
    assert hero.m_Grade == 3                                  # InitHero 传进来的等级换成满级
    h = hero_obj(game, grade=3)
    a = A()
    a.refresh_perform_attrs(h)
    assert h.GetPerform(9081).changes[('ColdTime', a.ATTR_KEY)] == (0, -300)      # 6 × 0.5 = 3 秒
    h.m_Grade = 2
    assert a.totals_of(h) == {}


@pytest.mark.parametrize('kw,msg', [
    ({'sid': 9111}, 'passive range'),
    ({'max_level': 2}, 'max_level'),
    ({'hero': 501}, 'without base'),
    ({'tree': 4}, 'tree'),
    ({'mods': [{'skill': 9081, 'param': 'Dash.target', 'mul': 1.1}]}, '可修正'),
    ({'mods': [{'skill': 9081, 'param': 'interval', 'add': 1}]}, '可修正'),
    ({'attrs': [{'attr': 'Hp', 'add': 1}]}, 'attrs'),
    ({'body': {'m_MaxLevel': 3}}, 'cannot be set'),
    ({'body': {'on_gain': lambda cls, h, l: None}}, 'classmethod'),
])
def test_invalid_awakens(game, kw, msg):
    skills(game)
    declare_scratch(game)
    declare_awaken(game, **kw)
    with pytest.raises(Exception) as e:
        apply(game)
    assert msg in str(e.value)


def test_sid_clashes(game):
    skills(game)
    declare_scratch(game)
    declare_grade(game, sid=18521, level=1)
    declare_grade(game, sid=18522, level=1)
    with pytest.raises(Exception) as e:
        apply(game)
    assert 'already has a grade passive' in str(e.value)


def test_max_time_counts_mods_toward_longer(game):
    # 审计 P0-4：技能的最长时长（两层的超时按它算）把本 mod 的觉醒 / 等级被动修正往变长的方向全算上，与 SDK 写进 client.json 的 max_time 同一个数
    declare_skill(game, sid=9090, key=None, nodes=[('Wait', 'Timer', {'time': 10.0, 'times': 2})])
    declare_skill(game, sid=9084, key=None, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z', cooldown=6.0, nodes=[('Dash', 'WinkPos', {'distance': 12.0, 'speed': 20.0})])
    declare_scratch(game)
    declare_awaken(game, mods=[{'skill': 9090, 'param': 'Wait.time', 'mul': [1.2, 1.5, 2.0]},
                               {'skill': 9081, 'param': 'Dash.speed', 'mul': 0.5}])
    declare_grade(game, mods=[{'skill': 9090, 'param': 'Wait.times', 'add': 1}])
    declare_awaken(game, sid=18502, mod='other', mods=[{'skill': 9090, 'param': 'Wait.time', 'add': 25}])   # 别的 mod 的觉醒不算（SDK 看不到它）
    apply(game)
    sk = importlib.import_module('gfmod._skill')
    assert sk.max_time_of(9090) == 60.0 and sk.timeout_of(9090) == 62.0      # 10 × 2（满级 mul）× (2 + 1)
    assert sk.max_time_of(9081) == 1.2 and sk.timeout_of(9081) == 20.0       # 12 / (20 × 0.5)
