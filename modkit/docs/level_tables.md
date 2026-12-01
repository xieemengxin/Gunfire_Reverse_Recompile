# 现有地图上的新关卡：编号规则与要登记的表

来源：对 `decompiled_data1_full/clientlogic`（CL）与 `decompiled_data3_full/scriptclient`（SC）的阅读，2026-11-28。

## 数据结构

- 关卡记录 `cl_wardata.levelconf.load.g_LevelConfig[关id] = {map, arealine, topology, roundfilter}`（`CL/cl_wardata/levelconf/load.py:15-29`）：
  `arealine` 是 `{区域号: {线路名: 权重}}`，`topology[0]` 是房间（区域）的先后顺序，`roundfilter` 按周目过滤（缺省不过滤）。
  `g_Map2Level[地图号] = [关id…]`。`load.Init()` 会整表重建这两张表（`load.py:154-165`），`ReloadMap` 重建（`:178`）。
- 地图配置 `g_MapConfig[地图号] = {'map': CMapJsonUnit, 'level': {关id: CLevelJsonUnit}, 'line': {线路名: CLineJsonUnit}}`：
  `LoadLevelResource` 读 `levelinfo.json`（按关 id 的记录：`Difficult`、`MonsterAttrAdj`、`SpawnRule`、`ExtAmount` ……，`load.py:34-43`），
  `LoadLineResource` 读线路 JSON（`:55-62`），都经 `lib_load.LoadResource` → `C_frscene.ReadFile` 读游戏资源包。
  `GetLevelConfData(关id)` 把这些合起来给关卡节点用（`:91-111`）；`levelinfo` 里没有该关的记录时用关卡记录自己造一个单元（`:109-110`）。
  `ReleaseLevelConfig`（`g_AutoDelMapRes` 为真时每关结束调，`levelconf/mobject.py:30`）直接 `g_MapConfig.pop(地图号)`——整张地图的配置被丢掉，下次再从资源包读。
- 关卡池 `cl_wardata.wm3001.CLevelCtrlElement.m_LevelCtrlConf[幕]['CtrlInfo'][关序]`（`CL/cl_wardata/wm3001.py:661-`，类属性、普通 dict）：
  `NormalStore`（关 id 元组）、`MediumStore`、`HardStore`、`NormalFilter[关id] = {PlayerCnt, RoundInfo, UnSpawnRuleInfo, ChooseAction}`、
  `LevelChooseWeight[关id]`、`NormalWeight[游戏类型]`、`Ratio`。`CLevelCtrlElement.__init__` 取 `oData.m_LevelCtrlConf`（`cl_warmgr/levelctrl.py:42`），
  所以每局开始时才读，类属性改了下一局生效。

## 选关逻辑（`CL/cl_warmgr/levelctrl.py`）

`GetTransferInfo`（`:430-480`）每次从 `CtrlInfo[关序]` 里选 2 个：

1. `DaobiaoLevelFilter`（`:645`）按 `NormalFilter[关id]` 过滤人数 / 周目 / `ChooseAction`；不在 `NormalFilter` 里的关不过滤。
2. 去掉本局已走过的（`m_MainLevelRecord`）。
3. 剩下的数量 ≥ 2：`ChooseFightLevelRule`（`:545`）按 `Ratio` 选难度档，再 `ChoosePerFightLevel`（`:571`）按**关 id 的百位数字（游戏类型）**
   在 `NormalWeight` 里取权重——**百位不在 `NormalWeight` 里的关永远选不到**；然后按 `LevelChooseWeight`（缺省 10）选。`Ratio[0]` 为 0 时普通档永远选不到。
4. 剩下的数量 < 2：`ChooseFightLevelRandom`（`:527`）直接按 `LevelChooseWeight` 加权随机（不看 `Ratio` / `NormalWeight`）；
   只有 1 个候选时就只给 1 个（原版也有只有一关的池，如 `wm3001.py:1547` 的 `(1501102,)`）。

→ `exclusive`：把 `NormalStore` 换成只含 mod 关、`MediumStore` / `HardStore` 清空，就只会抽到它。

## 编号规则

