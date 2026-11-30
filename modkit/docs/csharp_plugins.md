# mod 的 C# 插件

mod 除了 Python 逻辑与资源，还可以带 C# 插件程序集（`BepInEx/mods/<id>/csharp/*.dll`）。插件由 GFMod 加载器注册、加载、卸载，
能力对标 BepInEx 插件（Harmony 补丁、`ClassInjector` 注入自定义 MonoBehaviour、全部 interop 类型、配置文件），
平台另外提供托管与便利：卸载时自动撤销经上下文做的事、统一日志、平台事件、与逻辑层通信、**自定义节点**（`@skill` 里的 `node.Custom`）。

实现：接口 `modkit/api/`（程序集 `GFMod.Api`，随加载器分发）；加载器 `loader/CSharpPlugins.cs`（纯逻辑：规则、加载上下文、加载 / 回滚 / 卸载 / 重载，`loader.tests` 离线测试）、
`loader/CSharpPluginsGame.cs`（Unity 一侧：日志、Harmony / ClassInjector、托管对象与代理组件、事件、通道、自定义节点的客户端运行）；
运行时 `runtime/gfmod/_csharp.py`（逻辑层通道与自定义节点的命中核对）、`gfmod.csharp`；SDK `sdk/gfmod_sdk/csharp.py`。示例 `modkit/examples/example_csharp/`。
**本版没有在游戏里跑过**，实机风险见文末。

## 1. 方案取舍：不改 BepInEx，由 GFMod 加载器自己加载程序集

| | 改 BepInEx 框架（让链式加载器认 mod 目录） | GFMod 加载器自己加载（采用） |
|---|---|---|
| 升级 BepInEx | 每次都要重新打补丁、重新构建（用户自建的 BepInEx 6 分支已经有一个 `bepinex-tail-padding.patch`） | 不受影响：只用公开 API（`AssemblyLoadContext`、`Harmony`、`ClassInjector`、`ConfigFile`、`ManualLogSource`） |
| 与 mod 规则一致 | 链式加载器不知道启用 / 禁用、依赖排序、全有或全无、指纹 | 插件加载就是 mod 加载的一步：校验通过、依赖排序之后，失败按现有规则整套不启用 |
| 隔离 / 依赖解析 | 链式加载器所有插件同一个默认上下文，同名程序集只能有一份 | 每个 mod 一个加载上下文：只看得到自己、依赖的 mod 的程序集与平台的；开发期重载可以载新的一份 |
| 卸载 | 链式加载器没有卸载 | 平台记录经上下文做的事，按记录撤销 |

结论：**没有必须改框架才能做到的点**。卸载、隔离、依赖解析都在加载器里用 .NET 自己的机制做到；mod 目录 `BepInEx/mods/` 不在 BepInEx 的插件搜索路径
（链式加载器只扫 `BepInEx/plugins/`），插件程序集不会被 BepInEx 重复加载；插件里写了 `[BepInPlugin]` 的，加载器记 `GFDIAG csharp bepinplugin` 提示改用 `[GFModPlugin]`。

### 运行时与"能不能真正卸载"

- BepInEx 6 IL2CPP 这版跑在 CoreCLR **.NET 6.0.7**（`dotnet/coreclr.dll`、`Microsoft.NETCore.App.deps.json`；`doorstop_config.ini` 的 `coreclr_path`），支持可回收的 `AssemblyLoadContext(isCollectible: true)`。
- 但**不用可回收的上下文**：CoreCLR 不支持对可回收程序集里的委托做封送（`Marshal.GetFunctionPointerForDelegate` 抛 `NotSupportedException`），
  而 `ClassInjector.RegisterTypeInIl2Cpp`（注入类型的方法要给 il2cpp 原生函数指针）与 Il2CppInterop 的原生方法补丁（Harmony 补丁 interop 方法时生成原生跳板）都要这样做——
  用户要求插件"能注入 MonoBehaviour、能打 Harmony 补丁"，可回收上下文正好挡住这两件事。另外，即使不注入，il2cpp 一侧持有的委托（游戏的事件、`Action` 包装）、
  未撤销的静态订阅都会让上下文收不回来，收不回来时也无从判断安全与否。
- 所以每个 mod 一个**不可回收**的加载上下文（`ModLoadContext`，名字 `gfmod:<id>#<第几次加载>`）。"卸载"的语义是**停用**（见 §3），程序集留在进程里；
  开发期重载时载入新的一份（新的上下文，同名程序集可以共存），旧的一份留在内存里（只在开发期发生，量很小）。

## 2. 接口（`GFMod.Api`）

单独的小程序集，只有接口与特性（`modkit/api/GFModApi.cs`），版本 `ApiInfo.Version`（= 程序集版本，来源 `sdk/gfmod_sdk/data/loader_features.json` 的 `api_version`，当前 1.2；`static readonly`，插件里读到的是运行时实际加载的那一份，不会被内联成编译时的值）；只做向后兼容的新增，**新增成员必须递增 `api_version` 与 `loader_version` 并登记进功能表**（`gfmod-platform-dev`「版本与功能表」）。插件编译时引用它（`Private=false`，不随 mod 携带——加载器拒绝与平台同名的程序集）。

```csharp
[GFModPlugin("example_csharp", "orbit", "0.1.0")]        // 必须：mod id（必须是所在 mod 的 id）、插件 id、版本
public sealed class OrbitPlugin : IGFModPlugin
{
    public void OnLoad(IGFModContext ctx) { … }           // 加载器初始化期调用：不读游戏表（等 ctx.Events.GameReady）
    public void OnUnload() { … }                          // 停用 / 重载 / 加载失败回滚时
}
```

