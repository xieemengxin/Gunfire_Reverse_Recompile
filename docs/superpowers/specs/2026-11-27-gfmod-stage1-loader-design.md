# GFMod 第一阶段设计：运行时加载器、打包工具、双层注册接口

日期：2026-11-27　状态：待审

## 1. 意图

给《枪火重生》做一个 mod 平台，让开发者用 Python 给游戏加新内容（最终覆盖关卡、人物、
武器、秘卷、天赋、赛季内容、UI），装了同一套 mod 的玩家可以 P2P 联机。

整个平台分六个阶段，每个阶段单独设计：

1. **加载器 + 打包工具 + 双层注册接口，用一把新武器打通单机和联机（本文）**
2. 资源导入：PNG / glTF 直接导入，AssetBundle 作为第二档
3. 秘卷、天赋、灵佑、人物、怪物、赛季内容的注册接口
4. UI
5. 关卡和地图（含碰撞、寻路）
6. 面向不会 Python 的用户的 skill

第一阶段的目的是把"骨架"立起来并证明它成立：mod 是一个文件夹，游戏文件一个字节不动，
逻辑层和客户端各登记一次的事由平台替作者做掉，联机双方的 mod 不一致时明确拒绝。

## 2. 目标 / 非目标 / 反目标

**目标**

- mod 以文件夹形式放在 `BepInEx/mods/<id>/`，启动游戏即生效，删掉文件夹即卸载。
- 作者只写一份 Python 声明，平台同时完成逻辑层和客户端的登记。
- 一把新武器（复用现有武器的外观）在单机里能获得、能开火、名称描述显示正确。
- 两台装了相同 mod 的机器能 P2P 联机使用这把武器；mod 不一致时拒绝开局并给出可读提示。
- 多个 mod 可以共存；ID 冲突、依赖缺失在加载时报错，不带病运行。
- 打包工具在 Windows 和 macOS 上都能用。

**非目标（后续阶段）**

- 自定义模型、贴图、图标、特效（第二阶段）。本阶段的新武器外观一律复用现有 `Shape` / `IconID`。
- 武器以外的内容类型、UI、地图。
- mod 管理界面、在线分发、自动更新。

**反目标（做成这样就算失败）**

- 修改或替换游戏自带文件（fls、assetbundle、dll）。
- 去对抗、屏蔽或躲避官方服务器的检测与推送代码。平台不做这件事。
- 卸载 mod 后，玩家的长期进度（解锁、图鉴）打不开或带着原版不认识的 ID。
- 为某一个 mod、某一个 SID 写特例。

## 3. 约束（来自对游戏的分析）

逻辑层（`m1logic4.dll`，魔改 CPython 3.6）：

- 入口是 `cli_init.ClientInit`，之后一切调用经 `clc_cmd.OnLogicCommand` 分发。
- 导入机制是原版的，只有 zipimport 被改成读 fls。`sys.meta_path`、`marshal.loads`、`exec`、
  `open`、`os` 可用；`compile()` 被阉割，所以 mod 必须预先编译成游戏的 pyc 格式。
  同一目录里不能同时出现 `.py`（源码加载器排在前面，会调用被阉割的 `compile`）。
- 游戏自带一条客户端调逻辑层的白名单通道：C# 的 `EngineLogicLink.CallPyFunc(func, json)`
  → `clc_rpc.OnClientCall`，白名单里有 `cl_interface.UpdateLogicScriptByteCode`
  （base64 → `marshal.loads` → `exec`）。
- 内容是运行时查表：`cl_platformdata/pc/__init__.py` 里的"SID → 目录"字典，加按命名约定的
  懒加载，加载结果缓存在模块级字典（如 `cl_item.g_ItemModule`）。
- 武器的主表是 `pc.g_ItemPath`，次级表有 `g_WeaponLock / g_WeaponUnlock / g_WeaponPut /
  g_WeaponInternalPut`、`cl_putdata` 的投放快照（改完要调 `cl_putdata.Init()`）、每局按英雄
  计算的可用集合、各战场的掉落权重、商店可售缓存。
