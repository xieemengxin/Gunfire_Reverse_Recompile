"""@passive：声明校验、模块生成与登记（幂等 / 每局重登记 / 回滚）、挂到英雄、授予 / 移除、事件触发与 ctx 字段、属性修正生效与撤销、周期、死亡与复活。
消息按游戏的方式发（假 cl_msgcenter.SendMsg：子键 + 基键、按生命周期键存回调），被动走游戏的生命周期（假 CLifeCycle：停用时注销监听 / 定时器 / 属性）。"""
import importlib
import sys

import pytest

from fakeworld import FakeGame, FakeUnit, damage_msg, send


def P():
    return importlib.import_module('gfmod._passive')


def declare_passive(game, sid=18601, body=None, mod='alpha', **meta):
    d = {'__module__': 'gfmods.%s.x' % mod}
    d.update(body or {})
    cls = type('Passive%d' % sid, (object,), d)
    return game.gfmod.passive(sid, **meta)(cls)


def apply(game):
    return game.gfmod._registry.apply()


def world():
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero', hp=10000)
    mob = FakeUnit(w, 5, 'monster', pos=(3.0, 0.0, 0.0))
    elite = FakeUnit(w, 6, 'elite', pos=(4.0, 0.0, 0.0))
    return w, hero, mob, elite


def kill(hero, victim):
    return send(hero, 'MSG_WAR_KILL', {'VID': victim.m_ID, 'AID': hero.m_ID}, sub=1)


# ---- 声明与登记 ----
def test_registers_native_passive_module(game):
    on = game.gfmod.on
    declare_passive(game, body={'attrs': [game.gfmod.A.add('HPMax', 800)],
                                'heal': on('kill')(lambda cls, ctx: None)}, name={'SimpleCN': '嗜血'})
    apply(game)
    oMod = game.cl_perform.g_PerformModule[18601]
    c = oMod.CPerform
    assert oMod.__name__ == 'gfmods_gen.passive.p18601' and sys.modules[oMod.__name__] is oMod
    assert importlib.import_module('cl_perform.load').g_PerformPath[18601] == 'gfmods_gen.passive'
    assert issubclass(c, importlib.import_module('cl_perform.passive').CPerform) and c.m_PFType == 0x4000
    assert c.m_Name == '嗜血' and c.m_MaxLevel == 1 and set(c.m_EnableActionInfo) == {1} and set(c.m_CBFuncAction) == {0}
    assert c.m_DieDisable == 1                     # 缺省死亡 / 倒地时停用（游戏的 DieDisablePassive 读它；基类没有缺省值）
    assert game.cl_perform.GetPerformModule(18601) is c


def test_reapply_idempotent_and_reregistered_each_round(game):
    declare_passive(game)
    apply(game)
    oMod = game.cl_perform.g_PerformModule[18601]
    apply(game)
    apply(game)
    assert game.cl_perform.g_PerformModule[18601] is oMod           # 同一个模块对象，跨轮复用
    # 游戏重置了表（换局后表里没有我们的号）：下一轮重新登记
    game.cl_perform.g_PerformModule = {}
    apply(game)
    assert game.cl_perform.g_PerformModule[18601] is oMod


def test_failed_round_rolls_back(game):
    declare_passive(game)
    game.gfmod._registry.declare('hero', 'alpha', 501, 220, type('H', (object,), {'__module__': 'gfmods.alpha.x'}),
                                 {'name': 'h', 'passives': [18699]})    # 引用了不存在的被动：整轮失败
    with pytest.raises(ValueError, match='18699'):
        apply(game)
    assert 18601 not in game.cl_perform.g_PerformModule and not P().g_Specs


