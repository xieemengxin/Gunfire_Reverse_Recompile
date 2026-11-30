# 被动（`@passive`）与状态（`@state`）——效果层底座

效果层的三样通用积木：**被动触发器**、**从零定义的状态**、**即时效果 / 服务器发起的技能**（`fx.*`）。它们只用游戏自己的机制
（被动 perform、状态 CState、生命周期 CLifeCycle、消息中心），后续的铭刻 / 秘卷 / 祝福 / 觉醒 / 武器 / 怪物都建立在同一个"类体 → 生命周期函数"编译器上。

约定：`CL/` = `decompiled_data1_full/clientlogic/`；`dump` = `modkit/dev/build/stubs/work/dump/dump.cs`；IDA 地址是旧版二进制（名字一致，地址不同）。
示例：`modkit/examples/example_ember`（三个被动 + 两个状态；被动包一层 `CBaseHero.InitHero` 用 `gfmod.grant` 授予所有英雄）；自检脚本：`modkit/skills/gfmod-effects/scripts/` 的 `check_effects.py`、`grant_passive.py`、`add_state.py`（用法见 `gfmod-effects` skill）。

## 1. 写法

```python
from gfmod import A, every, hero, on, passive, state

@state(sid=51001, name={"SimpleCN": "灼烧"}, desc={"SimpleCN": "每秒受到火焰伤害"}, icon="assets/icons/burn.png",
       kind="debuff", duration=4.0, stack="refresh", max_stacks=5, tags=["fire", "dot"])
class Burning:
    attrs = [A.pct("MoveSpeed", -5)]                    # 每层 -5%（attrs_per_stack=True：按层数倍乘）
    @every(1.0)
    def tick(cls, ctx):
        ctx.damage(ctx.owner, 20 * ctx.stacks, element="fire")   # 状态里：持续伤害，伤害 / 击杀归加状态的人

@passive(sid=18601, name={"SimpleCN": "嗜血"})
class Bloodlust:
    attrs = [A.add("HPMax", 800), A.pct("MoveSpeed", 5)]          # 持有期间的属性修正（停用时游戏自己撤销）
    @on("kill", when=lambda ctx: ctx.victim.is_elite, cooldown=0.5)
    def feast(cls, ctx):
        ctx.owner.heal(ratio=0.10)
    @on("weapon_hit", chance=0.3)
    def spark(cls, ctx):
        ctx.add_state(ctx.victim, 51001, stacks=1)
    @every(2.0)
    def tick(cls, ctx): ...
    @classmethod
    def on_gain(cls, hero, level): ...                          # 与 @awaken 同名同签名；另有 on_lose

@hero(sid=540, name="拳师", ..., passives=[18601])                 # 挂法 1：英雄常驻（进英雄的技能列表）
# 挂法 2：代码授予 / 移除：gfmod.grant(英雄, 18601, level=1) / gfmod.revoke(英雄, 18601)
```

### `@passive(sid, name=None, desc=None, icon=None, max_level=1, active_while_dead=False)`
- `sid`：18500–19999（被动号段；与 `@awaken` / `@grade` 共用 perform 号命名空间，SDK 与运行时都查重号；perform 号在网络里 2 字节）。
- `max_level`：1–5，`attrs` 的值可写成每级一个的列表；`grant(..., level=)` / 再次 grant 改等级（游戏的 SetLevel：先停后开）。
- `active_while_dead=False`（缺省）→ `m_DieDisable = 1`：死亡 / 倒地时游戏停用它（`cl_warrior.DieDisablePassive`），复活时重开（`RelifeEnablePassive`）。
  为 True 时死亡期间照样监听 / 计时。
- `name / desc / icon`：被动本身不进客户端（客户端 `OCPlayerBase.AddPerform` 对被动类型只记 `Sid2Id`，不查表：IDA `0x1818ffdb0`）；
  留给以后在界面里显示被动的宿主（秘卷 / 祝福 / 铭刻各自的表）。

### `@state(sid, name, desc=None, icon=None, kind="buff", duration=None, stack="refresh", max_stacks=1, show=True, die_remove=True, dying_remove=False, save=False, tags=None, effect=None, weight=0, broadcast=True, attrs_per_stack=True)`
- `sid`：50000–65535（状态号在网络里 2 字节 `CL/cl_duonet/dn_cl_state_net.py:21`；游戏用到 45225，`g_State` 最大 45222，mod 段全空）。
- `kind`：`buff`（`STATE_CLS_HELP`，HUD 增益行）/ `debuff`（`ABNORMAL`，HUD 减益行；**会被"免疫负面"挡住**——`FIGHT_KEY_IGNOREDEBUFF`，无敌 `FIGHT_KEY_WUDI` 也带它）/ `special`（HUD 不显示）。
- `duration`：秒；`None` / 0 = 永久（`STATE_TIME_FOREVER`；游戏里 LIMIT 配 0 帧会在 Enable 里立刻到期）。`fx.state(..., time=)` 可覆盖。
- `stack`（叠加规则 → 游戏的 `m_AddType`，`CL/cl_commondefines/cd_state.py:91-103`）：

| stack | m_AddType | 再加同一状态 | 层数 |
|---|---|---|---|
| `refresh`（缺省） | REFRESH(8) | 同一实例：时长重置成新给的（上限 180 秒）、调 Refresh → `AddCount(本次层数)` | 计数（`m_MaxCount = max_stacks`，客户端显示数字） |
| `extend` | OVERTIME(7) | 同一实例：累加时长（上限 180 秒），层数不变 | 计数 |
| `replace` | REPLACE(1) | 旧实例移除（离开回调 why=removed），新实例 | 计数 |
| `keep` | EXCLUDE(5) | 已有就不加 | 计数 |
| `independent` | SYNC(3) + `m_SyncMax = max_stacks` | 每次一个新实例，各自计时；满了不加 | 实例数 |

