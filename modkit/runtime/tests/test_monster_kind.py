"""mod 怪物自己的种类号（DataSID = sid）：种类模板登记进游戏的模板缓存、按档位自动登记的种类规则、作者声明的破绽、
档位（tier / elite），以及成就 / 赛季任务 / 存档按种类号的判断不再把 mod 怪物算成原版那一种（调研 docs/research/monster_own_kind.md）。"""
import copy
import importlib

import pytest

from fakemonster import FakeMonster, install_monster_skills
from fakeworld import FakeGame

SLAM, BOLT = 21011, 21012
TITAN_SKILLS = [21821, 21822]


@pytest.fixture
def skills(game):
    install_monster_skills([SLAM, BOLT] + TITAN_SKILLS)
    return game


def apply(game):
    return game.gfmod._registry.apply()


def top():
    return importlib.import_module('cl_platformdata')


def D():
    return importlib.import_module('cl_commondefines')


def skeleton(game, sid=40101, skel=21821, mod='alpha', **kw):
    ai = game.gfmod.ai
    brain = type('AI', (ai.Brain,), {'moves': [ai.use(SLAM, dist=(0, 6))]})
    cls = type('M%d' % sid, (object,), {'__module__': 'gfmods.%s.x' % mod, 'AI': brain})
    return game.gfmod.monster(sid, skeleton=skel, name='Mod', **kw)(cls)


def variant(game, sid=40011, base=21013, mod='alpha', body=None, **kw):
    d = {'__module__': 'gfmods.%s.x' % mod}
    d.update(body or {})
    cls = type('V%d' % sid, (object,), d)
    return game.gfmod.monster(sid, base, 'Var', **kw)(cls)


def kind_tables(game):
    P = game.pc
    for ds in (2101, 2102, 2182):
        top().GetMonsterConfig(ds)          # 游戏自己的惰性缓存先暖好：只比较 mod 造成的变化
    P.GetMonsterFlaw()
    return {'cache': dict(top().g_MonsterConfigModule), 'list': tuple(P.g_MonsterConfigModule), 'cls': dict(P.g_MonsterAttrClassify),
            'flaw': copy.copy(P.g_MonsterFlaw), 'ranges': {k: list(v) for k, v in P.g_MonsterFlawRange.items()}, 'weak': list(P.g_WeaknessFlawMonster),
            'share': list(P.g_ShareFlawCountMonster), 'immune': list(P.g_ImmuneExecuteMonster),
            'monster_data': dict(game.cl_wardata.CWarData.m_MonsterData)}


# ---- 种类模板：登记进模板缓存，走游戏自己的取模板路径（调研 2.2 A1–A3）----

def test_kind_template_goes_through_the_game_cache(skills):
    game = skills
    skeleton(game)
    variant(game)
    apply(game)
    for sid in (40101, 40011):
        mod = top().g_MonsterConfigModule[sid]
        assert getattr(mod, '_gfmod') and mod.CMonsterData.m_DataSID == sid
        assert top().GetMonsterConfig(sid) is mod.CMonsterData                  # GetMonsterConfig 先查缓存（cl_platformdata/__init__.py:335-354）
        assert not game.pc.ValidMonsterConfig(sid)                              # 不进只读名单（进了名单、缓存却被清掉会去 import 不存在的 c<号>）
        cls = game.cl_wardata.CWarData().GetMonsterData(sid)                     # A1：游戏的 InitBaseData 按 m_DataSID 取模板
        assert cls.m_DataSID == sid and 'InitBaseData' not in cls.__dict__
        assert cls.GetCreateDelayFrame() == 0 and cls.GetCreateEffect() == 0     # A2：房间挑战 / 雪山 / 征服召唤时调的两个类方法
    assert top().GetMonsterConfig(40101).m_AttackCost == 3                       # A3：生存模式按种类号取模板的 m_AttackCost（骨架模板的值）
    assert top().GetMonsterConfig(40011).m_AttackCost == 1                       # base 模板的子类：继承 base 的
    assert top().GetMonsterConfig(2182).m_DataSID == 2182 and top().GetMonsterConfig(2101).m_DataSID == 2101    # 原版模板不动


def test_live_object_carries_own_kind(skills):
    # 建怪时 m_DataSID / m_FlawSID 取实例类的（resdata.py:112-113）：局内对象上就是自己的号
    game = skills
    skeleton(game)
    apply(game)
    w = FakeGame()
    mob = FakeMonster(w, 5, game.cl_wardata.CWarData().GetMonsterData(40101))
    assert mob.m_DataSID == 40101


