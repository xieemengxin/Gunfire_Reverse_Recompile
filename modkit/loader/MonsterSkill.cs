// 怪物技能（@skill(host="monster")）与骨架怪物（@monster(skeleton=...)）在客户端的纯托管部分（不碰游戏类型，离线可测）：
//   * 登记计划：每个 @skill 往游戏的哪些表 / 字典里写（怪物技能只登记委托与同时显示上限，不补表行、不进技能栏、不能绑键）；
//   * 表现步骤：怪物技能每个客户端都执行（for 缺省 all），FOV / 武器 / 技能手 / 跳跃 / 顿帧这些只属于本机英雄的步骤跳过，camera_shake 是 for="near"（本机英雄在 range 米内才震）；
//   * repeat_from：节点链走完时按技能缓存的连发次数从那个节点再建（节点号与逻辑层同序同号，ChainNodeIds）；节点的 casting 按节点参数（NodeCasting）；
//   * 预警圈（telegraph）的几何：圆 / 扇形 / 矩形的填充三角形与轮廓（水平面，相对原点，朝向 facing 弧度绕 y，0 = +z）；
//   * monsterdata.FightType 的精英位（ServerDefine.FightType：WARRIOR_MONSTER 0x8000000，档位 0xF000 里 0x1000 普通 / 0x2000 精英 / 0x4000 首领）。
// 怪物技能在客户端只做表现：逻辑层的怪物 AI 施放并校验，GS2C_SKILL_START -> IgnoreS2CSkill -> InitSkill(isctrl=false) -> DoAction，
// 委托收到的 skill.IsCtrl 为 false、AttID 是怪物；节点按服务器下发的节点数据 EnableShow。
using System;
using System.Collections.Generic;

namespace GFMod.Loader;

/// <summary>一个 @skill 在游戏里要登记的东西（ModSkills / ModIcons 按它做）。</summary>
public sealed class SkillRegistration
{
    public bool Delegates = true;          // CSkillLoad.m_SkillAction / m_SkillEnd / m_SkillHalt 指向解释器
    public bool TableRows;                 // careerpfdata / throwdata（英雄技能）或 attackdata（武器技能）补 attackdataclass 行
    public bool SkillInfo;                 // skillinfo 补行
    public bool Icon;                      // icondata 补图标
    public bool CacheIndex;                // m_SkillCacheIndex（per_trajectory 的武器技能）
    public bool KeepVanilla;               // 委托表里已有游戏自己的委托时不覆盖（怪物技能：号被原版占了就不登记，免得把原版怪物的技能改坏）
    public int? ShowNum;                   // SkillManager.SkillCanShowNum[sid]：同一施放者同时显示的实例上限（null = 不改，游戏缺省 5）
}

public static class MonsterSkillMath
{
    public const string HostHero = "hero", HostMonster = "monster";
    public static readonly string[] Hosts = Spec.Skill.Hosts;

    /// <summary>怪物技能的同时显示上限：IgnoreS2CSkill 在同一只怪已有这么多个实例在跑时丢掉新的施放包（缺省 5，原版 33813 是 20）。</summary>
    public const int ShowNum = 20;

    /// <summary>只有怪物技能能用的表现步骤。</summary>
    public static readonly string[] MonsterSteps = Spec.MonsterSkill.OnlySteps;

    /// <summary>怪物技能里跳过的步骤：都是本机英雄的镜头 / 武器 / 技能手 / 跳跃（怪物技能在每个客户端都不是本机施放）。
    /// camera_shake 不在这里：怪物技能的震屏是 for="near"（本机英雄离施放的怪物 range 米内才震，见 ShakeNear）。</summary>
    public static readonly string[] SkippedSteps = { "weapon_down", "weapon_up", "fov", "jump", "hitstop", "hand_anim", "weapon_anim" };

    /// <summary>camera_shake 的 for：怪物技能只有 near。</summary>
    public const string ForNear = "near";

    /// <summary>near 震屏的缺省范围（米，_skillspec.MONSTER_STEPS['camera_shake']['range']）。</summary>
    public const double DefaultShakeRange = Spec.MonsterSkill.ShakeRange;

    /// <summary>节点 casting 参数没写时的缺省（_skillspec.MONSTER_CASTING，原版 p7107：计时 / 范围 / 冲锋 1，飞行物 0）。</summary>
    public static readonly Dictionary<string, bool> DefaultCasting = Spec.MonsterSkill.Casting;

    public const double MaxRange = Spec.MonsterSkill.MaxRange, MaxBackswing = Spec.MonsterSkill.MaxBackswing;

