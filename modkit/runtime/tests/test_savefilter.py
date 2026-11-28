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
    report = {'Weapon': [MOD, 3, 0], 'Team': {11: {'pid': 5, 'Weapon': [MOD2, 1]},
                                               12: {'pid': 6, 'Weapon': [VANILLA, 1]},
                                               13: {'pid': 7}}}
    before = copy.deepcopy(report)
    war.DealLevelReport(report)
    assert war.m_Data['WP'] == []
    assert war.m_Data['TM'] == {11: {'WP': []}, 12: {'WP': [VANILLA, 1]}, 13: {'WP': []}}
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
