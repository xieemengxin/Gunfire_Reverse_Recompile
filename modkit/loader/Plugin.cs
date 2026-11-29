using System;
using System.IO;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;

namespace GFMod.Loader;

[BepInPlugin("gfmod.loader", "GFMod Loader", "0.1.0")]
public class Plugin : BasePlugin
{
    internal static ManualLogSource L;
    internal static ScanResult Scan;
    internal static string PluginDir;
    internal static string StateDir;
    /// <summary>自绘关卡进度条的启用方式（配置 LevelBar.Mode：auto 仅当本局有插入关序或自定义幕 / always / off）。</summary>
    internal static LevelBarPolicy.Mode BarMode = LevelBarPolicy.Mode.Auto;
    /// <summary>背包界面的三武器版式（配置 BagUi.Mode：auto 仅当第 3 位是可带铭刻的 mod 基础武器 / always / off）。</summary>
    internal static BagUiMode BagMode = BagUiMode.Always;
    /// <summary>工匠界面的第 3 个枪位自绘卡（配置 SmithUi.Mode，取值同 BagUi.Mode）。</summary>
    internal static BagUiMode SmithMode = BagUiMode.Auto;

    /// <summary>整套 mod 是否启用。扫描出错、或没有任何 mod 时为假，此时插件什么都不做。</summary>
    internal static bool Active => Scan != null && Scan.Ok && Scan.Mods.Count > 0;

    public override void Load()
    {
        L = Log;
        PluginDir = Path.GetDirectoryName(typeof(Plugin).Assembly.Location);
        StateDir = Path.Combine(Paths.BepInExRootPath, "gfmod");
        Directory.CreateDirectory(StateDir);
        if (ShotService.Init(StateDir)) AddComponent<ShotUpdater>();
        BarMode = LevelBarPolicy.ParseMode(Config.Bind("LevelBar", "Mode", "auto",
            "加载界面的关卡进度条：auto = 仅当本局有插入关序或自定义幕时用自绘的（屏蔽原版）；always = 总是用自绘的（与原版对照）；off = 总是用原版。").Value);
        BagMode = BagUiPolicy.ParseMode(Config.Bind("BagUi", "WeaponPage", "always",   // 键名换过：旧的 BagUi.Mode 在用户配置文件里可能还存着 auto，会盖过新缺省
            "背包界面（Tab）的武器页：always（缺省）= 屏蔽原版武器区 / 弹药区 / 备用武器槽，自绘一张页（一号位 / 二号位 / 初始武器三张卡 + 底栏弹药与备用武器）；auto = 仅当初始武器位是 mod 声明了可带铭刻的基础武器时才用；off = 完全不碰原版。").Value);
        SmithMode = BagUiPolicy.ParseMode(Config.Bind("SmithUi", "Mode", "auto",
            "工匠界面：auto = 仅当初始武器位是 mod 声明了可带铭刻的基础武器时，在面板右缘多画一张初始武器的卡（升级 / 蚀刻 / 洗练）；always = 只要服务端给了第 3 位武器的选项就画；off = 不画。").Value);

        var devOn = Config.Bind("Dev", "Console", false,
            "开发用脚本执行口（缺省关闭）：true = 开启。开启后可用命令行 gfmod run、往 BepInEx/gfmod/exec/ 放 .pyc / .py、游戏内热键控制台执行任意 Python。也可以不改配置，在 BepInEx/gfmod/ 下放一个空文件 dev_console。").Value;
        var devKey = Config.Bind("Dev", "Hotkey", "F8", "游戏内开发控制台的热键（UnityEngine.KeyCode 名）。").Value;
        if (DevConsole.Init(StateDir, devOn))
        {
            if (Enum.TryParse<UnityEngine.KeyCode>(devKey, true, out var dk)) DevPanel.Hotkey = dk;
            AddComponent<DevConsoleTicker>();
            AddComponent<DevPanelTicker>();
        }

        Scan = ModScanner.Scan(Path.Combine(Paths.BepInExRootPath, "mods"));
        if (!Scan.Ok)
        {
            L.LogError($"mod 未启用: {Scan.Error}");
            return;
        }

        if (Scan.Mods.Count == 0)
        {
            L.LogMessage("没有发现 mod");
            return;
        }

        SkillBar.AnchorX = Config.Bind("SkillBar", "AnchorX", 0.5f, "自绘技能栏（@skill）的水平锚点：0 = 屏幕左缘，0.5 = 中间，1 = 右缘。").Value;
        SkillBar.OffsetX = Config.Bind("SkillBar", "OffsetX", 330f, "技能栏第一个格子相对锚点的水平偏移（1920x1080 参考分辨率下的像素）。").Value;
        SkillBar.OffsetY = Config.Bind("SkillBar", "OffsetY", 110f, "技能栏离屏幕下缘的距离（参考分辨率像素）。").Value;

        foreach (var mod in Scan.Mods)
            L.LogMessage($"mod {mod.Id}@{mod.Version} 新增主动技能 {mod.Skills.Count} 个，新增武器 {mod.Weapons.Count} 把，技能 {mod.Attacks.Count} 个，修改原版武器 {mod.Patches.Count} 处，新增怪物 {mod.Monsters.Count} 个，新增关卡 {mod.Levels.Count} 个，新增地图 {mod.Maps.Count} 张");
        L.LogMessage($"指纹 {Scan.Fingerprint}");

        Bootstrap.WriteSession();
        var harmony = new Harmony("gfmod.loader");
        // 逐个类打补丁：某一个补丁出错（方法重载有歧义、方法在这个版本里不存在）时只丢掉它自己并记日志。
        // 用 PatchAll() 的话一个出错会中断后面所有补丁和初始化，表现为一堆互不相关的功能同时失效（实机出过）。
        foreach (var type in typeof(Plugin).Assembly.GetTypes())
        {
            try { harmony.CreateClassProcessor(type).Patch(); }
            catch (System.Exception e) { L.LogError($"PATCHFAIL {type.FullName}: {e.Message}"); }
        }
        Diagnostics.Install(harmony);
        ResTrace.Install(harmony);
        AddComponent<LookUpdater>();
        AddComponent<BannerTicker>();
        AddComponent<BagUiTicker>();
        AddComponent<SkillTicker>();
    }
}
