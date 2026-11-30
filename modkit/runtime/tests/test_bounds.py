# 受控位移与逻辑层场景边界（_bounds）：假场景盒顶 5 米（同 example_stage 的 room 图：墙高 4 米 + gfmaps 的 1 米余量），
# 盒外 Scene_IsSafePos / ValidWarningPos 为假。走真代码的三个入口次序（假 cl_movectrl 照抄判断）：
# 普通移动照常被拒、送回出生点；@skill 的位移节点期间放过；结束时不在盒内拉回；bounds_check=True 恢复检查。
import importlib

import pytest

from test_skill import FakeSkill, apply, declare_skill, module

BOX_MIN, BOX_MAX = (-2.0, -2.0, -2.0), (30.8, 5.0, 30.8)
MON = 30


def M(name):
    return importlib.import_module(name)


class Hero(object):
    """客户端控制的英雄：pos = 逻辑位置，client = 客户端自己的位置（移动包的起点）。"""

    def __init__(self, g, pos=(14.4, 0.0, 4.4), iID=7):
        self.m_ID = iID
        self.m_PlayerID = 3
        self.m_Scene = 1
        self.m_Game = g
        self.m_FightType = M('cl_commondefines').WARRIOR_HERO
        self.pos = self.client = tuple(pos)
        self.walks, self.timers = [], {}
        self.m_MoveCtrl = M('cl_movectrl.clientctrl').CClientCtrlMgr()
        self.dead = False
        g.objects[iID] = self

    def GetPos(self):
        return self.pos

    def GetSkillPos(self, oSkill):
        return self.pos

    def WalkTo(self, p):
        self.walks.append(tuple(p))
        self.pos = self.client = tuple(p)

    def Call_Out(self, fn, n, key):
        self.timers[key] = fn

    def Remove_Call_Out(self, key):
        self.timers.pop(key, None)

    def IsDead(self):
        return self.dead

    def QueryBitAttr(self, k):
        return 0


class Monster(object):
    def __init__(self, g, pos=(14.4, 0.0, 2.4)):
        self.m_ID = MON
        self.m_FightType = M('cl_commondefines').WARRIOR_MONSTER
        self.pos = pos
        g.objects[MON] = self

    def GetPos(self):
        return self.pos


@pytest.fixture
def world(game, monkeypatch):
    b = M('gfmod._bounds')
    assert b.install()
    M('gfmod._hooks').reinstall()
    b.begin_round()
    g = M('cl_framegame').CLFrameGame()
    g.add_scene(1, BOX_MIN, BOX_MAX, born=(1.0, 0.0, 1.0))
    hero = Hero(g)
    lines = []
    monkeypatch.setattr(M('gfmod._log'), 'write', lambda s: lines.append(s))
    del M('cl_movectrl.net').g_Teleports[:]
    return g, hero, lines


def send(hero, disp, n=1):
    """客户端发 n 个移动包（每包位移 disp），逻辑层每帧处理一次（C2GSMove -> UpdateCtrlFrame）。"""
    g = hero.m_Game
    for _ in range(n):
        vStart = hero.client
        M('cl_movectrl.net').C2GSMove(hero, g.frame, vStart, [(disp, 0)])
        hero.client = (vStart[0] + disp[0], vStart[1] + disp[1], vStart[2] + disp[2])
        g.frame += 1
        hero.m_MoveCtrl.UpdateCtrlFrame(hero, g.frame)


def tick(hero):
    for key, fn in list(hero.timers.items()):
        hero.timers.pop(key, None)
        fn()


def declare(game, nodes, sid=9081, **meta):
    gm = game.gfmod
    body = {'__module__': 'gfmods.alpha.x'}
    for sName, sKind, dBody in nodes:
        body[sName] = type(sName, (getattr(gm.node, sKind),), dict(dBody, __module__='gfmods.alpha.x'))
    cls = type('Skill%d' % sid, (object,), body)
    dMeta = {'key': 'Z', 'name': {'SimpleCN': '技能%d' % sid}, 'desc': None, 'icon': None, 'cooldown': 6.0, 'hold': False, 'charge_time': 1.0}
    dMeta.update(meta)
    gm._registry.declare('skill', 'alpha', sid, None, cls, dMeta)
    return cls


