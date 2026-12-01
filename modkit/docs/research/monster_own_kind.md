# 调研：mod 怪物用自己的种类号（DataSID）

日期 2026-12-01。只读调研：没改代码、没进游戏、没用测试机。

> **状态（2026-12-01）**：第 1、2 阶段已实现（加载器 0.10.0，只离线通过、未实机，见 `handoff.md`「怪物自己的种类号」）。与本文草案的出入：
> 种类规则按用户决定改为**平台按档位自动登记**（作者只写 `tier=`，`elite=` 是兼容写法），不提供 `Kind` / `rules_from` / `relic_exclude`；破绽缺省**不登记**，作者写 `flaw={...}`
> （参数全部开放，写了必须写 `tier`，必填 `size / unbalance_prob`，精英 / Boss 另要 `unbalance_kill_line`）；`client.json` 是 `data_sid / tier / flaw{max_kill_line, execute_immune}`。
> 实现中核对的出入：`FLAW_UNBALANCE_PROB` 的公式是 6 种写法（4.2 写的 5 种）；`g_MonsterAttrClassify` 的 Boss 档另有 2 个不在模板名单里的 c<号> 文件为 0（名单内 20 / 20 为 1，不影响缺省）。
> 现行规则见 `monster_tables.md`「档位」「破绽」。

**来源**
- 逻辑层反编译源码：`decompiled_data1_full/clientlogic`（下称 CL）、`decompiled_data3_full/scriptclient`（下称 SC）。
- 客户端：IDA 库 `reverse_bin/GameAssembly.dll.i64`，是**旧版二进制**（2026-09-16，见 [custom_skeleton.md](custom_skeleton.md) 第 13 节）。正文地址都是 IDA 库里的 VA；附录按名字对出当前版的 VA（`modkit/dev/build/stubs/work/dump/script.json`），没有逐条复核逻辑。
- 客户端导出表：`modkit/dev/build/research_scene/tables/`（`monsterflawdata.json`、`monsterconfig_16.json`、`monsterdata_3001.json`）。
- 平台代码：`modkit/runtime/gfmod`、`modkit/sdk/gfmod_sdk`、`modkit/loader`。

**标注**：**[CL] / [SC]** 逻辑层源码；**[IDA]** 客户端反编译；**[表]** 客户端导出表；**[平台]** 本仓库代码；**[推断]** 没有直接证据；**[待实机]** 必须进游戏确认。

---

## 0. 结论

### 0.1 能不能有自己的种类号：能（已证实），游戏本身没有拦着

1. **种类号不需要在任何总表里登记才能用。** 逻辑层只有"取种类模板"这一处会因为查不到而崩，见 2.2 节 A 类。
   - 全量清点了 78 处读 `m_DataSID` 的代码（pc 侧），外加 36 处 `FlawSID`、7 处 `GetMonsterConfig(` 和 87 处 `CheckTargetPointBaseMonster(s)` 调用，见 2.1 节。
   - 其余按种类号的地方都是"名单 / 字典查不到就不命中或走缺省"。对一种新怪来说，这正是应有的语义：原版写着"只对 3906 生效"的规则，本来就不该对新怪生效。
2. **客户端几乎不看种类号。** 客户端读 `monsterdataclass.DataSID` 的只有一处 `MonsterInfoData.GetFlawData`，用 `TryGetValue`，查不到就跳过 [IDA 0x1809f9ed0]。按种类号的表另有一张 `monsterconfig_16`，只用于预载，取不到时判空 [IDA 0x1809f8c30]。名字、血条、精英 / Boss 标记、图标都按实例 SID 取。

### 0.2 最大的障碍

障碍不在游戏，而在**工具链现在的设计**和**数据要有人给**：

| 障碍 | 性质 | 处理 |
|---|---|---|
| 取模板：`resdata.CMonsterData.InitBaseData / GetCreateDelayFrame / GetCreateEffect` 对查不到的种类号会 `None.m_Shape` 抛异常 [CL `cl_resmgr/resdata.py:194-217,248-255`] | 游戏限制，**会崩** | 平台现在用三个类方法覆盖绕开（`runtime/gfmod/_monster.py:210-223`）。自己的种类号可以改成直接登记进模板缓存 `cl_platformdata.g_MonsterConfigModule`，不再需要覆盖 |
| 破绽：没有 `g_MonsterFlaw` 等行时，不出破绽，斩杀线为 0 [CL `cl_container/flawcon.py:666-669`] | 不崩，但处决者（英雄 218）对它的核心玩法失效 | 声明或平台缺省（第 4 节，按档位取众数） |
| 周目 / 轮回的属性分类（`g_MonsterAttrClassify`）缺省为 0 [CL `cl_monster/monsterattradjust.py:70-71`] | 不崩，高轮回时成长曲线与同档原版不同 | 声明或平台缺省 |
| 工具链禁止改 `m_DataSID`；`client.json` 没有种类号字段；加载器克隆骨架行，`DataSID` 也一起照抄 [平台 `_monster.py:314,529`、`ClientTables.cs:143-174`] | 工具链限制 | 改平台（第 5 节） |
| 2026-11-28 曾经试过"每只新怪一个全新种类号"，当时的结论是"轮回模式里它认不出遗物 / 词条规则，变成普通怪"（`monster_tables.md:22-24`）。现象没有留下日志，本次清点**没找到**会让它"变成普通怪"的路径 | 未查清 | 列为第 1 阶段的实机验证点（第 7 节） |

### 0.3 新发现：现在借原版种类号，击杀会被算成原版那一种怪

这条已在 CL 代码层面证实，Steam 侧有没有真的解锁要实机看。

- 成就、赛季任务、新解锁进度判断"杀的是哪种怪"，用的是 `cl_evcon.CheckTargetPointBaseMonster(s)`，比较的就是 `oTarget.m_DataSID` [CL `cl_evcon/__init__.py:863-889`]。
- 平台的存档过滤只拦了 `KillMonster`、`UnlockMonster`、`CKillTrigger` 三处（`_savefilter.py:193-236`），**没拦这条路**。
- 举例：
  - 骨架或 base 选了 Boss 3901 的怪，击杀后会给成就 1016「开明之兽」加进度 [CL `cl_achievement/pc/s1016.py:23`]。成就进度会经 `HandleAchievementReport` 写进 SC 的成就容器并 `StoreStats` [CL `cl_warmgr/mobject.py:2269-2277`，SC `roomsub/playerop.py:386-392`、`achievement/mobject.py:124-133`]。
  - `example_brute` 的骨架荒漠泰坦（种类 2182）在赛季 3 任务 1044 的名单里 [CL `cl_season/pc/season3/t1044.py:28`]。
- 改用自己的种类号后，这些判断全部不命中，问题自然消失，不需要再加过滤。

### 0.4 推荐：做

- **种类号 = 怪物自己的 SID**（40010–49999）。做法和"模型号 = SID + 10000"一样是固定映射，作者不用写也不能写，不新开号段。理由与取值约束见 1.4 节。
- **第 1 阶段**：每只 `@monster(skeleton=)` 都有自己的种类号。
  - 种类模板登记进模板缓存。
  - 破绽、属性分类等种类表写自己号下的行，数值来自声明或"按档位的平台缺省"。
  - 客户端补 `monsterflawdata` 自己号的行，`monsterdata` 行的 `DataSID` 改成自己的号。
  - `skeleton=` 继续借模型、动画和模板数值，**不再借种类号**。
- **不保留"共用原版种类号"这个选项**。它就是顶替原版 ID，0.3 节的泄漏也来自这里。
  - 想要"和某种原版怪一样的种类规则"，改为显式地把那一种的规则行**抄**到自己的号下（`Kind.rules_from`，第 4 节）。这属于借模板数值，号仍是自己的。
- `base=` 变体也有同样的问题，建议同批或下一批改成自己的种类号（第 6 节第 2 阶段），**需要用户拍板**。

### 0.5 存档 / 战绩

- **不新增写入点。** 现有过滤按 SID 认出 mod 怪物，在记账前跳过，对自己的种类号同样成立。
  - 其中 `UnlockMonster` 那条**必须保留**：否则自己的种类号会作为键写进 SC 存档的 `KMI`。