| `IGFModContext` | 说明 |
|---|---|
| `ModId` `ModVersion` `ModDir` `PluginId` `PluginVersion` | 身份与 mod 目录 |
| `LoaderVersion` | 运行它的 GFMod 加载器版本（如 `"0.3.0"`；接口 1.1 起）。低于 mod 的 `min_loader` 的加载器根本不加载这个 mod，插件一般不用自己判断 |
| `Log` | `Info / Warning / Error / Debug`，带 `[<mod id>/<插件 id>]` 前缀，经加载器的日志源进 `LogOutput.log`；`Error` 同时进创意工坊该 mod 详情的"插件最近的错误" |
| `Harmony` | 按插件隔离的实例（id `gfmod.plugin.<mod id>.<插件 id>`），卸载时 `UnpatchSelf`。插件自己 `new Harmony(id)` 的**不会**被自动撤销 |
| `PatchAll()` / `PatchClass(type)` | 本程序集的 `[HarmonyPatch]` 类**逐类**安装：某类失败只丢掉它自己，记 `PATCHFAIL <类>: <原因>（mod … 插件 …）`（与平台同一策略），返回失败类数 |
| `Config` | BepInEx `ConfigFile`，文件 `BepInEx/config/gfmod.<mod id>.<插件 id>.cfg`。不放 mod 目录：mod 目录进联机指纹、更新时整体替换 |
| `Objects` | `Create(name, persistent)`、`AddComponent<T>(go)`、`Attach(go, IBehaviour)`（平台代理组件转发 `Update / LateUpdate / OnDestroy`，**不需要注入类型**）、`Track(Unity 对象)`、`Destroy` —— 卸载时销毁 |
| `Events` | `GameReady`（第一次进大厅，表可读）、`Lobby`、`WarStarted`（进局）、`LevelStarted(n)`（每关建好本机英雄，含第一关）、`WarEnded(why)`、`Update(dt)` |
| `Assets` | `Path / Exists / ReadBytes / ReadText`（不能跳出 mod 目录）、`LoadBundle`（卸载时 `Unload(true)`；不要载 model.json 已声明的包）、`LoadTexture / LoadSprite` |
| `Logic` | `Send(channel, json)` 发给本 mod 的 Python（`@csharp.on(channel)`）；`On(channel, handler)` 收 Python 的 `csharp.send(英雄, channel, 数据)` |
| `Nodes` | `Register(name, factory)`：自定义节点（§5） |
| `Camera` | `PushFov(owner, delta, time)` / `PopFov(owner, time)`：主相机视野偏移，按持有者登记（§5a） |
| `Crosshair` | `HideVanilla(owner)` / `RestoreVanilla(owner)` / `VanillaHidden`：原版武器准星的显隐，按持有者登记（§5a） |
| `RegisterType<T>()` | `ClassInjector.RegisterTypeInIl2Cpp`，并把插件记为"注入过类型" |
| `Track(IDisposable)` / `OnCleanup(Action)` | 平台不认识的东西（自己挂的游戏委托、线程、句柄）：卸载时逆序执行 |
| `GameReady` | 游戏是否已就绪 |

**强制规则**（加载器在加载插件时执行，违反即该 mod 加载失败 → 整套 mod 不启用（全有或全无），原因进 `report` 与创意工坊；§4 的目录格式问题在扫描阶段就只剔出这一个 mod）：

1. 实现 `IGFModPlugin` 的具体类必须带 `[GFModPlugin]`；`ModId` 必须等于所在 mod 的 id；插件 id 匹配 `^[A-Za-z0-9][A-Za-z0-9_.-]*$` 且在 mod 内唯一；要有无参公共构造。一个 mod 至少一个插件类，可以多个。
2. 引用的 `GFMod.Api` 必须是平台的那一份（`[GFModPlugin]` 来自别的副本 → 拒绝）。
3. 日志用 `ctx.Log`。`Console.WriteLine` / `UnityEngine.Debug.Log` 不拦截，但不进 GFMod 的错误统计，也不保证进 `LogOutput.log`。
4. 经平台分发的回调（`OnLoad` / `OnUnload`、事件、托管组件、通道处理函数、自定义节点）里的异常由平台捕获，按 mod 记 `GFDIAG csharp error mod=… plugin=… where=…`，不传给游戏；
   同一个事件处理函数 / 托管组件连续出错 10 次后停用，自定义节点的 `Update` 出错 3 次后停调。插件自己用 Harmony 打的补丁里的异常不经平台，照 Harmony 的规矩。
5. **`OnLoad` 里建的物体用 `ctx.Objects.Create`**：`OnLoad` 跑在 BepInEx 链式加载期，游戏的第一个场景还没载入，这时 `new GameObject` 只做 `DontDestroyOnLoad` 会在场景载入时被销毁。
   `Objects.Create(name, persistent: true)` 由平台设 `HideAndDontSave + DontDestroyOnLoad`（与 BepInEx 自己的组件宿主相同）。实机记录：示例的 `HitMarkers` 宿主曾在 `Chainloader startup complete` 之后立刻
   `behaviour-died`，代理组件的 `Update` 一次都没跑，命中光点留在地图上。`Attach` 到加载期新建、没设 `DontSave` 的物体上会警告；日志 `behaviour-attach … active= flags= ready=` / `behaviour-update … first=1` / `behaviour-died … ready= disposing= updated=`。

## 3. 生命周期与卸载语义

1. **发现**（`ModScanner.ReadMod`）：读 `mod.json` 的 `csharp` 段，核对 `csharp/`（§4）。这一步不合规（`csharp/` 多文件、与平台同名、没有 `csharp` 段却有 dll…）属于扫描阶段的解析失败：
   **只剔出这个 mod 与依赖它的 mod**，其它照常加载（`GFDIAG scan skip`，工坊状态"解析失败"，见 [workshop_ui.md](workshop_ui.md)「单个 mod 出错」）。下面第 4 步（加载 / `OnLoad`）失败仍是整套回滚。
