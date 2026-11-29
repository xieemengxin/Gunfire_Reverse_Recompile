// 截图诊断的纯逻辑（不碰 Unity，离线可测）：标记文件内容 -> 间隔；哪些旧截图该删。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace GFMod.Loader;

static class ShotPolicy
{
    public const int Keep = 40;

    /// <summary>标记文件内容：空 / 非数字 / 不是正数 / 太大 -> 缺省 2 秒。</summary>
    public static float ParseInterval(string text)
    {
        return float.TryParse((text ?? "").Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out var v) && v > 0 && v < 3600 ? v : 2f;
    }

    /// <summary>文件名以时间戳开头，按名字升序即时间顺序；超过 keep 张时返回最旧的那些。</summary>
    public static List<string> ToDelete(IEnumerable<string> names, int keep = Keep)
    {
        var sorted = names.OrderBy(n => n, StringComparer.Ordinal).ToList();
        return sorted.Count > keep ? sorted.Take(sorted.Count - keep).ToList() : new List<string>();
    }
}
