// 工匠界面第 3 个枪位（初始武器）的数据模型（纯逻辑，不碰 Unity，离线可测）：按钮列表（标签、费用、可点 / 灰 / 隐藏）与面板版式。
// 为什么自绘：原版工匠面板（PCInscriptionShop_logic）按 gun_1 / gun_2 两个写死的列做，武器卡 PCInscriptionWeaponHead 用"父节点名是不是 gun_1"
// 决定显示位置 1 还是 2，复制一列也无法显示第 3 位；所以在面板右缘另画一张窄卡，按钮发的请求与原版同一条（WarInscriptionManager.SendRequest）。
// 依据与结构见 modkit/docs/weapon_ui.md。
using System;
using System.Collections.Generic;
using System.Linq;

namespace GFMod.Loader;

/// <summary>选项号，与逻辑层 CSmithNpc.m_Options 的键、客户端 PCInscriptionShop_logic.OptionType 一致。</summary>
enum SmithOption { Upgrade = 0, Recast = 1, Etch = 2, Reroll = 3 }

/// <summary>选项状态，与 PCInscriptionShop_logic.OptionStatus 一致。</summary>
enum SmithStatus { Show = 1, Hide = 2, NonInteractive = 3 }

sealed class SmithButton
{
    public SmithOption Option;
    public string Label;
    public int Cost;
    public int CashType;
    public bool Enabled;
}

static class SmithThird
{
    public const float PanelWidth = 330f, PanelHeight = 600f;
    public const float ButtonHeight = 64f, ButtonGap = 14f, Margin = 12f;
    public const float RefWidth = 1920f;

    /// <summary>
    /// 第 3 位武器能用的按钮。"重铸"（双子铭刻）不参与第 3 位，永远不画；状态为 Hide 的也不画；NonInteractive 画成灰的。
    /// options：服务端给这把武器的选项（选项号、货币类型、费用、状态）。
    /// </summary>
    public static List<SmithButton> Buttons(IEnumerable<(int Id, int Cash, int Cost, int Status)> options, bool zh)
    {
        var list = new List<SmithButton>();
        foreach (var o in options ?? Array.Empty<(int, int, int, int)>())
        {
            if (o.Id == (int)SmithOption.Recast || !Enum.IsDefined(typeof(SmithOption), o.Id)) continue;
            if (o.Status == (int)SmithStatus.Hide) continue;
            list.Add(new SmithButton { Option = (SmithOption)o.Id, Label = Label((SmithOption)o.Id, zh), Cost = o.Cost, CashType = o.Cash, Enabled = o.Status == (int)SmithStatus.Show });
        }

        return list.OrderBy(b => b.Option).ToList();
    }

    public static string Label(SmithOption o, bool zh) => o switch
    {
        SmithOption.Upgrade => zh ? "升级" : "Upgrade",
        SmithOption.Recast => zh ? "重铸" : "Reforge",
        SmithOption.Etch => zh ? "蚀刻" : "Etch",
        _ => zh ? "洗练" : "Reroll",
    };

    public static string Title(string name, int grade, bool zh) => string.IsNullOrEmpty(name) ? (zh ? "初始武器" : "Starting weapon") : $"{name}  {(zh ? "等级" : "Lv.")}{grade}";

    /// <summary>面板中心 x（参考分辨率 1920 宽，原点在屏幕中心）：贴着屏幕右缘，留 margin。</summary>
    public static float PanelX() => RefWidth / 2f - PanelWidth / 2f - Margin;

    /// <summary>第 i 个按钮中心的 y（相对面板中心，向上为正）：按钮从面板底部往上排。</summary>
    public static float ButtonY(int index) => -PanelHeight / 2f + Margin + ButtonHeight / 2f + index * (ButtonHeight + ButtonGap);

    /// <summary>按钮区占的高度；铭刻列表区在它上面。</summary>
    public static float ButtonsTop(int count) => -PanelHeight / 2f + Margin + count * ButtonHeight + Math.Max(0, count - 1) * ButtonGap;

    /// <summary>日志：这一张卡取到了什么。</summary>
    public static string Describe(int itemId, int sid, int grade, IEnumerable<string> inscriptionNames, IEnumerable<SmithButton> buttons) =>
        $"物品={itemId} SID={sid} 等级={grade} 铭刻[{string.Join(",", inscriptionNames ?? Array.Empty<string>())}] 按钮[{string.Join(" ", (buttons ?? Array.Empty<SmithButton>()).Select(b => $"{b.Label}:{b.Cost}{(b.Enabled ? "" : "(灰)")}"))}]";
}
