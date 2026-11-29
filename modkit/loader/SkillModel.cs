// @skill 的纯托管部分（不碰游戏类型，离线可测）：节点号、蓄力插值、按键状态机、技能栏数字、击飞的抛物线与消息格式。
// 与逻辑层同一规格的常量与公式见 runtime/gfmod/_skillspec.py（CHARGE_KEY、node_id、node_values）与 _fx.py（消息格式）。
using System;
using System.Collections.Generic;
using System.Globalization;

namespace GFMod.Loader;

public static class SkillMath
{
    public const int SidMin = 9001, SidMax = 9999;
    public const int MaxNodes = 16;
    public const int ChargeKey = 0x47460001;     // 节点数据 Dict 里的蓄力键（_skillspec.CHARGE_KEY）
    public const int ChargeScale = 1000;
    public static readonly string[] Kinds = { "WinkPos", "DirectPos", "Timer" };
    public static readonly string[] Steps = { "weapon_down", "weapon_up", "camera_shake", "fov", "jump", "hitstop" };

    /// <summary>节点要求上一个节点命中过才建（when = after_hit）。</summary>
    public static bool NeedsHit(SkillNodeRow node) => node.Str.TryGetValue("when", out var w) && w == "after_hit";

    /// <summary>第 index 个节点（m_SID = index，序号 0）的节点号。</summary>
    public static int NodeId(int index) => index << 8;

    public static double Clamp01(double r) => r < 0 ? 0 : r > 1 ? 1 : r;

    public static double Lerp(double lo, double hi, double ratio) => lo + (hi - lo) * Clamp01(ratio);

    /// <summary>节点参数在某个蓄力比例下的值：写在 charge 里的按比例插值，否则取固定值（与 _skillspec.node_values 同一公式）。</summary>
    public static double Value(SkillNodeRow node, string name, double ratio, double fallback = 0)
    {
        if (node.Charge.TryGetValue(name, out var range)) return Lerp(range.Lo, range.Hi, ratio);
        return node.Num.TryGetValue(name, out var v) ? v : fallback;
    }

    public static int ToWire(double ratio) => (int)Math.Round(Clamp01(ratio) * ChargeScale);   // 与 Python round 同为四舍六入五成双

    public static double ChargeRatio(double heldSeconds, double chargeTime) => chargeTime <= 0 ? 1 : Clamp01(heldSeconds / chargeTime);

    /// <summary>client.json 里的技能行是否能用；返回 null 表示没问题。SDK 已校验过，这里防产物被改坏或版本不匹配。</summary>
    public static string Check(SkillRow row)
    {
        if (row.Sid < SidMin || row.Sid > SidMax) return $"SID 不在 {SidMin}-{SidMax} 内";
        if (!ModScanner.ExtraKeyOk(row.Key)) return $"按键 '{row.Key}' 不可用";
        if (row.Nodes.Count == 0 || row.Nodes.Count > MaxNodes) return $"节点数 {row.Nodes.Count} 不在 1-{MaxNodes} 内";
        for (var i = 0; i < row.Nodes.Count; i++)
        {
            var n = row.Nodes[i];
            if (n.Index != i) return $"第 {i} 个节点的编号是 {n.Index}（节点必须按声明顺序从 0 编号）";
            if (Array.IndexOf(Kinds, n.Kind) < 0) return $"节点 {i} 的种类 '{n.Kind}' 不认识（加载器版本太旧？）";
            if (n.Kind == "WinkPos" && !n.Num.ContainsKey("distance") && !n.Charge.ContainsKey("distance")) return $"节点 {i} 缺少 distance";
            if (n.Kind == "Timer" && !n.Num.ContainsKey("time")) return $"节点 {i} 缺少 time";
            if (!row.Hold && n.Charge.Count > 0) return $"节点 {i} 有蓄力区间但技能不是按住蓄力";
            if (n.Str.TryGetValue("when", out var when) && when != "after" && when != "after_hit") return $"节点 {i} 的 when '{when}' 不认识";
            if (i == 0 && NeedsHit(n)) return "第一个节点不能要求上一个节点命中";
            foreach (var list in n.Show.Values)
            foreach (var st in list)
                if (Array.IndexOf(Steps, st.Do) < 0) return $"表现步骤 '{st.Do}' 不认识";
        }

        foreach (var list in row.Show.Values)
        foreach (var st in list)
            if (Array.IndexOf(Steps, st.Do) < 0) return $"表现步骤 '{st.Do}' 不认识";
        if (row.ChargeTime <= 0) return "charge_time 必须大于 0";
        return null;
    }

    /// <summary>技能栏冷却数字：10 秒以上取整，10 秒以内一位小数，没在冷却返回空。</summary>
    public static string CooldownText(double remaining)
    {
        if (remaining <= 0.05) return "";
        return remaining >= 10 ? Math.Ceiling(remaining).ToString(CultureInfo.InvariantCulture)
            : remaining.ToString("0.0", CultureInfo.InvariantCulture);
    }

    /// <summary>冷却遮罩比例（0 = 可用，1 = 刚放完）。</summary>
    public static double CooldownFraction(double remaining, double total) => total <= 0 ? 0 : Clamp01(remaining / total);
}

