// 背包界面（Tab）武器页的数据模型（纯逻辑，不碰 Unity，离线可测）：启用策略、三张武器卡与底栏的内容、属性换算、版式计算。
// 读数据与绘制在 BagUiView.cs，依据见 modkit/docs/weapon_ui.md。原版武器区被屏蔽后由自绘页取代（不再改造 / 复制原版卡）。
using System;
using System.Collections.Generic;
using System.Linq;

namespace GFMod.Loader;

enum BagUiMode { Auto, Always, Off }

static class BagUiPolicy
{
    public static BagUiMode ParseMode(string text)
    {
        return (text ?? "").Trim().ToLowerInvariant() switch
        {
            "always" or "on" or "true" => BagUiMode.Always,
            "off" or "never" or "false" => BagUiMode.Off,
            _ => BagUiMode.Auto,
        };
    }

    /// <summary>
    /// always（缺省）：任何时候都用自绘武器页；auto：第 3 位当前装着的武器是 mod 声明了可带铭刻的基础武器时才用；off：完全不碰原版。
    /// slot3Sid：第 3 位武器的 SID（没有武器传 0）；inscribable：mod 声明了 inscribable 的武器 SID 集合。
    /// </summary>
    public static bool ShouldUse(BagUiMode mode, int slot3Sid, ICollection<int> inscribable) => mode switch
    {
        BagUiMode.Always => true,
        BagUiMode.Off => false,
        _ => slot3Sid != 0 && inscribable != null && inscribable.Contains(slot3Sid),
    };
}

/// <summary>一张武器卡要显示的数据（从客户端的 ItemObject / NewItemProp 取出的快照；诊断日志与"是否取到"的判断用）。</summary>
sealed class BagCardData
{
    public int Pos;                                  // 装备位：1、2 主武器，3 基础武器
    public int ItemId;                               // 0 表示这个位置没有武器
    public int Sid;
    public int Grade;
    public int Element;
    public float Att;
    public int CurBullet, MaxBullet;
    public List<int> Inscriptions = new();           // 铭刻 SID（去掉 0 占位）
    public int EnhanceCount;
    public string Name = "";
    public int Quality;
    public string IconPath = "";
    public List<(string Label, string Value)> Stats = new();
    public List<InsLine> Lines = new();              // 铭刻的名称 / 描述 / 种类（取不到文本时为空，只有 SID）
    public bool Present => ItemId != 0 && Sid != 0;
}

static class BagCards
{
    /// <summary>从原始铭刻数组（6 个槽，空位是 0）取出有效铭刻。</summary>
    public static List<int> RealInscriptions(IEnumerable<int> raw) => (raw ?? Array.Empty<int>()).Where(x => x != 0).ToList();

    /// <summary>日志用：一行写清三张卡各自取到了什么。</summary>
    public static string Describe(IEnumerable<BagCardData> cards) => string.Join(" | ", cards.OrderBy(c => c.Pos).Select(c =>
        c.Present
            ? $"位{c.Pos}: SID={c.Sid} 等级={c.Grade} 元素={c.Element} 攻击={c.Att:0.#} 弹={c.CurBullet}/{c.MaxBullet} 铭刻{c.Inscriptions.Count}条[{string.Join(",", c.Inscriptions)}] 强化{c.EnhanceCount}"
            : $"位{c.Pos}: 空"));

    /// <summary>没取到数据的位置（位置 1、2 允许为空——没拿满两把枪；第 3 位基础武器必须有）。</summary>
    public static List<int> Missing(IEnumerable<BagCardData> cards)
    {
        var byPos = cards.ToDictionary(c => c.Pos);
        var miss = new List<int>();
        if (!byPos.TryGetValue(3, out var third) || !third.Present) miss.Add(3);
        return miss;
    }
}

enum InsKind { Normal, Rare, Exclusive, Gemini, Etch }

sealed class InsLine
{
    public int Sid;
    public string Name = "", Desc = "";
    public InsKind Kind;
}

enum Element { Normal, Fire, Corrosion, Thunder }

/// <summary>弹药一格：弹种 SID、现有数量、上限、图标路径。</summary>
sealed class AmmoEntry
{
    public int Sid, Amount, Max;
    public string IconPath = "", Name = "";
}

