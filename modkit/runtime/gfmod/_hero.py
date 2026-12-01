# 新增英雄（只有从零的一种：@hero 不写 base）。依据与各表的取舍见 modkit/docs/hero_from_scratch.md。游戏模块都在函数里按需导入。
#
# 新英雄有自己的 SID / Career / 模型号，进 cl_hero 的全部注册表（可选、可出战、可加载），数据类 h<SID>.CHeroData 直接继承 CBaseHeroData，
# 不借任何原版英雄：局内对象的 m_SID 就是自己的号（按英雄号写死的比较全不命中），对象上另记 m_ModHero = 自己的 SID（资源、觉醒、存档过滤靠它认出 mod 英雄）。
# 写进长期存档的地方（局内存档点、英雄容器、统计、图鉴、战绩）见 _savefilter / 本模块的 install()。
# 克隆形态（@hero(base=…)：以原版英雄为底、局内顶替 base 的号）已删除：装饰器与登记都报错，指向从零的写法。
import copy
import importlib
import re
import sys
import types

from . import _log
from . import _registry
from . import _skill
from . import _skillspec as S
from . import _tables

SID_MIN = 500
SID_MAX = 999            # 逻辑层的英雄 SID 在网络里是 2 字节（DN_GS2CSetCurHero 等），官方英雄用 201–223，mod 用 500–999
HERO_MODULE = 'cl_hero.%s.h%3d'
FORBIDDEN_ATTRS = ('m_SID', 'm_Shape', 'm_Career')   # 类体里不能写：号由 sid、Career / 模型号由 career= / shape= 给
EXTRA_KEY_RESERVED = S.KEY_RESERVED     # 额外技能键不能占用的原版常用键（移动 / 主副技能 / 换弹 / 交互）
EXTRA_KEY_RE = S.KEY_RE                 # Unity KeyCode 名

g_DiagCount = {}     # 诊断日志每个键最多写几次（GFDIAG 关键字，只在本局有 mod 英雄时写）
DIAG_MAX = 20
g_Own = set()        # 本模块登记过的英雄 SID（重复 apply 时认得出是自己的）
BASE_REMOVED = ('hero %r: base= (a copy of a game hero) has been removed; declare the hero from scratch: '
                '@hero(sid, name=..., model=<hero model dir>, slots={"Career": <@skill sid>, "Throw": <@skill sid>}) '
                '- see modkit/docs/hero_from_scratch.md')

# ---- 自己的 SID / Career / 模型号，不借任何原版英雄 ----
SHAPE_OFFSET = 10000                 # 模型号缺省 = SID + 10000（10500–10999；SDK / 运行时 / 加载器三处同值）
SHAPE_MIN, SHAPE_MAX = 8000, 49999   # 原版 modeldata 最大 7065，怪物 mod 模型号 50010 起；网络里 Shape 是 2 字节
CAREER_MIN, CAREER_MAX = 500, 65535  # Career 不进网络包；原版 101–150、201
SCRATCH_PERFORMS = (1310, 4249)      # 全体英雄都带：冲刺（PF_SHIFT）与英雄通用被动
SCRATCH_START_WEAPON = 1202          # 熔炉
SCRATCH_MODEL_TEMPLATE = 1001        # cl_modeldefine.g_ModelDefine 照抄哪个英雄模型号的碰撞 / 寻路定义（原版 23 个英雄模型同值）
SLOT_NAMES = ('Career', 'Throw')     # 英雄必须声明的展示技能位（客户端选人 / 技能面板按这两个键取表行）
# 属性模板：键集合与缺省值照原版 205（cl_hero/pc/h205.py），作者用 attrs= 覆盖。SDK 的 gfmod_sdk.build.SCRATCH_BASE_ATTR 同值（测试断言）
SCRATCH_BASE_ATTR = {
    'HPMax': 6500, 'RHP': 0, 'ArmorMax': 0, 'ShieldMax': 6500, 'RShield': 10, 'ShieldRecoverTime': 300, 'AccuracyProb': 0,
    'StruckIgnoreFrame': 0, 'DefKnockBack': 0, 'KnockBackFrame': 0, 'DefThump': 0, 'ThumpFrame': 0, 'Att': 0, 'MoveSpeed': 500,
    'AttSpeed': 0, 'Toughness': 0, 'TurnSpeed': 0, 'TurnThresholdAngle': 0, 'TurnInterval': 0, 'AdsorbDis': 500, 'HardEff': 0,
    'SaveTime': 300, 'DodgeProb': 0, 'IntervalTime': 0, 'EnergyMax': 0, 'REnergy': 0, 'SpecialMHPWeight': 0, 'MaxDeviceEnergy': 0,
    'RDeviceEnergy': 0,
}
DEFEND_TRENDS = {'shield': 1, 'armor': 2, 'none': 0}   # cl_cscommondef/cs_fight.py:415-417；客户端 herodata.DefendTrend 同值
g_Models = set()     # 本模块登记过的模型号（cl_modeldefine.g_ModelDefine 里自己写的键）


