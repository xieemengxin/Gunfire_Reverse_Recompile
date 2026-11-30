// 表现层的持有者（纯逻辑，不碰游戏类型，离线可测；Present.cs / SkillPresent.cs / ModCrosshair.cs / SkillAim.cs 用它驱动游戏）：
// 镜头视野（FOV）、按住减速、收枪、原版准星显隐、落点预览都是"全局只有一份"的表现量，多个施放 / 按住 / 形态实例 / 插件可能同时想改它。
// 规则同技能手（HandAnimModel.cs）：每个持有者登记自己的一份，结束时只撤自己的；生效值由全部持有者决定——
//   FOV：栈顶的偏移（Owned<double>，每个 fov 步骤一个令牌，令牌属于一个分组：一次施放 / 一次按住 / 一次形态 / 插件的持有者名），栈空回原值；
//   按住减速：每个按住一份倍数，全部相乘，乘在游戏此刻的速度上（游戏自己的"专注"减速照常生效），撤销只除掉自己的那一份；
//   收枪：有任何持有者就收着；最后一个持有者放手才抬枪；打断（旧技能收尾 + 新技能开始）在同一批里结算，枪不抬起再放下；
//   原版准星：有任何持有者就隐藏，最后一个撤销时还原；
//   落点预览：每个按住一份（行与开始时间），显示栈顶，松开时按它自己的设定取落点。
// 审计 P0-5 的依据：FovTween 全局单例（ModSkills.cs）、HoldSlow 只记一个 sid、每次施放无条件抬枪、VanillaSight 每帧 alpha 0 / 还原写 1、AimIndicator 只认当前 previewRow。
using System;
using System.Collections.Generic;
using System.Linq;
using GFMod.Api;

namespace GFMod.Loader;

/// <summary>表现的分组（一次施放 / 一次按住 / 一次形态）：结束（Closed）后它延时执行的步骤不再登记。</summary>
public interface IPresentGroup
{
    bool Closed { get; }
}

/// <summary>一次按住（蓄力 / 瞄准）：按下开始，松开 / 取消 / 被顶替 / 换绑结束。按引用比较。</summary>
public sealed class HoldToken : IPresentGroup
{
    static long serial;
    public readonly int Sid;
    public readonly long Serial;
    public bool Closed { get; private set; }

    public HoldToken(int sid)
    {
        Sid = sid;
        Serial = ++serial;
    }

    public void Close() => Closed = true;
    public override string ToString() => $"hold{Sid}#{Serial}";
}

/// <summary>一次形态（进入到退出）。按引用比较。</summary>
public sealed class ModeToken : IPresentGroup
{
    static long serial;
    public readonly string Id;
    public readonly long Serial;
    public bool Closed { get; private set; }

    public ModeToken(string id)
    {
        Id = id;
        Serial = ++serial;
    }

    public void Close() => Closed = true;
    public override string ToString() => $"mode-{Id}#{Serial}";
}

/// <summary>C# 插件经 ctx.Camera / ctx.Crosshair 登记的持有者：(mod, 插件, 名字)，按值比较；插件卸载时一并撤掉。</summary>
public sealed class PluginOwner : IEquatable<PluginOwner>
{
    public readonly string Mod, Plugin, Name;

    public PluginOwner(string mod, string plugin, string name)
    {
        Mod = mod ?? "";
        Plugin = plugin ?? "";
        Name = name ?? "";
    }

    public bool Equals(PluginOwner o) => o != null && o.Mod == Mod && o.Plugin == Plugin && o.Name == Name;
    public override bool Equals(object obj) => Equals(obj as PluginOwner);
    public override int GetHashCode() => HashCode.Combine(Mod, Plugin, Name);
    public bool Of(string mod, string plugin) => Mod == (mod ?? "") && Plugin == (plugin ?? "");
    public override string ToString() => $"plugin:{Mod}/{Plugin}:{Name}";
}

