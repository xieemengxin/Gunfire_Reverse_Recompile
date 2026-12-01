# 从零做一种新怪物（`@monster(skeleton=)` + `gfmod.ai` + `@skill(host="monster")`）

只借一只原版怪物的**模型、动画**（与模板数值），属性、技能、AI、**种类号**全是自己的（种类号 = sid，加载器 0.10.0）。完整示例：`modkit/examples/example_brute`（"酸蚀重甲"，骨架荒漠泰坦 21821）。
依据：反编译的逻辑层（`decompiled_data1_full/clientlogic`，下称 CL）与 `GameAssembly.dll`（IDA），2026-11-29。实机没跑过（见末尾「风险」）。

```python
from gfmod import ai, fx, monster, node, skill

@skill(sid=46101, name="震地重锤", host="monster", cooldown=6.0, range=(0, 7), interruptible=False, backswing=0.6)
class GroundSlam:
    show = {"start": [{"do": "monster_anim", "trigger": "HugeFire"}]}

    class WindUp(node.Timer):                  # 前摇：身前 2 米的地面画预警圈
        time = 1.0
        at, offset = "front", (0, 0, 2)
        show = {"start": [{"do": "telegraph", "shape": "circle", "radius": 6}]}

    class Quake(node.DirectPos):               # 砸地：以前摇定下的点为球心
        at, radius = "prev_end", 6.0

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, 180)
            fx.knockback(skill, distance=6, time=0.45, lift=1.2, away_from=cls.origin(skill))

@monster(sid=40101, skeleton=21821, name="酸蚀重甲", attrs={"MoveSpeed": 80}, scale=1.15,
         tier="normal", flaw={"size": 178, "unbalance_prob": 3000})      # 档位（种类规则按它自动登记）、破绽（处决者 218，不写就没有）
class AcidJuggernaut:
    class AI(ai.Brain):
        keep_distance = (0, 6)
        moves = [ai.use(46101, dist=(0, 6.5)), ai.use(46102, dist=(6.5, 24), repeat=(1, 2))]
        phases = [ai.phase(hp_below=0.5, cooldown_scale=0.6, add=[ai.use(46103, weight=8, dist=(6.5, 18))])]
```

## 三种 `@monster` 写法

| 写法 | 用途 | 种类号（DataSID） | 模板（`GetMonsterConfig(种类号)` 那一层） | 技能 / AI |
|---|---|---|---|---|
| `@monster(sid, base=X)`，类体写实例层属性 | 原版怪物的变体（改血量、移速、奖励……） | 自己的 sid | 私有模板 = base 模板的子类，登记在自己的号下 | base 的 |
| 同上 + `Config` / `model=` / `passives=` | 变体，另改模板层（技能、行为树、AI 表）或自带模型 | 自己的 sid | 同上，`Config` 覆盖 | base 的，`Config` 里改 |
| `@monster(sid, skeleton=X, attrs=, scale=, exp=, passives=, model=)` + `class AI(ai.Brain)` | 全新种类 | 自己的 sid | 私有模板从 `monsterconfigdata.CMonsterData` 全量生成 | 自己的（`AI`） |

- 三种写法都能写 `tier="normal" | "elite" | "boss"`（档位；`elite=True / False` 是兼容写法）与 `flaw={...}`（破绽），见下「档位、种类规则与破绽」。
- `base` 与 `skeleton` 二选一；`skeleton` 必须写 `AI`（`moves` 至少一个），不能写 `Config`；`attrs / scale / exp` 与 `AI` 只用于 `skeleton`（SDK 与运行时都查）。
- **加载器 0.10.0 的语义变化**：以前三种写法都沿用 base / 骨架的原版种类号（破绽、词条 / 遗物、属性分类等按种类的规则跟着那种原版怪），
  现在一律是自己的 sid，规则按档位登记。`client.json` 怪物行多了 `data_sid / tier / flaw`（没了 `elite`），所以有怪物的 mod 都要求加载器 ≥ 0.10.0
  （旧加载器按 `min_loader` 拒绝，状态"需要加载器 ≥ 0.10.0"，不会以旧语义跑）；新加载器读 0.10.0 以前的产物照常（`elite` 读成档位，种类号照样是 sid）。
- 三种写法都不进 `m_BaseMonsterMap`（不混进原版关卡的随机刷怪），都要在线路里显式安排（见「放进关卡」）。