def _a():
    from . import _apply
    return _apply


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _hero_pkg_name():
    return 'cl_hero.' + _a()._platform_name()


def _hero_pkg():
    return _a()._game(_hero_pkg_name())


def is_mod_hero(sid):
    if not _is_int(sid):
        return False
    for dDecl in _registry.declarations('hero'):
        if dDecl['sid'] == sid:
            return True
    return False


def decl_of(sid):
    if not _is_int(sid):
        return None
    for dDecl in _registry.declarations('hero'):
        if dDecl['sid'] == sid:
            return dDecl
    return None


def is_scratch_decl(decl):
    # mod 英雄都是从零的（base 形态在登记时就报错）；skills 里的自检脚本仍按它筛选
    return decl.get('base') is None


def career_of(decl):
    iCareer = (decl.get('meta') or {}).get('career')
    return decl['sid'] if iCareer is None else iCareer


def shape_of(decl):
    iShape = (decl.get('meta') or {}).get('shape')
    return decl['sid'] + SHAPE_OFFSET if iShape is None else iShape


def _model_define():
    return _a()._game('cl_modeldefine')


def _check_scratch(oPkg, decl):
    # 声明校验（只读，不写表）
    sid = decl['sid']
    dMeta = decl['meta']
    iCareer = career_of(decl)
    if not _is_int(iCareer) or not (CAREER_MIN <= iCareer <= CAREER_MAX):
        raise ValueError('hero %d: career %r out of range %d-%d' % (sid, iCareer, CAREER_MIN, CAREER_MAX))
    dCareer2Hero = getattr(oPkg, 'g_HeroCareer2Hero', {}) or {}
    if iCareer in dCareer2Hero and any(x not in g_Own and not is_mod_hero(x) for x in dCareer2Hero[iCareer]):
        raise ValueError('hero %d: career %d is already used by a game hero' % (sid, iCareer))
    for dOther in _registry.declarations('hero'):
        if dOther is not decl and dOther['sid'] != sid and is_scratch_decl(dOther) and career_of(dOther) == iCareer:
            raise ValueError('hero %d: career %d is also used by mod hero %d' % (sid, iCareer, dOther['sid']))
    iShape = shape_of(decl)
    if not _is_int(iShape) or not (SHAPE_MIN <= iShape <= SHAPE_MAX):
        raise ValueError('hero %d: shape %r out of range %d-%d' % (sid, iShape, SHAPE_MIN, SHAPE_MAX))
    dDefine = _model_define().g_ModelDefine
    if iShape in dDefine and iShape not in g_Models:
        raise ValueError('hero %d: model number %d is already used by the game' % (sid, iShape))
    if SCRATCH_MODEL_TEMPLATE not in dDefine:
        raise ValueError('hero %d: hero model definition %d missing in cl_modeldefine (game version changed?)' % (sid, SCRATCH_MODEL_TEMPLATE))
    for dOther in _registry.declarations('hero'):
        if dOther is not decl and dOther['sid'] != sid and is_scratch_decl(dOther) and shape_of(dOther) == iShape:
            raise ValueError('hero %d: model number %d is also used by mod hero %d' % (sid, iShape, dOther['sid']))
    dSlots = dMeta.get('slots')
    if not isinstance(dSlots, dict) or set(dSlots) != set(SLOT_NAMES):
        raise ValueError('hero %d: a hero must declare slots={"Career": @skill sid, "Throw": @skill sid} '
                         '(the client\'s hero panels read both)' % sid)
    for sSlot in SLOT_NAMES:
        if not _is_int(dSlots[sSlot]) or _skill.find_decl(dSlots[sSlot]) is None:
            raise ValueError('hero %d: slots[%r] = %r must be a @skill sid' % (sid, sSlot, dSlots[sSlot]))
        _skill.reject_monster_skill('hero %d slots[%r]' % (sid, sSlot), dSlots[sSlot])
    dAttrs = dMeta.get('attrs') or {}
    if not isinstance(dAttrs, dict) or any(not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, (int, float))
                                           for k, v in dAttrs.items()):
        raise ValueError('hero %d: attrs must be {attribute name: number}' % sid)
    if dMeta.get('defend', 'shield') not in DEFEND_TRENDS:
        raise ValueError('hero %d: defend must be one of %s' % (sid, '/'.join(sorted(DEFEND_TRENDS))))
    lCareerSkills = dMeta.get('career_skills') or []
    if not isinstance(lCareerSkills, (list, tuple)) or any(not _is_int(x) or _skill.find_decl(x) is None for x in lCareerSkills):
        raise ValueError('hero %d: career_skills must be a list of @skill sids' % sid)
    for x in lCareerSkills:
        _skill.reject_monster_skill('hero %d career_skills' % sid, x)
    if 'm_BaseAttr' in decl['cls'].__dict__:
        raise ValueError('hero %d: set the hero\'s attributes with attrs=, not m_BaseAttr' % sid)


