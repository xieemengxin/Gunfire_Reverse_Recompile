# 按主武器的输出结算节点伤害（节点 damage 的声明式写法 {"kind", "base": "att" | "shot" | "dps" | "skill", "scale", "fallback"}，见 _skillspec 文件末）。
# 逻辑层原版依据（反编译 clientlogic）：
#   * 一发子弹 = 武器物品属性 Att（QueryAttr：等级成长 + 铭刻 / 秘卷的属性修正）× WeaponDamage 的百分比（cl_formula.py:126-141、:144）；
#     射速 = CPerformComponent.GetSteadyAttCDNoFire（cl_item/component/comperform.py:158-170），连发数 / 间隔取 AttPerform 或 QueryTmp('RepeatInfo')。
#   * 技能缓存 / 事件在 CSkill.Init 合并 pfobj.GetMyItem() 的（cl_perform/skill.py:124-137）；理由里的 Item 也取它（cl_warrior.py:225-239 AttReason）。
#     武器铭刻的快照事件挂在武器的 Perform 组件上（cl_action/__init__.py:382-403），MSG_WAR_ATTACK 时由 SkillCacheEvent 触发（cl_msgcenter/mobject.py:581-595）。
#     所以本技能的 GetMyItem 返回"输出来源"那把武器：它的 CrazyEff / LuckyHit / 元素 / 铭刻事件随这次施放生效（原版"爆破子弹" commonative/p1668 的 m_UseCurWeapon 同一机制）。
#   * "来自武器"的秘卷 / 状态看 m_Base['Weapon']（cl_evcon/__init__.py:322-337 CheckFromWeapon、:3716-3730 CheckEventWeapon）：
#     结算这一击期间把它设成来源武器（同原版开枪：C2GSSkillStart 把武器号写进 Weapon，cl_perform/net.py:224-246），结算完还原——
#     不能整个施放都设：英雄的 GetPerform(pfid, Weapon) 会去武器的技能表里找（cl_hero/__init__.py:1243-1257），节点里按它取技能对象的地方会找不到。
#   * 形态（@mode）内：变身时手持的主武器定下，形态内不变（_mode 的进入 / 退出通知）；那把不在了就回退到技能自己的 Att。
#     收枪（weapon_down）只是客户端动作（CActionBase.AllWeaponDown -> HeroMotionCtrl.AllDown_MianWeapon），逻辑层的手持武器不变；形态禁换枪（FORBID_SWITCHWEAPON）。
# 日志：GFDIAG wdamage …
import traceback

from . import _log
from . import _skillspec as S

LOCK_ATTR = '_gfmod_mode_weapon'       # 英雄身上：(形态 id, 变身时手持的主武器物品号；0 = 没有)
CACHE = 'wout'                         # 技能缓存（_skill._cache）里的输出快照
DIAG_MAX = 6
g_Diag = {}


def _game(name):
    import importlib
    return importlib.import_module(name)


def diag(key, text, limit=DIAG_MAX):
    n = g_Diag.get(key, 0)
    if n >= limit:
        return
    g_Diag[key] = n + 1
    _log.write('GFDIAG wdamage %s' % text)


# ---- 形态：变身时定下主武器 ----
def _cur_weapon(oHero):
    oCon = getattr(oHero, 'm_WieldCon', None)
    if oCon is None:
        return None
    try:
        return oCon.GetCurWeapon()
    except Exception:
        return None


def _on_mode(oHero, sId, bOn):
    if bOn:
        oItem = _cur_weapon(oHero)
        iID = getattr(oItem, 'm_ID', 0) if oItem is not None else 0
        setattr(oHero, LOCK_ATTR, (sId, iID))
        _log.write('GFDIAG wdamage stance-lock hero=%s mode=%s weapon=%s' % (getattr(oHero, 'm_ID', '?'), sId, _name(oItem)))
    elif hasattr(oHero, LOCK_ATTR):
        try:
            delattr(oHero, LOCK_ATTR)
        except Exception:
            setattr(oHero, LOCK_ATTR, None)


def install():
    from . import _mode
    if _on_mode not in _mode.g_Listeners:
        _mode.g_Listeners.append(_on_mode)


install()


# ---- 输出来源：哪把武器、能不能用 ----
def _name(oItem):
    if oItem is None:
        return 'none'
    return '%s/%s' % (getattr(oItem, 'm_SID', '?'), getattr(oItem, 'm_ID', '?'))


def _attr(oItem, sAttr):
    for sFn in ('QueryAttrNet', 'QueryAttr'):
        fn = getattr(oItem, sFn, None)
        if fn is None:
            continue
        try:
            v = fn(sAttr)
            return v if S._is_num(v) else 0
        except Exception:
            continue
    return 0


def unusable(oItem):
    """这把武器不能作为输出来源的原因；能用返回 None。"""
    if oItem is None:
        return 'no-weapon'
    try:
        iMain = _game('cl_item.defines').EQUIP_TYPE_MAINWEAPON
        if oItem.Type() & iMain != iMain:
            return 'not-main-weapon(type=%s)' % oItem.Type()      # 基础武器位（初始 / 锻造的那把）等：原版 ValidOpenDualWield 同一判别
    except Exception:
        return 'type-error'
    if _attr(oItem, 'Att') <= 0 or _attr(oItem, 'AttSpeed') <= 0:
        return 'no-damage(att=%s speed=%s)' % (_attr(oItem, 'Att'), _attr(oItem, 'AttSpeed'))
    return None


