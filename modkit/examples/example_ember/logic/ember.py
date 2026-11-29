# 示例：被动（@passive）与状态（@state）。三个被动用代码授予所有英雄（原版英雄与 mod 英雄都有）：
#   嗜血（18601）：生命上限 +800（面板 +8）、移速 +5%；击杀回 5% 生命，击杀精英 / 首领再回 10%（内置冷却 0.5 秒）。
#   引燃（18602）：武器命中 30% 概率给目标加 1 层「灼烧」；打中弱点必加 1 层（每 0.3 秒最多一次）。
#   余烬护体（18603）：受到伤害后获得 3 秒「余烬护体」（受到的伤害 -25%、护盾回复 +5），每 8 秒最多一次。
# 状态：
#   灼烧（51001）：减益，4 秒，可叠 5 层（再加刷新时长并 +1 层），每秒造成 20 × 层数 点火焰伤害（伤害 / 击杀归施加者），每层移速 -5%；带图标。
#   余烬护体（51002）：增益，3 秒；带图标。
# 挂法：文件末尾包一层游戏建英雄的函数，英雄建好后 gfmod.grant 三个被动（只给自己的英雄用从零的 @hero(passives=[...])，见 example_brawler）。
# 数值单位：ctx.damage / heal 的数是面板上的数（游戏内部 ×100）；attrs 的 add 是游戏属性自己的单位（与 m_BaseAttr 相同，HPMax 800 = 面板 8）。
# 见 modkit/docs/passive_and_state.md。
from gfmod import A, every, grant, on, passive, state, wrap

BURN = 51001
GUARD = 51002


@state(sid=BURN, name={"SimpleCN": "灼烧", "English": "Burning"},
       desc={"SimpleCN": "每秒受到火焰伤害，层数越多越痛；移动变慢。", "English": "Takes fire damage every second; slowed."},
       icon="assets/icons/burn.png", kind="debuff", duration=4.0, stack="refresh", max_stacks=5, tags=["fire", "dot"])
class Burning:
    attrs = [A.pct("MoveSpeed", -5)]                 # 每层 -5%（attrs_per_stack 缺省为 True：按层数倍乘）

    @every(1.0)
    def tick(cls, ctx):
        ctx.damage(ctx.owner, 20 * ctx.stacks, element="fire")      # 状态里：持续伤害、来源 = 加状态的人

    @classmethod
    def on_leave(cls, ctx):
        pass                                          # ctx.why：expire / removed / died / disabled


@state(sid=GUARD, name={"SimpleCN": "余烬护体", "English": "Ember Guard"},
       desc={"SimpleCN": "受到的伤害降低 25%，护盾回复加快。", "English": "Takes 25% less damage; faster shield regeneration."},
       icon="assets/icons/ember_guard.png", kind="buff", duration=3.0, stack="refresh")
class EmberGuard:
    attrs = [A.taken(-25), A.add("RShield", 5)]


@passive(sid=18601, name={"SimpleCN": "嗜血", "English": "Bloodlust"})
class Bloodlust:
    attrs = [A.add("HPMax", 800), A.pct("MoveSpeed", 5)]

    @on("kill")
    def heal(cls, ctx):
        ctx.owner.heal(ratio=0.05)

    @on("kill", when=lambda ctx: ctx.victim is not None and ctx.victim.is_elite, cooldown=0.5)
    def feast(cls, ctx):
        ctx.owner.heal(ratio=0.10)


@passive(sid=18602, name={"SimpleCN": "引燃", "English": "Ignite"})
class Ignite:
    @on("weapon_hit", chance=0.3)
    def spark(cls, ctx):
        ctx.add_state(ctx.victim, BURN, stacks=1)

    @on("crit", cooldown=0.3)
    def flare(cls, ctx):
        ctx.add_state(ctx.victim, BURN, stacks=1)


@passive(sid=18603, name={"SimpleCN": "余烬护体", "English": "Ember Guard"})
class EmberGuardTrigger:
    @on("took_damage", cooldown=8.0, when=lambda ctx: ctx.amount > 0)
    def guard(cls, ctx):
        ctx.add_state(ctx.owner, GUARD)


PASSIVES = (18601, 18602, 18603)


# 游戏建局内英雄时走 CBaseHero.InitHero（InitPerform 在里面逐个 AddPerform 英雄自带的被动）。原函数返回后 grant 走同一条 AddPerform 路径：
# 建实例、下发客户端、启用；读档 / 换关重建英雄时同样会再加。
@wrap("cl_hero", "CBaseHero.InitHero")
def grant_to_every_hero(orig, hero, *args, **kwargs):
    ret = orig(hero, *args, **kwargs)
    try:
        for sid in PASSIVES:
            grant(hero, sid)
    except ValueError:          # 这一轮 mod 没有生效（被动没登记）：不加，英雄照常建好
        pass
    return ret