def _scratch_body(decl):
    # 数据类缺省值（基类 CBaseHeroData 缺 m_InitWeapon / m_StateUseTransFactor，其余缺省值也不能用）
    dMeta = decl['meta']
    dAttr = copy.deepcopy(SCRATCH_BASE_ATTR)
    dAttr.update(dMeta.get('attrs') or {})
    dSlots = dMeta['slots']
    lList = list(SCRATCH_PERFORMS)
    for sSlot in SLOT_NAMES:
        if dSlots[sSlot] not in lList:
            lList.append(dSlots[sSlot])
    from . import _awaken
    dGrade, iMaxGrade = _awaken.grade_info(decl['sid'])      # @grade：1–5 级各一条英雄等级被动（没有就是 0 级）
    return {
        'm_HeroName': 'hero%d' % decl['sid'], 'm_Shape': shape_of(decl), 'm_Career': career_of(decl),
        # m_InitGrade 必须是 0：AddHeroGradePerform 按 range(m_InitGrade, m_Grade + 1) 逐级加被动
        'm_InitGrade': 0, 'm_MaxGrade': iMaxGrade, 'm_GradeInfo': dGrade, 'm_AttPerform': 0,
        'm_DefendTrend': DEFEND_TRENDS[dMeta.get('defend', 'shield')],
        'm_InitWeapon': SCRATCH_START_WEAPON,
        'm_PerformList': tuple(lList),
        # 逻辑层只给 Career 位：遗物 5865 / 幸存者模式等不判空地读 GetCareerPerform().m_SID；Throw 位不给（遗物 5762 要 CalAttr('BulletSID')，@skill 没有）
        'm_HeroPerform': {'Career': dSlots['Career']},
        'm_BaseAttr': dAttr, 'm_CustomConArgs': {}, 'm_StateUseTransFactor': (),
    }


def _check_range(sid):
    if not _is_int(sid) or not (SID_MIN <= sid <= SID_MAX):
        raise ValueError('hero sid %r out of range %d-%d' % (sid, SID_MIN, SID_MAX))


def _check_free(oPkg, sid):
    if sid in oPkg.g_Hero and sid not in g_Own:
        raise ValueError('hero sid %d is already used by the game' % sid)


def check_no_base(sid, iBase):
    if iBase is not None:
        raise ValueError(BASE_REMOVED % (sid,))


def _data_base(oPkg, decl):
    check_no_base(decl['sid'], decl.get('base'))
    _check_scratch(oPkg, decl)
    return _a()._game('cl_hero').CBaseHeroData


def _extra_entry(sid, oOne):
    # 一项额外技能：技能 SID，或 {"skill": SID}，或 {"key": 键名, "skill": SID}
    if _is_int(oOne):
        return oOne, None
    if isinstance(oOne, dict) and 'skill' in oOne and set(oOne) <= set(['key', 'skill']) and _is_int(oOne['skill']):
        return oOne['skill'], oOne.get('key')
    raise ValueError('hero %d: each extra skill must be a @skill sid or {"skill": sid, "key": key}, got %r' % (sid, oOne))