@pytest.mark.parametrize('kw,msg', [
    ({'sid': 9050}, 'passive range'),
    ({'sid': 18601, 'max_level': 9}, 'max_level'),
    ({'sid': 18601, 'body': {'bad': 'on:nope'}}, 'unknown event'),
    ({'sid': 18601, 'body': {'attrs': [{'attr': 'HpMax', 'add': 1}]}}, 'unknown attribute'),
    ({'sid': 18601, 'body': {'attrs': [{'attr': 'HPMax', 'add': [1, 2]}]}}, 'one per level'),
    ({'sid': 18601, 'body': {'m_Name': 'x'}}, 'cannot be set'),
    ({'sid': 18601, 'body': {'bad': 'cooldown'}}, 'cooldown'),
    ({'sid': 18601, 'body': {'bad': 'every'}}, 'seconds'),
])
def test_invalid_declarations(game, kw, msg):
    kw = dict(kw)
    body = dict(kw.pop('body', {}))
    if body.get('bad') == 'on:nope':
        body['bad'] = game.gfmod.on('explode_everything')(lambda cls, ctx: None)
    elif body.get('bad') == 'cooldown':
        body['bad'] = game.gfmod.on('kill', cooldown=-1)(lambda cls, ctx: None)
    elif body.get('bad') == 'every':
        body['bad'] = game.gfmod.every(0)(lambda cls, ctx: None)
    declare_passive(game, body=body, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_sid_clashes(game):
    game.cl_perform.g_PerformModule[18601] = type(sys)('cl_platformdata.pc.passive.p18601')    # 游戏自己的
    declare_passive(game)
    with pytest.raises(ValueError, match='already used by the game'):
        apply(game)


def test_sid_clash_with_awaken(game):
    from test_awaken import declare_awaken, skills
    from test_hero_scratch import declare_scratch
    skills(game)
    declare_scratch(game)
    declare_awaken(game, sid=18601)
    declare_passive(game)
    with pytest.raises(ValueError, match='also declared'):
        apply(game)


# ---- 宿主 ----
def test_hero_passives_go_into_perform_list(game):
    from test_hero import declare_hero
    declare_passive(game)
    declare_hero(game)
    d = game.gfmod._registry.declarations('hero')[0]
    d['meta']['passives'] = [18601]
    apply(game)
    assert 18601 in game.cl_hero.GetHeroData(501).m_PerformList
    assert P().inspect_passive(18601)['heroes'] == [501]


def test_grant_and_revoke_apply_and_undo_attrs(game):
    A = game.gfmod.A
    declare_passive(game, body={'attrs': [A.add('HPMax', 800), A.pct('MoveSpeed', 10), A.dealt(15), A.taken(-20), A.add('RShield', 5)]})
    apply(game)
    w, hero, mob, elite = world()
    assert hero.QueryAttr('HPMax') == 10000
    pf = game.gfmod.grant(hero, 18601)
    assert pf is not None and pf.m_Enable
    assert hero.QueryAttr('HPMax') == 10800 and hero.QueryAttr('MoveSpeed') == 550 and hero.QueryAttr('RShield') == 15
    assert list(hero.m_BaseDamRatio.values()) == [(0, 1500, 0)] and list(hero.m_BaseRecvDamRatio.values()) == [(0, -2000, 0)]
    assert P().passives_of(hero) == {18601: (1, True)}
    assert game.gfmod.revoke(hero, 18601) is True
    assert hero.QueryAttr('HPMax') == 10000 and hero.QueryAttr('MoveSpeed') == 500 and not hero.m_BaseDamRatio and not hero.m_BaseRecvDamRatio
    assert game.gfmod.revoke(hero, 18601) is False and P().passives_of(hero) == {}


def test_attr_missing_on_target_is_skipped(game):
    declare_passive(game, body={'attrs': [game.gfmod.A.add('Toughness', 10), game.gfmod.A.add('HPMax', 100)]})
    apply(game)
    w, hero, mob, elite = world()                     # 假英雄没有 Toughness：跳过（真游戏 AttrChange 会 KeyError）
    game.gfmod.grant(hero, 18601)
    assert hero.QueryAttr('HPMax') == 10100


def test_levels(game):
    declare_passive(game, max_level=3, body={'attrs': [game.gfmod.A.add('HPMax', [100, 200, 300])]})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601, level=2)
    assert hero.QueryAttr('HPMax') == 10200
    game.gfmod.grant(hero, 18601, level=3)               # 已有：改等级（游戏 SetLevel：先停后开）
    assert hero.QueryAttr('HPMax') == 10300
    with pytest.raises(ValueError):
        game.gfmod.grant(hero, 18601, level=4)


