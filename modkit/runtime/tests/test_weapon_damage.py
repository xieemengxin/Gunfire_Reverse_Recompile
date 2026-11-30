"""节点伤害按主武器的输出结算（damage={"kind": "weapon", "base": "att" | "shot" | "dps" | "skill", "scale": …}）与推导量 W("ShotDamage") / W("DPS")。
依据（反编译逻辑层）：
  * 一发子弹的伤害 = 武器物品属性 Att（QueryAttr：等级成长 + 铭刻 / 秘卷的属性修正）× WeaponDamage 的百分比（cl_formula.py:126-141 GetDamWeaponAttrExtEffect、
    :144 CalWeaponDamage）；原版霰弹每条弹道各打 100%（p9002 / p9516 `for i in range(GetTrajectory)` + `WeaponDamage(skill, {'Att': 100})`）。
  * 射速：comperform.py:158-170 GetSteadyAttCDNoFire —— 连发内 RepeatCold，否则 100 × (10000 // (AttSpeed × GAME_FRAME_TIME))（单位 1/100 帧，25 帧 / 秒）。
  * 技能缓存合并 GetMyItem() 的属性与事件（skill.py:124-137）；武器铭刻的快照事件挂在武器 Perform 组件上（cl_action/__init__.py:382-403），
    MSG_WAR_ATTACK 时由 SkillCacheEvent 触发（cl_msgcenter/mobject.py:581-595、643-646）；"来自武器"类秘卷看 m_Base['Weapon']（cl_evcon/__init__.py:322-337）。"""
import importlib
import types

import pytest

from test_control import RayGame
from test_skill import FakeMonster, FakeSkill, apply, declare_skill, module


def S():
    return importlib.import_module('gfmod._skillspec')


# ---- 规格：推导量的公式（两层同一份 _skillspec.weapon_output） ----

def test_weapon_output_burst_rifle(game):                 # game 夹具把运行时放上导入路径
    # 原版 1002 铁骑：Att 12800、AttSpeed 300、三连发 RepeatCold 200（AttPerform (9002, 3, 200, 0)）
    o = S().weapon_output(12800, 100, 300, 3, 200)
    # 连发外 100 × (10000 // 1200) = 800（8 帧）；一轮 = 800 + 2 × 200 = 1200（12 帧）打 3 发 -> 6.25 发 / 秒
    assert o['ShotsPerSecond'] == pytest.approx(6.25)
    assert o['ShotDamage'] == 12800 and o['DPS'] == pytest.approx(80000.0)


def test_weapon_output_shotgun_and_fraction(game):                 # game 夹具把运行时放上导入路径
    # 原版 1201 双菱裂：Att 6500、Trajectory 900（9 发）、AttSpeed 210、单发
    o = S().weapon_output(6500, 900, 210, 1, 0)
    assert o['Trajectory'] == 9.0 and o['ShotDamage'] == 58500
    assert o['ShotsPerSecond'] == pytest.approx(25.0 / 11)          # 100 × (10000 // 840) = 1100：11 帧一发
    assert o['DPS'] == pytest.approx(58500 * 25.0 / 11)
    assert S().weapon_output(1000, 150, 100)['Trajectory'] == 1.5    # 小数部分是"额外一发"的概率（CalTrajectory）：取期望


def test_weapon_output_no_damage_and_cap(game):                 # game 夹具把运行时放上导入路径
    assert S().weapon_output(0, 100, 300) is None                    # 不造成伤害的武器
    assert S().weapon_output(12800, 100, 0) is None
    assert S().weapon_output(1000, 100, 5000)['ShotsPerSecond'] == 25.0    # 10000 // 20000 = 0：按一帧一发封顶


# ---- 规格：damage 的写法 ----

