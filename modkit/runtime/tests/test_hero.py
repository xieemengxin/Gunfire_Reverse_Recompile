"""mod 英雄的公共行为（登记 / 回滚、号段、开局武器、局内对象、存档 / 战报 / 战绩、启动回报、公开装饰器）。
mod 英雄只有从零的一种（不写 base），专属的数据类缺省值、Career / 模型号、判空保护见 test_hero_scratch.py。"""
import importlib
import sys

import pytest

from test_attack import declare_attack
from test_registry import declare_weapon

SLOTS = {'Career': 9090, 'Throw': 9084}


def slot_skills(game, *sids):
    """英雄展示位要的 @skill（缺省 9090 / 9084）；已经声明过的不重复声明。"""
    from test_skill import declare_skill       # test_skill 也从本文件导入，放到函数里免得循环导入
    have = set(d['sid'] for d in game.gfmod._registry.declarations('skill'))
    for sid in sids or tuple(SLOTS.values()):
        if sid not in have:
            declare_skill(game, sid=sid, key=None, nodes=[('Wait', 'Timer', {'time': 0.2})])


def declare_hero(game, sid=540, mod='alpha', attrs=None, name='Brawler', start_weapon=None, desc=None, extra=None, slots=None,
                 career=None, shape=None, modes=None, keys=None):
    """一个从零的 mod 英雄（展示位的两个 @skill 一并声明）。attrs 是类体（m_* 属性）。"""
    slot_skills(game, *[x for x in (slots or SLOTS).values() if 9001 <= x <= 9999])      # 不在 @skill 号段的（原版技能号）留给测试看报错
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    cls = type('Hero%s' % sid, (object,), body)
    game.gfmod._registry.declare('hero', mod, sid, None, cls,
                                 {'name': name, 'desc': desc, 'start_weapon': start_weapon, 'extra_skills': extra, 'modes': modes, 'keys': keys,
                                  'career': career, 'shape': shape, 'model': None, 'slots': dict(slots or SLOTS), 'attrs': None,
                                  'defend': 'shield', 'career_skills': None})
    return cls


def declare_fund_weapon(game, sid=1950):
    return declare_weapon(game, sid=sid, base=1202, attrs={'m_ItemAttr': {'Att': 20000}})


def apply(game):
    return game.gfmod._registry.apply()


def install(game):
    importlib.import_module('gfmod._hooks').install_game_hooks()


def hero_snapshot(game):
    p = game.hero_pc
    return {n: getattr(p, n) for n in ('g_Hero', 'g_PutHero', 'g_InternalPutHero', 'g_FormalPutHero', 'g_Hero2HeroCareer',
                                       'g_HeroCareer2Hero', 'g_Hero2HeroThrow', 'g_Hero2SpecialCareer')}


def new_hero_obj(game, sid=540):
    oHero = game.cl_hero.CBaseHero()
    oHero.InitHero(5, 10, sid)
    return oHero


def vanilla_hero(game, sid=220):
    oHero = game.cl_hero.CBaseHero()
    oHero.InitHero(5, 10, sid)
    return oHero


# ---- 登记 ----

def test_not_in_dlc_map(game):
    declare_hero(game)
    apply(game)
    # DLC 映射在 cl_dlcdata 里按英雄 SID 登记，mod 英雄不登记：herocon.CheckDlc 对不在映射里的英雄直接放行
    assert 'cl_dlcdata' not in sys.modules or 540 not in sys.modules['cl_dlcdata'].GetHero2Dlc()


def test_idempotent_and_repeatable(game):
    declare_hero(game, sid=541, mod='beta')
    declare_hero(game)
    apply(game)
    snap = hero_snapshot(game)
    apply(game)
    apply(game)
    p = game.hero_pc
    assert list(game.cl_putdata.GetAllPutHero()).count(540) == 1
    assert list(p.g_InternalPutHero).count(540) == 1 and p.g_HeroCareer2Hero[540] == [540] and p.g_HeroCareer2Hero[541] == [541]
    assert {k: v for k, v in hero_snapshot(game).items()} == snap


