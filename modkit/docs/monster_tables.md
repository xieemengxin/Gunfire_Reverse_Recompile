# 新增怪物：编号规则与要登记的表

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）与 `decompiled_data3_full/scriptclient`（下称 SC）的阅读，2026-11-28；
2026-12-01 起 mod 怪物用**自己的种类号**（加载器 0.10.0，依据与全量清单见调研 [research/monster_own_kind.md](research/monster_own_kind.md)）。
只做主线战场 `w3001`（`cl_wardata.w3001.CWarData`）；其它战场（3004/3008/3011/3020 ……）有各自的 `CWarData`，本阶段不动。

## 三层结构

| 层 | 在哪 | 取法 |
|---|---|---|
| 实例层 | `CL/cl_wardata/w3001/monster.py` 的 `CMonsterData<SID>`，登记在 `CWarData.m_MonsterData[SID]`（`w3001/__init__.py:527`，普通 dict） | `CWarData.GetMonsterData(sid)`（`cl_wardata/__init__.py:82`）每次返回前调 `InitBaseData()` |
| 模板层（按种类） | `CL/cl_platformdata/pc/monsterconfig/c<DataSID>.py` 的 `CMonsterData`（`m_Shape`、`m_PerformList`、`m_Betree`、`m_AIConfig` ……） | `cl_platformdata.GetMonsterConfig(ds)`（`cl_platformdata/__init__.py:339`） |
| 客户端 | `TableData.monsterdata_<模式>[SID]`（`ModelID`、`DataSID`、`SkillLst`……）等 | 见下 |

`InitBaseData`（`CL/cl_resmgr/resdata.py:194`）用实例类的 `m_DataSID` 去取模板，把 `m_Shape`、技能、行为树等抄到实例类上；
`Create` 时再把实例类的 `m_SID` / `m_DataSID` 写到怪物对象上（`resdata.py:111-113`，`m_FlawSID` 也取 `m_DataSID`）。

## 编号规则与种类号（DataSID）

- **`DataSID` 是"怪物种类"。** `DataSID = SID // 10` 只是原版的惯例，不是规则：主线 `w3001` 255 个怪物里 34 个不满足（10251 的 `m_DataSID` 是 1022），
  代码里没有地方由 SID 推 DataSID（`resdata.py:112`）；原版多个实例共用一个种类是常态（21011 / 21012 / 21013 都是 2101）。
- **mod 怪物的种类号就是它自己的 sid（加载器 0.10.0）**：实例类、私有模板、局内对象（`m_DataSID`、`m_FlawSID`，`resdata.py:112-113`）都是 sid，
  与"模型号 = sid + 10000"同一思路的固定映射，作者不写也不能改（类体 / `Config` 里写 `m_DataSID` 报错）。原版种类号 1019–4000（209 个，`pc.g_MonsterConfigModule`），
  mod 的 40010–49999 不相交；妖化后的 `FlawSID + 10000`（`flawcon.py:954-956`）落在 50010–59999，也不撞原版的 11019–14000。
  `skeleton=` / `base=` 那只原版怪只借模板数值 / 模型 / 动画，并在作者没写档位时决定缺省档位，**不再是任何种类规则的来源**。
- **为什么不再共用原版种类号**（2026-11-28 到 2026-11-30 的做法）：那就是顶替原版 ID——成就、赛季任务、新解锁进度按种类号判断"杀的是哪种怪"
  （`cl_evcon.CheckTargetPointBaseMonster(s)`，`cl_evcon/__init__.py:863-889`），骨架 / base 选了名单里的种类，击杀就会被算成原版那一种（调研 0.3）。
  更早（2026-11-28 以前）试过"每只新怪一个全新的 `sid // 10`"，当时记的现象是"轮回模式里认不出遗物 / 词条规则，变成普通怪"，没有留下日志；
  调研没找到会这样的路径（遗物数、超级化词条都按 `m_FightType` 与模板的 `m_BanPF`，不看种类号），列为实机验证点。
- SID 区间：现有实例 SID 最大 39992；SID 在网络里 4 字节（`CL/cs_propdata.py:264`）。**选 40010–49999**，只要求 SID 不冲突（SDK、运行时、加载器都校验），`sid // 10` 相同没有关系。
  运行时另查"种类号没被游戏占用"：不在 `pc.g_MonsterConfigModule` 名单里、模板缓存里没有别人的项（防游戏更新）。

## 种类模板：登记进模板缓存

`cl_platformdata.GetMonsterConfig(ds)`（`cl_platformdata/__init__.py:335-354`）先查模块缓存 `g_MonsterConfigModule`（普通 dict，模块重载也保留），
没有时才看只读名单 `pc.g_MonsterConfigModule`、在名单里就 `import c<ds>`。运行时（`_monster._register_kind`）把一个带 `CMonsterData = 私有模板` 的模块对象
登记进**缓存** `g_MonsterConfigModule[sid]`（`_tables.set_item`：事务、幂等、出错整轮还原），**不进**名单（进了名单而缓存被清掉时会去 import 不存在的 `c<号>`，`PythonError`）。
于是游戏自己的 `InitBaseData`（`resdata.py:194-217`，每次 `GetMonsterData` 都调）、`GetCreateDelayFrame / GetCreateEffect`（`:248-255`，房间挑战 / 雪山 / 征服召唤时调）、
生存模式的 `GetMonsterConfig(m_DataSID).m_AttackCost`（`monsteragent.py:5216,5259`）都按自己的种类号取到私有模板；平台不再覆盖这三个类方法。
- 私有模板：`skeleton=` 从 `monsterconfigdata.CMonsterData` 全量生成（见下「全新种类」）；`base=` 是 base 模板的子类（`Config` 覆盖、`model` 换 `m_Shape`、`passives` 追加），两种都写 `m_DataSID = sid`。
- 读这两个全局的只有 `GetMonsterConfig`（CL 9 行，全在 `cl_platformdata/{__init__,pc/__init__,mobile/__init__}.py`；SC 0 行）。