    /// <summary>
    ///     怪物技能节点 Init 的 casting（两层同一规则：逻辑层 _skillspec.node_casting(host="monster") 读节点的 casting 参数）。
    ///     SDK 总是写 casting（true / false）；没写时按原语的缺省。英雄 / 武器技能仍按 SkillMath.NodeCasting(技能种类, 序号)。
    /// </summary>
    public static int NodeCasting(SkillNodeRow n)
    {
        if (n.Flag.TryGetValue("casting", out var c)) return c ? 1 : 0;
        return n.Kind != null && DefaultCasting.TryGetValue(n.Kind, out var d) && d ? 1 : 0;
    }

    /// <summary>near 震屏的范围：步骤的 range（米），没写取 12。</summary>
    public static double ShakeRange(SkillStep st) => st.Num.TryGetValue("range", out var r) ? r : DefaultShakeRange;

    /// <summary>本机英雄（没有为 null）离施放的怪物不超过 range 米（三维距离）时震屏。</summary>
    public static bool ShakeNear((double X, double Y, double Z)? hero, (double X, double Y, double Z) caster, double range)
    {
        if (hero is not (double hx, double hy, double hz)) return false;
        double dx = hx - caster.X, dy = hy - caster.Y, dz = hz - caster.Z;
        return dx * dx + dy * dy + dz * dz <= range * range + 1e-9;
    }

    /// <summary>telegraph at="node" 等服务器节点数据最多多久（秒）、隔多久再看一次。</summary>
    public const double TelegraphWaitMax = 0.5, TelegraphRetry = 0.05;

    /// <summary>
    ///     telegraph at="node" 画不画：节点数据（服务器的 Start / End）到了就画（draw）；没到且等了不到 TelegraphWaitMax 秒就再等（wait）；
    ///     再等不到按退路画（fallback：已记的终点 / 怪物脚下）。Timer / MonsterDash 的 NeedCtrlNet 是 false（IDA：两者共用"return 0"），
    ///     非本机施放时 CCartoonBase.Init 不等节点数据当场调 InitSuccess，表现步骤 start 可能早于服务器为这个节点发的数据。
    /// </summary>
    public static string TelegraphWait(bool hasServerPoint, double waited, double max = TelegraphWaitMax) =>
        hasServerPoint ? "draw" : waited + 1e-9 < max ? "wait" : "fallback";

    /// <summary>repeat_from 的连发次数：技能缓存的 BallisticType（AI 的 Custom['BallisticType']，同逻辑层 _skill.chain_end），不到 1 当 1。</summary>
    public static int RepeatTimes(int ballistic) => Math.Max(1, ballistic);

    /// <summary>节点链走完（最后一个节点结束，或 after_hit 没命中而停）时：已经走了 passesDone 遍，共要走 times 遍 -> 下一遍从哪个节点开始；null = 不再重复（进后摇 / 结束）。</summary>
    public static int? NextPass(int? repeatIndex, int passesDone, int times) => repeatIndex is int k && passesDone < times ? k : null;

    /// <summary>
    ///     一次施放按创建次序的服务器节点号：节点号 = (m_SID &lt;&lt; 8) + 这个 m_SID 第几次建（CCartoonBase.Init -> CSkillBase.GetCartoonIndex(m_SID)，
    ///     逻辑层与客户端是同一个"按 m_SID 递增"的计数）。客户端照逻辑层的规则（repeat_from、连发次数）重建节点，节点号自然对上，
    ///     LoadCrtRecvData 按它取服务器下发的节点数据。不考虑 after_hit 中途停（停下时这一遍后面的节点两层都不建）。
    /// </summary>
    public static List<int> ChainNodeIds(int nodeCount, int? repeatIndex, int times)
    {
        var ids = new List<int>();
        var made = new Dictionary<int, int>();
        void Make(int i)
        {
            made.TryGetValue(i, out var c);
            ids.Add((i << 8) + c);
            made[i] = c + 1;
        }

        for (var i = 0; i < nodeCount; i++) Make(i);
        for (var pass = 1; NextPass(repeatIndex, pass, RepeatTimes(times)) is int from; pass++)
            for (var i = from; i < nodeCount; i++) Make(i);
        return ids;
    }

    /// <summary>怪物技能能用的节点：都按服务器的节点数据 EnableShow。</summary>
    public static readonly string[] NodeKinds = Spec.MonsterSkill.NodeKinds;