def test_check_damage_forms(game):                 # game 夹具把运行时放上导入路径
    c = S().check_damage
    assert c('x', 'skill') == 'skill' and c('x', 'weapon') == 'weapon'          # 原有的两种字符串写法不变
    assert c('x', {'base': 'dps', 'scale': 0.7}) == {'kind': 'weapon', 'base': 'dps', 'scale': 0.7, 'fallback': 1.0}
    assert c('x', {'kind': 'skill', 'base': 'shot', 'scale': 2, 'fallback': 3}) == {'kind': 'skill', 'base': 'shot', 'scale': 2.0, 'fallback': 3.0}
    assert c('x', {'w': 'DPS', 'scale': 0.7}) == {'kind': 'weapon', 'base': 'dps', 'scale': 0.7, 'fallback': 1.0}   # damage = W("DPS", scale=0.7)
    assert c('x', {'w': 'ShotDamage'})['base'] == 'shot' and c('x', {'w': 'Att', 'scale': 0.4})['base'] == 'att'


@pytest.mark.parametrize('value,msg', [
    ('skil', 'damage'), ({'base': 'hp'}, 'base'), ({'scale': 1.0}, 'base'), ({'base': 'dps', 'scale': 0}, 'scale'),
    ({'base': 'dps', 'foo': 1}, 'foo'), ({'kind': 'magic', 'base': 'dps'}, 'kind'), ({'base': 'dps', 'fallback': -1}, 'fallback'),
    ({'w': 'DPS', 'add': 5}, 'add'), ({'w': 'DPS', 'default': 5}, 'default'), ({'w': 'Pierce'}, 'ShotDamage'), (3, 'damage'),
])
def test_check_damage_errors(game, value, msg):
    with pytest.raises(S().SpecError, match=msg):
        S().check_damage('skill 1 的节点 Shot', value)


def test_check_node_damage_and_derived_w_only_in_damage(game):                 # game 夹具把运行时放上导入路径
    fixed, _ = S().check_node('n', 'RayCast', {'damage': {'base': 'dps', 'scale': 0.7, 'fallback': 3.0}}, None)
    assert fixed['damage'] == {'kind': 'weapon', 'base': 'dps', 'scale': 0.7, 'fallback': 3.0}
    assert S().check_node('n', 'RayCast', {}, None)[0]['damage'] == 'skill'
    with pytest.raises(S().SpecError, match='damage'):       # 推导量只给伤害用：客户端用到的参数不能绑（它们在客户端没有同一个值）
        S().check_node('n', 'RayCast', {'distance': {'w': 'DPS'}}, None)
    assert S().damage_kind('weapon') == 'weapon' and S().damage_kind({'kind': 'skill', 'base': 'dps'}) == 'skill'
    assert S().damage_uses_weapon('weapon') and S().damage_uses_weapon({'kind': 'skill', 'base': 'dps'})
    assert S().damage_uses_weapon({'kind': 'weapon', 'base': 'skill'}) and not S().damage_uses_weapon('skill')
    assert S().damage_from_weapon({'kind': 'skill', 'base': 'att'}) and not S().damage_from_weapon({'kind': 'weapon', 'base': 'skill'})
    assert not S().damage_from_weapon('weapon')             # 字符串写法：伤害数仍由作者给（技能自己的 Att），不按武器输出


# ---- 运行时：假英雄 / 假武器 ----

def defs():
    return importlib.import_module('cl_item.defines')


class FakeWeapon(object):
    """照真游戏物品的读法：QueryAttrNet(属性)、Type()、GetComponent('Perform') 的 m_RepeatCnt / m_RepeatCold、QueryTmp('RepeatInfo')。"""

    def __init__(self, iID, sid=1002, att=12800, speed=300, traj=100, repeat=(3, 200), typ=None):
        self.m_ID, self.m_SID = iID, sid
        self.m_Type = defs().EQUIP_TYPE_MAINWEAPON if typ is None else typ
        self.attrs = {'Att': att, 'AttSpeed': speed, 'Trajectory': traj}
        self.perf = types.SimpleNamespace(m_RepeatCnt=repeat[0], m_RepeatCold=repeat[1])
        self.m_TmpData = {}

    def Type(self):
        return self.m_Type

    def QueryAttrNet(self, s):
        return self.attrs.get(s, 0)

    def GetComponent(self, s):
        return self.perf if s == 'Perform' else None

    def QueryTmp(self, k, d=0):
        return self.m_TmpData.get(k, d)