## 档位（tier）与按档位自动登记的规则

作者只声明档位：`@monster(tier="normal" | "elite" | "boss")`（`elite=True / False` 是 `tier="elite" / "normal"` 的兼容写法，两者只写一个；两种写法都能写）。
档位就是 `m_FightType` 的 `WARRIOR_NORMAL / ELITE / BOSS` 位（`cs_fight.py:81-84`），运行时设到私有模板上（分类位保留，`_monster._tier_bits`），客户端 `monsterdata` 行的
`FightType` 同值（`MonsterFlags.ApplyTier`）；不写就随 base / 骨架的 `m_FightType`。档位与缺省值只在 `sdk/gfmod_sdk/monsterkind.py`（= 运行时 `_monsterkind.py`，两份逐字相同）。

| 按种类号的规则 | 原版（209 个种类） | 自己的种类号怎样 |
|---|---|---|
| 属性分类 `g_MonsterAttrClassify[ds]`（周目 / 轮回的属性加成，`monsterattradjust.py:70-71`，查不到为 0） | 普通 3（81 / 149）、2（49）、1（19）；精英 1（39 / 40）；Boss 1（20 / 20） | **自动登记**：普通 3、精英 1、Boss 1 |
| 破绽 `g_MonsterFlaw` 与范围 / 弱点 / 共享 / 免处决名单 | 182 / 209 有 | **缺省不登记**；作者写 `flaw=` 才登记，见下「破绽」 |
| 怪物遗物数 `m_AssignMonsterType[ds]`（`monsterrelicelement.py:820-828`） | 只有 `{3165: 'Elite'}` | 不登记：按 `m_FightType` 取 Boss / 精英 / 超级化 / 普通的数（= 档位） |
| 怪物遗物的按种类排除（`CheckMonsterUseRelic`，`monsterrelicelement.py:721-745`） | 3 个遗物按种类排除（25703 的 18 种、25704 的 [3134]、25872 的 7 种）；限定只按来源（25964） | 不登记：不被排除（各档位的多数） |
| 无尽 / 重组的初始被动 `MonsterInitPerform[ds]`（`endlesselement.py:306-310`） | `'Default'` + 4 个指定 Boss（3924 / 3925 / 3902 / 3904） | 不登记：只拿 `'Default'`（Boss 的多数也不在名单里） |
| 超级化词条（`monsterspelement.py:83-87,120-121,162`） | 按 `m_FightType` 与模板的 `m_BanPF` | 随档位；`m_BanPF` 是模板数值（骨架写法抄骨架的，`base=` 继承 base 的） |

**Boss 档位随档位生效的是游戏自己按 `m_FightType` 的判断**（逻辑层按 `WARRIOR_BOSS` 判断的约 288 行 / 173 个文件，没有逐条核对），已知的有：怪物遗物数取 Boss 档（0 个）、
无尽的 Boss 属性加成（`monsterattradjust.py:67`）、Boss 无敌时不出破绽 / 不能处决（`flawcon.py:198-199,717-718`）、重组模式的 Boss 遗物（`regrouprelicelement.py:206-221`）、
通用击杀计数 `KillBoss`；按 Boss / 精英位判断的成就与赛季任务（约 40 个文件，如 `cl_achievement/pc/s1004.py:44`）**也会计入**——它们不看种类号，与平台既定的通用击杀计数同性质，本次没改。
客户端按 `monsterdata` 行的 `FightType / IconID / PhaseInfo` 决定血条样式 / Boss 面板 / 图标（调研 3.1）：`FightType` 随档位改，`IconID / PhaseInfo` 仍是克隆来的骨架 / base 行的，
普通骨架做成 Boss 档时的显示**没核实**（待实机）。**不在本次范围**：Boss 房流程（关卡 / 线路决定，与档位无关）、Boss 专属初始被动名单、按种类号的成就 / 任务（原版内容针对原版种类，不开放）。

## 破绽（处决者 218 的机制）

破绽容器只给英雄 218 建（`cl_hero/__init__.py:2008-2009`），读五张表（`flawcon.py:35-39`）：`g_MonsterFlaw[FlawSID]`（参数行）、`g_MonsterFlawRange`（`{半径: [种类]}`，99 = 全图）、
`g_WeaknessFlawMonster`、`g_ShareFlawCountMonster`、`g_ImmuneExecuteMonster`。

**不声明（缺省）= 两张表都不写**。这与原版 27 个没有破绽行的种类同一状态（其中 21 个在主线 `w3001`：普通如 1028 / 2045 / 2424，精英 3209，Boss 3914 / 3931–3934 / 3999），218 打它时：
- 不出破绽：`OnCreateMonster` 只在种类在全图名单里时出（`flawcon.py:203`），`OnTrigger` 要种类在那个半径的名单里（`:234`）——都不在。没有破绽就打不了破绽 / 弱点破绽，破绽相关的效果（破绽冷却缩减 `ReduceTargetCurFlawCD :281-284`、引爆破绽、命中破绽加成）都无对象。
- 斩杀线 0、基本不能处决：`GetFlawAttr` 对不在 `g_MonsterFlaw` 的种类返回 0（`:666-669`），进场时发给 218 客户端的三条斩杀线都是 0（`:206-210`）；
  `CheckMonsterBeExecuted` 要（血 + 盾 + 甲）/ 上限 ×10000 ≤ 斩杀线（`:731-733`），即全部打空才成立。
