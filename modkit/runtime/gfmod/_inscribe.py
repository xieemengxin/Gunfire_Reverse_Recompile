# 初始武器位（装备容器第 3 位）的 mod 基础武器：可带铭刻、被工匠升级、蚀刻。依据与取舍见 modkit/docs/weapon_tables.md「基础武器带铭刻」。
#
# 原版 1202"熔炉"不带铭刻，是因为四处独立的限制：
#   1. 配置里没有 'Inscription' 组件（铭刻的创建、随机、存档、发包都挂在这个组件上）；
#   2. CWeapon 的 CanUpgrade / CanRecast / CanUpgradeInscription / CanExtraInscription / CanEnhance 都要求 m_Type 带主武器位，
#      基础武器（EQUIP_TYPE_FUNDAMENTALWEAPON）一律返回 0；
#   3. 工匠 NPC 的列表只取装备容器里的主武器位（位置 1、2）；
#   4. 强化（weaponenhance）的排除表按 SID 排除 1202。
# 声明了 inscribable=True 的 mod 基础武器逐项放开；原版 1202 与没声明的 mod 基础武器完全不变。
#
# 做法：武器配置类带自己的 Create（造一个 CFundamentalWeapon 的子类实例，覆盖 Can* 与升级 / 存档），
# 铭刻组件按 m_ComponentAttr 里的 'Inscription' 键创建（原版代码不动）；工匠列表与"双子铭刻"两处在函数外面包一层。
# m_Type 保持 EQUIP_TYPE_FUNDAMENTALWEAPON：开局不耗弹、不可丢弃、可被替换等基础武器行为一律不变。
import copy
import importlib

from . import _log
from . import _registry

MAX_INSCRIPTIONS = 6          # cominscription.MAX_INSCRIPTION_NUM
GRADE_KEY = 'GfUp'            # 存档里记"工匠升级累计等级"的键（CWeapon.Save 的字典里）
FLAG = 'm_GfInscribable'      # 配置类 / 实例上的标记

g_ItemCls = None


def _game(name):
    return importlib.import_module(name)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def check_meta(sid, dMeta):
    # 声明的参数校验（运行时与构建工具共用同一套规则的运行时一侧）
    bInsc = dMeta.get('inscribable')
    if bInsc is not None and not isinstance(bInsc, bool):
        raise ValueError('weapon %d: inscribable must be True or False, got %r' % (sid, bInsc))
    iStart = dMeta.get('start_inscriptions')
    if iStart is not None and (not _is_int(iStart) or not 0 <= iStart <= MAX_INSCRIPTIONS):
        raise ValueError('weapon %d: start_inscriptions must be an integer 0-%d, got %r' % (sid, MAX_INSCRIPTIONS, iStart))
    lTags = dMeta.get('tags')
    if lTags is not None and (not isinstance(lTags, (list, tuple)) or not lTags or any(not _is_int(t) or t <= 0 for t in lTags)):
        raise ValueError('weapon %d: tags must be a non-empty list of positive integers, got %r' % (sid, lTags))
    if not bInsc and (iStart is not None):
        raise ValueError('weapon %d: start_inscriptions only works with inscribable=True' % sid)


def is_inscribable(sid):
    for dDecl in _registry.declarations('weapon'):
        if dDecl['sid'] == sid:
            return bool(dDecl['meta'].get('inscribable'))
    return False


def prepare_body(sid, dMeta, dBody, oBase):
    # 在建武器配置类时调用：校验、补铭刻组件、设标签、挂上自己的 Create。dBody 原地修改
    check_meta(sid, dMeta)
    lTags = dMeta.get('tags')
    if lTags is not None:
        dBody['m_ClassifyTag'] = tuple(lTags)
    if not dMeta.get('inscribable'):
        return
    iFund = _game('cl_commondefines').EQUIP_TYPE_FUNDAMENTALWEAPON
    iType = dBody.get('m_Type', getattr(oBase, 'm_Type', 0))
    if iType != iFund:
        raise ValueError('weapon %d: inscribable only applies to a fundamental (initial-slot) weapon; base %r is not one '
                         '(use base=1202 or another mod base weapon)' % (sid, getattr(oBase, 'm_SID', None)))
    dComp = copy.deepcopy(dBody.get('m_ComponentAttr', getattr(oBase, 'm_ComponentAttr', None)) or {})
    dComp.setdefault('Inscription', {})
    dComp.setdefault('Enhance', {})
    dBody['m_ComponentAttr'] = dComp
    dBody[FLAG] = True
    dBody['m_GfStartInscriptions'] = dMeta.get('start_inscriptions')
    dBody['Create'] = classmethod(_create)


