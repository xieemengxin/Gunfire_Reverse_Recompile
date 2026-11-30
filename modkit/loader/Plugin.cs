using System;
using System.IO;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;

namespace GFMod.Loader;

[BepInPlugin("gfmod.loader", "GFMod Loader", CsharpRules.LoaderVersion)]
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
        ResMissDiag.HideTip = Config.Bind("Diag", "HideResMissTip", true, "true（缺省）= 不显示大厅顶部\"检测到资源缺失\"提示（是不是真的缺失看日志 GFDIAG res-miss / integrity-warning suppressed，创意工坊状态条也会提示）；false = 恢复原版提示。").Value;
        ResMissDiag.InstallEarly();   // 资源缺失提示的诊断补丁：先于一切其它初始化
        ModMaterials.ShadingNormalsEnabled = Config.Bind("Diag", "ModShadingNormals", true,
            "true（缺省）= mod 模型的网格没有游戏角色 shader 要的着色法线（M1/Character 读切线、TempCharacter 读顶点色）时写一份平滑法线；false = 不写，只用于对照实验。").Value;
        ShowHomeDiag.SwapVanillaMaterial = Config.Bind("Diag", "ShowHomeSwapVanillaMaterial", false,
            "对照实验：true = 大厅 / 组队展示的 mod 英雄模型整个换成原版 101 同角色的身体材质（贴图会错，光照路径完全原版）。缺省 false。").Value;
        ShowHomeDiag.VanillaKeywords = Config.Bind("Diag", "ShowHomeVanillaKeywords", false,
            "对照实验：true = 大厅 / 组队展示的 mod 英雄材质（克隆）套原版 101 的关键字，_OcclusionMap / _MetallicGlossMap 接一张金属 0、遮蔽 1、光滑 0.5 的程序贴图。缺省 false。").Value;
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

        CsharpHost.CollectReserved();          // 本机 BepInEx/core 与 interop 的程序集名：mod 的 C# 程序集不能与它们同名
        var disabledSet = Workshop.LoadDisabled(StateDir);
        var platform = PlatformStamp.Of(PluginDir);       // 联机指纹的平台前缀：加载器版本 + 运行时 pyc 的哈希（两端平台不同 = 指纹不同，逻辑层握手拒绝进局）
        L.LogMessage($"GFDIAG version loader={platform.Loader} api={GFMod.Api.ApiInfo.Version} structure={LoaderCompat.Structure} runtime={platform.Runtime}");
        Scan = ModScanner.Scan(Path.Combine(Paths.BepInExRootPath, "mods"), disabledSet, platform);   // 创意工坊里禁用的 mod 不加载（mods_enabled.json）；带 C# 插件的 mod 自动信任
        foreach (var sk in Scan.Skipped)     // 扫描阶段被剔出的单个 mod（解析失败 / 需要更新的加载器）：只剔出它与依赖它的，其它照常加载
            L.LogWarning($"GFDIAG scan skip folder={sk.Folder} id={sk.Id} status={sk.Status}{(sk.NeedLoader.Length > 0 ? " need=" + sk.NeedLoader : "")} reason={sk.Error.Replace("\r", "").Replace("\n", " | ")}");
        Workshop.Init(Config);
        AddComponent<WorkshopTicker>();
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
        ModUi.Configure(Config);             // mod 自定义界面：强制关闭键 Ui.ForceCloseKey（缺省按住 Esc 1.5 秒）与提示 Ui.ForceCloseHint

        foreach (var mod in Scan.Mods)
            L.LogMessage($"mod {mod.Id}@{mod.Version} 新增主动技能 {mod.Skills.Count} 个，新增武器 {mod.Weapons.Count} 把，修改原版武器 {mod.Patches.Count} 处，新增怪物 {mod.Monsters.Count} 个，新增关卡 {mod.Levels.Count} 个，新增地图 {mod.Maps.Count} 张");
        L.LogMessage($"指纹 {Scan.Fingerprint}");

        // mod 的 C# 插件：按依赖顺序加载、调 OnLoad（此时游戏表还没就绪）；任何一个出错 -> 已加载的全部撤销、整套 mod 不启用（全有或全无）
        var csErr = CsharpHost.LoadAll(Scan.Mods);
        if (csErr != null)
        {
            Scan.Error = csErr;
            L.LogError($"mod 未启用: {csErr}");
            return;
        }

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
        AddComponent<ModUiTicker>();
        if (CsharpHost.Host != null)
        {
            AddComponent<CsharpTicker>();
            PatchOverlapScan.Run("load");       // 平台与插件的补丁都打完了：同一函数被多个来源补丁时提示（GFDIAG csharp patch-overlap）
        }
    }
}
