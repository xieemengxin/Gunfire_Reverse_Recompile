import importlib
import os
import sys

import pytest

from test_boot import add_mods, session
from test_hero import declare_hero

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.dirname(os.path.dirname(HERE))
BRAWLER = os.path.join(MODKIT, 'examples', 'example_brawler')


def declare_skill(game, sid=9081, mod='alpha', key='Z', cooldown=6.0, hold=False, charge_time=1.0, nodes=None, attrs=None, name=None):
    """nodes: [(类名, 原语名, {类属性})]，按顺序成为节点 0、1、2……"""
    gm = game.gfmod
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    for sName, sKind, dBody in (nodes if nodes is not None else [('Dash', 'WinkPos', {'distance': 6.0})]):
        body[sName] = type(sName, (getattr(gm.node, sKind),), dict(dBody, __module__='gfmods.%s.x' % mod))
    cls = type('Skill%d' % sid, (object,), body)
    gm._registry.declare('skill', mod, sid, None, cls, {'key': key, 'name': name or {'SimpleCN': '技能%d' % sid}, 'desc': None,
                                                        'icon': None, 'cooldown': cooldown, 'hold': hold, 'charge_time': charge_time})
    return cls


def apply(game):
    return game.gfmod._registry.apply()


class FakeGame(object):
    def __init__(self):
        self.objects = {}

    def GetObject(self, iID, iFlag=0):
        return self.objects.get(iID)


CLIENT_DEFAULTS = {'Start': (0.0, 0.0, 0.0), 'End': (0.0, 0.0, 1.0), 'Direction': (0.0, 0.0, 1.0)}


class FakeNet(dict):
    """客户端节点数据：正常情况下客户端每个节点都会发自己那类节点的键（Start / End / Direction…）。
    测试没写到的键按缺省补上；要模拟"客户端节点没启用"就把 complete=False。"""

    def __init__(self, data, complete=True):
        super().__init__()
        for k, v in data.items():
            self[k] = dict(CLIENT_DEFAULTS, **v) if complete and isinstance(v, dict) else v
        self.complete = complete

    def update(self, other):
        for k, v in dict(other).items():
            self[k] = dict(CLIENT_DEFAULTS, **v) if self.complete and isinstance(v, dict) else v

    def get(self, key, default=None):
        if key not in self and self.complete and isinstance(key, int):
            self[key] = dict(CLIENT_DEFAULTS)
        return super().get(key, default)


class FakeSkill(object):
    """照真游戏 CSkill 的字段：节点数据按节点号放在 m_NetReceive，命中目标在 m_Update['CurVID']。"""
    m_FakeDrive = True

    def __init__(self, net=None, check=2, game=None, complete=True):
        self.m_NetReceive = FakeNet(net or {}, complete)
        self.m_CheckType = check
        self.m_Update = {}
        self.m_Cache = {'Att': 1000}
        self.m_HaltRS = None
        self.m_Base = {'AID': 7}
        self.m_Game = game or FakeGame()
        self.m_Stack, self.m_Shown, self.m_Ctrl, self.halted = [], [], [], []
        self.m_TempInitCrt = None
        self._idx = {}

    def GetCartoonIndex(self, iSID):
        n = self._idx.get(iSID, 0)
        self._idx[iSID] = n + 1
        return n

    def Halt(self, rs):
        self.halted.append(rs)
        self.m_HaltRS = rs


def module(game, sid):
    return game.cl_perform.g_PerformModule[sid]


def charge_net(node_index, permille):
    S = importlib.import_module('gfmod._skillspec')
    return {S.node_id(node_index): {'Dict': {S.CHARGE_KEY: permille}}}


# ---- 生成与登记 ----

def test_module_generated_and_registered(game):
    declare_skill(game, nodes=[('Dash', 'WinkPos', {'distance': 6.0}), ('Wave', 'DirectPos', {'radius': 4.0}), ('Wait', 'Timer', {'time': 0.3})])
    apply(game)
    oMod = module(game, 9081)
    assert oMod.__name__ == 'gfmods_gen.skill.p9081' and sys.modules[oMod.__name__] is oMod
    assert game.cl_perform.load.g_PerformPath[9081] == 'gfmods_gen.skill'
    oCls = game.cl_perform.GetPerformModule(9081)
    common = importlib.import_module('cl_perform.commonative')
    defines = importlib.import_module('cl_perform.cartoon.defines')
    assert oCls.__mro__[1] is common.CPerform and oCls.m_PFType == common.PF_TYPE_COMMON      # 非生涯类型：客户端不会拿它重建 E 位
    assert oCls.m_SID == 9081 and oCls.m_Name == '技能9081'
    assert oCls.m_BaseAttrData == {'ColdTime': 600, 'MaxCover': 1, 'UseInterval': 0, 'MinUseEnergy': 0}
    assert oCls.m_ExtSynAttr == {'ColdTime': 1, 'MaxCover': 1}
    assert oCls.m_ForbidRule == 1044 and oCls.m_CheckForbid == 1013 and oCls.m_ExtPerform == ()
    assert oCls.m_ActionInfo[1] is oMod.Action and oCls.m_EndActionInfo[1] is oMod.End and oCls.m_HaltActionInfo[1] is oMod.Halt
    c0, c1, c2 = oMod.CCartoon0, oMod.CCartoon1, oMod.CCartoon2
    assert (c0.m_SID, c1.m_SID, c2.m_SID) == (0, 1, 2)
    assert issubclass(c0, defines.WinkPosCartoon) and issubclass(c1, defines.DirectPosCartoon) and issubclass(c2, defines.TimerCartoon)
    assert c0._gf_next is c1 and c1._gf_next is c2 and c2._gf_next is None
    assert c0.__module__ == oMod.__name__
    st = game.gfmod._registry.state()
    assert st['skills'] == [9081]


