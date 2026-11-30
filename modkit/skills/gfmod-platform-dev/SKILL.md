---
name: gfmod-platform-dev
description: 修改 GFMod 平台本身时使用（不是写 mod）——改加载器 modkit/loader（C# BepInEx 插件）、逻辑层运行时 modkit/runtime（游戏内 Python 3.6）、SDK modkit/sdk、开发控制台、Unity 工程或资源 / 地图工具；含仓库结构、平台硬规则（il2cpp 字典不用 foreach、Harmony 重载写参数类型、被裁剪方法、初始化期不碰游戏表、逐类补丁 PATCHFAIL、3.6 语法与 encoding、不顶替原版 ID）、测试与验收命令、测试机安全边界与装机、提交规范、IDA / 反编译源码的只读约定。
---

# 修改平台（加载器 / 运行时 / SDK）

写 mod 的规范在其它 `gfmod-*` skill；这里是给改平台的人。路径相对 `modkit/skills/gfmod-platform-dev/`。

**先读 [reference/engineering.md](reference/engineering.md)（开发与调研准则：不过度防御、先复用 / 单一数据源 / 统一模型、结构与改动范围、根因与证据、验证与如实汇报、调研产出）和 [交接文档](../../docs/handoff.md)。**

## 仓库结构（`modkit/`）

| 目录 | 内容 |
|---|---|
| `loader/` | BepInEx 插件 `GFMod.Loader`（C#，Il2CppInterop）：扫描 mod、算指纹、补客户端表、拦资源、表现；`build.sh` 打成 `out/plugins/GFMod.Loader`（dll + `bootstrap.b64` + 运行时 pyc） |
| `api/` | `GFMod.Api`：mod 的 C# 插件引用的公共接口（只有接口与特性），随加载器放进 `out/plugins/GFMod.Loader/`；只做向后兼容的新增（docs/csharp_plugins.md） |
| `loader.tests/` | 加载器的离线测试（`dotnet run`）：纯逻辑测试 + 静态检查 `StrippedCheck`、`InitSafetyTests`；`plugins/` 是 C# 插件测试用的小程序集；`dotnet run -- stripped <dll>` 检查任意插件 dll |
| `runtime/` | 游戏解释器里运行的 Python 包 `gfmod`（`bootstrap.py` 引导）；`tests/` 用假游戏（`fakegame/`）测 |
| `sdk/` | `gfmod` 命令（`gfmod_sdk/cli.py`）：new / build / install / export / build-map / run / install-devtools / game-ids / pack / market-* / skills；`tests/` |
| `devconsole/` | 开发控制台插件 `GFMod.DevConsole`（进程内 recompiler）；`hosttest/` 宿主验证 |
| `assets/`、`maps/` | 资源导出 / 核对工具 `gfassets`、地图工具链 `gfmaps`（各自有 `tests/`） |
| `unity/` | Unity 2018.4 工程（打资源包、地图场景） |
| `dev/` | `win.sh`（测试机部署 / 启停 / 读文件）、`client_calls.py` 等客户端分析脚本、`build/`（被 git 忽略的产物） |
| `docs/` | 各专题的规范与依据；`skills/`：给编码代理的 skills（本目录） |
| `examples/` | 示例 mod（也是集成测试的输入） |

## 硬规则

1. **不顶替原版 ID**：平台不得以任何形式让 mod 内容顶替原版 ID（换 `m_SID`、临时换 SID、技能别名、存档 / 战绩写成原版号、以原版号进表或进池）。
   新功能只能走从零路径，借用仅限模板 / 模型 / 动画 / 表现资源。克隆式声明（`@hero(base=)`、`@attack`、`@weapon(base=)`）已删除，SDK 构建与运行时都报错并指向从零写法。存档 / 战绩层现在**一律丢掉** mod 内容、不换成原版号（近期战绩里自己是 mod 英雄的那局整条不写、队友只去掉那一项；存档点在 mod 关 / mod 幕 / 插入的关序上不写；已玩关卡与最远记录去掉 mod 条目；`_savefilter.py`）；命中特效表给 mod 武器补自己号的行、不再换号。剩下的顶替 ID 实现由审计清点后再改，新代码不得再加。
