"""@skill(category="career")（主要技能：原版按 Career 槽 / g_Hero2HeroCareer / 子消息 / PFType 认）与节点 damage="weapon"（武器伤害、霰弹打到可破坏物）。"""
import importlib

import pytest

from test_control import RayGame
from test_skill import FakeMonster, FakeSkill, apply, declare_skill, module


def acts():
    return importlib.import_module('cl_action')


def _career_meta(game, sid, category):
    for d in game.gfmod._registry.declarations('skill'):
        if d['sid'] == sid:
            d['meta']['category'] = category


# ---- 声明 ----

@pytest.mark.parametrize('category,msg', [('main', 'category'), ('throw', 'category')])
def test_bad_category(game, category, msg):
    declare_skill(game)
    _career_meta(game, 9081, category)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_career_perform_submsg_and_use_message(game):
    declare_skill(game)
    _career_meta(game, 9081, 'career')
    declare_skill(game, sid=9082)
    apply(game)
    D = importlib.import_module('cl_commondefines')
    assert module(game, 9081).CPerform.m_SubMsg == D.PF_SUBMSG_CAREERPF
    assert module(game, 9081).CPerform.m_PFType == module(game, 9082).CPerform.m_PFType     # 类型不改（客户端按类型建输入对象）
    assert getattr(module(game, 9082).CPerform, 'm_SubMsg', None) != D.PF_SUBMSG_CAREERPF
    del acts().g_Calls[:]
    module(game, 9081).Action(FakeSkill())
    module(game, 9082).Action(FakeSkill())
    assert [c for c in acts().g_Calls if c[0] == 'SendUseCareerPFMsg'] == [('SendUseCareerPFMsg', None)]


# ---- 职业技能集合：只认 Career 槽的原版函数对集合里的每个技能都生效 ----

class _Pf(object):
    def __init__(self, sid):
        self.m_SID = sid
        self.changes = []

    def AttrChange(self, sAttr, sKey, iMul, iAdd):
        self.changes.append((sAttr, sKey, iMul, iAdd))


class _PerformCon(object):
    def __init__(self):
        self.cold = []

    def ModifyColdTime(self, sid, frames):
        self.cold.append((sid, frames))


class _Hero(object):
    def __init__(self, sid, slot, sids):
        self.m_SID = sid
        self.pfs = {s: _Pf(s) for s in sids}
        self.slot = slot
        self.m_Perform = _PerformCon()

    def GetPerform(self, sid):
        return self.pfs.get(sid)

    def GetCareerPerform(self):
        return self.pfs.get(self.slot)

    def GetCareerPerformID(self):
        return self.slot


class _LC(object):
    def Key(self):
        return 'lc1'


class _CB(object):
    def __init__(self, msg):
        self.msg = msg

    def GetCBMsgInfo(self):
        return self.msg


def test_career_set_tables_and_vanilla_functions(game):
    from test_hero_scratch import declare_scratch, skills
    skills(game, 9090, 9084, 9081, 9082)
    _career_meta(game, 9081, 'career')
    declare_scratch(game, keys={'E': 9081, 'Q': 9082})
    apply(game)
    p = game.hero_pc
    assert list(p.g_Hero2HeroCareer[540]) == [9090, 9081] and list(p.g_Hero2SpecialCareer[540]) == [9090, 9081]
    importlib.import_module('gfmod._hooks').install_game_hooks()
    hero = _Hero(540, 9090, (9090, 9081, 9082))
    acts().CommonChangeCareerPerformAttr(hero, _LC(), 'MaxCover', 0, 1)               # 储能核心 5812：主要技能次数 +1
    assert [s for s, pf in hero.pfs.items() if pf.changes] == [9090, 9081]
    assert hero.pfs[9081].changes == [('MaxCover', 'lc1', 0, 1)]
    for pf in hero.pfs.values():
        del pf.changes[:]
    acts().CommonChangeCareerPerformAttr(hero, _LC(), 'ColdTime', -5000, 0, 1)        # iAllCareer：原函数按表逐个改，不重复
    assert [(s, len(pf.changes)) for s, pf in hero.pfs.items()] == [(9090, 1), (9081, 1), (9082, 0)]
    acts().CommonSubCareerPerformColdTime(hero, _LC(), 100, 0)                          # 时光如水 5757：主要技能冷却 -1 秒
    assert hero.m_Perform.cold == [(9090, -100), (9081, -100)]
    assert 'GetCareerPerform' not in hero.__dict__ and hero.GetCareerPerform().m_SID == 9090      # 跑完还原
    importlib.import_module('cl_evact').EventCBSubCareerPerformColdTime(hero, _CB({}), 50, 0)
    assert hero.m_Perform.cold[-2:] == [(9090, -50), (9081, -50)]
    ev = importlib.import_module('cl_evcon')
    skill = FakeSkill()
    skill.m_Base = {'pfid': 9081, 'PFType': module(game, 9081).CPerform.m_PFType}
    assert ev.CheckFromCareerPerform(hero, _CB({'Skill': skill}))                       # 殊途同归 5865
    assert ev.CheckPerformType(hero, _CB({'Skill': skill}), importlib.import_module('cl_commondefines').PF_TYPE_CAREERPF)   # 魔术怀表 5751
    skill.m_Base = {'pfid': 9082, 'PFType': 0}
    assert not ev.CheckFromCareerPerform(hero, _CB({'Skill': skill}))
    assert not ev.CheckPerformType(hero, _CB({'Skill': skill}), importlib.import_module('cl_commondefines').PF_TYPE_CAREERPF)