def test_attrs_merge_and_override(game):
    declare_skill(game, attrs={'m_BaseAttrData': {'Att': 5, 'ColdTime': 300}, 'm_ForbidRule': 0, 'm_ExtSynAttr': {'Att': 1}}, cooldown=8)
    apply(game)
    oCls = game.cl_perform.GetPerformModule(9081)
    assert oCls.m_BaseAttrData['ColdTime'] == 300 and oCls.m_BaseAttrData['Att'] == 5 and oCls.m_BaseAttrData['MaxCover'] == 1
    assert oCls.m_ForbidRule == 0
    assert oCls.m_ExtSynAttr == {'Att': 1, 'ColdTime': 1, 'MaxCover': 1}


def _bad_node_class(game):
    return type('Plain', (object,), {})


@pytest.mark.parametrize('kw,msg', [
    ({'sid': 9000}, 'out of range'),
    ({'sid': 10000}, 'out of range'),
    ({'key': 'F'}, 'not allowed'),
    ({'key': 'z'}, 'not allowed'),
    ({'cooldown': 0}, 'cooldown'),
    ({'cooldown': True}, 'cooldown'),
    ({'nodes': []}, 'at least one node'),
    ({'nodes': [('Dash', 'WinkPos', {})]}, '缺少参数 distance'),
    ({'nodes': [('Dash', 'WinkPos', {'distanse': 3.0})]}, 'unknown parameter'),
    ({'nodes': [('Dash', 'WinkPos', {'distance': 99.0})]}, '超出范围'),
    ({'nodes': [('Dash', 'WinkPos', {'distance': 5.0, 'shape': 'cube'})]}, '之一'),
    ({'nodes': [('Dash', 'WinkPos', {'charge': {'distance': [3.0, 8.0]}})]}, 'hold=True'),
    ({'hold': True, 'nodes': [('Dash', 'WinkPos', {'distance': 5.0, 'charge': {'distance': [3.0, 8.0]}})]}, '只能写一处'),
    ({'hold': True, 'nodes': [('W', 'Timer', {'time': 1.0, 'charge': {'time': [1.0, 2.0]}})]}, '不能随蓄力变化'),
    ({'nodes': [('J', 'PowerJump', {})]}, '预留'),
    ({'nodes': [('W', 'Timer', {'time': 1.0, 'show': {'hit': [{'do': 'hand_anim'}]}})]}, '必须写 state'),
    ({'nodes': [('W', 'Timer', {'time': 1.0, 'show': {'hit': [{'do': 'hand_anim', 'state': '1x'}]}})]}, 'Animator 状态名'),
    ({'attrs': {'show': {'hold': [{'do': 'hand_anim', 'state': 'ChargeLoop'}]}}}, '既没有 hold=True'),
    ({'hold': True, 'attrs': {'show': {'hold': [{'do': 'camera_shake'}]}}}, 'show\\[hold\\] 只能用'),
    ({'attrs': {'show': {'cancel': []}}}, 'show 写了 cancel'),
    ({'attrs': {'show': {'halt': [{'do': 'camera_shake'}]}}}, 'show\\[halt\\] 只能用'),
    ({'hold': True, 'attrs': {'show': {'cancel': [{'do': 'weapon_up'}]}}}, 'show\\[cancel\\] 只能用'),
    ({'attrs': {'show': {'start': [{'do': 'hand_anim', 'state': 'A', 'optional': 'yes'}]}}}, 'True / False'),
    ({'nodes': [('W', 'Timer', {'time': 1.0, 'show': {'hit': [{'do': 'effect', 'path': 'nope'}]}})]}, 'FX_ALIASES'),
    ({'nodes': [('W', 'Timer', {'time': 1.0, 'show': {'boom': []}})]}, '未知事件'),
    ({'attrs': {'m_SID': 1}}, 'cannot be set'),
    ({'attrs': {'m_PFType': 1}}, 'cannot be set'),
    ({'attrs': {'show': {'start': [{'do': 'fov', 'delta': 99.0}]}}}, '超出范围'),
    ({'charge_time': 0.0, 'hold': True}, 'charge_time'),
])
def test_invalid_declarations(game, kw, msg):
    declare_skill(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert 9081 not in game.cl_perform.g_PerformModule


def test_close_phases_and_optional_hand_anim_accepted(game):
    # halt / cancel 时间线（收尾归 mod，空列表 = 什么都不做）与可选的 hand_anim 状态：逻辑层与 SDK 同一份校验，能登记
    declare_skill(game, hold=True, attrs={'show': {
        'hold': [{'do': 'hand_anim', 'state': 'SlamRaise'}],
        'halt': [],
        'cancel': [{'do': 'hand_anim', 'state': 'FormIdle', 'fade': 0.2}],
        'start': [{'do': 'hand_anim', 'state': 'SlamDive', 'fade': 0.05, 'optional': True}]}})
    apply(game)
    assert 9081 in game.cl_perform.g_PerformModule


def test_inner_class_must_be_primitive(game):
    cls = declare_skill(game)
    cls.Helper = type('Helper', (object,), {})
    with pytest.raises(ValueError, match='must derive from a node primitive'):
        apply(game)


def test_sid_used_by_game(game):
    declare_skill(game, sid=9404)
    with pytest.raises(ValueError, match='already used by the game'):
        apply(game)


def test_idempotent_and_reapply(game):
    declare_skill(game)
    apply(game)
    oMod = module(game, 9081)
    apply(game)                          # 同一轮的声明再应用一次：模块不变
    assert module(game, 9081) is oMod
    reg = game.gfmod._registry
    reg.clear()
    declare_skill(game)                  # 重新导入 mod（新一轮声明）：重建模块，号仍是自己的
    apply(game)
    assert module(game, 9081) is not oMod and module(game, 9081).__name__ == 'gfmods_gen.skill.p9081'


def test_failure_later_in_round_rolls_back(game):
    declare_skill(game)
    game.gfmod._registry.declare('patch_weapon', 'alpha', 1999, None, type('P', (object,), {'__module__': 'gfmods.alpha.x'}),
                                 {'name': None, 'desc': None, 'skills': None, 'effects': None})
    before_mod = dict(game.cl_perform.g_PerformModule)
    before_path = dict(game.cl_perform.load.g_PerformPath)
    with pytest.raises(ValueError):
        apply(game)
    assert dict(game.cl_perform.g_PerformModule) == before_mod
    assert dict(game.cl_perform.load.g_PerformPath) == before_path


# ---- 逻辑层节点：用模拟的客户端节点数据驱动 ----

def test_action_drives_nodes_with_client_data(game):
    hits = []

    def Hit(cls, skill):
        hits.append((cls.m_SID, skill.m_Update['CurVID'], cls.param(skill, 'distance'), cls.charge(skill)))

    declare_skill(game, hold=True, nodes=[
        ('Dash', 'WinkPos', {'charge': {'distance': [4.0, 12.0], 'speed': [20.0, 30.0]}, 'radius': 1.5, 'Hit': classmethod(Hit)}),
        ('Wait', 'Timer', {'time': 0.3, 'times': 2})])
    apply(game)
    oMod = module(game, 9081)
    defs = importlib.import_module('cl_commondefines')
    skill = FakeSkill(net=charge_net(0, 500))
    oMod.Action(skill)
    assert [d['ID'] for d in skill.m_Stack] == [0]                     # 节点 0：m_SID 0、序号 0 -> 节点号 0
    cls, args, kw = skill.m_Shown[0]
    assert cls is oMod.CCartoon0
    assert args == (0, 25.0, [1.5], []) and kw['dashshape'] == defs.ATT_SHAPE_SPHERE and kw['targettype'] == defs.OBJ_ENEMY
    assert kw['acceleration'] == 1.0 and kw['decrease'] == 2.0 and kw['hitOver'] is False
    # 客户端报上来的命中：逻辑层的节点 Update 对每个受击者设 CurVID 再调 Hit
    skill.m_Update['CurVID'] = 42
    oMod.CCartoon0.Hit(skill)
    assert hits == [(0, 42, 8.0, 0.5)]
    # 节点结束：建下一个（Timer，节点号 1 << 8 = 256）
    oMod.CCartoon0.End(skill)
    assert [d['ID'] for d in skill.m_Stack] == [0, 256]
    cls, args, kw = skill.m_Shown[1]
    assert cls is oMod.CCartoon1 and args == (30, 2)
    oMod.CCartoon1.End(skill)                                            # 最后一个节点结束不再建
    assert len(skill.m_Stack) == 2


def test_charge_absent_is_zero_and_shared_by_later_nodes(game):
    declare_skill(game, hold=True, nodes=[('Wait', 'Timer', {'time': 0.2}),
                                          ('Wave', 'DirectPos', {'charge': {'radius': [2.0, 6.0]}})])
    apply(game)
    oMod = module(game, 9081)
    skill = FakeSkill()
    oMod.Action(skill)
    assert game.gfmod.charge(skill) == 0.0
    skill.m_NetReceive.update(charge_net(1, 1000))
    oMod.CCartoon0.End(skill)
    cls, args, kw = skill.m_Shown[1]
    assert args == ([6.0],) and kw['multipleExplode'] is False and kw['explosion'] is False
    assert game.gfmod.charge(skill) == 1.0


def test_server_checked_cast_halts(game):
    declare_skill(game)
    apply(game)
    skill = FakeSkill(check=1)
    module(game, 9081).Action(skill)
    assert skill.halted == ['gfmod-no-client'] and skill.m_Shown == []


def test_author_errors_are_logged_not_raised(game):
    def Hit(cls, skill):
        raise RuntimeError('boom')

    def Start(cls, skill):
        skill.m_Update['started'] = cls.__name__

    declare_skill(game, nodes=[('Dash', 'WinkPos', {'distance': 5.0, 'Hit': classmethod(Hit)})], attrs={'Start': classmethod(Start)})
    apply(game)
    skill = FakeSkill()
    module(game, 9081).Action(skill)
    assert skill.m_Update['started'] == 'Skill9081'
    module(game, 9081).CCartoon0.Hit(skill)        # 不抛出


def test_helpers_kept_on_node_class(game):
    def bonus(cls, skill):
        return 3

    declare_skill(game, nodes=[('Dash', 'WinkPos', {'distance': 5.0, 'bonus': classmethod(bonus)})])
    apply(game)
    assert module(game, 9081).CCartoon0.bonus(None) == 3


def test_inspect(game):
    declare_skill(game, nodes=[('Dash', 'WinkPos', {'distance': 5.0}), ('Wait', 'Timer', {'time': 0.2})])
    apply(game)
    info = importlib.import_module('gfmod._skill').inspect_skill(9081)
    assert info['found'] and info['cold_time'] == 600
    assert info['nodes'] == [{'sid': 0, 'id': 0, 'kind': 'WinkPos', 'name': 'Dash'}, {'sid': 1, 'id': 256, 'kind': 'Timer', 'name': 'Wait'}]


# ---- 英雄的额外技能 ----

def test_hero_extra_skills_take_skill_keys(game):
    declare_skill(game, sid=9081, key='Z')
    declare_skill(game, sid=9082, key='G')
    declare_hero(game, extra=[9081, {'skill': 9082, 'key': 'X'}])
    apply(game)
    new = game.cl_hero.GetHeroData(540)
    assert new.m_PerformList == (1310, 4249, 9090, 9084, 9081, 9082)      # 冲刺、通用被动、两个展示位，再加额外技能
    assert new.m_HeroPerform == {'Career': 9090}
    assert importlib.import_module('gfmod._hero').decl_of(540)['extra_resolved'] == [{'key': 'Z', 'skill': 9081}, {'key': 'X', 'skill': 9082}]


@pytest.mark.parametrize('extra,msg', [
    ([1331], 'must be declared with @skill'),          # 原版技能
    ([{'key': 'Z', 'skill': 9081}, {'key': 'Z', 'skill': 9082}], 'twice'),
    ([9081, {'skill': 9082, 'key': 'Z'}], 'twice'),
    ([{'skill': 9081, 'key': 'E'}], 'not allowed'),
    ([{'key': 'Z'}], 'each extra skill'),
    ({'Z': 1}, 'list'),
    (['9081'], 'each extra skill'),
])
def test_hero_extra_skills_invalid(game, extra, msg):
    declare_skill(game, sid=9081, key='Z')
    declare_skill(game, sid=9082, key='G')
    declare_hero(game, extra=extra)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert game.cl_hero.GetHeroData(540) is None


# ---- 示例 mod：源码原样执行，SDK 提取的节点图与运行时生成的一致 ----

def _brawler_files():
    with open(os.path.join(BRAWLER, 'logic', 'brawler.py'), encoding='utf-8') as f:
        return {'brawler.py': f.read()}


def test_example_brawler_boots_and_matches_sdk(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('example_brawler', _brawler_files())])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    assert sorted(st['skills']) == [9081, 9082, 9083, 9084, 9091] and st['heroes'] == [540] and st['modes'] == ['fist'] and st['resources'] == ['rage']
    sys.path.insert(0, os.path.join(MODKIT, 'sdk'))
    try:
        extract = importlib.import_module('gfmod_sdk.extract')
        decls = [d for d in extract.read_declarations(os.path.join(BRAWLER, 'logic', 'brawler.py')) if d['kind'] == 'skill']
    finally:
        sys.path.remove(os.path.join(MODKIT, 'sdk'))
    S = importlib.import_module('gfmod._skillspec')
    for d in decls:
        info = st['inspect_skills'][str(d['sid'])]
        assert [(n['sid'], n['kind'], n['name']) for n in info['nodes']] == [(n['index'], n['kind'], n['name']) for n in d['nodes']]
        assert [n['id'] for n in info['nodes']] == [S.node_id(n['index']) for n in d['nodes']]
        oMod = module(game, d['sid'])
        for n, c in zip(d['nodes'], importlib.import_module('gfmod._skill').node_classes(oMod)):
            assert c._gf_fixed == n['params'] and c._gf_charge == n['charge']        # 两层参数同一份
        assert info['cold_time'] == int(round(d['cooldown'] * 100))
    hero = game.cl_hero.GetHeroData(540)
    assert set([9081, 9082, 9083, 9084, 9091]) <= set(hero.m_PerformList)  # 形态按键里的技能自动加进英雄
    # 常驻形态：形态没有 enter（没有切换技能），英雄的缺省形态是它
    assert st['inspect_modes']['fist']['enter'] is None and None not in hero.m_PerformList
    assert importlib.import_module('gfmod._hero').decl_of(540)['meta']['default_mode'] == 'fist'


