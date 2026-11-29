// 客户端表：把 mod 声明的行加进游戏的 TableData 字典。
// 行以 base 行的浅拷贝为起点，只覆盖声明里给出的字段。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes;

namespace GFMod.Loader;

static class ClientTables
{
    /// <summary>
    ///     按声明改武器行的攻击槽。克隆出来的行与 base 行共享 ItemSkillInfo 字典和里面的对象，
    ///     所以字典和被改的槽都要换成副本，不能改到 base。
    /// </summary>
    static void ApplySkills(DataHelper.itemdataclass row, int sid, SortedDictionary<int, SkillSlot> skills)
    {
        if (skills.Count == 0 || row.ItemSkillInfo == null) return;
        var copy = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SItemSkillInfoSub>();
        foreach (var entry in row.ItemSkillInfo) copy[entry.Key] = entry.Value;

        foreach (var (slot, cfg) in skills)
        {
            if (!copy.ContainsKey(slot))
            {
                Plugin.L.LogError($"武器 {sid}: 没有攻击槽 {slot}");
                continue;
            }

            var sub = copy[slot].MemberwiseClone().Cast<DataHelper.SItemSkillInfoSub>();
            sub.HitSkill = cfg.Skill;
            if (cfg.Trigger != null) sub.HitSkillType = cfg.Trigger;
            copy[slot] = sub;
        }

        row.ItemSkillInfo = copy;
    }

    /// <summary>
    ///     @weapon(template=...) 的行：克隆模板行（外形号、准星、动作、音效沿用）后，开火槽 ItemSkillInfo 整个按 fire 重写（只留声明的槽，每槽从模板的第一个槽克隆，
    ///     HitSkill / HitSkillType / ContMaxCnt / ContCD / TriggerName 按声明，副槽 / 铭刻技能 / 按下技能清零），BulletInfo[0]、BulletFlyInfo[0] 换成声明的值。
    ///     改的都是副本，模板行本身不动。不用 foreach 遍历游戏的字典（槽号是 0 起的小整数，按范围探测）。
    /// </summary>
    static void ApplyTemplate(DataHelper.itemdataclass row, WeaponRow w)
    {
        if (w.Template == 0) return;
        DataHelper.SItemSkillInfoSub proto = null;
        for (var k = 0; k < 8 && proto == null && row.ItemSkillInfo != null; k++)
            if (row.ItemSkillInfo.ContainsKey(k)) proto = row.ItemSkillInfo[k];
        var info = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SItemSkillInfoSub>();
        foreach (var (slot, f) in w.Fire)
        {
            var sub = proto != null ? proto.MemberwiseClone().Cast<DataHelper.SItemSkillInfoSub>() : new DataHelper.SItemSkillInfoSub();
            sub.HitSkill = f.Skill;
            sub.HitSkillType = f.Trigger;
            sub.ContMaxCnt = f.Burst;
            sub.ContCD = f.ContCD;
            sub.TriggerName = f.Name ?? "";
            sub.SecondaryHitSkill = 0;
            sub.SecondaryHitSkillType = "";
            sub.InscriptionSkill = 0;
            sub.OnDownSkill = 0;
            sub.ShootNumResetTime = 0;
            info[slot] = sub;
        }

        row.ItemSkillInfo = info;
        if (w.Ammo != null && row.BulletInfo != null && row.BulletInfo.ContainsKey(0))
        {
            var b = row.BulletInfo[0].MemberwiseClone().Cast<DataHelper.SBulletInfoSub>();
            b.BulletType = w.Ammo.Type;
            b.MagazineCapacity = w.Ammo.Clip;
            b.FillTime = w.Ammo.FillTime;
            b.ReloadSkill = w.Ammo.ReloadSkill;
            b.DualReloadSkill = w.Ammo.DualReloadSkill;
            var bi = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SBulletInfoSub>();
            bi[0] = b;
            row.BulletInfo = bi;
        }

        if (w.FlySpeed > 0 && row.BulletFlyInfo != null && row.BulletFlyInfo.ContainsKey(0))
        {
            var fl = row.BulletFlyInfo[0].MemberwiseClone().Cast<DataHelper.SBulletFlyInfoSub>();
            fl.BulletSpeed = (int)Math.Round(w.FlySpeed);
            fl.AttDis = (int)Math.Round(w.FlyDis);
            var fi = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SBulletFlyInfoSub>();
            fi[0] = fl;
            row.BulletFlyInfo = fi;
        }

        SkillDiag.Log("fire-template-" + w.Sid, $"fire template-row weapon={w.Sid} template={w.Template} slots={string.Join(",", Slots(w))} ammo={(w.Ammo != null ? w.Ammo.Type + "x" + w.Ammo.Clip : "template")} fly={w.FlySpeed:0}/{w.FlyDis:0}", 3);
    }