## 骨架借了什么、什么是自己的

**借的**（`runtime/gfmod/_monster.py` 文件头）：
- 模型 / 动画：`m_Shape` = 骨架模板的（声明了 `model` 时 = sid + 10000，动作沿用 `model.json` 的 `motion`；资源包整个替换本体预制体时用作者自己的骨架与 controller，
  体型与死亡方式可由 `model.json` 的 `body` / `client` 自己给，见 [monster_modeling.md](monster_modeling.md)）。
  **`model.json` 不写 `motion` 时模型完全不借**（加载器 0.9.0）：本体与附属预制体按角色从自己的资源包交出，客户端 modeldata 行由声明生成，逻辑层 `g_ModelDefine` 由 `body` 生成。
- 实例类的 `m_RunSpeedUpMul / m_SprintSpeedUpMul / m_SpecialMHP / m_NormalMonster / m_SurvivorGSCash / m_Side`；
  模板的 `m_AttrPlusPF / m_DefendTrend / m_CombatForce / m_BornActionInfo / m_AccuracyFactor / m_MissingDisType / m_CreateDelayFrame / m_CreateEffect /
  m_DodgeCDTime / m_BanPF / m_SurvivorAttrPlus / m_SurvivorBanPF / m_AttackCost`（模板数值，抄进自己的模板）。`m_BanPF` 是**超级化词条的黑名单**（`monsterspelement.py:162` 从候选词条里去掉），不是技能。
- `m_FightType` 的分类位（如重型近战）；没写 `tier` 时连档位位一起随骨架。

**自己的**：种类号（`m_DataSID = sid`，模板登记在自己的号下）；`m_BaseAttrInfo = {1: 骨架第一个周目的属性 + g_MonsterAttr 里缺的键补 0 + attrs}`、`m_EndlessAttr`（无尽模式整张代替）= 骨架的 + attrs、
`m_DemonAttr`（妖化时叠加）= 骨架的去掉 attrs 的键——声明的 `attrs` 在三张表里都是最终值；技能（`m_AttPerform` = 第一个招式的技能，`m_PerformList` = 其余招式 + passives + 体型被动）、
行为树（`AI.tree` 或骨架的）、PFAI、阶段、`m_Reward`（抄骨架的，`exp=` 改物品 101）、`m_ExtraPerform = {}`（**不**带骨架"按周目的额外被动"，如 21821 第 3 周目起的 14019）；
按种类的规则（按档位自动登记）与破绽（作者声明）。妖化（`'Demon'`）时游戏强制精英位（`resdata.py:150`，`m_FightType & ~WARRIOR_NORMAL | WARRIOR_ELITE`）。

属性的事实：怪物的属性名集合是 `cl_formula.g_MonsterAttr`（26 个，`cl_formula.py:414`）；原版行不一定写全（21821 没写 `CrazyEff`，多写了不在集合里的 `AdsorbDis / SaveTime`），
骨架形态缺的键补 0。原版血量 / 攻击多是按等级的公式（lambda），SDK 的 `attrs` 只收数字：**不写 `HPMax / Att` 就沿用骨架按等级成长的公式**（example_brute 就是这样）。

## 档位、种类规则与破绽（加载器 0.10.0）

- **档位** `tier="normal" | "elite" | "boss"`：设模板 `m_FightType` 的档位位（分类位保留），客户端 `monsterdata` 行的 `FightType` 同值；不写随 base / 骨架。
  `base=` / `skeleton=` 那只原版怪**只用来推断缺省档位**，不再是任何种类规则的来源。
- **按档位自动登记**（作者不用逐项写；规格与出处在 `sdk/gfmod_sdk/monsterkind.py`）：属性分类 `g_MonsterAttrClassify[sid]` = 普通 3、精英 1、Boss 1（原版各档位的多数值）。
  其余按种类号的规则不登记，游戏查不到自己的号时按 `m_FightType`（= 档位）或缺省走，正是各档位的多数情形：怪物遗物数按档位、怪物遗物不被按种类的名单排除、
  无尽 / 重组只拿 `'Default'` 初始被动、超级化按档位与模板的 `m_BanPF`。成就 / 赛季任务 / 图鉴按种类号的名单不命中（不会算成原版那一种怪）。
  Boss 档位随档位生效与不在范围的，见 [monster_tables.md「档位」](monster_tables.md)。