def test_kind_id_taken_by_the_game(skills):
    game = skills
    P = game.pc
    P.g_MonsterConfigModule = tuple(P.g_MonsterConfigModule) + (40101,)         # 游戏更新后占了这个种类号
    skeleton(game)
    with pytest.raises(ValueError, match='kind id 40101'):
        apply(game)


def test_kind_id_in_cache_but_not_ours(skills):
    game = skills
    import types
    top().g_MonsterConfigModule[40011] = types.ModuleType('x')
    variant(game)
    with pytest.raises(ValueError, match='template cache'):
        apply(game)


def test_only_own_rows_written_and_round_is_idempotent(skills):
    game = skills
    before = kind_tables(game)
    skeleton(game, flaw={'size': 150, 'unbalance_prob': 2500}, tier='normal')
    variant(game)
    apply(game)
    after = kind_tables(game)
    for k in ('cache', 'cls', 'flaw', 'monster_data'):
        diff = set(after[k]) - set(before[k])
        assert diff <= {40101, 40011}, (k, diff)
        assert all(after[k][x] is before[k][x] or after[k][x] == before[k][x] for x in before[k]), k      # 原版的项不动
    assert after['ranges'][45] == before['ranges'][45] + [40101] and after['weak'] == before['weak'] + [40101]
    assert after['list'] == before['list'] and after['share'] == before['share'] and after['immune'] == before['immune']
    # 游戏在局内原地往范围 / 弱点名单里加妖化后的 FlawSID（flawcon.py:103-106、:833-835）；下一局重放幂等
    game.pc.g_MonsterFlawRange[99] = game.pc.g_MonsterFlawRange.get(99, []) + [50101]
    snap = kind_tables(game)
    apply(game)
    assert kind_tables(game) == snap


def test_failed_round_rolls_back_kind_tables(skills):
    game = skills
    before = kind_tables(game)
    skeleton(game, tier='elite', flaw={'size': 150, 'unbalance_prob': 2500, 'unbalance_kill_line': 1500})
    import gfmod._apply as A
    handler = A.HANDLERS['monster']

    def failing(decl):
        handler(decl)
        raise RuntimeError('boom')
    A.HANDLERS['monster'] = failing
    try:
        with pytest.raises(RuntimeError):
            apply(game)
    finally:
        A.HANDLERS['monster'] = handler
    assert kind_tables(game) == before


# ---- 档位与按档位自动登记的规则 ----

@pytest.mark.parametrize('kw, tier, attr_class', [({}, 'normal', 3), ({'tier': 'normal'}, 'normal', 3), ({'tier': 'elite'}, 'elite', 1),
                                                 ({'tier': 'boss'}, 'boss', 1), ({'elite': True}, 'elite', 1), ({'elite': False}, 'normal', 3)])
def test_tier_sets_fight_type_and_auto_rules(skills, kw, tier, attr_class):
    game = skills
    skeleton(game, **kw)
    variant(game, **kw)
    apply(game)
    bits = {'normal': D().WARRIOR_NORMAL, 'elite': D().WARRIOR_ELITE, 'boss': D().WARRIOR_BOSS}[tier]
    for sid, iClassify in ((40101, 6), (40011, 3)):                     # 骨架 2182 是重型近战（6），base 2101 是小型远程（3）：分类位保留
        cls = game.cl_wardata.CWarData().GetMonsterData(sid)
        assert cls.m_FightType == bits | iClassify, (sid, hex(cls.m_FightType))
        assert game.pc.g_MonsterAttrClassify[sid] == attr_class
        info = game.gfmod._monster.inspect_monster(sid)['kind']
        assert info['tier'] == tier and info['attr_class'] == attr_class and info['flaw'] is None


def test_tier_follows_the_template_when_not_written(skills):
    game = skills
    import cl_platformdata.pc.monsterconfig.c2182 as c
    c.CMonsterData.m_FightType = D().WARRIOR_ELITE | 6                 # 假装骨架是精英：没写 tier 就随它
    skeleton(game)
    apply(game)
    assert game.pc.g_MonsterAttrClassify[40101] == 1 and game.gfmod._monster.inspect_monster(40101)['kind']['tier'] == 'elite'


def test_base_variant_config_fight_type_then_tier(skills):
    game = skills
    variant(game, body={'Config': type('Config', (), {'m_FightType': D().WARRIOR_ELITE | 9})}, tier='boss')
    apply(game)
    assert game.cl_wardata.CWarData().GetMonsterData(40011).m_FightType == D().WARRIOR_BOSS | 9