    static IEnumerable<string> Slots(WeaponRow w)
    {
        foreach (var (slot, f) in w.Fire) yield return $"{slot}:{f.Skill}/{f.Trigger}";
    }

    /// <summary>技能的两张参数表：从 base 行克隆。</summary>
    public static void InjectAttackData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var a in mod.Attacks)
            {
                if (table.ContainsKey(a.Sid) || !table.ContainsKey(a.Base)) continue;
                var row = table[a.Base].MemberwiseClone().Cast<DataHelper.attackdataclass>();
                var name = Pick(a.Name, lang);
                if (name != null) row.Name = name;
                table[a.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端技能表 attackdata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 attackdata 失败（{source}）: {e}");
        }
    }

    public static void InjectSkillInfo(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var a in mod.Attacks)
            {
                if (table.ContainsKey(a.Sid) || !table.ContainsKey(a.Base)) continue;
                var row = table[a.Base].MemberwiseClone().Cast<DataHelper.skillinfoclass>();
                var name = Pick(a.Name, lang);
                if (name != null) row.Name = name;
                table[a.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端技能表 skillinfo（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 skillinfo 失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     新英雄的 herodata 行：克隆 base 行（Shape / Career / 等级信息 / 天赋图标沿用），改名字、简介、Skill（技能槽 -> 技能 SID）、StartGun（开局武器）。
    ///     DefaultLock / Showable / CanGold / CanGSCashUnlock 沿用 base：选人界面的拥有状态来自逻辑层发来的英雄列表（mod 英雄登录时已在容器里），不看这几项。
    /// </summary>
    /// <summary>
    ///     赛季表 newseasondata 的 HeroIDLst 是每个赛季（含"经典模式"）可用英雄的白名单；不在里面的英雄
    ///     在选人界面会提示"当前赛季无法使用 xx"。mod 英雄跟随 base：base 能用的赛季它也能用。
    /// </summary>
    const int SeasonKeyMin = 0, SeasonKeyMax = 4000;

    public static void InjectSeasonHeroes(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.newseasondataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var added = 0;
            // 不用 foreach 遍历游戏的字典：interop 下值类型枚举器会让进程直接崩（实机在登录时闪退）。
            // 赛季表的键是连续的小整数段，按范围探测即可。
            for (var key = SeasonKeyMin; key <= SeasonKeyMax; key++)
            {
                if (!table.ContainsKey(key)) continue;
                var lst = table[key]?.HeroIDLst;
                if (lst == null) continue;
                foreach (var mod in Plugin.Scan.Mods)
                foreach (var h in mod.Heroes)
                    if (!h.Scratch && lst.Contains(h.Base) && !lst.Contains(h.Sid)) { lst.Add(h.Sid); added++; }
                added += HeroScratch.AddToSeason(lst);      // 从零的英雄：每个赛季（含经典模式）都可用
            }

            if (added > 0) Plugin.L.LogMessage($"客户端赛季表 newseasondata（{source}）：可用英雄列表补入 {added} 项");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 newseasondata 失败（{source}）: {e}");
        }
    }

    public static void InjectHeroData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herodataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            HeroScratch.InjectHeroData(table, source, lang);     // 从零的英雄：无参构造整行
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var h in mod.Heroes)
            {
                if (h.Scratch || table.ContainsKey(h.Sid)) continue;
                if (!table.ContainsKey(h.Base))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 英雄 {h.Sid}: 客户端英雄表里没有 base {h.Base}");
                    continue;
                }

                var row = table[h.Base].MemberwiseClone().Cast<DataHelper.herodataclass>();
                var name = Pick(h.Name, lang);
                var desc = Pick(h.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.HeroBrief = desc;
                row.Skill = ApplyHeroSkills(row.Skill, h);
                if (h.StartWeapon != 0) row.StartGun = h.StartWeapon;
                table[h.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端英雄表 herodata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 herodata 失败（{source}）: {e}");
        }
    }

    static readonly string[] HeroSlots = { "Career", "Throw", "Left", "Right", "Space", "Reload", "" };

    /// <summary>技能槽字典换成副本再改（克隆行与 base 行共享原字典）。不用 foreach 遍历游戏字典（interop 下会闪退），按已知槽名探测；槽不存在就报错并跳过那一槽。</summary>
    static Il2CppSystem.Collections.Generic.Dictionary<string, int> ApplyHeroSkills(Il2CppSystem.Collections.Generic.Dictionary<string, int> skill, HeroRow h)
    {
        if (h.Skills.Count == 0 || skill == null) return skill;
        var copy = new Il2CppSystem.Collections.Generic.Dictionary<string, int>();
        foreach (var slot in HeroSlots)
            if (skill.ContainsKey(slot))
                copy[slot] = skill[slot];
        foreach (var (slot, sid) in h.Skills)
        {
            if (!copy.ContainsKey(slot))
            {
                Plugin.L.LogError($"英雄 {h.Sid}: 客户端英雄表里没有技能槽 '{slot}'");
                continue;
            }

            copy[slot] = sid;
        }

        return copy;
    }

    /// <summary>herorelevancedata（商店关联、提示 ID、AI 形象）与 heroaudiodata（音效）按英雄 SID 取：新英雄克隆 base 的行；base 没有行的表不补（原版英雄也没有）。</summary>
    public static void InjectHeroRelevance(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herorelevancedataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var h in mod.Heroes)
            {
                if (table.ContainsKey(h.Sid) || !table.ContainsKey(h.Base)) continue;
                var row = table[h.Base].MemberwiseClone().Cast<DataHelper.herorelevancedataclass>();
                row.ID = h.Sid;
                table[h.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端英雄关联表 herorelevancedata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 herorelevancedata 失败（{source}）: {e}");
        }
    }

    public static void InjectHeroAudio(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.heroaudiodataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var h in mod.Heroes)
            {
                if (table.ContainsKey(h.Sid) || !table.ContainsKey(h.Base)) continue;
                var row = table[h.Base].MemberwiseClone().Cast<DataHelper.heroaudiodataclass>();
                row.HeroSid = h.Sid;
                table[h.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端英雄音效表 heroaudiodata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 heroaudiodata 失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     新怪物的 monsterdata 行（五个模式各一张表，行类型相同）：克隆 base 行（DataSID 沿用 base 的），改名字和模型号。
    ///     骨架写法（skeleton=原版怪物号）克隆骨架的行；skills -> SkillLst、move_speed -> Prop[*].MoveSpeed、elite -> FightType 的档位位（ApplyMonsterFields）。
    ///     这个模式的表里没有要克隆的行的话不补（该模式里这只怪不会出现）。
    /// </summary>
    public static void InjectMonsterData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                var src = m.Source;
                if (table.ContainsKey(m.Sid) || src <= 0 || !table.ContainsKey(src)) continue;
                var row = table[src].MemberwiseClone().Cast<DataHelper.monsterdataclass>();
                var name = Pick(m.Name, lang);
                if (name != null) row.Name = name;
                if (m.Shape > 0) row.ModelID = m.Shape;
                ApplyMonsterFields(row, m, source);
                table[m.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端怪物表 {source}：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写怪物表失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     骨架写法与新增字段。克隆来的行与原版行共享 Prop / SkillLst：要改的都换成副本（Prop 的键是 0 起的小整数，按范围探测，不遍历游戏的字典）。
    ///     move_speed 与逻辑层 BaseAttr.MoveSpeed 同一单位（原版 monsterdata_3001 的 255 只怪 Prop[0].MoveSpeed 与逻辑层逐个相等）。
    ///     scale：monsterdata 行没有体型字段，只记日志（模型缩放由逻辑层 / 模型处理）。
    /// </summary>
    static void ApplyMonsterFields(DataHelper.monsterdataclass row, MonsterRow m, string source)
    {
        if (m.CopyProp && row.Prop != null)
        {
            var prop = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.OneMonsterPropInfo>();
            for (var k = 0; k < 8; k++)
            {
                if (!row.Prop.ContainsKey(k)) continue;
                var p = row.Prop[k];
                var copy = new DataHelper.OneMonsterPropInfo();
                copy.HitActCD = p != null ? p.HitActCD : 0;
                copy.MoveSpeed = m.MoveSpeed ?? (p != null ? p.MoveSpeed : 0);
                prop[k] = copy;
            }

            row.Prop = prop;
        }

        if (m.Skills != null)
        {
            var lst = new Il2CppSystem.Collections.Generic.List<int>();
            foreach (var s in m.Skills) lst.Add(s);
            row.SkillLst = lst;
        }

        row.FightType = MonsterFlags.ApplyElite(row.FightType, m.Elite);
        if (m.Skeleton != null || m.Skills != null || m.MoveSpeed != null || m.Elite != null || m.Scale != null)
            SkillDiag.Log($"monster-row-{m.Sid}-{source}", $"monster row sid={m.Sid} {source}: from={m.Source}{(m.Skeleton != null ? " (skeleton)" : "")} skills=[{(m.Skills != null ? string.Join(",", m.Skills) : "inherited")}] " +
                                                          $"move_speed={(m.MoveSpeed?.ToString() ?? "-")} elite={(m.Elite?.ToString() ?? "-")} fight=0x{row.FightType:X} scale={(m.Scale?.ToString("0.###") ?? "-")} (scale: not a client table field, recorded only)", 2);
    }

    /// <summary>
    ///     自带模型的怪物的 modeldata 行（键是模型号 = SID + 10000）：克隆 motion 模型号的行，各预制体路径字段换成带自己模型号的路径
    ///     （加载器据此认出这是 mod 模型，见 Looks / ModelPaths）。其余字段（半径、高度、音效、死亡方式、特效）沿用模板的。
    ///     motion 的行不在表里就不补（也不会有怪物用到它）。
    /// </summary>
    public static void InjectModelData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.modeldataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            HeroScratch.InjectModelData(table, source, CurrentLanguage());   // 从零的英雄（键 = 英雄的模型号）
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                if (m.Model == null || m.Shape <= 0 || table.ContainsKey(m.Shape)) continue;
                if (!table.ContainsKey(m.Model.Motion))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 怪物 {m.Sid}: 客户端模型表里没有动作模板 {m.Model.Motion}");
                    continue;
                }

                var row = table[m.Model.Motion].MemberwiseClone().Cast<DataHelper.modeldataclass>();
                Looks.RegisterMonster(mod, m, row);
                table[m.Shape] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端模型表 {source}：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写模型表失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     新关卡的 levelconfigdata 行（名字、图标说明等只用于显示）：克隆自 like 关；没有指定时挑同幕、同游戏类型（id 百位）里 id 最小的原版关，
    ///     再不行取同幕任意一个。
    /// </summary>
    public static void InjectLevelConfig(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var l in mod.Levels)
            {
                if (table.ContainsKey(l.Id)) continue;
                var like = l.Like != 0 && table.ContainsKey(l.Like) ? l.Like : PickLikeLevel(table, l.Id);
                if (like == 0) continue;
                var row = table[like].MemberwiseClone().Cast<DataHelper.levelconfigdataclass>();
                row.LevelID = l.Id;
                var name = Pick(l.Name, lang);
                if (name != null) row.Name = name;
                table[l.Id] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端关卡表 levelconfigdata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 levelconfigdata 失败（{source}）: {e}");
        }
    }

    public static int PickLikeLevel(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> table, int id)
    {
        int layer = id / 100000 % 10, type = id / 100 % 10, sameLayer = 0, sameBoth = 0;
        foreach (var entry in table)
        {
            var key = entry.Key;
            if (key / 1000000 == 8 || key / 100000 % 10 != layer) continue;
            if (sameLayer == 0 || key < sameLayer) sameLayer = key;
            if (key / 100 % 10 == type && (sameBoth == 0 || key < sameBoth)) sameBoth = key;
        }

        return sameBoth != 0 ? sameBoth : sameLayer;
    }

    const string TextTablePrefix = "normaltextdata_";
    const int SampleSize = 64;

    static bool SameEntries(Il2CppSystem.Collections.Generic.Dictionary<string, string> table,
                            List<KeyValuePair<string, string>> sample)
    {
        foreach (var entry in sample)
            if (!table.ContainsKey(entry.Key) || table[entry.Key] != entry.Value)
                return false;
        return true;
    }
    static readonly string[] Fallback = { "default", "English", "SimpleCN" };

    /// <summary>
    ///     把 mod 的行加进一份武器表。游戏每次取表拿到的都是新字典，所以不能改一次了事，
    ///     而是在取表函数返回时补进去（见下面的补丁）。幂等。
    /// </summary>
    public static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;

            foreach (var mod in Plugin.Scan.Mods)
            foreach (var w in mod.Weapons)
            {
                if (table.ContainsKey(w.Sid)) continue;
                if (!table.ContainsKey(w.Base))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 武器 {w.Sid}: 客户端表里没有 base {w.Base}");
                    continue;
                }

                var row = table[w.Base].MemberwiseClone().Cast<DataHelper.itemdataclass>();
                row.ID = w.Sid;
                var name = Pick(w.Name, lang);
                var desc = Pick(w.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.Desc = desc;
                ApplySkills(row, w.Sid, w.Skills);
                ApplyTemplate(row, w);
                Looks.Register(mod, w, row);
                table[w.Sid] = row;
                added++;
            }

            // 对原版武器的修改：按 mod 顺序、声明顺序依次改到这份表的行上
            var patched = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var p in mod.Patches)
            {
                if (!table.ContainsKey(p.Sid))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 要修改的武器 {p.Sid} 不在客户端表里");
                    continue;
                }

                var row = table[p.Sid];
                var name = p.Name == null ? null : Pick(p.Name, lang);
                var desc = p.Desc == null ? null : Pick(p.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.Desc = desc;
                ApplySkills(row, p.Sid, p.Skills);
                patched++;
            }

            if (added > 0 || patched > 0)
                Plugin.L.LogMessage($"客户端武器表（{source}，语言 {lang}）：补入 {added} 行，修改 {patched} 处，总行数 {table.Count}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写客户端表失败（{source}）: {e}");
        }
    }

    static readonly Dictionary<int, string> LanguageCodes = new();

    /// <summary>
    ///     当前语言的代号（SimpleCN / English / ...），即游戏文本表 TableData.normaltextdata_&lt;代号&gt; 的后缀。
    ///     游戏只给语言版本号和显示名，这里靠"当前语言的文本字典就是哪张表的数据"来反查，不维护对照表。
    /// </summary>
    public static string CurrentLanguageCode() => CurrentLanguage();

    static string CurrentLanguage()
    {
        try
        {
            var manager = UI.LanguageManager.Instance;
            if (manager == null) return "";
            var version = manager.LanguageVersion;
            if (LanguageCodes.TryGetValue(version, out var cached)) return cached;

            // 游戏给当前语言的是一份拷贝，所以按内容比：取当前字典的前若干条，哪张文本表里这些条目完全相同就是哪种语言
            var code = "";
            var current = Singleton<DataHelper.MultilanguageData>.Instance?.GetNormalTextData(version, false);
            if (current != null && current.Count > 0)
            {
                var sample = new List<KeyValuePair<string, string>>();
                foreach (var entry in current)
                {
                    sample.Add(new KeyValuePair<string, string>(entry.Key, entry.Value));
                    if (sample.Count >= SampleSize) break;
                }

                var candidates = new List<Type>();
                foreach (var type in typeof(TableData.weapondata).Assembly.GetTypes())
                    if (type.Namespace == "TableData" && type.Name.StartsWith(TextTablePrefix))
                        candidates.Add(type);
                candidates.Sort((a, b) => a.Name.Length != b.Name.Length
                                              ? a.Name.Length.CompareTo(b.Name.Length)
                                              : string.CompareOrdinal(a.Name, b.Name));

                foreach (var type in candidates)
                {
                    var data = (type.GetMethod("GetData", BindingFlags.Public | BindingFlags.Static)?.Invoke(null, null)
                                    as Il2CppObjectBase)?.Cast<Il2CppSystem.Collections.Generic.Dictionary<string, string>>();
                    if (data == null || !SameEntries(data, sample)) continue;
                    code = type.Name.Substring(TextTablePrefix.Length).Split('_')[0];
                    break;
                }
            }

            if (code == "")
                Plugin.L.LogWarning($"没能确定当前语言的代号（版本 {version}，显示名 {manager.GetCurLanguageName()}），文本按回退顺序选取");
            LanguageCodes[version] = code;
            return code;
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"读取当前语言失败: {e.Message}");
            return "";
        }
    }

    static string Pick(Dictionary<string, string> texts, string lang)
    {
        if (texts == null || texts.Count == 0) return null;
        if (!string.IsNullOrEmpty(lang) && texts.TryGetValue(lang, out var hit)) return hit;
        foreach (var key in Fallback)
            if (texts.TryGetValue(key, out hit))
                return hit;
        foreach (var value in texts.Values) return value;
        return null;
    }
}

