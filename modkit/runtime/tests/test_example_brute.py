"""示例 example_brute（全新种类的怪物"酸蚀重甲"）：按 mod 的方式加载（_boot），再在假战场里走一遍：
骨架 21821（荒漠泰坦）的实例 / 模板、PFAI 按距离与阶段选招、阶段 2 的冷却倍率、三个技能的服务器分支（位置、prev_end、命中英雄的伤害 / 击退 / 腐蚀、
腐蚀弹按 AI 的连发次数 repeat_from 再走一遍、节点号）；关卡声明（线路里刷 40101）。"""
import importlib
import os

import pytest

from fakemonster import AIOwner, FakeMonster
from fakeworld import FakeGame
from test_boot import session
from test_monster_skill import HERO, MonsterSkill, calls
from test_patch import add_mods
from test_skill import module

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BRUTE = os.path.join(MODKIT, 'examples', 'example_brute')
SID, SLAM, BOLT, RAM = 40101, 46101, 46102, 46103


def _src(name):
    with open(os.path.join(BRUTE, 'logic', name), encoding='utf-8') as f:
        return f.read()


def D():
    return importlib.import_module('cl_commondefines')


def A():
    return importlib.import_module('cl_action')


@pytest.fixture
def booted(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('example_brute', {'brute.py': _src('brute.py')})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    return game, st


def test_boot_registers_monster_skills_and_ai(booted):
    game, st = booted
    assert st['monsters'] == [SID]
    info = st['inspect_monsters'][str(SID)]
    assert info['name'] == '酸蚀重甲' and info['skeleton'] == 21821 and info['data_sid'] == SID            # 种类号是自己的，不是荒漠泰坦的 2182
    kind = info['kind']
    assert kind['registered'] and kind['tier'] == 'normal' and kind['attr_class'] == 3 and kind['flaw_range'] == [45] and kind['weakness']
    D_ = D()
    assert kind['flaw'][D_.FLAW_SIZE] == 178 and kind['flaw'][D_.FLAW_UNBALANCE_PROB] == 3000 and kind['flaw'][D_.FLAW_KILLLINE] == 3000      # 声明的破绽 + 普通档缺省
    assert not info['in_base_monster_map']                                  # 不混进原版关卡的随机刷怪
    assert info['att_perform'] == SLAM and info['skills'] == [SLAM, BOLT, RAM]
    assert info['phases'] == {'1': 35000, '2': 35001} and info['perform_list'] == [BOLT, RAM, 35002]      # 35002 = 体型 1.15 的常驻被动
    assert info['tree'] == 'MonsterHugeNear.HugeTankNearFsm'                # 没写 AI.tree：沿用骨架的行为树
    ai = info['ai']
    assert ai['registered'] and ai['pfai'] == 390101
    assert ai['groups'] == {'1001': [SLAM, 1, 1], '1002': [BOLT, 1, 2], '1003': [RAM, 1, 1]}
    assert ai['passives'] == {'35000': 'phase1', '35001': 'phase2', '35002': 'scale'}
    cls = game.cl_wardata.CWarData().GetMonsterData(SID)
    first = cls.m_BaseAttrInfo[1]
    assert first['MoveSpeed'] == 80 and first['Toughness'] == 30 and first['HPMax'] == 306000 and first['Att'] == 2500   # 没写的随骨架
    assert cls.m_ExtraAIArgs == {'FightMinDis': 0, 'FightMaxDis': 6, 'WaitPatrolRadius': 4, 'ViewR': 30, 'ViewAngle': 120, 'GuardDis': 25,
                                 'SearchDis': 35, 'PFAI': 390101}
    assert cls.m_FightType == 134217728 | 4096 | 6 and cls.m_ExtraPerform == {}          # 骨架的分类位（重型近战）、不带骨架按周目的额外被动
    for sid, (lo, hi), cd in ((SLAM, (0, 7.0), 600), (BOLT, (5.0, 24.0), 400), (RAM, (5.0, 18.0), 800)):
        oCls = game.cl_perform.GetPerformModule(sid)
        assert oCls.m_PFType == D().PF_TYPE_MONSTERACT and oCls.m_BaseAttrData['AttDistance'] == hi and oCls.m_BaseAttrData['ColdTime'] == cd
        assert oCls._gf_range == (lo, hi)


def _choose(oCls, owner):
    ai = oCls(owner)
    d = ai.ChoosePFGroup(owner, D().MONSTER_PFAI_CATCH, {'Enemy': owner.target})
    return ai.m_CurGroup if d else None


def test_ai_picks_by_distance_and_phase(booted):
    game, _ = booted
    oCls = importlib.import_module('cl_betree.pfai').GetPerformAI(390101)
    skills = [SLAM, BOLT, RAM]
    assert _choose(oCls, AIOwner(skills, dist=3.0)) == 1001                 # 近身：砸地
    assert _choose(oCls, AIOwner(skills, dist=12.0)) == 1002                # 中远：腐蚀弹
    assert _choose(oCls, AIOwner(skills, dist=30.0)) is None                # 超出所有招式
    assert _choose(oCls, AIOwner(skills, dist=12.0, hp_ratio=0.4, phase=2, rolls=[10])) == 1003     # 阶段 2：6.5–18 米 腐蚀弹 10 + 冲撞 8，掷到 10 -> 冲撞
    assert _choose(oCls, AIOwner(skills, dist=20.0, hp_ratio=0.4, phase=2)) == 1002                 # 18 米外没有冲撞
    assert _choose(oCls, AIOwner(skills, dist=12.0, phase=1, rolls=[9])) == 1002                     # 阶段 1 这一段只有腐蚀弹（权重 10）


def test_phase_two_shortens_all_cooldowns(booted):
    game, _ = booted
    A().g_PerformAttr[:] = []
    w = FakeGame()
    mob = FakeMonster(w, 5, game.cl_wardata.CWarData().GetMonsterData(SID), hp=10000)
    mob.enter_scene()
    assert mob.m_Phase == 1 and mob.scales == [115]
    mob.set_hp(5000)
    assert mob.m_Phase == 2
    assert sorted((c[2], c[3], c[4]) for c in A().g_PerformAttr if c[0] == 'set') == [(SLAM, 'ColdTime', -4000), (BOLT, 'ColdTime', -4000), (RAM, 'ColdTime', -4000)]


def test_slam_hits_hero_with_damage_and_knockback(booted):
    game, _ = booted
    oMod = module(game, SLAM)
    sk = MonsterSkill()
    del A().g_Calls[:]
    oMod.Action(sk)
    assert ('AddLogicKey', D().FIGHT3_KEY_IGNORETHUMP) in A().g_Calls      # interruptible=False
    _, args, _ = sk.m_Ctrl[-1]
    assert args == (100, 1)                                                   # 前摇 1 秒
    center = sk.m_NetSend[0]['Start']
    assert center == pytest.approx((0.0, 0.0, -2.0), abs=1e-6)                # 身前 2 米（怪物朝 -Z），发给客户端画预警圈
    oMod.CCartoon0.End(sk)
    cls, args, kw = sk.m_Ctrl[-1]
    assert cls is oMod.CCartoon1 and args[0] == pytest.approx(center) and args[2] == [6.0]     # 球心 = 前摇定下的点，半径 6
    sk.m_Update['CurVID'] = HERO
    oMod.CCartoon1.Hit(sk)
    assert ('WeaponDamage', HERO, {'Att': 180}, False) in A().g_Calls
    push = calls('PushHeroVictim')
    assert push and push[0][1] == HERO and push[0][4] == 6.0                 # 击退 6 米
    oMod.CCartoon1.End(sk)
    assert ('StartBackSwing', 60) in A().g_Calls


def test_lob_repeats_with_ballistic_count_and_corrodes(booted):
    game, _ = booted
    oMod = module(game, BOLT)
    sk = MonsterSkill(ballistic=2)
    del A().g_Calls[:]
    importlib.import_module('cl_state').g_Added[:] = []
    oMod.Action(sk)
    assert sk.m_NetSend[0] == {'Start': (0.0, 0.0, -6.0)}                    # 落点预警圈在目标脚下
    for _ in range(2):
        oMod.CCartoon0.End(sk)
        cls, args, kw = sk.m_Ctrl[-1]
        assert cls is oMod.CCartoon1 and kw['ignoreMonster'] is True and sk.m_Stack[-1]['Casting'] == 0     # 飞行物不让怪物处于施法中
        sk.m_Stack[-1]['Final'] = (0.5, 0.0, -6.0)
        oMod.CCartoon1.End(sk)
        cls, args, kw = sk.m_Ctrl[-1]
        assert cls is oMod.CCartoon2 and args[0] == (0.5, 0.0, -6.0) and kw['explosion'] is True
        sk.m_Update['CurVID'] = HERO
        oMod.CCartoon2.Hit(sk)
        oMod.CCartoon2.End(sk)
    assert [d['ID'] for d in sk.m_Stack] == [0, 256, 512, 1, 257, 513]       # repeat_from="Aim"：同号节点序号递增（客户端 ChainNodeIds 同一序列）
    assert calls('WeaponDamage').count(('WeaponDamage', HERO, {'Att': 90}, False)) == 2
    added = [a for a in importlib.import_module('cl_state').g_Added if a[1] == 20027]
    assert len(added) == 2 and added[0][0] == HERO and added[0][2] == D().STATE_TIME_LIMIT and added[0][3] == 100      # 腐蚀 4 秒 = 100 帧
    assert added[0][4]['AID'] == 30                                          # 来源 = 施放的怪物
    assert calls('StartBackSwing') == [('StartBackSwing', 50)]               # 两遍走完才进后摇


def test_ram_dashes_fixed_distance_toward_cast_target(booted):
    game, _ = booted
    oMod = module(game, RAM)
    sk = MonsterSkill()
    sk.m_Base['vEnd'] = (6.0, 0.0, 0.0)                                       # AI 施放时记下的目标点（cast_target）
    oMod.Action(sk)
    assert sk.m_NetSend[0] == {'Start': (0.0, 0.1, 0.0), 'End': (6.0, 0.0, 0.0)}
    oMod.CCartoon0.End(sk)
    cls, args, kw = sk.m_Ctrl[-1]
    assert cls is oMod.CCartoon1 and args[0] == pytest.approx((14.0, 0.0, 0.0)) and args[3] == 18.0       # 沿 cast_target 方向冲 14 米、18 米/秒
    assert kw['Herobreak'] is True and kw['staticbreak'] is True and sk.m_Stack[-1]['Casting'] == 1


def test_level_declaration_spawns_the_brute(game):
    """关卡源码与打包产物（examples/build/example_brute：线路在里面）：第 9 号房间第一波必刷 1 只 40101。"""
    game.gfmod._registry.set_mod_dirs([{'id': 'example_brute', 'dir': os.path.join(MODKIT, 'examples', 'build', 'example_brute')}])
    for name in ('brute', 'stage'):
        exec(compile(_src(name + '.py'), name + '.py', 'exec'), {'__name__': 'gfmods.example_brute.' + name})
    assert game.gfmod._registry.apply() == [SLAM, BOLT, RAM, SID, 8100111]
    load = importlib.import_module('cl_wardata.levelconf.load')
    assert load.g_LevelConfig[8100111]['topology'] == [[11, 9]] and load.g_LevelConfig[8100111]['map'] == 1110103
    pool = importlib.import_module('cl_wardata.wm3001').CLevelCtrlElement.m_LevelCtrlConf[1]['CtrlInfo'][1]
    assert 8100111 in pool['NormalStore'] and pool['LevelChooseWeight'][8100111] == 10 and 1101177 in pool['NormalStore']
    from test_level import hooks
    hooks(game)
    line = load.GetLevelConfData(8100111)['line']['gfmod_example_brute_levels_9_brute']
    first = [e for e in line['monsterspawn'] if e['Index'] in (1, 2, 3, 4, 5, 6)]
    keyed = [dict((str(k), v) for k, v in e['CustomAI'].items()) for e in first]       # 真游戏的 CLineJsonUnit 把键转成整数（unitobj.py:218），假的不转
    assert len(first) == 6 and all(ai['2123']['MonsterSID'] == SID and ai['2123']['DefCnt'] == 1 for ai in keyed)
    assert all(dict((str(k), v) for k, v in e['AssignSID'].items()) == {'4': [2123]} for e in first)
    wave = [a for r in line['SpawnRule'] for a in r['Action'] if a.get('type') == 'AreaMonster' and sorted(int(k) for k in a['param'][1]) == [1, 2, 3, 4, 5, 6]]
    assert len(wave) == 1 and wave[0]['param'][2] == [[1, 100]]                      # 这一波必刷 1 只
