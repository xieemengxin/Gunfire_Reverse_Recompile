// 觉醒（@awaken）的纯数据部分：client.json 的 awakens 项与参数修正的公式（与 _skillspec.mod_totals / mod_value 同一套规则）。
// 不引用 Unity / 游戏类型，loader.tests 直接编译。见 docs/hero_from_scratch.md「觉醒」。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

namespace GFMod.Loader;

public sealed class AwakenMod
{
    public string Target;            // "skill" / "resource"
    public int Skill;                // Target == skill：技能 SID
    public string Resource;          // Target == resource：资源 id
    public string Param;             // "节点名.参数" / cooldown / charges / interval / charge_time / hold_move_scale / aim.<参数> / gain
    public double[] Add = Array.Empty<double>();
    public double[] Mul = Array.Empty<double>();
    public bool Int;
    public double Min, Max;
}

public sealed class AwakenRow
{
    public int Sid;
    public int Hero;
    public Dictionary<string, string> Name = new();
    public Dictionary<string, List<string>> Desc = new();   // 语言 -> 每级一条说明
    public string Icon;                                      // mod 目录内的 PNG；null 表示用英雄的觉醒树图标
    public int MaxLevel = 1;
    public int Weight;
    public int Tree = 1;
    public int GradeLevel;                                   // 英雄等级被动（@grade）：第几级；觉醒为 0
    public List<AwakenMod> Mods = new();
    public string ModDir;

    public static AwakenRow Read(JsonElement a, string modDir)
    {
        var row = new AwakenRow
        {
            Sid = a.GetProperty("sid").GetInt32(),
            Hero = a.TryGetProperty("hero", out var hr) && hr.ValueKind == JsonValueKind.Number ? hr.GetInt32() : 0,
            GradeLevel = a.TryGetProperty("level", out var gl) && gl.ValueKind == JsonValueKind.Number ? gl.GetInt32() : 0,
            MaxLevel = a.TryGetProperty("max_level", out var ml) && ml.ValueKind == JsonValueKind.Number ? ml.GetInt32() : 1,
            Weight = a.TryGetProperty("weight", out var w) && w.ValueKind == JsonValueKind.Number ? w.GetInt32() : 0,
            Tree = a.TryGetProperty("tree", out var t) && t.ValueKind == JsonValueKind.Number ? t.GetInt32() : 1,
            Icon = a.TryGetProperty("icon", out var ic) && ic.ValueKind == JsonValueKind.String ? ic.GetString() : null,
            ModDir = modDir
        };
        if (a.TryGetProperty("name", out var n) && n.ValueKind == JsonValueKind.Object)
            foreach (var kv in n.EnumerateObject()) row.Name[kv.Name] = kv.Value.GetString();
        if (a.TryGetProperty("desc", out var d) && d.ValueKind == JsonValueKind.Object)
            foreach (var kv in d.EnumerateObject())
                row.Desc[kv.Name] = kv.Value.ValueKind == JsonValueKind.Array
                    ? kv.Value.EnumerateArray().Select(x => x.GetString()).ToList()
                    : Enumerable.Repeat(kv.Value.GetString(), row.MaxLevel).ToList();
        if (a.TryGetProperty("mods", out var ms) && ms.ValueKind == JsonValueKind.Array)
            foreach (var m in ms.EnumerateArray())
            {
                var mod = new AwakenMod
                {
                    Target = m.GetProperty("target").GetString(),
                    Param = m.GetProperty("param").GetString(),
                    Add = m.GetProperty("add").EnumerateArray().Select(x => x.GetDouble()).ToArray(),
                    Mul = m.GetProperty("mul").EnumerateArray().Select(x => x.GetDouble()).ToArray(),
                    Int = m.GetProperty("type").GetString() == "int",
                    Min = m.GetProperty("min").GetDouble(),
                    Max = m.GetProperty("max").GetDouble()
                };
                if (mod.Target == "skill") mod.Skill = m.GetProperty("id").GetInt32();
                else mod.Resource = m.GetProperty("id").GetString();
                row.Mods.Add(mod);
            }

        return row;
    }
}

/// <summary>某个参数的修正总量（同一参数的多条修正：mul 连乘、add 相加）。</summary>
public sealed class ModTotal
{
    public double Add;
    public double Mul = 1;
    public bool Int;
    public double Min, Max;
}

public static class AwakenMath
{
    public const int MaxLevel = 3;                          // _skillspec.AWAKEN_MAX_LEVEL（只能是 1 或 3）
    public const int SidMin = Spec.Ranges.PassiveMin, SidMax = Spec.Ranges.PassiveMax;        // @awaken / @grade / @passive 共用的被动号段

    /// <summary>
    ///     从零英雄每级的客户端行号：herogradepfdata 的占位键（没声明 @grade 的级）与 sublimedata 的行（英雄专属升华那一格）同式（表不同）。
    ///     个位 = 等级：选人界面 / 背包天赋页 / 成长面板按 sublimedata 键 % 10 定格子（PCCharaterPanel_Logic.SetLevelAni 的 levelIconDict[键 % 10]）。
    /// </summary>
    public const int GradeRowBase = 9_000_000;

