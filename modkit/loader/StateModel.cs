// 从零定义的状态（@state）的纯数据部分：client.json 的 states 项、跨 mod 校验、statedata 行要填的值。
// 不引用 Unity / 游戏类型，loader.tests 直接编译。行的注入与图标见 StateTables.cs；依据见 docs/passive_and_state.md「客户端」。
using System;
using System.Collections.Generic;
using System.Text.Json;

namespace GFMod.Loader;

public sealed class StateRow
{
    public const int SidMin = 50000, SidMax = 65535;     // 状态号在网络里是 2 字节（dn_cl_state_net.py:21）；游戏自己用到 45225（SDK STATE_SID_RANGE、运行时 _state 同值）
    public const int IconBase = 9_400_000;               // ModIcons 的键：IconBase + 状态号

    public int Sid;
    public Dictionary<string, string> Name = new();
    public Dictionary<string, string> Desc = new();
    public string Icon;                  // mod 目录内的 PNG（null：没有图标——HUD / 血条都不显示）
    public string Kind = "buff";         // buff / debuff / special
    public bool Show = true;             // 逻辑层 m_IsShow：false 时状态根本不下发
    public int MaxStacks = 1;
    public string Effect;                // 状态期间挂在角色身上的现成特效预制体路径（statedata.EffectPath，OCState.AddStateEff 按它挂）；null = 不挂
    public int Weight;                   // HUD 排序（statedata.Weights）
    public string ModDir;

    public static StateRow Read(JsonElement s, string modDir)
    {
        var row = new StateRow
        {
            Sid = s.GetProperty("sid").GetInt32(),
            Icon = s.TryGetProperty("icon", out var ic) && ic.ValueKind == JsonValueKind.String ? ic.GetString() : null,
            Kind = s.TryGetProperty("kind", out var k) && k.ValueKind == JsonValueKind.String ? k.GetString() : "buff",
            Show = !s.TryGetProperty("show", out var sh) || sh.ValueKind != JsonValueKind.False,
            MaxStacks = s.TryGetProperty("max_stacks", out var ms) && ms.ValueKind == JsonValueKind.Number ? ms.GetInt32() : 1,
            Effect = s.TryGetProperty("effect", out var ef) && ef.ValueKind == JsonValueKind.String ? ef.GetString() : null,
            Weight = s.TryGetProperty("weight", out var w) && w.ValueKind == JsonValueKind.Number ? w.GetInt32() : 0,
            ModDir = modDir
        };
        if (s.TryGetProperty("name", out var n) && n.ValueKind == JsonValueKind.Object)
            foreach (var kv in n.EnumerateObject()) row.Name[kv.Name] = kv.Value.GetString();
        if (s.TryGetProperty("desc", out var d) && d.ValueKind == JsonValueKind.Object)
            foreach (var kv in d.EnumerateObject()) row.Desc[kv.Name] = kv.Value.GetString();
        return row;
    }

    /// <summary>statedata.JudgeType：HUD 按它放进增益行（HELP）/ 减益行（ABNORMAL）；SPECIAL 不进 HUD（除非在游戏自己的特殊表里）。</summary>
    public string JudgeType => Kind == "debuff" ? "STATE_CLS_ABNORMAL" : Kind == "special" ? "STATE_CLS_SPECIAL" : "STATE_CLS_HELP";

    public static int IconKey(int sid) => IconBase + sid;

    /// <summary>statedata.IconPath：有图标时是带 ModIcons 标记的路径（LoadSubSpriteInAtlas 前缀据此交出 mod 的 PNG），没有时空串（界面跳过）。</summary>
    public string IconPath => Icon == null ? "" : "Res/Atlas/State/State/gfmodicn_" + IconKey(Sid) + "_0";

    /// <summary>按当前语言取文本：当前语言 &gt; SimpleCN &gt; default &gt; 任一；都没有时 fallback。</summary>
    public static string Pick(Dictionary<string, string> texts, string lang, string fallback)
    {
        if (texts == null || texts.Count == 0) return fallback;
        if (lang != null && texts.TryGetValue(lang, out var v) && v != null) return v;
        if (texts.TryGetValue("SimpleCN", out v) && v != null) return v;
        if (texts.TryGetValue("default", out v) && v != null) return v;
        foreach (var x in texts.Values)
            if (x != null) return x;
        return fallback;
    }

    /// <summary>一组 mod 的状态：号段、kind、层数上限、跨 mod 重号。返回第一个错误，没有返回 null。</summary>
    public static string Validate(List<ModInfo> mods)
    {
        var owner = new Dictionary<int, string>();
        foreach (var mod in mods)
        foreach (var row in mod.States)
        {
            if (row.Sid < SidMin || row.Sid > SidMax) return $"mod '{mod.Id}' 的状态号 {row.Sid} 不在 {SidMin}-{SidMax} 内";
            if (row.Kind != "buff" && row.Kind != "debuff" && row.Kind != "special") return $"mod '{mod.Id}' 的状态 {row.Sid}: kind 必须是 buff / debuff / special";
            if (row.MaxStacks < 1 || row.MaxStacks > 999) return $"mod '{mod.Id}' 的状态 {row.Sid}: max_stacks 必须在 1-999 内";
            if (owner.TryGetValue(row.Sid, out var other)) return $"状态号 {row.Sid} 冲突: '{other}' 与 '{mod.Id}'";
            owner[row.Sid] = mod.Id;
        }

        return null;
    }
}
