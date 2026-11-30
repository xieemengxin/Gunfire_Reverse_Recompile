# 平台效果（gfmod.fx）：不依赖怪物自身机制 / 动画的通用效果。
#
# launch（击飞）：
#   逻辑层：把怪物定身一段时间（SetImmobilize：AI 暂停、移动停、锁朝向、正在放的技能挂起，并带免击退 / 免重击标记——不会被别的位移打断；仍可被攻击），
#           到时自动解除；然后向场景里所有客户端广播一条 GS2CMonsterActionSM（类型 1 = 设 Trigger），Trigger 名是 "gfmod:launch:<高度>:<时长>"。
#   客户端：加载器拦下这个名字（OCAni.SetTrigger 前缀），由统一脚本把这只怪的模型（根节点下的子节点，连同挂在骨骼上的命中碰撞体）抛起再落下；
#           逻辑位置不变。没装加载器的客户端收到的是一个不存在的 Animator 参数名，Unity 只记一条警告。
#   免疫：Boss、免定身（FIGHT3_KEY_IGNOREIMMOBILIZE）、霸体（免重击且不在定身中）、跳跃 / 飞行中的怪、非怪物、已死亡 -> 不生效，返回 False。
#
# knockback（击退）：沿给定的水平方向把怪物推出去一段（逻辑层 PushMove，客户端按服务器下发的推动轨迹显示），期间硬直；可选低弧线上抛（复用击飞的客户端表现）。
#   先硬直后推：硬直（monsteragent.Struck）会 StopMoving，放在推之后会把推截断——原版 PushMoveVictim 后接 PerformThumpMonster 的写法就是这样把击退吃掉的。
#   撞墙：推完后量实际位移，不到期望距离的 WALL_RATIO 视为途中被挡（墙 / 障碍 / 导航边界），追加一次伤害并延长硬直（需要技能还没结束）。
#
# 受控状态（每只怪一份，_gfmod_ctrl）：击飞 / 击退 / 击晕不各管一摊，按统一规则叠加（纯函数 plan_control / stun_start，测试覆盖）：
#   * 每次生效记下 kind（launch / knock / stun）、land（位移 / 浮空结束的帧）、until（控制结束的帧）、height（击飞高度）。
#   * 控制时间取较长：until = max(旧 until, 现在 + 本次总时长)；位移（land）按本次刷新。
#   * 击退打到正在被击飞的怪：击退接管——先解除击飞的定身（它带免击退 / 免重击），再按新方向推；客户端从当前浮空高度重新起弧（至少 HANDOFF_LIFT 米）落地。
#   * 击飞打到正在被击退的怪：照常定身起抛（客户端从当前高度起抛）。
#   * 击晕：在位移 / 浮空结束（land）之后才开始（先被打飞，落地后眩晕剩余时间），用定身 SetImmobilize（不用原版禁锢状态，它带锁链表现），客户端画眩晕星星。
import math
import traceback

from . import _log

CTRL_ATTR = '_gfmod_ctrl'
HANDOFF_LIFT = 0.6                    # 击退接管击飞时，客户端重新起弧的最低高度（米）
STUN_KEY = 'gfmod_stun'               # 击晕的定身来源（SetImmobilize：AI 暂停、移动停、仍可被攻击；与击飞同一种定身，没有原版状态的表现）
STUN_TIMER = 'gfmod_stun_start'
STUN_END_TIMER = 'gfmod_stun_end'
STUN_PREFIX = 'gfmod:stun:'          # 加载器 StunMsg.Prefix 同值：客户端在怪头顶画眩晕的星星
STUN_STYLES = ('dizzy', 'none')
# 不再用原版 st33504"通用限时禁锢"：它自带太子禁锢的锁链表现（实机：砸地打中的怪身上出现锁链），我们要的是眩晕

LAUNCH_KEY = 'gfmod_launch'
LAUNCH_TIMER = 'gfmod_launch_end'
LAUNCH_PREFIX = 'gfmod:launch:'       # 加载器 LaunchMsg.Prefix 同值
MAX_HEIGHT = 8.0
MIN_TIME, MAX_TIME = 0.2, 3.0
MAX_STUN = 6.0
ACTION_SM_TRIGGER = 1                 # GS2CMonsterActionSM 的类型：1 Trigger / 2 Bool / 3 Float / 4 Int
KNOCK_KEY = 'gfmod_knock'
KNOCK_TIMER = 'gfmod_knock_end'
WALL_RATIO = 0.6


def _game(name):
    import importlib
    return importlib.import_module(name)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _now(oGame):
    try:
        return oGame.GetFrameNum()
    except Exception:
        return 0


def ctrl_of(oVictim, iNow=None):
    """这只怪当前生效的受控状态（已过期返回 None）。"""
    d = getattr(oVictim, CTRL_ATTR, None)
    if not d:
        return None
    if iNow is not None and d['until'] <= iNow and d['land'] <= iNow:
        return None
    return d


def plan_control(cur, kind, now, move_frames, total_frames, height=0.0):
    """纯函数：在 cur（可为 None / 已过期）上叠加一次 kind 效果，返回 (新状态, 来源)。来源 = 被接管的效果（cur 仍在位移 / 控制中时），否则 None。
    规则：位移（land）按本次刷新；控制时间取较长；击飞高度记最新的。"""
    active = cur is not None and (cur['until'] > now or cur['land'] > now)
    src = cur['kind'] if active else None
    until = max(cur['until'] if active else 0, now + total_frames)
    land = now + move_frames
    if kind == 'stun' and active:
        land = cur['land']                # 击晕不产生位移：保留当前的位移结束帧
    new = {'kind': kind, 'land': land, 'until': max(until, land), 'height': height if kind == 'launch' else (cur['height'] if active else 0.0),
           'start': now}
    return new, src


def stun_start(cur, now):
    """击晕开始的帧：正在位移 / 浮空时等它结束（落地后才晕），否则马上。"""
    if cur is not None and cur.get('land', 0) > now:
        return cur['land']
    return now


def airborne(skill_or_victim, victim=None):
    """目标此刻是否在被本平台击飞（浮空中）。"""
    if hasattr(skill_or_victim, 'm_Update'):
        _, _, oVictim = _resolve(skill_or_victim, victim)
        oGame = skill_or_victim.m_Game
    else:
        oVictim, oGame = skill_or_victim, getattr(skill_or_victim, 'm_Game', None)
    d = ctrl_of(oVictim, _now(oGame)) if oVictim is not None else None
    return bool(d and d['kind'] == 'launch' and d['land'] > _now(oGame))


def _set_ctrl(oVictim, d):
    try:
        setattr(oVictim, CTRL_ATTR, d)
    except Exception:
        pass


def check_args(height, time, stun):
    if not _num(height) or not 0 < height <= MAX_HEIGHT:
        raise ValueError('gfmod.fx.launch: height must be meters in (0, %s], got %r' % (MAX_HEIGHT, height))
    if not _num(time) or not MIN_TIME <= time <= MAX_TIME:
        raise ValueError('gfmod.fx.launch: time must be seconds in [%s, %s], got %r' % (MIN_TIME, MAX_TIME, time))
    if stun is None:
        stun = time + 0.15
    if not _num(stun) or not time <= stun <= MAX_STUN:
        raise ValueError('gfmod.fx.launch: stun must be seconds in [time, %s], got %r' % (MAX_STUN, stun))
    return float(height), float(time), float(stun)


def message(height, time, knock=False):
    # knock=True：击退带的低弧线（客户端据此区分"击飞"与"击退接管"，日志 launch -> knock handoff）
    return '%s%.2f:%.2f%s' % (LAUNCH_PREFIX, height, time, ':k' if knock else '')


def _resolve(skill_or_attacker, victim):
    # 返回 (game, 施放者 ID, 受击者对象)
    oSkill = skill_or_attacker if hasattr(skill_or_attacker, 'm_Update') else None
    if oSkill is not None:
        oGame = oSkill.m_Game
        iAttack = oSkill.m_Base.get('AID') if isinstance(getattr(oSkill, 'm_Base', None), dict) else None
        if iAttack is None and hasattr(oSkill, 'GetAttack'):
            oAttack = oSkill.GetAttack()
            iAttack = oAttack.m_ID if oAttack is not None else 0
        if victim is None:
            victim = oSkill.m_Update.get('CurVID')
    else:
        oGame = skill_or_attacker.m_Game
        iAttack = skill_or_attacker.m_ID
    if victim is None:
        return oGame, iAttack, None
    if isinstance(victim, int) and not isinstance(victim, bool):
        victim = oGame.GetObject(victim)
    return oGame, iAttack, victim


