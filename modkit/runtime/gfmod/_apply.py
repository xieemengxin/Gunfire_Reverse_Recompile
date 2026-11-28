# 各 kind 的声明 -> 游戏表。游戏模块都在函数里按需导入。
import copy
import re
import importlib
import sys
import types

from . import _registry
from . import _tables

# 客户端用写死的范围判断一个 ID 是不是武器（WeaponDefine.IsWeapon: 1001 <= id <= 1999），
# 掉落物模型、武器信息面板都依赖它，所以 mod 武器只能用这个范围里游戏没占用的 ID。
SID_MIN = 1001
SID_MAX = 1999
OURS = '_gfmod'
BULLET_TYPES = (4502, 4503, 4504)
ATTACK_SID_MIN = 9000
ATTACK_SID_MAX = 9999
ATTACK_PKG = 'gfmods_gen.attack'
NODE_RE = re.compile(r'^Node(\d+)$')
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


def _check_free(iSID):
    # 这个 ID 不能已经是游戏自己的物品（游戏更新后新增的武器也可能占掉以前空着的 ID）
    oMod = _game('cl_item').g_ItemModule.get(iSID)
    if oMod is not None and getattr(oMod, OURS, False):
        return
    if oMod is not None or _platform().GetItemPath(iSID):
        raise ValueError('weapon sid %d is already used by the game' % iSID)


def _set_att_skills(iSID, dComp, dSkills):
    try:
        dAtt = dComp['Perform']['AttPerform']
    except (KeyError, TypeError):
        raise ValueError('weapon %d: base has no Perform.AttPerform' % iSID)
    oPerform = _game('cl_perform')
    for iSlot, dCfg in dSkills.items():
        if iSlot not in dAtt:
            raise ValueError('weapon %d: skill slot %r does not exist in AttPerform' % (iSID, iSlot))
        iSkill = dCfg.get('skill') if isinstance(dCfg, dict) else None
        if oPerform.GetPerformModule(iSkill) is None:
            raise ValueError('weapon %d: skill %r (slot %r) not found' % (iSID, iSkill, iSlot))
        dAtt[iSlot] = (iSkill,) + tuple(dAtt[iSlot][1:])


def _build_weapon(decl):
    # 校验并建出新配置类与平台模块；结果缓存在声明里，重复 apply 复用同一对象
    if 'built' in decl:
        return decl['built']
    iSID = decl['sid']
    if not isinstance(iSID, int) or not (SID_MIN <= iSID <= SID_MAX):
        raise ValueError('weapon sid %r out of range %d-%d' % (iSID, SID_MIN, SID_MAX))
    _check_free(iSID)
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
    dSkills = decl['meta'].get('skills')
    if dSkills:
        # 合并结果可能仍是 base 的同一个对象，先深拷贝再改
        dComp = copy.deepcopy(dBody.get('m_ComponentAttr', getattr(oBase, 'm_ComponentAttr', None)))
        _set_att_skills(iSID, dComp, dSkills)
        dBody['m_ComponentAttr'] = dComp
    dBody['m_SID'] = iSID
    dLook = decl['meta'].get('look')
    if dLook and dLook.get('textures'):
        # 换了贴图的武器用自己的外形号，客户端按外形号加载模型时才能和 base 区分开
        dBody['m_Shape'] = iSID
    sName = _pick_name(decl['meta'].get('name'))
    if sName is not None:
        dBody['m_Name'] = sName
    _check_bullet(dBody.get('m_ComponentAttr', getattr(oBase, 'm_ComponentAttr', None)), iSID)
    oCls = type(oAuthor.__name__, (oBase,), dBody)
    sModName = 'cl_platformdata.%s.weapon.i%d' % (_platform_name(), iSID)
    oMod = types.ModuleType(sModName)
    oMod.CItem = oCls
    setattr(oMod, OURS, True)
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
    dAtt = oCls.m_ComponentAttr.get('Perform', {}).get('AttPerform', {})
    dInfo['att_perform'] = {str(k): v[0] for k, v in dAtt.items()}
    return dInfo


def _check_perform_free(iSID):
    oPerform = _game('cl_perform')
    oMod = oPerform.g_PerformModule.get(iSID)
    if oMod is not None and not getattr(oMod, OURS, False):
        raise ValueError('attack sid %d is already used by the game' % iSID)
    sPkg = _game('cl_perform.load').g_PerformPath.get(iSID)
    if sPkg is not None and sPkg != ATTACK_PKG:
        raise ValueError('attack sid %d is already used by the game' % iSID)
    if _platform().GetPerformPath(iSID):
        raise ValueError('attack sid %d is already used by the game' % iSID)


def _ensure_pkg(sName):
    oPkg = sys.modules.get(sName)
    if oPkg is None:
        oPkg = types.ModuleType(sName)
        oPkg.__path__ = []
        sys.modules[sName] = oPkg
        if '.' in sName:
            sParent, sChild = sName.rsplit('.', 1)
            setattr(sys.modules[sParent], sChild, oPkg)
    return oPkg