RISE = ('Rise', 'JumpAttack', {'toward': 'up', 'speed': 30.0, 'time': 0.5, 'stop_on_hit': False})


def cast(game, g, sid=9081):
    oMod = module(game, sid)
    skill = FakeSkill(game=g)
    oMod.Action(skill)
    return oMod, skill


def restores(lines):
    return [s for s in lines if 'GFDIAG move bounds-restore ' in s]


def test_box_predicates_match_logic_layer(world):
    g, hero, _ = world
    assert g.Scene_IsSafePos(1, (14.4, 4.8, 4.4)) and not g.Scene_IsSafePos(1, (14.4, 4.8, 4.4), (0.0, 0.7, 0.0))   # 实机那一包：4.8 + 0.7 > 5
    oScene = g.m_SceneMgr.GetScene(1)
    assert not oScene.ValidWarningPos((14.4, 5.5, 4.4)) and oScene.ValidWarningPos((14.4, -20.0, 4.4))        # 向下多留 30 米


def test_normal_movement_still_rejected_and_sent_back(world):
    g, hero, lines = world
    send(hero, (0.0, 1.2, 0.0), 6)                      # 没有位移窗口：照原版（第 5 包 4.8 -> 6.0 出盒被丢，第 6 包起点出盒）
    assert hero.m_MoveCtrl.rejected >= 1 and hero.pos[1] < 5.0
    assert M('cl_movectrl.net').g_Teleports              # 包的起点出盒 -> 送回出生点
    assert hero.walks and hero.walks[0] == (1.0, 0.0, 1.0)
    assert not [s for s in lines if 'bounds-skip' in s]


def test_skill_rise_is_not_rejected_and_hover_between_nodes_is_kept(world, game):
    g, hero, lines = world
    declare(game, [RISE, ('Aim', 'Timer', {'time': 2.0, 'hover': True, 'mark': 7.0}),
                   ('Dive', 'JumpAttack', {'toward': 'mark', 'speed': 50.0, 'time': 1.0}),
                   ('Impact', 'DirectPos', {'radius': 6.0, 'center': 'self'})], sid=9084)
    apply(game)
    oMod, skill = cast(game, g, 9084)
    send(hero, (0.0, 1.0, 0.0), 14)                     # 升到 14 米（盒顶 5 米）
    assert hero.pos[1] == pytest.approx(14.0) and hero.m_MoveCtrl.rejected == 0
    assert not M('cl_movectrl.net').g_Teleports and not hero.walks and not skill.halted
    oMod.CCartoon0.End(skill)                           # -> 悬停节点（Timer）：同一技能的节点之间不拉回、不检查
    tick(hero)
    send(hero, (0.05, 0.0, 0.0), 10)
    assert hero.m_MoveCtrl.rejected == 0 and not hero.walks
    oMod.CCartoon1.End(skill)                           # -> 俯冲
    send(hero, (0.0, -1.0, 0.0), 14)
    assert hero.pos[1] == pytest.approx(0.0)
    oMod.CCartoon2.End(skill)
    oMod.CCartoon3.End(skill)
    oMod.End(skill)
    tick(hero)
    assert not restores(lines) and 'gfmod-bounds-restore' not in hero.m_MoveCtrl.stops      # 落在盒内：不拉回
    skips = [s for s in lines if 'GFDIAG move bounds-skip' in s]
    assert len(skips) == 1 and 'sid=9084 node=0 player=3' in skips[0] and 'top=5.0' in skips[0]      # 每个窗口记一条
    assert any('GFDIAG move bounds-end player=3 sid=9084 why=end' in s and 'safe=True' in s for s in lines)
    send(hero, (0.0, 1.2, 0.0), 6)                      # 技能结束：普通移动照常检查
    assert hero.m_MoveCtrl.rejected >= 1