/// <summary>备用（秘藏）武器槽一格：装备位 11100 + 槽号。</summary>
sealed class SpareSlot
{
    public int Slot, Pos, Sid;
    public string IconPath = "";
    public bool Present => Sid != 0;
}

sealed class BagPageData
{
    public List<BagCardData> Cards = new();
    public List<AmmoEntry> Ammo = new();
    public List<SpareSlot> Spare = new();
    public int CurrentPos;                           // 当前手持的装备位（HeroEquipWeapon.CurPos）；0 表示不明
    public int HeroKey;                              // 读到数据用的英雄键（0 = 默认，即 HeroCtrlMgr.HeroID）

    /// <summary>刷新判据：内容没变就不重绘。</summary>
    public string Signature() => string.Join("|", Cards.Select(c => $"{c.Pos}:{c.ItemId}:{c.Sid}:{c.Grade}:{c.EnhanceCount}:{c.CurBullet}/{c.MaxBullet}:{string.Join(",", c.Inscriptions)}")) +
        "#" + string.Join(",", Ammo.Select(a => $"{a.Sid}:{a.Amount}")) + "#" + string.Join(",", Spare.Select(x => $"{x.Slot}:{x.Sid}")) + "#" + CurrentPos;

    /// <summary>日志（GFDIAG bag-data）：三把武器的 SID / 等级 / 铭刻条数，加弹药、备用槽、手持位。纯 ASCII。</summary>
    public string Diag() => $"hero={HeroKey} cur={CurrentPos} " + string.Join(" ", Cards.OrderBy(c => c.Pos).Select(c =>
            c.Present ? $"pos{c.Pos}[sid={c.Sid} grade={c.Grade}+{c.EnhanceCount} ins={c.Inscriptions.Count} named={c.Lines.Count(l => l.Name.Length > 0)} ele={c.Element} q={c.Quality} icon={(c.IconPath.Length > 0 ? 1 : 0)} mag={c.CurBullet}/{c.MaxBullet}]" : $"pos{c.Pos}[empty]")) +
        " ammo=" + string.Join(",", Ammo.Select(a => $"{a.Sid}:{a.Amount}/{a.Max}")) + " spare=" + string.Join(",", Spare.Select(x => $"{x.Slot}:{x.Sid}"));
}

static class BagPage
{
    /// <summary>NewItemProp.ElementType 是伤害类型位（ServerDefine.DamageElement：火 1024、腐蚀 512、雷 256、物理 2048）。</summary>
    public static Element ElementOf(int raw) => (raw & 1024) != 0 ? Element.Fire : (raw & 512) != 0 ? Element.Corrosion : (raw & 256) != 0 ? Element.Thunder : Element.Normal;

    public static string ElementName(Element e, bool zh) => e switch
    {
        Element.Fire => zh ? "火" : "Fire",
        Element.Corrosion => zh ? "腐蚀" : "Corrosion",
        Element.Thunder => zh ? "雷" : "Thunder",
        _ => zh ? "物理" : "Physical",
    };

    public static (float R, float G, float B) ElementColor(Element e) => e switch
    {
        Element.Fire => (1f, 0.45f, 0.20f),
        Element.Corrosion => (0.45f, 0.85f, 0.30f),
        Element.Thunder => (0.35f, 0.70f, 1f),
        _ => (0.85f, 0.85f, 0.85f),
    };

    /// <summary>武器品质（NewItemProp.Quality）：1 白、2 绿、3 蓝、4 紫、5 橙，其余按白。具体数值对应游戏表，实机日志里有 q=，色阶看图确认。</summary>
    public static (float R, float G, float B) QualityColor(int q) => q switch
    {
        2 => (0.45f, 0.85f, 0.45f),
        3 => (0.40f, 0.65f, 1f),
        4 => (0.75f, 0.50f, 1f),
        >= 5 => (1f, 0.65f, 0.20f),
        _ => (0.95f, 0.95f, 0.95f),
    };

    /// <summary>铭刻种类：从 InscriptionString.m_Type（字符串）判断；双子 / 专属 / 稀有按关键字，其余普通。etch=true 表示这是蚀刻（额外铭刻）出来的。</summary>
    public static InsKind KindOf(string type, bool etch = false)
    {
        var t = (type ?? "").ToLowerInvariant();
        if (etch) return InsKind.Etch;
        if (t.Contains("double") || t.Contains("gemini") || t.Contains("twin")) return InsKind.Gemini;
        if (t.Contains("exclusive") || t.Contains("legend") || t.Contains("myth")) return InsKind.Exclusive;
        if (t.Contains("rare")) return InsKind.Rare;
        return InsKind.Normal;
    }