/// <summary>
///     fov 步骤的 until（_skillspec.FOV_UNTIL / fov_until_allowed 同一组）：这一项偏移什么时候撤。按所在的时间线取缺省、只认该时间线允许的写法：
///     施放（技能 start / end、节点时间线）end = 施放结束；按住（hold）release = 松开 / 取消，end = 放出去后跟着施放到结束；
///     形态 enter：exit = 退出形态；收尾（halt / cancel）与形态 exit：只能写秒数（缺省 0.3 秒）。
///     秒数 = 缓入之后再保持这么多秒（同旧的 back；写了 back > 0 而没写 until 时按 back）；施放 / 按住 / 形态里的秒数项最晚随所属分组结束撤掉。
/// </summary>
public static class FovUntil
{
    public const string End = "end", Release = "release", Exit = "exit", Seconds = "seconds";
    public static readonly string[] Names = Spec.Skill.FovUntil;       // _skillspec.FOV_UNTIL（end / release / exit）
    public const string Cast = "cast", Hold = "hold", ModeEnter = "mode-enter", Close = "close";   // 时间线
    public const double CloseSeconds = 0.3;                               // 收尾 / 形态 exit 里的 fov 缺省保持多久（旧行为：time + 0.3 秒后撤）

    public static string[] Allowed(string timeline) => timeline switch
    {
        Cast => new[] { End },
        Hold => new[] { Release, End },
        ModeEnter => new[] { Exit },
        _ => Array.Empty<string>()
    };

    public static string Default(string timeline) => timeline switch
    {
        Cast => End,
        Hold => Release,
        ModeEnter => Exit,
        _ => Seconds
    };

    /// <summary>这一步的 until：(种类, 秒数)。写法不被这条时间线接受时回缺省，note 说明原因（日志用；SDK 已拒绝这种写法）。</summary>
    public static (string Kind, double Seconds) Of(SkillStep st, string timeline, out string note)
    {
        note = null;
        if (st.Num.TryGetValue("until", out var sec)) return (Seconds, Math.Max(0, sec));
        if (st.Str.TryGetValue("until", out var u) && u != null)
        {
            if (Array.IndexOf(Allowed(timeline), u) >= 0) return (u, 0);
            note = $"until={u} not allowed in a {timeline} timeline (allowed: {string.Join("/", Allowed(timeline).Append("seconds"))})";
        }
        else if (st.Num.TryGetValue("back", out var back) && back > 0) return (Seconds, back);

        var d = Default(timeline);
        return d == Seconds ? (Seconds, CloseSeconds) : (d, 0);
    }
}

/// <summary>一个 fov 步骤登记的偏移。Group：所属分组（按住 until=end 放出去时转给施放）；Until / Seconds：何时撤。</summary>
public sealed class FovToken
{
    public object Group;
    public readonly string Until;
    public readonly double Seconds;
    public readonly string Label;
    public readonly long Serial;

    internal FovToken(object group, string until, double seconds, string label, long serial)
    {
        Group = group;
        Until = until;
        Seconds = seconds;
        Label = label;
        Serial = serial;
    }

    public override string ToString() => $"{Label}#{Serial}";
}

/// <summary>主相机 FOV 的偏移栈：栈顶生效、栈空回原值。Version 每次生效值可能变了就加一（FovTween 据此缓动，TweenTime 是这次的缓动时长）。</summary>
public sealed class FovModel
{
    public readonly Owned<double> Stack = new(0.0);
    long serial;
    public long Version { get; private set; }
    public double TweenTime { get; private set; } = 0.15;
    public bool Active => Stack.Count > 0;
    public double Target => Stack.Current;

    void Bump(double time)
    {
        Version++;
        TweenTime = Math.Max(0.01, time);
    }

    /// <summary>压一项（owner 已在栈里就挪到栈顶换值）。返回生效值是否可能变了。</summary>
    public bool Push(object owner, double delta, double time)
    {
        var changed = Stack.Push(owner, delta);
        if (changed) Bump(time);
        return changed;
    }