- 关 id 7 位。**第 2 位是幕号**（`GetLevelLayer`：`iLevel // 100000 % 10`，`levelctrl.py:737`），**百位是游戏类型**（`GetLevelTypeInFight`：`iLevel // 100 % 10`，`:806`；1 = 歼灭 `GAMETYPE_DESTROY`，`cl_cscommondef/cs_fight.py:561`）。
  第 1 位没有任何判断（现有关 id 首位只有 1、7、9）。
- **选定：首位 8，格式 `8 幕 0 0 类型 序号(2 位)`，范围 8000000–8999999**，例如第 1 幕歼灭关 `8100101`。不与任何现有关冲突；
  SDK 校验范围、第 2 位 = `layer`、百位 ≠ 0（0 是准备室 / 无类型）；运行时再校验百位在目标池的 `NormalWeight` 里、`Ratio[0] > 0`（`exclusive` 除外）。
- 地图号 7 位、经 4 字节字段发给客户端（`cl_scene/__init__.py:30`），新关用现有地图所以不涉及。

## 要写的表（`_level.py`）

| 表 | 写法 | 依据 |
|---|---|---|
| `load.g_LevelConfig[id]` | `{map, arealine, topology}`（`arealine` 由 `rooms` 生成；`roundfilter` 缺省不写，任何周目都能选；like 关里没有线路的占位区域如 `99` 保留） | 关卡节点读 `arealine` / `topology`（`levelline/baselevelnode.py:539-557`） |
| `load.g_Map2Level[map]` | 加入 id | `LoadAllConfig` / `GetAllMapList` 用 |
| `g_MapConfig[map]['level'][id]` | `CLevelJsonUnit(like 关的 levelinfo 记录)`；`info=` 给了就用那份 JSON | `GetLevelConfData` 优先取它（`load.py:105-108`）；没有记录就走后备路径 |
| `g_MapConfig[map]['line'][线路名]` | `CLineJsonUnit(mod 目录里的线路 JSON)` | 见下 |
| 池：`NormalStore` / `LevelChooseWeight` / `NormalFilter` | 加入 id、权重、一条默认过滤项；`exclusive` 时 `NormalStore` 只含 mod 关、`MediumStore` / `HardStore` 清空 | 选关逻辑，见上 |

**线路怎么到达逻辑层**：mod 的 Python 在游戏里只能 import pyc（`_finder` 拒绝 `.py`），但读普通文件没有限制——引导代码自己就是 `open()` 读
`session.json`（`runtime/bootstrap.py`），`_finder.load_code` 也是 `open(...,'rb')`。session 里每个 mod 有 `dir`，所以运行时直接读 mod 目录里的 JSON
（`io.open(..., encoding='utf-8')`），不做内联生成模块：JSON 保持可读、打包产物就是源文件原样复制、指纹覆盖全部文件。线路名取
`gfmod_<modid>_<相对路径去掉扩展名>`，同一张地图里唯一，不与原版重名。

**钩子**（`_hooks.wrap`，每局创建前重新装）：
- `load.LoadBaseResource` 之后补登记（`Init()` / `ReloadMap()` 重建了 `g_LevelConfig` / `g_Map2Level`）；
- `load.LoadLevelResource` 之后把 mod 关的 levelinfo 单元补进 `g_MapConfig[map]['level']`（地图被 `ReleaseLevelConfig` 丢掉重载后也会补回）；
- `load.LoadLineResource`：mod 线路直接用缓存的 JSON 建单元，不去资源包读（`ReloadLine` 也经过它）。

`CLevelJsonUnit` / `CLineJsonUnit` 构造时会原地改 JSON（`TransferSpawnRule` 改 `param`，`unitobj.py:44-52`），所以每次都从缓存的原始 JSON 深拷贝一份再构造。

## 客户端

- **注入的是哪个解释器**：加载器经 `EngineLogicLink.CallPyFunc` 把引导代码送进逻辑层解释器（零售版实测可用，22 KB 到 1.4 MB 的 base64 都被执行），这个解释器里
  `C_logic` 可导入，`lib_flag.g_IsLogicLayer = 1`（`clinterface/cllib/lib_flag.py:34-38`）。`load.Init()` 里 `LoadAllConfig()` 只在**非**逻辑层执行（`load.py:160`），
  所以逻辑层是按需懒加载，没有"客户端侧 Python 也要注册"的问题。
