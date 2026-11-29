// 命中特效两张客户端表要补 / 改的行（纯逻辑，不碰 Unity，离线可测；补表见 HitEffectTables.cs）：
// commoneffectdata（武器号 -> 命中特效行，GetComHitInfoData 按它查）与 ThrowHitData 的 throwHitData（武器号 -> 元素 -> 投掷物命中行，GetThrowHitData 按它查）。
// mod 武器在表里有自己号的一行：照抄借用的那把武器的行（模板），行里的 AttID 写成自己的号；不在查表入口把自己的号换成别人的。
using System;
using System.Collections.Generic;

namespace GFMod.Loader;

/// <summary>一条借用：Target 的行照抄 Source 的行。Replace = 原版武器的修改（@patch_weapon(effects=)），整行换掉原版自己的。</summary>
public readonly record struct HitEffectBorrow(int Target, int Source, bool Replace);

public static class HitEffectsModel
{
    /// <summary>
    ///     按 mod 顺序、声明顺序：mod 武器照抄 effects= 指定的那把（没写就照抄模板）；原版武器写了 effects= 的整行换成照抄的那把。
    /// </summary>
    public static List<HitEffectBorrow> Plan(IEnumerable<ModInfo> mods)
    {
        var plan = new List<HitEffectBorrow>();
        foreach (var mod in mods)
        {
            foreach (var w in mod.Weapons)
                plan.Add(new HitEffectBorrow(w.Sid, w.EffectsFrom != 0 ? w.EffectsFrom : w.Template, false));
            foreach (var p in mod.Patches)
                if (p.EffectsFrom != 0)
                    plan.Add(new HitEffectBorrow(p.Sid, p.EffectsFrom, true));
        }
        return plan;
    }

    /// <summary>
    ///     把借用写进一张表（表的读写由调用方给出：游戏表是 il2cpp 字典，测试里是普通字典）。返回改了几行。
    ///     mod 武器：表里已有自己号的行就不动（幂等）；照抄的那把没有行就不补（与原版缺行时同样查不到）。
    ///     原版武器的修改：照抄的那把有行就整行换掉，没有就删掉原版自己的行（查到的结果与"照那把查"一致）。
    /// </summary>
    public static int Apply<T>(IEnumerable<HitEffectBorrow> plan, Func<int, bool> has, Func<int, T> get, Action<int, T> set,
                               Action<int> remove, Func<T, int, T> cloneAs)
    {
        var changed = 0;
        foreach (var b in plan)
        {
            if (!b.Replace && has(b.Target)) continue;
            if (!has(b.Source))
            {
                if (b.Replace && has(b.Target))
                {
                    remove(b.Target);
                    changed++;
                }
                continue;
            }
            set(b.Target, cloneAs(get(b.Source), b.Target));
            changed++;
        }
        return changed;
    }
}