2. **自动信任**：带 C# 插件的 mod 与其它 mod 一样缺省加载，不需要使用者确认（§6）；禁用照常在创意工坊里勾掉。
3. **校验与排序**：与其它 mod 一起（`ModResolver`）；跨 mod 程序集同名在这里报（整套不启用）。加载器版本低于 `min_loader` 在扫描阶段按 mod 查（`LoaderCompat`），只剔出这个 mod 与依赖它的（状态"需要加载器 ≥ x.y"）。
4. **加载**（`Plugin.Load`，扫描之后、写 session / 打平台补丁之前，`CsharpHost.LoadAll`）：按依赖顺序，每个 mod：建加载上下文 → 按 `assemblies` 顺序从字节加载
   （`LoadFromStream`，不锁文件；同名 `.pdb` 在时一起载）→ 取类型（取不到 = 引用缺失，报出前三条加载异常）→ 找插件类、核对规则 → 逐个 `new` 并 `OnLoad` →
   核对 `csharp.nodes` 都已注册 → 查本程序集有没有类型已注入 il2cpp（插件直接调 `ClassInjector` 也能查到）。
   **任何一步失败**：该 mod 已加载的插件撤销，再把之前已加载的 mod 全部撤销（逆序），整套 mod 不启用（`Scan.Error` = "mod 'x' 的 C# 插件 main（X.dll Ns.Type）OnLoad 出错: …"）。
   `OnLoad` 自己抛异常的那个插件不再调它的 `OnUnload`（经上下文登记的照样撤销）。
5. **运行**：事件由加载器的 `CsharpTicker` 与 `HeroCtrlMgr.SetHeroCtrl / ClearHero / OutWarClear` 的补丁分发。
6. **卸载（停用）** `PluginHost.UnloadMod`：先停依赖它的 mod（逆序），然后对每个插件：`OnUnload` → 结束它正在跑的自定义节点（`End(why="unload")`）→
   注销它的节点 → `Harmony.UnpatchSelf` → 逆序执行 `Track` / `OnCleanup` → 清掉事件与通道处理函数、销毁托管组件 / 对象 / 资源包 → 保存配置。每一步单独 try，一步失败不漏后面的。
   程序集**不卸载**（§1）。
7. **注入过 il2cpp 类型的插件**：注入的类型无法注销、同名类型不能再注入。停用照常撤销（已挂上的注入组件若经 `Objects.AddComponent` / `Track` 登记就会被销毁；
   插件自己挂到游戏对象上、没登记的，平台不知道，会留着——它们的代码仍在内存里，照常运行），但**开发期重载被拒绝**，提示重启游戏（`GFDIAG csharp reload … refused`）。
   示例 `example_csharp` 注入了 `OrbSpin`，所以它属于这一类；把配置 `Orbit.Spin` 关掉（不注入）就能热重载。

插件自己做的、平台不知道的事（直接 `new Harmony`、订阅游戏的 il2cpp 委托、改游戏的静态字段、开线程）**不会被自动撤销**：写进 `OnUnload`，或用 `ctx.Track / ctx.OnCleanup` 登记。

### 开发期重载

`gfmod install` 新的产物（程序集从字节加载、没被锁，可以直接覆盖）后 `gfmod csharp-reload <mod id>... --game <游戏目录>`：写标记文件 `BepInEx/gfmod/csharp_reload`
（每行一个 id，`*` = 全部），加载器每秒看一次：停用该 mod 与依赖它的 → 重新读 `mod.json` 的 `csharp` 段与 `csharp/` → 按原顺序加载 → 结果写 `csharp_reload.result`。
**只换 C# 插件**：表行、技能、Python 逻辑要重启才生效；指纹仍是启动时的（联机前重启）。

## 4. mod 格式

```
BepInEx/mods/<id>/
  mod.json            "csharp": {"assemblies": ["MyModPlugin.dll"], "nodes": ["orbit_shot"]}      （min_loader 由 gfmod build 推算，写进顶层与 csharp 段）
  csharp/MyModPlugin.dll
  client.json  logic/*.pyc  assets/ …
```

- `assemblies`：`csharp/` 下的文件名，按顺序加载；**文件名必须等于程序集名**；`csharp/` 下只能有登记的程序集（`.pdb`、依赖的平台程序集都不要放）。
  有 `csharp/*.dll` 却没有 `csharp` 段 → 报错。
- **不能携带与平台同名的程序集**：`GFMod.*`、`BepInEx*`、`Il2Cpp*`、`UnityEngine*`、`Unity.*`、`Mono.*`、`MonoMod*`、`System*`、`Microsoft.*`、`0Harmony`、`Assembly-CSharp*`、
  `mscorlib`、`netstandard`、`Newtonsoft.Json`、`Sirenix*`、`TMPro`、`DOTween` 等（`CsharpRules.Reserved`，SDK `csharp.RESERVED_*` 同值），以及本机 `BepInEx/core`、`BepInEx/interop`、加载器目录里实际有的名字。
  跨 mod 的程序集名也必须唯一（建议带 mod id 前缀）。
- `nodes`：插件注册的自定义节点名（`^[a-z][a-z0-9_]*$`，不带 mod 前缀）；SDK 核对 `@skill` 里 `node.Custom` 用的名字都在这里，加载器核对 `OnLoad` 之后都已注册。
- `min_loader`：**不用写**。`gfmod build` 按功能表推算：插件编译时引用的 `GFMod.Api` 版本（程序集引用的版本：1.0 → 0.2.0、1.1 → 0.3.0、1.2 → 0.4.0）、用到的接口成员（`Own` / `ObjectIdOf` / `OverlapObjects` / `ObjectContact` / `LoaderVersion` → 0.3.0，`Camera` / `Crosshair` → 0.4.0，防止旧版本号编出的程序集用了新成员）、`node.Custom`（0.3.0）等，写进产物 `mod.json` 顶层的 `min_loader`，并把 `csharp.min_loader` 写成同一个值（0.2.0 的加载器只认这一处）。源 `mod.json` 里写了（顶层或 `csharp.min_loader`）且比推算的低就构建失败并列出原因；写得更高用写的。有 `csharp` 段的 mod 至少 0.2.0（`CsharpRules.MinCsharpLoader`）。
- **依赖**：插件可以引用 `GFMod.Api`、BepInEx 核心、Harmony、interop 程序集（都从默认上下文解析到平台 / BepInEx 的那一份），以及它 `requires`（传递闭包）里的 mod 的插件程序集
  （按名字解析到那个 mod 已加载的那一份）；不在依赖里的 mod 的程序集看不到（加载失败，报"类型取不到"）。