def _create(cls, oGame, iTemp=0, iGrade=1, iPointID=0, dTmp=None):
    # 对应 weapondata.CWeaponData.Create，只是实例类换成带铭刻放开的子类；
    # 开局铭刻条数通过物品的临时数据交给铭刻组件（组件构造时读）：'InscriptionNum' 指定条数，'NotInitInscription' 表示不生成
    dTmp = dict(dTmp) if dTmp else {}
    iStart = getattr(cls, 'm_GfStartInscriptions', None)
    if iStart is not None and 'InscriptionNum' not in dTmp and 'NotInitInscription' not in dTmp:
        if iStart > 0:
            dTmp['InscriptionNum'] = iStart
        else:
            dTmp['NotInitInscription'] = 1
    oItem = item_class()(oGame, iTemp, iPointID, dTmp)
    cls.InitItemData(oItem)
    oItem.Init(iGrade)
    _log.write('base weapon created sid=%s inscriptions=%s grade=%s' % (
        getattr(cls, 'm_SID', None), _count(oItem), getattr(oItem, 'm_BaseGrade', None)))
    return oItem


def _count(oItem):
    oCom = oItem.GetComponent('Inscription')
    return len(oCom.m_Inscription) if oCom else -1


def item_class():
    global g_ItemCls
    oFund = _game('cl_item.weapon').CFundamentalWeapon
    if g_ItemCls is None or g_ItemCls.__mro__[1] is not oFund:
        g_ItemCls = _make_item_class(oFund)
    return g_ItemCls


def _make_item_class(oFund):
    itemdef = _game('cl_item.defines')

    class CModBaseWeapon(oFund):
        # 带铭刻的 mod 基础武器实例。等级规则：基础等级 = 原版公式（两把主武器里较低的等级）+ 在工匠处累计升的级数
        m_GfInscribable = True

        def __init__(self, *args, **kwargs):
            super(CModBaseWeapon, self).__init__(*args, **kwargs)
            self.m_ModGradeBonus = 0

        def _as_main(self, sName, *args):
            # 父类的判断第一句是 m_Type 带主武器位，其余逻辑与主武器相同：以主武器类型执行，结束立即还原
            oSaved = self.__dict__.get('m_Type')
            self.m_Type = itemdef.EQUIP_TYPE_MAINWEAPON
            try:
                return getattr(super(CModBaseWeapon, self), sName)(*args)
            finally:
                if oSaved is None:
                    self.__dict__.pop('m_Type', None)
                else:
                    self.m_Type = oSaved

        def CanUpgrade(self):
            return self._as_main('CanUpgrade')

        def CanRecastGemini(self):
            return 0       # 双子铭刻要两把主武器配对，第 3 位不参与（见模块末尾的两处包装）

        def CanRecast(self):
            return self._as_main('CanRecast')

        def CanUpgradeInscription(self, dArgs):
            return self._as_main('CanUpgradeInscription', dArgs)

        def CanExtraInscription(self):
            return self._as_main('CanExtraInscription')

        def CanEnhance(self):
            return self._as_main('CanEnhance')

        def Upgrade(self, iLevel=1, iNotify=1):
            # 父类先改基础等级、再广播"武器等级变了"，基础武器自己听着这条广播并按公式重算等级——
            # 所以"累计升级"必须在父类动手之前记好，否则重算会把刚升的级盖回去
            oOwner = self.GetOwner()
            if iLevel == 1:
                iLevel = oOwner.Query('ForceSetWeaponUpgradeLevel', 1) if oOwner else 1
            if self.m_MaxGrade and self.m_Grade + iLevel > self.m_MaxGrade:
                iLevel = self.m_MaxGrade - self.m_Grade
            if iLevel > 0:
                self.m_ModGradeBonus += iLevel
            return super(CModBaseWeapon, self).Upgrade(iLevel, iNotify)

        def FundamentalChangeWeapon(self, oOwner):
            iGrade = _game('cl_formula').GetResultByData(oOwner, self.m_GradeFormula, {})
            self.SetBaseGrade(iGrade + self.m_ModGradeBonus)

        def Save(self):
            dData = super(CModBaseWeapon, self).Save()
            if self.m_ModGradeBonus:
                dData[GRADE_KEY] = self.m_ModGradeBonus
            return dData

        def Load(self, dData):
            super(CModBaseWeapon, self).Load(dData)
            self.m_ModGradeBonus = dData.get(GRADE_KEY, 0) if dData else 0

    return CModBaseWeapon


