# @skill(host="monster")：怪物 AI 施放、服务器校验的技能。逻辑层 CPerform 字段、各原语服务器分支的参数（位置、重力换算、casting）、
# 物理弹的反弹计数、prev_end、技能级的免打断 / 后摇 / 重复，以及 fx 打英雄的分支
import importlib

import pytest

from test_skill import FakeGame, FakeSkill, apply, module

MON, HERO = 30, 7


def D():
    return importlib.import_module('cl_commondefines')


def A():
    return importlib.import_module('cl_action')


class FakeMonsterObj(object):
    def __init__(self, pos=(0.0, 0.0, 0.0), facing=(0.0, 0.0, -1.0)):
        self.m_ID = MON
        self.m_FightType = D().WARRIOR_MONSTER
        self.pos, self.facing = pos, facing

    def GetPos(self):
        return self.pos

    def GetFacing(self):
        return self.facing


class FakeHeroObj(object):
    def __init__(self, pos=(0.0, 0.0, -6.0), keys=0, dead=False):
        self.m_ID = HERO
        self.m_FightType = D().WARRIOR_HERO
        self.m_ModelHeight = 2.0
        self.m_MoveCtrl = object()
        self.pos, self.keys, self.dead = pos, keys, dead

    def GetPos(self):
        return self.pos

    def GetSkillPos(self, oSkill):
        return self.pos

    def IsDead(self):
        return self.dead

    def QueryBitAttr(self, sKey):
        return self.keys


class MonsterSkill(FakeSkill):
    """服务器校验的施放（CSkill.Init 没有 'Net' -> CRT_CHECK_SERVER）：施放者是怪物，受击者 / 目标是英雄。"""

    def __init__(self, monster=None, hero=None, ballistic=1):
        g = FakeGame()
        self.monster = monster or FakeMonsterObj()
        self.hero = hero or FakeHeroObj()
        g.objects[MON] = self.monster
        g.objects[HERO] = self.hero
        super(MonsterSkill, self).__init__(check=1, game=g, complete=False)
        self.m_NetReceive = {}
        self.m_Base = {'AID': MON, 'VID': HERO, 'vStart': self.monster.pos, 'vEnd': self.hero.pos, 'Scene': 1, 'PFKey': 'k'}
        self.m_NetSend = {}
        self.m_SkillCache = {12: ballistic}
        self.cur = None

    def GetAttack(self):
        return self.monster

    def Send(self, iNodeID, dData):
        self.m_NetSend.setdefault(iNodeID, {}).update(dData)

    def GetCurCartoon(self):
        if self.cur is not None:
            return self.cur
        return self.m_Stack[-1] if self.m_Stack else {}


def declare_mskill(game, sid=46001, nodes=None, attrs=None, mod='alpha', **meta):
    gm = game.gfmod
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    for sName, sKind, dBody in (nodes if nodes is not None else [('Slash', 'DirectPos', {})]):
        body[sName] = type(sName, (getattr(gm.node, sKind),), dict(dBody, __module__='gfmods.%s.x' % mod))
    cls = type('MSkill%d' % sid, (object,), body)
    dMeta = {'key': None, 'name': {'SimpleCN': '怪物技能%d' % sid}, 'desc': None, 'icon': None, 'cooldown': 3.0, 'hold': False,
             'charge_time': 1.0, 'host': 'monster', 'range': (0, 4.5)}
    dMeta.update(meta)
    gm._registry.declare('skill', mod, sid, None, cls, dMeta)
    return cls


def apply_err(game):
    try:
        apply(game)
    except ValueError as e:
        return str(e)
    return ''


def calls(name):
    return [c for c in A().g_Calls if c[0] == name]


@pytest.fixture
def lines(monkeypatch):
    log = importlib.import_module('gfmod._log')
    out = []
    monkeypatch.setattr(log, 'write', lambda s: out.append(s))
    return out


def ctrl(sk, i=-1):
    return sk.m_Ctrl[i]


