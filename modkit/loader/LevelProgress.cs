// 插入关序后客户端关卡进度显示的纯逻辑部分（不碰 Unity，离线可测）：读逻辑层回报里的 level_inserts、
// 判断某个进度面板要不要补节点、补几个、新节点摆在哪、"第几关"的横幅取哪个特效。
// 依据与数据来源见 modkit/docs/level_insert.md "客户端显示"。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>一幕的插入情况（逻辑层回报 level_inserts[层]）。</summary>
sealed class LayerInsert
{
    public int OrigSize;                         // 原版战斗关数（CtrlSize）
    public int Size;                             // 插入后的战斗关数
    public int[] Inserted = Array.Empty<int>();  // 插入的新关序
    public Dictionary<int, int> ToOrig = new();  // 新关序 -> 原关序（0 = 准备室，Size+1 = Boss 位）
    public int Extra => Size - OrigSize;
}

static class LevelProgress
{
    static Dictionary<int, LayerInsert> layers = new();

    /// <summary>解析回报根对象里的 level_inserts；没有这个字段（旧运行时 / 没有插入）得到空表。</summary>
    public static Dictionary<int, LayerInsert> Parse(JsonElement report)
    {
        var result = new Dictionary<int, LayerInsert>();
        if (report.ValueKind != JsonValueKind.Object || !report.TryGetProperty("level_inserts", out var all) || all.ValueKind != JsonValueKind.Object)
            return result;
        foreach (var layer in all.EnumerateObject())
        {
            if (!int.TryParse(layer.Name, out var number) || layer.Value.ValueKind != JsonValueKind.Object) continue;
            var v = layer.Value;
            if (!v.TryGetProperty("orig_size", out var o) || !v.TryGetProperty("size", out var s) || o.ValueKind != JsonValueKind.Number || s.ValueKind != JsonValueKind.Number) continue;
            var item = new LayerInsert { OrigSize = o.GetInt32(), Size = s.GetInt32() };
            if (item.Extra <= 0) continue;
            if (v.TryGetProperty("inserted", out var ins) && ins.ValueKind == JsonValueKind.Array)
                item.Inserted = ins.EnumerateArray().Where(e => e.ValueKind == JsonValueKind.Number).Select(e => e.GetInt32()).ToArray();
            if (v.TryGetProperty("to_orig", out var map) && map.ValueKind == JsonValueKind.Object)
                foreach (var p in map.EnumerateObject())
                    if (int.TryParse(p.Name, out var k) && p.Value.ValueKind == JsonValueKind.Number) item.ToOrig[k] = p.Value.GetInt32();
            result[number] = item;
        }
        return result;
    }

    public static void Set(Dictionary<int, LayerInsert> parsed) => layers = parsed ?? new();

    public static LayerInsert For(int layer) => layers.TryGetValue(layer, out var v) ? v : null;

    public static bool Any => layers.Count > 0;

    public static string Describe() => layers.Count == 0
        ? "无"
        : string.Join("；", layers.OrderBy(p => p.Key).Select(p => $"第 {p.Key} 幕 {p.Value.OrigSize}→{p.Value.Size} 关（新关序 {string.Join(",", p.Value.Inserted)}）"));

    /// <summary>新关序对应的原版关序（日志用）；未知返回 -1。</summary>
    public static int OriginalOf(int layer, int level)
    {
        var ins = For(layer);
        if (ins == null) return level;
        return ins.ToOrig.TryGetValue(level, out var o) ? o : -1;
    }

    /// <summary>
    /// 加载界面的进度条：预制体里有 nodeCount 个节点（0 = 准备室，1..n-2 = 小关，n-1 = Boss），服务端包里的 MaxLevel（= 小关数 + Boss）是 maxLevelCnt。
    /// 原版两者总是 nodeCount == maxLevelCnt + 1。返回要补的节点数（0 = 不动）与原因（写日志）。
    /// 只有回报里这一幕确有插入、并且服务端关数恰好等于"预制体节点数 + 插入数"时才补；对不上一律不动（不是主线、或不是同一个预制体）。
    /// </summary>
    public static (int Extra, string Why) PlanNodes(LayerInsert ins, int nodeCount, int maxLevelCnt)
    {
        if (ins == null) return (0, "这一幕没有插入关序");
        var need = maxLevelCnt + 1;
        if (nodeCount < 3) return (0, $"节点数 {nodeCount} 太少，不是 准备关+小关+Boss 的结构");
        if (need == nodeCount) return (0, "节点数已等于服务端关数+1");
        if (need - nodeCount != ins.Extra) return (0, $"服务端关数+1={need}，节点 {nodeCount}，差 {need - nodeCount} 与回报的插入数 {ins.Extra} 不符");
        return (ins.Extra, "补节点");
    }

