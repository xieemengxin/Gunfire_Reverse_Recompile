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
}
