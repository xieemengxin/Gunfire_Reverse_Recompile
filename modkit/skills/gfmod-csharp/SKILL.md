---
name: gfmod-csharp
description: 给 GFMod 的 mod 写 C# 插件时使用——mod.json 的 csharp 段与 csharp/*.dll、[GFModPlugin] 注册与 IGFModPlugin 生命周期、IGFModContext（日志、按插件隔离的 Harmony 与 PatchAll、配置、托管对象与代理组件、RegisterType 注入 MonoBehaviour、平台事件、资源、与 Python 通信 gfmod.csharp）、自定义节点 node.Custom 的两层约定与命中上报核对、卸载 / 停用 / 开发期重载、自动信任与市场、gfmod new --csharp / sdk-refs / csharp-check / csharp-reload、被裁剪方法与初始化期规则。
---

# C# 插件

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-csharp/`。全文与依据：[csharp_plugins.md](../../docs/csharp_plugins.md)；接口速查：[reference/api.md](reference/api.md)；
模板：`templates/`（`gfmod new --csharp` 生成同样的东西）；示例：`modkit/examples/example_csharp/`。

## 能力与规则

- **能力对标 BepInEx 插件**：Harmony 补丁（Prefix / Postfix / Transpiler / Finalizer）、`ClassInjector` 注入自定义 MonoBehaviour、全部 interop 类型、配置文件。
  平台上下文 `IGFModContext` 是"托管与便利"不是沙盒：经它做的事卸载时自动撤销；绕过它做的（自己 `new Harmony`、挂游戏委托、改静态字段）要自己在 `OnUnload` 里撤销或 `ctx.Track / OnCleanup` 登记。
- **必须向 GFMod 注册**：插件类带 `[GFModPlugin("<mod id>", "<插件 id>", "<版本>")]` 并实现 `IGFModPlugin`；mod id 与所在 mod 不符、实现了接口却没有特性 → 整套 mod 不启用。
  一个 mod 可以有多个插件类。`[BepInPlugin]` 不起作用（BepInEx 不扫 `BepInEx/mods/`），日志会提示改用 `[GFModPlugin]`。
- **日志用 `ctx.Log`**（`[<mod>/<插件>]` 前缀，进 `LogOutput.log`；错误进创意工坊详情）。经平台分发的回调里的异常平台捕获并按 mod 记 `GFDIAG csharp error`。
- **`OnLoad` 在加载器初始化期调用**：不读游戏表、不碰静态构造会读表的游戏类型；要读表等 `ctx.Events.GameReady`。
- **不携带平台程序集**：`GFMod.Api`、BepInEx、Harmony、interop 一律 `Private="false"` 引用，`csharp/` 里只放自己的程序集（文件名 = 程序集名）。
- 平台硬规则照样适用：不顶替原版 ID、il2cpp 字典不 `foreach`、Harmony 有重载写参数类型、不调被裁剪的方法（`gfmod csharp-check`）。

## 做一个带插件的 mod

```bash
gfmod new mymod --csharp                         # mod.json 写 csharp 段；plugin/MymodPlugin.csproj + Plugin.cs；logic/plugin_skill.py（node.Custom 示例）
gfmod sdk-refs ~/gfmod-refs --game "<游戏目录>"   # 编译用引用（GFMod.Api、BepInEx 核心、本机 interop；只给编译用，不分发）
dotnet build mymod/plugin -p:GFModRefs=$HOME/gfmod-refs     # 产物 -> mymod/csharp/MymodPlugin.dll（gfmod build 只复制现成的 dll；dll 比插件源码旧会警告“先 dotnet build”）
gfmod csharp-check mymod/csharp/MymodPlugin.dll  # 被裁剪方法检查（ERROR 必抛；WARN 要实机核对）
gfmod csharp-check --obfuscation mymod/csharp/MymodPlugin.dll   # 混淆检测：市场不收混淆的插件（gfmod pack 命中即失败，build 只警告）
gfmod build mymod -o /tmp/out && gfmod install /tmp/out/mymod "<游戏目录>"
```

`mod.json`：`"csharp": {"assemblies": ["MymodPlugin.dll"], "nodes": ["strike"]}`。`min_loader` 不用写：`gfmod build` 按插件引用的 `GFMod.Api` 版本与用到的接口、`node.Custom` 等推算（功能表），写进产物 `mod.json` 顶层与 `csharp` 段；写了比推算的低会构建失败。
带 C# 插件的 mod **自动信任**、缺省直接加载（不需要确认）；创意工坊列表里标 `[C#]`，详情里有程序集、节点与插件最近的错误。
**不要混淆插件**：`gfmod pack` 对 `csharp/*.dll` 做混淆检测（规则 `modkit/sdk/gfmod_sdk/data/csharp_obfuscation_rules.json`，市场服务端审核同一份，另加杀毒扫描），命中即拒绝打包。

## 自定义节点（`node.Custom`）

```python
class Orbit(node.Custom("orbit_shot", count=3, turns=2)):   # 名字登记在 csharp.nodes；参数 = JSON 字面量，两层同一份
    time = 3.5; max_hits = 6; max_range = 40.0; hit_radius = 1.0; per_victim = 2; damage = "weapon"
    @classmethod
    def Hit(cls, skill): fx.weapon_damage(skill, pct=100)    # 每个核对通过的受击者一次；cls.args(skill) 取参数
    @classmethod
    def CustomEvent(cls, skill, data): ...                    # 插件 node.SendToLogic(json)
```

```csharp
ctx.Nodes.Register("orbit_shot", () => new OrbitNode());     // ICustomNode：Start / Update(dt) / End(why)
// 节点里：node.Arg("turns", 2)、node.CasterPosition、node.AimDirection、node.Root（节点结束时销毁）、node.Own(go)（节点建的对象都登记：任何原因结束都销毁，不靠父子关系）、
//        node.OverlapObjects(点, r)（碰到的对象号，已去掉自己）+ node.ReportHitObject(对象号, 点, "tag")（优先）、node.ReportHit(点, r)、node.Finish()
```

- 载体是 **Timer**（两层同号、同时长、times=1）：`time` 到了一定结束；插件 `Finish()` 提前结束（客户端报 Over）。节点号按声明顺序，与其它原语同规则。
- **命中只由施放者本机的插件上报**；逻辑层权威核对：节点实例活着且属于发包玩家、`max_hits`、离施放者 ≤ `max_range`、半径 ≤ `hit_radius`、游戏取目标认的敌人、每个受击者 ≤ `per_victim`；
  通过的逐个调节点的 `Hit`（`m_Update['CurVID']` = 受击者，`cls.deal` / 声明式 damage / `after_hit` 照常）。上报点与 tag：`skill.m_Cache['_gfmod']['custom_hit']`。
- 不能用在怪物技能；插件没加载时客户端只剩载体 Timer（`GFDIAG csharp node-missing`）。

## 镜头与准星

```csharp
ctx.Camera.PushFov("scope", -20f, 0.2f);   // 视野偏移：与技能 / 形态的 fov 同一个持有栈（栈顶生效）；PopFov("scope") 只撤自己的
ctx.Crosshair.HideVanilla("scope");        // 隐藏原版准星：与形态准星并列的持有者，最后一个 RestoreVanilla 时还原
```

卸载时平台撤掉本插件登记的全部偏移与隐藏（`GFDIAG csharp present-release`）。不要直接改主相机的 `fieldOfView` 或准星画布的 `CanvasGroup`（持有栈不空的期间平台每帧按它写）。见 [csharp_plugins.md](../../docs/csharp_plugins.md) §5a。

## 与逻辑层通信

```python
from gfmod import csharp
csharp.send(hero, "hud", {"n": 3}, to="self")    # -> ctx.Logic.On("hud", m => m.Json)
@csharp.on("stats")
def on_stats(ev): ev.reply({"ok": True})          # <- ctx.Logic.Send("stats", json)（≤ 400 字节；不在局内返回 false）
```

通道复用 `gfmod.ui` 的（下发 `GS2CMonsterActionSM` 的 `gfmod:cs:` 分片，上行 `C2GSClientEvent` 类型 72）。

## 卸载、停用、重载

- 停用顺序：`OnUnload` → 结束正在跑的自定义节点 → 注销节点 → `UnpatchSelf` → 逆序 `Track / OnCleanup` → 事件 / 通道 / 托管对象 / 资源包。程序集留在进程里（不可回收的加载上下文，原因见文档 §1）。
- 开发期：`gfmod install` 新产物后 `gfmod csharp-reload mymod --game "<游戏目录>"`（只换插件；表行与 Python 要重启；指纹仍是启动时的）。
- **注入过 il2cpp 类型（`ctx.RegisterType` 或直接 `ClassInjector`）的插件只能停用、不能热重载**（重载被拒绝并提示重启游戏）。要热重载就用 `ctx.Objects.Attach(go, IBehaviour)`（平台代理组件，不需要注入）。
- **`OnLoad` 里建的常驻物体（托管组件的宿主等）用 `ctx.Objects.Create`**（平台设 HideAndDontSave + DontDestroyOnLoad）；自己 `new GameObject` 会在第一个场景载入时被销毁（`behaviour-died … ready=False`，Update 不再跑）。

## 多个 mod 补丁同一个函数

- 同一方法上各来源的补丁叠在一起：prefix 依次跑（返回 false 跳过原函数，后面的 prefix 用 `__runOriginal` 看）、postfix 依次跑（都写 `__result` 时最后一个赢）、transpiler 串联。
  先后用 `[HarmonyPriority]`、`[HarmonyBefore / HarmonyAfter("gfmod.plugin.<mod>.<插件>")]`（平台是 `gfmod.loader`）；同优先级按 mod 加载顺序。
- 能用平台接口就别补丁；要跳过原函数先看 `__runOriginal`；尽量不用 Transpiler，找不到目标就原样返回并记日志。
- `mod.json`：`load_after` / `load_before`（只排顺序）、`conflicts`（不能同时启用）。
- 加载器自动检测重叠：`GFDIAG csharp patch-overlap level=high|normal …`，创意工坊详情列出"与谁修改了同一函数"，高风险列表行标 `[!]`。详见 [csharp_plugins.md](../../docs/csharp_plugins.md) §9a。

## 排查

`GFDIAG csharp …`：`mod-loaded` / `mod-failed` / `PATCHFAIL` / `inject` / `error … where=` / `node-start` / `node-end why= owned= destroyed= leaked=`（leaked 应为 0）/ `node-leak` / `node-abort` / `behaviour-update` / `behaviour-died` / `send` / `recv`；逻辑层 `hit … dealt=` / `hit-stale` / `hit-reject`。
总表在 [csharp_plugins.md](../../docs/csharp_plugins.md) §10，实机最可能出问题的地方在 §13。