def immune_reason(oVictim):
    """不能被击飞的原因（None 表示可以）。"""
    D = _game('cl_commondefines')
    if oVictim is None:
        return 'no-victim'
    if not getattr(oVictim, 'm_FightType', 0) & D.WARRIOR_MONSTER:
        return 'not-monster'
    if oVictim.IsDead():
        return 'dead'
    if oVictim.m_FightType & D.WARRIOR_BOSS == D.WARRIOR_BOSS:
        return 'boss'
    if oVictim.CheckLogicKey(D.FIGHT3_KEY_IGNOREIMMOBILIZE):
        return 'immune-immobilize'
    if oVictim.CheckLogicKey(D.FIGHT3_KEY_IGNORETHUMP) and not oVictim.IsImmobilize():
        return 'super-armor'
    if getattr(oVictim, 'm_MoveMode', 0) in (D.MOVE_TYPE_JUMP, D.MOVE_TYPE_FLY):
        return 'jump-or-fly'
    return None


def launch(skill_or_attacker, victim=None, height=3.0, time=0.9, stun=None, anim=True):
    """击飞：在 @skill 节点的 Hit 里调用（victim 缺省为当前命中的目标）。生效返回 True，免疫返回 False；参数不合法抛 ValueError。
    受击者是英雄（怪物技能打英雄）时走 _launch_hero：原版 PushHeroVictim 竖直上抛，客户端执行位移。"""
    fHeight, fTime, fStun = check_args(height, time, stun)
    oGame, iAttack, oVictim = _resolve(skill_or_attacker, victim)
    if is_hero(oVictim):
        return _launch_hero(skill_or_attacker, oVictim, fHeight, fTime)
    sWhy = immune_reason(oVictim)
    iVid = getattr(oVictim, 'm_ID', victim)
    if sWhy is not None:
        _log.write('GFDIAG launch skip victim=%s reason=%s' % (iVid, sWhy))
        return False
    oVictim.SetImmobilize(LAUNCH_KEY, iAttack)
    if not oVictim.IsImmobilize():
        _log.write('GFDIAG launch skip victim=%s reason=immobilize-refused' % iVid)
        return False
    iFrames = max(1, int(round(fStun * _game('cl_only').GAME_FRAME)))

    def Release():
        try:
            oVictim.ClearImmobilize(LAUNCH_KEY, iAttack)
            _log.write('GFDIAG launch release victim=%s' % iVid)
        except Exception:
            _log.write('GFDIAG launch release-error victim=%s\n%s' % (iVid, traceback.format_exc()))

    oVictim.Remove_Call_Out(LAUNCH_TIMER)      # 连续被击飞：定身时间从这次重新算
    oVictim.Call_Out(Release, iFrames, LAUNCH_TIMER)
    iNow = _now(oGame)
    dNew, sFrom = plan_control(ctrl_of(oVictim, iNow), 'launch', iNow, _frames(fTime), iFrames, fHeight)
    _set_ctrl(oVictim, dNew)
    oSnet = _game('cl_snetwar')
    oSnet.GS2CMonsterActionSM(oVictim, ACTION_SM_TRIGGER, message(fHeight, fTime), 0.0)
    if anim:
        D = _game('cl_commondefines')
        oSnet.GS2CStruckMonster(oVictim, D.THUMP_TYPE_NORMAL, D.MONSTER_PART_UNTAGGED)   # 通用的受击动作（陷阱重击也用它），不针对某种怪
    _log.write('GFDIAG launch start victim=%s attacker=%s height=%.2f time=%.2f stun_frames=%d from=%s'
               % (iVid, iAttack, fHeight, fTime, iFrames, sFrom or '-'))
    return True


def _frames(seconds):
    return max(1, int(round(seconds * _game('cl_only').GAME_FRAME)))


def knock_immune_reason(oVictim):
    """不能被击退的原因（None 表示可以）。"""
    D = _game('cl_commondefines')
    if oVictim is None:
        return 'no-victim'
    if not getattr(oVictim, 'm_FightType', 0) & D.WARRIOR_MONSTER:
        return 'not-monster'
    if oVictim.IsDead():
        return 'dead'
    if oVictim.m_FightType & D.WARRIOR_BOSS == D.WARRIOR_BOSS:
        return 'boss'
    if oVictim.CheckLogicKey(D.FIGHT3_KEY_IGNOREKNOCKBACK):
        return 'immune-knockback'
    if getattr(oVictim, 'm_MoveMode', 0) in (D.MOVE_TYPE_JUMP, D.MOVE_TYPE_FLY):
        return 'jump-or-fly'
    if not getattr(oVictim, 'm_MoveCtrl', None):
        return 'no-move-ctrl'
    return None


def _flat(v):
    if v is None:
        return None
    x, z = float(v[0]), float(v[2])
    n = math.sqrt(x * x + z * z)
    if n < 1e-6:
        return None
    return (x / n, 0.0, z / n)


def check_knock_args(distance, time, lift, stun, wall_att, wall_stun):
    if not _num(distance) or not 0.5 <= distance <= 30:
        raise ValueError('gfmod.fx.knockback: distance must be meters in [0.5, 30], got %r' % (distance,))
    if not _num(time) or not 0.1 <= time <= 2.0:
        raise ValueError('gfmod.fx.knockback: time must be seconds in [0.1, 2], got %r' % (time,))
    if not _num(lift) or not 0 <= lift <= 4:
        raise ValueError('gfmod.fx.knockback: lift must be meters in [0, 4], got %r' % (lift,))
    if not _num(stun) or not 0 <= stun <= 5:
        raise ValueError('gfmod.fx.knockback: stun must be seconds in [0, 5], got %r' % (stun,))
    if not _num(wall_att) or wall_att < 0:
        raise ValueError('gfmod.fx.knockback: wall_att must be a number >= 0, got %r' % (wall_att,))
    if not _num(wall_stun) or not 0 <= wall_stun <= 5:
        raise ValueError('gfmod.fx.knockback: wall_stun must be seconds in [0, 5], got %r' % (wall_stun,))


def falloff_factor(vCenter, vPos, radius, far):
    """离 vCenter 越远系数越小：中心 1，radius 处 far（水平距离）。"""
    if vCenter is None or vPos is None or radius <= 0:
        return 1.0
    d = math.sqrt((vPos[0] - vCenter[0]) ** 2 + (vPos[2] - vCenter[2]) ** 2)
    k = min(1.0, d / radius)
    return 1.0 + (far - 1.0) * k


