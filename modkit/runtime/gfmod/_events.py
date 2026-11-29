# 事件词表：作者写的事件名 -> 游戏消息（cl_msgcenter.MSG_*）、子消息、监听对象，以及 ctx 上能读的字段。
# 依据（CL = decompiled_data1_full/clientlogic）：
#   * 派发：cl_msgcenter.SendMsg（__init__.py:13）带子消息时依次发 (子键, 基键)，所以子消息 -1 的监听者收到全部；
#     游戏的事件控制器按"生命周期键"存回调（cl_msgcenter/mobject.py:133 / 217），同一个宿主对同一个 (消息, 子消息) 只能挂一个——_effect 把同键的 @on 合成一组。
#   * 伤害管线（cl_warrior.py）：WeaponDamage / PerformDamage -> ReceiveAttack(1967: ATTACK 给攻击者、ATTACKED 给受击者) / ReceivePerform(2001: PERFORM)
#     -> ReceiveDamage(2048: RECEIVEDAM 给攻击者、RECEIVEDAMED 给受击者；这里改 DamFactor / Halt 才影响结算) -> CalDamage
#     -> HPModifyDam(928: HP_CHANGE、DEALTOTALDAM 给攻击者、REVTOTALDAM 给受击者，只读) -> EnterDie(1334: DIE_BEFORE，可截断)
#     -> Die(1412: KILL 给击杀者、ASSISTKILL、DIE)。攻击方的战斗消息子消息 = 受击者的 m_SubAttackMsg（NORMAL=1 活物、BUILD=2 可破坏物、SUMMON=3）。
#   * 数值：消息里的伤害 / 生命是游戏内部数（面板数 × 100：CalDealTotalDam 取整到 100、GS2CPropChange 的 TYPE_LONGD100 发 (v+99)//100）；
#     ctx.amount 换成面板数（ctx.damage(...) 是造成伤害的方法，不是字段）。
#   * 暴击 = 打中弱点（DamType 带 DAM_TYPE_WEAKNESS，cl_evcon.CheckHitWeakness 同一读法，cl_evcon/__init__.py:73），倍数是武器的 CrazyEff；
#     幸运一击：LuckyHitEff > 1（cl_warrior.py:1934 CalLuckyHitEff）。
from . import _ctx

NORMAL = 'ATTACKERSUBMSG_NORMAL'        # 攻击方的战斗消息只认打活物（与原版内容一样：可破坏物 / 召唤物不触发）

