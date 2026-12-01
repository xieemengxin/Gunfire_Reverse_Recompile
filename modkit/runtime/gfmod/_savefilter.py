# 长期进度过滤：mod 内容不写进长期存档 / 战绩，也绝不换成某个原版号写进去（原版号不能顶替 mod 内容）。
#   * mod 武器 / 英雄 / 觉醒的 SID：图鉴统计、英雄战绩、近期战绩里去掉（队友的同样去掉）；自己是 mod 英雄的那一局不写近期战绩。
#   * mod 怪物（按 SID 认）：在逻辑层按种类号（DataSID）记账之前就跳过（击杀统计 KillMonster、图鉴 / 解锁进度 UnlockMonster、cl_progressunlock 的击杀进度）；
#     mod 怪物的种类号就是它自己的 sid，不跳过的话这个号会作为键写进存档（如 SC 的 KMI），卸载 mod 后留下没有出处的键；按 SID 记的 Boss 击杀明细（KillBossDetail）去掉。
#     成就 / 赛季任务 / 新解锁进度按种类号判断（cl_evcon.CheckTargetPointBaseMonster(s)，cl_evcon/__init__.py:863-889）的名单里只有原版种类号，
#     mod 怪物的号自然不命中，不需要在这里拦（调研 monster_own_kind.md 0.3 / 3.3）。
#   * mod 关 / mod 幕 / 插入的关序：存档点落在上面就不写（之前的存档点保留，之后这一局对它的部分更新也不写）；
#     已玩关卡记录、通关进度记录里去掉这些条目；近期战绩结束在这些位置上就整条不写。原版幕的层号 / 关序换回原版编号照常。
# 做法是在写入函数外面包一层，把传入的战报换成去掉 mod 内容的副本；原战报对象不动，所以结算界面等其它读者不受影响。
# 局内中途存档不经过这里，照常保存。依据见 modkit/docs/level_tables.md、act_tables.md、level_insert.md、hero_tables.md、monster_tables.md。
from . import _hero
from . import _hooks
from . import _registry


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_mod_sid(sid):
    # mod 武器的 ID 与官方武器在同一个区间里，只能按"是不是已声明的 mod 内容"来判断。
    # 联机时队友的 mod 武器也在这个集合里：握手保证了双方的 mod 完全相同。
    if not _is_int(sid):
        return False
    for dDecl in _registry.declarations('weapon'):
        if dDecl['sid'] == sid:
            return True
    return False


def is_mod_monster(key):
    # mod 怪物的 SID；它的种类号（DataSID）就是同一个号（_monster），所以按种类号记的键也认得出
    if not _is_int(key):
        return False
    for dDecl in _registry.declarations('monster'):
        if dDecl['sid'] == key:
            return True
    return False


def is_mod_level(level_id):
    if not _is_int(level_id):
        return False
    from . import _level
    return level_id in _level.g_Own


def scrub_monster_keys(mapping):
    if not isinstance(mapping, dict):
        return mapping
    return dict((k, v) for k, v in mapping.items() if not is_mod_monster(k))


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
    # {武器: {'HeroSID': 英雄, ...}}：mod 英雄名下的条目去掉（局内 mod 英雄的 m_SID 就是它自己的号，战报里的 HeroSID 也是）
    if not isinstance(mapping, dict):
        return mapping
    return dict((k, v) for k, v in mapping.items() if not (isinstance(v, dict) and _hero.is_mod_hero(v.get('HeroSID'))))