def knockback(skill_or_attacker, victim=None, dir=None, distance=6.0, time=0.4, lift=0.0, stun=0.3,
              wall_att=0, wall_stun=0.6, falloff=None, anim=True, away_from=None, airborne_scale=1.0, hit_others=None):
    """击退：在 @skill 节点的 Hit 里调用（victim 缺省为当前命中的目标）。
    dir：水平方向 (x, y, z)，缺省取这次施放最近节点的方向（冲刺 / 出拳方向），再没有就从施放者指向目标。
    distance / time：推出去的距离（米）与用时（秒）；lift：低弧线上抛的高度（米，0 不抛）；stun：推完后的硬直（秒）。
    wall_att：途中撞墙时追加的伤害（PerformDamage 的 Att，0 不加）；wall_stun：撞墙后再硬直多久。
    falloff：(中心点, 半径, 边缘系数)：离中心越远推得越近（主目标最远）。away_from：给一个点时沿"点 -> 目标"推（爆炸向外推）。
    airborne_scale：目标正在被击飞（浮空）时距离乘的倍率。击退打到正在被击飞的怪时接管（见文件头的受控状态规则）。
    hit_others：{"att": 伤害, "stun": 秒, "radius": 米}——被推的目标沿途撞到别的敌人：每只（这一次推里）只算一次，追加 att 伤害（同 wall_att，需要技能还没结束）
      并击晕 stun 秒（0 不晕）。见 _collide。
    生效返回 True，免疫 / 推不动返回 False。"""
    check_knock_args(distance, time, lift, stun, wall_att, wall_stun)
    dOthers = check_hit_others(hit_others)
    if not _num(airborne_scale) or not 0.1 <= airborne_scale <= 5:
        raise ValueError('gfmod.fx.knockback: airborne_scale must be in [0.1, 5], got %r' % (airborne_scale,))
    oGame, iAttack, oVictim = _resolve(skill_or_attacker, victim)
    if is_hero(oVictim):
        return _knock_hero(skill_or_attacker, oVictim, iAttack, dir, float(distance), float(time), float(lift), away_from)
    iVid = getattr(oVictim, 'm_ID', victim)
    iNow = _now(oGame)
    dCur = ctrl_of(oVictim, iNow) if oVictim is not None else None
    bAir = bool(dCur and dCur['kind'] == 'launch' and dCur['land'] > iNow)
    if dCur is not None and dCur['kind'] == 'launch' and (getattr(oVictim, 'm_ImmobilizeSource', None) or {}).get(LAUNCH_KEY):
        # 接管：先解除击飞的定身（它带免击退 / 免重击，不解除推不动）
        try:
            oVictim.Remove_Call_Out(LAUNCH_TIMER)
            oVictim.ClearImmobilize(LAUNCH_KEY, iAttack)
        except Exception:
            _log.write('GFDIAG knock handoff-error victim=%s\n%s' % (iVid, traceback.format_exc()))
    if oVictim is not None and (getattr(oVictim, 'm_ImmobilizeSource', None) or {}).get(STUN_KEY):
        # 击退打到正在眩晕的怪：眩晕到此为止（定身带免击退，不解除推不动），客户端收起星星
        try:
            oVictim.Remove_Call_Out(STUN_END_TIMER)
            oVictim.ClearImmobilize(STUN_KEY, iAttack)
            _game('cl_snetwar').GS2CMonsterActionSM(oVictim, ACTION_SM_TRIGGER, stun_message(0), 0.0)
            _log.write('GFDIAG knock ends stun victim=%s' % iVid)
        except Exception:
            _log.write('GFDIAG knock stun-end-error victim=%s\n%s' % (iVid, traceback.format_exc()))
    sWhy = knock_immune_reason(oVictim)
    if sWhy is not None:
        _log.write('GFDIAG knock skip victim=%s reason=%s' % (iVid, sWhy))
        return False
    oSkill = skill_or_attacker if hasattr(skill_or_attacker, 'm_Update') else None
    vPos = oVictim.GetPos()
    vDir = _flat(dir)
    if vDir is None and away_from is not None:
        vDir = _flat((vPos[0] - away_from[0], 0, vPos[2] - away_from[2]))
    if vDir is None and oSkill is not None:
        from . import _skill
        vDir = _flat(_skill.direction_of(oSkill))
    if vDir is None:
        oAttack = oGame.GetObject(iAttack) if iAttack else None
        if oAttack is not None:
            vA = oAttack.GetPos()
            vDir = _flat((vPos[0] - vA[0], 0, vPos[2] - vA[2]))
    if vDir is None:
        _log.write('GFDIAG knock skip victim=%s reason=no-direction' % iVid)
        return False
    fDist = float(distance)
    if falloff is not None:
        vCenter, fRadius, fFar = falloff
        fDist *= falloff_factor(vCenter, vPos, float(fRadius), float(fFar))
    if bAir:
        fDist *= float(airborne_scale)
    fDist = max(0.5, fDist)
    fSpeed = fDist / float(time)
    monsteragent = _game('cl_betree.monsteragent')
    monsteragent.Struck(oVictim, KNOCK_KEY, _frames(time + stun))      # 先硬直（会 StopMoving），再推
    iOk = oVictim.m_MoveCtrl.PushMove(oVictim, vDir, fSpeed, float(time), 1, 0, None)
    if not iOk:
        _log.write('GFDIAG knock refused victim=%s reason=push-refused dir=(%.2f,%.2f) dist=%.2f' % (iVid, vDir[0], vDir[2], fDist))
        return False
    oSnet = _game('cl_snetwar')
    D = _game('cl_commondefines')
    fLift = max(float(lift), HANDOFF_LIFT) if bAir else float(lift)
    if fLift > 0:
        # 客户端从当前高度重新起弧（击飞中的怪：从空中被打飞出去并落地）
        oSnet.GS2CMonsterActionSM(oVictim, ACTION_SM_TRIGGER, message(fLift, float(time) + 0.1, True), 0.0)
    dNew, sFrom = plan_control(dCur, 'knock', iNow, _frames(time), _frames(time + stun))
    _set_ctrl(oVictim, dNew)
    if anim:
        oSnet.GS2CStruckMonster(oVictim, D.THUMP_TYPE_NORMAL, D.MONSTER_PART_UNTAGGED)
    _log.write('GFDIAG knock start victim=%s dir=(%.2f,%.2f) dist=%.2f time=%.2f speed=%.1f lift=%.2f stun=%.2f airborne=%s from=%s height=%.2f'
               % (iVid, vDir[0], vDir[2], fDist, time, fSpeed, fLift, stun, bAir, sFrom or '-', dCur['height'] if dCur else 0.0))

    def Check():
        try:
            if oVictim.IsDead():
                _log.write('GFDIAG knock end victim=%s dead=1' % iVid)
                return
            vNow = oVictim.GetPos()
            fMoved = math.sqrt((vNow[0] - vPos[0]) ** 2 + (vNow[2] - vPos[2]) ** 2)
            bWall = fMoved < fDist * WALL_RATIO
            sDamage = '-'
            if bWall and (wall_att > 0 or wall_stun > 0):
                if wall_stun > 0:
                    monsteragent.Struck(oVictim, KNOCK_KEY, _frames(wall_stun))
                    oSnet.GS2CStruckMonster(oVictim, D.THUMP_TYPE_NORMAL, D.MONSTER_PART_UNTAGGED)
                if wall_att > 0:
                    if oSkill is not None and getattr(oSkill, 'm_Base', None) and not getattr(oSkill, 'm_HaltRS', None):
                        oOld = oSkill.m_Update.get('CurVID')
                        oSkill.m_Update['CurVID'] = iVid
                        try:
                            _game('cl_action').PerformDamage(oSkill, {'Att': int(wall_att)})
                            sDamage = str(int(wall_att))
                        finally:
                            oSkill.m_Update['CurVID'] = oOld
                    else:
                        sDamage = 'skipped(skill-ended)'
            _log.write('GFDIAG knock end victim=%s moved=%.2f expected=%.2f wall=%d wall_damage=%s' % (iVid, fMoved, fDist, 1 if bWall else 0, sDamage))
        except Exception:
            _log.write('GFDIAG knock end-error victim=%s\n%s' % (iVid, traceback.format_exc()))

    oVictim.Remove_Call_Out(KNOCK_TIMER)
    oVictim.Call_Out(Check, _frames(time) + 1, KNOCK_TIMER)
    if dOthers is not None:
        _collide(skill_or_attacker, oSkill, oVictim, vPos, vDir, _frames(time), dOthers)
    return True


COLLIDE_TIMER = 'gfmod_knock_collide'
COLLIDE_STEP = 2                      # 撞人检测的采样间隔（帧）
COLLIDE_RADIUS = (0.3, 5.0)


def check_hit_others(hit_others):
    """knockback(hit_others=) 的规范化：{"att": >= 0, "stun": 0 或 [0.1, 5] 秒, "radius": 米（缺省 1.5）}；None 原样返回。"""
    if hit_others is None:
        return None
    if not isinstance(hit_others, dict) or set(hit_others) - set(['att', 'stun', 'radius']):
        raise ValueError('gfmod.fx.knockback: hit_others must be {"att": damage, "stun": seconds, "radius": meters}, got %r' % (hit_others,))
    att, st, rad = hit_others.get('att', 0), hit_others.get('stun', 0), hit_others.get('radius', 1.5)
    if not _num(att) or att < 0:
        raise ValueError('gfmod.fx.knockback: hit_others att must be a number >= 0, got %r' % (att,))
    if not _num(st) or not (st == 0 or 0.1 <= st <= 5):
        raise ValueError('gfmod.fx.knockback: hit_others stun must be 0 or seconds in [0.1, 5], got %r' % (st,))
    if not _num(rad) or not COLLIDE_RADIUS[0] <= rad <= COLLIDE_RADIUS[1]:
        raise ValueError('gfmod.fx.knockback: hit_others radius must be meters in [%s, %s], got %r' % (COLLIDE_RADIUS + (rad,)))
    return {'att': att, 'stun': float(st), 'radius': float(rad)}


def _collide(skill_or_attacker, oSkill, oVictim, vStart, vDir, iFrames, dOthers):
    """被推的目标沿途撞人：推动期间每 COLLIDE_STEP 帧取一次它的位置，半径内、且不在起点后方（沿推动方向的投影 >= 0）的其它活着的敌人
    （_cast.targets_in：游戏的 GetAttackTargetList 球形，只要怪物）各算一次：追加伤害（PerformDamage，CurVID 临时换成它，同撞墙追加）+ 击晕。"""
    from . import _cast
    iVid = getattr(oVictim, 'm_ID', None)
    dSeen = set([iVid])
    lLeft = [iFrames]

    def Step():
        try:
            lLeft[0] -= COLLIDE_STEP
            if oVictim.IsDead():
                return
            vNow = oVictim.GetPos()
            for o in _cast.targets_in(oVictim, dOthers['radius'], vNow):
                iOid = getattr(o, 'm_ID', None)
                if iOid in dSeen:
                    continue
                vO = o.GetPos()
                if (vO[0] - vStart[0]) * vDir[0] + (vO[2] - vStart[2]) * vDir[2] < 0:
                    continue                      # 起点后方的不算（推的方向上才撞得到）
                dSeen.add(iOid)
                sDamage = '-'
                if dOthers['att'] > 0:
                    if oSkill is not None and getattr(oSkill, 'm_Base', None) and not getattr(oSkill, 'm_HaltRS', None):
                        oOld = oSkill.m_Update.get('CurVID')
                        oSkill.m_Update['CurVID'] = iOid
                        try:
                            _game('cl_action').PerformDamage(oSkill, {'Att': int(dOthers['att'])})
                            sDamage = str(int(dOthers['att']))
                        finally:
                            oSkill.m_Update['CurVID'] = oOld
                    else:
                        sDamage = 'skipped(skill-ended)'
                bStun = stun(skill_or_attacker, victim=o, time=dOthers['stun']) if dOthers['stun'] > 0 else False
                _log.write('GFDIAG knock collide victim=%s other=%s damage=%s stun=%s' % (iVid, iOid, sDamage, bStun))
            if lLeft[0] > 0:
                oVictim.Call_Out(Step, COLLIDE_STEP, COLLIDE_TIMER)
        except Exception:
            _log.write('GFDIAG knock collide-error victim=%s\n%s' % (iVid, traceback.format_exc()))

    oVictim.Remove_Call_Out(COLLIDE_TIMER)
    oVictim.Call_Out(Step, COLLIDE_STEP, COLLIDE_TIMER)