def test_example_brawler_hits(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('example_brawler', _brawler_files())])
    assert game.gfmod._boot(session(mods))['ok']
    acts = importlib.import_module('cl_action')
    del acts.g_Calls[:]
    g = FakeGame()
    m = FakeMonster(5, pos=(3.0, 0.0, 0.0))
    g.objects[5] = m
    net = charge_net(0, 1000)
    net[256] = {'Start': (2.0, 0.0, 0.0), 'End': (3.0, 0.0, 0.0), 'Dict': {}}      # 拳击节点：球心在 (2,0,0)，朝 +x
    skill = FakeSkill(net=net, game=g)
    oMod = module(game, 9081)
    oMod.Action(skill)
    assert skill.m_Shown[0][1][:2] == (0, 48.0) and skill.m_Shown[0][2]['hitOver'] is True      # 满蓄力冲刺速度；命中即停
    oMod.CCartoon0.End(skill)                          # 冲刺没撞到敌人：拳击不出，技能到此结束
    assert [d['ID'] for d in skill.m_Stack] == [0]
    skill = FakeSkill(net=net, game=g)
    oMod.Action(skill)
    skill.m_Update['CurVID'] = 5
    oMod.CCartoon0.Hit(skill)
    oMod.CCartoon0.End(skill)                          # 撞到了：建拳击节点（节点号 256）
    assert [d['ID'] for d in skill.m_Stack] == [0, 256]
    oMod.CCartoon1.Hit(skill)
    assert [c for c in acts.g_Calls if c[0] != 'SendUseCareerPFMsg'] == [('PerformDamage', 5, {'Att': 2000})]
    assert [c[0] for c in acts.g_Calls].count('SendUseCareerPFMsg') == 2       # 崩拳是主要技能：每次施放发 MSG_WAR_USE_CAREERPF（同原版职业技能）
    push = m.pushes[0]
    assert push[0] == (1.0, 0.0, 0.0)                  # 沿出拳方向
    assert abs(push[1] * push[2] - 14.0 * (1 + (0.6 - 1) * 0.4)) < 1e-6      # 满蓄力主目标 14 米，离球心 1 米（半径 2.5）按边缘系数衰减
    assert m.struck[0][0] == 'gfmod_knock'
    S = importlib.import_module('gfmod._skillspec')
    air = dict(net)
    air[0] = {'Dict': dict(net[0]['Dict'])}
    air[0]['Dict'][S.AIR_KEY] = 1
    skill = FakeSkill(net=air, game=g)
    oMod.Action(skill)
    assert skill.m_Shown[0][1][1] == pytest.approx(48.0 * 1.3)   # 空中出拳：客户端报"在空中"，逻辑层速度同样乘 air_speed_scale