    /// <summary>
    /// 补节点后的横向位置。xs 是现有节点 0..n-1 的 x（n-1 是 Boss）；返回 n+extra 个：准备关与 Boss 不动，
    /// 小关在原来第一个小关与最后一个小关之间等距重排（这样补节点后整条进度条的总长度不变）。只有一个小关时在它与 Boss 之间等距。
    /// </summary>
    public static float[] Spread(IReadOnlyList<float> xs, int extra)
    {
        var n = xs.Count;
        if (extra <= 0) return xs.ToArray();
        var total = n + extra;
        var r = new float[total];
        r[0] = xs[0];
        r[total - 1] = xs[n - 1];
        var interior = total - 2;
        var first = xs[1];
        var last = n - 2 >= 2 ? xs[n - 2] : xs[n - 1];
        var denom = n - 2 >= 2 ? interior - 1 : interior;       // 只有一个小关：first..Boss 之间等分，最后一个小关不挨着 Boss
        for (var i = 1; i <= interior; i++)
            r[i] = denom == 0 ? first : first + (last - first) * (i - 1) / denom;
        return r;
    }

    /// <summary>
    /// 战斗内关卡进度牌（WarLevelInfo_logic，子节点 point_1..point_N）：现有的最大序号 existingMax，服务端关数 maxLevelCnt；
    /// 只在回报有这一幕且 maxLevelCnt == 原版关数(OrigSize+1)+Extra 时，把 existingMax+1..maxLevelCnt 补出来。
    /// </summary>
    public static (int From, int To, string Why) PlanHud(LayerInsert ins, int existingMax, int maxLevelCnt)
    {
        if (ins == null) return (0, 0, "这一幕没有插入关序");
        var vanilla = ins.OrigSize + 1;
        if (maxLevelCnt != vanilla + ins.Extra) return (0, 0, $"服务端关数 {maxLevelCnt} 不是 {vanilla}+{ins.Extra}");
        if (existingMax >= maxLevelCnt) return (0, 0, $"节点已有 {existingMax} 个，够用");
        return (existingMax + 1, maxLevelCnt, "补节点");
    }

    /// <summary>
    /// 进关"第 X-Y 关"横幅（levelnotifydata 的 Fight[关序] = mapeffect 号）缺了新关序时取哪个。
    /// 原版每幕的一组 mapeffect 号连续：Fight 1..5 与 Boss（第 6 个），即 第 k 关的号 = Boss 的号 - (6 - k)，其中并不是每个号都有（第 3、4 幕只做了前几关的图）。
    /// exists(号, k) 由调用方按客户端表核对该号对应的图是不是"第 layer 幕第 k 关"。不存在时沿用前一关的号。
    /// </summary>
    public static int PickBanner(IReadOnlyDictionary<int, int> fight, int boss, int k, Func<int, bool> exists)
    {
        if (fight.TryGetValue(k, out var own) && own != 0) return own;
        var candidate = boss - (6 - k);
        if (k >= 1 && k <= 5 && boss != 0 && exists(candidate)) return candidate;
        for (var j = k - 1; j >= 1; j--)
            if (fight.TryGetValue(j, out var prev) && prev != 0) return prev;
        return 0;
    }

    // ---- 加载界面进度条背景图（bar_bg_loading_shenhe*）：图里自带"准备关图标 + 若干小关图标 (+ Boss 图标)"，叠在上面的 point/<n> 节点只是亮起的覆盖层 ----