2. **不用 `foreach` 遍历 il2cpp 字典**：interop 下值类型枚举器会让进程直接崩（实机登录时闪退）。按已知键 / 小整数范围探测（`ClientTables.cs`）。
3. **Harmony 补丁目标有重载时必须写参数类型**（`[HarmonyPatch(typeof(X), "M", new[] { typeof(…) })]`），否则 `PatchAll` 抛 Ambiguous match。
4. **不调用被裁剪的引擎方法**：interop 按完整 Unity 托管库生成，游戏裁掉的方法照样能编译，运行时才抛 `Method unstripping failed`（实机：`Physics.CapsuleCastAll`）。
   `loader.tests` 的 `StrippedCheck` 拿 dll 引用的每个方法对照 Il2CppDumper 的 `dump.cs`；确认过能用的例外登记在 `StrippedAllow.cs` 并写理由。
5. **插件加载期 / 表就绪前不访问游戏表**，也不碰静态构造会读表的类型（实机：给 `StateManager` 打诊断补丁，插件加载即崩）。
   `InitSafetyTests` 从初始化入口沿 IL 调用图查；补丁目标的类初始化要在 `InitAllow.ClassInitReviewed`（写依据）或 `ClassInitReadsTables`（禁止）里；读表的可达方法要在 `InitAllow.Reads` 登记时机理由。
6. **补丁逐类安装**：某个补丁类出错只丢掉它自己并记 `PATCHFAIL <类>: <原因>`（`Plugin.cs`），不影响别的。
7. 客户端 `TableData.X.GetData()` 每次返回新字典：在取表函数返回时补行（Postfix），不能改一次了事。
8. **运行时是 Python 3.6**：不用 3.7+ 语法；文本 `open` 一律写 `encoding`（游戏内缺省编码随系统区域，中文 Windows 是 GBK；`runtime/tests/test_console.py` 静态检查 `gfmod/` 与 `bootstrap.py`）。
   exec 通道里的引导代码跑在函数体内：推导式看不到同段代码的名字，引导代码要平铺。
9. **规格只有一份**（单一数据源，见下节）：节点种类、表现步骤、禁止表、号段、地图键、英雄角色名、缺省 shader、界面缺省尺寸、通道号、语言回退……
   **新增或修改规格只改权威来源，再跑生成**（`python3 -m gfmod_sdk.spec_export`，加载器 `build.sh` 每次构建先跑），不在加载器 / 运行时 / 工具里另抄一份；
   暂时还留着的副本（并行改动中的文件、离线工具、Unity 工程）在 `sdk/tests/test_platform_spec.py` 的 `COPIES` 里登记、逐项双向比对。
10. 逻辑层是权威：客户端只做表现与本机输入，两层同一公式的东西（技能参数修正、霰弹散布…）两边各有测试用同一组数。
11. 修问题找统一模型或可验证机制，不做针对个例的特判；结论要有依据（反编译源码 `文件:行`、IDA 地址），写进对应的 `modkit/docs/*.md`。
12. 游戏会把客户端报错上传官方（日志里 `upload error info success!!`）：不要让平台在正常流程里刷异常。
13. **mod 的 C# 插件**（`loader/CSharpPlugins*.cs`）：不改 BepInEx；每个 mod 一个**不可回收**的加载上下文（可回收的上下文不能封送委托，`ClassInjector` 与 Il2CppInterop 的原生补丁都要封送）；
    插件的 `OnLoad` 在 `Plugin.Load` 里调——同样受"初始化期不碰游戏表"约束，读表的事放 `GameReady`；插件加载失败按全有或全无回滚；`GFMod.Api` 是对外接口，只加不改。
    保留程序集名两处同值（`CsharpRules` / SDK `csharp.RESERVED_*`，测试核对）。
14. **版本只在一处定义、新增功能必须递增版本**（下一节）。