def _weapon_type(iSID):
    # 开局武器的类型：mod 武器按声明，游戏武器按它自己的类
    # 注意不能在这里把 mod 武器的类建出来：校验阶段它引用的 mod 技能还没登记，建类会因"技能不存在"失败。
    # mod 武器（都是 template 武器）：fundamental=True 是基础武器，否则是模板的类型（类体里不能写 m_Type）。
    for dDecl in _registry.declarations('weapon'):
        if dDecl['sid'] == iSID:
            dMeta = dDecl['meta'] or {}
            if dMeta.get('fundamental') is True:
                return _a()._game('cl_commondefines').EQUIP_TYPE_FUNDAMENTALWEAPON
            from . import _skillspec
            try:
                iSID = _skillspec.check_template('weapon %d' % iSID, dMeta.get('template'))
            except _skillspec.SpecError:
                return None
            break
    oCls = _a()._game('cl_item').GetItemCls(iSID)
    return None if oCls is None else oCls.m_Type


def _check_start_weapon(sid, iWeapon):
    if not _is_int(iWeapon):
        raise ValueError('hero %d: start_weapon must be a weapon sid, got %r' % (sid, iWeapon))
    iType = _weapon_type(iWeapon)
    if iType is None:
        raise ValueError('hero %d: start_weapon %r not found' % (sid, iWeapon))
    iFund = _a()._game('cl_commondefines').EQUIP_TYPE_FUNDAMENTALWEAPON
    if iType & iFund != iFund:
        raise ValueError('hero %d: start_weapon %r is not a fundamental weapon (declare it with @weapon(template=..., fundamental=True), '
                         'or use the game\'s 1202)' % (sid, iWeapon))


