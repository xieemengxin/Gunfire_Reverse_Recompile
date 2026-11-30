---
name: gfmod-effects
description: 给 GFMod 写被动与状态、以及在技能 / 被动回调里写效果时使用——@passive（事件词表 @on、ctx 字段与效果、@every 周期、cooldown / cooldown_group / chance、on_gain / on_lose、grant / revoke）、@state（叠加规则、层数、图标与 HUD、DOT）、gfmod.fx 全部效果函数（launch / knockback / stun / untargetable / invulnerable / shield / overshield / refund_* / is_controlled / area / hit / state …）与数值单位（面板数 vs 内部 ×100）。
---

# 被动、状态与效果函数

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-effects/`。**规范正文在 [passive_and_state.md](../../docs/passive_and_state.md)**（写法、事件词表、两层登记点、生命周期、诊断）；
技能里的位移 / 控制类效果（击飞、击退、击晕、冷却与充能）正文在 [skill_from_scratch.md](../../docs/skill_from_scratch.md) 的「平台效果」各节。函数一览：[reference/fx_index.md](reference/fx_index.md)。

## 最小示例

```python
from gfmod import A, every, fx, on, passive, state

@state(sid=51001, name={"SimpleCN": "灼烧"}, icon="assets/icons/burn.png", kind="debuff", duration=4.0, stack="refresh", max_stacks=5)
class Burning:
    attrs = [A.pct("MoveSpeed", -5)]                              # 每层 -5%
    @every(1.0)
    def tick(cls, ctx):
        ctx.damage(ctx.owner, 20 * ctx.stacks, element="fire")    # 面板数；伤害 / 击杀归加状态的人

@passive(sid=18601, name={"SimpleCN": "嗜血"})
class Bloodlust:
    attrs = [A.add("HPMax", 800), A.pct("MoveSpeed", 5)]         # add 是内部单位：HPMax 800 = 面板 8
    @on("kill", when=lambda ctx: ctx.victim.is_elite, cooldown=0.5)
    def feast(cls, ctx):
        ctx.owner.heal(ratio=0.10)
    @on("weapon_hit", chance=0.3, cooldown=4, cooldown_group="spark")
    def spark(cls, ctx):
        ctx.add_state(ctx.victim, 51001)
```

挂法：`@hero(passives=[18601])`（从零英雄），或代码里 `gfmod.grant(英雄, 18601, level=1)` / `gfmod.revoke(英雄, 18601)`。

## 规则

- 号段：被动 18500–19999（与 `@awaken` / `@grade` 共用），状态 50000–65535（构建期查 `game_state_sids.json`）。被动是游戏自己的被动 perform，状态是游戏自己的 CState：
  属性修正、事件监听、周期都挂在游戏的生命周期上，停用 / 移除时游戏自己撤销。
- `@passive(sid, name, desc, icon, max_level=1, active_while_dead=False)`；`@state(sid, name, desc, icon, kind="buff"|"debuff"|"special", duration, stack, max_stacks, show, die_remove, tags …)`。
  `stack = refresh / extend / replace / keep / independent`。
- 类体（两种宿主共用）：`attrs`（`A.add / A.pct / A.mul / A.dealt / A.taken`，或 `{"attr", "add" | "pct"}`，同 `@awaken`）、`@on(事件, when, cooldown, chance, priority, cooldown_group)`、
  `@on(msg="MSG_WAR_XXX", sub=…)`（词表外的消息）、`@every(秒, first=None)`、钩子 `on_gain / on_lose`（被动）、`on_enter / on_leave（ctx.why）/ on_stack`（状态）。不能写 `m_*`。
- **事件词表**（29 个；字段与依据在 P&S §2）：`deal_damage`、`crit`、`dealt_damage`、`take_damage`、`took_damage`、`weapon_hit`、`skill_hit`、`kill`、`assist_kill`、`before_die`、`die`、`dying`、
  `relife`、`heal_received`、`shield_broken`、`hp_change`、`fire`、`cost_bullet`、`reload`、`reload_end`、`switch_weapon`、`cast`、`cast_end`、`state_added`、`enter_level`、`enter_scene`、
  `room_cleared`、`level_cleared`、`pickup`。游戏没有通用的"状态结束"消息：失去状态写在那个状态的 `on_leave` 里。同一宿主同一 (消息, 子消息) 的 `@on` 合成一组，回调里不重入。
- `ctx`：`owner / level / sid / event / msg`；事件字段 `attacker / victim / amount / crit / lucky / element / damage_source / explosion / killed / skill / skill_sid / weapon / weapon_sid / state_sid …`；
  状态另有 `state / stacks / source / remaining`。效果 `heal / shield / overshield / damage / add_state / remove_state / refund_cooldown / resource_add / damage_factor(pct=, side=) / cancel() / raw(名, …)`。
  对象门面 `Unit`：`is_hero / is_elite / is_boss / hp / hp_ratio / controlled / attr(名) / has_state / state_stacks / grant / revoke …`，`unit.raw` 是游戏对象。
- **单位**：`amount / damage / heal / shield / hp` 与所有 `fx` 函数都是**面板数**；`attrs` 的 `add`、`@hero(attrs=)`、`m_BaseAttr` 是**内部单位**（生命 / 护盾 / 护甲 = 面板 ×100，MoveSpeed 500 = 5.0 米/秒）。
- 作者代码里的异常一律记 `GFDIAG passive|state logic-error …` 后吞掉。
- 在技能节点里：`fx.launch / knockback / stun` 在 `Hit` 回调里调（victim 缺省为当前命中的目标），`fx.is_controlled` / `once_per_control` 判"打受控的敌人"，
  `fx.internal_cooldown / chance / refund_charge / advance_recharge` 是觉醒常用的触发控制。
- 技能期间持续生效（持续回盾 / 持续伤害）：在技能的 `Start` 里 `fx.every_during(skill, 秒, fn)`，技能结束 / 打断 / 死亡自动停，`fn` 返回 False 提前停（docs/passive_and_state.md）。

## 自检与诊断

```bash
gfmod run modkit/skills/gfmod-effects/scripts/check_effects.py                    # 每个 @passive / @state 的登记；对局里英雄的被动、身上与附近怪物的状态
gfmod run modkit/skills/gfmod-effects/scripts/grant_passive.py -- 18602 level=1   # 授予（action=revoke 移除）
gfmod run modkit/skills/gfmod-effects/scripts/add_state.py -- 51001 stacks=3      # 给准星目标加状态（target=self 给自己，time=秒）
```

日志（`runtime.log`）：`GFDIAG passive register / enable / fire / grant / revoke / logic-error / attr-missing / area`、`GFDIAG state register / add / enter / stacks / leave why= / remove`；
客户端 `GFDIAG state client table statedata …`、`client lookup sid=… row=table|fallback`；`GFDIAG launch / knock / stun …`；`GFDIAG fx overshield …`。
"实机最可能出问题的点与判据"在 P&S §9。示例：`modkit/examples/example_ember`（三个被动 + 两个状态；被动包一层 `CBaseHero.InitHero` 用 `gfmod.grant` 授予所有英雄）；拳师（`example_brawler`）的觉醒与自带被动大量用到这些函数。