# ---- 平台效果：击飞 ----

class FakeMoveCtrl(object):
    def __init__(self, owner, accept=True):
        self.owner, self.accept = owner, accept

    def PushMove(self, oOwner, tDir, fSpeed, fSecond, iClientAni=1, iFace2Dir=0, func=None):
        if not self.accept:
            return 0
        oOwner.pushes.append((tDir, fSpeed, fSecond))
        oOwner.events.append('push')
        return 1


class FakeMonster(object):
    def __init__(self, iID=5, fight=None, dead=False, keys=0, move=0, pos=(0.0, 0.0, 0.0), push=True):
        D = importlib.import_module('cl_commondefines')
        self.m_ID = iID
        self.m_FightType = D.WARRIOR_MONSTER if fight is None else fight
        self.m_MoveMode = move
        self.dead, self.keys = dead, keys
        self.m_ImmobilizeSource = {}
        self.calls = []
        self.timers = {}
        self.pos = pos
        self.pushes, self.struck, self.events = [], [], []
        self.m_MoveCtrl = FakeMoveCtrl(self, push)

    def GetPos(self):
        return self.pos

    def IsDead(self):
        return self.dead

    def CheckLogicKey(self, k):
        return 1 if self.keys & k else 0

    def IsImmobilize(self):
        return 1 if self.m_ImmobilizeSource else 0

    def SetImmobilize(self, sKey, iSource):
        self.calls.append(('set', sKey, iSource))
        self.m_ImmobilizeSource[sKey] = 1

    def ClearImmobilize(self, sKey, iSource):
        self.calls.append(('clear', sKey, iSource))
        self.m_ImmobilizeSource.pop(sKey, None)

    def Call_Out(self, fn, iDelay, sFlag):
        self.timers[sFlag] = (fn, iDelay)

    def Remove_Call_Out(self, sFlag):
        self.calls.append(('remove', sFlag))
        self.timers.pop(sFlag, None)