- **破绽**（处决者 218 独有的机制）：**不写就没有**（两张破绽表都不写，同原版 27 个没有破绽行的种类：218 打它不出破绽、斩杀线 0 基本不能处决、打破绽的失衡没有）。
  写 `flaw={...}` 就登记（两张表同写），必须同时写 `tier`：必填 `size`（原表的数，随体型，原版 35–900）、`unbalance_prob`（万分比；原版多数是公式，平台要求写数字），
  精英 / Boss 还要 `unbalance_kill_line`（原版是"斩杀线 × 2"的公式）；其余 `cold_time / effect_time / hit_times / max_count / lock_max_count / kill_line / max_kill_line /
  unbalance_cold_time / unbalance_effect_time / unbalance_immobilize_time / range（米或 "all"）/ weakness / share / execute_immune` 不写取该档位的原版多数值。
  单位、各档位缺省、原版分布与两条公式原文见 [monster_tables.md「破绽」](monster_tables.md)。
- 运行时：模板登记进 `cl_platformdata.g_MonsterConfigModule[sid]`（游戏自己的 `InitBaseData` / `GetCreateDelayFrame` / `GetCreateEffect` / 生存模式的 `m_AttackCost` 都按种类号取到它），
  种类表经 `_tables` 事务写（`_monster._register_kind`），出错整轮还原。

## 技能（`@skill(host="monster")`，详见 `skill_from_scratch.md`「怪物技能」）

- 号段 46000–49999；必填 `range`（AI 的 `AttDistance` = 最远）；`interruptible=False`（施放期间免重击 / 免眩晕）、`backswing`（秒）、`repeat_from="节点名"`（按 AI 的连发次数再走一遍）。
- 节点：`Timer / DirectPos / RayCast / Projectile / MonsterDash`；位置词 `at / toward`（`self / target / aim / cast_target / target_ground / front / muzzle / prev_end`）+ `offset`（只配 front / muzzle）；
  `casting`（缺省：计时 / 范围 / 冲锋 True，飞行物 False）。逻辑层服务器校验，节点在 `InitSuccess` 里直接 `EnableCtrl`。
- 客户端只表现（加载器 `MonsterSkill.cs` / `MonsterSkillRun.cs`）：表现步骤每个客户端都执行；`monster_anim`（trigger 走 `Animator_SetTrigger`，state 交叉淡入）、
  `telegraph`（地面预警圈；`at="node"` 读服务器发来的节点起点 / 终点，**Timer / MonsterDash 不等节点数据就 InitSuccess**，没到时每 0.05 秒再看、最多 0.5 秒，`time=None` 画到节点结束并扣掉 `delay`）、
  `camera_shake`（`for="near"`：本机英雄离施放的怪物 `range` 米内才震，缺省 12）、`effect / sound`（`at` = `self / end`）。
- 节点的 `casting` 两层同值（加载器读节点参数）；`repeat_from` 在客户端照逻辑层的规则重建节点：连发次数 = 技能缓存 `BallisticType`（服务器随施放包下发），
  节点号 = `(m_SID << 8) + 这个节点第几次建`（两层的 `GetCartoonIndex` 同一个计数，`CCartoonBase.Init` IDA 核对），所以再建的节点与服务器同号、节点数据按号对上
  （example_brute 的腐蚀弹两发：`[0, 256, 512, 1, 257, 513]`，runtime 与 loader.tests 都测这条序列）。
- 打英雄：`fx.weapon_damage(skill, 百分比)`（怪物自己 Att 的百分比）、`fx.knockback / launch / stun` 的英雄分支、`fx.state(fx.victim(skill), 原生状态号, time=秒, source=skill)`、`fx.warn`。

## AI（`class AI(ai.Brain)` -> 原版 PFAI）

