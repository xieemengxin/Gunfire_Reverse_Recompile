# 新增怪物：实例类（cl_wardata.w3001.CWarData.m_MonsterData[SID]）+ 模板类（monsterconfig 的 CMonsterData，按 DataSID 取）。
# 依据与各表的取舍见 modkit/docs/monster_tables.md。游戏模块都在函数里按需导入。
import copy
import types

from . import _tables

# 游戏现有怪物实例 SID 最大 39992、DataSID 最大 4000（含其它战场）。mod 用 40010–49999，DataSID = SID // 10（4001–4999）：
# SID 在网络里 4 字节，DataSID 只在预加载列表里按 2 字节发（上限 65535），模型号沿用 base 的（2 字节）。
SID_MIN = 40010
SID_MAX = 49999
WAR_MODULE = 'cl_wardata.w3001'

# 按 DataSID 建的"成员表"：base 的 DataSID 在里面，新怪物的 DataSID 就跟着加进去（行为沿用 base）
LIST_TABLES = ('g_WeaknessFlawMonster', 'g_ShareFlawCountMonster', 'g_ImmuneExecuteMonster')
GROUP_TABLES = ('g_MonsterFlawRange',)

g_OwnDS = set()      # 本进程里 mod 登记过的 DataSID（游戏只重建了一部分表时，用它认出自己留下的痕迹）


def _a():
    from . import _apply
    return _apply


def data_sid(sid):
    return sid // 10


def _war_class():
    return _a()._game(WAR_MODULE).CWarData


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _check_range(sid):
    if not _is_int(sid) or not (SID_MIN <= sid <= SID_MAX):
        raise ValueError('monster sid %r out of range %d-%d' % (sid, SID_MIN, SID_MAX))


def _check_free(oWar, sid, ds):
    A = _a()
    oOld = oWar.m_MonsterData.get(sid)
    if oOld is not None and not getattr(oOld, A.OURS, False):
        raise ValueError('monster sid %d is already used by the game' % sid)
    for oCls in oWar.m_MonsterData.values():
        if getattr(oCls, 'm_DataSID', None) == ds and not getattr(oCls, A.OURS, False):
            raise ValueError('monster sid %d: data sid %d is already used by the game' % (sid, ds))
    if ds in g_OwnDS:
        return
    if (A._game('cl_platformdata').g_MonsterConfigModule.get(ds) is not None
            or ds in A._platform().g_MonsterConfigModule):
        raise ValueError('monster sid %d: data sid %d is already used by the game' % (sid, ds))


def _body(oAuthor, oBase, skip):
    A = _a()
    dBody = {}
    for k, v in oAuthor.__dict__.items():
        if k in A.SKIP_ATTRS or k in skip:
            continue
        if isinstance(v, dict) and isinstance(getattr(oBase, k, None), dict):
            v = A._merge(getattr(oBase, k), v)
        else:
            v = copy.deepcopy(v)
        dBody[k] = v
    return dBody


def _check_performs(sid, oBaseTpl, dTpl):
    # 与 base 不同的技能必须存在（新增的技能用 @attack 声明）
    oPerform = _a()._game('cl_perform')
    lNew = []
    for sAttr in ('m_PerformList', 'm_AttPerform'):
        if sAttr not in dTpl:
            continue
        oVal = dTpl[sAttr]
        lVal = list(oVal) if isinstance(oVal, (list, tuple)) else [oVal]
        oOld = getattr(oBaseTpl, sAttr, ())
        lOld = list(oOld) if isinstance(oOld, (list, tuple)) else [oOld]
        lNew.extend(x for x in lVal if x not in lOld)
    for iSkill in lNew:
        if oPerform.GetPerformModule(iSkill) is None:
            raise ValueError('monster %d: skill %r not found' % (sid, iSkill))


def build(decl):
    # 校验并建出实例类与模板模块；缓存在声明里。base 的类对象变了（游戏重建过）要重建
    A = _a()
    sid = decl['sid']
    _check_range(sid)
    ds = data_sid(sid)
    oWar = _war_class()
    oBaseInst = oWar.m_MonsterData.get(decl['base'])
    if oBaseInst is None:
        raise ValueError('monster %d: base monster %r not found' % (sid, decl['base']))
    if getattr(oBaseInst, A.OURS, False):
        raise ValueError('monster %d: base %r is itself a mod monster; use a game monster as base' % (sid, decl['base']))
    oBaseTpl = A._game('cl_platformdata').GetMonsterConfig(oBaseInst.m_DataSID)
    if oBaseTpl is None:
        raise ValueError('monster %d: template of base %r (data sid %r) not found' % (sid, decl['base'], oBaseInst.m_DataSID))
    tKey = (id(oBaseInst), id(oBaseTpl))
    if decl.get('built') and decl.get('built_key') == tKey:
        _check_free(oWar, sid, ds)
        return decl['built']
    _check_free(oWar, sid, ds)
    oAuthor = decl['cls']
    oConfig = oAuthor.__dict__.get('Config')
    if oConfig is not None and not isinstance(oConfig, type):
        raise ValueError('monster %d: Config must be a class' % sid)
    dTpl = _body(oConfig, oBaseTpl, ()) if oConfig is not None else {}
    _check_performs(sid, oBaseTpl, dTpl)
    dTpl['m_DataSID'] = ds
    dTpl[A.OURS] = True
    oTplCls = type('CMonsterData', (oBaseTpl,), dTpl)
    sModName = 'cl_platformdata.%s.monsterconfig.c%d' % (A._platform_name(), ds)
    oMod = types.ModuleType(sModName)
    oMod.CMonsterData = oTplCls
    setattr(oMod, A.OURS, True)
    dInst = _body(oAuthor, oBaseInst, ('Config',))
    dInst['m_SID'] = sid
    dInst['m_DataSID'] = ds
    dInst[A.OURS] = True
    sName = A._pick_name(decl['meta'].get('name'))
    if sName is not None:
        dInst['m_Name'] = sName
    oInstCls = type(oAuthor.__name__, (oBaseInst,), dInst)
    decl['built'] = (oInstCls, oTplCls, oMod, oBaseInst.m_DataSID)
    decl['built_key'] = tKey
    return decl['built']


