# 联机握手：各端在出战数据里带上 mod 指纹，主机在创建战斗前比对。
# 不一致就不创建战斗，并通过游戏自带的提示与端间 RPC 告诉各方差在哪。
import importlib
import traceback

from . import _hooks

KEY = 'GFMod'

g_Local = {'fp': '', 'mods': []}


class ModMismatch(Exception):
    pass


def configure(fingerprint, mods):
    g_Local['fp'] = fingerprint or ''
    g_Local['mods'] = sorted('%s@%s' % (dMod['id'], dMod['version']) for dMod in mods)


def local_tag():
    return {'fp': g_Local['fp'], 'mods': list(g_Local['mods'])}


def describe(tag):
    # 对方的标记与本机的差异 -> 一句话；一致返回 None
    if not isinstance(tag, dict):
        return '对方未安装 GFMod / peer has no GFMod'
    if tag.get('fp') == g_Local['fp']:
        return None
    lTheirs = list(tag.get('mods') or [])
    lMissing = [s for s in g_Local['mods'] if s not in lTheirs]
    lExtra = [s for s in lTheirs if s not in g_Local['mods']]
    lParts = []
    if lMissing:
        lParts.append('对方缺少 / peer lacks: ' + ', '.join(lMissing))
    if lExtra:
        lParts.append('对方多出 / peer has extra: ' + ', '.join(lExtra))
    if not lParts:
        lParts.append('mod 文件内容不同 / mod files differ')
    return '; '.join(lParts)


def find_mismatches(dPlayerInfo):
    # -> [(sdk_id, 说明)]，只看主机以外的玩家
    lOut = []
    if not isinstance(dPlayerInfo, dict) or len(dPlayerInfo) < 2:
        return lOut
    for iSdkID in sorted(dPlayerInfo):
        dInfo = dPlayerInfo[iSdkID]
        if dInfo.get('IsMaster'):
            continue
        sWhy = describe(dInfo.get(KEY))
        if sWhy is not None:
            lOut.append((iSdkID, '%s: %s' % (dInfo.get('Name', iSdkID), sWhy)))
    return lOut


def player_count(dData):
    dPlayerInfo = dData.get('PlayerInfo') if isinstance(dData, dict) else None
    return len(dPlayerInfo) if isinstance(dPlayerInfo, dict) else 0


def _tag_fightdata(orig, *args, **kwargs):
    dData = orig(*args, **kwargs)
    if isinstance(dData, dict):
        dData[KEY] = local_tag()
    return dData


def _notify(dPlayerInfo, sMsg):
    # 尽力而为：提示发不出去不能掩盖"不开局"这个结论
    try:
        oNotify = importlib.import_module('notify')
        oRpc = importlib.import_module('rpc')
        for iSdkID in dPlayerInfo:
            if dPlayerInfo[iSdkID].get('IsMaster'):
                oNotify.GS2CNotify(iSdkID, sMsg)
            else:
                oRpc.CallOtherLogic(iSdkID, 'notify.R_GS2CNotify', [iSdkID, sMsg], None)
    except Exception:
        _hooks.g_Errors.append(traceback.format_exc())


def before_create(dData):
    # 在 CreateLogicGame 之前调用；不一致时抛 ModMismatch
    dPlayerInfo = dData.get('PlayerInfo') if isinstance(dData, dict) else None
    lBad = find_mismatches(dPlayerInfo)
    if not lBad:
        return
    sMsg = 'GFMod: mod 不一致，无法开始 / mod mismatch, cannot start. ' + ' | '.join(s for _, s in lBad)
    _notify(dPlayerInfo, sMsg)
    raise ModMismatch(sMsg)


def install():
    _hooks.wrap('player', 'CPlayer.GetFightData')(_tag_fightdata)
