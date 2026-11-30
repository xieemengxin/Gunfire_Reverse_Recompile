// GFMod.Api：mod 自带的 C# 插件与平台之间的公共接口（docs/csharp_plugins.md）。
// 能力对标 BepInEx 插件：插件可以直接用 Harmony、ClassInjector、全部 interop 类型；这里的上下文是"托管与便利"（卸载时自动清理），不是沙盒。
// 规则（加载器强制）：
//   * 插件类必须带 [GFModPlugin("<mod id>", "<插件 id>", "<版本>")] 并实现 IGFModPlugin；mod id 必须是所在 mod 的 id，否则整套 mod 不启用。
//   * OnLoad 在加载器初始化期调用（游戏表还没就绪）：OnLoad 里不读游戏表、不碰静态构造会读表的游戏类型；要读表等 Events.GameReady。
//   * 日志用 ctx.Log（带 [<mod id>/<插件 id>] 前缀，写进 LogOutput.log，最近的错误在创意工坊详情里可见）。
// 这个文件只有接口与特性，不含实现：实现在加载器（loader/CSharpPlugins*.cs）。
using System;
using System.Collections.Generic;
using BepInEx.Configuration;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Api;

public static class ApiInfo
{
    /// <summary>
    ///     接口版本（"主.次"）= 实际加载的 GFMod.Api 程序集的版本（来源 sdk/gfmod_sdk/data/loader_features.json 的 api_version）。
    ///     static readonly 而不是 const：插件编译时不会内联成编译那一刻的值，运行时读到的是平台实际提供的那一份。
    ///     插件编译时引用的接口版本决定它需要的最低加载器（gfmod build 按功能表推算 mod.json 的 min_loader）；接口只做向后兼容的新增。
    /// </summary>
    public static readonly string Version = ReadVersion();

    static string ReadVersion()
    {
        var v = typeof(ApiInfo).Assembly.GetName().Version;
        return v == null ? "0.0" : $"{v.Major}.{v.Minor}";
    }
}

/// <summary>插件向 GFMod 注册自己的身份。没有这个特性的类不会被当作插件；mod id 与所在 mod 不符时整套 mod 不启用。</summary>
[AttributeUsage(AttributeTargets.Class, AllowMultiple = false, Inherited = false)]
public sealed class GFModPluginAttribute : Attribute
{
    public GFModPluginAttribute(string modId, string pluginId, string version)
    {
        ModId = modId;
        PluginId = pluginId;
        Version = version;
    }

    public string ModId { get; }
    public string PluginId { get; }
    public string Version { get; }
}

/// <summary>插件入口。一个 mod 可以有多个插件类（各自一个上下文）。</summary>
public interface IGFModPlugin
{
    /// <summary>加载：mod 校验通过、按依赖顺序调用。抛异常 = 这个 mod 加载失败（整套 mod 不启用，已加载的部分撤销）。</summary>
    void OnLoad(IGFModContext ctx);

    /// <summary>卸载（开发期重载 / 加载失败回滚）：先调这里，然后平台撤销经上下文登记的一切（补丁、对象、组件、节点、事件、Track 的清理）。</summary>
    void OnUnload();
}

public interface IGFModContext
{
    string ModId { get; }
    string ModVersion { get; }
    /// <summary>mod 目录（BepInEx/mods/&lt;id&gt;/）的绝对路径。</summary>
    string ModDir { get; }
    string PluginId { get; }
    string PluginVersion { get; }

    /// <summary>运行这个插件的 GFMod 加载器版本（如 "0.3.0"；接口 1.1 起）。mod 需要的最低加载器由 gfmod build 写进 mod.json 的 min_loader，低于它的加载器根本不会加载这个 mod。</summary>
    string LoaderVersion { get; }

    /// <summary>带 [&lt;mod id&gt;/&lt;插件 id&gt;] 前缀的日志（经加载器的日志源进 LogOutput.log）。</summary>
    IModLog Log { get; }