- 失衡：打中破绽才走的失衡没有；别的效果直接给概率调 `HitUnbalance` 的（祝福 13558 / 13559、装置 50230 经 `EventCBHitUnbalance`，`cl_evact/__init__.py:8432-8441`）仍会按给的概率掷，
  但失衡时长、冷却、定身时长都取 0（`:514`、`:697-702`、`cl_newformula.py:3216`）【推断：0 帧的限时状态立刻结束，没逐行核对 `cl_state` 的计时】。
- 不会崩：`GetFlawMaxCount` 直接下标（`:688-695`）只在这只怪进了 `m_Flaw` 时走到，而进 `m_Flaw` 只经范围名单（`StartSpawnFlaw` / `OnTrigger`）——两表都不写走不到。
- 例外：征服模式的妖化被动 50703 调 `CommonSetFlawData`（`cl_action/__init__.py:5752-5782`），游戏给 `FlawSID + 10000` 写一整份破绽数据并进范围名单，妖化的 mod 怪物照样有破绽（数值是游戏的妖化配置）。

**声明 `flaw={...}` = 两张表同写**（只进范围名单不写参数行会在 `GetFlawMaxCount` 直接下标时 KeyError），写了 `flaw` 就要写 `tier`（缺省与必填按档位）。
运行时先调 `GetMonsterFlaw()` 把惰性表建出来再加自己的行（`pc/__init__.py:13780-13782`：表非空就不再建，先加会让原版的行永远不建）；
游戏在局内会原地往范围 / 弱点名单里加妖化后的号（`flawcon.py:103-106,833-839`），每局重放时 `_tables` 已有同值不动，不受影响。

| 键（单位） | 游戏常量 | 普通缺省 | 精英缺省 | Boss 缺省 | 原版分布（有破绽行的 131 / 38 / 13 个） |
|---|---|---|---|---|---|
| `size`（原表的数） | `FLAW_SIZE` | **必填** | **必填** | **必填** | 24 / 13 / 9 种取值，原版 35–900，随模型体型（普通 80：45、135：26、155：16…） |
| `unbalance_prob`（万分比） | `FLAW_UNBALANCE_PROB` | **必填** | **必填** | **必填** | 公式：普通 113、精英 38、Boss 13；数字 3000：普通 18 |
| `unbalance_kill_line`（万分比） | `FLAW_UNBALANCE_KILLLINE` | 10000 | **必填** | **必填** | 普通 10000：116、公式 15；精英 / Boss 全是公式 |
| `cold_time`（0.01 秒） | `FLAW_COLDTIME` | 300 | 300 | 300 | 全是 300 |
| `effect_time`（0.01 秒） | `FLAW_EFFECTTIME` | 450 | 450 | 450 | 全是 450，Boss 另有 475：4 |
| `hit_times` | `FLAW_HITTIMES` | 6 | 6 | 6 | 全是 6 |
| `max_count` | `FLAW_MAXCOUNT` | 1 | 1 | 1 | 全是 1 |
| `lock_max_count`（True / False） | `FLAW_LOCKMAXCOUNT` | False | False | False | 普通 0：109、1：22 |
| `kill_line`（万分比） | `FLAW_KILLLINE` | 3000 | 750 | 500 | 普通 3000：98、5000：18、750：15；精英 750：38；Boss 500：12 |
| `max_kill_line`（万分比，客户端 `KillLineUpLimit` 同值） | `FLAW_MAXKILLLINE` | 10000 | 5000 | 3333 | 普通 10000：117、5000：14；精英 5000：20、10000：18；Boss 3333：12 |
| `unbalance_cold_time`（0.01 秒） | `FLAW_UNBALANCE_COLDTIME` | 350 | 550 | 550 | 普通 350：117、550：14 |
| `unbalance_effect_time`（0.01 秒） | `FLAW_UNBALANCE_EFFECTTIME` | 450 | 400 | 350 | 普通 450：117、400：14 |
| `unbalance_immobilize_time`（0.01 秒） | `FLAW_UNBALANCE_IMMOBILIZETIME` | 450 | 400 | 150 | 普通 450：117、400：14；Boss 150：11、0：2 |
| `range`（米，或 `"all"`） | `g_MonsterFlawRange` 的键 | 45 | `"all"`（99） | `"all"`（99） | 普通 45：117、全图 14；精英 / Boss 全图 |
| `weakness` | `g_WeaknessFlawMonster` | True | True | True | 有破绽行的 182 个全是 |
| `share`（同种多只共享破绽数） | `g_ShareFlawCountMonster` | False | False | False | 只有 3906 |
| `execute_immune`（客户端 `ImmuneKill` 同值） | `g_ImmuneExecuteMonster` | False | False | False | 只有 3926 |

时间单位是 0.01 秒（`Time2Frame(t) = t // 4`，`cl_only.py:17-30`）；万分比的斩杀线是"剩余 (血 + 盾 + 甲) / 上限 × 10000 ≤ 它"。`range` 的数字是英雄身上触发球的半径（米，`flawcon.py:90-101`），
原版只用 45 与全图；平台收 1–98 的整数或 `"all"`。值域：时间 ≥ 0、`hit_times / max_count / size` ≥ 1、万分比 0–10000。

