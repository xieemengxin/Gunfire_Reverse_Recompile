// 从零定义的状态（@state）的客户端：statedata 每个 mod 状态一行、状态图标、诊断。
// * 行：TableData.statedata 三个取数入口（GetData / GetNormalData / GetPressData）的 Postfix 补行；StateData 单例只在 Init 时取一次表，
//   若补丁晚于它，DataHelper.StateData.GetStateData(sid) 的 Postfix 兜底（返回 null 且是 mod 状态时交出同一个行对象）。
// * 行内容（StateObject 构造、HUD PCWP_State_logic.AddStateView、血条 PCMonsterBloodBar.AddStateEff、OCState.AddStateEff 读的字段）：
//   字符串全部非 null（EffectPath / AnimatorType 用 "" 判断"没有"，null 会被当成有）、StateSignLst 非 null（HUD 直接遍历）、StateDescDic 非 null；
//   BehaviorID = 0（不跑行为树）、StateCountBehav = 0、Showable = 0（所有人都看得到）、JudgeType 按 kind（HELP 进增益行 / ABNORMAL 进减益行）。
// * 图标：IconPath = Res/Atlas/State/State/gfmodicn_<9400000+号>_0，经 LoadSubSpriteInAtlas 的前缀（Looks.AtlasPrefix -> ModIcons.For）交出 mod 的 PNG。
// * 缺行的后果（核对过）：不崩，只是不显示（StateObject 对 null 行容错；HUD 记一条 "StateData is Null" 后返回）。所以每个客户端都要装同一个 mod
//   （mod 指纹保证）才看得到图标；逻辑层效果不受影响。依据：docs/passive_and_state.md「客户端」。
// * 不给 StateManager 打补丁（实机出过：插件加载即崩）：给某个类型的方法打 Harmony 补丁会先跑这个类型的类初始化，
//   StateManager 的静态构造（StateManager$$.cctor 0x1810b6220）里 defaultObject = new StateObject(0, …)，StateObject 构造
//   （0x1810b6a99 / 0x1810b6ab0）取 Singleton<StateData>.Instance 再 GetStateData(0)——插件加载时表还没就绪，
//   首次取单例触发 TableDataManager.Init（autosynchdata / statedata 读表，DataMgr 未就绪，NRE），
//   GetStateData 再因 m_StateDataDict 为空 NRE，StateManager 的类初始化失败、表单例被提前建成空的。
//   客户端诊断因此放在 GetStateData 的 Postfix 里（StateObject 构造与 HUD 画状态都查这一行），只在表就绪后被动触发。
//   loader.tests 的「初始化期读表」检查会拦下这类补丁目标（InitSafetyTests / InitAllow）。
using System;
using System.Collections.Generic;
using HarmonyLib;

namespace GFMod.Loader;

static class StateTables
{
    static readonly Dictionary<int, DataHelper.statedataclass> made = new();
    static readonly Dictionary<string, int> diag = new();
    static Dictionary<int, StateRow> rows;

    public static void Diag(string key, string text, int max = 6)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage($"GFDIAG state {text}");
    }

    public static Dictionary<int, StateRow> Rows()
    {
        if (rows != null) return rows;
        rows = new Dictionary<int, StateRow>();
        if (!Plugin.Active) return rows;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var s in mod.States)
            rows[s.Sid] = s;
        return rows;
    }

    /// <summary>ModIcons 用：(键, PNG 绝对路径, 说明)。</summary>
    public static IEnumerable<(int Key, string File, string What)> IconFiles()
    {
        foreach (var s in Rows().Values)
            if (s.Icon != null && s.ModDir != null)
                yield return (StateRow.IconKey(s.Sid), System.IO.Path.Combine(s.ModDir, s.Icon), "state " + s.Sid);
    }

    static DataHelper.statedataclass Make(StateRow s)
    {
        if (made.TryGetValue(s.Sid, out var cached) && cached != null) return cached;
        var lang = ClientTables.CurrentLanguageCode();
        var r = new DataHelper.statedataclass();
        r.Name = StateRow.Pick(s.Name, lang, "state" + s.Sid);
        r.BehaviorID = 0;
        r.StateCountBehav = 0;
        r.Showable = 0;
        r.RunOwnBehaviorOnly = 0;
        r.CacheTime = 0;
        r.CanShowCount = 1;
        r.NoCountCanShow = 1;
        r.Weights = s.Weight;
        r.FreshRestartBehav = 0;
        r.StateType = "";
        r.JudgeType = s.JudgeType;
        r.AttName = "OBJ_SELF";
        r.IconPath = s.IconPath;
        r.EffectPath = s.Effect ?? "";
        r.AnimatorType = "";
        r.ValueFormula = "";
        r.StateSignLst = new Il2CppSystem.Collections.Generic.List<string>();
        var desc = new DataHelper.SStateDescDic();
        desc.Level = 0;
        desc.Tier = 0;
        desc.TierRange = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.STierRangeSub>();
        desc.FormulaRange = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SFormulaRangeSub>();
        desc.Desc = StateRow.Pick(s.Desc, lang, "");
        var dict = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SStateDescDic>();
        dict[1] = desc;
        r.StateDescDic = dict;
        made[s.Sid] = r;
        return r;
    }

    public static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.statedataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var added = 0;
            foreach (var s in Rows().Values)
            {
                if (table.ContainsKey(s.Sid))
                {
                    if (!ReferenceEquals(table[s.Sid], Make(s)))
                        Plugin.L.LogError($"mod 状态 {s.Sid} 的号在客户端 statedata 里已被游戏占用，mod 的行没写（图标 / 名字按游戏的那一行显示）");
                    continue;
                }

                table[s.Sid] = Make(s);
                added++;
            }

            if (added > 0) Diag("table-" + source, $"client table statedata {source}: added {added} rows ({string.Join(",", Rows().Keys)})", 3);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 statedata 失败（{source}）: {e}");
        }
    }

    /// <summary>GetStateData 的 Postfix：mod 状态被客户端查行时记诊断（StateObject 构造——即 StateManager.AddState 新建状态——与 HUD 画状态都会查）；
    /// 表里没有（单例早于补丁取了表）时交出补的行。不是 mod 状态原样返回。</summary>
    public static DataHelper.statedataclass Lookup(int sid, DataHelper.statedataclass found)
    {
        if (!Plugin.Active || !Rows().TryGetValue(sid, out var s)) return found;
        if (found != null)
        {
            Diag("lookup-" + sid, $"client lookup sid={sid} row=table", 3);
            return found;
        }

        try
        {
            Diag("fallback-" + sid, $"client lookup sid={sid} row=fallback (state table was read before the patch)", 3);
            return Make(s);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"mod 状态 {sid} 的行构造失败: {e}");
            return null;
        }
    }
}

[HarmonyPatch(typeof(TableData.statedata))]
static class StateTablePatch
{
    [HarmonyPostfix, HarmonyPatch(nameof(TableData.statedata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.statedataclass> __result) => StateTables.Inject(__result, "GetData");

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.statedata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.statedataclass> __result) => StateTables.Inject(__result, "GetNormalData");

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.statedata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.statedataclass> __result) => StateTables.Inject(__result, "GetPressData");
}

[HarmonyPatch(typeof(DataHelper.StateData), nameof(DataHelper.StateData.GetStateData), new[] { typeof(int) })]
static class StateDataLookupPatch
{
    static void Postfix(int sid, ref DataHelper.statedataclass __result)
    {
        try { __result = StateTables.Lookup(sid, __result); }
        catch (Exception) { }
    }
}
