# 示例：C# 插件实现的自定义节点（docs/csharp_plugins.md）。
#
# 环绕弹（原创）：开一枪放出三颗光球，先绕自己转两圈（途中碰到的敌人各吃一次 30% 武器伤害），再朝准星飞出（命中 100% 武器伤害）。
# 客户端的表现、轨迹与碰撞全部由本 mod 的 C# 插件（plugin/OrbitNode.cs，节点名 orbit_shot）完成，命中由施放者的客户端上报；
# 这里（逻辑层，权威）只按节点参数核对（max_hits / max_range / hit_radius / per_victim，平台做）并结算伤害。
# 两层的约定：节点类继承 node.Custom("orbit_shot", 参数…)——参数两层同一份（插件 node.Arg、这里 cls.args(skill)）；节点号按声明顺序对齐（同其它原语）；
# 载体是 Timer：time 秒到了一定结束，插件也可以提前 Finish。
from gfmod import csharp, fx, node, skill, weapon

SHOT_PCT = {"orbit": 30, "shot": 100}      # 环绕阶段 / 飞出阶段命中的武器伤害百分比


@skill(sid=9871, kind="shoot", name={"SimpleCN": "环绕弹", "English": "Orbit Shot"})
class OrbitShot:
    show = {"start": [{"do": "weapon_anim", "trigger": "Fire", "clip": "attack"}]}

    class Orbit(node.Custom("orbit_shot", count=3, turns=2, radius=1.6, period=0.45, speed=26.0, range=35.0, hit_radius=0.7)):
        time = 3.5              # 载体 Timer 的时长：两圈 0.9 秒 + 飞行；光球全没了插件会提前结束
        max_hits = 6            # 一次施放最多结算 6 次（3 颗 × 环绕 + 飞出）
        max_range = 40.0        # 上报的命中点离施放者最远 40 米
        hit_radius = 1.0        # 上报的"命中半径"最多 1 米
        per_victim = 2          # 同一个敌人最多吃两次（环绕一次 + 飞出一次）
        damage = "weapon"

        @classmethod
        def Hit(cls, skill):
            tag = (skill.m_Cache.get('_gfmod') or {}).get('custom_hit', {}).get('tag')   # 插件 ReportHit 带的 tag："orbit" / "shot"
            fx.weapon_damage(skill, pct=SHOT_PCT.get(tag, 30))

        @classmethod
        def CustomEvent(cls, skill, data):
            # 插件 node.SendToLogic 发来的：飞出的那一刻（这里只记日志；也可以在这里加状态、改冷却……）
            from gfmod import _log
            _log.write('example_csharp orbit event %r' % (data,))


@csharp.on("stats")
def on_stats(ev):
    # 插件每次施放结束 ctx.Logic.Send("stats", {...})；回一条给发包的那名玩家的插件（ctx.Logic.On("stats_ack")）
    ev.reply({"seen": ev.data, "player": getattr(ev.player, "m_ID", None)}, channel="stats_ack")


@weapon(sid=1961, template="rifle",
        name={"SimpleCN": "环轨发射器", "English": "Orbit Launcher"},
        desc={"SimpleCN": "GFMod 示例武器：每发放出三颗环绕弹，绕身两圈后朝准星飞出（客户端由 C# 插件驱动）。",
              "English": "GFMod sample weapon: each shot releases three orbs that circle you twice, then fly at the crosshair (client side driven by a C# plugin)."},
        fire={0: {"skill": 9871, "trigger": "TRIGGER_SINGLE", "name": "单发"}},
        stats={"Att": 12000, "AttSpeed": 80, "BulletSpeed": 26, "AttDis": 35, "CrazyEff": 20000},
        ammo={"type": "special", "clip": 8, "reload_time": 1.8},
        drop=True)
class OrbitLauncher:
    pass