- **指纹**：指纹本来就按 mod 目录下全部文件的内容算（`ModScanner.Fingerprint`），程序集自然在内：联机双方的 dll 必须逐字节一致。

## 5. 自定义节点（核心用例）

原版很多特殊武器的客户端行为是专用的 Cartoon 类；mod 的节点原语（`WinkPos / DirectPos / RayCast / Projectile / …`）是平台拼好的通用节点。
`node.Custom` 让 mod 自己在客户端实现一个节点，两层的约定由平台保证：

```python
class Orbit(node.Custom("orbit_shot", count=3, turns=2, speed=26.0)):   # 名字（csharp.nodes 里登记的）+ 插件的参数（JSON 字面量）
    time = 3.5          # 载体 Timer 的时长：节点最长活这么久（插件可以提前 Finish）
    max_hits = 6        # 每个节点实例最多结算几次命中（缺省 8）
    max_range = 40.0    # 上报的命中点 / 受击者离施放者最远多少米（缺省 40，上限 50）
    hit_radius = 1.0    # "在某点半径 r 内命中"的 r 上限（缺省 3）
    per_victim = 2      # 同一个受击者最多被结算几次（缺省 1）
    damage = "weapon"   # 同其它节点：cls.deal 按它结算

    @classmethod
    def Hit(cls, skill): …                    # 每个核对通过的受击者调一次（m_Update['CurVID'] = 受击者）
    @classmethod
    def CustomEvent(cls, skill, data): …      # 插件 node.SendToLogic(json) 发来的（可选）
```

```csharp
ctx.Nodes.Register("orbit_shot", () => new OrbitNode());      // OnLoad 里
sealed class OrbitNode : ICustomNode { void Start(INodeContext n); void Update(INodeContext n, float dt); void End(INodeContext n, string why); }
```

**两层的约定**：

| | 逻辑层（`_skill.py` + `_csharp.py`） | 客户端（`ModSkills.cs` 的 `case "Custom"` + `CustomNodeRun`） |
|---|---|---|
| 载体 | `TimerCartoon`（`LOGIC_BASE['Custom']`），`EnableShow(time × 100, 1)` | `TimerCartoon`，本机施放 `EnableCtrl(skill, time × 100, 1)` + `SetEnableManualEnd()` + `ShootEnd = false`；别人的 `EnableShow` |
| 节点号 | 同其它原语：第 i 个节点 `m_SID = i`、节点号 `i << 8`（`_skillspec.node_id`） | 同一规则（`SkillMath.NodeId`），所以两层同号 |
| 参数 | `cls._gf_fixed`（平台参数）+ `cls.args(skill)`（插件参数） | `client.json` 节点的 `params`（含 `custom: "<mod>:<名字>"`）与 `args`，插件 `node.Arg(名字, 缺省)` —— SDK 一次生成，测试核对两层逐项相同 |
| 生命期 | Timer 到时或客户端报 Over 时 `End`（之后的节点照常按 `when` 建） | 节点开始时建插件实例与 `node.Root`（空 GameObject，节点结束时销毁）；每帧 `Update`；`End(why)`：`timeout` / `finish` / `halt` / `interrupted` / `skill-end` / `skill-gone` / `orphan` / `level` / `war-end` / `lobby` / `unload`；之后平台销毁 `Root` 与 `node.Own` 登记的对象 |
| 提前结束 | 认客户端的 Over（`TimerCartoon.IsOver`） | `node.Finish()` 把 `ShootEnd` 置真 → `IsOverCtrl` 报 Over（与 Timer `confirm` 同一机制）。`ShootEnd` 挂在技能对象上：只有所属施放仍是技能对象的当前施放、且同一技能对象上没有别的节点在跑时才置位；武器连发时旧施放的节点 `Finish` 只结束自己的客户端节点（`node-finish-local`），不连带结束新施放的载体，它的载体与逻辑层节点到时结束。客户端节点在这次 `Update` 返回后结束 |
| 命中 | 收到上报后核对（下），每个受击者 `m_Update['CurVID'] = 受击者` 后调节点自己的 `Hit`（命中计数、`after_hit`、声明式 damage 都照常） | 插件 `node.ReportHit(点, 半径, tag)` / `ReportHitObject(对象号, 点, tag)`：只有本机施放才发，客户端先按 `max_hits` 拦 |

客户端能拿到的上下文（`INodeContext`）：技能号、节点序号、链号（`per_trajectory`）、是否本机施放、施放者对象号与实时位置（`CArgBase.CrtArgSelfPos`）、
节点开始时的瞄准（本机：镜头中心射线起点 / 方向 / 命中点，`CArgBase.GetCameraCenterPosition / GetSceneCenterPosition`；别人：施放者位置与 `AttTran.forward`）、
时长与已过时间、蓄力比例、参数、`Root`、日志、`HitsLeft`、`OverlapCreatures(点, 半径)`（`Physics.OverlapSphere`，掩码 = 游戏射线掩码 `0xC0111811` 去掉场景层，即活物层）、
`ObjectIdOf(碰撞体)`（碰撞体 -> 对象号，与逻辑层同一个号：游戏射线命中认人的同一条路 `SkillFunction.GetGameObjectByCollider` + `GetRaycastID`，IDA `RayCastCartoon.UpdateCheckRay`）、
`OverlapObjects(点, 半径)`（球里碰到的对象，按号去重、**去掉施放者自己**）。

