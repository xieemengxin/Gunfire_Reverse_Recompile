# 联机握手：各端在出战数据里带上 mod 指纹与平台版本，主机在创建战斗前比对。
# 指纹 = 加载器版本 + 运行时 pyc 哈希（平台前缀，loader/LoaderCompat.cs PlatformStamp）+ 实际加载的 mod 的文件内容（ModScanner.Fingerprint）。
# 握手标记 {'fp', 'mods', 'loader', 'runtime'}：mod 相同、加载器或运行时不同的两端也不放进同一局（通道 71/72、节点数据键、消息前缀随平台版本变过）。
# 不一致就不创建战斗，并通过游戏自带的提示与端间 RPC 告诉各方差在哪（"对方的 GFMod 加载器是 x，本机是 y"）。
import importlib
import traceback

from . import _hooks

KEY = 'GFMod'

g_Local = {'fp': '', 'mods': [], 'loader': '', 'runtime': ''}


class ModMismatch(Exception):
    pass


def configure(fingerprint, mods, loader='', runtime=''):
    g_Local['fp'] = fingerprint or ''
    g_Local['mods'] = sorted('%s@%s' % (dMod['id'], dMod['version']) for dMod in mods)
    g_Local['loader'] = loader or ''
    g_Local['runtime'] = runtime or ''


def local_tag():
    return {'fp': g_Local['fp'], 'mods': list(g_Local['mods']), 'loader': g_Local['loader'], 'runtime': g_Local['runtime']}


def _short(s):
    return (s or '')[:12] or '-'


def describe(tag):
    # 对方的标记与本机的差异 -> 一句话；一致返回 None
    if not isinstance(tag, dict):
        return '对方未安装 GFMod / peer has no GFMod'
    sLoader = tag.get('loader') or ''
    sRuntime = tag.get('runtime') or ''
    if tag.get('fp') == g_Local['fp'] and sLoader == g_Local['loader'] and sRuntime == g_Local['runtime']:
        return None
    lParts = []
    if sLoader != g_Local['loader']:
        lParts.append('对方的 GFMod 加载器是 %s，本机是 %s / peer GFMod loader %s, local %s' % (
            sLoader or '旧版本（握手不带版本号）', g_Local['loader'] or '?', sLoader or 'old (no version)', g_Local['loader'] or '?'))
    elif sRuntime != g_Local['runtime']:
        lParts.append('对方的 GFMod 运行时是 %s，本机是 %s（加载器同为 %s，运行时文件不同）/ peer GFMod runtime %s, local %s' % (
            _short(sRuntime), _short(g_Local['runtime']), sLoader, _short(sRuntime), _short(g_Local['runtime'])))
    lTheirs = list(tag.get('mods') or [])
    lMissing = [s for s in g_Local['mods'] if s not in lTheirs]
    lExtra = [s for s in lTheirs if s not in g_Local['mods']]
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