# ---- 怪物技能打英雄：击退 / 击飞 / 定身（原版怪物技能的做法，客户端执行英雄的位移） ----
HERO_STUN_STATE = 7916          # 原版"定身状态"（st7916：禁止规则 1047，原版怪物技能 p21436 VictimAddState(skill, 7916, 时长, 0, …)）
HERO_GRAVITY = 9.8              # PushHeroVictim 的 fGravaty 缺省值（原版 161 处用 9.8；也有 0 / 12 / 18，客户端按传的值算）
HERO_LAUNCH_DRIFT = 0.3         # 英雄击飞时水平方向的微小位移（米，PushHeroVictim 要求速度 > 0：时长 = 距离 / 速度）


def is_hero(oVictim):
    if oVictim is None:
        return False
    D = _game('cl_commondefines')
    return getattr(oVictim, 'm_FightType', 0) & D.WARRIOR_HERO == D.WARRIOR_HERO


def hero_immune_reason(oVictim, knock=True):
    D = _game('cl_commondefines')
    if oVictim is None:
        return 'no-victim'
    if oVictim.IsDead():
        return 'dead'
    if knock:
        if not getattr(oVictim, 'm_MoveCtrl', None):
            return 'no-move-ctrl'
        try:
            if oVictim.QueryBitAttr('LogicKey') & D.FIGHT3_KEY_IGNOREKNOCKBACK:
                return 'immune-knockback'
        except Exception:
            pass
    return None


def _skill_of(skill_or_attacker):
    return skill_or_attacker if hasattr(skill_or_attacker, 'm_Update') and hasattr(skill_or_attacker, 'm_Base') else None


def arc(height, time):
    """在 time 秒内起落、最高 height 米的抛物线：(竖直初速, 重力) = (4h / t, 8h / t²)。height = 0 时 (0, HERO_GRAVITY)。"""
    if height <= 0:
        return 0.0, HERO_GRAVITY
    return 4.0 * height / time, 8.0 * height / (time * time)


def _push_hero(oSkill, oHero, vDir, fDistance, fTime, fUp, fGravity):
    """cl_action.PushHeroVictim(skill, vStart, 速度, 距离, 概率, downSpeed=竖直初速, fGravaty=重力)：方向 = 英雄位置 - vStart，
    所以 vStart 取在英雄身后 vDir 方向的一米处；它读 m_Update['CurVID']，临时换成这个英雄。"""
    vTar = oHero.GetSkillPos(oSkill) if hasattr(oHero, 'GetSkillPos') else oHero.GetPos()
    vStart = (vTar[0] - vDir[0], vTar[1], vTar[2] - vDir[2])
    _bounds_push(oSkill, oHero, fTime)
    oOld = oSkill.m_Update.get('CurVID')
    oSkill.m_Update['CurVID'] = oHero.m_ID
    try:
        _game('cl_action').PushHeroVictim(oSkill, vStart, fDistance / fTime, fDistance, 10000, downSpeed=fUp, fGravaty=fGravity)
    finally:
        if oOld is None:
            oSkill.m_Update.pop('CurVID', None)
        else:
            oSkill.m_Update['CurVID'] = oOld


def _bounds_push(oSkill, oHero, fTime):
    """被推（击飞 / 击退）的英雄在推动期间不受逻辑层场景边界拦截（CPushStatus.ServerUpdate 出盒会 invalidpos 送回出生点），
    推动结束（CPushStatus.OnExit）时不在盒内就拉回；技能级或当前节点 bounds_check=True 时照常检查（_bounds，docs/skill_from_scratch.md「位移被拉回」）。
    在 PushHeroVictim 之前登记：推动切掉英雄自己的位移状态、让它的技能收尾时，窗口还有这个来源，不会在半空拉回。"""
    from . import _bounds, _skill
    try:
        bCheck, iSID, iNode = _skill.bounds_check_of(oSkill)
        if not bCheck:
            _bounds.join(oHero, ('push', id(oSkill)), iSID, fTime + _bounds.PUSH_GRACE_SECONDS, active=True, node=iNode)
    except Exception:
        _log.write('GFDIAG move bounds-error push victim=%s\n%s' % (getattr(oHero, 'm_ID', '?'), traceback.format_exc()))


def _hero_dir(oSkill, oGame, iAttack, oHero, dir=None, away_from=None):
    vPos = oHero.GetPos()
    vDir = _flat(dir)
    if vDir is None and away_from is not None:
        vDir = _flat((vPos[0] - away_from[0], 0, vPos[2] - away_from[2]))
    if vDir is None and oSkill is not None:
        from . import _skill
        vDir = _flat(_skill.direction_of(oSkill))
    if vDir is None:
        oAttack = oGame.GetObject(iAttack) if iAttack else None
        if oAttack is not None:
            vA = oAttack.GetPos()
            vDir = _flat((vPos[0] - vA[0], 0, vPos[2] - vA[2]))
    return vDir


def _knock_hero(skill_or_attacker, oHero, iAttack, dir, fDist, fTime, fLift, away_from):
    """击退英雄：原版 PushHeroVictim（客户端执行推动；免击退 FIGHT3_KEY_IGNOREKNOCKBACK 不吃）。lift > 0 时低弧线，time 秒落地。
    英雄没有硬直 / 撞墙追加：stun / wall_att / wall_stun / falloff / airborne_scale 只对怪物有效。"""
    oSkill = _skill_of(skill_or_attacker)
    iVid = oHero.m_ID
    sWhy = hero_immune_reason(oHero) or (None if oSkill is not None else 'needs-skill')
    if sWhy is not None:
        _log.write('GFDIAG mskill knockback-hero skip victim=%s reason=%s' % (iVid, sWhy))
        return False
    vDir = _hero_dir(oSkill, oSkill.m_Game, iAttack, oHero, dir, away_from)
    if vDir is None:
        _log.write('GFDIAG mskill knockback-hero skip victim=%s reason=no-direction' % iVid)
        return False
    fUp, fG = arc(fLift, fTime)
    _push_hero(oSkill, oHero, vDir, fDist, fTime, fUp, fG)
    _log.write('GFDIAG mskill knockback-hero victim=%s dir=(%.2f,%.2f) dist=%.2f time=%.2f speed=%.1f up=%.2f gravity=%.2f'
               % (iVid, vDir[0], vDir[2], fDist, fTime, fDist / fTime, fUp, fG))
    return True


def _launch_hero(skill_or_attacker, oHero, fHeight, fTime):
    """击飞英雄：PushHeroVictim 竖直上抛（初速 / 重力按 height、time 定，time 秒落地），水平只有 HERO_LAUNCH_DRIFT 米（背离施放者）。"""
    oSkill = _skill_of(skill_or_attacker)
    iVid = oHero.m_ID
    sWhy = hero_immune_reason(oHero) or (None if oSkill is not None else 'needs-skill')
    if sWhy is not None:
        _log.write('GFDIAG mskill launch-hero skip victim=%s reason=%s' % (iVid, sWhy))
        return False
    iAttack = oSkill.m_Base.get('AID') if isinstance(getattr(oSkill, 'm_Base', None), dict) else None
    vDir = _hero_dir(oSkill, oSkill.m_Game, iAttack, oHero) or (0.0, 0.0, 1.0)
    fUp, fG = arc(fHeight, fTime)
    _push_hero(oSkill, oHero, vDir, HERO_LAUNCH_DRIFT, fTime, fUp, fG)
    _log.write('GFDIAG mskill launch-hero victim=%s height=%.2f time=%.2f up=%.2f gravity=%.2f' % (iVid, fHeight, fTime, fUp, fG))
    return True


def _stun_hero(skill, oHero, fTime, delay):
    """定身英雄：原版状态 7916（定身，禁止规则 1047），cl_action.TargetAddState(skill, 7916, 时长 1/100 秒, 0, {}, 英雄)。
    英雄没有"落地后再晕"的排队：delay 不用（立刻生效）。"""
    oSkill = _skill_of(skill)
    iVid = oHero.m_ID
    sWhy = hero_immune_reason(oHero, knock=False) or (None if oSkill is not None else 'needs-skill')
    if sWhy is not None:
        _log.write('GFDIAG mskill stun-hero skip victim=%s reason=%s' % (iVid, sWhy))
        return False
    _game('cl_action').TargetAddState(oSkill, HERO_STUN_STATE, int(round(fTime * 100)), 0, {}, iVid)
    _log.write('GFDIAG mskill stun-hero victim=%s state=%d time=%.2f delay=%s' % (iVid, HERO_STUN_STATE, fTime, 'ignored' if delay else '-'))
    return True


