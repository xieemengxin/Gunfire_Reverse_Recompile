// 创意工坊（本地部分）的控制器：启用状态配置、数据快照、打开 / 关闭、热键、主界面入口按钮、屏蔽游戏输入。
// 纯逻辑在 WorkshopModel.cs（离线测试），面板视图在 WorkshopView.cs。见 docs/workshop_ui.md。
// 诊断：全部以 "GFDIAG workshop ..." 开头记日志（ASCII 关键字）；打开面板后 0.5 / 1.5 秒各截一张（标签 workshop，需要 BepInEx/gfmod/shot 标记文件）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BepInEx.Configuration;
using HarmonyLib;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

public static class Workshop
{
    const string Reason = "gfmod_workshop";

    /// <summary>打开面板的热键；缺省不绑定（None）。配置 Workshop.OpenKey 写 KeyCode 名（如 F6）才启用。</summary>
    public static KeyCode Hotkey = KeyCode.None;
    /// <summary>市场服务器地址（配置 Workshop.ServerUrl；空 = 未配置，市场页给出配置方法）。只允许 https:// 与本机开发的 http://127.0.0.1 / localhost。</summary>
    public static string ServerUrl = "";
    public static string LoaderVersion = CsharpRules.LoaderVersion;   // 与 Plugin 的 [BepInPlugin] 版本保持一致（用于 User-Agent 与 min_loader 比较）
    static readonly System.Collections.Concurrent.ConcurrentQueue<Action> MainQueue = new();

    /// <summary>后台线程把结果交回主线程（Tick 里执行）。</summary>
    public static void PostMain(Action a) => MainQueue.Enqueue(a);

    public static string EntryFontName = "Art_font SDF";
    public static string PanelSpriteName = "bg_popup";
    /// <summary>本次启动时生效的禁用集（扫描用的就是它）；与 NowDisabled 的差别就是"重启后生效"的变更。</summary>
    public static HashSet<string> StartupDisabled = new(StringComparer.Ordinal);
    public static HashSet<string> NowDisabled = new(StringComparer.Ordinal);
    /// <summary>确认过的 C# 插件（mods_enabled.json 的 csharp_trusted）：本次启动时的与现在的（确认同样重启后生效）。</summary>
    public static Dictionary<string, string> StartupTrusted = new(StringComparer.Ordinal);
    public static Dictionary<string, string> NowTrusted = new(StringComparer.Ordinal);
    public static bool Open { get; private set; }
    public static WorkshopSnapshot Snapshot;
    public static string SelectedId;
    public static bool DevConsoleOn;
    public static bool InWar;     // 局内（只读与否见 docs：局内也允许切换，同样重启生效）
    public static bool IsZh = true;

    static float nextEnsure;
    static string lastEntryFailure;
    static bool autoDone;
    static float lobbySince = -1f;

    public static void Diag(string msg) => Plugin.L?.LogMessage("GFDIAG workshop " + msg);

    /// <summary>Plugin.Load 里扫描之前调用：读启用状态配置。</summary>
    public static HashSet<string> LoadDisabled(string stateDir)
    {
        var set = ModsEnabledConfig.Load(stateDir, out var warn);
        if (warn != null) Plugin.L?.LogWarning("GFDIAG workshop config-warning " + warn);
        StartupDisabled = new HashSet<string>(set, StringComparer.Ordinal);
        NowDisabled = new HashSet<string>(set, StringComparer.Ordinal);
        StartupTrusted = ModsEnabledConfig.LoadTrusted(stateDir);
        NowTrusted = new Dictionary<string, string>(StartupTrusted, StringComparer.Ordinal);
        return set;
    }

