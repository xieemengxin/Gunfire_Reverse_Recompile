# 新增怪物：实例类（cl_wardata.w3001.CWarData.m_MonsterData[SID]）。
# 依据与各表的取舍见 modkit/docs/monster_tables.md。游戏模块都在函数里按需导入。
#
# 设计：新怪物永远沿用 base 的 DataSID（实例类的 m_DataSID 不变）——游戏里大量"按怪物种类"的规则都以 oMonster.m_DataSID 为键
# （怪物遗物 / 词条限定与排除、属性分类、破绽、被动、事件条件……），沿用 base 的 DataSID 它们就自然与 base 一致，不需要逐表同步。
# 作者写了嵌套类 Config（要改模板层）时，新怪物带一份自己的模板：实例类覆盖读模板的三个类方法
# （InitBaseData / GetCreateDelayFrame / GetCreateEffect），不登记新的 DataSID，也不碰按 DataSID 的任何表。
#
# 全新种类 @monster(sid, skeleton=<原版怪物 SID>, attrs=, elite=, scale=, exp=, passives=) + 嵌套类 AI(ai.Brain)（见 _ai.py）：
#   * 只借骨架的模型 / 动画与"种类"（DataSID = 骨架的 m_DataSID：破绽 / 弱点、客户端 monsterconfig_16 行、词条规则都按 DataSID，沿用骨架的）。
#   * 实例类从 cl_resmgr.resdata.CMonsterData 派生（不从骨架的实例类派生：会继承它的 m_ExtraPerform 等按 SID 的配置）。
#     m_BaseAttrInfo = {1: 骨架第一个周目的属性 + g_MonsterAttr（cl_formula.py:414）里缺的键补 0 + attrs}；attrs 是内部单位（HP / 护甲 / 护盾 = 面板 × 100）。
#     m_EndlessAttr（无尽模式整张代替 m_BaseAttrInfo，resdata.py:139）= 骨架的 + attrs；m_DemonAttr（妖化时叠在基础属性上，:145-150）= 骨架的去掉 attrs 里的键
#     ——声明的 attrs 在三张表里都是最终值，其余键随骨架。m_Reward 抄骨架的，exp= 改每个周目的物品 101（VIRTUAL_ITEM_EXP）。类体里的同名属性最后覆盖。
#   * 私有模板从 monsterconfigdata.CMonsterData 派生（GetMonsterConfig 返回的类的基类；它没有 m_BanPF / m_ExtraAIArgs 等，所以 TEMPLATE_ATTRS 全部显式给出）：
#     m_PerformList = 招式技能（除 m_AttPerform）+ passives + 体型被动；m_AttPerform = 第一个招式的技能；m_FightType = 骨架的分类位 + elite 决定精英 / 普通位
#     （cs_fight.py:78-81）；m_Betree = AI.tree 或骨架的；m_BetreeMap = {'Default': {0: 树}, 'Common': {}}（GetMonsterBetree 直接下标取两个键，resdata.py:229-237）；
#     m_AIConfig 沿用骨架的 (组队, 周目) 键、每个都写 PFAI；m_ExtraAIArgs = 骨架的 + PFAI + keep_distance + sense；m_PhasePF = 阶段被动、m_DefaultPhase = 1；
#     m_PhaseHitPartToType = {}（骨架的按它自己的阶段）；m_BanPF（词条黑名单，不是技能）/ m_AttrPlusPF / m_BornActionInfo / m_MissingDisType 等抄骨架的。
import copy
import io
import json
import os

from . import _ai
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


# 全新种类从骨架实例类抄的（与模型 / 动作相关的移动倍率、特殊血量）；m_ExtraPerform 等按 SID 的配置不抄
SKELETON_INST_ATTRS = ('m_RunSpeedUpMul', 'm_SprintSpeedUpMul', 'm_SpecialMHP', 'm_NormalMonster', 'm_SurvivorGSCash', 'm_Side')
# 全新种类从骨架模板抄的（其余 TEMPLATE_ATTRS 由声明生成）
SKELETON_TPL_COPY = ('m_AttrPlusPF', 'm_DefendTrend', 'm_CombatForce', 'm_BornActionInfo', 'm_AccuracyFactor', 'm_MissingDisType',
                     'm_CreateDelayFrame', 'm_CreateEffect', 'm_DodgeCDTime', 'm_BanPF', 'm_SurvivorAttrPlus', 'm_SurvivorBanPF')
