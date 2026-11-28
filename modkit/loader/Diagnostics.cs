// 诊断：客户端按 ID 查表时，如果查的是 mod 的 ID 而结果为空，记一条日志（每个"方法+ID"只记一次）。
// 用来回答"客户端还有哪张表不认识这个 mod 内容"，不改变游戏行为。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using HarmonyLib;

namespace GFMod.Loader;

static class Diagnostics
{
    static readonly HashSet<string> Seen = new();
    static HashSet<int> modIds = new();

    public static void Install(Harmony harmony)
    {
        modIds = Plugin.Scan.Mods.SelectMany(m => m.Weapons).Select(w => w.Sid)
                       .Concat(Plugin.Scan.Mods.SelectMany(m => m.Attacks).Select(a => a.Sid))
                       .Concat(Plugin.Scan.Mods.SelectMany(m => m.Monsters).SelectMany(m => new[] { m.Sid, m.DataSid }))
                       .Concat(Plugin.Scan.Mods.SelectMany(m => m.Levels).Select(l => l.Id)).ToHashSet();
        var postfix = new HarmonyMethod(typeof(Diagnostics).GetMethod(nameof(LookupPostfix), BindingFlags.Static | BindingFlags.NonPublic));
        int patched = 0, failed = 0;

        foreach (var type in typeof(DataHelper.ItemData).Assembly.GetTypes())
        {
            if (type.Namespace != "DataHelper" || type.IsGenericType || type.IsNested) continue;
            foreach (var method in type.GetMethods(BindingFlags.Public | BindingFlags.Instance | BindingFlags.Static | BindingFlags.DeclaredOnly))
            {
                var ps = method.GetParameters();
                if (!method.Name.StartsWith("Get") || method.IsGenericMethod || method.ReturnType.IsValueType ||
                    method.ReturnType == typeof(void) || ps.Length == 0 || ps[0].ParameterType != typeof(int)) continue;
                try
                {
                    harmony.Patch(method, postfix: postfix);
                    patched++;
                }
                catch
                {
                    failed++;
                }
            }
        }

        Plugin.L.LogInfo($"诊断：监视 {patched} 个按 ID 查表的方法（{failed} 个无法监视）");
    }

    static void LookupPostfix(MethodBase __originalMethod, object __result, int __0)
    {
        if (__result != null || !modIds.Contains(__0)) return;
        var key = __originalMethod.DeclaringType?.Name + "." + __originalMethod.Name + "(" + __0 + ")";
        if (Seen.Add(key)) Plugin.L.LogWarning($"客户端查不到 mod 内容: {key} 返回空");
    }
}

[HarmonyPatch(typeof(OCDrop.OCDropBase), nameof(OCDrop.OCDropBase.OnStartThrow))]
static class DropThrowProbe
{
    static void Prefix(OCDrop.OCDropBase __instance)
    {
        try
        {
            var o = __instance;
            Plugin.L.LogInfo($"掉落物 OnStartThrow: 类型 {o.GetIl2CppType().Name} firstSID={o.DropFirstItemSID} dropType={o.DropType} " +
                             $"rigid={(o.RigidbodyCom != null)} collider={(o.ColliderCom != null)} animator={(o.m_dropAnimator != null)} " +
                             $"weaponInfo={(o.WeaponInfo != null)} firstItem={(o.firstItemProp != null)} items={(o.itemList == null ? -1 : o.itemList.Count)} " +
                             $"trail={(o.m_dropTrailTrans != null)} range={(o.m_dropRangeTrans != null)}");
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"掉落物探测失败: {e.Message}");
        }
    }
}