    /// <summary>Plugin.Load 里扫描之后调用（不论整套 mod 是否启用都调）：读热键、装输入屏蔽、打日志。</summary>
    public static void Init(ConfigFile config)
    {
        try
        {
            var keyName = config.Bind("Workshop", "OpenKey", "", "打开创意工坊的热键（UnityEngine.KeyCode 名，如 F6）。缺省为空 = 不绑定热键，只用主界面菜单里的入口。").Value;
            if (!string.IsNullOrWhiteSpace(keyName))
            {
                if (Enum.TryParse<KeyCode>(keyName.Trim(), true, out var key)) Hotkey = key;
                else Plugin.L.LogWarning($"GFDIAG workshop bad-hotkey '{keyName}' -> none");
            }

            ServerUrl = config.Bind("Workshop", "ServerUrl", "", "创意工坊市场的服务器地址（只允许 https://，开发时可用 http://127.0.0.1:端口）。空 = 不使用市场。接口约定见 modkit/docs/workshop_api.md。").Value.Trim();
            EntryFontName = config.Bind("Workshop", "EntryFont", "Art_font SDF", "主界面入口文字用的 TMP 字体资源名（可选：Art_font SDF / FZSSKS SDF / NotoSerifSC-Black SDF / NotoSerifSC-Medium SDF，见 workshop_sprites 清单文件头）。").Value;
            PanelSpriteName = config.Bind("Workshop", "PanelSprite", "bg_popup", "面板本体用的原版精灵名（九宫格，见 workshop_sprites 清单）；none = 纯色底 + 金边。").Value;
            ModalInput.Install();
            var scan = Plugin.Scan;
            Diag($"init hotkey={Hotkey} entryFont={EntryFontName} panelSprite={PanelSpriteName} mods={scan.All.Count} loaded={scan.Mods.Count} broken={scan.Broken.Count} ok={scan.Ok} disabled=[{string.Join(",", StartupDisabled)}]");
            foreach (var e in WorkshopBuilder.Build(Plugin.Scan, NowDisabled, StartupDisabled, null, "").Entries)     // 不经 Build()：Build 会查语言（见 GameReady 的说明）
                Diag($"mod id={e.Id} version={e.Meta.Version} status={e.Status} index={e.Index} msg={Flat(e.Message)}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop init-failed {e}");
        }
    }

    static string Flat(string s) => (s ?? "").Replace("\r", "").Replace("\n", " | ");

    public static TMPro.TMP_FontAsset FindFont(string name)
    {
        var all = Resources.FindObjectsOfTypeAll<TMPro.TMP_FontAsset>();
        for (var i = 0; i < all.Length; i++)
            if (all[i] != null && all[i].name == name) return all[i];
        return null;
    }

    /// <summary>
    ///     游戏是否已初始化到能安全查语言：查语言会创建 MultilanguageData 单例并跑它的 Init（取 specialtextdata_English 等表），在 DYResourceManager 的 AB 清单就绪之前调用会让
    ///     DYResourceManager.LoseResource 记一次缺失，大厅就出"检测到资源缺失"提示（实机日志：loseResources 键 = Res/Configs/EncryptedJson/specialtextdata_English）。
    ///     所以 Plugin.Load 阶段（Init）绝不调用；Tick 里看到大厅界面存在后才置位。
    /// </summary>
    public static bool GameReady;

    public static string Lang()
    {
        if (!GameReady) return "";
        try { return ClientTables.CurrentLanguageCode(); } catch { return ""; }
    }

    /// <summary>读 report.json（逻辑层回报）：返回失败原文；成功或还没回报返回 null。</summary>
    public static string RuntimeError(out bool reported)
    {
        reported = false;
        try
        {
            var path = Path.Combine(Plugin.StateDir, "report.json");
            if (!File.Exists(path)) return null;
            reported = true;
            return RuntimeReport.Parse(File.ReadAllText(path), out var err) ? null : err;
        }
        catch (Exception e)
        {
            return "读取逻辑层回报失败: " + e.Message;
        }
    }

    public static WorkshopSnapshot Build()
    {
        var lang = Lang();
        IsZh = string.IsNullOrEmpty(lang) || lang.Contains("CN");
        var err = RuntimeError(out _);
        return WorkshopBuilder.Build(Plugin.Scan, NowDisabled, StartupDisabled, err, lang, CsharpTrust.Unconfirmed(Plugin.Scan.All, NowTrusted));
    }