def test_restore_after_tables_rebuilt(game):
    declare_hero(game)
    apply(game)
    orig = game.hero_pc
    # 游戏重建了这些表（回到原版内容）：再 apply 一次应恢复
    ro = game.cl_only.ReadOnly
    orig.g_Hero = ro({205: 1, 220: 1})
    orig.g_PutHero = ro({205: 1, 220: 1})
    orig.g_InternalPutHero = ro([205, 220])
    orig.g_FormalPutHero = ro({205: 1, 220: 1})
    orig.g_HeroCareer2Hero = ro({102: [205], 118: [220]})
    sys.modules.pop('cl_hero.pc.h540')
    game.cl_hero.g_HeroMoudleObj.clear()
    apply(game)
    assert 540 in orig.g_Hero and game.cl_putdata.GetPutState(1, 540) == 1 and orig.g_HeroCareer2Hero[540] == [540]
    assert game.cl_hero.GetHeroData(540).m_SID == 540


def test_data_cache_dropped_on_reapply(game):
    declare_hero(game)
    apply(game)
    first = game.cl_hero.GetHeroData(540)
    apply(game)
    assert game.cl_hero.GetHeroData(540) is not first or type(first) is type(game.cl_hero.GetHeroData(540))


def test_failure_leaves_nothing(game):
    declare_hero(game)
    declare_hero(game, sid=541, mod='beta', slots={'Career': 9090, 'Throw': 1410})      # Throw 位不是 @skill
    before = hero_snapshot(game)
    with pytest.raises(ValueError, match='slots'):
        apply(game)
    assert hero_snapshot(game) == before
    assert game.cl_hero.GetHeroData(540) is None


def test_transaction_rolls_back_after_partial_apply(game, monkeypatch):
    declare_hero(game)
    before = hero_snapshot(game)
    put_before = (game.cl_putdata.g_PutInfo, game.cl_putdata.g_InterTestInfo)

    def boom():
        raise RuntimeError('boom')
    monkeypatch.setattr(game.gfmod._apply, '_init_putdata', boom)
    with pytest.raises(RuntimeError):
        apply(game)
    assert hero_snapshot(game) == before
    assert (game.cl_putdata.g_PutInfo, game.cl_putdata.g_InterTestInfo) == put_before


# ---- 区间与占用 ----

@pytest.mark.parametrize('sid', [499, 1000, 205, 220, 0, -1])
def test_sid_out_of_range_or_used(game, sid):
    declare_hero(game, sid=sid, career=600, shape=10600)
    with pytest.raises(ValueError, match='sid'):
        apply(game)


@pytest.mark.parametrize('sid', [500, 999])
def test_range_edges(game, sid):
    declare_hero(game, sid=sid)
    assert sid in apply(game)
    assert game.hero_pc.g_Hero[sid] == 1


def test_non_int_sid(game):
    declare_hero(game, sid='540', career=600, shape=10600)
    with pytest.raises(ValueError, match='sid'):
        apply(game)


def test_duplicate_declaration(game):
    declare_hero(game, mod='alpha')
    with pytest.raises(ValueError, match='duplicate hero sid 540'):
        declare_hero(game, mod='beta')


@pytest.mark.parametrize('attr', ['m_SID', 'm_Shape', 'm_Career'])
def test_forbidden_attrs(game, attr):
    declare_hero(game, attrs={attr: 7})
    with pytest.raises(ValueError, match=attr):
        apply(game)


# ---- 克隆形态（base=）已删除：装饰器与登记都报错，指向从零的写法 ----

def test_base_form_is_rejected_by_the_decorator(game):
    cls = type('X', (), {'__module__': 'gfmods.alpha.x'})
    with pytest.raises(ValueError) as e:
        game.gfmod.hero(sid=501, base=220, name='N')(cls)
    assert 'base=' in str(e.value) and 'from scratch' in str(e.value) and 'hero_from_scratch.md' in str(e.value)
    assert game.gfmod._registry.declarations('hero') == []


