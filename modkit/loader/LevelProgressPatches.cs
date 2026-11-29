// 插入关序后，客户端三处按"一幕几关"画的界面（逻辑见 LevelProgress.cs，依据见 modkit/docs/level_insert.md）：
//  1. 加载界面的关卡进度条（SceneProNew_logic，预制体 res/uipc/loading/new/lay_N 里的 SceneProNew/point_schedule，节点 0..n-1 写死在预制体里）
//  2. 战斗内关卡进度牌（WarLevelInfo_logic，子节点 point_1..point_N）——位置未能在资源里确认，补节点只是按现有两个节点外推，日志会记录结构
//  3. 进关"第 X-Y 关"横幅（ThreeDObjData.GetPrefabInfo 返回的 Fight[关序]，缺的补上）
// 没有插入（回报里没有 level_inserts）时三处都什么也不做。
using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class LevelProgressUi
{
    /// <summary>当前这次进关的服务端信息（WarCache.LevelInfo）；取不到返回 null。</summary>
    public static (int Layer, int Cur, int Max)? Current()
    {
        var info = WarCache.LevelInfo;
        return info == null ? null : (info.CurLayer, info.CurLevel, info.MaxLevelCnt);
    }

    static List<Transform> Children(Transform t)
    {
        var list = new List<Transform>();
        for (var i = 0; i < t.childCount; i++) list.Add(t.GetChild(i));
        return list;
    }

    static string Dump(Transform t) => string.Join(",", Children(t).Select(c =>
    {
        var rt = c.GetComponent<RectTransform>();
        return rt != null ? $"{c.name}@{rt.anchoredPosition.x:0}" : c.name;
    }));

    /// <summary>加载界面：对 SceneProNew 下每个带 bar/point 的子节点（点位容器）补节点。必须在组件原版 Awake 之前做——Awake 按子节点名与位置算进度表。</summary>
    public static void AdjustLoading(UIScript.SceneProNew_logic panel)
    {
        var root = panel.transform;
        var cur = Current();
        for (var i = 0; i < root.childCount; i++)
        {
            var schedule = root.GetChild(i);
            var point = schedule.Find("bar/point");
            if (point == null) continue;
            var nodes = Children(point);
            var names = string.Join(",", nodes.Select(n => n.name));
            var layer = cur?.Layer ?? -1;
            var (extra, why) = cur == null
                ? (0, "WarCache.LevelInfo 还没有")
                : LevelProgress.PlanNodes(LevelProgress.For(layer), nodes.Count, cur.Value.Max);
            var back = $"进度面板[加载] 根={root.name}/{schedule.name} 节点 {nodes.Count} 个 [{names}] 幕={layer} 当前关={cur?.Cur} 服务端关数={cur?.Max} 回报={LevelProgress.Describe()}";
            if (extra == 0)
            {
                Plugin.L.LogInfo($"{back} -> 不调整（{why}）");
                continue;
            }

            try
            {
                var bg = BakeBackground(schedule, nodes.Count, extra);
                var ok = Grow(point, nodes, extra);
                Plugin.L.LogInfo($"{back} -> 补 {extra} 个节点，现为 [{Dump(point)}]{(ok ? "" : "（失败，保持原样）")}；背景图：{bg}");
            }
            catch (Exception e)
            {
                Plugin.L.LogError($"{back} -> 补节点出错: {e}");
            }
        }
    }


    static readonly Dictionary<string, Sprite> BackgroundCache = new();

    /// <summary>
    /// 进度条背景（point_schedule 自己的 Image）是一张图，里面画着准备关、各小关（、Boss）的灰色图标；point/&lt;n&gt; 只是叠在上面亮起的覆盖层。
    /// 所以补节点还得把背景图里的小关图标也多画一个：读出原图像素，重画（LevelProgress.Recompose）后换成新 Sprite。返回给日志的说明。
    /// </summary>
    static string BakeBackground(Transform schedule, int nodeCount, int extra)
    {
        var image = schedule.GetComponent<Image>();
        var src = image?.sprite;
        if (src == null) return "没有 Image/sprite，未重画";
        var key = $"{src.name}|{nodeCount}|{extra}";
        if (BackgroundCache.TryGetValue(key, out var cached))
        {
            image.sprite = cached;
            return $"沿用已重画的 {key}";
        }

        if (src.packingRotation != SpritePackingRotation.None) return $"{src.name} 在图集里旋转存放，未重画";
        var rect = src.textureRect;
        int w = (int)rect.width, h = (int)rect.height;
        var px = ReadPixels(src.texture, rect, w, h);
        var icons = LevelProgress.FindIcons(LevelProgress.ColumnCounts(px, w, h), nodeCount);
        if (icons == null) return $"{src.name} {w}x{h} 里的图标数与节点数 {nodeCount} 对不上，未重画";
        var recomposed = LevelProgress.Recompose(px, w, h, icons, extra);
        var colors = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Color32>(recomposed.Length);
        for (var i = 0; i < recomposed.Length; i++)
        {
            var c = recomposed[i];
            colors[i] = new Color32((byte)(c & 255), (byte)((c >> 8) & 255), (byte)((c >> 16) & 255), (byte)(c >> 24));
        }

        var tex = new Texture2D(w, h, TextureFormat.RGBA32, false) { hideFlags = HideFlags.HideAndDontSave, name = src.name + "_gfmod" };
        tex.SetPixels32(colors);
        tex.Apply();
        var sprite = Sprite.Create(tex, new Rect(0, 0, w, h), new Vector2(0.5f, 0.5f), 100f);
        sprite.hideFlags = HideFlags.HideAndDontSave;
        sprite.name = src.name + "_gfmod";
        BackgroundCache[key] = sprite;
        image.sprite = sprite;
        return $"{src.name} {w}x{h}：图标 {icons.Segs.Count} 个（小关 {icons.NormalCount}），重画为小关 {icons.NormalCount + extra}";
    }

    static uint[] ReadPixels(Texture texture, Rect rect, int w, int h)
    {
        // 图集纹理通常不可读：先 Blit 到临时 RenderTexture 再 ReadPixels
        var rt = RenderTexture.GetTemporary(texture.width, texture.height, 0, RenderTextureFormat.ARGB32);
        var previous = RenderTexture.active;
        try
        {
            Graphics.Blit(texture, rt);
            RenderTexture.active = rt;
            var copy = new Texture2D(w, h, TextureFormat.RGBA32, false);
            copy.ReadPixels(new Rect(rect.x, rect.y, w, h), 0, 0);
            copy.Apply();
            var colors = copy.GetPixels32();
            var px = new uint[w * h];
            for (var i = 0; i < px.Length; i++)
            {
                var c = colors[i];
                px[i] = (uint)(c.r | (c.g << 8) | (c.b << 16) | (c.a << 24));
            }

            UnityEngine.Object.Destroy(copy);
            return px;
        }
        finally
        {
            RenderTexture.active = previous;
            RenderTexture.ReleaseTemporary(rt);
        }
    }

    /// <summary>面板运行时的子树（节点名、是否激活、位置尺寸、Image 的 sprite / 颜色），一行一个节点。</summary>
    public static void DumpTree(Transform root, string title)
    {
        var lines = new List<string>();
        void Walk(Transform t, int depth)
        {
            var rt = t.GetComponent<RectTransform>();
            var img = t.GetComponent<Image>();
            var pos = rt != null ? $" pos=({rt.anchoredPosition.x:0},{rt.anchoredPosition.y:0}) size=({rt.sizeDelta.x:0},{rt.sizeDelta.y:0})" : "";
            var im = img != null ? $" Image(sprite={img.sprite?.name} on={img.enabled} col={img.color.r:0.00},{img.color.g:0.00},{img.color.b:0.00},{img.color.a:0.00})" : "";
            lines.Add($"{new string(' ', depth * 2)}{t.name}{(t.gameObject.activeSelf ? "" : " [off]")}{pos}{im}");
            if (depth >= 6) return;
            for (var i = 0; i < t.childCount; i++) Walk(t.GetChild(i), depth + 1);
        }

        Walk(root, 0);
        Plugin.L.LogInfo($"{title} 子树：\n{string.Join("\n", lines)}");
    }

    static readonly HashSet<int> Dumped = new();

    public static void DumpOnce(UIScript.SceneProNew_logic panel)
    {
        if (!Dumped.Add(panel.GetInstanceID())) return;
        DumpTree(panel.transform, $"进度面板[加载] 实例 {panel.GetInstanceID()} 根={panel.transform.name}");
    }

    static bool Grow(Transform point, List<Transform> nodes, int extra)
    {
        // 节点名必须是 0..n-1 的整数且互不相同（原版 Awake 就是 int.Parse 子节点名）
        var byIndex = new Dictionary<int, Transform>();
        foreach (var n in nodes)
            if (!int.TryParse(n.name, out var k) || !byIndex.TryAdd(k, n)) return false;
        var count = nodes.Count;
        for (var i = 0; i < count; i++)
            if (!byIndex.ContainsKey(i)) return false;
        var rects = byIndex.ToDictionary(p => p.Key, p => p.Value.GetComponent<RectTransform>());
        if (rects.Values.Any(r => r == null)) return false;

        var xs = Enumerable.Range(0, count).Select(i => rects[i].anchoredPosition.x).ToArray();
        var positions = LevelProgress.Spread(xs, extra);
        var template = byIndex[count - 2];
        var templateY = rects[count - 2].anchoredPosition.y;
        var boss = byIndex[count - 1];

        boss.name = (count + extra - 1).ToString();                       // Boss 挪到最后一个序号
        for (var j = 0; j < extra; j++)
        {
            var clone = UnityEngine.Object.Instantiate(template.gameObject, point);
            clone.name = (count - 1 + j).ToString();
            clone.transform.SetSiblingIndex(template.GetSiblingIndex() + 1 + j);
            byIndex[count - 1 + j] = clone.transform;
        }

        byIndex[count + extra - 1] = boss;
        for (var i = 1; i < count + extra - 1; i++)
        {
            var rt = byIndex[i].GetComponent<RectTransform>();
            rt.anchoredPosition = new Vector2(positions[i], templateY);
        }

        return true;
    }

    /// <summary>战斗内进度牌：补 point_(existingMax+1..maxLevelCnt)。</summary>
    public static void AdjustHud(WarLevelInfo_logic hud)
    {
        var cur = Current();
        var root = hud.transform;
        var existing = 0;
        while (root.Find("point_" + (existing + 1)) != null) existing++;
        var layer = cur?.Layer ?? -1;
        var (from, to, why) = cur == null
            ? (0, 0, "WarCache.LevelInfo 还没有")
            : LevelProgress.PlanHud(LevelProgress.For(layer), existing, cur.Value.Max);
        var back = $"进度面板[战斗内] 根={root.name} 已有 point_1..point_{existing} 其余子节点 [{Dump(root)}] 幕={layer} 当前关={cur?.Cur} 服务端关数={cur?.Max}";
        if (to == 0)
        {
            Plugin.L.LogInfo($"{back} -> 不调整（{why}）");
            return;
        }

        try
        {
            var last = root.Find("point_" + existing);
            var prev = root.Find("point_" + (existing - 1));
            if (last == null)
            {
                Plugin.L.LogInfo($"{back} -> 没有可复制的节点，不调整");
                return;
            }

            var step = prev != null ? last.localPosition - prev.localPosition : new Vector3(40, 0, 0);
            for (var i = from; i <= to; i++)
            {
                var clone = UnityEngine.Object.Instantiate(last.gameObject, root);
                clone.name = "point_" + i;
                clone.transform.localPosition = last.localPosition + step * (i - existing);
            }

            Plugin.L.LogInfo($"{back} -> 补 point_{from}..point_{to}，现为 [{Dump(root)}]");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"{back} -> 补节点出错: {e}");
        }
    }

    /// <summary>横幅表 Fight[关序]：补上新关序缺的项。</summary>
    public static void FixBanner(int layer, DataHelper.CWarNumberInfo info)
    {
        var ins = LevelProgress.For(layer);
        if (ins == null || info == null || info.Fight == null) return;
        var fight = new Dictionary<int, int>();
        foreach (var p in info.Fight) if (int.TryParse(p.Key, out var k)) fight[k] = p.Value;
        var changed = new List<string>();
        for (var k = 1; k <= ins.Size; k++)
        {
            if (fight.TryGetValue(k, out var had) && had != 0) continue;
            var id = LevelProgress.PickBanner(fight, info.Boss, k, candidate => BannerIs(candidate, layer, k));
            if (id == 0) continue;
            info.Fight[k.ToString()] = id;
            fight[k] = id;
            changed.Add($"{k}:{id}");
        }

        if (changed.Count > 0 && Logged.Add(layer))
            Plugin.L.LogInfo($"进关横幅：第 {layer} 幕补 Fight[{string.Join(",", changed)}]（Boss={info.Boss}）");
    }

    static readonly HashSet<int> Logged = new();

    static bool BannerIs(int mapEffectId, int layer, int k)
    {
        var effect = Singleton<DataHelper.MapEffectData>.Instance?.GetData(mapEffectId);
        if (effect == null) return false;
        var path = Singleton<DataHelper.EffectData>.Instance?.GetEffectPath(effect.MapEffectPathID);
        return path != null && path.EndsWith($"_{layer}_{k}", StringComparison.OrdinalIgnoreCase);
    }
}

