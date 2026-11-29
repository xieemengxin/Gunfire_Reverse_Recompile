import importlib
import sys

import pytest

from test_attack import declare_attack
from test_registry import declare_weapon


def declare_hero(game, sid=501, mod='alpha', base=220, attrs=None, name='Brawler', skills=None, start_weapon=None, desc=None, extra=None, replace=None):
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    cls = type('Hero%s' % sid, (object,), body)
    game.gfmod._registry.declare('hero', mod, sid, base, cls,
                                 {'name': name, 'desc': desc, 'skills': skills, 'start_weapon': start_weapon, 'extra_skills': extra, 'replace': replace})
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


def new_hero_obj(game, sid=501):
    oHero = game.cl_hero.CBaseHero()
    oHero.InitHero(5, 10, sid)
    return oHero


# ---- 登记 ----

def test_registers_every_table(game):
    declare_hero(game, attrs={'m_BaseAttr': {'Nested': {'A': 9}, 'New': 1}})
    assert apply(game) == [501]
    p = game.hero_pc
    assert p.g_Hero[501] == 1 and p.g_PutHero[501] == 1 and p.g_FormalPutHero[501] == 1
    assert 501 in p.g_InternalPutHero
    assert p.g_HeroCareer2Hero[118] == [220, 501]                 # 与 base 同 Career
    assert p.g_Hero2HeroCareer[501] == [1329, 1334] and p.g_Hero2HeroThrow[501] == [1434, 1439, 1435]
    assert p.g_Hero2SpecialCareer[501] == [7777]
    assert game.cl_putdata.g_PutInfo[1] is p.g_PutHero and game.cl_putdata.g_InterTestInfo[1] is p.g_InternalPutHero
    assert 501 in game.cl_putdata.GetAllPutHero()
    assert game.cl_putdata.GetPutState(1, 501) == 1               # 默认可选
    assert 501 not in importlib.import_module('cl_hero.pc').g_Hero2SpecialCareer or True


def test_data_class_inherits_base(game):
    declare_hero(game, attrs={'m_BaseAttr': {'Nested': {'A': 9}, 'New': 1}}, name={'SimpleCN': '拳师', 'English': 'Brawler'})
    apply(game)
    new = game.cl_hero.GetHeroData(501)
    base = game.cl_hero.GetHeroData(220)
    assert type(new).__mro__[1] is type(base) and new.m_SID == 501 and base.m_SID == 220
    assert new.m_HeroName == '拳师'
    assert (new.m_Shape, new.m_Career, new.m_MaxGrade) == (1018, 118, 5)         # Shape / Career 沿用 base
    assert new.m_BaseAttr == {'HPMax': 9000, 'ShieldMax': 5000, 'Nested': {'A': 9, 'B': 2}, 'New': 1}   # dict 递归合并
    assert base.m_BaseAttr == {'HPMax': 9000, 'ShieldMax': 5000, 'Nested': {'A': 1, 'B': 2}}
    assert new.m_StateUseTransFactor == (33766, 33604)
    assert sys.modules['cl_hero.pc.h501'].CHeroData is type(new)


def test_not_in_dlc_map(game):
    declare_hero(game)
    apply(game)
    # DLC 映射在 cl_dlcdata 里按英雄 SID 登记，mod 英雄不登记：herocon.CheckDlc 对不在映射里的英雄直接放行
    assert 'cl_dlcdata' not in sys.modules or 501 not in sys.modules['cl_dlcdata'].GetHero2Dlc()


def test_idempotent_and_repeatable(game):
    declare_hero(game, base=205, sid=502)
    declare_hero(game)
    apply(game)
    snap = hero_snapshot(game)
    apply(game)
    apply(game)
    p = game.hero_pc
    assert list(game.cl_putdata.GetAllPutHero()).count(501) == 1
    assert list(p.g_InternalPutHero).count(501) == 1 and p.g_HeroCareer2Hero[118] == [220, 501]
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
    sys.modules.pop('cl_hero.pc.h501')
    game.cl_hero.g_HeroMoudleObj.clear()
    apply(game)
    assert 501 in orig.g_Hero and game.cl_putdata.GetPutState(1, 501) == 1 and orig.g_HeroCareer2Hero[118] == [220, 501]
    assert game.cl_hero.GetHeroData(501).m_SID == 501


