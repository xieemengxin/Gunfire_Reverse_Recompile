# @skill(category=)：技能归类，让原版秘卷 / 祝福按"主要技能（职业技能、E）"认出 mod 技能。
# 原版认"主要技能"的四种依据（CL = clientlogic）彼此独立：
#   (a) 英雄的 m_HeroPerform['Career'] 那一个技能：CommonChangeCareerPerformAttr 改次数 / 冷却（cl_action/__init__.py:974，储能核心 5812 等）、
#       CommonSubCareerPerformColdTime（:2291）、EventCBSubCareerPerformColdTime（cl_evact/__init__.py:1490）、CheckFromCareerPerform（cl_evcon:2996，殊途同归 5865）；
#   (a') 按英雄 SID 查的 g_Hero2HeroCareer（iAllCareer=1 的改属性、积少成多 13727 的 UpdatePerformCD）与 g_Hero2SpecialCareer（CheckMainPerform，cl_evcon:375）；
#   (b) 技能类的 m_PFType == PF_TYPE_CAREERPF（CheckPerformType，cl_evcon:351；魔术怀表 5751 等）；
#   (c) PERFORM_START 的子消息 = 类字段 m_SubMsg（PF_SUBMSG_CAREERPF，cl_perform/mobject.py:453），以及技能自己发的 MSG_WAR_USE_CAREERPF（ac_pfative.py:8002）。
# category="career" 的做法：
#   - m_SubMsg = PF_SUBMSG_CAREERPF；施放时发 MSG_WAR_USE_CAREERPF（与原版职业技能 p1301 的 Action 相同）；
#   - 英雄的"职业技能集合" = Career 槽的技能 + 本英雄技能列表里所有 category="career" 的 @skill（+ @hero(career_skills=)），
#     写进 g_Hero2HeroCareer / g_Hero2SpecialCareer；
#   - (a) 那几个只认 Career 槽的函数：包一层，对集合里的每个技能各跑一遍原函数（跑的时候英雄的 GetCareerPerform / GetCareerPerformID 指向那个技能），
#     次数 / 冷却的改动走技能自己的 AttrChange / ModifyColdTime——与觉醒修正同一条管线（RefreshAttr -> GS2CColdTimeAdd 同步给客户端技能栏）；
#   - (b) CheckPerformType(PF_TYPE_CAREERPF) 对集合里的 mod 技能也成立。m_PFType 不改：客户端按 32769 给技能建原版职业技能的输入对象
#     （OCPlayerBase.AddPerform -> CreateCareerAttInfo 查 careerpfdata，查不到抛异常），所以只在逻辑层的判断上认它。
# 不做 category="throw"：原版次要技能的次数是背包弹药 4508（throw.py:36-54 CanUse / CostBullet 用 BulletSID），监听 THROW 子消息的 114 个脚本
# 大多按 4508 / BulletSID 改（CheckThrowBullet 直接 CalAttr('BulletSID')，没有就 KeyError），@skill 的充能模型对不上。
import importlib
import traceback

from . import _log

g_CareerSet = {}        # 英雄 SID -> [技能 SID]（Career 槽在最前）
g_ModCareer = set()     # category="career" 的 @skill
g_Depth = [0]


def _game(name):
    return importlib.import_module(name)


def begin_round(lCareerSkills):
    """每轮登记开始（_skill.prepare）：重算 category="career" 的技能；英雄的集合在写英雄表时（_hero._apply_scratch_tables）重填。
    出错回滚时 _round 的快照把 g_CareerSet / g_ModCareer 写回上一轮的内容（内层值只整体替换）。"""
    g_CareerSet.clear()
    g_ModCareer.clear()
    g_ModCareer.update(lCareerSkills)


def register_hero(iHero, iSlot, lPerforms, lExtra=()):
    """无 base 英雄：职业技能集合 = Career 槽 + 技能列表里 category="career" 的 @skill + career_skills。返回集合（写表由调用方做）。"""
    lOut = [iSlot] if iSlot else []
    for iSid in list(lPerforms) + list(lExtra):
        if (iSid in g_ModCareer or iSid in lExtra) and iSid not in lOut:
            lOut.append(iSid)
    if len(lOut) > 1 or (lOut and iSlot in g_ModCareer):
        g_CareerSet[iHero] = list(lOut)
    else:
        g_CareerSet.pop(iHero, None)
    return lOut


