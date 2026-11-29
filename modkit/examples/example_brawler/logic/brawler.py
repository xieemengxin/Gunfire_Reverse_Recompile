# 示例：从零实现的主动技能（@skill）。三个技能都不以任何原版技能为底：
#   崩拳（Z，按住蓄力、松开冲拳）——冲刺节点 WinkPos，路径上命中；
#   震击（G）——以自身为球心的范围检测 DirectPos，推开并硬直；
#   冲天拳（V）——前方近距离范围检测，命中的敌人被击飞（平台效果 gfmod.fx.launch），自己同时向上跃起。
# 英雄"拳师"目前借太子（205）的壳：模型、职业、原版技能位都沿用 205，只多三个额外技能（自有英雄壳与职业是后续步骤）。
#
# 写法：节点（内部类）按声明顺序编号（第 0 个、第 1 个……），依次运行：上一个结束时建下一个。
# 类属性是两层共用的参数；charge 给出"蓄力为 0 / 蓄满"时的取值，按蓄力比例插值；Hit 等回调在逻辑层执行，用 cl_action 自由写。
# show 是客户端表现时间线（只在施放者自己的屏幕上执行）。
import cl_action
from gfmod import fx, hero, node, skill


@skill(sid=9081, key="Z", cooldown=6.0, hold=True, charge_time=1.0,
       name={"SimpleCN": "崩拳", "TraditionCN": "崩拳", "English": "Collapsing Fist"},
       desc={"SimpleCN": "按住蓄力（最多 1 秒），松开向准星方向冲出：沿途敌人受到伤害、被推开并硬直。蓄力越久冲得越远、打得越重。",
             "English": "Hold to charge (up to 1 s), release to dash toward the crosshair: enemies on the way are hit, pushed and staggered. "
                        "Longer charge, longer dash, harder hit."})
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}
    show = {"start": [{"do": "weapon_down", "time": 0.1}, {"do": "fov", "delta": 10.0, "time": 0.12}],
            "end": [{"do": "weapon_up", "time": 0.2}]}

    class Dash(node.WinkPos):
        radius = 1.4
        target = "enemy"
        charge = {"distance": [4.0, 12.0], "speed": [22.0, 32.0]}
        show = {"hit": [{"do": "camera_shake", "time": 0.15, "speed": 12.0, "amp": [0.0, 0.0, 3.0]}]}

        @classmethod
        def Hit(cls, skill):
            k = cls.charge(skill)                     # 0..1：这次蓄了多少
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * (0.6 + 0.8 * k))})
            cl_action.PushMoveVictim(skill, (0, 0, 0), 18.0, 2.0 + 2.0 * k)
            cl_action.PerformThumpMonster(skill, 10000, int(40 + 40 * k), 1)


@skill(sid=9082, key="G", cooldown=10.0,
       name={"SimpleCN": "震击", "TraditionCN": "震擊", "English": "Quake"},
       desc={"SimpleCN": "以拳击地：周围 6 米内的敌人受到伤害、被推开并硬直。",
             "English": "Punch the ground: enemies within 6 m are hit, pushed away and staggered."})
class Quake:
    m_BaseAttrData = {"Att": 50000}
    show = {"start": [{"do": "weapon_down", "time": 0.1}, {"do": "camera_shake", "time": 0.3, "speed": 9.0, "amp": [0.0, 0.0, 4.0]}],
            "end": [{"do": "weapon_up", "time": 0.25}]}

    class Wave(node.DirectPos):
        radius = 6.0
        center = "self"
        target = "enemy"

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": skill.m_Cache["Att"]})
            cl_action.PushMoveVictim(skill, (0, 0, 0), 16.0, 4.0)
            cl_action.PerformThumpMonster(skill, 10000, 50, 1)

    class Recover(node.Timer):                        # 收招：让技能多持续 0.4 秒，武器在结束时才抬起
        time = 0.4


@skill(sid=9083, key="V", cooldown=8.0,
       name={"SimpleCN": "冲天拳", "TraditionCN": "沖天拳", "English": "Skyward Fist"},
       desc={"SimpleCN": "向前上方挥出一拳并跃起：面前的敌人受到伤害并被击飞。",
             "English": "Leap with a rising punch: enemies in front of you are hit and launched into the air."})
class SkywardFist:
    m_BaseAttrData = {"Att": 45000}
    m_ForbidRule = 0                                  # 技能期间不加禁止规则（要能起跳）
    show = {"start": [{"do": "weapon_down", "time": 0.08}, {"do": "jump", "height": 2.5}],
            "end": [{"do": "weapon_up", "time": 0.2}]}

    class Uppercut(node.DirectPos):
        radius = 2.2
        center = "front"
        offset = 1.8
        target = "enemy"
        show = {"hit": [{"do": "camera_shake", "time": 0.12, "speed": 14.0, "amp": [0.0, 0.0, 2.5]}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": skill.m_Cache["Att"]})
            fx.launch(skill, height=3.5, time=1.0)    # Boss / 霸体 / 免控的怪不吃，返回 False

    class Rise(node.Timer):                           # 维持技能到落地前后
        time = 0.6


@hero(sid=540, base=205,
      name={"SimpleCN": "拳师", "TraditionCN": "拳師", "English": "Pugilist"},
      desc={"SimpleCN": "GFMod 示例英雄：三个从零写的主动技能——崩拳（Z，按住蓄力）、震击（G）、冲天拳（V）。",
            "English": "GFMod sample hero with three active skills written from scratch: Collapsing Fist (Z, hold), Quake (G), Skyward Fist (V)."},
      extra_skills=[9081, 9082, 9083])                # 键取各 @skill 的 key；也可以写 {"skill": 9081, "key": "X"} 给这个英雄改键
class Pugilist:
    pass