**上报命中优先用对象号**（`OverlapObjects` + `ReportHitObject`）：逻辑层直接按号取对象核对（活着、是怪物、离施放者不超过 `max_range`），不再做物理查询。
实机第一轮：示例按点上报（`ReportHit(点, 0.7)`），逻辑层 `candidates=0`——光球飞出时先碰到施放者自己的碰撞体就报了，那个点周围没有敌人；按号上报并排除自己后两层认的是同一个目标。
按点上报（`ReportHit`）仍可用：逻辑层在点周围 `min(r, hit_radius)` 内做物理球查询（`_cast.targets_in`）。日志带上报点、施放者位置与最近的敌人（`point= self= nearest=<号>@<距离>`），点不对时一眼能看出来。

**命中上报与核对**：客户端 → `C2GSClientEvent(72, …)`，内容 `{"k":"hit","m":mod,"s":技能,"n":节点,"p":[x,y,z],"r":半径,"o":对象号?,"g":tag?}`。逻辑层（权威）：
节点实例还活着且属于**发包的那名玩家**（游戏按连接认人）、mod 相符；本实例已结算次数 < `max_hits`；命中点离施放者 ≤ `max_range`；
按点上报的在点周围 `min(r, hit_radius)` 内按游戏的取目标找敌人（`_cast.targets_in`，同 `fx.area`），按对象号上报的要求它是施放者 `max_range` 内的敌人；
同一受击者 ≤ `per_victim` 次。tag 与上报点在 `Hit` 里可读：`skill.m_Cache['_gfmod']['custom_hit']`。
**不能信客户端的部分**（作弊的客户端可以在范围内乱报）由这些上限约束，与原版"客户端校验"类节点（射线、冲刺）的信任模型相同。

**节点的生命期与对象回收**：节点建的表现对象一律 `node.Own(obj)` 登记（返回对象本身），节点**无论怎么结束**（到时 `timeout`、`finish`、打断 `halt`、`skill-end`、
所属施放已收尾 `skill-gone`、过了载体时长 0.5 秒还没收到结束回调 `orphan`、换关 `level`、离开战斗 / 回大厅 `war-end` / `lobby`、插件停用 / 卸载 / 重载 `unload`）
平台都在调完 `End` 后销毁 `Root` 与全部登记对象——**不依赖父子关系**，中途 `SetParent` 离开 `Root` 的也不会留下；节点自己提前销毁的不用取消登记；结束后再登记的当场销毁。
结束后隔两帧核对一次再写日志 `node-end … why= tree=<结束那一刻 Root 下的物体数，含 Root> owned=<登记数> destroyed=<这次销毁的个数> leaked=<核对时还活着的，应为 0>`，
`leaked>0` 时另记 `node-leak … leaked-names=[…]` 并再销毁一次。`tree` 只说明结束那一刻 Root 下还剩什么（当帧被插件 Destroy 的还算在里面，更早销毁的不算），**不能拿来判断漏没漏**——看 `leaked`。
插件停用时只结束那个 mod 的节点；换关、回大厅结束全部（日志 `node-abort why= mod= nodes=`）。
比节点活得久的对象（例如命中后还要淡出的光点）不登记给节点：用 `ctx.Objects.Track` 托管（卸载时销毁），寿命另用 `Object.Destroy(go, 秒)` 兜底，不要只靠 `Update` 到时销毁。
实机记录：第一轮武器连发复用同一个技能对象，旧施放的节点收不到结束回调，光球留在地图上（已改为全局推进 + `skill-gone / orphan`）。

限制：`node.Custom` 不能用在怪物技能（`host="monster"`：没有施放者客户端）；`CustomEvent` 只能写在 `node.Custom` 节点里；插件没注册 / 已卸载时客户端只剩载体 Timer
（`GFDIAG csharp node-missing`），逻辑层照常到时结束。

## 5a. 镜头与准星（`ctx.Camera` / `ctx.Crosshair`）

主相机的 FOV 与原版武器准星的显隐都是"全局只有一份"的表现量，技能、形态与插件可能同时想改它。插件经上下文改，与平台共用同一组持有者
（`loader/PresentOwners.cs`；技能侧的规则见 skill_from_scratch.md「表现的持有者」）：

- `ctx.Camera.PushFov("scope", -20f, 0.2f)`：以 `"scope"`（本插件内的名字，平台按 `plugin:<mod>/<插件>:<名字>` 登记）压一项视野偏移，栈顶生效；技能的 `fov` 步骤也在这个栈里。
  `PopFov("scope")` 只撤这一项：它在栈顶时缓回下一项 / 原值，不在栈顶（之后又有技能压了偏移）只拿掉、不动镜头。同一个名字再 `PushFov` = 换值并挪到栈顶。
- `ctx.Crosshair.HideVanilla("scope")`：隐藏原版准星；与形态准星（`mode-crosshair:<形态>`）并列，有任何持有者就隐藏，最后一个 `RestoreVanilla` 时还原。
  `VanillaHidden` 是此刻的总状态（不只是本插件的）。
- 卸载 / 停用时平台撤掉本插件登记的全部偏移与隐藏（`GFDIAG csharp present-release mod=… plugin=… owners=N`），插件不用自己在 `OnUnload` 里还原。
- 不要直接改主相机的 `fieldOfView` 或 SightCanvas 的 `CanvasGroup`：持有栈不空的期间平台每帧按它写这两样，直接改的会被盖掉，还原时也按平台记下的原值写回。

## 6. 创意工坊与市场

- **已安装页**：带 C# 插件的 mod 在列表名称后标橙色 `[C#]`；详情里有"C# 插件"一节：程序集、自定义节点、
  确认状态、插件最近的错误。
- **自动信任**（用户决定）：带 C# 插件的 mod 缺省直接加载，没有"待确认"状态与确认按钮。早期版本写进 `mods_enabled.json` 的 `csharp_trusted` 读到时忽略、不报错，保存时去掉。
  加载日志 `GFDIAG csharp load mod=… assemblies=[…]`。
- **市场**：压缩包白名单只放行 `<id>/csharp/<文件>.dll`（不能有子目录；别处的 `.dll` 仍拒绝），`gfmod pack` 同一规则；`ModVersion` 增加 `has_csharp`（`gfmod pack` 自动填），
  `ModVersion.min_loader` 与 `gfmod build` 写进 `mod.json` 的是同一个值（功能表推算）。市场详情里标"含 C# 插件"（有服务端审核状态时一并显示，只做显示），安装与其它 mod 一样点一次，客户端不弹额外的警告。
