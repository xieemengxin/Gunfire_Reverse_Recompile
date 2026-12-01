# 示例怪物"酸蚀重甲"：全新种类的怪物（@monster(skeleton=...)），只借原版"荒漠泰坦"（21821：模型 2182、行为树 MonsterHugeNear.HugeTankNearFsm）
# 的模型与动画；种类号是自己的 40101（= sid），档位、破绽、属性、技能、AI 都是自己的：
#   震地重锤（近身）：HugeFire 动作蓄力 1 秒，身前地面先出红色预警圈 -> 砸地：圈内英雄受伤并被向外击退（施放期间免重击 / 免眩晕）
#   腐蚀弹（中远）：Attack 动作甩出一团酸液，抛物线落在目标脚下（落点有绿色预警圈）-> 落地溅射：小范围伤害 + 原生"腐蚀"异常（20027：减速）；
#                  AI 一次放 1–2 发（repeat_from：从 Aim 节点再走一遍）
#   半血之后（阶段 2）：所有技能冷却 x 0.6，并多一招冲撞：原地蓄力（地面画出冲锋路径）-> 沿路径冲 14 米，撞到英雄即停、击退
# AI 按与目标的水平距离选招（gfmod.ai 生成原版 PFAI：距离轴按招式端点切段）；阶段是原生被动（血量阈值 -> SetPhase）。
# 放进关卡：logic/stage.py（第 1 幕第 1 关序的一个关卡，第 9 号房间的第一波必出一只）。开发时也可以用 modkit/skills/gfmod-monster/scripts/spawn_monster.py 直接刷（gfmod run … -- 40101）。
# 数值单位：attrs 是游戏内部单位（MoveSpeed 与原版同单位；HPMax / ArmorMax / ShieldMax = 面板 x 100，这里不写 = 沿用骨架按等级成长的公式）；
# fx.weapon_damage 的百分比 = 怪物自己 Att 的百分比（原版 435 个怪物技能都这样结算）；时间秒、距离米。
from gfmod import ai, fx, monster, node, skill

# ---- 数值表：集中在这里调 ----
MONSTER = {
    "sid": 40101,
    "skeleton": 21821,            # 荒漠泰坦（原版只在第 2 幕出现；动画触发器 Attack / HugeFire，见 sdk/gfmod_sdk/data/monster_anim_triggers.json）
    "move_speed": 80,             # 原版荒漠泰坦也是 80（很慢）
    "toughness": 30,              # 原版 20
    "scale": 1.15,                # 体型比原版大 15%（一个常驻的生成被动在进场景时设置）
    "tier": "normal",             # 档位：普通（平台按档位把属性分类等种类规则登记到 40101 下；不写也是普通——随骨架荒漠泰坦的档位）
}
# 破绽（处决者 218 的机制）：种类号是自己的，不声明就没有破绽。这里照原版荒漠泰坦（种类 2182）那一行：没写的项取普通档的缺省（与 2182 相同），
# 破绽大小随体型放大（原版 155 x 1.15）；原版的失衡概率是公式（随打中破绽的次数、武器攻击力、处决者人数、轮回变化），平台要求写数字，取原版 18 个普通种类用的 3000（30%）
FLAW = {"size": 178, "unbalance_prob": 3000}
SLAM = {
    "sid": 46101, "cooldown": 6.0, "range": (0, 7.0),
    "windup": 1.0,                # 前摇（秒）= HugeFire 动作落地的时刻（原版 p21821 的 Timer 100）
    "forward": 2.0,               # 砸点在身前多远（米；原版偏移 (0, 0.1, -2)）
    "radius": 6.0,                # 冲击半径（米；原版 6）
    "damage": 180,                # Att 的百分比（原版 200）
    "knock": (6.0, 0.45, 1.2),    # 击退：距离（米）、用时（秒）、低弧线高度（米）
    "backswing": 0.6,             # 后摇（秒）
}
BOLT = {
    "sid": 46102, "cooldown": 4.0, "range": (5.0, 24.0),
    "windup": 0.4,                # 甩手前摇（秒）= Attack 动作出手的时刻（原版 p21822 的 Timer 40）
    "speed": 11.0, "gravity": 16.0,   # 抛物线：水平速度（米/秒）与净下落加速度（米/秒²）
    "muzzle": (0.0, 2.6, 1.6),    # 出手点（右, 上, 前）米
    "splash": 2.5,                # 溅射半径（米）
    "damage": 90,                 # 溅射伤害：Att 的百分比
    "corrode": 4.0,               # 腐蚀异常的时长（秒）
    "warn": 1.4,                  # 落点预警圈显示多久（秒；约等于前摇 + 飞行）
    "repeat": (1, 2),             # AI 一次放几发（BallisticType）
    "backswing": 0.5,
}
CHARGE = {
    "sid": 46103, "cooldown": 8.0, "range": (5.0, 18.0),
    "windup": 0.8,                # 蓄力（秒）：地面画出冲锋路径
    "distance": 14.0, "width": 2.6,   # 冲锋长度 / 路径宽度（米）
    "speed": 18.0,                # 冲锋速度（米/秒）
    "damage": 150,
    "knock": (8.0, 0.5, 1.6),
    "backswing": 0.8,
}
PHASE2 = {"hp_below": 0.5, "cooldown_scale": 0.6, "charge_weight": 8}
# 原版荒漠泰坦自己的特效 / 音效（IDA：CAction21821 / Cartoon2182100 / CAction21822 的资源路径）
FX = {"charge": "Res/Effects/Prefabs/monster_new/2182/21822_xuli", "slam": "Res/Effects/Prefabs/monster_new/2182/21822_zadi"}
SND = {"charge": "Res/SoundMA/AudioPrefab/Monster/2182/Monster_21821_charge", "slam": "Res/SoundMA/AudioPrefab/Monster/2182/Monster_21821_attack",
       "swing": "Res/SoundMA/AudioPrefab/Monster/2182/Monster_21822_closeattack"}
