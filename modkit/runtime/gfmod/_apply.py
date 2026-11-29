# 各 kind 的声明 -> 游戏表。游戏模块都在函数里按需导入。
import copy
import re
import importlib
import sys
import types

from . import _log
from . import _registry
from . import _tables
from . import _monster
from . import _level
from . import _act
from . import _map
from . import _hero
from . import _inscribe
from . import _skill
from . import _mode
from . import _resource
from . import _movediag
from . import _awaken
from . import _passive
from . import _state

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
        if _skill.kind_of(iSkill) == 'active':
            raise ValueError('weapon %d: skill %d (slot %r) is a hero skill (kind="active"); weapon slots need kind="shoot" / "charge" / "continuous"'
                             % (iSID, iSkill, iSlot))
        dAtt[iSlot] = (iSkill,) + tuple(dAtt[iSlot][1:])


# @weapon(template=...) 从模板取的字段：外形 / 类别 / 商店与 AI 相关（不涉及伤害与弹道的数值）
TEMPLATE_FIELDS = ('m_Shape', 'm_Type', 'm_CanDoubleHold', 'm_Quality', 'm_ShopCash', 'm_bCanSell', 'm_AIAccuracyRate', 'm_AIWeaponDam', 'm_ClassifyTag')
# 武器组件：物品 _InitComponent 按 m_ComponentAttr 的字典次序逐个建（cl_item/baseitem.py:196），组件之间有构造期依赖：
# 铭刻组件构造时 ResetInscription -> GetAllInscription -> GetDisableInscription 要 GetComponent('Hold').IsHold()（cominscription.py:1096），
# Hold 必须先建。原版 122 把武器的次序：Enhance, Bullet, Perform, Hold, [Spoolup], Snipe, [Inscription]（115 把六件全有，6 把多 Spoolup，1202 没有 Inscription）
COMPONENT_ORDER = ('Enhance', 'Bullet', 'Perform', 'Hold', 'Spoolup', 'Snipe', 'Inscription')
COMPONENT_DEPENDS = {'Inscription': ('Hold',)}       # 组件 -> 构造时要已经存在的组件
TEMPLATE_REQUIRED = ('Enhance', 'Bullet', 'Perform', 'Hold', 'Snipe', 'Inscription')     # template 武器六件全有（原版主武器的标准件）
TEMPLATE_KEEP = ('Enhance', 'Hold', 'Snipe')         # 取模板的结构（强化 / 手持移速 / 开镜）；Bullet / Perform 从零生成，Inscription 是空的标准件；Spoolup（预热）属于模板的特殊机制，不带
DEFAULT_COMPONENTS = {                               # 模板缺这一件时的缺省（原版 1002 的值）
    'Enhance': {},
    'Hold': {'WarriorAttr': {'MoveSpeed': (0, 0)}, 'HoldAction': None},
    'Snipe': {'IsSupport': 0, 'Shape': 0, 'WarriorAttr': {'MoveSpeed': (0, 0)}, 'ItemAttr': {}, 'SnipeFov': 0, 'SnipeTime': 0},
    'Inscription': {},
}


def check_components(iSID, dComp, required=()):
    """武器组件表的静态自检（所有 mod 武器，登记前）：必需的组件都在、构造期依赖的组件排在前面（物品按字典次序建组件）。
    不过就抛 ValueError（整轮回滚，这个 mod 不生效），不让一把创建时会抛异常的武器进掉落池（武器箱 CreateEquip 抛异常会让整个小游戏初始化失败）。"""
    if not isinstance(dComp, dict):
        raise ValueError('weapon %d: m_ComponentAttr must be a dict' % iSID)
    lKeys = list(dComp)
    for sName in required:
        if sName not in dComp:
            raise ValueError('weapon %d: component %s is missing (a main weapon needs %s)' % (iSID, sName, ', '.join(required)))
    for sName, lNeed in sorted(COMPONENT_DEPENDS.items()):
        if sName not in dComp:
            continue
        for sDep in lNeed:
            if sDep not in dComp or lKeys.index(sDep) > lKeys.index(sName):
                raise ValueError('weapon %d: component %s needs %s to be created before it (component order %s; the game builds components in dict order)'
                                 % (iSID, sName, sDep, lKeys))