[HarmonyPatch(typeof(TableData.weapondata))]
static class WeaponTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.weapondata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> __result) =>
        ClientTables.Inject(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.weapondata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> __result) =>
        ClientTables.Inject(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.weapondata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> __result) =>
        ClientTables.Inject(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.attackdata))]
static class AttackTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result)
    {
        ClientTables.InjectAttackData(__result, "GetData");
        ModSkills.InjectAttackRows(__result, "attackdata.GetData", null, true);      // 武器技能（@skill(kind=...)）的行：与原版武器技能同表
    }

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result)
    {
        ClientTables.InjectAttackData(__result, "GetNormalData");
        ModSkills.InjectAttackRows(__result, "attackdata.GetNormalData", null, true);      // 武器技能（@skill(kind=...)）的行：与原版武器技能同表
    }

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result)
    {
        ClientTables.InjectAttackData(__result, "GetPressData");
        ModSkills.InjectAttackRows(__result, "attackdata.GetPressData", null, true);      // 武器技能（@skill(kind=...)）的行：与原版武器技能同表
    }
}

[HarmonyPatch(typeof(TableData.skillinfo))]
static class SkillInfoTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.skillinfo.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) =>
        ClientTables.InjectSkillInfo(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.skillinfo.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) =>
        ClientTables.InjectSkillInfo(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.skillinfo.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) =>
        ClientTables.InjectSkillInfo(__result, "GetPressData");
}