    /// <summary>只有怪物技能能用的节点（MonsterDashCartoon：位移由服务器的移动包驱动）。</summary>
    public static readonly string[] MonsterNodeKinds = Spec.MonsterSkill.OnlyNodeKinds;

    public static readonly string[] TelegraphShapes = Spec.MonsterSkill.TelegraphShapes;
    public static readonly string[] TelegraphAt = { "node", "self" };

    public static SkillRegistration Plan(SkillRow row)
    {
        if (row.IsMonster) return new SkillRegistration { KeepVanilla = true, ShowNum = ShowNum };
        return new SkillRegistration { TableRows = true, SkillInfo = true, Icon = true, CacheIndex = row.IsWeapon && row.PerTrajectory };
    }

    /// <summary>SkillCanShowNum 要写的值：表里已经不小于 want 就不动（null），否则写 want。</summary>
    public static int? ShowNumToWrite(int? current, int want) => current is int c && c >= want ? null : want;

    /// <summary>怪物技能的表现步骤在这个客户端执不执行：跳过本机英雄的步骤；for 缺省 all（self = 施放者自己的客户端，怪物没有，所以不执行）。</summary>
    public static bool StepRuns(SkillStep st, bool ctrl)
    {
        if (Array.IndexOf(SkippedSteps, st.Do) >= 0) return false;
        if (st.Do == "camera_shake") return !st.Str.TryGetValue("for", out var sf) || sf == null || sf == ForNear;     // 距离在执行时判（ShakeNear）
        var f = st.Str.TryGetValue("for", out var v) && v != null ? v : "all";
        return f == "all" || (f == "self" && ctrl) || (f == "others" && !ctrl);
    }

    /// <summary>
    ///     预警圈持续多久：步骤写了 time 用它；没写（null）时在 Timer 节点里取节点的等待时间减去步骤的 delay（画到节点结束为止），否则 fallback；
    ///     夹到 [0.05, 30] 秒。
    /// </summary>
    public static double TelegraphTime(double? stepTime, double? nodeWait, double fallback = 1.0, double delay = 0)
    {
        var t = stepTime ?? (nodeWait is double w ? w - Math.Max(0, delay) : fallback);
        return double.IsNaN(t) ? fallback : Math.Max(0.05, Math.Min(30, t));
    }

    /// <summary>预警圈的朝向（弧度，绕 y，0 = +z）：朝 toward（节点的终点）水平方向；没有或离中心太近时用施放者的朝向 (fx, fz)；都没有为 0。</summary>
    public static double Facing(double cx, double cz, (double X, double Z)? toward, double fx, double fz)
    {
        if (toward is (double tx, double tz))
        {
            double dx = tx - cx, dz = tz - cz;
            if (dx * dx + dz * dz > 0.01) return Math.Atan2(dx, dz);
        }

        return fx * fx + fz * fz > 1e-8 ? Math.Atan2(fx, fz) : 0;
    }

    static double Num(SkillStep st, string name, double fallback) => st.Num.TryGetValue(name, out var v) ? v : fallback;

    /// <summary>预警圈步骤的参数是否能用；null 表示没问题。</summary>
    public static string CheckTelegraph(SkillStep st)
    {
        var shape = st.Str.TryGetValue("shape", out var s) ? s : "circle";
        if (Array.IndexOf(TelegraphShapes, shape) < 0) return $"telegraph 的 shape '{shape}' 不认识（{string.Join(" / ", TelegraphShapes)}）";
        if (st.Str.TryGetValue("at", out var at) && Array.IndexOf(TelegraphAt, at) < 0) return $"telegraph 的 at '{at}' 不认识（{string.Join(" / ", TelegraphAt)}）";
        if (st.Str.TryGetValue("color", out var col) && SkillMath.ParseColor(col) == null) return $"telegraph 的 color '{col}' 不是 #rrggbb";
        if (st.Num.TryGetValue("time", out var t) && t <= 0) return "telegraph 的 time 必须大于 0";
        if (shape == "rect")
        {
            if (Num(st, "length", 0) <= 0 || Num(st, "width", 0) <= 0) return "telegraph(rect) 的 length / width 必须大于 0";
        }
        else
        {
            if (Num(st, "radius", 0) <= 0) return $"telegraph({shape}) 的 radius 必须大于 0";
            if (shape == "sector" && (Num(st, "angle", 90) <= 0 || Num(st, "angle", 90) > 360)) return "telegraph(sector) 的 angle 必须在 (0, 360] 内";
        }

        return null;
    }