def _template_weapon(decl):
    """@weapon(template=...)：配置类从 weapondata.CWeaponData 直接派生（不继承模板的类，模板的特殊机制不会带过来），
    m_ItemAttr = 平台缺省 + stats，m_ComponentAttr 的 Bullet / Perform 由 ammo / fire 生成；外形、类别、Hold / Snipe 组件取模板。"""
    from . import _skillspec as S
    iSID = decl['sid']
    dMeta = decl['meta']
    sWhere = 'weapon %d' % iSID
    if decl.get('base') is not None:
        raise ValueError('%s: base and template cannot be used together (base = modify a copy of a weapon, template = build from scratch)' % sWhere)
    if dMeta.get('skills'):
        raise ValueError('%s: a template weapon declares its slots with fire=, not skills=' % sWhere)
    if dMeta.get('inscribable'):
        raise ValueError('%s: inscribable is not supported on template weapons yet (use base=1202)' % sWhere)
    if _pick_name(dMeta.get('name')) is None:
        raise ValueError('%s: name is required' % sWhere)
    try:
        iTemplate = S.check_template(sWhere, dMeta.get('template'))
        dStats = S.check_stats(sWhere, dMeta.get('stats'))
        dFire = S.check_fire(sWhere, dMeta.get('fire'), _skill.kind_of)
        dAmmo = S.check_ammo(sWhere, dMeta['ammo']) if dMeta.get('ammo') is not None else None
    except S.SpecError as e:
        raise ValueError(str(e))
    oTpl = _game('cl_item').GetItemCls(iTemplate)
    if oTpl is None or getattr(_game('cl_item').g_ItemModule.get(iTemplate), OURS, False):
        raise ValueError('%s: template %r is not a weapon of the game' % (sWhere, iTemplate))
    oPerform = _game('cl_perform')
    dAtt = {}
    for iSlot, d in sorted(dFire.items()):
        if oPerform.GetPerformModule(d['skill']) is None:
            raise ValueError('%s: skill %r (fire slot %r) not found' % (sWhere, d['skill'], iSlot))
        _iCont, iRepeat = S.burst_cd(d['burst_interval'])
        dAtt[iSlot] = (d['skill'], d['burst'], iRepeat, 0)       # (技能, 连发数, 连发间隔, 元素)：同原版 AttPerform
    dTplComp = getattr(oTpl, 'm_ComponentAttr', {}) or {}
    dTplBullet = dTplComp.get('Bullet', {}) or {}
    if dAmmo is None:
        dBullet = copy.deepcopy(dTplBullet)
    else:
        dBullet = {'MaxBullet': dAmmo['clip'], 'FillTime': int(round(dAmmo['reload_time'] * 100)), 'BulletType': dAmmo['type'],
                   'Fill': S.RELOAD_SKILL, 'Chamber': 0, 'DualFill': S.DUAL_RELOAD_SKILL, 'BulletVerticalAcc': 0, 'DelayAutoFillFrame': 0,
                   'FillBulletCnt': 1}
    dMade = {'Bullet': dBullet, 'Perform': {'AttPerform': dAtt}}
    for sComp in TEMPLATE_REQUIRED:
        if sComp in dMade:
            continue
        dMade[sComp] = copy.deepcopy(dTplComp[sComp]) if sComp in TEMPLATE_KEEP and sComp in dTplComp else copy.deepcopy(DEFAULT_COMPONENTS[sComp])
    dComp = dict((k, dMade[k]) for k in COMPONENT_ORDER if k in dMade)       # 原版次序（Hold 在 Inscription 之前）
    oData = None
    for oKlass in oTpl.__mro__:
        if oKlass.__name__ == 'CWeaponData':
            oData = oKlass
            break
    if oData is None:
        raise ValueError('%s: template %r has no weapondata.CWeaponData base' % (sWhere, iTemplate))
    dBody = {}
    for k in TEMPLATE_FIELDS:
        if hasattr(oTpl, k):
            dBody[k] = getattr(oTpl, k)
    dBody.update({'m_SID': iSID, 'm_Name': _pick_name(dMeta.get('name')), 'm_ItemAttr': dStats, 'm_ExtItemAttr': {}, 'm_ComponentAttr': dComp,
                  'm_ElementType': getattr(_game('cl_commondefines'), 'DAM_TYPE_NORMAL', 0), 'm_CBFuncAction': {},
                  'm_GfTemplate': iTemplate})
    if dMeta.get('model') is not None:
        dBody['m_Shape'] = iSID
    oAuthor = decl['cls']
    for k, v in oAuthor.__dict__.items():
        if k in SKIP_ATTRS or k == '__module__':
            continue
        if k in ('m_ItemAttr', 'm_ComponentAttr') and isinstance(v, dict):
            dBody[k] = _merge(dBody[k], v)      # 类体可以再补 / 改（如 Hold 组件的移速）
        else:
            dBody[k] = v
    _inscribe.prepare_body(iSID, dMeta, dBody, oTpl)
    _check_bullet(dBody['m_ComponentAttr'], iSID)
    check_components(iSID, dBody['m_ComponentAttr'], TEMPLATE_REQUIRED)
    oCls = type(oAuthor.__name__, (oData,), dBody)
    sModName = 'cl_platformdata.%s.weapon.i%d' % (_platform_name(), iSID)
    oMod = types.ModuleType(sModName)
    oMod.CItem = oCls
    setattr(oMod, OURS, True)
    _log.write('GFDIAG fire logic template-weapon sid=%d template=%d slots=%s ammo=%s' % (
        iSID, iTemplate, ','.join('%d:%d' % (k, v[0]) for k, v in sorted(dAtt.items())), dBullet.get('BulletType')))
    return oCls, oMod