SKELETON_ONLY = ('attrs', 'elite', 'scale', 'exp')       # 只有全新种类能写的 @monster 参数
SCALE_RANGE = (0.1, 10.0)
EXP_ITEM = 101               # VIRTUAL_ITEM_EXP（cl_cscommondef/cs_virtualitem.py:100）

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
    # 与 base 不同的技能必须存在（新增的技能用 @skill(host="monster") 声明）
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


def _passive_sids(sid, lPassives):
    # @monster(passives=[…])：只能是 @passive 声明的被动（与 @hero(passives=) 同一规则），进模板的 m_PerformList（InitPerform 逐个 AddPerform 并启用）
    if lPassives is None:
        return ()
    if not isinstance(lPassives, (list, tuple)):
        raise ValueError('monster %d: passives must be a list of @passive sids' % sid)
    from . import _passive
    lOut = []
    for iSid in lPassives:
        if not _is_int(iSid) or _passive.find_decl(iSid) is None:
            raise ValueError('monster %d: passive %r is not declared with @passive' % (sid, iSid))
        if iSid not in lOut:
            lOut.append(iSid)
    return tuple(lOut)


def _model_info(decl, oConfig=None):
    sid = decl['sid']
    if not decl['meta'].get('model'):
        return None, None
    if oConfig is not None and 'm_Shape' in oConfig.__dict__:
        raise ValueError('monster %d: model and Config.m_Shape cannot be used together (a model has its own model number)' % sid)
    iShape = model_number(sid)
    iMotion = _read_motion(decl)
    dDefine = _model_define().g_ModelDefine
    if iMotion not in dDefine:
        raise ValueError('monster %d: model motion %r is not a game model number (no definition in cl_modeldefine)' % (sid, iMotion))
    if iShape in dDefine and iShape not in g_Models:
        raise ValueError('monster %d: model number %d is already used by the game' % (sid, iShape))
    return iShape, iMotion


def build(decl):
    # 校验并建出实例类（带 Config 或 model 时还有私有模板类）；缓存在声明里。base 的类对象变了（游戏重建过）要重建
    if decl['meta'].get('skeleton') is not None:
        return _build_skeleton(decl)
    A = _a()
    sid = decl['sid']
    _check_range(sid)
    if decl.get('base') is None:
        raise ValueError('monster %d: needs base= (a variant of a game monster) or skeleton= (a brand-new kind on a game monster\'s model)' % sid)
    for sKey in SKELETON_ONLY:
        if decl['meta'].get(sKey) is not None:
            raise ValueError('monster %d: %s= is only for skeleton= monsters (a base= variant overrides the class body / Config)' % (sid, sKey))
    if 'AI' in decl['cls'].__dict__:
        raise ValueError('monster %d: class AI is only for skeleton= monsters (a base= variant keeps its base\'s AI; change it with Config)' % sid)
    lPassives = _passive_sids(sid, decl['meta'].get('passives'))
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
    iShape, iMotion = _model_info(decl, oConfig)
    bOwnTpl = oConfig is not None or bModel or bool(lPassives)
    oBaseTpl = None
    if bOwnTpl:
        oBaseTpl = A._game('cl_platformdata').GetMonsterConfig(oBaseInst.m_DataSID)
        if oBaseTpl is None:
            raise ValueError('monster %d: template of base %r (data sid %r) not found'
                             % (sid, decl['base'], oBaseInst.m_DataSID))
    tKey = (id(oBaseInst), id(oBaseTpl), iShape, iMotion, lPassives)
    _check_free(oWar, sid)
    if decl.get('built') and decl.get('built_key') == tKey:
        return decl['built']
    oTplCls = None
    if bOwnTpl:
        dTpl = _body(oConfig, oBaseTpl, ()) if oConfig is not None else {}
        _check_performs(sid, oBaseTpl, dTpl)
        if lPassives:
            lList = list(dTpl.get('m_PerformList', getattr(oBaseTpl, 'm_PerformList', ())))
            dTpl['m_PerformList'] = tuple(lList + [p for p in lPassives if p not in lList])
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
    decl['ai_built'] = None
    return decl['built']


