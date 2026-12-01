// 从零的怪物模型（client.json monsters[].model.motion 为 null）的客户端表：modeldata 自己那一行（键 = 模型号 SID + 10000）从无参构造开始填，
// 不克隆任何原版行（比照从零英雄的 HeroScratch.NewModelRow）。预制体路径按角色指向 mod 自己的路径（MonsterModelSpec.ScratchPaths，资源由 MonsterAssets 交出），
// 本体音效与出生 / 行走 / 消散特效置空，确认不了读者的字段取原版怪物的多数值（常量与依据在 MonsterModelSpec）；
// 半径 / 高 / 头顶高度 / 跳跃时间 / 死亡方式与延时 / 命中材质由 ClientTables.ApplyModelRow 按 body / client 写（与写了 motion 的那条路同一段代码）。
// 诊断关键字：GFDIAG monster-scratch（每类最多几条）。
using System;
using System.Collections.Generic;

namespace GFMod.Loader;

static class MonsterScratch
{
    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);

    public static void Diag(string key, string text, int max = 6)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage($"GFDIAG monster-scratch {key} {text}");
    }

    /// <summary>已加载的 mod 里声明了从零模型的怪物。</summary>
    public static IEnumerable<(ModInfo Mod, MonsterRow Monster)> All()
    {
        if (!Plugin.Active) yield break;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var m in mod.Monsters)
            if (m.Model != null && m.Model.Scratch && m.Shape > 0)
                yield return (mod, m);
    }

    /// <summary>modeldata 自己那一行（body / client 之外的字段）。name：当前语言的怪物名（没有为 null）。</summary>
    public static DataHelper.modeldataclass NewModelRow(MonsterRow m, string name)
    {
        // 原生访问异常无法由补丁的 catch 记录；区分「没进入补表」和「开始后没完成」。
        Diag("model-begin", $"monster={m.Sid} model={m.Shape}");
        var paths = MonsterModelSpec.ScratchPaths(m.Shape, m.Model.Roles);
        var r = new DataHelper.modeldataclass();
        r.Name = name ?? ("monster" + m.Sid);
        r.Desc = "";                          // 图鉴说明：mod 怪物不进图鉴
        r.Path = "";
        r.ModelFile = paths["ModelFile"];
        r.TeamModelFile = paths["TeamModelFile"];
        r.GalleryModelFile = paths["GalleryModelFile"];
        r.HandModelFile = paths["HandModelFile"];
        r.HandSkinModelFile = paths["HandSkinModelFile"];
        r.DeadModelFile = paths["DeadModelFile"];
        r.RagdollModelFile = paths["RagdollModelFile"];
        r.UnbalanceRagdollModelFile = paths["UnbalanceRagdollModelFile"];
        r.ModelMetal = "";                    // client.model_metal 写了由 ApplyModelRow 覆盖；"" 原版 14 行怪物就是空
        r.DisappearSound = MonsterModelSpec.ScratchSound;
        r.MovementSound = MonsterModelSpec.ScratchSound;
        r.BornEffectID = MonsterModelSpec.ScratchEffectId;
        r.WalkEffectID = MonsterModelSpec.ScratchEffectId;
        r.DisappearEffectID = MonsterModelSpec.ScratchEffectId;
        r.DisappearEffectTime = 0;
        r.DisappearEffectPos = "";
        r.AdsorbRange = MonsterModelSpec.ScratchAdsorbRange;
        r.RagdollTime = MonsterModelSpec.ScratchRagdollTime;
        r.IconID = MonsterModelSpec.ScratchIconId;
        r.Showable = MonsterModelSpec.ScratchShowable;
        r.BornBehaviorID = MonsterModelSpec.ScratchBornBehaviorId;
        var sound = new DataHelper.SoundEffectInfoSub
        {
            ModelJumpUp = MonsterModelSpec.ScratchSound, ModelJumpDown = MonsterModelSpec.ScratchSound, HeroJumpUp = MonsterModelSpec.ScratchSound,
            HeroJumpDown = MonsterModelSpec.ScratchSound, HeroMoveMentSound = MonsterModelSpec.ScratchSound, HeroJumpHighDown = MonsterModelSpec.ScratchSound
        };
        var sounds = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SoundEffectInfoSub>();
        sounds[0] = sound;
        r.SoundEffectInfo = sounds;
        // JumpInfo / DieInfo / 半径 / 高 / 头顶高度：body / client 必填（MonsterModelSpec.Check），ApplyModelRow 写新字典（键 0）
        Diag("model-row", $"monster={m.Sid} model={m.Shape} body={r.ModelFile} gallery={r.GalleryModelFile} dead={r.DeadModelFile} slay={r.RagdollModelFile} " +
                          $"unbalance={r.UnbalanceRagdollModelFile} sounds=cleared effects=cleared adsorb={r.AdsorbRange} ragdoll_time={r.RagdollTime} showable={r.Showable}");
        return r;
    }
}