def source_of(oHero):
    """英雄技能的输出来源：(物品或 None, 来源说明)。形态内是变身时手持的那把（不在了 -> None），否则是当前手持的主武器。"""
    if oHero is None:
        return None, 'no-hero'
    from . import _mode
    tLock = getattr(oHero, LOCK_ATTR, None)
    sMode = _mode.mode_of(oHero)
    if sMode is not None and tLock and tLock[0] == sMode:
        if not tLock[1]:
            return None, 'stance(no-main-weapon-at-enter)'
        oCon = getattr(oHero, 'm_WieldCon', None)
        oItem = oCon.GetItemByID(tLock[1]) if oCon is not None else None
        return oItem, 'stance' if oItem is not None else 'stance(weapon-%s-gone)' % tLock[1]
    return _cur_weapon(oHero), 'current'


def usable_source(oHero):
    oItem, sFrom = source_of(oHero)
    return (oItem if oItem is not None and unusable(oItem) is None else None), sFrom


def make_get_my_item(oBase):
    """技能类的 GetMyItem：输出来源能用就返回它（技能缓存 / 事件 / 理由里的 Item 都跟它），否则照原版（m_UseCurWeapon：当前主武器）。"""
    fnBase = getattr(oBase, 'GetMyItem', None)

    def GetMyItem(self):
        try:
            oHero = self.m_Game.GetObject(self.m_Owner)
            oItem, _ = usable_source(oHero)
            if oItem is not None:
                return oItem
        except Exception:
            diag('getmyitem-error', 'get-my-item-error\n%s' % traceback.format_exc(), 3)
        return fnBase(self) if fnBase is not None else None
    return GetMyItem


def _repeat(oItem):
    """连发数 / 连发间隔：武器 Perform 组件的 AttPerform（m_RepeatCnt / m_RepeatCold），被 QueryTmp('RepeatInfo') 临时改过时取它（comperform.py:150、165）。"""
    oCom = None
    try:
        oCom = oItem.GetComponent('Perform')
    except Exception:
        pass
    iCnt, iCold = getattr(oCom, 'm_RepeatCnt', 1) or 1, getattr(oCom, 'm_RepeatCold', 0) or 0
    try:
        t = oItem.QueryTmp('RepeatInfo', ('', iCnt, iCold))
        if isinstance(t, (tuple, list)) and len(t) == 3:
            iCnt, iCold = t[1], t[2]
    except Exception:
        pass
    return iCnt, iCold


def output_of(oItem):
    """这把武器此刻的输出（_skillspec.weapon_output），带上物品号；不造成伤害返回 None。"""
    iCnt, iCold = _repeat(oItem)
    dOut = S.weapon_output(_attr(oItem, 'Att'), _attr(oItem, 'Trajectory'), _attr(oItem, 'AttSpeed'), iCnt, iCold)
    if dOut is not None:
        dOut['item'] = getattr(oItem, 'm_ID', 0)
        dOut['sid'] = getattr(oItem, 'm_SID', 0)
        dOut['elem'] = getattr(oItem, 'm_ElementType', None)      # 武器的元素（铭刻改元素时 CElementType 刷新它；weapon.AttrCache 的 ElementType 同值）
    return dOut


# ---- 这次施放的快照 ----
def _hero(oSkill):
    fn = getattr(oSkill, 'GetAttack', None)
    if fn is not None:
        try:
            return fn()
        except Exception:
            pass
    try:
        return oSkill.m_Game.GetObject(oSkill.m_Base['AID'])
    except Exception:
        return None


def _state(oSkill):
    from . import _skill
    return _skill._cache(oSkill)