# 名字 -> {'msg': 消息常量名, 'sub': None（-1，全部）| 常量名 | 整数, 'listen': self / levelctrl / warmgr, 'accept': 额外条件, 'doc': 说明}
EVENTS = {
    # 战斗：造成 / 受到伤害
    'deal_damage': {'msg': 'MSG_WAR_RECEIVEDAM', 'sub': NORMAL, 'doc': '造成伤害（结算前，每次命中每个受击者一次；ctx.damage_factor 改这次伤害）'},
    'crit': {'msg': 'MSG_WAR_RECEIVEDAM', 'sub': NORMAL, 'accept': 'crit', 'doc': '暴击（打中弱点；结算前，可改伤害）'},
    'dealt_damage': {'msg': 'MSG_WAR_DEALTOTALDAM', 'sub': NORMAL, 'doc': '造成伤害之后（实际扣掉的量，只读）'},
    'take_damage': {'msg': 'MSG_WAR_RECEIVEDAMED', 'sub': None, 'doc': '受到伤害（结算前；ctx.damage_factor(side="victim") 减伤）'},
    'took_damage': {'msg': 'MSG_WAR_REVTOTALDAM', 'sub': None, 'doc': '受到伤害之后（实际扣掉的量，只读）'},
    'weapon_hit': {'msg': 'MSG_WAR_ATTACK', 'sub': NORMAL, 'doc': '武器命中（每颗弹丸每个受击者一次）'},
    'skill_hit': {'msg': 'MSG_WAR_PERFORM', 'sub': NORMAL, 'doc': '技能命中'},
    'kill': {'msg': 'MSG_WAR_KILL', 'sub': NORMAL, 'doc': '击杀（召唤物 / 宠物的击杀不算英雄的）'},
    'assist_kill': {'msg': 'MSG_WAR_ASSISTKILL', 'sub': NORMAL, 'accept': 'not_self_kill', 'doc': '助攻（30 秒内打过、击杀者不是自己）'},
    # 生死
    'before_die': {'msg': 'MSG_WAR_DIE_BEFORE', 'sub': None, 'doc': '将要死亡（ctx.cancel() 或回血到 0 以上可免死）'},
    'die': {'msg': 'MSG_WAR_DIE', 'sub': None, 'doc': '死亡 / 倒地'},
    'dying': {'msg': 'MSG_WAR_DYING', 'sub': None, 'doc': '英雄倒地（濒死）'},
    'relife': {'msg': 'MSG_WAR_RELIFE', 'sub': None, 'doc': '复活 / 被救起'},
    'heal_received': {'msg': 'MSG_WAR_REVTOTALCURE', 'sub': None, 'doc': '受到治疗之后'},
    'shield_broken': {'msg': 'MSG_WAR_BREAKSHIELD', 'sub': None, 'doc': '护盾被打破'},
    'hp_change': {'msg': 'MSG_WAR_HP_CHANGE', 'sub': None, 'doc': '生命 / 护盾变化（ctx.is_damage 区分受伤与治疗）'},
    # 武器与技能
    'fire': {'msg': 'MSG_WAR_WEAPONFIRE', 'sub': None, 'doc': '开火（每发一次；持续射击每跳一次）'},
    'cost_bullet': {'msg': 'MSG_WAR_COSTBULLET', 'sub': None, 'doc': '消耗子弹（扣之前）'},
    'reload': {'msg': 'MSG_WAR_PERFORM_START', 'sub': 'PF_SUBMSG_FILLBULLET', 'doc': '开始换弹'},
    'reload_end': {'msg': 'MSG_WAR_PERFORM_END', 'sub': 'PF_SUBMSG_FILLBULLET', 'doc': '换弹完成'},
    'switch_weapon': {'msg': 'MSG_WAR_CHANGE_WEAPON', 'sub': None, 'doc': '切枪（拿起一把武器，含开局）'},
    'cast': {'msg': 'MSG_WAR_PERFORM_START', 'sub': None, 'doc': '使用技能（任何技能开始，含换弹；ctx.skill_sid 判断）'},
    'cast_end': {'msg': 'MSG_WAR_PERFORM_END', 'sub': None, 'doc': '技能结束'},
    # 状态
    'state_added': {'msg': 'MSG_WAR_ADDSTATE', 'sub': None, 'doc': '身上新加了一个状态实例（刷新已有的不算；ctx.state_sid）'},
    # 场景 / 关卡 / 拾取
    'enter_level': {'msg': 'MSG_WAR_PLAYERMAPLOADOK', 'sub': None, 'doc': '进入关卡（客户端加载完地图）'},
    'enter_scene': {'msg': 'MSG_WAR_ENTERSCENE', 'sub': None, 'doc': '进入场景'},
    'room_cleared': {'msg': 'MSG_LEVEL_ROOMGOAL', 'sub': None, 'listen': 'levelctrl', 'doc': '清场（一个房间的目标完成）'},
    'level_cleared': {'msg': 'MSG_WARMGR_LEVELNODEGOALOK', 'sub': None, 'listen': 'warmgr', 'doc': '本关全部完成（传送门打开）'},
    'pickup': {'msg': 'MSG_WAR_PICK', 'sub': None, 'doc': '拾取（ctx.pick_type：掉落物类型）'},
}

LISTEN = ('self', 'levelctrl', 'warmgr')


def _game(name):
    import importlib
    return importlib.import_module(name)


def names():
    return sorted(EVENTS)


