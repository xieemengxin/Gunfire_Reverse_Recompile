# @skill 声明的规格：节点原语与参数、蓄力插值、表现步骤、节点号规则。
# 同一份内容放在两处：运行时 gfmod/_skillspec.py 与 SDK gfmod_sdk/skillspec.py（测试核对两份逐字相同）。
# 纯 Python，不导入游戏模块，兼容 Python 3.6（游戏内嵌解释器）。加载器（C#）读的是 SDK 按本规格算好的 client.json，同名常量见 SkillModel.cs。

SKILL_SID_MIN = 9001
SKILL_SID_MAX = 9999
MAX_NODES = 16
CHARGE_KEY = 0x47460001     # 客户端把蓄力比例（千分比）写进节点数据 Dict 的这个键；逻辑层按它取值
AIR_KEY = 0x47460002        # 客户端在节点数据 Dict 里报"释放时人在空中"（1）；逻辑层据此把 air_speed_scale 乘进速度
CHARGE_SCALE = 1000
DEFAULT_FORBID_RULE = 1044  # 技能运行期间的禁止规则（skillinfo.ForbidRule / CPerform.m_ForbidRule，同原版 1310 冲刺）
DEFAULT_CHECK_FORBID = 1013  # 放之前查的禁止类型（FORBID_USECAREERPF：眩晕 / 沉默时不能放）；客户端表行 FobidType 同值
KEY_RESERVED = ('W', 'A', 'S', 'D', 'E', 'Q', 'R', 'F')  # 原版常用键（移动 / 主副技能 / 换弹 / 交互），与 _hero.EXTRA_KEY_RESERVED 同值
KEY_RE = r'^([A-Z]|F([1-9]|1[0-2])|Mouse[3-6]|Keypad[0-9]|Alpha[5-9])$'  # Unity KeyCode 名

# 形态（@mode）与英雄按键覆盖（@hero(keys=...)）可以占用的原版键：吃掉这个键时原版动作不触发（按 fallback 决定技能不可用时是否交还原版）
OVERRIDE_KEYS = ('Mouse0', 'Mouse1', 'E', 'Q', 'LeftShift', 'F', 'R')
FALLBACKS = ('swallow', 'vanilla')     # swallow：技能不可用（冷却 / 不能放）时仍吃掉这个键；vanilla：交还原版（如上勾拳冷却时 Shift 照常冲刺）
# 形态内可禁止的原版操作：名字 -> 逻辑层的 FORBID_* 类型（逻辑层权威：形态期间这些操作的请求被拒），客户端另在输入入口拦截
MODE_FORBID = {
    'fire': (1001, 1034),              # FORBID_ATTACK、FORBID_AUTO_ATTACK
    'reload': (1002, 1030),            # FORBID_FILLBULLET、FORBID_AUTO_FILLBULLET
    'switch_weapon': (1004, 1023),     # FORBID_SWITCHWEAPON、FORBID_SWITCHWEAPONATTPF
    'aim': (1007,),                    # FORBID_OPENSNIPE（开镜 / 右键）
    'weapon_skill': (1014,),           # FORBID_WEAPONATIVE（武器技能）
    'grenade': (1010,),                # FORBID_THROW
    'dash': (1033,),                   # FORBID_DASH
    'jump': (1011,),                   # FORBID_JUMP
    'drop_weapon': (1025,),            # FORBID_DROPWEAPON
}
MODE_SHOW_EVENTS = ('enter', 'exit')


def key_ok(key, allow_override=False):
    import re
    if not isinstance(key, str):
        return False
    if allow_override and key in OVERRIDE_KEYS:
        return True
    return bool(re.match(KEY_RE, key)) and key not in KEY_RESERVED