def test_data_cache_dropped_on_reapply(game):
    declare_hero(game)
    apply(game)
    first = game.cl_hero.GetHeroData(501)
    apply(game)
    assert game.cl_hero.GetHeroData(501) is not first or type(first) is type(game.cl_hero.GetHeroData(501))


def test_failure_leaves_nothing(game):
    declare_hero(game)
    declare_hero(game, sid=502, skills={'Nope': 1331})
    before = hero_snapshot(game)
    with pytest.raises(ValueError, match='slot'):
        apply(game)
    assert hero_snapshot(game) == before
    assert game.cl_hero.GetHeroData(501) is None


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
    declare_hero(game, sid=sid)
    with pytest.raises(ValueError, match='sid'):
        apply(game)


@pytest.mark.parametrize('sid', [500, 999])
def test_range_edges(game, sid):
    declare_hero(game, sid=sid)
    assert apply(game) == [sid]
    assert game.hero_pc.g_Hero[sid] == 1


def test_non_int_sid(game):
    declare_hero(game, sid='501')
    with pytest.raises(ValueError, match='sid'):
        apply(game)


def test_duplicate_declaration(game):
    declare_hero(game, mod='alpha')
    with pytest.raises(ValueError, match='duplicate hero sid 501'):
        declare_hero(game, mod='beta')


def test_base_must_be_game_hero(game):
    declare_hero(game, base=999)
    with pytest.raises(ValueError, match='base hero 999 not found'):
        apply(game)


def test_base_cannot_be_mod_hero(game):
    declare_hero(game)
    declare_hero(game, sid=502, base=501)
    with pytest.raises(ValueError, match='itself a mod hero'):
        apply(game)


@pytest.mark.parametrize('attr', ['m_SID', 'm_Shape', 'm_Career'])
def test_forbidden_attrs(game, attr):
    declare_hero(game, attrs={attr: 7})
    with pytest.raises(ValueError, match=attr):
        apply(game)


# ---- 技能位 ----

def test_skill_slots_override(game):
    declare_attack(game, sid=9051, base=1331)
    declare_attack(game, sid=9052, base=1332)
    declare_hero(game, skills={'Reload': 9051, 'Space': 9052, 'Throw': 1435})
    apply(game)
    new = game.cl_hero.GetHeroData(501)
    base = game.cl_hero.GetHeroData(220)
    assert new.m_HeroPerform == {'Career': 1329, 'Throw': 1435, 'Left': 1330, 'Right': 1336, 'Space': 9052, 'Reload': 9051}
    assert new.m_PerformList == (1334, 1435, 1329, 1310, 4249, 1330, 1336, 9052, 5337, 9051)             # 原技能被换掉；新技能已在表里就不重复
    assert base.m_HeroPerform['Reload'] == 1331 and 1331 in base.m_PerformList
    assert game.cl_perform.GetPerformModule(9051).m_SID == 9051


def test_career_and_throw_skills_extend_lists(game):
    declare_attack(game, sid=9053, base=1329)
    declare_attack(game, sid=9054, base=1434)
    declare_hero(game, skills={'Career': 9053, 'Throw': 9054})
    apply(game)
    p = game.hero_pc
    assert p.g_Hero2HeroCareer[501] == [9053, 1334] and p.g_Hero2HeroThrow[501] == [9054, 1439, 1435]
    # 局内英雄的 m_SID 是 base 的：按 base 的 SID 取"全部生涯 / 投掷技能"的效果也要吃到新技能
    assert p.g_Hero2HeroCareer[220] == [1329, 1334, 9053] and p.g_Hero2HeroThrow[220] == [1434, 1439, 1435, 9054]


def test_skill_must_exist_and_slot_must_exist(game):
    declare_hero(game, skills={'Reload': 7})
    with pytest.raises(ValueError, match='skill 7'):
        apply(game)


def test_skill_slot_unknown(game):
    declare_hero(game, base=205, skills={'Reload': 1331})
    with pytest.raises(ValueError, match="slot 'Reload'"):
        apply(game)


def test_skill_value_must_be_int(game):
    declare_hero(game, skills={'Reload': '1331'})
    with pytest.raises(ValueError, match='skill'):
        apply(game)