## 版本与功能表

- **唯一来源**：`sdk/gfmod_sdk/data/loader_features.json` 的 `loader_version` / `api_version` / `structure`。加载器与 `loader.tests` 编译时由 `loader/GFModVersion.props` 生成 `LoaderVersionInfo`
  （`[BepInPlugin]`、`CsharpRules.LoaderVersion`、`Workshop.LoaderVersion`、`ctx.LoaderVersion`、联机指纹都取它），`GFMod.Api` 的程序集版本取 `api_version`（`ApiInfo.Version` 是 `static readonly`，读程序集版本）。别处不另写版本号（SDK `test_loader_features.py` 查源码）。
- **新增 `GFMod.Api` 接口、client.json 字段 / 取值（节点种类、表现步骤、准星样式、形态 forbid…）、mod.json 键、逻辑层 `gfmod` 接口 => 必须递增 `loader_version`**（新增接口同时递增 `api_version` 并在 `api` 里登记），
  在 `features` 里登记 `since = 新版本`（client.json 新字段还要加进 `client.keys` / `maps` / `values`），再把新版本与 `features.table_digest()` 加进 `sdk/tests/test_loader_features.py` 的 `SNAPSHOTS`。
  守门：SDK 测试设 `GFMOD_STRICT_FEATURES=1`，每次测试构建出的 client.json 有没登记的路径 / 取值就失败；`test_snapshot_bumps_with_table` 在表变了而版本没变时失败；
  `loader.tests` 的 `VersionTests` 核对功能表的节点种类 / 步骤 / 准星样式 / forbid 与 `SkillMath.Kinds / Steps`、`CrosshairModel`、`ModeLogic.ClientForbid` 一致、生成的版本与功能表一致。
- `gfmod build` 据此推算每个 mod 的 `min_loader`（`features.required`）；加载器对所有 mod 查 `min_loader` 与结构版本 `gfmod`（`LoaderCompat`），不满足只剔出那个 mod（状态"需要加载器 ≥ x.y"）。
  改了 client.json 的结构、旧加载器读不懂时递增 `structure`。联机指纹带加载器版本与运行时 pyc 哈希（`PlatformStamp`），`ModScanner.Protocol` 只在指纹算法本身变时递增（市场的单个 mod 指纹也用它）。

## 单一数据源（`platform_spec.json` → `Spec.g.cs`）

- 权威来源都在 Python 侧：`skillspec.py`（= 运行时 `_skillspec.py`，两份逐字相同：节点种类、表现步骤、hold 步骤、特效别名、aim 形状、触发方式、W 属性、禁止表、仪表量、
  按键、怪物技能、语言回退、C# 通道号）、`uispec.py`（= `_uispec.py`：控件缺省尺寸、锚点、颜色、版式常量、界面通道号）、`build.py` / `effects.py`（号段、偏移、英雄角色名 / 缺省 shader、状态种类）、
  `maps/gfmaps/build_map.py` 的 `MAP_KEYS`（地图键）。只在 C# 里用的常量（场景层掩码 `0xC1000001`、射线掩码、开镜技能号）登记在 `spec_export.CLIENT_AUTHORITY`，那里就是权威值。
- `sdk/gfmod_sdk/spec_export.py` 导出 `sdk/gfmod_sdk/data/platform_spec.json`（每节带 `_source`），再生成 `loader/Spec.g.cs`（`Spec.<节>.<名字>`，号段是 `Spec.Ranges.<名字>Min / Max`）；两份都入库。
  `loader/build.sh` 每次构建先重新生成；`--check` 只核对不写。生成物落后于权威定义时 `test_platform_spec.py` 失败。
- 加载器里的集合 / 常量写成 `= Spec.X.Y`（保留原来的名字给调用处用），不再手抄；运行时 / SDK 的其它模块引用 `skillspec` / `S.<名字>`；跨层的副本（运行时号段常量、离线预览、gfassets、Unity）由测试核对。
- 改规格的步骤：改权威来源 → `python3 -m gfmod_sdk.spec_export`（或 `loader/build.sh`）→ 新增的副本 / 新项在 `test_platform_spec.py` 登记 → 跑验收。

