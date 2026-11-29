// 给独立的开发控制台插件（GFMod.DevConsole）用的最小公开接口：状态目录、逻辑层是否就绪、经游戏自带的送码通道送一段字节码。
// 其余（编译、界面、输入拦截）都在那个插件里；普通玩家分发 mod 不带它。
using System;
using System.IO;

namespace GFMod.Loader;

public static class DevApi
{
    const string Channel = "cl_interface.UpdateLogicScriptByteCode";

    /// <summary>BepInEx/gfmod 目录。</summary>
    public static string StateDir => Plugin.StateDir;

    /// <summary>逻辑层的 mod 运行时是否已加载完（引导代码已回报）。送码要等它。</summary>
    public static bool LogicReady => Plugin.StateDir != null && File.Exists(Path.Combine(Plugin.StateDir, "report.json"));

    /// <summary>引导回报到达时触发（可能在非主线程；订阅方只记标志）。</summary>
    public static event Action RuntimeReady;

    internal static void NotifyReady()
    {
        try { RuntimeReady?.Invoke(); } catch (Exception e) { Plugin.L?.LogWarning($"RuntimeReady 订阅方出错: {e.Message}"); }
    }

    /// <summary>送一段 base64(marshal(code object)) 到逻辑层执行（等同引导用的 CallPyFunc 调用）。必须在主线程调用。</summary>
    public static void SendLogicCode(string base64Marshal)
        => GameLogic.EngineLogicLink.CallPyFunc(Channel, "[\"" + base64Marshal + "\"]");

    public static void LogInfo(string msg) => Plugin.L?.LogMessage(msg);
    public static void LogWarning(string msg) => Plugin.L?.LogWarning(msg);
    public static void LogError(string msg) => Plugin.L?.LogError(msg);
}