- `show`：`m_IsShow`，只有它为 1 的状态才下发客户端（`CL/cl_container/statecon.py:527` GS2CItemAdd）。`broadcast`：`m_GameBroadcast`，英雄身上的状态队友也看得到（基类缺省 0 = 只发给持有者自己，`statecon.py:22-26`）。
- `die_remove`（缺省 True；**游戏基类缺省是 0 = 死后残留**，`DieClearEffect` 只移除带它的）、`dying_remove`（倒地时也移除）。
- `save`：永久状态进局内存档（游戏只存 `m_SaveToRecord` 且 FOREVER 的状态、只存层数；读档恢复时 **没有来源 / 原因 / 参数**——回调里 `ctx.source` 为 None，状态内伤害自动退回普通伤害）。
- `tags`：平台标签（`fx.dispel(目标, "fire")` 按标签移除；游戏没有按标签驱散的机制，`m_CanDispel` 是死字段）。
- `icon`：PNG（statedata.IconPath 指向带 ModIcons 标记的路径）；`effect`：状态期间挂在角色身上的**游戏现成特效**预制体路径（statedata.EffectPath，`OCState.AddStateEff` 按它挂，IDA `0x180987540`）；`weight`：HUD 排序（statedata.Weights）。

### 类体（两种宿主共用，`gfmod._effect`）
- `attrs = [...]`：与 `@awaken` 的 `attrs` **同一种写法**——`{"attr": 名, "add": 数 | [每级], "pct": 百分比 | [每级]}`；`A.add(名, 值)`、`A.pct(名, 百分比)`、`A.mul(名, 倍数)`（= pct (倍数-1)×100）、
  `A.dealt(百分比)`（造成伤害，游戏的 `CommonChangeBaseDamRatio`）、`A.taken(百分比)`（受到伤害，`CommonChangeBaseReceiveDamageRatio`）。
  `add` 是**游戏属性自己的单位**（与 `m_BaseAttr` / `@hero(attrs=)` 相同：HPMax 6500 = 面板 65；MoveSpeed 500 = 5.0 米/秒，加值同样 ×0.01）；`pct` 换成万分比交给 `CommonChangeAttr`。
- `@on(event, when=None, cooldown=0, chance=1, priority=0, cooldown_group=None)` / `@on(msg="MSG_WAR_XXX", sub=-1)`：处理器 `def f(cls, ctx)`。`when(ctx)` 条件、`cooldown` 秒（每个宿主实例一份）、`chance` 0..1、`priority`（只对游戏里按优先级派发的消息键有效）、
  `cooldown_group`：同一宿主里写同一个组名的处理器共用一份内置冷却（"受伤或命中时，每 4 秒最多一次"）。
- `@every(秒, first=None)`：周期回调 `def f(cls, ctx)`，一个宿主可以有多个。
- 钩子（`@classmethod`）：被动 `on_gain(cls, hero, level)` / `on_lose(cls, hero, level)`；状态 `on_enter(cls, ctx)` / `on_leave(cls, ctx)`（`ctx.why`：expire 到期 / removed 被移除或顶替 / died 承受者死亡或倒地 / disabled 暂时停用（离场、队友 AI 接管））/ `on_stack(cls, ctx)`（`ctx.old_stacks` → `ctx.stacks`）。
- 不能写 `m_*`（模块由平台生成）。作者代码里的异常一律记 `GFDIAG passive|state logic-error …` 后吞掉，不抛给游戏。

### `ctx` 与对象门面
- 宿主：`ctx.owner`（被动的拥有者 / 状态的承受者，`Unit`）、`ctx.level`、`ctx.sid`、`ctx.event`、`ctx.msg`（原始消息字典）；状态里另有 `ctx.state`（实例）、`ctx.stacks`、`ctx.source`（加状态的人）、`ctx.remaining`（秒）。
- 事件字段（见 §2）：`attacker`、`victim`、`amount`、`crit`、`lucky`、`element`、`damage_source`、`explosion`、`killed`、`skill`、`skill_sid`、`weapon`、`weapon_sid`、`state_sid`、`state_id`、`is_damage`、`level_id`、`pick_type`、`hold`。
- 效果：`ctx.heal(target=None, amount=, ratio=)`、`ctx.shield(...)`、`ctx.damage(target, amount, element=)`、`ctx.add_state(target, sid, time=, stacks=, args=)`、`ctx.remove_state(target, sid)`、
  `ctx.refund_cooldown(秒, 技能号)`、`ctx.resource_add(id, n)`、`ctx.damage_factor(pct=, add=, side="attack"|"victim")`（只对结算前的伤害消息有意义）、`ctx.cancel()`（截断消息，如 before_die 免死）、
  `ctx.raw("PassiveFillBullet", 1, 0)`（逃生口：按名字调任意 `cl_evact` / `cl_evcon` 函数，自动补前两个参数 `(owner, 回调对象)`；原版约定见 §5）。
- `Unit`：`id / sid / is_hero / is_monster / is_elite（精英或首领）/ is_boss / dead / hp / hp_max / hp_ratio / shield_value / pos / attr(名)`、
  `controlled`（本平台的控制此刻在它身上：`'launch'` / `'knockback'` / `'stun'` / None，同 `fx.is_controlled`），
  `heal / shield / overshield / damage / add_state / remove_state / has_state / state_stacks / grant / revoke / passives / refund_cooldown / resource_add`；`unit.raw` 是游戏对象。
  `ctx.overshield(amount, time, target=None)` 同 `fx.overshield`（缺省给 owner）。
- 数值单位：`amount`、`damage`、`heal`、`shield`、`hp` 都是**面板上的数**（游戏内部 ×100：`CalDealTotalDam` 取整到 100；HP / Shield 的属性同步类型 `TYPE_LONGD100` 发 `(v+99)//100`，`CL/cl_duonet/netfunc.py:301`、`CL/cl_netattr.py:125`）。

### `fx`（技能回调、被动、状态里都能用）
- `fx.state(target, sid, time=None, stacks=1, source=None, args=None)`：sid 是 `@state` 的号（或类）或**原生状态号**（燃烧 20026、腐蚀 20027、雷 20028、中毒 20030、爆炸 20031、致幻 1070、减速 1003 等，自带图标与表现）；
  `fx.remove_state(target, sid)`、`fx.state_stacks(target, sid)`、`fx.dispel(target, tag)`。