# ---- 怪物技能的地面警示（零客户端代码的退路） ----
def warn(skill, at='target', radius=None, time=None):
    """在地面放原版警示圈（mapeffect 1001 warningground，原版 p7107 / p7138 / p7159 同一个）：cl_action.AddClientEffect(skill, 1001, 位置, 时长, None, 缩放)。
    at：位置词（target / self / aim / cast_target / target_ground / front / muzzle）或 (x, y, z)；time：秒，None = 到技能结束（AddClientEffect 在技能结束时自动删）；
    radius：米，None = 预制体原样大小。客户端 EffectManager.AddEffect 在缩放不为零时把预制体的 localScale 直接设成它（IDA 核对），
    这里按预制体半径 WARN_NATIVE_RADIUS 换算（推断值，未实机核对）。返回 True 表示发出。"""
    from . import _skill, _skillspec as S
    if radius is not None and (not _num(radius) or not 0.1 <= radius <= 40):
        raise ValueError('fx.warn: radius must be meters in [0.1, 40], got %r' % (radius,))
    if time is not None and (not _num(time) or not 0.04 <= time <= 30):
        raise ValueError('fx.warn: time must be seconds in [0.04, 30], got %r' % (time,))
    try:
        if isinstance(at, str):
            vPos = _skill.resolve_position(skill, at)
        else:
            vPos = (float(at[0]), float(at[1]), float(at[2]))
        vScale = None
        if radius is not None:
            k = float(radius) / S.WARN_NATIVE_RADIUS
            vScale = (k, 1.0, k)
        iTime = int(round(time * 100)) if time else 0
        _game('cl_action').AddClientEffect(skill, S.WARN_EFFECT, vPos, time=iTime, vFace=None, vScale=vScale)
    except Exception:
        _log.write('GFDIAG mskill warn-error\n%s' % traceback.format_exc())
        return False
    _log.write('GFDIAG mskill warn effect=%d at=%s pos=(%.2f, %.2f, %.2f) radius=%s scale=%s time=%d'
               % (S.WARN_EFFECT, at if isinstance(at, str) else 'pos', vPos[0], vPos[1], vPos[2], radius, vScale, iTime))
    return True


# ---- 击晕 ----
def stun_immune_reason(oVictim):
    D = _game('cl_commondefines')
    if oVictim is None:
        return 'no-victim'
    if not getattr(oVictim, 'm_FightType', 0) & D.WARRIOR_MONSTER:
        return 'not-monster'
    if oVictim.IsDead():
        return 'dead'
    if oVictim.m_FightType & D.WARRIOR_BOSS == D.WARRIOR_BOSS:
        return 'boss'
    if oVictim.CheckLogicKey(D.FIGHT3_KEY_IGNOREIMMOBILIZE):
        return 'immune-immobilize'
    return None


def stun_message(time):
    return STUN_PREFIX + ('%.2f' % time)


def stun(skill, victim=None, time=0.9, delay=None, style='dizzy', anim=True):
    """击晕：把目标定身 time 秒（SetImmobilize：AI 暂停、移动停、仍可被攻击；与击飞同一种定身，没有原版禁锢状态的锁链表现）。
    style="dizzy"（缺省）：客户端在怪头顶画一圈转动的星星直到眩晕结束 / 怪死亡；"none"：不画。anim：开始时播一次通用受击动作。
    delay 缺省 = 等目标当前的位移 / 浮空结束（先被打飞，落地后再晕）；给秒数则固定延后。Boss、免定身、已死亡不生效。生效（或已排上）返回 True。"""
    if not _num(time) or not 0.1 <= time <= 10:
        raise ValueError('gfmod.fx.stun: time must be seconds in [0.1, 10], got %r' % (time,))
    if style not in STUN_STYLES:
        raise ValueError('gfmod.fx.stun: style must be one of %s, got %r' % ('/'.join(STUN_STYLES), style))
    if delay is not None and (not _num(delay) or not 0 <= delay <= 5):
        raise ValueError('gfmod.fx.stun: delay must be seconds in [0, 5], got %r' % (delay,))
    oGame, iAttack, oVictim = _resolve(skill, victim)
    if is_hero(oVictim):
        return _stun_hero(skill, oVictim, float(time), delay)
    iVid = getattr(oVictim, 'm_ID', victim)
    sWhy = stun_immune_reason(oVictim)
    if sWhy is not None:
        _log.write('GFDIAG stun skip victim=%s reason=%s' % (iVid, sWhy))
        return False
    iNow = _now(oGame)
    dCur = ctrl_of(oVictim, iNow)
    iStart = iNow + _frames(delay) if delay is not None and delay > 0 else stun_start(dCur, iNow)
    iFrames = _frames(time)

    def Release():
        try:
            oVictim.ClearImmobilize(STUN_KEY, iAttack)
            _log.write('GFDIAG stun release victim=%s' % iVid)
        except Exception:
            _log.write('GFDIAG stun release-error victim=%s\n%s' % (iVid, traceback.format_exc()))

    def Apply():
        try:
            if oVictim.IsDead():
                return
            oVictim.SetImmobilize(STUN_KEY, iAttack)
            bOk = bool(oVictim.IsImmobilize())
            if bOk:
                oVictim.Remove_Call_Out(STUN_END_TIMER)      # 再次击晕：从这次重新算
                oVictim.Call_Out(Release, iFrames, STUN_END_TIMER)
                oSnet = _game('cl_snetwar')
                if style == 'dizzy':
                    oSnet.GS2CMonsterActionSM(oVictim, ACTION_SM_TRIGGER, stun_message(time), 0.0)
                if anim:
                    D = _game('cl_commondefines')
                    oSnet.GS2CStruckMonster(oVictim, D.THUMP_TYPE_NORMAL, D.MONSTER_PART_UNTAGGED)
            _log.write('GFDIAG stun apply victim=%s frames=%d via=immobilize style=%s ok=%s' % (iVid, iFrames, style, bOk))
        except Exception:
            _log.write('GFDIAG stun apply-error victim=%s\n%s' % (iVid, traceback.format_exc()))

    dNew, _ = plan_control(dCur, 'stun', iNow, 0, (iStart - iNow) + iFrames)
    _set_ctrl(oVictim, dNew)
    _log.write('GFDIAG stun start victim=%s time=%.2f wait_frames=%d after=%s' % (iVid, time, iStart - iNow, dCur['kind'] if dCur else '-'))
    if iStart > iNow:
        oVictim.Remove_Call_Out(STUN_TIMER)
        oVictim.Call_Out(Apply, iStart - iNow, STUN_TIMER)
    else:
        Apply()
    return True


# ---- 无敌 ----
INVULN_DAMAGE = 33060      # 只免伤害（原版"墨灵出击退出变身后免疫伤害"：FIGHT_KEY_IGNOREDAMAGE），不影响怪物仇恨
INVULN_FULL = 1009         # 通用无敌（免伤 + 免 debuff：FIGHT_KEY_WUDI）；它顺带设的 PY_FLAG_EXCLUDEHATE 只有友方 AI 读（servantagent / heroagent），怪物仇恨不变


def invulnerable(skill, time=3.0, full=False, until_skill_end=True):
    """给施放者加无敌状态：full=False 只免伤害（33060），full=True 通用无敌（1009，另免负面状态）。两者都没有图标 / 特效，被打时飘"免疫"。
    命中照算（只是伤害为 0）；要"打不中、怪物不选"用 fx.untargetable。
    time：最长秒数；until_skill_end=True 时技能结束（含被打断）就移除（cl_action.AttackerAddState 的 iWithPF=1）。
    只拦经 ReceiveDamage 的伤害，直接改血的不拦。"""
    if not _num(time) or not 0.04 <= time <= 60:
        raise ValueError('fx.invulnerable: time must be seconds in [0.04, 60], got %r' % (time,))
    iState = INVULN_FULL if full else INVULN_DAMAGE
    try:
        _game('cl_action').AttackerAddState(skill, iState, int(round(time * 100)), 1 if until_skill_end else 0, {})
    except Exception:
        _log.write('GFDIAG fx invulnerable-error state=%d\n%s' % (iState, traceback.format_exc()))
        return False
    oAttack = skill.GetAttack() if hasattr(skill, 'GetAttack') else None
    _log.write('GFDIAG fx invulnerable hero=%s state=%d time=%.2f until_skill_end=%s' % (getattr(oAttack, 'm_ID', '?'), iState, time, until_skill_end))
    return True


