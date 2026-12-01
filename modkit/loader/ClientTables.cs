// 客户端表：把 mod 声明的行加进游戏的 TableData 字典。
// 新增内容的行以模板行（template 武器的外形模板、骨架怪物、like 关……）的浅拷贝为起点，只覆盖声明里给出的字段，行的号是 mod 自己的。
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

    /// <summary>
    ///     赛季表 newseasondata 的 HeroIDLst 是每个赛季（含"经典模式"）可用英雄的白名单；不在里面的英雄
    ///     在选人界面会提示"当前赛季无法使用 xx"。mod 英雄每个赛季都可用（HeroScratch.AddToSeason）。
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
                added += HeroScratch.AddToSeason(lst);
            }

            if (added > 0) Plugin.L.LogMessage($"客户端赛季表 newseasondata（{source}）：可用英雄列表补入 {added} 项");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 newseasondata 失败（{source}）: {e}");
        }
    }

    /// <summary>新英雄的 herodata 行：无参构造整行（HeroScratch.InjectHeroData），不克隆任何原版英雄的行。</summary>
    public static void InjectHeroData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herodataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            HeroScratch.InjectHeroData(table, source, CurrentLanguage());
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 herodata 失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     新怪物的 monsterdata 行（五个模式各一张表，行类型相同）：克隆 base 行，改名字和模型号；DataSID 写成自己的 sid（种类号 = sid，与逻辑层同值，
    ///     MonsterKind），KillLineUpLimit / ImmuneKill 写声明的破绽（没声明是 0 / 0，不沿用克隆来的原版种类的值）。
    ///     骨架写法（skeleton=原版怪物号）克隆骨架的行；skills -> SkillLst、move_speed -> Prop[*].MoveSpeed、tier -> FightType 的档位位（ApplyMonsterFields）。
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
                row.DataSID = m.Sid;
                (row.KillLineUpLimit, row.ImmuneKill) = MonsterKind.FlawFields(m.Flaw);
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

        row.FightType = MonsterFlags.ApplyTier(row.FightType, m.Tier);
        SkillDiag.Log($"monster-row-{m.Sid}-{source}", $"monster row sid={m.Sid} {source}: from={m.Source}{(m.Skeleton != null ? " (skeleton)" : "")} data_sid={row.DataSID} " +
                                                      $"skills=[{(m.Skills != null ? string.Join(",", m.Skills) : "inherited")}] move_speed={(m.MoveSpeed?.ToString() ?? "-")} " +
                                                      $"tier={m.Tier ?? "-"} fight=0x{row.FightType:X} kill_line_up={row.KillLineUpLimit} immune_kill={row.ImmuneKill} " +
                                                      $"scale={(m.Scale?.ToString("0.###") ?? "-")} (scale: not a client table field, recorded only)", 2);
    }

    /// <summary>
    ///     怪物种类的破绽表 monsterflawdata（键 = 种类号）：声明了破绽的 mod 怪物补自己种类号（= sid）的一行，无参构造、两项取声明（MonsterKind.FlawFields），
    ///     不克隆任何原版行；没声明的不补（与逻辑层不登记破绽一致，GetFlawData 查不到就跳过）。只写 mod 自己号的行。
    /// </summary>
    public static void InjectMonsterFlaw(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                if (m.Flaw == null || table.ContainsKey(m.Sid)) continue;
                var (limit, immune) = MonsterKind.FlawFields(m.Flaw);
                table[m.Sid] = new DataHelper.monsterflawdataclass { KillLineUpLimit = limit, ImmuneKill = immune };
                SkillDiag.Log($"monster-flaw-row-{m.Sid}-{source}", $"monster flaw-row sid={m.Sid} {source}: KillLineUpLimit={limit} ImmuneKill={immune}", 2);
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端怪物破绽表 monsterflawdata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 monsterflawdata 失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     自带模型的怪物的 modeldata 行（键是模型号 = SID + 10000）：克隆 motion 模型号的行，各预制体路径字段换成带自己模型号的路径
    ///     （加载器据此认出这是 mod 模型，见 Looks / ModelPaths）。model.json 的 body / client 写了的项（半径 / 高 / 头顶高度 / 跳跃时间、
    ///     死亡方式与延时、命中材质、消散特效挂点、斩杀 / 失衡布娃娃置空）写到这一行（MonsterModelSpec.Plan），其余（音效、特效）沿用模板的。
    ///     motion 的行不在表里就不补（也不会有怪物用到它）。
    ///     从零的模型（motion 为 null）：整行由声明生成（MonsterScratch.NewModelRow），不克隆任何原版行，body / client 经同一个 ApplyModelRow 写上。
    /// </summary>
    public static void InjectModelData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.modeldataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            HeroScratch.InjectModelData(table, source, lang);   // 从零的英雄（键 = 英雄的模型号）
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                if (m.Model == null || m.Shape <= 0 || table.ContainsKey(m.Shape)) continue;
                DataHelper.modeldataclass row;
                if (m.Model.Scratch)
                    row = MonsterScratch.NewModelRow(m, Pick(m.Name, lang));
                else
                {
                    if (!table.ContainsKey(m.Model.Motion))
                    {
                        Plugin.L.LogError($"mod '{mod.Id}' 怪物 {m.Sid}: 客户端模型表里没有动作模板 {m.Model.Motion}");
                        continue;
                    }

                    row = table[m.Model.Motion].MemberwiseClone().Cast<DataHelper.modeldataclass>();
                    Looks.RegisterMonster(mod, m, row);
                }

                ApplyModelRow(row, MonsterModelSpec.Plan(m.Model.Body, m.Model.Row), m, source);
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
    ///     把 model.json 的 body / client 写到自己的 modeldata 行（在路径换成自己的模型号之后：ragdoll 置空要盖过 Looks 改写的路径；从零的行也走这里）。
    ///     克隆来的行与 motion 的行共享 JumpInfo / DieInfo 字典：要改就换成新字典（原版 655 行都只有键 0，只建键 0；按键探测，不遍历游戏的字典）。
    /// </summary>
    static void ApplyModelRow(DataHelper.modeldataclass row, MonsterRowPlan p, MonsterRow m, string source)
    {
        if (p.Empty) return;
        if (p.Radius is float r) row.ModelRadius = r;
        if (p.Height is float h) row.ModelHight = h;
        if (p.FixedTop is float t) row.FixedTopHight = t;
        if (p.JumpFrames != null)
        {
            var jump = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SJumpInfoSub>();
            jump[0] = new DataHelper.SJumpInfoSub { JumpPrepareTime = p.JumpFrames[0], JumpDownTime = p.JumpFrames[1], JumpUpTime = p.JumpFrames[2] };
            row.JumpInfo = jump;
        }

        if (p.TouchesDie)
        {
            var old = row.DieInfo != null && row.DieInfo.ContainsKey(0) ? row.DieInfo[0] : null;
            var die = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SDieInfoSub>();
            die[0] = new DataHelper.SDieInfoSub
            {
                DieType = p.DieType ?? old?.DieType ?? 0, DelayDie = p.DelayDie ?? old?.DelayDie ?? 0, DelayDestory = p.DelayDestroy ?? old?.DelayDestory ?? 0
            };
            row.DieInfo = die;
        }

        if (p.ModelMetal != null) row.ModelMetal = p.ModelMetal;
        if (p.DisappearEffectPos != null) row.DisappearEffectPos = p.DisappearEffectPos;
        if (p.ClearRagdoll)
        {
            row.RagdollModelFile = "";
            row.UnbalanceRagdollModelFile = "";
        }

        SkillDiag.Log($"monster-model-row-{m.Shape}-{source}", $"monster model-row sid={m.Sid} model={m.Shape} motion={(m.Model.Scratch ? "none(scratch)" : m.Model.Motion.ToString())} {source}: {p}", 2);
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
                if (!table.ContainsKey(w.Template))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 武器 {w.Sid}: 客户端表里没有模板 {w.Template}");
                    continue;
                }

                var row = table[w.Template].MemberwiseClone().Cast<DataHelper.itemdataclass>();
                row.ID = w.Sid;
                var name = Pick(w.Name, lang);
                var desc = Pick(w.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.Desc = desc;
                ApplyTemplate(row, w);
                if (w.Fundamental) row.CanDoubleHold = 0;      // 与逻辑层 m_CanDoubleHold = 0（照 1202，cl_platformdata/pc/weapon/i1202.py:90）同值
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
        return LangFallback.Pick(texts, lang);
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

// 武器技能（@skill(kind=...)）的行：与原版武器技能同表
[HarmonyPatch(typeof(TableData.attackdata))]
static class AttackTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ModSkills.InjectAttackRows(__result, "attackdata.GetData", null, true);

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ModSkills.InjectAttackRows(__result, "attackdata.GetNormalData", null, true);

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ModSkills.InjectAttackRows(__result, "attackdata.GetPressData", null, true);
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

// 怪物种类的破绽表（键 = 种类号）：mod 怪物声明了破绽时补自己号的行（ClientTables.InjectMonsterFlaw）
[HarmonyPatch(typeof(TableData.monsterflawdata))]
static class MonsterFlawTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterflawdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> __result) =>
        ClientTables.InjectMonsterFlaw(__result, "monsterflawdata.GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterflawdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> __result) =>
        ClientTables.InjectMonsterFlaw(__result, "monsterflawdata.GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterflawdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> __result) =>
        ClientTables.InjectMonsterFlaw(__result, "monsterflawdata.GetPressData");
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