@pytest.mark.parametrize('kw, msg', [({'tier': 'super'}, 'tier 必须是'), ({'tier': 'elite', 'elite': True}, 'tier 与 elite 只写一个'),
                                     ({'elite': 'yes'}, 'elite 必须是')])
def test_invalid_tier(skills, kw, msg):
    game = skills
    before = kind_tables(game)
    variant(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert kind_tables(game) == before


# ---- 破绽：缺省不登记；声明了两张表同写（调研 2.2 A4 / B1）----

def test_no_flaw_writes_neither_table(skills):
    game = skills
    P = game.pc
    skeleton(game)
    apply(game)
    assert P.g_MonsterFlaw == {}                                         # 连惰性表都没去建
    assert P.GetMonsterFlaw().get(40101) is None
    assert all(40101 not in v for v in P.g_MonsterFlawRange.values())
    assert 40101 not in P.g_WeaknessFlawMonster + P.g_ShareFlawCountMonster + P.g_ImmuneExecuteMonster


def test_flaw_defaults_by_tier(skills):
    game = skills
    P = game.pc
    skeleton(game, tier='boss', flaw={'size': 600, 'unbalance_prob': 1200, 'unbalance_kill_line': 1000, 'share': True})
    apply(game)
    row = P.g_MonsterFlaw[40101]
    C = D()
    assert row == {C.FLAW_COLDTIME: 300, C.FLAW_EFFECTTIME: 450, C.FLAW_HITTIMES: 6, C.FLAW_MAXCOUNT: 1, C.FLAW_LOCKMAXCOUNT: 0, C.FLAW_SIZE: 600,
                   C.FLAW_KILLLINE: 500, C.FLAW_MAXKILLLINE: 3333, C.FLAW_UNBALANCE_PROB: 1200, C.FLAW_UNBALANCE_COLDTIME: 550,
                   C.FLAW_UNBALANCE_EFFECTTIME: 350, C.FLAW_UNBALANCE_IMMOBILIZETIME: 150, C.FLAW_UNBALANCE_KILLLINE: 1000}
    assert 2101 in P.g_MonsterFlaw                                       # 先建出惰性表的原版行再加（否则原版行永远不建）
    assert 40101 in P.g_MonsterFlawRange[99] and 40101 in P.g_WeaknessFlawMonster and 40101 in P.g_ShareFlawCountMonster
    assert 40101 not in P.g_ImmuneExecuteMonster


def test_flaw_every_key(skills):
    game = skills
    P = game.pc
    flaw = {'cold_time': 200, 'effect_time': 500, 'hit_times': 4, 'max_count': 2, 'lock_max_count': True, 'size': 90, 'kill_line': 2000,
            'max_kill_line': 8000, 'unbalance_prob': 4000, 'unbalance_cold_time': 300, 'unbalance_effect_time': 300,
            'unbalance_immobilize_time': 200, 'unbalance_kill_line': 9000, 'range': 30, 'weakness': False, 'share': False, 'execute_immune': True}
    variant(game, tier='normal', flaw=flaw)
    apply(game)
    C = D()
    row = P.g_MonsterFlaw[40011]
    assert row[C.FLAW_LOCKMAXCOUNT] == 1 and row[C.FLAW_MAXCOUNT] == 2 and row[C.FLAW_UNBALANCE_KILLLINE] == 9000 and row[C.FLAW_SIZE] == 90
    assert 40011 in P.g_MonsterFlawRange[30] and 40011 not in P.g_WeaknessFlawMonster and 40011 in P.g_ImmuneExecuteMonster
    info = game.gfmod._monster.inspect_monster(40011)['kind']
    assert info['flaw_range'] == [30] and info['execute_immune'] and not info['weakness']


@pytest.mark.parametrize('kw, msg', [
    ({'flaw': {'size': 80, 'unbalance_prob': 3000}}, '要写 tier'),
    ({'tier': 'normal', 'flaw': {'unbalance_prob': 3000}}, '缺少 size'),
    ({'tier': 'normal', 'flaw': {'size': 80}}, '缺少 unbalance_prob'),
    ({'tier': 'elite', 'flaw': {'size': 80, 'unbalance_prob': 3000}}, '缺少 unbalance_kill_line'),
    ({'tier': 'normal', 'flaw': {'size': 80, 'unbalance_prob': 3000, 'colour': 1}}, '没有键'),
    ({'tier': 'normal', 'flaw': {'size': 80, 'unbalance_prob': 12000}}, '万分比'),
    ({'tier': 'normal', 'flaw': {'size': 80, 'unbalance_prob': 0.3}}, '整数'),
    ({'tier': 'normal', 'flaw': {'size': 80, 'unbalance_prob': 3000, 'range': 99}}, 'range'),
    ({'tier': 'normal', 'flaw': {'size': 80, 'unbalance_prob': 3000, 'hit_times': 0}}, '>= 1'),
    ({'tier': 'normal', 'flaw': {'size': 80, 'unbalance_prob': 3000, 'weakness': 1}}, 'True / False'),
    ({'tier': 'normal', 'flaw': [80]}, '字典'),
])
def test_invalid_flaw_writes_nothing(skills, kw, msg):
    game = skills
    before = kind_tables(game)
    skeleton(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert kind_tables(game) == before


def test_flaw_range_all(skills):
    game = skills
    variant(game, tier='normal', flaw={'size': 80, 'unbalance_prob': 3000, 'range': 'all'})
    apply(game)
    assert 40011 in game.pc.g_MonsterFlawRange[99]


# ---- 成就 / 赛季任务 / 新解锁进度：按种类号判断"杀的是哪种怪"，mod 怪物自然不命中原版名单（调研 0.3）----

class _EventCB(object):
    def __init__(self, iTarget):
        self.m_Trans = {'TargetList': [iTarget]}

    def GetCBTransInfo(self):
        return self.m_Trans


class _Listener(object):
    def __init__(self, oGame):
        self.m_Game = oGame


def achievement_1016_like(oListener, oEventCB, stats):
    # 照 CL cl_achievement/pc/s1016.py 的回调：击杀的目标是指定种类就加成就进度（原版是 3901；这里拿骨架荒漠泰坦的种类 2182 当名单）
    import cl_evcon
    if cl_evcon.CheckTargetPointBaseMonster(oListener, oEventCB, 2182):
        stats.append(1016)


def season_1044_like(oListener, oEventCB, stats):
    # 照 CL cl_season/pc/season3/t1044.py:28 的回调：名单里有荒漠泰坦 2182
    import cl_evcon
    if cl_evcon.CheckTargetPointBaseMonsters(oListener, oEventCB, {2001: 1, 3001: 1, 2131: 1, 2044: 1, 2349: 1, 2182: 1, 2421: 1, 2422: 1, 3421: 1}):
        stats.append(1044)


def test_kills_of_mod_monsters_do_not_advance_vanilla_achievements_or_season_tasks(skills):
    game = skills
    skeleton(game, sid=40101, skel=21821)            # 骨架是名单里的荒漠泰坦
    variant(game, sid=40011, base=21821)             # base 是名单里的荒漠泰坦
    apply(game)
    w = FakeGame()
    W = game.cl_wardata.CWarData()
    vanilla = FakeMonster(w, 1, W.GetMonsterData(21821))
    mod_skel = FakeMonster(w, 2, W.GetMonsterData(40101))
    mod_var = FakeMonster(w, 3, W.GetMonsterData(40011))
    assert (vanilla.m_DataSID, mod_skel.m_DataSID, mod_var.m_DataSID) == (2182, 40101, 40011)
    listener = _Listener(w)
    for oMob, want in ((vanilla, [1016, 1044]), (mod_skel, []), (mod_var, [])):
        stats = []
        cb = _EventCB(oMob.m_ID)
        achievement_1016_like(listener, cb, stats)
        season_1044_like(listener, cb, stats)
        assert stats == want, (oMob.m_ID, stats)
    import cl_evcon
    assert cl_evcon.CheckTargetPointBaseMonster(listener, _EventCB(2), 40101)     # 判断的确实是它自己的号


def test_savefilter_still_drops_mod_kills_keyed_by_own_kind(skills):
    # 存档：按种类号记的 KillMonster / UnlockMonster 键现在会是 mod 自己的号，现有按 SID 的过滤照样在记账前跳过（不写成任何号）
    game = skills
    skeleton(game)
    importlib.import_module('gfmod._hooks').install_game_hooks()
    apply(game)
    w = FakeGame()
    W = game.cl_wardata.CWarData()
    FakeMonster(w, 1, W.GetMonsterData(21821))
    FakeMonster(w, 2, W.GetMonsterData(40101))
    rep = importlib.import_module('cl_warmgr.warreport').CWarReportElement(w, [5])
    rep.OnKill(None, object(), {'VID': 1})
    rep.OnKill(None, object(), {'VID': 2})
    d = rep.m_WarReportData.m_PlayerData[5]
    assert d['KillMonster'] == {2182: 1} and rep.m_UnlockMonster == {2182: 1} and d['Kill'] == 2
    sf = importlib.import_module('gfmod._savefilter')
    assert sf.is_mod_monster(40101) and sf.scrub_monster_keys({40101: 1, 2182: 1}) == {2182: 1}