def _illus_update(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and 'WeaponAna' in dInfo:
        dInfo = dict(dInfo)
        dInfo['WeaponAna'] = scrub_hero_ana(scrub_keys(dInfo['WeaponAna']))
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


# ---- 近期战绩（SC container.warresultcon）----
# 一条战绩 = 自己这一局：HE（自己的英雄）与 CL（结束时的关）是必填字段（CSingleWarInfo.DealWarReport 直接 dInfo['Hero'] / dReport['CurLv']，
# GetClientData 直接 m_Data['HE'] / ['CL']，warresultcon.py:1514,1521,1611,1615），不能留空也不能换成原版号，所以自己是 mod 英雄、
# 或结束在 mod 关 / mod 幕里时整条不写（与游戏自己删无效战绩 RemoveWarByIndex 同形）；队友（TM 里的一项）是 mod 英雄时只去掉那一项。

g_EndOnMod = []     # WarEndReport 进行中：这一局是否结束在 mod 幕里（栈：嵌套调用各算各的）


def _recent_level_report(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict):
        dInfo = dict(dInfo)
        _scrub_talent_keys(dInfo)
        if 'Weapon' in dInfo:
            dInfo['Weapon'] = scrub_weapon_desc(dInfo['Weapon'])
        if isinstance(dInfo.get('Team'), dict):
            dTeam = {}
            for k, dMember in dInfo['Team'].items():
                if isinstance(dMember, dict):
                    if _hero.is_mod_hero(dMember.get('Hero')):
                        continue                # mod 英雄的队友：这一项不写（不记成任何原版英雄）
                    dMember = dict(dMember)
                    _scrub_talent_keys(dMember)
                    if 'Weapon' in dMember:
                        dMember['Weapon'] = scrub_weapon_desc(dMember['Weapon'])
                dTeam[k] = dMember
            dInfo['Team'] = dTeam
    return orig(self, dInfo, *args, **kwargs)


def _recent_war_dropped(dData, bEnd):
    if not isinstance(dData, dict):
        return False
    if _hero.is_mod_hero(dData.get('Hero')):
        return True
    if bEnd:
        dReport = dData.get('Report')
        if isinstance(dReport, dict) and is_mod_level(dReport.get('CurLv')):
            return True
        return bool(g_EndOnMod and g_EndOnMod[-1])
    return False


def _recent_level(orig, self, dData, *args, **kwargs):
    # CRecentWarContainer.LevelReport：自己是 mod 英雄时不建这条战绩
    if _recent_war_dropped(dData, False):
        return None
    return orig(self, dData, *args, **kwargs)


def _recent_end(orig, self, dData, *args, **kwargs):
    # CRecentWarContainer.WarReport：不写的战绩连同局中已建的那条（未完成，FN=0）一起删掉，不留半条
    if _recent_war_dropped(dData, True):
        fnRemove = getattr(self, 'RemoveWarByIndex', None)
        if fnRemove is not None and dData.get('FightIndex'):
            fnRemove(dData['FightIndex'], 'gfmod')
        return None
    return orig(self, dData, *args, **kwargs)


# ---- 已玩关卡 / 通关进度（SC CWarResultContainer.RecordHistoryLevel / UpdateVisit）：关 id 与 (层, 关序) 都写进存档 ----

def _level_entry_on_mod(dInfo):
    if not isinstance(dInfo, dict):
        return False
    dReport = dInfo.get('Report')
    if isinstance(dReport, dict) and is_mod_level(dReport.get('LevelID')):
        return True
    from . import _act
    tPos = dInfo.get('LayerLv')
    return isinstance(tPos, (list, tuple)) and len(tPos) >= 1 and _act.is_mod_layer(tPos[0])


def _history_level(orig, self, dInfo, *args, **kwargs):
    if _level_entry_on_mod(dInfo):
        return None
    return orig(self, dInfo, *args, **kwargs)


def _update_visit(orig, self, dInfo, *args, **kwargs):
    if _level_entry_on_mod(dInfo):
        return None
    return orig(self, dInfo, *args, **kwargs)


def _kill_boss_detail(orig, self, dData, dReport, *args, **kwargs):
    if isinstance(dReport, dict) and isinstance(dReport.get('KillBossDetail'), dict):
        dReport = dict(dReport)
        dReport['KillBossDetail'] = scrub_monster_keys(dReport['KillBossDetail'])
    return orig(self, dData, dReport, *args, **kwargs)


# ---- 怪物击杀：逻辑层按种类号（DataSID）记账的三处，mod 怪物在记账前跳过（不写成任何号：mod 内容一律不进长期存档）----
KIND_KEYS = ('KillMonster',)        # CWarReportElement.OnKill 里按 DataSID 记的字段（cl_warmgr/warreport.py:487）

g_KillOfMod = []    # CWarReportElement.OnKill 进行中、被杀的是 mod 怪物


def _victim(oGame, dInfo):
    if oGame is None or not isinstance(dInfo, dict) or 'VID' not in dInfo:
        return None
    return oGame.GetObject(dInfo['VID'])


def _is_mod_monster_obj(oMonster):
    return oMonster is not None and is_mod_monster(getattr(oMonster, 'm_SID', None))


def _report_kill(orig, self, oWarMgr, oKiller, dInfo, *args, **kwargs):
    g_KillOfMod.append(_is_mod_monster_obj(_victim(getattr(self, 'm_Game', None), dInfo)))
    try:
        return orig(self, oWarMgr, oKiller, dInfo, *args, **kwargs)
    finally:
        g_KillOfMod.pop()


def _summary_level_info(orig, self, iLevel, pid, sAttr, *args, **kwargs):
    # 总击杀 / 精英 / Boss 这类不带种类号的计数照常；按种类号记的那一项跳过
    if g_KillOfMod and g_KillOfMod[-1] and sAttr in KIND_KEYS:
        return None
    return orig(self, iLevel, pid, sAttr, *args, **kwargs)


def _record_kill_monster(orig, self, iLevel, oHero, oMonster, *args, **kwargs):
    # UnlockMonster[DataSID]：进 SC 的 CUnlockProgressContainer.LevelReport2（按种类的击杀方式统计，解锁条件读它）
    if _is_mod_monster_obj(oMonster):
        return None
    return orig(self, iLevel, oHero, oMonster, *args, **kwargs)


def _unlock_kill(orig, self, dMsgInfo, *args, **kwargs):
    # cl_progressunlock.trigger.CKillTrigger.OnKill：按 oTarget.m_DataSID 找解锁进度（trigger.py:55）
    oParent = getattr(self, 'm_Parent', None)
    if _is_mod_monster_obj(_victim(getattr(oParent, 'm_Game', None), dMsgInfo)):
        return None
    return orig(self, dMsgInfo, *args, **kwargs)


# ---- 存档点（SC CWarRecordContainer.DealRecordReport）----
# 完整存档点（SavedRecord 带 Level）落在 mod 内容上（mod 幕、mod 关、插入的关序、Drop 所在的 mod 关）就不写，之前的存档点保留；
# 之后同一局只带 Hero / Drop 的部分更新（UPDATE_RECORD_HERO / DROP，saveelement.py:456,485,567,644）是对那个没写的存档点的增量，也不写，
# 否则会把后来的英雄 / 掉落状态拼进旧存档点。下一个写进去的完整存档点解除。

g_Unsaved = set()   # 最近一次完整存档点没写的局（FightIndex）


def _save_point_on_mod(dLevel, dDrop):
    from . import _act
    if isinstance(dLevel, dict):
        if _act.is_mod_layer(dLevel.get('LayerNum')) or is_mod_level(dLevel.get('LevelID')):
            return True
    return isinstance(dDrop, dict) and is_mod_level(dDrop.get('LEVEL'))


def _orig_level_dict(dLevel):
    # 原版幕的层号、插了关序的幕的关序换回原版编号；存档点在插入的关序上（原版里没有这个位置）返回 None
    from . import _act, _insert
    if _act.g_Layout and _is_int(dLevel.get('LayerNum')):
        dLevel = dict(dLevel, LayerNum=_act.save_layer(dLevel['LayerNum']))
    return _insert.convert_level_dict(dLevel, _insert.level_to_orig)


def _deal_record(orig, self, dInfo, *args, **kwargs):
    if not isinstance(dInfo, dict) or not isinstance(dInfo.get('SavedRecord'), dict):
        return orig(self, dInfo, *args, **kwargs)
    iFight = dInfo.get('FightIndex')
    dSave = dInfo['SavedRecord']
    dLevel = dSave.get('Level')
    if not isinstance(dLevel, dict):                       # 部分更新
        if iFight in g_Unsaved or _save_point_on_mod(None, dSave.get('Drop')):
            return None
        return orig(self, dInfo, *args, **kwargs)
    dLevelNew = None if _save_point_on_mod(dLevel, dSave.get('Drop')) else _orig_level_dict(dLevel)
    if dLevelNew is None:
        g_Unsaved.add(iFight)
        return None                                        # 在 mod 内容上：不写存档点（上一个存档点还在）
    g_Unsaved.discard(iFight)
    if dLevelNew is not dLevel:
        dInfo = dict(dInfo, SavedRecord=dict(dSave, Level=dLevelNew))
    return orig(self, dInfo, *args, **kwargs)


# ---- 结束战报（SC roomsub.playerop.WarEndReport）----

NO_PROGRESS = (1, 0)    # 第 1 幕的准备关：每一局都到过的位置，ParserReport 的过关层数算 0、CheckInvalidWar 当作无效局（warresultcon.py:249,280-286）


def _end_report_layers(dInfo, _act):
    """战报里的层号会进"最高通关层 / 各幕通关"与按层的解锁：原版幕换回原版编号。
    结束在 mod 幕里时它在原版里没有编号——Report 的 Layer / Level 是必填（ParserReport、CheckInvalidWar、赛季解锁直接取，
    warresultcon.py:249,280-282、season/mobject.py:1176-1178,2766），删不掉，改写成每局都有的起点 NO_PROGRESS（不算任何进度、不触发按层解锁），
    并标记这一局（近期战绩整条不写）。返回 (新 dInfo, 是否结束在 mod 幕里)。"""
    if not _act.g_Layout:
        return dInfo, False
    dRep = dict(dInfo['Report'])
    bMod = False
    for sKey in ('Layer', 'LayerLv'):
        v = dRep.get(sKey)
        iL = v[0] if isinstance(v, (list, tuple)) and v else v
        if _is_int(iL) and _act.is_mod_layer(iL):
            bMod = True
    for sKey in ('Layer', 'LayerLv'):
        v = dRep.get(sKey)
        iL = v[0] if isinstance(v, (list, tuple)) and v else v
        if not _is_int(iL):
            continue
        if bMod:
            dRep[sKey] = NO_PROGRESS[0] if not isinstance(v, (list, tuple)) else type(v)(NO_PROGRESS)
        else:
            nl = _act.save_layer(iL)
            dRep[sKey] = nl if not isinstance(v, (list, tuple)) else type(v)((nl,) + tuple(v[1:]))
    if bMod and 'Level' in dRep:
        dRep['Level'] = NO_PROGRESS[1]
    return dict(dInfo, Report=dRep), bMod


def _end_report(orig, iServerIdx, iGameID, iSdkID, dInfo, *args, **kwargs):
    bMod = False
    if isinstance(dInfo, dict) and isinstance(dInfo.get('Report'), dict):
        from . import _act
        dInfo, bMod = _end_report_layers(dInfo, _act)
    g_EndOnMod.append(bMod)
    try:
        return orig(iServerIdx, iGameID, iSdkID, dInfo, *args, **kwargs)
    finally:
        g_EndOnMod.pop()


def install():
    _hooks.wrap('container.illustration', 'CWeaponIllustration.UpdateWarData')(_illus_update)
    _hooks.wrap('container.warresultcon', 'CPlayerInfo.LevelReport')(_player_level_report)
    _hooks.wrap('container.warresultcon', 'CSingleWarInfo.DealLevelReport')(_recent_level_report)
    _hooks.wrap('container.warresultcon', 'CRecentWarContainer.LevelReport')(_recent_level)
    _hooks.wrap('container.warresultcon', 'CRecentWarContainer.WarReport')(_recent_end)
    _hooks.wrap('container.warresultcon', 'CWarResultContainer.RecordHistoryLevel')(_history_level)
    _hooks.wrap('container.warresultcon', 'CWarResultContainer.UpdateVisit')(_update_visit)
    _hooks.wrap('container.warresultcon', 'CPlayerInfo.AddKillBossDetail')(_kill_boss_detail)
    _hooks.wrap('container.warrecordcon', 'CWarRecordContainer.DealRecordReport')(_deal_record)
    _hooks.wrap('roomsub.playerop', 'WarEndReport')(_end_report)
    _hooks.wrap('cl_warmgr.warreport', 'CWarReportElement.OnKill')(_report_kill)
    _hooks.wrap('cl_warmgr.warreport', 'CWarReportData.SummaryLevelInfo')(_summary_level_info)
    _hooks.wrap('cl_warmgr.warreport', 'CWarReportElement.RecordKillMonsterInfo')(_record_kill_monster)
    _hooks.wrap('cl_progressunlock.trigger', 'CKillTrigger.OnKill')(_unlock_kill)
