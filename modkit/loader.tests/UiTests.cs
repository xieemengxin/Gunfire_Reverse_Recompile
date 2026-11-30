// mod 自定义界面的客户端纯逻辑（ModUiModel.cs）：分片收齐与解压、事件 15 位打包（与运行时同一算法）、数据绑定 / repeat / visible、布局。
using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using GFMod.Loader;

static class UiTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 界面：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static string Z(string json)
    {
        using var ms = new MemoryStream();
        using (var z = new ZLibStream(ms, CompressionLevel.Optimal, true)) z.Write(Encoding.UTF8.GetBytes(json));
        return Convert.ToBase64String(ms.ToArray());
    }

    public static int Run()
    {
        // 分片
        var payload = "{\"o\":\"open\",\"s\":\"m.pick\",\"t\":3,\"d\":{\"name\":\"" + new string('甲', 300) + "\"}}";
        var b64 = Z(payload);
        var parts = Enumerable.Range(0, (b64.Length + 179) / 180).Select(i => b64.Substring(i * 180, Math.Min(180, b64.Length - i * 180))).ToList();
        var asm = new UiAssembler();
        string got = null;
        for (var i = parts.Count - 1; i >= 0; i--)          // 乱序也能收齐
        {
            Check("分片解析", UiMsg.TryParse($"gfmod:ui:7:{i}:{parts.Count}:{parts[i]}", out var seq, out var idx, out var cnt, out var data) && seq == 7 && idx == i);
            got = asm.Add(7, i, parts.Count, parts[i], 0);
        }

        Check("收齐解压", got == payload);
        asm.Add(8, 0, 2, "x", 0);
        asm.Expire(10);
        Check("超时丢弃残片", asm.PendingCount == 0 && asm.Dropped == 1);
        Check("坏消息", !UiMsg.TryParse("gfmod:ui:1:2:2:x", out _, out _, out _, out _) && !UiMsg.TryParse("gfmod:res:a", out _, out _, out _, out _));

        // 事件打包：与 _uispec.pack_event_bytes 同一结果（运行时测试 test_event_packing_roundtrip 用同样的字节）
        foreach (var n in new[] { 0, 1, 2, 7, 15, 100, 470 })
        {
            var data = Enumerable.Range(0, n).Select(i => (byte)((i * 37 + 11) % 256)).ToArray();
            var w = UiEventCodec.Pack(data);
            Check($"事件打包 {n} 字节", w.Count <= 255 && w.All(x => x >= 0 && x < 32768) && UiEventCodec.Unpack(w).SequenceEqual(data));
        }

        var known = UiEventCodec.Pack(new byte[] { 0x7b, 0x7d });
        Check("事件打包与 Python 逐值相同", string.Join(",", known) == "18261,2,15806,16384", string.Join(",", known));
        var ev = Encoding.UTF8.GetString(UiEventCodec.EventJson(5, "m.pick", "choose", "card", 2, "cards", JsonValue.Create(true)));
        Check("事件 JSON", ev == "{\"t\":5,\"s\":\"m.pick\",\"e\":\"choose\",\"w\":\"card\",\"i\":2,\"l\":\"cards\",\"v\":true}", ev);

        // 绑定
        var layout = JsonNode.Parse("{\"type\":\"window\",\"title\":\"{title}\",\"size\":[1000,600],\"children\":[" +
            "{\"type\":\"row\",\"layout\":\"h\",\"spacing\":20,\"justify\":\"center\",\"size\":[0,400],\"children\":[{\"type\":\"repeat\",\"items\":\"cards\",\"template\":" +
            "{\"type\":\"card\",\"title\":\"{name} #{n}\",\"color\":\"{color}\",\"size\":[200,300],\"on_click\":\"choose\",\"visible\":\"{show}\"}}]}," +
            "{\"type\":\"text\",\"text\":{\"SimpleCN\":\"剩 {left} 次\",\"English\":\"{left} left\"},\"anchor\":\"bottom\",\"pos\":[0,20]}," +
            "{\"type\":\"button\",\"text\":\"a{{b}}\",\"enabled\":\"{can}\"}]}").AsObject();
        var data2 = JsonNode.Parse("{\"title\":{\"SimpleCN\":\"选\"},\"left\":2,\"can\":false,\"cards\":[{\"name\":\"甲\",\"color\":\"#ff0000\",\"show\":true},{\"name\":\"乙\",\"show\":true},{\"name\":\"丙\",\"show\":false}]}").AsObject();
        var root = UiBind.Resolve(layout, data2, "SimpleCN");
        var row = root.Children[0];
        Check("repeat 展开 + visible", row.Children.Count == 2 && row.Children[1].Index == 1 && row.Children[1].ListKey == "cards");
        Check("插值与 {n}", UiJson.Text(row.Children[0]["title"], "SimpleCN") == "甲 #1" && row.Children[1].S("title") == "乙 #2");
        Check("整串绑定保留类型", root.Children[2].B("enabled", true) == false && UiJson.Text(root["title"], "SimpleCN") == "选");
        Check("多语言文字里插值", UiJson.Text(root.Children[1]["text"], "SimpleCN") == "剩 2 次" && UiJson.Text(root.Children[1]["text"], "English") == "2 left");
        Check("转义", root.Children[2].S("text") == "a{b}");
        Check("缺的键 -> 空", row.Children[1].S("color") == null);

        // 布局
        UiLayout.Arrange(root);
        Check("窗口居中", Math.Abs(root.X - 460) < 0.01 && Math.Abs(root.Y - 240) < 0.01, $"{root.X},{root.Y}");
        var inner = UiLayout.Inner(root);
        Check("窗口内边距与标题", inner.L == UiConst.WindowPadding && inner.T == UiConst.WindowPadding + UiConst.WindowTitle);
        Check("size 0 = 撑满内宽", Math.Abs(row.W - inner.W) < 0.01 && row.H == 400);
        var c0 = row.Children[0];
        var c1 = row.Children[1];
        Check("横排居中 + 间距", Math.Abs(c0.X - (inner.W - 420) / 2) < 0.01 && Math.Abs(c1.X - c0.X - 220) < 0.01 && Math.Abs(c0.Y - 50) < 0.01, $"{c0.X} {c1.X} {c0.Y}");
        var txt = root.Children[1];
        Check("锚点 bottom + 偏移（y 向上）", Math.Abs(txt.Y - (inner.T + inner.H - 20 - 40)) < 0.01 && Math.Abs(txt.X - (inner.L + (inner.W - 300) / 2)) < 0.01, $"{txt.X},{txt.Y}");

        var grid = UiBind.Resolve(JsonNode.Parse("{\"type\":\"grid\",\"layout\":\"grid\",\"size\":[300,300],\"spacing\":10,\"children\":[" +
            string.Join(",", Enumerable.Range(0, 5).Select(_ => "{\"type\":\"icon\",\"size\":[90,90]}")) + "]}").AsObject(), null, "");
        UiLayout.Arrange(grid);
        Check("网格自动列数与换行", grid.Children[2].X == 200 && grid.Children[3].X == 0 && grid.Children[3].Y == 100 && Math.Abs(grid.ContentH - 190) < 0.01,
              $"{grid.Children[2].X} {grid.Children[3].X} {grid.Children[3].Y} {grid.ContentH}");
        var tr = UiBind.Resolve(JsonNode.Parse("{\"type\":\"image\",\"anchor\":\"top_right\",\"pos\":[-20,-10],\"size\":[64,32]}").AsObject(), null, "");
        UiLayout.Arrange(tr);
        Check("右上角", tr.X == 1920 - 20 - 64 && tr.Y == 10);

        // 分辨率与缩放：画布按高度匹配（UiScale.Match = 1），根节点按锚点放、放不下等比缩小，屏幕矩形完全在屏幕内
        foreach (var (sw, sh) in new[] { (1280f, 720f), (1920f, 1080f), (2560f, 1440f), (2576f, 1440f), (3440f, 1440f), (3840f, 2160f), (1600f, 1200f), (1280f, 1024f) })
        {
            var (cw, ch) = UiScale.CanvasSize(sw, sh);
            var f = UiScale.Factor(sw, sh);
            Check($"画布 {sw}x{sh}：高度 1080、宽按比例", Math.Abs(ch - 1080) < 0.01 && Math.Abs(cw - 1080 * sw / sh) < 0.01 && Math.Abs(f - sh / 1080) < 1e-4, $"{cw}x{ch} f={f}");
            var win = UiBind.Resolve(JsonNode.Parse("{\"type\":\"window\",\"title\":\"t\",\"size\":[1320,740]}").AsObject(), null, "");
            UiLayout.Arrange(win, cw, ch);
            var r = UiScale.ScreenRect(win, sw, sh);
            var expectScale = Math.Min(1f, (cw - 2 * UiScale.Margin) / 1320f);
            Check($"居中窗口 {sw}x{sh}：中心 = 屏幕中心", Math.Abs(r.X + r.W / 2 - sw / 2) < 0.5 && Math.Abs(r.Y + r.H / 2 - sh / 2) < 0.5, $"{r}");
            Check($"居中窗口 {sw}x{sh}：大小按参考分辨率等比（放不下才缩）", Math.Abs(win.Scale - expectScale) < 1e-4 && Math.Abs(r.W - 1320 * f * expectScale) < 0.5 && Math.Abs(r.H - 740 * f * expectScale) < 0.5, $"{r} scale={win.Scale}");
            Check($"居中窗口 {sw}x{sh}：在屏幕内", r.X >= -0.01 && r.Y >= -0.01 && r.X + r.W <= sw + 0.01 && r.Y + r.H <= sh + 0.01, $"{r}");
            var big = UiBind.Resolve(JsonNode.Parse("{\"type\":\"window\",\"size\":[2400,1300],\"anchor\":\"top_left\",\"pos\":[40,-40]}").AsObject(), null, "");
            UiLayout.Arrange(big, cw, ch);
            var rb = UiScale.ScreenRect(big, sw, sh);
            Check($"超大窗口 {sw}x{sh}：等比缩到安全边距内", big.Scale < 1 && rb.X >= 0 && rb.Y >= 0 && rb.X + rb.W <= sw + 0.01 && rb.Y + rb.H <= sh + 0.01 &&
                  Math.Abs(rb.W / rb.H - 2400f / 1300f) < 1e-3 && (rb.W <= (cw - 2 * UiScale.Margin) * f + 0.5) && (rb.H <= (ch - 2 * UiScale.Margin) * f + 0.5), $"{rb} scale={big.Scale}");
            var hud = UiBind.Resolve(JsonNode.Parse("{\"type\":\"column\",\"layout\":\"v\",\"anchor\":\"left\",\"pos\":[18,60],\"size\":[64,720]}").AsObject(), null, "");
            UiLayout.Arrange(hud, cw, ch);
            var rh = UiScale.ScreenRect(hud, sw, sh);
            Check($"左侧 HUD {sw}x{sh}：贴左缘、竖直位置按高度等比", Math.Abs(rh.X - 18 * f) < 0.5 && Math.Abs(rh.Y - (540 - 60 - 360) * f) < 0.5 && hud.Scale == 1, $"{rh}");
        }

        var off = UiBind.Resolve(JsonNode.Parse("{\"type\":\"panel\",\"size\":[300,200],\"anchor\":\"top_right\",\"pos\":[200,50]}").AsObject(), null, "");
        UiLayout.Arrange(off);
        Check("偏出屏幕的面板夹回屏幕内", off.X == 1920 - 300 && off.Y == 0, $"{off.X},{off.Y}");

        Check("颜色", UiColor.Parse("#ff000080") is { } c && c.R == 1 && Math.Abs(c.A - 128 / 255f) < 1e-6 && UiColor.Parse("gold") != null && UiColor.Parse("x") == null);
        Check("倒计时", UiCountdown.Format("$mm:$ss", 65.2) == "01:06" && UiCountdown.Format(null, 0.4) == "1" && UiCountdown.Format("$t", 1.25) == "1.3");

        // client.json -> 界面定义
        var defs = UiScreenDef.ParseAll("m", "/x", "{\"screens\":[{\"id\":\"pick\",\"modal\":true,\"dim\":0.6,\"esc_close\":false,\"close_on_death\":true,\"layer\":0,\"layout\":{\"type\":\"text\"},\"defaults\":{\"a\":1},\"hash\":\"abcd0123\"}]," +
                                            "\"sprites\":{\"game:UIbase\":{\"atlas\":\"Res/Atlas/Common/Common\",\"name\":\"UIbase\",\"w\":32,\"h\":32,\"border\":[5,5,5,5]}},\"images\":{}}");
        Check("界面定义", defs.Count == 1 && defs[0].Full == "m.pick" && !defs[0].EscClose && defs[0].Sprites.ContainsKey("game:UIbase") && defs[0].Defaults["a"] != null);

        SpriteKeys();
        ForceClose();
        LogicWatch();
        LegacyFont();
        return failures;
    }

    // 旧版 UGUI Text 的字体（UiFontPick）：只用动态字体、固定优先级，与加载顺序无关。
    // 实机（试玩玩家）：以前取 FindObjectsOfTypeAll<Font>() 的第一个，取到了游戏的位图数字字体，技能栏的冷却数 / 按键名 / 充能数 / 资源条标签被放大成满屏色块。
    static void LegacyFont()
    {
        UiFontPick.Candidate F(string n, bool dyn, bool cjk = false, int size = 0) => new(n, dyn, cjk, size);
        var loaded = new[] { F("DamageNumber", false, size: 1), F("Arial", true), F("NotoSerifSC-Medium", true, true, 16), F("CritNumber", false, size: 1) };
        var i = UiFontPick.Choose(loaded);
        Check("旧版字体：位图（非动态）字体排在第一个也不选；有含中文的动态字体就选它", i == 2, $"i={i}");
        var names = new System.Collections.Generic.HashSet<string>();
        foreach (var perm in new[] { new[] { 0, 1, 2, 3 }, new[] { 3, 2, 1, 0 }, new[] { 1, 3, 0, 2 }, new[] { 2, 0, 3, 1 } })
        {
            var list = perm.Select(k => loaded[k]).ToArray();
            names.Add(list[UiFontPick.Choose(list)].Name);
        }

        Check("旧版字体：与加载顺序无关（每台机器选同一个）", names.Count == 1 && names.Contains("NotoSerifSC-Medium"), string.Join(",", names));
        var noCjk = new[] { F("Zeta", true), F("Bitmap", false), F("Alpha", true) };
        Check("旧版字体：都不含中文时按名字取（确定）", noCjk[UiFontPick.Choose(noCjk)].Name == "Alpha");
        Check("旧版字体：一个动态字体都没有 -> -1（用内置 Arial），绝不退到位图字体", UiFontPick.Choose(new[] { F("DamageNumber", false), F("CritNumber", false) }) == -1 &&
              UiFontPick.Choose(Array.Empty<UiFontPick.Candidate>()) == -1);
        Check("旧版字体：日志列出被排除的位图字体", UiFontPick.Static(loaded) == "[CritNumber(1),DamageNumber(1)]", UiFontPick.Static(loaded));
        Check("旧版字体：探测中文用的字", UiFontPick.CjkProbe == '中');
        // 字形高度兜底（UiKit.GuardText 用同一个判断）：1440p 上 16 号字正常约 25px；30px 高的位图字形按 字号 / font.fontSize（= 16 / 1）放大后约 640px，远超 25%
        Check("旧版 Text 兜底：正常字号放得下，按位图字体放大的字形会被隐藏", !UiOversize.Exceeds(16 * 1.15 * 1.333, 1440) && UiOversize.Exceeds(30 * 16 / 1.0 * 1.333, 1440));
    }

    // 错图：同名精灵在多个图集里（1001 在 pet / monster / weaponicon），取用与缓存都按"图集路径/名字"（= LoadSubSpriteInAtlas 的参数）
    static void SpriteKeys()
    {
        var defs = UiScreenDef.ParseAll("m", "/x", "{\"screens\":[{\"id\":\"a\",\"layout\":{\"type\":\"text\"}}],\"sprites\":{" +
                                                  "\"game:1001\":{\"atlas\":\"Res/Atlas/Pet/Pet\",\"name\":\"1001\",\"w\":252,\"h\":180,\"border\":[0,0,0,0]}," +
                                                  "\"game:weaponicon/1001\":{\"atlas\":\"Res/Atlas/Weaponicon/Weaponicon\",\"name\":\"1001\",\"w\":500,\"h\":500,\"border\":[0,0,0,0]}}}");
        var sp = defs[0].Sprites;
        var k1 = UiSpriteKey.Of(UiJson.Str(sp["game:1001"]["atlas"]), UiJson.Str(sp["game:1001"]["name"]));
        var k2 = UiSpriteKey.Of(UiJson.Str(sp["game:weaponicon/1001"]["atlas"]), UiJson.Str(sp["game:weaponicon/1001"]["name"]));
        Check("精灵键：同名不同图集是两个键", k1 == "Res/Atlas/Pet/Pet/1001" && k2 == "Res/Atlas/Weaponicon/Weaponicon/1001" && k1 != k2, $"{k1} {k2}");
        Check("精灵键：没有图集不取（不按名字）", UiSpriteKey.Of(null, "1001") == null && UiSpriteKey.Of("", "1001") == null && UiSpriteKey.Of("Res/Atlas/Pet/Pet", "") == null);
        Check("精灵键：名字里不能带路径分隔（LoadSubSpriteInAtlas 按最后一个 / 切）", UiSpriteKey.Of("Res/Atlas/Pet/Pet", "a/b") == null && UiSpriteKey.Of("Res/Atlas/Pet/Pet/", "1001") == "Res/Atlas/Pet/Pet/1001");
    }

    // 软锁：按住强制关闭键（缺省 Esc 1.5 秒）关最上面的模态界面
    static void ForceClose()
    {
        Check("强制关闭配置：缺省", UiForceClose.Parse(UiForceClose.Default, out var k, out var h, out var note) && k == "Escape" && h == 1.5f && note == null);
        Check("强制关闭配置：关掉", !UiForceClose.Parse("none", out _, out _, out _) && !UiForceClose.Parse(" OFF ", out _, out _, out _) && !UiForceClose.Parse("", out _, out _, out _) && !UiForceClose.Parse(null, out _, out _, out _));
        Check("强制关闭配置：只写键", UiForceClose.Parse("F8", out k, out h, out note) && k == "F8" && h == UiForceClose.DefaultHold && note == null);
        Check("强制关闭配置：秒数夹到范围", UiForceClose.Parse("Escape:30", out _, out h, out note) && h == UiForceClose.MaxHold && note != null &&
                                         UiForceClose.Parse("Escape:0", out _, out h, out _) && h == UiForceClose.MinHold);
        Check("强制关闭配置：写错按缺省", UiForceClose.Parse("Escape:abc", out _, out h, out note) && h == UiForceClose.DefaultHold && note != null &&
                                        UiForceClose.Parse("a:b:c", out k, out _, out note) && k == "Escape" && note != null);
        Check("强制关闭提示文字", UiForceClose.Hint("Escape", "SimpleCN") == "按住 Esc 强制关闭" && UiForceClose.Hint("Escape", "English") == "Hold Esc to force close" &&
                                 UiForceClose.Hint("F8", "") == "按住 F8 强制关闭");

        var s = new UiHoldClose(1.5f);
        // 有模态界面时按下、一直按着：满 1.5 秒触发一次，之后不松开不会再触发
        var fired = new System.Collections.Generic.List<float>();
        for (var t = 0f; t <= 5f; t += 0.1f)
            if (s.Update(true, t == 0f, true, false, t)) fired.Add(t);
        Check("按住满时长触发一次（不连关下面的界面）", fired.Count == 1 && Math.Abs(fired[0] - 1.5f) < 0.11f, string.Join(",", fired));
        // 中途松开：清零
        s = new UiHoldClose(1.5f);
        var any = s.Update(true, true, true, false, 0f) | s.Update(true, false, true, false, 1.0f) | s.Update(true, false, false, false, 1.1f) |
                  s.Update(true, true, true, false, 1.2f) | s.Update(true, false, true, false, 2.6f);
        Check("中途松开清零", !any && s.Update(true, false, true, false, 2.7f), $"progress={s.Progress(2.6f)}");
        // 这次按下被普通 Esc 关闭（esc_close=True）用掉：不开始计时，下面还有 esc_close=False 的界面也不会被连带关掉
        s = new UiHoldClose(1.5f);
        var c1 = s.Update(true, true, true, true, 0f);
        var c2 = s.Update(true, false, true, false, 3f);
        Check("普通 Esc 关闭用掉的那一下不计时", !c1 && !c2 && !s.Holding);
        // 没有模态界面时按着：不计时；模态界面在按着的过程中出现：要重新按下才开始
        s = new UiHoldClose(1.5f);
        var n1 = s.Update(false, true, true, false, 0f);
        var n2 = s.Update(true, false, true, false, 2f);
        var n3 = s.Update(true, true, true, false, 2.1f);
        var n4 = s.Update(true, false, true, false, 3.7f);
        Check("模态界面出现后要重新按下", !n1 && !n2 && !n3 && n4);
        // 关掉（Hold = 0）：永不触发；进度
        s = new UiHoldClose(0f);
        Check("配置关掉不触发", !s.Update(true, true, true, false, 0f) && !s.Update(true, false, true, false, 99f));
        s = new UiHoldClose(2f);
        s.Update(true, true, true, false, 10f);
        Check("按住进度", Math.Abs(s.Progress(11f) - 0.5f) < 1e-4 && Math.Abs(s.HeldFor(11f) - 1f) < 1e-4 && s.Progress(20f) == 1f);
    }

    // 逻辑层久不响应：只提示一次，逻辑层再发消息就清零
    static void LogicWatch()
    {
        var w = new UiLogicWatch();
        Check("没发事件不提示", !w.Poll(100f, out _, out _, out _));
        w.OnSend("choose", 10f);
        w.OnSend("choose", 12f);
        Check("不满 30 秒不提示", !w.Poll(39.9f, out _, out _, out _));
        Check("满 30 秒提示一次（从第一个没响应的事件算）", w.Poll(40f, out var evt, out var sent, out var waited) && evt == "choose" && sent == 2 && Math.Abs(waited - 30f) < 1e-4 &&
                                                       !w.Poll(80f, out _, out _, out _));
        w.OnLogic();
        Check("逻辑层有消息后清零", !w.Poll(200f, out _, out _, out _));
        w.OnSend("reroll", 300f);
        Check("清零后重新计时", !w.Poll(329f, out _, out _, out _) && w.Poll(330f, out evt, out sent, out _) && evt == "reroll" && sent == 1);
    }
}