def test_base_form_is_rejected_when_applied(game):
    # 绕过装饰器直接登记的 base 声明（例如旧版本 SDK 产物里的作者代码）：建英雄时同样报错
    slot_skills(game)
    cls = type('X', (), {'__module__': 'gfmods.alpha.x'})
    game.gfmod._registry.declare('hero', 'alpha', 501, 220, cls, {'name': 'N', 'slots': dict(SLOTS)})
    with pytest.raises(ValueError, match='from scratch'):
        apply(game)
    assert game.cl_hero.GetHeroData(501) is None


@pytest.mark.parametrize('kw', ['skills', 'replace'])
def test_clone_only_parameters_are_gone(game, kw):
    cls = type('X', (), {'__module__': 'gfmods.alpha.x'})
    with pytest.raises(TypeError, match=kw):
        game.gfmod.hero(sid=540, name='N', slots=dict(SLOTS), **{kw: {}})(cls)


def test_clone_only_helpers_are_gone(game):
    h = importlib.import_module('gfmod._hero')
    for name in ('base_of', 'is_scratch', 'skill_map_of', 'install_skill_alias', 'SKILL_ARG_ENTRIES', 'shell_blocked', '_new_perform',
                 '_init_weapon_sid', '_prop_value', '_fix_report', '_use_perform'):
        assert not hasattr(h, name), name


# ---- 开局武器 ----

def test_start_weapon_game_fundamental(game):
    declare_hero(game, start_weapon=1202)
    apply(game)
    assert game.cl_hero.GetHeroData(540).m_InitWeapon == 1202


def test_start_weapon_mod_fundamental_weapon(game):
    declare_fund_weapon(game, 1950)
    declare_hero(game, start_weapon=1950)
    apply(game)
    assert game.cl_hero.GetHeroData(540).m_InitWeapon == 1950
    assert game.cl_hero.GetHeroData(220).m_InitWeapon == 1202
    # 基础武器类型：登记进 g_WeaponSIDByType[基础武器]
    assert game.pc.g_WeaponTypeBySID[1950] == 4 and 1950 in game.pc.g_WeaponSIDByType[4]
    assert game.cl_item.GetItemCls(1950).m_bCanSell == 0


def test_start_weapon_must_be_fundamental(game):
    declare_hero(game, start_weapon=1002)
    with pytest.raises(ValueError, match='fundamental'):
        apply(game)


def test_start_weapon_must_exist(game):
    declare_hero(game, start_weapon=1999)
    with pytest.raises(ValueError, match='not found'):
        apply(game)


def test_start_weapon_must_be_int(game):
    declare_hero(game, start_weapon='1202')
    with pytest.raises(ValueError, match='start_weapon'):
        apply(game)


def test_start_weapon_mod_non_fundamental_rejected(game):
    declare_weapon(game, sid=1951, base=1002)
    declare_hero(game, start_weapon=1951)
    with pytest.raises(ValueError, match='fundamental'):
        apply(game)


# ---- 局内 ----

def test_init_hero_vanilla_unchanged(game):
    declare_hero(game)
    apply(game)
    install(game)
    oHero = vanilla_hero(game)
    assert oHero.m_SID == 220 and not hasattr(oHero, 'm_ModHero') and oHero.m_Given == 1202


def test_mod_hero_marker_set_before_perform_init(game):
    # InitHero 里建技能时就要认得出 mod 英雄，所以标记在调原函数之前设置
    declare_hero(game)
    apply(game)
    install(game)
    assert new_hero_obj(game).m_ModHeroSeen == 540


def test_client_sid_is_own_sid(game):
    # 局内对象的 m_SID 就是自己的号，发给客户端的属性包里的 SID 自然也是（不经任何换号）
    declare_hero(game)
    apply(game)
    install(game)
    netattr = importlib.import_module('cl_netattr')
    oMod = new_hero_obj(game)
    assert oMod.m_SID == 540 and netattr.GetPropValue(oMod, 'SID', 1) == 540
    assert netattr.GetPropValue(vanilla_hero(game), 'SID', 1) == 220
    assert netattr.GetPropValue(oMod, 'Shape', 1) == 10540


# ---- 存档与战报 ----

def war_manager(game, oHero):
    wm = importlib.import_module('cl_warmgr.mobject').CWarManager()
    wm.m_Heroes = {7: oHero}
    return wm


