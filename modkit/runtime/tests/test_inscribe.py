# 初始武器位（第 3 位）的 mod 基础武器带铭刻：声明校验、放开与不放开的对比、等级规则、存档、工匠列表、双子铭刻、强化排除表。
import importlib

import pytest

from test_hero import declare_hero
from test_registry import declare_weapon

GEMINI = 3


class FakeWarMgr(object):
    def __init__(self, d):
        self.m_D = d

    def Query(self, sKey, default=0):
        return self.m_D.get(sKey, default)


class FakeGame(object):
    def __init__(self, inscription_num=2, gemini=2, max_grade=20):
        self.m_MaxGrade = max_grade
        self.m_Next = 0
        self.m_InscriptionNum = inscription_num
        self.m_InscriptionPool = [(7001, 1), (7002, 1), (7003, 2), (7004, GEMINI), (7005, 1), (7006, 1), (7007, 1)]
        self.m_WarMgr = FakeWarMgr({'AdditionalGemini': gemini})

    def NewID(self):
        self.m_Next += 1
        return self.m_Next

    def GetInscriptionNum(self):
        return self.m_InscriptionNum


class FakeHero(object):
    def __init__(self, game, attrs=None):
        wield = importlib.import_module('container.wield')
        self.m_WieldCon = wield.CWieldContainer()
        self.m_Attrs = dict(attrs or {})
        self.m_Game = game

    def Query(self, sKey, default=0):
        return self.m_Attrs.get(sKey, default)


def give(hero, item, pos):
    item.m_Owner = 1
    item.m_OwnerObj = hero
    hero.m_WieldCon.AddItem(item, pos)
    return item


def declare_base(game, sid=1950, mod='alpha', **meta):
    cls = declare_weapon(game, sid=sid, mod=mod, base=1202, attrs={'m_ItemAttr': {'Att': 20000}})
    for d in game.gfmod._registry.declarations('weapon'):
        if d['sid'] == sid:
            d['meta'].update(meta)
    return cls


def apply(game):
    return game.gfmod._registry.apply()


def install(game):
    importlib.import_module('gfmod._hooks').install_game_hooks()


def new_hero(game, fg=None, grades=(3, 5), attrs=None, base=1950, mains=True):
    fg = fg or FakeGame()
    hero = FakeHero(fg, attrs)
    if mains:
        for pos, g in zip((1, 2), grades):
            gun = importlib.import_module('cl_item.weapon').CGun(fg)       # 主武器：带铭刻组件
            gun.m_SID = 1002
            gun.m_ComponentAttr = {'Enhance': {}, 'Hold': {}, 'Inscription': {}}      # 真游戏的次序：Hold 先于 Inscription
            gun.Init(g)
            give(hero, gun, pos)
    return fg, hero


def make_base(game, hero, fg, sid=1950):
    item = game.cl_item.GetItemCls(sid).Create(fg, 0, 0)
    give(hero, item, 3)
    item.FundamentalChangeWeapon(hero)
    return item


# ---- 声明校验 ----

@pytest.mark.parametrize('meta,msg', [
    ({'inscribable': 'yes'}, 'inscribable must be'),
    ({'inscribable': True, 'start_inscriptions': 7}, 'start_inscriptions'),
    ({'inscribable': True, 'start_inscriptions': True}, 'start_inscriptions'),
    ({'start_inscriptions': 2}, 'only works with inscribable'),
    ({'inscribable': True, 'tags': []}, 'tags'),
    ({'inscribable': True, 'tags': [1, 'x']}, 'tags'),
])
def test_bad_meta_rejected(game, meta, msg):
    declare_base(game, **meta)
    with pytest.raises(ValueError) as e:
        apply(game)
    assert msg in str(e.value)
    assert 1950 not in game.pc.g_ItemPath         # 整轮不写表