    /// <summary>怪物技能行（host="monster"）的额外规则；null 表示没问题。英雄技能的规则（SID 区间、按键…）见 SkillMath.Check。</summary>
    public static string CheckRow(SkillRow row)
    {
        if (row.Sid <= 0) return "SID 必须大于 0";
        if (row.Kind != "active") return $"怪物技能的 kind 只能是 active（实际 '{row.Kind}'）";
        if (row.Key != null) return "怪物技能不能有按键";
        if (row.Hold || row.Aim != null) return "怪物技能不能按住蓄力或带落点指示器";
        if (row.Cost.Count > 0) return "怪物技能不能有资源花费";
        foreach (var n in row.Nodes)
        {
            if (Array.IndexOf(NodeKinds, n.Kind) < 0) return $"节点 {n.Index} 的种类 '{n.Kind}' 不能用于怪物技能（只能是 {string.Join(" / ", NodeKinds)}）";
            if (n.Str.ContainsKey("casting") || n.Num.ContainsKey("casting")) return $"节点 {n.Index} 的 casting 必须是 true / false";
        }

        if (row.Range is (double lo, double hi) && !(0 <= lo && lo < hi && hi <= MaxRange)) return $"range ({lo}, {hi}) 必须满足 0 <= 最近 < 最远 <= {MaxRange}";
        if (double.IsNaN(row.Backswing) || row.Backswing < 0 || row.Backswing > MaxBackswing) return $"backswing {row.Backswing} 不在 [0, {MaxBackswing}] 秒内";
        if (row.RepeatFrom != null && row.RepeatIndex == null)
            return $"repeat_from '{row.RepeatFrom}' 不是本技能的节点（节点：{string.Join(" / ", row.Nodes.ConvertAll(n => n.Name))}）";
        foreach (var st in AllSteps(row))
        {
            if (st.Do == "telegraph" && CheckTelegraph(st) is { } bad) return bad;
            if (st.Do == "camera_shake")
            {
                if (st.Str.TryGetValue("for", out var sf) && sf != ForNear) return $"怪物技能的 camera_shake 的 for 只能是 near（离施放的怪物 range 米内的本机英雄震屏），实际 '{sf}'";
                if (ShakeRange(st) <= 0) return "camera_shake 的 range 必须大于 0";
            }
            if (st.Do == "monster_anim")
            {
                var trig = st.Str.TryGetValue("trigger", out var tg) ? tg : null;
                var state = st.Str.TryGetValue("state", out var ss) ? ss : null;
                if (string.IsNullOrEmpty(trig) == string.IsNullOrEmpty(state)) return "monster_anim 要写 trigger 或 state 之一";
                if (Num(st, "fade", 0) < 0) return "monster_anim 的 fade 不能小于 0";
            }
        }

        return null;
    }

    /// <summary>英雄技能（含武器技能）不能用怪物专用的节点与步骤；null 表示没问题。</summary>
    public static string CheckHeroRow(SkillRow row)
    {
        foreach (var n in row.Nodes)
            if (Array.IndexOf(MonsterNodeKinds, n.Kind) >= 0) return $"节点 {n.Index} 的种类 '{n.Kind}' 只能用于 host=\"monster\" 的技能";
        foreach (var st in AllSteps(row))
            if (Array.IndexOf(MonsterSteps, st.Do) >= 0) return $"表现步骤 '{st.Do}' 只能用于 host=\"monster\" 的技能";
        return null;
    }

    static IEnumerable<SkillStep> AllSteps(SkillRow row)
    {
        foreach (var list in row.Show.Values)
        foreach (var st in list)
            yield return st;
        foreach (var n in row.Nodes)
        foreach (var list in n.Show.Values)
        foreach (var st in list)
            yield return st;
    }
}

/// <summary>预警圈的网格：Verts 是填充网格的顶点（相对原点，水平面），Tris 三个一组；Outline 是闭合轮廓（首尾同点）。</summary>
public sealed class TelegraphShape
{
    public readonly List<(double X, double Z)> Verts = new();
    public readonly List<int> Tris = new();
    public readonly List<(double X, double Z)> Outline = new();
}

/// <summary>
///     预警圈的几何。circle：以原点为圆心、半径 radius；sector：顶点在原点、半径 radius、全角 angle、朝 facing；
///     rect：从原点沿 facing 向前铺开长 length、宽 width（原点在近端边的中点，适合冲撞 / 直线弹）。facing 弧度绕 y，0 = +z（与 SkillMath.SectorOutline 同一约定）。
/// </summary>
public static class TelegraphGeom
{
    static (double X, double Z) Polar(double a, double r) => (Math.Sin(a) * r, Math.Cos(a) * r);

