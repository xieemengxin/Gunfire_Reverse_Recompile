# 示例英雄"拳师"：平时是普通的第一人称持枪英雄，E 变身进入"拳法形态"（没有持续时间，F 退出；死亡 / 复活 / 换关自动退出）。
# 形态内禁用武器（开火、换枪、开镜、装填、投掷都不交给原版），按键改为：
#   右键 = 崩拳（按住蓄力、松开冲拳：冲刺命中第一个敌人即停 -> 拳击把面前的敌人沿出拳方向打飞）
#   Shift = 冲天拳（前方命中的敌人被击飞，自己跃起）；冲天拳冷却中时 Shift 交还原版冲刺
#   E = 砸地（按住瞄准：地面扇形指示器跟准星、最远 15 米；松开后弧线突进扑向落点，落地扇形冲击；轻点直接砸向前方）
#   左键 = 手炮（瞬发命中扫描 + 命中点爆炸；4 发充能、逐发恢复，最小间隔 0.33 秒）
#   Q = 毁天灭地（拳意满时：升空 -> 悬停选点（地面圆圈，左键确认或超时）-> 俯冲砸下；空中免伤）
#   拳意：只在拳法形态内、按造成的伤害与击杀增长，死亡清零；技能栏上方显示，满时提示"就绪"
# 形态外：E 只有"变身"，Q 被吃掉（外壳英雄 205 的原版 E / Q 不可用）。
# 英雄借太子（205）的壳：模型、职业沿用 205（自有英雄壳与职业是后续步骤）。所有技能都是 @skill 从零写的，不以任何原版技能为底。
#
# 写法：节点（内部类）按声明顺序编号（第 0 个、第 1 个……），依次运行：上一个结束时建下一个；when="after_hit" 的节点只在上一个命中过时才建。
# 类属性是两层共用的参数；charge 给出"蓄力为 0 / 蓄满"时的取值，按蓄力比例插值；Hit 等回调在逻辑层执行，用 cl_action 自由写。
# show 是客户端表现时间线（只在施放者自己的屏幕上执行；节点的 hit 时间线每个节点只执行一次）。
import cl_action
from gfmod import fx, hero, mode, node, resource, skill

# ---- 手感参数：集中在这里调（[a, b] 表示 蓄力为 0 时 a、蓄满时 b）----
FIST = {
    "cooldown": 6.0,                  # 冷却（秒）
    "charge_time": 1.0,               # 蓄满要按住多久（秒）
    "dash_distance": [5.0, 12.0],     # 冲刺距离（米）
    "dash_speed": [28.0, 38.0],       # 冲刺速度（米/秒）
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
}
SHIFT = {"cooldown": 0.8}           # 变身 / 退出的切换技能
CANNON = {                          # 手炮（形态内左键）：4 发充能，逐发恢复
    "charges": 4, "recover": 0.8, "interval": 0.33,   # 格数、每格恢复（秒）、最小间隔（秒，约每秒 3 发）
    "distance": 60.0,                                 # 射程（米）
    "direct_att": 1.0, "blast_att": 0.7,              # 直击 / 爆炸伤害 = 技能 Att x 倍数
    "blast_radius": 3.0, "blast_knock": 3.0,          # 爆炸半径、把周围敌人向外推多远（米）
}
SLAM = {                            # 砸地（形态内 E）：按住瞄准（地面扇形指示器，跟准星），松开后弧线突进扑向落点，落地冲击
    "cooldown": 7.0,
    "max_range": 15.0, "tap": 0.5,                                # 最远落点距离（米）；轻点 E 时落点取准星方向最远距离的几成
    "hop_speed": 14.0, "hop_time": 0.15, "hop_lift": 1.3,         # 起跳：速度、时长（秒）、向上分量（只在地面上起冲时加；人在空中直接俯冲）
    "dive_speed": 32.0, "dive_time": 0.6,                         # 扑向落点：速度（米/秒）、最长时间（到点即停）
    "radius": 5.0, "angle": 140.0, "height": 3.0, "att": 1.4,     # 冲击：朝突进方向的扇形（半径、全角、高度）、伤害倍数
    "knock_distance": 7.0, "knock_time": 0.35, "knock_lift": 1.1, "stun": 0.9,   # 命中的敌人被向前上方击退并硬直
    "shake_amp": 8.0,
}
FINALE = {                          # 终结技"毁天灭地"（形态内 Q，拳意满时）
    "rage_max": 100, "rage_per_damage": 0.002, "rage_per_kill": 3.0,   # 拳意上限；每点伤害 / 每次击杀加多少（只在拳法形态内增长，死亡清零）
    "rise_speed": 22.0, "rise_time": 0.35,                             # 升空：速度、时长（约 7.7 米）
    "hover_time": 1.6, "mark_radius": 6.0, "mark_range": 28.0,         # 悬停选点：最长时间（左键提前确认）、落点圈半径、最远水平距离
    "dive_speed": 48.0, "dive_time": 1.0,                              # 俯冲：速度、最长时间
    "radius": 7.0, "att": 4.0,                                         # 落地冲击半径、伤害倍数
    "knock_distance": 9.0, "knock_lift": 1.6, "stun": 1.5,
    "invulnerable": 5.0,                                               # 技能期间免伤（技能结束即移除）
}
SKYWARD = {"cooldown": 8.0, "radius": 2.2, "offset": 1.8, "jump_height": 2.5, "launch_height": 3.5, "launch_time": 1.0}


