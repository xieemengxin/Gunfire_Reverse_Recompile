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


def _hurt(hero, excess_lost):
    """受伤：先扣过量护盾（游戏 TrueModify 的 iCalExcess），然后 HPModifyDam 照例给受击者发 MSG_WAR_REVTOTALDAM（全被护盾吃掉也发，cl_warrior.py:1090）。"""
    from fakeworld import send
    hero.TrueModifyExcessAttr('Shield', -excess_lost, 0)
    send(hero, 'MSG_WAR_REVTOTALDAM', {'AID': 5, 'CurVID': hero.m_ID, 'TotalDam': [excess_lost, 0, 0], 'ExcessChange': [], 'DeductionDamage': 0})


def test_overshield_source_left_and_on_expire(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    hero.m_Shield = 5000
    fx = _fx(game)
    got = []
    assert fx.overshield(hero, 20, 2.0, source='guard', on_expire=lambda h, left: got.append(('a', h.m_ID, left))) == 20
    assert fx.overshield(hero, 15, 2.0, source='guard', on_expire=lambda h, left: got.append(('b', h.m_ID, left))) == 15
    assert len(hero._gfmod_overshield) == 1              # 同一来源、同一帧到期：合成一份（一个定时器、到期一次回调，回调取最新给的）
    fx.overshield(hero, 10, 4.0, source='relic')
    assert fx.overshield_left(hero, 'guard') == 35 and fx.overshield_left(hero, 'relic') == 10 and fx.overshield_left(hero) == 45
    _hurt(hero, 1500)                                    # 被打掉的 15 先算在先到期的那份（guard）上
    assert fx.overshield_left(hero, 'guard') == 20 and fx.overshield_left(hero, 'relic') == 10
    w.seconds(2.1)
    assert got == [('b', 1, 20)]                          # 到期：回调拿到这一份没被打掉的部分（面板数），随后收回
    assert fx.overshield_left(hero, 'guard') == 0 and hero.ExcessShield() == 1000
    assert fx.overshield_left(hero, 'nobody') == 0 and fx.overshield_left(FakeUnit(w, 2, 'hero')) == 0


def test_overshield_on_break_per_source(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    hero.m_Shield = 5000
    fx = _fx(game)
    broke = []
    fx.overshield(hero, 20, 3.0, source='guard', on_break=lambda h: broke.append(('first', h.m_ID)))
    w.seconds(0.5)
    fx.overshield(hero, 10, 3.0, source='guard', on_break=lambda h: broke.append(('second', h.m_ID)))
    fx.overshield(hero, 10, 3.0, source='relic')
    _hurt(hero, 2500)
    assert broke == []                                   # guard 还剩 5（被打掉的先算在先到期的那份上）
    _hurt(hero, 500)
    assert broke == [('second', 1)]                      # 同一来源合计打光：调一次（最近给的那份的回调）
    _hurt(hero, 300)                                     # 再挨打（扣的是 relic）：不重复
    assert broke == [('second', 1)] and fx.overshield_left(hero, 'relic') == 7
    fx.overshield(hero, 5, 1.0, source='guard', on_break=lambda h: broke.append(('third', h.m_ID)))
    _hurt(hero, 1200)                                    # 新给的 guard（1 秒）最先到期、先扣它；连同 relic 一起打光
    assert broke == [('second', 1), ('third', 1)]
    w.seconds(3.5)                                       # 到期收回不算"打光"
    assert broke == [('second', 1), ('third', 1)] and hero.ExcessShield() == 0
    assert hero.m_EvtCtrl.Count() == 0                   # 没有带 on_break 的份了：受伤监听撤掉


def test_overshield_expire_without_break_and_callback_errors_are_logged(game):
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    fx = _fx(game)
    broke = []
    fx.overshield(hero, 10, 1.0, source='guard', on_break=lambda h: broke.append(1), on_expire=lambda h, left: 1 / 0)
    assert hero.m_EvtCtrl.Count() == 1
    w.seconds(1.1)                                       # 回调出错：记日志，不影响收回
    assert broke == [] and hero.ExcessShield() == 0 and hero.m_EvtCtrl.Count() == 0
    with pytest.raises(ValueError):
        fx.overshield(hero, 10, 1.0, on_expire='x')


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


# ---- 技能存续期间的周期回调（fx.every_during） ----

class _LiveSkill(_Sk):
    def __init__(self, hero):
        super(_LiveSkill, self).__init__(1, hero)
        self.m_Base = {'AID': hero.m_ID, 'pfid': 9084}

    def end(self):                         # 真游戏 CSkill.Destory：先调 EndFunc，再清空 m_Base
        for f in self.m_End:
            f(self)
        self.m_Base = {}


def test_every_during_ticks_until_skill_end(game):
    fx = _fx(game)
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    sk = _LiveSkill(hero)
    seen = []
    fx.every_during(sk, 0.25, lambda s: seen.append(w.GetFrameNum()))
    w.seconds(1.0)
    assert len(seen) == 4
    sk.end()                               # 技能结束 / 被打断
    w.seconds(1.0)
    assert len(seen) == 4


def test_every_during_stops_on_false_death_and_error(game):
    fx = _fx(game)
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    n = []
    fx.every_during(_LiveSkill(hero), 0.25, lambda s: n.append(1) or len(n) < 2)      # 第二跳返回 False
    w.seconds(2.0)
    assert len(n) == 2
    m = []
    fx.every_during(_LiveSkill(hero), 0.25, lambda s: m.append(1))
    w.seconds(0.3)
    hero.dead = True
    w.seconds(1.0)
    assert len(m) == 1
    hero.dead = False
    fx.every_during(_LiveSkill(hero), 0.25, lambda s: 1 / 0)           # 作者代码抛异常：记日志后停
    w.seconds(1.0)
    with pytest.raises(ValueError):
        fx.every_during(_LiveSkill(hero), 0, lambda s: None)
