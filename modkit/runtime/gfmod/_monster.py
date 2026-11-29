# 新增怪物：实例类（cl_wardata.w3001.CWarData.m_MonsterData[SID]）。
# 依据与各表的取舍见 modkit/docs/monster_tables.md。游戏模块都在函数里按需导入。
#
# 设计：新怪物永远沿用 base 的 DataSID（实例类的 m_DataSID 不变）——游戏里大量"按怪物种类"的规则都以 oMonster.m_DataSID 为键
# （怪物遗物 / 词条限定与排除、属性分类、破绽、被动、事件条件……），沿用 base 的 DataSID 它们就自然与 base 一致，不需要逐表同步。
# 作者写了嵌套类 Config（要改模板层）时，新怪物带一份自己的模板：实例类覆盖读模板的三个类方法
# （InitBaseData / GetCreateDelayFrame / GetCreateEffect），不登记新的 DataSID，也不碰按 DataSID 的任何表。
import copy
import io
import json
import os

from . import _registry
from . import _tables

SID_MIN = 40010
SID_MAX = 49999
WAR_MODULE = 'cl_wardata.w3001'
# 自带模型的怪物：模型号 = SID + MODEL_OFFSET（固定映射，作者不用也不能自己填）。SID 40010–49999 -> 模型号 50010–59999：
# 两字节装得下（网络里模型号 2 字节）；游戏的 modeldata / cl_modeldefine 最大只到 7065；SID 全局唯一所以模型号也不会撞。
MODEL_OFFSET = 10000
MODEL_DEFINE = 'cl_modeldefine'

# resdata.CMonsterData.InitBaseData 从模板抄到实例类上的全部属性（CL/cl_resmgr/resdata.py:194-217）
TEMPLATE_ATTRS = ('m_Shape', 'm_FightType', 'm_AttPerform', 'm_PerformList', 'm_Betree', 'm_BetreeMap', 'm_DefaultPhase',
                  'm_PhasePF', 'm_PhaseHitPartToType', 'm_AttrPlusPF', 'm_DefendTrend', 'm_AIConfig', 'm_CombatForce',
                  'm_BornActionInfo', 'm_AccuracyFactor', 'm_MissingDisType', 'm_CreateDelayFrame', 'm_CreateEffect',
                  'm_DodgeCDTime', 'm_BanPF', 'm_SurvivorAttrPlus', 'm_SurvivorBanPF', 'm_ExtraAIArgs')


g_Models = set()     # 本模块登记过的模型号（重复 apply 时认得出是自己的）


def _a():
    from . import _apply
    return _apply


def _war_class():
    return _a()._game(WAR_MODULE).CWarData


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def model_number(sid):
    return sid + MODEL_OFFSET


def _model_define():
    return _a()._game(MODEL_DEFINE)


def _motion_from_client_json(sDir, iSID):
    try:
        with io.open(os.path.join(sDir, 'client.json'), 'r', encoding='utf-8') as f:
            dDoc = json.loads(f.read())
    except (IOError, OSError, ValueError):
        return None
    lMonsters = dDoc.get('monsters') if isinstance(dDoc, dict) else None
    for dItem in lMonsters if isinstance(lMonsters, list) else ():
        if isinstance(dItem, dict) and dItem.get('sid') == iSID:
            dModel = dItem.get('model')
            iMotion = dModel.get('motion') if isinstance(dModel, dict) else None
            return iMotion if _is_int(iMotion) else None
    return None