def _lerp(pair, k):
    return pair[0] + (pair[1] - pair[0]) * k


@skill(sid=9081, cooldown=FIST["cooldown"], hold=True, charge_time=FIST["charge_time"],
       name={"SimpleCN": "崩拳", "TraditionCN": "崩拳", "English": "Collapsing Fist"},
       desc={"SimpleCN": "按住蓄力（最多 1 秒），松开向准星方向冲出：撞到第一个敌人即停，一拳把面前的敌人沿出拳方向打飞；撞墙额外受伤。蓄力越久冲得越远、打得越重。",
             "English": "Hold to charge (up to 1 s), release to dash toward the crosshair: stop at the first enemy and punch everything in front "
                        "flying along the punch; extra damage on wall impact. Longer charge, longer dash, harder hit."})
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}
    show = {"start": [{"do": "fov", "delta": 10.0, "time": 0.12}]}

    class Dash(node.WinkPos):                          # 冲刺：命中第一个敌人即停
        radius = FIST["dash_radius"]
        target = "enemy"
        stop_on_hit = True
        charge = {"distance": FIST["dash_distance"], "speed": FIST["dash_speed"]}

    class Punch(node.DirectPos):                       # 拳击：只在冲刺撞到敌人时出（没撞到就冲满距离结束）
        when = "after_hit"
        center = "front"
        offset = FIST["punch_offset"]
        radius = FIST["punch_radius"]
        target = "enemy"
        show = {"hit": [{"do": "hitstop", "time": FIST["hitstop"], "scale": 0.05},
                        {"do": "camera_shake", "time": 0.22, "speed": 18.0, "amp": [1.5, 0.0, FIST["shake_amp"]]},
                        {"do": "fov", "delta": FIST["fov_punch"], "time": 0.04, "back": 0.12}]}

        @classmethod
        def Hit(cls, skill):
            k = cls.charge(skill)                      # 0..1：这次蓄了多少
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * _lerp(FIST["punch_att"], k))})
            fx.knockback(skill, dir=cls.direction(skill), distance=_lerp(FIST["knock_distance"], k), time=FIST["knock_time"],
                         lift=_lerp(FIST["knock_lift"], k), stun=FIST["knock_stun"], wall_att=FIST["wall_att"], wall_stun=FIST["wall_stun"],
                         falloff=(cls.origin(skill), FIST["punch_radius"], FIST["knock_side"]))

    class Recover(node.Timer):                         # 收招：技能多留 0.5 秒（打飞与撞墙判定在技能结束前完成）
        time = FIST["knock_time"] + 0.1


@skill(sid=9082, cooldown=SLAM["cooldown"],
       aim={"max_range": SLAM["max_range"], "shape": "sector", "radius": SLAM["radius"], "angle": SLAM["angle"], "tap": SLAM["tap"]},
       name={"SimpleCN": "砸地", "TraditionCN": "砸地", "English": "Ground Slam"},
       desc={"SimpleCN": "按住瞄准落点，松开后跃起扑向落点、砸地：前方扇形内的敌人受到伤害，被向前上方击退并硬直。轻点直接砸向前方。",
             "English": "Hold to aim, release to leap at the spot and slam: enemies in the cone ahead are hit, knocked up and forward, and staggered. Tap to slam straight ahead."})