def test_on_gain_on_lose_same_signature_as_awaken(game):
    seen = []
    declare_passive(game, body={'on_gain': classmethod(lambda cls, hero, lvl: seen.append(('gain', hero.m_ID, lvl))),
                                'on_lose': classmethod(lambda cls, hero, lvl: seen.append(('lose', hero.m_ID, lvl)))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    game.gfmod.revoke(hero, 18601)
    assert seen == [('gain', 1, 1), ('lose', 1, 1)]


# ---- 事件 ----
def test_kill_heal_with_condition(game):
    on = game.gfmod.on
    declare_passive(game, body={'heal': on('kill', when=lambda ctx: ctx.victim.is_elite)(lambda cls, ctx: ctx.owner.heal(ratio=0.05))})
    apply(game)
    w, hero, mob, elite = world()
    hero.m_HP = 5000
    game.gfmod.grant(hero, 18601)
    kill(hero, mob)
    assert hero.m_HP == 5000                      # 普通怪：条件不过
    kill(hero, elite)
    assert hero.m_HP == 5500 and hero.cured == [(1, 500)]
    game.gfmod.revoke(hero, 18601)
    kill(hero, elite)
    assert hero.m_HP == 5500                      # 移除后不再监听（游戏注销了回调）
    assert hero.m_EvtCtrl.Count() == 0


def test_same_message_handlers_share_one_native_listener(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'a': on('deal_damage')(lambda cls, ctx: seen.append('a')),
                                'b': on('crit')(lambda cls, ctx: seen.append('b')),
                                'c': on('kill')(lambda cls, ctx: seen.append('c'))})
    apply(game)
    c = game.cl_perform.g_PerformModule[18601].CPerform
    assert len(c.m_CBFuncAction) == 2            # deal_damage 与 crit 是同一条消息：合成一组（游戏按生命周期键存，同键会被顶掉）
    w, hero, mob, elite = world()
    act = importlib.import_module('cl_action')
    del act.g_Listens[:]
    game.gfmod.grant(hero, 18601)
    import cl_msgcenter
    assert sorted((m, s) for _, m, s, _, _ in act.g_Listens) == sorted([(cl_msgcenter.MSG_WAR_RECEIVEDAM, 1), (cl_msgcenter.MSG_WAR_KILL, 1)])
    send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000), sub=1)
    assert seen == ['a']                          # 没打中弱点：crit 不触发
    send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000, weak=True), sub=1)
    assert seen == ['a', 'a', 'b']
    send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000), sub=2)     # 打可破坏物（子消息 BUILD）：只认活物
    assert seen == ['a', 'a', 'b']


def test_damage_ctx_fields_and_damage_factor(game):
    on = game.gfmod.on
    got = {}

    def deal(cls, ctx):
        got.update(attacker=ctx.attacker, victim=ctx.victim, damage=ctx.amount, crit=ctx.crit, element=ctx.element,
                   src=ctx.damage_source, skill_sid=ctx.skill_sid, event=ctx.event, level=ctx.level)
        ctx.damage_factor(pct=30)
    declare_passive(game, body={'deal': on('deal_damage')(deal)})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    import cl_commondefines as D

    class Skill(object):
        m_Base = {'pfid': 9002, 'Weapon': 77}
    d = send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 12800, weak=True, skill=Skill(),
                                                     dam_type=D.DAM_TYPE_WEAPON | D.DAM_USE_ALL | D.DAM_TYPE_FIRE), sub=1)
    assert got['attacker'].id == 1 and got['victim'].id == 5 and got['damage'] == 128.0 and got['crit'] is True
    assert got['element'] == 'fire' and got['src'] == 'weapon' and got['skill_sid'] == 9002 and got['event'] == 'deal_damage' and got['level'] == 1
    pf = hero.GetPerform(18601)
    assert d['DamFactor'][D.OBJ_ATTACK] == {pf.Key(): (0, 3000, 0)}       # = EventChangeDamFactor(OBJ_ATTACK, 0, 3000, 0)