- **混淆的插件不允许上传**：`gfmod pack` 对 `csharp/*.dll` 做混淆检测，命中任何一条规则就拒绝打包（报出程序集与规则）；`gfmod build` 只警告（本地开发照常能用）；
  `gfmod csharp-check --obfuscation <dll>` 单独检查。规则是一份数据 `sdk/gfmod_sdk/data/csharp_obfuscation_rules.json`（检测代码 `obfuscation.py` + 纯标准库的元数据读取 `dotnet_meta.py`），
  市场服务端审核复用同一份，另做杀毒扫描（`workshop_api.md`「C# 插件的审核」）。规则：混淆器标记（ConfusedBy / Dotfuscator / SmartAssembly / Babel / Eazfuscator / Crypto Obfuscator / Agile.NET …）、
  名字里的不可打印 / 零宽 / 双向控制 / 私用区字符、大量超长随机名、`<Module>` 里多于一个方法（解密 / 反篡改壳）、元数据异常（多余或重复的流、`#-`、索引越界、同命名空间重名类型）、
  `#US` 大部分不可读（字符串加密）、大量 `calli`。阈值按正常编译产物不触发来定（对本仓库的插件、加载器、全部 interop、BepInEx 与 .NET 运行库约 500 个程序集核对过：
  只有 .NET 运行库自己用函数指针的 `System.Private.CoreLib` / `System.Net.Quic` 命中 calli）。

## 7. 与逻辑层通信（复用 `gfmod.ui` 调研过的通道，`mod_ui.md` §1）

- 逻辑层 → 插件：`csharp.send(英雄, "频道", 数据, to="self"|"all")` → `GS2CMonsterActionSM(英雄, 1, "gfmod:cs:<序号>:<片号>:<片数>:<base64>", 0)`，
  `json → zlib → base64` 按 180 字符分片（与界面消息同一编码、同一条 1 字节长度的 Trigger 名通道）；内容 `{"m", "c", "d", "to"}`。`self` 只有该英雄的本机客户端处理，`all` 每个客户端都处理。
  插件 `ctx.Logic.On("频道", m => …)`：`m.Json`、`m.HeroObjectId`、`m.ForLocalHero`。
- 插件 → 逻辑层：`ctx.Logic.Send("频道", json)` → 原版 C2S 包 `C2GSClientEvent(72, lstKey)`（界面用 71，原版只处理 1 / 2），`lstKey` 编码同界面事件（魔数 `0x4755` + 字节数 + 15 位一字，
  ≤ 474 字节）；逻辑层 `@csharp.on("频道") def h(ev)`：`ev.player`（发包的玩家，游戏按连接认人）、`ev.data`、`ev.reply(数据)`。同一 (mod, 频道) 一个处理函数。
- 不在局内（没有本机英雄）时 `Send` 返回 false。联机：与界面事件同路径（单机发本机、联机发主机），**未在联机实测**。

## 8. SDK

```bash
gfmod new mymod --csharp                    # 另生成 plugin/MymodPlugin.csproj + Plugin.cs、logic/plugin_skill.py（node.Custom 示例），mod.json 写 csharp 段
gfmod sdk-refs ~/gfmod-refs --game <游戏目录>  # 收集编译用引用：GFMod.Api、BepInEx 核心、本机 interop（只给编译用，不分发）
dotnet build mymod/plugin -p:GFModRefs=$HOME/gfmod-refs   # 产物直接输出到 mymod/csharp/（gfmod build 不编译插件，只复制；csharp/*.dll 比插件工程源码旧时警告）
gfmod build mymod -o /tmp/out               # 复制 csharp/*.dll、校验 csharp 段与节点名单、拒绝与平台同名的程序集
gfmod pack /tmp/out/mymod -o /tmp/market    # 带上 csharp/*.dll，has_csharp
gfmod csharp-check mymod/csharp/MymodPlugin.dll   # 被裁剪方法检查（需要 modkit/dev 下的 dump.cs 与 interop）
gfmod csharp-reload mymod --game <游戏目录>  # 开发期重载
```

interop 程序集是 Il2CppInterop 从**使用者本机的游戏**生成的（BepInEx 首次启动时写进 `BepInEx/interop/`），由使用者在自己机器上生成、只给编译用；
`gfmod sdk-refs` 的输出目录与 mod 的 `csharp/` 都不要放它们。仓库里的示例直接引用 `modkit/dev/{dist,interop}`（与 `loader/build.sh` 同一套）。

## 9. 平台硬规则对插件的要求

- **被裁剪的引擎方法**：interop 按完整 Unity 托管库生成，游戏裁掉的方法照样能编译，运行时才抛 `Method unstripping failed`。用 `gfmod csharp-check`
  （= `loader.tests` 的 `dotnet run -- stripped <dll>`，对照 Il2CppDumper 的 `dump.cs`）：ERROR 是必抛的桩，WARN 是 interop 补回了、要实机核对的。
  示例为此把 `MaterialPropertyBlock.SetColor(string, …)` / `Renderer.SetPropertyBlock` 换成了按颜色共用材质。
- **初始化期不碰游戏表**：`OnLoad` 在加载器初始化期调用，不读游戏表、不碰静态构造会读表的游戏类型（实机：给 `StateManager` 打诊断补丁插件加载即崩）；
  要读表等 `Events.GameReady`。给静态构造会读表的类型打补丁可能触发它的初始化（平台的 `InitSafetyTests` 就是查这个）：这类补丁放到 `GameReady` 之后再打（`ctx.PatchClass`）。
- **il2cpp 字典不 `foreach`**、**Harmony 有重载写参数类型**、**不顶替原版 ID**：与平台同样适用（见 `gfmod-platform-dev`）。
- 游戏会把客户端报错上传官方：插件不要在正常流程里刷异常。