    public static void Refresh()
    {
        Snapshot = Build();
        if (SelectedId == null || Snapshot.Entries.All(e => e.Id != SelectedId))
            SelectedId = Snapshot.Entries.FirstOrDefault()?.Id;
    }

    /// <summary>写配置（下次启动才生效）。失败时回滚内存里的集合并返回原因。</summary>
    public static string Apply(HashSet<string> disabled, string why)
    {
        var err = ModsEnabledConfig.Save(Plugin.StateDir, disabled, NowTrusted);
        if (err != null)
        {
            Diag($"save-failed reason={err}");
            return err;
        }

        NowDisabled = disabled;
        Diag($"config-saved why={why} disabled=[{string.Join(",", disabled)}] pending={WorkshopPending.Compute(Plugin.Scan.All, StartupDisabled, NowDisabled).Count}");
        Refresh();
        return null;
    }

    public static void SetEnabled(string id, bool enable)
    {
        var next = ModsEnabledConfig.SetEnabled(NowDisabled, id, enable, Plugin.Scan.All);
        Apply(next, $"{(enable ? "enable" : "disable")} {id}");
    }

    /// <summary>
    ///     使用者在详情里明确确认"信任并启用这个 mod 的 C# 插件"：按当前程序集哈希记进 csharp_trusted，并启用它（连带依赖）。重启后生效。
    ///     依赖链上别的带 C# 插件、还没确认的 mod 不会被顺带确认（各自确认）。
    /// </summary>
    public static void ConfirmCsharp(string id)
    {
        var mod = Plugin.Scan.All.FirstOrDefault(m => m.Id == id);
        if (mod?.Csharp == null) return;
        var keep = NowTrusted;
        NowTrusted = CsharpTrust.Confirm(NowTrusted, mod);
        var next = ModsEnabledConfig.SetEnabled(NowDisabled, id, true, Plugin.Scan.All);
        var err = Apply(next, $"csharp-confirm {id} hash={mod.Csharp.Hash.Substring(0, 12)}");
        if (err != null) NowTrusted = keep;
        else Diag($"csharp-confirmed id={id} assemblies=[{string.Join(",", mod.Csharp.Assemblies)}]");
    }

    /// <summary>撤销对 id 的 C# 插件的信任（下次启动不再加载，直到再次确认）。</summary>
    public static void RevokeCsharp(string id)
    {
        var keep = NowTrusted;
        NowTrusted = CsharpTrust.Revoke(NowTrusted, id);
        if (Apply(new HashSet<string>(NowDisabled, StringComparer.Ordinal), $"csharp-revoke {id}") != null) NowTrusted = keep;
    }

    public static void SetAll(bool enable) => Apply(ModsEnabledConfig.SetAll(enable, Plugin.Scan.All), enable ? "enable-all" : "disable-all");

    public static void Toggle()
    {
        if (Open) Close("toggle"); else OpenPanel("hotkey/button");
    }

    public static void OpenPanel(string how)
    {
        if (Open) return;
        try
        {
            InWar = !IsLobby();
            DevConsoleOn = File.Exists(Path.Combine(Plugin.StateDir, "exec", "enabled"));
            Refresh();
            WorkshopSprites.Dump();
            WorkshopView.Build();
            Open = true;
            ModalInput.Push(Reason);
            WorkshopView.Redraw();
            Diag($"open how={how} inWar={InWar} entries={Snapshot.Entries.Count} enabled={Snapshot.EnabledCount} globalOk={Snapshot.GlobalOk} lang={Lang()}");
            ShotService.Request(0.5f, "workshop");
            ShotService.Request(1.5f, "workshop");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop open-failed {e}");
            Close("open-failed");
        }
    }

