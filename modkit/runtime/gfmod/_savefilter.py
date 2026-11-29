# 长期进度过滤：mod 内容的 SID 不写进图鉴统计、英雄战绩、近期战绩；mod 怪物的 SID 不进 Boss 击杀明细（击杀统计 / 图鉴按 DataSID 记，算在 base 种类上）；
# mod 关 id 在写进存档（存档点、战绩里的关卡记录）之前换成它的 like 关（原版关）的 id。
# 做法是在这三处写入函数外面包一层，把传入的战报换成去掉 mod SID 的副本；
# 原战报对象不动，所以结算界面等其它读者不受影响。局内中途存档不经过这里，照常保存。
from . import _hero
from . import _hooks
from . import _registry


def is_mod_sid(sid):
    # mod 武器的 ID 与官方武器在同一个区间里，只能按"是不是已声明的 mod 内容"来判断。
    # 联机时队友的 mod 武器也在这个集合里：握手保证了双方的 mod 完全相同。
    if not isinstance(sid, int) or isinstance(sid, bool):
        return False
    for dDecl in _registry.declarations('weapon'):
        if dDecl['sid'] == sid:
            return True
    return False


def is_mod_monster(key):
    # 只认 SID：mod 怪物沿用 base 的 DataSID，按 DataSID 记的击杀统计 / 图鉴 / 解锁进度算在 base 种类头上（它就是那种怪的变体）；
    # 按 SID 记的 Boss 击杀明细（KillBossDetail）要过滤
    if not isinstance(key, int) or isinstance(key, bool):
        return False
    for dDecl in _registry.declarations('monster'):
        if dDecl['sid'] == key:
            return True
    return False


def scrub_monster_keys(mapping):
    if not isinstance(mapping, dict):
        return mapping
    return dict((k, v) for k, v in mapping.items() if not is_mod_monster(k))


def save_level_id(level_id):
    # 存档里不能留下 mod 关 id（mod 被移除后读档，游戏会因为关不存在而出错）：换成 like 关的 id
    if not isinstance(level_id, int) or isinstance(level_id, bool):
        return level_id
    from . import _level
    dBuilt = _level.g_Own.get(level_id)
    return dBuilt['like'] if dBuilt is not None else level_id


def scrub_keys(mapping):
    # {sid: ...} -> 去掉 mod sid 的新 dict；不是 dict 原样返回
    if not isinstance(mapping, dict):
        return mapping
    return dict((k, v) for k, v in mapping.items() if not is_mod_sid(k))


def scrub_weapon_desc(desc):
    # 战报里的"当前武器"是 [sid, 等级, ...]；是 mod 武器时换成空列表（与"没有武器"同形）
    if isinstance(desc, (list, tuple)) and desc and is_mod_sid(desc[0]):
        return type(desc)()
    return desc


def scrub_hero_ana(mapping):
    # {武器: {'HeroSID': 英雄, ...}}：mod 英雄名下的条目去掉（战报里 mod 英雄的 HeroSID 已换成它自己的 SID，见 _hero._fix_report）
    if not isinstance(mapping, dict):
        return mapping
    return dict((k, v) for k, v in mapping.items() if not (isinstance(v, dict) and _hero.is_mod_hero(v.get('HeroSID'))))