def test_reports_carry_own_sid(game):
    declare_hero(game)
    apply(game)
    install(game)
    wm = war_manager(game, new_hero_obj(game))
    r = wm.CreateWarEndReport(7, 1, False)
    assert r['Hero'] == 540 and r['WeaponAna'][1002]['HeroSID'] == 540
    assert wm.CreatePhaseEndReport(7, 1)['Hero'] == 540
    assert wm.CreateLevelEndReport(7, 1)['Hero'] == 540
    oVan = vanilla_hero(game)
    assert war_manager(game, oVan).CreateWarEndReport(7, 1, False)['Hero'] == 220
    wm.m_Heroes = {7: new_hero_obj(game), 8: oVan}
    dTeam = wm.CreateLevelEndReport(8, 1)['Team']
    assert dTeam[107]['Hero'] == 540 and dTeam[108]['Hero'] == 220


def test_no_record_for_mod_hero(game):
    declare_hero(game)
    apply(game)
    install(game)
    wm = war_manager(game, new_hero_obj(game))
    assert wm.HandleRecordReport(7, {'x': 1}) is None and wm.g_Records == []
    wm2 = war_manager(game, vanilla_hero(game))
    assert wm2.HandleRecordReport(7, {'x': 1}) == 'saved' and wm2.g_Records == [(7, {'x': 1})]


def test_hero_container_adds_and_does_not_save(game):
    declare_hero(game)
    declare_hero(game, sid=541, mod='beta')
    apply(game)
    install(game)
    con = importlib.import_module('container.herocon').CHeroContainer()
    con.AddDefaultHero()
    assert (540, {'HG': 0}, 'gfmod') in con.m_Added and (541, {'HG': 0}, 'gfmod') in con.m_Added     # 没有 @grade：0 级（= 满级）
    assert 205 in con.m_Item
    saved = con.Save()
    assert sorted(saved['Item']) == [205] and saved['Hero'] == 205                 # 卸载 mod 后读档：没有 mod 英雄的项
    con.AddDefaultHero()
    assert len([a for a in con.m_Added if a[0] == 540]) == 1                         # 不重复添加


def test_hero_stats_are_throwaway(game):
    declare_hero(game)
    apply(game)
    install(game)
    info = importlib.import_module('container.warresultcon').CPlayerInfo()
    d = info.GetHeroData(540)
    d['PT'] = 99
    assert 540 not in info.m_HeroData and info.GetHeroData(540)['PT'] == 0
    info.GetHeroData(220)['PT'] = 5
    assert info.m_HeroData == {220: {'PT': 5, 'WP': {}}}


def test_illustration_drops_mod_hero_entries(game):
    declare_hero(game)
    apply(game)
    install(game)
    illus = importlib.import_module('container.illustration').CWeaponIllustration()
    illus.UpdateWarData({'WeaponAna': {1002: {'HeroSID': 540, 'UT': 9}, 1003: {'HeroSID': 220, 'UT': 1}}})
    assert illus.m_HeroItem == {220: {1003: {'HeroSID': 220, 'UT': 1}}}


def test_recent_war_never_records_mod_hero(game):
    declare_hero(game)
    apply(game)
    install(game)
    W = importlib.import_module('container.warresultcon')
    recent = W.CRecentWarContainer()
    recent.LevelReport({'FightIndex': 1, 'Hero': 540, 'Weapon': []})
    recent.WarReport({'FightIndex': 1, 'Hero': 540, 'Report': {'CurLv': 1101178}})
    assert recent.m_Wars == {}                                   # 自己是 mod 英雄：整条不写（HE 是必填，不能换成原版号）
    recent.LevelReport({'FightIndex': 2, 'Hero': 205, 'Weapon': [],
                        'Team': {1: {'Hero': 540, 'pid': 5}, 2: {'Hero': 205, 'pid': 6}}})
    recent.WarReport({'FightIndex': 2, 'Hero': 205, 'Report': {'CurLv': 1101178}})
    rec = recent.m_Wars[2].m_Data
    assert rec['HE'] == 205 and rec['TM'] == {2: {'HE': 205, 'WP': []}}       # mod 英雄队友那一项去掉


