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

/// <summary>
///     模态界面期间屏蔽游戏的键盘 / 鼠标视角输入（与开发控制台同一做法：跳过 DYInputManager.KeyFunUpdate 与 MouseLook.Update；
///     鼠标指针经 CursorManager 的原因表解锁并显示）。多个界面可各自 Push / Pop，计数为 0 才放开。
/// </summary>
public static class ModalInput
{
    static readonly HashSet<string> Owners = new(StringComparer.Ordinal);
    static bool installed;

    public static bool Active => Owners.Count > 0;

    public static void Push(string reason)
    {
        Owners.Add(reason);
        var cursor = CursorManager.Instance;
        if (cursor != null) { cursor.AddShowReason(reason); cursor.AddNoLockReason(reason); }
    }

    public static void Pop(string reason)
    {
        Owners.Remove(reason);
        var cursor = CursorManager.Instance;
        if (cursor != null) { cursor.RemoveShowReason(reason); cursor.RemoveNoLockReason(reason); }
    }

    /// <summary>手动打补丁（不用 [HarmonyPatch] 属性：整套 mod 未启用时 Plugin 不会走逐类打补丁，但工坊仍要能屏蔽输入）。</summary>
    public static void Install()
    {
        if (installed) return;
        installed = true;
        try
        {
            var harmony = new Harmony("gfmod.workshop.input");
            harmony.Patch(AccessTools.Method(typeof(DYInput.DYInputManager), "KeyFunUpdate"), prefix: new HarmonyMethod(typeof(ModalInput), nameof(AllowGame)));
            harmony.Patch(AccessTools.Method(typeof(MouseLook), "Update"), prefix: new HarmonyMethod(typeof(ModalInput), nameof(AllowGame)));
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop input-block-failed {e}");
        }
    }

    static bool AllowGame() => !Active;
}

public static class Workshop
{
    const string Reason = "gfmod_workshop";

    public static KeyCode Hotkey = KeyCode.F7;
    /// <summary>本次启动时生效的禁用集（扫描用的就是它）；与 NowDisabled 的差别就是"重启后生效"的变更。</summary>
    public static HashSet<string> StartupDisabled = new(StringComparer.Ordinal);
    public static HashSet<string> NowDisabled = new(StringComparer.Ordinal);
    public static bool Open { get; private set; }
    public static WorkshopSnapshot Snapshot;
    public static string SelectedId;
    public static bool DevConsoleOn;
    public static bool InWar;     // 局内（只读与否见 docs：局内也允许切换，同样重启生效）
    public static bool IsZh = true;

    static float nextEnsure;
    static string lastEntryFailure;

    public static void Diag(string msg) => Plugin.L?.LogMessage("GFDIAG workshop " + msg);

    /// <summary>Plugin.Load 里扫描之前调用：读启用状态配置。</summary>
    public static HashSet<string> LoadDisabled(string stateDir)
    {
        var set = ModsEnabledConfig.Load(stateDir, out var warn);
        if (warn != null) Plugin.L?.LogWarning("GFDIAG workshop config-warning " + warn);
        StartupDisabled = new HashSet<string>(set, StringComparer.Ordinal);
        NowDisabled = new HashSet<string>(set, StringComparer.Ordinal);
        return set;
    }

    /// <summary>Plugin.Load 里扫描之后调用（不论整套 mod 是否启用都调）：读热键、装输入屏蔽、打日志。</summary>
    public static void Init(ConfigFile config)
    {
        try
        {
            var keyName = config.Bind("Workshop", "Hotkey", "F7", "创意工坊（mod 列表）的热键（UnityEngine.KeyCode 名）。").Value;
            if (Enum.TryParse<KeyCode>(keyName, true, out var key)) Hotkey = key;
            else Plugin.L.LogWarning($"GFDIAG workshop bad-hotkey '{keyName}' -> F7");
            ModalInput.Install();
            var scan = Plugin.Scan;
            Diag($"init hotkey={Hotkey} mods={scan.All.Count} loaded={scan.Mods.Count} broken={scan.Broken.Count} ok={scan.Ok} disabled=[{string.Join(",", StartupDisabled)}]");
            foreach (var e in Build().Entries)
                Diag($"mod id={e.Id} version={e.Meta.Version} status={e.Status} index={e.Index} msg={Flat(e.Message)}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop init-failed {e}");
        }
    }

    static string Flat(string s) => (s ?? "").Replace("\r", "").Replace("\n", " | ");

    public static string Lang()
    {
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
        return WorkshopBuilder.Build(Plugin.Scan, NowDisabled, StartupDisabled, err, lang);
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
        var err = ModsEnabledConfig.Save(Plugin.StateDir, disabled);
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
            if (Input.GetKeyDown(Hotkey)) { Toggle(); return; }
            if (Open)
            {
                if (Input.GetKeyDown(KeyCode.Escape)) { Close("esc"); return; }
                WorkshopView.Tick();
                return;
            }

            if (Time.unscaledTime >= nextEnsure)
            {
                nextEnsure = Time.unscaledTime + 1f;
                WorkshopEntryButton.Ensure();
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop tick-failed {e}");
            Close("tick-failed");
        }
    }

