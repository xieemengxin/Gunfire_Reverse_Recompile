# 刷怪机制

从关卡配置到怪物落地的完整链路。路径均相对 `decompiled_data1_full/clientlogic/`，
配置字段对应 `extracted/levelconf/<mapid>/*.json`（怎么解出来见 `docs/levelconf_mechanism.md`）。

> 结论先行：**有两套刷怪路径**，按 `mapinfo.newconfig` 二选一（144 张地图里 110 张走新路径、
> 28 张走旧路径、6 张没这个键→旧）。语料里 `func=12 AreaMonster` 用了 12168 次，
> `func=2 Monster` 只有 828 次——新路径才是主力。

---

## 一、数据分两层

| 层 | 内容 | 在哪 |
|---|---|---|
| 数据层 | 布点、刷怪规则、通关目标 | `mdataN.fls` 里的 json，经 `data0/residx` 索引 |
| 逻辑层 | 刷怪流程、怪物模板、周目怪表、属性公式 | `data1.fls` → clientlogic（Python） |

只有**逻辑层进程**读这些 json：`lib_flag.g_IsLogicLayer` 靠 `import C_logic` 成功置位，
只有那个分支里 `SetResourcePath` 才会 `C_logic.SetResourcePackage(...)` 注册包表。
谁跑逻辑层，谁的配置说了算。

---

## 二、调用链

```
levelconf.arealine[area] = {line名: 权重}        决定这关加载哪几条 line
        │  ChooseKey 按权重抽
        ▼
levelconf/load.py  LoadLineResource → CLineJsonUnit(json)   一次性做类型转换
        │
        ▼
levellinenode.CreateMonsterCtrl()               看 mapinfo.newconfig 选控制器
        │
        ├─ LineInit()    遍历 SpawnRule，对 type ∈ {Monster, AreaMonster,
        │                AreaMonsterChoose, SuperMonster, AreaNumberChoose}
        │                调 AddSpawnInfo —— **这一步就把刷什么、刷几只全抽完了**
        │                同时建初始 NPC / 召唤物 / 建筑 / 传送门 / 钩锁点
        │
        └─ LineStart()   把每条 SpawnRule 的 Cond 注册进 LevelTrigger
                         把 linegoal.Cond 注册成通关判定
                              │ 条件满足
                              ▼
                         DownSpawn(tAction)      按 Action.func 查 g_SpawnFunc 分发
                              │ func=2/12 → StartSpawn
                              ▼
                         CreateMonsters()        按怪物 m_CreateDelayFrame 分组
                         DelayCreateMonsters()   播出生特效 + Call_Out 延迟
                         TrueCreateMonsters()    ResMgr.CreateMonster(...)
```

**关键**：怪物组成在 `LineInit` 就定死了，`Cond` 只负责"放行"。想改刷什么，改的是
`SpawnRule[].Action[].param`，不是 `Cond`。

硬证据：`StartSpawn` 解包 param 时把 `dPrefab` / `dAmount` 直接丢掉了
（`(iGroup, _, _, iDelay, iSpawnIdx)`），触发瞬间根本不看权重。

### 两条路径的 Wait 池机制不同

| | 存 | 取 | `iSpawnIdx`（param[4]） |
|---|---|---|---|
| 旧 `linemonsterctrl` | `Wait[iSpawnIdx] = 这批` | `StartSpawn` 用 param[4] 定位 | **有用，重复会互相覆盖** |
| 新 `linenewmonsterctrl` | `Wait[自增序号] = 这批`，`TotalWait += 1` | 取 `CurWait` 指针那批，指针 +1（FIFO） | **完全忽略** |

语料印证：旧路径 132 条线路里 `(group, iSpawnIdx)` 重复的**一条都没有**；
新路径 1191 条里 1014 条都有重复。所以**在旧路径上新增刷怪批次，必须给一个没被占用的
`iSpawnIdx`**，否则会把前面那批挤掉。

相关文件：