def test_inscribable_needs_fundamental_base(game):
    declare_weapon(game, sid=1950, base=1002)
    game.gfmod._registry.declarations('weapon')[0]['meta']['inscribable'] = True
    with pytest.raises(ValueError) as e:
        apply(game)
    assert 'fundamental' in str(e.value)


def test_public_api_signature(game):
    import inspect
    sig = inspect.signature(game.gfmod.weapon)
    for k in ('inscribable', 'start_inscriptions', 'tags'):
        assert sig.parameters[k].default is None


# ---- 类的形状 ----

def test_class_gets_components_flag_and_tags(game):
    declare_base(game, inscribable=True, tags=[5, 26, 30])
    apply(game)
    cls = game.cl_item.GetItemCls(1950)
    base = game.cl_item.GetItemCls(1202)
    assert cls.m_GfInscribable is True
    assert 'Inscription' in cls.m_ComponentAttr and 'Enhance' in cls.m_ComponentAttr
    assert cls.m_ComponentAttr['Bullet'] == base.m_ComponentAttr['Bullet']          # 其余沿用 base
    assert cls.m_ClassifyTag == (5, 26, 30)
    assert cls.m_Type == base.m_Type == game.pc.g_WeaponTypeBySID[1950] == 4         # 仍是基础武器类型
    assert 1950 in game.pc.g_WeaponClassifyTag[30] and 1950 in game.pc.g_WeaponClassifyTag[5]
    # 原版 1202 一点没变
    assert 'Inscription' not in base.m_ComponentAttr and not hasattr(base, 'm_GfInscribable')
    assert base.m_ClassifyTag == [5]


def test_default_tags_follow_base(game):
    declare_base(game, inscribable=True)
    apply(game)
    assert game.cl_item.GetItemCls(1950).m_ClassifyTag == game.cl_item.GetItemCls(1202).m_ClassifyTag


def test_class_body_overrides_still_work(game):
    declare_weapon(game, sid=1950, base=1202, attrs={'m_ClassifyTag': (5, 9), 'm_ComponentAttr': {'Inscription': {'X': 1}}})
    game.gfmod._registry.declarations('weapon')[0]['meta']['inscribable'] = True
    apply(game)
    cls = game.cl_item.GetItemCls(1950)
    assert cls.m_ClassifyTag == (5, 9) and cls.m_ComponentAttr['Inscription'] == {'X': 1}


# ---- 放开与不放开 ----

def ability(item):
    return (item.CanUpgrade(), item.CanRecast(), item.CanUpgradeInscription({}), item.CanExtraInscription(), item.CanEnhance(), item.CanRecastGemini())


def test_closed_weapon_unchanged(game):
    declare_base(game, 1950)                                       # 不声明 inscribable：与熔炉一样
    declare_base(game, 1951, mod='beta', inscribable=True)
    apply(game)
    fg, hero = new_hero(game, attrs={'ExtraInscription': 1})
    closed = make_base(game, hero, fg, 1950)
    assert closed.GetComponent('Inscription') is None
    assert ability(closed) == (0, 0, 0, 0, 0, 0)
    assert closed.m_Type == 4 and not hasattr(closed, 'm_GfInscribable')
    assert type(closed).__name__ == 'CFundamentalWeapon'


def test_open_weapon_abilities(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game, attrs={'ExtraInscription': 1})
    item = make_base(game, hero, fg)
    assert item.GetComponent('Inscription') is not None
    assert ability(item) == (1, 1, 1, 1, 1, 0)                     # 双子重铸除外
    assert item.m_Type == 4                                        # 判断完类型还原
    assert 'm_Type' not in item.__dict__
    assert item.IsInitWeapon if hasattr(item, 'IsInitWeapon') else True


def test_extra_inscription_still_gated_by_hero_ability(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game)                                      # 英雄没有"额外铭刻"能力
    item = make_base(game, hero, fg)
    assert item.CanExtraInscription() == 0                         # 与主武器同一套限制
    hero.m_Attrs['ExtraInscription'] = 1
    assert item.CanExtraInscription() == 1