# ---- 全新种类（skeleton=） ----
def _skeleton_of(decl):
    A = _a()
    sid = decl['sid']
    iSkel = decl['meta']['skeleton']
    if decl.get('base') is not None:
        raise ValueError('monster %d: base and skeleton cannot be used together (base = a variant of a game monster, '
                         'skeleton = a brand-new kind that only borrows the model / animations / kind id)' % sid)
    if not _is_int(iSkel):
        raise ValueError('monster %d: skeleton must be a game monster sid, got %r' % (sid, iSkel))
    oSkel = _war_class().m_MonsterData.get(iSkel)
    if oSkel is None:
        raise ValueError('monster %d: skeleton monster %r not found' % (sid, iSkel))
    if getattr(oSkel, A.OURS, False):
        raise ValueError('monster %d: skeleton %r is itself a mod monster; use a game monster' % (sid, iSkel))
    oSkelTpl = A._game('cl_platformdata').GetMonsterConfig(oSkel.m_DataSID)
    if oSkelTpl is None:
        raise ValueError('monster %d: template of skeleton %r (data sid %r) not found' % (sid, iSkel, oSkel.m_DataSID))
    return oSkel, oSkelTpl


def _scale_of(sid, fScale):
    if fScale is None:
        return 100
    if not isinstance(fScale, (int, float)) or isinstance(fScale, bool) or not SCALE_RANGE[0] <= fScale <= SCALE_RANGE[1]:
        raise ValueError('monster %d: scale must be a number in [%g, %g], got %r' % (sid, SCALE_RANGE[0], SCALE_RANGE[1], fScale))
    return int(round(fScale * 100))


def _skeleton_spec(decl):
    """全新种类的 AI spec 与要分配的生成被动数（allocate 之前调；不写表）。"""
    sid = decl['sid']
    _check_range(sid)
    oAuthor = decl['cls']
    if 'Config' in oAuthor.__dict__:
        raise ValueError('monster %d: Config is for base= variants; a skeleton= monster generates its whole template from attrs / AI / elite / scale' % sid)
    oAI = oAuthor.__dict__.get('AI')
    if oAI is None:
        raise ValueError('monster %d: a skeleton= monster needs a nested class AI(ai.Brain) with moves' % sid)
    spec = _ai.collect(sid, oAI)
    iScale = _scale_of(sid, decl['meta'].get('scale'))
    decl['mai_need'] = _ai.passives_needed(spec, iScale)
    return spec, iScale


def _attrs_of(sid, dAttrs):
    if dAttrs is None:
        return {}
    if not isinstance(dAttrs, dict):
        raise ValueError('monster %d: attrs must be a dict {attr: value} (internal units; HPMax / ArmorMax / ShieldMax = panel x 100)' % sid)
    lKnown = getattr(_a()._game('cl_formula'), 'g_MonsterAttr', None)
    if lKnown is None:
        from . import _effect
        lKnown = _effect.MONSTER_ATTRS
    for k, v in dAttrs.items():
        if k not in lKnown:
            raise ValueError('monster %d: attrs has no monster attribute %r (cl_formula.g_MonsterAttr)' % (sid, k))
        if not callable(v) and (not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0):
            raise ValueError('monster %d: attrs[%r] must be a non-negative number (or a game formula), got %r' % (sid, k, v))
    return dict(dAttrs)


def _fight_type(oSkelTpl, elite):
    # 骨架的分类位（MONSTER_CLASSIFY_MASK 等）保留；elite=True 设精英位、False 设普通位（cs_fight.py:78-81：类型位 = MONSTER_TYPE_MASK 去掉 WARRIOR_MONSTER）
    iFT = oSkelTpl.m_FightType
    if elite is None:
        return iFT
    D = _a()._game('cl_commondefines')
    iTypeBits = D.MONSTER_TYPE_MASK & ~D.WARRIOR_MONSTER
    return (iFT & ~iTypeBits) | (D.WARRIOR_ELITE if elite else D.WARRIOR_NORMAL)


def _first_round(dInfo):
    if not isinstance(dInfo, dict) or not dInfo:
        return {}
    return dict(dInfo[sorted(dInfo)[0]])


def _reward(sid, oSkel, exp):
    dReward = copy.deepcopy(getattr(oSkel, 'm_Reward', {}) or {})
    if exp is None:
        return dReward
    if not _is_int(exp) or exp < 0:
        raise ValueError('monster %d: exp must be a non-negative integer, got %r' % (sid, exp))
    iItem = getattr(_a()._game('cl_commondefines'), 'VIRTUAL_ITEM_EXP', EXP_ITEM)
    if not dReward:
        dReward = {1: {}}
    for iRound, dItems in dReward.items():
        if not isinstance(dItems, dict):
            raise ValueError('monster %d: skeleton reward of round %r is not {item: (chance, count)}; write m_Reward in the class body' % (sid, iRound))
        if exp:
            dItems[iItem] = (10000, exp)
        else:
            dItems.pop(iItem, None)
    return dReward