| 作用 | 文件 |
|---|---|
| json → 内存结构的类型转换 | `cl_wardata/levelconf/unitobj.py` |
| 配置读取接口 | `cl_wardata/levelconf/mobject.py` |
| 线路节点，驱动 LineInit / LineStart | `cl_warmgr/levelline/levellinenode.py` |
| 关卡节点，驱动 level 级 SpawnRule | `cl_warmgr/levelline/baselevelnode.py` |
| 条件触发器 | `cl_warmgr/levelline/leveltrigger.py` |
| line 级 Action 分发表 | `cl_warmgr/levelline/linespawnaction.py` |
| level 级 Action 分发表 | `cl_warmgr/levelline/levelspawnaction.py` |
| **旧**刷怪控制器（monsterconf 点位） | `cl_warmgr/levelline/linemonsterctrl.py` |
| **新**刷怪控制器（区域 + 周目怪表） | `cl_warmgr/levelline/linenewmonsterctrl.py` |
| 幸存者模式控制器 | `cl_warmgr/levelline/survivormonsterctrl.py` |
| 周目/幕 → 怪物 SID 表 | `cl_resmgr/roundmonsterconfig.py` |

---

## 三、SpawnRule 的形状

```jsonc
{
  "Cond":   {"rule": 1, "param": [6, 1]},
  "Action": [ {"type": "Monster", "func": 2, "param": [...]},
              {"type": "Effect",  "func": 5, "param": [...]} ]
}
```

`Cond` 也可以是三元组 `[左条件, 逻辑, 右条件]`（`CMultiTrigger`），左右都能再嵌套。

### Cond.rule

`leveltrigger.g_RuleClass` 查表。`AttentionArgChange` 会**自动在 param 前面补一个参数**：
`TRIGGER_TYPE_SCENE` 补 Scene、`TRIGGER_TYPE_LINE` 补 LineIdx、`TRIGGER_TYPE_DEFAULT` 不补。
所以 json 里写的 param 是"去掉第一个"的。

语料里的使用频次：

| rule | 名字 | param（json 里写的部分） | 次数 |
|---|---|---|---|
| 5 | `TRIGGER_KILLMONSTER` | `[group, prefab, 数量]` | 2107 |
| 0 | `TRIGGER_INIT` | `[]` 进线路即触发 | 1823 |
| 1 | `TRIGGER_SCENEEVT` | `[场景事件ID, 1=进/2=离]` | 1596 |
| — | 多条件 `[左, 逻辑, 右]` | | 1034 |
| 3 | `TRIGGER_KILLGROUP` | `[group]` 整组清空 | 469 |
| 18 | `TRIGGER_GROUPREST` | 组内剩余数阈值 | 159 |
| 23 | `TRIGGER_JUDGECYCLE` | 周目判定 | 43 |
| 20 | `TRIGGER_BUILDINTERACT` | 建筑交互 | 27 |

完整常量表在 `cl_cscommondef/cs_other.py`（`TRIGGER_INIT=0` … `TRIGGER_JUDGECYCLE=23`）。

### Action.func

`linespawnaction.g_SpawnFunc` 查表（level 级的在 `levelspawnaction.py`，常量前缀
`LEVEL_SPAWN_`）。语料里最常用：

| func | type | 含义 | 次数 |
|---|---|---|---|
| 12 | `AreaMonster` | `SPAWN_CREATEAREAMONSTER` 区域刷怪 | 12168 |
| 4 | `Npc` | `SPAWN_TIGGERREWARDNPC` 刷奖励 NPC | 870 |
| 2 | `Monster` | `SPAWN_TRIGGERMONSTER` 点位刷怪 | 828 |
| 1 | `Gate` | `SPAWN_TRIGGERGATE` 开关门 | 726 |
| 7 | `Build` | `SPAWN_CRATEBUILD` 建物件 | 664 |
| 13 | `TriggerBuild` | `SPAWN_TRIGGERBUILD` | 609 |
| 25 | `EnterRoom` | `SPAWN_ENTERROOM` | 559 |
| 17 | `AreaMonsterChoose` | 先随机选区域再刷 | 422 |
| 9 | `GoalPos` | 目标点 | 292 |
| 24 | `AreaNumberChoose` | 按区域分别配数量 | 247 |

---

## 四、旧路径：`monsterconf` 预置点位

控制器 `linemonsterctrl.CLineMonsterCtrl`。`func=2` 的 param：