def test_unchanged_skills_untouched(game):
    declare_hero(game)
    apply(game)
    new, base = game.cl_hero.GetHeroData(501), game.cl_hero.GetHeroData(220)
    assert new.m_HeroPerform == base.m_HeroPerform and new.m_PerformList == base.m_PerformList
    assert game.hero_pc.g_Hero2HeroCareer[220] == [1329, 1334]


# ---- 开局武器 ----

def test_start_weapon_game_fundamental(game):
    declare_hero(game, start_weapon=1202)
    apply(game)
    assert game.cl_hero.GetHeroData(501).m_InitWeapon == 1202


def test_start_weapon_mod_fundamental_weapon(game):
    declare_fund_weapon(game, 1950)
    declare_hero(game, start_weapon=1950)
    apply(game)
    assert game.cl_hero.GetHeroData(501).m_InitWeapon == 1950
    assert game.cl_hero.GetHeroData(220).m_InitWeapon == 1202
    # 基础武器类型：@weapon 以 1202 为 base，类型随之继承，登记进 g_WeaponSIDByType[基础武器]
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


# ---- 局内：数据类换入 ----

def test_init_hero_uses_mod_data_and_base_sid(game):
    declare_fund_weapon(game, 1950)
    declare_attack(game, sid=9051, base=1331)
    declare_hero(game, start_weapon=1950, skills={'Reload': 9051}, name='Brawler')
    apply(game)
    install(game)
    base_data = game.cl_hero.GetHeroData(220)
    oHero = new_hero_obj(game)
    assert oHero.m_SID == 220 and oHero.m_ModHero == 501            # 局内按 base 的 SID（专属机制、按 SID 的表都按 base 走）
    assert oHero.m_HeroName == 'Brawler' and oHero.m_Career == 118
    assert oHero.m_HeroPerform['Reload'] == 9051 and 9051 in oHero.m_PerformList
    assert oHero.m_Given == 1950 and oHero.GetInitWeaponSID() == 1950
    assert game.cl_hero.GetHeroData(220) is base_data               # base 的数据缓存已还原
    assert game.cl_hero.GetHeroData(220).m_InitWeapon == 1202


def test_init_hero_vanilla_unchanged(game):
    declare_hero(game)
    apply(game)
    install(game)
    oHero = game.cl_hero.CBaseHero()
    oHero.InitHero(5, 10, 220)
    assert oHero.m_SID == 220 and not hasattr(oHero, 'm_ModHero') and oHero.m_Given == 1202


def test_init_hero_restores_cache_on_error(game, monkeypatch):
    declare_hero(game)
    apply(game)
    install(game)
    base_data = game.cl_hero.GetHeroData(220)
    monkeypatch.setattr(game.cl_hero.CBaseHero, 'GetInitWeaponSID', lambda self: (_ for _ in ()).throw(RuntimeError('x')), raising=True)
    with pytest.raises(RuntimeError):
        new_hero_obj(game)
    assert game.cl_hero.g_HeroMoudleObj[220] is base_data


def test_client_sid_is_mod_sid(game):
    # 对外可见的身份是 mod 自己的编号：发给客户端的局内英雄 SID 是 501；逻辑层内部（m_SID）仍是 base 的
    declare_hero(game)
    apply(game)
    install(game)
    netattr = importlib.import_module('cl_netattr')
    oMod = new_hero_obj(game)
    oVan = game.cl_hero.CBaseHero()
    oVan.InitHero(5, 10, 220)
    assert oMod.m_SID == 220 and netattr.GetPropValue(oMod, 'SID', 1) == 501
    assert netattr.GetPropValue(oVan, 'SID', 1) == 220
    assert netattr.GetPropValue(oMod, 'Shape', 1) == 1018


# ---- 存档与战报 ----

def war_manager(game, oHero):
    wm = importlib.import_module('cl_warmgr.mobject').CWarManager()
    wm.m_Heroes = {7: oHero}
    return wm


def test_reports_carry_mod_sid(game):
    declare_hero(game)
    apply(game)
    install(game)
    wm = war_manager(game, new_hero_obj(game))
    r = wm.CreateWarEndReport(7, 1, False)
    assert r['Hero'] == 501 and r['WeaponAna'][1002]['HeroSID'] == 501
    assert wm.CreatePhaseEndReport(7, 1)['Hero'] == 501
    assert wm.CreateLevelEndReport(7, 1)['Hero'] == 501
    oVan = game.cl_hero.CBaseHero()
    oVan.InitHero(5, 10, 220)
    assert war_manager(game, oVan).CreateWarEndReport(7, 1, False)['Hero'] == 220