    /// <summary>fov 步骤：新建一个令牌（属于 group）压栈。</summary>
    public FovToken Step(object group, string until, double seconds, double delta, double time, string label)
    {
        var t = new FovToken(group, until, seconds, label, ++serial);
        Push(t, delta, time);
        return t;
    }

    /// <summary>拿掉一项：在栈顶时缓回下一项 / 原值（time 秒）。</summary>
    public OwnedPop Pop(object owner, double time = 0.15)
    {
        var p = Stack.Pop(owner);
        if (p == OwnedPop.Top) Bump(time);
        return p;
    }

    /// <summary>拿掉所有符合条件的项；栈顶换了才缓动。返回拿掉几项。</summary>
    public int PopWhere(Func<object, bool> match, double time = 0.15)
    {
        var top = Stack.Top;
        var n = Stack.RemoveAll(match);
        if (n > 0 && !Equals(Stack.Top, top)) Bump(time);
        return n;
    }

    /// <summary>拿掉 group 的令牌（which 为 null 时全部）。</summary>
    public int PopGroup(object group, double time = 0.15, Func<FovToken, bool> which = null) =>
        PopWhere(o => o is FovToken t && Equals(t.Group, group) && (which == null || which(t)), time);

    /// <summary>from 的令牌（符合 which 的）改属 to（位置与值不变）。返回改了几项。</summary>
    public int Regroup(object from, object to, Func<FovToken, bool> which = null)
    {
        var n = 0;
        foreach (var kv in Stack.Items)
            if (kv.Key is FovToken t && Equals(t.Group, from) && (which == null || which(t)))
            {
                t.Group = to;
                n++;
            }

        return n;
    }

    public void Clear()
    {
        if (Stack.Count == 0) return;
        Stack.Clear();
        Bump(0.15);
    }

    public override string ToString() => Stack.ToString();
}

/// <summary>原版武器准星的隐藏：有任何持有者就隐藏，最后一个撤销时还原。</summary>
public sealed class SightModel
{
    readonly Owned<bool> owners = new(false);
    public bool Hidden => owners.Count > 0;
    public int Count => owners.Count;

    /// <summary>登记隐藏。返回是否从"显示"变成"隐藏"。</summary>
    public bool Hide(object owner)
    {
        var was = Hidden;
        owners.Push(owner, true);
        return !was;
    }

    /// <summary>撤销 owner 的隐藏。返回是否因此还原（它是最后一个持有者）。</summary>
    public bool Show(object owner) => owners.Pop(owner) != OwnedPop.Absent && !Hidden;

    public int ShowWhere(Func<object, bool> match) => owners.RemoveAll(match);
    public bool Holds(object owner) => owners.Contains(owner);
    public void Clear() => owners.Clear();
    public override string ToString() => "[" + string.Join(", ", owners.Items.Select(kv => kv.Key)) + "]";
}

/// <summary>
///     收枪（weapon_down / weapon_up）的持有者计数：有任何持有者就收着，最后一个放手才抬。
///     批（BeginBatch / EndBatch）：新技能放出前打断旧技能（InterruptFor 在 InitSkill 之前）——旧技能收尾时没人收着了，先记下"待抬"；
///     同一批里新技能收枪就取消待抬（枪一直收着），批结束还没人收着才真的抬。
/// </summary>
public sealed class HolsterModel
{
    readonly List<object> owners = new();
    int batch;
    bool pending;
    double pendingTime;

    /// <summary>平台认为枪此刻收着（自己收的、还没抬）。</summary>
    public bool Down { get; private set; }

    public int Count => owners.Count;
    public bool Holds(object owner) => owners.Contains(owner);

    /// <summary>weapon_down：owner 要收枪。返回 true = 现在收；false = 已经收着（别人收的 / 同一批里刚放手、还没抬）。</summary>
    public bool Lower(object owner)
    {
        if (owner != null && !owners.Contains(owner)) owners.Add(owner);
        if (pending)
        {
            pending = false;
            return false;
        }

        if (Down) return false;
        Down = true;
        return true;
    }