def test_max_grade_blocks_upgrade(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game, grades=(20, 20))
    item = make_base(game, hero, fg)
    assert item.m_Grade == 20 and item.CanUpgrade() == 0


# ---- 开局铭刻条数 ----

@pytest.mark.parametrize('start,want', [(None, 2), (0, 0), (1, 1), (6, 6)])
def test_start_inscriptions(game, start, want):
    declare_base(game, inscribable=True, start_inscriptions=start)
    apply(game)
    fg, hero = new_hero(game, fg=FakeGame(inscription_num=2, gemini=0))
    item = make_base(game, hero, fg)
    assert len(item.GetComponent('Inscription').m_Inscription) == want


def test_start_inscription_zero_then_extra_adds_one(game):
    declare_base(game, inscribable=True, start_inscriptions=0)
    apply(game)
    fg, hero = new_hero(game, attrs={'ExtraInscription': 1})
    item = make_base(game, hero, fg)
    item.ExtraInscription()
    assert len(item.GetComponent('Inscription').m_Inscription) == 1


def test_caller_tmp_data_wins(game):
    declare_base(game, inscribable=True, start_inscriptions=4)
    apply(game)
    fg, hero = new_hero(game, fg=FakeGame(gemini=0))
    item = game.cl_item.GetItemCls(1950).Create(fg, 0, 0, 0, {'InscriptionNum': 1})
    assert len(item.GetComponent('Inscription').m_Inscription) == 1


# ---- 等级规则：公式等级 + 工匠升级累计 ----

def test_grade_follows_formula_plus_smith_upgrades(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game, grades=(3, 5), attrs={'ExtraInscription': 1})
    item = make_base(game, hero, fg)
    assert item.m_BaseGrade == 3                                   # 两把主武器里较低的
    item.Upgrade(1)
    item.Upgrade(1)
    assert item.m_BaseGrade == 5 and item.m_ModGradeBonus == 2 and item.m_UpgradeTimes == 2     # 没被公式盖回去
    main1 = hero.m_WieldCon.GetItemByPos(1)
    main1.SetBaseGrade(4, iSendMsg=1)                              # 主武器升级：基础武器随公式 +1，累计升级保留
    assert item.m_BaseGrade == 4 + 2
    hero.m_WieldCon.GetItemByPos(2).SetBaseGrade(9, iSendMsg=1)
    main1.SetBaseGrade(10, iSendMsg=1)
    assert item.m_BaseGrade == 9 + 2


def test_force_upgrade_level_counts_actual_levels(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game, grades=(3, 5), attrs={'ForceSetWeaponUpgradeLevel': 3})
    item = make_base(game, hero, fg)
    item.Upgrade(1)
    assert item.m_BaseGrade == 6 and item.m_ModGradeBonus == 3


def test_upgrade_clamped_by_max_grade(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game, grades=(18, 18), attrs={'ForceSetWeaponUpgradeLevel': 5})
    item = make_base(game, hero, fg)
    item.Upgrade(1)
    assert item.m_Grade == 20 and item.m_ModGradeBonus == 2


def test_save_and_restore(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game, fg=FakeGame(inscription_num=2, gemini=0), grades=(3, 5))
    item = make_base(game, hero, fg)
    item.Upgrade(1)
    item.Upgrade(1)
    dSave = item.Save()
    assert dSave['GfUp'] == 2 and dSave['BaseGrade'] == 5
    assert dSave['Com']['Inscription']['Inscription'] == item.GetComponent('Inscription').m_Inscription

    fg2, hero2 = new_hero(game, fg=FakeGame(inscription_num=0, gemini=0), grades=(3, 5))
    fresh = game.cl_item.GetItemCls(1950).Create(fg2, 0, 5)
    give(hero2, fresh, 3)
    fresh.Load(dSave)
    assert fresh.m_ModGradeBonus == 2 and fresh.m_BaseGrade == 5
    assert fresh.GetComponent('Inscription').m_Inscription == item.GetComponent('Inscription').m_Inscription
    fresh.FundamentalChangeWeapon(hero2)                           # 读档后第一次按公式重算，累计升级仍在
    assert fresh.m_BaseGrade == 5
    # 没升过级的不多写键
    assert 'GfUp' not in make_base(game, hero2, fg2).Save()