def build(decl):
    # 校验并建出 CHeroData 子类；缓存在声明里，基类对象变了（游戏重建过）要重建
    A = _a()
    sid = decl['sid']
    _check_range(sid)
    oPkg = _hero_pkg()
    _check_free(oPkg, sid)
    oBase = _data_base(oPkg, decl)
    dMeta = decl['meta']
    tKey = (id(oBase),)
    if decl.get('built') and decl.get('built_key') == tKey:
        return decl['built']
    oAuthor = decl['cls']
    dBody = _scratch_body(decl)
    for k, v in oAuthor.__dict__.items():
        if k in A.SKIP_ATTRS or (k.startswith('__') and k.endswith('__')):
            continue
        if k in FORBIDDEN_ATTRS:
            raise ValueError('hero %d: %s cannot be set in the class body (use career= / shape= on @hero)' % (sid, k))
        oDefault = dBody[k] if k in dBody else getattr(oBase, k, None)
        if isinstance(v, dict) and isinstance(oDefault, dict):
            v = A._merge(oDefault, v)
        else:
            v = copy.deepcopy(v)
        dBody[k] = v
    lList = dBody['m_PerformList']
    lExtra = dMeta.get('extra_skills') or []
    if lExtra:
        if not isinstance(lExtra, (list, tuple)):
            raise ValueError('hero %d: extra_skills must be a list of @skill sids (or {"skill": sid, "key": key})' % sid)
        lKeys = []
        lResolved = []
        for oOne in lExtra:
            iSkill, sKey = _extra_entry(sid, oOne)
            # 额外技能只能是 @skill：非生涯类型（PF_TYPE_COMMON），客户端不为它建原版输入对象，按键 / 技能栏由加载器负责
            dSkill = _skill.find_decl(iSkill)
            if dSkill is None:
                raise ValueError('hero %d: extra skill %r must be declared with @skill (extra skills are non-career skills driven by the loader)'
                                 % (sid, iSkill))
            _skill.reject_monster_skill('hero %d extra_skills' % sid, iSkill)
            if sKey is None:
                sKey = dSkill['meta'].get('key')
            if sKey is None:
                raise ValueError('hero %d: extra skill %d has no key (give "key" here or key= on its @skill)' % (sid, iSkill))
            if not isinstance(sKey, str) or not re.match(EXTRA_KEY_RE, sKey) or sKey in EXTRA_KEY_RESERVED:
                raise ValueError('hero %d: extra skill key %r is not allowed (a letter other than %s, F1-F12, Mouse3-6, Keypad0-9, Alpha5-9)'
                                 % (sid, sKey, '/'.join(EXTRA_KEY_RESERVED)))
            if sKey in lKeys:
                raise ValueError('hero %d: extra skill key %r used twice' % (sid, sKey))
            lKeys.append(sKey)
            lResolved.append({'key': sKey, 'skill': iSkill})
            # 逻辑层不按"位"校验谁能放什么技能：开始包带的是技能 SID，逻辑层只看英雄有没有这个技能（m_PerformList 里加进去即可）
            if iSkill not in lList:
                lList = tuple(lList) + (iSkill,) if isinstance(lList, tuple) else list(lList) + [iSkill]
        dBody['m_PerformList'] = lList
        decl['extra_resolved'] = lResolved
    # 形态与形态外的按键覆盖：形态的 enter 技能、形态内按键的技能、keys 里的技能都要在英雄的技能列表里（逻辑层只认英雄有的技能）
    lModeIds = dMeta.get('modes') or []
    if not isinstance(lModeIds, (list, tuple)):
        raise ValueError('hero %d: modes must be a list of @mode ids' % sid)
    lAdd = []
    from . import _mode
    for sMode in lModeIds:
        dModeDecl = None
        for dOne in _registry.declarations('mode'):
            if dOne['sid'] == sMode:
                dModeDecl = dOne
        if dModeDecl is None:
            raise ValueError('hero %d: mode %r is not declared with @mode' % (sid, sMode))
        dModeSpec = _mode.collect(dModeDecl)
        if dModeSpec['enter'] is None:
            if dMeta.get('default_mode') != sMode:
                raise ValueError('hero %d: mode %r has no enter skill, so it must be this hero\'s default_mode' % (sid, sMode))
        else:
            lAdd.append(dModeSpec['enter'])
        lAdd.extend(dBind['skill'] for _, dBind in sorted(dModeSpec['keys'].items()))
    dKeysOut = {}
    oKeys = dMeta.get('keys') or {}
    if not isinstance(oKeys, dict):
        raise ValueError('hero %d: keys must be {key: @skill sid or None}' % sid)
    for sKey, oVal in sorted(oKeys.items()):
        try:
            dBind = S.check_key_binding('hero %d' % sid, sKey, oVal, allow_none=True)
        except S.SpecError as e:
            raise ValueError(str(e))
        if dBind['skill'] is not None:
            if _skill.find_decl(dBind['skill']) is None:
                raise ValueError('hero %d: key %s skill %r must be declared with @skill' % (sid, sKey, dBind['skill']))
            lAdd.append(dBind['skill'])
        dKeysOut[sKey] = dBind
    for iSkill in lAdd:
        _skill.reject_monster_skill('hero %d modes / keys' % sid, iSkill)
        if iSkill not in lList:
            lList = tuple(lList) + (iSkill,) if isinstance(lList, tuple) else list(lList) + [iSkill]
    if lAdd:
        dBody['m_PerformList'] = lList
    for dOne in decl.get('extra_resolved') or []:
        if dOne['key'] in dKeysOut:
            raise ValueError('hero %d: key %s is used by both extra_skills and keys' % (sid, dOne['key']))
    sDefault = dMeta.get('default_mode')
    if sDefault is not None and sDefault not in lModeIds:
        raise ValueError('hero %d: default_mode %r must be one of its modes %r' % (sid, sDefault, list(lModeIds)))
    decl['modes_resolved'] = list(lModeIds)
    decl['keys_resolved'] = dKeysOut
    if dMeta.get('passives'):           # @hero(passives=)：常驻被动进技能列表（InitPerform 逐个 AddPerform 并启用）
        from . import _passive
        dBody['m_PerformList'] = lList = _passive.hero_list(sid, lList, dMeta['passives'])
    iWeapon = dMeta.get('start_weapon')
    if iWeapon is not None:
        _check_start_weapon(sid, iWeapon)
        dBody['m_InitWeapon'] = iWeapon
    dBody['m_SID'] = sid
    dBody[A.OURS] = True
    sName = A._pick_name(dMeta.get('name'))
    if sName is not None:
        dBody['m_HeroName'] = sName
    decl['career_skills'] = list(dMeta.get('career_skills') or [])
    dBody['__module__'] = HERO_MODULE % (A._platform_name(), sid)
    oCls = type('CHeroData', (oBase,), dBody)
    decl['built'] = oCls
    decl['built_key'] = tKey
    return oCls


def prepare(decls):
    for dDecl in decls:
        if dDecl['kind'] == 'hero':
            build(dDecl)


