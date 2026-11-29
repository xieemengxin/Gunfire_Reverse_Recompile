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
- 作者写了嵌套类 `Config`（要改技能、行为树、AI 表；自带模型用 `model`，见下）或声明了 `model` 时，新怪物带一份**私有模板**：实例类覆盖三个读模板的类方法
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
| `cl_progressunlock/trigger.py:55` | 击杀解锁进度按 DataSID | **mod 怪物跳过**：包 `CKillTrigger.OnKill`，按被杀者的 SID 认出 mod 怪物就不进按 DataSID 的匹配（不算成 base 那一种） |
| `cl_warmgr/warreport.py:487,532` `KillMonster` / `UnlockMonster`，下游 SC 的 `CMonsterIllustration.UpdateWarBackData`（图鉴）、`CUnlockProgressContainer.LevelReport2`（按种类的击杀方式统计） | 击杀统计、图鉴、解锁进度 | **mod 怪物在记账前跳过**：包 `CWarReportElement.OnKill`，被杀的是 mod 怪物（按 SID）时 `SummaryLevelInfo` 不记 `KillMonster`；包 `RecordKillMonsterInfo` 不记 `UnlockMonster`。到了 SC 只剩 DataSID、分不出来，所以必须在逻辑层拦 |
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
| `monsterdata_<模式>`（SID） | 克隆 base 行（骨架写法克隆骨架的行；该模式表里没有就不补），改 `Name`；`shape` 非空时改 `ModelID`。`DataSID` 字段沿用 base / 骨架的。骨架写法另改：`SkillLst` = 招式技能、`Prop[*].MoveSpeed` = `attrs.MoveSpeed`（Prop 深拷贝）、`FightType` 的普通 / 精英档位位（`elite`） |
| `monsterconfig_16`、`monsterflawdata`（按 DataSID） | **不补行**：DataSID 沿用 base / 骨架的，已有现成的行 |

名字按当前语言挑文本（与武器一致，`Pick`）。`client.json` 的 monsters 项是 `{sid, base, name, shape, model, skeleton, skills, move_speed, elite, scale}`
（后五项只有骨架写法有值，变体是 `null` / `[]`，加载器照旧）；没有 `data_sid` 字段（永远是 base / 骨架的）。
`shape` 是模型号：声明了 `model` 的怪物是 `sid + 10000`（自己的模型号），否则由 SDK 从 `Config.m_Shape` 的字面量读出，读不到就是 null，加载器沿用 base 行的模型号。
`model` 是与武器同结构的模型项（`motion`、`materials`、`meshes`、可选 `nodes` / `bundle`；怪物的 `icon` 恒为 null），没有就是 null。

## 全新种类（`@monster(skeleton=...)`）：模板与属性的事实

作者接口、AI 生成与示例见 `monster_from_scratch.md`；这里只记表层面的事实（2026-11-29 核对）。
- 实例类从 `cl_resmgr.resdata.CMonsterData` 派生（**不**从骨架的实例类派生，免得继承 `m_ExtraPerform` 等按 SID 的配置），`m_DataSID` = 骨架的。
- 私有模板从 `monsterconfigdata.CMonsterData`（`GetMonsterConfig` 返回的类的基类）派生；这个基类没有 `m_BanPF / m_ExtraAIArgs` 等，`InitBaseData` 抄的
  `TEMPLATE_ATTRS` 全部显式给出。`m_AttackCost` 不在 `InitBaseData` 抄的列表里：生存模式按 DataSID 读骨架模板的（`monsteragent.py:5216`）。
- `m_BanPF` 是**超级化（词条）黑名单**：`monsterspelement.py:162`、`survivormonstersupermgr.py:140` 从候选词条里 `pop` 掉它列的号（征服模式 `conquerchallengemgr.py:259`
  还会往里加），与技能无关；骨架写法抄骨架的。
