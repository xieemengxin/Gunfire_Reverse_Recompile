# 新增怪物：实例类（cl_wardata.w3001.CWarData.m_MonsterData[SID]）与种类（DataSID）。
# 依据与各表的取舍见 modkit/docs/monster_tables.md、调研 docs/research/monster_own_kind.md。游戏模块都在函数里按需导入。
#
# 种类号：每只 mod 怪物的种类号（实例 / 模板 / 局内对象的 m_DataSID，m_FlawSID 取同值，cl_resmgr/resdata.py:112-113）就是它自己的 sid——
# 与模型号 = sid + 10000 同一思路的固定映射，作者不写也不能改（类体 / Config 里写 m_DataSID 报错）。原版种类号 1019–4000，不相交；不共用任何原版种类号
# （共用就是顶替原版 ID：成就 / 赛季任务按种类号判断"杀的是哪种怪"会把 mod 怪物算成原版那一种，调研 0.3）。
#   * 种类模板（GetMonsterConfig(种类号) 返回的类）登记进游戏的模板缓存 cl_platformdata.g_MonsterConfigModule[sid]（一个带 CMonsterData 的模块对象；
#     GetMonsterConfig 先查这个缓存，cl_platformdata/__init__.py:335-354），经 _tables 事务写入。InitBaseData / GetCreateDelayFrame / GetCreateEffect
#     与生存模式 m_AttackCost 等按种类号取模板的地方（调研 2.2 的 A1–A3）都走游戏自己的取法，平台不再覆盖这三个类方法。不进 pc.g_MonsterConfigModule
#     那张只读名单（进了名单而缓存里没有会去 import 不存在的 c<号>，PythonError）。
#   * 按种类号的规则由平台按档位（_monsterkind：普通 / 精英 / Boss）自动登记到自己的号下：属性分类 g_MonsterAttrClassify[sid]；
#     破绽缺省不登记，作者写 flaw= 才写 g_MonsterFlaw[sid] 与范围 / 弱点 / 共享 / 免处决名单（_register_kind）。base= / skeleton= 那只原版怪只用来推断缺省档位。
#   * 档位：@monster(tier=) / elite=（兼容写法）设模板 m_FightType 的档位位（cs_fight.py:81-84），分类位保留；没写随 base / 骨架的 m_FightType。
#
# base= 变体 @monster(sid, base=<原版怪物 SID>)：实例类从 base 的实例类派生（实例层的数值随 base，类体覆盖）；模板 = base 模板的子类
# （嵌套类 Config 覆盖模板层；model= 换模型号；passives= 追加被动），m_DataSID = sid，登记在自己的号下。
#
# 全新种类 @monster(sid, skeleton=<原版怪物 SID>, attrs=, tier=, scale=, exp=, passives=) + 嵌套类 AI(ai.Brain)（见 _ai.py）：
#   * 只借骨架的模型 / 动画与模板数值（m_BanPF 等，见 SKELETON_TPL_COPY）；种类号是自己的。
#   * 实例类从 cl_resmgr.resdata.CMonsterData 派生（不从骨架的实例类派生：会继承它的 m_ExtraPerform 等按 SID 的配置）。
#     m_BaseAttrInfo = {1: 骨架第一个周目的属性 + g_MonsterAttr（cl_formula.py:414）里缺的键补 0 + attrs}；attrs 是内部单位（HP / 护甲 / 护盾 = 面板 × 100）。
#     m_EndlessAttr（无尽模式整张代替 m_BaseAttrInfo，resdata.py:139）= 骨架的 + attrs；m_DemonAttr（妖化时叠在基础属性上，:145-150）= 骨架的去掉 attrs 里的键
#     ——声明的 attrs 在三张表里都是最终值，其余键随骨架。m_Reward 抄骨架的，exp= 改每个周目的物品 101（VIRTUAL_ITEM_EXP）。类体里的同名属性最后覆盖。
#   * 私有模板从 monsterconfigdata.CMonsterData 派生（GetMonsterConfig 返回的类的基类；它没有 m_BanPF / m_ExtraAIArgs 等，所以 TEMPLATE_ATTRS 全部显式给出）：
#     m_PerformList = 招式技能（除 m_AttPerform）+ passives + 体型被动；m_AttPerform = 第一个招式的技能；m_FightType = 骨架的分类位 + tier 决定的档位位
#     （cs_fight.py:78-84）；m_Betree = AI.tree 或骨架的；m_BetreeMap = {'Default': {0: 树}, 'Common': {}}（GetMonsterBetree 直接下标取两个键，resdata.py:229-237）；
#     m_AIConfig 沿用骨架的 (组队, 周目) 键、每个都写 PFAI；m_ExtraAIArgs = 骨架的 + PFAI + keep_distance + sense；m_PhasePF = 阶段被动、m_DefaultPhase = 1；
#     m_PhaseHitPartToType = {}（骨架的按它自己的阶段）；m_BanPF（词条黑名单，不是技能）/ m_AttrPlusPF / m_BornActionInfo / m_MissingDisType 等抄骨架的。
import copy
import io
import json
import os
import types