# ---- 不可命中 / 不被选中 ----
# 依据（CL = clientlogic）：怪物的子弹 / 近战 / 范围都在逻辑层判定，客户端不上报"英雄被打"。几乎所有命中节点对每个受击者调
# CheckVictimState（cl_perform/cartoon/mobject.py:223），其中 oVictim.IsNeglectAttack(oSkill) 为真 -> VICTIM_STATE_BLOCK：
# 范围类不把这个人放进目标表（crt_directpos.py:319），射线类当撞墙（不伤害、不发命中消息，crt_raycast.py:239）。
# 原版"灵界狂潮选奖励"就是给英雄实例换 IsNeglectAttack（cl_warmgr/survivorelement.py:856，结束时 del，:878）。
# 不被选中：PY_FLAG_EXCLUDEMONSTERHATE（原版隐身 st33556 同一个标志）：怪物取不到锁定目标、把英雄从仇恨表删掉、技能选人跳过
# （monsteragent.py:951 / 1144 / 1434，ac_pfative.py:1289）。标志没有引用计数，仇恨是删除——结束时只在没有原版隐身时清标志，并把开始时的仇恨补回去。
UNTARGET_ATTR = '_gfmod_untarget'
VANILLA_HIDING = (33556, 33576, 33397, 39675, 33559)      # 原版隐身类状态（都设 EXCLUDEMONSTERHATE）：还在时不清标志
g_UntargetKey = [0]


def _neglect(oHero, oSkill):
    """替换后的 IsNeglectAttack：敌对阵营的技能节点一律判 BLOCK；自己 / 队友的（治疗、增益）照旧交给原来的判断。"""
    try:
        iSide = oSkill.m_Cache.get('Side') if isinstance(getattr(oSkill, 'm_Cache', None), dict) else None
    except Exception:
        iSide = None
    if iSide is not None and iSide != getattr(oHero, 'm_Side', iSide):
        return True
    d = getattr(oHero, UNTARGET_ATTR, None) or {}
    oPrev = d.get('prev')
    if oPrev is not None:
        return oPrev(oSkill)
    return type(oHero).IsNeglectAttack(oHero, oSkill)


def _scene_monsters(oHero):
    oGame = oHero.m_Game
    oScene = oGame.m_SceneMgr.GetScene(oHero.m_Scene)
    if not oScene:
        return []
    D = _game('cl_only')
    lOut = []
    for iMonster in list(oScene.GetObjectsByType('Monster')):
        oMonster = oGame.GetObject(iMonster, getattr(D, 'PY_FLAG_DEAD', 3))
        if oMonster is not None and getattr(oMonster, 'm_Agent', None) is not None:
            lOut.append(oMonster)
    return lOut


def _hate_snapshot(oHero):
    """开始时记下哪些怪的仇恨表里有这个英雄（条目照抄）、哪些正锁定着他。"""
    dOut = {}
    for oMonster in _scene_monsters(oHero):
        oAgent = oMonster.m_Agent
        dHate = oAgent.GetData('HateData', {}) or {}
        oLock = oAgent.GetLockEnemy()
        bLock = oLock is not None and getattr(oLock, 'm_ID', None) == oHero.m_ID
        if oHero.m_ID in dHate or bLock:
            import copy
            dOut[oMonster.m_ID] = (copy.deepcopy(dHate.get(oHero.m_ID)), bLock)
    return dOut


def _hate_restore(oHero, dSaved):
    """结束时把仇恨补回去（同 cl_action.CommonAddMonterHateInfo 的写法，但只补开始时在表里的怪）；原来锁定他的怪，若当前目标仇恨 <= 0 就改回锁他。"""
    iNow = _now(oHero.m_Game)
    n = 0
    for oMonster in _scene_monsters(oHero):
        if oMonster.m_ID not in dSaved:
            continue
        dEntry, bLock = dSaved[oMonster.m_ID]
        oAgent = oMonster.m_Agent
        dHate = oAgent.GetData('HateData', {}) or {}
        if oHero.m_ID not in dHate:
            dEntry = dEntry or {'Dam': {}, 'Hate': [0, iNow], 'Immutable': 0}
            if isinstance(dEntry.get('Hate'), list) and len(dEntry['Hate']) > 1:
                dEntry['Hate'][1] = iNow
            dHate[oHero.m_ID] = dEntry
        oNow = oAgent.GetLockEnemy()
        if bLock and (oNow is None or (oNow.m_ID in dHate and dHate[oNow.m_ID]['Hate'][0] <= 0)):
            oAgent.SetLockEnemy(oHero.m_ID)
        oAgent.SetData('HateData', dHate)
        n += 1
    return n


def untargetable(skill_or_hero, time=3.0, until_skill_end=True, drop_aggro=True):
    """让英雄（或技能的施放者）不可命中：敌方技能节点判 BLOCK（范围攻击不算他、子弹 / 射线打到他身上当撞墙，不伤害也不触发受击）；
    drop_aggro=True（缺省）时怪物也不选他（原版隐身的 PY_FLAG_EXCLUDEMONSTERHATE），结束时把开始时的仇恨补回去。
    time：最长秒数；until_skill_end=True 且传的是技能对象时，技能结束（含被打断）就撤销。可以叠加（引用计数，最后一份撤销时才恢复）。
    不拦不经命中节点的伤害（持续伤害、场景伤害、直接改血）；要连这些一起免请再加 fx.invulnerable。返回 True 表示生效。"""
    if not _num(time) or not 0.04 <= time <= 60:
        raise ValueError('fx.untargetable: time must be seconds in [0.04, 60], got %r' % (time,))
    oSkill = skill_or_hero if hasattr(skill_or_hero, 'm_Update') and hasattr(skill_or_hero, 'GetAttack') else None
    oHero = _target_of(skill_or_hero)
    if oHero is None or oHero.IsDead():
        return False
    import types
    try:
        d = getattr(oHero, UNTARGET_ATTR, None)
        if d is None:
            d = {'tokens': {}, 'hate': {}, 'flag': False, 'prev': None}
            setattr(oHero, UNTARGET_ATTR, d)
        if not d['tokens']:
            d['prev'] = oHero.__dict__.get('IsNeglectAttack')
            oHero.IsNeglectAttack = types.MethodType(_neglect, oHero)
        if drop_aggro and not d['flag']:
            d['hate'] = _hate_snapshot(oHero)
            oHero.m_Game.SetPyFlag(oHero.m_ID, getattr(_game('cl_only'), 'PY_FLAG_EXCLUDEMONSTERHATE', 32), 1)
            d['flag'] = True
        g_UntargetKey[0] += 1
        sKey = 'gfmod-untarget-%d' % g_UntargetKey[0]
        d['tokens'][sKey] = 1
        oHero.Call_Out(lambda: untargetable_end(oHero, sKey, 'expire'), _frames(time), sKey)
        if until_skill_end and oSkill is not None and hasattr(oSkill, 'AddEndFunc'):
            oSkill.AddEndFunc(lambda _s: untargetable_end(oHero, sKey, 'skill_end'))
    except Exception:
        _log.write('GFDIAG fx untargetable-error\n%s' % traceback.format_exc())
        return False
    _log.write('GFDIAG fx untargetable hero=%s time=%.2f until_skill_end=%s drop_aggro=%s hate_saved=%d'
               % (oHero.m_ID, time, until_skill_end, drop_aggro, len(d['hate'])))
    return True


def untargetable_end(oHero, sKey, why='removed'):
    """撤销一份 untargetable（重复调用无害）；最后一份撤销时还原 IsNeglectAttack、清标志（没有原版隐身时）、补回仇恨。"""
    d = getattr(oHero, UNTARGET_ATTR, None)
    if not d or sKey not in d['tokens']:
        return False
    del d['tokens'][sKey]
    try:
        oHero.Remove_Call_Out(sKey)
    except Exception:
        pass
    if d['tokens']:
        return True
    try:
        oCur = oHero.__dict__.get('IsNeglectAttack')
        if oCur is not None and getattr(oCur, '__func__', None) is _neglect:
            if d['prev'] is not None:
                oHero.IsNeglectAttack = d['prev']
            else:
                del oHero.IsNeglectAttack
        d['prev'] = None
        iRestored = 0
        if d['flag']:
            d['flag'] = False
            oStates = getattr(oHero, 'm_State', None)
            bHiding = any(oStates.GetItemBySID(s) for s in VANILLA_HIDING) if oStates is not None else False
            if not bHiding:
                oHero.m_Game.SetPyFlag(oHero.m_ID, getattr(_game('cl_only'), 'PY_FLAG_EXCLUDEMONSTERHATE', 32), 0)
            iRestored = _hate_restore(oHero, d['hate'])
            d['hate'] = {}
        _log.write('GFDIAG fx untargetable-end hero=%s why=%s hate_restored=%d' % (oHero.m_ID, why, iRestored))
    except Exception:
        _log.write('GFDIAG fx untargetable-end-error\n%s' % traceback.format_exc())
    return True


def is_untargetable(who):
    d = getattr(_target_of(who), UNTARGET_ATTR, None)
    return bool(d and d['tokens'])