def apply_hero(decl):
    oCls = build(decl)
    A = _a()
    sid = decl['sid']
    P = _hero_pkg()
    _tables.set_item(P, 'g_Hero', sid, 1)
    _tables.set_item(P, 'g_PutHero', sid, 1)
    _tables.add_member(P, 'g_InternalPutHero', sid)
    _tables.set_item(P, 'g_FormalPutHero', sid, 1)
    # 自己的 Career：觉醒 / 祝福 / 升华按 Career 归属（这些表里没有它 = 没有原版的专属觉醒 / 祝福 / 套装；@awaken 另行注入）
    _tables.add_to_group(P, 'g_HeroCareer2Hero', oCls.m_Career, sid)
    _apply_scratch_tables(P, decl, oCls)
    sMod = HERO_MODULE % (A._platform_name(), sid)
    oMod = types.ModuleType(sMod)
    oMod.CHeroData = oCls
    setattr(oMod, A.OURS, True)
    sys.modules[sMod] = oMod
    setattr(P, 'h%d' % sid, oMod)
    oPut = A._game('cl_putdata')
    iPut = A._game('cl_commondefines').PUT_HERO
    _tables.rebind_item(oPut, 'g_PutInfo', iPut, P.g_PutHero)
    _tables.rebind_item(oPut, 'g_InterTestInfo', iPut, P.g_InternalPutHero)
    _registry.add_finalizer('cl_putdata.Init', A._init_putdata)
    _registry.add_finalizer('cl_hero.cache', _drop_cache)
    g_Own.add(sid)


def _apply_scratch_tables(P, decl, oCls):
    # 按英雄 SID 取的两张"全部技能"表缺键就 KeyError（cl_action CommonChange*PerformAttr、UpdatePerformCD 定时器、
    # bulletchange BulletChangeThrowInfiniteFire），写空列表或自己的"职业技能"；碰撞胶囊 / 寻路按模型号取（cl_modeldefine）
    sid = decl['sid']
    lCareer = list(decl.get('career_skills') or [])
    from . import _category
    # @skill(category="career")：Career 槽 + 技能列表里的职业技能 + career_skills 一起算这个英雄的"职业技能"（原版按这两张表认，见 _category）
    lSet = _category.register_hero(sid, (oCls.m_HeroPerform or {}).get('Career'), getattr(oCls, 'm_PerformList', ()), lCareer)
    if sid in _category.g_CareerSet:
        lCareer = lSet
    _tables.set_item(P, 'g_Hero2HeroCareer', sid, lCareer)
    _tables.set_item(P, 'g_Hero2HeroThrow', sid, [])
    if lCareer:
        _tables.set_item(P, 'g_Hero2SpecialCareer', sid, list(lCareer))
    oDefine = _model_define()
    iShape = oCls.m_Shape
    _tables.set_item(oDefine, 'g_ModelDefine', iShape, copy.deepcopy(oDefine.g_ModelDefine[SCRATCH_MODEL_TEMPLATE]))
    g_Models.add(iShape)
    diag('hero-scratch-register', 'sid=%d career=%d shape=%d perform_list=%r hero_perform=%r career_skills=%r init_weapon=%r' % (
        sid, oCls.m_Career, iShape, tuple(oCls.m_PerformList), oCls.m_HeroPerform, lCareer, oCls.m_InitWeapon))


def _drop_cache():
    # 数据类对象换了：游戏按 SID 缓存的实例（cl_hero.g_HeroMoudleObj）要丢掉，下次取时重新实例化
    oHero = _a()._game('cl_hero')
    dCache = getattr(oHero, 'g_HeroMoudleObj', None)
    if dCache is None:
        return
    for dDecl in _registry.declarations('hero'):
        dCache.pop(dDecl['sid'], None)


def inspect_hero(sid):
    # 从游戏自己的查找入口读回一个英雄的状态，供启动回报核对
    A = _a()
    oHero = A._game('cl_hero')
    P = _hero_pkg()
    oData = oHero.GetHeroData(sid)
    dInfo = {'found': oData is not None}
    if oData is None:
        return dInfo
    dInfo['name'] = oData.m_HeroName
    dInfo['career'] = oData.m_Career
    dInfo['shape'] = oData.m_Shape
    dInfo['init_weapon'] = oData.m_InitWeapon
    dInfo['hero_perform'] = {str(k): v for k, v in oData.m_HeroPerform.items()}
    dInfo['perform_list'] = list(oData.m_PerformList)
    oPut = A._game('cl_putdata')
    iPut = A._game('cl_commondefines').PUT_HERO
    dInfo['loaded'] = sid in P.g_Hero
    dInfo['put'] = bool(oPut.GetPutState(iPut, sid)) if hasattr(oPut, 'GetPutState') else sid in oPut.g_PutInfo[iPut]
    dInfo['listed'] = sid in oPut.GetAllPutHero() if hasattr(oPut, 'GetAllPutHero') else None
    dInfo['career_heroes'] = list(P.g_HeroCareer2Hero.get(oData.m_Career, []))
    dInfo['throw_list'] = list(P.g_Hero2HeroThrow.get(sid, []))
    dInfo['career_list'] = list(P.g_Hero2HeroCareer[sid]) if sid in P.g_Hero2HeroCareer else None
    dInfo['model_define'] = oData.m_Shape in _model_define().g_ModelDefine
    dInfo['dlc'] = sid in (A._game('cl_dlcdata').GetHero2Dlc() if _has('cl_dlcdata') else {})
    return dInfo