def snapshot(oSkill, iSID=0, bWeaponKind=False):
    """施放时定下输出来源与数值（与技能缓存同一时刻：Init 合并 GetMyItem 之后就是 Action）。返回 {输出…} 或 None（回退）。"""
    dState = _state(oSkill)
    if CACHE in dState:
        return dState[CACHE]
    oHero = _hero(oSkill)
    oItem, sFrom = None, 'no-hero'
    if bWeaponKind:
        # 武器技能：开火的那把（C2GSSkillStart 写进 m_Base['Weapon']），没有时当前主武器
        oCon = getattr(oHero, 'm_WieldCon', None)
        iW = (getattr(oSkill, 'm_Base', None) or {}).get('Weapon')
        oItem = oCon.GetItemByID(iW) if oCon is not None and iW else None
        sFrom = 'firing'
        if oItem is None:
            oItem, sFrom = _cur_weapon(oHero), 'current'
    elif oHero is not None:
        oItem, sFrom = source_of(oHero)
    sWhy = unusable(oItem)
    dOut = None
    if sWhy is None:
        try:
            dOut = output_of(oItem)
        except Exception:
            sWhy = 'output-error'
            diag('output-error', 'output-error sid=%s weapon=%s\n%s' % (iSID, _name(oItem), traceback.format_exc()), 3)
    if dOut is not None:
        dOut['from'] = sFrom
        diag('snap-%s-%s' % (iSID, dOut['sid']), 'snapshot sid=%s hero=%s weapon=%s from=%s att=%d trajectory=%.2f shots/s=%.3f shot=%d dps=%d elem=%s'
             % (iSID, getattr(oHero, 'm_ID', '?'), _name(oItem), sFrom, dOut['Att'], dOut['Trajectory'], dOut['ShotsPerSecond'],
                dOut['ShotDamage'], dOut['DPS'], dOut['elem']))
    else:
        dState['wout_why'] = '%s %s' % (sFrom, sWhy)
        diag('fallback-%s-%s' % (iSID, sWhy.split('(')[0]), 'fallback sid=%s hero=%s weapon=%s from=%s why=%s (using the skill\'s own Att)'
             % (iSID, getattr(oHero, 'm_ID', '?'), _name(oItem), sFrom, sWhy))
    dState[CACHE] = dOut
    return dOut


def value(oSkill, sName, iSID=0, bWeaponKind=False):
    """节点回调里读这次施放的武器输出：'Att' / 'Trajectory' / 'ShotDamage' / 'ShotsPerSecond' / 'DPS'；没有可用的主武器时为 None。"""
    dOut = snapshot(oSkill, iSID, bWeaponKind)
    return None if dOut is None else dOut.get(sName)


# ---- 一次命中的伤害数 ----
def _base_pellets(cls, oSkill):
    """霰弹按声明的弹丸数分（觉醒加的弹丸是额外加伤害，同原版多出来的弹道每条打满）；W 绑定的先按武器属性换算。"""
    if getattr(cls, '_gf_kind', None) != 'RayCast':
        return 1
    oP = (getattr(cls, '_gf_fixed', None) or {}).get('pellets', 1)
    if isinstance(oP, dict) and 'w' in oP:
        from . import _skill
        oP = S.resolve_w({'p': oP}, lambda a: _skill._weapon_attr(oSkill, a))['p']
    try:
        return max(1, int(oP))
    except Exception:
        return 1


def amount(cls, oSkill, spec, ratio=1.0):
    """这一下的伤害数（游戏内部单位）与说明：底数 × scale ×（霰弹）1 / 声明的弹丸数 × 距离衰减 × 倍率。
    返回 (伤害数, 来源武器的快照或 None, 说明)。"""
    from . import _skill
    iSID = getattr(cls, '_gf_sid', 0)
    fSkillAtt = (getattr(oSkill, 'm_Cache', None) or {}).get('Att', 0) or 0
    oSource = None
    if spec['base'] == 'skill':
        fTotal, sSrc = float(fSkillAtt) * spec['scale'], 'skill'
    else:
        dOut = snapshot(oSkill, iSID, getattr(cls, '_gf_weapon', False))
        if dOut is not None:
            fTotal, sSrc = dOut[S.BASE_KEY[spec['base']]] * spec['scale'], 'weapon:%s' % dOut['sid']
            oSource = dOut
        else:
            fTotal, sSrc = float(fSkillAtt) * spec['fallback'], 'fallback:%s' % _state(oSkill).get('wout_why', '?')
    iShare = _base_pellets(cls, oSkill)
    fK = _skill.pellet_scale(oSkill)
    try:
        fRatio = float(ratio)
    except (TypeError, ValueError):
        fRatio = 1.0
    fAtt = fTotal / iShare * fK * fRatio
    return int(round(fAtt)), oSource, 'base=%s src=%s total=%d share=1/%d falloff=%.3f ratio=%.3f' % (spec['base'], sSrc, fTotal, iShare, fK, fRatio)


def deal(cls, oSkill, spec, ratio=None, explosion=None):
    """声明式 damage 的结算：cls.deal(skill) / cls.deal(skill, 倍率)，或没写 Hit 时平台自动调。explosion：None 跟节点的 explosion。"""
    from . import _skill
    iAtt, dSource, sInfo = amount(cls, oSkill, spec, 1.0 if ratio is None else ratio)
    iSID = getattr(cls, '_gf_sid', 0)
    diag('deal-%s-%s-%s' % (iSID, cls.m_SID, sInfo.split(' ')[1]), 'deal sid=%s node=%s kind=%s %s att=%d'
         % (iSID, cls.m_SID, spec['kind'], sInfo, iAtt), 4)
    if iAtt <= 0:
        return False
    if spec['kind'] == 'skill':
        _game('cl_action').PerformDamage(oSkill, {'Att': iAtt})
        return True
    dVals = _skill._cache(oSkill)['nodes'].get(cls.m_SID) or getattr(cls, '_gf_fixed', {})
    bBoom = bool(dVals.get('explosion', False)) if explosion is None else bool(explosion)
    return _skill.settle_weapon(oSkill, iAtt, dSource, bBoom)     # 爆炸节点同 fx.weapon_damage(explosion=True)