```jsonc
"param": [1, {"3901": 1}, {"1": 10}, 0, 0]
//         │   └ dPrefab: PrefabID→权重   │  └ iSpawnIdx（本批编号）
//         │        └ dAmount: 数量→权重  └ iDelay（秒）
//         └ iGroup
```

`AddSpawnInfo` 干的事：

1. 定数量：`dAmount` 非空 → `ChooseKey` 按权重随机；否则数 `dPrefab` 对应的点位数
2. 从 `monsterconf` 里筛 `GroupID == iGroup && PrefabID == iPrefab` 的条目，`ShufferList` 打乱
3. 按 `dPrefab` 权重逐只抽 prefab，抽满某 prefab 的点位数就把它从权重表里踢掉
4. `iMaxCnt = min(len(点位), iAmount)` —— **点位有几个就最多刷几个**

`monsterconf` 每条：

```jsonc
{ "MonsterID": 915,     // = MonsterNo，线路内唯一编号
  "GroupID": 1, "PrefabID": 2101,
  "MonsterSID": 21013,  // 真正的怪物 SID，必须在 cl_platformdata/*/monsterconfig/ 有类
  "Pos": [...], "Facing": [...], "Grade": 0,
  "AIConfig": { ... } }
```

语料里 1645 条 line 只有 167 条带 `monsterconf`，有点位的平均 19.9 个、最多 61 个。

---

## 五、新路径：区域 + 周目怪表

控制器 `linenewmonsterctrl.CLineMonsterCtrl`（同名不同模块，别搞混）。`func=12` 的 param 与
`func=2` 同形，但第 2 个字段是 **dSpawnArea（区域→权重）** 而不是 prefab。

`ChooseMonsterInfo()` 的逻辑：

1. `iAmount = ChooseKey(dAmount)`，再过一层 `cl_formula.GetLegacyFormulaResult`
2. 加 `m_ExtAmount`（来自 `levelinfo.ExtAmount`），还会发 `MSG_LEVEL_LAYERMONSTERCNT`
   让别的系统改数量；`iLimitExtAmount >= 0` 时封顶
3. 对每个区域，从 `monsterspawn[area]` 取 `SpawnPos` 坐标池
4. **怪种不在 json 里**：

```python
GetMonsterSID(周目, 幕, Classify, IsElite)
  → roundmonsterconfig.g_RoundMonsterConfig[round][layer][classify]['Normal'|'Elite']
  → {baseSID: power}
```

   json 的 `AssignSID = {"11": [2021]}` 只是**从那张表里挑**；没写 `AssignSID` 就取全表。
   `Weight = {"11": 10}` 定分类权重。
5. 数量按 power 折算：`fPower = max(1/power, 1)`，强怪一只占多个名额
6. `CustomAI[baseSID].MonsterSID` 可以覆盖具体 SID；没有就 `GetBaseMonsterMap(baseSID)`
7. 坐标从 `SpawnPos` 里随机取且**取走不放回**，用完报「刷怪区域%d过小」

`monsterspawn` 每条（`Index` 就是区域号）：

```jsonc
{ "Index": 1, "IsElite": 0, "Grade": 1,
  "SpawnPos": [[x,y,z], ...],          // 坐标池
  "Weight": {"11": 10},                 // 怪物分类权重
  "AssignSID": {"11": [2021]},          // 限定从哪些 baseSID 里挑
  "DefaultAI": {"11": {...}},           // 该分类的默认 AI
  "CustomAI": {},                       // 按 baseSID 覆盖 AI / MonsterSID / DefCnt
  "HateType": "Protege", "HatePrefab": 1121001, "HateValue": 1000 }
```

`monsterarea` 是多边形区域（`vertices` + `center` + `group`），供 AI 巡逻/活动范围用。

---

## 六、怪物等级与属性

```
iGrade 来源：monsterconf 里有 'Grade' 就用它，否则用 m_LayerNum（第几幕）
             新路径走 LevelCtrl.GetMonsterBaseGrade(iLevel)
             → m_LayerChoose.GetMonsterBaseGrade(levelType, levelNum)
             → RandomMgr.ChooseKey('monstergrade', {Expect, Sigma})   正态抽样

第一段缩放：cl_resmgr/resdata.py  CMonsterData.InitMonsterData
            按等级公式算基础属性（cl_formula.ResetGradeFormulaAttr）
第二段缩放：cl_monster/monsterattradjust.py  DoneAllAttrAdjust
            周目 / 轮回 / 玩家数 / 模式 的二次调整，数据来自
            cl_warmgr/roundelement.py 的 m_MonsterAdjust / m_CycleMonsterAdjust 等
            （这些是 data1 里的 Python 导表，不是 json）
```