def _build_weapon(decl):
    # 校验并建出新配置类与平台模块；结果缓存在声明里，重复 apply 复用同一对象。
    # 缓存按 g_Epoch 失效：被修改的原版武器变了（begin_round 里递增），以它为 base 的新类要重建
    if 'built' in decl and decl.get('built_epoch') == g_Epoch:
        return decl['built']
    iSID = decl['sid']
    if not isinstance(iSID, int) or not (SID_MIN <= iSID <= SID_MAX):
        raise ValueError('weapon sid %r out of range %d-%d' % (iSID, SID_MIN, SID_MAX))
    _check_free(iSID)
    if decl['meta'].get('template') is not None:
        decl['built'] = _template_weapon(decl)
        decl['built_epoch'] = g_Epoch
        return decl['built']
    if decl.get('base') is None:
        raise ValueError('weapon %d: needs base= (a copy of a game weapon) or template= (built from scratch)' % iSID)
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
    if decl['meta'].get('model') is not None:
        # 声明了模型目录的武器用自己的外形号（= sid）；客户端按外形号加载模型
        dBody['m_Shape'] = iSID
    sName = _pick_name(decl['meta'].get('name'))
    if sName is not None:
        dBody['m_Name'] = sName
    _inscribe.prepare_body(iSID, decl['meta'], dBody, oBase)
    _check_bullet(dBody.get('m_ComponentAttr', getattr(oBase, 'm_ComponentAttr', None)), iSID)
    check_components(iSID, dBody.get('m_ComponentAttr', getattr(oBase, 'm_ComponentAttr', {})))
    oCls = type(oAuthor.__name__, (oBase,), dBody)
    sModName = 'cl_platformdata.%s.weapon.i%d' % (_platform_name(), iSID)
    oMod = types.ModuleType(sModName)
    oMod.CItem = oCls
    setattr(oMod, OURS, True)
    decl['built'] = (oCls, oMod)
    decl['built_epoch'] = g_Epoch
    return decl['built']