from . import _ai
from . import _monsterkind as K
from . import _registry
from . import _tables

SID_MIN = 40010
SID_MAX = 49999
WAR_MODULE = 'cl_wardata.w3001'
# 自带模型的怪物：模型号 = SID + MODEL_OFFSET（固定映射，作者不用也不能自己填）。SID 40010–49999 -> 模型号 50010–59999：
# 两字节装得下（网络里模型号 2 字节）；游戏的 modeldata / cl_modeldefine 最大只到 7065；SID 全局唯一所以模型号也不会撞。
# model.json 不写 motion 的是从零的模型：g_ModelDefine[模型号] 整项由 body 生成（不深拷贝任何原版项）；客户端的模型与表行由加载器从资源包 / 声明生成。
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
SKELETON_ONLY = ('attrs', 'scale', 'exp')       # 只有全新种类能写的 @monster 参数（tier / elite / flaw 两种写法都能写）
SCALE_RANGE = (0.1, 10.0)
EXP_ITEM = 101               # VIRTUAL_ITEM_EXP（cl_cscommondef/cs_virtualitem.py:100）

g_Models = set()     # 本模块登记过的模型号（重复 apply 时认得出是自己的）

# model.json 的 body（SDK gfmod_sdk/monstermodel.py 校验、加载器扫描再校验）-> cl_modeldefine.g_ModelDefine 的键与值的形状
# （原版：Physx / NavMesh / Thump 是两个浮点，Jump 是 (速度, 高度, (三个整数))，Dodge 是三个整数，FixedTopHeight 是浮点；cl_modeldefine.py:6）
BODY_DEFINE = (('physx', 'Physx'), ('navmesh', 'NavMesh'), ('jump', 'Jump'), ('thump', 'Thump'), ('dodge', 'Dodge'),
               ('fixed_top_height', 'FixedTopHeight'))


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


def _model_from_client_json(sDir, iSID):
    # client.json 的 monsters 项里的 model（motion 是整数，或 null = 从零的模型），没有返回 None
    try:
        with io.open(os.path.join(sDir, 'client.json'), 'r', encoding='utf-8') as f:
            dDoc = json.loads(f.read())
    except (IOError, OSError, ValueError):
        return None
    lMonsters = dDoc.get('monsters') if isinstance(dDoc, dict) else None
    for dItem in lMonsters if isinstance(lMonsters, list) else ():
        if isinstance(dItem, dict) and dItem.get('sid') == iSID:
            dModel = dItem.get('model')
            return dModel if isinstance(dModel, dict) and (_is_int(dModel.get('motion')) or dModel.get('motion') is None) else None
    return None


def _read_motion(decl):
    return _read_model(decl)[0]