def _tpl_base(sid, oSkelTpl):
    for oKlass in oSkelTpl.__mro__:
        if oKlass.__name__ == 'CMonsterData' and oKlass.__module__.endswith('.monsterconfigdata'):
            return oKlass
    raise ValueError('monster %d: template of the skeleton has no monsterconfigdata.CMonsterData base' % sid)


def _ai_config(oSkelTpl, iPfai):
    # (组队, 周目) 键沿用骨架的（InitMonsterData 缺键时取排序第一项并向玩家发调试信息，resdata.py:104-110），每个都换成自己的 PFAI
    dOut = {}
    for tKey, dVal in (getattr(oSkelTpl, 'm_AIConfig', None) or {(0, 1): {}}).items():
        dCfg = dict(dVal)
        dCfg['PFAI'] = iPfai
        dOut[tKey] = dCfg
    return dOut


def _build_skeleton(decl):
    A = _a()
    sid = decl['sid']
    dMeta = decl['meta']
    spec, iScale = _skeleton_spec(decl)
    oSkel, oSkelTpl = _skeleton_of(decl)
    oWar = _war_class()
    lPassives = _passive_sids(sid, dMeta.get('passives'))
    dAttrs = _attrs_of(sid, dMeta.get('attrs'))
    elite = dMeta.get('elite')
    if elite is not None and not isinstance(elite, bool):
        raise ValueError('monster %d: elite must be True, False or None' % sid)
    iShape, iMotion = _model_info(decl)
    sTree = spec['tree'] or getattr(oSkelTpl, 'm_Betree', '')
    if not sTree:
        raise ValueError('monster %d: skeleton %r has no behavior tree; set AI.tree' % (sid, dMeta['skeleton']))
    iPfai = _ai.pfai_id(sid)
    _ai.check_pfai_free(iPfai, sid)
    lGenSids = list(decl.get('mai_sids') or ())
    if len(lGenSids) != decl['mai_need']:
        raise ValueError('monster %d: generated passive sids were not allocated (run prepare first)' % sid)
    oResBase = A._game('cl_resmgr.resdata').CMonsterData
    oPfaiBase = A._game('cl_betree.pfai.mobject').CBasePerformAI
    tKey = (id(oSkel), id(oSkelTpl), id(oResBase), id(oPfaiBase), iShape, iMotion, lPassives, tuple(lGenSids))
    _check_free(oWar, sid)
    if decl.get('built') and decl.get('built_key') == tKey:
        return decl['built']
    # PFAI 与生成被动
    oPfaiMod = _ai.build_pfai(spec, sid, iPfai)
    lGen = _ai.build_passives(spec, sid, lGenSids, iScale)
    dPhasePF = dict((int(r[5:]), s) for s, _, r in lGen if r.startswith('phase'))
    lScale = [s for s, _, r in lGen if r == 'scale']
    # 私有模板
    lSkills = list(spec['skills'])
    iAtt = spec['moves'][0]['sid']
    dTpl = {}
    for sAttr in SKELETON_TPL_COPY:
        dTpl[sAttr] = copy.deepcopy(getattr(oSkelTpl, sAttr))
    dExtra = dict(getattr(oSkelTpl, 'm_ExtraAIArgs', None) or {})
    if spec['keep'] is not None:
        dExtra['FightMinDis'], dExtra['FightMaxDis'] = spec['keep']
    dExtra.update(spec['sense'])
    dExtra['PFAI'] = iPfai              # m_ExtraAIArgs 最后合并：线路 CustomAI 里写了 PFAI 也换不掉（resdata.py:120）
    dTpl.update({
        'm_DataSID': oSkel.m_DataSID,
        'm_Shape': iShape if iShape is not None else oSkelTpl.m_Shape,
        'm_FightType': _fight_type(oSkelTpl, elite),
        'm_AttPerform': iAtt,
        'm_PerformList': tuple([s for s in lSkills if s != iAtt] + list(lPassives) + lScale),
        'm_Betree': sTree,
        'm_BetreeMap': {'Default': {0: sTree}, 'Common': {}},
        'm_DefaultPhase': 1,
        'm_PhasePF': dPhasePF,
        'm_PhaseHitPartToType': {},
        'm_AIConfig': _ai_config(oSkelTpl, iPfai),
        'm_ExtraAIArgs': dExtra,
        'm_AttackCost': getattr(oSkelTpl, 'm_AttackCost', 1),
        A.OURS: True,
    })
    oTplCls = type('CMonsterData', (_tpl_base(sid, oSkelTpl),), dTpl)
    # 实例类
    dFirst = _first_round(getattr(oSkel, 'm_BaseAttrInfo', {}))
    for sAttr in getattr(A._game('cl_formula'), 'g_MonsterAttr', ()):
        dFirst.setdefault(sAttr, 0)
    dFirst.update(dAttrs)
    dEndless = copy.copy(getattr(oSkel, 'm_EndlessAttr', {}) or {})
    if dEndless:
        dEndless.update(dAttrs)
    dDemon = {}
    for k, v in (getattr(oSkel, 'm_DemonAttr', {}) or {}).items():
        dDemon[k] = dict((a, x) for a, x in v.items() if a not in dAttrs) if isinstance(v, dict) else v
    dInst = {}
    for sAttr in SKELETON_INST_ATTRS:
        if hasattr(oSkel, sAttr):
            dInst[sAttr] = getattr(oSkel, sAttr)
    dInst.update({'m_DataSID': oSkel.m_DataSID, 'm_Name': getattr(oSkel, 'm_Name', ''), 'm_BaseAttrInfo': {1: dFirst}, 'm_EndlessAttr': dEndless,
                  'm_DemonAttr': dDemon, 'm_Reward': _reward(sid, oSkel, dMeta.get('exp')), 'm_ExtraPerform': {}})
    for k, v in decl['cls'].__dict__.items():
        if k in A.SKIP_ATTRS or k in ('AI', 'Config'):
            continue
        if isinstance(v, dict) and isinstance(dInst.get(k), dict):
            dInst[k] = A._merge(dInst[k], v)
        else:
            dInst[k] = copy.deepcopy(v)
    if dInst['m_DataSID'] != oSkel.m_DataSID:
        raise ValueError('monster %d: m_DataSID cannot be changed (a skeleton monster shares its skeleton\'s kind id)' % sid)
    dInst['m_SID'] = sid
    dInst[A.OURS] = True
    sName = A._pick_name(dMeta.get('name'))
    if sName is not None:
        dInst['m_Name'] = sName
    dInst.update(_template_methods(oTplCls))
    oInstCls = type(decl['cls'].__name__, (oResBase,), dInst)
    decl['built'] = (oInstCls, oTplCls)
    decl['model_info'] = (iShape, iMotion) if iShape is not None else None
    decl['built_key'] = tKey
    decl['ai_built'] = {'pfai': (iPfai, oPfaiMod), 'passives': lGen, 'spec': spec, 'tree': sTree}
    return decl['built']