def test_take_damage_reduction_and_dealt_damage(game):
    on = game.gfmod.on
    amounts = []
    declare_passive(game, body={'armor': on('take_damage')(lambda cls, ctx: ctx.damage_factor(pct=-50, side='victim')),
                                'after': on('dealt_damage')(lambda cls, ctx: amounts.append((ctx.amount, ctx.killed)))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    import cl_commondefines as D
    d = send(hero, 'MSG_WAR_RECEIVEDAMED', damage_msg(mob, hero, 1000))
    assert list(d['DamFactor'][D.OBJ_VICTIM].values()) == [(0, -5000, 0)]
    send(hero, 'MSG_WAR_DEALTOTALDAM', {'AID': 1, 'CurVID': 5, 'TotalDam': [0, 0, 4550], 'ExcessChange': [], 'DeductionDamage': 0, 'DieData': [1, None]}, sub=1)
    assert amounts == [(46.0, True)]              # CalDealTotalDam 取整到 100 -> 面板 46


def test_cooldown_and_chance(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'cd': on('kill', cooldown=1.0)(lambda cls, ctx: seen.append('cd')),
                                'rare': on('fire', chance=0.5)(lambda cls, ctx: seen.append('rare'))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    kill(hero, mob)
    kill(hero, mob)
    assert seen == ['cd']                          # 内置冷却 1 秒
    w.seconds(1.1)
    kill(hero, mob)
    assert seen == ['cd', 'cd']
    E = importlib.import_module('gfmod._effect')
    E.g_Rng.seed(1)
    for _ in range(40):
        send(hero, 'MSG_WAR_WEAPONFIRE', {'Skill': None, 'ItemID': 3})
    n = seen.count('rare')
    assert 10 < n < 30


def test_cooldown_group_shared(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'a': on('kill', cooldown=1.0, cooldown_group='g')(lambda cls, ctx: seen.append('a')),
                                'b': on('fire', cooldown=1.0, cooldown_group='g')(lambda cls, ctx: seen.append('b'))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    kill(hero, mob)
    send(hero, 'MSG_WAR_WEAPONFIRE', {'Skill': None, 'ItemID': 3})
    assert seen == ['a']                           # 同组共用一份冷却
    w.seconds(1.1)
    send(hero, 'MSG_WAR_WEAPONFIRE', {'Skill': None, 'ItemID': 3})
    assert seen == ['a', 'b']


def test_assist_kill_excludes_own_kill_and_cancel_before_die(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'assist': on('assist_kill')(lambda cls, ctx: seen.append(ctx.attacker.id)),
                                'save': on('before_die')(lambda cls, ctx: ctx.cancel())})
    apply(game)
    w, hero, mob, elite = world()
    other = FakeUnit(w, 2, 'hero')
    game.gfmod.grant(hero, 18601)
    send(hero, 'MSG_WAR_ASSISTKILL', {'VID': 5, 'AID': 1}, sub=1)        # 击杀者自己也会收到助攻消息
    send(hero, 'MSG_WAR_ASSISTKILL', {'VID': 5, 'AID': other.m_ID}, sub=1)
    assert seen == [2]
    d = send(hero, 'MSG_WAR_DIE_BEFORE', {'VID': 1, 'AID': 5})
    assert d.get('Halt') == 1


def test_room_cleared_listens_on_level_ctrl(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'clear': on('room_cleared')(lambda cls, ctx: seen.append(ctx.owner.id)),
                                'done': on('level_cleared')(lambda cls, ctx: seen.append(('level', ctx.owner.id)))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 1})
    send(w.m_WarMgr, 'MSG_WARMGR_LEVELNODEGOALOK', {'LevelID': 3})
    send(hero, 'MSG_LEVEL_ROOMGOAL', {'Room': 1})            # 英雄自己收不到清场消息（发送者是关卡控制器）
    assert seen == [1, ('level', 1)]
    game.gfmod.revoke(hero, 18601)
    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 2})
    assert seen == [1, ('level', 1)]