    /// <summary>按插件隔离的 Harmony 实例（id = gfmod.plugin.&lt;mod id&gt;.&lt;插件 id&gt;），卸载时 UnpatchSelf。插件自己 new 的 Harmony 不会被自动撤销。</summary>
    Harmony Harmony { get; }

    /// <summary>对本插件程序集里所有带 [HarmonyPatch] 的类逐个打补丁：某个类失败只丢掉它自己并记 PATCHFAIL（不中断其它类）。返回失败的类数。</summary>
    int PatchAll();

    /// <summary>对一个 [HarmonyPatch] 类打补丁；失败记 PATCHFAIL 并返回 false。</summary>
    bool PatchClass(Type patchClass);

    /// <summary>插件的配置文件 BepInEx/config/gfmod.&lt;mod id&gt;.&lt;插件 id&gt;.cfg（与 BepInEx ConfigFile 同用法；不放 mod 目录：mod 目录进联机指纹、更新时整体替换）。</summary>
    ConfigFile Config { get; }

    /// <summary>平台托管的 GameObject / 组件 / Unity 对象（卸载时销毁）。</summary>
    IManagedObjects Objects { get; }

    /// <summary>平台事件（游戏就绪 / 进局 / 换关 / 出局 / 回大厅 / 每帧）。处理函数里的异常由平台捕获并按 mod 记录。</summary>
    IGameEvents Events { get; }

    /// <summary>读本 mod 目录里的文件、资源包、PNG。</summary>
    IModAssets Assets { get; }

    /// <summary>与逻辑层（本 mod 的 Python，gfmod.csharp）通信。</summary>
    ILogicChannel Logic { get; }

    /// <summary>注册自定义节点（@skill 里的 node.Custom("&lt;名字&gt;")）。</summary>
    INodeRegistry Nodes { get; }

    /// <summary>
    ///     把托管类型注入 il2cpp（ClassInjector.RegisterTypeInIl2Cpp），用于自定义 MonoBehaviour 等。注入的类型无法注销：
    ///     注入过类型的插件卸载时只能"停用"（对象 / 补丁 / 登记照常撤销，程序集留在进程里，开发期重载会被拒绝并提示重启游戏）。
    ///     直接调 ClassInjector 也行：加载器在 OnLoad 之后检查本程序集的类型是否已注入，同样记为"注入过类型"。
    /// </summary>
    void RegisterType<T>() where T : class;

    void RegisterType(Type type);

    /// <summary>卸载时 Dispose（逆序）。用于插件自己挂的游戏委托、线程、文件句柄等平台不认识的东西。</summary>
    T Track<T>(T disposable) where T : IDisposable;

    /// <summary>卸载时执行（逆序，与 Track 同一队列）。</summary>
    void OnCleanup(Action undo);

    /// <summary>游戏是否已就绪（大厅已出现、表可读）。</summary>
    bool GameReady { get; }

    /// <summary>主相机的视野（FOV）偏移：与技能 / 形态的 fov 步骤同一个按持有者登记的栈（栈顶生效），插件卸载时撤掉自己的。</summary>
    ICameraControl Camera { get; }

    /// <summary>原版武器准星的显隐：与形态准星同一组持有者（有任何持有者就隐藏），插件卸载时撤掉自己的。</summary>
    ICrosshairControl Crosshair { get; }
}

/// <summary>
///     主相机的视野偏移（docs/csharp_plugins.md「镜头与准星」）。每个持有者（owner，本插件内的名字）压一项偏移，栈顶生效、栈空回原值；
///     技能 / 形态的 fov 步骤也在这个栈里，所以插件结束时只撤自己的那一项，不会把技能正在用的视野一起撤掉。
/// </summary>
public interface ICameraControl
{
    /// <summary>压一项视野偏移 delta（度；正数 = 视野变宽），time 秒缓入。owner 已压过就换成新值并挪到栈顶。</summary>
    void PushFov(string owner, float delta, float time = 0.1f);

