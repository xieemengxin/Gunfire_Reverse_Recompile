// 客户端有几张"按武器 ID 查"的附属表（命中特效、投掷物命中特效）。mod 武器在这些表里没有行，
// 这里在查表入口把 mod 武器的 ID 换成它声明沿用的那把武器的 ID（缺省是 base），不往表里加行。
using System.Collections.Generic;
using HarmonyLib;

namespace GFMod.Loader;

static class ClientAliases
{
    static Dictionary<int, int> effects;

    static Dictionary<int, int> Effects
    {
        get
        {
            if (effects != null) return effects;
            effects = new Dictionary<int, int>();
            if (Plugin.Active)
                foreach (var mod in Plugin.Scan.Mods)
                {
                    foreach (var w in mod.Weapons)
                        effects[w.Sid] = w.EffectsFrom != 0 ? w.EffectsFrom : w.Base;
                    foreach (var p in mod.Patches)
                        if (p.EffectsFrom != 0)
                            effects[p.Sid] = p.EffectsFrom;
                }
            return effects;
        }
    }

    public static void Redirect(ref int id)
    {
        if (Effects.TryGetValue(id, out var source)) id = source;
    }
}

[HarmonyPatch(typeof(DataHelper.CommonHitInfoData), nameof(DataHelper.CommonHitInfoData.GetComHitInfoData))]
static class CommonHitInfoPatch
{
    static void Prefix(ref int attid) => ClientAliases.Redirect(ref attid);
}

[HarmonyPatch(typeof(DataHelper.ThrowHitData), nameof(DataHelper.ThrowHitData.GetThrowHitData))]
static class ThrowHitPatch
{
    static void Prefix(ref int attid) => ClientAliases.Redirect(ref attid);
}