# ---- CPerform ----

def test_monster_perform_fields(game):
    declare_mskill(game, cooldown=3.0, charges=2, range=(1, 4.5))
    apply(game)
    oCls = game.cl_perform.GetPerformModule(46001)
    mpf = importlib.import_module('cl_perform.monsterpf')
    assert oCls.__mro__[1] is mpf.CPerform and oCls.m_PFType == D().PF_TYPE_MONSTERACT and oCls.m_CheckForbid == D().FORBID_MONSTERPF
    assert oCls.m_BaseAttrData == {'ColdTime': 300, 'AttDistance': 4.5, 'ChargeTime': 0, 'DebuffProb': 0, 'MaxCover': 2}
    assert oCls.m_ForbidRule == 0 and oCls.m_CacheAttr == ['DebuffProb'] and oCls._gf_range == (1, 4.5)
    assert oCls.CanUse is mpf.CPerform.CanUse                       # 不装英雄技能的 CanUse（形态 / 资源 / 阻塞）
    oMod = module(game, 46001)
    assert oMod.GetSkillCacheIndex() == [12]                         # SKILLCACHE_BALLISTICTYPE：AI 的连发次数进技能缓存
    sk = game.gfmod._skill
    assert sk.host_of(46001) == 'monster' and sk.find_decl(46001)['meta']['host'] == 'monster'
    info = sk.inspect_skill(46001)
    assert info['host'] == 'monster' and info['range'] == [1, 4.5] and info['att_distance'] == 4.5


def test_decorator_passes_host_meta(game):
    gm = game.gfmod
    Slash = type('Slash', (gm.node.DirectPos,), {'__module__': 'gfmods.alpha.x'})
    cls = type('Sweep', (object,), {'__module__': 'gfmods.alpha.x', 'Slash': Slash})
    gm.skill(46003, name='横扫', host='monster', cooldown=2.0, range=(1, 3), interruptible=False, backswing=0.5, repeat_from='Slash')(cls)
    meta = gm._skill.find_decl(46003)['meta']
    assert (meta['host'], meta['range'], meta['interruptible'], meta['backswing'], meta['repeat_from']) == ('monster', (1, 3), False, 0.5, 'Slash')
    apply(game)
    spec = gm._skill.find_decl(46003)['spec']
    assert spec['host'] == 'monster' and spec['range'] == (1, 3) and spec['repeat_index'] == 0
    assert game.cl_perform.GetPerformModule(46003).m_BaseAttrData['AttDistance'] == 3


def test_class_body_overrides_base_attr(game):
    declare_mskill(game, attrs={'m_BaseAttrData': {'DebuffProb': 2000, 'Att': 5}})
    apply(game)
    oCls = game.cl_perform.GetPerformModule(46001)
    assert oCls.m_BaseAttrData['DebuffProb'] == 2000 and oCls.m_BaseAttrData['Att'] == 5 and oCls.m_BaseAttrData['AttDistance'] == 4.5


@pytest.mark.parametrize('meta,nodes,msg', [
    ({'key': 'Z'}, None, '不能写 key'),
    ({'hold': True}, None, '不能写 hold'),
    ({'blocking': False}, None, '不能写 blocking'),
    ({'kind': 'shoot'}, None, '不能写 kind'),
    ({'range': None}, None, '必须写 range'),
    ({'cooldown': None}, None, 'cooldown must be seconds'),
    ({}, [('Jump', 'JumpCrash', {})], '没有服务器分支'),
    ({}, [('Wait', 'Timer', {'time': 0.5, 'hover': True})], '不能写 hover'),
    ({}, [('Slash', 'DirectPos', {'charge': {'radius': [1, 2]}})], '不能写 charge'),
])
def test_monster_rejects(game, meta, nodes, msg):
    declare_mskill(game, nodes=nodes, **meta)
    e = apply_err(game)
    assert msg in e, e