---

## 七、哪些字段真的被读

grep 过 `GetLevelConfig` / `GetLineConfig` / `GetMapConfig` 的字面量，实测：

**level（levelinfo + levelconf 合并后）**：`arealine` `SpawnRule` `topology` `map`
`ShowNotify` `ExtAmount` `EnterEffect` `Difficult` `goalpos`；
`roundfilter` 走 `GetLevelBaseConf`（读的是 levelconf 而非 levelinfo）。

> `levelinfo` 里的 `MonsterAttrAdj` / `TriEvt` 在逻辑层**没有任何读取点**——同名的
> `m_MonsterAttrAdjust` 是 `roundelement` 从 Python 导表取的，不是这里。改它们大概率无效。

**line**：`SpawnRule` `roundspawnrule` `Merge` `monsterconf` `monsterspawn` `monsterarea`
`monsterelitepos` `survivalData` `SurvivorSpawn` `lineob` `dynaob` `dynabuild` `initbuild`
`posline` `scenenpc` `summonarea` `staticevt` `transferpos` `transfernpc` `windsummonpos`
`thundercenterpos` `thunderstormsafepos` `trapGroup` `npc` `transfer`。

**map**：`newconfig` `hideob` `hinderob` `regrouprelicpos` `seasonnpcpos` `campfirepos`
`bendshoppos` `grapplinghookpos`；另外 `rewardpos` `shoppos` `eventpos` `bossrewardpos`
在 `baselevelnode.InitSceneConfigPos()` 里按 area 读，**只取 `levelconf.arealine` 里出现过的 area**。

---

## 七点五、通关判定与奖励

### 层级：line → room → level → war

```
line   linegoal.Cond 满足 → LineTargetGoal() → m_GoalFlag=1
                          → LevelNode.LineGoal(room 号)
room   LineGoal(i)：本 room 里**每条** line 都 IsGoal 才继续
                    → 逐条 LineTargetReward()（执行 linegoal.Action）
                    → MSG_LEVEL_ROOMGOAL → LineStart(i+1)
level  LineStart(i) 里 i >= len(m_RoomList) → TryTriggerLevelGoal()
                    → LevelGoal()：状态置 LEVEL_STATUS_GOAL
                    → MSG_WARMGR_TRANSFERENABLE（**开传送门，还没通关**）
       玩家走进传送门 → TryTriggerPassLevel → CheckLevelPass()（要求状态==GOAL）
                    → PassLevel() → OnPassLevel() → NextLevel() / OnFinishWar()
```

room 的划分：`topology[0]` 列出的 area 顺序，相邻 area 若 line 的 `Merge=1` 就并进同一个
room（`CreateLineInfo`）。语料：252 关只有 1 个 area，其余 2~7 个；1645 条 line 里 228 条
`Merge=1`。

`LineGoal` 里有三道闸：`m_CurRoomPos != iRoomPos` 直接返回（只认当前 room）、
`CheckLevelPass()` 已通关就返回、`IsLockRoom()` 锁房就返回。

### linegoal.Cond 实际长什么样

| rule | 含义 | 条数 |
|---|---|---|
| 3 `TRIGGER_KILLGROUP` | `param=[[组ID列表]]`，**列表里每个组都清空**才算 | 1306 |
| （空 `{}` 或缺失） | `LineStart` 里直接 `LineTargetGoal(None)` —— **进线路即通关** | 186+147 |
| 0 `TRIGGER_INIT` | 同上，立刻触发 | 54 |
| 1 `TRIGGER_SCENEEVT` | 走到某个场景事件 | 25 |
| — 多条件 | `[左, 逻辑, 右]` | 22 |
| 15 `TRIGGER_ROOMCHALLENGE` | 房间挑战完成 | 20 |
| 19 `TRIGGER_SCEVTTOPOLOGY` | | 17 |
| 5 `TRIGGER_KILLMONSTER` | `param=[组, prefab, 数量]`，**按次数计数** | 9 |