class GroundSlam:
    m_BaseAttrData = {"Att": 50000}
    m_ForbidRule = 0                                   # 突进期间不加禁止规则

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

    class Impact(node.DirectPos):                      # 落地瞬间：以落点为中心、朝突进方向的扇形
        shape = "sector"
        radius = SLAM["radius"]
        angle = SLAM["angle"]
        height = SLAM["height"]
        center = "self"
        facing = "dash"
        target = "enemy"
        show = {"start": [{"do": "camera_shake", "time": 0.35, "speed": 14.0, "amp": [0.0, 0.0, SLAM["shake_amp"]]},
                          {"do": "hitstop", "time": 0.06, "scale": 0.05}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * SLAM["att"])})
            fx.knockback(skill, dir=cls.direction(skill), distance=SLAM["knock_distance"], time=SLAM["knock_time"],
                         stun=SLAM["stun"], lift=SLAM["knock_lift"])

    class Recover(node.Timer):                         # 收招
        time = 0.25


@skill(sid=9083, cooldown=SKYWARD["cooldown"],
       name={"SimpleCN": "冲天拳", "TraditionCN": "沖天拳", "English": "Skyward Fist"},
       desc={"SimpleCN": "向前上方挥出一拳并跃起：面前的敌人受到伤害并被击飞。",
             "English": "Leap with a rising punch: enemies in front of you are hit and launched into the air."})
class SkywardFist:
    m_BaseAttrData = {"Att": 45000}
    m_ForbidRule = 0                                   # 技能期间不加禁止规则（要能起跳）
    show = {"start": [{"do": "jump", "height": SKYWARD["jump_height"]}]}

    class Uppercut(node.DirectPos):
        radius = SKYWARD["radius"]
        center = "front"
        offset = SKYWARD["offset"]
        target = "enemy"
        show = {"hit": [{"do": "camera_shake", "time": 0.12, "speed": 14.0, "amp": [0.0, 0.0, 2.5]}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": skill.m_Cache["Att"]})
            fx.launch(skill, height=SKYWARD["launch_height"], time=SKYWARD["launch_time"])   # Boss / 霸体 / 免控的怪不吃，返回 False

    class Rise(node.Timer):                            # 维持技能到落地前后
        time = 0.6


@skill(sid=9091, cooldown=CANNON["recover"], charges=CANNON["charges"], interval=CANNON["interval"],
       name={"SimpleCN": "手炮", "TraditionCN": "手炮", "English": "Hand Cannon"},
       desc={"SimpleCN": "拳法形态下的左键：瞬发一炮，命中点爆炸，炸开周围的敌人。4 发充能，逐发恢复。",
             "English": "Fist Stance LMB: an instant shot that explodes at the impact point and blows nearby enemies away. 4 charges, refilled one by one."})
class HandCannon:
    m_BaseAttrData = {"Att": 40000}
    show = {"start": [{"do": "camera_shake", "time": 0.08, "speed": 20.0, "amp": [0.0, 0.0, 1.5]}]}

    class Shot(node.RayCast):                          # 命中扫描：第一帧打完，打中敌人调 Hit；打到地形也有命中点
        distance = CANNON["distance"]
        target = "enemy"

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * CANNON["direct_att"])})

    class Blast(node.DirectPos):                       # 在射线终点（命中点，没打中就是最远处）爆炸
        center = "prev_end"
        radius = CANNON["blast_radius"]
        target = "enemy"

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * CANNON["blast_att"])})
            fx.knockback(skill, away_from=cls.origin(skill), distance=CANNON["blast_knock"], time=0.25, stun=0.2, lift=0.4)


@resource(id="rage", max=FINALE["rage_max"], gain={"damage": FINALE["rage_per_damage"], "kill": FINALE["rage_per_kill"]},
          only_in_mode="fist", name={"SimpleCN": "拳意", "TraditionCN": "拳意", "English": "Fury"})
class Rage:
    pass