def _launch_setup(game, **kw):
    g = FakeGame()
    m = FakeMonster(**kw)
    g.objects[m.m_ID] = m
    skill = FakeSkill(game=g)
    skill.m_Update['CurVID'] = m.m_ID
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    return skill, m, snet


def test_launch_effective(game):
    skill, m, snet = _launch_setup(game)
    assert game.gfmod.fx.launch(skill, height=3.5, time=1.0) is True
    assert m.calls[0] == ('set', 'gfmod_launch', 7) and m.IsImmobilize()
    fn, frames = m.timers['gfmod_launch_end']
    assert frames == 29                                  # (1.0 + 0.15) 秒 * 25 帧
    assert snet.g_Sent == [('ActionSM', 5, 1, 'gfmod:launch:3.50:1.00', 0.0), ('Struck', 5, 1, 1)]
    fn()                                                 # 到时解除定身
    assert m.calls[-1] == ('clear', 'gfmod_launch', 7) and not m.IsImmobilize()


def test_launch_relaunch_restarts_timer_and_explicit_victim(game):
    skill, m, snet = _launch_setup(game)
    assert game.gfmod.fx.launch(skill, stun=2.0, anim=False)
    attacker = type('Attacker', (object,), {'m_Game': skill.m_Game, 'm_ID': 9})()
    assert game.gfmod.fx.launch(attacker, victim=5, time=0.5)          # 也可以传施放者对象 + 受击者 ID
    assert m.calls[-1] == ('remove', 'gfmod_launch_end') and ('set', 'gfmod_launch', 9) in m.calls
    assert ('remove', 'gfmod_launch_end') in m.calls
    assert m.timers['gfmod_launch_end'][1] == 16          # 第二次：0.5 + 0.15 秒
    assert [x[0] for x in snet.g_Sent] == ['ActionSM', 'ActionSM', 'Struck']