def _init_putdata():
    _game('cl_putdata').Init()


def drops(decl):
    """进不进掉落池（g_WeaponPut / g_WeaponInternalPut；武器箱、商店、按类型掉落都从它取，图鉴 Illus 也与它取交集）：
    写了 drop= 按它；没写时 base 武器进（原有行为），template 武器不进（声明 drop=True 才进）。"""
    oDrop = decl['meta'].get('drop')
    if oDrop is not None and not isinstance(oDrop, bool):
        raise ValueError('weapon %d: drop must be True or False, got %r' % (decl['sid'], oDrop))
    if oDrop is not None:
        return bool(oDrop)
    return decl['meta'].get('template') is None


def apply_weapon(decl):
    oCls, oMod = _build_weapon(decl)
    iSID = decl['sid']
    P = _platform()
    _tables.set_item(P, 'g_ItemPath', iSID, 'weapon')
    _tables.add_member(P, 'g_WeaponUnlock', iSID)
    if drops(decl):
        _tables.set_item(P, 'g_WeaponPut', iSID, 1)
        _tables.add_member(P, 'g_WeaponInternalPut', iSID)
    else:
        _log.write('GFDIAG fire logic weapon-no-drop sid=%d (template weapon without drop=True: not in the drop / chest pools)' % iSID)
    _tables.set_item(P, 'g_WeaponTypeBySID', iSID, oCls.m_Type)
    _tables.add_to_group(P, 'g_WeaponSIDByType', oCls.m_Type, iSID)
    for iTag in getattr(oCls, 'm_ClassifyTag', ()):
        _tables.add_to_group(P, 'g_WeaponClassifyTag', iTag, iSID)
    oItem = _game('cl_item')
    _tables.set_item(oItem, 'g_ItemModule', iSID, oMod)
    sys.modules[oMod.__name__] = oMod
    if oCls.m_Type == _game('cl_commondefines').EQUIP_TYPE_FUNDAMENTALWEAPON and not getattr(oCls, _inscribe.FLAG, False):
        _inscribe.exclude_from_enhance(iSID)      # 不带铭刻的基础武器照 1202 办：强化排除表里加上它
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
    if getattr(oCls, 'm_GfTemplate', None) is not None:
        dInfo['template'] = oCls.m_GfTemplate
        dInfo['att_perform_full'] = {str(k): list(v) for k, v in dAtt.items()}
    if getattr(oCls, _inscribe.FLAG, False):
        dInfo['inscribable'] = {'component': 'Inscription' in oCls.m_ComponentAttr, 'tags': list(getattr(oCls, 'm_ClassifyTag', ())),
                                'start_inscriptions': getattr(oCls, 'm_GfStartInscriptions', None)}
    return dInfo


def _check_perform_free(iSID):
    oPerform = _game('cl_perform')
    oMod = oPerform.g_PerformModule.get(iSID)
    if oMod is not None and not getattr(oMod, OURS, False):
        raise ValueError('attack sid %d is already used by the game' % iSID)
    sPkg = _game('cl_perform.load').g_PerformPath.get(iSID)
    if sPkg is not None and sPkg not in (ATTACK_PKG, _skill.SKILL_PKG):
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


g_AttackKind = {}   # 派生技能 SID -> base 技能所在目录（attack / careerpf / throw ...）


