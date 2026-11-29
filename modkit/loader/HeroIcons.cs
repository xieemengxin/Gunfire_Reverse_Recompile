// 从零英雄的图标号（头像、附加、祝福、3 个觉醒图标）。mod 在模型目录里给了图的走 ModIcons 的行，没给的用通用占位（205 行的图标号）。
namespace GFMod.Loader;

static class HeroIcons
{
    public static int HeadIconId(HeroRow h, int fallback) => ModIcons.HeroIconId(h, 0, fallback);

    public static int AdditionIconId(HeroRow h, int fallback) => ModIcons.HeroIconId(h, 1, fallback);

    public static int BenedictionIconId(HeroRow h, int fallback) => ModIcons.HeroIconId(h, 2, fallback);

    public static string BigIconPath(HeroRow h, string fallback) => ModIcons.HeroBigIconPath(h, fallback);

    public static int TalentIconId(HeroRow h, int index, DataHelper.herodataclass generic)
    {
        var t = generic?.TalentIconInfo;
        var fallback = t != null && t.ContainsKey(index) && t[index] != null ? t[index].IconID : 0;
        return ModIcons.HeroIconId(h, 2 + index, fallback);
    }
}
