# 新增怪物：编号规则与要登记的表

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）与 `decompiled_data3_full/scriptclient`（下称 SC）的阅读，2026-11-28。
只做主线战场 `w3001`（`cl_wardata.w3001.CWarData`）；其它战场（3004/3008/3011/3020 ……）有各自的 `CWarData`，本阶段不动。

## 三层结构

| 层 | 在哪 | 取法 |
|---|---|---|
| 实例层 | `CL/cl_wardata/w3001/monster.py` 的 `CMonsterData<SID>`，登记在 `CWarData.m_MonsterData[SID]`（`w3001/__init__.py:527`，普通 dict） | `CWarData.GetMonsterData(sid)`（`cl_wardata/__init__.py:82`）每次返回前调 `InitBaseData()` |
| 模板层（按种类） | `CL/cl_platformdata/pc/monsterconfig/c<DataSID>.py` 的 `CMonsterData`（`m_Shape`、`m_PerformList`、`m_Betree`、`m_AIConfig` ……） | `cl_platformdata.GetMonsterConfig(ds)`（`cl_platformdata/__init__.py:339`） |
| 客户端 | `TableData.monsterdata_<模式>[SID]`（`ModelID`、`DataSID`、`SkillLst`……）等 | 见下 |

`InitBaseData`（`CL/cl_resmgr/resdata.py:194`）用实例类的 `m_DataSID` 去取模板，把 `m_Shape`、技能、行为树等抄到实例类上；
`Create` 时再把实例类的 `m_SID` / `m_DataSID` 写到怪物对象上（`resdata.py:111-113`，`m_FlawSID` 也取 `m_DataSID`）。

## 编号规则与种类（DataSID）策略

- **`DataSID = SID // 10` 只是惯例，不是规则。** 主线 `w3001` 255 个怪物里 34 个不满足（10251 的 `m_DataSID` 是 1022、21282 是 2129），
  代码里没有地方由 SID 推 DataSID（`resdata.py:112`）；多个实例 SID 共用一个 DataSID 是常态（21011/21012/21013 都是 2101）。
  **DataSID 是"怪物种类"**：游戏里按种类的规则都以 `oMonster.m_DataSID` 为键，见下面的清单。
- **策略（2026-11-28 实测后改）：新怪物永远沿用 base 的 DataSID，即 base 的"变体"。** 最初给每只新怪分配全新的 `sid // 10`，
  实测轮回模式里它认不出遗物 / 词条规则，变成普通怪——按种类的规则表太多，且其中不少是写死在各处配置里的列表，逐表同步既不完整也不可维护。
  沿用 base 的 DataSID 后，这些规则自然与 base 一致，不需要同步任何一张表。
- 作者写了嵌套类 `Config`（要改技能、行为树、AI 表、模型号）时，新怪物带一份**私有模板**：实例类覆盖三个读模板的类方法
  （`InitBaseData`、`GetCreateDelayFrame`、`GetCreateEffect`——这是 `resdata.py` 里仅有的按 `m_DataSID` 取模板的地方，`:194-217`、`:248-255`），
  模板取自私有类，不登记新的 DataSID、不进 `g_MonsterConfigModule` 缓存。作者不能在类体里改 `m_DataSID`。
- SID 区间：现有实例 SID 最大 39992；SID 在网络里 4 字节（`CL/cs_propdata.py:264` 的 `MONSTER_PROP_INIT`）。**选 40010–49999**，只要求 SID 不冲突
  （SDK、运行时、加载器都校验）。`sid // 10` 相同没有关系。

## 按 DataSID 判断的位置清单与处理

全量过了 `grep -rn "m_DataSID"`（CL 与 SC）。都因沿用 base 的 DataSID 而自动与 base 一致，除非特别说明：

| 位置 | 用法 | 处理 |
|---|---|---|
| `cl_warmgr/monsterrelicelement.py:721-745` `CheckMonsterUseRelic` | 怪物遗物 / 词条的限定与排除按 DataSID 列表 | 自动一致（实测的问题就在这里） |
| `monsterrelicelement.py:820` `m_AssignMonsterType[DataSID]`（来自 `wm3001.CMonsterRelicElement.m_Config['AssignMonsterType']`，元素创建时拷贝） | 每种怪能带几个遗物 | 自动一致 |
| `cl_warmgr/regrouprelicelement.py:208`、`endlesselement.py:309`（`m_Config['MonsterInitPerform'][DataSID]`） | 特定种类的初始被动 | 自动一致 |
| `cl_monster/monsterattradjust.py:71` `g_MonsterAttrClassify` | 周目 / 幕的属性加成按分类 | 自动一致 |
| `cl_container/flawcon.py`（`m_FlawSID` = `m_DataSID`，`resdata.py:113`）与 `pc.g_MonsterFlaw`、`g_MonsterFlawRange`、`g_WeaknessFlawMonster`、`g_ShareFlawCountMonster`、`g_ImmuneExecuteMonster` | 破绽 / 弱点 | 自动一致 |
| `cl_evcon/__init__.py:874,889`、`cl_condition/con_aiperform.py:68`、`cl_action/ac_pfative.py:6212`、`pc/passive/p4205.py`、`pc/state/st32591,32600,33712.py`、`custom/*/customaction.py` | 条件 / 被动 / 状态里"目标是不是某种怪"，参数是 DataSID 列表 | 自动一致 |
| `cl_progressunlock/trigger.py:55` | 击杀解锁进度按 DataSID | 变体的击杀算在 base 种类上（可接受） |
| `cl_warmgr/warreport.py:487,532` `KillMonster` / `UnlockMonster`，SC 的 `CMonsterIllustration.UpdateWarBackData`、`CUnlockProgressContainer.LevelReport2` | 击杀统计、图鉴、解锁进度 | 变体的击杀算在 base 种类上（可接受；**不再过滤**，过滤会把 base 的击杀一起丢掉） |
| `cl_roomchallenge/mobject.py:1347-1363`、`precollect.py:80`、`cl_resmgr.GetMonsterPower`、`baselevelnode.py:169`、`survivormonsterctrl.py:59,238`、`linemonsterctrl.py` / `linenewmonsterctrl.py` 的 BaseSID | 房间挑战的怪物强度、预加载分类、生存模式 AI 配置 | 自动一致；预加载发的是 DataSID（`dn_cl_scene.py:55`），沿用 base 的所以客户端有现成的 `monsterconfig_16` 行 |
| `cl_monster/__init__.py:27` `g_DataSIDToMonsterClass` | 特殊怪物类（火龙、海怪分身、石碑） | 自动一致 |
| `cl_betree/monsteragent.py:5216,5259` `GetMonsterConfig(oOwner.m_DataSID).m_AttackCost` | 生存模式攻击消耗 | **按 base 的模板取**（带 `Config` 的怪物改了 `m_AttackCost` 在这里不生效；其余属性都经 `InitBaseData` 生效） |
| `cl_evact/__init__.py:5651`、`survivormonsterctrl.py:1094` `GetMonsterConfig(DataSID)` | 按 DataSID 查模板的事件 / 生存模式 | 按 base 的模板 |
| `cl_container/gardenercon.py:540`、`cl_summon/windsummon.py:52`、`cl_warmgr/firedragonelement.py:104` | 写死 DataSID 的特定 boss 逻辑 | 变体 base 若是这些 boss 则一致 |