def test_end_outside_box_pulls_back_to_last_safe_point(world, game):
    g, hero, lines = world
    declare(game, [RISE])
    apply(game)
    oMod, skill = cast(game, g)
    send(hero, (0.0, 0.7, 0.0), 10)                     # 升到 7 米：盒顶 5 米
    assert hero.pos[1] == pytest.approx(7.0)
    oMod.CCartoon0.End(skill)
    oMod.End(skill)
    assert not hero.walks                               # 下一帧才收尾（同一帧加入的新技能可以接着用窗口）
    tick(hero)
    assert len(hero.walks) == 1
    vTo = hero.walks[0]
    assert vTo[0] == pytest.approx(14.4) and vTo[2] == pytest.approx(4.4)
    assert 4.7 <= vTo[1] <= 5.0 and g.Scene_IsSafePos(1, vTo)       # 路径上的盒边界再往回 0.25 米
    assert hero.m_MoveCtrl.stops == ['gfmod-bounds-restore', 'gfmod-bounds-restore']    # 同原版 invalidpos：Stop + WalkTo + Stop
    r = restores(lines)
    assert len(r) == 1 and 'player=3 sid=9081 node=0 why=end from=(14.4, 7.0, 4.4) to=(14.4, 4.' in r[0] and 'top=5.0' in r[0]
    # 拉回之后、客户端回 MoveBack 之前，路上的旧包（起点还在盒外）不再送回出生点：它们本来就被丢掉
    hero.client = (14.4, 7.0, 4.4)
    send(hero, (0.0, -0.5, 0.0), 2)
    assert not M('cl_movectrl.net').g_Teleports and hero.pos == vTo
    hero.m_MoveCtrl.MoveBackAnswer(hero, g.frame)
    hero.client = hero.pos
    send(hero, (0.0, 1.0, 0.0), 3)                      # 回包之后照常检查
    assert hero.m_MoveCtrl.rejected >= 1


def test_halt_and_death_also_restore(world, game):
    g, hero, lines = world
    declare(game, [RISE])
    apply(game)
    oMod, skill = cast(game, g)
    send(hero, (0.0, 1.0, 0.0), 8)
    skill.m_HaltRS = 'Die'                              # 死亡 / 濒死：原版 HaltAllCasting(self, 'Die')
    oMod.Halt(skill)
    tick(hero)
    assert hero.walks and hero.walks[0][1] < 5.0
    assert any('why=halt:Die' in s for s in restores(lines))
    assert any('logic skill-halt sid=9081 why=Die' in s for s in lines)


def test_chained_skill_keeps_the_window(world, game):
    g, hero, lines = world
    declare(game, [RISE], sid=9083)
    declare(game, [('Dash', 'WinkPos', {'distance': 6.0, 'pitch': True})], sid=9081)
    apply(game)
    oUp, up = cast(game, g, 9083)
    send(hero, (0.0, 1.0, 0.0), 7)                      # 7 米，盒外
    oDash, dash = cast(game, g, 9081)                   # 空中接冲刺：先登记，再收掉上一个技能
    oUp.Halt(up)
    tick(hero)
    assert not hero.walks                               # 窗口还有冲刺这个来源：不拉回
    send(hero, (1.0, 0.0, 0.0), 3)
    assert hero.m_MoveCtrl.rejected == 0
    oDash.CCartoon0.End(dash)
    oDash.End(dash)
    tick(hero)
    assert len(hero.walks) == 1 and any('sid=9081' in s and 'why=end' in s for s in restores(lines))


def test_skill_level_bounds_check_restores_the_check(world, game):
    g, hero, lines = world
    declare(game, [RISE], bounds_check=True)
    apply(game)
    oMod, skill = cast(game, g)
    send(hero, (0.0, 1.0, 0.0), 8)
    assert hero.m_MoveCtrl.rejected >= 1 and hero.pos[1] <= 5.0
    assert M('gfmod._bounds').window_of(hero.m_ID) is None


def test_node_level_bounds_check_restores_the_check(world, game):
    g, hero, lines = world
    declare(game, [('Rise', 'JumpAttack', {'toward': 'up', 'speed': 30.0, 'time': 0.5, 'stop_on_hit': False, 'bounds_check': True})])
    apply(game)
    oMod, skill = cast(game, g)
    send(hero, (0.0, 1.0, 0.0), 8)
    assert hero.m_MoveCtrl.rejected >= 1 and hero.pos[1] <= 5.0