    /// <summary>背景图里按列找出的图标。Segs 是每个图标占的列区间 [起, 止]（含）；BossBaked：最后一个是否 Boss 图标（有些背景图不画 Boss）。</summary>
    public sealed class BakedIcons
    {
        public List<(int Start, int End)> Segs = new();
        public bool BossBaked;
        public int NormalFirst => 1;
        public int NormalLast => BossBaked ? Segs.Count - 2 : Segs.Count - 1;
        public int NormalCount => NormalLast - NormalFirst + 1;
    }

    /// <summary>每列不透明像素数（alpha&gt;40）。px 每个元素是 RGBA 打包（a 在最高字节），行优先、下标 y*w+x。</summary>
    public static int[] ColumnCounts(uint[] px, int w, int h)
    {
        var counts = new int[w];
        for (var y = 0; y < h; y++)
            for (var x = 0; x < w; x++)
                if ((px[y * w + x] >> 24) > 40) counts[x]++;
        return counts;
    }

    /// <summary>
    /// 在列计数里找图标：连线那种细条（列计数 = 线粗）占大多数，图标列明显更高；相隔 ≤ 14 列的合成一个图标（准备关图标是两段）。
    /// 图标数必须是 nodeCount（Boss 画在图里）或 nodeCount-1（Boss 只作为节点覆盖层出现），否则返回 null（不认识的图）。
    /// </summary>
    public static BakedIcons FindIcons(int[] counts, int nodeCount)
    {
        var nonzero = counts.Where(c => c > 0).OrderBy(c => c).ToArray();
        if (nonzero.Length == 0) return null;
        var thickness = nonzero[nonzero.Length / 2];
        var raw = new List<(int, int)>();
        var start = -1;
        for (var x = 0; x <= counts.Length; x++)
        {
            var big = x < counts.Length && counts[x] > thickness + 3;
            if (big && start < 0) start = x;
            if (!big && start >= 0) { raw.Add((start, x - 1)); start = -1; }
        }

        var icons = new BakedIcons();
        foreach (var (a, b) in raw)
        {
            if (icons.Segs.Count > 0 && a - icons.Segs[^1].End <= 14) icons.Segs[^1] = (icons.Segs[^1].Start, b);
            else icons.Segs.Add((a, b));
        }

        if (icons.Segs.Count == nodeCount) icons.BossBaked = true;
        else if (icons.Segs.Count != nodeCount - 1) return null;
        return icons.NormalCount >= 2 ? icons : null;
    }

    /// <summary>n 个中心，首尾固定、中间等距。</summary>
    public static float[] EvenCenters(float first, float last, int n)
    {
        var r = new float[n];
        for (var i = 0; i < n; i++) r[i] = n == 1 ? first : first + (last - first) * i / (n - 1);
        return r;
    }

    /// <summary>
    /// 重画背景：准备关图标与 Boss 图标（若有）原样，其间先铺满连线列，再把小关图标按新的等距中心贴回去（小关多 extra 个）。
    /// 图宽高不变（整条进度条的总长度与原版一致，填充条、滑块都不用动）。
    /// </summary>
    public static uint[] Recompose(uint[] src, int w, int h, BakedIcons icons, int extra)
    {
        var dst = (uint[])src.Clone();
        var first = icons.Segs[0];
        var normalFirst = icons.Segs[icons.NormalFirst];
        var normalLast = icons.Segs[icons.NormalLast];
        var lineCol = (first.End + normalFirst.Start) / 2;
        var fillFrom = first.End + 1;
        var fillTo = icons.BossBaked ? icons.Segs[^1].Start - 1 : w - 1;
        for (var x = fillFrom; x <= fillTo; x++)
            for (var y = 0; y < h; y++) dst[y * w + x] = src[y * w + lineCol];

        var tileW = normalFirst.End - normalFirst.Start + 1;
        var centers = EvenCenters((normalFirst.Start + normalFirst.End) / 2f, (normalLast.Start + normalLast.End) / 2f, icons.NormalCount + extra);
        foreach (var c in centers)
        {
            var x0 = (int)MathF.Round(c - tileW / 2f);
            for (var dx = 0; dx < tileW; dx++)
            {
                var x = x0 + dx;
                if (x < fillFrom || x > fillTo) continue;
                for (var y = 0; y < h; y++) dst[y * w + x] = src[y * w + normalFirst.Start + dx];
            }
        }

        return dst;
    }
}