- 成就、赛季任务、新解锁进度从"会被算成原版种类"变成"不命中"。
- 种类号不进任何网络包。唯一按种类号发包的预载列表只装原版刷怪池的种类号，见 1.3 节。

---

## 1. DataSID 的定义与取值

### 1.1 三层结构与取法

| 层 | 在哪 | 取法 |
|---|---|---|
| 实例（按 SID） | `CL/cl_wardata/w3001/monster.py` 的 `CMonsterData<SID>`，`m_DataSID` 是普通类属性 | `CWarData.GetMonsterData(sid)` 每次返回前调 `InitBaseData()` [CL `cl_wardata/__init__.py:82-87`] |
| 种类模板（按 DataSID） | `CL/cl_platformdata/pc/monsterconfig/c<DataSID>.py` 的 `CMonsterData`，基类 `monsterconfigdata.CMonsterData` | `cl_platformdata.GetMonsterConfig(ds)` [CL `cl_platformdata/__init__.py:335-354`]，见下 |
| 局内对象 | `oMonster.m_DataSID = cls.m_DataSID`、`oMonster.m_FlawSID = cls.m_DataSID` | 建怪时写入 [CL `cl_resmgr/resdata.py:112-113`] |

`GetMonsterConfig(ds)` 的流程：
1. 先查模块缓存 `cl_platformdata.g_MonsterConfigModule`。它是普通 dict，模块重载也保留（`if 'g_MonsterConfigModule' not in globals()`）。
2. 缓存没有时，查 `pc.ValidMonsterConfig(ds)`，也就是 `ds in pc.g_MonsterConfigModule`。这是一个 209 项的只读列表 [CL `cl_platformdata/pc/__init__.py:8630-8636`]。
3. 列表里有，就 `importlib.import_module('cl_platformdata.pc.monsterconfig.c%d')`。失败时 `PythonError()`，返回 `None` [CL `cl_platformdata/__init__.py:45-51`]。
4. 返回 `模块.CMonsterData`。

**含义**：只要往缓存 dict 里放一个带 `CMonsterData` 属性的模块对象，`GetMonsterConfig(自己的号)` 就能返回自己的模板，不必进那张只读列表。
- 要**避免**只进列表、不进缓存：那样会去 import 一个不存在的 `c<号>`，触发 `PythonError`，报错可能上传官方（平台硬规则 12）。
- 读这两个全局的只有上面这个函数：`grep -rn "g_MonsterConfigModule\|ValidMonsterConfig"`，CL 命中 9 行，全在 `cl_platformdata/{__init__,pc/__init__,mobile/__init__}.py`；SC 命中 0。

### 1.2 现有取值

数据来自 CL 源码，统计脚本思路见 2.1 节。

| 项 | 值 |
|---|---|
| 种类模板（`pc.g_MonsterConfigModule`） | 209 个，1019–4000；按档位：普通 149 / 精英 40 / Boss 20（按模板 `m_FightType` 的 `WARRIOR_NORMAL / ELITE / BOSS` 位，[CL `cl_cscommondef/cs_fight.py:81-84`]） |
| 全部战场实例里出现的怪物 DataSID | 197 个，1019–4000，都在模板列表里 |
| 主线 `w3001` | 255 个实例、182 个种类；61 个种类有多个实例（最多 4 个：2001 / 2083 / 2361）；34 个实例 `SID // 10 != DataSID` |
| 召唤物 DataSID（`summonconfig`） | 1003–1100，是**另一套**号，与怪物种类 1019–1028 重叠，靠 `m_FightType` 的 `WARRIOR_SUMMON` / `WARRIOR_MONSTER` 位区分（[CL `cl_evcon/__init__.py:909`] 等） |
| 建筑 DataSID | 1001–1239，另一套 |
| 4001–39999 | 怪物、召唤物、建筑三套都空 |

客户端的两张种类表是逻辑层同名表的导出镜像 [表]，逐项核对过：
- `monsterconfig_16`：209 行，键与逻辑层模板集合相同，`FightType`、`Shape` 两列 209 行全部相等。
- `monsterflawdata`：182 行，键与 `pc.g_MonsterFlaw` 相同。`KillLineUpLimit` 与 `FLAW_MAXKILLLINE` 182 行全部相等；`ImmuneKill=1` 只有 3926，恰好就是 `g_ImmuneExecuteMonster = [3926]`。
- `monsterdata_3001`：255 行的 `DataSID` 与 `w3001` 逻辑层逐个相等。

### 1.3 种类号在网络、存档、战绩里的位置

- **网络**：怪物属性包 `MONSTER_PROP_INIT` 里没有 DataSID，只有 `SID`、`Shape` 等 [CL `cs_propdata.py:264`]。客户端靠自己表里 `monsterdata[SID].DataSID` 知道种类。
  - 唯一按种类号发包的是进场景时的预载列表 `lstMonsterCategory`，每项 2 字节 [CL `cl_duonet/dn_cl_scene.py:55-57`]。
  - 列表内容来自四处，都是原版刷怪池或原版配置里的种类号，mod 怪物不会进去：
    - 线路的 BaseSID [CL `linenewmonsterctrl.py:566-575`、`linemonsterctrl.py:294-307`]；
    - 房间挑战预收集 [CL `cl_roomchallenge/precollect.py:80`]；
    - 火龙 [CL `firedragonelement.py:104`]；
    - 精英预载表 [CL `baselevelnode.py:147-188`]。
  - 逻辑层自己的发包约定是 2 字节最大 65535（无符号）[CL `cl_duonet/netfunc.py:200-204`]。客户端解包时是否按无符号读**没查清**：旧库 `s2cwarop.GS2CMapSceneEnter` [IDA 0x18095ff30] 拿到的是已经解包的对象。
- **局内存档点**：存的是英雄 / 关卡数据，不含怪物种类号。`flawcon.Save` 返回 `{}` [CL `cl_container/flawcon.py:70-71`]。
- **长期进度 / 战绩**：见 3.3 节。
- **FlawSID**：建怪时等于 DataSID。
  - 征服模式的妖化被动 50703 [CL `cl_warmgr/conquer/conquerchallengemgr.py:43`] 调 `CommonSetFlawData` [CL `cl_action/__init__.py:5752-5782`]。
  - 后者用 `NewTargetFlowSID` 把这只怪的 FlawSID 加 10000 [CL `cl_container/flawcon.py:954-956`]，再给这个新号写一份破绽数据。
  - 所以破绽表的键空间实际是"种类号"加"种类号 + 10000"。原版落在 1019–4000 与 11019–14000。

### 1.4 号的选择：种类号 = 自己的 SID

| 方案 | 优点 | 缺点 |
|---|---|---|
| **A. DataSID = SID（40010–49999），推荐** | SID 已经在 SDK / 运行时 / 加载器三处校验全局唯一，不用新号段，也不用跨 mod 查重，作者写错的机会为零（与模型号 = SID + 10000 同一思路）。<br>与原版种类号（≤ 4000）、原版 FlawSID+10000（≤ 14000）不相交；自己的 +10000 落在 50010–59999，也不相交 | 一个实例对应一个种类；要做"同种类的多个实例"需另加 `kind=` 指向本 mod 另一只怪（第 6 节第 4 阶段）。<br>超过 32767：不进预载列表时没影响；以后要进随机池或作为线路 BaseSID，得先核实客户端按无符号解包 |
| B. `SID // 10`（2026-11-28 以前的做法） | 在 2 字节有符号范围内 | 强迫 SID 按十位分组，同十位的两只怪必须共用模板；要额外查重 |
| C. 作者声明 4001–4999 或 5000–9999 的种类号 | 天然支持多个实例共用一个种类；在 2 字节有符号范围内 | 新号段、新校验（跨 mod 冲突）、作者多一项负担。<br>**不能用 11019–14000**（会和原版妖化后的 FlawSID 撞：`SetFlawData` 会覆盖同号的破绽数据） |

平台已经按"2 字节无符号"给模型号选了 50010–59999（`Shape` 在属性包里是 2 字节），A 方案的假设与它相同。

---

## 2. 使用点全量清单