    public static (float R, float G, float B) KindColor(InsKind k) => k switch
    {
        InsKind.Rare => (0.45f, 0.75f, 1f),
        InsKind.Exclusive => (1f, 0.65f, 0.20f),
        InsKind.Gemini => (0.80f, 0.55f, 1f),
        InsKind.Etch => (0.95f, 0.45f, 0.55f),
        _ => (1f, 0.62f, 0.18f),                          // 原版铭刻行是橙色
    };

    /// <summary>原版卡（PCWeaponBaseTitle.CalculateNum）的换算：伤害 = Trajectory*Att/100（弹丸数 > 1 时写成 "Att x 弹丸数"），暴击倍率 = CrazyEff/10000 取一位小数，
    /// 异常概率 = DebuffProb/100，弹匣 = MaxBullet，射速（发/分，原版的简化支路）= 10000/(10000/AttSpeed + 1)。</summary>
    public static List<(string Label, string Value)> StatRows(float att, int trajectory, int crazyEff, int debuffProb, int maxBullet, int attSpeed, bool zh)
    {
        var rows = new List<(string, string)>();
        var pellets = trajectory / 100f;
        var dmg = pellets <= 1f ? ((int)Math.Ceiling(att)).ToString() : $"{(int)Math.Ceiling(att)}x{pellets:0.##}";
        rows.Add((zh ? "伤害" : "Damage", dmg));
        rows.Add((zh ? "暴击倍率" : "Crit", ((int)(crazyEff / 10000f * 10f) / 10f).ToString("0.0") + "x"));
        rows.Add((zh ? "弹匣" : "Magazine", maxBullet.ToString()));
        rows.Add((zh ? "射速" : "Fire rate", attSpeed > 0 ? (10000 / (10000 / attSpeed + 1)).ToString() : "-"));
        rows.Add((zh ? "异常概率" : "Status", $"{debuffProb / 100}%"));
        return rows;
    }

    public static string SlotName(int pos, bool zh) => pos switch
    {
        1 => zh ? "一号位" : "Slot 1",
        2 => zh ? "二号位" : "Slot 2",
        _ => zh ? "初始武器" : "Starter",
    };
}

/// <summary>一个矩形（中心坐标系：原点在页面中心，y 向上）。</summary>
readonly record struct R(float X, float Y, float W, float H)
{
    public float Left => X - W / 2f;
    public float Right => X + W / 2f;
    public float Bottom => Y - H / 2f;
    public float Top => Y + H / 2f;
    public bool Overlaps(R o) => Left < o.Right - 1e-3f && o.Left < Right - 1e-3f && Bottom < o.Top - 1e-3f && o.Bottom < Top - 1e-3f;
    public bool Contains(R o) => o.Left >= Left - 1e-3f && o.Right <= Right + 1e-3f && o.Bottom >= Bottom - 1e-3f && o.Top <= Top + 1e-3f;
}

/// <summary>卡内部各区（相对页面中心的绝对坐标）。</summary>
sealed class CardRects
{
    public R Card, Head, Icon, Title, Stats, Inscriptions;
}

/// <summary>自绘武器页的版式：按页面实际尺寸（1280x720 到 3840x2160）排布，字号与间距随高度缩放（参考高度 1080）。</summary>
sealed class PageLayout
{
    public const float TopReserve = 0.20f;           // 顶部留给背包标题与页签（原版武器卡上缘在中心上方 315/1080）
    public const float SideMargin = 0.03f;           // 左右留白（占宽）
    public const float Gap = 0.012f;                 // 卡间距（占宽）
    public const float FooterRatio = 0.11f;          // 底栏占高，必须 <= 1/8
    public const float BottomMargin = 0.025f;        // 底栏离页面下缘（占高）

    public float W, H, Scale;
    public List<CardRects> Cards = new();
    public R Footer, Ammo, Spare;