**原版的两条公式**（平台不留副本，作者写数字；`cl_platformdata/pc/__init__.py` 的 `GetMonsterFlaw` 字面量，逐行统计）：
- `FLAW_UNBALANCE_PROB` = `Func593 ** 1.1 * min(2, Func555(Att) / 7500) ** 1.1 * 500 * (1 - (Func617(218) - 2) * 0.2)` 再乘一个尾项，共 6 种写法：
  `× 0.8`（40 行）、`× (1 - Func221 // 10 × 0.3)`（40）、不乘（30）、`× (1 - Func221 // 10 × 0.5)`（26）、`× (1 - Func221 // 10 × 0.7)`（16）、`× 0.5`（12）——
  其中 `Func593` = 这一下是第几次打中这个破绽（`dMsgInfo['FlawHitTimes']`，`cl_newformula.py:2990-2994`）、`Func555(Att)` = 英雄主手武器的攻击力（`:2607-2612`）、
  `Func617(218)` = 房间里处决者的人数（`:3219-3228`）、`Func221` = 战场的 `m_Cycle`（`:389-391`）。例：一名处决者、武器攻击 7500、第 3 次打中、不乘尾项 ≈ 3^1.1 × 1 × 500 × 1.2 ≈ 2010（20%）。
- `FLAW_UNBALANCE_KILLLINE` = `Func585 × 2` = 这只怪当前的斩杀线（`FLAW_KILLLINE`，含英雄的加成，`cl_newformula.py:2889-2894`）× 2（普通 15、精英 38、Boss 13 行）。

## 按种类号判断的位置清单与处理

全量清单（78 处 `m_DataSID`、36 处 `FlawSID`、7 处 `GetMonsterConfig(`、87 处 `CheckTargetPointBaseMonster(s)`）见调研 2.2 节；分三类处理：

| 类 | 位置 | 自己的种类号时 | 处理 |
|---|---|---|---|
| 会崩（A1–A3） | `resdata.InitBaseData`（`:194-217`）、`GetCreateDelayFrame / GetCreateEffect`（`:248-255`，房间挑战 `cl_roomchallenge/mobject.py:710,828,1026,1152`、雪山、征服调用）、生存模式 `monsteragent.py:5216,5259`、`survivormonsterctrl.py:1094` | `GetMonsterConfig` 查不到 -> `None.m_Shape` | 模板登记进缓存（上文），游戏自己的取法都取到私有模板 |
| 会崩（A4） | `flawcon.GetFlawMaxCount` 直接下标（`:688-695`） | 只进范围名单、没有参数行时 KeyError | 破绽两张表同写或都不写（`_monsterkind.resolve_flaw`） |
| 规则按种类（B） | 破绽、属性分类、客户端 `monsterflawdata` | 查不到走缺省 | 属性分类按档位自动登记；破绽由作者声明（上文） |
| 不处理（B） | 无尽 / 重组初始被动（`endlesselement.py:309-310`）、房间挑战"替换成目标怪"的战力系数（`cl_roomchallenge/mobject.py:1363` -> `GetMonsterPower`，不在池里算 0）、客户端 `monsterconfig_16`（只用于预载，取不到判空） | — | 自己的号不进池，同现状（第 6 节第 4 阶段的事） |
| 不命中正是新种类该有的（C） | 成就 / 赛季任务 / 新解锁进度 / 遗物与被动"目标是不是某种怪"（`cl_evcon/__init__.py:863-889`，87 行调用，名单里共 35 个原版种类号）、`g_DataSIDToMonsterClass`（`cl_monster/__init__.py:27-28`）、怪物遗物的限定 / 排除、`m_AssignMonsterType`、Boss 遗物限定（`regrouprelicelement.py:206-221`）、眩晕 / 嘲讽换行为树 `dTree[ds]`（`cl_action/__init__.py:1721,1768`）、仆从仇恨（`servantagent.py:1376-1382`）、写死原版种类的被动 / 状态（`p4205`、`p1904`、`st33712`、`customaction` 等） | 不命中，走缺省 / 按 `FightType` | 不处理；runtime `test_monster_kind.py` 用照抄的 `CheckTargetPointBaseMonster(s)` 证明骨架 / base 是名单里的荒漠泰坦时 mod 怪物的击杀不推进成就 1016 / 赛季任务 1044 形的计数 |
| 存档（3.3） | `warreport.py:487,532` 的 `KillMonster / UnlockMonster`、`cl_progressunlock/trigger.py:55` | 键会是自己的号 | 现有按 SID 的过滤照样在记账前跳过（`_savefilter.py`），不写成任何号；`UnlockMonster` 那条必须保留（否则自己的号会作为键写进 SC 存档的 `KMI`） |

按 **SID** 判断的（不随种类号走）：
- `CWarData.m_MonsterExcludePassive[SID]`：`base=` 变体登记时把 base 那一项的值抄到自己的 SID 下。
- `CWarData.m_MonsterData[SID]`：登记。
- SC 的 `KillBossDetail`（`warresultcon.py:1039`，存为 `KBD`）：**过滤 mod SID**。
- `KillMonsterSIDAndSuper`（`warreport.py:491`）只在权威服务器模式下写，单机不走。
- 教程引导里按 SID 的击杀计数（`SC/guide/g1014.py`）、房间挑战数据的怪物 SID：只认原版 SID，mod 怪物不参与。

**不进**的：
- `m_BaseMonsterMap[种类号]`：线路没写 `MonsterSID` 时取该种类的**第一项**（`linenewmonsterctrl.py:234`、`cl_wardata/__init__.py:358`）；自己的种类号不进，原版的也不加。
- `g_RoundMonsterConfig`（随机刷怪池）、预载列表 `lstMonsterCategory`（`dn_cl_scene.py:55-57`，2 字节）：自己的号不进（客户端是否按无符号解包没查清，第 6 节第 4 阶段前要核实）。

