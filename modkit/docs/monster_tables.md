# 新增怪物：编号规则与要登记的表

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）与 `decompiled_data3_full/scriptclient`（下称 SC）的阅读，2026-11-28。
只做主线战场 `w3001`（`cl_wardata.w3001.CWarData`）；其它战场（3004/3008/3011/3020 ……）有各自的 `CWarData`，本阶段不动。

## 三层结构

| 层 | 在哪 | 取法 |
|---|---|---|
| 实例层 | `CL/cl_wardata/w3001/monster.py` 的 `CMonsterData<SID>`，登记在 `CWarData.m_MonsterData[SID]`（`w3001/__init__.py:527`，普通 dict） | `CWarData.GetMonsterData(sid)`（`cl_wardata/__init__.py:82`）每次返回前调 `InitBaseData()` |
| 模板层 | `CL/cl_platformdata/pc/monsterconfig/c<DataSID>.py` 的 `CMonsterData`（`m_Shape`、`m_PerformList`、`m_Betree`、`m_AIConfig` ……） | `cl_platformdata.GetMonsterConfig(ds)`（`cl_platformdata/__init__.py:339`） |
| 客户端 | `TableData.monsterdata_<模式>[SID]`（`ModelID`、`DataSID`、`SkillLst`……）等 | 见下 |

`InitBaseData`（`CL/cl_resmgr/resdata.py:194`）用实例类的 `m_DataSID` 去取模板，把 `m_Shape`、技能、行为树等抄到实例类上；
`Create` 时再把实例类的 `m_SID` / `m_DataSID` 写到怪物对象上（`resdata.py:111-113`，`m_FlawSID` 也取 `m_DataSID`）。

## 编号规则

- **`DataSID = SID // 10` 只是惯例，不是规则。** 全部战场的怪物实例里，主线 `w3001` 255 个中有 34 个不满足（如 10251 的 `m_DataSID` 是 1022、
  21282 是 2129），其它战场更多；代码里没有任何地方由 SID 推 DataSID（`m_DataSID` 是实例类的普通属性，`resdata.py:112`）。
  多个实例 SID 共用一个 DataSID 是常态（21011/21012/21013 都是 2101），模板按 DataSID 取，所以"改模板"会改到所有共用者。
- 现有占用：实例 SID 5 位 10221–39992（其它战场还有 4 位的 1020–3009），DataSID 1019–4000。代码里没有按 SID 数值范围做的判断
  （只有 NPC 用 `% 10000`，`cl_evcon/__init__.py:2047`）。
- 网络位宽：怪物属性包里 `SID` 4 字节、`Shape` 2 字节（`CL/cs_propdata.py:264` 的 `MONSTER_PROP_INIT`）；场景预加载列表里的 DataSID 按 2 字节发
  （`CL/cl_duonet/dn_cl_scene.py:55-57`）。
- **选定：SID 40010–49999，DataSID = SID // 10（4001–4999）。** 避开全部现有 SID / DataSID，SID 远小于 4 字节上限，DataSID 在 2 字节内。
  `40000–40009` 的 `//10` 是 4000，已被游戏占用，所以从 40010 起。**每个 mod 怪物的 `SID // 10` 必须各不相同**（模板按 DataSID 取，
  两只怪共用 DataSID 就共用模板，没法各自覆盖），SDK 与运行时都校验；加载器也校验跨 mod 的 SID 与 DataSID。
- 运行时加载时再查一遍占用：SID 不能已在 `m_MonsterData`；DataSID 不能是任何现有实例类的 `m_DataSID`，不能在 `pc.g_MonsterConfigModule`
  里，也不能已有缓存模块。

## 要写的表（P = `cl_platformdata.pc`；`IsRunPCData()` 为假时是 `mobile`）

逻辑层（`_monster.apply_monster`）：

| 表 | 写法 | 依据 |
|---|---|---|
| `CWarData.m_MonsterData` | `[sid] = 新实例类`（继承 base 的实例类） | 必需：`CreateMonster` 取 `GetMonsterData`（`cl_resmgr/__init__.py:171`） |
| `P.g_MonsterConfigModule`（只读 list） | 加入 DataSID | 必需：`ValidMonsterConfig`（`cl_platformdata/__init__.py:343`） |
| `cl_platformdata.g_MonsterConfigModule`（普通 dict，模块缓存） | `[ds] = 带 CMonsterData 的模块` | 必需：命中缓存就不再 import `c<ds>`（磁盘上没有这个模块） |
| `CWarData.m_BaseMonsterMap` | `[ds]` 里加入 sid | 线路没写 `MonsterSID` 时按 BaseSID 取怪（`linenewmonsterctrl.py:234`、`cl_wardata/__init__.py:358`） |
| `P.g_MonsterAttrClassify` | `[ds] = base 的分类` | 周目 / 幕的属性加成按分类取，缺省 0 即不加成（`cl_monster/monsterattradjust.py:71`） |
| `P.g_MonsterFlaw`（惰性建表） | `[ds] = base 的拷贝` | 破绽 / 弱点按 `m_FlawSID`（= DataSID）查（`cl_container/flawcon.py:136`）；必须先 `GetMonsterFlaw()` 建出来再加行 |
| `P.g_MonsterFlawRange`（dict：范围 → DataSID 列表）、`g_WeaknessFlawMonster`、`g_ShareFlawCountMonster`、`g_ImmuneExecuteMonster` | base 的 DataSID 在里面，就把新 DataSID 也加进同一组 | 同上，让新怪的破绽行为与 base 一致 |
| `CWarData.m_MonsterExcludePassive` | base 有就复制一份到新 SID | 按 SID 的被动排除表 |