- 属性：怪物的属性名集合是 `cl_formula.g_MonsterAttr`（26 个，`cl_formula.py:414`；`:449` 给 `WARRIOR_MONSTER`）。原版行不一定写全（21821 荒漠泰坦没写 `CrazyEff`、
  多写了不在集合里的 `AdsorbDis / SaveTime`），骨架写法的 `m_BaseAttrInfo` = 骨架第一个周目 + 集合里缺的键补 0 + `attrs`。`InitMonsterData` 选属性表（`resdata.py:130-147`）：
  无尽模式且有 `m_EndlessAttr` 时整张代替；否则取当前周目的 `m_BaseAttrInfo`（没有就取最大的周目）；妖化（`'Demon'`）时叠 `m_DemonAttr[0]`（无尽为 `[1]`）并**强制精英位**（`:150`）。
  骨架写法里声明的 `attrs` 在三张表里都是最终值。原版的 `HPMax / Att` 多是按等级的公式（lambda），SDK 的 `attrs` 只收数字：不写就沿用骨架的公式。
- 不进 `m_BaseMonsterMap`、不登记新的 DataSID；PFAI 进 `cl_betree.pfai.g_PFAIModule[390000 + sid - 40000]`，阶段 / 体型被动 35000–37999。

## 自带模型（模型号、表与加载）

作者写 `@monster(sid=40011, base=21013, model="assets/grunt")`，`gfmod export monster 2101 -o assets/grunt` 导出模板模型；设计与依据：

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

**逻辑层**：`m_Shape = 模型号` 走私有模板——有 `model` 时即使没写 `Config` 也会建 `type('CMonsterData', (base 模板,), {'m_Shape': 模型号})`，实例类覆盖
`InitBaseData` 等三个读模板的方法（与带 `Config` 的怪物同一条路）；`model` 与 `Config.m_Shape` 同时写会报错。按模型号取数据的逻辑层表只有
`cl_modeldefine.g_ModelDefine`（碰撞胶囊 `Physx`、寻路 `NavMesh`、`Jump`、`Thump`、`Dodge`、`FixedTopHeight`、`Box`；`grep GetModelDefine` 在 `cl_warrior`、
`cl_monster`、`cl_movectrl` 的各种 ctrl、`cl_action`、`cl_betree` 等 50 余处，其中没有的模型号返回 None 会直接解包失败；`IsValidModelShape` 用于技能改形态），
登记时把新模型号写成 `motion` 模型号那一项的深拷贝（`_tables.set_item`，走事务，幂等，出错整轮还原）。`model.json` 的 `motion` 决定沿用谁的定义，
读取发生在建类阶段（`_read_motion`，读 mod 目录里的 `model.json`），所以也决定碰撞胶囊与客户端骨架一致。`cl_modeldata` 按碰撞体种类取，不涉及。
`monsterflawdata`（破绽）、`monsterconfig_16` 按 DataSID 取，沿用 base 的种类所以不需要补行；`replacemodeldata` 只有 6 行（活动 / 皮肤换模型）、按它们自己的模型号，
不涉及新模型。`monsterconfig_16[DataSID].Shape` 是预载用的，只预载原模型；mod 模型在第一次出现时才加载（可能有一次卡顿，不影响正确性）。

**客户端 modeldata 补行**（`ClientTables.InjectModelData`，`TableData.modeldata` 的 `GetData / GetNormalData / GetPressData`）：键 = 模型号，克隆 `motion` 的行，
各预制体路径字段（`ModelFile`、`TeamModelFile`、`GalleryModelFile`、`HandModelFile`、`HandSkinModelFile`、`DeadModelFile`、`RagdollModelFile`、
`UnbalanceRagdollModelFile`）里的目录编号换成模型号（`.../Common/2101/2101_Ragdoll` -> `.../Common/50011/50011_Ragdoll`，见 `ModelPaths.cs`），
其余字段（半径 / 高度、音效、死亡方式 `DieInfo`、特效）沿用模板。路径形式约定为 `<...>/<编号>/<编号><后缀>`（655 行里 ModelFile 符合的占多数，2101 的 5 个预制体都符合）；
ModelFile 不符合时不换（该怪物显示模板模型并在日志里警告），其它字段的编号与 ModelFile 的不同时（如 3421 的 ragdoll 取自 3001）也保持原路径并警告。
`monsterdata_<模式>` 行的 `ModelID` 改成模型号（原有逻辑）。

