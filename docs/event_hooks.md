# 游戏事件机制（cl_msgcenter）

游戏在关键流程上留了大量消息点，很多**允许监听者改写数据**。用它写脚本比
patch 字节码干净：不动代码、随时可摘、新旧代码路径通吃。

数据来自扫描 `decompiled_data1_full/clientlogic` 全部 294 处 `SendMsg` 调用，
其中 **89 处**在发消息之后会把字段读回去用——那些就是可改写点。

---

## 一、机制

```python
# 发送方（游戏代码）
dData = {'MonsterSID': iMonsterSID, ...}
cl_msgcenter.SendMsg(MSG_XXX, oOwner, dData)
iMonsterSID = dData['MonsterSID']        # <- 读回，所以监听者改了就生效

# 监听方（我们）
cl_msgcenter.AddFunction(oOwner, MSG_XXX, func, sKey, iSub=-1, iOnce=1, iPriority=0)
def func(oListener, dEvent):             # 签名固定两参
    dEvent['MonsterSID'] = 39011
```

| 参数 | 说明 |
|---|---|
| `oOwner` | 消息宿主，必须有 `m_EvtCtrl`。常见是 `m_WarMgr` / `oHero` / `oMonster` |
| `sKey` | 标识，用于 `DoneEvent(obj, iMsg, sKey)` 摘除 |
| `iOnce` | **默认 1 是一次性的**，持续监听要显式传 0 |
| `iPriority` | 数值大的先跑 |

摘除：

```python
cl_msgcenter.DoneEvent(oOwner, MSG_XXX, sKey)
```

### Halt：通用中断

`SendMsg` 的实现里有这么一段：

```python
oCtrl.m_RegisterEvent[iKey].DoEvent(oOwner, dInfo)
if 'Halt' in dInfo:
    break
```

**任何消息**，监听者往 `dInfo` 里塞 `'Halt'` 都能截断后续处理器。部分发送点还会
额外检查它来中止自己的流程（见下表标注 `Halt` 的那些）。

### 宿主的生命周期

这是最容易踩的坑。挂在 `m_WarMgr` 上的监听，**换战场 / 重开一局时 WarMgr 重建，
注册就没了**。挂在 `oHero` / `oMonster` 上的，对象销毁即失效。

所以脚本要么每局重挂，要么挂在活得更久的宿主上。

---

## 二、可改写点速查

### 刷怪

| 消息 | 宿主 | 可改字段 | 位置 |
|---|---|---|---|
| `MSG_WARMGR_CREATEMONSTER_BEFORE` | WarMgr | `MonsterSID` | `cl_resmgr/__init__.py:183` |
| `MSG_LEVEL_LAYERMONSTERCNT` | LevelCtrl | `ExtAmount` | `linenewmonsterctrl.py:144` |
| `MSG_WAR_MONSTER_SUPER_BEFORE` | Monster | `AfPF` `AfPFEnable` `PlusPFEnable` | `cl_monster/mobject.py:346` |

`CREATEMONSTER_BEFORE` 是**换怪的正道**——新旧两条刷怪链路
（`linemonsterctrl:213` / `linenewmonsterctrl:457`）最后都汇到
`CResManager.CreateMonster`，在这里改一处通吃。

注意它要的是**最终怪物 SID**（如 `39011` 陆吾），不是 base SID（`3901`）。
两者的关系：`GetMonsterSID` 返回的白名单里是 base SID，
`CustomAI[base]['MonsterSID']` 才映射到最终 SID。

`LAYERMONSTERCNT` 改的是**额外怪物数量**，`ExtAmount` 会加到基础数量上。

`MONSTER_SUPER_BEFORE` 是魔化（Super）流程，能控制词条是否生效。

### 秘卷 / 奖励

| 消息 | 可改字段 |
|---|---|
| `MSG_WAR_GENERATE_RELIC_BEFORE` | `RelicDropLevel` `RelicCanRepeat` `RelicUseOldLevel` `ReplaceRelicInfo` `StaticInfo` `Cash` |
| `MSG_WAR_BEFORECREATEDEMON` | `Reward` |
| `MSG_WAR_BEFOREDROPCASH` | `Reward` |
| `MSG_WAR_RECYCLEDROP` | `Reward` |
| `MSG_WAR_CHOOSE_RELIC_START` | `ChooseCnt`（可选数量） |
| `MSG_WAR_BEFOREREWARD_RELICLOTTERY` | `Quality` |
| `MSG_WAR_EVENTNPC_CHOOSE_RELIC` | `ReplaceRelicInfo` |
| `MSG_WAR_PREADDRELIC` | `iPerform` |
| `MSG_WAR_GENERATE_RELIC` | `SubOp` |

`GENERATE_RELIC_BEFORE` 是覆盖面最广的一个，**8 处调用点**都发它：
掉落、抽奖 NPC、刷新 NPC、小游戏、怪物秘卷、npcaction。改 `RelicDropLevel`
能整体提升品质，`ReplaceRelicInfo` 能直接指定出什么。

### 武器 / 装备

| 消息 | 可改字段 |
|---|---|
| `MSG_WAR_WEAPON_BEFORECREATE` | `Grade` `ExtraAttr` |
| `MSG_WAR_GREATEDROPWEAPON` | `Enhance`（6 处调用点） |
| `MSG_WARMSG_WEAPONGRADE` | `Grade` |
| `MSG_WARMSG_INSCRIPTIONNUM` | `InscriptionNum`（铭文数量） |
| `MSG_WAR_CHANGE_ITEMBASEGRADE_BEFORE` | `GradeTransfer` |

### 伤害 / 生死