## 已知的坑（实机踩过；每条的判据在日志里）

上面"硬规则"已含：il2cpp 字典不能 `foreach`、Harmony 重载要写参数类型、被裁剪方法（`Physics.CapsuleCastAll`）、插件加载期不碰游戏表（`StateManager` 类初始化会读表）。另有：

- **替身 shader 不进包**：工程里用同名替身 shader 打材质，打包时替身被丢弃，包里材质的 shader 引用是断的（运行时是粉红 / 不渲染）；加载器按游戏 shader 表给材质重新指定游戏的 shader。判据 `GFDIAG shader-missing`；两类 shader 的写法见 `gfmod-hero`。
- **`Shader.Find` 在角色加载前找不到资源包里的 shader**：游戏的 shader 在 shader 包里、角色加载之前包还没载入，`Shader.Find` 返回 null。加载器改为从游戏 shader 包按路径取（`shader-source` / `shader-source-missing` 判据，见 `gfmod-debug`）。
- **材质只走 `ModMaterials`**：英雄 / 武器 / 怪物 / 地图 / 开火特效的 mod 材质统一经它换 shader（按游戏 shader 表取，不按材质上的名字 `Shader.Find`——替身丢弃后名字读不到，找到的是错误 shader）；规则只在 `sdk/gfmod_sdk/data/material_rules.json` 一份（编进加载器，Unity 构建入口的副本由测试核对；构建期 PBR 转换 `gfassets.pbr`、离线预览 `gfassets.matpreview`、`herocheck` 直接读它）。新增模型类型接它，别另写换 shader 的代码。判据 `GFDIAG mat owner=… missing=`。
- **`Material.GetTag` 被裁剪**：调用抛 `Method unstripping failed`，读不了材质的 RenderType 等标签；用 `StrippedCheck` 的结论（`loader.tests`），别在加载器里读标签。
- **客户端 `CoolDownManager.GetTotalRemainTime` 是收包时的快照**，不随时间减少；要实时剩余冷却用 `GetCD`。
- **共享的表现状态要有持有者**：技能手、FOV、按住减速、收枪、原版准星显隐、落点预览都是全局单例，几个施放 / 按住 / 形态同时改时，旧的收尾会撤掉新的
  （实机：冲天拳被砸地打断，复位盖掉了砸地的 `SlamRaise`）。用 `loader/Owned.cs` 的 `Owned<T>`（`Push(owner, value)` / `Pop(owner)`：栈顶生效、栈空回缺省、
  拿掉不在栈顶的只拿掉不改生效值；`Transfer` 转交、`RemoveAll` 换底）。技能手已经用上（`HandAnimModel.cs`）；新加的共享状态照此写，`loader.tests` 覆盖。
- **新建 Canvas 首帧尺寸为 0**（统一规则）：`CanvasScaler` 跑之前新 Canvas 的 rect 是 0×0、`scaleFactor` 是缺省值；同一帧里按它排版会整体错位 / 缩成一点（实机：mod 界面第一次打开时窗口左上角落在屏幕中心）。
  平台的运行时界面一律：子节点锚在中心（或屏幕边）、尺寸显式给出，不在建画布的那一帧读画布 rect / scaleFactor 算位置；必须读的（`ModUi` 的排版、准星的版面核对）先判 rect ≥ 2 且缩放是有限正数，
  不满足就这一帧不画（`ui layout-wait` / `crosshair layout-wait`），下一帧再画；期望尺寸按 `UiScale.CanvasSize(屏幕宽, 屏幕高, 匹配)` 算，只用来核对（HUD 画布匹配 `UiScale.HudMatch` = 0.5，mod 界面 `UiScale.Match` = 1）。
  分辨率变化时重新核对。HUD 的尺寸 / 位置换算写成纯函数在 `loader.tests` 里按多种分辨率断言（`CrosshairLayout`、`UiScale`）。