**加载器**：`Looks.cs` 的机制泛化为"自己的路径片段 -> 模板的路径片段"对照表（`Look.Aliases`）：武器是 `/Weapons/<自己>/<自己>` -> `/Weapons/<模板>/<模板>`，
怪物是 `/<模型号>/<模型号>` -> `/<目录编号>/<目录编号>`；其余（取模板预制体、副本、换贴图 / 网格 / 动画 / 节点、异步实例的补做）两者共用。
副本与实例的名字取请求路径的最后一段，所以怪物根节点叫 `50011` / `50011_Ragdoll`（与"根节点名 = 模型号"的约定一致）。预制体键（`2101_Ragdoll`）由路径换回模板后的最后一段得出，
网格键 `名字@预制体名` 与之对应。怪物的子节点**不**改名（原版 2101 根下的子节点是 `ShowShield`、`All_Root`、`move`… 都不带模型号前缀，没有证据表明游戏按模型号找怪物的子节点）。

**ragdoll 等附属预制体**：模型目录的贴图按"材质名 + 贴图槽"、网格按"网格名"跨预制体生效，2101 的实测结果：`2101`、`2101_model`、`2101_Slay_Ragdoll`、`2101_Unbalance_Ragdoll`
共用同一张蒙皮身体网格 `monster_body_2002_11`（一个键覆盖四个预制体）；`2101_Ragdoll`（碎尸）用的是另一套按碎块切开的静态网格（键 `monster_body_2002_NN` 与
`monster_body_2002_NN@2101_Ragdoll`），各有各的键；`_MainTex` 在 8 个材质（`2101`、`2101_model`、`2101_die`、`2101_slay`、`2101_shield*`）里指向同两张贴图文件，改文件即全部生效。

## 存档过滤（`_savefilter.py`）

- SC 的 `container.warresultcon.CPlayerInfo.AddKillBossDetail`（按 SID，`warresultcon.py:1039`）：传下去的是去掉 mod SID 的副本，原战报不动。
- 按 DataSID 记的击杀统计 `KillMonster`、图鉴 / 解锁进度的 `UnlockMonster`、`cl_progressunlock` 的击杀进度：mod 怪物（按 SID 认）在逻辑层记账**之前**跳过
  （`CWarReportElement.OnKill` / `RecordKillMonsterInfo`、`CKillTrigger.OnKill` 的包装），不算成 base / 骨架那一种怪——DataSID 是原版种类号，不能让 mod 怪物顶着它进存档。
- 不带怪物 ID 的通用计数（总击杀、精英击杀、Boss 击杀数）照常计入。
- 未处理：`cl_newunlockprogress` 里按种类的击杀条件（如 `u16015` 的 `CheckTargetPointBaseMonster(…, 2003)`）走的是与玩法共用的 `cl_evcon` 判断，这里不拦，随"mod 怪物自己的 DataSID"一起处理。

## 运行时行为

- 一轮 `apply()` 分两步：先对全部怪物 / 关卡声明做校验并建出类（`_apply.prepare`，不写任何表），之后才写表；写表阶段的写入都记在事务里
  （`_tables.begin_journal`），中途出错整轮还原。所以任何错误都不会留下半成品。
- 幂等：写表用"复制 → 改 → 保持原类型重新绑定"，已有同值就不动；类缓存在声明里，base 的类对象变了（游戏重建过）会重建。
- 表被游戏重建后：每局创建前（`CreateLogicGame` 钩子）重新 `apply()`；按种类的配置元素在一局开始时才从配置拷贝，所以此时登记的内容都赶得上。
