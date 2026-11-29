"""从零的英雄（@hero 不写 base）：逻辑层登记、数据类缺省值、局内对象、存档 / 战绩、空 Career / Throw 的三处保护。"""
import importlib
import sys

import pytest

from test_hero import apply, install, new_hero_obj
from test_skill import declare_skill


def declare_scratch(game, sid=540, mod='alpha', name='Pugilist', slots=None, attrs=None, start_weapon=None, career=None, shape=None,
                    body=None, extra=None, modes=None, keys=None, career_skills=None, defend='shield', skills=None, replace=None):
    cls_body = {'__module__': 'gfmods.%s.x' % mod}
    cls_body.update(body or {})
    cls = type('Hero%s' % sid, (object,), cls_body)
    game.gfmod._registry.declare('hero', mod, sid, None, cls, {
        'name': name, 'desc': None, 'skills': skills, 'start_weapon': start_weapon, 'extra_skills': extra, 'replace': replace,
        'modes': modes, 'keys': keys, 'career': career, 'shape': shape, 'model': None,
        'slots': slots if slots is not None else {'Career': 9090, 'Throw': 9084}, 'attrs': attrs, 'defend': defend,
        'career_skills': career_skills})
    return cls


def skills(game, *sids):
    for sid in sids or (9090, 9084):
        declare_skill(game, sid=sid, key=None if sid in (9090, 9084) else 'Z', nodes=[('Wait', 'Timer', {'time': 0.2})])


def H():
    return importlib.import_module('gfmod._hero')


def test_registers_own_tables_without_any_base(game):
    skills(game)
    declare_scratch(game, attrs={'HPMax': 7200, 'MoveSpeed': 520})
    assert 540 in apply(game)
    p = game.hero_pc
    assert p.g_Hero[540] == 1 and p.g_PutHero[540] == 1 and p.g_FormalPutHero[540] == 1 and 540 in p.g_InternalPutHero
    assert p.g_HeroCareer2Hero[540] == [540]                      # 自己的 Career（= SID）
    assert list(p.g_Hero2HeroCareer[540]) == [] and list(p.g_Hero2HeroThrow[540]) == []     # 缺键会 KeyError，空列表即可
    assert 540 not in p.g_Hero2SpecialCareer
    assert p.g_Hero2HeroCareer[205] == [1302] and p.g_Hero2HeroThrow[220] == [1434, 1439, 1435]   # 原版英雄的项不动
    D = game.cl_modeldefine
    assert D.g_ModelDefine[10540] == D.g_ModelDefine[1001] and D.g_ModelDefine[10540] is not D.g_ModelDefine[1001]
    assert game.cl_putdata.GetPutState(1, 540) == 1


def test_data_class_defaults(game):
    skills(game)
    declare_scratch(game, attrs={'HPMax': 7200}, body={'m_CustomConArgs': {'X': 1}})
    apply(game)
    data = game.cl_hero.GetHeroData(540)
    cls = type(data)
    assert cls.__mro__[1] is game.cl_hero.CBaseHeroData          # 不继承任何原版英雄
    assert (data.m_SID, data.m_Shape, data.m_Career) == (540, 10540, 540)
    assert (data.m_InitGrade, data.m_MaxGrade, data.m_GradeInfo) == (0, 0, {})
    assert data.m_InitWeapon == 1202 and data.m_StateUseTransFactor == () and data.m_DefendTrend == 1
    assert data.m_HeroPerform == {'Career': 9090}                 # Throw 位不给（遗物 5762 要 CalAttr('BulletSID')）
    assert data.m_PerformList[:2] == (1310, 4249) and set((9090, 9084)) <= set(data.m_PerformList)
    attrs = H().SCRATCH_BASE_ATTR
    assert data.m_BaseAttr == dict(attrs, HPMax=7200) and attrs['HPMax'] == 6500
    assert data.m_CustomConArgs == {'X': 1} and data.m_HeroName == 'Pugilist'
    assert sys.modules['cl_hero.pc.h540'].CHeroData is cls