def test_non_displacement_node_keeps_check_until_a_displacement_node(world, game):
    g, hero, lines = world
    declare(game, [('Uppercut', 'DirectPos', {'radius': 2.0}), RISE])
    apply(game)
    oMod, skill = cast(game, g)
    send(hero, (0.0, 1.2, 0.0), 6)                      # 第一个节点（挑飞）期间还不是受控位移：照常检查
    assert hero.m_MoveCtrl.rejected >= 1
    hero.pos = hero.client = (14.4, 0.0, 4.4)
    hero.m_MoveCtrl.rejected = 0
    oMod.CCartoon0.End(skill)                           # -> 升空节点
    send(hero, (0.0, 1.0, 0.0), 8)
    assert hero.m_MoveCtrl.rejected == 0 and hero.pos[1] == pytest.approx(8.0)


def test_bad_bounds_check_value_is_rejected(game):
    declare(game, [RISE], bounds_check='yes')
    with pytest.raises(ValueError, match='bounds_check'):
        apply(game)


def _push_setup(world, game):
    g, hero, lines = world
    Monster(g)
    from test_monster_skill import declare_mskill
    return g, hero, lines, declare_mskill


class PushSkill(FakeSkill):
    def __init__(self, g):
        super(PushSkill, self).__init__(game=g, check=1, complete=False)
        self.m_Base = {'AID': MON, 'VID': 7, 'Scene': 1}
        self.m_Update['CurVID'] = 7


def _launched(hero):
    cc = M('cl_movectrl.clientctrl')
    st = cc.CPushStatus()
    st.vel = (0.0, 1.0, 0.0)                            # 被推：服务器每帧挪（CPushStatus.ServerUpdate）
    hero.m_MoveCtrl.status = st
    return st


def test_launch_on_hero_skips_bounds_and_restores_on_landing(world, game):
    g, hero, lines, _ = _push_setup(world, game)
    sk = PushSkill(g)
    assert game.gfmod.fx.launch(sk, height=8.0, time=1.2)
    st = _launched(hero)
    for _ in range(8):
        g.frame += 1
        hero.m_MoveCtrl.UpdateCtrlFrame(hero, g.frame)
    assert hero.pos[1] == pytest.approx(8.0) and 'invalidpos' not in hero.m_MoveCtrl.stops and not hero.walks
    assert any('GFDIAG move bounds-skip' in s and 'check=ValidWarningPos' in s for s in lines)
    hero.m_MoveCtrl.Stop(hero)                          # 推动结束（落地 / 被停）：CPushStatus.OnExit
    assert st.exits == 1
    tick(hero)
    assert len(hero.walks) == 1 and hero.walks[0][1] < 5.0
    assert any('why=push-end' in s for s in restores(lines))


def test_launch_from_node_with_bounds_check_keeps_invalidpos(world, game):
    g, hero, lines, declare_mskill = _push_setup(world, game)

    def Hit(cls, skill):
        game.gfmod.fx.launch(skill, victim=7, height=8.0, time=1.2)

    declare_mskill(game, nodes=[('Slam', 'DirectPos', {'bounds_check': True, 'Hit': classmethod(Hit)})])
    apply(game)
    oMod = module(game, 46001)
    sk = PushSkill(g)
    sk.m_Base['pfid'] = 46001
    oMod.CCartoon0.Hit(sk)
    assert M('gfmod._bounds').window_of(hero.m_ID) is None
    _launched(hero)
    for _ in range(8):
        g.frame += 1
        hero.m_MoveCtrl.UpdateCtrlFrame(hero, g.frame)
    assert 'invalidpos' in hero.m_MoveCtrl.stops and hero.walks[0] == (1.0, 0.0, 1.0)      # 照原版：出盒送回出生点


def test_stale_window_closes_without_end(world, game):
    g, hero, lines = world
    declare(game, [RISE])
    apply(game)
    oMod, skill = cast(game, g)
    send(hero, (0.0, 1.0, 0.0), 7)
    g.frame += 10000                                    # 技能对象被游戏直接回收、没有 End / Halt
    hero.m_MoveCtrl.UpdateCtrlFrame(hero, g.frame)
    tick(hero)
    assert len(hero.walks) == 1 and any('why=stale' in s for s in restores(lines))
