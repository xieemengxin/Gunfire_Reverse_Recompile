// 自绘关卡进度条的数据模型（纯逻辑，不碰 Unity，离线可测）：节点序列、每个节点的状态、连线是否点亮、布局与缩放、是否启用自绘。
// 绘制在 LevelBarView.cs。节点 = 准备关（关序 0）→ N 个小关（关序 1..N）→ Boss（关序 N+1）；关序与服务端包里的 CurLevel 同一套编号。
using System;
using System.Collections.Generic;
using System.Linq;

namespace GFMod.Loader;

enum BarKind { Begin, Normal, Boss }

enum BarState { Passed, Current, Upcoming }

sealed class BarNode
{
    public int Index;
    public BarKind Kind;
    public BarState State;
    public bool Modded;       // 这一关是 mod 插入的
    public float X;           // 图标中心，相对进度条左端（像素，已含缩放前的版面坐标）
}

sealed class BarSegment
{
    public int From, To;      // 连接的两个节点序号
    public float X0, X1;
    public bool Lit;          // 已走过（到达了 To）
}

sealed class BarModel
{
    public const float Margin = 36f;          // 两端图标中心离进度条边缘
    public const float RefIconWidth = 96f;    // 图标（含高亮光圈）的参考宽度：节点间距小于它时开始缩小图标
    public const float MinScale = 0.35f;

    public List<BarNode> Nodes = new();
    public List<BarSegment> Segments = new();
    public int Current;
    public float Width;
    public float Pitch;                       // 相邻节点中心距
    public float Scale = 1f;                  // 图标与线粗的缩放（节点很多时 < 1）

    /// <summary>图标基础尺寸（像素，缩放前）：与游戏原版进度条的图标一致（icon_begin 57x59、icon_normal2 46x44、Boss 取 64x54）。</summary>
    public static (float W, float H) BaseSize(BarKind kind) => kind switch
    {
        BarKind.Begin => (57f, 59f),
        BarKind.Normal => (46f, 44f),
        _ => (64f, 54f),
    };

    /// <summary>当前关的高亮光圈尺寸（icon_begin1 91x91、icon_normal_loading1 61x60、icon_boss_current1 取 90x84）。</summary>
    public static (float W, float H) GlowSize(BarKind kind) => kind switch
    {
        BarKind.Begin => (91f, 91f),
        BarKind.Normal => (61f, 60f),
        _ => (90f, 84f),
    };

    /// <summary>
    /// smallCount：这一幕的小关数；hasBoss：末尾是否有 Boss 节点；cur：当前关序（超出范围就夹到两端）；
    /// inserted：mod 插入的小关关序（用来加标记）；width：进度条总宽（与原版进度条同宽）。
    /// </summary>
    public static BarModel Build(int smallCount, bool hasBoss, int cur, IEnumerable<int> inserted, float width)
    {
        var small = Math.Max(0, smallCount);
        var count = 1 + small + (hasBoss ? 1 : 0);
        var modded = new HashSet<int>(inserted ?? Array.Empty<int>());
        var m = new BarModel { Width = width, Current = Math.Min(Math.Max(cur, 0), count - 1) };
        var usable = Math.Max(0f, width - 2 * Margin);
        m.Pitch = count > 1 ? usable / (count - 1) : 0f;
        m.Scale = count > 1 ? Math.Min(1f, Math.Max(MinScale, m.Pitch / RefIconWidth)) : 1f;
        for (var i = 0; i < count; i++)
        {
            var kind = i == 0 ? BarKind.Begin : (hasBoss && i == count - 1 ? BarKind.Boss : BarKind.Normal);
            m.Nodes.Add(new BarNode
            {
                Index = i,
                Kind = kind,
                State = i < m.Current ? BarState.Passed : i == m.Current ? BarState.Current : BarState.Upcoming,
                Modded = kind == BarKind.Normal && modded.Contains(i),
                X = count > 1 ? Margin + m.Pitch * i : width / 2f,
            });
        }

        for (var i = 0; i + 1 < count; i++)
            m.Segments.Add(new BarSegment { From = i, To = i + 1, X0 = m.Nodes[i].X, X1 = m.Nodes[i + 1].X, Lit = i + 1 <= m.Current });
        return m;
    }

    /// <summary>日志用：一行写清节点数、当前位置、每个节点的状态（P 已过 / C 当前 / . 未到，大写 M 表示 mod 关）。</summary>
    public string Describe() =>
        $"节点 {Nodes.Count} 个（小关 {Nodes.Count(n => n.Kind == BarKind.Normal)}，Boss {(Nodes.Any(n => n.Kind == BarKind.Boss) ? "有" : "无")}） 当前={Current} 缩放={Scale:0.00} 间距={Pitch:0} [" +
        string.Join(" ", Nodes.Select(n => (n.Modded ? "M" : "") + (n.State == BarState.Passed ? "P" : n.State == BarState.Current ? "C" : "."))) + "]";
}

/// <summary>自绘进度条什么时候启用（加载器 BepInEx 配置 LevelBar.Mode）。</summary>
static class LevelBarPolicy
{
    public enum Mode { Auto, Always, Off }

    public static Mode ParseMode(string text)
    {
        return (text ?? "").Trim().ToLowerInvariant() switch
        {
            "always" or "on" or "true" => Mode.Always,
            "off" or "never" or "false" => Mode.Off,
            _ => Mode.Auto,
        };
    }

    /// <summary>auto：只有这一幕被 mod 改过结构（插入关序、自定义幕）时自绘；always：任何幕都自绘（便于和原版对照）；off：永远用原版。</summary>
    public static bool ShouldUse(Mode mode, bool layerHasInsert, bool customLayer) => mode switch
    {
        Mode.Always => true,
        Mode.Off => false,
        _ => layerHasInsert || customLayer,
    };

    /// <summary>
    /// 这次加载界面该不该显示进度条——沿用原版 SceneProNew_logic.LoadScene 的条件（反汇编）：
    /// 幕号 &lt;= 0（主城等）不显示；非"结算中"时，新旧任一关是隐藏关（LevelType==3）也不显示。
    /// </summary>
    public static bool Visible(int curLayer, bool atReport, int levelType, int oldLevelType)
    {
        if (curLayer <= 0) return false;
        if (!atReport && (levelType == 3 || oldLevelType == 3)) return false;
        return true;
    }
}
