// 觉醒（@awaken）与英雄等级被动（@grade）在客户端的一半：按本地英雄当前的觉醒等级与等级被动，用 client.json 的修正表算出当前修正
// （AwakenMath.Totals，与逻辑层 _skillspec.mod_totals 同一公式）；节点参数经 SkillMath.ValueMine 生效、技能级参数直接改技能行（AwakenMods.ApplyRows）。
// 觉醒等级不另建同步通道：游戏自己把等级发给所有玩家（GS2CAddTalent -> Talent.TalentManager.AddTalent），这里读 TalentManager.GetPlayerTalent(本地英雄, sid).BaseGrade，
// 在 AddTalent / DelTalent / ClearAll 之后重算。等级被动：mod 英雄始终满级，本局英雄是从零英雄时它的全部 @grade 都算 1 级。
// 诊断：GFDIAG awaken …
using System;
using System.Collections.Generic;
using HarmonyLib;

namespace GFMod.Loader;

static class AwakenState
{
    static List<AwakenRow> rows;
    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);
    static string lastSig = "";

    static void Diag(string key, string text, int max = 6)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage("GFDIAG awaken " + text);
    }

    public static List<AwakenRow> Rows
    {
        get
        {
            if (rows != null) return rows;
            rows = new List<AwakenRow>();
            if (Plugin.Active)
                foreach (var mod in Plugin.Scan.Mods)
                    rows.AddRange(mod.Awakens);
            return rows;
        }
    }

    public static AwakenRow Row(int sid)
    {
        foreach (var r in Rows)
            if (r.Sid == sid) return r;
        return null;
    }

    /// <summary>本地英雄这个觉醒的等级（Talent.TalentManager，游戏自己维护）；没有为 0。</summary>
    public static int Level(int sid)
    {
        try
        {
            var o = Talent.TalentManager.GetPlayerTalent(HeroCtrlMgr.HeroID, sid);
            return o?.BaseGrade ?? 0;
        }
        catch
        {
            return 0;
        }
    }

    public static void Recompute(string why)
    {
        try
        {
            var entries = new List<(AwakenRow, int)>();
            var sig = new List<string>();
            var hero = HeroWar.Active;
            foreach (var r in Rows)
            {
                if (hero == null || r.Hero != hero.Sid) continue;
                var lvl = Level(r.Sid);
                if (lvl <= 0) continue;
                entries.Add((r, lvl));
                sig.Add($"{r.Sid}:{lvl}");
            }

            if (hero != null)
                foreach (var g in hero.Grades)
                {
                    entries.Add((g, 1));
                    sig.Add($"g{g.GradeLevel}:{g.Sid}");
                }

            AwakenMods.Current = AwakenMath.Totals(entries);
            AwakenMods.ApplyRows(ModSkills.Rows.Values);
            var s = string.Join(",", sig);
            if (s == lastSig) return;
            lastSig = s;
            var parts = new List<string>();
            foreach (var kv in AwakenMods.Current) parts.Add($"{kv.Key.Skill}:{kv.Key.Param}=x{kv.Value.Mul:0.###}{kv.Value.Add:+0.###;-0.###;+0}");
            Diag("mods-" + s, $"levels [{s}] why={why} mods {string.Join(" ", parts)}", 30);
        }
        catch (Exception e)
        {
            SkillDiag.Error("awaken recompute", e);
        }
    }
}

[HarmonyPatch(typeof(Talent.TalentManager), nameof(Talent.TalentManager.AddTalent))]
static class AwakenAddPatch
{
    static void Postfix(int pid)
    {
        if (Plugin.Active && pid == HeroCtrlMgr.HeroID) AwakenState.Recompute("add");
    }
}

[HarmonyPatch(typeof(Talent.TalentManager), nameof(Talent.TalentManager.DelTalent))]
static class AwakenDelPatch
{
    static void Postfix(int pid)
    {
        if (Plugin.Active && pid == HeroCtrlMgr.HeroID) AwakenState.Recompute("del");
    }
}

[HarmonyPatch(typeof(Talent.TalentManager), nameof(Talent.TalentManager.ClearAll))]
static class AwakenClearPatch
{
    static void Postfix()
    {
        if (Plugin.Active) AwakenState.Recompute("clear");
    }
}
