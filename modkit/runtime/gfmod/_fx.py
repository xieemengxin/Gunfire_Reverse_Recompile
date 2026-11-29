# 平台效果（gfmod.fx）：不依赖怪物自身机制 / 动画的通用效果。
#
# launch（击飞）：
#   逻辑层：把怪物定身一段时间（SetImmobilize：AI 暂停、移动停、锁朝向、正在放的技能挂起，并带免击退 / 免重击标记——不会被别的位移打断；仍可被攻击），
#           到时自动解除；然后向场景里所有客户端广播一条 GS2CMonsterActionSM（类型 1 = 设 Trigger），Trigger 名是 "gfmod:launch:<高度>:<时长>"。
#   客户端：加载器拦下这个名字（OCAni.SetTrigger 前缀），由统一脚本把这只怪的模型（根节点下的子节点，连同挂在骨骼上的命中碰撞体）抛起再落下；
#           逻辑位置不变。没装加载器的客户端收到的是一个不存在的 Animator 参数名，Unity 只记一条警告。
#   免疫：Boss、免定身（FIGHT3_KEY_IGNOREIMMOBILIZE）、霸体（免重击且不在定身中）、跳跃 / 飞行中的怪、非怪物、已死亡 -> 不生效，返回 False。
import traceback

from . import _log

LAUNCH_KEY = 'gfmod_launch'
LAUNCH_TIMER = 'gfmod_launch_end'
LAUNCH_PREFIX = 'gfmod:launch:'       # 加载器 LaunchMsg.Prefix 同值
MAX_HEIGHT = 8.0
MIN_TIME, MAX_TIME = 0.2, 3.0
MAX_STUN = 6.0
ACTION_SM_TRIGGER = 1                 # GS2CMonsterActionSM 的类型：1 Trigger / 2 Bool / 3 Float / 4 Int


def _game(name):
    import importlib
    return importlib.import_module(name)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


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


def message(height, time):
    return '%s%.2f:%.2f' % (LAUNCH_PREFIX, height, time)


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
    """击飞：在 @skill 节点的 Hit 里调用（victim 缺省为当前命中的目标）。生效返回 True，免疫返回 False；参数不合法抛 ValueError。"""
    fHeight, fTime, fStun = check_args(height, time, stun)
    oGame, iAttack, oVictim = _resolve(skill_or_attacker, victim)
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
    oSnet = _game('cl_snetwar')
    oSnet.GS2CMonsterActionSM(oVictim, ACTION_SM_TRIGGER, message(fHeight, fTime), 0.0)
    if anim:
        D = _game('cl_commondefines')
        oSnet.GS2CStruckMonster(oVictim, D.THUMP_TYPE_NORMAL, D.MONSTER_PART_UNTAGGED)   # 通用的受击动作（陷阱重击也用它），不针对某种怪
    _log.write('GFDIAG launch start victim=%s attacker=%s height=%.2f time=%.2f stun_frames=%d' % (iVid, iAttack, fHeight, fTime, iFrames))
    return True