**怎么让新怪出现在关卡里**：线路 `monsterspawn` 的区域里，`AssignSID` 写原版 BaseSID（必须在该周目 / 幕的刷怪池里，`linenewmonsterctrl.py:165`），
`CustomAI[<BaseSID>].MonsterSID` 写新怪的 SID（`:169`、`:231`）。真正创建的是 `MonsterSID`，它的种类号与 BaseSID 无关（BaseSID 只是池里的位置）。

## 客户端表（加载器，`ClientTables.cs`）

行类型：`DataHelper.monsterdataclass`，`TableData.monsterdata_3001 / 3004 / 3008 / 3011 / 3020` 五张表的 `GetData / GetNormalData / GetPressData`
返回同一种 `Dictionary<int, monsterdataclass>`（每次取表都是新字典，所以和武器一样在取表函数返回时补行）。

| 表（键） | 行为 |
|---|---|
| `monsterdata_<模式>`（SID） | 克隆 base 行（骨架写法克隆骨架的行；该模式表里没有就不补），改 `Name`；`shape` 非空时改 `ModelID`；**`DataSID` = sid**（与逻辑层同值）；`KillLineUpLimit / ImmuneKill` = 声明的破绽，没声明 0 / 0（克隆来的行上可能有 `GetFlawData` 按原版种类抄过的值，不沿用）；`FightType` 的档位位 = `tier`（`MonsterFlags.ApplyTier`，没写不改）。骨架写法另改：`SkillLst` = 招式技能、`Prop[*].MoveSpeed` = `attrs.MoveSpeed`（Prop 深拷贝） |
| `monsterflawdata`（键 = 种类号） | 声明了破绽的补自己号（= sid）的一行：无参构造，`KillLineUpLimit` = `flaw.max_kill_line`、`ImmuneKill` = `flaw.execute_immune`（`ClientTables.InjectMonsterFlaw`，日志 `GFDIAG monster flaw-row sid=…`）；没声明的不补。客户端读种类号的只有 `MonsterInfoData.GetFlawData`（按行的 `DataSID` 查这张表，查不到跳过，调研 3.1） |
| `monsterconfig_16`（键 = 种类号） | 不补：只用于预载列表（自己的号不进），取不到判空（调研 B4） |

名字按当前语言挑文本（与武器一致，`Pick`）。`client.json` 的 monsters 项是 `{sid, data_sid, base, name, shape, model, skeleton, skills, move_speed, tier, scale, flaw}`
（`skeleton / skills / move_speed / scale` 只有骨架写法有值，变体是 `null` / `[]`）。`data_sid` 恒等于 `sid`（加载器扫描核对）；`tier` 是档位名或 `null`（随克隆来的行）；
`flaw` 是 `{max_kill_line, execute_immune}` 或 `null`（SDK 按档位缺省算好，与逻辑层同一份声明）。这三项是加载器 0.10.0 起的（功能表），0.10.0 以前的产物没有它们、有 `elite`（true / false / null），
新加载器照旧读（`elite` 读成 `tier`，`DataSID` 照样写 sid——新运行时的种类号就是 sid，两层一致；不补破绽行，与运行时不登记破绽一致）。
`shape` 是模型号：声明了 `model` 的怪物是 `sid + 10000`（自己的模型号），否则由 SDK 从 `Config.m_Shape` 的字面量读出，读不到就是 null，加载器沿用 base 行的模型号。
`model` 是与武器同结构的模型项（`motion`、`materials`、`meshes`、可选 `nodes` / `bundle`；怪物的 `icon` 恒为 null），没有就是 null。

## 全新种类（`@monster(skeleton=...)`）：模板与属性的事实

作者接口、AI 生成与示例见 `monster_from_scratch.md`；这里只记表层面的事实（2026-11-29 核对）。
- 实例类从 `cl_resmgr.resdata.CMonsterData` 派生（**不**从骨架的实例类派生，免得继承 `m_ExtraPerform` 等按 SID 的配置），`m_DataSID` = 自己的 sid。
- 私有模板从 `monsterconfigdata.CMonsterData`（`GetMonsterConfig` 返回的类的基类）派生；这个基类没有 `m_BanPF / m_ExtraAIArgs` 等，`InitBaseData` 抄的
  `TEMPLATE_ATTRS` 全部显式给出。`m_AttackCost` 不在 `InitBaseData` 抄的列表里：生存模式按种类号读模板的（`monsteragent.py:5216`），私有模板抄骨架模板的值，登记在自己的号下。
- `m_BanPF` 是**超级化（词条）黑名单**：`monsterspelement.py:162`、`survivormonstersupermgr.py:140` 从候选词条里 `pop` 掉它列的号（征服模式 `conquerchallengemgr.py:259`
  还会往里加），与技能无关；骨架写法抄骨架的。
- 属性：怪物的属性名集合是 `cl_formula.g_MonsterAttr`（26 个，`cl_formula.py:414`；`:449` 给 `WARRIOR_MONSTER`）。原版行不一定写全（21821 荒漠泰坦没写 `CrazyEff`、
  多写了不在集合里的 `AdsorbDis / SaveTime`），骨架写法的 `m_BaseAttrInfo` = 骨架第一个周目 + 集合里缺的键补 0 + `attrs`。`InitMonsterData` 选属性表（`resdata.py:130-147`）：
  无尽模式且有 `m_EndlessAttr` 时整张代替；否则取当前周目的 `m_BaseAttrInfo`（没有就取最大的周目）；妖化（`'Demon'`）时叠 `m_DemonAttr[0]`（无尽为 `[1]`）并**强制精英位**（`:150`）。
  骨架写法里声明的 `attrs` 在三张表里都是最终值。原版的 `HPMax / Att` 多是按等级的公式（lambda），SDK 的 `attrs` 只收数字：不写就沿用骨架的公式。
