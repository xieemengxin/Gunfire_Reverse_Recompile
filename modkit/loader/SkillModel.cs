// @skill 的纯托管部分（不碰游戏类型，离线可测）：节点号、蓄力插值、按键状态机、技能栏数字、击飞的抛物线与消息格式。
// 与逻辑层同一规格的常量与集合引用 Spec.g.cs（由 platform_spec.json 生成，权威来源 runtime/gfmod/_skillspec.py）；公式见 _skillspec（node_id、node_values）与 _fx.py（消息格式）。
using System;
using System.Text.Json;
using System.Collections.Generic;
using System.Globalization;

namespace GFMod.Loader;

public static class SkillMath
{
    public const int SidMin = Spec.Ranges.SkillMin, SidMax = Spec.Ranges.SkillMax;
    public const int MaxNodes = Spec.Skill.MaxNodes;
    public const int ChargeKey = Spec.Skill.ChargeKey;       // 节点数据 Dict 里的蓄力键
    public const int ChargeScale = Spec.Skill.ChargeScale;
    // 节点种类（_skillspec.PRIMITIVES 的键）：MonsterDash 只用于怪物技能；Custom = mod 的 C# 插件实现的节点（载体 Timer）
    public static readonly string[] Kinds = Spec.Skill.NodeKinds;
    public static readonly string[] Steps = Spec.Skill.Steps;             // 表现步骤（含只用于怪物技能的 monster_anim / telegraph）
    public static readonly string[] HoldSteps = Spec.Skill.HoldSteps;     // 技能的 hold 时间线（按住蓄力 / 瞄准开始时，没有技能对象）能用的步骤
    // 收尾时间线（_skillspec.CLOSE_EVENTS，只用于英雄技能，步骤同 HoldSteps）：halt = 非正常结束（打断 / 超时 / 离开战斗），cancel = 按住时被取消。
    // 写了（哪怕是空列表）由 mod 负责收尾、平台不自动复位技能手（HandClose）
    public static readonly string[] CloseEvents = Spec.Skill.CloseEvents;

    /// <summary>节点要求上一个节点命中过才建（when = after_hit）。</summary>
    public static bool NeedsHit(SkillNodeRow node) => node.Str.TryGetValue("when", out var w) && w == "after_hit";

    /// <summary>第 index 个节点（m_SID = index，序号 0）的节点号。</summary>
    public static int NodeId(int index) => index << 8;

    public static double Clamp01(double r) => r < 0 ? 0 : r > 1 ? 1 : r;

    public static double Lerp(double lo, double hi, double ratio) => lo + (hi - lo) * Clamp01(ratio);

    /// <summary>节点参数在某个蓄力比例下的值：写在 charge 里的按比例插值，否则取固定值（与 _skillspec.node_values 同一公式）。</summary>
    public static double Value(SkillNodeRow node, string name, double ratio, double fallback = 0, Func<string, double?> weaponAttr = null)
    {
        if (node.W.TryGetValue(name, out var w)) return WValue(w, weaponAttr?.Invoke(w.Attr));     // W("属性")：武器属性换算（_skillspec.w_value）
        if (node.Charge.TryGetValue(name, out var range)) return Lerp(range.Lo, range.Hi, ratio);
        return node.Num.TryGetValue(name, out var v) ? v : fallback;
    }

    /// <summary>自己放的技能：节点参数（基础值：声明值 / 蓄力插值 / 武器属性）再乘上本地英雄的觉醒修正（逻辑层 _skill.node_values_of 同一公式）。</summary>
    public static double ValueMine(SkillNodeRow node, string name, double ratio, double fallback = 0, Func<string, double?> weaponAttr = null) =>
        AwakenMods.Adjust(node.SkillSid, node.Name + "." + name, Value(node, name, ratio, fallback, weaponAttr));

    /// <summary>节点的布尔参数（声明值；没写为 false）。</summary>
    public static bool Flag(SkillNodeRow node, string name) => node.Flag.TryGetValue(name, out var b) && b;

    /// <summary>Timer 落点圈要不要画从自己指向落点的线：可选参数 mark_line，没写为 true（_skillspec.OPTIONAL_NODE_PARAMS）。</summary>
    public static bool MarkLine(SkillNodeRow node) => !node.Flag.TryGetValue("mark_line", out var b) || b;

    /// <summary>自己放的技能：布尔参数按 0 / 1 再算本地英雄的觉醒修正（_skillspec.mod_value 的 bool 规则：夹到 [0, 1]，&gt;= 0.5 为真）。</summary>
    public static bool FlagMine(SkillNodeRow node, string name) =>
        AwakenMods.Adjust(node.SkillSid, node.Name + "." + name, Flag(node, name) ? 1 : 0) >= 0.5;

    /// <summary>W 绑定的值：属性 × Scale + Add（取不到用 Default），夹到 [Min, Max]，整数参数四舍六入五成双取整（_skillspec.w_value）。</summary>
    public static double WValue(WBinding w, double? raw)
    {
        var v = raw is double r ? r * w.Scale + w.Add : w.Default;
        v = Math.Min(Math.Max(v, w.Min), w.Max);
        return w.IsInt ? Math.Round(v) : v;
    }

    // ---- 武器技能（@skill(kind=...)，_skillspec 的同名规则） ----
    public const int MaxTrajectory = Spec.Skill.MaxTrajectory;
    public const double RayHitscan = Spec.Skill.RayHitscan;
    public const int ChainStride = 64;              // 链键 = 链号 × 64 + 节点序号（节点最多 16 个）
    public static readonly string[] SkillKinds = Spec.Skill.SkillKinds;
    public static readonly string[] Triggers = Spec.Skill.Triggers;
    public static readonly Dictionary<string, string[]> KindTriggers = Spec.Skill.KindTriggers;
    public static readonly Dictionary<string, int> WAttrs = Spec.Skill.WAttrs;

    /// <summary>节点 Init 的 casting（_skillspec.node_casting）：英雄技能 1；射击 0；蓄力 / 持续的第一个节点 1、其后 0。</summary>
    public static int NodeCasting(string kind, int index) => kind == "active" || ((kind == "charge" || kind == "continuous") && index == 0) ? 1 : 0;

    /// <summary>per_trajectory 从哪个节点分成多条链（_skillspec.fan_index）。</summary>
    public static int FanIndex(string kind) => kind == "charge" ? 1 : 0;

    /// <summary>游戏的弹丸数 -> 建几条链（_skillspec.trajectory_count）。</summary>
    public static int TrajectoryCount(int n) => Math.Max(1, Math.Min(MaxTrajectory, n));

    public static int ChainKey(int chain, int index) => chain * ChainStride + index;

    public static (int Chain, int Index) SplitKey(int key) => (key / ChainStride, key % ChainStride);

    /// <summary>蓄力比例按网络精度量化（ToWire / FromWire），两层用同一个值。</summary>
    public static double Quantize(double ratio) => ToWire(ratio) / (double)ChargeScale;

    /// <summary>表现步骤在这个客户端执不执行：for 没写时武器技能按 all、英雄技能按 self。</summary>
    public static bool StepRuns(SkillStep st, string skillKind, bool ctrl)
    {
        var f = st.Str.TryGetValue("for", out var v) && v != null ? v : skillKind == "active" ? "self" : "all";
        return f == "all" || (f == "self" && ctrl) || (f == "others" && !ctrl);
    }