def _has(sName):
    try:
        importlib.import_module(sName)
        return True
    except ImportError:
        return False


# ---- 局内：mod 英雄的标记、存档点 / 容器 / 统计 ----

def _init_hero(orig, self, iHeroGrade, iPlayerGrade, iHeroSID):
    # mod 英雄：局内 m_SID 就是自己的号（按英雄号写死的比较全不命中 = 普通英雄），调原函数之前先记下 m_ModHero（InitHero 里建技能时就要认得出）
    if is_mod_hero(iHeroSID):
        self.m_ModHero = iHeroSID
        oData = _a()._game('cl_hero').GetHeroData(iHeroSID)
        if oData is not None and oData.m_MaxGrade:
            iHeroGrade = oData.m_MaxGrade        # mod 英雄始终满级（不靠存档容器里的等级：新手模式、数据迁移清零等都覆盖到）
        oRet = orig(self, iHeroGrade, iPlayerGrade, iHeroSID)
        from . import _awaken
        _awaken.on_hero_init(self)
        diag('hero-scratch-init', 'mod=%d logic_sid=%s career=%s shape=%s perform_list=%r hero_perform=%r' % (
            iHeroSID, getattr(self, 'm_SID', None), getattr(self, 'm_Career', None), getattr(self, 'm_Shape', None),
            tuple(getattr(self, 'm_PerformList', ())), getattr(self, 'm_HeroPerform', None)))
        return oRet
    return orig(self, iHeroGrade, iPlayerGrade, iHeroSID)


def diag(sKey, sText):
    n = g_DiagCount.get(sKey, 0)
    if n < DIAG_MAX:
        g_DiagCount[sKey] = n + 1
        _log.write('GFDIAG %s %s' % (sKey, sText))


def _record_report(orig, self, pid, dReport, *args, **kwargs):
    # 局内存档点：mod 英雄的不写（卸载 mod 后读档，存档点里的英雄号已不存在）
    oHero = self.GetHeroByPlayer(pid)
    if oHero is not None and getattr(oHero, 'm_ModHero', 0):
        return None
    return orig(self, pid, dReport, *args, **kwargs)


def _add_default_hero(orig, self, *args, **kwargs):
    # 登录 / 读档时把 mod 英雄放进英雄容器（满级）：不依赖存档，所以也不用写进存档
    oRet = orig(self, *args, **kwargs)
    for dDecl in _registry.declarations('hero'):
        iSID = dDecl['sid']
        if iSID in self.m_Item:
            continue
        oData = _a()._game('cl_hero').GetHeroData(iSID)
        if oData is None:
            continue
        self.AddHero(iSID, {'HG': oData.m_MaxGrade}, 'gfmod')
    return oRet


def _hero_con_save(orig, self, *args, **kwargs):
    dData = orig(self, *args, **kwargs)
    if isinstance(dData, dict) and isinstance(dData.get('Item'), dict):
        dData['Item'] = dict((k, v) for k, v in dData['Item'].items() if not is_mod_hero(k))
    return dData


def _player_hero_data(orig, self, iHero, *args, **kwargs):
    # mod 英雄的统计只在这一局的内存里，不进长期存档：给一份用完即弃的空记录
    if is_mod_hero(iHero):
        dFake = {}
        self.AddNewDataKey(self.m_DefaultHeroData, dFake)
        return dFake
    return orig(self, iHero, *args, **kwargs)


# ---- 不判空就读英雄 Career / Throw 技能的三处（CL 里确认的全部，见 modkit/docs/hero_from_scratch.md）：对任何没有该技能的英雄都安全 ----
class _NoCareerPerform(object):
    # 没有职业技能时 GetCareerPerform 的空结果：m_SID 是 None，不是任何技能号（不拿别的技能当替身）
    m_SID = None


_NO_CAREER = _NoCareerPerform()


def _skip_no_career(fn):
    def call(idx, *args, **kwargs):
        if idx is None:
            return None                 # 没有职业技能：没有要暂停 / 恢复的冷却
        return fn(idx, *args, **kwargs)
    return call


