"""fx 的冷却 / 充能操作（觉醒常用）与击退的连带碰撞：
refund_charge（DelCoverColdTime：返还一格）、advance_recharge（ModifyColdTime：正在恢复的那一格按比例推进）、charges_left（GetCover）、
internal_cooldown（按键的内置冷却）、knockback(hit_others=)（被推的敌人沿途撞到别的敌人）。
冷却容器的假实现照真游戏 cl_container/performcon.py 的整格模型（不含暂停 / 缓存冷却）。"""
import importlib
import math

import pytest

from fakeworld import FakeGame, FakeUnit
from test_skill import FakeMonster, _knock_setup


def F():
    return importlib.import_module('gfmod._fx')


class Covers(object):
    """performcon 的冷却 / 充能（整格模型）：m_ColdTime[技能] = 全部格子恢复完的帧；可用格数 = 上限 - ⌈剩余 / 每格⌉。"""

    def __init__(self, game, cd_frames, max_cover):
        self.g, self.cd, self.max = game, cd_frames, max_cover
        self.m_ColdTime = {}
        self.sent = []

    def remain(self, sid):
        return max(0, self.m_ColdTime.get(sid, 0) - self.g.GetFrameNum())

    def InColdTime(self, sid):
        return 1 if self.remain(sid) > 0 else 0

    def use(self, sid):                                   # AddColdTime（UsePerform）：往后追加一格
        self.m_ColdTime[sid] = max(self.m_ColdTime.get(sid, 0), self.g.GetFrameNum()) + self.cd

    def GetCover(self, sid):
        if not self.InColdTime(sid):
            return self.max
        return self.max - (self.remain(sid) + self.cd - 1) // self.cd

    def GetMaxColdTime(self, sid):
        return self.cd if self.InColdTime(sid) else 0

    def GetNowCoverRemainTime(self, sid):
        return max(0, self.remain(sid) - self.cd * (self.max - 1 - self.GetCover(sid)))

    def ModifyColdTime(self, sid, iTime):                 # 真代码：减少量夹到当前这一格的剩余，GS2CColdTimeAdd
        if sid not in self.m_ColdTime:
            return
        iReal = max(-self.GetNowCoverRemainTime(sid), iTime)
        self.m_ColdTime[sid] += iReal
        self.sent.append(('modify', sid, iReal))

    def DelCoverColdTime(self, sid):                      # 真代码：总冷却减一格，GS2CColdTimeAdd
        iCd = self.GetMaxColdTime(sid)
        if not iCd or sid not in self.m_ColdTime:
            return
        self.m_ColdTime[sid] = max(0, self.m_ColdTime[sid] - iCd)
        self.sent.append(('del-cover', sid))


def _hero(cd=20, cover=4):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    hero.m_Perform = Covers(w, cd, cover)
    return w, hero


class Cast(object):
    def __init__(self, hero, sid):
        self.m_Update, self.m_Cache, self.m_Base = {}, {}, {'pfid': sid}
        self.m_Game = hero.m_Game
        self._h = hero

    def GetAttack(self):
        return self._h


def test_refund_charge_returns_whole_covers(game):
    w, hero = _hero(cd=20, cover=4)
    fx = F()
    for _ in range(3):
        hero.m_Perform.use(9091)
    assert fx.charges_left(hero, 9091) == 1
    assert fx.refund_charge(hero, 9091) == 1 and fx.charges_left(hero, 9091) == 2
    assert hero.m_Perform.sent == [('del-cover', 9091)]                  # 走容器自己的接口（GS2CColdTimeAdd 同步技能栏 / 准星）
    assert fx.refund_charge(Cast(hero, 9091), None, n=5) == 2             # 技能对象：缺省它自己的技能号；满了就停
    assert fx.charges_left(hero, 9091) == 4 and fx.refund_charge(hero, 9091) == 0
    hero.m_Perform.use(9081)
    assert fx.refund_charge(hero, 9081) == 1 and not hero.m_Perform.InColdTime(9081)    # 单格技能：冷却直接转好
    with pytest.raises(ValueError):
        fx.refund_charge(hero, 9091, n=0)


