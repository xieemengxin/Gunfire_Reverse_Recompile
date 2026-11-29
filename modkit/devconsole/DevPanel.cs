// 游戏内开发控制台（热键缺省 F8）。
//  * 输入用 Unity 的 InputField（支持光标、选择、粘贴）；单行：回车执行（交互式 single 模式，表达式的值自动回显）；
//    F9 切到多行：回车换行，Ctrl+回车执行整段脚本；上下键（单行时）翻历史；PageUp / PageDown / 鼠标滚轮滚动输出；F10 把最近一次输出写进剪贴板；Esc 或热键关闭。
//  * 打开时游戏输入被屏蔽（DevInputBlock 跳过按键分发与视角更新），鼠标指针经 CursorManager 的原因表解锁并显示。
using System;
using System.Text;
using GFMod.Loader;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace GFMod.DevConsole;

static class DevPanel
{
    const string Reason = "gfmod_devconsole";
    const int VisibleLines = 20;

    public static KeyCode Hotkey = KeyCode.F8;
    public static bool Open { get; private set; }

    static readonly DevPanelModel Model = new();
    static Canvas canvas;
    static Text outView, hint;
    static InputField input;
    static bool multiline;
    static int running;

    public static void Tick()
    {
        try
        {
            if (!DevHost.Enabled) return;
            if (Input.GetKeyDown(Hotkey) || (Open && Input.GetKeyDown(KeyCode.Escape))) { SetOpen(!Open); return; }
            if (!Open) return;
            if (!input.isFocused) input.ActivateInputField();      // 单行回车会让输入框失焦，下一帧接回来
            var ctrl = Input.GetKey(KeyCode.LeftControl) || Input.GetKey(KeyCode.RightControl);
            var changed = false;
            if (Input.GetKeyDown(KeyCode.F9)) { SetMultiline(!multiline); changed = true; }
            if (Input.GetKeyDown(KeyCode.F10)) { Copy(); changed = true; }
            if (Input.GetKeyDown(KeyCode.PageUp)) { Model.ScrollBy(VisibleLines - 2); changed = true; }
            if (Input.GetKeyDown(KeyCode.PageDown)) { Model.ScrollBy(-(VisibleLines - 2)); changed = true; }
            var wheel = Input.mouseScrollDelta.y;
            if (Math.Abs(wheel) > 0.01f) { Model.ScrollBy((int)Math.Round(wheel * 3)); changed = true; }
            if (!multiline && Input.GetKeyDown(KeyCode.UpArrow)) { input.text = Model.HistoryUp(input.text); input.caretPosition = input.text.Length; }
            if (!multiline && Input.GetKeyDown(KeyCode.DownArrow)) { input.text = Model.HistoryDown(input.text); input.caretPosition = input.text.Length; }
            if (Input.GetKeyDown(KeyCode.Return) || Input.GetKeyDown(KeyCode.KeypadEnter))
            {
                if (!multiline) Submit(input.text, CompileMode.Single);
                else if (ctrl) Submit(input.text.TrimEnd('\n', '\r'), CompileMode.File);
                changed = true;
            }

            if (changed) Redraw();
        }
        catch (Exception e)
        {
            DevApi.LogError($"开发面板出错: {e}");
            SetOpen(false);
        }
    }

    static void Submit(string text, CompileMode mode)
    {
        if (string.IsNullOrWhiteSpace(text)) { input.text = ""; return; }
        Model.AddHistory(text);
        Model.AddOutput(">>> " + text.Replace("\n", "\n... "));
        input.text = "";
        running++;
        DevHost.Submit(text, mode, (output, ok) =>
        {
            running--;
            Model.SetResult(ok ? output : output + (output.EndsWith("\n") ? "" : "\n") + "[出错]");
            if (Open) Redraw();
        });
    }

    static void SetMultiline(bool on)
    {
        multiline = on;
        input.lineType = on ? InputField.LineType.MultiLineNewline : InputField.LineType.SingleLine;
        Model.ResetNav();
    }

    static void Copy()
    {
        GUIUtility.systemCopyBuffer = Model.LastOutput;
        Model.AddOutput("[已复制最近一次输出（" + Model.LastOutput.Length + " 字符）]");
    }

    static void SetOpen(bool on)
    {
        Open = on;
        var cursor = CursorManager.Instance;
        if (on)
        {
            Build();
            canvas.gameObject.SetActive(true);
            if (cursor != null) { cursor.AddShowReason(Reason); cursor.AddNoLockReason(Reason); }
            if (EventSystem.current != null) EventSystem.current.SetSelectedGameObject(input.gameObject);
            input.ActivateInputField();
            Redraw();
        }
        else
        {
            if (cursor != null) { cursor.RemoveShowReason(Reason); cursor.RemoveNoLockReason(Reason); }
            if (canvas != null) canvas.gameObject.SetActive(false);
            if (EventSystem.current != null && input != null && EventSystem.current.currentSelectedGameObject == input.gameObject) EventSystem.current.SetSelectedGameObject(null);
        }
    }

    static void Redraw()
    {
        var sb = new StringBuilder();
        foreach (var line in Model.Visible(VisibleLines)) sb.Append(line).Append('\n');
        if (running > 0) sb.Append("（执行中…）\n");
        outView.text = sb.ToString();
        hint.text = (multiline ? "多行：回车换行，Ctrl+回车执行" : "单行：回车执行") + "   F9 切换单行/多行   上下键 历史   PgUp/PgDn/滚轮 滚动   F10 复制最近输出   Esc 关闭";
    }

    static void Build()
    {
        if (canvas != null) return;
        canvas = UiKit.NewOverlayCanvas("gfmod_devconsole", 300);
        canvas.gameObject.AddComponent<GraphicRaycaster>();
        UiKit.NewImage(canvas.transform, "bg", null, new Color(0f, 0f, 0f, 0.88f), new Vector2(1700, 760), new Vector2(0, -150));
        outView = UiKit.NewText(canvas.transform, "out", "", 20, new Color(0.9f, 0.95f, 0.9f), new Vector2(1660, 560), new Vector2(0, -60), TextAnchor.LowerLeft);
        hint = UiKit.NewText(canvas.transform, "hint", "", 16, new Color(0.6f, 0.7f, 0.8f), new Vector2(1660, 24), new Vector2(0, -355), TextAnchor.MiddleLeft);
        var box = UiKit.NewImage(canvas.transform, "inputbox", null, new Color(0.14f, 0.16f, 0.2f, 1f), new Vector2(1660, 100), new Vector2(0, -420));
        box.raycastTarget = true;
        var txt = UiKit.NewText(box.transform, "text", "", 22, Color.white, new Vector2(1630, 90), Vector2.zero, TextAnchor.UpperLeft);
        txt.supportRichText = false;
        txt.horizontalOverflow = HorizontalWrapMode.Wrap;
        txt.verticalOverflow = VerticalWrapMode.Truncate;
        input = box.gameObject.AddComponent<InputField>();
        input.textComponent = txt;
        input.lineType = InputField.LineType.SingleLine;
        input.characterLimit = 0;
        canvas.gameObject.SetActive(false);
    }
}