def check(where, h):
    """校验 @on 的事件，返回规范化的键 (消息常量名, 子消息, 监听对象)。"""
    if h.event is not None:
        if h.msg is not None:
            raise ValueError('%s: give either an event name or msg=, not both' % where)
        if h.event not in EVENTS:
            raise ValueError('%s: unknown event %r (events: %s; other game messages: @on(msg="MSG_WAR_...", sub=...))' % (where, h.event, ', '.join(names())))
        e = EVENTS[h.event]
        return (e['msg'], e['sub'], e.get('listen', 'self'))
    if not isinstance(h.msg, str) or not h.msg.startswith('MSG_'):
        raise ValueError('%s: @on needs an event name (%s) or msg="MSG_..."' % (where, ', '.join(names())))
    sub = h.sub
    if sub == -1:
        sub = None
    if sub is not None and not isinstance(sub, str) and (isinstance(sub, bool) or not isinstance(sub, int) or not 0 < sub < 120):
        raise ValueError('%s: sub must be -1, a constant name or an integer in [1, 119]' % where)
    return (h.msg, sub, 'self')


def resolve(key):
    """键 -> (消息号, 子消息号, 监听对象)；这个版本的游戏没有这条消息 / 子消息常量时 None（跳过）。"""
    sMsg, oSub, sListen = key
    iMsg = getattr(_game('cl_msgcenter'), sMsg, None)
    if iMsg is None:
        return None
    if oSub is None:
        iSub = -1
    elif isinstance(oSub, str):
        iSub = getattr(_game('cl_commondefines'), oSub, None)
        if iSub is None:
            return None
    else:
        iSub = oSub
    return (iMsg, iSub, sListen)


# ---- ctx 字段 ----
def _msg(ctx):
    return ctx.msg if isinstance(ctx.msg, dict) else {}


def _q(rs, key, default=None):
    if rs is None:
        return default
    try:
        return rs.Query(key, default)
    except TypeError:
        v = rs.Query(key)
        return default if v is None else v
    except Exception:
        return default


def _reasons(ctx):
    d = _msg(ctx)
    lOut = []
    for oEntry in d.get('MainDam') or ():
        try:
            lOut.append(oEntry[1])
        except Exception:
            pass
    if d.get('RS') is not None:
        lOut.append(d['RS'])
    return lOut


def _dam_type(ctx):
    for rs in _reasons(ctx):
        v = _q(rs, 'DamType', 0)
        if v:
            return v
    return 0


def _flag(name, default=0):
    return getattr(_game('cl_commondefines'), name, default)


def _unit_id(ctx, iID):
    return _ctx.unit(_ctx.find(ctx.game, iID), ctx.game) if iID else None


def f_attacker(ctx):
    return _unit_id(ctx, _msg(ctx).get('AID'))


def f_victim(ctx):
    d = _msg(ctx)
    return _unit_id(ctx, d.get('CurVID', d.get('VID')))


def f_skill(ctx):
    return _msg(ctx).get('Skill')


def f_skill_sid(ctx):
    oSkill = f_skill(ctx)
    dBase = getattr(oSkill, 'm_Base', None)
    if isinstance(dBase, dict) and dBase.get('pfid'):
        return dBase['pfid']
    return _msg(ctx).get('pfid')


def f_weapon(ctx):
    """这次事件的武器（物品对象）：消息里的 ItemID，或技能的 m_Base['Weapon']；没有时 None。"""
    d = _msg(ctx)
    iItem = d.get('ItemID')
    if not iItem:
        dBase = getattr(f_skill(ctx), 'm_Base', None)
        iItem = dBase.get('Weapon') if isinstance(dBase, dict) else None
    if not iItem:
        return None
    try:
        return ctx._owner.m_WieldCon.GetItemByID(iItem)
    except Exception:
        return None


def f_weapon_sid(ctx):
    d = _msg(ctx)
    if d.get('ItemSID'):
        return d['ItemSID']
    return getattr(f_weapon(ctx), 'm_SID', None)


def f_amount(ctx):
    """数量（面板数）：伤害消息结算前是这次的基础伤害（MainDam 之和），结算后是实际扣掉的量；治疗消息是实际回的量。"""
    d = _msg(ctx)
    if 'TotalCure' in d:
        return sum(d.get('TotalCure') or ()) / float(_ctx.SCALE)
    if 'TotalDam' in d:
        try:
            return _game('cl_formula').CalDealTotalDam(d) / float(_ctx.SCALE)
        except Exception:
            return sum(d.get('TotalDam') or ()) / float(_ctx.SCALE)
    iSum = 0
    for oEntry in d.get('MainDam') or ():
        try:
            iSum += oEntry[0]
        except Exception:
            pass
    return iSum / float(_ctx.SCALE)