| 字段 | 生成 |
|---|---|
| `moves = [ai.use(技能, weight=10, dist=(近, 远), repeat=(1, 1), when=None)]` | 每个 `ai.use` 一组（组号 1001 起），`m_PFGroup[组] = {0: [技能, 次数下限, 次数上限, 0]}`；次数作为 `BallisticType` 传给技能（`repeat_from` 读它） |
| `phases = [ai.phase(hp_below, add=[...], cooldown_scale=None, on_enter=None)]` | 每个阶段一个原生被动（35000–37999 依次分配）：`CommonListenHPThreshold` -> `EventCBSetPhase`；`cooldown_scale` 用 `CommonChangePerformAttr(技能, 'ColdTime', 万分比)` 作用于**这只怪的全部招式技能**；`on_enter(怪物)` |
| `sense = {"view", "angle", "guard", "search"}` | `m_ExtraAIArgs` 的 `ViewR / ViewAngle / GuardDis / SearchDis` |
| `keep_distance = (近, 远)` | `m_ExtraAIArgs` 的 `FightMinDis / FightMaxDis`（缺省沿用骨架的） |
| `tree = "MonsterNear.SmallNearFsm"` | 行为树（缺省沿用骨架的）；`m_BetreeMap = {'Default': {0: 树}, 'Common': {}}` |

- 选招 = 原版 `CBasePerformAI.ChoosePFGroup`：取**第一个**满足 `近 <= 距离 <= 远`、血量区间、`阶段 in (0, 当前阶段)` 的行。生成时距离轴在所有招式的端点处切段，
  每个（段, 阶段）一行，行里是覆盖这一段的招式与权重；阶段 k 的行 = 基础招式 + 阶段 k 的 `add`（**不累加**前面阶段的 add）；没写阶段时只有阶段 0 的行。端点上的距离归前一段。
  example_brute：阶段 1 = `(0, 6.5): {砸地}`、`(6.5, 18): {腐蚀弹}`、`(18, 24): {腐蚀弹}`；阶段 2 的 `(6.5, 18)` 多了冲撞（权重 8）。
- `when(怪物 Unit, 目标 Unit)` 按组判断（覆盖 `UpdateGroupCanUse`，原版只按技能号的首招判断）；抛异常算不可用（`GFDIAG mai when-error`）。
- 登记：`cl_betree.pfai.g_PFAIModule[390000 + (sid - 40000)]`（PFAI 号不上网）；模板的 `m_AIConfig` 每个 (组队, 周目) 键都指向它，`m_ExtraAIArgs['PFAI']` 也写它。
  `m_FillBulletData = ()`（基类缺省会凭空放 7136），躲避组（DODGE）不生成。一轮失败整轮还原。
- 体型 `scale`：一个常驻被动在进场景时 `CommonSetMonsterModelSize`（客户端 monsterdata 没有体型字段，加载器只记日志）。

**限制**
- `m_ExtraAIArgs` 在 `InitMonsterData` 最后合并（`resdata.py:118-120`）：写了 `sense` 的键会盖掉**线路 CustomAI**里的同名键（原版线路几乎每项都写 ViewR / GuardDis……），
  也盖掉代码刷怪（房间挑战召唤、`spawn_monster.py`）并入的 `GetAIConfParam(HATESEARCH)` 的 99——想让它一刷出来就全图找人，就别写 `sense` 或写大。
- 线路的 `AIMethod`（游击 / 掩体等）换不掉行为树：`GetMonsterBetree` 总是返回 `(0, 树)`，`GetAITempParam(0)` 只并入缺省档位的参数。
- 阶段最多 8 个、`hp_below` 按整百分比严格递减；`cooldown_scale` 只在该阶段被动启用期间生效（换阶段时游戏撤销）。
- 招式的技能：本 mod 的 `@skill(host="monster")`，或原版怪物技能号（`m_PFType == PF_TYPE_MONSTERACT`）；英雄技能报错。

## 动画触发器的构建期核对（`monster_anim` 的 `trigger`）

