// 技能手动画（hand_anim）的纯逻辑（不碰游戏类型，离线可测；HandAnim.cs 用它驱动 Animator）：
//   HandOwnership：技能手的状态归谁，建在通用的 Owned<string>（Owned.cs）上——栈里每项是（拥有者, 它最后切到的状态），栈顶说了算，栈空 = 平台缺省
//     （形态里 hand.form_idle、形态外 hand.default，调用方现给）。拥有者：一次施放 skill<SID>#序号、一次按住 hold<SID>#序号（压栈）；
//     形态进出 mode-enter|exit#序号、死亡 / 复活 / 换关的复位 reset-<原因>#序号（换底：比它早开始的拥有者全部让路，不压栈）。序号全局递增。
//     · 施放 / 按住进行中切状态：压栈（已在栈里就挪到栈顶）。
//     · 平台缺省复位（被打断 / 按住取消且 mod 没写 halt / cancel）：把它拿掉；它在栈顶才切到下一项的状态（栈空 = 缺省），不在栈顶（别人接手了）跳过。
//     · 收尾步骤（end / halt / cancel 时间线里的 hand_anim、结束时补放的延时步骤）：它在栈顶，或它不在栈里且栈顶与换底都不比它新，才执行。
//     · 正常结束：只拿掉，不动手（以作者的时间线与 controller 的 exit time 为准）。按住松开成施放：按住的那项转给施放（位置与状态不变）。
//   HandClose：技能结束 / 按住取消时怎么收尾——写了 halt / cancel 时间线（哪怕是空列表）只执行 mod 的步骤，没写则平台缺省复位；正常结束不复位。
// 实机依据：冲天拳 9083 空中接砸地 9082，砸地按住瞄准已切到 SlamRaise，9083 被打断（halt）时平台复位把技能手切回 FormIdle，盖掉了新技能的姿势。
using System.Collections.Generic;

namespace GFMod.Loader;

public enum HandOwnerKind { Cast, Hold, Mode, Reset }

/// <summary>技能手状态的一个拥有者（按引用比较）。Touched：切成功过状态（或从按住接手）；Released：已从栈里拿掉，之后不再压栈。</summary>
public sealed class HandOwner
{
    public readonly HandOwnerKind Kind;
    public readonly int Sid;
    public readonly long Serial;
    public readonly string Tag;          // mode：enter / exit；reset：原因
    public bool Touched { get; internal set; }
    public bool Released { get; internal set; }

    internal HandOwner(HandOwnerKind kind, int sid, long serial, string tag)
    {
        Kind = kind;
        Sid = sid;
        Serial = serial;
        Tag = tag;
    }

    /// <summary>形态进出 / 复位：换底，不压栈。</summary>
    public bool Rebases => Kind == HandOwnerKind.Mode || Kind == HandOwnerKind.Reset;

    public override string ToString() => Kind switch
    {
        HandOwnerKind.Cast => $"skill{Sid}#{Serial}",
        HandOwnerKind.Hold => $"hold{Sid}#{Serial}",
        HandOwnerKind.Mode => $"mode-{Tag}#{Serial}",
        _ => $"reset-{Tag}#{Serial}"
    };
}

/// <summary>平台缺省复位的决定。</summary>
public enum HandSettle
{
    Play,          // 它在栈顶：切到下一项的状态（栈空 = 缺省）
    Already,       // 它在栈顶，但已经在那个状态上
    TakenOver,     // 别人接手了（压在它上面，或换底把它清掉了）：跳过（日志 settle-skip）
    Untouched,     // 它没切过手 / 已经拿掉过：什么都不做
    NoTarget,      // 栈空且模型没写复位目标（hand.default / hand.form_idle）
}

public sealed class HandOwnership
{
    long serial;
    long floor;                  // 最近一次换底（形态进出 / 复位）的序号：比它早开始的拥有者的收尾一律让路
    HandOwner floorOwner;

    /// <summary>（拥有者, 它最后切到的状态）；栈顶说了算。</summary>
    public readonly Owned<string> Stack = new((string)null);

    /// <summary>栈顶的拥有者；栈空为 null。</summary>
    public HandOwner Top => Stack.Top as HandOwner;

    /// <summary>日志用：栈顶，栈空时是最近一次换底的拥有者。</summary>
    public HandOwner CurrentOwner => Top ?? floorOwner;