CORRODE_STATE = 20027             # 原生"腐化异常"（自带图标与表现；对英雄是减速）


def corrode(skill):
    """命中的英雄挂上原生腐蚀异常（来源 = 施放的怪物）。"""
    fx.state(fx.victim(skill), CORRODE_STATE, time=BOLT["corrode"], source=skill)


@skill(sid=SLAM["sid"], name={"SimpleCN": "震地重锤", "English": "Ground Slam"}, host="monster", cooldown=SLAM["cooldown"], range=SLAM["range"],
       interruptible=False, backswing=SLAM["backswing"], desc={"SimpleCN": "蓄力砸地，圈内的英雄受伤并被击退"})
class GroundSlam:
    show = {"start": [{"do": "monster_anim", "trigger": "HugeFire"},
                      {"do": "effect", "path": FX["charge"], "at": "self", "time": 1.2},
                      {"do": "sound", "path": SND["charge"], "at": "self"}]}

    class WindUp(node.Timer):                  # 前摇：身前地面的预警圈（服务器把圈心发给客户端），怪物处于施法中
        time = SLAM["windup"]
        at = "front"
        offset = (0.0, 0.0, SLAM["forward"])
        show = {"start": [{"do": "telegraph", "shape": "circle", "radius": SLAM["radius"], "color": "#ff5a1f"}]}

    class Quake(node.DirectPos):               # 砸地：以前摇定下的点为球心
        at = "prev_end"
        radius = SLAM["radius"]
        show = {"start": [{"do": "effect", "path": FX["slam"], "at": "end", "time": 2.0},
                          {"do": "sound", "path": SND["slam"], "at": "end"},
                          {"do": "camera_shake", "time": 0.35, "speed": 12, "amp": (0, 0, 5), "range": 16}]}

        @classmethod
        def Hit(cls, skill):                   # m_Update['CurVID'] = 被砸到的英雄
            fx.weapon_damage(skill, SLAM["damage"])
            dist, time, lift = SLAM["knock"]
            fx.knockback(skill, distance=dist, time=time, lift=lift, away_from=cls.origin(skill))


@skill(sid=BOLT["sid"], name={"SimpleCN": "腐蚀弹", "English": "Corrosive Lob"}, host="monster", cooldown=BOLT["cooldown"], range=BOLT["range"],
       backswing=BOLT["backswing"], repeat_from="Aim", desc={"SimpleCN": "抛出酸液弹，落地溅射并使英雄腐蚀减速"})