/// <summary>一个按键的状态：按下即放 / 按住蓄力松开放。</summary>
public sealed class SkillKeyState
{
    public bool Charging;
    public double ChargeStart;
    public double LastRatio;      // 正在蓄力时的比例（技能栏画进度条用）
}

public enum SkillDecision { None, StartCharge, Fire, Cancel }

public static class SkillInputLogic
{
    /// <summary>
    ///     每帧调用一次。canStart：此刻本地允许放这个技能（活着、没开界面、冷却好了、没有别的 mod 技能在放）。
    ///     不蓄力的技能：按下且 canStart -> Fire（比例 0）。蓄力的技能：按下且 canStart -> 开始蓄力；蓄力中松开 -> Fire（比例 = 按住时长 / 蓄满时长，封顶 1）；
    ///     蓄力中 canStart 变假（死了、开了界面……）-> Cancel，不放。
    /// </summary>
    public static SkillDecision Step(SkillKeyState st, bool down, bool up, bool canStart, bool hold, double chargeTime, double now, out double ratio)
    {
        ratio = 0;
        if (!hold)
        {
            st.Charging = false;
            return down && canStart ? SkillDecision.Fire : SkillDecision.None;
        }

        if (st.Charging)
        {
            st.LastRatio = SkillMath.ChargeRatio(now - st.ChargeStart, chargeTime);
            if (!canStart)
            {
                st.Charging = false;
                st.LastRatio = 0;
                return SkillDecision.Cancel;
            }

            if (up)
            {
                ratio = st.LastRatio;
                st.Charging = false;
                st.LastRatio = 0;
                return SkillDecision.Fire;
            }

            return SkillDecision.None;
        }

        if (down && canStart)
        {
            st.Charging = true;
            st.ChargeStart = now;
            st.LastRatio = 0;
            return SkillDecision.StartCharge;
        }

        return SkillDecision.None;
    }
}

/// <summary>
///     击飞的竖直位移（纯表现，单位米）：上升（先快后慢）-> 滞空 -> 下落（先慢后快）。
///     连续被击飞：从当前高度重新起抛，峰值取 max(新高度, 当前高度 + 新高度 × 0.5)，封顶 MaxPeak；时长按新的。
///     抛起期间死亡：改成从当前高度自由落体（Drop），落地结束。
/// </summary>
public sealed class LaunchArc
{
    public const double MaxPeak = 8.0;
    public const double RiseFrac = 0.4, HangFrac = 0.15;
    public const double Gravity = 30.0;

    public double T0, Duration, Peak, Y0;
    public bool Dropping;
    public double DropT0, DropH0;

    public static LaunchArc Start(double now, double height, double time, LaunchArc current = null)
    {
        var y0 = current != null ? Math.Max(0, current.Height(now)) : 0;
        var peak = current != null ? Math.Max(height, y0 + height * 0.5) : height;
        return new LaunchArc { T0 = now, Duration = Math.Max(0.05, time), Peak = Math.Min(MaxPeak, peak), Y0 = y0 };
    }

    public double Height(double now)
    {
        if (Dropping)
        {
            var dt = now - DropT0;
            return Math.Max(0, DropH0 - 0.5 * Gravity * dt * dt);
        }

        var u = (now - T0) / Duration;
        if (u <= 0) return Y0;
        if (u >= 1) return 0;
        if (u < RiseFrac)
        {
            var k = u / RiseFrac;
            return Y0 + (Peak - Y0) * (1 - (1 - k) * (1 - k));
        }

        if (u < RiseFrac + HangFrac) return Peak;
        var f = (u - RiseFrac - HangFrac) / (1 - RiseFrac - HangFrac);
        return Peak * (1 - f * f);
    }

    public bool Done(double now) => Dropping ? Height(now) <= 0 : now - T0 >= Duration;

    public void Drop(double now)
    {
        if (Dropping) return;
        DropH0 = Height(now);
        DropT0 = now;
        Dropping = true;
    }
}

/// <summary>逻辑层经 GS2CMonsterActionSM（类型 1：设 Trigger）发来的击飞消息："gfmod:launch:&lt;高度&gt;:&lt;时长&gt;"（_fx.message）。</summary>
public static class LaunchMsg
{
    public const string Prefix = "gfmod:launch:";

    public static string Format(double height, double time) =>
        Prefix + height.ToString("0.00", CultureInfo.InvariantCulture) + ":" + time.ToString("0.00", CultureInfo.InvariantCulture);

    public static bool TryParse(string text, out double height, out double time)
    {
        height = time = 0;
        if (text == null || !text.StartsWith(Prefix, StringComparison.Ordinal)) return false;
        var parts = text.Substring(Prefix.Length).Split(':');
        if (parts.Length != 2) return false;
        if (!double.TryParse(parts[0], NumberStyles.Float, CultureInfo.InvariantCulture, out height)) return false;
        if (!double.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out time)) return false;
        return height > 0 && height <= LaunchArc.MaxPeak && time >= 0.05 && time <= 5;
    }
}

/// <summary>按次数限流的诊断计数（每个键最多记 N 条）。</summary>
public sealed class DiagLimiter
{
    readonly Dictionary<string, int> counts = new(StringComparer.Ordinal);

    public bool Allow(string key, int max)
    {
        counts.TryGetValue(key, out var n);
        if (n >= max) return false;
        counts[key] = n + 1;
        return true;
    }

    public void Reset() => counts.Clear();
}
