"""@state：声明校验、CState 子类生成与登记（g_StateModule / g_State、回滚）、加 / 刷新 / 叠层 / 到期 / 周期 / 进入离开回调 / 死亡移除 /
状态内的事件监听、移除与按标签驱散、复用原生状态号。假 cl_state 照真游戏 AddState 的叠加规则（REFRESH 返回 None 并调 Refresh、SYNC 限实例数、EXCLUDE 拒绝、REPLACE 顶替）。"""
import importlib
import sys

import pytest

from fakeworld import FakeGame, FakeUnit, damage_msg, send
from test_passive import declare_passive


def S():
    return importlib.import_module('gfmod._state')


def declare_state(game, sid=51001, body=None, mod='alpha', name='灼烧', **meta):
    d = {'__module__': 'gfmods.%s.x' % mod}
    d.update(body or {})
    cls = type('State%d' % sid, (object,), d)
    return game.gfmod.state(sid, name=name, **meta)(cls)


def apply(game):
    return game.gfmod._registry.apply()


def world():
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero')
    mob = FakeUnit(w, 5, 'monster', pos=(3.0, 0.0, 0.0), hp=100000)
    return w, hero, mob


def test_registers_state_class(game):
    declare_state(game, kind='debuff', duration=5.0, max_stacks=5, effect='Res/Effects/Prefabs/common/burn')
    apply(game)
    cs = importlib.import_module('cl_state')
    oMod = cs.g_StateModule[51001]
    c = oMod.CState
    D = importlib.import_module('cl_commondefines')
    assert oMod.__name__ == 'gfmods_gen.state.st51001' and sys.modules[oMod.__name__] is oMod and cs.GetStateClass(51001) is c
    assert 51001 in game.pc.g_State and 1002 in game.pc.g_State          # 并进状态号表（只读元组整体重绑）
    assert issubclass(c, cs.CState) and c.m_Name == '灼烧' and c.m_Type == D.STATE_CLS_ABNORMAL and c.m_EffType == D.STATE_EFF_NONE
    assert c.m_AddType == D.STATE_ADD_REFRESH and c.m_MaxCount == 5 and c.m_SyncMax == 0 and c.m_ShowStateCnt == 1
    assert c.m_DieRemove == 1 and c.m_IsShow == 1 and c.m_GameBroadcast == 1 and c.m_SaveToRecord == 0
    assert set(c.m_CountFunc) == {'action'} and set(c.m_RefreshFunc) == {'action'}


def test_reapply_and_rollback(game):
    declare_state(game)
    apply(game)
    oMod = importlib.import_module('cl_state').g_StateModule[51001]
    apply(game)
    assert importlib.import_module('cl_state').g_StateModule[51001] is oMod and list(game.pc.g_State).count(51001) == 1
    # 再声明一个坏的：整轮回滚，表回到上一轮结束时（51001 仍在）
    declare_state(game, sid=51002, stack='sideways')
    with pytest.raises(ValueError, match='stack'):
        apply(game)
    assert 51001 in game.pc.g_State and 51002 not in game.pc.g_State and set(S().g_Specs) == {51001}


def test_rollback_from_empty(game):
    declare_state(game)
    declare_state(game, sid=51002, kind='curse')
    with pytest.raises(ValueError, match='kind'):
        apply(game)
    assert 51001 not in importlib.import_module('cl_state').g_StateModule and 51001 not in game.pc.g_State