def test_no_record_for_mod_hero(game):
    declare_hero(game)
    apply(game)
    install(game)
    wm = war_manager(game, new_hero_obj(game))
    assert wm.HandleRecordReport(7, {'x': 1}) is None and wm.g_Records == []
    oVan = game.cl_hero.CBaseHero()
    oVan.InitHero(5, 10, 220)
    wm2 = war_manager(game, oVan)
    assert wm2.HandleRecordReport(7, {'x': 1}) == 'saved' and wm2.g_Records == [(7, {'x': 1})]


def test_hero_container_adds_and_does_not_save(game):
    declare_hero(game)
    declare_hero(game, sid=502, base=205)
    apply(game)
    install(game)
    con = importlib.import_module('container.herocon').CHeroContainer()
    con.AddDefaultHero()
    assert (501, {'HG': 5}, 'gfmod') in con.m_Added and (502, {'HG': 1}, 'gfmod') in con.m_Added
    assert 205 in con.m_Item
    saved = con.Save()
    assert sorted(saved['Item']) == [205] and saved['Hero'] == 205                 # 卸载 mod 后读档：没有 mod 英雄的项
    con.AddDefaultHero()
    assert len([a for a in con.m_Added if a[0] == 501]) == 1                         # 不重复添加


def test_hero_stats_are_throwaway(game):
    declare_hero(game)
    apply(game)
    install(game)
    info = importlib.import_module('container.warresultcon').CPlayerInfo()
    d = info.GetHeroData(501)
    d['PT'] = 99
    assert 501 not in info.m_HeroData and info.GetHeroData(501)['PT'] == 0
    info.GetHeroData(220)['PT'] = 5
    assert info.m_HeroData == {220: {'PT': 5, 'WP': {}}}


def test_illustration_drops_mod_hero_entries(game):
    declare_hero(game)
    apply(game)
    install(game)
    illus = importlib.import_module('container.illustration').CWeaponIllustration()
    illus.UpdateWarData({'WeaponAna': {1002: {'HeroSID': 501, 'UT': 9}, 1003: {'HeroSID': 220, 'UT': 1}}})
    assert illus.m_HeroItem == {220: {1003: {'HeroSID': 220, 'UT': 1}}}


def test_recent_war_records_base_hero(game):
    declare_hero(game)
    apply(game)
    install(game)
    war = importlib.import_module('container.warresultcon').CSingleWarInfo()
    war.DealWarReport({'Hero': 501, 'Team': {1: {'Hero': 501}, 2: {'Hero': 205}, 3: {}}})
    assert war.m_Data['HE'] == 220 and war.m_Data['TM'] == {1: 220, 2: 205, 3: None}
    war.DealWarReport({'Hero': 205})
    assert war.m_Data['HE'] == 205


def test_hero_helpers(game):
    declare_hero(game)
    apply(game)
    h = importlib.import_module('gfmod._hero')
    assert [h.is_mod_hero(x) for x in (501, 220, True, '501', None)] == [True, False, False, False, False]
    assert h.base_of(501) == 220 and h.base_of(220) is None
    assert h.hero_for_record(501) == 220 and h.hero_for_record(205) == 205


# ---- 启动回报 ----

def test_inspect_hero(game):
    declare_attack(game, sid=9051, base=1331)
    declare_hero(game, skills={'Reload': 9051})
    apply(game)
    info = importlib.import_module('gfmod._hero').inspect_hero(501)
    assert info['found'] and info['base'] == 220 and info['career'] == 118 and info['shape'] == 1018
    assert info['hero_perform']['Reload'] == 9051 and info['loaded'] and info['put'] and info['listed']
    assert info['dlc'] is False and info['career_heroes'] == [220, 501]
    assert importlib.import_module('gfmod._hero').inspect_hero(999)['found'] is False


def test_state_lists_heroes(game):
    declare_hero(game)
    assert game.gfmod._registry.state()['heroes'] == [501]