### 2.1 检索命令与命中数（可复核）

| 命令（在 CL 根目录） | 命中 |
|---|---|
| `grep -rn "m_DataSID" --include='*.py' .` | 4000 行 / 675 个文件 |
| 去掉数据定义：`monsterconfig/`（pc 212 + mobile 212 个文件）、`summonconfig/`（94 + 82）、`cl_wardata/w30xx/{monster,summon,build}.py` | 剩 83 行代码（35 个文件），去掉 `/mobile/` 后 78 行 |
| `grep -rn "DataSID" --include='*.py' . \| grep -v m_DataSID \| grep -v "/monsterconfig/\|/summonconfig/"` | 131 行（局部变量 `iDataSID`、宠物 `m_MonsterDataSID`、NPC `m_EventDataSID`、`GetResData` 等；逐行看过，与怪物种类相关的已并入下表） |
| `grep -rn "FlawSID" --include='*.py' . \| grep -v "/monsterconfig/"` | 36 行（`flawcon.py`、`cl_action/__init__.py:5770-5782`、`resdata.py:113`） |
| `grep -rn "GetMonsterConfig(" --include='*.py' .` | 7 处调用 |
| `grep -rnE "CheckTargetPointBaseMonsters?\(" --include='*.py' . \| grep -v /mobile/` | 87 行调用。成就 17 个文件、赛季任务 13 个、新解锁进度 1 个，其余在遗物 / Boss 遗物 / 怪物遗物 / 被动 / 状态 / 每日试炼 / 怪物词缀；名单里出现的种类号共 35 个 |
| `grep -rn "GetMonsterFlaw\|GetMonsterFlawRange\|GetWeaknessFlawMonster\|GetShareFlawCountMonster\|GetImmuneExecuteMonster\|GetMonsterAttrClassify"`（去掉定义） | 6 行：`flawcon.py:35-39` 与 `monsterattradjust.py:70` |
| `grep -rnE "(DataSID\|BaseSID\|iBase\|FlawSID)\w* *(<\|>\|<=\|>=\|//\|%) *[0-9]+"` | 没有按种类号数值范围的判断（命中的都是别的变量） |
| `grep -rnE "m_SID ?// ?10\|SID ?% ?10"` | 0：没有从 SID 推种类号的代码 |
| SC：`grep -rn "m_DataSID\|GetMonsterConfig\|g_MonsterConfigModule"` | 0 |
| SC：`grep -rn "KillMonster\|UnlockMonster\|DataSID\|MonsterSID\|BaseMonster"` | 47 行（图鉴、`KMI`、新手引导按 SID、大数据），见 3.3 节 |

统计用的脚本只在临时目录，思路如下：
- 档位：用 `cs_fight.py` 的常量求值每个 `c<ds>.py` 的 `m_FightType`。
- 破绽统计：对 `pc/__init__.py` 里 `g_MonsterFlaw = {…}` 的字面量求值，`Func*` 用桩函数代替。
- 名单类统计：直接 `eval` 对应全局的字面量。

### 2.2 清单

"全新号"指一个所有表里都没有的种类号。**类别**：A = 会崩 / 报错，必须处理；B = 功能缺失但不崩，可选处理；C = 无影响，或者不命中正是新种类该有的语义。

**A 类（必须处理）**

| # | 位置 | 用法 | 全新号的后果 | 处理 |
|---|---|---|---|---|
| A1 | `cl_resmgr/resdata.py:194-217` `InitBaseData`。由 `cl_wardata/__init__.py:85` 在**每次**取实例类时调用，建怪、`m_ResMgr.CreateMonster` 都经过它 | `GetMonsterConfig(cls.m_DataSID)` 后直接读 `.m_Shape` 等 23 个属性 | `None.m_Shape`，AttributeError，这只怪刷不出来 | 登记 `cl_platformdata.g_MonsterConfigModule[号] = 模块(CMonsterData=自己的模板)`（不进 `pc.g_MonsterConfigModule` 列表）。平台现有的覆盖类方法（`_monster.py:210-223`）也能挡住 |
| A2 | `resdata.py:248-255` `GetCreateDelayFrame / GetCreateEffect`。前者被房间挑战（`cl_roomchallenge/mobject.py:710,828,1026,1152`）、雪山（`snowmountainelement.py:119`）、征服（`conquer/conquerchallengemgr.py:201`）调用 | 同上 | 同上：在这些玩法里召唤到这只怪时抛异常 | 同 A1 |
| A3 | `cl_betree/monsteragent.py:5216,5259`（生存模式攻击令牌 `m_AttackCost`）、`survivormonsterctrl.py:1094` | `GetMonsterConfig(...)` 后不判空 | 会抛异常。但生存模式只在 `wm3020`，mod 怪物只登记在 `w3001`；`monsteragent` 两处在没有 `SurvivorElement` 时先返回（`:5207-5208`、`:5252-5253`），**现在走不到** | 登记缓存后天然成立；只靠覆盖类方法的话，这里永远读不到自己的模板 |
| A4 | `cl_container/flawcon.py:688-695` `GetFlawMaxCount` | 直接下标 `self.m_FlawData[oMonster.m_FlawSID]` | 只有在种类号进了 `g_MonsterFlawRange`、却没有 `g_MonsterFlaw` 行时才会 KeyError（经 `CheckSpawnFlaw`、`RemoveFlaw` 走到）；两表都不进时走不到 | 规则：要么两表都写，要么都不写，在 SDK 构建期与运行时登记时校验 |

**B 类（功能缺失但不崩，建议处理）**

| # | 位置 | 用法 | 全新号的后果 | 处理 |
|---|---|---|---|---|
| B1 | `flawcon.py` 全套。容器只给处决者英雄 218 建（`cl_hero/__init__.py:2008-2009,2065-2075`）；读 `g_MonsterFlaw / g_MonsterFlawRange / g_WeaknessFlawMonster / g_ShareFlawCountMonster / g_ImmuneExecuteMonster`（`:35-39`） | 按 `m_FlawSID` 取破绽参数、出破绽的范围、弱点、共享数量、处决免疫 | `GetFlawAttr` 返回 0（`:666-669`），`OnTrigger / OnCreateMonster` 不出破绽（`:184-203,231-245`），斩杀线 0（`:206-210`），`CheckMonsterBeExecuted` 的比值 ≤ 0 才成立（`:714-735`）。<br>结果是处决者对它没有破绽，也基本不能处决 | 写自己号的行：`g_MonsterFlaw[号]`，先调 `GetMonsterFlaw()` 把这张惰性表建出来再加（`pc/__init__.py:13780-13782`）；再把号加进 `g_MonsterFlawRange[45 或 99]` 与 `g_WeaknessFlawMonster`。数值来自声明或缺省（第 4 节） |
| B2 | `cl_monster/monsterattradjust.py:70-71` | `g_MonsterAttrClassify[ds]`（1 / 2 / 3），查不到为 0 | 只吃分类 0（缺省档）的周目 / 轮回加成。`wm3001` 第 3 周目的轮回加成对分类 1 / 3 另有更高的血量曲线（`cl_wardata/wm3001.py:1797` 起，分类键 0 / 1 / 3） | 写 `g_MonsterAttrClassify[号]`（只读表，`_tables.set_item` 支持）。缺省值见 4.2 |
| B3 | 客户端 `MonsterInfoData.GetFlawData` [IDA 0x1809f9ed0] | 遍历全部 `monsterdata` 行，用 `row.DataSID`（偏移 0x30）去 `monsterflawdata.TryGetValue`，命中才把 `KillLineUpLimit / ImmuneKill` 抄到行上；`OCMonster` 构造时再抄到对象上 [IDA 0x180800114-0x180800121] | 跳过，这一行保持自己的值（导出表里原版行没有这两列，从零建行就是 0 / 0）。客户端的斩杀线上限显示会不对【推断：没查 `OCMonster.killLineUpLimit` 的读者】 | 加载器补 `monsterflawdata[号] = {KillLineUpLimit: 破绽的 max_kill_line, ImmuneKill: 处决免疫 ? 1 : 0}`，与逻辑层同一份声明（1.2 节已证实两层原版逐项相等） |
| B4 | 客户端 `MonsterGalleryData.GetMonsterConfigData` [IDA 0x1809f8c30]，`Init` 时缓存 `monsterconfig_16.GetData()` [IDA 0x1809f96a0] | 只有 `WarSceneManager.PrefabAllRes`（预载列表）[IDA 0x1809b0c83、0x1809b0f13] 与 `PreCreateEffect`（生存模式）[IDA 0x1809b0661] 调用，三处都判空 | 不预载这个种类的模型。第 1 阶段自己的号不进预载列表（1.3 节），没影响 | 可选：补 `monsterconfig_16[号]`（`Name / FightType / IconID / Shape / CombatForce / MonsterType=""`），为以后进池做准备 |
| B5 | `cl_warmgr/endlesselement.py:309-310`（无尽 / 重组），配置 `wm3001 / wm3007` 的 `MonsterInitPerform` | 按种类号加初始被动；键只有 `'Default'` 与 3924 / 3925 / 3902 / 3904 四个 Boss | 只拿 `'Default'`，与普通种类一样 | 不处理（那四个是指定 Boss 的专属被动） |
| B6 | `cl_roomchallenge/mobject.py:1363` → `cl_resmgr.GetMonsterPower`（`cl_resmgr/__init__.py:356-367`） | "替换成目标怪"挑战按刷怪池的战力系数估算这一波的总战力 | 自己的号不在池里，战力算 0，替换后的只数偏少（`max(1, …)`）。现在借骨架号时，若骨架不在该幕池里也是 0 | 不处理（要进池是第 6 节第 4 阶段） |