[HarmonyPatch]
static class MonsterTablePatch
{
    static IEnumerable<MethodBase> TargetMethods()
    {
        foreach (var type in new[]
                 {
                     typeof(TableData.monsterdata_3001), typeof(TableData.monsterdata_3004), typeof(TableData.monsterdata_3008),
                     typeof(TableData.monsterdata_3011), typeof(TableData.monsterdata_3020)
                 })
        foreach (var name in new[] { "GetData", "GetNormalData", "GetPressData" })
            yield return AccessTools.Method(type, name);
    }

    [HarmonyPostfix]
    static void Post(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterdataclass> __result, MethodBase __originalMethod) =>
        ClientTables.InjectMonsterData(__result, __originalMethod.DeclaringType?.Name + "." + __originalMethod.Name);
}

[HarmonyPatch(typeof(TableData.levelconfigdata))]
static class LevelConfigTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.levelconfigdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> __result) =>
        ClientTables.InjectLevelConfig(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.levelconfigdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> __result) =>
        ClientTables.InjectLevelConfig(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.levelconfigdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> __result) =>
        ClientTables.InjectLevelConfig(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.modeldata))]
static class ModelTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.modeldata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.modeldataclass> __result) =>
        ClientTables.InjectModelData(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.modeldata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.modeldataclass> __result) =>
        ClientTables.InjectModelData(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.modeldata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.modeldataclass> __result) =>
        ClientTables.InjectModelData(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.newseasondata))]