- 不进 `m_BaseMonsterMap`；种类模板登记在自己的号下（上文）；PFAI 进 `cl_betree.pfai.g_PFAIModule[390000 + sid - 40000]`，阶段 / 体型被动 35000–37999。

## 自带模型（模型号、表与加载）

作者写 `@monster(sid=40011, base=21013, model="assets/grunt")`，`gfmod export monster 2101 -o assets/grunt` 导出模板模型；设计与依据见下。
`model.json` 不写 `motion` 的是**从零的模型**（加载器 0.9.0），见本节末「从零的模型」；下面到那里之前说的都是写了 `motion` 的模板模型。

**外观链**（2026-11-28 对 `GameAssembly.dll` 的 `client_calls.py` 与 `modeldata` 导出表的确认）：
`monsterdata_<模式>[SID].ModelID` -> `modeldata[ModelID]`（`ModelFile` / `GalleryModelFile` / `DeadModelFile` / `RagdollModelFile` /
`UnbalanceRagdollModelFile` 是完整预制体路径，655 行）-> `NewPlayerObject.CreateModel` -> `ObjectPoolManager.CreateGameObjectByPrefab`
-> `ObjectPoolManager.GetObjectFromCacheByPath`（按路径查对象池）-> `Game.Utility.CreateGameObjectByPrefab` -> `DYResourceManager.Load`，
实例名取路径的最后一段（`Path.GetFileName`）。其余入口：`ObjectPoolManager.InitPool` -> `Load`；`CreateObjectAsync` -> `CreateObjectAsyncRight`；
`SkillHitCreateObjectAsync` -> `CreateObjectAsyncRight`；`CreateHitEffectByPrefab_PR` -> `CreateObjectAsync`；`PreCreateModelAndEffect`（含
`Monsters/Common` 的路径才预载）-> `PreloadByPath` -> `InitPool`。`Looks.cs` 已 patch 的 `Load` / `CreateGameObject` / `CreateObjectAsync` /
`CreateObjectAsyncRight` / `IsAssetExists` / `LoadAsync` / `CanAsyncLoad` 覆盖全部这些入口；`CheckAsyncPool` 只查异步池里有没有该路径（mod 路径没有，
自然走到 `Load`）。**对象池按路径缓存**，mod 路径（`.../Common/50011/50011`）与模板路径（`.../Common/2101/2101`）是不同的键，互不干扰；
`Load` 返回的是加载器做的副本（`Looks.Template` 按请求路径缓存）。

**模型号**：`sid + 10000`（SID 40010–49999 -> 50010–59999），固定映射，作者不用也不能自己填。选它而不是让作者在 `model.json` 里写，是因为：
SID 本来就全局唯一（SDK / 运行时 / 加载器都查），模型号自然不会撞，也就不需要再做一套"登记 / 查重"；作者写错的机会为零。取值约束：
网络里模型号 2 字节（<= 65535）；`modeldata` 与 `cl_modeldefine.g_ModelDefine` 都是同一批 655 个键，最大 7065（`cl_modeldata` 里的 `MODEL_TYPE_*`
是 0–11 的碰撞体种类，不是模型号）；逻辑层没有任何按 `m_Shape` 的数值范围判断（`grep -rnE "(Shape|ModelID) *[<>]=? *[0-9]+"` 无结果），
武器的 1001–1999 用 `WeaponDefine.IsWeapon` 判断，与怪物无关。运行时（`_monster.py`）、SDK（`build.py` 的 `MONSTER_MODEL_OFFSET`）、加载器（`ModScanner.MonsterModelOffset`，
校验 client.json 里的模型号恰为 SID + 10000）三处同值，运行时还会拒绝"游戏已占用的模型号"。

**逻辑层**：`m_Shape = 模型号` 写在私有模板上（`base=` 的私有模板是 base 模板的子类，登记在自己的种类号下，游戏的 `InitBaseData` 按种类号取到它）；`model` 与 `Config.m_Shape` 同时写会报错。按模型号取数据的逻辑层表只有
`cl_modeldefine.g_ModelDefine`（碰撞胶囊 `Physx`、寻路 `NavMesh`、`Jump`、`Thump`、`Dodge`、`FixedTopHeight`、`Box`；`grep GetModelDefine` 在 `cl_warrior`、
`cl_monster`、`cl_movectrl` 的各种 ctrl、`cl_action`、`cl_betree` 等 50 余处，其中没有的模型号返回 None 会直接解包失败；`IsValidModelShape` 用于技能改形态），
登记时把新模型号写成 `motion` 模型号那一项的深拷贝，`model.json` 的 `body` 写了的项换成作者的值（`_monster.model_define`；`_tables.set_item`，走事务，幂等，出错整轮还原）。`model.json` 的 `motion` 决定沿用谁的定义，
读取发生在建类阶段（`_read_motion`，读 mod 目录里的 `model.json`），所以也决定碰撞胶囊与客户端骨架一致。`cl_modeldata` 按碰撞体种类取，不涉及。
`monsterflawdata`（破绽）、`monsterconfig_16` 按种类号取，见上「客户端表」；`replacemodeldata` 只有 6 行（活动 / 皮肤换模型）、按它们自己的模型号，
不涉及新模型。`monsterconfig_16[DataSID].Shape` 是预载用的，只预载原模型；mod 模型在第一次出现时才加载（可能有一次卡顿，不影响正确性）。