**C 类（无影响，或不命中正是新种类该有的语义）**

| 位置 | 用法 | 全新号的后果 |
|---|---|---|
| `cl_evcon/__init__.py:863-889` `CheckTargetPointBaseMonster(s)`（pc 87 行调用） | "目标是不是某种怪"，参数是写死的原版种类号 | 不命中：不会被算进原版成就 / 赛季任务 / 新解锁进度，也不吃"只对某种怪"的遗物和被动效果。**现在借骨架号时会命中**（0.3 节） |
| `cl_monster/__init__.py:27-28` `g_DataSIDToMonsterClass` | 火龙、海怪分身、石碑的专用类 | 用通用 `CMonster` |
| `cl_warmgr/monsterrelicelement.py:727,739` `CheckMonsterUseRelic` | 怪物遗物的限定 / 排除名单。pc 只有 3 个遗物按种类号排除：25703「异能之躯」18 种、25704「血肉之躯」[3134]、25872「临危不惧」7 种（`pc/monsterrelic/p25703/25704/25872.py`）；25964 按来源限定 | 不被排除。作者想排除时可声明（4.3 节 `relic_exclude`），属可选 |
| `monsterrelicelement.py:820-821` `m_AssignMonsterType` | 只有 `{3165: 'Elite'}`（`wm3001.py:2502`） | 按 `m_FightType` 的 Boss / 精英 / 超级化 / 普通取遗物数 |
| `cl_warmgr/regrouprelicelement.py:206-221` `BuildChooseBossRelic`（仅 Boss） | Boss 遗物的 `m_LimitMonster / m_ExcludeMonster`：9 个里 8 个限定为空 | 可选 8 个，按 Boss 档位的正常结果 |
| `cl_progressunlock/trigger.py:55` | 击杀解锁进度按种类号找目标 | 不在目标表里，直接返回（平台另按 SID 在前面拦了） |
| `cl_warmgr/warreport.py:487,532` | `KillMonster / UnlockMonster` 的键 | 见 3.3 节（存档） |
| `cl_action/__init__.py:1721,1768` | 眩晕 / 嘲讽换行为树：`dTree[ds]`，查不到用缺省树 | 缺省树 |
| `cl_action/ac_pfative.py:6212`、`cl_condition/con_aiperform.py:68`、`cl_betree/servantagent.py:654` | 按种类号计数或比较，参数是技能 / AI 配置里写死的号 | 不命中；作者的 AI 若用 `con_aiperform` 按种类计数，可以写自己的号 |
| `cl_betree/servantagent.py:1376-1382` | 仆从的基础仇恨按种类号查，查不到按 `FightType` | 按 `FightType` |
| `pc/passive/p4205.py:120,155,176`、`pc/commonative/p1904.py:124`、`pc/state/st33712.py:158,170`、`custom/{passive,state,seasonpassive}/customaction.py`（9 处）、`cl_container/gardenercon.py:540`、`cl_summon/windsummon.py:52`、`flawcon.py:719` | 写死的原版种类（特定 Boss、分身、触手、免处决 3926） | 不命中 |
| 召唤物专用：`cl_evcon:909`、`st32591 / st32600`、`ac_pfative.py:4026,4063,5541,5610`、`monsteragent.py:4459` | 召唤物的种类号（另一套号） | 不涉及怪物 |
| 刷怪池 / 预载：`baselevelnode.py:147-188`、`precollect.py:80`、`linenewmonsterctrl.py:155-240,566-575`、`linemonsterctrl.py:294-307`、`cl_evact/__init__.py:5645-5654`（按线路 BaseSID 取模板，判空）、`m_BaseMonsterMap` / `g_RoundMonsterConfig` / `g_OtherMonster` / `g_EliteMonsterInLayer` | 原版种类号作为刷怪池的位置 | 自己的号不进池，与现在相同。放进关卡仍要借一个原版 BaseSID 的**位置**（`monster_from_scratch.md`「放进关卡」），另见第 6 节第 4 阶段 |
| 生存模式：`survivormonsterctrl.py:59,238-241,959` | `wm3020` 专用 | mod 怪物没登记在 3020，走不到（`:238` 本身判空并告警） |
| `firedragonelement.py:104`、`baselevelnode.py:534`（建筑 1046）、`resdata.py:378-491`（建筑 / 召唤） | 无关 | — |
| 写入点 `resdata.py:112-113`、初值 `cl_monster/mobject.py:72` | — | — |

**与 `monster_tables.md`「按 DataSID 判断的位置清单」的差异**
1. 旧表写的"自动一致"，实质是**借原版的规则**。按种类号的成就、赛季任务、新解锁进度也一并被借，而存档过滤没覆盖这一条（0.3 节）。旧表只把 `cl_newunlockprogress` 列为"未处理"，漏了 `cl_achievement`（17 个）与 `cl_season`（13 个）。
2. 旧表把 `GetMonsterConfig` 的使用点只列到 `resdata` 三个类方法，以及 `monsteragent`、`cl_evact`、`survivormonsterctrl`。`GetCreateDelayFrame` 的 6 个外部调用点（A2）没列。
3. 客户端侧，旧表只说 `monsterconfig_16 / monsterflawdata` 不补行。本次确认客户端读种类号的只有 `GetFlawData` 一处（3.1 节）。

---

## 3. 客户端与存档 / 战绩

### 3.1 客户端哪里按种类号查表

用了三种方法交叉核对，结论是客户端读种类号的只有 `GetFlawData` 一处，而且查不到也不会崩：

- **字段与字符串**
  - `dump.cs` 里 `DataSID` 只出现 1 次，就是字段定义（`dump.cs:1490461`）。
  - `stringliteral.json` 里没有 `"DataSID"`；客户端没有 Lua 绑定（`XLua / LuaInterface / SLua` 都是 0 次）。
- **`monsterdataclass` 的所有取得途径**（[IDA] xrefs）：
  - `monsterdata_{3001,3004,3008,3011,3020}.GetData/GetNormalData/GetPressData`：唯一的代码调用者是 `MonsterInfoData.Init`。
  - `MonsterInfoData.GetMonsterInfoData`：15 个调用者，分别是 `OCMonster..ctor / BeKillView`、`OCBloodBar / OCPartBloodBar.UpdateName`、`BossPanel_logic.GetBossData`、`PCResurgencePanel_Logic.RefreshMonsterInfo`、`CBehaviorAction.ChangeModelBySid / SwitchBossIcon`、`SoundEffectManager.AddMonster / CheckSpecialMonster2DSound`、`CNClientRebuild` 两个、`SkillGetTargetMonsterName` 两个、`OCMonsterSound.InitMoveState`。
  - `GetSessionMonsterInfo`：8 个调用者，全是 GM 面板。
  - `BossPanel_logic.GetBossData`：3 个调用者。
  - 这些字段类型不是 `monsterdataclass` 的地方，只有 `MonsterInfoData.MIData`。