def test_custom_career_shape_weapon_and_career_skills(game):
    from test_hero import declare_fund_weapon
    declare_fund_weapon(game)
    skills(game, 9090, 9084, 9081)
    declare_scratch(game, career=777, shape=12345, start_weapon=1950, career_skills=[9081], defend='armor')
    apply(game)
    data = game.cl_hero.GetHeroData(540)
    p = game.hero_pc
    assert (data.m_Career, data.m_Shape, data.m_InitWeapon, data.m_DefendTrend) == (777, 12345, 1950, 2)
    # 职业技能集合 = Career 槽 + career_skills（原版同样：g_Hero2HeroCareer[205] = [1302] 就是它的 E）
    assert p.g_HeroCareer2Hero[777] == [540] and list(p.g_Hero2HeroCareer[540]) == [9090, 9081] and list(p.g_Hero2SpecialCareer[540]) == [9090, 9081]
    assert 12345 in game.cl_modeldefine.g_ModelDefine


@pytest.mark.parametrize('kw,msg', [
    ({'slots': {'Career': 9090}}, 'slots='),
    ({'slots': {'Career': 9090, 'Throw': 1410}}, '@skill'),
    ({'skills': {'Career': 9090}}, 'skills= / replace='),
    ({'replace': {1302: 9090}}, 'skills= / replace='),
    ({'career': 118}, 'out of range'),
    ({'shape': 2101}, 'out of range'),
    ({'shape': 9000, 'career': 600}, None),
    ({'body': {'m_BaseAttr': {'HPMax': 1}}}, 'attrs='),
    ({'body': {'m_Career': 1}}, 'career= / shape='),
    ({'attrs': {'HPMax': 'x'}}, 'attrs must be'),
    ({'defend': 'magic'}, 'defend'),
    ({'career_skills': [1302]}, 'career_skills'),
])
def test_invalid_declarations(game, kw, msg):
    skills(game)
    declare_scratch(game, **kw)
    if msg is None:
        assert 540 in apply(game)
        return
    with pytest.raises(Exception) as e:
        apply(game)
    assert msg in str(e.value)


def test_shape_taken_by_game_and_duplicate_career(game):
    skills(game)
    game.cl_modeldefine.g_ModelDefine[10540] = {'Physx': (1, 1)}
    declare_scratch(game)
    with pytest.raises(Exception) as e:
        apply(game)
    assert 'already used by the game' in str(e.value)


def test_two_scratch_heroes_cannot_share_career(game):
    skills(game)
    declare_scratch(game, sid=540)
    declare_scratch(game, sid=541, career=540, mod='beta')
    with pytest.raises(Exception) as e:
        apply(game)
    assert 'also used by mod hero' in str(e.value)


def test_reapply_keeps_own_shape_and_career(game):
    skills(game)
    declare_scratch(game)
    assert 540 in apply(game)
    assert 540 in apply(game)                                   # 第二轮：表里是自己上一轮写的，不算被占用
    assert game.hero_pc.g_HeroCareer2Hero[540] == [540]


def test_in_war_hero_keeps_its_own_sid(game):
    skills(game)
    declare_scratch(game)
    apply(game)
    install(game)
    hero = new_hero_obj(game, 540)
    assert hero.m_SID == 540 and hero.m_ModHero == 540 and hero.m_ModHeroSeen == 540   # InitHero 里就能认出 mod 英雄
    assert hero.m_Career == 540 and hero.m_Shape == 10540 and hero.m_Given == 1202
    assert hero.m_HeroPerform == {'Career': 9090}
    assert H().skill_map_of(hero) == {}