**客户端 modeldata 补行**（`ClientTables.InjectModelData`，`TableData.modeldata` 的 `GetData / GetNormalData / GetPressData`）：键 = 模型号，克隆 `motion` 的行，
各预制体路径字段（`ModelFile`、`TeamModelFile`、`GalleryModelFile`、`HandModelFile`、`HandSkinModelFile`、`DeadModelFile`、`RagdollModelFile`、
`UnbalanceRagdollModelFile`）里的目录编号换成模型号（`.../Common/2101/2101_Ragdoll` -> `.../Common/50011/50011_Ragdoll`，见 `ModelPaths.cs`），
其余字段（半径 / 高度、音效、死亡方式 `DieInfo`、特效）沿用模板；`model.json` 写了 `body` / `client` 时在路径改写之后覆盖自己这一行（`ClientTables.ApplyModelRow`，日志 `GFDIAG monster model-row`）：
`body.physx` → `ModelRadius / ModelHight`、`body.fixed_top_height` → `FixedTopHight`、`body.jump` 的三个时间 → `JumpInfo[0]`（原版 191 行怪物这三项与逻辑层逐行相等，所以作者只写一处），
`client.die_type / delay_die / delay_destroy` → `DieInfo[0]`，`client.model_metal` → `ModelMetal`，`client.disappear_effect_pos` → `DisappearEffectPos`，`client.ragdoll: false` → `RagdollModelFile / UnbalanceRagdollModelFile` 写空串。
`JumpInfo / DieInfo` 是克隆来的行与 motion 行共享的字典：改时换成新字典（原版 655 行都只有键 0）。键与值域只在 `sdk/gfmod_sdk/monstermodel.py`（SDK 构建期、加载器扫描 `MonsterModelSpec` 都按它校验）。路径形式约定为 `<...>/<编号>/<编号><后缀>`（655 行里 ModelFile 符合的占多数，2101 的 5 个预制体都符合）；
ModelFile 不符合时不换（该怪物显示模板模型并在日志里警告），其它字段的编号与 ModelFile 的不同时（如 3421 的 ragdoll 取自 3001）也保持原路径并警告。
`monsterdata_<模式>` 行的 `ModelID` 改成模型号（原有逻辑）。

**加载器**：`Looks.cs` 的机制泛化为"自己的路径片段 -> 模板的路径片段"对照表（`Look.Aliases`）：武器是 `/Weapons/<自己>/<自己>` -> `/Weapons/<模板>/<模板>`，
怪物是 `/<模型号>/<模型号>` -> `/<目录编号>/<目录编号>`；其余（取模板预制体、副本、换贴图 / 网格 / 动画 / 节点、异步实例的补做）两者共用。
副本与实例的名字取请求路径的最后一段，所以怪物根节点叫 `50011` / `50011_Ragdoll`（与"根节点名 = 模型号"的约定一致）。预制体键（`2101_Ragdoll`）由路径换回模板后的最后一段得出，
网格键 `名字@预制体名` 与之对应。怪物的子节点**不**改名（原版 2101 根下的子节点是 `ShowShield`、`All_Root`、`move`… 都不带模型号前缀，没有证据表明游戏按模型号找怪物的子节点）。

**ragdoll 等附属预制体**：模型目录的贴图按"材质名 + 贴图槽"、网格按"网格名"跨预制体生效，2101 的实测结果：`2101`、`2101_model`、`2101_Slay_Ragdoll`、`2101_Unbalance_Ragdoll`
共用同一张蒙皮身体网格 `monster_body_2002_11`（一个键覆盖四个预制体）；`2101_Ragdoll`（碎尸）用的是另一套按碎块切开的静态网格（键 `monster_body_2002_NN` 与
`monster_body_2002_NN@2101_Ragdoll`），各有各的键；`_MainTex` 在 8 个材质（`2101`、`2101_model`、`2101_die`、`2101_slay`、`2101_shield*`）里指向同两张贴图文件，改文件即全部生效。

### 从零的模型（`model.json` 不写 `motion`，加载器 0.9.0）

不借任何原版怪物的模型（调研 `research/monster_custom_model.md` 第 7 节第 2 阶段）。规格只在 `sdk/gfmod_sdk/monstermodel.py`（角色、路径、必填 / 不适用的键，导出到 `Spec.MonsterModel`）。

- **产物**：`client.json` 的 `model` 是 `{"motion": null, "bundle": {"file", "roles": {角色: 包里的预制体名}, 材质声明…}, "body", "client"}`；`materials / meshes` 为空，没有 `bundle.prefabs / animations`。
  `bundle.roles` 与写了 `motion` 时的 `bundle.prefabs`（模板预制体名 -> 包里的名字）分开，功能表据它要求加载器 0.9.0（旧加载器先查 `min_loader`，状态"需要加载器 ≥ 0.9.0"）。
- **路径**：角色 `body` / `gallery` / `dead` / `slay` / `unbalance` -> `Res/Characters/Monsters/Common/<模型号>/<模型号>` + `""` / `_model` / `_Ragdoll` / `_Slay_Ragdoll` / `_Unbalance_Ragdoll`
  （照原版命名；`Monsters/Common` 让 `ModelData.PreCreateModelAndEffect` 的预载也走得到）。没给的角色那一字段写空串，`TeamModelFile / HandModelFile / HandSkinModelFile` 一律空串。