- `fx.hit(source, target, amount, element=None)`：技能伤害（`CWarrior.ReceiveDamage`，走伤害系数 / 抗性 / 飘字，击杀归 source）。
- `fx.area(source, radius, amount, center=None, element=None, state=None, state_time=None, stacks=1)`：半径内的敌人各受一次伤害，可顺带加状态（取目标用游戏的 `cl_math.GetAttackTargetList` 球形，同 `EventGetRangeTargetByFightType`）。
- `fx.cast(owner, sid, target=None, data=None)`：以服务器发起的方式放一个游戏技能（§7）。
- `fx.shield(target, amount)`：回护盾（**面板数**，与 `ctx.shield` 相同；夹到上限）。实机第一轮之前它按内部数算（写 60 实际只回 0.6 点），已改成面板数。
- `fx.overshield(target, amount, time)`：临时护盾（面板数）——游戏的"过量护盾" `ExcessShield`（`cl_warrior.py:664-711 TrueModifyExcessAttr`）：护盾上限与当前护盾同时 +amount，
  受伤时先扣它（`TrueModify` 的 `iCalExcess`，`cl_warrior.py:813`），客户端照原版显示。原版"陆吾遗物回盾"（`state/st33473.py`）同一做法：加时 `CommonAddExcessAttr(+)`、到期 `CommonAddExcessAttr(-剩余)`。
  `time` 秒后收回这一份还没被打掉的部分（多份叠加时被打掉的量优先算在先到期的那份上；原版别的来源给的过量护盾不动）；总过量受游戏的 `m_MaxExcessAttr`（缺省 100000 = 面板 1000）限制。返回实际加上的面板数。
  完整写法 `fx.overshield(target, amount, time, source=None, on_expire=None, on_break=None)`（`ctx.overshield` / `Unit.overshield` 同参数）：
  - `source`：来源标签（任意可哈希的值）。同一来源、同一帧到期的几份合成一份（一个定时器、到期回调一次，回调取最新给的）——"一拳打中三个敌人"的三份是一份。
  - `fx.overshield_left(target, source=None)`：本平台给的临时护盾此刻还剩多少（面板数；给 `source` 只算这个来源的）。各份剩余按同一条规则分：还剩的总量 = min(当前 `ExcessShield`, 各份之和)，
    被打掉的量依次算在先到期的份上（`_ctx.overshield_split`，与到期收回一致）。
  - `on_expire(英雄, 剩余面板数)`：这一份到期时调（收回之前；剩余可能是 0）。
  - `on_break(英雄)`：这一来源的临时护盾被伤害打光时调一次（同一来源多份按合计；到期收回不算；`source=None` 时每份各算各的）。做法：有带 `on_break` 的份时给英雄挂一个
    `MSG_WAR_REVTOTALDAM` 监听（`cl_msgcenter.AddFunction`，键 `gfmod-overshield-break`；`HPModifyDam` 每次结算都发这条，伤害被护盾整个吃掉也发，`CL/cl_warrior.py:1088-1090`；
    过量护盾在 `TrueModify → TrueModifyExcessAttr` 里先扣，`cl_warrior.py:813-818`），收到后重算各份剩余；没有这样的份了就撤掉监听。
  - 回调里的异常记 `GFDIAG fx overshield-callback-error …` 后吞掉；日志 `GFDIAG fx overshield … source=… merged=0|1`、`overshield-expire … source=… take=…`、`overshield-break target=… group=…`。
  - 示例拳师：硬气功的护盾都是 `source="iron_shirt"`；金钟罩（有这个来源的护盾时 `take_damage` 减伤、到期时 `on_expire` 把剩余的一半转拳意）、铁布衫满级（`on_break` 冲击波）、余烬（`@every(1.0)` 查 `overshield_left == 0` 就补一份）。
- `fx.is_controlled(who)`：受击者此刻是否处在本平台的控制里（`fx.launch` 浮空中 / `fx.knockback` 位移或落地硬直 / `fx.stun`，含"落地后再晕"排上的）：返回种类或 None。原版的禁锢 / 冰冻不算。
- `fx.untargetable(skill_or_hero, time, until_skill_end=True, drop_aggro=True)`：不可命中 + 怪物不选（见 `skill_from_scratch.md` "资源"一节下的说明）。
- `fx.every_during(skill, seconds, fn, first=None)`：技能存续期间的周期回调——每 `seconds` 秒调一次 `fn(skill)`（施放者的 `Call_Out`，按逻辑帧：秒数取 0.04 的整数倍才精确），
  技能结束（含被打断；施放者死亡时游戏收掉技能，同样算）、施放者死亡、`fn` 返回 `False` 或抛异常时停止；返回 `stop()`。例：拳师毁天灭地升空 + 悬停期间每 0.2 秒回护盾上限的 2.4%，悬停结束返回 False。

## 2. 事件词表

依据：派发 `CL/cl_msgcenter/__init__.py:13`（带子消息时依次发 (子键, 基键)，子消息 -1 的监听者收到全部）；事件控制器 `CL/cl_msgcenter/mobject.py:82/133/217`；
伤害管线 `CL/cl_warrior.py`（ReceiveAttack 1967 → ReceivePerform 2001 → ReceiveDamage 2048 → HPModifyDam 928 → EnterDie 1334 → Die 1412）。
攻击方的战斗消息子消息 = 受击者的 `m_SubAttackMsg`（活物 NORMAL=1、可破坏物 BUILD=2、召唤物 3）：平台与原版内容一样只认 NORMAL（打油桶不触发）。