class CorrosiveLob:
    class Aim(node.Timer):                     # 甩手前摇；目标脚下出落点预警圈
        time = BOLT["windup"]
        at = "target_ground"
        show = {"start": [{"do": "monster_anim", "trigger": "Attack"},
                          {"do": "sound", "path": SND["swing"], "at": "self"},
                          {"do": "telegraph", "shape": "circle", "radius": BOLT["splash"], "time": BOLT["warn"], "color": "#7dff3a"}]}

    class Toss(node.Projectile):               # 抛物线：按水平速度与重力算出落在目标脚下的初速度
        at = "muzzle"
        offset = BOLT["muzzle"]
        toward = "target_ground"
        lob = True
        speed = BOLT["speed"]
        gravity = BOLT["gravity"]
        radius = 0.4
        bounces = 0                            # 第一次碰到地面 / 景物就结束（直接命中英雄也结束），下一个节点在落点爆开
        fuse = 3.0
        visual = "gfmod:orb"
        color = "#7dff3a"
        size = 0.6

    class Splash(node.DirectPos):              # 落点溅射
        at = "prev_end"
        radius = BOLT["splash"]
        explosion = True
        show = {"start": [{"do": "effect", "path": "explosion_small", "at": "end", "scale": 2.5},
                          {"do": "sound", "path": "sound_explosion", "at": "end"}]}

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, BOLT["damage"])
            corrode(skill)


@skill(sid=CHARGE["sid"], name={"SimpleCN": "冲撞", "English": "Ram"}, host="monster", cooldown=CHARGE["cooldown"], range=CHARGE["range"],
       interruptible=False, backswing=CHARGE["backswing"], desc={"SimpleCN": "蓄力后沿直线冲锋，撞到英雄即停并将其撞飞"})
class Ram:
    class Brace(node.Timer):                   # 蓄力：从脚下朝施放时的目标点画出冲锋路径
        time = CHARGE["windup"]
        at = "self"
        toward = "cast_target"
        show = {"start": [{"do": "telegraph", "shape": "rect", "length": CHARGE["distance"], "width": CHARGE["width"], "color": "#ffb000"},
                          {"do": "sound", "path": SND["charge"], "at": "self"}]}

    class Rush(node.MonsterDash):              # 沿同一方向冲固定长度；撞到英雄或墙就停
        toward = "cast_target"
        distance = CHARGE["distance"]
        speed = CHARGE["speed"]
        stop_on_hit = True
        stop_on_wall = True
        slide = 0.3
        show = {"end": [{"do": "monster_anim", "trigger": "Attack"},
                        {"do": "camera_shake", "time": 0.25, "range": 10}]}

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, CHARGE["damage"])
            dist, time, lift = CHARGE["knock"]
            fx.knockback(skill, distance=dist, time=time, lift=lift)


@monster(sid=MONSTER["sid"], skeleton=MONSTER["skeleton"], name={"SimpleCN": "酸蚀重甲", "English": "Acid Juggernaut"},
         attrs={"MoveSpeed": MONSTER["move_speed"], "Toughness": MONSTER["toughness"]}, scale=MONSTER["scale"], tier=MONSTER["tier"], flaw=FLAW)
class AcidJuggernaut:
    class AI(ai.Brain):
        sense = {"view": 30, "angle": 120, "guard": 25, "search": 35}     # 视野 / 视角 / 警戒 / 搜索距离（写进 m_ExtraAIArgs，线路的同名键盖不掉）
        keep_distance = (0, 6)                                            # FightMinDis / FightMaxDis：贴近到 6 米内
        moves = [ai.use(SLAM["sid"], weight=10, dist=(0, 6.5)),          # 近身：砸地
                 ai.use(BOLT["sid"], weight=10, dist=(6.5, 24), repeat=BOLT["repeat"])]   # 中远：腐蚀弹 1–2 发
        phases = [ai.phase(hp_below=PHASE2["hp_below"], cooldown_scale=PHASE2["cooldown_scale"],
                           add=[ai.use(CHARGE["sid"], weight=PHASE2["charge_weight"], dist=(6.5, 18))])]