- **逐个反编译上面 27 个函数，找 `DataSID`**：只有 `GetFlawData` [IDA 0x1809f9ed0] 读了它。其余读的是 `ModelID / FightType / IconID / CombatForce / PhaseInfo / KillLineUpLimit / ImmuneKill`，都按实例 SID 取行。

用户关心的各项：

| 项 | 客户端按什么取 | 全新种类号时 |
|---|---|---|
| 图鉴 / 怪物百科 | `monstergallerydata / monstergalleryclsdata` 按图鉴号；逻辑层 `cl_monster/load.py:16-450` 把图鉴号映射到原版种类号 | 不进图鉴（SC `illustration.py:482-493` 查不到映射就跳过） |
| 击杀统计与成就 | 逻辑层按种类号判断（2.2 节 C 类第 1 行），SC 存成就号 | 不算进任何原版成就；通用击杀数照常 |
| 任务 / 悬赏目标 | 逻辑层 `cl_season/pc/*`（13 个）按种类号 | 不算 |
| 名字与描述 | `monsterdata[SID].Name`（`OCBloodBar.UpdateName` 等） | 照常（加载器已补行） |
| 血条样式 / 精英 / Boss 标记 / Boss 图标 | `monsterdata[SID].FightType / IconID / PhaseInfo`（`BossPanel_logic.ViewInit / ViewBossIcon`、`SwitchBossIcon`） | 照常 |
| 破绽表现 | 服务器按怪物对象 ID 发包（`GS2CMonsterSpawnFlaw`、`GS2CMonsterKillLine`，[CL `flawcon.py:375,210,564-566`]）；客户端斩杀线上限 / 免处决按 `monsterflawdata[DataSID]` | 逻辑层没有破绽行时不发破绽；客户端缺行见 B3 |
| 伤害数字分类、小地图图标 | 客户端没有任何地方读种类号（上面的扫描） | 不受种类号影响 |
| 预载 | `monsterconfig_16[DataSID].Shape` | 见 B4 |

**加载器现状**（`ClientTables.cs`）：
- 怪物只补 `monsterdata_<模式>[SID]`：克隆骨架或 base 的行，`DataSID` 照抄（`:143-174`）。
- 补 `modeldata[模型号]`（`InjectModelData`）。
- `monsterconfig_16 / monsterflawdata` 不补行。2026-11-28 以前补过（克隆 base 的行，`git show f79812949`），后来删了。

### 3.2 联机

平台只支持全员同 mod，两端的种类表由同一份声明生成。种类号不进属性包，只可能进预载包（1.3 节）。不新增联机问题。

### 3.3 存档 / 战绩 / 上报

| 写入点 | 键 | 现在（借原版种类号） | 自己的种类号 |
|---|---|---|---|
| `warreport.py:487` `KillMonster[DataSID]` → SC `AppendOtherBigData` → `CMonsterIllustration.UpdateWarBackData`（`roomsub/playerop.py:471`、`container/illustration.py:482-493`），存的是图鉴号 | 种类号 | 记账前按 SID 跳过（`_savefilter.py:209-221`） | 图鉴映射里没有自己的号，即使不跳过也不写；保留跳过 |
| `warreport.py:532` `UnlockMonster[DataSID]` → SC `CUnlockProgressContainer.LevelReport2`，存档键 `KMI`（`container/unlockprogresscon.py:43,201-216`） | 种类号 | 按 SID 跳过（`_savefilter.py:224-228`） | **必须保留跳过**：否则自己的号会作为键写进存档，卸载 mod 后留下没有出处的键 |
| `cl_progressunlock/trigger.py:55` | 种类号 | 按 SID 跳过（`_savefilter.py:231-236`） | 自己的号不在目标表里，不命中；跳过可以保留 |
| `warreport.py:499` `KillBossDetail[SID]` → SC `KBD`（`warresultcon.py:1039-1044`） | 实例 SID | 去掉 mod SID（`_savefilter.py:186-190`） | 不变 |
| 成就：`cl_achievement` → `HandleAchievementReport`（`cl_warmgr/mobject.py:2269-2277`）→ SC `R_AchievementReport`（`roomsub/playerop.py:386-392`）→ `UpdateStats / StoreStats`（`achievement/mobject.py:124-133`） | 成就号（判断按种类号） | **没过滤**：骨架或 base 是名单里的种类时会加进度（0.3 节） | 不命中，自然不写 |
| 赛季任务 `cl_season/pc/*` 13 个、新解锁进度 `cl_newunlockprogress/pc/u16015.py` | 任务号（判断按种类号） | **没过滤**，同上 | 不命中 |
| 通用计数 `Kill / KillElite / KillBoss` → SC `TKL / TKLE / TKLB`（`warresultcon.py:934-936,981`） | 无怪物号 | 照常计入（平台既定） | 不变 |
| 大数据 `CMonsterAnalyseCom`（`cl_warmgr/bigdataanalyse.py:902,5191`） | **实例 SID**，不是种类号 | 与种类号无关（mod 的 SID 是否会被上报是另一个问题，不在本调研范围） | 不变 |

结论：
- `_savefilter.py` 现在的覆盖对自己的种类号**仍然完整**，不新增需要过滤的点。
- 要改的只有 `is_mod_monster` 的注释（`:29-36`："DataSID 是 base / 骨架的"不再成立）。
- 也可以加一个按种类号认 mod 的辅助函数，留给第 2 阶段的 `base=` 用。

---

## 4. 声明草案与平台缺省

### 4.1 一个种类由什么组成

1. **种类模板**：`InitBaseData` 抄到实例类上的 23 个属性（`resdata.py:194-217`，即平台的 `TEMPLATE_ATTRS`），外加 `m_AttackCost`（只在生存模式用）。
   - 平台的骨架写法已经全量生成：技能、AI、阶段、行为树由声明生成；`m_AttrPlusPF / m_DefendTrend / m_CombatForce / m_BornActionInfo / m_AccuracyFactor / m_MissingDisType / m_CreateDelayFrame / m_CreateEffect / m_DodgeCDTime / m_BanPF / m_Survivor*` 抄骨架的模板数值（`_monster.py:49-50,481-504`）。
   - 这部分与种类号无关。第 1 阶段**照旧**（借模板数值是允许的），只把模板的 `m_DataSID` 改成自己的号，并登记进缓存。
2. **种类规则表**（本调研的主体）：
   - `g_MonsterFlaw[号]`（13 个参数）；
   - `g_MonsterFlawRange[45 | 99]` 成员；
   - `g_WeaknessFlawMonster`、`g_ShareFlawCountMonster`、`g_ImmuneExecuteMonster` 成员；
   - `g_MonsterAttrClassify[号]`；
   - 客户端 `monsterflawdata[号]`（由前面几项推出），可选 `monsterconfig_16[号]`。
3. **可选的名单**：原版怪物遗物的排除名单（3 个遗物）。成就、赛季任务、Boss 专属被动**不**开放（那些是原版内容针对原版种类的规则）。

### 4.2 统计（原版 209 个种类，按档位）

**破绽** `g_MonsterFlaw`：182 / 209 有行，其中普通 131 / 149、精英 38 / 40、Boss 13 / 20。时间单位是 1/100 秒（`Time2Frame = t // 4`，[CL `cl_only.py:17-30`]），斩杀线按万分比。

