# 示例英雄"拳师"：平时是普通的第一人称持枪英雄，E 变身进入"拳法形态"（没有持续时间，F 退出；死亡 / 复活 / 换关自动退出）。
# 形态内禁用武器（开火、换枪、开镜、装填、投掷都不交给原版），按键改为：
#   右键 = 崩拳（按住蓄力、松开冲拳：冲刺命中第一个敌人即停 -> 拳击把面前的敌人沿出拳方向打飞；空中出拳更快更远，没打中时带着动量继续飞）
#   Shift = 冲天拳（挑飞面前的敌人、自己快速升空到同高并短暂滞空，0.15 秒后可接崩拳 / 砸地 / 手炮）；冷却中时 Shift 交还原版冲刺
#   E = 砸地（按住瞄准：落点处向前铺开的宽扇形指示器（含脚下近身圈）跟准星、最远 25 米；松开后弧线突进扑向落点，落地冲击 + 击退 + 击晕；轻点砸向前方一半距离）
#   左键 = 手炮（霰弹：准星周围圆形散布 12 发，每发各自判定与结算伤害，远处衰减；每发曳光、命中火花与命中声；4 发充能、逐发恢复，最小间隔 0.33 秒；不阻塞其它技能）
#   Q = 毁天灭地（拳意满时：升空约 14 米 -> 悬停选点 4 秒（俯视、倒计时条，左键砸落、右键切视角）-> 俯冲砸下；整个技能期间免伤且不可命中、怪物不选你）
#   拳意：只在拳法形态内、按造成的伤害与击杀增长，死亡清零；技能栏上方显示，满时提示"就绪"
# 形态外：E 只有"变身"，Q 被吃掉（这个英雄没有原版 E / Q）。
# 自带被动（@hero(passives=)）：硬气功（形态内技能每命中一个敌人得到一份短暂的临时护盾）、乘势（对被击飞 / 击退 / 击晕中的敌人伤害提高）。
# 技能归类：崩拳 / 砸地 / 冲天拳是主要技能（category="career"：吃"主要技能次数 / 冷却"类秘卷）；毁天灭地与手炮是普通技能（吃"技能伤害"类加成），
# 手炮的伤害按主武器（变身时手持的那把）的每秒输出定量、按武器伤害结算（节点 damage={"kind": "weapon", "base": "dps", …}）。
# 数值单位：生命 / 护盾 / 护甲类属性（HPMax / ShieldMax / ArmorMax）写游戏内部单位 = 面板数 ×100（@hero attrs 的 HPMax 7500 = 面板 75）；
# fx.shield / fx.overshield / ctx.heal 等效果函数的数值是面板数。
# 从零的英雄（@hero 不写 base）：自己的 SID / Career（540）/ 模型号（10540），不借任何原版英雄的壳。
# 模型目录 assets/pugilist：第一人称技能手（右手大机械拳套 + 左手护腕手套，原创粗模）、第三人称身体、展示模型与图标，见 tools/README_arms.md / README_body.md。
# 所有技能都是 @skill 从零写的，不以任何原版技能为底；技能手的动作由各技能的 hand_anim 表现步骤驱动（状态名见 assets/pugilist/model.json 的 hand.states）。
#
# 写法：节点（内部类）按声明顺序编号（第 0 个、第 1 个……），依次运行：上一个结束时建下一个；when="after_hit" 的节点只在上一个命中过时才建。
# 类属性是两层共用的参数；charge 给出"蓄力为 0 / 蓄满"时的取值，按蓄力比例插值；Hit 等回调在逻辑层执行，用 cl_action 自由写。
# show 是客户端表现时间线（只在施放者自己的屏幕上执行；节点的 hit 时间线每个节点只执行一次）。
import cl_action
from gfmod import awaken, awaken_level, fx, grade, hero, mode, node, on, passive, resource, resource_add, resource_value, skill