def test_advance_recharge_moves_current_cover_only(game):
    w, hero = _hero(cd=20, cover=4)
    fx = F()
    hero.m_Perform.use(9091)
    hero.m_Perform.use(9091)                                              # 两格在恢复：总 40 帧
    assert fx.advance_recharge(hero, 9091, 0.25) == pytest.approx(5 / 25.0)   # 正在恢复的那一格（20 帧）推进 25% = 5 帧
    assert hero.m_Perform.remain(9091) == 35
    fx.advance_recharge(hero, 9091, 1.0)                                  # 推满：只到这一格转好，不跨格
    assert hero.m_Perform.remain(9091) == 20 and fx.charges_left(hero, 9091) == 3
    w2, idle = _hero()
    assert fx.advance_recharge(idle, 9091, 0.5) == 0                     # 不在冷却中：什么都不做
    with pytest.raises(ValueError):
        fx.advance_recharge(hero, 9091, 0)
    with pytest.raises(ValueError):
        fx.advance_recharge(hero, 9091, 1.5)


def test_internal_cooldown(game):
    w, hero = _hero()
    fx = F()
    assert fx.internal_cooldown(hero, 'rebound', 3.0) is True
    assert fx.internal_cooldown(Cast(hero, 9081), 'rebound', 3.0) is False   # 技能对象按施放者算，同一个键
    assert fx.internal_cooldown(hero, 'other', 3.0) is True
    w.seconds(2.9)
    assert fx.internal_cooldown(hero, 'rebound', 3.0) is False
    w.seconds(0.2)
    assert fx.internal_cooldown(hero, 'rebound', 3.0) is True
    assert fx.internal_cooldown(hero, 'free', 0) is True and fx.internal_cooldown(hero, 'free', 0) is True
    assert fx.cooldown_ready(hero, 'rebound') is False and fx.cooldown_ready(hero, 'never') is True   # 只查不占
    with pytest.raises(ValueError):
        fx.internal_cooldown(hero, 'x', -1)


def test_once_per_control_period(game):
    # 每段连续的控制（击飞 / 击退 / 击晕，被新的一次在结束前续上算同一段）里每个 key 只触发一次（"打受控的敌人引爆，每次受控一次"）
    fx = F()
    w = FakeGame()
    mob = FakeUnit(w, 5, 'monster')
    assert fx.once_per_control(mob, 'boom') is False                     # 没受控
    d, _ = fx.plan_control(None, 'knock', w.GetFrameNum(), 10, 20)
    setattr(mob, fx.CTRL_ATTR, d)
    assert fx.once_per_control(mob, 'boom') is True
    assert fx.once_per_control(mob, 'boom') is False and fx.once_per_control(mob, 'other') is True
    w.tick(15)
    d, _ = fx.plan_control(fx.ctrl_of(mob, w.GetFrameNum()), 'stun', w.GetFrameNum(), 0, 30)    # 结束前又被击晕：同一段，延到 45 帧
    setattr(mob, fx.CTRL_ATTR, d)
    w.tick(10)
    assert fx.once_per_control(mob, 'boom') is False
    w.tick(30)
    assert fx.once_per_control(mob, 'boom') is False                     # 控制结束
    d, _ = fx.plan_control(None, 'launch', w.GetFrameNum(), 10, 20)
    setattr(mob, fx.CTRL_ATTR, d)
    assert fx.once_per_control(mob, 'boom') is True                      # 新的一段


def test_chance_uses_shared_rng(game, monkeypatch):
    import random
    fx = F()
    E = importlib.import_module('gfmod._effect')
    monkeypatch.setattr(E, 'g_Rng', random.Random(7))
    first = random.Random(7).random()
    assert fx.chance(0.25) is (first < 0.25)                             # 与被动 chance= 同一个随机源（测试可换种子）
    assert fx.chance(0) is False and fx.chance(1) is True
    with pytest.raises(ValueError):
        fx.chance(1.5)