def test_hero_without_career_skills_untouched(game):
    importlib.import_module('gfmod._hooks').install_game_hooks()
    hero = _Hero(205, 1302, (1302, 1303))
    acts().CommonChangeCareerPerformAttr(hero, _LC(), 'MaxCover', 0, 1)
    assert [s for s, pf in hero.pfs.items() if pf.changes] == [1302]


def test_failed_round_keeps_previous_career_set(game):
    from test_hero_scratch import declare_scratch, skills
    skills(game, 9090, 9084, 9081)
    _career_meta(game, 9081, 'career')
    declare_scratch(game, keys={'E': 9081})
    apply(game)
    C = importlib.import_module('gfmod._category')
    assert C.g_CareerSet == {540: [9090, 9081]}
    declare_skill(game, sid=9085)
    _career_meta(game, 9085, 'nope')
    with pytest.raises(ValueError):
        apply(game)
    assert C.g_CareerSet == {540: [9090, 9081]} and C.g_ModCareer == {9081}


# ---- 节点 damage="weapon" ----

def _shot(game, damage):
    declare_skill(game, nodes=[('Shot', 'RayCast', {'pellets': 4, 'spread': 3.0, 'distance': 40.0, 'damage': damage})],
                  attrs={'m_BaseAttrData': {'Att': 40000}})
    apply(game)
    oMod = module(game, 9081)
    oMod.CCartoon0.Hit = classmethod(lambda cls, skill: cls.deal(skill, 1000))
    return oMod


def _fire(oMod, objects, hits):
    g = RayGame(hits)
    g.objects.update(objects)
    skill = FakeSkill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 40)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1}
    skill.m_Cache = {'Att': 40000}
    oMod.Action(skill)
    oMod.CCartoon0.End(skill)
    return skill


def test_weapon_damage_node(game):
    oMod = _shot(game, 'weapon')
    assert oMod.CPerform.m_UseCurWeapon == 1                 # 技能缓存带上当前武器（原版 p1668 同一写法）
    A = acts()
    del A.g_WeaponHits[:]
    skill = _fire(oMod, {11: FakeMonster(iID=11)}, lambda k, a, b: (11, (0, 0, 5.0), (0, 1, 0)))
    assert [h[0] for h in A.g_WeaponHits] == [11] * 4
    assert [h[1] for h in A.g_WeaponHits] == [1000] * 4      # 这一击的 Att 换进 m_Cache['Att']（WeaponDamage {'Att': 100}）
    assert [h[2] for h in A.g_WeaponHits] == [{}, {'SubTrajectory': 1}, {'SubTrajectory': 1}, {'SubTrajectory': 1}]   # MSG_WAR_MAIN_ATTACK 每轮一次
    assert A.g_WeaponHits[0][3:] == (1, 20000)              # 没有命中部位 / 武器时的兜底
    assert skill.m_Cache['Att'] == 40000                      # 换回


def test_skill_damage_node_default(game):
    oMod = _shot(game, 'skill')
    assert not getattr(oMod.CPerform, 'm_UseCurWeapon', 0)
    A = acts()
    del A.g_Calls[:]
    _fire(oMod, {11: FakeMonster(iID=11)}, lambda k, a, b: (11, (0, 0, 5.0), (0, 1, 0)))
    assert [c for c in A.g_Calls if c[0] == 'PerformDamage'] == [('PerformDamage', 11, {'Att': 1000})] * 4


def test_pellets_use_game_victim_rule(game):
    # 实机游戏的节点类有 CheckVictimState：可破坏物（隐藏门、箱子）按阵营规则进来；不可命中（IsNeglectAttack）的判 BLOCK
    oMod = _shot(game, 'weapon')
    D = importlib.import_module('cl_commondefines')
    door = FakeMonster(iID=21, fight=0)
    seen = []

    def check(cls, oSkill, dCartoon, iVid):
        seen.append((iVid, dCartoon['TargetType']))
        return D.VICTIM_STATE_VALID if iVid == 21 else D.VICTIM_STATE_BLOCK
    oMod.CCartoon0.CheckVictimState = classmethod(check)
    A = acts()
    del A.g_WeaponHits[:]
    _fire(oMod, {21: door, 11: FakeMonster(iID=11)}, lambda k, a, b: ((21 if k < 2 else 11), (0, 0, 5.0), (0, 1, 0)))
    assert [h[0] for h in A.g_WeaponHits] == [21, 21] and seen[0] == (21, D.OBJ_ENEMY)
    del oMod.CCartoon0.CheckVictimState
    del A.g_WeaponHits[:]
    _fire(oMod, {21: door}, lambda k, a, b: (21, (0, 0, 5.0), (0, 1, 0)))
    assert A.g_WeaponHits == []                               # 没有游戏规则时（假游戏）退回"只要怪"