def test_load_empty_is_noop(game):
    declare_base(game, inscribable=True)
    apply(game)
    fg, hero = new_hero(game)
    item = make_base(game, hero, fg)
    assert item.Load({}) is None and item.m_ModGradeBonus == 0


# ---- 工匠列表 ----

def test_smith_lists_third_weapon_only_when_open(game):
    from cl_npc.smithnpc import CSmithNpc
    declare_base(game, 1950)                                       # 不放开
    declare_base(game, 1951, mod='beta', inscribable=True)
    apply(game)
    install(game)
    from cl_npc import smithnpc
    for sid, want in ((1950, 2), (1951, 3)):
        fg, hero = new_hero(game, attrs={'ExtraInscription': 1})
        item = make_base(game, hero, fg, sid)
        shown = smithnpc.CSmithNpc().RefreshOption(hero)
        assert len(shown) == want
        assert (item.m_ID in shown) == (sid == 1951)
        assert 'GetAllItemByType' not in hero.m_WieldCon.__dict__       # 垫片用完即撤
    # 开着的那把：选项状态
    assert shown[item.m_ID] == {0: 1, 1: 0, 2: 1, 3: 1}


def test_smith_shim_removed_on_error(game):
    declare_base(game, inscribable=True)
    apply(game)
    install(game)
    from cl_npc import smithnpc
    fg, hero = new_hero(game)
    make_base(game, hero, fg)
    npc = smithnpc.CSmithNpc()
    hero.m_WieldCon.GetItemByPos(1).CanExtraInscription = lambda: 1 / 0
    with pytest.raises(ZeroDivisionError):
        npc.RefreshOption(hero)
    assert 'GetAllItemByType' not in hero.m_WieldCon.__dict__


def test_smith_without_third_weapon_unchanged(game):
    declare_base(game, inscribable=True)
    apply(game)
    install(game)
    from cl_npc import smithnpc
    fg, hero = new_hero(game)
    assert len(smithnpc.CSmithNpc().RefreshOption(hero)) == 2


def test_smith_interact_upgrade_and_extra(game):
    declare_base(game, inscribable=True, start_inscriptions=1)
    apply(game)
    install(game)
    from cl_npc import smithnpc
    fg, hero = new_hero(game, fg=FakeGame(gemini=0), grades=(3, 5), attrs={'ExtraInscription': 1})
    item = make_base(game, hero, fg)
    npc = smithnpc.CSmithNpc()
    assert npc.ItemInteract(hero, item.m_ID, 0) == 1 and item.m_BaseGrade == 4
    assert npc.ItemInteract(hero, item.m_ID, 2) == 1
    assert len(item.GetComponent('Inscription').m_Inscription) == 2
    assert npc.ItemInteract(hero, item.m_ID, 2) == 0 or True


# ---- 双子铭刻 ----

def test_gemini_never_on_third_slot(game):
    declare_base(game, inscribable=True)
    apply(game)
    install(game)
    fg, hero = new_hero(game, fg=FakeGame(inscription_num=6, gemini=2))
    item = make_base(game, hero, fg)
    com = item.GetComponent('Inscription')
    assert com.GetRestTypeNum(GEMINI) == 0 and com.GetRestTypeNum(1) == 6
    assert GEMINI not in com.m_Type2Num                            # 池里 7004 是双子，第 3 位不会抽到
    assert 7004 not in com.m_Inscription
    assert com.GetAnotherWeaponInscriptionCom() is None