    /// <summary>拿掉 owner 的偏移：它在栈顶时 time 秒缓回下一项 / 原值，不在栈顶只拿掉。返回它是否压过。</summary>
    bool PopFov(string owner, float time = 0.15f);
}

/// <summary>原版武器准星的显隐（docs/csharp_plugins.md「镜头与准星」）：有任何持有者（插件的 owner、形态准星）就隐藏，最后一个撤销时还原。</summary>
public interface ICrosshairControl
{
    /// <summary>以 owner 的名义隐藏原版准星（同一个 owner 重复调用只算一次）。</summary>
    void HideVanilla(string owner);

    /// <summary>撤销 owner 的隐藏；返回它是否隐藏过。所有持有者都撤销后原版准星还原。</summary>
    bool RestoreVanilla(string owner);

    /// <summary>原版准星此刻是否被（任何持有者）隐藏。</summary>
    bool VanillaHidden { get; }
}

public interface IModLog
{
    void Info(string message);
    void Warning(string message);
    void Error(string message);
    void Error(string message, Exception exception);
    void Debug(string message);
}

/// <summary>由平台托管、卸载时自动销毁的对象。</summary>
public interface IManagedObjects
{
    /// <summary>
    ///     新建 GameObject（persistent = 过场景不销毁：平台设 HideAndDontSave + DontDestroyOnLoad）。卸载时销毁。
    ///     OnLoad（加载期，第一个场景还没载入）里要建常驻物体（例如 Attach 托管组件的宿主）必须用它——自己 new GameObject 只做 DontDestroyOnLoad 会在场景载入时被销毁。
    /// </summary>
    GameObject Create(string name, bool persistent = true);

    /// <summary>go.AddComponent&lt;T&gt;()（T 是游戏 / Unity 的组件，或经 RegisterType 注入的自定义 MonoBehaviour），卸载时销毁这个组件。</summary>
    T AddComponent<T>(GameObject go) where T : Component;

    /// <summary>
    ///     给 go 挂一个平台的代理组件，每帧转发给 behaviour（不需要注入类型：插件保持可卸载）。go 销毁或句柄 Dispose 时停止；卸载时一并移除。
    ///     behaviour 里抛的异常由平台捕获、按 mod 记录，连续出错 10 次后自动停用这个 behaviour。
    /// </summary>
    IBehaviourHandle Attach(GameObject go, IBehaviour behaviour);

    /// <summary>登记一个 Unity 对象（材质、贴图、网格、别处建的 GameObject…），卸载时 Object.Destroy。</summary>
    T Track<T>(T obj) where T : UnityEngine.Object;

    /// <summary>立即销毁并取消登记。</summary>
    void Destroy(UnityEngine.Object obj);
}

/// <summary>代理组件转发的回调（都有缺省空实现）。dt = Time.deltaTime。</summary>
public interface IBehaviour
{
    void Update(float dt) { }
    void LateUpdate(float dt) { }
    /// <summary>GameObject 被销毁、句柄 Dispose 或插件卸载时调一次。</summary>
    void OnDestroy() { }
}

public interface IBehaviourHandle : IDisposable
{
    GameObject GameObject { get; }
    bool Alive { get; }
}

public interface IGameEvents
{
    /// <summary>游戏就绪（第一次进大厅，表可读）。订阅时已经就绪的会在下一帧补发一次。</summary>
    event Action GameReady;
    /// <summary>回到大厅（每次）。</summary>
    event Action Lobby;
    /// <summary>进局：本局第一次建好本机英雄。</summary>
    event Action WarStarted;
    /// <summary>每一关建好本机英雄（含进局的第一关；换关时再发）。参数是第几次（本局从 1 起）。</summary>
    event Action<int> LevelStarted;
    /// <summary>出局（结算 / 退出战斗），参数是原因（ClearHero / OutWarClear）。</summary>
    event Action<string> WarEnded;
    /// <summary>每帧（参数 Time.deltaTime）。</summary>
    event Action<float> Update;
}