# ---- 手感参数：集中在这里调（[a, b] 表示 蓄力为 0 时 a、蓄满时 b）----
FIST = {
    "cooldown": 6.0,                  # 冷却（秒）
    "charge_time": 1.0,               # 蓄满要按住多久（秒）
    "hold_move_scale": 0.45,          # 按住蓄力期间移动速度的倍数（松开 / 取消立即恢复）
    "dash_distance": [6.0, 18.0],     # 冲刺距离（米）
    "dash_speed": [32.0, 48.0],       # 冲刺速度（米/秒；18 米约 0.38 秒）
    "air_speed_scale": 1.3,           # 人在空中出拳：速度再乘这个倍数（沿准星方向，含俯仰）
    "air_distance_scale": 1.5,        # 人在空中出拳：距离再乘这个倍数
    "carry_air": 0.6,                 # 空中出拳没撞到敌人：冲刺结束时末速度的这个比例留给自己继续飞（之后重力自然落下）
    "carry_ground": 0.1,              # 地面出拳没撞到敌人：保留的比例（很少）
    "dash_radius": 1.2,               # 冲刺路径的命中半径（米）
    "punch_offset": 1.4,              # 拳击球心在角色前方多远（米）
    "punch_radius": 2.5,              # 拳击范围半径（米）
    "punch_att": [0.8, 2.0],          # 拳击伤害 = 技能 Att x 这个倍数（随蓄力）
    "knock_distance": [7.0, 14.0],    # 主目标被打飞的距离（米，随蓄力）
    "knock_side": 0.6,                # 范围边缘的目标打飞距离是主目标的多少倍
    "knock_time": 0.4,                # 打飞用时（秒）
    "knock_lift": [0.6, 1.4],         # 打飞时的低弧线上抛高度（米）
    "knock_stun": 0.5,                # 落地后的硬直（秒）
    "wall_att": 30000,                # 途中撞墙追加的伤害（Att）
    "wall_stun": 0.8,                 # 撞墙后再硬直（秒）
    "shake_amp": 6.0,                 # 命中震屏幅度
    "hitstop": 0.07,                  # 命中顿帧（秒）
    "fov_punch": -7.0,                # 命中瞬间 FOV 变化（度，负数是往前冲的感觉），随后回弹
    "airborne_bonus": 1.25,           # 打浮空中（被冲天拳挑起）的敌人：伤害与击退距离再乘这个倍数
}
SHIFT = {"cooldown": 0.8}           # 变身 / 退出的切换技能
CANNON = {                          # 手炮（形态内左键，霰弹）：4 发充能，逐发恢复
    "charges": 4, "recover": 0.8, "interval": 0.33,   # 格数、每格恢复（秒）、最小间隔（秒，约每秒 3 发）
    "distance": 45.0,                                 # 射程（米）
    "pellets": 12, "spread": 4.5,                     # 弹丸数、散布半角（度）：准星周围圆形散布，近处几乎全中，远处散开
    "falloff": 0.3,                                   # 伤害随距离线性衰减到射程处的这个倍数
    # 伤害按主武器（变身时手持的那把，形态内不变）的输出算：一发（12 颗全中）= 主武器 dps_seconds 秒的输出（W("DPS")：一枪 × 每秒枪数，
    # 吃武器的等级、铭刻 / 秘卷改的攻击 / 射速 / 弹道），每颗 = 一发 / 12 × 距离衰减。持续开火每 0.8 秒一发 -> 0.7 / 0.8 ≈ 主武器持续输出的 88%
    # （贴脸全中、不算换弹；弹丸没有弱点暴击、远处散开衰减，实际更低）；4 格充能连发约 1 秒打出 4 × 0.7 = 2.8 秒的输出，是起手爆发。
    "dps_seconds": 0.7,
    "fallback_att": 3.0,                              # 没有可用的主武器（没拿 / 基础武器位 / 那把已不在）：一发 = 技能 Att x 这个倍数（12 万，与旧数值相同）
    "recoil": 2.5,                                    # 开火的镜头后坐（震屏幅度）
}
CROSSHAIR = {                       # 拳法形态的准星（替换原版武器准星）：圆环按手炮的充能格数分段（觉醒"弹仓"加格数时跟着变），
    "style": "ring", "skill": 9091, "segments": "charges",   # 亮段 = 可用的发数，正在恢复的那段沿弧填充，打空时全暗
    "size": 22, "thickness": 2.0, "gap": 10, "dot": 3,       # 半径 / 线宽（1080p 像素，随分辨率缩放）、段间空隙（度）、中心点直径
    "spread": 6, "recover": 0.16,                            # 开火时圆环外扩的像素与收回时间（秒）
    "hit": True, "empty": "both",                            # 命中时中心闪光；没子弹时按左键：抖动 + 变红
    "color": "auto",                                         # auto = 玩家在设置里选的原版准星颜色（缺省浅黄白）
}
SLAM = {                            # 砸地（形态内 E）：按住瞄准（落点处向前铺开的宽扇形指示器），松开后弧线突进扑向落点，落地冲击
    "cooldown": 7.0,
    "max_range": 25.0, "tap": 0.5, "tap_time": 0.15,             # 最远落点距离（米）；轻点（按住不到 tap_time 秒）时落点取最远距离的几成
    "move_scale": 0.45,                                           # 按住瞄准期间移动速度的倍数（松开 / 取消立即恢复）
    "hop_speed": 16.0, "hop_time": 0.15, "hop_lift": 1.3,         # 起跳：速度、时长（秒）、向上分量（只在地面上起冲时加；人在空中直接俯冲）
    "dive_speed": 45.0, "dive_time": 0.6,                         # 扑向落点：速度（米/秒）、最长时间（到点即停；25 米约 0.55 秒）
    "length": 9.5, "angle": 150.0, "near": 1.8, "height": 3.0,    # 冲击范围（cone）：从落点向前铺开的扇形（长度、全角）+ 落点周围 near 米的近身圈（身后两侧也算）
    "att": 1.4,                                                   # 伤害倍数
    "knock_distance": 7.0, "knock_time": 0.35, "knock_lift": 1.1, # 命中的敌人被向前上方击退
    "stun": 0.9,                                                  # 落地后眩晕（秒；定身 + 头顶转圈的星星，Boss / 免控不吃）
    "shake_amp": 8.0,
}
FINALE = {                          # 终结技"毁天灭地"（形态内 Q，拳意满时）
    "rage_max": 100, "rage_per_damage": 0.002, "rage_per_kill": 3.0,   # 拳意上限；每点伤害 / 每次击杀加多少（只在拳法形态内增长，死亡清零）
    "rise_speed": 35.0, "rise_time": 0.4,                              # 升空：速度、时长（约 14 米；受控上升，不靠跳跃初速度）
    "hover_time": 4.0, "mark_radius": 7.0, "mark_range": 30.0,         # 悬停选点：最长时间（屏幕中下方倒计时条；左键提前砸落）、落点圈半径、最远水平距离
    "view": "topdown", "view_key": "Mouse1", "view_height": 16.0,      # 悬停时的视角：topdown 俯视 / normal 第一人称；右键切换；俯视镜头高度
    "dive_speed": 55.0, "dive_time": 1.2,                              # 俯冲：速度、最长时间（到点即停）
    "radius": 8.0, "att": 4.0,                                         # 落地冲击半径、伤害倍数
    "knock_distance": 9.0, "knock_lift": 2.5, "stun": 1.5,             # 击飞（向外）与落地后击晕
    "invulnerable": 6.0,                                               # 技能期间免伤、不可命中（敌方攻击判定直接略过你，怪物不选你）；技能结束即移除
}
PASSIVE = {                         # 英雄自带的两个被动（@passive，挂在 @hero(passives=) 上）
    "guard_hit_shield": 20,         # 硬气功：崩拳 / 砸地 / 冲天拳 / 毁天灭地每命中一个敌人，得到这么多临时护盾（面板数；同一次施放对同一个敌人只算一次，
                                    # 一拳打到三个敌人是 60）。手炮是武器，不算。0 = 关掉
    "guard_on": "none",             # 另一种触发（按伤害事件、带内置冷却）："hurt" 受到伤害后 / "hit" 造成伤害后 / "both" / "none" 不用
    "guard_shield": 40,             # ↑ 那种触发给的临时护盾（面板数）
    "guard_time": 4.0,              # 临时护盾持续（秒）：到期收回没被打掉的部分（游戏的"过量护盾"：护盾上限与当前护盾同加，受伤先扣它）
    "guard_cooldown": 3.0,          # "guard_on" 那种触发的内置冷却（秒）
    "press_bonus": 30,              # 乘势：对处在击飞（冲天拳）/ 击退（崩拳、砸地、终结技）/ 击晕（砸地、终结技）中的敌人，造成的伤害 +这么多 %
}
SKYWARD = {                         # 冲天拳（形态内 Shift）：挑飞面前的敌人，自己快速升空并短暂滞空，可接崩拳 / 砸地 / 手炮
    "cooldown": 8.0,
    "radius": 2.2, "offset": 1.8,                     # 挑飞范围（球心在前方多远）
    "rise_height": 4.5, "rise_time": 0.18,            # 自己升空：高度（米）、用时（秒；受控快速上升；路径上有顶 / 空气墙时自动降低）
    "float_time": 0.2,                                # 到顶后滞空（秒），之后正常下落
    "launch_height": 4.5, "launch_time": 1.6,         # 敌人被挑飞的高度与浮空时长（与自己同高，便于空中接崩拳）
    "blocking": 0.18,                                 # 起手后这么多秒（= 升空用时，起跳完成）内不能接别的技能，之后按别的技能会打断冲天拳直接衔接
}


