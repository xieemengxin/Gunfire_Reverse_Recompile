// 一次性探针：确认设计文档第 8 节的前置事项。结果写进 BepInEx 日志和 BepInEx/gfmod/probe_report.json。
using System;
using System.IO;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;

namespace GFMod.Probe;

[BepInPlugin("gfmod.probe", "GFMod Probe", "0.1.0")]
public class Plugin : BasePlugin
{
    internal static ManualLogSource L;
    internal static string Dir;

    public override void Load()
    {
        L = Log;
        Dir = Path.Combine(Paths.BepInExRootPath, "gfmod");
        Directory.CreateDirectory(Dir);
        new Harmony("gfmod.probe").PatchAll();
        L.LogMessage("probe loaded");
    }
}

[HarmonyPatch(typeof(GameLogic.LogicInterface), nameof(GameLogic.LogicInterface.Init))]
static class LogicInitPatch
{
    static void Postfix(GameLogic.LogicInterface __instance)
    {
        Plugin.L.LogMessage($"LogicInterface.Init done inited={__instance.isInited} pypath={__instance.CalPyPath()} " +
                            $"runmask=0x{__instance.CalRunMask():X} packetMemerySize={GameLogic.LogicInterface.packetMemerySize}");
    }
}

[HarmonyPatch(typeof(GameLogic.EngineLogicLink), nameof(GameLogic.EngineLogicLink.CallPyFunc))]
static class CallPyFuncPatch
{
    static bool sent;

    static void Prefix(string func, string packet)
    {
        Plugin.L.LogMessage($"CallPyFunc {func} len={(packet == null ? -1 : packet.Length)}");
    }

    static void Postfix(string func)
    {
        if (sent || func != "standaloneinit.SteamInit") return;
        sent = true;
        var dir = Path.Combine(Path.GetDirectoryName(typeof(Plugin).Assembly.Location), "payloads");
        var files = Directory.GetFiles(dir, "*.b64");
        Array.Sort(files, StringComparer.Ordinal);
        foreach (var f in files)
        {
            var b64 = File.ReadAllText(f).Trim();
            try
            {
                GameLogic.EngineLogicLink.CallPyFunc("cl_interface.UpdateLogicScriptByteCode", "[\"" + b64 + "\"]");
                Plugin.L.LogMessage($"payload sent {Path.GetFileName(f)} b64len={b64.Length}");
            }
            catch (Exception e)
            {
                Plugin.L.LogError($"payload {Path.GetFileName(f)} failed: {e}");
            }
        }
    }
}

[HarmonyPatch(typeof(DataHelper.ItemData), nameof(DataHelper.ItemData.Init))]
static class ItemDataInitPatch
{
    const int ProbeSid = 20001;

    static void Prefix()
    {
        try
        {
            var table = TableData.weapondata.GetData();
            Plugin.L.LogMessage($"ItemData.Init prefix: weapondata rows={table.Count}");
            var src = table[1002];
            var row = src.MemberwiseClone().Cast<DataHelper.itemdataclass>();
            row.ID = ProbeSid;
            row.Name = "GFMod 探针";
            table[ProbeSid] = row;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"ItemData.Init prefix failed: {e}");
        }
    }

    static void Postfix(DataHelper.ItemData __instance)
    {
        try
        {
            var a = __instance.GetWeaponData(1002);
            var b = __instance.GetWeaponData(ProbeSid);
            Plugin.L.LogMessage($"ItemData.Init postfix: 1002 name={a?.Name} shape={a?.Shape} icon={a?.IconID} desc={a?.Desc}");
            Plugin.L.LogMessage($"ItemData.Init postfix: probe row found={(b != null)} name={b?.Name} shape={b?.Shape} " +
                                $"inSidList={__instance.GetWeaponSIDList().Contains(ProbeSid)}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"ItemData.Init postfix failed: {e}");
        }
    }
}

[HarmonyPatch(typeof(DataHelper.TableDataManager), nameof(DataHelper.TableDataManager.Init))]
static class TableMgrInitPatch
{
    static void Prefix() => Plugin.L.LogMessage("TableDataManager.Init begin");
    static void Postfix() => Plugin.L.LogMessage("TableDataManager.Init end");
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager), nameof(GameCoder.Engine.DYResourceManager.OnGameInitJsonComplete))]
static class JsonCompletePatch
{
    static void Prefix() => Plugin.L.LogMessage("DYResourceManager.OnGameInitJsonComplete");
}

[HarmonyPatch(typeof(DataHelper.MultilanguageData), nameof(DataHelper.MultilanguageData.Init))]
static class LangInitPatch
{
    static void Postfix() => Plugin.L.LogMessage("MultilanguageData.Init end");
}