按 **SID** 判断的（不随 DataSID 走）：
- `CWarData.m_MonsterExcludePassive[SID]`：登记时复制 base 的一份到新 SID。
- `CWarData.m_MonsterData[SID]`：登记。
- SC 的 `KillBossDetail`（`warresultcon.py:1039`，存为 `KBD`）：**过滤 mod SID**。
- `KillMonsterSIDAndSuper`（`warreport.py:491`）只在权威服务器模式下写，单机不走。
- 教程引导里按 SID 的击杀计数（`SC/guide/g1014.py`）、房间挑战数据的怪物 SID：只认原版 SID，mod 怪物不参与。

**不进**的：
- `m_BaseMonsterMap[DataSID]`：线路没写 `MonsterSID` 时取该种类的**第一项**（`linenewmonsterctrl.py:234`、`cl_wardata/__init__.py:358`）。变体进去会改变原版关卡刷什么怪，所以不登记。
- `g_RoundMonsterConfig`（随机刷怪池）：按 DataSID 当 BaseSID，变体沿用 base 的 DataSID，所以 base 在池里的地方变体也"合法"，但不会被随机选中（池里存的是 DataSID，选中后按线路或 `m_BaseMonsterMap` 取 SID）。

**怎么让新怪出现在关卡里**：线路 `monsterspawn` 的区域里，`AssignSID` 写原版 BaseSID（必须在该周目 / 幕的刷怪池里，`linenewmonsterctrl.py:165`），
`CustomAI[<BaseSID>].MonsterSID` 写新怪的 SID（`:169`、`:231`）。真正创建的是 `MonsterSID`。BaseSID 沿用 base 的 DataSID 就是现成的那个。

## 客户端表（加载器，`ClientTables.cs`）

行类型：`DataHelper.monsterdataclass`，`TableData.monsterdata_3001 / 3004 / 3008 / 3011 / 3020` 五张表的 `GetData / GetNormalData / GetPressData`
返回同一种 `Dictionary<int, monsterdataclass>`（每次取表都是新字典，所以和武器一样在取表函数返回时补行）。

| 表（键） | 行为 |
|---|---|
| `monsterdata_<模式>`（SID） | 克隆 base 行（该模式表里没有 base 就不补），改 `Name`；`shape` 非空时改 `ModelID`。`DataSID` 字段沿用 base 的 |
| `monsterconfig_16`、`monsterflawdata`（按 DataSID） | **不补行**：DataSID 沿用 base 的，已有现成的行 |

名字按当前语言挑文本（与武器一致，`Pick`）。`client.json` 的 monsters 项是 `{sid, base, name, shape}`；没有 `data_sid` 字段（永远是 base 的）。
`shape` 由 SDK 从 `Config.m_Shape` 的字面量读出，读不到就是 null，加载器沿用 base 行的模型号。模型号目前只能指向现有模型；自带模型留到后续。

## 存档过滤（`_savefilter.py`）

只剩 SC 的 `container.warresultcon.CPlayerInfo.AddKillBossDetail`（按 SID，`warresultcon.py:1039`）：传下去的是去掉 mod SID 的副本，原战报不动。
击杀统计 / 图鉴 / 解锁进度按 DataSID 记，变体的击杀算在 base 种类上——它就是那种怪的变体。不带怪物 ID 的通用计数（总击杀、精英击杀）同样照常计入。

## 运行时行为

- 一轮 `apply()` 分两步：先对全部怪物 / 关卡声明做校验并建出类（`_apply.prepare`，不写任何表），之后才写表；写表阶段的写入都记在事务里
  （`_tables.begin_journal`），中途出错整轮还原。所以任何错误都不会留下半成品。
- 幂等：写表用"复制 → 改 → 保持原类型重新绑定"，已有同值就不动；类缓存在声明里，base 的类对象变了（游戏重建过）会重建。
- 表被游戏重建后：每局创建前（`CreateLogicGame` 钩子）重新 `apply()`；按种类的配置元素在一局开始时才从配置拷贝，所以此时登记的内容都赶得上。