def _lerp(pair, k):
    return pair[0] + (pair[1] - pair[0]) * k


# ---- 觉醒（@awaken，在文件末尾声明）：技能回调里按等级取加成。修正表（mods）之外的效果都写在这里 ----
AWK = {"long_reach": 18501, "quick_breath": 18502, "rising_dragon": 18503, "earth_split": 18504,        # 觉醒 / 等级被动用被动号段 18500–19999
       "magazine": 18505, "quick_reload": 18506, "dense_barrage": 18507, "iron_guard": 18508,
       "seething": 18509, "cataclysm_plus": 18510, "embers": 18511, "overflow": 18512}
AWK_VAL = {                                     # 每级的数值（下标 = 等级 - 1）
    "long_reach_knock": [1.1, 1.2, 1.35],       # 崩拳击退距离倍数
    "rising_refund": [1.0, 1.5, 2.0],           # 冲天拳命中浮空敌人：返还冷却（秒）
    "earth_split_stun": [0.3, 0.6, 0.9],        # 砸地眩晕延长（秒）
    "iron_guard_shield": [5, 10, 15],           # 形态内技能命中：恢复护盾（面板数，每次施放最多一次）
    "cataclysm_att": [1.2, 1.4, 1.6],           # 终结技伤害倍数
    "embers_rage": [8.0, 14.0, 20.0],           # 终结技每击杀返还拳意
    "overflow_att": [1.1, 1.2, 1.3],            # 拳意满时技能伤害倍数
}


def _awk(skill, key, table=None):
    """觉醒 key 的等级对应的数值（table 缺省同名）；没有这个觉醒时返回 None。"""
    lvl = awaken_level(skill, AWK[key])
    if lvl <= 0:
        return None
    vals = AWK_VAL[table or key]
    return vals[min(lvl, len(vals)) - 1]


def _overflow(skill):
    """拳意满时"满溢"觉醒的伤害倍数（没有 / 拳意不满时 1）。"""
    bonus = _awk(skill, "overflow", "overflow_att")
    if bonus and resource_value(skill, "rage") >= FINALE["rage_max"]:
        return bonus
    return 1.0


def _att(skill, base):
    """伤害（Att）：拳意满时有"满溢"觉醒的加成。"""
    return int(base * _overflow(skill))


def _on_hit(skill, guard=True):
    """形态内技能命中的共通效果：硬气功（每命中一个敌人得一份临时护盾）、"铁拳护体"恢复护盾（每次施放最多一次）。
    guard=False：这一下不算硬气功（手炮是武器，不是技能）。"""
    if guard and PASSIVE["guard_hit_shield"] > 0:
        oVictim = fx.victim(skill)
        seen = skill.m_Cache.setdefault("gf_guard_hit", set())      # m_Cache 每次施放一份：同一次施放对同一个敌人只给一次
        key = getattr(oVictim, "m_ID", None)
        if oVictim is not None and key not in seen:
            seen.add(key)
            fx.overshield(skill, PASSIVE["guard_hit_shield"], PASSIVE["guard_time"])
    amount = _awk(skill, "iron_guard", "iron_guard_shield")
    if amount and not skill.m_Cache.get("gf_iron_guard"):
        skill.m_Cache["gf_iron_guard"] = True
        fx.shield(skill, amount)