| 事件 | 消息（值） | 发给谁 / 子消息 | ctx 字段 | 依据 / 说明 |
|---|---|---|---|---|
| `deal_damage` | MSG_WAR_RECEIVEDAM (113) | 攻击者 / NORMAL | attacker, victim, amount（MainDam 之和）, crit, lucky, element, damage_source, skill, skill_sid, weapon | cl_warrior.py:2048-2069；结算前，`ctx.damage_factor` 改这次伤害（DamFactor 在 CalDamage 里用，cl_formula.py:231）；每次命中每个受击者一次，含持续伤害 |
| `crit` | 同上 + 条件"打中弱点" | 攻击者 / NORMAL | 同上 | 暴击 = 弱点命中（DamType 带 DAM_TYPE_WEAKNESS，`cl_evcon.CheckHitWeakness` 同一读法，cl_evcon/__init__.py:73），倍数是武器 CrazyEff |
| `dealt_damage` | MSG_WAR_DEALTOTALDAM (135) | 攻击者 / NORMAL | victim, amount（实际扣掉的量）, killed, crit | cl_warrior.py:1079-1089；只读 |
| `take_damage` | MSG_WAR_RECEIVEDAMED (114) | 受击者 | attacker, amount, element, damage_source, crit | cl_warrior.py:2069；`ctx.damage_factor(pct=-30, side="victim")` 减伤 |
| `took_damage` | MSG_WAR_REVTOTALDAM (136) | 受击者 | attacker, amount, killed | cl_warrior.py:1090；只读 |
| `weapon_hit` | MSG_WAR_ATTACK (104) | 攻击者 / NORMAL | victim, skill, weapon, explosion, crit, amount | cl_warrior.py:1967-1981；每颗弹丸每个受击者一次（DamFactor 写入会带到结算） |
| `skill_hit` | MSG_WAR_PERFORM (109) | 攻击者 / NORMAL | victim, skill, skill_sid, amount | cl_warrior.py:2001-2014；技能伤害没有弱点 / 幸运一击 |
| `kill` | MSG_WAR_KILL (102) | 击杀者 / NORMAL | victim, attacker, skill | cl_warrior.py:1470；召唤物 / 宠物的击杀发给它们，不算英雄的 |
| `assist_kill` | MSG_WAR_ASSISTKILL (203) | 30 秒内打过的英雄 / NORMAL | victim, attacker（击杀者） | cl_warrior.py:1471-1482；游戏对击杀者自己也发，平台过滤掉 |
| `before_die` | MSG_WAR_DIE_BEFORE (101) | 将死者 | attacker | cl_warrior.py:1334-1351；`ctx.cancel()` 或把血回到 0 以上可免死（按优先级派发） |
| `die` | MSG_WAR_DIE (100) | 死者 | attacker | cl_warrior.py:1434；英雄倒地也发 |
| `dying` | MSG_WAR_DYING (120) | 英雄 | attacker | cl_warrior.py:1497 |
| `relife` | MSG_WAR_RELIFE (159) | 复活者 | — | cl_warrior.py:1580-1604 |
| `heal_received` | MSG_WAR_REVTOTALCURE (213) | 受治疗者 | amount | cl_warrior.py:902-911 |
| `shield_broken` | MSG_WAR_BREAKSHIELD (188) | 受击者 | attacker | cl_warrior.py:1108 |
| `hp_change` | MSG_WAR_HP_CHANGE (128) | 自己 | is_damage, amount | cl_warrior.py:847/902/1088 |
| `fire` | MSG_WAR_WEAPONFIRE (172) | 射手 | skill, weapon | CL/cl_perform/attack.py:250；每发一次，持续射击每跳一次 |
| `cost_bullet` | MSG_WAR_COSTBULLET (154) | 射手 | skill, weapon | attack.py:162；扣弹之前 |
| `reload` / `reload_end` | MSG_WAR_PERFORM_START (108) / _END (112) | 英雄 / PF_SUBMSG_FILLBULLET | skill, weapon | CL/cl_perform/fillbullet.py:11 |
| `switch_weapon` | MSG_WAR_CHANGE_WEAPON (142) | 英雄 | weapon_sid, hold | CL/cl_item/component/comhold.py:41；含开局拿起 |
| `cast` / `cast_end` | MSG_WAR_PERFORM_START (108) / _END (112) | 施放者 | skill, skill_sid | CL/cl_perform/mobject.py:453-490；任何技能（含换弹；`@skill` 的子消息是 COMMON=6） |
| `state_added` | MSG_WAR_ADDSTATE (137) | 状态持有者 | state_sid, state_id | statecon.py:433；只在新加实例时发（刷新不算），且在 Enable 之前 |
| `enter_level` | MSG_WAR_PLAYERMAPLOADOK (298) | 英雄 | level_id | CL/cl_scene/__init__.py:123；客户端加载完地图 |
| `enter_scene` | MSG_WAR_ENTERSCENE (173) | 进场者 | — | CL/cl_world.py:380 |
| `room_cleared` | MSG_LEVEL_ROOMGOAL (452) | **关卡控制器** | — | CL/cl_warmgr/levelline/baselevelnode.py:505；平台用 `CommonListenLevelCtrlMsgCallBack` 关注它（英雄自己收不到） |
| `level_cleared` | MSG_WARMGR_LEVELNODEGOALOK (406) | **战场管理器** | level_id | baselevelnode.py:345；`CommonListenWarMgrMsgCallBack` |
| `pickup` | MSG_WAR_PICK (153) | 拾取者 | pick_type | CL/cl_drop/__init__.py:502 等 |

不在表里的消息：`@on(msg="MSG_WAR_XXX", sub=子消息常量名或整数)`（监听在拥有者自己身上）。
"获得 / 失去状态"：获得用 `state_added`（或在 `@state` 里写 `on_enter`）；游戏**没有通用的"状态结束"消息**（`MSG_WAR_CUSTOMSTATEEND` 只有调了 `CommonSendStateMessage` 的状态才发），所以失去状态请写在那个状态自己的 `on_leave` 里。

**同一宿主对同一 (消息, 子消息) 只能挂一个原生监听**：游戏的事件控制器按生命周期键存回调，后挂的会顶掉前面的（mobject.py:133）。平台把同键的 `@on` 合成一组（一个组号 = `m_CBFuncAction` 的一个键），组内按声明顺序逐个过滤、调用。
游戏的 `CEventCB` 不允许同一组在回调里重入（eventcbobj.py:50）：在 `kill` 的处理器里再造成一次击杀，不会再进同一个处理器。

## 3. 两层登记点