class FakeWield(object):
    def __init__(self, *items):
        self.items = list(items)
        self.held = items[0] if items else None

    def GetCurWeapon(self, iHoldPos=1):
        return self.held

    def GetItemByID(self, iID):
        for o in self.items:
            if o.m_ID == iID:
                return o
        return None


class FakeHero(object):
    def __init__(self, *items):
        self.m_ID = 7
        self.m_WieldCon = FakeWield(*items)
        self.forbid = []

    def Forbid(self, iRule, sReason):            # 形态登记了禁止规则时 _mode.enter / leave 调它
        self.forbid.append((iRule, sReason))

    def UnForbid(self, iRule, sReason):
        self.forbid.remove((iRule, sReason))


class Skill(FakeSkill):
    def GetAttack(self):
        return self.m_Game.GetObject(self.m_Base['AID'])


CANNON = {'pellets': 12, 'spread': 4.5, 'distance': 45.0, 'falloff': 0.3}


def _cannon(game, damage, hit=True, sid=9081, **node):
    dNode = dict(CANNON, damage=damage, **node)
    if hit:
        dNode['Hit'] = classmethod(lambda cls, skill: cls.deal(skill))
    declare_skill(game, sid=sid, nodes=[('Shot', 'RayCast', dNode)], attrs={'m_BaseAttrData': {'Att': 40000}})
    apply(game)
    return module(game, sid)


@pytest.fixture
def hits(monkeypatch):
    """记下每次 WeaponDamage / PerformDamage 调用时的 (受击者, m_Cache['Att'], m_Base['Weapon'])。"""
    A = importlib.import_module('cl_action')
    out = []
    monkeypatch.setattr(A, 'WeaponDamage', lambda oSkill, dW, dA, sendPFMsg=False: out.append(
        ('weapon', oSkill.m_Update.get('CurVID'), oSkill.m_Cache.get('Att'), oSkill.m_Base.get('Weapon'), dict(dW))))
    monkeypatch.setattr(A, 'PerformDamage', lambda oSkill, d, *a, **k: out.append(('skill', oSkill.m_Update.get('CurVID'), d['Att'], None, None)))
    return out


def _fire(oMod, hero, at=4.5, n=12, objects=None):
    """12 发里前 n 发打中 11 号怪（命中点在 (0, 0, at)，射程 45 米）。"""
    g = RayGame(lambda k, a, b: (11, (0, 0, at), (0, 1, 0)) if k < n else (-1, None, None))
    g.objects.update({11: FakeMonster(iID=11), 7: hero})
    g.objects.update(objects or {})
    skill = Skill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 45)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1}
    skill.m_Cache = {'Att': 40000}
    oMod.Action(skill)
    oMod.CCartoon0.End(skill)
    return skill


def _k(at, dist=45.0, falloff=0.3):
    return 1.0 - (1.0 - falloff) * min(1.0, at / dist)


def test_dps_base_per_pellet_and_weapon_identity(game, hits):
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7, 'fallback': 3.0})
    gun = FakeWeapon(501)
    skill = _fire(oMod, FakeHero(gun))
    want = int(round(80000 * 0.7 / 12 * _k(4.5)))           # 一发 = DPS × 0.7；每颗 = 总量 / 12 颗 × 距离衰减
    assert [h[:3] for h in hits] == [('weapon', 11, want)] * 12
    assert [h[3] for h in hits] == [501] * 12                # 结算期间这一击"来自主武器"（m_Base['Weapon']，同原版开枪）
    assert [h[4] for h in hits] == [{'Att': 100}] * 12       # 照原版：Att 换进 m_Cache 后打 100%
    assert skill.m_Cache['Att'] == 40000 and not skill.m_Base.get('Weapon')       # 都换回
    assert oMod.CPerform.m_UseCurWeapon == 1


def test_shot_and_att_bases(game, hits):
    oMod = _cannon(game, {'base': 'shot', 'scale': 0.5})
    _fire(oMod, FakeHero(FakeWeapon(501, att=6500, traj=900, speed=210, repeat=(1, 0))), at=0.0)
    assert [h[2] for h in hits] == [int(round(6500 * 9 * 0.5 / 12))] * 12     # 一发 = 一枪（9 颗 × Att）× 0.5
    del hits[:]
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=3)
    assert [h[2] for h in hits] == [int(round(12800 * 0.5 / 12))] * 3