def career_set(oHero):
    return g_CareerSet.get(getattr(oHero, 'm_SID', None))


def _each_career(orig, oHero, *args, **kwargs):
    """对职业技能集合里的每个技能各跑一遍 orig（英雄的 GetCareerPerform / GetCareerPerformID 临时指向它）。返回 Career 槽那一遍的结果。"""
    lSet = career_set(oHero)
    if not lSet or g_Depth[0]:
        return orig(oHero, *args, **kwargs)
    oResult = None
    dSaved = {k: oHero.__dict__[k] for k in ('GetCareerPerform', 'GetCareerPerformID') if k in oHero.__dict__}
    g_Depth[0] += 1
    try:
        for i, iSid in enumerate(lSet):
            oPf = oHero.GetPerform(iSid)
            if oPf is None:
                continue
            oHero.GetCareerPerform = (lambda p=oPf: p)
            oHero.GetCareerPerformID = (lambda s=iSid: s)
            try:
                r = orig(oHero, *args, **kwargs)
            except Exception:
                _log.write('GFDIAG category career-each-error sid=%d\n%s' % (iSid, traceback.format_exc()))
                r = None
            if i == 0:
                oResult = r
    finally:
        g_Depth[0] -= 1
        for k in ('GetCareerPerform', 'GetCareerPerformID'):
            oHero.__dict__.pop(k, None)
        oHero.__dict__.update(dSaved)
    return oResult


def _change_career_attr(orig, oTarget, oLifeCycle, sAttr, iMul, iAdd, iAllCareer=0):
    # iAllCareer=1 时原函数自己按 g_Hero2HeroCareer（= 集合）逐个改，不能再套一层
    if iAllCareer:
        return orig(oTarget, oLifeCycle, sAttr, iMul, iAdd, iAllCareer)
    return _each_career(orig, oTarget, oLifeCycle, sAttr, iMul, iAdd, iAllCareer)


def _sub_cold(orig, oTarget, *args, **kwargs):
    return _each_career(orig, oTarget, *args, **kwargs)


def _from_career(orig, oListener, oEventCB, *args, **kwargs):
    if orig(oListener, oEventCB, *args, **kwargs):
        return True
    lSet = career_set(oListener)
    if not lSet:
        return False
    return _msg_pfid(oListener, oEventCB) in lSet


def _msg_pfid(oListener, oEventCB, iFlow=0):
    dMsg = oEventCB.GetCBMsgInfo()
    if 'pfid' in dMsg:
        return dMsg['pfid']
    if 'Skill' in dMsg and dMsg['Skill'] is not None:
        return dMsg['Skill'].m_Base.get('pfid')
    if iFlow and 'AID' in dMsg and 'RS' in dMsg:
        oSkill = oListener.m_Game.m_SkillMgr.GetSkill(dMsg['AID'], dMsg['RS'].Query('FromActNum', 0))
        return oSkill.m_Base.get('pfid') if oSkill else None
    return None


def _perform_type(orig, oListener, oEventCB, iPerformType, iFlow=0, *args, **kwargs):
    r = orig(oListener, oEventCB, iPerformType, iFlow, *args, **kwargs)
    if r or iPerformType != getattr(_game('cl_commondefines'), 'PF_TYPE_CAREERPF', 32769) or not g_ModCareer:
        return r
    try:
        iPf = _msg_pfid(oListener, oEventCB, iFlow)
    except Exception:
        return r
    return 1 if iPf in g_ModCareer else r


def install():
    from . import _hooks
    _hooks.wrap('cl_action', 'CommonChangeCareerPerformAttr')(_change_career_attr)
    _hooks.wrap('cl_action', 'CommonSubCareerPerformColdTime')(_sub_cold)
    _hooks.wrap('cl_evact', 'EventCBSubCareerPerformColdTime')(_sub_cold)
    _hooks.wrap('cl_evcon', 'CheckFromCareerPerform')(_from_career)
    _hooks.wrap('cl_evcon', 'CheckPerformType')(_perform_type)