def test_record_and_shell_rules(game):
    skills(game)
    declare_scratch(game)
    apply(game)
    h = H()
    assert h.is_scratch(540) and not h.is_scratch(205) and h.base_of(540) is None
    assert not hasattr(h, 'RECORD_HERO')                          # 近期战绩不再记成 205：整条不写（test_hero）
    hero = new_hero_obj(game, 205)
    hero.m_ModHero = 540
    hero.m_HeroPerform = {'Career': 9090}
    assert h.shell_blocked(hero, 9090) is None                    # 没有外壳：Career 位是它自己的技能，不拦


def test_inspect_reports_scratch(game):
    skills(game)
    declare_scratch(game)
    apply(game)
    info = H().inspect_hero(540)
    assert info['scratch'] is True and info['base'] is None and info['career'] == 540 and info['shape'] == 10540
    assert info['career_list'] == [] and info['throw_list'] == [] and info['model_define'] is True and info['loaded'] and info['put']


class _Listener(object):
    def __init__(self, career=None, throw=None):
        self.m_ID = 3
        self._c, self._t = career, throw

    def GetCareerPerform(self):
        return self._c

    def GetThrowPerform(self):
        return self._t


class _CB(object):
    def GetCBMsgInfo(self):
        return {'pfid': 9090}


def test_null_guards(game):
    h = H()
    seen = []
    orig = lambda *a, **k: seen.append(a) or 'orig'
    assert h._guard_career_check(orig, _Listener(career=None), _CB()) is False and not seen
    assert h._guard_career_check(orig, _Listener(career=object()), _CB()) == 'orig'
    assert h._guard_bullet_wield(orig, _Listener(throw=None), _CB()) is None
    assert h._guard_bullet_wield(orig, _Listener(throw=object()), _CB()) == 'orig'


class _Perform(object):
    # 英雄的技能容器：只记暂停 / 恢复冷却的调用（cl_container/performcon.py:378-389）
    def __init__(self):
        self.calls = []

    def PauseColdDown(self, idx, iForce=1):
        self.calls.append(('pause', idx))

    def ReStartColdDown(self, idx, iSend=1):
        self.calls.append(('restart', idx))


def _survivor(self, oHero, iFrame):
    # 与 CSurvivorElement.Open/CloseChooseReward 同样的写法（cl_warmgr/survivorelement.py:840-842、873-875）
    pfobj = oHero.GetCareerPerform()
    oHero.m_Perform.PauseColdDown(pfobj.m_SID, 0)
    oHero.m_Perform.ReStartColdDown(pfobj.m_SID, 0)
    return 'ok'


def test_survivor_skips_career_cooldown_without_career_perform(game):
    h = H()
    hero = _Listener(career=None)
    hero.m_Perform = _Perform()
    assert h._guard_survivor(_survivor, object(), hero, 1) == 'ok'
    assert hero.m_Perform.calls == []                             # 没有职业技能：不暂停 / 恢复任何冷却（不拿 1310 冲刺当替身）
    assert 'GetCareerPerform' not in hero.__dict__ and hero.GetCareerPerform() is None
    assert 'PauseColdDown' not in hero.m_Perform.__dict__ and 'ReStartColdDown' not in hero.m_Perform.__dict__
    hero.m_Perform.PauseColdDown(1310, 0)
    assert hero.m_Perform.calls == [('pause', 1310)]             # 调用结束后原样还原
    career = _Listener(career=type('P', (), {'m_SID': 9090})())
    career.m_Perform = _Perform()
    assert h._guard_survivor(_survivor, object(), career, 1) == 'ok'
    assert career.m_Perform.calls == [('pause', 9090), ('restart', 9090)]
    assert not hasattr(h, '_PerformStub')


def test_null_guards_installed_where_the_module_exists(game):
    install(game)
    ev = importlib.import_module('cl_evcon')
    if hasattr(ev, 'CheckFromCareerPerform'):
        assert importlib.import_module('gfmod._hooks')._has_layer(ev.CheckFromCareerPerform, H()._guard_career_check)    # 外面还有 _category 的一层