def prepare(decls):
    lSeen = {}
    for dDecl in decls:
        if dDecl['kind'] != 'monster':
            continue
        ds = data_sid(dDecl['sid']) if _is_int(dDecl['sid']) else None
        if ds in lSeen:
            raise ValueError('monster sids %d and %d share data sid %d; each mod monster needs its own sid // 10'
                             % (lSeen[ds], dDecl['sid'], ds))
        lSeen[ds] = dDecl['sid']
        build(dDecl)


def _clone_membership(P, base_ds, ds):
    for sName in LIST_TABLES:
        oCur = getattr(P, sName, None)
        if oCur is not None and base_ds in oCur:
            _tables.add_member(P, sName, ds)
    for sName in GROUP_TABLES:
        oCur = getattr(P, sName, None)
        if not isinstance(oCur, dict) and not hasattr(oCur, 'items'):
            continue
        for k, oGroup in list(oCur.items()):
            if base_ds in oGroup:
                _tables.add_to_group(P, sName, k, ds)


def apply_monster(decl):
    A = _a()
    oInstCls, oTplCls, oMod, iBaseDS = build(decl)
    sid = decl['sid']
    ds = data_sid(sid)
    oWar = _war_class()
    P = A._platform()
    oTop = A._game('cl_platformdata')
    g_OwnDS.add(ds)
    _tables.set_item(oWar, 'm_MonsterData', sid, oInstCls)
    _tables.add_to_group(oWar, 'm_BaseMonsterMap', ds, sid)
    dExclude = getattr(oWar, 'm_MonsterExcludePassive', None)
    if dExclude is not None and decl['base'] in dExclude:
        _tables.set_item(oWar, 'm_MonsterExcludePassive', sid, copy.deepcopy(dExclude[decl['base']]))
    _tables.add_member(P, 'g_MonsterConfigModule', ds)
    _tables.set_item(oTop, 'g_MonsterConfigModule', ds, oMod)
    dClassify = getattr(P, 'g_MonsterAttrClassify', None)
    if dClassify is not None and iBaseDS in dClassify:
        _tables.set_item(P, 'g_MonsterAttrClassify', ds, dClassify[iBaseDS])
    if hasattr(P, 'GetMonsterFlaw'):
        dFlaw = P.GetMonsterFlaw()      # 惰性建表：必须先建出来再加行，否则之后的建表会被"已非空"跳过
        if iBaseDS in dFlaw:
            _tables.set_item(P, 'g_MonsterFlaw', ds, copy.deepcopy(dFlaw[iBaseDS]))
    _clone_membership(P, iBaseDS, ds)


def inspect_monster(sid):
    A = _a()
    oWar = _war_class()
    oCls = oWar.m_MonsterData.get(sid)
    dInfo = {'found': oCls is not None}
    if oCls is None:
        return dInfo
    ds = oCls.m_DataSID
    oTpl = A._game('cl_platformdata').GetMonsterConfig(ds)
    P = A._platform()
    dInfo['class'] = '%s(%s)' % (oCls.__name__, oCls.__mro__[1].__name__)
    dInfo['name'] = oCls.m_Name
    dInfo['data_sid'] = ds
    dInfo['base_monster_map'] = list(oWar.m_BaseMonsterMap.get(ds, []))
    dInfo['config_valid'] = ds in P.g_MonsterConfigModule
    dInfo['template'] = None if oTpl is None else {
        'class': '%s(%s)' % (oTpl.__name__, oTpl.__mro__[1].__module__),
        'shape': getattr(oTpl, 'm_Shape', None),
        'perform_list': list(getattr(oTpl, 'm_PerformList', ())),
        'fight_type': getattr(oTpl, 'm_FightType', None),
    }
    dClassify = getattr(P, 'g_MonsterAttrClassify', {})
    dInfo['attr_classify'] = dClassify.get(ds)
    return dInfo