    /// <summary>weapon_up：owner 不再要收枪。返回 true = 现在抬；false = 还有别的持有者（或在批里，等批结束再定）。</summary>
    public bool Raise(object owner, double time)
    {
        owners.Remove(owner);
        if (owners.Count > 0) return false;
        if (batch > 0)
        {
            pending = true;
            pendingTime = time;
            return false;
        }

        Down = false;
        return true;
    }

    /// <summary>施放结束：只有 owner 收着枪（收过、没自己抬）时才放手，规则同 Raise；否则什么都不做。</summary>
    public bool Release(object owner, double time) => owners.Contains(owner) && Raise(owner, time);

    /// <summary>不抬枪地忘掉 owner。raised：枪已经由别的动作举起（形态退出时补做的切枪）——没有别的持有者时算抬起了。</summary>
    public void Forget(object owner, bool raised)
    {
        owners.Remove(owner);
        if (raised && owners.Count == 0)
        {
            Down = false;
            pending = false;
        }
    }

    public void BeginBatch() => batch++;

    /// <summary>批结束：有待抬且没人收着 -> 返回 true（time = 收尾时的抬枪时长）。</summary>
    public bool EndBatch(out double time)
    {
        time = pendingTime;
        if (batch > 0) batch--;
        if (batch > 0 || !pending) return false;
        pending = false;
        if (owners.Count > 0) return false;
        Down = false;
        return true;
    }

    /// <summary>换关 / 复活 / 离开战斗（游戏重建武器视图）：清空，不抬。</summary>
    public void Reset()
    {
        owners.Clear();
        Down = false;
        pending = false;
    }

    public override string ToString() => "[" + string.Join(", ", owners) + "]";
}

/// <summary>
///     按住减速的份额：每个按住一份倍数，全部相乘，乘在游戏此刻的速度上。游戏自己写速度（属性变化、"专注"减速开始 / 结束）时，
///     此刻的速度与我们上次写的不同——把它当作新的游戏速度再乘上份额；撤销只除掉自己的份额，最后一份撤掉时回到游戏此刻的速度
///     （同一帧游戏已经写回了的不再写），不写回过期的值、不每帧覆盖游戏的减速。每个方法返回要写的速度（null = 不写）。
/// </summary>
public sealed class SpeedShares
{
    const double Eps = 1e-3;
    readonly Owned<double> shares = new(1.0);

    /// <summary>游戏自己的速度（最近一次看到的、不含我们的份额）；没有份额时 -1。</summary>
    public double GameSpeed { get; private set; } = -1;

    /// <summary>我们最近一次写的速度；没有份额时 -1。</summary>
    public double Applied { get; private set; } = -1;

    public int Count => shares.Count;
    public bool Contains(object owner) => shares.Contains(owner);
    public IReadOnlyList<object> Owners => shares.Items.Select(kv => kv.Key).ToList();

    public double Product
    {
        get
        {
            var p = 1.0;
            foreach (var kv in shares.Items) p *= kv.Value;
            return p;
        }
    }

    void Follow(double current)
    {
        if (Applied < 0 || Math.Abs(current - Applied) > Eps) GameSpeed = current;
    }

    double Write()
    {
        Applied = (float)(GameSpeed * Product);
        return Applied;
    }

    public double? Add(object owner, double scale, double current)
    {
        if (owner == null || scale >= 0.999 || current <= 0) return null;
        if (shares.Count == 0) Applied = -1;
        Follow(current);
        shares.Push(owner, scale);
        return Write();
    }

    public double? Remove(object owner, double current)
    {
        if (!shares.Contains(owner)) return null;
        Follow(current);
        shares.Pop(owner);
        if (shares.Count > 0) return Write();
        var game = GameSpeed;
        GameSpeed = Applied = -1;
        return Math.Abs(current - game) > Eps ? game : null;
    }

    /// <summary>每帧：游戏改了速度（与我们上次写的不同）才重写；否则不写。</summary>
    public double? Observe(double current)
    {
        if (shares.Count == 0 || current <= 0 || Math.Abs(current - Applied) <= Eps) return null;
        GameSpeed = current;
        return Write();
    }