| 参数 | 普通（131） | 精英（38） | Boss（13） |
|---|---|---|---|
| `FLAW_COLDTIME` | 300（131） | 300（38） | 300（13） |
| `FLAW_EFFECTTIME` | 450（131） | 450（38） | 450（9）/ 475（4） |
| `FLAW_HITTIMES` | 6（131） | 6 | 6 |
| `FLAW_MAXCOUNT` | 1（131） | 1 | 1 |
| `FLAW_LOCKMAXCOUNT` | 0（109）/ 1（22） | 0 | 0 |
| `FLAW_KILLLINE` | 3000（98）/ 5000（18）/ 750（15） | 750（38） | 500（12）/ 750（1） |
| `FLAW_MAXKILLLINE` | 10000（117）/ 5000（14） | 5000（20）/ 10000（18） | 3333（12）/ 10000（1） |
| `FLAW_SIZE` | 80（45）/ 135（26）/ 155（16）/ 120（14）…（24 种取值） | 135（11）/ 120（10）/ 70（6）… | 300 / 900 / 800 / 350（各 2）… |
| `FLAW_UNBALANCE_COLDTIME` | 350（117）/ 550（14） | 550（38） | 550（13） |
| `FLAW_UNBALANCE_EFFECTTIME` | 450（117）/ 400（14） | 400（38） | 350（13） |
| `FLAW_UNBALANCE_IMMOBILIZETIME` | 450（117）/ 400（14） | 400（38） | 150（11）/ 0（2） |
| `FLAW_UNBALANCE_KILLLINE` | 10000（116）/ 公式 `Func585 * 2`（15） | 公式（38） | 公式（13） |
| `FLAW_UNBALANCE_PROB` | 公式（113）/ 3000（18） | 公式（38） | 公式（13） |

- `FLAW_UNBALANCE_PROB` 的公式有 5 种写法：`Func593 ** 1.1 * min(2, Att / 7500) ** 1.1 * 500 * (1 - (英雄 218 的等级 - 2) * 0.2)`，再乘不同的尾项。
- `FLAW_SIZE` 与模型体型相关，没有能代表多数的值，**应由作者写**。

**其它种类表**：

| 表 | 原版分布 |
|---|---|
| `g_MonsterFlawRange` | 45：117 个，全部是普通；99（全图）：65 个（精英 38、普通 14、Boss 13）；27 个种类不在任何范围里（没有破绽） |
| `g_WeaknessFlawMonster` | 182 个 = 全部有破绽行的种类 |
| `g_ShareFlawCountMonster` | `[3906]` |
| `g_ImmuneExecuteMonster` | `[3926]` |
| `g_MonsterAttrClassify` | 精英 39 / 40 → 1；Boss 20 / 20 → 1；普通：3（81）、2（49）、1（19，其中 13 个是宝箱怪 `CLASSIFY_BOXMONSTER`）。普通里小型（`SMANEAR / SMAFAR / BADGER`）多为 3，中重型（`MEDNEAR / HEVNEAR / HEVFAR`）多为 2 |

**种类模板的数值**（第 3 阶段去掉骨架时才需要，先列出）：

| 字段 | 普通 | 精英 | Boss |
|---|---|---|---|
| `m_DefendTrend` | 护盾 75 / 护甲 58 / 无 16 | 护甲 26 / 护盾 11 | 护盾 14 / 护甲 3 / 无 3 |
| `m_CombatForce` | 0.75（36）/ 1.25（35）/ 0.25（19）…（10 种） | 10.0（30） | 10.0（12） |
| `m_AccuracyFactor` | 1（76）/ 0.8（45）/ 1.2（28） | 1（21）/ 0.8（14） | 0.8（20） |
| `m_CreateDelayFrame` / `m_CreateEffect` | 0 / 0（全部） | 75（31）/ 1012（12）等 | 0 / 0 |
| `m_BanPF` | `()`（118） | 一组 9–10 个词条（21） | `()`（20） |
| `m_AttrPlusPF` | `(6201, 6203)`（51） | `(6201, 6203)`（11） | `()`（18） |
| `m_MissingDisType` | 全体：`{1: NORMAL, 2: HARD, 3: HARD}`（104）/ 全 HARD（92） | | |
| `m_AIConfig` 的键 | 全体：`(0,1)(0,2)(0,3)(1,0)`（99）/ `(0,1..3)(1,1..3)`（89）/ 空（21） | | |
| `m_ExtraAIArgs` | 全部 209 个都有 `FightMinDis / FightMaxDis / WaitPatrolRadius` | | |
| `m_AttackCost` | 1（129） | 1（38） | 1（20） |

客户端 `monsterdata_3001` 行（第 3 阶段用，[表] 255 行）：
- `Prop[0].HitActCD`：普通 600（165），精英 600（36）/ 900（20），Boss 1200（20）。
- `IconID`：普通 6001 / 6007 / 6002，精英 6007，Boss 6009（15 / 20）。
- `SprintAccelerateRatio`：普通 30000（29），Boss 38000（12）。

### 4.3 缺省规则（第 1 阶段）

档位由声明的 `elite=` 决定，没写时用骨架的 `m_FightType`（与 `_monster._fight_type` 同一个来源）：普通 / 精英 / Boss。

| 项 | 平台缺省 | 依据 | 作者必须写？ |
|---|---|---|---|
| 有没有破绽 | 有 | 182 / 209 有 | 否；`flaw = None` 表示没有（不进范围表也不进破绽表） |
| 破绽参数 | 按档位取上表的众数：普通 300 / 450 / 6 / 1 / 0 / 3000 / 10000 / 350 / 450 / 450 / 10000；精英 300 / 450 / 6 / 1 / 0 / 750 / 5000 / 550 / 400 / 400；Boss 300 / 450 / 6 / 1 / 0 / 500 / 3333 / 550 / 350 / 150 | 众数 | 否 |
| `FLAW_SIZE` | **必填**（有破绽时） | 24 种取值，没有能代表多数的值，且与模型体型挂钩 | 是 |
| `FLAW_UNBALANCE_PROB / UNBALANCE_KILLLINE` | 普通的 `UNBALANCE_KILLLINE` 缺省 10000（116 / 131）。`UNBALANCE_PROB` 及精英 / Boss 的 `UNBALANCE_KILLLINE`，原版多数是公式，见第 8 节第 3 条 | — | 第 1 阶段要求作者写数字，或二选一（见第 8 节） |
| 出破绽的范围 | 普通 45，精英 / Boss 99 | 117 / 131 普通在 45；精英 38 / 38、Boss 13 / 13 在 99 | 否 |
| 弱点破绽 | 是 | 有破绽的 182 个全是 | 否 |
| 共享破绽数 / 处决免疫 | 否 | 各只有 1 个原版种类是 | 否 |
| 属性分类 | 精英 / Boss → 1；普通 → 3 | 59 / 60；81 / 149（众数，不是绝大多数） | 普通的中重型怪**建议**写 2 |
| 遗物排除 | 不排除 | 只有 3 个遗物按种类排除 | 否 |

### 4.4 声明草案

风格照现有的 `@monster`：关键字参数 + 嵌套类，嵌套类里用小写名字，与 `class AI(ai.Brain)` 相同。

```python
from gfmod import ai, monster

@monster(sid=40101, skeleton=21821, name="酸蚀重甲", attrs={"MoveSpeed": 80}, scale=1.15)
class AcidJuggernaut:
    class AI(ai.Brain):
        moves = [ai.use(46101, dist=(0, 6.5)), ai.use(46102, dist=(6.5, 24))]

    # 可选。这只怪的种类号就是它的 sid（40101），作者不写也不能改。
    # 整段不写 = 按档位（elite= / 骨架的档位）的平台缺省；写了的项覆盖缺省。
    class Kind:
        attr_class = 2                     # 周目 / 轮回的属性加成分类（g_MonsterAttrClassify）：1 / 2 / 3；0 = 只吃缺省档
        flaw = {                           # 破绽（处决者 218）：只写要改的；None = 没有破绽
            "size": 155,                   # 必填（有破绽时）：破绽的大小
            "kill_line": 3000,             # 斩杀线，万分比
            "max_kill_line": 10000,        # 斩杀线上限（客户端 monsterflawdata.KillLineUpLimit 取同一个值）
            "unbalance_prob": 3000,        # 失衡概率，万分比
        }
        flaw_range = 45                    # 多远开始出破绽：45 米或 "all"（99，全图）
        weakness = True                    # 破绽可以是弱点破绽
        execute_immune = False             # 处决免疫（客户端 monsterflawdata.ImmuneKill 取同一个值）
        relic_exclude = []                 # 不能带的原版怪物遗物（只收按种类号排除的 25703 / 25704 / 25872）
        # rules_from = 2182                # 二选一：把这个原版种类的规则行抄到自己的号下（破绽、范围、弱点、分类），
        #                                  # 号仍是自己的；写了它，上面各项就是在抄来的值上覆盖
```

