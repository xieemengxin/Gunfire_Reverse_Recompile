// F8 输入面板的纯逻辑（不碰 Unity，离线可测）：输入缓冲（多行）、历史（上下键）、最近若干行输出。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace GFMod.Loader;

sealed class DevPanelModel
{
    public const int MaxOutputLines = 14;
    public const int MaxHistory = 50;

    readonly StringBuilder buf = new();
    readonly List<string> history = new();
    readonly List<string> output = new();
    int histPos = -1;          // -1 = 不在翻历史

    public string Text => buf.ToString();
    public IReadOnlyList<string> Output => output;
    public IReadOnlyList<string> History => history;

    /// <summary>Unity 的 Input.inputString：可打印字符、'\b' 退格、'\n' / '\r' 回车（不在这里处理，由调用方按 Shift 区分），其余控制字符丢掉。</summary>
    public void Type(string typed)
    {
        foreach (var c in typed ?? "")
        {
            if (c == '\b') Backspace();
            else if (c == '\n' || c == '\r') continue;
            else if (c == '\t') { buf.Append("    "); histPos = -1; }
            else if (!char.IsControl(c)) { buf.Append(c); histPos = -1; }
        }
    }

    public void Backspace() { if (buf.Length > 0) buf.Length--; histPos = -1; }
    public void NewLine() { buf.Append('\n'); histPos = -1; }
    public void Clear() { buf.Clear(); histPos = -1; }

    /// <summary>回车提交：返回要执行的源码（空白返回 null），并记进历史（与上一条相同不重复）。</summary>
    public string Submit()
    {
        var text = buf.ToString().Trim('\n', ' ');
        buf.Clear();
        histPos = -1;
        if (text.Length == 0) return null;
        if (history.Count == 0 || history[history.Count - 1] != text) history.Add(text);
        if (history.Count > MaxHistory) history.RemoveAt(0);
        return text;
    }

    /// <summary>上键：更早的历史；到头停住。</summary>
    public void HistoryUp()
    {
        if (history.Count == 0) return;
        histPos = histPos < 0 ? history.Count - 1 : Math.Max(0, histPos - 1);
        Load();
    }

    /// <summary>下键：更近的历史；越过最新一条回到空输入。</summary>
    public void HistoryDown()
    {
        if (histPos < 0) return;
        if (histPos >= history.Count - 1) { Clear(); return; }
        histPos++;
        Load();
    }

    void Load() { buf.Clear(); buf.Append(history[histPos]); }

    /// <summary>追加输出（按行拆开，只留最近 MaxOutputLines 行）。</summary>
    public void AddOutput(string text)
    {
        foreach (var line in (text ?? "").Replace("\r", "").TrimEnd('\n').Split('\n')) output.Add(line);
        if (output.Count > MaxOutputLines) output.RemoveRange(0, output.Count - MaxOutputLines);
    }
}