def _read_model(decl):
    # 模型目录的 model.json 里的 motion：动作 / 骨架沿用哪个原版模型号（逻辑层的碰撞胶囊、寻路半径等也沿用它的定义），
    # 与 body：作者自己给的体型（覆盖 motion 定义里的同名项）。返回 (motion, body 字典)；
    # 不写 motion 的是从零的模型（不借任何原版怪物的模型）：motion 为 None，g_ModelDefine 整项由 body 生成（model_define）
    sMod, sRel = decl['mod_id'], decl['meta'].get('model')
    sDir = _registry.mod_dir(sMod)
    if not sDir:
        raise ValueError('monster %d: mod %r has no directory in the session, cannot read the model %r' % (decl['sid'], sMod, sRel))
    if not isinstance(sRel, str) or not sRel or os.path.isabs(sRel):
        raise ValueError('monster %d: model must be a relative directory path, got %r' % (decl['sid'], sRel))
    sNorm = os.path.normpath(sRel)
    if sNorm == '..' or sNorm.startswith('..' + os.sep) or sNorm == '.':
        raise ValueError('monster %d: model path escapes the mod directory: %r' % (decl['sid'], sRel))
    # 打包产物里不带 model.json（只带改过的资源），但 client.json 的 monsters 项里有 model.motion / body；先读它。
    # 没有 client.json（直接从源码目录跑）时再读模型目录里的 model.json。
    dFromClient = _model_from_client_json(sDir, decl['sid'])
    if dFromClient is not None:
        return dFromClient.get('motion'), dict(dFromClient.get('body') or {})
    sFile = os.path.join(sDir, sNorm, 'model.json')
    try:
        with io.open(sFile, 'r', encoding='utf-8') as f:
            dDoc = json.loads(f.read())
    except (IOError, OSError, ValueError) as e:
        raise ValueError('monster %d: cannot read %s: %s' % (decl['sid'], sFile, e))
    if not isinstance(dDoc, dict):
        raise ValueError('monster %d: %s is not a JSON object' % (decl['sid'], sFile))
    if 'motion' not in dDoc:
        return None, dict(dDoc.get('body') or {})
    iMotion = dDoc['motion']
    if not _is_int(iMotion):
        raise ValueError('monster %d: %s has a non-integer "motion" %r (leave "motion" out for a from-scratch model)' % (decl['sid'], sFile, iMotion))
    return iMotion, dict(dDoc.get('body') or {})


def scratch_body_missing(dBody):
    # 从零的模型：g_ModelDefine 整项由 body 生成，BODY_DEFINE 的键都要有（原版 655 项全有这六个键，cl_modeldefine.py:6；
    # GetModelDefine 取不到返回 None（:668-673），cl_movectrl / cl_monster / cl_warrior 多处直接解包）。返回缺的键
    return [sKey for sKey, _ in BODY_DEFINE if sKey not in dBody]


def model_define(dMotion, dBody):
    # 自己模型号的 g_ModelDefine 项：motion 那一项的深拷贝，body 里写了的键换成作者的值（值域已由 SDK / 加载器校验）；
    # dMotion 为 None（从零的模型）时整项由 body 生成，不借任何原版项
    if dMotion is None:
        lMissing = scratch_body_missing(dBody)
        if lMissing:
            raise ValueError('a from-scratch model (no "motion") needs every body key, missing: %s' % ', '.join(lMissing))
        dOut = {}
    else:
        dOut = copy.deepcopy(dMotion)
    for sKey, sGame in BODY_DEFINE:
        if sKey not in dBody:
            continue
        v = dBody[sKey]
        if sKey == 'jump':
            dOut[sGame] = (float(v[0]), float(v[1]), tuple(int(x) for x in v[2]))
        elif sKey == 'dodge':
            dOut[sGame] = tuple(int(x) for x in v)
        elif sKey == 'fixed_top_height':
            dOut[sGame] = float(v)
        else:
            dOut[sGame] = (float(v[0]), float(v[1]))
    return dOut


def _check_range(sid):
    if not _is_int(sid) or not (SID_MIN <= sid <= SID_MAX):
        raise ValueError('monster sid %r out of range %d-%d' % (sid, SID_MIN, SID_MAX))


def _check_free(oWar, sid):
    A = _a()
    oOld = oWar.m_MonsterData.get(sid)
    if oOld is not None and not getattr(oOld, A.OURS, False):
        raise ValueError('monster sid %d is already used by the game' % sid)
    # 种类号 = sid：不能是游戏的种类（模板名单 pc.g_MonsterConfigModule，或模板缓存里不是本平台登记的项）。原版种类号最大 4000，这是防游戏更新
    if A._platform().ValidMonsterConfig(sid):
        raise ValueError('monster %d: kind id %d (= sid) is already a game monster kind (monsterconfig)' % (sid, sid))
    oKind = A._game('cl_platformdata').g_MonsterConfigModule.get(sid)
    if oKind is not None and not getattr(oKind, A.OURS, False):
        raise ValueError('monster %d: kind id %d (= sid) is already in the game\'s monster template cache' % (sid, sid))


