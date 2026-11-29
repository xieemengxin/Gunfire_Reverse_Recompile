import copy
import importlib

MOD, MOD2, VANILLA = 1901, 32767, 1002


def install(game):
    reg = importlib.import_module('gfmod._registry')
    for sid in (MOD, MOD2):
        reg.declare('weapon', 'alpha', sid, VANILLA, type('G', (), {}), {'name': 'g'})
    importlib.import_module('gfmod._hooks').install_game_hooks()


def test_illustration_stats_skip_mod_weapons(game):
    install(game)
    illus = importlib.import_module('container.illustration').CWeaponIllustration()
    report = {'WeaponAna': {VANILLA: {'HeroSID': 201, 'UT': 5}, MOD: {'HeroSID': 201, 'UT': 9}}}
    before = copy.deepcopy(report)
    illus.UpdateWarData(report)
    assert illus.m_HeroItem == {201: {VANILLA: {'HeroSID': 201, 'UT': 5}}}
    assert report == before                      # 原战报没被改动


def test_hero_weapon_counts_skip_mod_weapons(game):
    install(game)
    info = importlib.import_module('container.warresultcon').CPlayerInfo()
    report = {'Hero': 201, 'Report': {'Weapon': {VANILLA: 2, MOD: 1, MOD2: 1}, 'Kill': 3}}
    before = copy.deepcopy(report)
    info.LevelReport(report)
    assert info.m_WP == {VANILLA: 2}
    assert report == before


def test_recent_war_drops_mod_weapon_for_self_and_teammates(game):
    install(game)
    war = importlib.import_module('container.warresultcon').CSingleWarInfo()
    report = {'Weapon': [MOD, 3, 0], 'Team': {11: {'pid': 5, 'Hero': 201, 'Weapon': [MOD2, 1]},
                                               12: {'pid': 6, 'Hero': 202, 'Weapon': [VANILLA, 1]},
                                               13: {'pid': 7, 'Hero': 203}}}
    before = copy.deepcopy(report)
    war.DealLevelReport(report)
    assert war.m_Data['WP'] == []
    assert war.m_Data['TM'] == {11: {'HE': 201, 'WP': []}, 12: {'HE': 202, 'WP': [VANILLA, 1]}, 13: {'HE': 203, 'WP': []}}
    assert report == before


def test_vanilla_reports_pass_through_unchanged(game):
    install(game)
    war = importlib.import_module('container.warresultcon').CSingleWarInfo()
    war.DealLevelReport({'Weapon': [VANILLA, 3, 0]})
    assert war.m_Data['WP'] == [VANILLA, 3, 0]


def test_only_declared_mod_sids_are_filtered(game):
    install(game)
    sf = importlib.import_module('gfmod._savefilter')
    assert [sf.is_mod_sid(x) for x in (MOD, MOD2, VANILLA, 1900, True, str(MOD))] == \
        [True, True, False, False, False, False]


def test_no_vanilla_stand_in_helpers_remain(game):
    # 存档 / 战绩层只"丢"不"换"：把 mod 内容换成原版号写进去的入口都已删除（like 关、base / 205 英雄、前一幕 Boss 位、插入关序沿用的原关序）
    sf = importlib.import_module('gfmod._savefilter')
    h = importlib.import_module('gfmod._hero')
    act = importlib.import_module('gfmod._act')
    for mod, name in ((sf, 'save_level_id'), (sf, '_team_heroes_to_base'), (sf, '_recent_war_report'), (sf, '_level_report'),
                      (h, 'hero_for_record'), (h, 'RECORD_HERO')):
        assert not hasattr(mod, name), name
    act.g_Layout.update({'acts': {2: {'id': 'x', 'like': 1, 'after': 1}}, 'orig_to_new': {1: 1, 2: 3}, 'new_to_orig': {1: 1, 3: 2}})
    try:
        assert act.save_layer(2) is None and act.save_layer(3) == 2
    finally:
        act.g_Layout.clear()