- SDK 构建期校验：
  - `Kind` 只收上面这些键；
  - `flaw` 的键与值域；
  - 有破绽就必须写 `size`；
  - `rules_from` 必须是 209 个原版种类之一；
  - `relic_exclude` 只收那 3 个遗物号。
- 运行时登记时再校验一遍（与现有 `body` 的做法相同）。
- `client.json` 的 monsters 项新增：
  - `data_sid`（恒等于 `sid`，加载器核对）；
  - `kind_flaw: {max_kill_line, immune}` 或 `null`，供加载器补 `monsterflawdata`。
  - 按「版本与功能表」递增 `loader_version` 并登记。
- 缺省值写在一处权威来源（建议 `sdk/gfmod_sdk/monsterkind.py`，运行时 `_monsterkind.py` 逐字相同，照 `skillspec / _skillspec` 的办法登记在 `test_platform_spec.py`），附上本节的统计作为依据。

### 4.5 `skeleton=` 与 `base=` 的建议

- **`skeleton=` 保留，但只作"模型 / 动画 / 模板数值的来源"**：
  - 不再借种类号；
  - `m_DataSID` 恒为自己的 sid；
  - 模板数值照旧抄骨架；
  - 种类规则表用 `Kind`（缺省或 `rules_from` 抄）。
  - 现在"借原版种类规则"的效果由 `Kind.rules_from = 骨架的种类号` 显式实现，号仍是自己的。
- **不提供"共用原版种类号"的显式选项**：它在任何一层都是以原版号存在（硬规则 1），并带来 0.3 节的成就 / 任务泄漏。
- **`base=` 变体**：现在沿用 base 的种类号（`_monster.py:280-322`），问题相同。建议第 2 阶段改成：
  - 自己的种类号；
  - 模板 = base 模板的子类，登记在自己的号下；
  - 种类规则缺省 = `rules_from = base 的种类号`，也就是抄 base 的行。
  - 这会改变现有 `base=` 变体的语义（击杀不再算 base 那一种），需要用户拍板。

---

## 5. 现有平台代码要改哪里

### 5.1 现状（两种写法在运行时各做了什么）

| | `base=` | `skeleton=` |
|---|---|---|
| 实例类 | 从 base 的实例类派生（继承 `m_ExtraPerform` 等按 SID 的配置）（`_monster.py:323`） | 从 `cl_resmgr.resdata.CMonsterData` 派生（`:537`） |
| `m_DataSID` | base 的（继承）；类体改它报错（`:314-315`） | 骨架的（`:489,520`）；改它报错（`:529-530`） |
| 模板 | 有 `Config / model / passives` 才建私有模板 = base 模板的子类（`:291-312`） | 总是建私有模板，从 `monsterconfigdata.CMonsterData` 全量生成（`:478-504`） |
| 取模板 | 有私有模板时，实例类覆盖 `InitBaseData / GetCreateDelayFrame / GetCreateEffect` 三个类方法，直接读私有模板（`:210-223,321-322`）；不登记种类号、不进缓存 | 同左（`:536`） |
| 种类表 | 不写 | 不写 |
| 客户端 | 克隆 base 的 `monsterdata` 行，`DataSID` 照抄（`ClientTables.cs:143-174`） | 克隆骨架的行，`DataSID` 照抄 |

**"不让作者改 `m_DataSID`"的原因**是设计选择（"mod 怪物永远沿用 base 的种类号"，`_monster.py:4-7`），不是技术限制。
- 如果允许作者自己改，却不登记缓存、不写种类表：A3 读到 `None`；B1 / B2 失效；A4 的两表也可能不一致。
- 所以正确做法是平台统一给号、统一登记，而不是放开让作者改。

### 5.2 要拆掉的假设与改动点（第 1 阶段，`skeleton=`）

| 位置 | 改动 |
|---|---|
| `runtime/gfmod/_monster.py:1-19,29-36` 文件头与注释 | 去掉"永远沿用 base 的 DataSID"；写明种类号 = sid |
| `_monster.py:489,520,529-530` | `m_DataSID = sid`；作者在类体里写 `m_DataSID` 仍然报错（改成"种类号就是 sid"） |
| `_monster.py:536` 与 `_template_methods`（`:210-223`） | 骨架写法不再覆盖三个类方法，改为在 `apply_monster` 里登记 `cl_platformdata.g_MonsterConfigModule[sid] = 模块`（`types.ModuleType`，属性 `CMonsterData = 私有模板`，带 `OURS` 标记；`_tables.set_item`，进事务）。`base=` 在第 2 阶段前保留覆盖 |
| 新文件 `runtime/gfmod/_monsterkind.py` | 种类表登记：先 `P.GetMonsterFlaw()` 把惰性表建出来，再 `set_item(P, 'g_MonsterFlaw', sid, 行)`；`add_to_group(P, 'g_MonsterFlawRange', 45 或 99, sid)`；`add_member` 弱点 / 共享 / 免处决；`set_item(P, 'g_MonsterAttrClassify', sid, 分类)`；`rules_from` 的抄行；`relic_exclude` 改那 3 个遗物类的 `m_MonsterRule`（`monsterrelicelement.py:569-572` 在选中遗物时读类属性 `m_MonsterRule`）。<br>建类阶段只校验不写表（与 `_apply.prepare` 同一纪律）；A4 的两表一致性在这里校验 |
| `_monster.py:173-176` `_check_free` | 另查：`sid` 不在 `pc.g_MonsterConfigModule`、不在 `cl_platformdata.g_MonsterConfigModule`（除非是自己登记的）、不是任何战场实例的 `m_DataSID`。理论上原版 ≤ 4000 不会撞，这是防御游戏更新 |
| `_monster.inspect_monster`（`:578-609`）与 `skills/gfmod-monster/scripts/check_monster.py` | 打印 `data_sid`、模板是否在缓存、种类表的各行 |
| `_savefilter.py:29-36` | 注释改正；逻辑不变 |
| `sdk/gfmod_sdk/build.py:39-40` 注释、`_check_monsters`（`:722-760`）、`extract.py:1087-1114` | 解析并校验 `Kind`；`_monster_client`（`:846-855`）输出 `data_sid / kind_flaw` |
| 新文件 `sdk/gfmod_sdk/monsterkind.py` | 缺省值与键表（权威来源），`spec_export` 导出，运行时副本登记在 `test_platform_spec.py` |
| `sdk/gfmod_sdk/data/loader_features.json` | 递增 `loader_version`，登记 `client.monsters.data_sid / kind_flaw`，更新 `test_loader_features.py` 的快照 |
| `loader/ModScanner.cs:113-134,556-583,1098-1112` | 读 `data_sid`（必须等于 `sid`）、`kind_flaw` |
| `loader/ClientTables.cs:143-174` | 骨架写法的行 `row.DataSID = m.Sid`；新增 `monsterflawdata` 三个取表函数的 Postfix（从 `f79812949^` 的 `MonsterFlawTablePatch` 结构起步，但行**由声明构造**，不克隆 base 的行）。`monsterconfig_16` 第 1 阶段不补 |
| 文档 | `monster_tables.md`（清单整体改写）、`monster_from_scratch.md`「骨架借了什么」、`monstermodel.py:38` 注释、`skills/gfmod-monster/SKILL.md:44,84`、`runtime/gfmod/__init__.py:295-304` 注释、`skills/gfmod-workflow/reference/ids.md:19`（写明种类号 = sid） |
| 测试 | 运行时假游戏补 `g_MonsterFlaw` 惰性表、`g_MonsterFlawRange` 等与 `cl_platformdata.g_MonsterConfigModule`；`loader.tests` 补 `monsterflawdata` 行的构造；SDK 补 `Kind` 的校验与缺省 |

号段：不新增，用现有 `MONSTER_SID_RANGE = (40010, 49999)`（`build.py:40`）、`_monster.SID_MIN / MAX`（`:29-30`）、`ModScanner` 的同值常量。