def test_base_follows_weapon_attrs(game, hits):
    oMod = _cannon(game, {'base': 'dps', 'scale': 1.0})
    gun = FakeWeapon(501)
    hero = FakeHero(gun)
    _fire(oMod, hero, at=0.0, n=1)
    gun.attrs['Att'] = 25600                                  # 铭刻 / 秘卷改了武器属性（AttrChange）：下一次施放跟着变
    _fire(oMod, hero, at=0.0, n=1)
    gun.attrs['AttSpeed'] = 400                               # 射速：100 × (10000 // 1600) = 600；一轮 600 + 400 = 1000 打 3 发 -> 7.5 发 / 秒
    _fire(oMod, hero, at=0.0, n=1)
    gun.m_TmpData['RepeatInfo'] = ('x', 1, 0)                 # 临时改成单发（weapon.py:557-561 SetTmp('RepeatInfo')）：600 一发 -> 4.1667 发 / 秒
    _fire(oMod, hero, at=0.0, n=1)
    assert [h[2] for h in hits] == [int(round(v / 12)) for v in (80000, 160000, 25600 * 7.5, 25600 * 25 / 6.0)]


def test_weapon_element_during_hit(game, monkeypatch):
    # 技能（commonative）的 AttrCache 写进 ElementType = DAM_TYPE_NORMAL，盖掉合并进来的武器元素；结算这一击时换成来源武器的（元素伤害 / 元素异常累积随武器）
    D = importlib.import_module('cl_commondefines')
    A = importlib.import_module('cl_action')
    seen = []
    monkeypatch.setattr(A, 'WeaponDamage', lambda oSkill, dW, dA, sendPFMsg=False: seen.append(oSkill.m_Cache.get('ElementType')))
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7})
    gun = FakeWeapon(501)
    gun.m_ElementType = D.DAM_TYPE_FIRE
    g = RayGame(lambda k, a, b: (11, (0, 0, 1.0), (0, 1, 0)) if k % 12 == 0 else (-1, None, None))
    g.objects.update({11: FakeMonster(iID=11), 7: FakeHero(gun)})
    skill = Skill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 45)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1}
    skill.m_Cache = {'Att': 40000, 'ElementType': D.DAM_TYPE_NORMAL}
    oMod.Action(skill)
    oMod.CCartoon0.End(skill)
    assert seen == [D.DAM_TYPE_FIRE] and skill.m_Cache['ElementType'] == D.DAM_TYPE_NORMAL
    skill = Skill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 45)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1}
    skill.m_Cache = {'Att': 40000, 'ElementType': D.DAM_TYPE_THUNDER}          # 技能自己的元素被效果改过（感电）：照原版技能的优先
    oMod.Action(skill)
    oMod.CCartoon0.End(skill)
    assert seen == [D.DAM_TYPE_FIRE, D.DAM_TYPE_THUNDER]


def test_pellets_skip_center_ray_range_reduction(game, monkeypatch):
    # 合并进来的武器射程衰减（MaxReducePercent）在逐发结算时读的是中心射线的命中点：霰弹每发关掉它，由节点 falloff 按这一发的距离衰减
    A = importlib.import_module('cl_action')
    seen = []
    monkeypatch.setattr(A, 'WeaponDamage', lambda oSkill, dW, dA, sendPFMsg=False: seen.append(oSkill.m_Cache.get('MaxReducePercent')))
    for damage, sid in (({'base': 'dps', 'scale': 0.7}, 9081), ('weapon', 9082)):
        dNode = dict(CANNON, damage=damage, Hit=classmethod(lambda cls, skill: cls.deal(skill, None if isinstance(cls._gf_fixed['damage'], dict) else 1000)))
        declare_skill(game, sid=sid, nodes=[('Shot', 'RayCast', dNode)], attrs={'m_BaseAttrData': {'Att': 40000}})
    apply(game)
    for sid in (9081, 9082):
        g = RayGame(lambda k, a, b: (11, (0, 0, 1.0), (0, 1, 0)) if k % 12 == 0 else (-1, None, None))
        g.objects.update({11: FakeMonster(iID=11), 7: FakeHero(FakeWeapon(501))})
        skill = Skill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 45)}}, game=g)
        skill.m_Base = {'AID': 7, 'Scene': 1}
        skill.m_Cache = {'Att': 40000, 'MaxReducePercent': 80, 'ReduceDis': 15}
        module(game, sid).Action(skill)
        module(game, sid).CCartoon0.End(skill)
        assert skill.m_Cache['MaxReducePercent'] == 80
    assert seen == [0, 0]