@skill(sid=9084, cooldown=1.0, cost={"rage": "full"},
       name={"SimpleCN": "毁天灭地", "TraditionCN": "毀天滅地", "English": "Cataclysm"},
       desc={"SimpleCN": "拳意满时可用：腾空而起，悬停选定落点（地面圆圈，左键确认或超时），俯冲砸下，摧毁一大片敌人。空中免伤。",
             "English": "Needs full Fury: soar up, pick a landing spot (ground ring; LMB to confirm), then dive and smash a wide area. Immune to damage while airborne."})
class Cataclysm:
    m_BaseAttrData = {"Att": 60000}
    m_ForbidRule = 0

    @classmethod
    def Start(cls, skill):
        fx.invulnerable(skill, FINALE["invulnerable"])     # 只免伤害（不丢仇恨）；技能结束（含被打断）即移除

    class Rise(node.JumpAttack):                       # 直上升空
        toward = "up"
        speed = FINALE["rise_speed"]
        time = FINALE["rise_time"]
        stop_on_hit = False

    class Aim(node.Timer):                             # 悬停选点：落点圈跟着准星，左键提前确认
        time = FINALE["hover_time"]
        hover = True
        mark = FINALE["mark_radius"]
        mark_range = FINALE["mark_range"]
        confirm = "Mouse0"
        show = {"start": [{"do": "fov", "delta": 10.0, "time": 0.3}]}

    class Dive(node.JumpAttack):                       # 朝落点俯冲，碰到地面即停
        toward = "mark"
        speed = FINALE["dive_speed"]
        time = FINALE["dive_time"]

    class Impact(node.DirectPos):
        radius = FINALE["radius"]
        center = "self"
        target = "enemy"
        show = {"start": [{"do": "camera_shake", "time": 0.5, "speed": 16.0, "amp": [0.0, 0.0, 9.0]},
                          {"do": "hitstop", "time": 0.08, "scale": 0.05}, {"do": "fov", "delta": -8.0, "time": 0.08, "back": 0.25}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * FINALE["att"])})
            vCenter = cls.origin(skill) or skill.GetAttack().GetPos()
            fx.knockback(skill, away_from=vCenter, distance=FINALE["knock_distance"], time=0.4, lift=FINALE["knock_lift"], stun=FINALE["stun"])

    class Recover(node.Timer):
        time = 0.3


@skill(sid=9090, cooldown=SHIFT["cooldown"],
       name={"SimpleCN": "拳法形态", "TraditionCN": "拳法形態", "English": "Fist Stance"},
       desc={"SimpleCN": "收起枪械，进入拳法形态：左键手炮、右键崩拳、Shift 冲天拳、E 砸地、Q 毁天灭地（拳意满时）。再按 F（面前没有可交互对象时）退出。",
             "English": "Holster your guns and enter Fist Stance: RMB Collapsing Fist, Shift Skyward Fist, E Ground Slam. Press F (with nothing to interact with) to leave."})
class FistStanceToggle:                               # 形态的 enter 切换技能：逻辑层按当前状态进入 / 退出
    class Settle(node.Timer):
        time = 0.25


@mode(id="fist", enter=9090, exit_key="F",
      forbid=["fire", "reload", "switch_weapon", "aim", "weapon_skill", "grenade", "drop_weapon"],
      keys={"Mouse0": 9091, "Mouse1": 9081, "LeftShift": {"skill": 9083, "fallback": "vanilla"}, "E": 9082, "Q": 9084},
      show={"enter": [{"do": "weapon_down", "time": 0.15}, {"do": "fov", "delta": -4.0, "time": 0.15, "back": 0.2}],
            "exit": [{"do": "weapon_up", "time": 0.25}]})
class FistStance:
    pass


@hero(sid=540, base=205,
      name={"SimpleCN": "拳师", "TraditionCN": "拳師", "English": "Pugilist"},
      desc={"SimpleCN": "GFMod 示例英雄：平时持枪，E 进入拳法形态（右键崩拳、Shift 冲天拳、E 砸地），F 退出。",
            "English": "GFMod sample hero: guns by default, E enters Fist Stance (RMB Collapsing Fist, Shift Skyward Fist, E Ground Slam), F leaves."},
      modes=["fist"],
      keys={"E": 9090, "Q": None})                    # 形态外：E 变身；Q 只吃掉（外壳英雄的原版投掷不可用）
class Pugilist:
    pass
