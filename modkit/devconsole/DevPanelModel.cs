// F8 面板的纯逻辑（不碰 Unity，离线可测）：输入历史（上下键）、输出行（可滚动）、最近一次输出（复制用）。输入框本身用 Unity 的 InputField。
using System;
using System.Collections.Generic;
using System.Linq;

namespace GFMod.DevConsole;

sealed class DevPanelModel
{
    public const int MaxOutputLines = 500;
    public const int MaxHistory = 50;

    readonly List<string> history = new();
    readonly List<string> output = new();
    int histPos = -1;          // -1 = 不在翻历史
    string draft = "";
    int scroll;                // 0 = 贴着最新；正数 = 往回翻了多少行

    public IReadOnlyList<string> History => history;
    public IReadOnlyList<string> Output => output;
    public string LastOutput { get; private set; } = "";
    public int Scroll => scroll;

    /// <summary>执行时记进历史（与上一条相同不重复）。</summary>
    public void AddHistory(string text)
    {
        histPos = -1;
        if (string.IsNullOrWhiteSpace(text)) return;
        if (history.Count == 0 || history[history.Count - 1] != text) history.Add(text);
        if (history.Count > MaxHistory) history.RemoveAt(0);
    }

    /// <summary>上键：current 是输入框当前内容（第一次翻时存成草稿）；返回要显示的文本，到头停住。</summary>
    public string HistoryUp(string current)
    {
        if (history.Count == 0) return current;
        if (histPos < 0) { draft = current ?? ""; histPos = history.Count - 1; }
        else histPos = Math.Max(0, histPos - 1);
        return history[histPos];
    }

    /// <summary>下键：更近的历史；越过最新一条回到草稿。</summary>
    public string HistoryDown(string current)
    {
        if (histPos < 0) return current;
        if (histPos >= history.Count - 1) { histPos = -1; return draft; }
        histPos++;
        return history[histPos];
    }

    public void ResetNav() { histPos = -1; }

    /// <summary>追加输出（按行拆开，保留最近 MaxOutputLines 行）。</summary>
    public void AddOutput(string text)
    {
        foreach (var line in (text ?? "").Replace("\r", "").TrimEnd('\n').Split('\n')) output.Add(line);
        if (output.Count > MaxOutputLines) output.RemoveRange(0, output.Count - MaxOutputLines);
        scroll = 0;
    }

    /// <summary>一次执行的结果：显示并记为"最近一次输出"（供复制）。</summary>
    public void SetResult(string text)
    {
        LastOutput = text ?? "";
        AddOutput(text);
    }

    /// <summary>往回翻 lines 行（负数往前）；限制在 [0, 总行数 - 1]。</summary>
    public void ScrollBy(int lines) => scroll = Math.Max(0, Math.Min(Math.Max(0, output.Count - 1), scroll + lines));

    /// <summary>当前窗口里的行（最多 count 行；scroll 为 0 时是最新的 count 行）。</summary>
    public List<string> Visible(int count)
    {
        var end = Math.Max(0, output.Count - scroll);
        var start = Math.Max(0, end - count);
        return output.GetRange(start, end - start);
    }
}