- 部分表可能被 `cl_only.ReadOnly` 包成只读（取决于运行标志 `g_IsStableRun`，零售版取值未验证）。
- 逻辑层发给客户端的只有数字：武器是 `SID`（4 字节）和 `Shape`（2 字节）。
- 每局由 `cl_interface.CreateLogicGame` 创建，`ReleaseLogicGame` 销毁。模块级表跨局存活，
  战场管理器（WarMgr）每局重建，挂在它上面的事件监听每局都要重挂。
- 官方服务器会在登录时经同一条 `exec` 通道推送代码，可能重新定义游戏函数。

客户端（Unity 2018.4.36f1，IL2CPP，LWRP）：

- 约 220 张 `TableData.*` 表，`GetData()` 返回 `Dictionary<int, 数据类>`。武器用
  `itemdataclass`，字段含 `ID / Name / Desc / Shape / IconID / WeaponType / Quality` 等。
- 文本经 `TableDataManager` / `MultilanguageData` 查询，后者有专门的 mod 文本字典
  （`m_ModNormalDataDict` 等，官方语言 mod 通道用的就是它）。
- 类名来自旧版本的导出，当前版本可能有出入，实现时以 BepInEx 生成的 interop 程序集为准。

联机：

- 每个端都加载同一份逻辑，战斗只在主机上创建。各端用 `C2GSGetFightData` 从本地存档生成
  出战数据（一个字典，`marshal.dumps` 后经 P2P 发给主机），主机在 `C2GSCreateFight` 里
  读出并开局。游戏没有内建的脚本一致性校验。

## 4. 做法

考虑过三种：

- **A. 构建期回包**：把 mod 编译后替换 fls 和 assetbundle。链路现成，但游戏一更新就失效，
  两个 mod 改同一个文件无法共存，卸载要还原原包。
- **B. 运行时加载器**：游戏文件不动，插件在启动时把引导代码送进 Python 解释器，mod 通过
  注册接口加内容。前期投入最大，但能共存、能卸载、耐更新。
- **C. 文件覆盖层**：钩住读文件的地方整文件替换。能改任何东西，但冲突和更新问题同 A。

**选定 B**（用户决定）。C 的"整模块覆盖"留到后续阶段作为 B 里的一个后门，A 不再作为
面向 mod 作者的路径。

## 5. 组成

```
modkit/
  loader/      C# BepInEx 插件 GFMod.Loader
  runtime/     Python 包 gfmod（随插件分发，已编译成游戏 pyc）
  sdk/         命令行工具 gfmod（Python）
  examples/    示例 mod
```

### 5.1 mod 的形态

```
BepInEx/mods/example_gun/
  mod.json            {"id","name","version","requires":[...],"gfmod": "1"}
  logic/              编译后的 .pyc（作者的源码目录在别处，不随 mod 分发 .py）
  client.json         打包工具生成：客户端表要加的行、文本
```

作者的源码：

```python
# src/logic/guns.py
from gfmod import weapon

@weapon(sid=1901, base=1002,
        name={"SimpleCN": "试作一型", "English": "Prototype I"},
        desc={"SimpleCN": "……", "English": "…"})
class Prototype1:
    m_ItemAttr = {...}        # 只写与 base 不同的部分
```

- `base` 指一把现有武器：逻辑类继承它的配置类，客户端行复制它的行后覆盖声明的字段。
  本阶段 `Shape` / `IconID` 只能来自 `base`。
- 装饰器的参数必须是字面量。打包工具用 `ast` 静态读出这些参数生成 `client.json`，
  不执行作者代码（游戏模块在打包机上不存在）。

### 5.2 打包工具 `gfmod`

- `gfmod new <id>`：生成骨架。
- `gfmod build`：语法检查（Python 3.6）→ 用 recompiler 把 `.py` 编成游戏 pyc → 静态提取
  声明生成 `client.json` → 检查 SID 是否在保留区间、mod 内是否重复 → 输出 mod 文件夹。
- `gfmod install <游戏目录>`：复制到 `BepInEx/mods/`。

recompiler 目前只有 macOS 版（`tools/m1logic_python3.6_macos`）。本阶段要补一个
Windows x64 版，从 `m1logic_recompiler/` 同一份源码构建，并用现有的
`payload_equivalence_check.py` 和 `pycdc_samples` 验证两个平台产物一致。

### 5.3 插件 `GFMod.Loader`