def _tier_bits(iFightType, tier):
    # 档位位（cs_fight.py:78-84：类型位 = MONSTER_TYPE_MASK 去掉 WARRIOR_MONSTER）换成 tier 的，分类位（MONSTER_CLASSIFY_MASK 等）保留；tier 为 None 不改
    if tier is None:
        return iFightType
    D = _a()._game('cl_commondefines')
    iTypeBits = D.MONSTER_TYPE_MASK & ~D.WARRIOR_MONSTER
    iTier = {'normal': D.WARRIOR_NORMAL, 'elite': D.WARRIOR_ELITE, 'boss': D.WARRIOR_BOSS}[tier]
    return (iFightType & ~iTypeBits) | iTier


def _kind_of(decl, sid, oTplCls, tier):
    """种类：模板模块（登记进 cl_platformdata.g_MonsterConfigModule[sid]）+ 按档位的规则 + 声明的破绽。建类阶段算好，写表阶段 _register_kind 只照着写。
    档位取模板最终的 m_FightType（写了 tier 就是它，没写随 base / 骨架）；破绽的缺省按声明的 tier（写 flaw 必须写 tier，_monsterkind.resolve_flaw）。"""
    A = _a()
    D = A._game('cl_commondefines')
    sWhere = 'monster %d' % sid
    dFlaw = K.resolve_flaw(sWhere, decl['meta'].get('flaw'), tier)
    dKind = K.kind_rules(K.tier_of(oTplCls.m_FightType, D.WARRIOR_BOSS, D.WARRIOR_ELITE), dFlaw)
    oMod = types.ModuleType('cl_platformdata.%s.monsterconfig.c%d' % (A._platform_name(), sid))
    oMod.CMonsterData = oTplCls
    setattr(oMod, A.OURS, True)
    dKind['module'] = oMod
    return dKind


def _check_no_data_sid(sid, *lBodies):
    for oBody in lBodies:
        if oBody is not None and 'm_DataSID' in oBody.__dict__:
            raise ValueError('monster %d: m_DataSID cannot be set (a mod monster\'s kind id is its own sid, %d)' % (sid, sid))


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
    iMotion, decl['model_body'] = _read_model(decl)
    dDefine = _model_define().g_ModelDefine
    if iMotion is None:
        # 从零的模型：建类阶段（不写表）就查 body 齐不齐，写表时 model_define(None, body) 生成整项
        lMissing = scratch_body_missing(decl['model_body'])
        if lMissing:
            raise ValueError('monster %d: model.json has no "motion" (a from-scratch model), so body must give all of %s; missing: %s'
                             % (sid, ' / '.join(k for k, _ in BODY_DEFINE), ', '.join(lMissing)))
    elif iMotion not in dDefine:
        raise ValueError('monster %d: model motion %r is not a game model number (no definition in cl_modeldefine)' % (sid, iMotion))
    if iShape in dDefine and iShape not in g_Models:
        raise ValueError('monster %d: model number %d is already used by the game' % (sid, iShape))
    return iShape, iMotion


