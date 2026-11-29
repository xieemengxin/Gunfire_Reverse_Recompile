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

    public static void Clear() => Values.Clear();
}