## 9a. 多个 mod 补丁同一个函数（共存约定与重叠检测）

**组合语义**（Harmony / HarmonyX，同一个方法上所有来源的补丁合成一个替换方法）：

| 种类 | 怎样叠 |
|---|---|
| Prefix | 按优先级依次执行；返回 `bool` 的 prefix 返回 false 会**跳过原函数和其后的"可跳过"判断**，但其余 prefix 仍执行（HarmonyX：之后的 prefix 用 `__runOriginal` 参数看原函数是否还会跑）；postfix 照常执行 |
| Postfix | 原函数（或被跳过）之后按优先级依次执行；都写 `ref __result` 时**最后一个写的赢** |
| Transpiler | 按优先级串联：后一个拿到的是前一个改过的 IL。两个来源都靠 IL 特征定位时最容易互相破坏 |
| Finalizer | 都执行；可以吞掉 / 换掉异常 |

- 先后：`[HarmonyPriority(Priority.High)]`（数值大先执行），`[HarmonyBefore("gfmod.plugin.<mod>.<插件>")]` / `[HarmonyAfter(…)]` 用**插件的 Harmony id** 指定相对先后；
  平台自己的 id 是 `gfmod.loader`。同优先级、没有先后约束时按打补丁的先后——也就是 mod 的**加载顺序**（依赖在前，再按 `load_after / load_before`，其余按 id），
  所以联机双方装同样的 mod（指纹一致）时补丁顺序也一致。
- **最佳实践**：
  1. 能用平台的接口（事件、自定义节点、`gfmod.ui` 界面、`gfmod.csharp` 消息）就不直接补丁游戏函数；
  2. 需要跳过原函数的 prefix 先看 `__runOriginal`（别的 mod 已经跳过时不要再做一遍"替代实现"），尽量写成 postfix；
  3. 尽量不用 Transpiler；必须用时**找不到目标指令就原样返回、记一条日志**（`ctx.Log.Warning`），不要抛异常或盲改；
  4. 只为改返回值时用 postfix 写 `__result`，并在说明里写清楚；
  5. 需要与别的 mod 共存：确定要排在它后面就 `load_after`，确定不能同时用就 `conflicts`（见下）。
- **`mod.json` 的顺序与冲突声明**：`"load_after": ["other_mod"]`、`"load_before": [...]`——只影响加载顺序、不是依赖，目标未安装 / 未启用时忽略；
  依赖仍优先，顺序声明与依赖相反或互相指向 → "mod 加载顺序成环（load_after / load_before）"，整套不启用。`"conflicts": ["other_mod"]`——两个同时启用时整套不启用
  （全有或全无），创意工坊把两个都标"与其它 mod 冲突"并写明是谁声明的；市场下载前也按它判冲突（`ModVersion.conflicts`，双向）。SDK 校验：都是 mod id 列表、不含自己、
  conflicts 不与 requires / load_after / load_before 重叠、同一个 id 不同时写在 load_after 与 load_before。
- **重叠检测**（加载器自动做）：插件全部加载完、平台补丁打完后（以及开发期重载后、游戏就绪后再一次），遍历 `Harmony.GetAllPatchedMethods()`，按补丁的 owner 归到来源
  （`gfmod.plugin.<mod>.<插件>` → 那个 mod；`gfmod.loader` → 平台；其它 → 外部插件），被两个及以上来源补丁、且至少一个来源是 mod 的方法：
  - **高**：两个以上来源都有 Transpiler；两个以上来源有可能跳过原函数的 Prefix（返回 `bool`）；两个以上来源的 Postfix 都写 `ref __result`；
  - **一般**：其余叠加。
  日志 `GFDIAG csharp patch-overlap level=high|normal method=<类型::方法(参数类型)> owners=[…] kinds=[来源:种类,…] why=…`（高风险是 Warning），
  汇总 `GFDIAG csharp patch-overlap-scan why=load|reload|game-ready patched-methods= overlaps= high=`；创意工坊该 mod 的详情列出
  "与 <mod>（或平台 / 外部插件）修改了同一函数：<方法>（风险：高 / 一般）"，列表行上有高风险的标红色 `[!]`。只提示、不拦截。
  纯逻辑在 `loader/PatchOverlap.cs`（`loader.tests` 的 `OrderOverlapTests.cs` 用假的补丁信息测归属、分级、文字）。

## 10. 诊断（`GFDIAG csharp …`）

| 关键字 | 意思 |
|---|---|
| `load-all mods=[…]` / `load mod= assemblies=[…] gen=` / `plugin-loaded mod= plugin=@版本 type= asm= gen=` / `mod-loaded … injected= hash=` | 加载经过 |
| `mod-failed mod=…: <原因>` / `load-failed … rollback=all` + `mod 未启用: …` | 加载失败、整套回滚 |
| `patch mod= plugin= class=` / `PATCHFAIL <类>: <原因>（mod … 插件 …）` | 插件补丁逐类安装 |
| `patch-overlap level= method= owners= kinds=` / `patch-overlap-scan why= …` | 同一函数被多个来源补丁（§9a） |
| `inject mod= type=` / `inject-detected` | 注入过 il2cpp 类型（只能停用） |
| `bepinplugin mod= type=` | 插件写了 `[BepInPlugin]`（不起作用，改用 `[GFModPlugin]`） |
| `error mod= plugin= where=…` | 经平台分发的回调里的异常 |
| `event level= war-start=` / `event war-end` / `event lobby` / `event game-ready` | 平台事件 |
| `send mod= msg <频道> bytes= words=` / `recv mod= channel= obj= local= handlers=` / `send-skip … 不在局内` / `msg-bad` | 通道（客户端） |
| `node-start name= sid= node= local= time= max_hits=` / `node-hit name= object= point= caster= tag=` / `node-end … why= reported= tree= owned= destroyed= leaked=`（结束后两帧写）/ `node-leak … leaked-names=` / `node-abort why= mod= nodes=` / `node-late-own` / `behaviour-attach … active= flags= ready=` / `behaviour-update … first=1`（托管组件的 Update 确实在跑）/ `behaviour-died … ready= disposing= updated=` / `node-missing name=` | 自定义节点（客户端） |
| `unloaded mod= why= errors= injected=` / `reload mod= ok` / `reload … refused: …` | 停用与重载 |
| `present-release mod= plugin= owners=` | 卸载时撤掉插件经 `ctx.Camera` / `ctx.Crosshair` 登记的持有者（§5a） |
| 逻辑层 `runtime.log`：`send mod= channel=` / `msg-nohandler` / `node-start` / `hit sid= node= object=<号>[ rejected=原因] … candidates= dealt= total= point= self= nearest=` / `hit-stale` / `hit-cap` / `hit-reject … reason=range` / `node-event-*` / `logic-error` | 逻辑层通道与命中核对 |