def check_move_scale(where, value):
    """@skill(hold_move_scale=)：按住蓄力 / 瞄准期间移动速度乘的倍数，(0.05, 1]，1 = 不减速。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.05 <= value <= 1.0:
        raise SpecError('%s 的 hold_move_scale 必须是 [0.05, 1] 内的数（按住期间移动速度的倍数，1 = 不减速）' % where)
    return float(value)


def check_blocking(where, blocking, cancel_by):
    """技能的 blocking（True = 直到本技能结束都阻塞其它 mod 技能；False = 不阻塞；秒数 = 前 N 秒阻塞，之后可被其它技能打断衔接）
    与 cancel_by（任何时候都能打断本技能的技能 SID 列表）。返回 (blocking 秒数，-1 表示直到结束；cancel_by 列表)。"""
    if blocking is True:
        fBlock = -1.0
    elif blocking is False:
        fBlock = 0.0
    elif _is_num(blocking) and 0 <= blocking <= 30:
        fBlock = float(blocking)
    else:
        raise SpecError('%s 的 blocking 必须是 True / False / [0, 30] 内的秒数，实际为 %r' % (where, blocking))
    if cancel_by is None:
        cancel_by = []
    if not isinstance(cancel_by, (list, tuple)) or any(not isinstance(x, int) or isinstance(x, bool) for x in cancel_by):
        raise SpecError('%s 的 cancel_by 必须是技能 SID 的列表' % where)
    return fBlock, sorted(set(cancel_by))


def check_aim(where, aim):
    """技能的 aim：None 或 {参数: 值}；返回补齐缺省后的 dict（或 None）。"""
    if aim is None:
        return None
    if not isinstance(aim, dict):
        raise SpecError('%s 的 aim 必须是 {"max_range": …, "shape": "circle"|"sector", "radius": …, "angle": …}' % where)
    dOut = {}
    for sName in sorted(aim):
        if sName not in AIM:
            raise SpecError('%s 的 aim 没有参数 %r（可用 %s）' % (where, sName, ' / '.join(sorted(AIM))))
    for sName, (sType, oDef, oRange) in sorted(AIM.items()):
        v = aim.get(sName, oDef)
        dOut[sName] = _check_value(where + ' 的 aim', sName, (sType, oDef, False, oRange), v)
    return dOut


def check_key_binding(where, key, value, allow_none=False):
    """形态 / 英雄的按键绑定：值是技能 SID，或 {"skill": SID, "fallback": "swallow"|"vanilla"}；allow_none 时 None 表示只吃掉这个键（不放技能）。
    返回 {"skill": SID 或 None, "fallback": ...}。"""
    if not key_ok(key, True):
        raise SpecError('%s：键 %r 不可用（Unity KeyCode 名：%s，或除 %s 外的字母、F1-F12、Mouse3-6、Keypad0-9、Alpha5-9）'
                        % (where, key, ' / '.join(OVERRIDE_KEYS), '/'.join(KEY_RESERVED)))
    if value is None and allow_none:
        return {'skill': None, 'fallback': 'swallow'}
    if isinstance(value, int) and not isinstance(value, bool):
        return {'skill': value, 'fallback': 'swallow'}
    if isinstance(value, dict) and set(value) <= set(['skill', 'fallback']) and 'skill' in value:
        sid = value['skill']
        if sid is not None and (not isinstance(sid, int) or isinstance(sid, bool)):
            raise SpecError('%s：键 %s 的 skill 必须是技能 SID' % (where, key))
        if sid is None and not allow_none:
            raise SpecError('%s：键 %s 的 skill 不能为空' % (where, key))
        fb = value.get('fallback', 'swallow')
        if fb not in FALLBACKS:
            raise SpecError('%s：键 %s 的 fallback 必须是 %s 之一' % (where, key, ' / '.join(FALLBACKS)))
        return {'skill': sid, 'fallback': fb}
    raise SpecError('%s：键 %s 的值必须是技能 SID 或 {"skill": SID, "fallback": "swallow"/"vanilla"}，实际为 %r' % (where, key, value))


def check_mode_forbid(where, names):
    if names is None:
        return []
    if not isinstance(names, (list, tuple)):
        raise SpecError('%s 的 forbid 必须是列表（可用 %s）' % (where, ' / '.join(sorted(MODE_FORBID))))
    out = []
    for n in names:
        if n not in MODE_FORBID:
            raise SpecError('%s 的 forbid 有未知项 %r（可用 %s）' % (where, n, ' / '.join(sorted(MODE_FORBID))))
        if n not in out:
            out.append(n)
    return out


# 节点原语：参数名 -> (类型, 缺省值（None 表示必填）, 能否按蓄力插值, 取值范围或枚举)
PRIMITIVES = {
    'WinkPos': {                                   # 冲刺：沿准星水平方向位移，路径上命中；逻辑层登记冲刺校验
        'distance': ('float', None, True, (0.5, 30.0)),     # 冲刺距离（米）
        'speed': ('float', 20.0, True, (1.0, 80.0)),        # 速度（米/秒）；两层都按 距离/速度 算时长
        'radius': ('float', 1.2, True, (0.1, 6.0)),         # 路径命中半径（米，shape=sphere 时有效）
        'shape': ('enum', 'sphere', False, ('sphere', 'line')),
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'stop_on_hit': ('bool', False, False, None),
        'pitch': ('bool', False, False, None),                # 人在空中时沿准星方向（含俯仰）冲刺；在地面上仍是水平         # True：撞到第一个敌人就停在它面前（冲刺命中即停）
        'up_speed': ('float', 0.0, False, (0.0, 30.0)),
        'air_speed_scale': ('float', 1.0, False, (0.2, 3.0)),      # 人在空中释放时速度乘的倍率（两层同一个值：客户端在节点数据里报"在空中"）
        'air_distance_scale': ('float', 1.0, False, (0.2, 3.0)),   # 人在空中释放时距离乘的倍率（只在客户端，逻辑层按客户端报的终点走）
        'carry_ground': ('float', 0.0, False, (0.0, 1.0)),         # 突进结束（没撞到敌人）时把末速度的这个比例留给角色继续飞（地面释放）
        'carry_air': ('float', 0.0, False, (0.0, 1.0)),            # 同上（空中释放）；之后由重力自然落下，撞到敌人时不保留
        'acceleration': ('float', 1.0, False, (0.0, 10.0)),
        'decrease': ('float', 2.0, False, (0.0, 10.0)),
    },
    'DirectPos': {                                 # 瞬时范围检测（球 / 扇形），命中的每个目标调一次 Hit
        'radius': ('float', 3.0, True, (0.1, 20.0)),
        'shape': ('enum', 'sphere', False, ('sphere', 'sector', 'arc', 'cone')),   # arc：环扇（宽口 U）；cone：从中心向前铺开的扇形（半径 radius = 长度、全角 angle）加中心 near 半径的近身圈
        'inner': ('float', 0.0, False, (0.0, 19.0)),          # arc 的内半径（米）：离中心比它近的不算命中（逻辑层按受击者到中心的水平距离筛）
        'near': ('float', 1.5, False, (0.0, 10.0)),           # cone 的近身圈半径（米）：脚下、后方与两侧这么近的都算
        'angle': ('float', 90.0, True, (1.0, 360.0)),         # 扇形全角（度）
        'height': ('float', 2.0, False, (0.1, 20.0)),         # 扇形高度（米）
        'center': ('enum', 'self', False, ('self', 'front', 'prev_end')),   # prev_end：上一个节点的终点（射线命中点 / 冲刺终点）
        'facing': ('enum', 'aim', False, ('aim', 'dash')),    # 扇形 / 方向：aim = 准星水平方向；dash = 本次施放最近一次 JumpAttack 的水平方向
        'offset': ('float', 0.0, True, (0.0, 20.0)),          # center=front 时，中心在准星水平方向前方多远
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'pierce_static': ('bool', False, False, None),
    },
    'RayCast': {                                   # 瞬发射线（命中扫描）：从镜头中心朝准星，第一帧打完；命中敌人调 Hit，打到地形算命中点
        'distance': ('float', 60.0, True, (1.0, 200.0)),
        'radius': ('float', 0.0, False, (0.0, 3.0)),          # 射线粗细（0 = 细射线）
        'pierce': ('int', 1, False, (1, 10)),                 # 能命中几个目标（1 = 只打第一个；两层都在这个数用完时停，0 时两层都不处理命中）
        'pellets': ('int', 1, False, (1, 30)),                # 弹丸数（>1 = 霰弹：准星周围圆形散布，每发由逻辑层各打一条射线、各自结算 Hit）
        'spread': ('float', 4.5, False, (0.0, 30.0)),         # 散布半角（度）
        'falloff': ('float', 1.0, False, (0.0, 1.0)),         # 伤害随距离线性衰减到射程处的这个倍数（1 = 不衰减；作者在 Hit 里用 cls.pellet_scale(skill)）
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
    },
    'JumpCrash': {                                 # 起跳下砸：沿准星水平方向抛物线起跳，过最高点后加速下落，落地结束（后面接 DirectPos center="self" 做落地冲击）
        'up_speed': ('float', 9.0, True, (1.0, 30.0)),        # 起跳竖直速度（米/秒）
        'h_speed': ('float', 10.0, True, (0.0, 40.0)),        # 水平速度（米/秒）；aim=True 时是上限
        'down_speed': ('float', 12.0, False, (0.0, 60.0)),    # 过最高点后额外的下落速度（砸地的"砸"）
        'aim': ('bool', False, False, None),                  # True：按准星落点算水平速度（落在准星处，不超过 h_speed）
    },
    'JumpAttack': {                                # 三维冲刺（不受重力）：朝上 / 朝下 / 朝准星 / 朝落点圈选定的点；碰到地形或敌人（stop_on_hit）或到时间结束
        'toward': ('enum', 'aim', False, ('aim', 'up', 'down', 'mark')),   # mark：选定的落点（技能的 aim 指示器，或前面 Timer mark>0 的落点圈）；到点即停
        'air_speed_scale': ('float', 1.0, False, (0.2, 3.0)),      # 人在空中释放时速度乘的倍率（两层同一个值：客户端在节点数据里报"在空中"）
        'air_distance_scale': ('float', 1.0, False, (0.2, 3.0)),   # 人在空中释放时距离乘的倍率（只在客户端，逻辑层按客户端报的终点走）
        'carry_ground': ('float', 0.0, False, (0.0, 1.0)),         # 突进结束（没撞到敌人）时把末速度的这个比例留给角色继续飞（地面释放）
        'carry_air': ('float', 0.0, False, (0.0, 1.0)),            # 同上（空中释放）；之后由重力自然落下，撞到敌人时不保留
        'lift': ('float', 0.0, False, (0.0, 3.0)),            # 在地面上起冲时，方向 = 水平朝目标 + 向上 × lift（短促的起跳）；人在空中时不加
        'speed': ('float', 30.0, True, (5.0, 80.0)),          # 米/秒（原版上限约 50）
        'time': ('float', 0.5, True, (0.05, 3.0)),            # 最长时间（秒）
        'radius': ('float', 0.6, False, (0.1, 3.0)),
        'stop_on_hit': ('bool', True, False, None),
    },
    'Timer': {                                     # 计时：每 time 秒调一次 Trigger，共 times 次；用来延时、维持技能
        'time': ('float', None, False, (0.04, 30.0)),
        'times': ('int', 1, False, (1, 100)),
        'hover': ('bool', False, False, None),                # 本机悬停：节点期间重力为 0、竖直速度清零（只在施放者自己的客户端；绕极小的圈保活移动包）
        'progress': ('bool', False, False, None),             # 屏幕中下方显示本节点的倒计时进度条
        'view': ('enum', 'normal', False, ('normal', 'topdown')),   # 节点期间的视角：topdown = 镜头升到高处俯视（落点跟着视角移动）
        'view_key': ('enum', 'none', False, ('none', 'Mouse0', 'Mouse1', 'E', 'Q', 'LeftShift', 'F', 'R')),   # 节点期间按它切换俯视 / 第一人称
        'view_height': ('float', 16.0, False, (4.0, 60.0)),   # 俯视时镜头比自己高多少（米）
        'mark': ('float', 0.0, False, (0.0, 20.0)),           # >0：显示这么大半径的落点圈，跟着准星落在地面上，节点结束时定下（JumpAttack toward="mark" 朝它）
        'mark_range': ('float', 30.0, False, (1.0, 100.0)),   # 落点圈离自己的最远水平距离
        'confirm': ('enum', 'none', False, ('none', 'Mouse0', 'Mouse1', 'E', 'Q', 'LeftShift', 'F', 'R')),   # 按这个键提前结束本节点（这一下不交给原版、也不放别的技能）
    },
}
# 所有节点都有的参数
NODE_COMMON = {
    'when': ('enum', 'after', False, ('after', 'after_hit')),   # after：上一个节点结束就建；after_hit：上一个节点命中过敌人才建（否则技能到此结束）
}
RESERVED_PRIMITIVES = ('PowerJump', 'EventTrigger')   # 留给以后的原语
NODE_CALLBACKS = ('Hit', 'End', 'Trigger', 'Active')    # 节点类里作者可写的逻辑层回调（classmethod，参数 (cls, skill)）
SKILL_CALLBACKS = ('Start', 'End', 'Halt')              # 技能类里作者可写的逻辑层回调（classmethod，参数 (cls, skill)）
SHOW_EVENTS_SKILL = ('start', 'end', 'hold')
# hold：按住蓄力 / 瞄准开始时（技能对象还没建，只能用不需要技能对象的步骤）；只对 hold=True 或有 aim= 的技能有意义。松开即 start，按住时被取消则技能手复位
HOLD_STEPS = ('hand_anim', 'fov')
SHOW_EVENTS_NODE = ('start', 'hit', 'end')     # 节点的 hit 时间线每个节点只执行一次（第一次命中时），不随命中数叠加

# 表现步骤（只在施放者自己的客户端执行）：参数名 -> (类型, 缺省值, 范围)
STEPS = {
    'weapon_down': {'time': ('float', 0.1, (0.0, 2.0))},
    'weapon_up': {'time': ('float', 0.2, (0.0, 2.0))},
    'camera_shake': {'time': ('float', 0.2, (0.01, 3.0)), 'speed': ('float', 9.0, (0.1, 100.0)),
                     'amp': ('vec3', [0.0, 0.0, 3.0], (-30.0, 30.0))},
    'fov': {'delta': ('float', 8.0, (-40.0, 40.0)), 'time': ('float', 0.1, (0.0, 2.0)),
            'back': ('float', 0.0, (0.0, 3.0))},                       # back > 0：这么多秒后缓回原值（回弹）；0：保持到技能结束
    'hitstop': {'time': ('float', 0.06, (0.01, 0.5)), 'scale': ('float', 0.05, (0.0, 1.0))},   # 顿帧：本机时间放慢到 scale 倍，持续 time 秒（真实时间）
    'jump': {'height': ('float', 2.0, (0.2, 8.0))},
    # 特效 / 音效：path 是游戏资源路径或别名（见 FX_ALIASES）；at = self（自己）/ end（本节点的终点：射线命中点、范围检测中心、冲刺终点；技能级时间线是自己）
    'effect': {'path': ('str', 'explosion', None), 'at': ('enum', 'end', ('self', 'end', 'hits')), 'time': ('float', 2.0, (0.1, 10.0)),
               'scale': ('float', 1.0, (0.1, 10.0))},
    'sound': {'path': ('str', 'sound_explosion', None), 'at': ('enum', 'end', ('self', 'end', 'hits'))},   # hits：霰弹每发命中敌人的点（其它节点 = end）
    # 曳光：从屏幕右下（手的位置）到本节点终点的一道快速光线（纯表现，命中仍是瞬时的）
    'tracer': {'time': ('float', 0.08, (0.02, 1.0)), 'width': ('float', 0.08, (0.01, 1.0)), 'color': ('vec3', [1.0, 0.8, 0.35], (0.0, 1.0))},
    # 技能手动画：从零英雄的技能手 Animator 切到 state（模型目录 model.json 的 hand.states 之一），fade 秒交叉淡入。只对自带技能手的英雄有效
    'hand_anim': {'state': ('state', None, None), 'fade': ('float', 0.08, (0.0, 1.0))},
}
STEP_DELAY = ('float', 0.0, (0.0, 10.0))

# 技能的落点指示器（@skill(aim=...)，只有客户端用）：有它时按住键瞄准（地面显示范围，跟准星、受最远距离限制，人物照常移动），松开释放；
# 按住不到 tap_time 秒就松开 = 轻点：落点取准星水平方向 max_range × tap。落点交给 JumpAttack(toward="mark")。
AIM = {
    'max_range': ('float', 15.0, (1.0, 60.0)),
    'shape': ('enum', 'circle', ('circle', 'sector', 'arc', 'cone')),
    'inner': ('float', 0.0, (0.0, 19.0)),
    'near': ('float', 1.5, (0.0, 10.0)),
    'radius': ('float', 4.0, (0.5, 20.0)),
    'angle': ('float', 120.0, (10.0, 360.0)),
    'tap': ('float', 0.5, (0.0, 1.0)),
    'tap_time': ('float', 0.2, (0.05, 1.0)),
    'move_scale': ('float', 1.0, (0.05, 1.0)),      # 按住瞄准期间移动速度乘的倍数（1 = 不减速；松开 / 取消立即恢复）
}
RESERVED_STEPS = ()
STATE_RE = r'^[A-Za-z][A-Za-z0-9_]*$'
# 特效 / 音效的别名（游戏里通用、不依赖某个英雄资源包的资源）
FX_ALIASES = {
    'explosion': 'Res/Effects/Prefabs/hero/1409/1409_explosion',        # 手雷爆炸（effectdata 1179，手雷 2001–2003 共用）
    'explosion_small': 'Res/Effects/Prefabs/weapon/9404/9404_hit_wall',
    'hit_flesh': 'Res/Effects/Prefabs/weapon/common/commonM_hit_monster',
    # 音效：Wwise 事件要所在的音效包已加载才响。commoneffect 是全局通用的；爆炸 / 砸地用外壳英雄 205 自己技能的音效（职业技 1302、投掷 1410），
    # 用 205 做外壳时它的音效包一定已加载。原来的 Res/Sound/ExploseSound1 是手雷表 BoomSound 的值，205 的投掷不是那种手雷，包没加载（实机无声）。
    'sound_explosion': 'Res/Sound/HeroSkill_1302_Explode_1p',
    'sound_slam': 'Res/Sound/HeroSkill_1410_Explode',
    'sound_hit': 'Res/Sound/commoneffect/WeaponHit_Common_Body_1p',
    'sound_hit_rock': 'Res/Sound/commoneffect/WeaponHit_Common_RockBody_1p',
    'sound_headshot': 'Res/Sound/commoneffect/HitHeadSound1',
    'sound_shot': 'Res/Sound/Weapon_1202_1p_Shot',
    'sound_shotgun': 'Res/Sound/ShotgunCasterSound1',
}


class SpecError(ValueError):
    pass


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_value(where, name, spec, v):
    sType, _, _, oRange = spec
    if sType == 'float':
        if not _is_num(v):
            raise SpecError('%s 的 %s 必须是数字，实际为 %r' % (where, name, v))
        v = float(v)
    elif sType == 'int':
        if not isinstance(v, int) or isinstance(v, bool):
            raise SpecError('%s 的 %s 必须是整数，实际为 %r' % (where, name, v))
    elif sType == 'bool':
        if not isinstance(v, bool):
            raise SpecError('%s 的 %s 必须是 True / False，实际为 %r' % (where, name, v))
        return v
    elif sType == 'enum':
        if v not in oRange:
            raise SpecError('%s 的 %s 必须是 %s 之一，实际为 %r' % (where, name, ' / '.join(oRange), v))
        return v
    lo, hi = oRange
    if not lo <= v <= hi:
        raise SpecError('%s 的 %s 超出范围 [%s, %s]：%r' % (where, name, lo, hi, v))
    return v


def check_node(where, kind, params, charge):
    """校验一个节点的参数。返回 (fixed, charge)：fixed 是补齐缺省后的固定参数（不含 charge 里的），charge 是 {参数: [lo, hi]}。"""
    if kind in RESERVED_PRIMITIVES:
        raise SpecError('%s：节点原语 %s 是预留的，尚未实现' % (where, kind))
    if kind not in PRIMITIVES:
        raise SpecError('%s：未知的节点原语 %r（可用 %s）' % (where, kind, ' / '.join(sorted(PRIMITIVES))))
    dSpec = dict(PRIMITIVES[kind])
    dSpec.update(NODE_COMMON)
    params = dict(params or {})
    dCharge = {}
    if charge is not None:
        if not isinstance(charge, dict) or not charge:
            raise SpecError('%s 的 charge 必须是非空的 {参数: [最小蓄力时的值, 满蓄力时的值]}' % where)
        for sName in sorted(charge):
            oRange = charge[sName]
            if sName not in dSpec:
                raise SpecError('%s 的 charge 里有未知参数 %r' % (where, sName))
            if not dSpec[sName][2]:
                raise SpecError('%s 的参数 %s 不能随蓄力变化' % (where, sName))
            if sName in params:
                raise SpecError('%s 的参数 %s 同时写在类属性和 charge 里，只能写一处' % (where, sName))
            if not isinstance(oRange, (list, tuple)) or len(oRange) != 2:
                raise SpecError('%s 的 charge[%r] 必须是 [最小值, 最大值] 两个数' % (where, sName))
            dCharge[sName] = [_check_value(where, sName, dSpec[sName], oRange[0]),
                              _check_value(where, sName, dSpec[sName], oRange[1])]
    dFixed = {}
    for sName in sorted(params):
        if sName not in dSpec:
            raise SpecError('%s 没有参数 %r（%s 的参数：%s）' % (where, sName, kind, ' / '.join(sorted(dSpec))))
        dFixed[sName] = _check_value(where, sName, dSpec[sName], params[sName])
    for sName in sorted(dSpec):
        if sName in dFixed or sName in dCharge:
            continue
        oDefault = dSpec[sName][1]
        if oDefault is None:
            raise SpecError('%s 缺少参数 %s' % (where, sName))
        dFixed[sName] = oDefault
    return dFixed, dCharge


def check_hold_show(where, show, holdable):
    # show 已经过 check_show 规范化
    lSteps = (show or {}).get('hold')
    if not lSteps:
        return
    if not holdable:
        raise SpecError('%s 的 show 写了 hold，但技能既没有 hold=True 也没有 aim=（不会有按住的阶段）' % where)
    for dStep in lSteps:
        if dStep['do'] not in HOLD_STEPS:
            raise SpecError('%s 的 show[hold] 只能用 %s（按住时技能对象还没建），实际有 %r' % (where, ' / '.join(HOLD_STEPS), dStep['do']))


def check_show(where, show, events):
    """校验表现时间线 {事件: [步骤, ...]}，返回补齐缺省值的副本。步骤是 {"do": 名字, 参数..., "delay": 秒}。"""
    if show is None:
        return {}
    if not isinstance(show, dict):
        raise SpecError('%s 的 show 必须是 {事件: [步骤, ...]}（事件：%s）' % (where, ' / '.join(events)))
    dOut = {}
    for sEvent in sorted(show):
        if sEvent not in events:
            raise SpecError('%s 的 show 有未知事件 %r（可用 %s）' % (where, sEvent, ' / '.join(events)))
        lSteps = show[sEvent]
        if not isinstance(lSteps, (list, tuple)):
            raise SpecError('%s 的 show[%r] 必须是步骤列表' % (where, sEvent))
        lOut = []
        for dStep in lSteps:
            if not isinstance(dStep, dict) or 'do' not in dStep:
                raise SpecError('%s 的 show[%r] 每一步必须是 {"do": 步骤名, ...}，实际为 %r' % (where, sEvent, dStep))
            sDo = dStep['do']
            if sDo in RESERVED_STEPS:
                raise SpecError('%s：表现步骤 %r 是预留的，尚未实现' % (where, sDo))
            if sDo not in STEPS:
                raise SpecError('%s：未知的表现步骤 %r（可用 %s）' % (where, sDo, ' / '.join(sorted(STEPS))))
            dSpec = STEPS[sDo]
            dNorm = {'do': sDo}
            for sKey in sorted(dStep):
                if sKey == 'do':
                    continue
                if sKey == 'delay':
                    dNorm['delay'] = _check_value(where, 'delay', (STEP_DELAY[0], None, False, STEP_DELAY[2]), dStep[sKey])
                    continue
                if sKey not in dSpec:
                    raise SpecError('%s：步骤 %s 没有参数 %r' % (where, sDo, sKey))
                sType, _, oRange = dSpec[sKey]
                if sType == 'state':
                    import re
                    v = dStep[sKey]
                    if not isinstance(v, str) or not re.match(STATE_RE, v):
                        raise SpecError('%s：步骤 %s 的 %s 必须是 Animator 状态名（字母开头，字母 / 数字 / 下划线），实际为 %r' % (where, sDo, sKey, v))
                    dNorm[sKey] = v
                elif sType == 'str':
                    v = dStep[sKey]
                    if not isinstance(v, str) or not v or (v not in FX_ALIASES and not v.startswith('Res/')):
                        raise SpecError('%s：步骤 %s 的 %s 必须是 FX_ALIASES 里的别名（%s）或以 Res/ 开头的资源路径，实际为 %r'
                                        % (where, sDo, sKey, ' / '.join(sorted(FX_ALIASES)), v))
                    dNorm[sKey] = v
                elif sType == 'vec3':
                    v = dStep[sKey]
                    if not isinstance(v, (list, tuple)) or len(v) != 3 or not all(_is_num(x) for x in v):
                        raise SpecError('%s：步骤 %s 的 %s 必须是三个数' % (where, sDo, sKey))
                    for x in v:
                        _check_value(where, sKey, ('float', None, False, oRange), x)
                    dNorm[sKey] = [float(x) for x in v]
                else:
                    dNorm[sKey] = _check_value(where, sKey, (sType, None, False, oRange), dStep[sKey])
            for sKey in sorted(dSpec):
                if sKey not in dNorm and dSpec[sKey][0] == 'state':
                    raise SpecError('%s：步骤 %s 必须写 %s' % (where, sDo, sKey))
                if sKey not in dNorm:
                    oDefault = dSpec[sKey][1]
                    dNorm[sKey] = list(oDefault) if isinstance(oDefault, list) else oDefault
            dNorm.setdefault('delay', 0.0)
            lOut.append(dNorm)
        dOut[sEvent] = lOut
    return dOut


def clamp01(r):
    if r < 0.0:
        return 0.0
    if r > 1.0:
        return 1.0
    return float(r)


def lerp(lo, hi, ratio):
    return lo + (hi - lo) * clamp01(ratio)


GOLDEN_ANGLE = 2.399963229728653      # 弹丸散布：Vogel 螺旋（两层同一公式，客户端 SkillMath.PelletDir）


def pellet_offsets(n, half_deg):
    """第 k 发相对准星的偏移：(偏离角（度）, 绕准星的方位角（弧度）)。第 0 发在中心，最后一发在散布边缘。"""
    import math
    if n <= 1:
        return [(0.0, 0.0)]
    return [(half_deg * math.sqrt(k / float(n - 1)), (k * GOLDEN_ANGLE) % (2 * math.pi)) for k in range(n)]


def pellet_dirs(fwd, n, half_deg):
    """准星方向 fwd（三维，不必归一）周围 n 发弹丸的方向（单位向量列表）。"""
    import math
    fx, fy, fz = fwd
    l = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
    fx, fy, fz = fx / l, fy / l, fz / l
    # 右 = up × f（f 接近竖直时改用 x 轴），上' = f × 右
    rx, ry, rz = fz, 0.0, -fx
    rl = math.sqrt(rx * rx + rz * rz)
    if rl < 1e-6:
        rx, ry, rz, rl = 1.0, 0.0, 0.0, 1.0
    rx, rz = rx / rl, rz / rl
    ux, uy, uz = fy * rz - fz * ry, fz * rx - fx * rz, fx * ry - fy * rx
    out = []
    for fDeg, fTheta in pellet_offsets(n, half_deg):
        t = math.tan(math.radians(fDeg))
        cx, cy = math.cos(fTheta) * t, math.sin(fTheta) * t
        dx, dy, dz = fx + cx * rx + cy * ux, fy + cx * ry + cy * uy, fz + cx * rz + cy * uz
        dl = math.sqrt(dx * dx + dy * dy + dz * dz)
        out.append((dx / dl, dy / dl, dz / dl))
    return out


def cone_contains(center, facing, pos, length, angle_deg, near):
    """cone 形状（水平面）：离中心 near 以内都算；否则在 length 以内且与朝向的夹角不超过半角才算。"""
    import math
    dx, dz = pos[0] - center[0], pos[2] - center[2]
    d = math.sqrt(dx * dx + dz * dz)
    if d <= near:
        return True
    if d > length:
        return False
    fl = math.sqrt(facing[0] ** 2 + facing[2] ** 2)
    if fl < 1e-6:
        return True
    cosv = (dx * facing[0] + dz * facing[2]) / (d * fl)
    return cosv >= math.cos(math.radians(angle_deg / 2.0)) - 1e-9


def node_values(fixed, charge, ratio):
    """某个蓄力比例下节点的全部参数：固定参数 + 按比例插值的参数。两层用同一条公式（客户端见 SkillMath.Value）。"""
    dOut = dict(fixed)
    for sName in charge:
        lo, hi = charge[sName]
        dOut[sName] = lerp(lo, hi, ratio)
    return dOut


def charge_to_wire(ratio):
    return int(round(clamp01(ratio) * CHARGE_SCALE))


def charge_from_wire(value):
    return clamp01(float(value) / CHARGE_SCALE)


def node_id(index):
    """节点号：第 index 个声明的节点（从 0 起）的 m_SID = index，每个节点只建一次（序号 0），节点号 = index << 8。"""
    return index << 8


# ---- 觉醒（@awaken）对技能 / 资源参数的修正：两层同一套规则与公式（客户端 AwakenMath） ----
# 修正项：{"skill": 技能 SID, "param": "节点名.参数" 或技能级参数, "add": …, "mul": …} 或 {"resource": 资源 id, "param": "gain", …}
# add / mul 可以是一个数（每级相同）或每级一个数的列表（长度 = max_level）。同一参数的多条修正：mul 连乘、add 相加；
# 修正后的值 = 基础值 × mul + add，再夹到该参数的合法范围（整数参数四舍六入五成双取整）。基础值是声明值（节点参数先按蓄力插值）。
AWAKEN_MAX_LEVEL = 3
AWAKEN_LEVELS = (1, 3)       # 觉醒最多几级只能是 1 或 3：客户端选择面板每个选项只有 3 个等级槽，2 级时动画按 3 级播（原版 320 行只有这两种）
# 觉醒（@awaken）与英雄等级被动（@grade）的号段：被动号段 18500–19999（原版 16794–20010 整段没有技能号；网络里技能号 2 字节、< 32768）。
# 不与 @skill 共用 9001–9999：那一段留给玩家可施放的技能（客户端 SKillID2SkillType 只对它取禁止类型）。加载器 AwakenMath.SidMin/Max 同值
AWAKEN_SID_MIN = 18500
AWAKEN_SID_MAX = 19999
SKILL_MOD_PARAMS = {          # 技能级参数 -> (类型, 范围)。cooldown / charges 落在逻辑层技能属性上（随属性包同步给客户端），其余只在客户端用。
    # interval（UseInterval）不开放：它不在网络属性表里，改了以后游戏下发属性时 KeyError（cl_netattr.py:394）
    'cooldown': ('float', (0.1, 600.0)),
    'charges': ('int', (1, 20)),
    'charge_time': ('float', (0.05, 10.0)),
    'hold_move_scale': ('float', (0.05, 1.0)),
}
RESOURCE_MOD_PARAMS = {'gain': ('float', (0.0, 1000.0))}     # 资源获取速度（damage / kill 两种来源同乘），只在逻辑层


def mod_param_spec(param, kinds_of):
    """技能参数路径 -> (类型, (lo, hi))；不认识返回 None。kinds_of：{节点名: 原语种类}。"""
    if param in SKILL_MOD_PARAMS:
        return SKILL_MOD_PARAMS[param]
    if param.startswith('aim.'):
        o = AIM.get(param[4:])
        return (o[0], o[2]) if o is not None and o[0] in ('float', 'int') else None
    if param.count('.') != 1:
        return None
    sNode, sName = param.split('.')
    sKind = (kinds_of or {}).get(sNode)
    if sKind is None:
        return None
    o = dict(PRIMITIVES.get(sKind, {}), **NODE_COMMON).get(sName)
    return (o[0], o[3]) if o is not None and o[0] in ('float', 'int') else None


def _mod_series(where, name, v, n, default):
    if v is None:
        return [default] * n
    if _is_num(v):
        return [float(v)] * n
    if isinstance(v, (list, tuple)) and len(v) == n and all(_is_num(x) for x in v):
        return [float(x) for x in v]
    raise SpecError('%s 的 %s 必须是一个数或 %d 个数（每级一个），实际为 %r' % (where, name, n, v))


def check_mods(where, mods, max_level, kinds_of_skill, resources=None):
    """校验并规范化觉醒的修正表。kinds_of_skill(技能 SID) -> {节点名: 原语种类}，不是 @skill 时返回 None；
    resources：可用的资源 id 集合（None = 不核对）。返回 [{target, id, param, add[], mul[], type, min, max}]。"""
    if mods is None:
        return []
    if not isinstance(mods, (list, tuple)):
        raise SpecError('%s 的 mods 必须是修正项列表' % where)
    out = []
    for i, m in enumerate(mods):
        w = '%s 的 mods[%d]' % (where, i)
        if not isinstance(m, dict) or 'param' not in m or (('skill' in m) == ('resource' in m)):
            raise SpecError('%s 必须是 {"skill": SID 或 "resource": id, "param": …, "add" / "mul": …}' % w)
        extra = sorted(set(m) - set(['skill', 'resource', 'param', 'add', 'mul']))
        if extra:
            raise SpecError('%s 有不认识的键 %s' % (w, ', '.join(extra)))
        if 'add' not in m and 'mul' not in m:
            raise SpecError('%s 至少要写 add 或 mul' % w)
        sParam = m['param']
        if not isinstance(sParam, str):
            raise SpecError('%s 的 param 必须是字符串' % w)
        if 'skill' in m:
            sid = m['skill']
            if not isinstance(sid, int) or isinstance(sid, bool):
                raise SpecError('%s 的 skill 必须是技能 SID' % w)
            kinds = kinds_of_skill(sid)
            if kinds is None:
                raise SpecError('%s 的技能 %r 不是 @skill 声明的技能' % (w, sid))
            spec = mod_param_spec(sParam, kinds)
            if spec is None:
                raise SpecError('%s：技能 %d 没有可修正的数值参数 %r（"节点名.参数"，或 %s，或 aim.<参数>；节点：%s）'
                                % (w, sid, sParam, ' / '.join(sorted(SKILL_MOD_PARAMS)), ' / '.join(sorted(kinds))))
            sTarget, oId = 'skill', sid
        else:
            oId = m['resource']
            if not isinstance(oId, str) or (resources is not None and oId not in resources):
                raise SpecError('%s 的资源 %r 没有声明' % (w, oId))
            spec = RESOURCE_MOD_PARAMS.get(sParam)
            if spec is None:
                raise SpecError('%s：资源只能修正 %s' % (w, ' / '.join(sorted(RESOURCE_MOD_PARAMS))))
            sTarget = 'resource'
        lAdd = _mod_series(w, 'add', m.get('add'), max_level, 0.0)
        lMul = _mod_series(w, 'mul', m.get('mul'), max_level, 1.0)
        if any(x < 0 for x in lMul):
            raise SpecError('%s 的 mul 不能是负数' % w)
        out.append({'target': sTarget, 'id': oId, 'param': sParam, 'add': lAdd, 'mul': lMul,
                    'type': spec[0], 'min': float(spec[1][0]), 'max': float(spec[1][1])})
    return out


def mod_totals(entries):
    """entries：[(修正项, 等级 1..)]（等级 <= 0 的跳过）-> {(target, id, param): [add, mul, type, min, max]}。"""
    out = {}
    for m, lvl in entries:
        if lvl <= 0:
            continue
        k = min(lvl, len(m['add'])) - 1
        key = (m['target'], m['id'], m['param'])
        t = out.get(key)
        if t is None:
            t = out[key] = [0.0, 1.0, m['type'], m['min'], m['max']]
        t[0] += m['add'][k]
        t[1] *= m['mul'][k]
    return out


def mod_value(value, total):
    """total = mod_totals 的一项（None 表示没有修正）：基础值 × mul + add，夹到范围，整数参数取整。"""
    if total is None:
        return value
    add, mul, typ, lo, hi = total
    v = float(value) * mul + add
    if v < lo:
        v = lo
    if v > hi:
        v = hi
    if typ == 'int':
        return int(round(v))
    return v
