# GFMod.Api 速查

正本：`modkit/api/GFModApi.cs`（XML 文档注释随 `GFMod.Api.xml` 分发，IDE 里能看到）。

## 入口

| 类型 | 成员 |
|---|---|
| `[GFModPlugin(modId, pluginId, version)]` | 必须；`modId` = 所在 mod 的 id |
| `IGFModPlugin` | `OnLoad(IGFModContext ctx)`、`OnUnload()` |
| `ApiInfo.Version` | 接口版本（当前 `"1.2"`：1.2 加了 `Camera` / `Crosshair`；`static readonly`，读的是运行时实际加载的 `GFMod.Api`） |

## `IGFModContext`

| 成员 | 卸载时 |
|---|---|
| `ModId / ModVersion / ModDir / PluginId / PluginVersion / GameReady` | — |
| `LoaderVersion`（加载器版本，如 `"0.3.0"`；接口 1.1 起） | — |
| `Log`（`IModLog`：`Info / Warning / Error(msg[, ex]) / Debug`） | — |
| `Harmony`（id `gfmod.plugin.<mod>.<插件>`）、`PatchAll()`、`PatchClass(Type)` | `UnpatchSelf` |
| `Config`（BepInEx `ConfigFile`，`BepInEx/config/gfmod.<mod>.<插件>.cfg`） | 保存 |
| `Objects`：`Create(name, persistent=true)`、`AddComponent<T>(go)`、`Attach(go, IBehaviour)` → `IBehaviourHandle`、`Track(UnityEngine.Object)`、`Destroy(obj)` | 全部销毁 |
| `Events`：`GameReady`、`Lobby`、`WarStarted`、`LevelStarted(int)`、`WarEnded(string)`、`Update(float)` | 全部退订 |
| `Assets`：`Path / Exists / ReadBytes / ReadText / LoadBundle / LoadTexture / LoadSprite` | 包 `Unload(true)`、贴图 / 精灵销毁 |
| `Logic`：`Send(channel, json)` → bool、`On(channel, Action<LogicMessage>)` | 处理函数移除 |
| `Nodes`：`Register(name, Func<ICustomNode>)` | 注销；正在跑的节点 `End("unload")` |
| `Camera`：`PushFov(owner, delta, time=0.1)`、`PopFov(owner, time=0.15)` → bool（与技能 / 形态的 `fov` 同一个持有栈：栈顶生效，只撤自己的） | 撤掉本插件的全部偏移 |
| `Crosshair`：`HideVanilla(owner)`、`RestoreVanilla(owner)` → bool、`VanillaHidden`（与形态准星并列的持有者，最后一个撤销时还原） | 撤掉本插件的全部隐藏 |
| `RegisterType<T>()` / `RegisterType(Type)` | 无法注销：插件变成"只能停用" |
| `Track(IDisposable)` / `OnCleanup(Action)` | 逆序执行 |

`IBehaviour`（都有缺省空实现）：`Update(dt)`、`LateUpdate(dt)`、`OnDestroy()`。连续出错 10 次自动停用。

`LogicMessage`：`ModId`、`Channel`、`Json`、`HeroObjectId`、`ForLocalHero`。

## 自定义节点

`ICustomNode`：`Start(INodeContext)`、`Update(INodeContext, float dt)`、`End(INodeContext, string why)`；`why` ∈ `timeout / finish / halt / interrupted / skill-end / war-end / unload / orphan`。

| `INodeContext` | 说明 |
|---|---|
| `Name`（`<mod>:<名字>`）、`ModId`、`SkillSid`、`NodeIndex`、`Chain` | 身份 |
| `IsLocal`、`CasterObjectId`、`CasterPosition`（实时） | 施放者 |
| `AimOrigin / AimDirection / AimPoint` | 节点开始时的瞄准（本机：镜头中心射线；别人：施放者朝向） |
| `Duration / Elapsed / Charge` | 时长（= `time`）、已过时间、蓄力比例 |
| `ArgsJson`、`Arg<T>(name, fallback)` | `node.Custom(...)` 的参数 |
| `Root`、`Log` | 节点结束时销毁的空 GameObject |
| `Own(obj)` | 登记由本节点负责销毁的对象（返回它本身）；节点任何原因结束都销毁 Root 与全部登记对象，不依赖父子关系；日志 `node-end … owned= destroyed= leaked=` |
| `HitsLeft`、`ReportHit(point, radius, tag)`、`ReportHitObject(objectId, point, tag)` | 上报命中（只有本机施放） |
| `SendToLogic(json)` | → 节点类的 `CustomEvent(cls, skill, data)` |
| `Finish()` | 提前结束（本机施放）；所属施放已被连发的新施放顶掉时只结束自己的客户端节点（`node-finish-local`） |
| `OverlapCreatures(center, radius)` | 活物层的碰撞体（客户端碰撞判定） |
| `ObjectIdOf(collider)`、`OverlapObjects(center, radius)` -> `ObjectContact{ObjectId, Collider, Point}` | 碰撞体 -> 对象号（与逻辑层同号）；球里碰到的对象（去掉施放者自己）。**上报命中优先 `OverlapObjects` + `ReportHitObject`** |

## 逻辑层（Python）

| 写法 | 说明 |
|---|---|
| `class X(node.Custom("名字", **参数))` | 平台参数 `time`（必填）/ `max_hits`（8）/ `max_range`（40）/ `hit_radius`（3）/ `per_victim`（1）/ `damage` / `when`；回调 `Hit`、`End`、`Trigger`、`CustomEvent` |
| `cls.args(skill)` | 插件参数（dict） |
| `csharp.send(英雄, 频道, 数据, to="self"\|"all", mod=None)` | 发给插件 |
| `@csharp.on(频道)` → `fn(ev)`：`ev.player / ev.mod / ev.channel / ev.data / ev.reply(数据, channel=None)` | 收插件的消息 |