    /// <summary>ThrowByPower 的 upForce.y（GrenadeTrigger 每个物理帧按 ForceMode.Acceleration 加的力）：
    /// 刚体受重力时它要把场景重力 sceneG（正数）换成作者要的净下落加速度 want，否则直接给 -want。</summary>
    public static double UpForce(double sceneG, bool useGravity, double want) => useGravity ? sceneG - want : -want;

    /// <summary>两帧之间刚体速度的突变算一次"撞到东西反弹"：两帧速度都够快（> minSpeed），方向变化超过 minAngle 度。</summary>
    public static bool IsBounce(double ax, double ay, double az, double bx, double by, double bz, double minSpeed = 2.0, double minAngle = 25.0)
    {
        var la = Math.Sqrt(ax * ax + ay * ay + az * az);
        var lb = Math.Sqrt(bx * bx + by * by + bz * bz);
        if (la < minSpeed || lb < minSpeed) return false;
        var cos = (ax * bx + ay * by + az * bz) / (la * lb);
        return cos < Math.Cos(minAngle * Math.PI / 180.0);
    }

    /// <summary>反弹次数用完了没有：bounces = -1 不限；0 由游戏自己处理（hitStaticOver，第一次碰到景物就结束）。</summary>
    public static bool BouncesSpent(int bounces, int seen) => bounces > 0 && seen > bounces;