public interface IModAssets
{
    /// <summary>mod 目录内的绝对路径（rel 不能跳出 mod 目录）。</summary>
    string Path(string rel);
    bool Exists(string rel);
    byte[] ReadBytes(string rel);
    string ReadText(string rel);
    /// <summary>AssetBundle.LoadFromFile（同一路径只载一次），卸载时 Unload(true)。不要载 model.json 已声明的包（加载器已经载过，Unity 拒绝同一个包载两次）。</summary>
    AssetBundle LoadBundle(string rel);
    /// <summary>PNG / JPG -> Texture2D（卸载时销毁）。</summary>
    Texture2D LoadTexture(string rel);
    /// <summary>PNG / JPG -> Sprite（整张图，卸载时销毁）。</summary>
    Sprite LoadSprite(string rel);
}

/// <summary>逻辑层发来的一条消息（gfmod.csharp.send）。</summary>
public sealed class LogicMessage
{
    public string ModId;
    public string Channel;
    /// <summary>消息内容（JSON 文本）。</summary>
    public string Json;
    /// <summary>消息挂在哪个英雄对象上（OCAni.ObjectID）。</summary>
    public int HeroObjectId;
    /// <summary>是不是发给本机英雄的（to="self" 只有本机英雄收到；to="all" 每个客户端都收到）。</summary>
    public bool ForLocalHero;
}

public interface ILogicChannel
{
    /// <summary>
    ///     发给本 mod 的逻辑层（Python 里 @csharp.on(channel) 的处理函数，ev.player 是发包的玩家）。json 是 JSON 文本，UTF-8 后不超过 400 字节。
    ///     走原版 C2S 包 C2GSClientEvent（单机发本机逻辑层、联机发主机）。不在局内（没有本机英雄）时返回 false。
    /// </summary>
    bool Send(string channel, string json);

    /// <summary>收逻辑层的 csharp.send(英雄, channel, 数据)。只收本 mod 的消息。</summary>
    void On(string channel, Action<LogicMessage> handler);
}

public interface INodeRegistry
{
    /// <summary>
    ///     注册自定义节点：name 不带 mod 前缀（全名 "&lt;mod id&gt;:&lt;name&gt;"），必须登记在 mod.json 的 csharp.nodes 里。
    ///     每次技能建这个节点时调 factory 得到一个新实例。OnLoad 结束时 csharp.nodes 里的名字必须都已注册，否则 mod 加载失败。
    /// </summary>
    void Register(string name, Func<ICustomNode> factory);
}

/// <summary>自定义节点的客户端实现：节点存活期间（载体是 Timer 节点，两层同号）每帧 Update，结束时 End。</summary>
public interface ICustomNode
{
    void Start(INodeContext node);
    void Update(INodeContext node, float dt);
    /// <summary>
    ///     why：timeout（到时）/ finish（自己 Finish）/ halt（技能被打断）/ skill-end / skill-gone（所属施放已收尾）/ orphan（超过载体时长还没结束）/
    ///     level（换关）/ war-end（离开战斗、回大厅）/ unload（插件停用、卸载、重载）。无论哪种原因，End 之后平台都会销毁 Root 与 Own 登记的对象。
    /// </summary>
    void End(INodeContext node, string why);
}

