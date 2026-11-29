// 客户端的技能注册：每个技能 SID 在 CSkillLoad 的几张静态字典里各有一个委托（建节点、结束、打断、缓存索引）。
// 派生技能沿用 base 的委托——往字典里加一项，让新 SID 指向 base 的那个委托。
using System;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes;
using SkillBolt;

namespace GFMod.Loader;

static class ClientSkills
{
    static bool done;

    /// <summary>幂等。字典是静态的，加一次就一直在；但要等游戏自己填完（CSkillLoad.Init）之后才有 base 的项。</summary>
    public static void Alias(string when)
    {
        if (done || !Plugin.Active) return;
        try
        {
            int added = 0, missing = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var a in mod.Attacks)
            {
                var hit = Copy(CSkillLoad.m_SkillAction, a.Sid, a.Base);
                if (!hit)
                {
                    missing++;
                    continue;
                }

                Copy(CSkillLoad.m_SkillEnd, a.Sid, a.Base);
                Copy(CSkillLoad.m_SkillHalt, a.Sid, a.Base);
                Copy(CSkillLoad.m_SkillCacheIndex, a.Sid, a.Base);
                if (CSkillLoad.m_SkillDelegate != null && CSkillLoad.m_SkillDelegate.ContainsKey(a.Base))
                    CSkillLoad.m_SkillDelegate[a.Sid] = CSkillLoad.m_SkillDelegate[a.Base];
                added++;
            }

            if (added == 0 && missing > 0)
            {
                // 一个 base 的委托都没有：游戏还没初始化到这一步，下次再试
                Plugin.L.LogInfo($"客户端技能注册（{when}）：{missing} 个 base 尚未就绪，稍后重试");
                return;
            }

            // 有的 base 没有客户端委托（被动、纯逻辑层的技能等），它们的派生没有客户端动作可别名，不是错误
            if (missing > 0) Plugin.L.LogInfo($"客户端技能注册（{when}）：{missing} 个 base 没有客户端委托（纯逻辑层技能），跳过");

            done = true;
            if (added > 0) Plugin.L.LogMessage($"客户端技能注册（{when}）：{added} 个派生技能已指向各自的 base");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"客户端技能注册失败（{when}）: {e}");
        }
    }

    static bool Copy<T>(Il2CppSystem.Collections.Generic.Dictionary<int, T> table, int sid, int from) where T : Il2CppObjectBase
    {
        if (table == null || !table.ContainsKey(from)) return false;
        if (!table.ContainsKey(sid)) table[sid] = table[from];
        return true;
    }
}

[HarmonyPatch(typeof(CSkillLoad), nameof(CSkillLoad.Init))]
static class SkillLoadInitPatch
{
    static void Postfix() => ClientSkills.Alias("CSkillLoad.Init");
}

[HarmonyPatch(typeof(CSkillLoad), nameof(CSkillLoad.DoAction))]
static class SkillLoadDoActionPatch
{
    // Init 的时机如果早于插件加载，就在第一次用技能之前补上
    static void Prefix() => ClientSkills.Alias("DoAction");
}
