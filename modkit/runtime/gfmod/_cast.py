# 被动 / 状态发起的即时效果与"服务器发起的技能"。
#   * fx.cast(owner, sid, target=)：游戏自己的技能（或 @attack 派生的技能）按"服务器校验"放出——与原版 cl_evact.EventCBUsePerformEvtTarget
#     （cl_evact/__init__.py:4400）同一做法：owner.GetPerformIfNoThenNew(sid) 取 / 建技能实例，cl_war.UsePerform(owner, 技能, {'VID', 'Custom'})；
#     数据里没有客户端节点数据（Net），CSkill.Init 判成 CRT_CHECK_SERVER，节点在逻辑层自己检测（cl_perform/skill.py）。
#     @skill 现在只有客户端校验一种模式（节点的 InitSuccess 没有客户端数据时 Halt：gfmod-no-client），所以对 @skill 号这里先拒绝并记一条
#     GFDIAG passive cast-unsupported；衔接点：@skill(host="triggered") 落地后，在 SERVER_CAST 里登记它的号即可走同一条路（见 docs/passive_and_state.md）。
#   * fx.hit / fx.area：不需要节点图的即时伤害（_ctx.damage = CWarrior.ReceiveDamage，伤害系数 / 抗性 / 飘字 / 击杀归属齐全），area 用游戏的
#     cl_math.GetAttackTargetList(球形) 取范围内的活物（与 EventGetRangeTargetByFightType 同一做法），可顺带加状态。
from . import _ctx
from . import _log

SERVER_CAST = set()        # 支持服务器发起的 @skill 号（@skill(host="triggered") 实现后由它登记；本轮为空）


def _game(name):
    import importlib
    return importlib.import_module(name)


def _is_mod_skill(iSid):
    from . import _skill
    return _skill.find_decl(iSid) is not None


def cast(owner, sid, target=None, data=None):
    """以服务器发起的方式放一个技能。target：目标（对象 / Unit / ID）；data：并进 dData['Custom'] 的参数。返回 True 表示游戏接受了这次施放。"""
    oOwner = _ctx.raw_of(owner)
    if isinstance(sid, bool) or not isinstance(sid, int):
        raise ValueError('fx.cast: sid must be a skill sid, got %r' % (sid,))
    if _is_mod_skill(sid) and sid not in SERVER_CAST:
        _log.write('GFDIAG passive cast-unsupported sid=%d owner=%s: @skill is client-checked only (server-cast mode not implemented yet); '
                   'use fx.hit / fx.area / fx.state for instant effects' % (sid, getattr(oOwner, 'm_ID', '?')))
        return False
    oTarget = _ctx.raw_of(target) if not isinstance(target, int) or isinstance(target, bool) else _ctx.find(oOwner.m_Game, target)
    try:
        oPf = oOwner.GetPerformIfNoThenNew(sid)
    except Exception:
        _log.write('GFDIAG passive cast-error sid=%d (perform)\n' % sid)
        return False
    if oPf is None:
        _log.write('GFDIAG passive cast-fail sid=%d owner=%s: no such skill' % (sid, getattr(oOwner, 'm_ID', '?')))
        return False
    dCustom = dict(data or {})
    dData = {'Custom': dCustom}
    if oTarget is not None:
        dCustom['LockTarget'] = [oTarget.m_ID]
        dCustom['LockTrigger'] = oTarget.m_ID
        dData['VID'] = oTarget.m_ID
    iRet = _game('cl_war').UsePerform(oOwner, oPf, dData)
    bOk = bool(iRet) and iRet == getattr(_game('cl_commondefines'), 'SKILLRET_SUCCESS', 1)
    _log.write('GFDIAG passive cast sid=%d owner=%s target=%s ok=%s' % (sid, getattr(oOwner, 'm_ID', '?'), getattr(oTarget, 'm_ID', None), bOk))
    return bOk


def targets_in(owner, radius, center=None, enemies=True):
    """center（缺省 owner 的位置；可以是坐标 / 对象 / Unit）半径 radius 米内的活物（enemies=True 只要怪物）。"""
    oOwner = _ctx.raw_of(owner)
    oGame = oOwner.m_Game
    if center is None:
        vPos = oOwner.GetPos()
    elif isinstance(center, (tuple, list)):
        vPos = tuple(center)
    else:
        vPos = _ctx.raw_of(center).GetPos()
    P = _game('cl_pxlayer')
    D = _game('cl_commondefines')
    iMask = getattr(P, 'PXMASK_MONSTER', None) if enemies else None
    dMask = {'Mask': iMask if iMask is not None else P.PXMASK_LIVEOBJ}
    lIds = _game('cl_math').GetAttackTargetList(oGame, oOwner.m_Scene, D.ATT_SHAPE_SPHERE, [vPos, radius], dMask)
    lOut = []
    for iId in lIds or ():
        o = oGame.GetObject(iId)
        if o is None or o is oOwner:
            continue
        try:
            if o.IsDead():
                continue
        except Exception:
            continue
        if enemies and not getattr(o, 'm_FightType', 0) & D.WARRIOR_MONSTER:
            continue
        lOut.append(o)
    return lOut


def area(owner, radius, amount, center=None, element=None, state=None, state_time=None, stacks=1):
    """范围伤害：半径内每个敌人受到 amount（面板数）伤害（来源 = owner）；给了 state 时顺带加上。返回命中的对象列表。"""
    if not isinstance(radius, (int, float)) or isinstance(radius, bool) or not 0 < radius <= 50:
        raise ValueError('fx.area: radius must be meters in (0, 50], got %r' % (radius,))
    lHit = targets_in(owner, radius, center)
    for o in lHit:
        if amount:
            _ctx.damage(_ctx.raw_of(owner), o, amount, element)
        if state is not None:
            from . import _state
            _state.add(o, state, time=state_time, stacks=stacks, source=_ctx.raw_of(owner))
    _log.write('GFDIAG passive area owner=%s radius=%.1f amount=%s hits=%d' % (getattr(_ctx.raw_of(owner), 'm_ID', '?'), radius, amount, len(lHit)))
    return lHit