def test_platform_default_when_no_hit_callback(game, hits):
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7}, hit=False)
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=2)
    assert [h[2] for h in hits] == [int(round(80000 * 0.7 / 12))] * 2


def test_ratio_argument_multiplies(game, hits):
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7}, hit=False, Hit=classmethod(lambda cls, skill: cls.deal(skill, 1.2)))
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=1)
    assert hits[0][2] == int(round(80000 * 0.7 / 12 * 1.2))


@pytest.mark.parametrize('items,why', [
    ((), 'no-weapon'),
    ((FakeWeapon(501, typ=4),), 'not-main-weapon'),                        # 基础武器位（锻造 / 初始武器）
    ((FakeWeapon(501, att=0),), 'no-damage'),
    ((FakeWeapon(501, speed=0),), 'no-damage'),
])
def test_fallback_to_skill_att(game, hits, monkeypatch, items, why):
    log = importlib.import_module('gfmod._log')
    lines = []
    monkeypatch.setattr(log, 'write', lambda s: lines.append(s))
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7, 'fallback': 3.0})
    skill = _fire(oMod, FakeHero(*items), at=0.0, n=2)
    assert [h[2] for h in hits] == [int(round(40000 * 3.0 / 12))] * 2       # 技能自己的 Att × fallback，按颗数分
    assert [h[3] for h in hits] == [None, None]                             # 不冒充武器
    assert not skill.m_Base.get('Weapon')
    assert any('GFDIAG wdamage' in s and 'fallback' in s and why in s for s in lines), lines


def test_skill_base_and_skill_kind(game, hits):
    oMod = _cannon(game, {'kind': 'skill', 'base': 'skill', 'scale': 3.0})
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=1)
    assert hits == [('skill', 11, int(round(40000 * 3.0 / 12)), None, None)]     # 技能伤害（PerformDamage），按技能自己的 Att
    del hits[:]
    oMod = _cannon(game, {'kind': 'skill', 'base': 'dps', 'scale': 0.7}, sid=9082)
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=1)
    assert hits == [('skill', 11, int(round(80000 * 0.7 / 12)), None, None)]     # 按武器输出定量、按技能伤害结算


def test_string_forms_unchanged(game, hits):
    declare_skill(game, nodes=[('Shot', 'RayCast', dict(CANNON, damage='weapon', Hit=classmethod(lambda cls, skill: cls.deal(skill, 1000))))],
                  attrs={'m_BaseAttrData': {'Att': 40000}})
    apply(game)
    oMod = module(game, 9081)
    assert not hasattr(oMod.CPerform, '_gf_wdamage')
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=2)
    assert [h[2:4] for h in hits] == [(1000, None)] * 2      # 作者给的 Att；不改 m_Base['Weapon']


def test_awaken_pellets_add_damage_share_uses_declared(game, hits, monkeypatch):
    # 觉醒加弹丸（"Shot.pellets" +6）：每颗仍是 总量 / 声明的 12 颗（同原版：额外弹道每条打满 100%），所以多出来的弹丸是加伤害
    aw = importlib.import_module('gfmod._awaken')
    monkeypatch.setattr(aw, 'adjust_node', lambda hero, sid, node, vals: dict(vals, pellets=vals['pellets'] + 6))
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7})
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=18)
    assert len(hits) == 18 and set(h[2] for h in hits) == {int(round(80000 * 0.7 / 12))}