### 被动（逻辑层；客户端不需要）
| 什么 | 落到哪里 | 依据 |
|---|---|---|
| 模块 | `gfmods_gen.passive.p<号>`，`CPerform(cl_perform.passive.CPerform)` | 原生被动的结构：`CL/cl_platformdata/pc/passive/p4008.py`、`inscription/p13001.py` |
| 登记 | `cl_perform.g_PerformModule[号]`、`cl_perform.load.g_PerformPath[号] = 'gfmods_gen.passive'`、`sys.modules` | `GetPerformModule`（`CL/cl_perform/__init__.py:36`） |
| 每级生命周期 | `m_EnableActionInfo / m_DisableActionInfo[级]`（基类按它建 CLifeCycle） | `CL/cl_perform/passive.py:13-60` |
| 属性 | `cl_action.CommonChangeAttr(拥有者, 生命周期, 属性, 万分比, 加值)`；停用时 `_ClearApply` 按 `m_Apply` 清 | `CL/cl_action/__init__.py:643`、`CL/cl_object/lifecycle.py:259` |
| 事件 | `cl_action.CommonListenMsgCallBack(拥有者, 生命周期, 消息, 子消息, 组号, 0, 优先级)`，回调 `m_CBFuncAction[组号](回调对象, 拥有者)`；停用时 DISABLE_TYPE_MSG 注销 | `cl_action/__init__.py:73`、`eventcbobj.py:36` |
| 周期 | `拥有者.Call_Out(函数, 帧, 键)` + `生命周期.AddDisableType(DISABLE_TYPE_CALL, {键})`；停用时 Remove_Call_Out | `cl_evact/__init__.py:3625-3657` 同一做法（原生 `SetCycleTime` 每个被动只有一个周期，`passive.py:152`） |
| 宿主：英雄 | `@hero(passives=)` → 英雄数据类 `m_PerformList` → `CWarrior.InitPerform` 逐个 `AddPerform(号, 1)` 并 Enable | `CL/cl_warrior.py:2130-2137` |
| 宿主：代码 | `gfmod.grant` = `CWarrior.AddPerform`（建实例、`GS2CPerformAdd`、Enable）；`revoke` = `RemovePerform`（Disable + Release） | `cl_warrior.py:2136-2140`、`CL/cl_container/performcon.py:152-201` |
| 死亡 / 复活 | `m_DieDisable = 1` → `DieDisablePassive` / `RelifeEnablePassive` | `cl_warrior.py:1389`、`1615` |

### 状态（逻辑层 + 客户端）
| 什么 | 落到哪里 | 依据 |
|---|---|---|
| 模块 | `gfmods_gen.state.st<号>`，`CState(cl_state.CState)`，类属性写全（`m_EffType = STATE_EFF_NONE` 必写：基类没有，`ValidState` / `AddState` 直接读） | `CL/cl_state/__init__.py:20-50, 729, 761` |
| 登记 | `cl_state.g_StateModule[号] = 模块`（`GetStateClass` 的缓存）、号并进 `cl_platformdata.pc.g_State`（只读元组整体重绑） | `cl_state/__init__.py:695-710` |
| 进入 / 离开 / 层数 / 刷新 | `m_Action = (进入, 离开)`、`m_CountFunc` / `m_RefreshFunc`，签名 `(目标, 生命周期)`；**每个都包了 try**——`CLifeCycle.CallFunc` 不接异常，抛出来会让生命周期永远停在"调用中"，之后的 Disable 全被推迟（属性不撤、离开不调） | `lifecycle.py:76-98, 128-133` |
| 加状态 | `cl_state.AddState(目标, 号, 时间类型, 帧, {AID, RS, arg})`，返回实例后**必须再 Enable**（AddState 不调）；刷新类规则返回 None | `cl_state/__init__.py:755-814`、`ac_passive.py:16` 同一做法 |
| 状态内伤害 | `cl_action.StateReceiveDam(目标, 生命周期, 值, 元素, 1)`（持续伤害类型、来源状态号、伤害 / 击杀归 `m_StateInfo['AID']`） | `CL/cl_action/ac_state.py:47-67` |
| 客户端行 | `TableData.statedata` 三个取数入口 Postfix 补行 + `DataHelper.StateData.GetStateData(int)` Postfix 兜底 | `loader/StateTables.cs`；dump `statedataclass` 1490698、`StateData` 1488555 |
| 图标 | `IconPath = Res/Atlas/State/State/gfmodicn_<9400000+号>_0` → `LoadSubSpriteInAtlas` 前缀（`Looks.AtlasPrefix` → `ModIcons.For`）交出 mod 的 PNG | `loader/ModIcons.cs`；HUD `PCWP_State_logic.AddStateView`（IDA 0x180ecfcb0）、血条 `PCMonsterBloodBar.AddStateEff`（IDA 0x1811d8bf0）都经 `LoadSubSpriteInAtlas` |

## 4. 生命周期
- **启用 / 停用**：全部是游戏的生命周期。停用时游戏自己撤销属性（`m_Apply`）、伤害系数（UniqueDisableFunc）、监听（DISABLE_TYPE_MSG / WARMSG）、定时器（DISABLE_TYPE_CALL），平台只调作者的 `on_lose` / `on_leave`。
- **死亡与复活**：被动缺省死亡 / 倒地停用、复活重开；状态缺省 `die_remove=True`（游戏的 `DieClearEffect` 移除，离开回调 why=died）。没有 `die_remove` 的状态在死亡与复活后**继续计时**。
- **换关**：同一个英雄对象（`LevelCtrl.CreateMainLevel → TryHeroEnterLevel → Goto`，cl_warmgr/levelctrl.py:195-255），被动与状态都留着、计时不停。
- **离场 / 队友 AI 接管**：`AllPerformDisable` / `DisableAllState(1)` 停用（状态离开回调 why=disabled），接管结束 `AllPerformEnable` / `EnableStates` 重开（cl_warmgr/teammateaielement.py:621-690）。
- **怪物被移除**（尸体清理）：`CStateContainer.Release → PFAndStateDisable`，属性 / 监听照样清，但**不调离开回调**。
- **读档**：被动随英雄数据重建（`@hero(passives=)` 会重新加；`grant` 加的不会——读档恢复时英雄是新建的）；状态只有 `save=True` 的永久状态恢复（只有层数）。
  `save=True` 的状态号会写进局内中途存档（`_savefilter` 不过滤局内存档）：**卸载 mod 后读这种档**，游戏的 `statecon.Load → NewState` 取不到类（后果未实测，归入第 5 期"卸载后读档"回归）；没有特别理由不要开 `save`。
- **每局重建**：每局开始（`_hooks._on_create` → `_registry.apply`）重新登记模块与表项（同值写入是空操作）；一轮出错整轮回滚（`_tables` 日志 + `_round` 快照，含 `_passive.g_Specs`、`_state.g_Specs`、`_perform.g_Claims`）。
  模块对象跨轮复用（声明上的 `built` 缓存），已建的被动 / 状态实例引用的类不变。

