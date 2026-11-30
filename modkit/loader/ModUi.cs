// mod 自定义界面（gfmod.ui）在客户端的一半：收逻辑层的界面消息（"gfmod:ui:…"，经 LaunchTriggerPatch 转来）、按 client.json 的静态布局 + 数据画 UGUI、
// 把点击 / 勾选 / 选择经原版 C2S 包 s2cnetwar.C2GSClientEvent(71, lstKey) 发回逻辑层（单机发本机、联机发主机：与所有玩家输入同一发送路径）。
// 生命周期：本机英雄重建（换关）/ 离开战斗时全部销毁；模态界面打开时屏蔽游戏输入并显示鼠标（ModalInput）；任何渲染异常整屏销毁并通知逻辑层。
// 防卡死：任何模态界面都能按住强制关闭键（配置 Ui.ForceCloseKey，缺省按住 Esc 1.5 秒）关掉并通知逻辑层（on_close why="force"），角落有淡提示（Ui.ForceCloseHint）；
// 玩家发出事件后逻辑层 30 秒没有任何响应只记 GFDIAG ui logic-silent，不自动关。
// 纯逻辑（分片、绑定、布局、事件打包、强制关闭计时、无响应提示）在 ModUiModel.cs。见 modkit/docs/mod_ui.md。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class ModUi
{
    const string InputReason = "gfmod_ui";

    sealed class Tip { public RectTransform Rt; public string Text; public bool Selected; }
    sealed class Nav { public RectTransform Rt; public Action Click; }
    sealed class Count { public TextMeshProUGUI Text; public string Format; public float End; public UiNode Node; public bool Fired; }
    sealed class SliderWatch { public Slider S; public UiNode Node; public float Last; public TextMeshProUGUI Label; public float Step; }
    sealed class InputWatch { public InputField F; public UiNode Node; }

    sealed class Live
    {
        public UiScreenDef Def;
        public int Token;
        public JsonObject Data;
        public GameObject Root;
        public RectTransform Body;
        public UiNode Tree;
        public readonly List<Tip> Tips = new();
        public readonly List<Nav> Navs = new();
        public readonly List<Count> Counts = new();
        public readonly List<SliderWatch> Sliders = new();
        public readonly List<InputWatch> Inputs = new();
        public readonly Dictionary<string, float> CountEnds = new(StringComparer.Ordinal);   // 倒计时：(控件, 秒数) -> 结束时刻，更新数据时不重置
        public readonly Dictionary<string, int> TabValues = new(StringComparer.Ordinal);
        public int Focus = -1;
        public bool Dragging;
        public Vector2 DragFrom;
        public Vector2 Offset;
        public RectTransform TitleBar;
        public bool Pending;          // 画布还没被 CanvasScaler 定好尺寸：下一帧再画
        public bool Shot;             // 打开后截图诊断只请求一次
        public readonly UiLogicWatch Watch = new();      // 玩家发出事件后逻辑层久不响应：只记日志
    }

    static Dictionary<string, UiScreenDef> defs;
    static readonly Dictionary<string, Live> live = new(StringComparer.Ordinal);
    static readonly UiAssembler assembler = new();
    static readonly List<(int Obj, string Text, float At)> buffered = new();
    static Canvas canvas;
    static RectTransform tipRoot;
    static TextMeshProUGUI tipText;
    static Image focusFrame;
    static TextMeshProUGUI hintText;
    static bool inputPushed;
    static int lastW, lastH;

    // 强制关闭（配置 Ui.ForceCloseKey / Ui.ForceCloseHint，Configure 读）
    static KeyCode forceKey = KeyCode.Escape;
    static string forceKeyName = "Escape";
    static readonly UiHoldClose forceHold = new(UiForceClose.DefaultHold);
    static bool forceHint = true;

    /// <summary>Plugin.Load 里调：读强制关闭键与提示开关。</summary>
    public static void Configure(BepInEx.Configuration.ConfigFile config)
    {
        try
        {
            var spec = config.Bind("Ui", "ForceCloseKey", UiForceClose.Default,
                "强制关闭 mod 自定义界面（gfmod.ui）里的模态界面：\"<UnityEngine.KeyCode 名>[:<按住秒数>]\"，缺省 Escape:1.5（按住 Esc 1.5 秒）；" +
                "none = 关掉。任何模态界面都能这样关掉（含 esc_close=False 的），关闭后照常回调 on_close(why=\"force\")。秒数 0.3–10。").Value;
            forceHint = config.Bind("Ui", "ForceCloseHint", true, "模态界面打开时在屏幕右下角显示一行很淡的\"按住 Esc 强制关闭\"提示；false = 不显示。").Value;
            var on = UiForceClose.Parse(spec, out var key, out var hold, out var note);
            if (on && !Enum.TryParse(key, true, out forceKey))
            {
                note = $"unknown key '{key}', using Escape";
                forceKey = KeyCode.Escape;
            }

            forceKeyName = forceKey.ToString();
            forceHold.Hold = on ? hold : 0f;
            Plugin.L.LogMessage($"GFDIAG ui force-close-config key={(on ? forceKeyName : "off")} hold={forceHold.Hold:0.##}s hint={forceHint}{(note != null ? " note=" + note : "")}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG ui force-close-config-failed {e}");
        }
    }

    static Dictionary<string, UiScreenDef> Defs
    {
        get
        {
            if (defs != null) return defs;
            defs = new Dictionary<string, UiScreenDef>(StringComparer.Ordinal);
            if (!Plugin.Active) return defs;
            foreach (var mod in Plugin.Scan.Mods)
            {
                try
                {
                    foreach (var d in UiScreenDef.ParseAll(mod.Id, mod.Dir, mod.UiJson)) defs[d.Full] = d;
                }
                catch (Exception e)
                {
                    UiDiag.Error("defs-failed mod=" + mod.Id, e);
                }
            }

            if (defs.Count > 0) UiDiag.Log("defs", $"defs screens=[{string.Join(",", defs.Keys)}]", 1);
            return defs;
        }
    }

    // ------------------------------------------------------------ 消息

    /// <summary>OCAni.SetTrigger 收到 "gfmod:ui:…"：只处理挂在本机英雄上的（别人的界面消息丢弃）；本机英雄号还没对上时缓存 5 秒。</summary>
    public static void OnTrigger(int obj, string text)
    {
        var hero = 0;
        try { hero = HeroCtrlMgr.HeroID; } catch { }
        if (hero == 0 || obj != hero)
        {
            if (hero == 0) { buffered.Add((obj, text, Time.unscaledTime)); UiDiag.Log("buffered", $"buffered obj={obj} (local hero not set yet)", 5); }
            return;
        }

        Receive(text);
    }

    static void Receive(string text)
    {
        if (!UiMsg.TryParse(text, out var seq, out var idx, out var cnt, out var data))
        {
            UiDiag.Log("msg-bad", $"msg-bad text={(text.Length > 60 ? text.Substring(0, 60) : text)}", 5);
            return;
        }

        string json;
        try { json = assembler.Add(seq, idx, cnt, data, Time.unscaledTime); }
        catch (Exception e) { UiDiag.Error("msg-decode-failed", e); return; }
        if (json == null) return;
        try
        {
            Apply(JsonNode.Parse(json) as JsonObject);
        }
        catch (Exception e)
        {
            UiDiag.Error("apply-failed", e);
        }
    }

    static void Apply(JsonObject p)
    {
        if (p == null) return;
        var op = UiJson.Str(p["o"]);
        var sid = UiJson.Str(p["s"]);
        var token = (int)UiJson.Num(p["t"], 0);
        switch (op)
        {
            case "open":
            {
                if (!Defs.TryGetValue(sid ?? "", out var def))
                {
                    UiDiag.Log("open-unknown-" + sid, $"open-unknown screen={sid} (not in any client.json)", 3);
                    return;
                }

                var hash = UiJson.Str(p["h"]);
                if (hash != def.Hash) UiDiag.Log("layout-mismatch-" + sid, $"layout-mismatch screen={sid} logic={hash} client={def.Hash} (logic code and client.json are from different builds)", 3);
                if (live.TryGetValue(sid, out var old)) Destroy(old, "reopen");
                var data = UiJson.Clone(def.Defaults) as JsonObject ?? new JsonObject();
                UiBind.Merge(data, p["d"] as JsonObject);
                var l = new Live { Def = def, Token = token, Data = data };
                live[sid] = l;
                Render(l);
                UiDiag.Log("open-" + sid, $"open screen={sid} token={token} modal={def.Modal}", 30);
                break;
            }
            case "update":
                if (live.TryGetValue(sid ?? "", out var lu) && lu.Token == token)
                {
                    lu.Watch.OnLogic();
                    UiBind.Merge(lu.Data, p["d"] as JsonObject);
                    Render(lu);
                }
                else UiDiag.Log("update-stale-" + sid, $"update-stale screen={sid} token={token}", 5);
                break;
            case "close":
                if (live.TryGetValue(sid ?? "", out var lc) && lc.Token == token) Destroy(lc, "logic");
                break;
            case "close_all":
                CloseAll("logic");
                break;
        }

        SyncInput();
    }

    // ------------------------------------------------------------ 事件回传

    static void Send(Live l, string evt, UiNode n, JsonNode value)
    {
        try
        {
            var bytes = UiEventCodec.EventJson(l.Token, l.Def.Full, evt, n?.Id, n?.Index ?? -1, n?.ListKey, value);
            var words = UiEventCodec.Pack(bytes);
            var list = new Il2CppSystem.Collections.Generic.List<int>();
            foreach (var w in words) list.Add(w);
            s2cnetwar.C2GSClientEvent(UiConst.EventType, list);
            if (l.Def.Modal && !evt.StartsWith("__", StringComparison.Ordinal)) l.Watch.OnSend(evt, Time.unscaledTime);
            UiDiag.Log("send-" + l.Def.Full + "-" + evt, $"send screen={l.Def.Full} event={evt} widget={n?.Id} index={n?.Index ?? -1} bytes={bytes.Length} words={words.Count}", 30);
        }
        catch (Exception e)
        {
            UiDiag.Error("send-failed screen=" + l.Def.Full + " event=" + evt, e);
        }
    }

    static void Fire(Live l, UiNode n, string key, JsonNode value)
    {
        var evt = n?.S(key);
        if (!string.IsNullOrEmpty(evt)) Send(l, evt, n, value);
    }

    /// <summary>玩家关掉（Esc / 关闭钮）：本地立即销毁，并通知逻辑层（逻辑层调 on_close）。</summary>
    static void UserClose(Live l, string why)
    {
        Send(l, "__close", null, JsonValue.Create(why));
        Destroy(l, why);
        SyncInput();
    }

    // ------------------------------------------------------------ 生命周期

    public static void CloseAll(string why)
    {
        foreach (var l in live.Values.ToList()) Destroy(l, why);
        buffered.Clear();
        SyncInput();
    }

    static void Destroy(Live l, string why)
    {
        live.Remove(l.Def.Full);
        if (l.Root != null) UnityEngine.Object.Destroy(l.Root);
        l.Root = null;
        UiDiag.Log("close-" + l.Def.Full + "-" + why, $"close screen={l.Def.Full} why={why}", 20);
    }

    static void SyncInput()
    {
        var want = live.Values.Any(x => x.Def.Modal);
        if (want == inputPushed) return;
        inputPushed = want;
        if (want) ModalInput.Push(InputReason); else ModalInput.Pop(InputReason);
        if (!want && focusFrame != null) focusFrame.gameObject.SetActive(false);
    }

    static Canvas EnsureCanvas()
    {
        if (canvas != null) return canvas;
        canvas = UiKit.NewOverlayCanvas("gfmod_ui", 200);
        var scaler = canvas.GetComponent<CanvasScaler>();
        if (scaler != null) scaler.matchWidthOrHeight = UiScale.Match;      // 按高度匹配（UiScale 的说明）
        canvas.gameObject.AddComponent<GraphicRaycaster>();
        tipRoot = UiWidgets.Rect(canvas.transform, "gfmod_ui_tip", 0, 0, 420, 80);
        var bg = UiWidgets.Img(tipRoot, "bg", UiSprites.Default("UIbase"), new Color(0.05f, 0.06f, 0.09f, 0.95f));
        var edge = UiWidgets.Img(tipRoot, "edge", UiSprites.Default("img_itemframe_2px"), new Color(UiWidgets.Gold.r, UiWidgets.Gold.g, UiWidgets.Gold.b, 0.8f));
        tipText = UiWidgets.Tmp(UiWidgets.Fill(tipRoot, "pad", 14), "text", "", 22f, UiWidgets.Cream, TextAlignmentOptions.TopLeft, false, true);
        tipText.richText = true;
        tipRoot.gameObject.SetActive(false);
        focusFrame = UiWidgets.Img(canvas.transform, "gfmod_ui_focus", UiSprites.Default("frame_selected"), UiWidgets.Gold);
        focusFrame.rectTransform.anchorMin = focusFrame.rectTransform.anchorMax = new Vector2(0.5f, 0.5f);
        focusFrame.gameObject.SetActive(false);
        // 强制关闭的淡提示：右下角一行小字（不接收射线）；按住时变亮。界面的根每次排版都挪到最前，它总在界面之上、提示框与焦点框之下
        var hint = UiWidgets.Rect(canvas.transform, "gfmod_ui_force_hint", 0, 0, 560, 34);
        hint.anchorMin = hint.anchorMax = hint.pivot = new Vector2(1f, 0f);
        hint.anchoredPosition = new Vector2(-24f, 16f);
        hintText = UiWidgets.Tmp(hint, "text", "", 20f, new Color(UiWidgets.Cream.r, UiWidgets.Cream.g, UiWidgets.Cream.b, HintAlpha), TextAlignmentOptions.BottomRight);
        hint.gameObject.SetActive(false);
        _ = bg; _ = edge;
        return canvas;
    }

    // ------------------------------------------------------------ 渲染

    static string Lang()
    {
        var l = Workshop.Lang();
        return string.IsNullOrEmpty(l) ? "SimpleCN" : l;
    }

    static void Render(Live l)
    {
        var keepOffset = l.Offset;
        if (l.Root != null) UnityEngine.Object.Destroy(l.Root);
        l.Root = null;
        l.Tips.Clear(); l.Navs.Clear(); l.Counts.Clear(); l.Sliders.Clear(); l.Inputs.Clear();
        l.TitleBar = null;
        try
        {
            var c = EnsureCanvas();
            var crt = c.GetComponent<RectTransform>();
            // 新建的 Canvas 在 CanvasScaler 跑之前 rect 是 0（实机：第一次打开时窗口左上角落在屏幕中心）——等它定好尺寸再画
            if (crt.rect.width < 2 || crt.rect.height < 2)
            {
                l.Pending = true;
                UiDiag.Log("layout-wait-" + l.Def.Full, $"layout-wait screen={l.Def.Full} canvas={crt.rect.width:0}x{crt.rect.height:0} (canvas not sized yet, render next frame)", 5);
                return;
            }

            l.Pending = false;
            var (ew, eh) = UiScale.CanvasSize(Screen.width, Screen.height);
            var cw = crt.rect.width;
            var ch = crt.rect.height;
            if (Math.Abs(cw - ew) > 2 || Math.Abs(ch - eh) > 2)
                UiDiag.Log("layout-canvas-" + (int)cw + "x" + (int)ch, $"layout-canvas-mismatch canvas={cw:0}x{ch:0} expected={ew:0}x{eh:0} screen={Screen.width}x{Screen.height} (using the canvas rect)", 5);
            lastW = Screen.width;
            lastH = Screen.height;
            var lang = Lang();
            l.Tree = UiBind.Resolve(l.Def.Layout, l.Data, lang);
            // 每个界面一个和画布一样大的根（锚在中心、尺寸显式给出，不靠拉伸）：坐标原点是画布左上角
            var rootRt = UiWidgets.Rect(c.transform, "screen_" + l.Def.Full, 0, 0, cw, ch);
            rootRt.anchorMin = rootRt.anchorMax = rootRt.pivot = new Vector2(0.5f, 0.5f);
            rootRt.anchoredPosition = Vector2.zero;
            rootRt.sizeDelta = new Vector2(cw, ch);
            l.Root = rootRt.gameObject;
            var group = l.Root.AddComponent<CanvasGroup>();
            if (l.Def.Modal)
            {
                var dim = UiWidgets.Img(rootRt, "dim", null, new Color(0, 0, 0, l.Def.Dim), true);      // 挡住下面的点击
                _ = dim;
            }

            if (l.Tree != null)
            {
                foreach (var t in l.Tree.Walk().Where(x => x.Type == "tabs"))
                    if (t.Id != null && l.TabValues.TryGetValue(t.Id, out var tv)) t.P["value"] = JsonValue.Create(tv);
                UiLayout.Arrange(l.Tree, cw, ch);
                l.Body = Build(l, l.Tree, rootRt);
                if (l.Tree.Scale < 1f) l.Body.localScale = new Vector3(l.Tree.Scale, l.Tree.Scale, 1f);     // 放不下：等比缩小（轴心在左上角，X/Y 已按缩小后算好）
                l.Offset = keepOffset;
                l.Body.anchoredPosition += keepOffset;
                var sr = UiScale.ScreenRect(l.Tree, Screen.width, Screen.height);
                UiDiag.Log("layout-" + l.Def.Full + "-" + Screen.width + "x" + Screen.height,
                           $"layout screen={Screen.width}x{Screen.height} canvas={cw:0}x{ch:0} scale={c.scaleFactor:0.###} ui={l.Def.Full} root=({l.Tree.X:0},{l.Tree.Y:0},{l.Tree.W:0},{l.Tree.H:0}) fit={l.Tree.Scale:0.###} " +
                           $"screen_rect=({sr.X:0},{sr.Y:0},{sr.W:0},{sr.H:0})", 10);
                if (!l.Shot) { l.Shot = true; ShotService.Request(0.5f, "ui-" + l.Def.Id); }
            }

            if (!l.Def.Modal)
            {
                // HUD：不接收任何射线（不拦鼠标）；悬停提示由 Tick 按鼠标位置命中
                group.blocksRaycasts = false;
                foreach (var g in l.Root.GetComponentsInChildren<Graphic>(true)) g.raycastTarget = false;
            }

            // 层级：layer 小的在下，同层后开的在上
            var order = live.Values.Where(x => x.Root != null).OrderBy(x => x.Def.Layer).ToList();
            for (var i = 0; i < order.Count; i++) order[i].Root.transform.SetSiblingIndex(i);
            tipRoot.SetAsLastSibling();
            focusFrame.transform.SetAsLastSibling();
            l.Focus = -1;
        }
        catch (Exception e)
        {
            UiDiag.Error($"render-error screen={l.Def.Full}", e);
            if (l.Root != null) UnityEngine.Object.Destroy(l.Root);
            l.Root = null;
            live.Remove(l.Def.Full);
            Send(l, "__error", null, JsonValue.Create(e.GetType().Name + ": " + e.Message));
            SyncInput();
        }
    }

    static Color Col(UiNode n, string key, Color dflt) => UiWidgets.ToColor(n.S(key), dflt);

    static TextAlignmentOptions Align(string h, string v)
    {
        var hi = h == "left" ? 0 : h == "right" ? 2 : 1;
        var vi = v == "top" ? 0 : v == "bottom" ? 2 : 1;
        TextAlignmentOptions[] t =
        {
            TextAlignmentOptions.TopLeft, TextAlignmentOptions.Top, TextAlignmentOptions.TopRight,
            TextAlignmentOptions.MidlineLeft, TextAlignmentOptions.Midline, TextAlignmentOptions.MidlineRight,
            TextAlignmentOptions.BottomLeft, TextAlignmentOptions.Bottom, TextAlignmentOptions.BottomRight,
        };
        return t[vi * 3 + hi];
    }

    static string Txt(UiNode n, string key) => UiJson.Text(n[key], Lang());

    static Sprite Spr(Live l, UiNode n, string key, string dflt = null)
    {
        var r = n.S(key);
        if (r != null) return UiSprites.Ref(l.Def, r, n["border"]);
        return dflt != null ? UiSprites.Default(dflt) : null;
    }

    /// <summary>文字（可带描边 / 阴影：描边是四个方向偏移的底字——TMP 自带描边在实机上会吃字形）。</summary>
    static TextMeshProUGUI Label(Transform parent, UiNode n, string text, float size, Color color, TextAlignmentOptions align, bool bold, bool wrap)
    {
        var outline = n.S("outline");
        if (outline != null)
        {
            var oc = UiWidgets.ToColor(outline, Color.black);
            foreach (var (dx, dy) in new[] { (-2f, 0f), (2f, 0f), (0f, -2f), (0f, 2f) })
            {
                var o = UiWidgets.Tmp(parent, "outline", text, size, oc, align, bold, wrap);
                o.rectTransform.anchoredPosition = new Vector2(dx, dy);
            }
        }

        if (n.B("shadow", false))
        {
            var s = UiWidgets.Tmp(parent, "shadow", text, size, new Color(0, 0, 0, 0.85f), align, bold, wrap);
            s.rectTransform.anchoredPosition = new Vector2(2.5f, -2.5f);
        }

        var t = UiWidgets.Tmp(parent, "text", text, size, color, align, bold, wrap);
        var font = n.S("font");
        if (font == "bold") t.font = UiWidgets.Bold();
        else if (font != null && font != "normal" && Workshop.FindFont(font) is { } f) t.font = f;
        return t;
    }

    static void AddNav(Live l, RectTransform rt, Action click)
    {
        if (l.Def.Modal) l.Navs.Add(new Nav { Rt = rt, Click = click });
    }

    static RectTransform Build(Live l, UiNode n, Transform parent)
    {
        var rt = UiWidgets.Rect(parent, (n.Type ?? "node") + (n.Id != null ? "_" + n.Id : ""), n.X, n.Y, n.W, n.H);
        if (n.Has("alpha")) rt.gameObject.AddComponent<CanvasGroup>().alpha = n.F("alpha", 1f);
        if (n.Has("tooltip")) { var tip = Txt(n, "tooltip"); if (tip.Length > 0) l.Tips.Add(new Tip { Rt = rt, Text = tip }); }
        var lang = Lang();
        var fs = n.F("font_size", 26f);
        Transform childParent = rt;
        switch (n.Type)
        {
            case "panel":
            case "window":
            case "scroll":
            {
                var bgSprite = Spr(l, n, "bg", n.Type == "window" ? "bg_inframe_1" : null);
                var color = Col(n, "color", n.Type == "window" ? Color.white : new Color(0.06f, 0.07f, 0.10f, 0.92f));
                Image bg = null;
                if (bgSprite != null || n.Has("color")) bg = UiWidgets.Img(rt, "bg", bgSprite ?? UiSprites.Default("UIbase"), color, true);
                else if (n.Type == "window") bg = UiWidgets.Img(rt, "bg", UiSprites.Default("UIbase"), new Color(0.06f, 0.07f, 0.10f, 0.96f), true);
                if (n.Type == "panel" && n.Has("on_click"))
                {
                    bg ??= UiWidgets.Img(rt, "hit", null, new Color(1, 1, 1, 0.001f), true);
                    var node = n;
                    UiWidgets.Clickable(rt.gameObject, bg, () => Fire(l, node, "on_click", null), "panel");
                    AddNav(l, rt, () => Fire(l, node, "on_click", null));
                }

                if (n.Type == "panel" && n.B("clip", false)) rt.gameObject.AddComponent<RectMask2D>();
                if (n.Type == "window")
                {
                    if (n.Has("title"))
                    {
                        var bar = UiWidgets.Rect(rt, "title_bar", 0, 0, n.W, UiConst.WindowPadding + UiConst.WindowTitle);
                        l.TitleBar = n.B("draggable", false) ? bar : null;
                        var tr = UiWidgets.Rect(bar, "title_area", 80, UiConst.WindowPadding * 0.6f, n.W - 160, UiConst.WindowTitle);
                        var t = UiWidgets.Tmp(tr, "title", Txt(n, "title"), 40f, UiWidgets.Gold, TextAlignmentOptions.Center, true);
                        _ = t;
                    }

                    if (n.B("close_button", l.Def.EscClose))
                    {
                        var cb = UiWidgets.Rect(rt, "close", n.W - 92, 18, 69, 60);
                        var ci = cb.gameObject.AddComponent<Image>();
                        UiWidgets.Apply(ci, UiSprites.Default("btn_common_close"), Color.white);
                        ci.raycastTarget = true;
                        UiWidgets.Clickable(cb.gameObject, ci, () => UserClose(l, "button"), "close");
                    }
                }

                if (n.Type == "scroll")
                {
                    rt.gameObject.AddComponent<RectMask2D>();
                    var hit = rt.GetComponent<Image>() ?? rt.gameObject.AddComponent<Image>();
                    if (bg == null) { hit.color = new Color(0, 0, 0, 0.01f); }
                    hit.raycastTarget = true;
                    var content = UiWidgets.Rect(rt, "content", 0, 0, Math.Max(n.W, n.ContentW), Math.Max(n.H, n.ContentH));
                    var sr = rt.gameObject.AddComponent<ScrollRect>();
                    sr.viewport = rt;
                    sr.content = content;
                    var horiz = n.S("layout") == "h";
                    sr.horizontal = horiz;
                    sr.vertical = !horiz;
                    sr.movementType = ScrollRect.MovementType.Clamped;
                    sr.scrollSensitivity = 40f;
                    childParent = content;
                }

                break;
            }
            case "image":
            {
                var img = rt.gameObject.AddComponent<Image>();
                UiWidgets.Apply(img, Spr(l, n, "src"), Col(n, "color", Color.white));
                switch (n.S("mode"))
                {
                    case "simple": img.type = Image.Type.Simple; break;
                    case "sliced": img.type = Image.Type.Sliced; break;
                    case "tiled": img.type = Image.Type.Tiled; break;
                    case "filled":
                        img.type = Image.Type.Filled;
                        img.fillMethod = n.S("fill_dir") switch { "vertical" => Image.FillMethod.Vertical, "radial" => Image.FillMethod.Radial360, _ => Image.FillMethod.Horizontal };
                        img.fillAmount = Mathf.Clamp01(n.F("fill", 1f));
                        break;
                }

                img.preserveAspect = n.B("keep_aspect", false);
                img.raycastTarget = n.Has("on_click");
                if (n.Has("on_click"))
                {
                    var node = n;
                    UiWidgets.Clickable(rt.gameObject, img, () => Fire(l, node, "on_click", null), "image");
                    AddNav(l, rt, () => Fire(l, node, "on_click", null));
                }

                break;
            }
            case "text":
            {
                var t = Label(rt, n, Txt(n, "text"), fs, Col(n, "color", UiWidgets.Cream), Align(n.S("align"), n.S("valign")), n.B("bold", false), n.B("wrap", true));
                t.richText = n.B("rich", true);
                t.overflowMode = TextOverflowModes.Overflow;
                break;
            }
            case "button":
            {
                var style = n.S("style") ?? "game";
                var node = n;
                var enabled = n.B("enabled", true);
                Button b;
                if (style == "game")
                {
                    b = UiWidgets.GameButton(rt, "btn", 0, 0, n.W, n.H, "", fs, () => Fire(l, node, "on_click", null));
                }
                else
                {
                    var r2 = UiWidgets.Rect(rt, "btn", 0, 0, n.W, n.H);
                    var img = UiWidgets.Img(r2, "bg", style == "image" ? Spr(l, n, "src") : UiSprites.Default("UIbase"),
                                            style == "image" ? Color.white : new Color(0.16f, 0.18f, 0.24f, 0.95f), true);
                    b = UiWidgets.Clickable(r2.gameObject, img, () => Fire(l, node, "on_click", null), "button");
                    var cb = b.colors;
                    cb.highlightedColor = new Color(1.25f, 1.2f, 1.05f, 1f);
                    b.colors = cb;
                }

                var label = Txt(n, "text");
                var host = b.transform;
                var lab = host.Find("label")?.GetComponent<TextMeshProUGUI>();
                var iconSprite = Spr(l, n, "icon");
                var textX = 0f;
                if (iconSprite != null)
                {
                    var isz = Math.Min(n.H - 16, 48);
                    var ir = UiWidgets.Rect(host, "icon", 18, (n.H - isz) / 2, isz, isz);
                    var ii = ir.gameObject.AddComponent<Image>();
                    UiWidgets.Apply(ii, iconSprite, Color.white);
                    ii.preserveAspect = true;
                    ii.raycastTarget = false;
                    textX = isz + 10;
                }

                if (lab == null) lab = UiWidgets.Tmp(host, "label", "", fs, UiWidgets.Cream, TextAlignmentOptions.Center, true);
                lab.text = label;
                lab.fontSize = fs;
                lab.color = Col(n, "color", UiWidgets.Cream);
                lab.rectTransform.offsetMin = new Vector2(textX, 0);
                b.interactable = enabled;
                if (!enabled) rt.gameObject.AddComponent<CanvasGroup>().alpha = 0.5f;
                else AddNav(l, rt, () => Fire(l, node, "on_click", null));
                break;
            }
            case "checkbox":
            case "toggle":
            {
                var node = n;
                if (n.Type == "checkbox")
                {
                    var c = UiWidgets.Checkbox(rt, "check", 0, 0, n.W, n.H, Txt(n, "text"), n.B("value", false), fs, Col(n, "color", UiWidgets.Cream),
                                               v => { node.P["value"] = JsonValue.Create(v); Fire(l, node, "on_change", JsonValue.Create(v)); });
                    c.Enabled = n.B("enabled", true);
                    if (!c.Enabled) c.Root.AddComponent<CanvasGroup>().alpha = 0.5f;
                    else AddNav(l, rt, () => { c.Set(!c.Value); c.Changed(c.Value); });
                }
                else BuildSwitch(l, n, rt, fs);
                break;
            }
            case "radio":
                BuildRadio(l, n, rt, fs);
                break;
            case "slider":
                BuildSlider(l, n, rt);
                break;
            case "input":
            {
                var bgI = UiWidgets.Img(rt, "bg", UiSprites.Default("UIbase"), new Color(0.12f, 0.14f, 0.20f, 1f), true);
                var area = UiWidgets.Fill(rt, "area", 10);
                var txt = UiKit.NewText(area, "text", "", (int)fs, Color.white, new Vector2(n.W - 20, n.H - 10), Vector2.zero, TextAnchor.MiddleLeft);
                txt.rectTransform.anchorMin = Vector2.zero; txt.rectTransform.anchorMax = Vector2.one; txt.rectTransform.sizeDelta = Vector2.zero;
                txt.supportRichText = false;
                var ph = UiWidgets.Tmp(area, "placeholder", Txt(n, "placeholder"), fs * 0.9f, UiWidgets.Dim, TextAlignmentOptions.MidlineLeft);
                var f = bgI.gameObject.AddComponent<InputField>();
                f.textComponent = txt;
                f.lineType = InputField.LineType.SingleLine;
                f.characterLimit = Math.Max(1, Math.Min(120, (int)n.F("max_len", 60)));
                f.text = n.S("text") ?? "";
                f.interactable = n.B("enabled", true);
                ph.gameObject.SetActive(f.text.Length == 0);
                l.Inputs.Add(new InputWatch { F = f, Node = n });
                break;
            }
            case "dropdown":
                BuildDropdown(l, n, rt, fs);
                break;
            case "tabs":
                BuildTabs(l, n, rt, fs);
                return rt;
            case "progress":
            {
                var bgS = Spr(l, n, "bg", "bg_bar_common");
                UiWidgets.Img(rt, "bg", bgS, n.Has("bg") ? Color.white : new Color(0.10f, 0.10f, 0.12f, 0.95f));
                var fill = UiWidgets.Img(rt, "fill", Spr(l, n, "fill_src", "UIbase"), Col(n, "color", UiWidgets.Gold));
                fill.rectTransform.offsetMin = new Vector2(2, 2);
                fill.rectTransform.offsetMax = new Vector2(-2, -2);
                fill.type = Image.Type.Filled;
                fill.fillMethod = n.S("fill_dir") switch { "vertical" => Image.FillMethod.Vertical, "radial" => Image.FillMethod.Radial360, _ => Image.FillMethod.Horizontal };
                fill.fillAmount = Mathf.Clamp01(n.F("value", 0) / Math.Max(1e-6f, n.F("max", 1)));
                if (n.Has("text")) UiWidgets.Tmp(rt, "text", Txt(n, "text"), n.F("font_size", Math.Max(14f, n.H * 0.8f)), UiWidgets.Cream, TextAlignmentOptions.Center, true);
                break;
            }
            case "icon":
            {
                if (n.Has("frame")) UiWidgets.Img(rt, "frame", Spr(l, n, "frame"), Col(n, "color", Color.white));
                var ir = UiWidgets.Fill(rt, "img", n.Has("frame") ? Math.Max(4, n.W * 0.08f) : 0);
                var ii = ir.gameObject.AddComponent<Image>();
                UiWidgets.Apply(ii, Spr(l, n, "src"), n.Has("frame") ? Color.white : Col(n, "color", Color.white));
                ii.preserveAspect = true;
                ii.raycastTarget = n.Has("on_click");
                if (n.Has("badge"))
                {
                    var br = UiWidgets.Rect(rt, "badge", n.W * 0.35f, n.H * 0.6f, n.W * 0.65f, n.H * 0.42f);
                    Label(br, new UiNode { Type = "text" }, Txt(n, "badge"), Math.Max(14f, n.H * 0.32f), Col(n, "badge_color", UiWidgets.Cream), TextAlignmentOptions.BottomRight, true, false);
                    var sh = br.Find("text").GetComponent<TextMeshProUGUI>();
                    _ = sh;
                }

                if (n.Has("on_click"))
                {
                    var node = n;
                    UiWidgets.Clickable(rt.gameObject, ii, () => Fire(l, node, "on_click", null), "icon");
                    AddNav(l, rt, () => Fire(l, node, "on_click", null));
                }

                break;
            }
            case "card":
                BuildCard(l, n, rt);
                break;
            case "countdown":
            {
                var t = Label(rt, n, "", fs, Col(n, "color", UiWidgets.Cream), Align(n.S("align") ?? "center", null), true, false);
                var secs = n.F("seconds", 0);
                var key = (n.Id ?? "cd") + "|" + secs.ToString(System.Globalization.CultureInfo.InvariantCulture);
                if (!l.CountEnds.TryGetValue(key, out var end)) l.CountEnds[key] = end = Time.unscaledTime + secs;
                var fmt = Txt(n, "format");
                l.Counts.Add(new Count { Text = t, Format = fmt, End = end, Node = n, Fired = Time.unscaledTime >= end });
                t.text = UiCountdown.Format(fmt, end - Time.unscaledTime);
                break;
            }
            case "spacer":
                break;
            default:
                UiDiag.Log("type-unknown-" + n.Type, $"type-unknown {n.Type}", 3);
                break;
        }

        foreach (var c in n.Children) Build(l, c, childParent);
        _ = lang;
        return rt;
    }

    static void BuildSwitch(Live l, UiNode n, RectTransform rt, float fs)
    {
        var node = n;
        var on = n.B("value", false);
        var hit = UiWidgets.Img(rt, "hit", null, new Color(1, 1, 1, 0.001f), true);
        var track = UiWidgets.Rect(rt, "track", 4, (n.H - 26) / 2, 56, 26);
        var tImg = track.gameObject.AddComponent<Image>();
        UiWidgets.Apply(tImg, UiSprites.Default("UIbase"), on ? new Color(0.78f, 0.62f, 0.30f, 1f) : new Color(0.25f, 0.27f, 0.32f, 1f));
        tImg.raycastTarget = false;
        var knob = UiWidgets.Rect(track, "knob", on ? 32 : 2, 2, 22, 22);
        var kImg = knob.gameObject.AddComponent<Image>();
        UiWidgets.Apply(kImg, UiSprites.Default("UIbase"), UiWidgets.Cream);
        kImg.raycastTarget = false;
        var lr = UiWidgets.Rect(rt, "label_area", 72, 0, Math.Max(0, n.W - 76), n.H);
        UiWidgets.Tmp(lr, "label", Txt(n, "text"), fs, Col(n, "color", UiWidgets.Cream), TextAlignmentOptions.MidlineLeft);
        var enabled = n.B("enabled", true);
        Action flip = () =>
        {
            if (!enabled) return;
            var v = !UiJson.Bool(node["value"], false);
            node.P["value"] = JsonValue.Create(v);
            tImg.color = v ? new Color(0.78f, 0.62f, 0.30f, 1f) : new Color(0.25f, 0.27f, 0.32f, 1f);
            knob.anchoredPosition = new Vector2(v ? 32 : 2, -2);
            Fire(l, node, "on_change", JsonValue.Create(v));
        };
        UiWidgets.Clickable(rt.gameObject, hit, flip, "toggle");
        if (enabled) AddNav(l, rt, flip); else rt.gameObject.AddComponent<CanvasGroup>().alpha = 0.5f;
    }

    static void BuildRadio(Live l, UiNode n, RectTransform rt, float fs)
    {
        var opts = n["options"] as JsonArray ?? new JsonArray();
        var horiz = (n.S("direction") ?? "h") == "h";
        var sp = n.F("spacing", 12);
        var cnt = Math.Max(1, opts.Count);
        var w = horiz ? (n.W - sp * (cnt - 1)) / cnt : n.W;
        var h = horiz ? n.H : Math.Min(44f, (n.H - sp * (cnt - 1)) / cnt);
        var marks = new List<Image>();
        var enabled = n.B("enabled", true);
        for (var i = 0; i < opts.Count; i++)
        {
            var o = opts[i] as JsonObject;
            var value = o?["value"];
            var x = horiz ? i * (w + sp) : 0;
            var y = horiz ? 0 : i * (h + sp);
            var orow = UiWidgets.Rect(rt, "opt" + i, x, y, w, h);
            var hit = UiWidgets.Img(orow, "hit", null, new Color(1, 1, 1, 0.001f), true);
            var box = Math.Min(30f, h - 6);
            var br = UiWidgets.Rect(orow, "box", 4, (h - box) / 2, box, box);
            var bi = br.gameObject.AddComponent<Image>();
            UiWidgets.Apply(bi, UiSprites.Default("toggle_common"), Color.white);
            bi.raycastTarget = false;
            var dr = UiWidgets.Rect(br, "dot", box * 0.25f, box * 0.25f, box * 0.5f, box * 0.5f);
            var di = dr.gameObject.AddComponent<Image>();
            UiWidgets.Apply(di, UiSprites.Default("UIbase"), UiWidgets.Gold);
            di.raycastTarget = false;
            di.enabled = value != null && n["value"] != null && value.ToJsonString() == n["value"].ToJsonString();
            marks.Add(di);
            var lr = UiWidgets.Rect(orow, "label_area", box + 14, 0, Math.Max(0, w - box - 18), h);
            UiWidgets.Tmp(lr, "label", UiJson.Text(o?["text"], Lang()), fs, Col(n, "color", UiWidgets.Cream), TextAlignmentOptions.MidlineLeft);
            var idx = i;
            var node = n;
            Action pick = () =>
            {
                if (!enabled) return;
                for (var k = 0; k < marks.Count; k++) marks[k].enabled = k == idx;
                node.P["value"] = UiJson.Clone(value);
                Fire(l, node, "on_change", value);
            };
            UiWidgets.Clickable(orow.gameObject, hit, pick, "radio");
            if (enabled) AddNav(l, orow, pick);
        }

        if (!enabled) rt.gameObject.AddComponent<CanvasGroup>().alpha = 0.5f;
    }

    static void BuildSlider(Live l, UiNode n, RectTransform rt)
    {
        var showValue = n.B("show_value", true);
        var trackW = showValue ? n.W - 80 : n.W;
        var area = UiWidgets.Rect(rt, "slider", 0, (n.H - 24) / 2, trackW, 24);
        var bgR = UiWidgets.Rect(area, "bg", 0, 8, trackW, 8);
        UiWidgets.Apply(bgR.gameObject.AddComponent<Image>(), UiSprites.Default("slider_bg_setting"), Color.white);
        var fillArea = UiWidgets.Rect(area, "fill_area", 0, 8, trackW, 8);
        var fill = UiWidgets.Fill(fillArea, "fill");
        UiWidgets.Apply(fill.gameObject.AddComponent<Image>(), UiSprites.Default("slider_bar_setting"), Color.white);
        var handleArea = UiWidgets.Fill(area, "handle_area");
        var handle = UiWidgets.Rect(handleArea, "handle", 0, 0, 10, 28);
        var hImg = handle.gameObject.AddComponent<Image>();
        UiWidgets.Apply(hImg, UiSprites.Default("slider_btn_setting"), Color.white);
        var s = area.gameObject.AddComponent<Slider>();
        s.fillRect = fill;
        s.handleRect = handle;
        s.targetGraphic = hImg;
        s.direction = Slider.Direction.LeftToRight;
        var step = n.F("step", 0);
        s.minValue = n.F("min", 0);
        s.maxValue = Math.Max(s.minValue + 1e-4f, n.F("max", 1));
        s.wholeNumbers = step >= 1 && Math.Abs(step - Math.Round(step)) < 1e-6;
        s.value = n.F("value", s.minValue);
        s.interactable = n.B("enabled", true);
        TextMeshProUGUI label = null;
        if (showValue)
        {
            var lr = UiWidgets.Rect(rt, "value_area", n.W - 72, 0, 72, n.H);
            label = UiWidgets.Tmp(lr, "value", Fmt(s.value), 24f, UiWidgets.Cream, TextAlignmentOptions.MidlineRight);
        }

        l.Sliders.Add(new SliderWatch { S = s, Node = n, Last = s.value, Label = label, Step = step });
    }

    static string Fmt(float v) => Math.Abs(v - Math.Round(v)) < 1e-4 ? ((int)Math.Round(v)).ToString() : v.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture);

    static void BuildDropdown(Live l, UiNode n, RectTransform rt, float fs)
    {
        var opts = n["options"] as JsonArray ?? new JsonArray();
        var node = n;
        string Current()
        {
            foreach (var o in opts.OfType<JsonObject>())
                if (node["value"] != null && o["value"] != null && o["value"].ToJsonString() == node["value"].ToJsonString()) return UiJson.Text(o["text"], Lang());
            return "";
        }

        var bg = UiWidgets.Img(rt, "bg", UiSprites.Default("btn_dropdown"), Color.white, true);
        if (bg.sprite == null) bg.color = new Color(0.16f, 0.18f, 0.24f, 1f);
        var lr = UiWidgets.Rect(rt, "label_area", 14, 0, n.W - 60, n.H);
        var lab = UiWidgets.Tmp(lr, "label", Current(), fs, UiWidgets.Cream, TextAlignmentOptions.MidlineLeft);
        var ar = UiWidgets.Rect(rt, "arrow", n.W - 40, (n.H - 15) / 2, 27, 15);
        UiWidgets.Apply(ar.gameObject.AddComponent<Image>(), UiSprites.Default("btn_dropdown_arrow"), Color.white);
        var itemH = Math.Max(40f, n.H);
        var list = UiWidgets.Rect(rt, "list", 0, n.H + 2, n.W, itemH * opts.Count);
        UiWidgets.Img(list, "bg", UiSprites.Default("UIbase"), new Color(0.07f, 0.08f, 0.11f, 0.98f), true);
        for (var i = 0; i < opts.Count; i++)
        {
            var o = opts[i] as JsonObject;
            var value = o?["value"];
            var ir = UiWidgets.Rect(list, "item" + i, 0, i * itemH, n.W, itemH);
            var ib = UiWidgets.Img(ir, "bg", UiSprites.Default("UIbase"), new Color(0.12f, 0.13f, 0.18f, 1f), true);
            var b = UiWidgets.Clickable(ir.gameObject, ib, () =>
            {
                node.P["value"] = UiJson.Clone(value);
                lab.text = Current();
                list.gameObject.SetActive(false);
                Fire(l, node, "on_change", value);
            }, "dropdown-item");
            var cb = b.colors;
            cb.highlightedColor = new Color(1.6f, 1.4f, 1.0f, 1f);
            b.colors = cb;
            var tr = UiWidgets.Rect(ir, "text_area", 14, 0, n.W - 28, itemH);
            UiWidgets.Tmp(tr, "text", UiJson.Text(o?["text"], Lang()), fs, UiWidgets.Cream, TextAlignmentOptions.MidlineLeft);
        }

        list.gameObject.SetActive(false);
        list.gameObject.AddComponent<Canvas>().overrideSorting = false;
        Action toggle = () => { if (node.B("enabled", true)) { list.gameObject.SetActive(!list.gameObject.activeSelf); list.SetAsLastSibling(); } };
        UiWidgets.Clickable(rt.gameObject, bg, toggle, "dropdown");
        AddNav(l, rt, toggle);
    }

    static void BuildTabs(Live l, UiNode n, RectTransform rt, float fs)
    {
        var count = Math.Max(1, n.Tabs.Count);
        var w = Math.Min(260f, n.W / count);
        var node = n;
        for (var i = 0; i < n.Tabs.Count; i++)
        {
            var idx = i;
            var tr = UiWidgets.Rect(rt, "tab" + i, i * w, 0, w, UiConst.TabHeader);
            var sel = i == n.TabValue;
            var bg = UiWidgets.Img(tr, "bg", sel ? UiSprites.Default("tab_selected") : null, sel ? Color.white : new Color(1, 1, 1, 0.001f), true);
            UiWidgets.Tmp(tr, "label", n.Tabs[i].Text, fs, sel ? UiWidgets.Gold : UiWidgets.Dim, TextAlignmentOptions.Center, true);
            Action pick = () =>
            {
                if (node.Id != null) l.TabValues[node.Id] = idx;
                Fire(l, node, "on_change", JsonValue.Create(idx));
                Render(l);
            };
            UiWidgets.Clickable(tr.gameObject, bg, pick, "tab");
            AddNav(l, tr, pick);
        }

        var line = UiWidgets.Rect(rt, "line", 0, UiConst.TabHeader - 2, n.W, 2);
        UiWidgets.Apply(line.gameObject.AddComponent<Image>(), null, new Color(UiWidgets.Gold.r, UiWidgets.Gold.g, UiWidgets.Gold.b, 0.5f));
        if (n.TabValue < n.Tabs.Count)
            foreach (var c in n.Tabs[n.TabValue].Children) Build(l, c, rt);
    }

    static void BuildCard(Live l, UiNode n, RectTransform rt)
    {
        var node = n;
        var color = Col(n, "color", Color.white);
        var enabled = n.B("enabled", true);
        var inner = UiWidgets.Img(rt, "inner", UiSprites.Default("UIbase"), new Color(0.06f, 0.07f, 0.10f, 0.94f));
        inner.rectTransform.offsetMin = new Vector2(6, 6);
        inner.rectTransform.offsetMax = new Vector2(-6, -6);
        var glow = UiWidgets.Img(rt, "glow", UiSprites.Default("UIbase"), new Color(color.r, color.g, color.b, 0.10f));
        glow.rectTransform.offsetMin = new Vector2(6, 6);
        glow.rectTransform.offsetMax = new Vector2(-6, -6);
        var frame = UiWidgets.Img(rt, "frame", Spr(l, n, "frame", "bg_weaponitem_frame"), color, true);
        var pad = 22f;
        var y = pad;
        if (n.Has("badge"))
        {
            var br = UiWidgets.Rect(rt, "badge_area", pad, y, n.W - 2 * pad, 30);
            UiWidgets.Tmp(br, "badge", Txt(n, "badge"), 22f, color, TextAlignmentOptions.Center, true);
            y += 34;
        }

        var iconS = Spr(l, n, "icon");
        if (iconS != null)
        {
            var isz = Math.Min(n.W - 2 * pad, Math.Min(140f, n.H * 0.36f));
            var ir = UiWidgets.Rect(rt, "icon", (n.W - isz) / 2, y, isz, isz);
            var ii = ir.gameObject.AddComponent<Image>();
            UiWidgets.Apply(ii, iconS, Color.white);
            ii.preserveAspect = true;
            ii.raycastTarget = false;
            y += isz + 12;
        }

        var fs = n.F("font_size", 30f);
        var tr = UiWidgets.Rect(rt, "title_area", pad, y, n.W - 2 * pad, fs * 1.6f);
        UiWidgets.Tmp(tr, "title", Txt(n, "title"), fs, Color.Lerp(color, Color.white, 0.35f), TextAlignmentOptions.Center, true, true);
        y += fs * 1.6f + 8;
        var line = UiWidgets.Rect(rt, "line", n.W * 0.2f, y, n.W * 0.6f, 2);
        UiWidgets.Apply(line.gameObject.AddComponent<Image>(), null, new Color(color.r, color.g, color.b, 0.6f));
        y += 14;
        var dr = UiWidgets.Rect(rt, "desc_area", pad, y, n.W - 2 * pad, Math.Max(0, n.H - y - pad));
        var desc = UiWidgets.Tmp(dr, "desc", Txt(n, "desc"), fs * 0.72f, UiWidgets.Dim, TextAlignmentOptions.Top, false, true);
        desc.richText = true;
        var sel = UiWidgets.Img(rt, "selected", UiSprites.Default("frame_selected"), UiWidgets.Gold);
        sel.rectTransform.offsetMin = new Vector2(-10, -10);
        sel.rectTransform.offsetMax = new Vector2(10, 10);
        sel.gameObject.SetActive(n.B("selected", false));
        if (!enabled)
        {
            rt.gameObject.AddComponent<CanvasGroup>().alpha = 0.45f;
            return;
        }

        if (n.Has("on_click"))
        {
            var b = UiWidgets.Clickable(rt.gameObject, frame, () => Fire(l, node, "on_click", null), "card");
            var cb = b.colors;
            cb.highlightedColor = new Color(1.3f, 1.3f, 1.3f, 1f);
            cb.pressedColor = new Color(0.8f, 0.8f, 0.8f, 1f);
            b.colors = cb;
            l.Tips.Add(new Tip { Rt = rt, Text = null, Selected = n.B("selected", false) });          // 悬停高亮：由 Tick 显示 selected 角框（Text = null 不出提示）
            AddNav(l, rt, () => Fire(l, node, "on_click", null));
        }
    }

    // ------------------------------------------------------------ 每帧

    public static void Tick()
    {
        ForceTick();                 // 单独一段 try：后面任何一步每帧出错，强制关闭也照样能用
        if (live.Count == 0 && buffered.Count == 0) return;
        try
        {
            var now = Time.unscaledTime;
            if (buffered.Count > 0)
            {
                var hero = 0;
                try { hero = HeroCtrlMgr.HeroID; } catch { }
                if (hero != 0)
                {
                    var keep = buffered.Where(b => b.Obj == hero).ToList();
                    buffered.Clear();
                    foreach (var b in keep) Receive(b.Text);
                }
                else buffered.RemoveAll(b => now - b.At > 5f);
            }

            assembler.Expire(now);
            if (live.Count == 0) return;
            var resized = (Screen.width != lastW || Screen.height != lastH) && lastW > 0;
            foreach (var l in live.Values.ToList())
                if (l.Pending || resized) Render(l);         // 画布刚定好尺寸 / 分辨率变了：重新排版
            if (resized) SyncInput();
            foreach (var l in live.Values.ToList())
            {
                if (l.Def.Modal && l.Watch.Poll(now, out var silentEvt, out var silentSent, out var silentWait))
                    UiDiag.Log("logic-silent-" + l.Def.Full,
                               $"logic-silent screen={l.Def.Full} token={l.Token} event={silentEvt} sent={silentSent} waited={silentWait:0}s " +
                               $"(modal screen still open, no update / close from the logic layer since this event; not closing it — {ForceHelp()}; " +
                               "check runtime.log for 'GFDIAG ui event' / 'logic-error')", 10);
                if (l.Root == null) continue;
                foreach (var c in l.Counts)
                {
                    if (c.Text == null) continue;
                    c.Text.text = UiCountdown.Format(c.Format, c.End - now);
                    if (!c.Fired && now >= c.End) { c.Fired = true; Fire(l, c.Node, "on_end", null); }
                }

                foreach (var s in l.Sliders)
                {
                    if (s.S == null) continue;
                    var v = s.S.value;
                    if (s.Step > 0 && !s.S.wholeNumbers) v = s.S.minValue + (float)Math.Round((v - s.S.minValue) / s.Step) * s.Step;
                    if (s.Label != null) s.Label.text = Fmt(v);
                    if (Math.Abs(v - s.Last) > 1e-5f && !Input.GetMouseButton(0))
                    {
                        s.Last = v;
                        s.Node.P["value"] = JsonValue.Create(v);
                        Fire(l, s.Node, "on_change", JsonValue.Create(v));
                    }
                }

                foreach (var i in l.Inputs)
                {
                    if (i.F == null) continue;
                    var ph = i.F.transform.parent.Find("area/placeholder");
                    if (ph != null) ph.gameObject.SetActive(i.F.text.Length == 0 && !i.F.isFocused);
                    if (i.F.isFocused && (Input.GetKeyDown(KeyCode.Return) || Input.GetKeyDown(KeyCode.KeypadEnter)))
                    {
                        i.Node.P["text"] = JsonValue.Create(i.F.text);
                        Fire(l, i.Node, "on_submit", JsonValue.Create(i.F.text));
                        i.F.DeactivateInputField();
                    }
                }

                Drag(l);
            }

            Hover();
            Keys();
        }
        catch (Exception e)
        {
            UiDiag.Error("tick-failed", e);
        }
    }

    static Live Top() => live.Values.Where(x => x.Root != null && x.Def.Modal).OrderBy(x => x.Def.Layer).ThenBy(x => x.Root.transform.GetSiblingIndex()).LastOrDefault();

    // ------------------------------------------------------------ 强制关闭（防卡死）

    const float HintAlpha = 0.32f;

    static string ForceHelp() => forceHold.Hold > 0 ? $"the player can hold {UiForceClose.KeyLabel(forceKeyName)} {forceHold.Hold:0.#}s to force-close it" : "force-close is off (Ui.ForceCloseKey=none)";

    static bool IsEscKey(KeyCode k) => k == KeyCode.Escape || k == KeyCode.JoystickButton1;

    /// <summary>每帧：按住强制关闭键满时长就关掉最上面的模态界面（与 esc_close 无关）；还没画出来的模态界面（layout-wait）也算——输入已被屏蔽。</summary>
    static void ForceTick()
    {
        try
        {
            var now = Time.unscaledTime;
            var top = Top();
            var target = top ?? live.Values.FirstOrDefault(x => x.Def.Modal);
            var hasModal = target != null && !Workshop.Open;          // 创意工坊在上层时按键归它
            var down = hasModal && forceHold.Hold > 0 && Input.GetKey(forceKey);
            var pressed = down && Input.GetKeyDown(forceKey);
            var consumed = pressed && IsEscKey(forceKey) && top != null && top.Def.EscClose;     // 这一下 Esc 会被普通关闭用掉（Keys），不算强制关闭的开始
            var held = forceHold.HeldFor(now);
            if (forceHold.Update(hasModal, pressed, down, consumed, now))
            {
                UiDiag.Log("force-close-" + target.Def.Full,
                           $"force-close screen={target.Def.Full} token={target.Token} esc_close={target.Def.EscClose} key={forceKeyName} held={Math.Max(held, forceHold.Hold):0.0}s drawn={target.Root != null}", 20);
                UserClose(target, "force");
                hasModal = live.Values.Any(x => x.Def.Modal);
            }

            UpdateHint(hasModal, now);
        }
        catch (Exception e)
        {
            UiDiag.Log("force-tick-failed", $"force-tick-failed {e}", 3);
        }
    }

    static void UpdateHint(bool show, float now)
    {
        var on = show && forceHint && forceHold.Hold > 0;
        if (hintText == null)
        {
            if (!on) return;
            EnsureCanvas();
        }

        var go = hintText.transform.parent.gameObject;
        if (!on)
        {
            if (go.activeSelf) go.SetActive(false);
            return;
        }

        if (!go.activeSelf)
        {
            hintText.text = UiForceClose.Hint(forceKeyName, Lang());       // 语言只在出现时取一次
            go.SetActive(true);
        }

        var c = hintText.color;
        c.a = HintAlpha + (0.95f - HintAlpha) * forceHold.Progress(now);       // 按住时逐渐变亮
        hintText.color = c;
    }

    static void Drag(Live l)
    {
        if (l.TitleBar == null || l.Body == null) return;
        Vector2 mouse = Input.mousePosition;
        var scale = canvas != null ? canvas.scaleFactor : 1f;
        if (!l.Dragging && Input.GetMouseButtonDown(0) && RectTransformUtility.RectangleContainsScreenPoint(l.TitleBar, mouse, null)) { l.Dragging = true; l.DragFrom = mouse; }
        if (!l.Dragging) return;
        if (!Input.GetMouseButton(0)) { l.Dragging = false; return; }
        var d = (mouse - l.DragFrom) / Math.Max(0.01f, scale);
        l.DragFrom = mouse;
        l.Offset += d;
        l.Body.anchoredPosition += d;
    }

    static void Hover()
    {
        if (tipRoot == null) return;
        Vector2 mouse = Input.mousePosition;
        string text = null;
        RectTransform hit = null;
        if (Cursor.visible)
            foreach (var l in live.Values.Where(x => x.Root != null).OrderByDescending(x => x.Root.transform.GetSiblingIndex()))
            {
                for (var i = l.Tips.Count - 1; i >= 0 && hit == null; i--)
                {
                    var t = l.Tips[i];
                    if (t.Rt == null || !t.Rt.gameObject.activeInHierarchy) continue;
                    if (!RectTransformUtility.RectangleContainsScreenPoint(t.Rt, mouse, null)) continue;
                    hit = t.Rt;
                    text = t.Text;
                }

                if (hit != null || l.Def.Modal) break;       // 模态界面挡住下面的
            }

        // 卡片悬停：显示 selected 角框（没有选中态的卡在离开时收起）
        foreach (var l in live.Values)
        foreach (var t in l.Tips)
        {
            if (t.Text != null || t.Rt == null) continue;
            var sel = t.Rt.Find("selected");
            if (sel == null) continue;
            var keep = t.Rt == hit || t.Selected;
            sel.gameObject.SetActive(keep);
        }

        if (string.IsNullOrEmpty(text)) { tipRoot.gameObject.SetActive(false); return; }
        tipText.text = text;
        var size = tipText.GetPreferredValues(text, 392f, 0f);
        var w = Math.Min(420f, Math.Max(80f, size.x + 30f));
        var h = size.y + 30f;
        tipRoot.sizeDelta = new Vector2(w, h);
        var scale = canvas.scaleFactor > 0 ? canvas.scaleFactor : 1f;
        var crt = canvas.GetComponent<RectTransform>();
        var x = mouse.x / scale + 18;
        var y = (Screen.height - mouse.y) / scale + 18;
        if (x + w > crt.rect.width) x = Math.Max(0, mouse.x / scale - w - 12);
        if (y + h > crt.rect.height) y = Math.Max(0, crt.rect.height - h);
        tipRoot.anchoredPosition = new Vector2(x, -y);
        tipRoot.gameObject.SetActive(true);
        tipRoot.SetAsLastSibling();
    }

    static void Keys()
    {
        if (Workshop.Open) return;           // 创意工坊在上层，按键归它
        var top = Top();
        if (top == null) { if (focusFrame != null) focusFrame.gameObject.SetActive(false); return; }
        if ((Input.GetKeyDown(KeyCode.Escape) || Input.GetKeyDown(KeyCode.JoystickButton1)) && top.Def.EscClose)
        {
            UserClose(top, "esc");
            return;
        }

        var navs = top.Navs.Where(x => x.Rt != null && x.Rt.gameObject.activeInHierarchy).ToList();
        if (navs.Count == 0) return;
        var step = 0;
        if (Input.GetKeyDown(KeyCode.Tab)) step = Input.GetKey(KeyCode.LeftShift) || Input.GetKey(KeyCode.RightShift) ? -1 : 1;
        if (Input.GetKeyDown(KeyCode.RightArrow) || Input.GetKeyDown(KeyCode.DownArrow)) step = 1;
        if (Input.GetKeyDown(KeyCode.LeftArrow) || Input.GetKeyDown(KeyCode.UpArrow)) step = -1;
        if (step != 0) top.Focus = top.Focus < 0 ? (step > 0 ? 0 : navs.Count - 1) : ((top.Focus + step) % navs.Count + navs.Count) % navs.Count;
        if (top.Focus >= navs.Count) top.Focus = -1;
        if (top.Focus < 0) { focusFrame.gameObject.SetActive(false); return; }
        var f = navs[top.Focus];
        var corners = new Vector3[4];
        f.Rt.GetWorldCorners(corners);
        var frt = focusFrame.rectTransform;
        frt.position = (corners[0] + corners[2]) / 2;
        var scale = canvas.scaleFactor > 0 ? canvas.scaleFactor : 1f;
        frt.sizeDelta = new Vector2((corners[2].x - corners[0].x) / scale + 16, (corners[2].y - corners[0].y) / scale + 16);
        focusFrame.gameObject.SetActive(true);
        focusFrame.transform.SetAsLastSibling();
        if (Input.GetKeyDown(KeyCode.Return) || Input.GetKeyDown(KeyCode.KeypadEnter) || Input.GetKeyDown(KeyCode.Space) || Input.GetKeyDown(KeyCode.JoystickButton0))
            f.Click();
    }
}

public class ModUiTicker : MonoBehaviour
{
    public ModUiTicker(IntPtr ptr) : base(ptr) { }

    void Update() => ModUi.Tick();
}