def _guard_career_check(orig, oListener, oEventCB, *args, **kwargs):
    # cl_evcon.CheckFromCareerPerform：oListener.GetCareerPerform().m_SID（遗物 5865"殊途同归"等，放任何技能都触发）
    fn = getattr(oListener, 'GetCareerPerform', None)
    if fn is not None and fn() is None:
        diag('hero-scratch-guard', 'CheckFromCareerPerform listener=%s has no career perform -> False' % getattr(oListener, 'm_ID', '?'))
        return False
    return orig(oListener, oEventCB, *args, **kwargs)


def _guard_bullet_wield(orig, oWarrior, oEventCB, *args, **kwargs):
    # cl_evact.PassiveCBChangeBulletWieldType：oWarrior.GetThrowPerform().CalAttr('BulletSID')（遗物 5762"子弹银行"，捡弹药时）
    fn = getattr(oWarrior, 'GetThrowPerform', None)
    if fn is not None and fn() is None:
        diag('hero-scratch-guard', 'PassiveCBChangeBulletWieldType warrior=%s has no throw perform -> skip' % getattr(oWarrior, 'm_ID', '?'))
        return None
    return orig(oWarrior, oEventCB, *args, **kwargs)


def _guard_survivor(orig, self, oHero, *args, **kwargs):
    # 幸存者模式 CSurvivorElement.Open/CloseChooseReward（survivorelement.py:840-842、873-875）：
    # pfobj = oHero.GetCareerPerform(); oHero.m_Perform.PauseColdDown / ReStartColdDown(pfobj.m_SID, 0)（暂停 / 恢复职业技能冷却）。
    # 没有职业技能的英雄：这一次调用里跳过这两步，其余（无敌状态、护盾 / 能量回复、异常状态计时）照原版走
    fn = getattr(oHero, 'GetCareerPerform', None)
    if fn is None or fn() is not None:
        return orig(self, oHero, *args, **kwargs)
    diag('hero-scratch-guard', 'survivor choose-reward hero=%s has no career perform -> skip career cooldown pause/resume' % getattr(oHero, 'm_ID', '?'))
    oPerform = getattr(oHero, 'm_Perform', None)
    lShadow = []
    oHero.GetCareerPerform = lambda: _NO_CAREER
    for sName in ('PauseColdDown', 'ReStartColdDown'):
        fnCD = getattr(oPerform, sName, None) if oPerform is not None else None
        if fnCD is not None:
            setattr(oPerform, sName, _skip_no_career(fnCD))
            lShadow.append(sName)
    try:
        return orig(self, oHero, *args, **kwargs)
    finally:
        oHero.__dict__.pop('GetCareerPerform', None)
        for sName in lShadow:
            oPerform.__dict__.pop(sName, None)


NULL_GUARDS = (
    ('cl_evcon', 'CheckFromCareerPerform', _guard_career_check),
    ('cl_evact', 'PassiveCBChangeBulletWieldType', _guard_bullet_wield),
    ('cl_evact.ev_passive', 'PassiveCBChangeBulletWieldType', _guard_bullet_wield),
    ('cl_warmgr.survivorelement', 'CSurvivorElement.OpenChooseReward', _guard_survivor),
    ('cl_warmgr.survivorelement', 'CSurvivorElement.CloseChooseReward', _guard_survivor),
)


def _resolvable(sModule, sAttr):
    try:
        oOwner = importlib.import_module(sModule)
    except ImportError:
        return False
    for sPart in sAttr.split('.'):
        if not hasattr(oOwner, sPart):
            return False
        oOwner = getattr(oOwner, sPart)
    return True


def install_null_guards():
    from . import _hooks
    for sModule, sAttr, fn in NULL_GUARDS:
        if _resolvable(sModule, sAttr):          # 游戏版本不同 / 测试的假游戏里没有这个模块就跳过
            _hooks.wrap(sModule, sAttr)(fn)


def install():
    from . import _hooks
    install_null_guards()
    _hooks.wrap('cl_hero', 'CBaseHero.InitHero')(_init_hero)
    _hooks.wrap('cl_warmgr.mobject', 'CWarManager.HandleRecordReport')(_record_report)
    _hooks.wrap('container.herocon', 'CHeroContainer.AddDefaultHero')(_add_default_hero)
    _hooks.wrap('container.herocon', 'CHeroContainer.Save')(_hero_con_save)
    _hooks.wrap('container.warresultcon', 'CPlayerInfo.GetHeroData')(_player_hero_data)