    public static int GradeRowId(int heroSid, int grade) => GradeRowBase + heroSid * 10 + grade;

    /// <summary>当前等级下各技能参数的修正总量：键 (技能 SID, 参数)。等级 &lt;= 0 的觉醒不算。</summary>
    public static Dictionary<(int Skill, string Param), ModTotal> Totals(IEnumerable<AwakenRow> rows, Func<int, int> levelOf)
        => Totals(rows.Select(r => (r, levelOf(r.Sid))));

    /// <summary>(觉醒或等级被动, 当前等级) 的列表 -&gt; 修正总量。</summary>
    public static Dictionary<(int Skill, string Param), ModTotal> Totals(IEnumerable<(AwakenRow Row, int Level)> entries)
    {
        var out_ = new Dictionary<(int, string), ModTotal>();
        foreach (var (row, lvl) in entries)
        {
            if (lvl <= 0) continue;
            foreach (var m in row.Mods)
            {
                if (m.Target != "skill") continue;
                var k = Math.Min(lvl, m.Add.Length) - 1;
                if (k < 0) continue;
                if (!out_.TryGetValue((m.Skill, m.Param), out var t))
                    out_[(m.Skill, m.Param)] = t = new ModTotal { Int = m.Int, Min = m.Min, Max = m.Max };
                t.Add += m.Add[k];
                t.Mul *= m.Mul[k];
            }
        }

        return out_;
    }

    /// <summary>基础值 × mul + add，夹到范围，整数参数四舍六入五成双（与 Python round 相同）。</summary>
    public static double Value(double baseValue, ModTotal t)
    {
        if (t == null) return baseValue;
        var v = baseValue * t.Mul + t.Add;
        if (v < t.Min) v = t.Min;
        if (v > t.Max) v = t.Max;
        return t.Int ? Math.Round(v, MidpointRounding.ToEven) : v;
    }
}

/// <summary>
///     本地英雄当前生效的觉醒 / 等级被动修正（客户端一侧）。节点参数在施放时经 SkillMath.ValueMine 取（只对自己放的技能）；
///     技能级参数（冷却、充能、蓄力时间、按住减速、落点指示器）直接改技能行上的值（基础值另存，修正变化时从基础值重算）。
/// </summary>
public static class AwakenMods
{
    public static Dictionary<(int Skill, string Param), ModTotal> Current = new();

    sealed class RowBase
    {
        public double Cooldown, ChargeTime, HoldMoveScale;
        public int Charges;
        public double MaxRange, Radius, Angle, Tap, TapTime, Inner, Near, MoveScale;
    }

    static readonly Dictionary<int, RowBase> bases = new();

    static ModTotal T(int sid, string param) => Current.TryGetValue((sid, param), out var t) ? t : null;

    public static double Adjust(int skill, string param, double v) => Current.Count == 0 ? v : AwakenMath.Value(v, T(skill, param));

    /// <summary>按当前修正重算技能行上的技能级参数（没有修正的参数回到基础值）。</summary>
    public static void ApplyRows(IEnumerable<SkillRow> rows)
    {
        foreach (var row in rows)
        {
            if (!bases.TryGetValue(row.Sid, out var b))
            {
                b = new RowBase { Cooldown = row.Cooldown, ChargeTime = row.ChargeTime, HoldMoveScale = row.HoldMoveScale, Charges = row.Charges };
                if (row.Aim != null)
                {
                    b.MaxRange = row.Aim.MaxRange; b.Radius = row.Aim.Radius; b.Angle = row.Aim.Angle; b.Tap = row.Aim.Tap;
                    b.TapTime = row.Aim.TapTime; b.Inner = row.Aim.Inner; b.Near = row.Aim.Near; b.MoveScale = row.Aim.MoveScale;
                }

                bases[row.Sid] = b;
            }

            var s = row.Sid;
            row.Cooldown = AwakenMath.Value(b.Cooldown, T(s, "cooldown"));
            row.ChargeTime = AwakenMath.Value(b.ChargeTime, T(s, "charge_time"));
            row.HoldMoveScale = AwakenMath.Value(b.HoldMoveScale, T(s, "hold_move_scale"));
            row.Charges = (int)AwakenMath.Value(b.Charges, T(s, "charges"));
            if (row.Aim == null) continue;
            row.Aim.MaxRange = AwakenMath.Value(b.MaxRange, T(s, "aim.max_range"));
            row.Aim.Radius = AwakenMath.Value(b.Radius, T(s, "aim.radius"));
            row.Aim.Angle = AwakenMath.Value(b.Angle, T(s, "aim.angle"));
            row.Aim.Tap = AwakenMath.Value(b.Tap, T(s, "aim.tap"));
            row.Aim.TapTime = AwakenMath.Value(b.TapTime, T(s, "aim.tap_time"));
            row.Aim.Inner = AwakenMath.Value(b.Inner, T(s, "aim.inner"));
            row.Aim.Near = AwakenMath.Value(b.Near, T(s, "aim.near"));
            row.Aim.MoveScale = AwakenMath.Value(b.MoveScale, T(s, "aim.move_scale"));
        }
    }
}
