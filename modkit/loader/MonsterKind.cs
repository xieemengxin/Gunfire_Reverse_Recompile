// mod 怪物自己的种类号（DataSID = sid，加载器 0.10.0）在客户端的一侧：monsterdata 行的 DataSID、档位位、破绽两项，以及 monsterflawdata[种类号] 的行。
// 纯逻辑（读 client.json、核对、算字段值），loader.tests 直接编译；写表在 ClientTables（InjectMonsterData / InjectMonsterFlaw）。
// 依据（调研 docs/research/monster_own_kind.md 3.1）：客户端读种类号的只有 MonsterInfoData.GetFlawData（旧版 IDA 0x1809f9ed0，当前版按名字对到 0x18083cb30）——
// 遍历 monsterdata 行，用 row.DataSID 去 monsterflawdata.TryGetValue，命中才把 KillLineUpLimit / ImmuneKill 抄到行上（OCMonster 构造时再抄到对象上，旧版 0x180800114-0x180800121）。
// 两项与逻辑层同一份声明：逻辑层 g_MonsterFlaw[种类号] 的 FLAW_MAXKILLLINE 与免处决名单（运行时 _monsterkind；原版 182 行两层逐项相等，调研 1.2）。
using System;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>client.json monsters[].flaw：声明了破绽时客户端 monsterflawdata 行的两项（SDK 按档位缺省算好）。</summary>
public sealed class MonsterFlawRow
{
    public int MaxKillLine;        // monsterflawdata.KillLineUpLimit（万分比）
    public bool ExecuteImmune;     // monsterflawdata.ImmuneKill（1 / 0）
}

public static class MonsterKind
{
    /// <summary>档位：client.json 的 tier（0.10.0 起）；0.10.0 以前的产物只有 elite（true = 精英、false = 普通），按同一含义读。都没有为 null（不改克隆来的行的档位）。</summary>
    public static string ReadTier(JsonElement m, string path)
    {
        if (m.TryGetProperty("tier", out var t) && t.ValueKind != JsonValueKind.Null)
            return t.ValueKind == JsonValueKind.String ? t.GetString() : throw new InvalidDataException($"client.json {path}.tier 必须是字符串");
        if (m.TryGetProperty("elite", out var el) && el.ValueKind is JsonValueKind.True or JsonValueKind.False)
            return el.ValueKind == JsonValueKind.True ? "elite" : "normal";
        return null;
    }

    /// <summary>monsters[].flaw：null 或没写 = 不登记破绽。</summary>
    public static MonsterFlawRow ReadFlaw(JsonElement m, string path)
    {
        if (!m.TryGetProperty("flaw", out var f) || f.ValueKind == JsonValueKind.Null) return null;
        if (f.ValueKind != JsonValueKind.Object) throw new InvalidDataException($"client.json {path}.flaw 必须是对象");
        var immune = ModScanner.Req(f, "execute_immune", path + ".flaw");
        if (immune.ValueKind is not (JsonValueKind.True or JsonValueKind.False)) throw new InvalidDataException($"client.json {path}.flaw.execute_immune 必须是 true / false");
        return new MonsterFlawRow { MaxKillLine = ModScanner.ReqInt(f, "max_kill_line", path + ".flaw"), ExecuteImmune = immune.ValueKind == JsonValueKind.True };
    }

    /// <summary>扫描时的核对（入口校验，之后信任）：种类号必须就是 sid、档位名认识、斩杀线上限是万分比。返回错误说明（不带 mod 名），没问题为 null。</summary>
    public static string Check(MonsterRow m)
    {
        if (m.DataSid is int ds && ds != m.Sid) return $"的种类号 data_sid 应为 {m.Sid}（种类号就是 sid），client.json 里是 {ds}";
        if (m.Tier != null && !Spec.MonsterKind.Tiers.Contains(m.Tier)) return $"的 tier '{m.Tier}' 不认识（{string.Join(" / ", Spec.MonsterKind.Tiers)}）";
        if (m.Flaw != null && (m.Flaw.MaxKillLine < 0 || m.Flaw.MaxKillLine > Spec.MonsterKind.RatioMax))
            return $"的 flaw.max_kill_line 必须是 0–{Spec.MonsterKind.RatioMax} 的万分比，client.json 里是 {m.Flaw.MaxKillLine}";
        return null;
    }

    /// <summary>
    ///     monsterdata 行与 monsterflawdata 行的 KillLineUpLimit / ImmuneKill：没声明破绽是 0 / 0（与逻辑层不登记破绽一致；克隆来的骨架 / base 行上
    ///     可能已有 GetFlawData 按原版种类抄过去的值，不能沿用），声明了是声明的值。
    /// </summary>
    public static (int KillLineUpLimit, int ImmuneKill) FlawFields(MonsterFlawRow f) => f == null ? (0, 0) : (f.MaxKillLine, f.ExecuteImmune ? 1 : 0);
}