def f_crit(ctx):
    iWeak = _flag('DAM_TYPE_WEAKNESS', 1)
    return any(_q(rs, 'DamType', 0) & iWeak for rs in _reasons(ctx))


def f_lucky(ctx):
    d = _msg(ctx)
    if d.get('LuckyHitEff', 1) > 1:
        return True
    return any((_q(rs, 'LuckyHitEff', 1) or 1) > 1 for rs in _reasons(ctx))


ELEMENT_OF = (('DAM_TYPE_TRUE', 'true'), ('DAM_TYPE_FIRE', 'fire'), ('DAM_TYPE_CORRISION', 'corrosion'), ('DAM_TYPE_THUNDER', 'thunder'), ('DAM_TYPE_NORMAL', 'normal'))
SOURCE_OF = (('DAM_TYPE_WEAPON', 'weapon'), ('DAM_TYPE_PERSISTENCE', 'state'), ('DAM_TYPE_PERFORM', 'skill'), ('DAM_TYPE_SCENE', 'scene'))


def f_element(ctx):
    iType = _dam_type(ctx)
    for sName, sOut in ELEMENT_OF:
        iBit = _flag(sName, 0)
        if iBit and iType & iBit:
            return sOut
    return None


def f_damage_source(ctx):
    """伤害来源：weapon / skill / state（持续伤害）/ scene。"""
    iType = _dam_type(ctx)
    for sName, sOut in SOURCE_OF:
        iBit = _flag(sName, 0)
        if iBit and iType & iBit:
            return sOut
    return None


def f_explosion(ctx):
    d = _msg(ctx)
    if d.get('Explosion'):
        return True
    return any(_q(rs, 'Explosion', 0) for rs in _reasons(ctx))


def f_killed(ctx):
    return bool(_msg(ctx).get('DieData'))


def f_state_sid(ctx):
    return _msg(ctx).get('StateSID')


def f_state_id(ctx):
    return _msg(ctx).get('StateID')


def f_is_damage(ctx):
    return bool(_msg(ctx).get('IsDam'))


def f_level_id(ctx):
    return _msg(ctx).get('LevelID')


def f_pick_type(ctx):
    return _msg(ctx).get('Type')


def f_hold(ctx):
    return _msg(ctx).get('HoldType')


FIELDS = {
    'attacker': f_attacker, 'victim': f_victim, 'skill': f_skill, 'skill_sid': f_skill_sid, 'weapon': f_weapon, 'weapon_sid': f_weapon_sid,
    'amount': f_amount, 'crit': f_crit, 'lucky': f_lucky, 'element': f_element, 'damage_source': f_damage_source, 'explosion': f_explosion,
    'killed': f_killed, 'state_sid': f_state_sid, 'state_id': f_state_id, 'is_damage': f_is_damage,
    'level_id': f_level_id, 'pick_type': f_pick_type, 'hold': f_hold,
    # 状态宿主（ctx.state 是 _state.StateView）
    'stacks': lambda ctx: ctx.state.stacks if ctx.state is not None else 0,
    'source': lambda ctx: ctx.state.source if ctx.state is not None else None,
    'remaining': lambda ctx: ctx.state.remaining if ctx.state is not None else None,
}

ACCEPT = {
    'crit': f_crit,
    'not_self_kill': lambda ctx: _msg(ctx).get('AID') != getattr(ctx._owner, 'm_ID', None),
}


LIVE = ('stacks', 'remaining')          # 回调里会变的字段（加层之后再读）：不缓存


def field(ctx, name):
    if name in ctx._cache:
        return ctx._cache[name]
    fn = FIELDS.get(name)
    if fn is None:
        raise AttributeError('ctx has no field %r (fields: %s)' % (name, ', '.join(sorted(FIELDS))))
    v = fn(ctx)
    if name not in LIVE:
        ctx._cache[name] = v
    return v


def accept(ctx, h):
    """事件自带的条件（如 crit 只认打中弱点）。"""
    e = EVENTS.get(h['event'])
    if e is None or not e.get('accept'):
        return True
    try:
        return bool(ACCEPT[e['accept']](ctx))
    except Exception:
        return False