**不需要登记**（逐张判断过）：

- `P.g_EliteMonsterInLayer`、`P.g_OtherMonster`、`CL/cl_resmgr/roundmonsterconfig.g_RoundMonsterConfig`：这些是"随机刷怪池 / 预加载池"，按 DataSID 当 BaseSID。
  新怪**不进池**——进池会让它出现在所有原版关卡的随机刷怪里。新怪靠关卡线路 JSON 显式安排（见下）。
- `P.g_MonsterRelic*`、`g_Relic2Monster`、`g_MonsterAfTag`、怪物遗物 / 词缀相关表：按 DataSID 的随机分配，新怪不参与。
- 图鉴表 `cl_monster/load.py` 的 `g_Monster2MonsterGallery` 等：按图鉴编号映射怪物 DataSID；新怪不在里面就不会进图鉴，这正是要的。
- `pc/pfai`、`pc/monsterpf`：技能选择表按 PFAI 编号，不按 SID；新怪沿用 base 的 `m_AIConfig`，要换就在 `Config` 里写。

**怎么让新怪出现在关卡里**：新线路（`monsterspawn` 的区域）里，`AssignSID` 写原版的 BaseSID（它必须在该周目 / 幕的刷怪池里，
`linenewmonsterctrl.py:165`），`CustomAI[<BaseSID>].MonsterSID` 写新怪的 SID（`:169`、`:231`）。BaseSID 只是"池里的位置"，真正创建的是 `MonsterSID`。
预加载用的也是 BaseSID（`cl_warmgr/levelline/linenewmonsterctrl.py:566-575`），所以外观沿用 base 时客户端预加载不受影响。

## 客户端表（加载器，`ClientTables.cs`）

行类型：`DataHelper.monsterdataclass`，`TableData.monsterdata_3001 / 3004 / 3008 / 3011 / 3020` 五张表的 `GetData / GetNormalData / GetPressData`
返回同一种 `Dictionary<int, monsterdataclass>`（每次取表都是新字典，所以和武器一样在取表函数返回时补行）。

| 表（键） | 行为 |
|---|---|
| `monsterdata_<模式>`（SID） | 克隆 base 行（该模式表里没有 base 就不补），改 `Name`、`DataSID`（= SID // 10）；`shape` 非空时改 `ModelID` |
| `monsterconfig_16`（DataSID） | 克隆 base 怪的 DataSID 行，改 `Name`、`Shape`：关卡预加载 / 部分 UI 按 DataSID 查 |
| `monsterflawdata`（DataSID） | 克隆 base 怪的 DataSID 行（破绽上限等） |

名字按当前语言挑文本（与武器一致，`Pick`）。`shape` 由 SDK 从 `Config.m_Shape` 的字面量读出，读不到（没改）就是 null，加载器沿用 base 行的 `ModelID`。
模型号目前只能指向现有模型（`modeldata` 里的号）；自带模型留到后续。

## 存档过滤（`_savefilter.py`）

怪物 SID / DataSID 写入长期存档的点（均在 SC 里，逻辑层战报的 `KillMonster` / `UnlockMonster` / `KillBossDetail`）：

| 写入点 | 键 | 处理 |
|---|---|---|
| `container.illustration.CMonsterIllustration.UpdateWarBackData`（`illustration.py:482`，由 `roomsub/playerop.py:471` 调） | DataSID | 去掉 mod 怪物的键 |
| `container.unlockprogresscon.CUnlockProgressContainer.LevelReport2`（`unlockprogresscon.py:201`，存为 `KMI`） | DataSID | 同上 |
| `container.warresultcon.CPlayerInfo.AddKillBossDetail`（`warresultcon.py:1039`，存为 `KBD`） | SID | 同上 |

与武器相同的做法：包一层，传下去的是去掉 mod 键的副本，原战报不动。图鉴 / 解锁进度本来就按"图鉴编号 → 原版 DataSID"映射，mod 的 DataSID 不在里面，
过滤只是双保险。**不过滤**的：不带怪物 ID 的通用计数（总击杀数、精英击杀数）——击杀 mod 怪物与击杀同类原版怪一样计入。

## 运行时行为

- 一轮 `apply()` 分两步：先对全部怪物 / 关卡声明做校验并建出类（`_apply.prepare`，不写任何表），之后才写表；写表阶段的写入都记在事务里
  （`_tables.begin_journal`），中途出错整轮还原。所以任何错误都不会留下半成品。
- 幂等：写表用"复制 → 改 → 保持原类型重新绑定"，已有同值就不动；类缓存在声明里，base 的类对象变了（游戏重建过）会重建。
- 表被游戏重建后：每局创建前（`CreateLogicGame` 钩子）重新 `apply()`。