离线没有 AnimatorController 数据，所以 `sdk/gfmod_sdk/data/monster_anim_triggers.json` 只收**原版代码确实对这个模型设过的触发器**：IDA 导出每个原版怪物技能客户端代码
（`CAction / CEnd / CHalt / Cartoon<技能号><节点>`）里 `CActionBase.Animator_SetTrigger` 的字符串（只取目标是施放者的调用），按 `w3001` 的 SID -> DataSID -> `monsterconfig`
（`m_Shape`、`m_AttPerform`、`m_PerformList`、`m_AIConfig` 的 PFAI）-> `pfai` 的技能号归到模型号，同模型合并（150 个模型、255 个原版怪物）。荒漠泰坦 21821 = `Attack`（近战挥砍，原版 0.4 秒出手）、`HugeFire`（蓄力砸地，1.0 秒落地）。
- 有词表的骨架写了词表外的名字：**报错**并列出可用的；`"Hit"`：报错（`Animator_SetTrigger` 遇到它直接返回，IDA 核对）；`"attack"` 视同 `"Attack"`（同一函数里换的）。
- 没有词表的骨架（原版代码没对它的模型设过触发器，或不是原版怪物）与 `state=`（Animator 状态名，不核对）：警告。
- 声明了 `model` 的骨架怪物按 `model.json` 的 `motion` 取词表；一个技能被几只怪用时逐只核对。
- **换了本体预制体**（`bundle.prefabs` 里有键 = `motion` 号）的怪物不用原版词表：`gfmod build` 读资源包（`gfassets.monstercheck`）取作者 controller 的 Trigger 参数作词表，
  `state=` 必须是 controller 里的状态；状态只在一层时 SDK 把层号写进步骤的 `layer`（非 0 层才写），在几层都有时要自己写 `"layer": 层号`，写了的要对得上。
  加载器按 `layer` 取那一层的当前状态长度换算淡入比例再 `CrossFade(state, 比例, layer)`（`MonsterSkillRun.MonsterAnim`；层号超出 controller 的层数时不播并记 `skill monster_anim … layer=… has N layers`）。
  没读包（构建时不核对）时只警告，不拿 `motion` 的原版词表去拦。重新生成：`python3 -m gfmod_sdk.monster_anims --src <clientlogic> [--ida <导出.json>]`（模块文档里有 IDA 导出的写法）。

## 放进关卡

新怪不进随机刷怪池，要在线路（`level(rooms=...)` 引用的 JSON）的 `monsterspawn` 里指定（`cl_warmgr/levelline/linenewmonsterctrl.py:150-240`，固定刷怪 :155-195、随机补足 :198-240）：
1. 刷怪区写 `"AssignSID": {"<分类>": [<BaseSID>]}`、`"CustomAI": {"<BaseSID>": {..., "MonsterSID": <新怪 sid>, "DefCnt": <只数>}}`。固定刷怪先遍历这一波的刷怪区，
   按 `AssignSID` 的 BaseSID 取 `CustomAI` 的 `MonsterSID / DefCnt`，直到刷够这一波的数量；**真正创建的是 `MonsterSID`**，它的 DataSID 与 BaseSID 无关。
2. **BaseSID 必须在该周目 / 幕的刷怪池里**（`GetMonsterSID(周目, 幕, 分类, 精英)` -> `cl_resmgr/roundmonsterconfig.g_RoundMonsterConfig`），否则告警"配置的基础怪物不存在"并跳过。
   荒漠泰坦 2182 只在第 2、5 幕（分类 83），所以 example_brute 在第 1 幕借"马头锐士" 2123（分类 4 `MEDNEAR`，三个周目的第 1 幕都有）的位置。
3. 这一波的数量（`SpawnRule` 里 `AreaMonster` 的第 3 个参数 `[[数量, 权重], …]`）要够：原版很多波是"70% 刷 1 只 / 30% 不刷"。example_brute 把第 9 号房间第一波
   （1–6 号区）改成 `[[1, 100]]`、6 个区都指向 40101，所以这一波必刷 1 只（区的先后是洗牌的，位置每局不同）。
4. 关卡声明：`logic/stage.py`（关 8100111，第 1 幕第 1 关序，`like=1101177`，权重 10，`exclusive=False`）；线路由 `tools/make_line.py` 从 `gfmod export level 1101177` 的导出改出。
   只想测它时改 `exclusive=True`（第 1 关序只剩这一关）；放到别的线路照第 1–3 步改那份导出的 JSON。

## 开发脚本（`gfmod run <脚本> --game <游戏目录> -- <参数>`，脚本在 `modkit/skills/gfmod-monster/scripts/`）

- `spawn_monster.py -- <怪物号> count= dist= spacing= grade=`：在本机英雄正前方刷几只。走 `g.m_ResMgr.CreateMonster(场景, sid, 位置, 朝向, SIDE_TYPE_MONSTER, 等级, AI, None, {})`
  （AI = `{'AIParamLv': PARAM_LEVEL_MEDIUM_HIGH, 'AIMethod': MONSTERAI_TYPE_DEFAULT}` 并上 `GetAIConfParam(HATESEARCH, MEDIUM_HIGH)`，同房间挑战的召唤）；
  不要直接调 `GetMonsterData(sid).Create`——只有 `CreateMonster` 会填 `InitMonsterData` 要的 `AddGrade / Grade`。刷出的怪不属于任何线路（不算波次 / 清怪目标）。