**`TRIGGER_KILLGROUP` 才是主流**，判定条件是 `IsGroupAllDie(group)`：
`dGroup['Wait']`（抽好还没建出来的）和 `dGroup['Live']`（活着的）**都为空**。

### linegoal.Action

在**整个 room 都 goal 之后**统一执行，不是单条 line 的 Cond 触发时执行；执行完
`m_Reward` 清空，不会重复发。

| func | type | 干什么 | 次数 |
|---|---|---|---|
| 10 | Build | `SPAWN_REMOVEBUILD` 拆建筑（通常是封锁门） | 1219 |
| 3 | Goal | `SpawnTriggerGoalOk` —— **空函数，什么都不做** | 652 |
| 1 | Gate | 开门 | 169 |
| 16 | ComNotify | 通知 | 136 |
| 6 | Goal | `SpawnSceneMonsterAllDie` —— **清场：把场上剩余怪物全打死** | 117 |
| 9 | GoalPos | `SpawnTriggerLineGoalPos` —— **也是空函数** | 87 |

> `func=3` 和 `func=9` 在出货的 pyc 里就是 `LOAD_CONST None; RETURN_VALUE`（对着字节码确认过）。
> 通关判定完全由 `Cond` 决定，`Action` 里写不写 `Goal` 无关紧要。

`func=6` 的实现：`oScene.GetObjectsByType('Monster')` 全取出来，先
`ClearPendSpawnMonster()` 清掉待刷的，再每帧 5 只调
`HPModifyDam(0, [[当前HP, CStrReason('LineSpawnAction')]])` 打死。注意 **iAttack=0**，
即没有击杀者。

### 奖励

**1. 怪物掉落**（`cl_monster/mobject.py OnMonsterDie`）

```python
dReward = oTarget.m_Reward[当前周目]        # 来自怪物模板（data1 的 Python 导表）
RewardItemByMiniGame(oTarget, AID, dReward, 'MonsterReward%d' % AID, MG_SOURCE_KILLMONSTER, ...)
```

去重键 `'MonsterReward%d'` 是 `oOwner.Set(...)` 存在**被杀的那只怪身上**的，所以每只怪各掉各的。

掉落位置 `_GetDropBasePos`：怪物身上有 `FixDropPos` 就用它（`CheckDropInfo` 是个 OBB 范围校验）；
否则**如果是 BOSS**，用 `mapinfo.bossrewardpos` —— `GetSceneConfigPos('bossreward', 1, False)`，
注意 `bMonopolize=False`，**取了不消耗**，每次都是从全表 `ShufferList` 随机挑一个。
没配 bossrewardpos 会 `WarrewardLog.Alert` 并掉在某个活着的英雄脚下。普通怪就掉在自己位置。

**2. 奖励 NPC**（SpawnRule 里的 `func=4 Npc`）

用 `mapinfo.rewardpos`，走 `ChooseRewardNpcPos → GetLineConfigPos(..., 'reward', ...)`，
这条路径**是消耗的**（`dPosInfo['Cur'] += iNew`），位置用一个少一个，而且只取
`dPos['Area'] == 本 line 的 area` 的点。

**3. 关卡结算**：`OnPassLevel` → `MSG_WARMGR_LEVELNODEFINISH` →
`OnFinishLevel(SETTLE_FINISHWAR)`；`CheckFinishWar()` 为真则 `OnFinishWar()`。

**4. boss 关特有**：`CBossLevelNode.OnLevelGoal` 给所有活着的英雄挂
`PASS_BOSS_LEVEL_WUDI_PF`（无敌），`OnPassLevel` 时再移除。也就是**关卡目标达成后到走进
传送门之前，玩家是无敌的**。

---

## 八、改配置

改 json 文件本身不生效——加载只有一条路：`LoadResource → C_frscene.ReadFile → mdataN 里按
`name_hash(名字.txt)` 找条目`，没有散文件回退。必须回包：