    /// <summary>"#rrggbb" -> 0..1 的三元组；写错返回 null。</summary>
    public static (float R, float G, float B)? ParseColor(string hex)
    {
        if (hex == null || hex.Length != 7 || hex[0] != '#') return null;
        if (!int.TryParse(hex.Substring(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var v)) return null;
        return (((v >> 16) & 255) / 255f, ((v >> 8) & 255) / 255f, (v & 255) / 255f);
    }

    /// <summary>"mod:&lt;相对路径&gt;.bundle#&lt;资源名&gt;" -> (相对路径, 资源名)；不是这种写法返回 null。</summary>
    public static (string Bundle, string Asset)? ModRef(string v)
    {
        if (v == null || !v.StartsWith("mod:", StringComparison.Ordinal)) return null;
        var at = v.IndexOf('#');
        if (at < 5 || at == v.Length - 1) return null;
        var path = v.Substring(4, at - 4);
        if (path.StartsWith("/") || path.Contains("..") || !path.EndsWith(".bundle", StringComparison.Ordinal)) return null;
        return (path, v.Substring(at + 1));
    }

    /// <summary>低面数 UV 球（半径 0.5）：顶点 (x,y,z) 平铺与三角形索引。程序生成的弹体（gfmod:orb）用。</summary>
    public static (float[] Verts, int[] Tris) SphereMesh(int rings = 6, int segments = 10)
    {
        var verts = new List<float>();
        var tris = new List<int>();
        for (var r = 0; r <= rings; r++)
        {
            var phi = Math.PI * r / rings;
            for (var s = 0; s <= segments; s++)
            {
                var th = 2 * Math.PI * s / segments;
                verts.Add((float)(0.5 * Math.Sin(phi) * Math.Cos(th)));
                verts.Add((float)(0.5 * Math.Cos(phi)));
                verts.Add((float)(0.5 * Math.Sin(phi) * Math.Sin(th)));
            }
        }

        var row = segments + 1;
        for (var r = 0; r < rings; r++)
        for (var s = 0; s < segments; s++)
        {
            var a = r * row + s;
            var b = a + row;
            tris.AddRange(new[] { a, b, a + 1, a + 1, b, b + 1 });
        }

        return (verts.ToArray(), tris.ToArray());
    }

    /// <summary>武器技能行的额外规则（SDK 已校验，这里防产物被改坏或版本不匹配）；返回 null 表示没问题。</summary>
    public static string CheckWeapon(SkillRow row)
    {
        if (Array.IndexOf(SkillKinds, row.Kind) < 0) return $"kind '{row.Kind}' 不认识（加载器版本太旧？）";
        if (!row.IsWeapon) return null;
        if (row.Key != null) return "武器技能不能有按键";
        if (Spec.Skill.KindFirstNode.TryGetValue(row.Kind, out var first) && (row.Nodes.Count == 0 || row.Nodes[0].Kind != first)) return $"kind={row.Kind} 的第一个节点必须是 {first}";
        if (row.PerTrajectory && row.Nodes.Count <= FanIndex(row.Kind)) return "per_trajectory 需要分叉点之后还有节点";
        foreach (var n in row.Nodes)
        foreach (var w in n.W.Values)
            if (!WAttrs.ContainsKey(w.Attr)) return $"节点 {n.Name} 绑定了不认识的武器属性 '{w.Attr}'";
        return null;
    }

    public static int ToWire(double ratio) => (int)Math.Round(Clamp01(ratio) * ChargeScale);   // 与 Python round 同为四舍六入五成双

    public static double ChargeRatio(double heldSeconds, double chargeTime) => chargeTime <= 0 ? 1 : Clamp01(heldSeconds / chargeTime);

    /// <summary>client.json 里的技能行是否能用；返回 null 表示没问题。SDK 已校验过，这里防产物被改坏或版本不匹配。</summary>
    public static string Check(SkillRow row)
    {
        if (Array.IndexOf(MonsterSkillMath.Hosts, row.Host) < 0) return $"host '{row.Host}' 不认识（加载器版本太旧？）";
        var hostBad = row.IsMonster ? MonsterSkillMath.CheckRow(row) : MonsterSkillMath.CheckHeroRow(row);
        if (hostBad != null) return hostBad;
        if (!row.IsMonster && (row.Sid < SidMin || row.Sid > SidMax)) return $"SID 不在 {SidMin}-{SidMax} 内";     // 怪物技能不受这个区间限制（不进英雄技能表）
        if (row.Key != null && !ModScanner.ExtraKeyOk(row.Key)) return $"按键 '{row.Key}' 不可用";     // 只经形态 / 按键覆盖绑定的技能可以没有键
        if (row.Nodes.Count == 0 || row.Nodes.Count > MaxNodes) return $"节点数 {row.Nodes.Count} 不在 1-{MaxNodes} 内";
        for (var i = 0; i < row.Nodes.Count; i++)
        {
            var n = row.Nodes[i];
            if (n.Index != i) return $"第 {i} 个节点的编号是 {n.Index}（节点必须按声明顺序从 0 编号）";
            if (Array.IndexOf(Kinds, n.Kind) < 0) return $"节点 {i} 的种类 '{n.Kind}' 不认识（加载器版本太旧？）";
            if (n.Kind == "WinkPos" && !n.Num.ContainsKey("distance") && !n.Charge.ContainsKey("distance")) return $"节点 {i} 缺少 distance";
            if ((n.Kind == "Timer" || n.Kind == "Custom") && !n.Num.ContainsKey("time")) return $"节点 {i} 缺少 time";
            if (n.Kind == "Custom" && (!n.Str.TryGetValue("custom", out var cname) || cname.IndexOf(':') <= 0))
                return $"节点 {i}（node.Custom）缺少自定义节点名 custom（\"<mod id>:<名字>\"）";
            if (!row.Hold && row.Kind != "charge" && n.Charge.Count > 0) return $"节点 {i} 有蓄力区间但技能不是按住蓄力";
            if (n.Str.TryGetValue("when", out var when) && when != "after" && when != "after_hit") return $"节点 {i} 的 when '{when}' 不认识";
            if (i == 0 && NeedsHit(n)) return "第一个节点不能要求上一个节点命中";
            if (i == 0 && n.Str.TryGetValue("center", out var c0) && c0 == "prev_end") return "第一个节点不能以上一个节点的终点为中心";
            if (n.Kind == "JumpAttack" && n.Str.TryGetValue("toward", out var tw) && tw == "mark" &&
                row.Aim == null && !row.Nodes.GetRange(0, i).Exists(m => m.Kind == "Timer" && m.Num.TryGetValue("mark", out var mk) && mk > 0))
                return $"节点 {i} 朝落点冲刺，但技能没有落点指示器（aim）、前面也没有带落点圈（mark > 0）的 Timer 节点";
            foreach (var list in n.Show.Values)
            foreach (var st in list)
            {
                if (Array.IndexOf(Steps, st.Do) < 0) return $"表现步骤 '{st.Do}' 不认识";
                if (SoundRoute.Check(st) is string sBad) return $"节点 {i} 的 {sBad}";       // mod 自带的声音（wav 等新键）
            }
        }

        foreach (var entry in row.Show)
        foreach (var st in entry.Value)
        {
            if (Array.IndexOf(Steps, st.Do) < 0) return $"表现步骤 '{st.Do}' 不认识";
            if (SoundRoute.Check(st, !row.IsMonster && entry.Key == "hold") is string sBad) return sBad;
        }
        if (row.Show.TryGetValue("hold", out var holdSteps))
        {
            if (!row.Hold && row.Aim == null) return "show 写了 hold，但技能既不是按住蓄力也没有落点指示器";
            foreach (var st in holdSteps)
                if (!(SoundRoute.IsMod(st) && st.Str.ContainsKey("loop")) && Array.IndexOf(HoldSteps, st.Do) < 0) return $"show[hold] 只能用 {string.Join(" / ", HoldSteps)}，实际有 '{st.Do}'";
        }

        foreach (var ev in CloseEvents)
        {
            if (!row.Show.TryGetValue(ev, out var closeSteps)) continue;
            if (row.IsMonster) return $"host=\"monster\" 的技能没有 halt / cancel 时间线（怪物技能结束 / 被打断时每个客户端执行 end），实际写了 {ev}";
            if (ev == "cancel" && !row.Hold && row.Aim == null) return "show 写了 cancel，但技能既不是按住蓄力也没有落点指示器";
            foreach (var st in closeSteps)
                if (Array.IndexOf(HoldSteps, st.Do) < 0) return $"show[{ev}] 只能用 {string.Join(" / ", HoldSteps)}，实际有 '{st.Do}'";
        }
        if (row.ChargeTime <= 0) return "charge_time 必须大于 0";
        if (row.Charges < 1 || row.Charges > 20) return $"charges {row.Charges} 不在 1-20 内";
        if (row.Aim != null && (row.Aim.MaxRange <= 0 || row.Aim.Radius <= 0 || Array.IndexOf(AimShapes, row.Aim.Shape) < 0))
            return "aim 的 max_range / radius 必须大于 0，shape 只能是 " + string.Join(" / ", AimShapes);
        if (row.Gauges.Count > GaugeMath.MaxGauges) return $"gauges 最多 {GaugeMath.MaxGauges} 个";
        foreach (var g in row.Gauges.Values)
            if (GaugeMath.Check(g) is string gBad) return gBad;
        return CheckWeapon(row);
    }

    /// <summary>资源够不够付这个技能：cost -1 = 要求满。没收到过逻辑层的同步时 max 为 0，按表里的上限算（值为 0）。</summary>
    public static bool CanPay(Dictionary<string, double> cost, Func<string, (int Value, int Max)> get, Func<string, int> tableMax, out string why)
    {
        why = null;
        foreach (var kv in cost)
        {
            var (v, max) = get(kv.Key);
            if (max <= 0) max = tableMax(kv.Key);
            var need = kv.Value < 0 ? max : kv.Value;
            if (v + 1e-6 < need)
            {
                why = $"resource {kv.Key} {v}/{max} < {need}";
                return false;
            }
        }

        return true;
    }

    /// <summary>落点圈：准星落点离自己太远时，沿水平方向拉回到 range 以内（高度之后再贴地）。</summary>
    public static (double X, double Z) ClampHorizontal(double sx, double sz, double px, double pz, double range)
    {
        var dx = px - sx;
        var dz = pz - sz;
        var d = Math.Sqrt(dx * dx + dz * dz);
        if (d <= range || d < 1e-6) return (px, pz);
        return (sx + dx / d * range, sz + dz / d * range);
    }

    /// <summary>
    ///     落点（水平面上）：准星打到的点离自己水平超过 maxRange 时拉回到 maxRange；没打到（指向天空）时取准星水平方向 maxRange 处；
    ///     轻点（tap）时取准星水平方向 maxRange × tapRatio 处。返回 (x, z)，高度之后再贴地。
    /// </summary>
    public static (double X, double Z) AimPoint(double sx, double sz, (double X, double Z)? hit, double fx, double fz, double maxRange, bool tap, double tapRatio)
    {
        var n = Math.Sqrt(fx * fx + fz * fz);
        if (n < 1e-6) { fx = 0; fz = 1; n = 1; }
        fx /= n;
        fz /= n;
        if (tap) return (sx + fx * maxRange * tapRatio, sz + fz * maxRange * tapRatio);
        if (hit is not (double hx, double hz)) return (sx + fx * maxRange, sz + fz * maxRange);
        return ClampHorizontal(sx, sz, hx, hz, maxRange);
    }

    /// <summary>扇形轮廓的折线点（水平面，相对圆心）：圆心 -> 一侧边 -> 弧 -> 另一侧边 -> 圆心。facing 为水平朝向（弧度，绕 y，0 = +z）。</summary>
    public static List<(double X, double Z)> SectorOutline(double radius, double angleDeg, double facing, int arcSegments)
    {
        var pts = new List<(double, double)> { (0, 0) };
        var half = angleDeg * Math.PI / 360.0;
        for (var k = 0; k <= arcSegments; k++)
        {
            var a = facing - half + 2 * half * k / arcSegments;
            pts.Add((Math.Sin(a) * radius, Math.Cos(a) * radius));
        }

        pts.Add((0, 0));
        return pts;
    }

    /// <summary>冲向落点的时长：不超过 time，到点即停（距离 / 速度 再留 0.06 秒）。</summary>
    public static double DashTimeToPoint(double dist, double speed, double time) => speed <= 0 ? time : Math.Min(time, dist / speed + 0.06);

    /// <summary>
    ///     技能之间的阻塞（@skill(blocking=, cancel_by=)，与逻辑层 _skill.blocked_by 同一规则）：正在放的技能 old 已放了 age 秒，
    ///     新技能 newSid 能不能按：old 在 blocking 窗口内（-1 = 直到结束）且 newSid 不在 old 的 cancel_by 里 -> 阻塞；同一个充能技能自己连发不算。
    ///     返回 Block（不能按）、Interrupt（能按，按下时先 Halt 旧技能）、Ignore（同一个充能技能，互不影响）。
    /// </summary>
    public static BlockDecision Block(int oldSid, double blocking, List<int> cancelBy, int oldCharges, double age, int newSid)
    {
        if (oldSid == newSid && oldCharges > 1) return BlockDecision.Ignore;
        if (cancelBy != null && cancelBy.Contains(newSid)) return BlockDecision.Interrupt;
        if (blocking < 0 || age < blocking) return BlockDecision.Block;
        return BlockDecision.Interrupt;
    }

    /// <summary>环扇（宽口 U）的填充三角形：内半径 inner、外半径 outer、全角 angleDeg、朝向 facing（弧度，绕 y，0 = +z）；返回 (外环点, 内环点) 各 segments+1 个（相对圆心，水平面）。</summary>
    public static (List<(double X, double Z)> Outer, List<(double X, double Z)> Inner) ArcRing(double inner, double outer, double angleDeg, double facing, int segments)
    {
        var o = new List<(double, double)>();
        var i = new List<(double, double)>();
        var half = Math.Min(360, angleDeg) * Math.PI / 360.0;
        for (var k = 0; k <= segments; k++)
        {
            var a = facing - half + 2 * half * k / segments;
            o.Add((Math.Sin(a) * outer, Math.Cos(a) * outer));
            i.Add((Math.Sin(a) * inner, Math.Cos(a) * inner));
        }

        return (o, i);
    }

    /// <summary>
    ///     cone（从中心向前铺开的扇形 + 中心近身圈）的轮廓（相对中心，水平面，闭合不重复首点）：前方半径 length、全角 angleDeg 的弧，
    ///     接着绕到身后半径 near 的弧。形状对中心是星形的，填充用中心扇三角即可。与逻辑层 _skillspec.cone_contains 同一形状。
    /// </summary>
    public static List<(double X, double Z)> ConeOutline(double length, double angleDeg, double near, double facing, int segments)
    {
        var pts = new List<(double, double)>();
        var full = Math.Min(360, Math.Max(0, angleDeg));
        if (full >= 359.9 || near >= length)
        {
            var r = Math.Max(length, near);
            for (var k = 0; k < segments * 2; k++)
            {
                var a = k * 2 * Math.PI / (segments * 2);
                pts.Add((Math.Sin(a) * r, Math.Cos(a) * r));
            }

            return pts;
        }

        var half = full * Math.PI / 360.0;
        for (var k = 0; k <= segments; k++)
        {
            var a = facing - half + 2 * half * k / segments;
            pts.Add((Math.Sin(a) * length, Math.Cos(a) * length));
        }

        if (near > 0)
        {
            var back = 2 * Math.PI - 2 * half;
            for (var k = 0; k <= segments; k++)
            {
                var a = facing + half + back * k / segments;
                pts.Add((Math.Sin(a) * near, Math.Cos(a) * near));
            }
        }
        else pts.Add((0, 0));

        return pts;
    }

    /// <summary>倒计时进度条的比例（1 -> 0）。</summary>
    public static double Remaining01(double start, double duration, double now) => duration <= 0 ? 0 : Math.Max(0, Math.Min(1, 1 - (now - start) / duration));

    /// <summary>俯视镜头：在自己正上方 height、略向后 back 的位置看向落点。返回镜头位置（落点 tx,ty,tz；自己 sx,sy,sz；朝向 fx,fz 为水平单位向量）。</summary>
    public static (double X, double Y, double Z) TopdownCamera(double sx, double sy, double sz, double fx, double fz, double height, double back) =>
        (sx - fx * back, sy + height, sz - fz * back);

    /// <summary>保活小圈：半径 r、周期 period 秒；返回本帧应有的水平速度（米/秒），一周内位移相对起点最远 2r，回到原处。</summary>
    public static (double Vx, double Vz) OrbitVelocity(double r, double period, double t)
    {
        var w = 2 * Math.PI / Math.Max(0.05, period);
        return (-r * w * Math.Sin(w * t), r * w * Math.Cos(w * t));
    }

    /// <summary>特效 / 音效别名 -> 资源路径（_skillspec.FX_ALIASES；其它以 Res/ 开头的原样）。</summary>
    public static readonly Dictionary<string, string> FxAliases = Spec.Skill.FxAliases;

    public static string FxPath(string aliasOrPath) => aliasOrPath != null && FxAliases.TryGetValue(aliasOrPath, out var p) ? p : aliasOrPath;

    /// <summary>受控位移实际走得比期望短时的原因（日志 move result reason=）：路径保护收短 / 撞到敌人即停 / 被挡住或打断（&lt; 90%）/ full。</summary>
    public static string MoveShortReason(double want, double actual, int hits, string clamp)
    {
        if (clamp != null) return "clamp:" + clamp;
        if (hits > 0) return "hit";
        if (want > 0.5 && actual < want * 0.9) return "short(blocked-or-interrupted)";
        return "full";
    }

    /// <summary>按住蓄力 / 瞄准期间的移动速度倍数：aim 技能取 aim.move_scale（写了且不是 1 时），否则 hold_move_scale；夹到 [0.05, 1]。</summary>
    public static double HoldMoveScale(SkillRow row)
    {
        var s = row.Aim != null && Math.Abs(row.Aim.MoveScale - 1) > 1e-6 ? row.Aim.MoveScale : row.HoldMoveScale;
        return Math.Max(0.05, Math.Min(1, s));
    }

    public static readonly string[] AimShapes = Spec.Skill.AimShapes;     // _skillspec.AIM['shape']

    public const int AirKey = Spec.Skill.AirKey;     // 节点数据 Dict 里报"释放时人在空中"
    public const double GoldenAngle = 2.399963229728653;

    /// <summary>霰弹第 k 发的方向（与 _skillspec.pellet_dirs 同一公式：Vogel 螺旋，第 0 发在中心，最后一发在散布边缘）。</summary>
    public static (double X, double Y, double Z) PelletDir(double fx, double fy, double fz, int k, int n, double halfDeg)
    {
        var l = Math.Sqrt(fx * fx + fy * fy + fz * fz);
        if (l < 1e-9) l = 1;
        fx /= l; fy /= l; fz /= l;
        double rx = fz, ry = 0, rz = -fx;
        var rl = Math.Sqrt(rx * rx + rz * rz);
        if (rl < 1e-6) { rx = 1; ry = 0; rz = 0; rl = 1; }
        rx /= rl; rz /= rl;
        double ux = fy * rz - fz * ry, uy = fz * rx - fx * rz, uz = fx * ry - fy * rx;
        var deg = n <= 1 ? 0 : halfDeg * Math.Sqrt(k / (double)(n - 1));
        var theta = n <= 1 ? 0 : (k * GoldenAngle) % (2 * Math.PI);
        var t = Math.Tan(deg * Math.PI / 180);
        double cx = Math.Cos(theta) * t, cy = Math.Sin(theta) * t;
        double dx = fx + cx * rx + cy * ux, dy = fy + cx * ry + cy * uy, dz = fz + cx * rz + cy * uz;
        var dl = Math.Sqrt(dx * dx + dy * dy + dz * dz);
        return (dx / dl, dy / dl, dz / dl);
    }

    /// <summary>惯性滑行（Momentum）的减速度，米 / 秒²。取值沿用此前实机调好的滑行手感（初速 v 滑 v² / 60 米）。</summary>
    public const double GlideDecel = 30.0;

    /// <summary>惯性滑行：初速 v 线性减速到 0 走过的距离 v² / (2 × GlideDecel)。</summary>
    public static double ThrustDistance(double speed) => speed <= 0 ? 0 : speed * speed / (2 * GlideDecel);

    /// <summary>惯性滑行进行到 t 秒时的速度与剩余滑行距离（速度 s·(1 - t/T)，T = 2d/s，线性减速）。</summary>
    public static (float Speed, float Remain) ThrustState(double s, double d, double t)
    {
        if (s <= 0 || d <= 0) return (0, 0);
        var T = 2 * d / s;
        if (t >= T) return (0, 0);
        var u = s * (1 - t / T);
        return ((float)u, (float)(u * (T - t) / 2));
    }

    public const int SceneMask = Spec.Client.SceneMask;     // 游戏的落地 / 场景掩码（层 0 / 24 / 30 / 31）

    public static bool IsSceneLayer(int layer) => layer >= 0 && layer < 32 && (SceneMask & (1 << layer)) != 0;

    /// <summary>可站立的面（法线 y &gt; 0.6：地面、不陡的坡）：路径安全里不算挡——角色控制器会走上去或落在上面。墙（≈0）与顶（&lt;0）算挡。</summary>
    public static bool IsFloor(double normalY) => normalY > 0.6;

    /// <summary>突进的路径安全：沿路径的障碍（含空气墙层）在 hitDist 处时，允许的距离 = hitDist - margin（不小于 0）；没挡到为原距离。</summary>
    public static double SafeDistance(double want, double? hitDist, double margin) => hitDist is double h ? Math.Max(0, Math.Min(want, h - margin)) : want;

    /// <summary>资源满时的提示字。</summary>
    public static string ReadyText(string lang) => lang switch
    {
        "SimpleCN" => "就绪",
        "TraditionCN" => "就緒",
        _ => "READY"
    };

    /// <summary>本机重力（绝对值，米/秒²）；读不到或不合理时按 20。</summary>
    public static double Gravity(double raw)
    {
        var g = Math.Abs(raw);
        return g < 1 || g > 200 || double.IsNaN(g) ? 20 : g;
    }

    /// <summary>
    ///     起跳下砸的飞行时间：以 up 起跳到最高点（up/g），再从最高点带额外下落速度 down 落到目标高度（dy = 目标 - 起点，可为负）。
    ///     下落距离 h = up²/(2g) - dy，解 h = down·t + g·t²/2；目标比最高点还高时只算上升段。
    /// </summary>
    public static double JumpFlightTime(double up, double down, double g, double dy)
    {
        var tUp = up / g;
        var h = up * up / (2 * g) - dy;
        if (h <= 0) return Math.Max(tUp, 0.05);
        var tDown = (-down + Math.Sqrt(down * down + 2 * g * h)) / g;
        return Math.Max(tUp + tDown, 0.05);
    }

    /// <summary>
    ///     充能技能当前可用格数——逻辑层 performcon.GetCover（cl_container/performcon.py:575-600）的同一个算法：
    ///     totalRemaining 是全部格子恢复完还要多久（一格冷却完接着下一格），没有缓存冷却时可用 = 格数 - ceil(总剩余 / 每格冷却)；
    ///     有缓存冷却（cacheRemaining > 0：冷却中改了 ColdTime / RefreshColdTime，正在恢复的那一格时长与每格不同）时
    ///     可用 = 格数 - floor((总剩余 - 缓存剩余) / 每格冷却) - 1。
    ///     三个值都是客户端冷却节点（CoolDownManager 的 CDNode）的实时读数，见 <see cref="ChargeClock" />。
    /// </summary>
    public static int ChargesAvailable(double totalRemaining, double perCharge, int charges, double cacheRemaining = 0)
    {
        if (charges <= 1) return totalRemaining > 0.01 ? 0 : 1;
        if (perCharge <= 0 || totalRemaining <= 0.01) return charges;
        var used = cacheRemaining > 0.01
            ? (int)Math.Floor(Math.Max(0, totalRemaining - cacheRemaining) / perCharge + 1e-6) + 1
            : (int)Math.Ceiling(totalRemaining / perCharge - 1e-6);
        return Math.Max(0, Math.Min(charges, charges - used));
    }

    /// <summary>
    ///     下一格还要多久（充能技能技能栏的遮罩 / 读秒）：有缓存冷却时就是它（performcon.GetNowCoverRemainTime），
    ///     否则总剩余对每格冷却取余（整除时为一整格）。
    /// </summary>
    public static double NextChargeRemaining(double totalRemaining, double perCharge, double cacheRemaining = 0)
    {
        if (totalRemaining <= 0.01) return 0;
        if (cacheRemaining > 0.01) return Math.Min(cacheRemaining, totalRemaining);
        if (perCharge <= 0) return 0;
        var r = totalRemaining % perCharge;
        return r < 0.01 ? perCharge : r;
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

/// <summary>
///     一个技能此刻的客户端冷却读数（CoolDownManager 里该技能的 CDNode，收到 GS2CPerformColdTimeAdd 时 Init，之后每帧 CallCD 递减）：
///     Remaining = CDNode.RemainTime（GetCD：全部格子恢复完还要多久，每帧递减）、CacheRemaining = CDNode.CacheRemainTime（GetCacheRemainTime，每帧递减）、
///     CacheSum = CDNode.CacheSumTime（GetSumTime）。注意 GetTotalRemainTime 读的是 CDNode.TotalRemainTime——只在 Init 时赋值、CallCD 从不改它，
///     是"收到上一个冷却包那一刻的总剩余"，不能当实时值用（用它算格数会一直停在打空时的格数，直到节点删除时一次跳满）。
///     技能栏、本地能否施放、形态准星共用这一份读数与同一个算法。
/// </summary>
public readonly struct ChargeClock
{
    public readonly double Remaining, CacheRemaining, CacheSum;

    public ChargeClock(double remaining, double cacheRemaining = 0, double cacheSum = 0)
    {
        Remaining = remaining;
        CacheRemaining = cacheRemaining;
        CacheSum = cacheSum;
    }

    bool Cached => CacheRemaining > 0.01 && Remaining > 0.01;

    /// <summary>可用格数（max &lt;= 1 时 0 / 1）。</summary>
    public int Left(double perCharge, int max) => SkillMath.ChargesAvailable(Remaining, perCharge, max, Cached ? CacheRemaining : 0);

    /// <summary>正在恢复的那一格还要多久（不在冷却时 0）。</summary>
    public double Next(double perCharge) => SkillMath.NextChargeRemaining(Remaining, perCharge, Cached ? CacheRemaining : 0);

    /// <summary>正在恢复的那一格的总时长：有缓存冷却时是它的总长（CacheSumTime），否则每格冷却。</summary>
    public double NextTotal(double perCharge) => Cached && CacheSum > 0.01 ? CacheSum : perCharge;
}

/// <summary>一个按键的状态：按下即放 / 按住蓄力松开放。</summary>
public sealed class SkillKeyState
{
    public bool Charging;
    public double ChargeStart;
    public double LastRatio;      // 正在蓄力时的比例（技能栏画进度条用）
}

public enum SkillDecision { None, StartCharge, Fire, Cancel }

/// <summary>技能的仪表量（@skill(gauges={名字: {"from": 输入, "curve": [[x, y], ...]}})）。</summary>
public sealed class GaugeSpec
{
    public string Name;
    public string From;                          // height（离地高度，米）/ charge（蓄力比例 0..1）
    public List<(double X, double Y)> Curve = new();
    public string ParseError;
}

/// <summary>
///     仪表量的公式（与逻辑层 _skillspec.curve_value / height_from_probe 同一规则、同一组常量）：输入按折线插值，两端之外取端点值；
///     离地高度 = 从脚下往上 ProbeUp 米处向下找到地面的距离 - ProbeUp（最远 ProbeMax 米，找不到按最远算）。
/// </summary>
public static class GaugeMath
{
    public const double ProbeUp = Spec.Gauge.ProbeUp, ProbeMax = Spec.Gauge.ProbeMax;
    public const int MaxGauges = Spec.Gauge.MaxGauges, MaxPoints = Spec.Gauge.MaxPoints;
    public static readonly string[] Inputs = Spec.Gauge.Inputs;

    public static GaugeSpec Parse(string name, JsonElement e)
    {
        var g = new GaugeSpec { Name = name };
        if (e.ValueKind != JsonValueKind.Object) { g.ParseError = "必须是 {\"from\": …, \"curve\": […]}"; return g; }
        if (e.TryGetProperty("from", out var f) && f.ValueKind == JsonValueKind.String) g.From = f.GetString();
        if (e.TryGetProperty("curve", out var c) && c.ValueKind == JsonValueKind.Array)
            foreach (var pt in c.EnumerateArray())
            {
                if (pt.ValueKind != JsonValueKind.Array || pt.GetArrayLength() != 2 || pt[0].ValueKind != JsonValueKind.Number || pt[1].ValueKind != JsonValueKind.Number)
                {
                    g.ParseError = "curve 的每个点必须是 [x, y]";
                    break;
                }

                g.Curve.Add((pt[0].GetDouble(), pt[1].GetDouble()));
            }

        return g;
    }

    /// <summary>合法返回 null。</summary>
    public static string Check(GaugeSpec g)
    {
        if (g.ParseError != null) return $"gauge {g.Name}: {g.ParseError}";
        if (Array.IndexOf(Inputs, g.From) < 0) return $"gauge {g.Name} 的 from '{g.From}' 不认识（height / charge）";
        if (g.Curve.Count < 2 || g.Curve.Count > MaxPoints) return $"gauge {g.Name} 的 curve 必须是 2–{MaxPoints} 个点";
        for (var i = 1; i < g.Curve.Count; i++)
            if (g.Curve[i].X <= g.Curve[i - 1].X) return $"gauge {g.Name} 的 curve 的 x 必须严格递增";
        return null;
    }

    /// <summary>折线插值，两端之外取端点的 y（_skillspec.curve_value）。</summary>
    public static double Curve(IList<(double X, double Y)> pts, double x)
    {
        if (x <= pts[0].X) return pts[0].Y;
        for (var i = 1; i < pts.Count; i++)
        {
            var (x0, y0) = pts[i - 1];
            var (x1, y1) = pts[i];
            if (x <= x1) return y0 + (y1 - y0) * (x - x0) / (x1 - x0);
        }

        return pts[pts.Count - 1].Y;
    }

    /// <summary>离地高度：向下找到地面的距离（null = 最远内没找到）-> 高度（_skillspec.height_from_probe）。</summary>
    public static double HeightFromProbe(double? distance)
    {
        var d = distance is double v ? Math.Min(Math.Max(v, 0), ProbeMax) : ProbeMax;
        return Math.Max(0, d - ProbeUp);
    }

    /// <summary>曲线的取值范围（最小 / 最大的 y）：准星的刻度按它把值归一到 0..1。</summary>
    public static (double Lo, double Hi) Range(GaugeSpec g)
    {
        double lo = double.PositiveInfinity, hi = double.NegativeInfinity;
        foreach (var (_, y) in g.Curve)
        {
            lo = Math.Min(lo, y);
            hi = Math.Max(hi, y);
        }

        return (lo, hi);
    }

    /// <summary>值在曲线取值范围里的位置 0..1（范围为零时：到了就是 1）。</summary>
    public static double Normalized(GaugeSpec g, double v)
    {
        var (lo, hi) = Range(g);
        if (hi - lo < 1e-9) return v >= hi ? 1 : 0;
        return SkillMath.Clamp01((v - lo) / (hi - lo));
    }
}

/// <summary>
///     形态内切枪（形态没禁 switch_weapon）的客户端规则：原版切枪由逻辑层的属性同步触发（OC1stPlayer.PropCurWeaponChange 0x180e24af0），
///     它在数据更新之后调 HeroMotionCtrl.SetCurWeapon 0x1817caca0（放下旧枪、拔出新枪的 CurQieQiangState；暂停时 HideWeaponImmedia + SwitchCurWeapon 0x1817ca210）。
///     形态收着枪时把这一步推迟（只记下最后一次的 武器号 / 位置 / 外形），枪保持收起、技能手不受影响；退出形态时用 SetCurWeapon(forceSet) 补做一次，
///     把切到的那把拔出来（它本身就是举枪动作，所以这时不再执行 weapon_up）。换关 / 复活由游戏重建武器视图（BornView）、离开战斗时英雄视图已拆，丢掉。
/// </summary>
public sealed class StanceSwitchState
{
    public (int Id, int Pos, int Shape)? Pending;

    /// <summary>原版要播切枪动作时：是不是推迟（在属性同步触发的切枪里、处在形态内、形态收着枪）。推迟就记下这一次（覆盖之前的）。</summary>
    public bool Defer(bool inPropChange, string mode, bool holstered, int id, int pos, int shape)
    {
        if (!inPropChange || mode == null || !holstered) return false;
        Pending = (id, pos, shape);
        return true;
    }

    /// <summary>退出形态：要补做的切枪（没有 / 武器视图已重建或拆掉 ModeLogic.ViewRebuilt 为 null），取出即清空。</summary>
    public (int Id, int Pos, int Shape)? TakeOnExit(string why)
    {
        var p = Pending;
        Pending = null;
        return p != null && !ModeLogic.ViewRebuilt(why) ? p : null;
    }

    public void Reset() => Pending = null;
}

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

    public static bool TryParse(string text, out double height, out double time) => TryParse(text, out height, out time, out _);

    /// <summary>knock：第三段是 "k"（击退带的低弧线，逻辑层 fx.knockback 发；没有第三段是击飞）。</summary>
    public static bool TryParse(string text, out double height, out double time, out bool knock)
    {
        height = time = 0;
        knock = false;
        if (text == null || !text.StartsWith(Prefix, StringComparison.Ordinal)) return false;
        var parts = text.Substring(Prefix.Length).Split(':');
        if (parts.Length == 3 && parts[2] == "k") knock = true;
        else if (parts.Length != 2) return false;
        if (!double.TryParse(parts[0], NumberStyles.Float, CultureInfo.InvariantCulture, out height)) return false;
        if (!double.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out time)) return false;
        return height > 0 && height <= LaunchArc.MaxPeak && time >= 0.05 && time <= 5;
    }
}

/// <summary>击晕的眩晕表现消息（逻辑层 fx.stun 发）："gfmod:stun:&lt;秒&gt;"；0 = 收起（击退打断了眩晕）。</summary>
public static class StunMsg
{
    public const string Prefix = "gfmod:stun:";