    public static void EntryFailure(string reason)
    {
        if (lastEntryFailure == reason) return;
        lastEntryFailure = reason;
        Diag($"entry-skip reason={reason}");
    }
}

/// <summary>
///     主界面入口：克隆大厅左侧竖排菜单里的"设置"按钮（预制体 res/uisteam/panel_prefabs/pc_panel_dialog_home，节点 right/Setting_button），
///     紧挨在它后面插入——菜单是布局组管着位置的竖排，克隆体自动排进去，不遮挡原版元素。
///     原版菜单项的文字是烘在精灵里的（Img_Inside），所以克隆后关掉这张图，换一个 TMP 文字（游戏自己的字体）。
/// </summary>
static class WorkshopEntryButton
{
    public const string CloneName = "gfmod_workshop_button";

    public static void Ensure()
    {
        var source = FindSource();
        if (source == null) { Workshop.EntryFailure("no-live-Setting_button"); return; }
        var parent = source.transform.parent;
        if (parent.Find(CloneName) != null) return;
        GameObject clone = null;
        try
        {
            clone = UnityEngine.Object.Instantiate(source.gameObject, parent);
            clone.name = CloneName;
            clone.transform.SetSiblingIndex(source.transform.GetSiblingIndex() + 1);
            WorkshopView.Borrow(source.transform);
            var comps = string.Join(",", Enumerable.Range(0, clone.GetComponents<Component>().Length).Select(i => clone.GetComponents<Component>()[i].GetIl2CppType().Name));
            var button = clone.GetComponent<UnityEngine.UI.M1Button>();
            if (button == null) throw new InvalidOperationException("clone has no M1Button");
            button.onClick = new Button.ButtonClickedEvent();            // 清掉克隆来的持久回调（指向原按钮的目标）
            button.onClick.AddListener((UnityEngine.Events.UnityAction)(() => Workshop.Toggle()));
            button.onEnter = null; button.onExit = null; button.onDown = null; button.onUp = null;

            var inside = clone.transform.Find("Img_Inside");
            var size = new Vector2(200, 52);
            string spriteName = "none";
            if (inside != null)
            {
                var img = inside.GetComponent<Image>();
                var rt = inside.GetComponent<RectTransform>();
                if (rt != null && rt.sizeDelta.x > 1 && rt.sizeDelta.y > 1) size = rt.sizeDelta;
                if (img != null) { spriteName = img.sprite != null ? img.sprite.name : "null"; img.enabled = false; }
            }

            foreach (var hide in new[] { "img_new", "img_tip", "desc", "index" })
            {
                var t = clone.transform.Find(hide);
                if (t != null) t.gameObject.SetActive(false);
            }

            var host = inside != null ? (Transform)inside : clone.transform;
            var label = UiKit.NewTmp(host, "gfmod_label", Workshop.IsZh ? "创意工坊" : "Workshop", 34f, new Color(1f, 1f, 1f, 1f), size, Vector2.zero);
            label.alignment = TMPro.TextAlignmentOptions.Left;
            label.outlineWidth = 0.2f;
            label.outlineColor = new Color32(0, 0, 0, 255);
            clone.SetActive(true);
            Workshop.Diag($"entry-built path={PathOf(clone.transform)} clonedFrom={PathOf(source.transform)} labelSize={size.x:0}x{size.y:0} oldSprite={spriteName} font={(UiKit.FindTmpFont() != null ? UiKit.FindTmpFont().name : "null")} comps=[{comps}]");
        }
        catch (Exception e)
        {
            if (clone != null) UnityEngine.Object.Destroy(clone);
            Workshop.EntryFailure("exception " + e.GetType().Name);
            Plugin.L.LogError($"GFDIAG workshop entry-failed {e}");
        }
    }

    static M1Button FindSource()
    {
        var all = Resources.FindObjectsOfTypeAll<M1Button>();
        for (var i = 0; i < all.Length; i++)
        {
            var b = all[i];
            if (b != null && b.gameObject.name == "Setting_button" && b.gameObject.activeInHierarchy && b.transform.parent != null) return b;
        }

        return null;
    }

    public static string PathOf(Transform t)
    {
        var s = t.name;
        for (var p = t.parent; p != null; p = p.parent) s = p.name + "/" + s;
        return s;
    }
}

public class WorkshopTicker : MonoBehaviour
{
    public WorkshopTicker(IntPtr ptr) : base(ptr) { }

    void Update() => Workshop.Tick();
}