---

## 6. 分阶段方案

### 第 1 阶段：骨架怪物用自己的种类号（推荐先做）

- **交付**：第 5.2 节全部；`example_brute` 改为自己的种类号（`Kind` 至少写 `flaw.size`）；文档与 skill 同批更新。
- **成本**：中等。
  - 运行时新增约 150 行（`_monsterkind.py`）、改 `_monster.py` 约 40 行；
  - SDK 新增约 120 行；
  - 加载器约 80 行；
  - 三处测试；
  - 版本递增一次。
- **风险**：
  1. 2026-11-28 的"认不出遗物 / 词条规则"没查清（第 8 节第 1 条）。
  2. 缺省破绽在处决者 218 手里是否手感合理。
  3. 破绽表的惰性构建时机：必须先 `GetMonsterFlaw()` 再写，否则原版行永远不建（`pc/__init__.py:13780-13782`）。
  4. 游戏会**原地改** `g_MonsterFlawRange` 的列表（`flawcon.py:103-106` 的 `AddRangeFlaw`），平台每局重新登记的幂等要覆盖这一点。
- **实机验证点**：
  - 刷 `example_brute`（`spawn_monster.py`），`check_monster.py` 显示 `data_sid = 40101`、模板在缓存、种类表各行；
  - 用处决者 218 打它：出破绽、能处决，客户端斩杀线显示正常（看 `GFDIAG` 补行日志与画面）；
  - 杀它之后，逻辑层日志没有 `addstat`（`cl_achievement/mobject.py:121`，`AchievementLog.Debug`）；
  - 轮回模式里对比同档原版怪带的遗物 / 词条数；
  - 征服模式妖化（FlawSID + 10000）后仍有破绽；
  - 全程没有 `upload error`、`PythonError`。

### 第 2 阶段：`base=` 变体也用自己的种类号

- **交付**：
  - `base=` 的种类号 = sid；
  - 模板 = base 模板的子类，登记在自己的号下，去掉三个覆盖点；
  - 种类规则缺省 `rules_from = base`；
  - `example_stage` 跟上。
- **成本**：小（复用第 1 阶段）。
- **风险**：语义变化，击杀不再算作 base 那一种。若有作者依赖 base 的 Boss 专属被动（`MonsterInitPerform`）或"只对某种怪"的遗物效果，会失效。**需要用户拍板**。
- **实机验证点**：同第 1 阶段，换成 `example_stage`。

### 第 3 阶段：不要骨架（真正从零的种类）

- **交付**：
  - `@monster` 不写 `skeleton` 也不写 `base`；
  - 档位、`classify`（`MONSTER_CLASSIFY_*`）、`attrs`（`HPMax / Att` 必填，原版多是按等级的公式，要定"数字或预置成长曲线"）由声明给；
  - 模板数值按 4.2 的档位众数；
  - 客户端 `monsterdata` 行无参构造（照 `MonsterScratch` 的做法），`Prop / IconID / CombatForce / *AccelerateRatio` 按众数或声明。
- **成本**：中到大。实例层的 `m_Reward / m_DemonAttr / m_EndlessAttr` 都要有从零的规则，需要另做一轮实例层的调研（不在本调研范围）。
- **风险**：数值手感；妖化缺 `m_DemonAttr` 会告警（`resdata.py:149`）。
- **实机验证点**：各模式（普通 / 无尽 / 妖化 / 轮回）刷出、数值、掉落、经验。

### 第 4 阶段（可选）：自己的种类进刷怪池 / 作为线路 BaseSID、同种类多实例

- **交付**：
  - `g_RoundMonsterConfig` 的位置；
  - `m_BaseMonsterMap[自己的号]`；
  - `GetMonsterPower` 的系数；
  - `monsterconfig_16` 行（预载）；
  - `kind=<本 mod 另一只怪的 sid>`。
- **前置**：核实客户端按无符号解包预载列表里的 2 字节值（或改用 < 32768 的号）。
- **风险**：进了随机池会出现在原版关卡里，要有显式开关。

---

## 7. 待实机确认

1. 自己种类号的怪在主线普通 / 轮回 / 无尽 / 征服模式里都能刷出，日志没有 `PythonError` / `upload error`。
2. 处决者 218 对它出破绽、弱点破绽、能处决；客户端斩杀线显示与逻辑层一致（`monsterflawdata` 补行生效）。
3. 2026-11-28"轮回模式认不出遗物 / 词条规则，变成普通怪"能不能复现；能复现时补诊断（遗物数、`MonsterSuper`、`m_FightType`），找根因。
4. 现状（借骨架种类号）下，击杀骨架为名单种类的 mod 怪，是否真的推进 Steam 成就 / 赛季任务。CL 路径已证实；SC 的 `StoreStats` 是否同步到 Steam，以及赛季任务只在当期赛季开放，这些要实机确认。
5. `MonsterInfoData.Init`（客户端）时加载器的 `monsterflawdata` Postfix 已经生效（与现有 `monsterdata` 补行同一时机）。

---

## 8. 不确定 / 没查清的地方

1. **2026-11-28 的实测现象**：`monster_tables.md:22-24` 只留了一句结论，没有日志与复现步骤。本次在 CL、SC、客户端都没找到"全新种类号 → 认不出遗物 / 词条 → 变成普通怪"的路径：
   - 遗物数按 `m_FightType` 回退（`monsterrelicelement.py:813-829`）；
   - 超级化 / 词条按 `m_FightType` 与 `m_BanPF`（`monsterspelement.py:83-87,120-121,162`）；
   - 都不看种类号。
   - 当时还把 mod 怪物放进了 `m_BaseMonsterMap[新号]`（`git show f79812949^:modkit/runtime/gfmod/_monster.py` 的 `apply_monster`）。【推断】原因可能不在种类号本身，但没有证据。
2. **客户端解包预载列表的 2 字节是否无符号**：没查到解包代码。第 1 阶段不依赖它。
3. **两个公式字段的缺省**：原版多数用公式（英雄 218 的等级、怪物攻击力），有 5 种写法。平台缺省有两种做法：
   - (a) 只收数字，要作者写，`FLAW_UNBALANCE_PROB` 的数字形态有 18 个普通种类用 3000 作先例；
   - (b) 在权威来源里照抄游戏公式的结构，用 `cl_newformula` 的同名函数组装。这在平台里留了一份游戏公式的副本，游戏更新后可能漂移。
   - 建议第 1 阶段取 (a)，并在文档里给出原版公式供作者参考；需用户确认。
4. **客户端 `OCMonster.killLineUpLimit / ImmuneKill` 的读者**：没查，只确认了写入点 [IDA 0x180800114-0x180800121]。
5. **mobile 侧**：`IsRunPCData()` 为假时走 `mobile` 表。本调研只核对了 pc 侧；mobile 的同名表结构相同（`mobile/__init__.py:8324-8330`），没有逐项核对。
6. **IDA 是旧版库**：客户端结论按方法名对到当前版（附录），没有逐条复核逻辑。

---

## 附录：客户端方法的当前版地址

只按名字对出，来源 `modkit/dev/build/stubs/work/dump/script.json`，映像基址 `0x180000000`。

| 方法 | 旧 IDA VA | 当前 VA |
|---|---|---|
| `DataHelper.MonsterInfoData.GetFlawData` | `0x1809f9ed0` | `0x18083cb30` |
| `DataHelper.MonsterInfoData.Init` | `0x1809fa430` | `0x18083d090` |
| `DataHelper.MonsterInfoData.GetMonsterInfoData` | `0x1809fa210` | `0x18083ce70` |
| `DataHelper.MonsterGalleryData.Init` | `0x1809f96a0` | `0x18083c300` |
| `DataHelper.MonsterGalleryData.GetMonsterConfigData` | `0x1809f8c30` | `0x18083b890` |
| `WarSceneManager.PrefabAllRes` | `0x1809b08e0` | `0x180a61050` |
| `WarSceneManager.PreCreateEffect` | `0x1809b0090` | `0x180a60800` |
| `OCMonster..ctor` | `0x1807ffe50` | `0x1843b4400` |