def test_raw_message_and_other_events(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'raw': on(msg='MSG_WAR_PICK', sub=-1)(lambda cls, ctx: seen.append(('pick', ctx.msg['Type']))),
                                'reload': on('reload')(lambda cls, ctx: seen.append('reload')),
                                'swap': on('switch_weapon')(lambda cls, ctx: seen.append(('swap', ctx.weapon_sid))),
                                'st': on('state_added')(lambda cls, ctx: seen.append(('state', ctx.state_sid)))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    send(hero, 'MSG_WAR_PICK', {'Picker': 1, 'Type': 7}, sub=4)
    send(hero, 'MSG_WAR_PERFORM_START', {'Skill': None}, sub=3)          # 换弹
    send(hero, 'MSG_WAR_PERFORM_START', {'Skill': None}, sub=2)          # 职业技能：不是换弹
    send(hero, 'MSG_WAR_CHANGE_WEAPON', {'ItemID': 3, 'ItemSID': 1002, 'HoldType': 1})
    send(hero, 'MSG_WAR_ADDSTATE', {'VID': 1, 'StateID': 22, 'StateSID': 51001})
    assert seen == [('pick', 7), 'reload', ('swap', 1002), ('state', 51001)]


def test_every_ticks_and_stops(game):
    every = game.gfmod.every
    seen = []
    declare_passive(game, body={'regen': every(1.0)(lambda cls, ctx: seen.append(ctx.owner.id)),
                                'fast': every(0.4, first=0.2)(lambda cls, ctx: seen.append('fast'))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    w.seconds(2.0)
    assert seen.count(1) == 2 and seen.count('fast') == 5          # 两个 @every 各自一个定时器（原生被动的周期每个被动只有一个）
    game.gfmod.revoke(hero, 18601)
    n = len(seen)
    w.seconds(3)
    assert len(seen) == n and not [k for k in w.timers if 'gfmod-every' in k[1]]       # 生命周期停用：游戏移除了定时器


def test_death_disables_and_relife_reenables(game):
    on = game.gfmod.on
    seen = []
    declare_passive(game, body={'attrs': [game.gfmod.A.add('HPMax', 500)], 'k': on('kill')(lambda cls, ctx: seen.append(1))})
    declare_passive(game, sid=18602, active_while_dead=True, body={'k': on('kill')(lambda cls, ctx: seen.append(2))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    game.gfmod.grant(hero, 18602)
    hero.die()
    assert hero.QueryAttr('HPMax') == 10000
    kill(hero, mob)
    assert seen == [2]
    hero.relife()
    assert hero.QueryAttr('HPMax') == 10500
    kill(hero, mob)
    assert sorted(seen) == [1, 2, 2]


def test_author_exception_is_isolated(game, tmp_path):
    on = game.gfmod.on
    seen = []

    def boom(cls, ctx):
        raise RuntimeError('author bug')
    declare_passive(game, body={'a': on('kill')(boom), 'b': on('kill')(lambda cls, ctx: seen.append('b'))})
    apply(game)
    w, hero, mob, elite = world()
    log = importlib.import_module('gfmod._log')
    log.g_Path = str(tmp_path / 'runtime.log')
    game.gfmod.grant(hero, 18601)
    kill(hero, mob)
    assert seen == ['b']
    text = (tmp_path / 'runtime.log').read_text()
    assert 'GFDIAG passive logic-error sid=18601 handler=a' in text and 'author bug' in text
    assert 'GFDIAG passive fire sid=18601 event=kill handler=b' in text and 'GFDIAG passive grant sid=18601' in text


def test_ctx_helpers(game):
    on = game.gfmod.on
    declare_passive(game, body={'hit': on('kill')(lambda cls, ctx: (ctx.damage(ctx.victim, 50, element='fire'), ctx.shield(amount=10),
                                                                     ctx.refund_cooldown(1.0, 9081)))})
    apply(game)
    w, hero, mob, elite = world()
    game.gfmod.grant(hero, 18601)
    kill(hero, elite)
    assert elite.damage_taken[0][:2] == (1, 5000)                # 面板 50 = 内部 5000，伤害归英雄
    import cl_commondefines as D
    rs = elite.damage_taken[0][2]
    assert rs.Query('DamType') & D.DAM_TYPE_FIRE and rs.Query('DamType') & D.DAM_TYPE_PERFORM and rs.m_Perform == 18601
    assert hero.m_Shield == 1000 and hero.m_Perform.cooldown == {9081: -25}


# ---- fx.cast / fx.area / fx.hit ----
def test_cast_native_skill_server_side_and_refuse_mod_skill(game, tmp_path):
    from test_skill import declare_skill
    declare_skill(game, sid=9081, key='Z', nodes=[('Wait', 'Timer', {'time': 0.2})])
    apply(game)
    w, hero, mob, elite = world()

    class Trigger(object):                       # 一个原版的"被动触发技能"（triggerpf 1801 那类）
        m_SID = 1801

        def __init__(self, oOwner, iLevel):
            self.m_Enable = 0

        def Enable(self, oWarrior, iNotify=0):
            self.m_Enable = 1
    mod = type(sys)('cl_platformdata.pc.triggerpf.p1801')
    mod.CPerform = Trigger
    game.cl_perform.g_PerformModule[1801] = mod
    war = importlib.import_module('cl_war')
    del war.calls[:]
    assert game.gfmod.fx.cast(hero, 1801, target=mob) is True
    (oAttack, oPf, dData), = war.calls
    assert oAttack is hero and isinstance(oPf, Trigger) and dData == {'VID': 5, 'Custom': {'LockTarget': [5], 'LockTrigger': 5}}
    assert hero.GetPerform(1801) is oPf                  # 与 GetPerformIfNoThenNew 一样：技能进了英雄的容器
    log = importlib.import_module('gfmod._log')
    log.g_Path = str(tmp_path / 'runtime.log')
    assert game.gfmod.fx.cast(hero, 9081, target=mob) is False and len(war.calls) == 1     # @skill 暂不支持服务器模式
    assert 'GFDIAG passive cast-unsupported sid=9081' in (tmp_path / 'runtime.log').read_text()


def test_area_and_hit(game):
    declare_passive(game)
    from test_state import declare_state
    declare_state(game, duration=2.0)
    apply(game)
    w, hero, mob, elite = world()
    far = FakeUnit(w, 7, 'monster', pos=(30.0, 0.0, 0.0))
    fx = game.gfmod.fx
    lHit = fx.area(hero, 5.0, 40, element='thunder', state=51001)
    assert sorted(o.m_ID for o in lHit) == [5, 6] and far.damage_taken == []
    assert mob.damage_taken[0][:2] == (1, 4000) and importlib.import_module('gfmod._state').stacks(elite, 51001) == 1
    assert fx.hit(hero, far, 10) is True and far.damage_taken[0][:2] == (1, 1000)
    import cl_commondefines as D
    assert mob.damage_taken[0][2].Query('DamType') & D.DAM_TYPE_THUNDER