// 加载界面：原版 Awake 之前补节点
[HarmonyPatch(typeof(UIScript.SceneProNew_logic), nameof(UIScript.SceneProNew_logic.Awake))]
static class LoadingProgressAwakePatch
{
    static void Prefix(UIScript.SceneProNew_logic __instance)
    {
        if (!LevelProgress.Any) return;
        try
        {
            LevelProgressUi.AdjustLoading(__instance);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"加载界面进度条处理失败: {e}");
        }
    }
}

// 诊断：每次刷新加载界面时记下它看到的当前关 / 最大关 / 进度表（只在有插入时记，没有插入的局不输出任何东西）
[HarmonyPatch(typeof(UIScript.SceneProNew_logic), "LoadScene")]
static class LoadingProgressLoadPatch
{
    static void Postfix(UIScript.SceneProNew_logic __instance)
    {
        if (!LevelProgress.Any && !ShotService.Enabled) return;
        try
        {
            LevelProgressUi.DumpOnce(__instance);
            ShotService.Request(0.5f, "loading");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"加载界面子树记录失败: {e.Message}");
        }
    }

    static void Prefix(UIScript.SceneProNew_logic __instance)
    {
        if (!LevelProgress.Any && !ShotService.Enabled) return;
        try
        {
            var cur = LevelProgressUi.Current();
            var table = __instance.PointProgress;
            var keys = new List<string>();
            if (table != null) foreach (var p in table) keys.Add($"{p.Key}:{(p.Value == null ? -1 : p.Value.Count)}");
            Plugin.L.LogInfo($"进度面板[加载刷新] 幕={cur?.Layer} 当前关={cur?.Cur}（原版第 {LevelProgress.OriginalOf(cur?.Layer ?? -1, cur?.Cur ?? -1)} 关） 服务端关数={cur?.Max} 进度表(名:节点数)=[{string.Join(",", keys)}]");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"加载界面刷新记录失败: {e.Message}");
        }
    }
}

[HarmonyPatch(typeof(WarLevelInfo_logic), "Start")]
static class HudProgressPatch
{
    static void Prefix(WarLevelInfo_logic __instance)
    {
        if (!LevelProgress.Any) return;
        try
        {
            LevelProgressUi.AdjustHud(__instance);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"战斗内进度牌处理失败: {e}");
        }
    }
}

[HarmonyPatch(typeof(DataHelper.ThreeDObjData), nameof(DataHelper.ThreeDObjData.GetPrefabInfo))]
static class BannerPatch
{
    static void Postfix(int __1, DataHelper.CWarNumberInfo __result)
    {
        if (!LevelProgress.Any) return;
        try
        {
            LevelProgressUi.FixBanner(__1, __result);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"进关横幅处理失败: {e.Message}");
        }
    }
}
