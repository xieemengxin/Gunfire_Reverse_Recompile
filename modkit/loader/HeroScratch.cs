// 从零的英雄（client.json heroes 项没有 base）的客户端表：herodata / modeldata / herogradepfdata 行从无参构造开始填，throwdata 补 Throw 位 @skill 的行，
// newseasondata 每个赛季（含经典模式）的可用英雄白名单补进去。依据与字段的最小合法值见 modkit/docs/hero_from_scratch.md。
// 诊断关键字：GFDIAG hero-scratch（每类最多几条）。
using System;
using System.Collections.Generic;
using HarmonyLib;

namespace GFMod.Loader;

static class HeroScratch
{
    const int GenericHero = 205;          // 只用来取"所有英雄共用"的占位：图标（mod 没给自己的图标时）
    const int GenericModel = 1001;        // 只用来取所有英雄模型共用的数据：起跳 / 落地音效、死亡计时、布娃娃模板路径（原版 23 个英雄模型同值）
    public const int GradeRowBase = 9_000_000;   // herogradepfdata 的键：9000000 + SID * 10 + 级（原版键是 6xxx 的技能号）
    const int Grades = 5;

    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);

    public static void Diag(string key, string text, int max = 6)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage($"GFDIAG hero-scratch {key} {text}");
    }

    public static IEnumerable<(ModInfo Mod, HeroRow Hero)> All()
    {
        if (!Plugin.Active) yield break;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var h in mod.Heroes)
            if (h.Scratch) yield return (mod, h);
    }

    public static HeroRow Find(int sid)
    {
        foreach (var (_, h) in All())
            if (h.Sid == sid) return h;
        return null;
    }

    public static HeroRow ByShape(int shape)
    {
        foreach (var (_, h) in All())
            if (h.Shape == shape) return h;
        return null;
    }

    /// <summary>本局本地英雄是从零的 mod 英雄。</summary>
    public static bool LocalActive => HeroWar.Active != null && HeroWar.Active.Scratch;

    public static bool IsThrowSlotSkill(int sid)
    {
        foreach (var (_, h) in All())
            if (h.Slots.TryGetValue("Throw", out var t) && t == sid) return true;
        return false;
    }

    static float Attr(HeroRow h, string key) => h.BaseAttr.TryGetValue(key, out var v) ? v : 0f;

    // ---- herodata ----
    public static DataHelper.herodataclass NewHeroRow(HeroRow h, string lang, DataHelper.herodataclass generic)
    {
        var r = new DataHelper.herodataclass();
        r.ID = h.Sid;
        r.Name = ModSkills.Text(h.Name, lang) ?? ("hero" + h.Sid);
        r.HeroBrief = ModSkills.Text(h.Desc, lang) ?? "";
        r.Career = h.Career;
        r.Shape = h.Shape;
        r.DefendTrend = h.Defend;
        r.StartGun = h.StartWeapon;
        var skill = new Il2CppSystem.Collections.Generic.Dictionary<string, int>();
        foreach (var slot in ModScanner.HeroSlotNames) skill[slot] = h.Slots[slot];
        r.Skill = skill;
        var attr = new DataHelper.BaseAttrInfo();
        attr.Hp = Attr(h, "Hp");
        attr.Shield = Attr(h, "Shield");
        attr.ShieldRate = Attr(h, "ShieldRate");
        attr.ShieldInterval = Attr(h, "ShieldInterval");
        attr.MoveSpeed = Attr(h, "MoveSpeed");
        attr.Armor = Attr(h, "Armor");
        r.BaseAttr = attr;
        // 等级：等级面板按 1–5 级直接取（键缺了 KeyNotFound）。每级的 HeroGradepfID = 那一级的等级被动号（@grade，原版也是被动技能号），
        // 没声明的级指向占位行。逻辑层的英雄等级 = m_MaxGrade（有 @grade 时满级，面板显示满级、五条说明都点亮；没有时 0 级）。
        // 需求 LevelNeed 1 / CostNeed 0：满级后"需要等级"标记按玩家等级判断，1 最稳
        var grades = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.HeroGrade>();
        for (var g = 1; g <= Grades; g++)
        {
            var one = new DataHelper.HeroGrade();
            one.HeroGradepfID = GradeSid(h, g);
            one.CostNeed = 0;
            one.LevelNeed = 1;
            grades[g] = one;
        }

        r.HeroGradeInfo = grades;
        var talents = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.TalentIconInfo>();
        for (var t = 1; t <= 3; t++)
        {
            var one = new DataHelper.TalentIconInfo();
            one.IconID = HeroIcons.TalentIconId(h, t, generic);
            var tree = t <= h.Trees.Count ? h.Trees[t - 1] : default;      // 觉醒树的名字 / 说明（@hero(trees=...)）
            one.TypeName = ModSkills.Text(tree.Name, lang) ?? "";
            one.Desc = ModSkills.Text(tree.Desc, lang) ?? "";
            one.TalentDesc = one.Desc;
            talents[t] = one;
        }

        r.TalentIconInfo = talents;
        r.IconID = HeroIcons.HeadIconId(h, generic?.IconID ?? 0);
        r.AdditionIconID = HeroIcons.AdditionIconId(h, generic?.AdditionIconID ?? 0);
        r.BenedictionIconID = HeroIcons.BenedictionIconId(h, generic?.BenedictionIconID ?? 0);
        r.BigIconPath = HeroIcons.BigIconPath(h, generic?.BigIconPath ?? "");
        r.DefaultLock = 0;
        r.CanGold = 0;
        r.Gold = 0;
        r.Showable = 1;                   // HeroData.UpdateAvaibleData 只把 Showable == 1 的英雄放进可选列表
        r.CanGSCashUnlock = 0;
        r.GSCashConsume = 0;
        return r;
    }

    public static int GradeRowId(int sid, int grade) => GradeRowBase + sid * 10 + grade;

    static AwakenRow GradeOf(HeroRow h, int level)
    {
        foreach (var g in h.Grades)
            if (g.GradeLevel == level) return g;
        return null;
    }

    /// <summary>某级的 herogradepfdata 键：声明了 @grade 就是它的被动号，否则是占位键。</summary>
    public static int GradeSid(HeroRow h, int level) => GradeOf(h, level)?.Sid ?? GradeRowId(h.Sid, level);

    public static void InjectHeroData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herodataclass> table, string source, string lang)
    {
        var generic = table.ContainsKey(GenericHero) ? table[GenericHero] : null;
        foreach (var (mod, h) in All())
        {
            if (table.ContainsKey(h.Sid)) continue;
            table[h.Sid] = NewHeroRow(h, lang, generic);
            Diag("herodata", $"{source}: sid={h.Sid} career={h.Career} shape={h.Shape} skill=Career:{h.Slots["Career"]},Throw:{h.Slots["Throw"]},\"\":{h.Slots[""]} " +
                             $"move={Attr(h, "MoveSpeed")} start_gun={h.StartWeapon} (mod '{mod.Id}')");
        }
    }

    // ---- modeldata（键 = 模型号）----
    public static DataHelper.modeldataclass NewModelRow(HeroRow h, string lang, DataHelper.modeldataclass generic)
    {
        var r = new DataHelper.modeldataclass();
        r.Name = ModSkills.Text(h.Name, lang) ?? ("hero" + h.Sid);
        r.Desc = "";
        r.HandModelFile = HeroModelSpec.PathOf(h.Shape, "hand");          // _Show_Home / _Selecthome 由游戏在它后面拼
        r.HandSkinModelFile = r.HandModelFile;                             // 与 HandModelFile 相同 = 不另实例化
        r.TeamModelFile = HeroModelSpec.PathOf(h.Shape, "teammate");
        r.ModelFile = HeroModelSpec.PathOf(h.Shape, "body");
        r.GalleryModelFile = HeroModelSpec.PathOf(h.Shape, "show");
        r.Path = "";
        r.ModelMetal = generic?.ModelMetal ?? "";
        // 死亡：英雄的队友组件是 OCRagdollPlayAni（按 DieInfo 计时播死亡动画）；布娃娃预制体是原版共用模板（网格为空，运行时填），沿用通用模型的
        r.DeadModelFile = generic?.DeadModelFile ?? "";
        r.RagdollModelFile = generic?.RagdollModelFile ?? "";
        r.UnbalanceRagdollModelFile = generic?.UnbalanceRagdollModelFile ?? "";
        r.DisappearSound = generic?.DisappearSound ?? "";
        r.MovementSound = generic?.MovementSound ?? "";
        r.BornEffectID = generic?.BornEffectID ?? 0;
        r.WalkEffectID = generic?.WalkEffectID ?? 0;
        r.DisappearEffectID = generic?.DisappearEffectID ?? 0;
        r.DisappearEffectTime = generic?.DisappearEffectTime ?? 0;
        r.DisappearEffectPos = generic?.DisappearEffectPos ?? "";
        r.AdsorbRange = generic?.AdsorbRange ?? 0;
        r.RagdollTime = generic?.RagdollTime ?? 0;
        r.IconID = generic?.IconID ?? 0;
        r.Showable = generic?.Showable ?? 1;
        r.ModelRadius = generic?.ModelRadius ?? 0.4f;
        r.ModelHight = generic?.ModelHight ?? 1.8f;
        r.FixedTopHight = generic?.FixedTopHight ?? 1.5f;
        r.BornBehaviorID = 0;
        // 三个字典：OCRagdollPlayAni.CreateRagdoll 用 get_Item 取 DieInfo[0]，缺键会抛；音效 / 跳跃按 0 号取。共用通用模型的（只读）
        r.SoundEffectInfo = generic?.SoundEffectInfo ?? new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SoundEffectInfoSub>();
        r.JumpInfo = generic?.JumpInfo ?? new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SJumpInfoSub>();
        if (generic?.DieInfo != null) r.DieInfo = generic.DieInfo;
        else
        {
            var die = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SDieInfoSub>();
            var d0 = new DataHelper.SDieInfoSub();
            d0.DieType = 1;
            d0.DelayDie = 0;
            d0.DelayDestory = 200;
            die[0] = d0;
            r.DieInfo = die;
        }

        return r;
    }

    public static void InjectModelData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.modeldataclass> table, string source, string lang)
    {
        var generic = table.ContainsKey(GenericModel) ? table[GenericModel] : null;
        foreach (var (mod, h) in All())
        {
            if (table.ContainsKey(h.Shape))
            {
                if (!ownModelRows.Contains(table[h.Shape].Pointer))
                    Plugin.L.LogError($"mod '{mod.Id}' 英雄 {h.Sid}: 模型号 {h.Shape} 在客户端模型表里已被游戏占用");
                continue;
            }

            var row = NewModelRow(h, lang, generic);
            ownModelRows.Add(row.Pointer);
            table[h.Shape] = row;
            Diag("modeldata", $"{source}: shape={h.Shape} hand={row.HandModelFile} team={row.TeamModelFile} body={row.ModelFile} show={row.GalleryModelFile} " +
                              $"dead={row.DeadModelFile} generic={(generic != null)}");
        }
    }

    static readonly HashSet<IntPtr> ownModelRows = new();

    // ---- herogradepfdata ----
    public static void InjectGradeRows(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herogradepfdataclass> table, string source)
    {
        if (table == null) return;
        try
        {
            var added = 0;
            var lang = ClientTables.CurrentLanguageCode();
            foreach (var (_, h) in All())
                for (var g = 1; g <= Grades; g++)
                {
                    var id = GradeSid(h, g);
                    if (table.ContainsKey(id)) continue;
                    var grade = GradeOf(h, g);
                    var r = new DataHelper.herogradepfdataclass();
                    r.Name = grade != null ? ModSkills.Text(grade.Name, lang) ?? "-" : "-";      // 名字只在成长选择面板显示
                    r.Desc = grade != null ? AwakenTables.GradeText(grade, lang) : "";             // 等级面板每级一条说明
                    r.GraphPaperID = 0;       // 客户端没有读者
                    r.SublimeID = 0;          // 0 = 不关联升华（各处查不到就跳过）
                    table[id] = r;
                    added++;
                }

            if (added > 0) Diag("herogradepfdata", $"{source}: added {added} rows");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 herogradepfdata 失败（{source}）: {e}");
        }
    }

    // ---- newseasondata：每个赛季（含经典模式）的白名单都补进去 ----
    public static int AddToSeason(Il2CppSystem.Collections.Generic.List<int> lst)
    {
        var added = 0;
        foreach (var (_, h) in All())
            if (!lst.Contains(h.Sid)) { lst.Add(h.Sid); added++; }
        return added;
    }
}

