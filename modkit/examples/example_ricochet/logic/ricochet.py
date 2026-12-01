# 示例：从零的武器技能与从零的武器（docs/weapon_fire.md）。
#
# 开火的按键、射速（stats.AttSpeed）、弹匣与换弹（ammo）、开镜、准星都交给原版：@weapon 的 fire 槽写 trigger（原版射击方式类，
# 如 TRIGGER_SINGLE 每按一次开一枪、TRIGGER_AUTO 按住连发），它每开一枪调一次这里的 @skill(kind="shoot")。技能只管"一枪"：
# 节点图（弹体怎么飞、打到什么、爆炸）与表现（枪口火光、拖尾、爆炸特效与声音）。
#
# 回弹炮：一发抛射弹，撞景物反弹两次，第三次碰到景物、碰到敌人或 3 秒寿命到时爆炸（范围伤害 = 武器的 Radius 属性）。
# 三连发射线枪：每开一枪按武器的 Trajectory（300 = 三发）打三条有飞行时间的直线弹（per_trajectory），每条用游戏自己的扩散；
#   槽 0 全自动（原版铁骑的弹道拖尾），槽 1 单发三连点射（平台程序生成的光球弹体）。换射击模式用原版的切换键。
from gfmod import W, fx, node, skill, weapon


@skill(sid=9861, kind="shoot", name={"SimpleCN": "回弹弹", "English": "Ricochet Shell"})
class RicochetShell:
    # 原版武器技能 CAction 里写死的两句（拿枪的动画）+ 枪口火光；kind != active 的技能，effect / sound 缺省队友也看得到 / 听得到
    show = {"start": [{"do": "weapon_anim", "trigger": "Fire", "clip": "attack"},
                      {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9512/9512_MuzzleFlash", "at": "muzzle", "time": 0.35},
                      {"do": "camera_shake", "time": 0.08, "speed": 20.0, "amp": [0, 0, 1.2]}]}

    class Shell(node.Projectile):
        speed = W("BulletSpeed")        # 初速 = 武器的 BulletSpeed（铭刻 / 秘卷改了它，这里跟着变）
        gravity = 14.0                  # 净下落加速度（米/秒²）
        radius = 0.18
        bounces = 2                     # 撞景物反弹两次，第三次碰到景物时引爆
        bounce = 0.7
        fuse = 3.0                      # 寿命：到点引爆
        hit_over = True                 # 碰到敌人就结束（直接命中 + 爆炸）
        visual = "gfmod:orb"            # 平台程序生成的光球（带拖尾）；承载物理的仍是原版"萤火"的弹体预制体（carrier 缺省）
        color = "#ff9a3c"
        size = 0.3
        trail_time = 0.35

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=40)            # 直接砸中：40% 武器伤害（走 WeaponDamage，武器向的铭刻 / 暴击生效）

    class Blast(node.DirectPos):        # 上一个节点（弹体）结束就建：落点 / 命中点爆炸
        center = "prev_end"
        radius = W("Radius", default=3.0)
        explosion = True                # 两层都按"爆炸"处理：爆炸类铭刻生效
        multiple_explode = True
        show = {"start": [{"do": "effect", "path": "Res/Effects/Prefabs/weapon/9512/9512_hit_explode", "at": "end", "time": 2.0},
                          {"do": "sound", "path": "Res/Sound/Weapon/1512/Weapon_1512_Explode", "at": "end"}]}

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=100, explosion=True)


@weapon(sid=1951, template="hand_cannon",       # 外形、动作、准星、开火声沿用原版烈焰弹丸（1205）；数值全部在下面
        name={"SimpleCN": "回弹炮", "English": "Ricochet Cannon"},
        desc={"SimpleCN": "GFMod 示例武器：弹体会在墙面和地面反弹两次，碰到敌人或第三次落地时爆炸。",
              "English": "GFMod sample weapon: the shell bounces twice off walls and floors, then explodes on an enemy or on the third landing."},
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE", "name": "单发"}},
        stats={"Att": 22000, "AttSpeed": 110, "BulletSpeed": 32, "AttDis": 90, "Radius": 3, "CrazyEff": 20000, "Pierce": 1},
        ammo={"type": "special", "clip": 6, "reload_time": 2.2},
        drop=True)                      # template 武器缺省不进掉落池（武器箱 / 商店）；示例要能在武器箱里拿到，声明进
class RicochetCannon:
    pass


@skill(sid=9862, kind="shoot", name={"SimpleCN": "三连射线", "English": "Triple Ray"})
class TripleRay:
    per_trajectory = True               # 每颗弹丸一条节点链（= 原版 for i in range(GetTrajectory)），Trajectory 300 = 三条
    show = {"start": [{"do": "weapon_anim"},
                      {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9002/9002_MuzzleFlash", "at": "muzzle", "time": 0.3}]}

    class Ray(node.RayCast):
        distance = W("AttDis")
        pierce = W("Pierce")
        speed = W("BulletSpeed")        # < 500：有飞行时间的直线弹（两层同一个速度）
        visual = "Res/Effects/Prefabs/weapon/9002/9002_trail"     # 借原版铁骑的弹道拖尾
        show = {"hit": [{"do": "effect", "path": "hit_flesh", "at": "end", "time": 1.0}]}

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=100)


@skill(sid=9863, kind="shoot", name={"SimpleCN": "光球射线", "English": "Orb Ray"})
class OrbRay:
    per_trajectory = True
    # mod 自带的声音：sounds/orb_zap.wav（tools/make_sounds.py 程序合成），在原版开火声上叠一声"嗞"。武器技能缺省 bus="weapon"、
    # for="all"（队友也听得到）-> 在枪口的 3D 声，走游戏的 Wpn_3D 混音分组（跟"音效"音量滑条）；每发音高在 0.95–1.05 之间随机
    show = {"start": [{"do": "weapon_anim"},
                      {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9002/9002_MuzzleFlash", "at": "muzzle", "time": 0.3},
                      {"do": "sound", "path": "mod:sounds/orb_zap.wav", "at": "muzzle", "volume": 0.7, "pitch": [0.95, 1.05]}]}

    class Ray(node.RayCast):
        distance = W("AttDis")
        pierce = W("Pierce", add=1)     # 光球多穿一个
        speed = W("BulletSpeed", scale=0.5)
        visual = "gfmod:orb"
        color = "#7fe8ff"
        size = 0.14
        trail_time = 0.2

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=120)


@weapon(sid=1952, template="rifle",              # 外形、动作、准星沿用原版铁骑（1002）
        name={"SimpleCN": "三连发射线枪", "English": "Triple Ray Gun"},
        desc={"SimpleCN": "GFMod 示例武器：每枪三道射线。全自动 / 单发三连点射（光球）两种模式。",
              "English": "GFMod sample weapon: three rays per shot. Full-auto, or a three-round burst of orbs."},
        fire={0: {"skill": 9862, "trigger": "TRIGGER_AUTO", "name": "全自动"},
              1: {"skill": 9863, "trigger": "TRIGGER_SINGLE", "burst": 3, "burst_interval": 0.08, "name": "点射"}},
        stats={"Att": 6000, "AttSpeed": 420, "Trajectory": 300, "BulletSpeed": 260, "AttDis": 120, "Pierce": 1, "CrazyEff": 20000},
        ammo={"type": "standard", "clip": 45, "reload_time": 1.8},
        drop=True)
class TripleRayGun:
    pass