def _clone_module(oBase, sName):
    oLoader = getattr(getattr(oBase, '__spec__', None), 'loader', None)
    oCode = oLoader.get_code(oBase.__name__) if oLoader is not None else None
    if oCode is None:
        raise ValueError('attack: cannot get code object of module %s' % oBase.__name__)
    oMod = types.ModuleType(sName)
    oMod.__package__ = oBase.__package__
    if getattr(oBase, '__file__', None):
        oMod.__file__ = oBase.__file__
    exec(oCode, oMod.__dict__)
    return oMod


def _find_nodes(oMod, iNode):
    # 新模块里 m_SID == iNode 的节点类：{全局名: 类}
    oBaseCartoon = _game('cl_perform.cartoon.mobject').CBaseCartoon
    dFound = {}
    for sKey, oVal in list(vars(oMod).items()):
        if (isinstance(oVal, type) and issubclass(oVal, oBaseCartoon)
                and oVal.__module__ == oMod.__name__ and oVal.m_SID == iNode):
            dFound[sKey] = oVal
    return dFound


def _build_attack(decl):
    if 'built' in decl:
        return decl['built']
    iSID = decl['sid']
    if isinstance(iSID, bool) or not isinstance(iSID, int) or not (ATTACK_SID_MIN <= iSID <= ATTACK_SID_MAX):
        raise ValueError('attack sid %r out of range %d-%d' % (iSID, ATTACK_SID_MIN, ATTACK_SID_MAX))
    _check_perform_free(iSID)
    oPerform = _game('cl_perform')
    if oPerform.GetPerformModule(decl['base']) is None:
        raise ValueError('attack %d: base skill %r not found' % (iSID, decl['base']))
    oBaseMod = oPerform.g_PerformModule[decl['base']]
    sName = '%s.p%d' % (ATTACK_PKG, iSID)
    oMod = _clone_module(oBaseMod, sName)
    dNodes = {}
    dPerform = {}
    for k, v in decl['cls'].__dict__.items():
        if k in SKIP_ATTRS:
            continue
        oMatch = NODE_RE.match(k)
        if oMatch:
            dNodes[int(oMatch.group(1))] = v
        else:
            dPerform[k] = v
    for iNode, oInner in dNodes.items():
        dFound = _find_nodes(oMod, iNode)
        if not dFound:
            raise ValueError('attack %d: node %d not found in base skill %r' % (iSID, iNode, decl['base']))
        if len(set(id(c) for c in dFound.values())) > 1:
            raise ValueError('attack %d: node %d is ambiguous in base skill %r' % (iSID, iNode, decl['base']))
        dBody = {k: v for k, v in oInner.__dict__.items() if k not in SKIP_ATTRS}
        dBody['__module__'] = sName
        oOrig = list(dFound.values())[0]
        oNew = type(oOrig.__name__, (oOrig,), dBody)
        for sKey in dFound:
            setattr(oMod, sKey, oNew)
    oOrigPerform = oMod.CPerform
    dBody = {}
    for k, v in dPerform.items():
        if isinstance(v, dict) and isinstance(getattr(oOrigPerform, k, None), dict):
            v = _merge(getattr(oOrigPerform, k), v)
        dBody[k] = v
    dBody['__module__'] = sName
    dBody['m_SID'] = iSID
    sPerfName = _pick_name(decl['meta'].get('name'))
    if sPerfName is not None:
        dBody['m_Name'] = sPerfName
    oMod.CPerform = type('CPerform', (oOrigPerform,), dBody)
    setattr(oMod, OURS, True)
    decl['built'] = oMod
    return oMod


def apply_attack(decl):
    oMod = _build_attack(decl)
    iSID = decl['sid']
    _ensure_pkg('gfmods_gen')
    _ensure_pkg(ATTACK_PKG)
    sys.modules[oMod.__name__] = oMod
    setattr(sys.modules[ATTACK_PKG], 'p%d' % iSID, oMod)
    _tables.set_item(_game('cl_perform'), 'g_PerformModule', iSID, oMod)
    _tables.set_item(_game('cl_perform.load'), 'g_PerformPath', iSID, ATTACK_PKG)


def inspect_attack(sid):
    oCls = _game('cl_perform').GetPerformModule(sid)
    dInfo = {'found': oCls is not None}
    if oCls is None:
        return dInfo
    oMod = _game('cl_perform').g_PerformModule[sid]
    oBaseCartoon = _game('cl_perform.cartoon.mobject').CBaseCartoon
    dInfo['module'] = oMod.__name__
    dInfo['name'] = oCls.m_Name
    dInfo['base_class'] = oCls.__mro__[1].__module__
    dNodes = {}
    for oVal in vars(oMod).values():
        if isinstance(oVal, type) and issubclass(oVal, oBaseCartoon) and oVal.__module__ == oMod.__name__:
            bOver = any(b.__module__ == oMod.__name__ and issubclass(b, oBaseCartoon) for b in oVal.__bases__)
            dNodes[str(oVal.m_SID)] = {'class': oVal.__qualname__, 'overridden': bOver}
    dInfo['nodes'] = dNodes
    return dInfo


KIND_ORDER = ['attack', 'weapon']   # 先应用的在前：武器引用技能

HANDLERS = {
    'attack': apply_attack,
    'weapon': apply_weapon,
}