def prepare(decls):
    lMonsters = [d for d in decls if d['kind'] == 'monster']
    for dDecl in lMonsters:
        if dDecl['meta'].get('skeleton') is not None:
            _skeleton_spec(dDecl)
    _ai.allocate(decls)
    for dDecl in lMonsters:
        build(dDecl)


def apply_monster(decl):
    oInstCls, _ = build(decl)
    sid = decl['sid']
    oWar = _war_class()
    _tables.set_item(oWar, 'm_MonsterData', sid, oInstCls)
    if decl.get('ai_built'):
        _ai.register(sid, decl['ai_built'])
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
    dDecl = None
    for d in _registry.declarations('monster'):
        if d['sid'] == sid:
            dDecl = d
    if dDecl is not None and dDecl['meta'].get('skeleton') is not None:
        dInfo['skeleton'] = dDecl['meta']['skeleton']
        dInfo['att_perform'] = oCls.m_AttPerform
        dInfo['skills'] = list((dDecl.get('ai_built') or {}).get('spec', {}).get('skills', ()))
        dInfo['fight_type'] = oCls.m_FightType
        dInfo['tree'] = oCls.m_Betree
        dInfo['phases'] = dict((str(k), v) for k, v in sorted(oCls.m_PhasePF.items()))
        dInfo['extra_ai_args'] = dict(oCls.m_ExtraAIArgs)
        dInfo['ai'] = _ai.inspect(sid)
    return dInfo