## 5. 属性修正与同步
- 值 = (基础 + Σ加) × (1 + Σ正万分比/10000) × Π(1 + 负万分比/10000) + 固定附加（`CL/cl_object/baseattr.py:270`）；同一生命周期键再登记一次 = 覆盖（状态按层数重算就靠它）。
- **英雄身上只有这些属性**（`cl_formula.g_HeroGradeAttr`，cl_formula.py:407，以及 cl_warrior.py:133、cl_hero/__init__.py:212 的固定附加）：
  `HPMax RHP ArmorMax ShieldMax RShield ShieldRecoverTime EnergyMax REnergy MoveSpeed Toughness AdsorbDis SaveTime MaxDeviceEnergy RDeviceEnergy DebuffFactor Fire/Thunder/CorrisionAbnormalFactor ChargeSpeed JumpHeight BurstCount ChargeLevelMul BurstIntervalProb`。
  `Att / AttSpeed / CrazyEff / LuckyHit` 是**武器**的属性，英雄身上没有（游戏的 `AttrChange` 直接下标取会 KeyError）。怪物另有 `g_MonsterAttr`（cl_formula.py:415：Att、AttSpeed、CrazyEff…）。
  平台在生效时按 `HasAttr` 过滤并记 `GFDIAG passive|state attr-missing`；要加"伤害"请用 `A.dealt` / `A.taken`。
- **自动同步到客户端的**：英雄 `HP HPMax RHP Armor ArmorMax Shield ShieldMax RShield SaveTime Speed(=MoveSpeed) Excess*`（广播）、`AdsorbDis Energy REnergy EnergyMax DebuffFactor ChargeSpeed JumpHeight BurstCount…`（只发自己）
  （`CL/cs_propdata.py:169/177` HERO_PROP_INIT / HERO_PROP_EXT）。`MoveSpeed` 的变化经 `SetSpeed` 发给客户端，客户端移动用它（移动以客户端为准）。`ShieldRecoverTime`、`Toughness`、伤害系数不同步（只在逻辑层结算里用）。
- 原版条件 / 动作函数的调用约定：`cl_evact.X(oListener, oEventCB, ...)` / `cl_evcon.X(oListener, oEventCB, ...)`，第一个参数是监听者（拥有者），第二个是回调对象；
  目标先 `EventGetTargetByType(owner, cb, OBJ_VICTIM)` 放进 `TransInfo['TargetList']`。`ctx.raw` 就是这个约定。注意：`cl_evact.EventTargetCure` 在受治疗者是消息的 CurVID 时会调 `list.extent`（必抛），平台的治疗不用它。

## 6. 状态的规则细节
- 时间：`fx.state` 的秒 → 帧（25 帧/秒）；游戏发给客户端的是厘秒。REFRESH / OVERTIME 刷新后的时长上限 180 秒。
- 叠层：`refresh` 类在进入时 `AddCount(本次层数)`、刷新时 `AddCount(本次层数)`，`m_MaxCount = max_stacks`；`Count` 回调按层数重算属性（`attrs_per_stack`）并调 `on_stack`。
  （游戏的 `m_StartCount` 在没有 `m_PerCountTime` 时不会触发 `Count`：st33975 这种写法开局没有属性，平台不用它。）
- 免疫：`debuff` 会被免疫负面挡住（`ValidState`，cl_state/__init__.py:722）；平台标签只用于驱散，暂不做"按标签免疫"（需要包 `ValidState`，后置）。
- 加给死亡目标：游戏的 AddState 不查死亡，平台的 `fx.state` 查（返回 None）。
- 原生状态复用：`fx.state(怪, 20026, time=5, source=英雄, args={"AbnormalSourceDam": …})`——燃烧的伤害按 `arg` 里的数算（HIGH 规则：只最强者生效），图标 / 火焰特效 / 客户端视图 `CS20026View` 全套。

## 7. `fx.cast` 与服务器模式的衔接
- 原版"被动触发技能"的做法（`cl_evact.EventCBUsePerformEvtTarget`，cl_evact/__init__.py:4400）：`GetPerformIfNoThenNew(号)` → `cl_war.UsePerform(owner, 技能, {'VID', 'Custom': {LockTarget, LockTrigger}})`。
  数据里没有客户端节点数据（`Net`），`CSkill.Init` 判成 `CRT_CHECK_SERVER`，节点在逻辑层自己检测。`fx.cast` 对**游戏自己的技能**就走这条路，现在可用。
- `@skill` 目前只有客户端校验：节点的 `InitSuccess` 没有客户端数据时 `Halt('gfmod-no-client')`（`_skill.py`）。所以 `fx.cast` 对 `@skill` 号先拒绝并记 `GFDIAG passive cast-unsupported`。
  衔接点：`@skill(host="triggered")`（预留号段 42000–43999，`skillspec.TRIGGERED_SKILL_SID_MIN / MAX`；原写的 35000–37999 已是平台给 skeleton 怪物生成的被动，见号段总表）实现服务器分支（各原语的 `EnableCtrl` / `InitTraceServer` 参数、客户端只做 `EnableShow` 表现）后，把它的号加进 `_cast.SERVER_CAST` 即可走同一条路；
  被动 / 状态里不需要节点图的即时效果先用 `fx.hit` / `fx.area` / `fx.state`。

## 8. 客户端
- **缺行的后果**（核对过，推翻设计稿的"大概率空引用"）：不崩，只是不显示。`StateObject` 构造对 null 行容错（IDA 0x1810b6a00：BehaviorID 0、IconPath ""、CanShow false），HUD `AddStateView` 记一条 `StateData is Null,SID:` 后返回，血条 `AddStateEff` 跳过空图标。
  逻辑层效果不受影响；但**每个客户端都要装同一个 mod 才看得到图标 / 名字**（mod 指纹保证）。
