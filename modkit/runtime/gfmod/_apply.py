# 各 kind 的声明 -> 游戏表。游戏模块都在函数里按需导入。
import copy
import importlib
import sys
import types

from . import _registry
from . import _tables

SID_MIN = 20000
SID_MAX = 32767
BULLET_TYPES = (4502, 4503, 4504)
SKIP_ATTRS = ('__dict__', '__weakref__', '__qualname__')


def _game(name):
    return importlib.import_module(name)


def _platform_name():
    return 'pc' if _game('cl_platformdata').IsRunPCData() else 'mobile'


def _platform():
    return _game('cl_platformdata.' + _platform_name())


def _pick_name(name):
    if isinstance(name, dict):
        if 'SimpleCN' in name:
            return name['SimpleCN']
        for sKey in sorted(name):
            return name[sKey]
        return None
    return name


def _merge(base, over):
    # 在 base 的深拷贝上用 over 覆盖；两边都是 dict 的键递归合并
    dOut = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(dOut.get(k), dict):
            dOut[k] = _merge(dOut[k], v)
        else:
            dOut[k] = v
    return dOut


def _check_bullet(dComp, sid):
    if isinstance(dComp, dict) and 'Bullet' in dComp:
        iType = dComp['Bullet'].get('BulletType')
        if iType not in BULLET_TYPES:
            raise ValueError('weapon %d: BulletType %r not in %r' % (sid, iType, BULLET_TYPES))


def _build_weapon(decl):
    # 校验并建出新配置类与平台模块；结果缓存在声明里，重复 apply 复用同一对象
    if 'built' in decl:
        return decl['built']
    iSID = decl['sid']
    if not isinstance(iSID, int) or not (SID_MIN <= iSID <= SID_MAX):
        raise ValueError('weapon sid %r out of range %d-%d' % (iSID, SID_MIN, SID_MAX))
    oBase = _game('cl_item').GetItemCls(decl['base'])
    if oBase is None:
        raise ValueError('weapon %d: base item %r not found' % (iSID, decl['base']))
    oAuthor = decl['cls']
    dBody = {}
    for k, v in oAuthor.__dict__.items():
        if k in SKIP_ATTRS:
            continue
        if isinstance(v, dict) and isinstance(getattr(oBase, k, None), dict):
            v = _merge(getattr(oBase, k), v)
        dBody[k] = v
    dBody['m_SID'] = iSID
    sName = _pick_name(decl['meta'].get('name'))
    if sName is not None:
        dBody['m_Name'] = sName
    _check_bullet(dBody.get('m_ComponentAttr', getattr(oBase, 'm_ComponentAttr', None)), iSID)
    oCls = type(oAuthor.__name__, (oBase,), dBody)
    sModName = 'cl_platformdata.%s.weapon.i%d' % (_platform_name(), iSID)
    oMod = types.ModuleType(sModName)
    oMod.CItem = oCls
    decl['built'] = (oCls, oMod)
    return decl['built']


def _init_putdata():
    _game('cl_putdata').Init()


def apply_weapon(decl):
    oCls, oMod = _build_weapon(decl)
    iSID = decl['sid']
    P = _platform()
    _tables.set_item(P, 'g_ItemPath', iSID, 'weapon')
    _tables.add_member(P, 'g_WeaponUnlock', iSID)
    _tables.set_item(P, 'g_WeaponPut', iSID, 1)
    _tables.add_member(P, 'g_WeaponInternalPut', iSID)
    _tables.set_item(P, 'g_WeaponTypeBySID', iSID, oCls.m_Type)
    _tables.add_to_group(P, 'g_WeaponSIDByType', oCls.m_Type, iSID)
    for iTag in getattr(oCls, 'm_ClassifyTag', ()):
        _tables.add_to_group(P, 'g_WeaponClassifyTag', iTag, iSID)
    oItem = _game('cl_item')
    _tables.set_item(oItem, 'g_ItemModule', iSID, oMod)
    sys.modules[oMod.__name__] = oMod
    iPut = _game('cl_commondefines').PUT_WEAPON
    oPut = _game('cl_putdata')
    _tables.rebind_item(oPut, 'g_PutInfo', iPut, P.g_WeaponPut)
    _tables.rebind_item(oPut, 'g_InterTestInfo', iPut, P.g_WeaponInternalPut)
    _registry.add_finalizer('cl_putdata.Init', _init_putdata)


def inspect_weapon(sid):
    # 从游戏自己的查找入口读回一把武器的状态，供启动回报核对
    oCls = _game('cl_item').GetItemCls(sid)
    dInfo = {'found': oCls is not None}
    if oCls is None:
        return dInfo
    dInfo['class'] = '%s(%s)' % (oCls.__name__, oCls.__mro__[1].__module__)
    dInfo['name'] = oCls.m_Name
    dInfo['shape'] = oCls.m_Shape
    dInfo['item_attr'] = dict(oCls.m_ItemAttr)
    dInfo['bullet'] = dict(oCls.m_ComponentAttr.get('Bullet', {}))
    dInfo['put'] = sid in _game('cl_putdata').GetAllPutWeapon()
    dInfo['unlocked'] = sid in _platform().GetUnlockWeapon()
    dInfo['path'] = _platform().GetItemPath(sid)
    return dInfo


HANDLERS = {
    'weapon': apply_weapon,
}