def build(decl):
    # 校验并建出实例类与私有模板类（两种写法都有：模板要登记在自己的种类号下）；缓存在声明里。base 的类对象变了（游戏重建过）要重建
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
    tier = K.resolve_tier('monster %d' % sid, decl['meta'].get('tier'), decl['meta'].get('elite'))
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
    _check_no_data_sid(sid, oAuthor, oConfig)
    bModel = bool(decl['meta'].get('model'))
    iShape, iMotion = _model_info(decl, oConfig)
    # base 的模板只是模板数值的来源（子类化）；它的种类号不再被这只怪用
    oBaseTpl = A._game('cl_platformdata').GetMonsterConfig(oBaseInst.m_DataSID)
    if oBaseTpl is None:
        raise ValueError('monster %d: template of base %r (data sid %r) not found' % (sid, decl['base'], oBaseInst.m_DataSID))
    tKey = (id(oBaseInst), id(oBaseTpl), iShape, iMotion, lPassives)
    _check_free(oWar, sid)
    if decl.get('built') and decl.get('built_key') == tKey:
        return decl['built']
    dTpl = _body(oConfig, oBaseTpl, ()) if oConfig is not None else {}
    _check_performs(sid, oBaseTpl, dTpl)
    if lPassives:
        lList = list(dTpl.get('m_PerformList', getattr(oBaseTpl, 'm_PerformList', ())))
        dTpl['m_PerformList'] = tuple(lList + [p for p in lPassives if p not in lList])
    if bModel:
        dTpl['m_Shape'] = iShape
    dTpl['m_FightType'] = _tier_bits(dTpl.get('m_FightType', oBaseTpl.m_FightType), tier)
    dTpl['m_DataSID'] = sid
    dTpl[A.OURS] = True
    oTplCls = type('CMonsterData', (oBaseTpl,), dTpl)
    dInst = _body(oAuthor, oBaseInst, ('Config',))
    dInst['m_SID'] = sid
    dInst['m_DataSID'] = sid
    dInst[A.OURS] = True
    sName = A._pick_name(decl['meta'].get('name'))
    if sName is not None:
        dInst['m_Name'] = sName
    oInstCls = type(oAuthor.__name__, (oBaseInst,), dInst)
    decl['kind_rules'] = _kind_of(decl, sid, oTplCls, tier)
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
                         'skeleton = a brand-new kind that only borrows the model / animations; both use the sid as their own kind id)' % sid)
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
        raise ValueError('monster %d: Config is for base= variants; a skeleton= monster generates its whole template from attrs / AI / tier / scale' % sid)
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
    tier = K.resolve_tier('monster %d' % sid, dMeta.get('tier'), dMeta.get('elite'))
    _check_no_data_sid(sid, decl['cls'])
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
        'm_DataSID': sid,
        'm_Shape': iShape if iShape is not None else oSkelTpl.m_Shape,
        'm_FightType': _tier_bits(oSkelTpl.m_FightType, tier),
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
    dInst.update({'m_DataSID': sid, 'm_Name': getattr(oSkel, 'm_Name', ''), 'm_BaseAttrInfo': {1: dFirst}, 'm_EndlessAttr': dEndless,
                  'm_DemonAttr': dDemon, 'm_Reward': _reward(sid, oSkel, dMeta.get('exp')), 'm_ExtraPerform': {}})
    for k, v in decl['cls'].__dict__.items():
        if k in A.SKIP_ATTRS or k in ('AI', 'Config'):
            continue
        if isinstance(v, dict) and isinstance(dInst.get(k), dict):
            dInst[k] = A._merge(dInst[k], v)
        else:
            dInst[k] = copy.deepcopy(v)
    dInst['m_SID'] = sid
    dInst[A.OURS] = True
    sName = A._pick_name(dMeta.get('name'))
    if sName is not None:
        dInst['m_Name'] = sName
    oInstCls = type(decl['cls'].__name__, (oResBase,), dInst)
    decl['kind_rules'] = _kind_of(decl, sid, oTplCls, tier)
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


def _register_kind(sid, dKind):
    # 自己种类号下的种类：模板进模板缓存；属性分类按档位；破绽只在声明了时写（两张表同写）。都经 _tables（复制 -> 改 -> 重新绑定，记进事务，
    # 出错整轮还原；已有同值不动，所以每局重放幂等——游戏在局内原地往 g_MonsterFlawRange / g_WeaknessFlawMonster 里加妖化后的 FlawSID，
    # flawcon.py:103-106,833-839，也只是多出别的号，不影响这里的判断）
    A = _a()
    P = A._platform()
    _tables.set_item(A._game('cl_platformdata'), 'g_MonsterConfigModule', sid, dKind['module'])
    _tables.set_item(P, 'g_MonsterAttrClassify', sid, dKind['attr_class'])
    dFlaw = dKind['flaw']
    if dFlaw is None:
        return
    D = A._game('cl_commondefines')
    # g_MonsterFlaw 是惰性表：表为空时 GetMonsterFlaw 才建出原版的行（pc/__init__.py:13780-13782），先建再加，否则原版的行永远不建
    P.GetMonsterFlaw()
    _tables.set_item(P, 'g_MonsterFlaw', sid, K.flaw_row(dFlaw, lambda sConst: getattr(D, sConst)))
    _tables.add_to_group(P, 'g_MonsterFlawRange', dFlaw['range'], sid)
    for sKey, sTable in (('weakness', 'g_WeaknessFlawMonster'), ('share', 'g_ShareFlawCountMonster'), ('execute_immune', 'g_ImmuneExecuteMonster')):
        if dFlaw[sKey]:
            _tables.add_member(P, sTable, sid)