    public static string Format(double time) => Prefix + time.ToString("0.00", CultureInfo.InvariantCulture);

    public static bool TryParse(string text, out double time)
    {
        time = 0;
        if (text == null || !text.StartsWith(Prefix, StringComparison.Ordinal)) return false;
        return double.TryParse(text.Substring(Prefix.Length), NumberStyles.Float, CultureInfo.InvariantCulture, out time) && time >= 0 && time <= 10;
    }
}

/// <summary>眩晕星星的布局：n 颗星绕头顶转圈（每秒 speedDeg 度），各自上下轻微起伏。返回第 k 颗相对圈心的 (x, y, z)。</summary>
public static class DizzyRing
{
    public static (double X, double Y, double Z) Star(int k, int n, double t, double radius, double speedDeg = 220, double bob = 0.05)
    {
        var a = (t * speedDeg * Math.PI / 180) + 2 * Math.PI * k / Math.Max(1, n);
        return (Math.Cos(a) * radius, Math.Sin(t * 6 + k * 1.7) * bob, Math.Sin(a) * radius);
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

/// <summary>
///     形态与按键覆盖的纯规则（离线可测）。原版键按"动作"处理：玩家改过键位时按设置里的实际键（SettingSid -> SettingManager.GetMySettingVal）。
///     动作与原版入口（InputGate 的前缀补丁）：fire = WeaponShotBaseLogic.OnFire/OnEndFire；secondary = OnSecondaryDown/Up；active = PCWarPanelManager.OnStartActiveSkills/OnButtonUpActiveSkills；
///     grenade = OnThrowGrenadeDown/UP；unit = OnStartUnitSkills/OnEndUnitSkills；interact = TriggerManager.OPDown/OPUp；reload = PCWP_Hotkey_logic.FillBulletSkill；switch = HeroAttackCtrl.OnSwitchWeapon。
/// </summary>
public static class ModeLogic
{
    public static readonly string[] OverrideKeys = Spec.Keys.OverrideKeys;   // _skillspec.OVERRIDE_KEYS

    public static string ActionOf(string key) => key switch
    {
        "Mouse0" => "fire",
        "Mouse1" => "secondary",
        "E" => "active",
        "Q" => "grenade",
        "LeftShift" => "unit",
        "F" => "interact",
        "R" => "reload",
        _ => null
    };

    /// <summary>键位设置里这个动作的 sid（settinginfopcdata）：读出来的值取整就是 KeyCode。</summary>
    public static int SettingSid(string key) => key switch
    {
        "Mouse0" => 269,
        "Mouse1" => 258,
        "E" => 253,
        "Q" => 254,
        "LeftShift" => 261,
        "F" => 256,
        "R" => 257,
        _ => 0
    };

    public static bool BindKeyOk(string key) => Array.IndexOf(OverrideKeys, key) >= 0 || ModScanner.ExtraKeyOk(key);

    /// <summary>
    ///     形态禁止的原版操作 -> 客户端禁止类型（ForbidManager.AddOPForbid 用）：就是逻辑层 _skillspec.MODE_FORBID 那张表（两层都按原版"谁在查"取全：
    ///     aim = 开镜 9999 / 机瞄 9997 查的 1007；weapon_skill = 右键武器技能查的 1019（FORBID_MINOR）与 1014；dash = 冲刺 1310 查的 1022 与位移状态的 1033）。
    /// </summary>
    public static readonly Dictionary<string, int[]> ClientForbid = Spec.Mode.Forbid;

    /// <summary>
    ///     原版右键是开镜的技能号：HeroAttackCtrl.SightSkillSID = 9999（开镜）、IronSightSkillSID = 9997（机瞄）（HeroAttackCtrl..cctor 0x1811d6ec0）。
    ///     WeaponShotBaseLogic.OnSecondarySkillDown（0x18140a3a0）取当前武器 ItemData.ItemSkillInfo[0].SecondaryHitSkill：等于这两个号就 SwitchSight / SwitchIronSight，
    ///     否则走武器技能（CurWeaponSS.secASObj -> OnSecRepeatingFire，技能自己的 FobidType 多为 1019）。
    /// </summary>
    public static readonly int[] SightSkills = Spec.Client.SightSkills;

    /// <summary>当前武器的右键是什么：开镜 -> "aim"；武器技能 -> "weapon_skill"；没有右键技能（0）或读不到 -> null（按两项都查）。</summary>
    public static string SecondaryOf(int secondaryHitSkill) =>
        secondaryHitSkill <= 0 ? null : Array.IndexOf(SightSkills, secondaryHitSkill) >= 0 ? "aim" : "weapon_skill";

    /// <summary>没有绑定时，形态内哪些原版动作被禁：动作 -> 禁止项（任一在 forbid 里就禁）。active（E）/ grenade（Q）在形态内总是禁（那是形态自己的键位）。
    /// secondary（右键）知道当前武器的右键是开镜还是武器技能时只查对应的那一项（<see cref="SecondaryOf" />），不知道时两项都查。</summary>
    static readonly Dictionary<string, string[]> ActionForbids = new(StringComparer.Ordinal)
    {
        ["fire"] = new[] { "fire" },
        ["secondary"] = new[] { "aim", "weapon_skill" },
        ["switch"] = new[] { "switch_weapon" },
        ["reload"] = new[] { "reload" },
        ["unit"] = new[] { "dash" },
        ["grenade"] = new[] { "grenade" },
    };

    public static List<int> ForbidTypes(ModeRow mode)
    {
        var set = new SortedSet<int>();
        foreach (var f in mode.Forbid)
            if (ClientForbid.TryGetValue(f, out var types))
                foreach (var t in types) set.Add(t);
        return new List<int>(set);
    }

    // ---- 缺省形态（常驻形态，@hero(default_mode=)）：逻辑层在进场 / 复活后进入、死亡 / 离场时退出（runtime/gfmod/_mode.py）；
    //      客户端在自己的生命周期点确定性地进入（ModeState.EnterDefault / Rearm），不依赖广播与这些点的先后 ----

    /// <summary>英雄挂的形态：都已声明；缺省形态在它的 modes 里；没有 enter 的形态只能是它的缺省形态。返回 null = 没问题。</summary>
    public static string CheckHero(HeroRow hero, Dictionary<string, ModeRow> modes)
    {
        foreach (var m in hero.Modes)
        {
            if (!modes.TryGetValue(m, out var row)) return $"形态 '{m}' 没有声明";
            if (row.Enter == null && hero.DefaultMode != m) return $"形态 '{m}' 没有 enter（切换技能），只能作这个英雄的 default_mode";
        }

        if (hero.DefaultMode != null && !hero.Modes.Contains(hero.DefaultMode)) return $"default_mode '{hero.DefaultMode}' 不在它的 modes 里";
        return null;
    }

    /// <summary>没有 enter 的形态没被任何英雄当作缺省形态（进不去）。</summary>
    public static bool Orphan(ModeRow row, IEnumerable<HeroRow> heroes)
    {
        if (row.Enter != null) return false;
        foreach (var h in heroes)
            if (h.DefaultMode == row.Id) return false;
        return true;
    }

    /// <summary>
    ///     这些原因退出形态时，游戏重建了武器视图（出生 born：OC1stPlayer.BornView 里 PropDescChange + SwitchCurWeapon；复活 relife；换关 level）
    ///     或英雄视图已拆（out-war）：收枪的持有者清空、形态内推迟的切枪丢掉（不补做）。
    /// </summary>
    public static bool ViewRebuilt(string why) => why is "relife" or "level" or "out-war" or "born";

    /// <summary>本地放出切换技能后的形态：不在 id 里 -> 进入 id；在 id 里 -> 退出，退出的不是缺省形态就回到缺省形态（与逻辑层 _mode.toggle 相同）。</summary>
    public static string Toggle(string current, string id, string defaultMode) => current != id ? id : id == defaultMode ? null : defaultMode;

    /// <summary>
    ///     逻辑层的广播该不该改本地形态。on：进入 id（已在就是同一个状态，ModeState.Set 不重跑进入步骤）。
    ///     off：只有本地正处在 id 里才退出，退出后回到缺省形态；缺省形态自己的 off 不处理——逻辑层只在死亡 / 离场 / 被别的形态替换时发它，
    ///     前两种客户端有自己的生命周期点（BeKillView / 换关重建），第三种紧跟着另一个形态的 on；本地按退出键退出缺省形态走的是 Toggle（先于广播）。
    ///     这样换关时迟到的 off 不会撤掉客户端已经重新进入的缺省形态。
    /// </summary>
    public static bool Sync(string current, string id, bool on, string defaultMode, out string target)
    {
        target = current;
        if (on)
        {
            target = id;
            return true;
        }

        if (current != id || id == defaultMode) return false;
        target = defaultMode;
        return true;
    }

    /// <summary>生命周期点上进不进缺省形态：null = 进；否则是不进的原因（没有缺省形态 / 本地英雄对象还没有 / 死着——死亡期间不在形态里，复活时再进）。</summary>
    public static string DefaultSkip(string defaultMode, bool hasHero, bool dead) =>
        defaultMode == null ? "no-default" : !hasHero ? "no-hero" : dead ? "dead" : null;

    public static string Check(ModeRow row, Dictionary<int, SkillRow> skills)
    {
        if (string.IsNullOrEmpty(row.Id)) return "缺少 id";
        if (row.Enter is int enter)
        {
            if (!skills.ContainsKey(enter)) return $"enter 技能 {enter} 不是 @skill 技能";
            if (skills[enter].IsMonster) return $"enter 技能 {enter} 是怪物技能（host=\"monster\"）";
        }
        else if (row.ExitKey != null) return $"没有 enter（切换技能）却写了退出键 '{row.ExitKey}'";

        if (row.ExitKey != null && !BindKeyOk(row.ExitKey)) return $"退出键 '{row.ExitKey}' 不可用";
        foreach (var kv in row.Keys)
        {
            if (!BindKeyOk(kv.Key)) return $"键 '{kv.Key}' 不可用";
            if (kv.Value.Skill is not int sid || !skills.ContainsKey(sid)) return $"键 {kv.Key} 绑的不是 @skill 技能";
            if (skills[sid].IsMonster) return $"键 {kv.Key} 绑的 {sid} 是怪物技能（host=\"monster\"，不能绑键）";
            if (Array.IndexOf(Spec.Keys.Fallbacks, kv.Value.Fallback) < 0) return $"键 {kv.Key} 的 fallback '{kv.Value.Fallback}' 不认识";
        }

        foreach (var f in row.Forbid)
            if (!ClientForbid.ContainsKey(f)) return $"forbid 里的 '{f}' 不认识";
        return row.Crosshair != null ? CrosshairModel.Check(row.Crosshair, row, skills) : null;
    }

    /// <summary>原版动作在没有 mod 绑定时是否放行：不在形态里放行；在形态里按 forbid；E / Q 在形态内总是不放行。
    /// secondary：右键此刻是开镜还是武器技能（<see cref="SecondaryOf" /> 的结果；null = 不知道，按 aim / weapon_skill 任一禁止即不放行）。</summary>
    public static bool VanillaAllowed(string action, ModeRow mode, string secondary = null)
    {
        if (mode == null) return true;
        if (action == "active" || action == "grenade") return false;
        if (action == "secondary" && secondary != null) return !mode.Forbid.Contains(secondary);
        if (!ActionForbids.TryGetValue(action, out var names)) return true;
        foreach (var n in names)
            if (mode.Forbid.Contains(n)) return false;
        return true;
    }

    /// <summary>
    ///     一次按下的决定（down 时定，up 沿用）。swallow = 不交给原版。
    ///     绑定了技能：能放 -> 吃掉（我们放）；不能放 -> 按 fallback（vanilla 交还原版、swallow 吃掉）。只吃掉的绑定（没有技能）总是吃掉。
    ///     退出键：面前有可交互对象时交给原版交互，否则吃掉并退出形态。
    /// </summary>
    public static PressDecision Decide(KeyBind bind, bool isExit, bool canFire, bool hasInteractTarget)
    {
        if (isExit) return hasInteractTarget ? PressDecision.Vanilla : PressDecision.Exit;
        if (bind == null) return PressDecision.Vanilla;
        if (bind.Skill == null) return PressDecision.Swallow;
        if (canFire) return PressDecision.Fire;
        return bind.Fallback == "vanilla" ? PressDecision.Vanilla : PressDecision.Swallow;
    }
}

public enum PressDecision { Vanilla, Swallow, Fire, Exit }

public enum BlockDecision { Ignore, Interrupt, Block }

/// <summary>逻辑层的形态广播："gfmod:mode:&lt;id&gt;:&lt;0|1&gt;"（_mode.MESSAGE）。</summary>
public static class ModeMsg
{
    public const string Prefix = "gfmod:mode:";

    public static bool TryParse(string text, out string id, out bool on)
    {
        id = null;
        on = false;
        if (text == null || !text.StartsWith(Prefix, StringComparison.Ordinal)) return false;
        var parts = text.Substring(Prefix.Length).Split(':');
        if (parts.Length != 2 || parts[0].Length == 0 || (parts[1] != "0" && parts[1] != "1")) return false;
        id = parts[0];
        on = parts[1] == "1";
        return true;
    }
}

/// <summary>逻辑层的资源广播："gfmod:res:&lt;id&gt;:&lt;当前值&gt;:&lt;上限&gt;"（_resource.MESSAGE，整数）。</summary>
public static class ResourceMsg
{
    public const string Prefix = "gfmod:res:";

    public static bool TryParse(string text, out string id, out int value, out int max)
    {
        id = null;
        value = max = 0;
        if (text == null || !text.StartsWith(Prefix, StringComparison.Ordinal)) return false;
        var parts = text.Substring(Prefix.Length).Split(':');
        if (parts.Length != 3 || parts[0].Length == 0) return false;
        if (!int.TryParse(parts[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out value)) return false;
        if (!int.TryParse(parts[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out max)) return false;
        id = parts[0];
        return max > 0 && value >= 0 && value <= max;
    }
}

/// <summary>逻辑层每局重新登记 mod 的结果（gfmod/_round.py 写的 round_status.json）。</summary>
public static class RoundStatus
{
    public const string File = "round_status.json";

    public static bool TryParse(string json, out int seq, out bool ok, out string error)
    {
        seq = 0;
        ok = true;
        error = "";
        try
        {
            var root = JsonDocument.Parse(json).RootElement;
            seq = root.TryGetProperty("seq", out var s) && s.ValueKind == JsonValueKind.Number ? s.GetInt32() : 0;
            ok = !root.TryGetProperty("ok", out var o) || o.ValueKind != JsonValueKind.False;
            error = root.TryGetProperty("error", out var e) && e.ValueKind == JsonValueKind.String ? e.GetString() : "";
            return true;
        }
        catch
        {
            return false;
        }
    }
}