def test_hero_helpers(game):
    declare_hero(game)
    apply(game)
    h = importlib.import_module('gfmod._hero')
    assert [h.is_mod_hero(x) for x in (540, 220, True, '540', None)] == [True, False, False, False, False]
    assert h.decl_of(540)['sid'] == 540 and h.decl_of(220) is None
    assert not hasattr(h, 'hero_for_record') and not hasattr(h, 'RECORD_HERO')


# ---- 启动回报与公开接口 ----

def test_inspect_hero(game):
    declare_hero(game)
    apply(game)
    info = importlib.import_module('gfmod._hero').inspect_hero(540)
    assert info['found'] and info['career'] == 540 and info['shape'] == 10540 and 'base' not in info
    assert info['hero_perform'] == {'Career': 9090} and info['loaded'] and info['put'] and info['listed']
    assert info['dlc'] is False and info['career_heroes'] == [540]
    assert importlib.import_module('gfmod._hero').inspect_hero(999)['found'] is False


def test_state_lists_heroes(game):
    declare_hero(game)
    assert game.gfmod._registry.state()['heroes'] == [540]


def test_public_decorator(game):
    cls = type('X', (), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.hero(sid=503, name='N', slots=dict(SLOTS), start_weapon=1202, model='assets/h')(cls)
    d = game.gfmod._registry.declarations('hero')[0]
    assert d['sid'] == 503 and d['base'] is None and d['meta']['start_weapon'] == 1202 and d['meta']['slots'] == SLOTS
    assert 'skills' not in d['meta'] and 'replace' not in d['meta']


def test_node_helper(game):
    declare_attack(game, sid=9055, base=1331, nodes={4: {'Hit': classmethod(lambda cls, skill: game.gfmod.node(cls, 6).Hit(skill))}})
    apply(game)
    oMod = game.cl_perform.g_PerformModule[9055]
    assert oMod.CCartoon4.Hit(5) == 'dmg-5'
    assert game.gfmod.node(oMod.CCartoon4, 6) is oMod.CCartoon6
    with pytest.raises(ValueError, match='not found'):
        game.gfmod.node(oMod.CCartoon4, 77)


def test_attack_with_hero_skill_base(game):
    # 英雄技能（careerpf / throw 目录）与武器技能走同一套 perform 登记：@attack 可直接以它们为 base
    declare_attack(game, sid=9056, base=1332, attrs={'m_BaseAttrData': {'Radius': 8}, 'm_BaseArgData': {'L3Mul': 4}}, name='Smash')
    declare_attack(game, sid=9057, base=1434, attrs={'m_BaseAttrData': {'Att': 70000}})
    apply(game)
    a, b = game.cl_perform.GetPerformModule(9056), game.cl_perform.GetPerformModule(9057)
    assert a.m_BaseAttrData == {'ColdTime': 4, 'Att': 30000, 'Radius': 8} and a.m_BaseArgData == {'L3Mul': 4}
    assert b.m_BaseAttrData == {'ColdTime': 8, 'Att': 70000}
    assert game.cl_perform.GetPerformModule(1332).m_BaseAttrData['Radius'] == 5
    assert game.cl_perform.load.g_PerformPath[9056] == 'gfmods_gen.attack'
    info = importlib.import_module('gfmod._apply').inspect_attack(9056)
    assert info['found'] and info['kind'] == 'careerpf'


def test_start_weapon_whose_skill_is_a_mod_attack(game):
    # 实机启动时出过的错：开局武器引用了同一 mod 里派生的技能。校验英雄时技能还没登记，
    # 不能为了查类型把武器类提前建出来。
    reg = game.gfmod._registry
    declare_attack(game, sid=9063, base=9404)
    cls = type('Cannon', (), {'__module__': 'gfmods.alpha.x'})
    reg.declare('weapon', 'alpha', 1950, 1202, cls, {'name': 'c', 'skills': {0: {'skill': 9063, 'trigger': None}}})
    declare_hero(game, start_weapon=1950)
    apply(game)
    assert game.cl_hero.GetHeroData(540).m_InitWeapon == 1950
    assert game.cl_item.GetItemCls(1950).m_ComponentAttr['Perform']['AttPerform'][0][0] == 9063