@skill(sid=9081, icon="assets/icons/skills/9081.png", cooldown=FIST["cooldown"], hold=True, charge_time=FIST["charge_time"], hold_move_scale=FIST["hold_move_scale"],
       category="career",                              # 主要技能：秘卷 / 祝福里"主要技能次数 / 冷却 / 使用主要技能时"的效果对它生效
       name={"SimpleCN": "崩拳", "TraditionCN": "崩拳", "English": "Collapsing Fist"},
       desc={"SimpleCN": "按住蓄力（最多 1 秒），松开向准星方向冲出：撞到第一个敌人即停，一拳把面前的敌人沿出拳方向打飞；撞墙额外受伤。蓄力越久冲得越远、打得越重。",
             "English": "Hold to charge (up to 1 s), release to dash toward the crosshair: stop at the first enemy and punch everything in front "
                        "flying along the punch; extra damage on wall impact. Longer charge, longer dash, harder hit."})
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}
    show = {"hold": [{"do": "hand_anim", "state": "ChargeStart", "fade": 0.05}],          # 按住蓄力：拳套后拉（接 ChargeLoop 循环）
            "start": [{"do": "fov", "delta": 10.0, "time": 0.12},
                      {"do": "hand_anim", "state": "Punch", "fade": 0.03}]}                 # 松开：冲拳（一次性，结束回形态待机）

    class Dash(node.WinkPos):                          # 冲刺：命中第一个敌人即停；人在空中时沿准星方向（含俯仰）冲
        radius = FIST["dash_radius"]
        target = "enemy"
        stop_on_hit = True
        pitch = True
        air_speed_scale = FIST["air_speed_scale"]
        air_distance_scale = FIST["air_distance_scale"]
        carry_air = FIST["carry_air"]
        carry_ground = FIST["carry_ground"]
        charge = {"distance": FIST["dash_distance"], "speed": FIST["dash_speed"]}

    class Punch(node.DirectPos):                       # 拳击：只在冲刺撞到敌人时出（没撞到就冲满距离结束）
        when = "after_hit"
        center = "front"
        offset = FIST["punch_offset"]
        radius = FIST["punch_radius"]
        target = "enemy"
        show = {"hit": [{"do": "hitstop", "time": FIST["hitstop"], "scale": 0.05},
                        {"do": "sound", "path": "sound_hit", "at": "end"},
                        {"do": "camera_shake", "time": 0.22, "speed": 18.0, "amp": [1.5, 0.0, FIST["shake_amp"]]},
                        {"do": "fov", "delta": FIST["fov_punch"], "time": 0.04, "back": 0.12}]}

        @classmethod
        def Hit(cls, skill):
            k = cls.charge(skill)                      # 0..1：这次蓄了多少
            bonus = FIST["airborne_bonus"] if fx.airborne(skill) else 1.0      # 打浮空中的敌人（冲天拳挑起的）有加成
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"] * _lerp(FIST["punch_att"], k) * bonus)})
            _on_hit(skill)
            knock = _lerp(FIST["knock_distance"], k) * (_awk(skill, "long_reach", "long_reach_knock") or 1.0)
            fx.knockback(skill, dir=cls.direction(skill), distance=knock, time=FIST["knock_time"],
                         lift=_lerp(FIST["knock_lift"], k), stun=FIST["knock_stun"], wall_att=FIST["wall_att"], wall_stun=FIST["wall_stun"],
                         falloff=(cls.origin(skill), FIST["punch_radius"], FIST["knock_side"]), airborne_scale=FIST["airborne_bonus"])

    class Recover(node.Timer):                         # 收招：技能多留 0.5 秒（打飞与撞墙判定在技能结束前完成）
        time = FIST["knock_time"] + 0.1


@skill(sid=9082, icon="assets/icons/skills/9082.png", cooldown=SLAM["cooldown"], category="career",
       aim={"max_range": SLAM["max_range"], "shape": "cone", "near": SLAM["near"], "radius": SLAM["length"], "angle": SLAM["angle"],
            "tap": SLAM["tap"], "tap_time": SLAM["tap_time"], "move_scale": SLAM["move_scale"]},
       name={"SimpleCN": "砸地", "TraditionCN": "砸地", "English": "Ground Slam"},
       desc={"SimpleCN": "按住瞄准落点，松开后跃起扑向落点、砸地：落点周围与前方扇形内的敌人受到伤害，被向前上方击退并击晕。轻点直接砸向前方。",
             "English": "Hold to aim, release to leap at the spot and slam: enemies around the landing point and in the wide cone ahead are hit, knocked up and forward, and stunned. Tap to slam straight ahead."})