- 客户端（Unity）认识关 id 的表：`levelconfigdata`（名字、`LevelID`、`Info` 说明，只用于显示）、`levelchoosedata_3001`（GM / 选关界面）、`leveladditiondata_3001`、
  `levelnotifydata_3001`。**只补 `levelconfigdata`**：克隆 like 关的行（没写 like 就取同幕同游戏类型 id 最小的原版关），改 `LevelID` 与名字。
  场景按逻辑层发来的地图号加载，不依赖关 id。其余几张是 GM 选关 / 引导提示用的，缺行不影响选关与进关（游戏内待验证）。
- `levelnotify.notifypos` 按 地图号 → 线路名 给出提示位置；mod 线路名没有行，游戏内待验证客户端对缺行的处理。

## 存档

关 id 写入长期存档的点（SC）：

| 写入点 | 存什么 | 读档 / 展示时 |
|---|---|---|
| `container.warrecordcon.CWarRecordContainer.DealRecordReport`（`warrecordcon.py:80`，`R_Record` → `roomsub/playerop.py:203`） | 存档点：`SavedRecord['Level']['LevelID']`、`['Drop']['LEVEL']` | 读档时 `levelctrl.InitLevelNode` 直接用该 id `CreateMainLevel`（`levelctrl.py:146-156`）；id 不存在时 `GetLevelConfData` 报"关卡不存在"并返回空配置，关卡创建失败 |
| `roomsub.playerop.WarLevelReport`（`:25`）→ `warresultcon.RecordHistoryLevel`（`warresultcon.py:307`） | "已玩关卡"记录 `LR`、`Li` / `HI` 最近两关 | 只当集合 / 标记用，不会据此创建关卡 |
| `roomsub.playerop.WarEndReport`（`:84`）→ `warresultcon.py:1521` | 近期战绩的 `CurLv` | 发给客户端显示 |

**选定：mod 关 id 不写进存档，也不换成任何原版关 id**（以前换成 like 关，属于拿原版号顶替 mod 内容，已删）：
- 存档点（`DealRecordReport` 包装）：`Level.LevelID` 或 `Drop.LEVEL` 是 mod 关时**不写这个存档点**，上一个存档点保留；之后同一局只带 `Hero` / `Drop` 的部分更新
  （`UPDATE_RECORD_HERO / DROP`，`saveelement.py:456,485,567,644`）是对那个没写的存档点的增量，也不写，否则会把后来的英雄 / 掉落拼进旧存档点。
  读档只读写进去的存档点（`levelctrl.py:146-156`），旧存档点里全是原版关，卸不卸 mod 都能读。代价：在 mod 关上退出会回到上一个存档点。
- 已玩关卡（`RecordHistoryLevel`，`warresultcon.py:307-331`）、最远到达（`UpdateVisit`，`:383-416`，存档列表显示它的关 id，`steamlogin/archive.py:246-257`）：mod 关的条目不记。
  这两处只当集合 / 标记 / 显示用，缺条目就是"没玩过 / 没到过"；关卡结束战报本身不改，按关累计的时长、伤害、击杀照常。
- 近期战绩的 `CurLv`（`warresultcon.py:1521` 直接 `dReport['CurLv']`，`GetClientData` 直接取 `m_Data['CL']`，`:1611`）是必填，结束在 mod 关上时**整条战绩不写**
  （连同局中已建的那条未完成记录，`RemoveWarByIndex`，与游戏自己删无效战绩同形）。结算界面看到的是真实的 mod 关（客户端有它的 `levelconfigdata` 行）。

## 运行时行为

- 与怪物相同：两阶段（先 `prepare` 校验并建好，再写表），写表过程有事务，出错整轮还原；`begin_round` 先撤销上一轮对 `g_LevelConfig` / `g_Map2Level` /
  `g_MapConfig` / 关卡池的改动，所以去掉声明后下一轮就是原版状态。
- 池的改动：对 `m_LevelCtrlConf` 做"逐层复制 → 改 → 重新绑定"，记住原池对象，原池被游戏重建时（拿到的池不是我们造的）直接以新的为准。
- 同一个池里不能同时有 `exclusive` 与非 `exclusive` 的 mod 关；多个 `exclusive` 关共享一个池。