public interface INodeContext
{
    /// <summary>全名 "&lt;mod id&gt;:&lt;名字&gt;"。</summary>
    string Name { get; }
    string ModId { get; }
    int SkillSid { get; }
    /// <summary>节点在技能里的序号（两层同号：节点号 = 序号 &lt;&lt; 8）。</summary>
    int NodeIndex { get; }
    /// <summary>per_trajectory 的链号（第几发），普通技能为 0。</summary>
    int Chain { get; }
    /// <summary>施放者是不是本机玩家（只有本机施放的节点能上报命中、提前结束）。</summary>
    bool IsLocal { get; }
    int CasterObjectId { get; }
    Vector3 CasterPosition { get; }
    /// <summary>节点开始时的瞄准：本机施放 = 镜头中心射线（起点、方向、命中点 / 最远处）；别人施放 = 施放者的位置与朝向。</summary>
    Vector3 AimOrigin { get; }
    Vector3 AimDirection { get; }
    Vector3 AimPoint { get; }
    /// <summary>载体 Timer 的时长（秒，= 节点的 time 参数）与已经过的时间。</summary>
    float Duration { get; }
    float Elapsed { get; }
    /// <summary>蓄力比例 0..1（hold 技能）。</summary>
    double Charge { get; }
    /// <summary>node.Custom("名字", **参数) 的参数（JSON 对象文本；两层同一份）。</summary>
    string ArgsJson { get; }
    T Arg<T>(string name, T fallback);
    /// <summary>平台为这个节点建的空 GameObject（在施放者位置），节点结束时销毁：把表现挂在它下面。</summary>
    GameObject Root { get; }

    /// <summary>
    ///     登记一个由本节点负责销毁的对象（GameObject、组件、材质……），返回它本身。节点结束时（任何原因：到时、Finish、打断、所属施放被顶掉、换关、
    ///     回大厅、插件停用）平台销毁 Root 与全部登记的对象，不依赖父子关系——中途 SetParent 离开 Root 的也不会留下。
    ///     节点自己提前销毁的对象不用取消登记（已销毁的跳过）；节点已经结束后再登记的对象立即销毁。
    /// </summary>
    T Own<T>(T obj) where T : UnityEngine.Object;

    IModLog Log { get; }

    /// <summary>本节点还能上报几次命中（max_hits 减去已上报的；客户端先拦，逻辑层再按同一上限核对）。</summary>
    int HitsLeft { get; }

    /// <summary>
    ///     上报"在 point 处、半径 radius 内命中"：逻辑层在那里按游戏的取目标找敌人（离施放者不超过 max_range），每个受击者调一次节点的 Hit
    ///     （cls.deal 等照常用）。只有本机施放的节点能报；返回是否发出。tag 原样交给逻辑层（ev / skill 上的 custom_hit['tag']）。
    /// </summary>
    bool ReportHit(Vector3 point, float radius, string tag = null);

    /// <summary>按对象号上报命中一个目标（插件自己找到了受击者的对象号时用）；逻辑层核对它是敌人且在 max_range 内。</summary>
    bool ReportHitObject(int objectId, Vector3 point, string tag = null);

    /// <summary>发给逻辑层这个节点类的 CustomEvent(cls, skill, data) 回调（JSON，≤ 300 字节）。只有本机施放的节点能发。</summary>
    bool SendToLogic(string json);

    /// <summary>提前结束本节点（本机施放才有效：载体 Timer 报 Over，逻辑层的同号节点跟着结束）。</summary>
    void Finish();

    /// <summary>以 center 为心、radius 为半径的球里，活物层（怪物等，不含场景层）的碰撞体。用来做客户端的碰撞判定。</summary>
    Collider[] OverlapCreatures(Vector3 center, float radius);

    /// <summary>
    ///     碰撞体 -> 游戏对象号（与逻辑层的对象号同一个；游戏自己的射线命中就是这样认人的：SkillFunction.GetGameObjectByCollider + GetRaycastID）。认不出来返回 0。
    /// </summary>
    int ObjectIdOf(Collider collider);

    /// <summary>
    ///     球里碰到的对象（按对象号去重，去掉施放者自己与认不出来的；不保证是敌人——逻辑层按对象号核对）。上报命中优先用这个 + ReportHitObject。
    /// </summary>
    IReadOnlyList<ObjectContact> OverlapObjects(Vector3 center, float radius);
}

/// <summary>OverlapObjects 的一项：对象号、碰到的碰撞体、碰撞体上离球心最近的点。</summary>
public struct ObjectContact
{
    public int ObjectId;
    public Collider Collider;
    public Vector3 Point;
}