def _read_motion(decl):
    # 模型目录的 model.json 里的 motion：动作 / 骨架沿用哪个原版模型号（逻辑层的碰撞胶囊、寻路半径等也沿用它的定义）
    sMod, sRel = decl['mod_id'], decl['meta'].get('model')
    sDir = _registry.mod_dir(sMod)
    if not sDir:
        raise ValueError('monster %d: mod %r has no directory in the session, cannot read the model %r' % (decl['sid'], sMod, sRel))
    if not isinstance(sRel, str) or not sRel or os.path.isabs(sRel):
        raise ValueError('monster %d: model must be a relative directory path, got %r' % (decl['sid'], sRel))
    sNorm = os.path.normpath(sRel)
    if sNorm == '..' or sNorm.startswith('..' + os.sep) or sNorm == '.':
        raise ValueError('monster %d: model path escapes the mod directory: %r' % (decl['sid'], sRel))
    # 打包产物里不带 model.json（只带改过的资源），但 client.json 的 monsters 项里有 model.motion；先读它。
    # 没有 client.json（直接从源码目录跑）时再读模型目录里的 model.json。
    iFromClient = _motion_from_client_json(sDir, decl['sid'])
    if iFromClient is not None:
        return iFromClient
    sFile = os.path.join(sDir, sNorm, 'model.json')
    try:
        with io.open(sFile, 'r', encoding='utf-8') as f:
            dDoc = json.loads(f.read())
    except (IOError, OSError, ValueError) as e:
        raise ValueError('monster %d: cannot read %s: %s' % (decl['sid'], sFile, e))
    iMotion = dDoc.get('motion') if isinstance(dDoc, dict) else None
    if not _is_int(iMotion):
        raise ValueError('monster %d: %s has no integer "motion"' % (decl['sid'], sFile))
    return iMotion


def _check_range(sid):
    if not _is_int(sid) or not (SID_MIN <= sid <= SID_MAX):
        raise ValueError('monster sid %r out of range %d-%d' % (sid, SID_MIN, SID_MAX))


def _check_free(oWar, sid):
    oOld = oWar.m_MonsterData.get(sid)
    if oOld is not None and not getattr(oOld, _a().OURS, False):
        raise ValueError('monster sid %d is already used by the game' % sid)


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


def _template_methods(oTplCls):
    # 实例类读"自己的模板"：与 resdata 里的同名类方法等价，只是模板换成这份
    def InitBaseData(cls):
        for sAttr in TEMPLATE_ATTRS:
            if hasattr(oTplCls, sAttr):
                setattr(cls, sAttr, getattr(oTplCls, sAttr))

    def GetCreateDelayFrame(cls):
        return oTplCls.m_CreateDelayFrame

    def GetCreateEffect(cls):
        return oTplCls.m_CreateEffect
    return {'InitBaseData': classmethod(InitBaseData), 'GetCreateDelayFrame': classmethod(GetCreateDelayFrame),
            'GetCreateEffect': classmethod(GetCreateEffect)}