@pytest.mark.parametrize('kw,why', [
    ({'dead': True}, 'dead'),
    ({'fight': 4}, 'not-monster'),          # 既不是怪也不是英雄（英雄走 fx 的英雄分支，见 test_monster_skill）
    ({'fight': 134217728 | 16384}, 'boss'),
    ({'keys': 2048}, 'immune-immobilize'),
    ({'keys': 8}, 'super-armor'),
    ({'move': 4}, 'jump-or-fly'),
    ({'move': 8}, 'jump-or-fly'),
])
def test_launch_immune(game, kw, why):
    skill, m, snet = _launch_setup(game, **kw)
    assert game.gfmod.fx.launch(skill) is False
    assert importlib.import_module('gfmod._fx').immune_reason(m) == why
    assert m.calls == [] and snet.g_Sent == []


def test_launch_missing_victim(game):
    skill = FakeSkill()
    assert game.gfmod.fx.launch(skill) is False


@pytest.mark.parametrize('kw', [{'height': 0}, {'height': 9.0}, {'height': '3'}, {'time': 0.1}, {'time': 4.0},
                                {'time': 1.0, 'stun': 0.5}, {'stun': 7.0}, {'height': True}])
def test_launch_bad_args(game, kw):
    skill, m, snet = _launch_setup(game)
    with pytest.raises(ValueError):
        game.gfmod.fx.launch(skill, **kw)
    assert m.calls == [] and snet.g_Sent == []


# ---- 平台效果：击退 ----

def _knock_setup(game, **kw):
    skill, m, snet = _launch_setup(game, **kw)
    importlib.import_module('cl_betree.monsteragent').g_Calls[:] = []
    return skill, m, snet


def test_knockback_stagger_first_then_push(game):
    skill, m, snet = _knock_setup(game, pos=(2.0, 0.0, 0.0))
    assert game.gfmod.fx.knockback(skill, dir=(0, 0, 2), distance=8.0, time=0.4, lift=1.0, stun=0.5) is True
    assert m.pushes == [((0.0, 0.0, 1.0), 20.0, 0.4)]
    assert m.struck == [('gfmod_knock', 22)]                # (0.4 + 0.5) 秒 * 25 帧
    assert m.events == ['struck', 'push']                   # 先硬直后推（硬直会 StopMoving，放在后面会把推截断）
    assert snet.g_Sent == [('ActionSM', 5, 1, 'gfmod:launch:1.00:0.50:k', 0.0), ('Struck', 5, 1, 1)]   # 低弧线上抛复用击飞的表现
    assert m.timers['gfmod_knock_end'][1] == 11


