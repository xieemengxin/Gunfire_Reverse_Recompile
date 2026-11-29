// 游戏内开发控制台（热键缺省 F8）：一个简单的输入框 + 最近几行输出。回车执行（Shift+回车换行），上下键翻历史，Esc / 热键关闭。
// 输入的源码写进 exec/<名字>.py，与拖放 .py 同一条流水线（本机 Windows 版编译器 -> .pyc -> 送码通道 -> 逻辑层执行），结果从 exec/out/ 读回。
// 面板打开时游戏仍在接收键盘，打字会同时触发游戏按键（W/A/S/D 等）：想安静地输入，先暂停或站在安全处。
using System;
using System.Text;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

public class DevPanelTicker : MonoBehaviour
{
    public DevPanelTicker(IntPtr ptr) : base(ptr) { }

    void Update() => DevPanel.Tick();
}

static class DevPanel
{
    public static KeyCode Hotkey = KeyCode.F8;
    static readonly DevPanelModel Model = new();
    static Canvas canvas;
    static Text view;
    static bool open;
    static string waiting;          // 正在等结果的名字
    static float waitSince;

    public static void Tick()
    {
        try
        {
            if (!DevConsole.Enabled) return;
            if (Input.GetKeyDown(Hotkey)) { open = !open; Refresh(); }
            if (waiting != null)
            {
                var r = DevConsole.ReadResult(waiting);
                if (r != null)
                {
                    Model.AddOutput(r.Replace("=== gfmod exec done: ok ===", "").Replace("=== gfmod exec done: error ===", "[错误]").TrimEnd('\n'));
                    waiting = null;
                    Refresh();
                }
                else if (Time.unscaledTime - waitSince > 60f) { Model.AddOutput("[超时] 60 秒没有结果（逻辑层没加载？）"); waiting = null; Refresh(); }
            }

            if (!open) return;
            if (Input.GetKeyDown(KeyCode.Escape)) { open = false; Refresh(); return; }
            var changed = false;
            var typed = Input.inputString;
            if (!string.IsNullOrEmpty(typed)) { Model.Type(typed); changed = true; }
            if (Input.GetKeyDown(KeyCode.Backspace)) { changed = true; }     // inputString 里已含 '\b'，这里只为刷新
            if (Input.GetKeyDown(KeyCode.UpArrow)) { Model.HistoryUp(); changed = true; }
            if (Input.GetKeyDown(KeyCode.DownArrow)) { Model.HistoryDown(); changed = true; }
            if (Input.GetKeyDown(KeyCode.Return) || Input.GetKeyDown(KeyCode.KeypadEnter))
            {
                if (Input.GetKey(KeyCode.LeftShift) || Input.GetKey(KeyCode.RightShift)) Model.NewLine();
                else
                {
                    var src = Model.Submit();
                    if (src != null && waiting == null)
                    {
                        Model.AddOutput(">>> " + src.Replace("\n", "\n... "));
                        waiting = DevConsole.SubmitSource(src, !src.Contains("\n"));
                        waitSince = Time.unscaledTime;
                    }
                }
                changed = true;
            }

            if (changed) Refresh();
        }
        catch (Exception e)
        {
            Plugin.L?.LogError($"开发面板出错: {e.Message}");
            open = false;
        }
    }

    static void Refresh()
    {
        if (!open) { if (canvas != null) canvas.gameObject.SetActive(false); return; }
        if (canvas == null)
        {
            canvas = UiKit.NewOverlayCanvas("gfmod_devpanel", 300);
            UiKit.NewImage(canvas.transform, "bg", null, new Color(0f, 0f, 0f, 0.8f), new Vector2(1500, 560), new Vector2(0, -250));
            view = UiKit.NewText(canvas.transform, "text", "", 22, Color.white, new Vector2(1460, 520), new Vector2(0, -250), TextAnchor.LowerLeft);
        }

        canvas.gameObject.SetActive(true);
        var sb = new StringBuilder();
        foreach (var line in Model.Output) sb.Append(line).Append('\n');
        sb.Append(waiting != null ? "（执行中…）" : ">>> " + Model.Text.Replace("\n", "\n... ") + "_");
        view.text = sb.ToString();
    }
}