- **旧版 UGUI `Text` 只能用动态字体**（实机：试玩玩家变身后屏幕上几大块青 / 黄 / 白色的模糊色块，就是技能栏的充能数 / 按键名 / 冷却数 / 资源条标签）：
  `UiKit.FindFont` 以前取 `Resources.FindObjectsOfTypeAll<Font>()` 的第一个，顺序随加载顺序变；取到游戏的位图（非动态）数字字体时，`Text` 按 字号 / `font.fontSize` 缩放字形
  （`Text.get_pixelsPerUnit` 0x183b59e70），被放大十几倍、边缘是放大的像素台阶。现在只选动态字体、固定优先级（含中文 > 其余，同级按名字；`UiFontPick`），没有就用内置 Arial，日志 `ui legacy-font`；
  平台写的旧版 Text 改内容一律走 `UiKit.SetText`（超过屏幕高度 25% 或不是动态字体就隐藏，`ui text-oversize`）。新界面的文字用 TMP（`UiKit.NewTmp`），旧版 Text 只留给 `InputField` 这类必须用它的组件。
  平台 HUD 图层也有同样的兜底：准星任一图层超过屏幕高度 25% 就隐藏（`crosshair layer-oversize`），算出非有限数整个准星这一帧不画（`crosshair layout-error`）。
- **bash 里 `$VAR` 后紧跟中文全角字符**（如 `$DIR：`、`$NAME，`）会被当成变量名的一部分，变量展开为空；一律写 `${VAR}`。

- **发布产物不得含开发机路径**：C# 工程的源码 / pdb 路径由 `modkit/Directory.Build.props` 的 `PathMap` 映射（新工程放在 `modkit/` 下自动继承，不要另设 `PathMap` 或关掉）；BepInEx 重编也要带 `PathMap`。打包前跑 `scripts/scan_paths.py <目录>`（查用户名 / 家目录，含 dll 内嵌的压缩 pdb）。

## 测试与验收

改英雄源模型转换时另跑 `python3 modkit/assets/tests/run_skeleton_pipeline.py --out <空目录>`：自有网格、随机骨名、132 / 389 骨输入、真实 Blender / Unity、子网格 / shader / 普通 gfmod build。TPP 保留作者骨架另跑 `--tpp-mode retarget --feet plant`，检查 389 骨保留、完整层级 / 静止变换和挂点契约；`gfassets.posepreview` 可 CPU 预览实际包与 Prop1 持枪。腿 IK 不可达帧与残差必须如实记录，不把构建通过当完全贴地。规格只在 `skeleton_spec.json`；源缩放先烘焙，TPP 按作者段长重建模板，不能只按髋高放大身体。测试图、原始素材图、实机图必须分清，详见 `docs/custom_skeleton.md`。

```bash
python3 -m pytest modkit/runtime/tests -q
(cd modkit/sdk && python3 -m pytest tests -q)
python3 -m pytest modkit/maps/tests -q ; python3 -m pytest modkit/assets/tests -q      # pytest 要分目录跑（各有 conftest）
python3 tools/m1logic_compile_custom_pyc.py --src modkit/runtime/gfmod --out /tmp/pyc --quiet   # 末行 failed=0
modkit/loader/build.sh                       # 含 0 Error(s)
(cd modkit/loader.tests && dotnet run)       # 末行 ALL PASSED（含 C# 插件的加载 / 卸载测试，先构建 loader.tests/plugins/ 下的测试插件）
modkit/skills/gfmod-platform-dev/scripts/verify_all.sh     # 上面这些 + skills 游戏脚本的 3.6 编译 + 全部示例 gfmod build（输出到临时目录）
```

示例的 `gfmod build` 输出到临时目录，不要写 `modkit/examples/build/`。改了 skills：`modkit/sdk/tests/test_skills.py`（前言、链接、CLI 子命令、号段表、fx 索引）。

## 测试机（Windows，ssh 主机 `CFT-Win`）