def test_knockback_default_direction_from_skill_then_attacker(game):
    skill, m, snet = _knock_setup(game, pos=(0.0, 0.0, 5.0))
    importlib.import_module('gfmod._skill')._cache(skill)['dir'] = (1.0, 0.0, 0.0)
    assert game.gfmod.fx.knockback(skill, distance=4.0)
    assert m.pushes[-1][0] == (1.0, 0.0, 0.0)
    skill2, m2, _ = _knock_setup(game, pos=(0.0, 0.0, 5.0))
    attacker = FakeMonster(7, pos=(0.0, 0.0, 1.0))
    skill2.m_Game.objects[7] = attacker
    assert game.gfmod.fx.knockback(skill2, distance=4.0)
    assert m2.pushes[-1][0] == (0.0, 0.0, 1.0)                # 没有技能方向：从施放者指向目标


def test_knockback_wall_detection(game):
    acts = importlib.import_module('cl_action')
    del acts.g_Calls[:]
    skill, m, snet = _knock_setup(game, pos=(0.0, 0.0, 0.0))
    assert game.gfmod.fx.knockback(skill, dir=(1, 0, 0), distance=10.0, time=0.5, wall_att=3000, wall_stun=0.8)
    check, _ = m.timers['gfmod_knock_end']
    m.pos = (3.0, 0.0, 0.0)                                   # 只走了 3 米（期望 10）：途中被挡
    check()
    assert ('PerformDamage', 5, {'Att': 3000}) in acts.g_Calls
    assert m.struck[-1] == ('gfmod_knock', 20)
    assert skill.m_Update['CurVID'] == 5                      # 追加伤害后 CurVID 还原
    del acts.g_Calls[:]
    skill, m, snet = _knock_setup(game, pos=(0.0, 0.0, 0.0))
    game.gfmod.fx.knockback(skill, dir=(1, 0, 0), distance=10.0, wall_att=3000)
    m.pos = (9.0, 0.0, 0.0)                                   # 走够了：没撞墙
    m.timers['gfmod_knock_end'][0]()
    assert acts.g_Calls == []
    skill, m, snet = _knock_setup(game, pos=(0.0, 0.0, 0.0))
    game.gfmod.fx.knockback(skill, dir=(1, 0, 0), distance=10.0, wall_att=3000)
    skill.m_Base = None                                       # 技能已经结束：不追加伤害
    m.timers['gfmod_knock_end'][0]()
    assert acts.g_Calls == []


def test_knockback_falloff(game):
    skill, m, snet = _knock_setup(game, pos=(2.5, 0.0, 0.0))
    game.gfmod.fx.knockback(skill, dir=(1, 0, 0), distance=10.0, time=0.5, falloff=((0.0, 0.0, 0.0), 2.5, 0.6))
    assert abs(m.pushes[0][1] * 0.5 - 6.0) < 1e-9             # 在半径边缘：10 x 0.6


@pytest.mark.parametrize('kw,why', [
    ({'dead': True}, 'dead'), ({'fight': 4}, 'not-monster'), ({'fight': 134217728 | 16384}, 'boss'),
    ({'keys': 16}, 'immune-knockback'), ({'move': 4}, 'jump-or-fly'),
])
def test_knockback_immune(game, kw, why):
    skill, m, snet = _knock_setup(game, **kw)
    assert game.gfmod.fx.knockback(skill, dir=(1, 0, 0)) is False
    assert importlib.import_module('gfmod._fx').knock_immune_reason(m) == why
    assert m.pushes == [] and m.struck == [] and snet.g_Sent == []


def test_knockback_push_refused(game):
    skill, m, snet = _knock_setup(game, push=False)
    assert game.gfmod.fx.knockback(skill, dir=(1, 0, 0)) is False and snet.g_Sent == []


@pytest.mark.parametrize('kw', [{'distance': 0.1}, {'distance': 40}, {'time': 0.05}, {'time': 3}, {'lift': -1}, {'lift': 5},
                                {'stun': 6}, {'wall_att': -1}, {'wall_stun': 9}, {'distance': True}])
def test_knockback_bad_args(game, kw):
    skill, m, snet = _knock_setup(game)
    with pytest.raises(ValueError):
        game.gfmod.fx.knockback(skill, dir=(1, 0, 0), **kw)
    assert m.pushes == []