- **行有了以后必须**：`StateSignLst` 非 null（HUD 直接遍历，IDA 0x180ecfeda NRE）、`EffectPath` / `AnimatorType` 用 `""` 表示没有（`OCState.AddStateEff` 用 `!= ""` 判断，null 会当成有）、`StateDescDic` 非 null。平台的行从无参构造开始逐字段填。
- 显示位置：本地英雄 HUD（`UIScript.PCWP_State_logic`，HELP 进增益行、ABNORMAL 进减益行、SPECIAL 不显示）；怪物血条（`PCMonsterBloodBar.AddStateEff` → `BloodBarStateIcon.InitIcon`，带剩余时间与层数）。
  层数数字：`m_ShowStateCnt = 1`（max_stacks > 1 时）才下发计数。`BehaviorID = 0` 安全（`StateObject.AddStateBehavior` 只在非 0 时建行为树）。
- 客户端写死的状态号都不在 50000–65535（`GOStateCache` 33639、HUD 32004 / 8033–8036 / 32748–32751、血条 7118 等、`ClientStateOject` 20026–20030 / 8051 / 1010–1012）。
- 加载时机：`StateData` 单例只在 `Init` 时取一次表；若补丁晚于它，`GetStateData` 的 Postfix 兜底（`GFDIAG state client lookup sid=… row=fallback`）。
- **不给 `StateManager` 打补丁**（实机出过：插件加载即崩，`TableDataManager.Init` / `statedata.GetData` / `GetStateData` 连串 NRE）：给一个类型的方法打 Harmony 补丁会先跑它的类初始化，`StateManager` 的静态构造（IDA 0x1810b6220）里 `defaultObject = new StateObject(0, …)`，`StateObject` 构造（0x1810b6a99 / 0x1810b6ab0）取 `Singleton<StateData>.Instance` 再 `GetStateData(0)`——插件加载时表还没就绪，单例被提前建成空的、`StateManager` 类初始化失败。客户端只有被动的 Postfix（`statedata` 三个取数入口补行、`GetStateData` 兜底 + 诊断），`loader.tests` 的「初始化期读表」检查（`InitSafetyTests.cs` / `InitAllow.cs`）拦这类补丁目标与加载期直接读表。

## 9. 诊断（`GFDIAG`，ASCII）
逻辑层（`BepInEx/gfmod/runtime.log`）：
- `GFDIAG passive register sid=… module=… levels=… attrs=… events=… timers=… die_disable=…`、`enable sid=… level=… owner=…`、`disable …`、`fire sid=… event=… handler=… owner=…`、
  `grant sid=… level=… owner=… ok=… enabled=…`、`revoke …`、`logic-error sid=… handler=…`（附 traceback）、`attr-missing attr=… target=…`、`cast sid=… ok=…`、`cast-unsupported sid=…`、`area owner=… hits=…`。
- `GFDIAG state register sid=… add_type=… max_count=… sync_max=… duration=… show=… die_remove=…`、`add sid=… id=… target=… source=… time=… stacks=…`、`add sid=… merged=…`、
  `enter sid=… id=… target=… stacks=… time=…`、`stacks sid=… a -> b`、`refresh sid=… add_stacks=…`、`leave sid=… why=expire|removed|died|disabled`、`fire …`、`remove sid=… count=…`、`logic-error sid=… enter|leave|count|refresh`。
客户端（`BepInEx/LogOutput.log`）：`GFDIAG state client table statedata GetData: added N rows (…)`、`client lookup sid=… row=table|fallback`（客户端查这个状态的行：`StateObject` 构造即新建状态、HUD 画状态都会查；每个号各记前 3 次）；
`[Error] mod 状态 N 的号在客户端 statedata 里已被游戏占用`。

**实机第一轮最可能出问题的点与判据**
1. 被动没生效：看 `passive enable sid=… owner=<英雄 id>`。没有 → 英雄数据类的 `m_PerformList` 里有没有（启动回报 `inspect_passives.*.heroes`）；有 enable 没 fire → 事件 / 子消息不对（`fire` 每个处理器最多记 12 次）。
2. 状态图标不显示：`state client lookup sid=…` 有、HUD 没图 → 看 `row=table` 还是 `row=fallback`（两种都说明行到了）；逻辑层有 `state enter` 而客户端一条 `client lookup` 都没有 → 状态没下发到客户端（`m_IsShow` / 同步）；
   有行没图 → `ModIcons` 的 `icon state 51001 field=0 <- burn.png` 是否出现（LoadSubSpriteInAtlas 前缀没交图）。`kind="special"` 的状态 HUD 本来就不显示。
3. 状态加不上：`state add … merged=False` 且没有 `add sid=… id=…` → 被免疫（debuff 遇到无敌 / 免疫负面）、目标已死、`keep` 已有、`independent` 满了。
4. DOT 不跳：`state enter` 有、没有 `logic-error` 而目标不掉血 → 看 `StateReceiveDam` 的来源（`m_StateInfo['AID']`）是否为 0（存档恢复的状态没有来源，平台退回普通伤害）。
5. 属性没变：`attr-missing` → 这个属性不在目标身上（英雄没有 Att 等）。
6. 生命周期卡死（离开回调不调、属性不撤）：搜 `state logic-error`——平台已兜住，若仍出现说明异常来自游戏自己的函数（如 `fx.state` 加了原生状态在其回调里出错）。

## 10. 设计稿（`dev/build/research_platform/PLATFORM_DESIGN.md`）订正
- §2.1 / notes_state：**缺 statedata 行不会空引用**，只是不显示（见 §8）；但有行时 `StateSignLst` / `EffectPath` / `AnimatorType` 必须非 null。
- §2.1：英雄状态"广播给所有真人玩家"不对——由状态类的 `m_GameBroadcast` 决定（缺省 0 = 只发给持有者自己）；平台缺省 `broadcast=True`。
- §2.1：基类没有 `m_EffType`，生成的类必须写；`StateReceiveDam` 在 ac_state.py:47（不是 36）；`g_State` 最大 45222（另有 32 个状态文件不在 `g_State` 里）；发给客户端的时间是厘秒。
- §2.1：REFRESH 重复添加不调 `AddCount`（层数要在 `m_RefreshFunc` 里加）；`m_SyncMax` 对所有规则生效、且在 REFRESH 分支之前判断（REFRESH 配 SyncMax=1 会永远不刷新）。
- §1.3：同一宿主对同一消息键只能挂一个原生监听（同键覆盖），多个 `@on` 必须合成一组；原生被动的 `SetCycleTime` 每个被动只有一个周期（`@every` 改用 Call_Out + DISABLE_TYPE_CALL）。
- §1.3 事件表：`take_damage` 应是 RECEIVEDAMED（受击方结算前）、`took_damage` 是 REVTOTALDAM；`state_removed` 没有通用消息；清场 / 过关的发送者是关卡控制器 / 战场管理器（英雄的事件控制器收不到）；攻击方消息的子消息语义是"受击者类型"。
- §1.3：属性名表里 `Att / AttSpeed / CrazyEff` 不能用在英雄身上（英雄没有这些属性）。
- §11.3：`@passive` 与 `@awaken` 共用 18500–19999（实现如此；觉醒已经落在这一段），SDK 与运行时按同一命名空间查重号。
- 另：`cl_evact.EventTargetCure` 有 `list.extent` 笔误（受治疗者是消息 CurVID 时必抛），不要在包装里用它。

