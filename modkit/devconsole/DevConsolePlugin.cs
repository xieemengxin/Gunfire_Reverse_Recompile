// GFMod 开发控制台：独立的 BepInEx 插件（依赖 GFMod.Loader），随 gfmod install-devtools 安装；普通玩家分发 mod 时不带它。
using System;
using System.IO;
using BepInEx;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using UnityEngine;

namespace GFMod.DevConsole;

[BepInPlugin("gfmod.devconsole", "GFMod Dev Console", "0.1.0")]
[BepInDependency("gfmod.loader", BepInDependency.DependencyFlags.HardDependency)]
public class DevConsolePlugin : BasePlugin
{
    public override void Load()
    {
        var on = Config.Bind("Dev", "Console", false,
            "开发控制台（缺省关闭）：true = 开启。开启后可用 F8 控制台、开发机的 gfmod run，在逻辑层执行任意 Python。也可以不改配置，在 BepInEx/gfmod/ 下放一个空文件 dev_console。").Value;
        var keyName = Config.Bind("Dev", "Hotkey", "F8", "游戏内控制台的热键（UnityEngine.KeyCode 名）。").Value;
        var pluginDir = Path.GetDirectoryName(typeof(DevConsolePlugin).Assembly.Location);
        if (!DevHost.Init(GFMod.Loader.DevApi.StateDir, pluginDir, on)) return;
        if (Enum.TryParse<KeyCode>(keyName, true, out var key)) DevPanel.Hotkey = key;
        GFMod.Loader.ModalInput.Install();
        var harmony = new Harmony("gfmod.devconsole");
        foreach (var type in typeof(DevConsolePlugin).Assembly.GetTypes())
        {
            try { harmony.CreateClassProcessor(type).Patch(); }
            catch (Exception e) { Log.LogError($"PATCHFAIL {type.FullName}: {e.Message}"); }
        }

        AddComponent<DevConsoleTicker>();
    }
}

public class DevConsoleTicker : MonoBehaviour
{
    public DevConsoleTicker(IntPtr ptr) : base(ptr) { }

    void Update()
    {
        DevHost.Tick(Time.unscaledTime);
        DevPanel.Tick();
    }
}