# ---- 强化（weaponenhance）的 SID 排除表 ----
# 原版 1202 写在每个强化的 m_ExcludeList[2]（不适用的武器 SID）里。不带铭刻的 mod 基础武器照 1202 办（加进同样的表），
# 带铭刻的不加（它按完整武器对待，强化适用与否由标签决定）。改的是类属性，begin_round 时由 _apply 统一还原。
def exclude_from_enhance(iSID):
    A = _a()
    try:
        oLoad = _game('cl_perform.load')
        lEnhance = list(oLoad.GetWeaponEnhanceLib())
    except (ImportError, AttributeError):
        return
    oPerform = _game('cl_perform')
    for iEnhance in lEnhance:
        oCls = oPerform.GetPerformModule(iEnhance)
        tExclude = getattr(oCls, 'm_ExcludeList', None)
        if oCls is None or not isinstance(tExclude, tuple) or len(tExclude) != 3 or 1202 not in tExclude[2] or iSID in tExclude[2]:
            continue
        A._remember(oCls, 'm_ExcludeList')
        oCls.m_ExcludeList = (tExclude[0], tExclude[1], tuple(tExclude[2]) + (iSID,))


def _a():
    from . import _apply
    return _apply


# ---- 工匠列表 ----
def _smith_refresh_option(orig, self, oHero, *args, **kwargs):
    # 原函数只取容器里的主武器位；只在这一次调用里让容器多报第 3 位的带铭刻基础武器
    oCon = getattr(oHero, 'm_WieldCon', None)
    oFund = None
    if oCon is not None:
        oFund = oCon.GetItemByType(_game('cl_item.defines').EQUIP_TYPE_FUNDAMENTALWEAPON)
        if oFund is not None and not getattr(oFund, FLAG, False):
            oFund = None
    if oFund is None:
        return orig(self, oHero, *args, **kwargs)
    oMain = _game('cl_item.defines').EQUIP_TYPE_MAINWEAPON
    fnOrig = type(oCon).GetAllItemByType

    def shim(iType):
        lItem = fnOrig(oCon, iType)
        if iType == oMain and oFund not in lItem:
            lItem = list(lItem) + [oFund]
        return lItem

    oCon.GetAllItemByType = shim
    try:
        return orig(self, oHero, *args, **kwargs)
    finally:
        oCon.__dict__.pop('GetAllItemByType', None)


# ---- 双子铭刻 ----
def _gemini_partner(orig, self, *args, **kwargs):
    # 原函数在位置 1、2 里找"另一把"，第 3 位的武器会错把位置 1 当成搭档
    if getattr(self.m_Item, FLAG, False):
        return None
    return orig(self, *args, **kwargs)


def _rest_type_num(orig, self, iType, *args, **kwargs):
    # 第 3 位的武器不生成双子铭刻（配不了对，生成了也永远不生效）
    if getattr(self.m_Item, FLAG, False) and iType == _game('cl_commondefines').INSCRIPTION_TYPE_GEMINI:
        return 0
    return orig(self, iType, *args, **kwargs)


def install():
    from . import _hooks
    _hooks.wrap('cl_npc.smithnpc', 'CSmithNpc.RefreshOption')(_smith_refresh_option)
    _hooks.wrap('cl_item.component.cominscription', 'CInscriptionComponent.GetAnotherWeaponInscriptionCom')(_gemini_partner)
    _hooks.wrap('cl_item.component.cominscription', 'CInscriptionComponent.GetRestTypeNum')(_rest_type_num)
