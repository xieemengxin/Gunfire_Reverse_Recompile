# 长期进度过滤：mod 内容的 SID 不写进图鉴统计、英雄战绩、近期战绩。
# 做法是在这三处写入函数外面包一层，把传入的战报换成去掉 mod SID 的副本；
# 原战报对象不动，所以结算界面等其它读者不受影响。局内中途存档不经过这里，照常保存。
from . import _apply
from . import _hooks


def is_mod_sid(sid):
    return isinstance(sid, int) and not isinstance(sid, bool) and _apply.SID_MIN <= sid <= _apply.SID_MAX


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


def _illus_update(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and 'WeaponAna' in dInfo:
        dInfo = dict(dInfo)
        dInfo['WeaponAna'] = scrub_keys(dInfo['WeaponAna'])
    return orig(self, dInfo, *args, **kwargs)


def _player_level_report(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict) and isinstance(dInfo.get('Report'), dict) and 'Weapon' in dInfo['Report']:
        dInfo = dict(dInfo)
        dInfo['Report'] = dict(dInfo['Report'])
        dInfo['Report']['Weapon'] = scrub_keys(dInfo['Report']['Weapon'])
    return orig(self, dInfo, *args, **kwargs)


def _recent_level_report(orig, self, dInfo, *args, **kwargs):
    if isinstance(dInfo, dict):
        dInfo = dict(dInfo)
        if 'Weapon' in dInfo:
            dInfo['Weapon'] = scrub_weapon_desc(dInfo['Weapon'])
        if isinstance(dInfo.get('Team'), dict):
            dTeam = {}
            for k, dMember in dInfo['Team'].items():
                if isinstance(dMember, dict) and 'Weapon' in dMember:
                    dMember = dict(dMember)
                    dMember['Weapon'] = scrub_weapon_desc(dMember['Weapon'])
                dTeam[k] = dMember
            dInfo['Team'] = dTeam
    return orig(self, dInfo, *args, **kwargs)


def install():
    _hooks.wrap('container.illustration', 'CWeaponIllustration.UpdateWarData')(_illus_update)
    _hooks.wrap('container.warresultcon', 'CPlayerInfo.LevelReport')(_player_level_report)
    _hooks.wrap('container.warresultcon', 'CSingleWarInfo.DealLevelReport')(_recent_level_report)