def find_node(cls, number):
    # 派生技能的节点方法里要用同一个技能里的另一个节点类（如 蓄力冲拳的命中节点要启动伤害节点）：
    # cls 是被覆盖的节点类（__module__ 是克隆出来的模块），按节点号在那份模块里找
    oMod = sys.modules.get(cls.__module__)
    if oMod is None:
        raise ValueError('gfmod.node: module %r of %r is not loaded' % (cls.__module__, cls))
    dFound = _find_nodes(oMod, number)
    lCls = list(dFound.values())
    if not lCls:
        raise ValueError('gfmod.node: node %r not found in %s' % (number, cls.__module__))
    return lCls[0]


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
    g_AttackKind[iSID] = oBaseMod.__name__.rsplit('.', 2)[-2] if oBaseMod.__name__.count('.') >= 2 else ''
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
    dInfo['kind'] = g_AttackKind.get(sid, '')
    dNodes = {}
    for oVal in vars(oMod).values():
        if isinstance(oVal, type) and issubclass(oVal, oBaseCartoon) and oVal.__module__ == oMod.__name__:
            bOver = any(b.__module__ == oMod.__name__ and issubclass(b, oBaseCartoon) for b in oVal.__bases__)
            dNodes[str(oVal.m_SID)] = {'class': oVal.__qualname__, 'overridden': bOver}
    dInfo['nodes'] = dNodes
    return dInfo


# ---- 修改现有武器 ----
# 键 (类对象, 属性名) -> 第一次修改前的值（_ABSENT：原本不在类自己的 __dict__ 里，是继承来的）
_ABSENT = object()
g_Saved = {}
g_Epoch = 0   # 被修改的类有变化时递增，使以它们为 base 的新武器重建


def _remember(oCls, sName):
    key = (oCls, sName)
    if key not in g_Saved:
        g_Saved[key] = oCls.__dict__.get(sName, _ABSENT)


def _restore(oOnlyCls=None):
    for key in list(g_Saved):
        oCls, sName = key
        if oOnlyCls is not None and oCls is not oOnlyCls:
            continue
        oVal = g_Saved[key]
        if oVal is _ABSENT:
            if sName in oCls.__dict__:
                _tables.del_attr(oCls, sName)
        else:
            _tables.set_attr(oCls, sName, oVal)


def restore_patches():
    # 把所有补丁改过的属性还原为修改前的值（登记表保留，下一轮照常重放）
    _restore()


def begin_round():
    # 每轮 _registry.apply() 开始时调用：把上一轮所有补丁改过的属性还原，之后按声明顺序重新叠加。
    # 无论本轮还有没有补丁声明都要还原（去掉补丁、游戏重置过类属性两种情形都靠它）
    global g_Epoch
    _act.begin_round()
    _mode.begin_round()
    _resource.begin_round()
    _awaken.begin_round()
    _passive.begin_round()
    _state.begin_round()
    _monster._ai.begin_round()       # 撤掉上一轮登记的怪物 PFAI（本轮的在写表阶段重新登记）
    _movediag.begin_round()
    _skill.g_Active.clear()          # 新的一局：上一局正在放的技能都已不存在
    _level.begin_round()
    _map.begin_round()
    bHad = bool(g_Saved)
    _restore()
    if bHad or _registry.declarations('patch_weapon'):
        g_Epoch += 1


def apply_patch_weapon(decl):
    iSID = decl['sid']
    oItem = _game('cl_item')
    oCls = oItem.GetItemCls(iSID)
    if oCls is None:
        raise ValueError('patch_weapon: weapon sid %r not found' % (iSID,))
    oMod = oItem.g_ItemModule.get(iSID)
    if oMod is not None and getattr(oMod, OURS, False):
        raise ValueError('patch_weapon: sid %r is a weapon added by a mod; only the game\'s own '
                         'weapons can be patched, write changes directly in the new weapon\'s declaration' % (iSID,))
    # 先在暂存区算出全部新值并校验，通过后才动类
    dNew = {}
    for k, v in decl['cls'].__dict__.items():
        if k in SKIP_ATTRS or (k.startswith('__') and k.endswith('__')):
            continue
        oCur = getattr(oCls, k, None)
        if isinstance(v, dict) and isinstance(oCur, dict):
            v = _merge(oCur, v)
        else:
            v = copy.deepcopy(v)
        dNew[k] = v
    dSkills = decl['meta'].get('skills')
    if dSkills:
        dComp = copy.deepcopy(dNew.get('m_ComponentAttr', getattr(oCls, 'm_ComponentAttr', None)))
        _set_att_skills(iSID, dComp, dSkills)
        dNew['m_ComponentAttr'] = dComp
    sName = _pick_name(decl['meta'].get('name'))
    if sName is not None:
        dNew['m_Name'] = sName
    for k, v in dNew.items():
        _remember(oCls, k)
        _tables.set_attr(oCls, k, v)
    try:
        _check_bullet(getattr(oCls, 'm_ComponentAttr', None), iSID)
    except ValueError:
        _restore(oCls)
        raise