def test_weapon_value_helper(game):
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7})
    seen = []
    oMod.CCartoon0.Hit = classmethod(lambda cls, skill: seen.append((cls.weapon_value(skill, 'DPS'), cls.weapon_value(skill, 'ShotDamage'),
                                                                    cls.weapon_value(skill, 'Att'), cls.weapon_value(skill, 'ShotsPerSecond'))))
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=1)
    assert seen == [(pytest.approx(80000.0), 12800, 12800, pytest.approx(6.25))]
    seen[:] = []
    _fire(oMod, FakeHero(), at=0.0, n=1)
    assert seen == [(None, None, None, None)]                # 没有可用的主武器


# ---- 形态内：按施放那一刻手持的主武器（切枪后下一发就按新的那把） ----

def _enter(game, hero, sId='fist'):
    M = importlib.import_module('gfmod._mode')
    return M.enter(hero, sId, 'test')


def _leave(game, hero):
    return importlib.import_module('gfmod._mode').leave(hero, 'test')


def test_stance_uses_weapon_held_at_each_cast(game, hits):
    oMod = _cannon(game, {'base': 'att', 'scale': 12.0})          # 每颗 = Att（12 颗 × Att / 12）
    a, b = FakeWeapon(501, att=10000), FakeWeapon(502, att=30000, sid=1201)
    hero = FakeHero(a, b)
    _enter(game, hero)
    _fire(oMod, hero, at=0.0, n=1)
    assert hits[-1][2:4] == (10000, 501)
    hero.m_WieldCon.held = b                                     # 形态内切枪：下一发就按新的那把
    _fire(oMod, hero, at=0.0, n=1)
    assert hits[-1][2:4] == (30000, 502)
    assert oMod.CPerform.GetMyItem(types.SimpleNamespace(m_Owner=7, m_Game=types.SimpleNamespace(GetObject=lambda i: hero), m_Item=0,
                                                         m_UseCurWeapon=1)) is b     # 技能缓存 / 事件合并的也是这把（GetMyItem）
    hero.m_WieldCon.held = a                                     # 切回来
    _fire(oMod, hero, at=0.0, n=1)
    assert hits[-1][2:4] == (10000, 501)
    _leave(game, hero)
    hero.m_WieldCon.held = b
    _fire(oMod, hero, at=0.0, n=1)                               # 形态外：同样是当前武器
    assert hits[-1][2:4] == (30000, 502)


def test_switch_mid_cast_keeps_this_cast(game, hits):
    # 每次施放在 Action 开头定下一次：这一发的 12 颗都按施放时那把，中途切枪只影响下一发
    oMod = _cannon(game, {'base': 'att', 'scale': 12.0})
    a, b = FakeWeapon(501, att=10000), FakeWeapon(502, att=30000, sid=1201)
    hero = FakeHero(a, b)
    _enter(game, hero)
    skill = _fire(oMod, hero, at=0.0, n=1)
    hero.m_WieldCon.held = b
    S = importlib.import_module('gfmod._wdamage')
    assert S.value(skill, 'Att', 9091) == 10000                  # 同一次施放的快照不变
    _leave(game, hero)


def test_stance_without_main_weapon_falls_back(game, hits):
    oMod = _cannon(game, {'base': 'att', 'scale': 12.0})
    hero = FakeHero()
    _enter(game, hero)
    hero.m_WieldCon.items.append(FakeWeapon(509, typ=4))
    hero.m_WieldCon.held = hero.m_WieldCon.items[0]              # 手里是基础武器位（不能作为来源）：回退到技能自己的 Att
    _fire(oMod, hero, at=0.0, n=1)
    assert hits[-1][2:4] == (int(round(40000 / 12.0)), None)
    hero.m_WieldCon.items.append(FakeWeapon(503))
    hero.m_WieldCon.held = hero.m_WieldCon.items[1]              # 切到主武器：下一发按它
    _fire(oMod, hero, at=0.0, n=1)
    assert hits[-1][3] == 503
    _leave(game, hero)