    public override string ToString() => shares.ToString();
}

/// <summary>落点预览的一项：哪个按住、哪个技能（它的 aim 设定）、什么时候开始按。</summary>
public sealed class AimPreview
{
    public readonly object Owner;
    public readonly SkillRow Row;
    public readonly double Start;

    public AimPreview(object owner, SkillRow row, double start)
    {
        Owner = owner;
        Row = row;
        Start = start;
    }
}

/// <summary>落点预览：每个按住一份，显示栈顶；松开时按它自己的设定取落点（不是此刻显示的那一份）。</summary>
public sealed class AimPreviews
{
    readonly Owned<AimPreview> stack = new((AimPreview)null);
    public int Count => stack.Count;
    public AimPreview Top => stack.Current;

    public void Begin(object owner, SkillRow row, double now) => stack.Push(owner, new AimPreview(owner, row, now));

    public AimPreview End(object owner)
    {
        if (!stack.TryGet(owner, out var p)) return null;
        stack.Pop(owner);
        return p;
    }

    public void Clear() => stack.Clear();
}

/// <summary>
///     按住互斥（@skill(hold_exclusive=)，_skillspec.HOLD_EXCLUSIVE）：已经在按住一个技能（蓄力 / 瞄准）时又按下另一个按住类技能——
///     按正在按住的那个技能的设定：refuse（缺省）拒绝新的按键；replace 取消正在按住的（同按住取消：cancel 时间线、预览、减速都收掉），新的开始按住。
/// </summary>
public static class HoldRules
{
    public const string Refuse = "refuse", Replace = "replace";
    public static readonly string[] Exclusive = Spec.Skill.HoldExclusive;     // _skillspec.HOLD_EXCLUSIVE（refuse / replace）

    public static bool Replaces(SkillRow held) => held != null && held.HoldExclusive == Replace;
}

/// <summary>全局的表现持有者（每个表现量一份）。</summary>
public static class PresentOwners
{
    public static readonly FovModel Fov = new();
    public static readonly SightModel Sight = new();
    public static readonly HolsterModel Holster = new();
    public static readonly SpeedShares Slow = new();

    /// <summary>插件停用 / 卸载：撤掉它经 ctx.Camera / ctx.Crosshair 登记的一切。返回撤掉几项。</summary>
    public static int ReleasePlugin(string mod, string plugin)
    {
        bool Mine(object o) => o is PluginOwner p && p.Of(mod, plugin);
        return Fov.PopWhere(Mine) + Sight.ShowWhere(Mine);
    }
}

/// <summary>ctx.Camera：插件的 FOV 偏移，与技能 / 形态的 fov 步骤同一个栈。</summary>
public sealed class PluginCamera : ICameraControl
{
    readonly string mod, plugin;

    public PluginCamera(string mod, string plugin)
    {
        this.mod = mod;
        this.plugin = plugin;
    }

    public void PushFov(string owner, float delta, float time = 0.1f) => PresentOwners.Fov.Push(new PluginOwner(mod, plugin, owner), delta, time);

    public bool PopFov(string owner, float time = 0.15f) => PresentOwners.Fov.Pop(new PluginOwner(mod, plugin, owner), time) != OwnedPop.Absent;
}

/// <summary>ctx.Crosshair：插件隐藏原版准星，与形态准星同一组持有者。</summary>
public sealed class PluginCrosshair : ICrosshairControl
{
    readonly string mod, plugin;

    public PluginCrosshair(string mod, string plugin)
    {
        this.mod = mod;
        this.plugin = plugin;
    }

    public void HideVanilla(string owner) => PresentOwners.Sight.Hide(new PluginOwner(mod, plugin, owner));

    public bool RestoreVanilla(string owner)
    {
        var key = new PluginOwner(mod, plugin, owner);
        if (!PresentOwners.Sight.Holds(key)) return false;
        PresentOwners.Sight.Show(key);
        return true;
    }

    public bool VanillaHidden => PresentOwners.Sight.Hidden;
}