| 消息 | 可改字段 | 用途 |
|---|---|---|
| `MSG_WAR_PREDICTDAM` | `PredictChange` `DamType` `ExcessChange` `PartTotalChange` **`Halt`** | 改预测伤害 |
| `MSG_WAR_PREDICTDAMED` | 同上 + `PartExcessChange` | 承伤侧 |
| `MSG_WAR_RECEIVEDAM` / `RECEIVEDAMED` | **`Halt`** `HaltShieldRecovry` | 免伤 |
| `MSG_WAR_ATTACK` / `ATTACKED` / `MAIN_ATTACK` | `MainDam` `RS` | 改攻击伤害 |
| `MSG_WAR_TOTALDAM_EXECUTE_BEFORE` | `DamageList` | 结算前改整张伤害表 |
| `MSG_WAR_DIE_BEFORE` / `DIE_BEFORE_MAIN` | **`Halt`** | 免死 |
| `MSG_WAR_THUMPED` | `Skill` | |

`DIE_BEFORE` 的 `Halt` 有条件：只在 `DiePriorityType() == DIE_PRIORITY_TYPE_NONE`
时才被采纳（`cl_warrior.py:1492`）。

### 关卡 / NPC

| 消息 | 可改字段 |
|---|---|
| `MSG_LEVEL_BEFORE_CHOOSEBOSSLEVEL` | `FilterLevel`（过滤 BOSS 关） |
| `MSG_LEVEL_CREATENPC_PRE` | `NPC` `DelayCreate` |
| `MSG_LEVEL_CHOOSENPC_PRE` | `NpcWeight` |
| `MSG_LEVEL_BEFORE_CREATEINITOBSTACLE` | `Halt` |

### 其它常用

| 消息 | 可改字段 |
|---|---|
| `MSG_WAR_TALENT_CHOOSE_BEFORE` | `Num`（天赋可选数量） |
| `MSG_WAR_GETWARCASH` / `COSTWARCASH` | `Cash` |
| `MSG_WAR_BEFORE_CHANGE_ENERGY` | `EnergyChange` |
| `MSG_WAR_BAGBULLETCHANGE_BEFOR` | `Amount`（弹药） |
| `MSG_WAR_WEAPONPFBULLETCHANGE` | `BulletNum` |
| `MSG_WAR_UPGRADEREWARD_CREATE` | `ChooseCnt` |
| `MSG_WAR_S7SHOP` | `MaxPoint` |
| `MSG_WAR_PICK` | `InkBeadReward` |

完整 89 条用这条命令重新生成（游戏更新后字段可能变）：

```bash
grep -rn "SendMsg(cl_msgcenter\.MSG_" -A 3 decompiled_data1_full/clientlogic/ \
  | grep -B1 -E "= d(Data|Info|Msg)\[" | grep MSG_
```

---

## 三、模板

```python
import cl_msgcenter, cl_framegame, gmpro

KEY = 'gm_my_hook'

def _handler(oListener, dEvent):
    import gmpro                      # 函数体内 import，别依赖外部全局名字
    dEvent['MonsterSID'] = gmpro.monster_sid

oGame = None
for _gid, _g in cl_framegame.GetAllGame().items():
    oGame = _g
    break

oWarMgr = oGame.m_WarMgr
# 重复执行前先摘掉旧的，否则会挂一堆
try:
    cl_msgcenter.DoneEvent(oWarMgr, cl_msgcenter.MSG_WARMGR_CREATEMONSTER_BEFORE, KEY)
except Exception:
    pass
# iOnce=0 才是持续监听
cl_msgcenter.AddFunction(oWarMgr, cl_msgcenter.MSG_WARMGR_CREATEMONSTER_BEFORE,
                         _handler, KEY, -1, 0)
```

配置放 `gmpro`，不要用脚本的全局变量——脚本 exec 的 globals 是
`cl_interface.__dict__`，而处理器被调用时解析全局名字用的是它**自己所在模块**的
命名空间，两边不是一个字典。详见 `Scripts/gm_patch.py` 顶部的说明。

### 改配置不用重挂

处理器函数对象一直被 `m_EvtCtrl` 持有着。想改逻辑，改它的 `__code__` 就行：

```python
def _new_handler(oListener, dEvent):
    ...
gmpro.hook_func.__code__ = _new_handler.__code__
```

前提是挂的时候把函数存进 `gmpro.hook_func`。

---

## 四、坑

**替换怪物要先查战场有没有配。** `CreateMonster` 在读回 `MonsterSID` 之后紧接着：

```python
clsMonsterData = self.m_WarData.GetMonsterData(iMonsterSID)
if not clsMonsterData:
    SendAlert('err', '战场%d未配置怪物 %d, 关卡%d')
    return None            # 那只怪直接不刷
```

换成当前战场没有的 SID，结果是凭空少怪。先 `GetWarData().GetMonsterData(sid)`
探一下，查不到就别换。

**换 SID 不换 AI。** `CreateMonster` 的 `dAI` 参数来自调用方，是**原怪的** AI 配置。
把小怪换成 BOSS，BOSS 会拿到小怪的 AI，表现就是不动、不还手、可能也吃不到伤害。
要正常行为得连 `dAI` 一起处理，或者换成同类型的怪。

**一次性 vs 持续。** `AddFunction` 的 `iOnce` 默认 **1**，只触发一次。持续监听必须
显式传 0，这个默认值很容易看漏。

**别在处理器里做重活。** 它跑在游戏逻辑线程上，`CREATEMONSTER_BEFORE` 这种每只怪
都会调一次。里面写文件或长循环会直接拖慢游戏。

**Halt 是共享的。** 一旦有监听者塞了 `Halt`，同一消息后面的处理器全被跳过，
包括游戏自己的。用它免死免伤时留意会不会顺带关掉别的机制。