def test_monster_sid_range(game):
    declare_mskill(game, sid=9101)
    assert '46000-49999' in apply_err(game)


def test_hero_cannot_use_monster_skill(game):
    from test_hero import declare_hero
    declare_mskill(game)
    declare_hero(game, sid=501, base=220, extra=[{'skill': 46001, 'key': 'Z'}])
    assert 'monster skill' in apply_err(game)


def test_hero_rejects_monster_params(game):
    from test_skill import declare_skill
    declare_skill(game)
    game.gfmod._registry.declarations('skill')[0]['meta']['range'] = 5
    assert 'range 只用于' in apply_err(game)


# ---- 各原语的服务器分支 ----

def test_timer_server_args_and_telegraph_send(game, lines):
    declare_mskill(game, nodes=[('WindUp', 'Timer', {'time': 0.6, 'at': 'self', 'toward': 'target'}), ('Wait', 'Timer', {'time': 0.2})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    oMod.Action(sk)
    cls, args, kw = ctrl(sk)
    assert cls is oMod.CCartoon0 and args == (60, 1) and kw == {}
    assert sk.m_Stack[0]['Casting'] == 1                              # 计时节点：怪物处于施法中（AI 等它）
    assert sk.m_NetSend[0] == {'Start': (0.0, 0.1, 0.0), 'End': (0.0, 0.0, -6.0)}      # 只用节点数据协议里有的键
    assert any('GFDIAG mskill telegraph-send sid=46001 node=0' in s for s in lines)
    assert any('GFDIAG mskill init sid=46001 node=0 kind=Timer' in s for s in lines)
    oMod.CCartoon0.End(sk)
    assert ctrl(sk)[1] == (20, 1) and 256 not in sk.m_NetSend          # 没写 at / toward 的 Timer 不发位置


def test_directpos_sector_server_args(game):
    declare_mskill(game, nodes=[('Slash', 'DirectPos', {'shape': 'sector', 'radius': 4.0, 'angle': 150.0, 'height': 1.5})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    cls, args, kw = ctrl(sk)
    assert args == ((0.0, 0.1, 0.0), (0.0, 0.0, -6.0), [4.0, 1.5, 150.0])
    assert kw['attshape'] == D().ATT_SHAPE_SECTOR and kw['targettype'] == D().OBJ_ENEMY and kw['pierceStatic'] is False
    assert sk.m_Stack[0]['Casting'] == 1


def test_directpos_sector_falls_back_to_facing(game, lines):
    declare_mskill(game, nodes=[('Slash', 'DirectPos', {'shape': 'sector'})])
    apply(game)
    sk = MonsterSkill(hero=FakeHeroObj(pos=(0.0, 0.0, 0.0)))     # 目标正站在怪物脚下：Start == End 时游戏会直接 Over
    module(game, 46001).Action(sk)
    _, args, _ = ctrl(sk)
    assert args[1] == (0.0, 0.1, -1.0) and any('facing-fallback=1' in s for s in lines)


def test_directpos_sphere_at_target(game):
    declare_mskill(game, nodes=[('Boom', 'DirectPos', {'at': 'target', 'radius': 3.0})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    _, args, kw = ctrl(sk)
    assert args[0] == (0.0, 0.0, -6.0) and args[2] == [3.0] and kw['attshape'] == D().ATT_SHAPE_SPHERE


def test_raycast_muzzle_and_aim(game):
    declare_mskill(game, nodes=[('Shot', 'RayCast', {'distance': 40.0, 'speed': 45.0})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    cls, args, kw = ctrl(sk)
    muzzle = (0.0, 1.2, -0.8)                                         # 朝 -Z：前 0.8 米、高 1.2 米
    assert args[0] == pytest.approx(muzzle) and args[1] == args[0]
    assert args[2] == (0.0, 1.7, -6.0)                                # aim = 目标胸口（ModelHeight × 0.85）
    assert args[3:] == (1, 40.0, 45.0) and kw['targettype'] == D().OBJ_ENEMY and kw['radius'] == 0.0
    assert sk.m_Stack[0]['Casting'] == 0 and sk.m_Stack[0]['MuzzlePos'] == args[0]
    assert ('CrtArgMonsterMuzzlePos', (-0.0, 1.2, -0.8)) in A().g_Calls


def test_muzzle_offset_rotates_with_facing(game):
    declare_mskill(game, nodes=[('Shot', 'RayCast', {'offset': (0.5, 1.0, 2.0)})])
    apply(game)
    sk = MonsterSkill(monster=FakeMonsterObj(facing=(1.0, 0.0, 0.0)))
    module(game, 46001).Action(sk)
    start = ctrl(sk)[1][0]
    # 朝 +X：前 2 米 -> +X 2 米；右 0.5 米 -> -Z（Unity 左手系，面朝 +X 时右手边是 -Z）
    assert start == pytest.approx((2.0, 1.0, -0.5), abs=1e-6)


def test_projectile_gravity_conversion_and_monster_flags(game, lines):
    declare_mskill(game, nodes=[('Shell', 'Projectile', {'speed': 20.0, 'gravity': 12.0, 'fuse': 2.0, 'radius': 0.3})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    cls, args, kw = ctrl(sk)
    assert args[0] == pytest.approx((0.0, 1.2, -0.8))
    assert args[1] == pytest.approx((0.0, 0.5, -5.2))                 # 方向 = aim - 出手点（InitTraceServer 自己归一）
    assert args[2:] == (20.0, 0.3, (0.0, 6.0, 0.0), (0.6, 0.6), 200, True, True)    # vAccelerate = (0, 18 - 12, 0)；bounces=0 -> hitStaticOver
    assert kw['ignoreMonster'] is True and kw['pierce'] == 0 and kw['targettype'] == D().OBJ_ENEMY
    assert sk.m_Stack[0]['Casting'] == 0
    assert any('GFDIAG mskill projectile create sid=46001 node=0' in s and 'accel=(0.00, 6.00, 0.00)' in s for s in lines)


def test_projectile_straight_and_lob(game):
    declare_mskill(game, nodes=[('Straight', 'Projectile', {'gravity': 0.0}), ('Lob', 'Projectile', {'lob': True, 'speed': 10.0, 'gravity': 9.0,
                                                                                                         'toward': 'target_ground'})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    oMod.Action(sk)
    assert ctrl(sk)[1][4] == (0.0, 18.0, 0.0)                           # 直飞：抵消场景重力（原版 p7138 同值）
    oMod.CCartoon0.End(sk)
    _, args, _ = ctrl(sk)
    assert ('CrtArgSetParabolaSpeed', 10.0, -9.0) in A().g_Calls
    assert args[1] == sk.m_Stack[-1]['SpeedVector'] and args[4] == (0.0, 9.0, 0.0)


def test_projectile_bounce_counting(game, lines):
    hits = []
    declare_mskill(game, nodes=[('Shell', 'Projectile', {'bounces': 2, 'Trigger': classmethod(lambda cls, s: hits.append('trigger'))})])
    apply(game)
    c0 = module(game, 46001).CCartoon0
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    assert ctrl(sk)[1][8] is False                                     # bounces > 0：不交给 hitStaticOver
    dCrt = sk.m_Stack[0]
    c0.HitStatic(sk)
    c0.HitStatic(sk)
    assert 'Over' not in dCrt and hits == []
    c0.HitStatic(sk)                                                   # 第 bounces + 1 次碰撞：按引信到点处理
    assert dCrt['Over'] == 1 and hits == ['trigger'] and sk.m_NetSend[0].get('Trigger') == 1
    assert any('projectile detonate sid=46001 node=0 id=0 reason=bounces n=3' in s for s in lines)
    c0.End(sk)
    assert any('projectile end sid=46001 node=0 id=0 reason=bounces' in s for s in lines)


def test_projectile_infinite_bounces_never_detonate(game):
    declare_mskill(game, nodes=[('Shell', 'Projectile', {'bounces': -1})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    for _ in range(10):
        module(game, 46001).CCartoon0.HitStatic(sk)
    assert 'Over' not in sk.m_Stack[0]


def test_explosion_at_prev_end_after_projectile(game):
    declare_mskill(game, nodes=[('Shell', 'Projectile', {}), ('Boom', 'DirectPos', {'at': 'prev_end', 'radius': 3.0, 'explosion': True})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    oMod.Action(sk)
    sk.m_Stack[0]['Final'] = (4.0, 0.0, -3.0)                          # 弹体结束处（直接命中 / 碰景物都走 End，不经 Trigger）
    oMod.CCartoon0.End(sk)
    cls, args, kw = ctrl(sk)
    assert cls is oMod.CCartoon1 and args[0] == (4.0, 0.0, -3.0) and kw['explosion'] is True and sk.m_Stack[1]['Casting'] == 1


def test_prev_end_after_timer_and_dash(game):
    declare_mskill(game, nodes=[('Mark', 'Timer', {'time': 0.5, 'toward': 'target'}), ('Boom', 'DirectPos', {'at': 'prev_end'}),
                                ('Charge', 'MonsterDash', {}), ('Slam', 'DirectPos', {'at': 'prev_end'})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    oMod.Action(sk)
    oMod.CCartoon0.End(sk)
    assert ctrl(sk)[1][0] == (0.0, 0.0, -6.0)                          # Timer 的终点 = 它的 toward（Timer 节点数据里没有 Final / CurPos）
    oMod.CCartoon1.End(sk)
    sk.monster.pos = (0.0, 0.0, -5.0)                                  # 冲完了
    oMod.CCartoon2.End(sk)
    assert ctrl(sk)[1][0] == (0.0, 0.1, -5.0)                          # 冲锋之后 = 怪物此刻的位置


def test_monster_dash_server_args(game):
    declare_mskill(game, nodes=[('Charge', 'MonsterDash', {'speed': 20.0, 'overshoot': 2.0, 'stop_on_hit': False})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    cls, args, kw = ctrl(sk)
    assert args == ((0.0, 0.0, -8.0), 0, 25, 20.0, True)               # 冲到目标再冲过 2 米；TotalTime 0 -> 按 距离 / speed
    assert kw == {'Herobreak': False, 'bWaitOverTime': False, 'start': (0.0, 0.0, 0.0), 'staticbreak': False,
                  'targettype': D().OBJ_ENEMY, 'Collision': True}
    assert sk.m_NetSend[0] == {'Start': (0.0, 0.0, 0.0), 'End': (0.0, 0.0, -8.0)} and sk.m_Stack[0]['Casting'] == 1


def test_monster_dash_fixed_distance_time_and_cap(game):
    declare_mskill(game, nodes=[('A', 'MonsterDash', {'distance': 10.0, 'time': 0.5}), ('B', 'MonsterDash', {'max_distance': 3.0})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    oMod.Action(sk)
    _, args, _ = ctrl(sk)
    assert args[:4] == ((0.0, 0.0, -10.0), 50, 25, 0.0)                # time > 0：(时长, 速度 0) 由游戏推出速度
    oMod.CCartoon0.End(sk)
    assert ctrl(sk)[1][0] == (0.0, 0.0, -3.0)                          # 夹到 max_distance


def test_monster_dash_hits_each_hero_once(game):
    got = []
    declare_mskill(game, nodes=[('Charge', 'MonsterDash', {'Hit': classmethod(lambda cls, s: got.append(s.m_Update['CurVID']))})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    sk.m_Update['CurVID'] = HERO
    for _ in range(3):
        module(game, 46001).CCartoon0.Hit(sk)
    assert got == [HERO]


def test_hit_on_hero_and_weapon_damage(game):
    fx = game.gfmod.fx

    def Hit(cls, skill):
        fx.weapon_damage(skill, 150)

    declare_mskill(game, nodes=[('Slash', 'DirectPos', {'Hit': classmethod(Hit)})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    sk.m_Update['CurVID'] = HERO
    module(game, 46001).CCartoon0.Hit(sk)
    assert ('WeaponDamage', HERO, {'Att': 150}, False) in A().g_Calls


def test_hero_skill_server_check_still_halts(game):
    from test_skill import declare_skill
    declare_skill(game, nodes=[('Wave', 'DirectPos', {})])
    apply(game)
    sk = FakeSkill(check=1)
    module(game, 9081).CCartoon0.Init(sk, {}, 1, 0)
    assert sk.halted == ['gfmod-no-client'] and sk.m_Ctrl == []


# ---- 技能级：免打断、后摇、重复 ----

def test_not_interruptible_adds_and_removes_logic_keys(game):
    declare_mskill(game, interruptible=False)
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    del A().g_Calls[:]
    oMod.Action(sk)
    assert calls('AddLogicKey') == [('AddLogicKey', 8), ('AddLogicKey', 1)]        # FIGHT3_KEY_IGNORETHUMP / IGNOREVERTIGO
    oMod.End(sk)
    assert calls('RemoveLogicKey') == [('RemoveLogicKey', 8), ('RemoveLogicKey', 1)]
    del A().g_Calls[:]
    oMod.Halt(sk)
    assert len(calls('RemoveLogicKey')) == 2


def test_interruptible_default_adds_no_keys(game):
    declare_mskill(game)
    apply(game)
    del A().g_Calls[:]
    module(game, 46001).Action(MonsterSkill())
    assert calls('AddLogicKey') == []


def test_backswing_after_last_node(game):
    declare_mskill(game, backswing=0.85, nodes=[('Wait', 'Timer', {'time': 0.3}), ('Slash', 'DirectPos', {})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill()
    del A().g_Calls[:]
    oMod.Action(sk)
    oMod.CCartoon0.End(sk)
    assert calls('StartBackSwing') == []
    oMod.CCartoon1.End(sk)
    assert calls('StartBackSwing') == [('StartBackSwing', 85)]            # 1/100 秒（原版 p21211 写 85）


def test_backswing_skipped_when_halted(game):
    declare_mskill(game, backswing=0.5)
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    sk.m_HaltRS = 'x'
    del A().g_Calls[:]
    module(game, 46001).CCartoon0.End(sk)
    assert calls('StartBackSwing') == []


def test_repeat_from_uses_ballistic_count(game):
    declare_mskill(game, repeat_from='Shot', backswing=0.2,
                   nodes=[('Aim', 'Timer', {'time': 0.4}), ('Shot', 'RayCast', {}), ('Gap', 'Timer', {'time': 0.2})])
    apply(game)
    oMod = module(game, 46001)
    sk = MonsterSkill(ballistic=3)
    del A().g_Calls[:]
    oMod.Action(sk)
    for _ in range(3):
        oMod.CCartoon0.End(sk) if sk.m_Stack[-1]['cls'] is oMod.CCartoon0 else None
        oMod.CCartoon1.End(sk)
        oMod.CCartoon2.End(sk)
    assert [d['ID'] for d in sk.m_Stack] == [0, 256, 512, 257, 513, 258, 514]     # 每遍同号节点、序号递增
    assert calls('StartBackSwing') == [('StartBackSwing', 20)]


def test_after_hit_chain_stop_ends_chain(game):
    declare_mskill(game, backswing=0.3, nodes=[('Slash', 'DirectPos', {}), ('Follow', 'DirectPos', {'when': 'after_hit'})])
    apply(game)
    sk = MonsterSkill()
    module(game, 46001).Action(sk)
    del A().g_Calls[:]
    module(game, 46001).CCartoon0.End(sk)
    assert len(sk.m_Stack) == 1 and calls('StartBackSwing') == [('StartBackSwing', 30)]


# ---- fx 打英雄 ----

def _hero_skill(**kw):
    sk = MonsterSkill(hero=FakeHeroObj(**kw))
    sk.m_Update['CurVID'] = HERO
    del A().g_Calls[:]
    return sk


def test_knockback_hero_pushes_via_game(game, lines):
    sk = _hero_skill()
    assert game.gfmod.fx.knockback(sk, dir=(1, 0, 0), distance=6.0, time=0.4, lift=1.0) is True
    _, vid, vdir, speed, dist, prob, up, g = calls('PushHeroVictim')[0]
    assert vid == HERO and vdir == pytest.approx((1.0, 0.0, 0.0)) and speed == pytest.approx(15.0) and dist == 6.0 and prob == 10000
    assert up == pytest.approx(10.0) and g == pytest.approx(50.0)        # 0.4 秒内起落、最高 1 米：初速 4h/t、重力 8h/t²
    assert any('GFDIAG mskill knockback-hero victim=7' in s for s in lines)


def test_knockback_hero_default_direction_away_from_monster(game):
    sk = _hero_skill(pos=(0.0, 0.0, -6.0))
    assert game.gfmod.fx.knockback(sk, distance=4.0, time=0.5)
    _, _, vdir, speed, _, _, up, g = calls('PushHeroVictim')[0]
    assert vdir == pytest.approx((0.0, 0.0, -1.0)) and speed == pytest.approx(8.0) and up == 0.0 and g == 9.8


def test_knockback_hero_immune(game, lines):
    sk = _hero_skill(keys=D().FIGHT3_KEY_IGNOREKNOCKBACK)
    assert game.gfmod.fx.knockback(sk, dir=(1, 0, 0)) is False and calls('PushHeroVictim') == []
    assert any('reason=immune-knockback' in s for s in lines)
    sk = _hero_skill(dead=True)
    assert game.gfmod.fx.knockback(sk, dir=(1, 0, 0)) is False


def test_launch_hero_vertical(game):
    sk = _hero_skill()
    assert game.gfmod.fx.launch(sk, height=3.0, time=1.0) is True
    _, _, vdir, speed, dist, _, up, g = calls('PushHeroVictim')[0]
    assert dist == pytest.approx(0.3) and speed == pytest.approx(0.3) and up == pytest.approx(12.0) and g == pytest.approx(24.0)


def test_stun_hero_uses_vanilla_root_state(game):
    sk = _hero_skill()
    assert game.gfmod.fx.stun(sk, time=1.5) is True
    assert calls('TargetAddState') == [('TargetAddState', 7916, 150, 0, HERO)]


def test_monster_branches_unchanged_for_monsters(game):
    from test_skill import _knock_setup
    skill, m, snet = _knock_setup(game, pos=(2.0, 0.0, 0.0))
    del A().g_Calls[:]
    assert game.gfmod.fx.knockback(skill, dir=(0, 0, 1), distance=8.0, time=0.4) is True
    assert m.pushes and calls('PushHeroVictim') == []


def test_warn_ground_effect(game, lines):
    fx = game.gfmod.fx
    sk = MonsterSkill()
    del A().g_Calls[:]
    assert fx.warn(sk, 'target', radius=6.0, time=1.2) is True
    assert calls('AddClientEffect') == [('AddClientEffect', 1001, (0.0, 0.0, -6.0), 120, None, (2.0, 1.0, 2.0))]
    assert fx.warn(sk, (1.0, 2.0, 3.0))
    assert calls('AddClientEffect')[1] == ('AddClientEffect', 1001, (1.0, 2.0, 3.0), 0, None, None)    # 到技能结束、原样大小
    assert any('GFDIAG mskill warn effect=1001' in s for s in lines)
    with pytest.raises(ValueError):
        fx.warn(sk, 'target', radius=0)
