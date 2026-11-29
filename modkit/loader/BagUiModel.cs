// 背包界面（Tab）三武器版式的数据模型（纯逻辑，不碰 Unity，离线可测）：启用策略、三张武器卡的内容、排布计算。
// 绘制 / 改造在 BagUiView.cs。依据与预制体结构见 modkit/docs/weapon_ui.md。
// 版式做法：原版背包（pc_panel_package/lay_package/lay_weapon）本来就有三个武器块——一号位、二号位用 PCPackageWeaponHead_Logic 卡（带铭刻列表），
// 第 3 位（基础武器）用的是 PCPackageBaseWeapon_Logic 的旧式短卡（没有铭刻列表）。新版式：复制二号位那张卡当第 3 张（节点名改成 "3"，
// 它的 Awake 按节点名取位置），隐藏旧式短卡，三张卡并排；原来放在右栏的弹药区缩小后挪到底部右侧。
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
    /// auto：第 3 位当前装着的武器是 mod 声明了可带铭刻的基础武器时才用新版式（原版熔炉保持原样）；
    /// always：任何时候都用（便于与原版对照，也用来看熔炉在新版式下的样子）；off：永远用原版。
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

/// <summary>新版式下各元素的位置（坐标系：1920x1080 参考分辨率，原点在屏幕中心，与原预制体里 lay_weapon 下的锚点一致）。</summary>
sealed class BagLayout
{
    public const float RefWidth = 1920f, RefHeight = 1080f;
    public const float CardWidth = 530f;             // 一、二号位卡（PCPackageWeaponHead_Logic）的宽
    public const float MaxPitch = 600f;              // 相邻两张卡中心距的上限（原版一、二号位相距 606）
    public const float SideMargin = 40f;             // 最外侧卡离屏幕边缘的最小距离
    public const float AmmoRefW = 513f, AmmoRefH = 233f;   // 弹药区（bullet_section）原尺寸，枢轴在左下角
    public const float AmmoScale = 0.6f;
    public const float AmmoBottomMargin = 20f;

    public List<float> CardX = new();                // 每张卡的中心 x（从左到右 = 一号位、二号位、初始武器）
    public float Pitch;
    public float ExchangeX;                          // 一、二号位之间的"换枪"按钮
    public float AmmoScaleUsed;
    public float AmmoX, AmmoY;                       // 弹药区左下角（枢轴）位置
    public float RightEdge;                          // 最右一张卡的右缘

    /// <summary>cards 张并排的武器卡（2 或 3）。</summary>
    public static BagLayout Compute(int cards)
    {
        cards = Math.Max(1, cards);
        var l = new BagLayout();
        var avail = RefWidth - 2 * SideMargin - CardWidth;
        l.Pitch = cards > 1 ? Math.Min(MaxPitch, avail / (cards - 1)) : 0f;
        for (var i = 0; i < cards; i++) l.CardX.Add((i - (cards - 1) / 2f) * l.Pitch);
        l.RightEdge = l.CardX[cards - 1] + CardWidth / 2f;
        l.ExchangeX = cards >= 2 ? (l.CardX[0] + l.CardX[1]) / 2f : 0f;
        l.AmmoScaleUsed = AmmoScale;
        l.AmmoX = l.RightEdge - AmmoRefW * AmmoScale;
        l.AmmoY = -RefHeight / 2f + AmmoBottomMargin;
        return l;
    }

    /// <summary>三张卡都不越出屏幕，且相邻卡不重叠。</summary>
    public bool Fits()
    {
        for (var i = 0; i < CardX.Count; i++)
            if (Math.Abs(CardX[i]) + CardWidth / 2f > RefWidth / 2f) return false;
        for (var i = 0; i + 1 < CardX.Count; i++)
            if (CardX[i + 1] - CardX[i] < CardWidth) return false;
        return true;
    }

    public string Describe() =>
        $"卡中心 x=[{string.Join(", ", CardX.Select(x => x.ToString("0")))}] 间距={Pitch:0} 换枪按钮 x={ExchangeX:0} 弹药区缩放={AmmoScaleUsed:0.00} 左下角=({AmmoX:0},{AmmoY:0})";
}