# ---- 技能存续期间的周期回调 ----
g_EveryKey = [0]


def every_during(skill, seconds, fn, first=None):
    """技能存续期间每 seconds 秒调一次 fn(skill)（first 秒后第一次，缺省 = seconds）。下列任一情况就停：技能结束（含被打断；
    施放者死亡时游戏收掉技能，同样算结束——技能对象的 AddEndFunc，cl_perform/skill.py Destory）、施放者死亡、fn 返回 False、fn 抛异常（记 GFDIAG）。
    计时走施放者的 Call_Out（游戏的定时器，按逻辑帧）。返回 stop()，可提前手动停。用于"技能期间持续回盾 / 持续伤害"一类效果。"""
    if not _num(seconds) or not 0.04 <= seconds <= 60:
        raise ValueError('fx.every_during: seconds must be in [0.04, 60], got %r' % (seconds,))
    if first is not None and (not _num(first) or not 0 <= first <= 60):
        raise ValueError('fx.every_during: first must be seconds in [0, 60], got %r' % (first,))
    if not callable(fn):
        raise ValueError('fx.every_during: fn must be callable(skill)')
    oHero = skill.GetAttack() if hasattr(skill, 'GetAttack') else None
    if oHero is None:
        return lambda *a: None
    g_EveryKey[0] += 1
    sKey = 'gfmod-every-during-%d' % g_EveryKey[0]
    dState = {'on': True, 'n': 0}

    def stop(*_args):
        if not dState['on']:
            return
        dState['on'] = False
        try:
            oHero.Remove_Call_Out(sKey)
        except Exception:
            pass
        _log.write('GFDIAG fx every-during-stop key=%s ticks=%d' % (sKey, dState['n']))

    def Tick():
        if not dState['on']:
            return
        if oHero.IsDead() or not getattr(skill, 'm_Base', None):      # 技能对象已回收（Destory 清空 m_Base）
            stop()
            return
        try:
            dState['n'] += 1
            r = fn(skill)
        except Exception:
            _log.write('GFDIAG fx every-during-error key=%s\n%s' % (sKey, traceback.format_exc()))
            stop()
            return
        if r is False:
            stop()
            return
        if dState['on']:
            oHero.Call_Out(Tick, _frames(seconds), sKey)

    oHero.Call_Out(Tick, _frames(seconds if first is None else max(first, 0.04)), sKey)
    if hasattr(skill, 'AddEndFunc'):
        skill.AddEndFunc(stop)
    return stop


# ---- 受击者 / 护盾 / 冷却（觉醒等效果常用） ----
def victim(skill):
    """当前命中的受击者对象（节点 Hit 回调里）；没有时 None。"""
    try:
        return _resolve(skill, None)[2]
    except Exception:
        return None


def _hero_of(skill_or_hero):
    if hasattr(skill_or_hero, 'm_Update') and hasattr(skill_or_hero, 'GetAttack'):
        return skill_or_hero.GetAttack()
    return skill_or_hero


def shield(skill_or_hero, amount):
    """给英雄（或技能的施放者）恢复护盾 amount 点——**面板数**（与 ctx.shield 相同；游戏内部 ×100），夹到护盾上限，英雄死亡时不做。
    走游戏的 HPDirectModify('Shield', …)：飘字、同步与原版回盾相同。返回实际回的面板数。"""
    if not _num(amount) or amount <= 0:
        raise ValueError('fx.shield: amount must be a positive number, got %r' % (amount,))
    from . import _ctx
    try:
        return _ctx.shield(_target_of(skill_or_hero), amount)
    except Exception:
        _log.write('GFDIAG fx shield-error\n%s' % traceback.format_exc())
        return 0


def overshield(target, amount, time, source=None, on_expire=None, on_break=None):
    """临时护盾 amount 点（面板数）：游戏的"过量护盾"（护盾上限与当前护盾同加，受伤先扣），time 秒后收回没被打掉的部分。
    target：技能对象（给施放者）/ 英雄 / Unit。返回实际加上的面板数（夹到游戏的过量上限）。
    source：来源标签（overshield_left 按它查；同来源同一帧到期的合成一份）；on_expire(英雄, 剩余面板数)：到期时；
    on_break(英雄)：这一来源的被伤害打光时（一次）。见 _ctx.overshield。"""
    from . import _ctx
    try:
        return _ctx.overshield(_target_of(target), amount, time, source, on_expire, on_break)
    except ValueError:
        raise
    except Exception:
        _log.write('GFDIAG fx overshield-error\n%s' % traceback.format_exc())
        return 0


def overshield_left(target, source=None):
    """本平台给的临时护盾还剩多少（面板数；source 给了时只算这个来源的）。target：技能对象（施放者）/ 英雄 / Unit。"""
    from . import _ctx
    return _ctx.overshield_left(_target_of(target), source)


def is_controlled(who, now=None):
    """目标此刻是否处在本平台的控制里：'launch'（fx.launch 挑飞、浮空中）/ 'knockback'（fx.knockback 位移中或落地硬直）/
    'stun'（fx.stun 击晕，含"落地后再晕"排上的）/ None。who：受击者对象、Unit，或技能对象（取当前命中的受击者）。
    只认本平台的控制；原版的禁锢 / 冰冻等状态不算（要判断它们用 ctx.victim.has_state）。叠加时返回最近一次施加的种类。"""
    if who is not None and hasattr(who, 'm_Update') and hasattr(who, 'GetAttack'):
        oVictim = victim(who)
    else:
        oVictim = _target_of(who)
    if oVictim is None:
        return None
    iNow = now if now is not None else _now(getattr(oVictim, 'm_Game', None))
    d = ctrl_of(oVictim, iNow)
    return d['kind'] if d else None


def refund_cooldown(skill, seconds, sid=None):
    """把技能（缺省：这个技能对象自己的技能号）当前剩余冷却减少 seconds 秒（不会减成负的；充能技能减的是正在恢复的那一格）。
    走英雄技能容器的 ModifyColdTime（会把冷却同步给客户端）。"""
    if not _num(seconds) or seconds <= 0:
        raise ValueError('fx.refund_cooldown: seconds must be positive, got %r' % (seconds,))
    oHero = _hero_of(skill)
    dBase = getattr(skill, 'm_Base', None)
    iSid = sid if sid is not None else (dBase.get('pfid') if isinstance(dBase, dict) else None)     # 技能对象的 m_Base['pfid'] = 技能号
    try:
        oHero.m_Perform.ModifyColdTime(iSid, -_frames(seconds))
        _log.write('GFDIAG fx refund-cooldown hero=%s sid=%s seconds=%.2f' % (getattr(oHero, 'm_ID', '?'), iSid, seconds))
        return True
    except Exception:
        _log.write('GFDIAG fx refund-cooldown-error sid=%s\n%s' % (iSid, traceback.format_exc()))
        return False


def _perform_of(who, sid):
    """(英雄, 技能容器, 技能号)：who 是技能对象时 sid 缺省取它自己的技能号（m_Base['pfid']）。"""
    oHero = _target_of(who)
    if sid is None:
        dBase = getattr(who, 'm_Base', None)
        sid = dBase.get('pfid') if isinstance(dBase, dict) else None
    if isinstance(sid, bool) or not isinstance(sid, int):
        raise ValueError('fx: sid must be a skill sid (or pass the skill object), got %r' % (sid,))
    return oHero, getattr(oHero, 'm_Perform', None), sid


def refund_charge(who, sid=None, n=1):
    """返还 n 格充能（单格技能 = 冷却直接转好）：英雄技能容器的 DelCoverColdTime（总冷却减一格的时长并 GS2CColdTimeAdd，
    客户端技能栏与按充能分段的准星跟着变）——原版"刷新技能冷却"同一个入口（cl_action/ac_pfative.py:1530-1538 DelAttackPerformCoverCD、
    cl_evact/__init__.py:1513-1518 EventCBRefreshPerformColdTime）。who：英雄 / 技能对象（sid 缺省它自己）。返回实际返还的格数（满了就停）。"""
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError('fx.refund_charge: n must be a positive integer, got %r' % (n,))
    oHero, oCon, iSid = _perform_of(who, sid)
    k = 0
    try:
        while k < n and oCon.InColdTime(iSid):
            oCon.DelCoverColdTime(iSid)
            k += 1
        _log.write('GFDIAG fx refund-charge hero=%s sid=%d n=%d done=%d cover=%s' % (getattr(oHero, 'm_ID', '?'), iSid, n, k, oCon.GetCover(iSid)))
    except Exception:
        _log.write('GFDIAG fx refund-charge-error sid=%s\n%s' % (iSid, traceback.format_exc()))
    return k