- **modeldata 行**（`MonsterScratch.NewModelRow`，键 = 模型号）：无参构造整行，不克隆原版行；`Name` = 怪物名，`Desc / Path` 空串；路径按上一条；
  本体音效与出生 / 行走 / 消散特效置空（`DisappearSound / MovementSound` 与 `SoundEffectInfo[0]` 的六项空串，`BornEffectID / WalkEffectID / DisappearEffectID` 0——原版 191 行怪物里分别有 32 / 38 / 178 / 75 / 176 / 15 行这样配；
  `AddDisappearEffect` 0x181903e04 遇 0 直接返回、`PreloadByPath` 0x1809f8810 跳过空路径）；`AdsorbRange` 1 / `RagdollTime` 2 / `Showable` 1 / `IconID` 0 / `BornBehaviorID` 0（依据与"读者没确认"的标注在 `loader/MonsterModelSpec.cs`）；
  然后与模板模型同一个 `ApplyModelRow` 写 `body`（半径 / 高 / 头顶高度 / `JumpInfo[0]`）与 `client`（`DieInfo[0]`、`ModelMetal`）。从零写法里 `body` 六项、`die_type / delay_die / delay_destroy` 必填，
  `ragdoll / disappear_effect_pos` 不适用，`die_type` 1 / 2 要 `dead` 角色（SDK 构建期与加载器扫描 `MonsterModelSpec.Check` 同一组规则）。日志 `GFDIAG monster-scratch model-row …`、`GFDIAG monster model-row … motion=none(scratch)`。
- **资源**（`MonsterAssets`，入口拦截复用 `ModResources`，与从零英雄 / mod 地图同一处）：请求路径按上面的约定认出（大小写、`.prefab`、`Assets/` 前缀同英雄，`ModelPaths.NormalizeRequest`），
  直接交出资源包里那个角色的预制体副本（名字 = 路径最后一段，材质经 `ModMaterials`，坏掉的换成 `M1/Character`），不载入任何原版模板。怪物的创建入口逐个核对（旧版 IDA 库的调用序列，`dev/client_calls.py`）：
  - 本体 `NewPlayerObject.CreateModel` -> `ObjectPoolManager.CreateGameObjectByPrefab` -> `GetObjectFromCacheByPath`（`CheckAsyncPool` 只查异步池）-> `Game.Utility.CreateGameObjectByPrefab` -> `DYResourceManager.Load`：已被 `ModResources` 的 `Load` 覆盖；
  - 死亡 / 斩杀 / 失衡 `OCRagdollNormal.AddRagdoll`、`OCRagdollBreak.CreateBrokenRagdoll`、`OCRagdollBase.CreateNoColRagdoll` -> `ObjectPoolManager.CreateGameObjectByPrefab_PR` -> `GetObjectFromCacheByPath` -> `Load`：同上；
  - 预载 `ModelData.PreCreateModelAndEffect` -> `PreloadByPath` -> `ObjectPoolManager.InitPool` -> `Load`：同上；进局预载 `LoadAsyncObjectList`：`ModResources.Preload` 放进 `gameObjectPool`；
  - 异步 `ObjectPoolManager.CreateObjectAsync` / `SkillHitCreateObjectAsync` -> `CreateObjectAsyncRight`：先放进 `gameObjectPool[路径]`；`CreateObjectAsync`、`LoadAsync`、`CreateGameObject`、`IsAssetExists`：直接交出；
    `CanAsyncLoad` 只被 `CreateObjectAsync(Right)` 调用（那两个入口已先处理）。
  - 对象池按预制体对象建池、按路径缓存：副本整局常驻（同一个对象），同一局多只与死亡回收再刷复用同一个池；mod 路径与原版路径是不同的键。**这些都只离线核对，没实机。**
- **逻辑层**：`g_ModelDefine[模型号]` 整项由 `body` 生成（`_monster.model_define(None, body)`），不深拷贝任何原版项；`body` 不全在建类阶段就报错（不写表）。
- **种类号**：与写了 `motion` 的一样是自己的 sid（加载器 0.10.0，上文「编号规则与种类号」）；按种类的规则按档位登记，破绽由作者声明。

## 存档过滤（`_savefilter.py`）

- SC 的 `container.warresultcon.CPlayerInfo.AddKillBossDetail`（按 SID，`warresultcon.py:1039`）：传下去的是去掉 mod SID 的副本，原战报不动。
- 按种类号记的击杀统计 `KillMonster`、图鉴 / 解锁进度的 `UnlockMonster`、`cl_progressunlock` 的击杀进度：mod 怪物（按 SID 认；种类号就是 sid）在逻辑层记账**之前**跳过
  （`CWarReportElement.OnKill` / `RecordKillMonsterInfo`、`CKillTrigger.OnKill` 的包装）：mod 内容一律不进长期存档，也不换成任何原版号。`UnlockMonster` 那条必须保留，
  否则自己的号会作为键写进 SC 存档的 `KMI`（`unlockprogresscon.py:43,201-216`），卸载 mod 后留下没有出处的键。
- 不带怪物 ID 的通用计数（总击杀、精英击杀、Boss 击杀数）照常计入；按档位位（Boss / 精英）判断的成就 / 赛季任务同样计入（不看种类号）。
- 成就、赛季任务、`cl_newunlockprogress`（如 `u16015` 的 `CheckTargetPointBaseMonster(…, 2003)`）按种类号的判断：名单里只有原版种类号，mod 怪物的号自然不命中，不需要拦（调研 0.3）。
- 种类号不进任何网络包，局内存档点不含种类号（`flawcon.Save` 返回 `{}`，`flawcon.py:70-71`）；没有新增写入点（调研 3.3）。

## 运行时行为

- 一轮 `apply()` 分两步：先对全部怪物 / 关卡声明做校验并建出类（`_apply.prepare`，不写任何表），之后才写表；写表阶段的写入都记在事务里
  （`_tables.begin_journal`），中途出错整轮还原。所以任何错误都不会留下半成品。
- 幂等：写表用"复制 → 改 → 保持原类型重新绑定"，已有同值就不动；类缓存在声明里，base 的类对象变了（游戏重建过）会重建。
- 表被游戏重建后：每局创建前（`CreateLogicGame` 钩子）重新 `apply()`；按种类的配置元素在一局开始时才从配置拷贝，所以此时登记的内容都赶得上。