启动时：

1. 扫描 `BepInEx/mods/*/mod.json`，按 `requires` 排序；缺依赖、`id` 重复、SID 跨 mod 冲突
   → 记日志并整体不启用（不做"部分启用"）。
2. 计算指纹：对排序后的 `(id, version, 各文件 sha256)` 再取 sha256。
3. 客户端表加载完成后，把各 mod `client.json` 里的行加进对应的 `TableData` 字典，
   文本加进 mod 文本字典。
4. 逻辑层初始化完成后，经 `CallPyFunc("cl_interface.UpdateLogicScriptByteCode", ...)` 送入
   引导代码。引导代码很小：只负责把 `gfmod` 运行时所在目录和 mod 目录、指纹告诉 Python，
   并安装模块查找器；其余代码都从磁盘加载。

插件基于用户的 BepInEx 6 IL2CPP 分支（Il2CppInterop），不依赖 GuGuMod，但必须能与它装在
同一个 BepInEx 目录里共存；不使用任何硬编码的函数地址。

### 5.4 Python 运行时 `gfmod`

- **模块查找器**：插到 `sys.meta_path` 最前，只认 `gfmod` 和 `gfmods.<id>.*` 两个前缀，
  读磁盘上的 `.pyc`，去掉头部后 `marshal.loads` + `exec` 进模块字典。其他名字一律不管，
  不影响游戏自己的导入。
- **注册表**：`@weapon` 只是把声明记下来。真正写表发生在"应用"这一步：
  - 生成继承 `base` 配置类的新类，放进查找缓存（`cl_item.g_ItemModule` 一类），并在
    `g_ItemPath` 登记，使两条查找路径都能命中。
  - 补齐次级表：投放、默认解锁、掉落权重、商店可售缓存，然后 `cl_putdata.Init()`。
  - 写表统一用"复制 → 修改 → 重新绑定模块全局"的方式，这样无论原表是否只读都成立，
    不需要按表判断。
- **应用时机**：加载时应用一次，并在每次 `CreateLogicGame` 之前再检查并补一次（幂等）。
  这样官方推送的代码即使重建了某张表，下一局开始前也会恢复。
- **每局钩子**：`@on_game_start` / `@on_game_end`，供 mod 在战场管理器上挂事件监听
  （监听随战场销毁失效，所以必须每局重挂）。函数包装（改已有函数的行为）本阶段只提供
  最小的 `wrap(module, name)`，同样在每局开始前幂等地重新套上。
- **出错隔离**：单个 mod 的导入或应用抛异常时，记录完整异常栈，整套 mod 不启用，游戏按
  原版继续。不允许"半套 mod"进入联机。

### 5.5 SID

- 作者在声明里写固定 SID。不做自动分配：SID 会出现在双方的网络包和本局状态里，必须在
  所有机器、所有 mod 组合下都相同。
- 武器的可用区间是 1001–1999 里游戏没占用的号：客户端用写死的范围判断一个 ID 是不是武器
  （实测结论，见 `modkit/docs/weapon_tables.md`），所以不能另划一段。加载时检查与游戏现有物品是否冲突。
- 掉落权重不能按武器指定：游戏的掉落池对可用武器等权重，声明里不提供这个参数。
- 跨 mod 冲突在加载时报错，指出是哪两个 mod。

### 5.6 存档

分两类处理（用户决定）：

- **长期进度**（解锁、图鉴）：mod 内容不写入。新武器在 mod 启用期间视为默认解锁，解锁状态
  由运行时在内存里提供。实现时要确认图鉴、战报、结算这几条写存档的路径不会带出 mod 的 SID，
  带出的在写入前滤掉。
- **局内中途存档**：照常写入 mod 武器自己的 SID，不做替身（替身会让原版武器和 mod 武器
  互相顶替）。后果是：带着 mod 武器存的那一局，卸载 mod 后不保证能继续，这一点写进 SDK 文档。

### 5.7 联机握手

- 每个端在自己的出战数据字典里加一项 `GFMod: <指纹>`（没装 mod 的端没有这一项）。
- 主机在开局前比对所有人的指纹与自己的是否一致。不一致 → 不创建战斗，并让各端看到
  "mod 不一致：<谁> 缺少/多出 <哪些 mod>"（为此出战数据里同时带 mod 的 `id@version` 列表）。