class GroundSlam:
    m_BaseAttrData = {"Att": 50000}
    m_ForbidRule = 0                                   # 突进期间不加禁止规则
    show = {"hold": [{"do": "hand_anim", "state": "SlamRaise", "fade": 0.06}]}      # 按住瞄准：双拳举过头顶（接 SlamHold 循环，扑向落点时保持）

    class Hop(node.JumpAttack):                        # 短促的弧线起跳（受控突进，不靠重力）；人在空中时直接朝落点
        toward = "mark"
        lift = SLAM["hop_lift"]
        speed = SLAM["hop_speed"]
        time = SLAM["hop_time"]
        stop_on_hit = False

    class Dive(node.JumpAttack):                       # 高速直扑落点：碰到地面 / 敌人或到点即停
        toward = "mark"
        speed = SLAM["dive_speed"]
        time = SLAM["dive_time"]

    class Impact(node.DirectPos):                      # 落地瞬间：从落点向前铺开的宽扇形 + 落点近身圈，朝突进方向
        shape = "cone"
        near = SLAM["near"]
        radius = SLAM["length"]
        angle = SLAM["angle"]
        height = SLAM["height"]
        center = "self"
        facing = "dash"
        target = "enemy"
        show = {"start": [{"do": "camera_shake", "time": 0.35, "speed": 14.0, "amp": [0.0, 0.0, SLAM["shake_amp"]]},
                          {"do": "effect", "path": "explosion_small", "at": "end", "time": 1.5, "scale": 1.5},
                          {"do": "sound", "path": "sound_slam", "at": "end"},
                          {"do": "hand_anim", "state": "SlamLand", "fade": 0.03}],            # 落地：双拳砸到底
                "hit": [{"do": "hitstop", "time": 0.06, "scale": 0.05}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"] * SLAM["att"])})
            _on_hit(skill)
            fx.knockback(skill, dir=cls.direction(skill), distance=SLAM["knock_distance"], time=SLAM["knock_time"],
                         stun=0.1, lift=SLAM["knock_lift"])
            fx.stun(skill, time=SLAM["stun"] + (_awk(skill, "earth_split", "earth_split_stun") or 0.0))   # 先被打飞，落地后再晕（等击退结束）

    class Recover(node.Timer):                         # 收招
        time = 0.25


@skill(sid=9083, icon="assets/icons/skills/9083.png", cooldown=SKYWARD["cooldown"], blocking=SKYWARD["blocking"], category="career",
       name={"SimpleCN": "冲天拳", "TraditionCN": "沖天拳", "English": "Skyward Fist"},
       desc={"SimpleCN": "向前上方挥出一拳并快速升空：面前的敌人受到伤害并被挑飞到与你同高；空中可立刻接崩拳、砸地或手炮。",
             "English": "A rising punch that rockets you upward: enemies in front are launched to your height. Chain into Collapsing Fist, Ground Slam or the Hand Cannon mid-air."})
class SkywardFist:
    m_BaseAttrData = {"Att": 45000}
    m_ForbidRule = 0                                   # 技能期间不加禁止规则

    class Uppercut(node.DirectPos):                    # 起手：挑飞面前的敌人
        radius = SKYWARD["radius"]
        center = "front"
        offset = SKYWARD["offset"]
        target = "enemy"
        show = {"start": [{"do": "sound", "path": "sound_hit", "at": "self"},
                          {"do": "hand_anim", "state": "Uppercut", "fade": 0.03}],           # 自下而上的勾拳
                "hit": [{"do": "camera_shake", "time": 0.12, "speed": 14.0, "amp": [0.0, 0.0, 2.5]},
                        {"do": "sound", "path": "sound_hit_rock", "at": "end"}]}

        @classmethod
        def Hit(cls, skill):
            refund = _awk(skill, "rising_dragon", "rising_refund")
            if refund and fx.airborne(skill) and not skill.m_Cache.get("gf_refund"):     # 挑到已经浮空的敌人：返还冷却（每次施放一次）
                skill.m_Cache["gf_refund"] = True
                fx.refund_cooldown(skill, refund)
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"])})
            _on_hit(skill)
            fx.launch(skill, height=SKYWARD["launch_height"], time=SKYWARD["launch_time"])   # Boss / 霸体 / 免控的怪不吃，返回 False

    class Rise(node.JumpAttack):                       # 受控快速升空（不是跳跃初速度 + 重力的慢起）
        toward = "up"
        speed = SKYWARD["rise_height"] / SKYWARD["rise_time"]
        time = SKYWARD["rise_time"]
        stop_on_hit = False

    class Float(node.Timer):                           # 到顶滞空，之后正常下落
        time = SKYWARD["float_time"]
        hover = True


@skill(sid=9091, icon="assets/icons/skills/9091.png", cooldown=CANNON["recover"], charges=CANNON["charges"], interval=CANNON["interval"], blocking=False,
       name={"SimpleCN": "手炮", "TraditionCN": "手炮", "English": "Hand Cannon"},
       desc={"SimpleCN": "拳法形态下的左键：一发霰弹，准星周围散开十几颗弹丸，贴脸全中、远了散开衰减。4 发充能，逐发恢复。"
                         "伤害随变身时手持的主武器成长：一发全中约等于它 0.7 秒的输出，并享受它的铭刻与武器加成；没有主武器时按固定伤害。",
             "English": "Fist Stance LMB: a shotgun blast of a dozen pellets around the crosshair: devastating up close, spreading and weakening with range. 4 charges, refilled one by one. "
                        "Scales with the main weapon you held when entering the stance: a full blast is about 0.7 s of its output and benefits from its inscriptions and weapon bonuses; "
                        "fixed damage without a main weapon."})
class HandCannon:
    m_BaseAttrData = {"Att": 40000}                    # 没有可用主武器时的底数（× CANNON["fallback_att"]）
    show = {"start": [{"do": "camera_shake", "time": 0.08, "speed": 22.0, "amp": [0.0, 0.0, CANNON["recoil"]]},
                      {"do": "fov", "delta": -2.0, "time": 0.03, "back": 0.08},
                      {"do": "sound", "path": "sound_shotgun", "at": "self"},
                      {"do": "hand_anim", "state": "CannonFire", "fade": 0.02}]}       # 拳面炮口后坐（连发时从头再播）

    class Shot(node.RayCast):                          # 霰弹：逻辑层按客户端报的起点 / 准星方向逐发打射线，每发打中的敌人各调一次 Hit
        # 按主武器的每秒输出定量、按武器伤害结算（WeaponDamage）：武器的元素、幸运一击、铭刻 / 武器向秘卷生效，能打碎隐藏门（秘境门，需要"寻踪探秘"）
        damage = {"kind": "weapon", "base": "dps", "scale": CANNON["dps_seconds"], "fallback": CANNON["fallback_att"]}
        distance = CANNON["distance"]
        pellets = CANNON["pellets"]
        spread = CANNON["spread"]
        falloff = CANNON["falloff"]
        target = "enemy"
        show = {"start": [{"do": "tracer", "time": 0.06, "width": 0.05},                       # 每发一条曳光
                          {"do": "effect", "path": "hit_flesh", "at": "hits", "time": 1.0, "scale": 0.7},   # 每发打中敌人处的火花
                          {"do": "sound", "path": "sound_hit", "at": "hits"}]}                   # 命中声（最多 3 个）

        @classmethod
        def Hit(cls, skill):
            cls.deal(skill, _overflow(skill))          # 平台按 damage 算这一颗：主武器 DPS × 0.7 / 12 × 距离衰减；参数是额外倍率（拳意满时的"满溢"觉醒）
            _on_hit(skill, guard=False)                # 手炮算武器：不触发硬气功


@resource(id="rage", max=FINALE["rage_max"], gain={"damage": FINALE["rage_per_damage"], "kill": FINALE["rage_per_kill"]},
          only_in_mode="fist", name={"SimpleCN": "拳意", "TraditionCN": "拳意", "English": "Fury"})
class Rage:
    pass


@skill(sid=9084, icon="assets/icons/skills/9084.png", cooldown=1.0, cost={"rage": "full"},
       name={"SimpleCN": "毁天灭地", "TraditionCN": "毀天滅地", "English": "Cataclysm"},
       desc={"SimpleCN": "拳意满时可用：腾空而起，悬停选定落点（地面圆圈，左键确认或超时），俯冲砸下，摧毁一大片敌人。空中免伤。",
             "English": "Needs full Fury: soar up, pick a landing spot (ground ring; LMB to confirm), then dive and smash a wide area. Immune to damage while airborne."})
class Cataclysm:
    m_BaseAttrData = {"Att": 60000}
    m_ForbidRule = 0

    @classmethod
    def Start(cls, skill):
        hover_bonus = [0.0, 1.0, 1.5, 2.0][awaken_level(skill, AWK["cataclysm_plus"])]    # "天崩"延长的悬停时间，免伤跟着延长
        fx.invulnerable(skill, FINALE["invulnerable"] + hover_bonus)       # 免伤害（兜住持续伤害、场景伤害）；技能结束（含被打断）即移除
        fx.untargetable(skill, FINALE["invulnerable"] + hover_bonus)       # 不可命中：敌方的子弹 / 近战 / 范围判定略过你，怪物不选你；结束时补回仇恨

    class Rise(node.JumpAttack):                       # 受控上升约 14 米（期间免伤）
        toward = "up"
        speed = FINALE["rise_speed"]
        time = FINALE["rise_time"]
        stop_on_hit = False
        show = {"start": [{"do": "hand_anim", "state": "UltRise", "fade": 0.05}]}       # 拳套收到右上蓄势

    class Aim(node.Timer):                             # 悬停选点：落点圈跟着准星，倒计时条；左键提前砸落，右键切换俯视 / 第一人称
        time = FINALE["hover_time"]
        hover = True
        mark = FINALE["mark_radius"]
        mark_range = FINALE["mark_range"]
        confirm = "Mouse0"
        progress = True
        view = FINALE["view"]
        view_key = FINALE["view_key"]
        view_height = FINALE["view_height"]
        show = {"start": [{"do": "hand_anim", "state": "UltHover", "fade": 0.1}]}       # 悬停：举拳待落

    class Dive(node.JumpAttack):                       # 朝落点俯冲，碰到地面即停
        toward = "mark"
        speed = FINALE["dive_speed"]
        time = FINALE["dive_time"]
        show = {"start": [{"do": "hand_anim", "state": "UltDive", "fade": 0.05}]}       # 俯冲：双拳朝下

    class Impact(node.DirectPos):
        radius = FINALE["radius"]
        center = "self"
        target = "enemy"
        show = {"start": [{"do": "camera_shake", "time": 0.6, "speed": 16.0, "amp": [0.0, 0.0, 12.0]},
                          {"do": "effect", "path": "explosion", "at": "end", "time": 2.5, "scale": 2.5},
                          {"do": "sound", "path": "sound_explosion", "at": "end"},
                          {"do": "sound", "path": "sound_slam", "at": "end"},
                          {"do": "fov", "delta": -8.0, "time": 0.08, "back": 0.25},
                          {"do": "hand_anim", "state": "UltLand", "fade": 0.03}],
                "hit": [{"do": "hitstop", "time": 0.08, "scale": 0.05}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"] * FINALE["att"] * (_awk(skill, "cataclysm_plus", "cataclysm_att") or 1.0))})
            _on_hit(skill)
            rage = _awk(skill, "embers", "embers_rage")
            victim = fx.victim(skill)
            if rage and victim is not None and victim.IsDead():
                resource_add(skill, "rage", rage)        # 余烬：终结技击杀返还拳意
            vCenter = cls.origin(skill) or skill.GetAttack().GetPos()
            fx.knockback(skill, away_from=vCenter, distance=FINALE["knock_distance"], time=0.45, lift=FINALE["knock_lift"], stun=0.1)
            fx.stun(skill, time=FINALE["stun"])        # 落地后击晕

    class Recover(node.Timer):
        time = 0.3


@skill(sid=9090, icon="assets/icons/skills/9090.png", cooldown=SHIFT["cooldown"],
       name={"SimpleCN": "拳法形态", "TraditionCN": "拳法形態", "English": "Fist Stance"},
       desc={"SimpleCN": "收起枪械，进入拳法形态：左键手炮、右键崩拳、Shift 冲天拳、E 砸地、Q 毁天灭地（拳意满时）。再按 F（面前没有可交互对象时）退出。",
             "English": "Holster your guns and enter Fist Stance: RMB Collapsing Fist, Shift Skyward Fist, E Ground Slam. Press F (with nothing to interact with) to leave."})
class FistStanceToggle:                               # 形态的 enter 切换技能：逻辑层按当前状态进入 / 退出
    class Settle(node.Timer):
        time = 0.25


@mode(id="fist", enter=9090, exit_key="F",
      forbid=["fire", "reload", "switch_weapon", "aim", "weapon_skill", "grenade", "drop_weapon"],
      keys={"Mouse0": 9091, "Mouse1": 9081, "LeftShift": {"skill": 9083, "fallback": "vanilla"}, "E": 9082, "Q": 9084},
      show={"enter": [{"do": "weapon_down", "time": 0.15}, {"do": "fov", "delta": -4.0, "time": 0.15, "back": 0.2},
                      {"do": "hand_anim", "state": "Enter", "fade": 0.05}],            # 举起拳套（接 FormIdle）
            "exit": [{"do": "weapon_up", "time": 0.25}, {"do": "hand_anim", "state": "Exit", "fade": 0.05}]},   # 收走（接 Hidden）
      crosshair=CROSSHAIR)                             # 形态内隐藏原版武器准星，显示手炮的充能圆环；退出（含死亡 / 换关）还原
class FistStance:
    pass


# ---- 英雄自带被动（@hero(passives=)：建英雄时由游戏 AddPerform 并启用；死亡 / 倒地时停用，复活时重开） ----
def _guard_when(kind):
    return lambda ctx: PASSIVE["guard_on"] in (kind, "both") and ctx.amount > 0


@passive(sid=18531, name={"SimpleCN": "硬气功", "TraditionCN": "硬氣功", "English": "Iron Shirt"},
         desc={"SimpleCN": "变身后，技能（不含手炮）每命中一个敌人获得 20 点临时护盾，持续 4 秒", "English": "In fist form, each enemy hit by a skill (hand cannon excluded) grants 20 temporary shield for 4 s"})
class IronShirt:
    @on("took_damage", when=_guard_when("hurt"), cooldown=PASSIVE["guard_cooldown"], cooldown_group="guard")
    def hurt(cls, ctx):
        fx.overshield(ctx.owner, PASSIVE["guard_shield"], PASSIVE["guard_time"])

    @on("dealt_damage", when=_guard_when("hit"), cooldown=PASSIVE["guard_cooldown"], cooldown_group="guard")
    def hit(cls, ctx):
        fx.overshield(ctx.owner, PASSIVE["guard_shield"], PASSIVE["guard_time"])


@passive(sid=18532, name={"SimpleCN": "乘势", "TraditionCN": "乘勢", "English": "Press the Advantage"},
         desc={"SimpleCN": "对被击飞、击退或击晕中的敌人造成的伤害提高 30%", "English": "+30% damage to enemies that are launched, knocked back or stunned"})
class PressTheAdvantage:
    @on("deal_damage", when=lambda ctx: fx.is_controlled(ctx.victim) is not None)
    def press(cls, ctx):
        ctx.damage_factor(pct=PASSIVE["press_bonus"])


@hero(sid=540,                                       # 不写 base：从零的英雄（Career 540、模型号 10540，缺省值）
      name={"SimpleCN": "拳师", "TraditionCN": "拳師", "English": "Pugilist"},
      desc={"SimpleCN": "GFMod 示例英雄：平时持枪，E 进入拳法形态（左键手炮、右键崩拳、Shift 冲天拳、E 砸地、Q 毁天灭地），F 退出。",
            "English": "GFMod sample hero: guns by default, E enters Fist Stance (LMB Hand Cannon, RMB Collapsing Fist, Shift Skyward Fist, E Ground Slam, Q Cataclysm), F leaves."},
      model="assets/pugilist",                         # 技能手、第三人称身体、展示模型、图标
      slots={"Career": 9090, "Throw": 9084},           # 选人 / 技能页展示的两个技能
      attrs={"HPMax": 7500, "ShieldMax": 5000, "MoveSpeed": 520, "Toughness": 20},
      defend="shield",
      start_weapon=1202,
      modes=["fist"],
      keys={"E": 9090, "Q": None},                     # 形态外：E 变身；Q 只吃掉（这个英雄没有原版投掷）
      passives=[18531, 18532],                         # 自带被动：硬气功、乘势
      trees=[{"name": {"SimpleCN": "拳劲", "TraditionCN": "拳勁", "English": "Fist Force"},
              "desc": {"SimpleCN": "崩拳、冲天拳与砸地更远、更快、更重。", "English": "Farther, faster, heavier fists."}},
             {"name": {"SimpleCN": "炮火", "TraditionCN": "炮火", "English": "Cannonade"},
              "desc": {"SimpleCN": "手炮弹仓更大、装填更快、弹幕更密；命中护身。", "English": "Bigger magazine, faster reload, denser blasts."}},
             {"name": {"SimpleCN": "怒意", "TraditionCN": "怒意", "English": "Fury"},
              "desc": {"SimpleCN": "拳意来得更快，毁天灭地更强。", "English": "Faster fury and a stronger Cataclysm."}}])
class Pugilist:
    pass


# ---- 觉醒（局内拿金杯时三选一；同一个再抽到升一级）。mods 是对技能 / 资源参数的修正（两层同一公式），其余效果写在上面的技能回调里 ----
# 树 1 拳劲
@awaken(sid=AWK["long_reach"], hero=540, max_level=3, weight=10, tree=1,
        name={"SimpleCN": "崩山步", "TraditionCN": "崩山步", "English": "Mountain Step"},
        desc={"SimpleCN": ["崩拳冲刺距离 {mul0}%，击退距离 +10%", "崩拳冲刺距离 {mul0}%，击退距离 +20%", "崩拳冲刺距离 {mul0}%，击退距离 +35%"],
              "English": ["Collapsing Fist dash {mul0}%, knockback +10%", "dash {mul0}%, knockback +20%", "dash {mul0}%, knockback +35%"]})
class MountainStep:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.15, 1.3, 1.5]}]


@awaken(sid=AWK["quick_breath"], hero=540, max_level=3, weight=10, tree=1,
        name={"SimpleCN": "一息蓄劲", "TraditionCN": "一息蓄勁", "English": "Single Breath"},
        desc={"SimpleCN": "崩拳蓄满所需时间 {mul0}%", "English": "Collapsing Fist charge time {mul0}%"})
class SingleBreath:
    mods = [{"skill": 9081, "param": "charge_time", "mul": [0.85, 0.7, 0.55]}]


@awaken(sid=AWK["rising_dragon"], hero=540, max_level=3, weight=8, tree=1,
        name={"SimpleCN": "升龙余韵", "TraditionCN": "升龍餘韻", "English": "Rising Dragon"},
        desc={"SimpleCN": ["冲天拳冷却 {add0} 秒；挑中已浮空的敌人时返还 1 秒冷却", "冲天拳冷却 {add0} 秒；挑中已浮空的敌人时返还 1.5 秒冷却",
                           "冲天拳冷却 {add0} 秒；挑中已浮空的敌人时返还 2 秒冷却"],
              "English": ["Skyward Fist cooldown {add0} s; hitting an airborne enemy refunds 1 s", "cooldown {add0} s; refund 1.5 s", "cooldown {add0} s; refund 2 s"]})
class RisingDragon:
    mods = [{"skill": 9083, "param": "cooldown", "add": [-1.0, -2.0, -3.0]}]


@awaken(sid=AWK["earth_split"], hero=540, max_level=3, weight=8, tree=1,
        name={"SimpleCN": "裂地", "TraditionCN": "裂地", "English": "Earth Split"},
        desc={"SimpleCN": ["砸地冲击范围 {mul0}%，眩晕 +0.3 秒", "砸地冲击范围 {mul0}%，眩晕 +0.6 秒", "砸地冲击范围 {mul0}%，眩晕 +0.9 秒"],
              "English": ["Ground Slam area {mul0}%, stun +0.3 s", "area {mul0}%, stun +0.6 s", "area {mul0}%, stun +0.9 s"]})
class EarthSplit:
    mods = [{"skill": 9082, "param": "Impact.radius", "mul": [1.1, 1.2, 1.3]},
            {"skill": 9082, "param": "Impact.near", "mul": [1.1, 1.2, 1.3]},
            {"skill": 9082, "param": "aim.radius", "mul": [1.1, 1.2, 1.3]},          # 落点指示器跟着变大
            {"skill": 9082, "param": "aim.near", "mul": [1.1, 1.2, 1.3]}]


# 树 2 炮火
@awaken(sid=AWK["magazine"], hero=540, max_level=3, weight=10, tree=2,
        name={"SimpleCN": "扩容弹仓", "TraditionCN": "擴容彈倉", "English": "Extended Magazine"},
        desc={"SimpleCN": "手炮充能 {add0}", "English": "Hand Cannon charges {add0}"})
class ExtendedMagazine:
    mods = [{"skill": 9091, "param": "charges", "add": [1, 2, 3]}]


@awaken(sid=AWK["quick_reload"], hero=540, max_level=3, weight=10, tree=2,
        name={"SimpleCN": "速装", "TraditionCN": "速裝", "English": "Quick Reload"},
        desc={"SimpleCN": "手炮每发恢复时间 {mul0}%", "English": "Hand Cannon recovery time {mul0}%"})
class QuickReload:
    mods = [{"skill": 9091, "param": "cooldown", "mul": [0.9, 0.8, 0.7]}]


@awaken(sid=AWK["dense_barrage"], hero=540, max_level=3, weight=8, tree=2,
        name={"SimpleCN": "密集弹幕", "TraditionCN": "密集彈幕", "English": "Dense Barrage"},
        desc={"SimpleCN": "手炮弹丸 {add0}，散布 {mul1}%", "English": "Hand Cannon pellets {add0}, spread {mul1}%"})
class DenseBarrage:
    mods = [{"skill": 9091, "param": "Shot.pellets", "add": [2, 4, 6]},
            {"skill": 9091, "param": "Shot.spread", "mul": [0.9, 0.8, 0.7]}]


@awaken(sid=AWK["iron_guard"], hero=540, max_level=3, weight=8, tree=2,
        name={"SimpleCN": "铁拳护体", "TraditionCN": "鐵拳護體", "English": "Iron Guard"},
        desc={"SimpleCN": ["拳法形态下技能命中时恢复 5 点护盾（每次施放一次）", "命中时恢复 10 点护盾", "命中时恢复 15 点护盾"],
              "English": ["Fist Stance skill hits restore 5 shield (once per cast)", "restore 10 shield", "restore 15 shield"]})
class IronGuard:
    pass


# 树 3 怒意
@awaken(sid=AWK["seething"], hero=540, max_level=3, weight=10, tree=3,
        name={"SimpleCN": "怒火中烧", "TraditionCN": "怒火中燒", "English": "Seething"},
        desc={"SimpleCN": "拳意获取 {mul0}%", "English": "Fury gain {mul0}%"})
class Seething:
    mods = [{"resource": "rage", "param": "gain", "mul": [1.25, 1.5, 1.8]}]


@awaken(sid=AWK["cataclysm_plus"], hero=540, max_level=3, weight=8, tree=3,
        name={"SimpleCN": "天崩", "TraditionCN": "天崩", "English": "Skyfall"},
        desc={"SimpleCN": ["毁天灭地范围 {mul0}%、伤害 +20%，悬停时间 {add2} 秒", "毁天灭地范围 {mul0}%、伤害 +40%，悬停时间 {add2} 秒",
                           "毁天灭地范围 {mul0}%、伤害 +60%，悬停时间 {add2} 秒"],
              "English": ["Cataclysm area {mul0}%, damage +20%, hover {add2} s", "area {mul0}%, damage +40%, hover {add2} s",
                          "area {mul0}%, damage +60%, hover {add2} s"]})
class Skyfall:
    mods = [{"skill": 9084, "param": "Impact.radius", "mul": [1.15, 1.3, 1.45]},
            {"skill": 9084, "param": "Aim.mark", "mul": [1.15, 1.3, 1.45]},          # 落点圈跟着变大
            {"skill": 9084, "param": "Aim.time", "add": [1.0, 1.5, 2.0]}]


@awaken(sid=AWK["embers"], hero=540, max_level=3, weight=8, tree=3,
        name={"SimpleCN": "余烬", "TraditionCN": "餘燼", "English": "Embers"},
        desc={"SimpleCN": ["毁天灭地每击杀一个敌人返还 8 点拳意", "每击杀返还 14 点拳意", "每击杀返还 20 点拳意"],
              "English": ["Cataclysm kills refund 8 Fury each", "refund 14 Fury each", "refund 20 Fury each"]})
class Embers:
    pass


@awaken(sid=AWK["overflow"], hero=540, max_level=3, weight=6, tree=3,
        name={"SimpleCN": "满溢", "TraditionCN": "滿溢", "English": "Overflow"},
        desc={"SimpleCN": ["拳意满时技能伤害 +10%", "拳意满时技能伤害 +20%", "拳意满时技能伤害 +30%"],
              "English": ["Skill damage +10% at full Fury", "+20% at full Fury", "+30% at full Fury"]})
class Overflow:
    pass


# ---- 英雄等级被动（1–5 级各一条；mod 英雄始终满级，全部生效；等级面板显示 name / desc） ----
@grade(sid=18521, hero=540, level=1, name={"SimpleCN": "强健体魄", "English": "Sturdy Frame"},
       desc={"SimpleCN": "生命上限 {attr_add0}", "English": "Max HP {attr_add0}"})
class GradeSturdy:
    attrs = [{"attr": "HPMax", "add": 3000}]       # 内部单位：面板 +30（原版等级被动"生命值增加30"写的也是 3000，herogradepf/p6051.py）


@grade(sid=18522, hero=540, level=2, name={"SimpleCN": "迅捷步法", "English": "Swift Feet"},
       desc={"SimpleCN": "移动速度 {attr_pct0}%", "English": "Move speed {attr_pct0}%"})
class GradeSwift:
    attrs = [{"attr": "MoveSpeed", "pct": 5}]


@grade(sid=18523, hero=540, level=3, name={"SimpleCN": "炮膛精修", "English": "Tuned Chamber"},
       desc={"SimpleCN": "手炮每发恢复时间 {mul0}%", "English": "Hand Cannon recovery time {mul0}%"})
class GradeChamber:
    mods = [{"skill": 9091, "param": "cooldown", "mul": 0.9}]


@grade(sid=18524, hero=540, level=4, name={"SimpleCN": "蓄势待发", "English": "Primed"},
       desc={"SimpleCN": "每局开始时拳意 +30", "English": "Start each run with 30 Fury"})
class GradePrimed:
    @classmethod
    def on_gain(cls, hero, level):
        resource_add(hero, "rage", 30.0, "grade")


@grade(sid=18525, hero=540, level=5, name={"SimpleCN": "坚韧护盾", "English": "Stalwart Shield"},
       desc={"SimpleCN": "护盾上限 {attr_add0}", "English": "Max shield {attr_add0}"})
class GradeStalwart:
    attrs = [{"attr": "ShieldMax", "add": 2000}]   # 面板 +20（原版"护盾上限+20" = 2000，herogradepf/p6057.py）