    public static PageLayout Compute(float w, float h)
    {
        var l = new PageLayout { W = w, H = h, Scale = h / 1080f };
        var s = l.Scale;
        var margin = w * SideMargin;
        var gap = w * Gap;
        var cardW = (w - 2 * margin - 2 * gap) / 3f;
        var footerH = h * FooterRatio;
        var footerBottom = -h / 2f + h * BottomMargin;
        l.Footer = new R(0, footerBottom + footerH / 2f, w - 2 * margin, footerH);
        var cardsTop = h / 2f - h * TopReserve;
        var cardsBottom = footerBottom + footerH + h * 0.015f;
        var cardH = cardsTop - cardsBottom;
        for (var i = 0; i < 3; i++)
        {
            var cx = -w / 2f + margin + cardW / 2f + i * (cardW + gap);
            var c = new CardRects { Card = new R(cx, (cardsTop + cardsBottom) / 2f, cardW, cardH) };
            var pad = 14f * s;
            var innerW = cardW - 2 * pad;
            var top = c.Card.Top - pad;
            c.Head = new R(cx, top - 18f * s, innerW, 36f * s);                       // 位名 + 按键
            top -= 44f * s;
            var iconSize = Math.Min(96f * s, innerW * 0.30f);
            c.Icon = new R(c.Card.Left + pad + iconSize / 2f, top - iconSize / 2f, iconSize, iconSize);
            c.Title = new R(c.Icon.Right + 10f * s + (innerW - iconSize - 10f * s) / 2f, c.Icon.Y, innerW - iconSize - 10f * s, iconSize);   // 名称 / 等级 / 元素
            top -= iconSize + 10f * s;
            var statH = 5 * 24f * s;
            c.Stats = new R(cx, top - statH / 2f, innerW, statH);
            top -= statH + 10f * s;
            var insBottom = c.Card.Bottom + pad;
            c.Inscriptions = new R(cx, (top + insBottom) / 2f, innerW, Math.Max(0f, top - insBottom));
            l.Cards.Add(c);
        }

        var side = l.Footer.W * 0.37f;                    // 左右各一块，中间留 26% 给原版的"灵气连接"按钮
        l.Ammo = new R(l.Footer.Left + side / 2f, l.Footer.Y, side, footerH);
        l.Spare = new R(l.Footer.Right - side / 2f, l.Footer.Y, side, footerH);
        return l;
    }

    /// <summary>铭刻区放 count 条：每条的高度与最大字号（条数多时缩小，保证放得下；字号下限 9 * 缩放，再多就截断）。</summary>
    public (float RowH, float FontMax, int Shown) InscriptionRows(int count, float areaH)
    {
        if (count <= 0) return (0f, 0f, 0);
        var s = Scale;
        var ideal = 64f * s;
        var minRow = 30f * s;
        var rowH = Math.Min(ideal, areaH / count);
        var shown = count;
        if (rowH < minRow) { rowH = minRow; shown = Math.Max(1, (int)(areaH / minRow)); }
        return (rowH, Math.Max(9f * s, Math.Min(20f * s, rowH * 0.34f)), Math.Min(shown, count));
    }

    public bool Valid()
    {
        var page = new R(0, 0, W, H);
        for (var i = 0; i < Cards.Count; i++)
        {
            var c = Cards[i];
            if (!page.Contains(c.Card) || !c.Card.Contains(c.Head) || !c.Card.Contains(c.Icon) || !c.Card.Contains(c.Title) || !c.Card.Contains(c.Stats) || !c.Card.Contains(c.Inscriptions)) return false;
            for (var j = i + 1; j < Cards.Count; j++) if (c.Card.Overlaps(Cards[j].Card)) return false;
            if (c.Card.Overlaps(Footer)) return false;
        }

        return page.Contains(Footer) && Footer.Contains(Ammo) && Footer.Contains(Spare) && !Ammo.Overlaps(Spare) && Spare.Left - Ammo.Right >= W * 0.2f && Footer.H <= H / 8f + 1e-3f;
    }

    public string Describe() => $"页面 {W:0}x{H:0} 缩放 {Scale:0.00}；卡宽 {Cards[0].Card.W:0} 高 {Cards[0].Card.H:0}；铭刻区高 {Cards[0].Inscriptions.H:0}；底栏高 {Footer.H:0}（占 {Footer.H / H:0.000}）";
}