# ---- 击退：被推的敌人沿途撞到别的敌人 ----

def _crowd(game, *others):
    acts = importlib.import_module('cl_action')
    del acts.g_Calls[:]
    skill, m, snet = _knock_setup(game, pos=(0.0, 0.0, 0.0))
    g = skill.m_Game
    for o in (m,) + others:
        o.m_Game, o.m_Scene = g, 1
        g.objects[o.m_ID] = o
    return skill, m, acts


def _steps(m, path):
    """按路径逐步推进：每一步把被推的怪放到下一个位置再跑采样定时器；返回跑了几步。"""
    n = 0
    for pos in path:
        if 'gfmod_knock_collide' not in m.timers:
            break
        fn, delay = m.timers.pop('gfmod_knock_collide')
        assert delay == 2
        m.pos = pos
        fn()
        n += 1
    return n


def test_knockback_hit_others_once_per_push(game):
    ahead = FakeMonster(11, pos=(3.0, 0.0, 0.0))
    behind = FakeMonster(12, pos=(-1.0, 0.0, 0.0))
    aside = FakeMonster(13, pos=(3.0, 0.0, 4.0))
    boss = FakeMonster(14, pos=(5.0, 0.0, 0.5), fight=importlib.import_module('cl_commondefines').WARRIOR_BOSS)
    skill, m, acts = _crowd(game, ahead, behind, aside, boss)
    fx = F()
    assert fx.knockback(skill, dir=(1, 0, 0), distance=8.0, time=0.4, stun=0.3, hit_others={'att': 500, 'stun': 0.6, 'radius': 1.5})
    assert _steps(m, [(1.0, 0.0, 0.0)]) == 1
    assert [c for c in acts.g_Calls if c[0] == 'PerformDamage'] == []          # 还没撞到（身后那只不算：在起点后方）
    assert _steps(m, [(2.0, 0.0, 0.0)]) == 1
    assert ('PerformDamage', 11, {'Att': 500}) in acts.g_Calls                  # 撞到前面那只：追加伤害 + 击晕
    assert ahead.m_ImmobilizeSource.get('gfmod_stun')
    assert skill.m_Update['CurVID'] == 5                                         # 追加伤害后 CurVID 还原
    n = _steps(m, [(3.0, 0.0, 0.0), (4.5, 0.0, 0.0), (6.0, 0.0, 0.0), (7.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    assert n == 3 and 'gfmod_knock_collide' not in m.timers                      # 推完（0.4 秒 = 10 帧，每 2 帧一次）就停
    hits = [c[1] for c in acts.g_Calls if c[0] == 'PerformDamage']
    assert hits == [11, 14]                                                      # 每只只算一次；Boss 吃伤害、不吃击晕
    assert not boss.m_ImmobilizeSource and 12 not in hits and 13 not in hits


def test_knockback_hit_others_needs_live_skill_for_damage(game):
    ahead = FakeMonster(11, pos=(1.0, 0.0, 0.0))
    skill, m, acts = _crowd(game, ahead)
    fx = F()
    assert fx.knockback(skill, dir=(1, 0, 0), distance=6.0, time=0.4, hit_others={'att': 500, 'stun': 0})
    skill.m_Base = None                                                          # 技能已经结束：只能不追加伤害
    _steps(m, [(0.5, 0.0, 0.0)])
    assert [c for c in acts.g_Calls if c[0] == 'PerformDamage'] == [] and not ahead.m_ImmobilizeSource


@pytest.mark.parametrize('bad', [{'att': -1}, {'stun': 9}, {'radius': 0}, {'radius': 9}, {'oops': 1}, 'x', {'att': True}])
def test_knockback_hit_others_args(game, bad):
    skill, m, snet = _knock_setup(game)
    with pytest.raises(ValueError):
        F().knockback(skill, dir=(1, 0, 0), hit_others=bad)
    assert m.pushes == []
