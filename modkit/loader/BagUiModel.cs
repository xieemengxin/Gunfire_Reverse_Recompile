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

/// <summary>一块原版控件（弹药块 / 备用武器块）的可见范围：尺寸与枢轴（0..1）。可见范围可以比节点矩形大（例如"弹药"标题骑在上沿外面）。</summary>
sealed class BagBlock
{
    public string Name;
    public float W, H, PivotX, PivotY;
    public BagBlock(string name, float w, float h, float pivotX, float pivotY) { Name = name; W = w; H = h; PivotX = pivotX; PivotY = pivotY; }
}

/// <summary>一块放到哪里：缩放；节点枢轴的位置（锚点在中心的坐标系，原点在页面中心，y 向上）；它占的矩形。</summary>
sealed class BagBlockPlacement
{
    public string Name;
    public float Scale, X, Y;
    public R Rect;
}

/// <summary>
/// 武器页的排布（原版控件 + 新版式）：三张原版主武器卡等宽并排（等比缩放整张卡），弹药块与备用武器块原样缩小后放到底部左右两角，
/// 中间留出原版"灵气连接"按钮的位置。坐标：原点在页面中心，y 向上，单位同页面矩形（1920x1080 参考下与预制体数值一致）。
/// </summary>
sealed class BagArrange
{
    public const float CardW = 530f, CardH = 660f;             // 原版一、二号位卡（PCPackageWeaponHead_Logic）名义尺寸，枢轴在上缘中点
    public const float CardTopRatio = 0.208f;                  // 卡上缘离页面上缘（原版 315 / 1080 处）
    public const float MarginRatio = 0.03f;                    // 左右留白
    public const float MinGap = 40f;                           // 卡间距下限（参考分辨率下）
    public const float CenterGapRatio = 0.20f;                 // 底部中间留给"灵气连接"按钮的宽度
    public const float BlockMaxHeightRatio = 1f / 6f;          // 底部各块高度上限
    public const float BlockMarginRatio = 0.02f;               // 底部各块离页面边缘
    public const float ExchangeDy = 300f;                      // 换枪按钮中心在卡上缘下方 300（原版 y=15 对 315）

    public float W, H;
    public float CardScale, CardTop;
    public List<float> CardX = new();                          // 三张卡的中心 x
    public float ExchangeX, ExchangeY;
    public BagBlockPlacement Ammo, Spare;
    public (float X, float Y) Popup;                           // 备用武器悬浮详情（枢轴在下缘中点）的位置

    public static BagArrange Compute(float w, float h, BagBlock ammo, BagBlock spare, float popupWidth = 514f)
    {
        var l = new BagArrange { W = w, H = h };
        var margin = w * MarginRatio;
        // 底部两块：同一个缩放，高度 <= 页面高 1/6，宽度 <= 各自一侧可用宽（总宽扣去两端留白与中间留空后的一半）
        var sideW = (w - 2 * margin - w * CenterGapRatio) / 2f;
        var bs = Math.Min(1f, Math.Min(h * BlockMaxHeightRatio / Math.Max(ammo.H, spare.H), sideW / Math.Max(ammo.W, spare.W)));
        var bm = h * BlockMarginRatio;
        var bottom = -h / 2f + bm;
        l.Ammo = Place(ammo, bs, -w / 2f + margin, bottom);
        l.Spare = Place(spare, bs, w / 2f - margin - spare.W * bs, bottom);
        l.Popup = (Math.Max(-(w / 2f - popupWidth / 2f), Math.Min(w / 2f - popupWidth / 2f, l.Spare.Rect.X)), l.Spare.Rect.Top + 6f);
        // 三张卡：等比缩放，宽放得下、高放得下（上缘固定，下缘在底部两块之上）
        l.CardTop = h / 2f - h * CardTopRatio;
        var blockTop = Math.Max(l.Ammo.Rect.Top, l.Spare.Rect.Top);
        var availH = l.CardTop - (blockTop + h * 0.012f);
        var availW = w - 2 * margin;
        l.CardScale = Math.Min(1f, Math.Min(availH / CardH, availW / (3 * CardW + 2 * MinGap)));
        var cw = CardW * l.CardScale;
        var gap = Math.Min(90f * l.CardScale, (availW - 3 * cw) / 2f);
        for (var i = 0; i < 3; i++) l.CardX.Add((i - 1) * (cw + gap));
        l.ExchangeX = (l.CardX[0] + l.CardX[1]) / 2f;
        l.ExchangeY = l.CardTop - ExchangeDy * l.CardScale;
        return l;
    }

    static BagBlockPlacement Place(BagBlock b, float s, float left, float bottom) => new()
    {
        Name = b.Name,
        Scale = s,
        X = left + b.PivotX * b.W * s,
        Y = bottom + b.PivotY * b.H * s,
        Rect = new R(left + b.W * s / 2f, bottom + b.H * s / 2f, b.W * s, b.H * s),
    };

    public R CardRect(int i) => new R(CardX[i], CardTop - CardH * CardScale / 2f, CardW * CardScale, CardH * CardScale);

    /// <summary>三卡等宽不重叠、都在页内且在底部两块之上；底部两块在页内、互不重叠、与中间的按钮区（宽 CenterGapRatio）不相交、高度不超 1/6。</summary>
    public bool Valid()
    {
        var page = new R(0, 0, W, H);
        for (var i = 0; i < 3; i++)
        {
            if (!page.Contains(CardRect(i))) return false;
            for (var j = i + 1; j < 3; j++) if (CardRect(i).Overlaps(CardRect(j))) return false;
            if (CardRect(i).Overlaps(Ammo.Rect) || CardRect(i).Overlaps(Spare.Rect)) return false;
        }

        var centre = new R(0, -H / 2f + H * 0.06f, W * CenterGapRatio, H * 0.12f);
        return page.Contains(Ammo.Rect) && page.Contains(Spare.Rect) && !Ammo.Rect.Overlaps(Spare.Rect) && !Ammo.Rect.Overlaps(centre) && !Spare.Rect.Overlaps(centre)
            && Ammo.Rect.H <= H * BlockMaxHeightRatio + 1e-3f && Spare.Rect.H <= H * BlockMaxHeightRatio + 1e-3f
            && Math.Abs(Popup.X) + 257f <= W / 2f + 1e-3f;
    }

    public string Describe() =>
        $"页面 {W:0}x{H:0}；卡缩放 {CardScale:0.000} 中心 x=[{string.Join(", ", CardX.Select(x => x.ToString("0")))}] 上缘 y={CardTop:0}；换枪按钮 ({ExchangeX:0},{ExchangeY:0})；" +
        $"弹药块 缩放 {Ammo.Scale:0.000} 矩形 ({Ammo.Rect.Left:0},{Ammo.Rect.Bottom:0})-({Ammo.Rect.Right:0},{Ammo.Rect.Top:0})；备用武器块 ({Spare.Rect.Left:0},{Spare.Rect.Bottom:0})-({Spare.Rect.Right:0},{Spare.Rect.Top:0})；悬浮卡 ({Popup.X:0},{Popup.Y:0})";
}