    HandOwner Next(HandOwnerKind kind, int sid, string tag) => new(kind, sid, ++serial, tag);
    public HandOwner Cast(int sid) => Next(HandOwnerKind.Cast, sid, null);
    public HandOwner Hold(int sid) => Next(HandOwnerKind.Hold, sid, null);
    public HandOwner Mode(string ev) => Next(HandOwnerKind.Mode, 0, ev);
    public HandOwner Reset(string why) => Next(HandOwnerKind.Reset, 0, why);

    /// <summary>换底（形态进出 / 死亡 / 复活 / 换关）：比 who 早开始的拥有者全部拿掉，它们之后的收尾让路。</summary>
    public void Rebase(HandOwner who)
    {
        if (who == null) return;
        who.Touched = true;
        Stack.RemoveAll(o => o is HandOwner h && h.Serial < who.Serial);
        if (who.Serial > floor)
        {
            floor = who.Serial;
            floorOwner = who;
        }
    }

    /// <summary>who 切成功了 state：施放 / 按住压栈（已拿掉的不再压）；形态进出 / 复位换底。</summary>
    public void Took(HandOwner who, string state)
    {
        if (who == null) return;
        if (who.Rebases)
        {
            Rebase(who);
            return;
        }

        who.Touched = true;
        if (!who.Released) Stack.Push(who, state);
    }

    /// <summary>收尾步骤能不能动手：who 在栈顶；或 who 不在栈里，且栈顶与最近一次换底都不比它新。</summary>
    public bool MayClose(HandOwner who)
    {
        if (who == null) return false;
        if (Stack.IsTop(who)) return true;
        if (Stack.Contains(who)) return false;
        var top = Top;
        return floor <= who.Serial && (top == null || top.Serial <= who.Serial);
    }

    /// <summary>
    ///     平台缺省复位：把 who 拿掉。它在栈顶时 target = 下一项的状态（栈空 = fallback），返回 Play / Already / NoTarget；
    ///     别人接手了（它被压在下面，或换底把它清掉了）返回 TakenOver；没切过手 / 已拿掉过返回 Untouched。
    /// </summary>
    public HandSettle Settle(HandOwner who, string fallback, string currentState, out string target)
    {
        target = null;
        if (who == null || !who.Touched) return HandSettle.Untouched;
        var released = who.Released;
        who.Released = true;
        switch (Stack.Pop(who))
        {
            case OwnedPop.Buried:
                return HandSettle.TakenOver;
            case OwnedPop.Absent:
                return released ? HandSettle.Untouched : HandSettle.TakenOver;
        }

        target = Stack.Count > 0 ? Stack.Current : fallback;
        if (target == null) return HandSettle.NoTarget;
        return target == currentState ? HandSettle.Already : HandSettle.Play;
    }

    /// <summary>不再管手（施放正常结束、mod 写了 halt / cancel 自己收尾之后）：拿掉，不动手。</summary>
    public void Release(HandOwner who)
    {
        if (who == null) return;
        who.Released = true;
        Stack.Pop(who);
    }

    /// <summary>按住松开成施放：这个技能的按住那一项（位置与状态不变）转给施放，施放被打断时由它收尾。</summary>
    public bool AdoptHold(int sid, HandOwner cast)
    {
        if (cast == null) return false;
        HandOwner hold = null;
        IReadOnlyList<KeyValuePair<object, string>> items = Stack.Items;
        for (var i = items.Count - 1; i >= 0 && hold == null; i--)
            if (items[i].Key is HandOwner h && h.Kind == HandOwnerKind.Hold && h.Sid == sid) hold = h;
        if (hold == null || !Stack.Transfer(hold, cast)) return false;
        hold.Released = true;
        cast.Touched = true;
        return true;
    }

    /// <summary>新的本地英雄 / 新的技能手实例：清空（序号与换底继续）。</summary>
    public void Forget() => Stack.Clear();
}

public enum HandCloseMode { None, ModSteps, Default }

public static class HandClose
{
    /// <summary>
    ///     施放结束时技能手怎么收尾：正常结束（end）不收尾（以作者的 end 时间线与 controller 的 exit time 为准）；
    ///     非正常结束（被打断 / 超时 / 离开战斗）写了 halt 就执行它（空列表 = 什么都不做），没写平台缺省复位。
    /// </summary>
    public static HandCloseMode OnFinish(string why, bool hasHalt) => why == "end" ? HandCloseMode.None : hasHalt ? HandCloseMode.ModSteps : HandCloseMode.Default;

    /// <summary>按住蓄力 / 瞄准被取消（含松开了却没放出去）：写了 cancel 就执行它，没写平台缺省复位。</summary>
    public static HandCloseMode OnCancel(bool hasCancel) => hasCancel ? HandCloseMode.ModSteps : HandCloseMode.Default;
}