    /// <summary>局部 (x 右, z 前) 按朝向转到水平面：前 = (sin f, cos f)，右 = (cos f, -sin f)。</summary>
    public static (double X, double Z) Rotate(double x, double z, double facing)
    {
        double s = Math.Sin(facing), c = Math.Cos(facing);
        return (x * c + z * s, -x * s + z * c);
    }

    public static TelegraphShape Build(string shape, double radius, double angleDeg, double length, double width, double facing, int segments = 32)
    {
        var g = new TelegraphShape();
        segments = Math.Max(3, segments);
        switch (shape)
        {
            case "rect":
            {
                var hw = Math.Max(0, width) / 2;
                var len = Math.Max(0, length);
                var corners = new[] { Rotate(-hw, 0, facing), Rotate(hw, 0, facing), Rotate(hw, len, facing), Rotate(-hw, len, facing) };
                g.Verts.AddRange(corners);
                g.Tris.AddRange(new[] { 0, 2, 1, 0, 3, 2 });
                g.Outline.AddRange(corners);
                g.Outline.Add(corners[0]);
                return g;
            }
            case "sector" when angleDeg < 359.9:
            {
                var half = Math.Max(0, angleDeg) * Math.PI / 360.0;
                g.Verts.Add((0, 0));
                for (var k = 0; k <= segments; k++) g.Verts.Add(Polar(facing - half + 2 * half * k / segments, radius));
                for (var k = 1; k <= segments; k++) g.Tris.AddRange(new[] { 0, k + 1, k });
                g.Outline.AddRange(g.Verts);
                g.Outline.Add((0, 0));
                return g;
            }
            default:     // circle（以及满 360° 的扇形）
            {
                g.Verts.Add((0, 0));
                for (var k = 0; k <= segments; k++) g.Verts.Add(Polar(2 * Math.PI * k / segments, radius));
                for (var k = 1; k <= segments; k++) g.Tris.AddRange(new[] { 0, k + 1, k });
                for (var k = 1; k < g.Verts.Count; k++) g.Outline.Add(g.Verts[k]);
                return g;
            }
        }
    }

    /// <summary>点 (px, pz)（相对原点）是否在这个形状里（与 Build 同一定义）。</summary>
    public static bool Contains(string shape, double radius, double angleDeg, double length, double width, double facing, double px, double pz, double eps = 1e-6)
    {
        if (shape == "rect")
        {
            // 逆转回局部：右 = (cos f, -sin f)，前 = (sin f, cos f)
            double s = Math.Sin(facing), c = Math.Cos(facing);
            var lx = px * c - pz * s;
            var lz = px * s + pz * c;
            return Math.Abs(lx) <= width / 2 + eps && lz >= -eps && lz <= length + eps;
        }

        var d = Math.Sqrt(px * px + pz * pz);
        if (d > radius + eps) return false;
        if (shape != "sector" || angleDeg >= 359.9 || d < eps) return true;
        var a = Math.Atan2(px, pz) - facing;
        while (a > Math.PI) a -= 2 * Math.PI;
        while (a < -Math.PI) a += 2 * Math.PI;
        return Math.Abs(a) <= angleDeg * Math.PI / 360.0 + eps;
    }
}

/// <summary>monsterdata.FightType 的档位位（ServerDefine.FightType）。</summary>
public static class MonsterFlags
{
    public const int Monster = 0x8000000, TierMask = 0xF000, Normal = 0x1000, Elite = 0x2000, Boss = 0x4000;

    public static bool IsElite(int fightType) => (fightType & TierMask) == Elite;

    /// <summary>
    ///     档位位换成 tier 的（normal / elite / boss），分类位保留、怪物位总是带上；null 不改。与逻辑层 _monster._tier_bits 同规则
    ///     （tier 写了就是那一档：0.10.0 以前 elite=false 在客户端只把精英改回普通、首领不动，逻辑层却总是设普通位，两层不一致，统一成逻辑层的规则）。
    /// </summary>
    public static int ApplyTier(int fightType, string tier) => tier switch
    {
        null => fightType,
        "normal" => (fightType & ~TierMask) | Normal | Monster,
        "elite" => (fightType & ~TierMask) | Elite | Monster,
        "boss" => (fightType & ~TierMask) | Boss | Monster,
        _ => throw new ArgumentException($"未知档位 {tier}（扫描时 MonsterKind.Check 已核对）"),
    };
}
