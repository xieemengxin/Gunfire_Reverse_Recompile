// 共享表现状态的持有者（纯逻辑，不碰游戏类型，离线可测）：多个施放 / 按住 / 形态 / 插件同时想改同一个全局的表现量（技能手状态、FOV、按住减速、收枪、原版准星显隐、落点预览……）时，
// 谁说了算、谁结束时该不该恢复。每个持有者压一项（持有者, 值）：栈顶生效，栈空 = 缺省值。
//   Push(owner, value)：压栈；owner 已在栈里就挪到栈顶、换成新值。
//   Pop(owner)：owner 在栈顶 -> 拿掉，生效值换成下一项（栈空回缺省），返回 Top（调用方应用 Current）；不在栈顶 -> 只把它拿掉、生效值不变（Buried）；不在栈里 -> Absent。
//   Transfer(from, to)：把 from 的位置与值转给 to（按住松开成施放）。RemoveAll / Clear：换底（死亡 / 换关、形态进出）。
// 持有者按 object.Equals 比较：施放对象 / 令牌（引用）、(sid, 序号) 元组、"plugin:<id>" 字符串都行。
// 实机依据：冲天拳 9083 被砸地 9082 打断时，平台把技能手复位成 FormIdle，盖掉了新技能已切好的 SlamRaise——旧技能的收尾不该动已经归别人的状态。
using System;
using System.Collections.Generic;
using System.Text;

namespace GFMod.Loader;

public enum OwnedPop
{
    Absent,     // 不在栈里（没压过，或已被拿掉 / 换底清掉）
    Buried,     // 在栈里但不在栈顶：只拿掉，生效值不变
    Top,        // 在栈顶：拿掉，生效值换成下一项（栈空 = 缺省）
}

public sealed class Owned<T>
{
    readonly List<KeyValuePair<object, T>> items = new();
    readonly Func<T> fallback;
    static readonly EqualityComparer<T> Same = EqualityComparer<T>.Default;

    public Owned(T fallback = default) : this(() => fallback) { }

    /// <summary>缺省值由调用方现算（例如技能手：形态里是 form_idle、形态外是 default）。</summary>
    public Owned(Func<T> fallback) => this.fallback = fallback ?? (() => default);

    public int Count => items.Count;

    /// <summary>栈顶的持有者；栈空为 null。</summary>
    public object Top => items.Count > 0 ? items[items.Count - 1].Key : null;

    /// <summary>生效值：栈顶的值，栈空为缺省值。</summary>
    public T Current => items.Count > 0 ? items[items.Count - 1].Value : fallback();

    /// <summary>从栈底到栈顶的各项（诊断 / 查找用）。</summary>
    public IReadOnlyList<KeyValuePair<object, T>> Items => items;

    int IndexOf(object owner)
    {
        for (var i = items.Count - 1; i >= 0; i--)
            if (Equals(items[i].Key, owner)) return i;
        return -1;
    }

    public bool Contains(object owner) => owner != null && IndexOf(owner) >= 0;

    public bool IsTop(object owner) => owner != null && items.Count > 0 && Equals(items[items.Count - 1].Key, owner);

    public bool TryGet(object owner, out T value)
    {
        var i = owner == null ? -1 : IndexOf(owner);
        value = i >= 0 ? items[i].Value : default;
        return i >= 0;
    }

    /// <summary>压栈（owner 已在栈里就挪到栈顶并换值）。返回生效的持有者或值是否变了——变了调用方应用 Current。</summary>
    public bool Push(object owner, T value)
    {
        if (owner == null) throw new ArgumentNullException(nameof(owner));
        var wasTop = Top;
        var wasValue = Current;
        var i = IndexOf(owner);
        if (i >= 0) items.RemoveAt(i);
        items.Add(new KeyValuePair<object, T>(owner, value));
        return !Equals(wasTop, owner) || !Same.Equals(wasValue, value);
    }

    /// <summary>拿掉 owner。在栈顶返回 Top（生效值已换成下一项 / 缺省，调用方应用 Current）；不在栈顶返回 Buried（生效值不变）；不在栈里返回 Absent。</summary>
    public OwnedPop Pop(object owner)
    {
        var i = owner == null ? -1 : IndexOf(owner);
        if (i < 0) return OwnedPop.Absent;
        var top = i == items.Count - 1;
        items.RemoveAt(i);
        return top ? OwnedPop.Top : OwnedPop.Buried;
    }

    /// <summary>from 的位置与值转给 to（to 已在栈里时不转，返回 false）。</summary>
    public bool Transfer(object from, object to)
    {
        if (to == null || Contains(to)) return false;
        var i = from == null ? -1 : IndexOf(from);
        if (i < 0) return false;
        items[i] = new KeyValuePair<object, T>(to, items[i].Value);
        return true;
    }

    /// <summary>拿掉所有符合条件的持有者（换底：比某个时刻早开始的都让路）。返回拿掉几项。</summary>
    public int RemoveAll(Func<object, bool> match) => items.RemoveAll(kv => match(kv.Key));

    public void Clear() => items.Clear();

    public override string ToString()
    {
        var sb = new StringBuilder("[");
        for (var i = 0; i < items.Count; i++)
        {
            if (i > 0) sb.Append(", ");
            sb.Append(items[i].Key).Append('=').Append(items[i].Value);
        }

        return sb.Append(']').ToString();
    }
}
