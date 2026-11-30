# 一轮 apply 的"全有或全无"：每局开始（_hooks._on_create）都会重新 apply 一遍。中途出错时必须回到上一轮结束时的完整状态，
# 不能留下半套（实机出过：形态的禁止规则号没登记上、资源没登记，而技能、英雄照常生效）。两部分一起还原：
#   * 游戏的表与类属性：经 _tables 写的都记在日志里（日志从 begin_round 之前就开始记，begin_round 撤销上一轮登记的写入也在内），_tables.rollback() 倒序还原；
#   * 本平台各模块自己的登记表（下面的 STATE）：apply 前拍快照，出错时把内容原地写回（保持对象身份：别的模块可能持有同一个字典的引用，
#     例如 _skill.g_ModeHooks['enter'] 就是 _mode.g_Enter）。约定：这些容器的内层值只整体替换、不原地改，所以浅拷贝足够。
#   * 声明本身（_registry.g_Decls 的每个 dict）上缓存的 spec / built 等字段也一起写回。
# 每轮的结果写到 report.json 同目录的 round_status.json，客户端加载器轮询它：失败时 BepInEx 日志 [Error] 并在局内提示一行字。
import importlib
import json
import os
import time

from . import _log

STATE = (
    ('_apply', ('g_Saved', 'g_Epoch')),
    ('_act', ('g_Acts', 'g_Layout', 'g_Saved')),
    ('_level', ('g_Own', 'g_Lines', 'g_OwnPools', 'g_PoolKeys', 'g_RoundPools', 'g_Inserts', 'g_InsertLayers', 'g_Restore')),
    ('_insert', ('g_Shift',)),
    ('_map', ('g_Maps', 'g_Installed')),
    ('_mode', ('g_Rules', 'g_OwnRules', 'g_SkillModes', 'g_Enter')),
    ('_skill', ('g_ModeHooks',)),
    ('_resource', ('g_Specs', 'g_Hero')),
    ('_hero', ('g_Own',)),
    ('_monster', ('g_Models',)),
    ('_ai', ('g_PFAI', 'g_Passives')),
    ('_passive', ('g_Specs',)),
    ('_state', ('g_Specs',)),
    ('_ui', ('g_Screens',)),
    ('_perform', ('g_Claims',)),
    ('_category', ('g_CareerSet', 'g_ModCareer')),
)
STATUS_FILE = 'round_status.json'

g_Seq = 0


def _copy(v):
    if isinstance(v, dict):
        return dict(v)
    if isinstance(v, list):
        return list(v)
    if isinstance(v, set):
        return set(v)
    return v


def _refill(obj, content):
    if isinstance(obj, dict):
        obj.clear()
        obj.update(content)
    elif isinstance(obj, list):
        obj[:] = content
    elif isinstance(obj, set):
        obj.clear()
        obj.update(content)


def snapshot():
    from . import _registry
    lOut = []
    for sMod, lNames in STATE:
        oMod = importlib.import_module('.' + sMod, __package__)
        for sName in lNames:
            if not hasattr(oMod, sName):
                raise AttributeError('gfmod round state: %s.%s does not exist' % (sMod, sName))
            oVal = getattr(oMod, sName)
            lOut.append((oMod, sName, oVal, _copy(oVal)))
    lDecls = [(d, dict(d)) for d in _registry.g_Decls]
    return {'state': lOut, 'decls': lDecls}


def restore(snap):
    for oMod, sName, oObj, oContent in snap['state']:
        if isinstance(oObj, (dict, list, set)):
            _refill(oObj, oContent)
        setattr(oMod, sName, oObj)
    for dDecl, dOld in snap['decls']:
        dDecl.clear()
        dDecl.update(dOld)


def _status_path():
    if not _log.g_Path:
        return None
    return os.path.join(os.path.dirname(_log.g_Path), STATUS_FILE)


def report(bOk, sError=''):
    """写本轮结果（客户端加载器轮询它）。写不了就算了。"""
    global g_Seq
    g_Seq += 1
    sPath = _status_path()
    if not sPath:
        return
    lLines = [l for l in (sError or '').strip().splitlines() if l.strip()]
    dData = {'seq': g_Seq, 'ok': bool(bOk), 'time': time.strftime('%Y-%m-%d %H:%M:%S'),
             'error': lLines[-1] if lLines else '', 'detail': sError or ''}
    try:
        sTmp = sPath + '.tmp'
        with open(sTmp, 'w', encoding='utf-8') as f:
            json.dump(dData, f, ensure_ascii=False)
        os.replace(sTmp, sPath)
    except Exception:
        pass