- `check_monster.py -- <怪物号>`：登记（实例类 / 模板、骨架、技能的 `AttDistance / ColdTime`、PFAI 的组与距离行、阶段被动、`m_ExtraAIArgs`）；
  在对局里再打印场景里每一只的血量、阶段、与英雄的距离、每个技能的冷却（当前倍率后 / 剩余）。`list_monsters.py` 列场景里所有活着的怪。

## 诊断

逻辑层（`BepInEx/gfmod/runtime.log`）：
- `GFDIAG mai register monster= pfai= tree= groups= rows= when= phases= passives=`（每轮登记）、`mai choose pfai= monster= owner= type= phase= group= skill=`（每次选招）、
  `mai phase monster= owner= phase=2/2 hp=50% next_at=- cooldown_ratio=-4000`、`mai scale monster= scale=115%`、`mai when-error …`。
- `GFDIAG mskill action sid= check= vid= interruptible=`、`mskill init sid= node= kind= id= at=<词>:<坐标> toward=…`、`telegraph-send`、`projectile create / end reason=`、
  `repeat sid= from= pass=`、`backswing sid= time=`、`knockback-hero victim= …`（或 `skip … reason=`）、`warn effect=1001 …`；状态 `GFDIAG state add sid=20027 …`。

客户端（`BepInEx/LogOutput.log`）：
- `GFDIAG monster row sid=40101 …: from=21821 (skeleton) data_sid=40101 skills=[…] move_speed=80 tier=normal fight=0x… kill_line_up=10000 immune_kill=0 …`（monsterdata 补行）、
  `GFDIAG monster flaw-row sid=40101 monsterflawdata.GetData: KillLineUpLimit=10000 ImmuneKill=0`（声明了破绽才有）、`GFDIAG skill show-num … 46101=20 …`。
- `GFDIAG skill action sid= ctrl=False … host=monster`、`skill node init sid= node= kind= id=<服务器同号> pass= casting= ctrl=False host=monster`、
  `skill monster_anim sid= att= trigger=`、`skill telegraph sid= … center= toward= time= waited=`（`… no server node data after 0.50s` = 退路）、
  `skill monster camera_shake sid= dist= range=`（或 `skip dist=`）、`skill monster repeat sid= from= pass=2/2`、`skill monster chain-end sid= passes=`、`skill finish sid= why=`。

## 风险（实机前最不确定的地方）

- 整条链没在游戏里跑过：PFAI 选招 -> `CAgent.Attack` -> 服务器节点 -> 客户端表现，每一段都只按反编译 / IDA 核对与假游戏测试。
- 客户端是否在施放包里带上技能缓存 `BallisticType`（`SkillCacheData.ShowRecv` 解它，IDA 核对；施放包是否带由服务器的 `GetSkillCacheIndex` 决定）：没带时客户端只走一遍，
  第二发腐蚀弹没有客户端表现（日志 `skill monster chain-end … passes=1/1` 而逻辑层有 `mskill repeat`）。
- `telegraph` 等节点数据最多 0.5 秒；网络慢时预警圈画在退路（怪物脚下 / 上一个终点）。
- `muzzle` 偏移的左右、`fx.warn` 的 3 米换算、`HugeFire / Attack` 动作与我们的节点时长（1.0 / 0.4 秒，照原版 p21821 / p21822）是否对齐。
- 原生腐蚀 20027 对英雄的效果（减速，`CustomAction20027`）在英雄身上没见过原版用法。
- 自己的种类号（加载器 0.10.0）只离线通过：模板缓存登记、属性分类、破绽两张表、客户端 `monsterflawdata` 补行都没进过游戏；2026-11-28 记的"全新种类号在轮回模式里认不出遗物 / 词条规则"
  没找到路径，要实机比对（实机判据见 `handoff.md`）。
- 关卡里借 BaseSID 2123 的位置：BaseSID 还影响这只怪的刷新数量倍率（`1 / 池里的权重`，2123 是 1）与房间挑战的强度估算（`GetMonsterPower`），其它地方没发现依赖。