@pytest.mark.parametrize('kw,msg', [
    ({'sid': 45000}, '2 bytes'),
    ({'sid': 65536}, '2 bytes'),
    ({'duration': -1}, 'duration'),
    ({'max_stacks': 0}, 'max_stacks'),
    ({'save': True, 'duration': 5.0}, 'permanent'),
    ({'tags': 'fire'}, 'tags'),
    ({'effect': ''}, 'effect'),
    ({'effect': 'fx/burn'}, 'effect'),
    ({'show': 1}, 'show'),
])
def test_invalid(game, kw, msg):
    declare_state(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_sid_used_by_game(game):
    importlib.import_module('cl_state').g_StateModule[51001] = type(sys)('cl_platformdata.pc.state.st51001')
    declare_state(game)
    with pytest.raises(ValueError, match='already used by the game'):
        apply(game)


def test_refresh_stacks_attrs_and_expiry(game):
    seen = []
    A = game.gfmod.A
    declare_state(game, duration=2.0, max_stacks=3, body={
        'attrs': [A.pct('MoveSpeed', -10)],
        'on_enter': classmethod(lambda cls, ctx: seen.append(('enter', ctx.stacks, ctx.source.id))),
        'on_stack': classmethod(lambda cls, ctx: seen.append(('stack', ctx.old_stacks, ctx.stacks))),
        'on_leave': classmethod(lambda cls, ctx: seen.append(('leave', ctx.why)))})
    apply(game)
    w, hero, mob = world()
    st = game.gfmod.fx.state(mob, 51001, source=hero)
    assert st is not None and st.m_Enable and S().stacks(mob, 51001) == 1 and mob.QueryAttr('MoveSpeed') == 450
    w.seconds(1.0)
    st2 = game.gfmod.fx.state(mob, 51001, source=hero, stacks=1)      # 刷新：同一实例，层数 +1，时长回到 2 秒
    assert st2 is st and S().stacks(mob, 51001) == 2 and mob.QueryAttr('MoveSpeed') == 400
    game.gfmod.fx.state(mob, 51001, source=hero, stacks=5)
    assert S().stacks(mob, 51001) == 3 and mob.QueryAttr('MoveSpeed') == 350            # 夹到 max_stacks
    assert seen == [('enter', 1, 1), ('stack', 1, 2), ('stack', 2, 3)]
    w.seconds(1.9)
    assert S().stacks(mob, 51001) == 3                     # 刷新过：还没到期
    w.seconds(0.2)
    assert S().stacks(mob, 51001) == 0 and mob.QueryAttr('MoveSpeed') == 500 and seen[-1] == ('leave', 'expire')


def test_independent_extend_keep_replace(game):
    declare_state(game, sid=51002, stack='independent', max_stacks=2, duration=1.0)
    declare_state(game, sid=51003, stack='keep', duration=1.0)
    declare_state(game, sid=51004, stack='replace', duration=1.0, body={'on_leave': classmethod(lambda cls, ctx: seen.append(ctx.why))})
    declare_state(game, sid=51005, stack='extend', duration=1.0)
    seen = []
    apply(game)
    w, hero, mob = world()
    fx = game.gfmod.fx
    a = fx.state(mob, 51002)
    w.seconds(0.5)
    b = fx.state(mob, 51002)
    assert a is not b and S().stacks(mob, 51002) == 2 and fx.state(mob, 51002) is a      # 满了：不加新实例
    w.seconds(0.6)
    assert S().stacks(mob, 51002) == 1                     # 各自计时：第一个到期了
    k = fx.state(mob, 51003)
    assert fx.state(mob, 51003) is k and S().stacks(mob, 51003) == 1
    r1 = fx.state(mob, 51004)
    r2 = fx.state(mob, 51004)
    assert r1 is not r2 and seen == ['removed'] and S().stacks(mob, 51004) == 1
    e = fx.state(mob, 51005, time=1.0)
    fx.state(mob, 51005, time=1.0)
    assert e.GetRemainTime() == 50                         # 累加时长（2 秒 = 50 帧）


def test_dot_every_and_source_credit(game):
    every = game.gfmod.every
    declare_state(game, duration=3.0, max_stacks=5, body={'tick': every(1.0)(lambda cls, ctx: ctx.damage(ctx.owner, 30 * ctx.stacks, element='fire'))})
    apply(game)
    w, hero, mob = world()
    act = importlib.import_module('cl_action')
    del act.g_Calls[:]
    game.gfmod.fx.state(mob, 51001, source=hero, stacks=2)
    w.seconds(2.0)
    D = importlib.import_module('cl_commondefines')
    calls = [c for c in act.g_Calls if c[0] == 'StateReceiveDam']
    assert calls == [('StateReceiveDam', 5, 1, 6000, D.DAM_TYPE_FIRE, 51001)] * 2         # 来源 = 加状态的英雄（伤害 / 击杀归他）
    assert mob.damage_taken[0][:2] == (1, 6000)
    w.seconds(2.0)
    assert len([c for c in act.g_Calls if c[0] == 'StateReceiveDam']) == 2 and not [k for k in w.timers if 'gfmod-every' in k[1]]   # 到期后周期停


def test_listen_inside_state_and_remove(game):
    on = game.gfmod.on
    seen = []
    declare_state(game, kind='buff', tags=['guard'], body={'block': on('take_damage')(lambda cls, ctx: (seen.append(ctx.stacks), ctx.damage_factor(pct=-30, side='victim')))})
    apply(game)
    w, hero, mob = world()
    game.gfmod.fx.state(hero, 51001)                      # 永久（duration None）
    d = send(hero, 'MSG_WAR_RECEIVEDAMED', damage_msg(mob, hero, 1000))
    D = importlib.import_module('cl_commondefines')
    st = hero.m_State.GetItemBySID(51001)
    assert seen == [1] and d['DamFactor'][D.OBJ_VICTIM] == {st.Key(): (0, -3000, 0)}
    assert game.gfmod.fx.dispel(hero, 'guard') == 1 and S().stacks(hero, 51001) == 0
    send(hero, 'MSG_WAR_RECEIVEDAMED', damage_msg(mob, hero, 1000))
    assert seen == [1] and hero.m_EvtCtrl.Count() == 0


def test_die_remove_and_dead_target(game):
    seen = []
    declare_state(game, body={'on_leave': classmethod(lambda cls, ctx: seen.append(ctx.why))})
    declare_state(game, sid=51002, die_remove=False)
    apply(game)
    w, hero, mob = world()
    fx = game.gfmod.fx
    fx.state(hero, 51001)
    fx.state(hero, 51002)
    hero.die()
    assert seen == ['died'] and S().stacks(hero, 51001) == 0 and S().stacks(hero, 51002) == 1     # die_remove=False 的残留（游戏基类缺省）
    assert fx.state(hero, 51001) is None                  # 死亡目标不加
    assert S().states_of(hero) == {51002: 1}


def test_debuff_blocked_by_immunity(game):
    declare_state(game, kind='debuff')
    apply(game)
    w, hero, mob = world()
    mob.immune_debuff = True                               # FIGHT_KEY_IGNOREDEBUFF（无敌也带它）
    assert game.gfmod.fx.state(mob, 51001) is None


def test_native_state_reuse(game):
    apply(game)
    w, hero, mob = world()
    cs = importlib.import_module('cl_state')
    del cs.g_Added[:]
    st = game.gfmod.fx.state(mob, 20026, time=5.0, source=hero, args={'AbnormalSourceDam': 900})
    D = importlib.import_module('cl_commondefines')
    (iTarget, iSid, iType, iFrames, dState), = cs.g_Added
    assert (iTarget, iSid, iType, iFrames) == (5, 20026, D.STATE_TIME_LIMIT, 125) and st.enabled == 1     # 5 秒 = 125 帧；加完必须 Enable
    assert dState['AID'] == 1 and dState['arg']['AbnormalSourceDam'] == 900 and dState['RS'].Query('Item', 0) == 0
    game.gfmod.fx.state(mob, 20026)
    assert cs.g_Added[-1][2:4] == (D.STATE_TIME_FOREVER, 0)                                               # 不给时长：永久（LIMIT 配 0 帧会立刻到期）


def test_passive_applies_state_on_hit(game):
    on = game.gfmod.on
    declare_state(game, duration=4.0, max_stacks=5)
    declare_passive(game, body={'ignite': on('weapon_hit', chance=1.0)(lambda cls, ctx: ctx.add_state(ctx.victim, 51001, stacks=1))})
    apply(game)
    w, hero, mob = world()
    game.gfmod.grant(hero, 18601)
    for _ in range(3):
        send(hero, 'MSG_WAR_ATTACK', damage_msg(hero, mob, 1000), sub=1)
    st = mob.m_State.GetItemBySID(51001)
    assert S().stacks(mob, 51001) == 3 and st.m_StateInfo['AID'] == 1 and st.m_StateInfo['RS'].m_Perform == 18601
    assert S().inspect_state(51001)['in_g_State'] and S().inspect_state(51001)['stack'] == 'refresh'


def test_reenable_keeps_stacks(game):
    declare_state(game, max_stacks=5, body={'attrs': [game.gfmod.A.pct('MoveSpeed', -10)]})
    apply(game)
    w, hero, mob = world()
    st = game.gfmod.fx.state(mob, 51001, stacks=3)
    assert S().stacks(mob, 51001) == 3 and mob.QueryAttr('MoveSpeed') == 350
    st.Disable(mob)                                        # 离场 / 队友 AI 接管：游戏 DisableAllState，实例留在容器里
    assert mob.QueryAttr('MoveSpeed') == 500
    st.Enable(mob)                                         # 回来：层数不变、不再加层
    assert S().stacks(mob, 51001) == 3 and mob.QueryAttr('MoveSpeed') == 350