def advance_recharge(who, sid=None, fraction=0.0):
    """正在恢复的那一格冷却推进 fraction（(0, 1]，按那一格的总时长；不跨格）：ModifyColdTime(sid, -GetMaxColdTime × fraction)——
    原版"按最大冷却的百分比减冷却"同一写法（cl_action/ac_pfative.py:1492-1495、cl_evact/__init__.py:1502-1507）；ModifyColdTime 把减少量夹到当前这一格的剩余并同步客户端。
    不在冷却中时什么都不做。返回推进的秒数。"""
    if not _num(fraction) or not 0 < fraction <= 1:
        raise ValueError('fx.advance_recharge: fraction must be in (0, 1], got %r' % (fraction,))
    oHero, oCon, iSid = _perform_of(who, sid)
    try:
        if not oCon.InColdTime(iSid):
            return 0.0
        iFrames = int(oCon.GetMaxColdTime(iSid) * fraction)
        if iFrames <= 0:
            return 0.0
        oCon.ModifyColdTime(iSid, -iFrames)
        _log.write('GFDIAG fx advance-recharge hero=%s sid=%d fraction=%.2f frames=%d cover=%s'
                   % (getattr(oHero, 'm_ID', '?'), iSid, fraction, iFrames, oCon.GetCover(iSid)))
        return iFrames / float(_game('cl_only').GAME_FRAME)
    except Exception:
        _log.write('GFDIAG fx advance-recharge-error sid=%s\n%s' % (iSid, traceback.format_exc()))
        return 0.0


def charges_left(who, sid=None):
    """可用的充能格数（单格技能：1 = 冷却好了，0 = 冷却中）：技能容器的 GetCover。"""
    oHero, oCon, iSid = _perform_of(who, sid)
    try:
        return int(oCon.GetCover(iSid))
    except Exception:
        return 0


ICD_ATTR = '_gfmod_icd'


def cooldown_ready(who, key):
    """内置冷却 key 此刻是否好了（只查，不占用）。who：英雄 / 技能对象（按施放者算）/ Unit。"""
    oHero = _target_of(who)
    d = getattr(oHero, ICD_ATTR, None) or {}
    return _now(getattr(oHero, 'm_Game', None)) >= d.get(key, -1)


def internal_cooldown(who, key, seconds):
    """内置冷却：key 好了就返回 True 并开始 seconds 秒的冷却，没好返回 False（"击杀重置冷却，内置冷却 3 秒"这类效果）。
    每个英雄、每个 key 一份（存在英雄对象上，按游戏帧计；死亡 / 换关不清）。seconds 为 0 时总是 True。"""
    if not _num(seconds) or seconds < 0:
        raise ValueError('fx.internal_cooldown: seconds must be >= 0, got %r' % (seconds,))
    oHero = _target_of(who)
    if not cooldown_ready(oHero, key):
        return False
    if seconds > 0:
        d = getattr(oHero, ICD_ATTR, None)
        if d is None:
            d = {}
            setattr(oHero, ICD_ATTR, d)
        d[key] = _now(getattr(oHero, 'm_Game', None)) + _frames(seconds)
    return True


def enemies_near(who, radius, center=None, exclude=()):
    """center（坐标 / 对象；缺省 who 的位置）半径 radius 米内活着的敌人（怪物）列表，去掉 exclude 里的（对象或 ID）。
    取目标同 fx.area（游戏的 GetAttackTargetList 球形）。who：英雄 / 技能对象（施放者）/ 怪物。"""
    if not _num(radius) or not 0 < radius <= 50:
        raise ValueError('fx.enemies_near: radius must be meters in (0, 50], got %r' % (radius,))
    from . import _cast
    lSkip = set(getattr(_target_of(x), 'm_ID', x) for x in exclude or ())
    return [o for o in _cast.targets_in(_target_of(who), radius, center) if getattr(o, 'm_ID', None) not in lSkip]


CTRL_ONCE_ATTR = '_gfmod_ctrl_once'


def once_per_control(who, key):
    """目标此刻处在本平台的控制里（is_controlled 非 None），且 key 在这一段连续的控制里还没触发过 -> True（并记下），否则 False。
    连续：控制结束前又被击飞 / 击退 / 击晕续上（新的一次施加在上一段结束之前）算同一段。who：受击者 / Unit / 技能对象（取当前命中的受击者）。
    用于"打受控的敌人时触发，每次受控只一次"一类效果；记号存在受击者对象上。"""
    oVictim = victim(who) if who is not None and hasattr(who, 'm_Update') and hasattr(who, 'GetAttack') else _target_of(who)
    if oVictim is None:
        return False
    iNow = _now(getattr(oVictim, 'm_Game', None))
    d = ctrl_of(oVictim, iNow)
    if d is None:
        return False
    iEnd = max(d['until'], d['land'])
    dMarks = getattr(oVictim, CTRL_ONCE_ATTR, None)
    if dMarks is None:
        dMarks = {}
        _set_attr(oVictim, CTRL_ONCE_ATTR, dMarks)
    iMark = dMarks.get(key)
    if iMark is not None and (iNow < iMark or d.get('start', iNow) < iMark):
        dMarks[key] = max(iMark, iEnd)          # 同一段：记号跟着延长
        return False
    dMarks[key] = iEnd
    return True


def _set_attr(o, name, value):
    try:
        setattr(o, name, value)
    except Exception:
        pass


def chance(p):
    """按概率 p（0..1）返回 True / False。随机源与被动 @on(chance=) 相同（_effect.g_Rng；逻辑层权威，测试可换种子）。"""
    if not _num(p) or not 0 <= p <= 1:
        raise ValueError('fx.chance: p must be in [0, 1], got %r' % (p,))
    if p <= 0:
        return False
    if p >= 1:
        return True
    from . import _effect
    return _effect.g_Rng.random() < p


# ---- 状态与即时效果（被动 / 状态的回调、技能回调里都能用；实现见 _state / _cast / _ctx） ----
def state(target, sid, time=None, stacks=1, source=None, args=None):
    """给目标加状态：sid 是 @state 的号（或类）或游戏自己的状态号（如燃烧 20026）。time 秒（None = @state 的 duration / 原生状态永久）。返回状态实例或 None。"""
    from . import _state
    return _state.add(_target_of(target), sid, time=time, stacks=stacks, source=_target_of(source), args=args)


def remove_state(target, sid):
    """移除目标身上这个号的全部实例，返回移除了几个。"""
    from . import _state
    return _state.remove(_target_of(target), sid)


def state_stacks(target, sid):
    from . import _state
    return _state.stacks(_target_of(target), sid)


def dispel(target, tag):
    """按 @state(tags=) 的标签移除，返回移除了几个实例。"""
    from . import _state
    return _state.dispel(_target_of(target), tag)


def hit(source, target, amount, element=None):
    """source 对 target 造成 amount（面板数）伤害（技能伤害类型；element：normal / fire / corrosion / thunder / true）。"""
    from . import _ctx
    return _ctx.damage(_target_of(source), _target_of(target), amount, element)


def area(source, radius, amount, center=None, element=None, state=None, state_time=None, stacks=1):
    """范围伤害（半径内的敌人），可顺带加状态。返回命中的对象列表。"""
    from . import _cast
    return _cast.area(_target_of(source), radius, amount, center=center, element=element, state=state, state_time=state_time, stacks=stacks)


def cast(owner, sid, target=None, data=None):
    """以服务器发起的方式放一个游戏技能（被动触发技能的原版做法）；@skill 暂不支持服务器模式（记 GFDIAG passive cast-unsupported）。"""
    from . import _cast
    return _cast.cast(_target_of(owner), sid, target=target, data=data)


def _target_of(who):
    """技能对象 -> 施放者；Unit -> 游戏对象；其余原样。"""
    if who is None:
        return None
    from . import _ctx
    if isinstance(who, _ctx.Unit):
        return who.raw
    if hasattr(who, 'm_Update') and hasattr(who, 'GetAttack'):
        return who.GetAttack()
    return who


def weapon_damage(skill, pct=100, explosion=False):
    """武器伤害：cl_action.WeaponDamage(skill, {'Att': pct}, {}, sendPFMsg=explosion)——原版武器技能的结算（p9002 / p9205）。
    pct：武器伤害的百分比（100 = 一发的满额）；explosion=True 按"爆炸"结算（发 MSG_WAR_ATTACKPF，爆炸类铭刻 / 秘卷对它生效）。
    走 WeaponDamage 的命中会触发武器向的铭刻、暴击（CrazyEff）、幸运一击；英雄技能的伤害请用 cl_action.PerformDamage。"""
    if isinstance(pct, bool) or not isinstance(pct, (int, float)) or pct < 0:
        raise ValueError('fx.weapon_damage: pct must be a non-negative number, got %r' % (pct,))
    D = _game('cl_commondefines')
    skill.m_Update.setdefault('CurHitArea', getattr(D, 'MONSTER_PART_UNTAGGED', 1))      # WeaponDamage 直接下标取这两个（cl_formula.py:158、ac_pfative.py:113）：
    skill.m_Cache.setdefault('CrazyEff', 20000)                                          # 英雄技能里没有命中部位 / 当前武器时兜底（同 node.deal）
    _game('cl_action').WeaponDamage(skill, {'Att': int(round(pct))}, {}, sendPFMsg=bool(explosion))