- 安全边界：只往游戏目录的 `BepInEx/` 下新增或修改文件，不改动、不覆盖、不删除游戏自带文件；游戏只用 `modkit/dev/win.sh launch / kill` 启停（`kill` 先正常关闭再强杀，
  不要连续强杀——Steam 会卡在云同步确认框）；工具只在 `G:\gfmod_build`、`G:\gfmod_unity` 下运行；不动其它程序和系统设置。
- 游戏目录经 SMB 挂在开发机 `/Volumes/192.168.100.249/…`（有缓存：刚写的文件用 `win.sh cat` 读）。Unity 2018.4.36f1 只在测试机上（`G:\gfmod_unity`，batchmode 经 ssh）。
- 装机：`modkit/skills/gfmod-workflow/scripts/deploy.sh --loader [--devtools] <mod 目录>...`（构建 → kill → 装 mod 与加载器 → 删 report → launch → 等回报 → 判据）。
  启动后游戏停在公告页，要用户手动确认进大厅；发出启动就先回报，再去看日志，等待要短。

### 自定义第一人称骨架验收补充

- 源空材质槽回归另加 `--empty-slots`：Unity 会丢空 FBX 子网格，入口必须同步作者的 renderer 材质覆盖数组，不降断言或在素材里塞假三角形。
- 技能手循环必须核对实际包 clip 的 `m_LoopTime`，不能只看编辑器 loopTime 或构建日志；Unity 2018.4 的新建 clip 缓存问题与处理依据见 custom_skeleton.md §10。
- FPP 保留骨架：`run_skeleton_pipeline.py --fpp-mode retarget --native-states`，再以实际包跑 `gfassets.handrig_preview` 的 13 样本武器，并把 parity.json 送到 loader.tests 的 `hand-rig-poses`。新 hand_rig 声明在包条目，不按同文件最后一个 body 条目取 hand 拥有者。
- 共享反例须覆盖骨盆平移、不同臂长的扭转骨 IK 摆动 / 锚定、手骨空间旋转带动指骨、A pose 挂点轴、膝盖方向；不能只看腕或脚踝残差。原版姿态有突变 / 反向超伸时如实对照，不夹平数据蒙混。
- 进入 / 离局的源码接线守门不等于 Unity 生命周期验证。实际三入口、双持显隐、材质、包围盒和跨局仍由用户实机验收。
- 完整干净验收先编译 DevConsole，使裁剪检查不跳过；用仓库自有示例经 SDK build / pack 生成 `dev/build/market/index.json`，让市场契约也实际执行。不要改测试或降低断言。

## IDA 与反编译源码（只读）

- 逻辑层：反编译源码 `decompiled_data1_full/clientlogic`（CL）、`decompiled_data3_full/scriptclient`（SC）；客户端：IDA 数据库 `reverse_bin/*.i64`（IDA MCP 工具）、
  interop 程序集 `modkit/dev/interop/Assembly-CSharp.dll`（Mono.Cecil 读类型签名）、`modkit/dev/client_calls.py <方法全名>` 列调用序列。
- 只读：不改反编译源码，不在 IDA 里打补丁 / 改名 / 存库（`idb_save`、`patch`、`rename` 一类的操作不用）；结论写进文档并注明 `文件:行` 或地址。
- 二进制来源：现有 IDA 输入与当前 dump 可能不同。挂手入口的两版 PE 哈希、当前 VA 与机器码复核见 `docs/research/custom_skeleton.md` 第 13 节；不要把旧 VA 当当前地址，也不要仅凭二进制不同就归因崩溃。
- 这些都是大文件、不入库（见 `.gitignore`），靠工具再生。

## 提交

- 简体中文提交信息，格式 `类型(gfmod): 说明`（feat / fix / tune / docs / test / chore）。**不加任何署名行**（不写 `Co-Authored-By`）。
- 只提交自己改的文件：`git add <文件>` 后 `git commit -- <文件>`；工作区里别人的未提交改动不要带进提交，也不要还原。
- 用户提供的模型、贴图等素材不入库；内容里不出现其它作品的角色名或素材名。
