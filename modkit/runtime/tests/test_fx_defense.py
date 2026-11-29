"""fx 的防御 / 控制查询：临时护盾（游戏的过量护盾 ExcessShield）、护盾的面板单位、本平台控制状态的查询。"""
import importlib

import pytest

from fakeworld import FakeGame, FakeUnit


def _fx(game):
    return importlib.import_module('gfmod._fx')


def test_shield_is_panel_units(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')                       # ShieldMax 5000（面板 50）
    assert _fx(game).shield(hero, 12) == 12 and hero.Shield() == 1200
    assert _fx(game).shield(hero, 100) == 38 and hero.Shield() == 5000      # 夹到上限
    assert _fx(game).shield(hero, 5) == 0


def test_overshield_adds_above_max_and_expires(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    hero.m_Shield = 5000
    assert _fx(game).overshield(hero, 20, 3.0) == 20
    assert hero.ExcessShield() == 2000 and hero.QueryAttr('ShieldMax') == 7000 and hero.Shield() == 7000
    w.seconds(2.9)
    assert hero.ExcessShield() == 2000
    w.seconds(0.2)
    assert hero.ExcessShield() == 0 and hero.QueryAttr('ShieldMax') == 5000 and hero.Shield() == 5000     # 没被打掉：整份收回


def test_overshield_partly_consumed_only_rest_removed(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    hero.m_Shield = 5000
    fx = _fx(game)
    fx.overshield(hero, 20, 2.0)
    w.seconds(0.5)
    fx.overshield(hero, 10, 4.0)
    hero.TrueModifyExcessAttr('Shield', -1500, 0)      # 受伤先扣过量（游戏 TrueModify 的 iCalExcess）
    assert hero.ExcessShield() == 1500
    w.seconds(1.6)                                      # 第一份到期：剩下的 1500 先算给还没到期的第二份（1000），第一份收回 500
    assert hero.ExcessShield() == 1000
    w.seconds(2.5)                                      # 第二份（0.5 秒时给、4 秒）到期
    assert hero.ExcessShield() == 0


def test_overshield_keeps_other_sources(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    hero.TrueModifyExcessAttr('Shield', 3000, 1)       # 原版遗物给的过量护盾
    _fx(game).overshield(hero, 10, 1.0)
    w.seconds(1.1)
    assert hero.ExcessShield() == 3000                  # 只收回自己给的


@pytest.mark.parametrize('amount,time', [(0, 1.0), (-1, 1.0), (5, 0), (5, 1000), (True, 1.0)])
def test_overshield_args(game, amount, time):
    w = FakeGame()
    with pytest.raises(ValueError):
        _fx(game).overshield(FakeUnit(w, 1, 'hero'), amount, time)


def test_is_controlled(game):
    w = FakeGame()
    fx = _fx(game)
    mob = FakeUnit(w, 5, 'monster')
    assert fx.is_controlled(mob) is None
    now = w.GetFrameNum()
    d, _ = fx.plan_control(None, 'knockback', now, 10, 30)
    setattr(mob, fx.CTRL_ATTR, d)
    assert fx.is_controlled(mob) == 'knockback'
    ctx = importlib.import_module('gfmod._ctx')
    assert ctx.Unit(mob).controlled == 'knockback'
    w.tick(31)
    assert fx.is_controlled(mob) is None and ctx.Unit(mob).controlled is None


# ---- 不可命中（fx.untargetable）：IsNeglectAttack 判 BLOCK + 不被怪物选中，结束时补回仇恨 ----

class _Agent(object):
    def __init__(self, hate=None, lock=None):
        self.data = {'HateData': hate or {}}
        self.lock = lock

    def GetData(self, k, d=None):
        return self.data.get(k, d)

    def SetData(self, k, v):
        self.data[k] = v

    def GetLockEnemy(self):
        return self.lock

    def SetLockEnemy(self, iID):
        self.lock = self.world.objects.get(iID) if iID else None


class _Scene(object):
    def __init__(self, world):
        self.world = world

    def GetObjectsByType(self, sType):
        return [i for i, o in self.world.objects.items() if getattr(o, 'm_Agent', None) is not None]


class _States(object):
    def __init__(self):
        self.sids = set()

    def GetItemBySID(self, sid):
        return sid in self.sids or None


def _arena():
    w = FakeGame()
    w.flags = {}
    w.SetPyFlag = lambda i, f, v: w.flags.__setitem__((i, f), v)
    w.m_SceneMgr = type('SM', (), {'GetScene': lambda self, s: _Scene(w)})()

    class Hero(FakeUnit):
        def IsNeglectAttack(self, oSkill):            # 真代码 CWarrior.IsNeglectAttack：死了才忽略
            return self.IsDead()
    hero = Hero(w, 1, 'hero')
    hero.m_Side, hero.m_State = 1, _States()
    mob = FakeUnit(w, 5, 'monster')
    mob.m_Side = 2
    mob.m_Agent = _Agent({1: {'Dam': {}, 'Hate': [500, 0], 'Immutable': 0}}, lock=hero)
    mob.m_Agent.world = w
    idle = FakeUnit(w, 6, 'monster')
    idle.m_Agent = _Agent()
    idle.m_Agent.world = w
    return w, hero, mob, idle


class _Sk(object):
    def __init__(self, side, attack=None):
        self.m_Cache = {'Side': side}
        self.m_Update = {}
        self.m_End = []
        self._a = attack

    def GetAttack(self):
        return self._a

    def AddEndFunc(self, f):
        self.m_End.append(f)


def test_untargetable_blocks_enemy_nodes_and_restores(game):
    fx = _fx(game)
    w, hero, mob, idle = _arena()
    cast = _Sk(1, hero)
    assert fx.untargetable(cast, time=5.0) is True
    assert hero.IsNeglectAttack(_Sk(2)) is True                 # 敌方节点：BLOCK
    assert hero.IsNeglectAttack(_Sk(1)) is False                # 自己 / 队友的照旧
    assert w.flags[(1, 32)] == 1 and fx.is_untargetable(hero)
    mob.m_Agent.data['HateData'].pop(1)                         # 标志开着时怪物把他从仇恨表删掉（monsteragent.UpdateHate）
    mob.m_Agent.lock = None
    for f in cast.m_End:                                        # 技能结束（含打断）
        f(cast)
    assert 'IsNeglectAttack' not in hero.__dict__ and w.flags[(1, 32)] == 0 and not fx.is_untargetable(hero)
    assert mob.m_Agent.data['HateData'][1]['Hate'][0] == 500 and mob.m_Agent.lock is hero     # 原来追他的怪接着追
    assert 1 not in idle.m_Agent.data['HateData']               # 原来没在追他的怪不会被拉过来


def test_untargetable_refcount_timer_and_vanilla_hiding(game):
    fx = _fx(game)
    w, hero, mob, idle = _arena()
    fx.untargetable(hero, time=1.0)
    fx.untargetable(hero, time=3.0)
    w.seconds(1.1)
    assert hero.IsNeglectAttack(_Sk(2)) is True                 # 还有一份
    hero.m_State.sids.add(33556)                                # 期间吃了原版隐身：结束时不清它的标志
    w.seconds(2.0)
    assert 'IsNeglectAttack' not in hero.__dict__ and w.flags[(1, 32)] == 1


def test_untargetable_keeps_previous_override(game):
    fx = _fx(game)
    w, hero, mob, idle = _arena()
    prev = lambda oSkill: 'vanilla'
    hero.IsNeglectAttack = prev                                  # 原版灵界狂潮选奖励时也换过它
    fx.untargetable(hero, time=1.0, drop_aggro=False)
    assert hero.IsNeglectAttack(_Sk(1)) == 'vanilla' and hero.IsNeglectAttack(_Sk(2)) is True and (1, 32) not in w.flags
    w.seconds(1.1)
    assert hero.IsNeglectAttack is prev