- 对方是没装加载器的纯原版（用户决定：拒绝）：原版端不会比对也不会提示，所以由装了 mod
  的一方负责——没有收到对方对相同指纹的确认，就自己退出这一局并提示"对方未安装相同的 mod"。
  规则只有一条：装了 mod 只能和指纹相同的人联机，想和原版玩家玩就先移走 mod 文件夹。
  不做"本局自动停用"，写表也因此不需要支持按局撤销。

### 5.8 生效范围

mod 在单机局和 P2P 房间里生效（用户决定）。对官方通道采用工作量最小的做法（用户决定）：
平台不修改、不拦截、不过滤任何发往或来自官方服务器的数据，包括代码推送和结算上报，
也不隐藏自己。已知风险：官方推送的代码有能力检查进程环境并让游戏退出，装了 mod 的玩家
要自己承担这个风险，SDK 文档里要写明。

## 6. 验收

1. `gfmod build` 在 macOS 和 Windows 上对示例 mod 产出相同的 pyc。
2. 单机：装上示例 mod，新武器能通过掉落获得，名称描述按当前语言显示，能开火，数值符合声明。
3. 删掉 mod 文件夹后启动：游戏与原版一致，存档可正常读取，里面没有 mod 的 SID。
4. 两台机器装相同 mod：P2P 联机，双方都能看到并使用新武器。
5. 一台有、一台没有（或版本不同）：开局被拒绝，双方看到指出差异的提示。
6. 故意写错的 mod（导入时报错、SID 冲突、缺依赖）：日志里有明确原因，游戏按原版运行。
7. 连续开两局：第二局里新武器仍然可用。

验证环境：游戏装在 Windows 机器上，可经 `ssh CFT-Win` 远程构建、放文件、启动游戏、取日志。
游戏启动后会自动重启一次，进入主界面之后的操作需要人来做。因此：

- 只依赖"游戏启动到主界面"的检查（第 8 节的前置确认、加载器是否装载、表是否写入、
  模块是否导入）由实现者远程完成，用日志判定。
- 需要进入战斗的第 2、4、5、7 项做成小 demo，由用户实际操作测试。

## 7. 后续阶段的已知信息（本阶段不做）

- 逻辑层自己集成了场景：`C_frscene` 提供 `Scene_Load`、`SetMapResPath`、`LoadHotSceneRes`、
  `LoadHotPxSceneRes`，以及一组寻路（`Scene_NavMeshRayCast`、`Scene_CurvePathDataInMesh` 等）、
  飞行寻路（`Scene_FlyNav*`）和物理查询接口。地图数据（navmesh / pxsc / hidepos / flynav）
  在 `mdataN.fls` 里。
- 游戏目录自带 `RecastTool64.dll`，导出 `initCookNavMesh / addStaticObjData / addAreaBound /
  cookNavMesh / getGSettings / loadNavMesh / findSlicePath` 等，是一个带烘焙功能的 Recast 封装，
  输入涉及 `.obj` 和 `.gset`。它烘出来的格式是否就是逻辑层读的格式，还没有验证；
  碰撞数据（pxsc）怎么生成也还没有着落。这是第五阶段的首要问题。
- 客户端关卡是 Unity Scene bundle，场景加载后按逻辑层消息摆放区域和障碍。

## 8. 留给实现者的

可以自行决定：目录内的文件划分、C# 钩子的具体挂点、日志格式、`client.json` 的结构、
SID 保留区间的具体数值、握手提示的呈现方式。

实现时必须先确认的（任何一项与本文假设不符，回来改设计）：

1. `CallPyFunc` 这条通道在当前版本可用，以及单次能送的数据量上限。
2. 自定义模块查找器在零售版里工作正常。
3. 当前版本客户端表、文本字典的实际类名和加载完成的时机。
4. 零售版 `g_IsStableRun` 的取值（只影响验证方式，不影响写表做法）。
5. 5.7 里客户端从哪里得到主机对指纹的确认（房间信息，或主机的开局回包），以及"自己退出
   这一局"用游戏已有的哪条退出路径。
6. 5.6 里写存档的各条路径。