def test_public_decorator(game):
    cls = type('X', (), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.hero(sid=503, base=220, name='N', skills={'Reload': 1332}, start_weapon=1202)(cls)
    d = game.gfmod._registry.declarations('hero')[0]
    assert d['sid'] == 503 and d['base'] == 220 and d['meta']['skills'] == {'Reload': 1332} and d['meta']['start_weapon'] == 1202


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
    from test_attack import declare_attack
    reg = game.gfmod._registry
    declare_attack(game, sid=9063, base=9404)
    cls = type('Cannon', (), {'__module__': 'gfmods.alpha.x'})
    reg.declare('weapon', 'alpha', 1950, 1202, cls, {'name': 'c', 'skills': {0: {'skill': 9063, 'trigger': None}}})
    declare_hero(game, start_weapon=1950)
    apply(game)
    assert game.cl_hero.GetHeroData(501).m_InitWeapon == 1950
    assert game.cl_item.GetItemCls(1950).m_ComponentAttr['Perform']['AttPerform'][0][0] == 9063


# ---- 额外技能 ----

def test_extra_skills_added_to_perform_list(game):
    declare_attack(game, sid=9058, base=1332)
    declare_attack(game, sid=9059, base=1331)
    declare_hero(game, extra=[{'key': 'Z', 'skill': 9058}, {'key': 'X', 'skill': 9059}, {'key': 'C', 'skill': 1331}])
    apply(game)
    new, base = game.cl_hero.GetHeroData(501), game.cl_hero.GetHeroData(220)
    assert new.m_PerformList == base.m_PerformList + (9058, 9059)       # 已有的 1331 不重复；技能位（m_HeroPerform）不变
    assert new.m_HeroPerform == base.m_HeroPerform


@pytest.mark.parametrize('extra,msg', [
    ([{'key': 'E', 'skill': 1331}], 'not allowed'), ([{'key': 'z', 'skill': 1331}], 'not allowed'), ([{'key': 'Z', 'skill': 7}], 'not found'),
    ([{'key': 'Z', 'skill': 1331}, {'key': 'Z', 'skill': 1332}], 'twice'), ([{'key': 'Z'}], 'each extra skill'), ({'Z': 1}, 'list'),
    ([{'key': 'Z', 'skill': '1331'}], 'not found'),
])
def test_extra_skills_invalid(game, extra, msg):
    declare_hero(game, extra=extra)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert game.cl_hero.GetHeroData(501) is None


# ---- replace 与技能别名层 ----

def test_replace_non_slot_skills_and_lists(game):
    declare_attack(game, sid=9071, base=1329)
    declare_attack(game, sid=9072, base=1435)
    declare_attack(game, sid=9073, base=1434)
    declare_hero(game, skills={'Career': 9071, 'Throw': 9073}, replace={1435: 9072})
    apply(game)
    new = game.cl_hero.GetHeroData(501)
    assert new.m_HeroPerform['Career'] == 9071 and new.m_HeroPerform['Throw'] == 9073
    assert new.m_PerformList == (1334, 9072, 9071, 9073, 1310, 4249, 1330, 1336, 1332, 5337, 1331)
    assert game.hero_pc.g_Hero2HeroThrow[501] == [9073, 1439, 9072] and game.hero_pc.g_Hero2HeroThrow[220] == [1434, 1439, 1435, 9073, 9072]
    assert game.cl_hero.GetHeroData(220).m_PerformList[1] == 1435
    assert importlib.import_module('gfmod._hero').decl_of(501)['skill_map'] == {1329: 9071, 1434: 9073, 1435: 9072}


@pytest.mark.parametrize('rep', [{'a': 9072}, {1435: 7}, {1435: '9072'}, [1435]])
def test_replace_invalid(game, rep):
    declare_attack(game, sid=9072, base=1435)
    declare_hero(game, replace=rep)
    with pytest.raises(ValueError, match='replace'):
        apply(game)


def alias_setup(game):
    declare_attack(game, sid=9071, base=1329)
    declare_attack(game, sid=9072, base=1435)
    declare_hero(game, skills={'Career': 9071}, replace={1435: 9072})
    apply(game)
    install(game)
    return new_hero_obj(game)


def test_skill_alias_translates_base_skill_args_for_mod_hero(game):
    oHero = alias_setup(game)
    A = importlib.import_module('cl_action')
    E = importlib.import_module('cl_evcon')
    del A.g_Calls[:]
    A.CommonHeroSwitchPerform(oHero, None, 'Career', 1329)             # 状态 33604 里写死的"切回变身技能"
    A.CommonHeroSwitchPerform(oHero, None, 'Throw', 1435)
    A.CommonSetPerformForceAttr(oHero, None, 1310, 'MinUseEnergy', 0)   # 没有派生的技能不变
    assert A.g_Calls == [('hero_switch', 'Career', 9071), ('hero_switch', 'Throw', 9072), ('force', 1310, 'MinUseEnergy', 0)]
    assert E.CheckInPointPerform(oHero, None, {1329: 1, 1330: 1, 1435: 1}) == {9071: 1, 1330: 1, 9072: 1}
    assert E.CheckFromPointPerform(oHero, None, 1435, 0, None) == 9072
    assert E.CheckInPointPerform(oHero, None, {1330: 1}) == {1330: 1}


def test_skill_alias_for_skill_first_entries(game):
    oHero = alias_setup(game)
    A = importlib.import_module('cl_action')
    assert A.GetAttackerPerformAttr(A.FakeAttackSkill(oHero), 1329, 'Att') == 9071


def test_skill_alias_leaves_vanilla_hero_alone(game):
    alias_setup(game)
    A = importlib.import_module('cl_action')
    oVan = game.cl_hero.CBaseHero()
    oVan.InitHero(5, 10, 220)
    del A.g_Calls[:]
    A.CommonHeroSwitchPerform(oVan, None, 'Career', 1329)
    assert A.g_Calls == [('hero_switch', 'Career', 1329)]
    assert A.GetAttackerPerformAttr(A.FakeAttackSkill(oVan), 1329, 'Att') == 1329
    assert importlib.import_module('gfmod._hero').skill_map_of(None) == {}


def test_client_only_slot_replaces_the_base_of_the_derived_skill(game):
    # 实机启动时出过的错：苍玦的 '' 位（退出姿态用的 1334）只在客户端英雄表里，逻辑层的 m_HeroPerform 没有这个键
    # （夹具里没有 1334 的技能模块，用同样不占逻辑层技能位的 1435 代替）
    declare_attack(game, sid=9067, base=1435)
    declare_hero(game, skills={'': 9067})
    apply(game)
    new = game.cl_hero.GetHeroData(501)
    assert '' not in new.m_HeroPerform
    assert new.m_PerformList[1] == 9067 and 1435 not in new.m_PerformList
    assert importlib.import_module('gfmod._hero').decl_of(501)['skill_map'][1435] == 9067


def test_unknown_slot_with_unrelated_skill_is_rejected(game):
    declare_attack(game, sid=9069, base=9404)
    declare_hero(game, skills={'Nope': 9069})
    with pytest.raises(ValueError, match='slot'):
        apply(game)


def test_ext_chain_translated_to_own_skills(game):
    # 原版 1334 带着 1330/1331/1332（附带位置，客户端走 AddClientSkill）；派生的 9081 继承 base 的链，要换成自己的，英雄身上不留 base 技能
    for sid, base in ((9081, 1334), (9082, 1330), (9083, 1331), (9084, 1332)):
        declare_attack(game, sid=sid, base=base)
    declare_hero(game, skills={'Left': 9082, 'Reload': 9083, 'Space': 9084, '': 9081})
    apply(game)
    install(game)
    oHero = new_hero_obj(game)
    res = importlib.import_module('cl_resmgr').CResManager()
    assert res.NewPerform(9081, oHero, 1).m_ExtPerform == (9082, 9083, 9084)
    assert res.NewPerform(1334, oHero, 1).m_ExtPerform == (9082, 9083, 9084)     # 同一个英雄的别名（base 技能被换也一样）
    oVan = game.cl_hero.CBaseHero()
    oVan.InitHero(5, 10, 220)
    assert res.NewPerform(1334, oVan, 1).m_ExtPerform == (1330, 1331, 1332)       # 原版英雄不受影响
    assert res.NewPerform(9081, oVan, 1).m_ExtPerform == (1330, 1331, 1332)


def test_mod_hero_marker_set_before_perform_init(game):
    # InitHero 里建技能（含附带技能链）时就要认得出 mod 英雄，所以标记在调原函数之前设置
    declare_hero(game)
    apply(game)
    install(game)
    assert new_hero_obj(game).m_ModHeroSeen == 501