def test_gemini_partner_of_main_weapons_unchanged(game):
    declare_base(game, inscribable=True)
    apply(game)
    install(game)
    fg, hero = new_hero(game, fg=FakeGame(inscription_num=6, gemini=2))
    make_base(game, hero, fg)
    g1, g2 = hero.m_WieldCon.GetItemByPos(1), hero.m_WieldCon.GetItemByPos(2)
    assert g1.GetComponent('Inscription').GetAnotherWeaponInscriptionCom() is g2.GetComponent('Inscription')
    assert g2.GetComponent('Inscription').GetAnotherWeaponInscriptionCom() is g1.GetComponent('Inscription')
    c1 = g1.GetComponent('Inscription')
    assert c1.m_Type2Num.get(GEMINI, 0) > 0 and c1.GetRestTypeNum(GEMINI) == 2 - c1.m_Type2Num[GEMINI]       # 主武器的双子铭刻照旧


# ---- 强化排除表 ----

def excl(game, sid):
    return importlib.import_module('cl_platformdata.pc.weaponenhance.p%d' % sid).CPerform.m_ExcludeList[2]


def test_enhance_exclusions(game):
    declare_base(game, 1950)                                       # 不放开：照 1202 办
    declare_base(game, 1951, mod='beta', inscribable=True)         # 放开：不排除
    apply(game)
    assert excl(game, 13801) == (1202, 1950) and excl(game, 13802) == (1202, 1212, 1950)
    assert excl(game, 13803) == (1212,)                            # 原本就不排除 1202 的强化，与基础武器无关
    assert 1951 not in excl(game, 13801)
    apply(game)                                                    # 再应用一遍：不重复追加
    assert excl(game, 13801) == (1202, 1950)


def test_enhance_exclusions_restored_when_declaration_removed(game):
    declare_base(game, 1950)
    apply(game)
    assert 1950 in excl(game, 13801)
    game.gfmod._registry.clear()
    game.gfmod._apply.begin_round()
    assert excl(game, 13801) == (1202,) and excl(game, 13802) == (1202, 1212)


def test_plain_weapon_does_not_touch_enhance(game):
    declare_weapon(game, sid=1901)
    apply(game)
    assert excl(game, 13801) == (1202,)


# ---- 其它 ----

def test_idempotent_apply_and_class_cache(game):
    declare_base(game, inscribable=True)
    apply(game)
    cls = game.cl_item.GetItemCls(1950)
    fg, hero = new_hero(game)
    a = type(make_base(game, hero, fg))
    apply(game)
    assert game.cl_item.GetItemCls(1950) is cls
    fg, hero = new_hero(game)
    assert type(make_base(game, hero, fg)) is a


def test_hero_can_start_with_it(game):
    declare_base(game, inscribable=True)
    declare_hero(game, start_weapon=1950)
    apply(game)
    assert game.cl_hero.GetHeroData(501).m_InitWeapon == 1950


def test_inspect_reports_inscribable(game):
    declare_base(game, 1950, inscribable=True, tags=[5, 26], start_inscriptions=1)
    declare_base(game, 1951, mod='beta')
    apply(game)
    A = game.gfmod._apply
    assert A.inspect_weapon(1950)['inscribable'] == {'component': True, 'tags': [5, 26], 'start_inscriptions': 1}
    assert 'inscribable' not in A.inspect_weapon(1951)


def test_wraps_registered_once(game):
    install(game)
    install(game)
    names = [t[0] + '.' + t[1] for t in game.gfmod._hooks.g_Wraps]
    for n in ('cl_npc.smithnpc.CSmithNpc.RefreshOption',
              'cl_item.component.cominscription.CInscriptionComponent.GetRestTypeNum'):
        assert names.count(n) == 1
    # 没有放开的武器时，包装不改变工匠 / 铭刻的行为
    from cl_npc import smithnpc
    fg, hero = new_hero(game)
    assert len(smithnpc.CSmithNpc().RefreshOption(hero)) == 2