static class SeasonHeroTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.newseasondata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.newseasondataclass> __result) =>
        ClientTables.InjectSeasonHeroes(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.newseasondata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.newseasondataclass> __result) =>
        ClientTables.InjectSeasonHeroes(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.newseasondata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.newseasondataclass> __result) =>
        ClientTables.InjectSeasonHeroes(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.herodata))]
static class HeroTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.herodata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herodataclass> __result) =>
        ClientTables.InjectHeroData(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.herodata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herodataclass> __result) =>
        ClientTables.InjectHeroData(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.herodata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herodataclass> __result) =>
        ClientTables.InjectHeroData(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.herorelevancedata))]
static class HeroRelevanceTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.herorelevancedata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herorelevancedataclass> __result) =>
        ClientTables.InjectHeroRelevance(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.herorelevancedata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herorelevancedataclass> __result) =>
        ClientTables.InjectHeroRelevance(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.herorelevancedata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herorelevancedataclass> __result) =>
        ClientTables.InjectHeroRelevance(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.heroaudiodata))]
static class HeroAudioTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.heroaudiodata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.heroaudiodataclass> __result) =>
        ClientTables.InjectHeroAudio(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.heroaudiodata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.heroaudiodataclass> __result) =>
        ClientTables.InjectHeroAudio(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.heroaudiodata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.heroaudiodataclass> __result) =>
        ClientTables.InjectHeroAudio(__result, "GetPressData");
}

// 英雄技能（careerpf / throw 目录的 perform）的客户端行与武器技能的 attackdata 是同一种行类型（attackdataclass）：派生技能同样克隆 base 的行
[HarmonyPatch(typeof(TableData.careerpfdata))]
static class CareerPfTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.careerpfdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "careerpfdata.GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.careerpfdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "careerpfdata.GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.careerpfdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "careerpfdata.GetPressData");
}

[HarmonyPatch(typeof(TableData.throwdata))]
static class ThrowTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.throwdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "throwdata.GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.throwdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "throwdata.GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.throwdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "throwdata.GetPressData");
}