def test_get_my_item_falls_back_to_current(game):
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7})
    fund = FakeWeapon(509, typ=4)
    hero = FakeHero(fund)
    pf = types.SimpleNamespace(m_Owner=7, m_Game=types.SimpleNamespace(GetObject=lambda i: hero), m_Item=0, m_UseCurWeapon=1)
    assert oMod.CPerform.GetMyItem(pf) is fund                    # 不能作为输出来源时退回原版 m_UseCurWeapon 的当前武器（同 damage="weapon"）


def test_weapon_skill_uses_firing_weapon(game, hits):
    # 武器技能（kind="shoot"）：来源是开火的那把（m_Base['Weapon']，C2GSSkillStart 写进去的）；技能本来就带着武器号，结算时不改
    from test_weapon_fire import declare_fire
    declare_fire(game, nodes=[('Blast', 'DirectPos', {'damage': {'base': 'att', 'scale': 0.4}})])
    apply(game)
    oMod = module(game, 9701)
    assert 'GetMyItem' not in oMod.CPerform.__dict__              # 原版武器技能的 GetMyItem 就是自己的武器
    hero = FakeHero(FakeWeapon(501, att=10000), FakeWeapon(502, att=30000))
    g = RayGame(lambda k, x, y: (-1, None, None))
    g.objects[7] = hero
    skill = Skill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 1)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1, 'Weapon': 502}
    oMod.Action(skill)
    skill.m_Update['CurVID'] = 11
    oMod.CCartoon0.Hit(skill)                                     # 没写 Hit：平台按声明结算
    assert hits == [('weapon', 11, 12000, 502, {'Att': 100})] and skill.m_Base['Weapon'] == 502


def test_explosion_node_sends_pf_message(game, monkeypatch):
    # 爆炸节点（DirectPos explosion=True）同 fx.weapon_damage(explosion=True)：WeaponDamage(sendPFMsg=True) 再发 MSG_WAR_ATTACKPF（爆炸类铭刻）
    from test_weapon_fire import declare_fire
    A = importlib.import_module('cl_action')
    seen = []
    monkeypatch.setattr(A, 'WeaponDamage', lambda oSkill, dW, dA, sendPFMsg=False: seen.append(sendPFMsg))
    declare_fire(game, nodes=[('Blast', 'DirectPos', {'damage': {'base': 'att', 'scale': 1.0}, 'explosion': True})])
    apply(game)
    oMod = module(game, 9701)
    g = RayGame(lambda k, x, y: (-1, None, None))
    g.objects[7] = FakeHero(FakeWeapon(502))
    skill = Skill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 1)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1, 'Weapon': 502}
    oMod.Action(skill)
    skill.m_Update['CurVID'] = 11
    oMod.CCartoon0.Hit(skill)
    assert seen == [True]


def test_deal_to_other_victim_as_explosion(game, monkeypatch):
    # cls.deal_to(skill, 受击者, 倍率, explosion=)：同一套结算打给另一个敌人（CurVID 临时换成它）；explosion=True 按爆炸结算（爆炸类铭刻 / 秘卷认它）
    A = importlib.import_module('cl_action')
    seen, done = [], []
    monkeypatch.setattr(A, 'WeaponDamage', lambda oSkill, dW, dA, sendPFMsg=False: seen.append((oSkill.m_Update.get('CurVID'), oSkill.m_Cache.get('Att'), sendPFMsg)))

    def hit(cls, skill):
        cls.deal(skill)
        if not done:
            done.append(cls.deal_to(skill, 12, 3.0, explosion=True))
            done.append(cls.deal_to(skill, 13, 1.0))                     # 已死：不打
            done.append(skill.m_Update.get('CurVID'))
    oMod = _cannon(game, {'base': 'dps', 'scale': 0.7}, hit=False, Hit=classmethod(hit))
    _fire(oMod, FakeHero(FakeWeapon(501)), at=0.0, n=1, objects={12: FakeMonster(iID=12), 13: FakeMonster(iID=13, dead=True)})
    per = 80000 * 0.7 / 12
    assert seen == [(11, int(round(per)), False), (12, int(round(per * 3)), True)]
    assert done == [True, False, 11]                                      # 打完换回当前受击者