## 11. 示例 `example_csharp`

环绕弹（原创）：一把模板武器"环轨发射器"（1961，外形借原版步枪模板），每开一枪（技能 9871，`kind="shoot"`）放出三颗光球，绕自己转两圈（途中碰到的敌人各吃 30% 武器伤害），
然后朝准星飞出（命中 100%）。插件 `plugin/`：自定义节点 `orbit_shot`（`OrbitNode.cs`）、注入的 MonoBehaviour `OrbSpin`（光球自转 + 呼吸缩放）、
平台托管组件 `HitMarkers`（命中点淡出的光点，`Objects.Attach`）、`[HarmonyPatch]` 类 `HeroSetPatch`（`PatchAll`）、配置 `Orbit.Color / Spin / HitMarkers`、
每次施放结束 `Logic.Send("stats")`、Python `@csharp.on("stats")` 回 `stats_ack`、`OnUnload` 清静态引用。

```bash
dotnet build modkit/examples/example_csharp/plugin -c Release     # -> examples/example_csharp/csharp/ExampleCsharp.dll（不入库）
modkit/sdk/gfmod build modkit/examples/example_csharp -o /tmp/out
```

## 12. 测试

- `loader.tests`（`CsharpTests.cs`）：csharp 段与目录核对、保留名、跨 mod 同名、`min_loader`、指纹含 dll、自动信任（缺省加载、有加载顺序）、旧 `csharp_trusted` 被忽略、
  市场白名单与 `has_csharp`；**用 example_csharp 的真实构建产物走一遍扫描校验**、节点种类表两边一致（`_skillspec.PRIMITIVES` 键 = `SkillMath.Kinds`；实机出过加载器不认识 `Custom`）；用测试插件程序集（`loader.tests/plugins/`）在宿主进程里跑：加载 → `OnLoad` → 停用（`OnUnload` 先于逆序清理、
  `UnpatchSelf`、服务撤销、节点注销）、重载（新的加载上下文）、注入过类型的拒绝重载、按依赖解析程序集、没有 `requires` 解析不到、失败回滚（全有或全无）、
  `OnLoad` 抛异常、节点没注册 / 注册了没登记的、mod id 不符、没有 `[GFModPlugin]`。
  宿主进程（macOS arm64、.NET 10）里 HarmonyX 的类型初始化就失败（MonoMod 不支持），所以补丁的安装 / 撤销经假平台记录；真实现就是 `CreateClassProcessor(t).Patch()` / `UnpatchSelf()`。
  `dotnet run -- stripped <dll>`：插件的被裁剪方法检查。
- `runtime/tests/test_csharp.py`：`Custom` 的规格、Timer 载体与参数、上报命中的核对（半径夹紧、per_victim、max_range、按对象号、max_hits、过期 / 别的玩家 / 别的 mod）、
  `CustomEvent`、两个方向的消息编码与分发、类型 71 / 72 互不干扰；示例 `example_csharp` 的启动与结算。
- `sdk/tests/test_csharp.py`：构建产物与契约、节点名单、csharp 段规则、保留名与程序集名读取（纯 Python 读 .NET 元数据）、保留名与加载器同值、打包白名单、`new --csharp` 模板、`sdk-refs`、重载标记。

## 13. 实机未验证 / 最可能出问题的地方

1. **插件补丁 interop 方法**（示例的 `HeroSetPatch`）：经 Il2CppInterop 的原生跳板，与平台自己的补丁同一条路；从非默认加载上下文的程序集打补丁没有实测过。判据：`GFDIAG csharp patch … class=ExampleCsharp.HeroSetPatch` 与之后的 `hero ready pid=`；失败是 `PATCHFAIL`。
2. **注入类型**（`OrbSpin`）：`ClassInjector` 对非默认上下文里的类型。判据：`GFDIAG csharp inject … type=ExampleCsharp.OrbSpin`，光球是否自转；失败时 `OnLoad` 报错、整套不启用（`report.json`）。
3. **载体 Timer 的提前结束**：`SetEnableManualEnd + ShootEnd` 与 `confirm` 同一机制，但用在武器开火技能（`kind="shoot"`）里没实测。判据：`node-end … why=finish` 与逻辑层 `node-end` 几乎同时；
   若客户端 `why=timeout` 而光球早没了，说明 Over 没报上去（节点只是到时结束，不影响结算）。
4. **瞄准取值**：`CArgBase.GetCameraCenterPosition / GetSceneCenterPosition` 传的是 Timer 载体（射线节点传的是射线节点）；取不到时退回施放者朝向（`GFDIAG csharp node-aim-failed`）。
5. **活物层掩码**：`OverlapCreatures` 用游戏射线掩码去掉场景层；若怪物碰撞体不在这些层，客户端检测不到、就不会上报（逻辑层不会错算）。判据：贴脸也没有 `send … hit` 日志。
6. **`C2GSClientEvent` 类型 72**：与界面的 71 同路径；逻辑层 `hit sid=9871 … dealt=` 有就是通了。联机未测。
7. `BepInEx/config/gfmod.<id>.<插件>.cfg` 在第一次访问 `ctx.Config` 时创建。
