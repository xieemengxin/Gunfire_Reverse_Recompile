// 自绘关卡进度条（绘制部分；数据模型与布局在 LevelBarModel.cs）。
// 入口：LevelBarView.Refresh(panel)，在加载界面（SceneProNew_logic）每次 LoadScene 之后调用（对象池复用的界面每次显示都会走到）。
// 做法：1) 屏蔽原版——给原版 point_schedule 挂一个 CanvasGroup 把 alpha 设 0（不销毁、不改激活状态，原脚本照常跑、取组件不会报空）；
//       2) 在同一个 SceneProNew 下、与原进度条同一块区域（拷贝 point_schedule 的版面）、排在最后（盖在背景之上）建一条自己的：
//          连线（纯色矩形）+ 各节点图标（游戏自己的 icon_* 精灵，灰 / 青着色表示未到 / 已过，当前关加高亮光圈）+ mod 关的小菱形角标（图标本身与普通关同色）。
// 素材：优先取原面板节点上 Image 的 Sprite 引用（Harvest，正在画的这块面板自己用的那张），取不到再按"图集路径/名字"从游戏图集取（AtlasOf，
// 不按名字在已加载 Sprite 里找：icon_begin 在 PanelLoading 与 PanelWarend 两个图集里重名），再取不到就退成纯色方块（日志会写缺哪个）。
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class LevelBarView
{
    internal const string BarName = "gfmod_levelbar";
    const float DefaultWidth = 928f, DefaultHeight = 60f, DefaultY = -62f;
    static readonly Color Gray = new(0.408f, 0.412f, 0.408f, 1f);          // 原版背景里灰色图标 / 连线的颜色
    static readonly Color Teal = new(0.29f, 0.62f, 0.57f, 1f);             // 原版点亮的图标 / 填充条着的颜色
    internal static readonly Color ModLit = new(0.98f, 0.68f, 0.20f, 1f);
    static readonly Color ModDim = new(0.62f, 0.50f, 0.28f, 1f);
    static readonly Color Badge = new(1f, 0.80f, 0.30f, 1f);

    internal static string BaseName(BarKind k) => k switch { BarKind.Begin => "icon_begin", BarKind.Normal => "icon_normal2", _ => "icon_boss0" };
    static string GlowName(BarKind k) => k switch { BarKind.Begin => "icon_begin1", BarKind.Normal => "icon_normal_loading1", _ => "icon_boss_current1" };
    // 结算界面（ScenePro_logic 那一套）的小关图标是 icon_normal1 / icon_normal；加载界面的是 icon_normal2。哪个已加载用哪个
    static readonly string[] NormalFallbacks = { "icon_normal2", "icon_normal1", "icon_normal" };

    static Sprite BaseSprite(BarKind k)
    {
        if (k != BarKind.Normal) return Get(BaseName(k)) ?? (k == BarKind.Boss ? Get(GlowName(k)) : null);
        foreach (var n in NormalFallbacks)          // 先看这块面板自己用的（加载界面 icon_normal2、结算界面 icon_normal1 / icon_normal）
            if (harvested.TryGetValue(n, out var own) && own != null) return own;
        foreach (var n in NormalFallbacks)
        {
            var sp = Get(n);
            if (sp != null) return sp;
        }

        return null;
    }
    static readonly string[] AllSprites = { "icon_begin", "icon_begin1", "icon_normal2", "icon_normal_loading1", "icon_boss0", "icon_boss_current1" };

    // 这些图标所在的图集（game_sprites.json）：icon_normal 只在结算界面的 PanelWarend；icon_begin 两个图集都有，取不到面板上的就用加载界面的那张
    const string LoadingAtlas = "Res/Atlas/PanelLoading/PanelLoading", WarendAtlas = "Res/Atlas/PanelWarend/PanelWarend";
    static string AtlasOf(string name) => name == "icon_normal" ? WarendAtlas : LoadingAtlas;

    static readonly Dictionary<string, Sprite> harvested = new(StringComparer.Ordinal);    // 名字 -> 最近一次 Harvest 的面板上用的那张

    internal static Sprite Get(string name) =>
        harvested.TryGetValue(name, out var own) && own != null ? own : AllSprites.Contains(name) || NormalFallbacks.Contains(name) ? UiSprites.Game(AtlasOf(name), name) : null;

    static Transform FindSchedule(Transform root)
    {
        for (var i = 0; i < root.childCount; i++)
        {
            var c = root.GetChild(i);
            if (c.name != BarName && c.Find("bar/point") != null) return c;
        }

        return null;
    }

    /// <summary>从原面板的节点上记下游戏自己的图标 Sprite（按名字，后记的盖前面的：正在画的这块面板用的那张优先）。</summary>
    internal static void Harvest(Transform schedule)
    {
        if (schedule == null) return;
        foreach (var img in schedule.GetComponentsInChildren<Image>(true))
        {
            var s = img.sprite;
            if (s != null && !string.IsNullOrEmpty(s.name)) harvested[s.name] = s;
        }
    }

    internal static void Suppress(Transform schedule, bool hide)
    {
        if (schedule == null) return;
        var group = schedule.GetComponent<CanvasGroup>();
        if (group == null)
        {
            if (!hide) return;
            group = schedule.gameObject.AddComponent<CanvasGroup>();
        }

        group.alpha = hide ? 0f : 1f;
        group.blocksRaycasts = !hide;
    }

    public static void Refresh(UIScript.SceneProNew_logic panel)
    {
        var mode = Plugin.BarMode;
        if (mode == LevelBarPolicy.Mode.Off) return;
        if (mode == LevelBarPolicy.Mode.Auto && !LevelProgress.Any && !ActLayers.Any) return;
        var root = panel.transform;
        var schedule = FindSchedule(root);
        var existing = root.Find(BarName);
        var info = WarCache.LevelInfo;
        var verbose = LevelProgress.Any || ActLayers.Any || mode == LevelBarPolicy.Mode.Always || ShotService.Enabled;
        if (info == null)
        {
            if (verbose) Plugin.L.LogInfo("进度条[自绘] WarCache.LevelInfo 还没有，不处理");
            return;
        }

        var layer = info.CurLayer;                                  // 已换成原版层号（ActClient），关序插入的回报按它查
        var real = ActClient.RealLayerOf(info);                     // 进关包里的实际层号
        var isMod = ActLayers.IsMod(real);
        var ins = isMod ? null : LevelProgress.For(layer);
        if (!LevelBarPolicy.ShouldUse(mode, ins != null, ActLayers.Any || LevelProgress.IsCustom(real)))
        {
            Suppress(schedule, false);
            if (existing != null) existing.gameObject.SetActive(false);
            if (verbose) Plugin.L.LogInfo($"进度条[自绘] 幕={layer} 模式={mode}：这一幕不用自绘，保持原版");
            return;
        }

        Harvest(schedule);
        Suppress(schedule, true);
        var old = WarCache.OldLevelInfo;
        if (!LevelBarPolicy.Visible(layer, WarCache.AtReport, info.LevelType, old?.LevelType ?? 0))
        {
            if (existing != null) existing.gameObject.SetActive(false);
            Plugin.L.LogInfo($"进度条[自绘] 幕={layer} 类型={info.LevelType}/旧{old?.LevelType} 结算中={WarCache.AtReport}：按原版规则这次不显示进度条");
            return;
        }

        var small = info.MaxLevelCnt - 1;                          // MaxLevel = 小关数 + Boss
        IEnumerable<int> inserted = Array.Empty<int>();
        var note = "";
        if (ins != null)
        {
            if (ins.Size == small) inserted = ins.Inserted;
            else note = $"（回报 {ins.Size} 关与服务端 {small} 关不一致，不标记 mod 关）";
        }

        var schedRect = schedule?.GetComponent<RectTransform>();
        var width = schedRect != null && schedRect.rect.width > 100f ? schedRect.rect.width : DefaultWidth;
        var model = BarModel.Build(small, true, info.CurLevel, inserted, width);

        var bar = existing != null ? existing.GetComponent<RectTransform>() : UiKit.NewRect(root, BarName, new Vector2(width, DefaultHeight), new Vector2(0, DefaultY));
        if (schedRect != null) UiKit.CopyRect(schedRect, bar);
        else { bar.sizeDelta = new Vector2(width, DefaultHeight); bar.anchoredPosition = new Vector2(0, DefaultY); }
        bar.gameObject.SetActive(true);
        bar.SetAsLastSibling();
        UiKit.Clear(bar);
        var missing = Draw(bar, model, width);
        if (isMod)
        {
            var name = ActLayers.NameOf(real, ClientTables.CurrentLanguageCode());
            if (!string.IsNullOrEmpty(name))
                UiKit.NewTmp(bar, "act_name", name, 26f, ModLit, new Vector2(600, 40), new Vector2(0, 48));
        }

        Plugin.L.LogInfo($"进度条[自绘] 实际层={real}{(isMod ? $"（mod 幕 {ActLayers.IdOf(real)}，借用原版第 {layer} 幕资源）" : "")} 幕={layer} 当前关={info.CurLevel}（原版第 {LevelProgress.OriginalOf(layer, info.CurLevel)} 关） 服务端关数={info.MaxLevelCnt} 宽={width:0} 回报={LevelProgress.Describe()}{note}\n" +
                         $"  {model.Describe()}\n  精灵：{string.Join(" ", AllSprites.Select(n => n + (Get(n) != null ? "=取到" : "=缺")))}{(missing.Count > 0 ? "；缺的用纯色方块代替：" + string.Join(",", missing) : "")}；原版进度条已屏蔽（CanvasGroup alpha=0）");
        ShotService.Request(0.5f, "levelbar");
    }

    internal static List<string> Draw(RectTransform bar, BarModel m, float width)
    {
        var missing = new List<string>();
        var half = width / 2f;
        var thickness = Math.Max(2f, 5f * m.Scale);
        foreach (var seg in m.Segments)
        {
            var a = m.Nodes[seg.From]; var b = m.Nodes[seg.To];
            var x0 = seg.X0 + BarModel.BaseSize(a.Kind).W * m.Scale * 0.5f * 0.9f;
            var x1 = seg.X1 - BarModel.BaseSize(b.Kind).W * m.Scale * 0.5f * 0.9f;
            if (x1 <= x0) continue;
            UiKit.NewImage(bar, $"line_{seg.From}_{seg.To}", null, seg.Lit ? Teal : Gray, new Vector2(x1 - x0, thickness), new Vector2((x0 + x1) / 2f - half, 0));
        }

        foreach (var n in m.Nodes)
        {
            var sizeBase = BarModel.BaseSize(n.Kind);
            var size = new Vector2(sizeBase.W * m.Scale, sizeBase.H * m.Scale);
            var pos = new Vector2(n.X - half, 0);
            // mod 关的图标与普通关同色：只用角标区分。整颗图标着成橙色会被看成“当前在这一关”（用户实测反馈）。
            var color = n.State == BarState.Upcoming ? Gray : Teal;
            var baseSprite = BaseSprite(n.Kind);
            if (baseSprite == null) missing.Add(BaseName(n.Kind));
            UiKit.NewImage(bar, $"node_{n.Index}", baseSprite, color, size, pos);
            if (n.State == BarState.Current)
            {
                var glowSize = BarModel.GlowSize(n.Kind);
                var glow = Get(GlowName(n.Kind));
                if (glow == null) missing.Add(GlowName(n.Kind));
                UiKit.NewImage(bar, $"glow_{n.Index}", glow, Color.white, new Vector2(glowSize.W * m.Scale, glowSize.H * m.Scale), pos);
            }

            if (n.Modded)
                UiKit.NewImage(bar, $"mod_{n.Index}", null, Badge, new Vector2(11f * m.Scale, 11f * m.Scale), pos + new Vector2(size.x * 0.42f, size.y * 0.5f), 45f);
        }

        return missing.Distinct().ToList();
    }
}