def apply_monster(decl):
    oInstCls, _ = build(decl)
    sid = decl['sid']
    oWar = _war_class()
    _tables.set_item(oWar, 'm_MonsterData', sid, oInstCls)
    _register_kind(sid, decl['kind_rules'])
    if decl.get('ai_built'):
        _ai.register(sid, decl['ai_built'])
    if decl.get('model_info'):
        # 新模型号沿用 motion 的 cl_modeldefine 定义（碰撞胶囊 Physx、寻路半径 NavMesh、跳跃 Jump 等按模型号取的数据），
        # model.json 的 body 写了的项换成作者自己的（客户端 modeldata 行的半径 / 高 / 跳跃时间 / 头顶高度由加载器按同一份 body 写）；
        # 从零的模型（没有 motion）整项由 body 生成
        iShape, iMotion = decl['model_info']
        oDefine = _model_define()
        dMotion = oDefine.g_ModelDefine[iMotion] if iMotion is not None else None
        _tables.set_item(oDefine, 'g_ModelDefine', iShape, model_define(dMotion, decl.get('model_body') or {}))
        g_Models.add(iShape)
    # m_BaseMonsterMap[种类号] 不加：线路没写 MonsterSID 时按 BaseSID 取它的第一项（linenewmonsterctrl.py:234）；自己的种类号不进刷怪池（调研第 6 节第 4 阶段，不做）
    # m_MonsterExcludePassive 按实例 SID（不是种类号）：base= 变体抄 base 那一项的值到自己的 SID 下（值的复制）
    dExclude = getattr(oWar, 'm_MonsterExcludePassive', None)
    if dExclude is not None and decl['base'] in dExclude:
        _tables.set_item(oWar, 'm_MonsterExcludePassive', sid, copy.deepcopy(dExclude[decl['base']]))


def _inspect_kind(ds):
    # 种类号下登记的东西（只读：不调 GetMonsterFlaw，惰性表没建时破绽一项为 None）
    A = _a()
    P = A._platform()
    D = A._game('cl_commondefines')
    oMod = A._game('cl_platformdata').g_MonsterConfigModule.get(ds)
    oTpl = getattr(oMod, 'CMonsterData', None)
    dFlaw = (getattr(P, 'g_MonsterFlaw', None) or {}).get(ds)
    return {'registered': bool(getattr(oMod, A.OURS, False)),
            'tier': K.tier_of(oTpl.m_FightType, D.WARRIOR_BOSS, D.WARRIOR_ELITE) if oTpl is not None else None,
            'attr_class': P.g_MonsterAttrClassify.get(ds),
            'flaw': dict(dFlaw) if isinstance(dFlaw, dict) else dFlaw,
            'flaw_range': sorted(k for k, v in P.g_MonsterFlawRange.items() if ds in v),
            'weakness': ds in P.g_WeaknessFlawMonster, 'share': ds in P.g_ShareFlawCountMonster, 'execute_immune': ds in P.g_ImmuneExecuteMonster}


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
    dInfo['kind'] = _inspect_kind(oCls.m_DataSID)
    dInfo['in_base_monster_map'] = sid in oWar.m_BaseMonsterMap.get(oCls.m_DataSID, [])
    dInfo['shape'] = getattr(oCls, 'm_Shape', None)
    oDefine = _model_define().g_ModelDefine
    dInfo['model_defined'] = dInfo['shape'] in oDefine
    dInfo['model_define'] = dict(oDefine[dInfo['shape']]) if dInfo['model_defined'] else None     # 自己模型号时是 motion 的定义 + model.json 的 body（从零的模型只有 body）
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