[HarmonyPatch(typeof(TableData.herogradepfdata))]
static class HeroGradeTablePatch
{
    [HarmonyPostfix, HarmonyPatch(nameof(TableData.herogradepfdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herogradepfdataclass> __result) => HeroScratch.InjectGradeRows(__result, "GetData");

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.herogradepfdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herogradepfdataclass> __result) => HeroScratch.InjectGradeRows(__result, "GetNormalData");

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.herogradepfdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.herogradepfdataclass> __result) => HeroScratch.InjectGradeRows(__result, "GetPressData");
}

/// <summary>throwdata：从零英雄 Throw 位的 @skill 补一行（选人 / 技能说明 / 技能视频面板按 herodata.Skill["Throw"] 取 throwdata 行，缺行空引用）。</summary>
[HarmonyPatch(typeof(TableData.throwdata))]
static class ScratchThrowTablePatch
{
    [HarmonyPostfix, HarmonyPatch(nameof(TableData.throwdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ModSkills.InjectAttackRows(__result, "throwdata.GetData", HeroScratch.IsThrowSlotSkill);

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.throwdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ModSkills.InjectAttackRows(__result, "throwdata.GetNormalData", HeroScratch.IsThrowSlotSkill);

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.throwdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ModSkills.InjectAttackRows(__result, "throwdata.GetPressData", HeroScratch.IsThrowSlotSkill);
}