def inspect_patch(sid):
    oCls = _game('cl_item').GetItemCls(sid)
    dInfo = {'found': oCls is not None}
    if oCls is None:
        return dInfo
    dInfo['name'] = oCls.m_Name
    dInfo['patched_attrs'] = sorted(set(k[1] for k in g_Saved if k[0] is oCls))
    dAtt = getattr(oCls, 'm_ComponentAttr', {}).get('Perform', {}).get('AttPerform', {})
    dInfo['att_perform'] = {str(k): v[0] for k, v in dAtt.items()}
    return dInfo


# 先应用的在前：武器引用技能，所以 attack 最前。
# patch_weapon 在 weapon 之前：以被修改的原版武器为 base 的新武器，继承的是修改后的结果
# （_build_weapon 在建类时就把 base 的 dict 合并进去，必须晚于补丁）。
KIND_ORDER = ['attack', 'skill', 'state', 'passive', 'mode', 'patch_weapon', 'weapon', 'resource', 'grade', 'hero', 'awaken', 'monster', 'game_map', 'level']
# 允许同一 (kind, sid) 多次声明的 kind（多个 mod / 同一 mod 多次），按声明顺序依次应用
REPEATABLE_KINDS = frozenset(['patch_weapon'])

HANDLERS = {
    'attack': apply_attack,
    'skill': _skill.apply_skill,
    'mode': _mode.apply_mode,
    'resource': _resource.apply_resource,
    'patch_weapon': apply_patch_weapon,
    'weapon': apply_weapon,
    'hero': _hero.apply_hero,
    'awaken': _awaken.apply_awaken,
    'passive': _passive.apply_passive,
    'state': _state.apply_state,
    'grade': _awaken.apply_grade,
    'monster': _monster.apply_monster,
    'game_map': _map.apply_map,
    'level': _level.apply_level,
    'act': _act.apply_act,
}


def prepare(decls):
    # 英雄、怪物与关卡：先全部校验并建好，之后才开始写表
    try:
        _resource.prepare(decls)  # 先于技能：技能的 cost 要查资源
        _mode.prepare(decls)      # 先于技能：形态决定哪些技能只能在形态内放（生成 CanUse）
        _skill.prepare(decls)     # 先于英雄：英雄的 extra_skills 只能引用 @skill
        _state.prepare(decls)
        _passive.prepare(decls)   # 先于英雄：@hero(passives=) 只能引用 @passive
        _hero.prepare(decls)
        _awaken.prepare(decls)    # 后于英雄：觉醒 / 等级被动要查英雄是不是本轮的 mod 英雄
        _monster.prepare(decls)
        _map.prepare(decls)       # 先于关卡：关卡要查 mod 地图
        _level.prepare(decls)
        _act.prepare(decls)
    except BaseException:
        _map.begin_round()        # 校验没过：还没写任何表，只清本模块里已经建好的东西
        raise


def rollback_round():
    _level.rollback_round()
    _act.rollback_round()
    _map.rollback_round()


def after_rollback():
    # 表与登记表已回到上一轮结束时：不经 _tables 的副作用按登记表重新同步（地图资源包表由 install_resources 整体写，出错时可能停在原表）
    try:
        _map.install_resources(True)        # 资源包表 = 原表 + 登记表里的地图（上一轮的）；失败的这一轮可能已经写过它
    except Exception:
        _log.write('GFDIAG round resync-error map resources')