def _illus_update(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and 'WeaponAna' in dInfo:
        dInfo = dict(dInfo)
        dInfo['WeaponAna'] = scrub_hero_ana(scrub_keys(dInfo['WeaponAna']))
    return orig(self, dInfo, *args, **kwargs)


def _team_heroes_to_base(dTeam):
    # 近期战绩里队伍成员的英雄：mod 英雄换成它的 base（原版英雄），卸载 mod 后战绩界面按英雄号查表不会出错
    if not isinstance(dTeam, dict):
        return dTeam
    dOut = {}
    for k, dMember in dTeam.items():
        if isinstance(dMember, dict) and _hero.is_mod_hero(dMember.get('Hero')):
            dMember = dict(dMember)
            dMember['Hero'] = _hero.hero_for_record(dMember['Hero'])
        dOut[k] = dMember
    return dOut


def _recent_war_report(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and (_hero.is_mod_hero(dInfo.get('Hero')) or 'Team' in dInfo):
        dInfo = dict(dInfo)
        if _hero.is_mod_hero(dInfo.get('Hero')):
            dInfo['Hero'] = _hero.hero_for_record(dInfo['Hero'])
        if 'Team' in dInfo:
            dInfo['Team'] = _team_heroes_to_base(dInfo['Team'])
    return orig(self, dInfo, *args, **kwargs)


def _player_level_report(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and isinstance(dInfo.get('Report'), dict) and 'Weapon' in dInfo['Report']:
        dInfo = dict(dInfo)
        dInfo['Report'] = dict(dInfo['Report'])
        dInfo['Report']['Weapon'] = scrub_keys(dInfo['Report']['Weapon'])
    return orig(self, dInfo, *args, **kwargs)


def scrub_talents(dTalent):
    """近期战绩里的觉醒表 {觉醒: …}：去掉 mod 觉醒（卸载 mod 后旧记录里不留没有表行的号）。"""
    from . import _awaken
    if not isinstance(dTalent, dict) or not _awaken.g_Specs:
        return dTalent
    return dict((k, v) for k, v in dTalent.items() if k not in _awaken.g_Specs)


def _scrub_talent_keys(dInfo):
    for sKey in ('Talent', 'TalentSubDesc'):
        if sKey in dInfo:
            dInfo[sKey] = scrub_talents(dInfo[sKey])


def _recent_level_report(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict):
        dInfo = dict(dInfo)
        _scrub_talent_keys(dInfo)
        if 'Weapon' in dInfo:
            dInfo['Weapon'] = scrub_weapon_desc(dInfo['Weapon'])
        if isinstance(dInfo.get('Team'), dict):
            dInfo['Team'] = _team_heroes_to_base(dInfo['Team'])
            dTeam = {}
            for k, dMember in dInfo['Team'].items():
                if isinstance(dMember, dict):
                    dMember = dict(dMember)
                    _scrub_talent_keys(dMember)
                    if 'Weapon' in dMember:
                        dMember['Weapon'] = scrub_weapon_desc(dMember['Weapon'])
                dTeam[k] = dMember
            dInfo['Team'] = dTeam
    return orig(self, dInfo, *args, **kwargs)


def _kill_boss_detail(orig, self, dData, dReport, *args, **kwargs):
    if isinstance(dReport, dict) and isinstance(dReport.get('KillBossDetail'), dict):
        dReport = dict(dReport)
        dReport['KillBossDetail'] = scrub_monster_keys(dReport['KillBossDetail'])
    return orig(self, dData, dReport, *args, **kwargs)


def _deal_record(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and isinstance(dInfo.get('SavedRecord'), dict):
        dSave = dInfo['SavedRecord']
        dLevel = dSave.get('Level')
        dDrop = dSave.get('Drop')
        from . import _act, _insert
        if isinstance(dLevel, dict) and _act.g_Layout and _act.save_layer(dLevel.get('LayerNum')) is None:
            return None                        # 正在 mod 幕里：不写存档点（上一个存档点还在）
        if isinstance(dLevel, dict) and _act.g_Layout and isinstance(dLevel.get('LayerNum'), int):
            dLevel = dict(dLevel, LayerNum=_act.to_orig_layer(dLevel['LayerNum']))
            dSave = dict(dSave, Level=dLevel)
            dInfo = dict(dInfo, SavedRecord=dSave)
        dLevelNew = _insert.convert_level_dict(dLevel, _insert.level_to_orig)       # 插了关序的局：存档里写原版的关序
        bLevel = isinstance(dLevel, dict) and (save_level_id(dLevel.get('LevelID')) != dLevel.get('LevelID')
                                               or dLevelNew is not dLevel)
        bDrop = isinstance(dDrop, dict) and save_level_id(dDrop.get('LEVEL')) != dDrop.get('LEVEL')
        if bLevel or bDrop:
            dInfo = dict(dInfo)
            dSave = dInfo['SavedRecord'] = dict(dSave)
            if bLevel:
                dSave['Level'] = dict(dLevelNew)
                dSave['Level']['LevelID'] = save_level_id(dLevel['LevelID'])
            if bDrop:
                dSave['Drop'] = dict(dDrop)
                dSave['Drop']['LEVEL'] = save_level_id(dDrop['LEVEL'])
    return orig(self, dInfo, *args, **kwargs)


def _level_report(orig, iServerIdx, iGameID, iSdkID, dInfo, *args, **kwargs):
    # dInfo['Report'] = {键: 单关战报}，单关战报里的 LevelID 会进"已玩关卡"记录
    if isinstance(dInfo, dict) and isinstance(dInfo.get('Report'), dict):
        dReports = dInfo['Report']
        if any(isinstance(d, dict) and save_level_id(d.get('LevelID')) != d.get('LevelID') for d in dReports.values()):
            dInfo = dict(dInfo)
            dNew = {}
            for k, d in dReports.items():
                if isinstance(d, dict) and save_level_id(d.get('LevelID')) != d.get('LevelID'):
                    d = dict(d)
                    d['LevelID'] = save_level_id(d['LevelID'])
                dNew[k] = d
            dInfo['Report'] = dNew
    return orig(iServerIdx, iGameID, iSdkID, dInfo, *args, **kwargs)


def _end_report_layers(dInfo, _act):
    # 战报里的层号会进"最高通关层 / 各幕通关"：原版幕换回原版编号，mod 幕算它前面那一幕的 Boss 位（与"通关第 N 幕"无关）
    if not _act.g_Layout:
        return dInfo
    dRep = dict(dInfo['Report'])
    for sKey in ('Layer', 'LayerLv'):
        v = dRep.get(sKey)
        iL = v[0] if isinstance(v, (list, tuple)) else v
        if isinstance(iL, int) and not isinstance(iL, bool):
            if iL in _act.g_Layout['acts']:
                iPrev = _act.g_Layout['acts'][iL]['after']
                iPrev = iPrev if isinstance(iPrev, int) else max(_act.g_Layout['orig_sizes'])
                # after=0（排在最前）没有前一幕：算第 1 幕的准备关 (1, 0)，每一局都满足，不触发任何通关 / 解锁
                nv = (iPrev, _act.g_Layout['orig_sizes'].get(iPrev, 0) + 1) if iPrev else (1, 0)
                dRep[sKey] = nv[0] if not isinstance(v, (list, tuple)) else type(v)(nv)
            else:
                nl = _act.to_orig_layer(iL)
                dRep[sKey] = nl if not isinstance(v, (list, tuple)) else type(v)((nl,) + tuple(v[1:]))
    return dict(dInfo, Report=dRep)


def _end_report(orig, iServerIdx, iGameID, iSdkID, dInfo, *args, **kwargs):
    # 结束战报里的 CurLv（最后所在的关）会进"近期战绩"
    if isinstance(dInfo, dict) and isinstance(dInfo.get('Report'), dict):
        from . import _act
        dInfo = _end_report_layers(dInfo, _act)
    if isinstance(dInfo, dict) and isinstance(dInfo.get('Report'), dict) and 'CurLv' in dInfo['Report']:
        iNew = save_level_id(dInfo['Report']['CurLv'])
        if iNew != dInfo['Report']['CurLv']:
            dInfo = dict(dInfo)
            dInfo['Report'] = dict(dInfo['Report'])
            dInfo['Report']['CurLv'] = iNew
    return orig(iServerIdx, iGameID, iSdkID, dInfo, *args, **kwargs)


def install():
    _hooks.wrap('container.illustration', 'CWeaponIllustration.UpdateWarData')(_illus_update)
    _hooks.wrap('container.warresultcon', 'CPlayerInfo.LevelReport')(_player_level_report)
    _hooks.wrap('container.warresultcon', 'CSingleWarInfo.DealLevelReport')(_recent_level_report)
    _hooks.wrap('container.warresultcon', 'CSingleWarInfo.DealWarReport')(_recent_war_report)
    _hooks.wrap('container.warresultcon', 'CPlayerInfo.AddKillBossDetail')(_kill_boss_detail)
    _hooks.wrap('container.warrecordcon', 'CWarRecordContainer.DealRecordReport')(_deal_record)
    _hooks.wrap('roomsub.playerop', 'WarLevelReport')(_level_report)
    _hooks.wrap('roomsub.playerop', 'WarEndReport')(_end_report)