def build(decl):
    # 校验并建出实例类（带 Config 或 model 时还有私有模板类）；缓存在声明里。base 的类对象变了（游戏重建过）要重建
    A = _a()
    sid = decl['sid']
    _check_range(sid)
    oWar = _war_class()
    oBaseInst = oWar.m_MonsterData.get(decl['base'])
    if oBaseInst is None:
        raise ValueError('monster %d: base monster %r not found' % (sid, decl['base']))
    if getattr(oBaseInst, A.OURS, False):
        raise ValueError('monster %d: base %r is itself a mod monster; use a game monster as base' % (sid, decl['base']))
    oAuthor = decl['cls']
    oConfig = oAuthor.__dict__.get('Config')
    if oConfig is not None and not isinstance(oConfig, type):
        raise ValueError('monster %d: Config must be a class' % sid)
    bModel = bool(decl['meta'].get('model'))
    if bModel and oConfig is not None and 'm_Shape' in oConfig.__dict__:
        raise ValueError('monster %d: model and Config.m_Shape cannot be used together (a model has its own model number)' % sid)
    iShape = iMotion = None
    if bModel:
        iShape = model_number(sid)
        iMotion = _read_motion(decl)
        dDefine = _model_define().g_ModelDefine
        if iMotion not in dDefine:
            raise ValueError('monster %d: model motion %r is not a game model number (no definition in cl_modeldefine)' % (sid, iMotion))
        if iShape in dDefine and iShape not in g_Models:
            raise ValueError('monster %d: model number %d is already used by the game' % (sid, iShape))
    oBaseTpl = None
    if oConfig is not None or bModel:
        oBaseTpl = A._game('cl_platformdata').GetMonsterConfig(oBaseInst.m_DataSID)
        if oBaseTpl is None:
            raise ValueError('monster %d: template of base %r (data sid %r) not found'
                             % (sid, decl['base'], oBaseInst.m_DataSID))
    tKey = (id(oBaseInst), id(oBaseTpl), iShape, iMotion)
    _check_free(oWar, sid)
    if decl.get('built') and decl.get('built_key') == tKey:
        return decl['built']
    oTplCls = None
    if oConfig is not None or bModel:
        dTpl = _body(oConfig, oBaseTpl, ()) if oConfig is not None else {}
        _check_performs(sid, oBaseTpl, dTpl)
        if bModel:
            dTpl['m_Shape'] = iShape
        dTpl[A.OURS] = True
        oTplCls = type('CMonsterData', (oBaseTpl,), dTpl)
    dInst = _body(oAuthor, oBaseInst, ('Config',))
    if 'm_DataSID' in dInst and dInst['m_DataSID'] != oBaseInst.m_DataSID:
        raise ValueError('monster %d: m_DataSID cannot be changed (a mod monster always shares its base\'s kind id)' % sid)
    dInst['m_SID'] = sid
    dInst[A.OURS] = True
    sName = A._pick_name(decl['meta'].get('name'))
    if sName is not None:
        dInst['m_Name'] = sName
    if oTplCls is not None:
        dInst.update(_template_methods(oTplCls))
    oInstCls = type(oAuthor.__name__, (oBaseInst,), dInst)
    decl['built'] = (oInstCls, oTplCls)
    decl['model_info'] = (iShape, iMotion) if bModel else None
    decl['built_key'] = tKey
    return decl['built']


def prepare(decls):
    for dDecl in decls:
        if dDecl['kind'] == 'monster':
            build(dDecl)


def apply_monster(decl):
    oInstCls, _ = build(decl)
    sid = decl['sid']
    oWar = _war_class()
    _tables.set_item(oWar, 'm_MonsterData', sid, oInstCls)
    if decl.get('model_info'):
        # 新模型号沿用 motion 的 cl_modeldefine 定义（碰撞胶囊 Physx、寻路半径 NavMesh、跳跃 Jump 等按模型号取的数据）
        iShape, iMotion = decl['model_info']
        oDefine = _model_define()
        _tables.set_item(oDefine, 'g_ModelDefine', iShape, copy.deepcopy(oDefine.g_ModelDefine[iMotion]))
        g_Models.add(iShape)
    # m_BaseMonsterMap[DataSID] 不加：线路没写 MonsterSID 时按 BaseSID 取它的第一项（linenewmonsterctrl.py:234），
    # 加了会让新怪物顶替原版怪物出现在所有原版关卡里
    dExclude = getattr(oWar, 'm_MonsterExcludePassive', None)
    if dExclude is not None and decl['base'] in dExclude:
        _tables.set_item(oWar, 'm_MonsterExcludePassive', sid, copy.deepcopy(dExclude[decl['base']]))


def inspect_monster(sid):
    A = _a()
    oWar = _war_class()
    oCls = oWar.m_MonsterData.get(sid)
    dInfo = {'found': oCls is not None}
    if oCls is None:
        return dInfo
    oCls.InitBaseData()
    dInfo['class'] = '%s(%s)' % (oCls.__name__, oCls.__mro__[1].__name__)
    dInfo['name'] = oCls.m_Name
    dInfo['data_sid'] = oCls.m_DataSID
    dInfo['own_template'] = 'InitBaseData' in oCls.__dict__
    dInfo['in_base_monster_map'] = sid in oWar.m_BaseMonsterMap.get(oCls.m_DataSID, [])
    dInfo['shape'] = getattr(oCls, 'm_Shape', None)
    oDefine = _model_define().g_ModelDefine
    dInfo['model_defined'] = dInfo['shape'] in oDefine
    dInfo['perform_list'] = list(getattr(oCls, 'm_PerformList', ()))
    return dInfo