    public static void Close(string why)
    {
        var was = Open;
        Open = false;
        try { ModalInput.Pop(Reason); } catch (Exception e) { Plugin.L.LogError($"GFDIAG workshop pop-failed {e.Message}"); }
        try { WorkshopView.Destroy(); } catch (Exception e) { Plugin.L.LogError($"GFDIAG workshop destroy-failed {e.Message}"); }
        if (was) Diag($"close why={why}");
    }

    static bool IsLobby() => UnityEngine.Object.FindObjectOfType<UIScript.PC_Home_Panel_logic>() != null;

    public static void Tick()
    {
        try
        {
            while (MainQueue.TryDequeue(out var job))
            {
                try { job(); }
                catch (Exception e) { Plugin.L.LogError($"GFDIAG workshop main-job-failed {e}"); }
            }

            if (Hotkey != KeyCode.None && Input.GetKeyDown(Hotkey)) { Toggle(); return; }
            if (Open)
            {
                if (Input.GetKeyDown(KeyCode.Escape)) { Close("esc"); return; }
                WorkshopView.Tick();
                return;
            }

            if (Time.unscaledTime >= nextEnsure)
            {
                nextEnsure = Time.unscaledTime + 0.5f;
                if (!GameReady && IsLobby())
                {
                    GameReady = true;
                    ResMissDiag.Timeline("lobby-ready");
                }

                WorkshopEntryButton.Ensure();
                AutoOpen();
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop tick-failed {e}");
            Close("tick-failed");
        }
    }

    /// <summary>
    ///     诊断：标记文件 BepInEx/gfmod/workshop_open 存在时，进入大厅且入口按钮建成后 2 秒自动打开一次面板（照常 0.5 / 1.5 秒截图）。
    ///     文件内容若是某个 mod 的 id 就选中它。入口按钮一直建不成时，在大厅里停 8 秒后也打开（面板本身不依赖入口按钮）。
    /// </summary>
    static void AutoOpen()
    {
        if (autoDone) return;
        var marker = Path.Combine(Plugin.StateDir, "workshop_open");
        if (!File.Exists(marker)) { autoDone = true; return; }
        if (!IsLobby()) { lobbySince = -1f; return; }
        if (lobbySince < 0) lobbySince = Time.unscaledTime;
        var built = WorkshopEntryButton.BuiltAt;
        var ready = built > 0 && Time.unscaledTime - built >= 2f;
        var fallback = Time.unscaledTime - lobbySince >= 8f;
        if (!ready && !fallback) return;
        autoDone = true;
        string id = null;
        try
        {
            var lines = File.ReadAllLines(marker);
            if (lines.Length > 0) id = lines[0].Trim();
            if (lines.Length > 1 && lines[1].Trim().Length > 0) PanelSpriteName = lines[1].Trim();     // 第二行：面板精灵名（不重新构建就能换着试）
            if (lines.Length > 2 && lines[2].Trim().Length > 0) EntryFontName = lines[2].Trim();       // 第三行：入口字体
        }
        catch { }
        Diag($"auto-open marker=workshop_open select='{id}' entryBuilt={built > 0}");
        OpenPanel("marker");
        if (Open && !string.IsNullOrEmpty(id) && Snapshot != null && Snapshot.Entries.Any(e => e.Id == id))
        {
            SelectedId = id;
            WorkshopView.Redraw();
        }
    }

    public static void EntryFailure(string reason)
    {
        if (lastEntryFailure == reason) return;
        lastEntryFailure = reason;
        Diag($"entry-skip reason={reason}");
    }
}

public class WorkshopTicker : MonoBehaviour
{
    public WorkshopTicker(IntPtr ptr) : base(ptr) { }

    void Update()
    {
        Workshop.Tick();
        WorkshopEntryButton.Sync();
    }

    // 克隆体根上的 CanvasGroup.alpha 被它自己的 Animator 压在 0：Animator 在 Update 之后、LateUpdate 之前写属性，所以跟随原件的 alpha 要放在 LateUpdate 里
    void LateUpdate() => WorkshopEntryButton.Sync();
}