## 11. 眩晕做成内置 `@state` 的可行性
可行，建议下一期做，现有 `fx.stun` 本轮不动：
- 做法：平台自带 `@state(sid=6xxxx, kind="debuff", stack="refresh")`「眩晕」，进入时 `SetImmobilize(键)` 定身（与现在相同的定身方式，仍可被攻击）、离开时解除；客户端头顶星星继续用 `fx.stun` 现有的 `GS2CMonsterActionSM("gfmod:stun:…")`，
  或改成 statedata 的 `EffectPath` 指向一个现成的眩晕特效（需要先找一个不带锁链的预制体，原版 33504 的锁链表现就是当初弃用原生禁锢的原因）。
- 得到的：图标（HUD / 血条）、剩余时间、`fx.dispel` / `remove_state` 解除、`state_added` 事件、按免疫负面挡住。
- 要处理的：①与击飞 / 击退的统一叠加规则（`_fx.plan_control`：控制时间取较长、击晕在落地后开始）现在由平台自管，搬进状态后"落地后才开始"要在 `fx.stun` 里延迟加状态；
  ②眩晕属于 ABNORMAL，会被无敌挡住（现在的定身不会）——行为变化要在文档里说明；③Boss / 免定身（FIGHT3_KEY_IGNOREIMMOBILIZE）的免疫判断仍在 `fx.stun` 里先做。

## 12. 公共 perform 生成器（`_perform`）与迁移
- 现在：`_perform.new_module / check_perform_free / register_perform / check_state_free / register_state / make_class`，模块带 `_gfmod`（与 `_skill` / `_apply` 的占用检查同名）与 `_gfmod_kind`；
  `g_Claims[(perform|state, 号)] = 声明种类` 是进程级认领（模块跨轮复用，另一种仍在声明的内容要用同号时报错）。本轮只有 `@passive` / `@state` 用它。
- `@skill` 迁移要点（等武器开火任务改完 `_skill.py` 再做，行为不变）：`build` 里的 `types.ModuleType` + `setattr(oMod, OURS, True)` 换成 `_perform.new_module(SKILL_PKG, 'p%d' % sid, 'skill')`；
  `check_free` 换成 `_perform.check_perform_free(sid, 'skill', SKILL_PKG)`（`check_perform_free` 认 `gfmods_gen.` 前缀）；`apply_skill` 的四行登记换成 `_perform.register_perform(oMod, SKILL_PKG, sid, 'skill')`；`_round.STATE` 已含 `g_Claims`。
- `@awaken` / `@grade` 迁移：`_module` 的类体改用 `_effect.collect_body`（`attrs` 写法已经一致，`on_gain` / `on_lose` 签名一致），`m_EnableActionInfo` 用 `_passive._enable` 同一套（就能在觉醒里写 `@on` / `@every`）；
  `_register_module` 换成 `_perform.register_perform`；`check_free` 换成 `check_perform_free(sid, 'awaken', PKG)`。`mods`（技能参数修正）保持在 `_awaken` 里。

## 13. 后续宿主的接口建议
- 编译器是宿主无关的：`_effect.collect_body(cls, where, levels, hooks, _events.check)` → `{attrs, handlers, timers, hooks}`，`_effect.apply_attrs / listen / start_timers / gate / call_author` 在任何生命周期里用；
  事件分派照 `_passive._fire_group`（宿主对象 = 回调对象的 `LifeCycle.GetObject()`）。新宿主 = 选基类 + 元数据 + 进哪个池 + 客户端哪张表：
  - **铭刻**（`@inscription`，13150–13499）：基类 `cl_perform.inscription.CInscription`，`m_ItemEnableType = ITEMPERFORM_ENABLE_HOLD`；武器向事件用原版的 `CommonListenSnapshotMsg`（绑在技能上、随来源武器）——给 `@on` 加 `bind="weapon"` 选它；`attrs_weapon` → `PassiveChangeSourceWeaponAttr`。
  - **秘卷 / 祝福**：基类 relic / benediction，进池 `pool / weight`，客户端 `relicdata` / `benedictiondata` 行 + PNG（`ModIcons` 已有同款）。
  - **觉醒对齐**：见 §12。
  - **武器**：`@weapon(passives=)` → 武器技能的 `m_ExtPerform` 或物品 Perform 组件（`m_ItemEnableType` 手持时生效）；`fx.weapon_damage` 由武器开火任务提供。
  - **怪物**：`@monster(passives=)` → 怪物数据的 `m_PerformList` / `m_CommonPerform`（`InitPerform` 同一路径，被动在怪物身上一样工作）；阶段被动 = 血量事件里 `grant`。
  - **状态宿主上的被动**：状态类体本身就是一个被动（已实现）。

## 14. 测试
- `modkit/runtime/tests/test_passive.py`、`test_state.py`、`test_example_ember.py`：假战场 `fakeworld.py`（帧计时器、英雄 / 怪物、技能容器、状态容器）+ 照真游戏精简的
  `cl_object/lifecycle.py`、`cl_perform/passive.py`（CEventCB）、`cl_msgcenter.py`（子键 + 基键派发、按生命周期键存回调）、`cl_state.py`（AddState 的叠加规则）。
- `modkit/sdk/tests/test_effects.py`：静态提取 / 校验 / client.json / 图标、常量与运行时同值；`loader.tests/StateTests.cs`：states 解析、跨 mod 校验、行的值。
