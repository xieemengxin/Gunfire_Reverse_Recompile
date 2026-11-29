// 资源条（@resource）在客户端的一半：逻辑层权威计数，经 "gfmod:res:<id>:<值>:<上限>" 广播（与击飞、形态同一条通道）；这里记下本地英雄的值给技能栏画。
using System;
using System.Collections.Generic;

namespace GFMod.Loader;

static class ResourceState
{
    public static readonly Dictionary<string, (int Value, int Max)> Values = new(StringComparer.Ordinal);

    public static void OnSync(int obj, string id, int value, int max)
    {
        if (obj != HeroCtrlMgr.HeroID) return;
        Values.TryGetValue(id, out var old);
        Values[id] = (value, max);
        if (old.Value != value && (value == max || value == 0 || old.Max == 0))
            SkillDiag.Log($"res-{id}-{value}-{max}", $"res sync id={id} value={value}/{max}", 30);
    }

    public static (int Value, int Max) Get(string id) => id != null && Values.TryGetValue(id, out var v) ? v : (0, 0);

    static System.Collections.Generic.Dictionary<string, ResourceRow> rows;

    public static ResourceRow Row(string id)
    {
        if (rows == null)
        {
            rows = new Dictionary<string, ResourceRow>(StringComparer.Ordinal);
            if (Plugin.Active)
                foreach (var mod in Plugin.Scan.Mods)
                foreach (var r in mod.ResourceRows)
                    rows[r.Id] = r;
        }

        return id != null && rows.TryGetValue(id, out var row) ? row : null;
    }

    public static int TableMax(string id) => Row(id)?.Max ?? 0;

    /// <summary>这个英雄此刻要显示的资源：形态限定的只在该形态内显示。</summary>
    public static List<ResourceRow> Shown(HeroRow hero, string mode)
    {
        var list = new List<ResourceRow>();
        if (hero == null) return list;
        Row(null);
        foreach (var r in rows.Values)
        {
            if (r.OnlyInMode != null && r.OnlyInMode != mode) continue;
            if (r.OnlyInMode != null && !hero.Modes.Contains(r.OnlyInMode)) continue;
            if (r.OnlyInMode == null && !HeroUses(hero, r.Id)) continue;
            list.Add(r);
        }

        return list;
    }

    static bool HeroUses(HeroRow hero, string id)
    {
        foreach (var (_, sid) in hero.ExtraSkills)
            if (ModSkills.Find(sid)?.Cost.ContainsKey(id) == true) return true;
        foreach (var kv in hero.Keys)
            if (kv.Value.Skill is int s && ModSkills.Find(s)?.Cost.ContainsKey(id) == true) return true;
        foreach (var m in hero.Modes)
        {
            var mr = ModeState.Row(m);
            if (mr == null) continue;
            foreach (var kv in mr.Keys)
                if (kv.Value.Skill is int s && ModSkills.Find(s)?.Cost.ContainsKey(id) == true) return true;
        }

        return false;
    }

    public static void Clear() => Values.Clear();
}