def test_after_hit_chain_rule(game):
    declare_skill(game, nodes=[('Dash', 'WinkPos', {'distance': 5.0, 'stop_on_hit': True}),
                               ('Punch', 'DirectPos', {'when': 'after_hit', 'radius': 2.0}),
                               ('Wait', 'Timer', {'time': 0.2})])
    apply(game)
    oMod = module(game, 9081)
    skill = FakeSkill()
    oMod.Action(skill)
    assert skill.m_Shown[0][2]['hitOver'] is True
    oMod.CCartoon0.End(skill)
    assert [d['ID'] for d in skill.m_Stack] == [0]            # 没命中：后面的节点都不建
    skill = FakeSkill(net={256: {'Start': (0, 0, 0), 'End': (0, 0, 1)}})
    oMod.Action(skill)
    skill.m_Update['CurVID'] = 3
    oMod.CCartoon0.Hit(skill)
    assert oMod.CCartoon0.hits(skill) == 1
    oMod.CCartoon0.End(skill)
    assert [d['ID'] for d in skill.m_Stack] == [0, 256]
    assert oMod.CCartoon1.origin(skill) == (0, 0, 0) and oMod.CCartoon1.direction(skill) == (0.0, 0.0, 1.0)
    oMod.CCartoon1.End(skill)                                 # Wait 不要求命中
    assert [d['ID'] for d in skill.m_Stack] == [0, 256, 512]


def test_first_node_cannot_need_hit(game):
    declare_skill(game, nodes=[('Punch', 'DirectPos', {'when': 'after_hit'})])
    with pytest.raises(ValueError, match='first node'):
        apply(game)


# ---- 第②批：射线、扇形、上一个节点终点、充能 ----

def test_raycast_and_prev_end_and_sector(game):
    declare_skill(game, nodes=[('Shot', 'RayCast', {'distance': 50.0, 'pierce': 1}),
                               ('Blast', 'DirectPos', {'center': 'prev_end', 'radius': 3.0}),
                               ('Cone', 'DirectPos', {'shape': 'sector', 'radius': 4.0, 'angle': 60.0, 'height': 2.5})])
    apply(game)
    oMod = module(game, 9081)
    defs = importlib.import_module('cl_commondefines')
    assert issubclass(oMod.CCartoon0, importlib.import_module('cl_perform.cartoon.defines').RayCastCartoon)
    skill = FakeSkill(net={0: {'Start': (0, 1, 0), 'End': (0, 1, 10)}})
    oMod.Action(skill)
    cls, args, kw = skill.m_Shown[0]
    assert args == (1, 50.0, 500.0) and kw['targettype'] == defs.OBJ_ENEMY and kw['radius'] == 0.0
    assert oMod.CCartoon0.direction(skill) == (0.0, 0.0, 1.0)
    oMod.CCartoon0.End(skill)
    assert skill.m_Shown[1][1] == ([3.0],) and skill.m_Shown[1][2]['attshape'] == defs.ATT_SHAPE_SPHERE
    oMod.CCartoon1.End(skill)
    assert skill.m_Shown[2][1] == ([4.0, 2.5, 60.0],) and skill.m_Shown[2][2]['attshape'] == defs.ATT_SHAPE_SECTOR


def test_charges_and_interval(game):
    declare_skill(game, cooldown=0.8, attrs={}, nodes=[('Shot', 'RayCast', {})])
    game.gfmod._registry.g_Decls[-1]['meta'].update({'charges': 4, 'interval': 0.33})
    apply(game)
    oCls = game.cl_perform.GetPerformModule(9081)
    assert oCls.m_BaseAttrData['MaxCover'] == 4 and oCls.m_BaseAttrData['ColdTime'] == 80 and oCls.m_BaseAttrData['UseInterval'] == 33
    info = importlib.import_module('gfmod._skill').inspect_skill(9081)
    assert info['charges'] == 4 and info['interval'] == 33


@pytest.mark.parametrize('meta,nodes,msg', [
    ({'charges': 0}, None, 'charges'), ({'charges': 21}, None, 'charges'), ({'interval': -1}, None, 'interval'),
    ({}, [('B', 'DirectPos', {'center': 'prev_end'})], 'prev_end'),
    ({}, [('B', 'DirectPos', {'shape': 'blob'})], '之一'),
    ({}, [('R', 'RayCast', {'pierce': 11})], '超出范围'),
])
def test_batch2_invalid(game, meta, nodes, msg):
    declare_skill(game, nodes=nodes)
    game.gfmod._registry.g_Decls[-1]['meta'].update(meta)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_knockback_away_from(game):
    skill, m, snet = _knock_setup(game, pos=(0.0, 0.0, 3.0))
    assert game.gfmod.fx.knockback(skill, away_from=(0.0, 0.0, 0.0), distance=3.0, time=0.25)
    assert m.pushes[0][0] == (0.0, 0.0, 1.0)


def test_jumpcrash_args(game):
    declare_skill(game, nodes=[('Leap', 'JumpCrash', {'up_speed': 10.0, 'aim': True}), ('Slam', 'DirectPos', {'radius': 4.0})])
    apply(game)
    oMod = module(game, 9081)
    assert issubclass(oMod.CCartoon0, importlib.import_module('cl_perform.cartoon.defines').JumpCrashCartoon)
    skill = FakeSkill()
    oMod.Action(skill)
    cls, args, kw = skill.m_Shown[0]
    assert args == (10.0, 10.0, 12.0) and kw == {}