```bash
# 1) 解出来
python3 tools/fls_unpacker_improved.py fls/data0.fls -o extracted/extracted_data0
python3 tools/unpack_levelconf.py

# 2) 改 extracted/levelconf/<mapid>/<line名>.json

# 3) 查这张地图在哪个包（manifest.csv 的 package 列，或 residx）
grep '^1010101,' extracted/levelconf/manifest.csv | head -1

# 4) 回包（整目录按文件名匹配）
python3 tools/fls0_repack.py pack fls/mdata1.fls \
    --src extracted/levelconf/1010101 --out out/mdata1.fls

# 或只替换单个资源
python3 tools/fls0_repack.py pack fls/mdata1.fls \
    --set 1_0203001.txt=my_line.json --out out/mdata1.fls
```

`fls0_repack.py` 会自动按扩展名决定加不加 XOR（`.json`/`.txt` 加，二进制资源不加），
TOC 重新按 hash 排序并重算加密字段。写入端已用 **289 个 FLS0 包原样重打包逐字节比对**验证过。

另一条路（免回包）：`lib_load.SetResourcePathTest(path)` 会让 `LoadResource` 改用
`<name>.json` 并 `C_frscene.SetMapResPath(path)`，理论上能从普通目录读散文件。但出货流程里
没人调它（`cli_init.ServerInit` 只调 `SetResourcePath('map')`），要用得改
`clinterface/cl_interface.pyc`——正好是 data1 回包链路能做的事。

---

## 九、坑

- **点位/坐标是硬上限**。旧路径 `min(len(点位), iAmount)`；新路径 `SpawnPos` 取走不放回。
  想多刷必须加点位，光调 `dAmount` 没用。
- **`MonsterSID` 必须在 `cl_platformdata/*/monsterconfig/cXXXX.py` 有类**，否则
  `SendAlert('err', '战场%d 地图%d 线路%s 未配置怪物SID%d')` 并跳过这只。
- **新路径的 `AssignSID` 必须在 `roundmonsterconfig` 对应 周目/幕/分类 里存在**，
  否则报「配置的基础怪物%d不存在」。想加新怪种得同时改 data1 的那张表。
- **`dAmount` 权重全 0** → 「怪物刷新数量配置有误（权重均为0）」且不刷。
- **`arealine` 权重 0** 不是"删掉"，是"不参与随机"，line 仍会被加载。
- **levelconf 会覆盖 levelinfo**：`GetLevelConfData` 用 `AddConfigData` 把
  `levelconf[level]`（`map`/`arealine`/`topology`/`roundfilter`）合进 levelinfo 的
  `CLevelJsonUnit`，走的是 `dict.__setitem__`，同名键直接覆盖。
- **区域号是 int**：json 里写字符串 key，`TransferJsonDict` 会 `int()` 转换，写成
  `"1"` 或 `1` 都行，但不能是非数字。
- **往关卡里加第二只 boss**：
  - 加进 `linegoal.Cond` 已经在等的那个 group → 安全，`IsGroupAllDie` 要求 `Wait` 和 `Live`
    都空，两只都得死才通关，不会提前判定。
  - 加进别的 group（或用 `rule=5` 且 `数量=1` 的条件）→ 原条件先满足就 goal 了，第二只还活着。
    这时看 `linegoal.Action` 里有没有 `func=6`：有就被清场打死（AID=0，掉落归属存疑，值得实测）；
    没有就一直站在那儿，玩家可以无视它直接走传送门——而且 boss 关这时候玩家已经无敌了。
  - 多 room 关卡不会串：`LineGoal` 只认 `m_CurRoomPos`，后面 room 的 line 要等前一个 room
    通关 `LineStart(i+1)` 才 spawn。
  - 两只 boss 各掉各的（去重键在怪身上），但 `bossrewardpos` 是**不消耗**的随机点，
    两份掉落可能叠在同一个位置。
- 原版怪癖：`CLevelJsonUnit.m_TransferKeys = 'SpawnRule'` 是个**字符串**不是元组
  （对着 pyc 字节码确认过），那里的 `key in self.m_TransferKeys` 实际是子串匹配。
  现有键里没有别的子串会误命中，暂时没出事——但如果你往 levelinfo 里加名叫
  `Rule` / `Spawn` / `awn` 这种键，会被当成 SpawnRule 走转换然后炸掉。
