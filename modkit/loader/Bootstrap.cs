// 逻辑层：写 session.json，逻辑层初始化完成后经游戏自带的通道送入引导代码，然后读回报告。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using BepInEx;
using HarmonyLib;

namespace GFMod.Loader;

static class Bootstrap
{
    const string Channel = "cl_interface.UpdateLogicScriptByteCode";
    static bool sent;
    static Timer timer;

    static string SessionPath => Path.Combine(Plugin.StateDir, "session.json");
    static string ReportPath => Path.Combine(Plugin.StateDir, "report.json");

    public static void WriteSession()
    {
        var session = new Dictionary<string, object>
        {
            ["runtime_dir"] = Path.Combine(Plugin.PluginDir, "runtime"),
            ["fingerprint"] = Plugin.Scan.Fingerprint,
            // 联机握手标记（runtime/gfmod/_netcheck.py）带上平台：两端加载器 / 运行时不同时能说清"对方的 GFMod 加载器是 x，本机是 y"
            ["loader_version"] = Plugin.Scan.Platform?.Loader ?? LoaderCompat.Version,
            ["runtime_hash"] = Plugin.Scan.Platform?.Runtime ?? "",
            ["report_path"] = ReportPath,
            ["mods"] = Plugin.Scan.Mods.Select(m => new Dictionary<string, object>
            {
                ["id"] = m.Id, ["version"] = m.Version, ["dir"] = m.Dir, ["modules"] = m.Modules
            }).ToList()
        };
        File.WriteAllText(SessionPath, JsonSerializer.Serialize(session));
        if (File.Exists(ReportPath)) File.Delete(ReportPath);
    }

    public static void Send()
    {
        if (sent || !Plugin.Active) return;
        sent = true;
        try
        {
            var payload = File.ReadAllText(Path.Combine(Plugin.PluginDir, "bootstrap.b64")).Trim();
            GameLogic.EngineLogicLink.CallPyFunc(Channel, "[\"" + payload + "\"]");
            Plugin.L.LogMessage("引导代码已送入逻辑层");
            var tries = 0;
            timer = new Timer(_ =>
            {
                if (File.Exists(ReportPath))
                {
                    timer.Dispose();
                    LogReport();
                }
                else if (++tries >= 60)
                {
                    timer.Dispose();
                    Plugin.L.LogError("逻辑层 60 秒内没有回报，mod 可能未加载");
                }
            }, null, 1000, 1000);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"送入引导代码失败: {e}");
        }
    }

    static void LogReport()
    {
        try
        {
            var root = JsonDocument.Parse(File.ReadAllText(ReportPath)).RootElement;
            var ok = root.TryGetProperty("ok", out var v) && v.ValueKind == JsonValueKind.True;
            if (ok)
            {
                Plugin.L.LogMessage($"逻辑层已加载 mod：武器 {root.GetProperty("weapons")}");
                DevApi.NotifyReady();
                LevelProgress.Set(LevelProgress.Parse(root), LevelProgress.ParseCustomLayers(root));
                ActLayers.Set(ActLayers.Parse(root, out var actLayerCount), actLayerCount);
                if (ActLayers.Any) Plugin.L.LogMessage($"逻辑层有自定义幕：共 {ActLayers.LayerCount} 层；客户端按层取资源时把实际层号换成原版层号，mod 幕用文字横幅与自绘进度条");
                if (LevelProgress.Any) Plugin.L.LogMessage($"逻辑层插入了关序：{LevelProgress.Describe()}；客户端的关卡进度界面按它显示");
            }
            else
                Plugin.L.LogError($"逻辑层加载 mod 失败，游戏按原版运行：\n{(root.TryGetProperty("error", out var e) ? e.GetString() : root.ToString())}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"读取逻辑层回报失败: {e.Message}");
        }
    }
}

[HarmonyPatch(typeof(GameLogic.EngineLogicLink), nameof(GameLogic.EngineLogicLink.CallPyFunc))]
static class CallPyFuncPatch
{
    // SteamInit 是客户端在逻辑层初始化完成后发的最后一个启动调用，紧跟其后排队
    static void Postfix(string func)
    {
        if (func == "standaloneinit.SteamInit") Bootstrap.Send();
    }
}
