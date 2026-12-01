// 怪物 model.json 的 body / client（client.json monsters[].model.body / .client）：扫描时读取与值域校验（MonsterModelSpec），
// 以及要写到自己 modeldata 行上的字段（MonsterRowPlan）。值域与 SDK gfmod_sdk/monstermodel.py 是同一份（Spec.MonsterModel）。
using System;
using System.Collections.Generic;
using System.IO;
using GFMod.Loader;

static class MonsterModelTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 怪物模型：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static ScanResult Scan(Func<string> newRoot, string model)
    {
        var root = newRoot();
        var d = Path.Combine(root, "m");
        Directory.CreateDirectory(d);
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
        File.WriteAllText(Path.Combine(d, "client.json"),
            "{\"monsters\":[{\"sid\":40011,\"base\":21013,\"name\":{},\"shape\":50011,\"model\":{\"motion\":2101,\"icon\":null,\"materials\":{},\"meshes\":{}" + model + "}}]}");
        return ModScanner.Scan(root);
    }

    // SDK 对 model.json 的 body / client 规范化后写进 client.json 的样子（sdk/tests 的同一组数）
    const string Full = ",\"body\":{\"physx\":[1.2,3.4],\"navmesh\":[1.0,3.0],\"jump\":[14.0,1.5,[30,40,5]],\"thump\":[0.3,2.5],\"dodge\":[12,34,56],\"fixed_top_height\":0.9}" +
                        ",\"client\":{\"die_type\":0,\"delay_die\":10,\"delay_destroy\":500,\"model_metal\":\"Flesh\",\"disappear_effect_pos\":\"Spine\",\"ragdoll\":false}";

    public static int Run(Func<string> newRoot)
    {
        failures = 0;
        var ok = Scan(newRoot, Full);
        var m = ok.Ok ? ok.Mods[0].Monsters[0].Model : null;
        Check("读取 body / client", ok.Ok && m.Body.Physx[0] == 1.2 && m.Body.Physx[1] == 3.4 && m.Body.NavMesh[0] == 1.0 && m.Body.Jump[0] == 14.0 &&
              m.Body.JumpFrames[0] == 30 && m.Body.JumpFrames[2] == 5 && m.Body.Thump[1] == 2.5 && m.Body.Dodge[1] == 34 && m.Body.FixedTopHeight == 0.9 &&
              m.Row.DieType == 0 && m.Row.DelayDie == 10 && m.Row.DelayDestroy == 500 && m.Row.ModelMetal == "Flesh" && m.Row.DisappearEffectPos == "Spine" &&
              m.Row.ClearRagdoll, ok.Error);
        var p = m != null ? MonsterModelSpec.Plan(m.Body, m.Row) : null;
        Check("modeldata 行：半径 / 高 = physx、头顶高度 = fixed_top_height、JumpInfo[0] = jump 的三个时间（与逻辑层同一份）",
              p != null && p.Radius == 1.2f && p.Height == 3.4f && p.FixedTop == 0.9f && p.JumpFrames is [30, 40, 5] && p.DieType == 0 && p.DelayDie == 10 &&
              p.DelayDestroy == 500 && p.ModelMetal == "Flesh" && p.DisappearEffectPos == "Spine" && p.ClearRagdoll && p.TouchesDie && !p.Empty);
        var logicOnly = Scan(newRoot, ",\"body\":{\"navmesh\":[1,2],\"thump\":[0.2,1],\"dodge\":[1,2,3]}");
        Check("navmesh / thump / dodge 只给逻辑层：modeldata 行不动", logicOnly.Ok && MonsterModelSpec.Plan(logicOnly.Mods[0].Monsters[0].Model.Body, null).Empty, logicOnly.Error);

        var none = Scan(newRoot, "");
        var mn = none.Ok ? none.Mods[0].Monsters[0].Model : null;
        Check("没写 body / client：照抄 motion（空计划，原有行为不变）", none.Ok && mn.Body == null && mn.Row == null && MonsterModelSpec.Plan(null, null).Empty, none.Error);
        var part = Scan(newRoot, ",\"body\":{\"jump\":[12,1.4,[26,50,0]]}");
        var pp = part.Ok ? MonsterModelSpec.Plan(part.Mods[0].Monsters[0].Model.Body, null) : null;
        Check("只写 jump：modeldata 行只改 JumpInfo（半径 / 死亡方式等照抄 motion）", part.Ok && pp.JumpFrames is [26, 50, 0] && pp.Radius == null && !pp.TouchesDie, part.Error);
        var metal = Scan(newRoot, ",\"client\":{\"model_metal\":\"\"}");
        Check("model_metal 可以是空串（原版 14 行怪物就是空）", metal.Ok && metal.Mods[0].Monsters[0].Model.Row.ModelMetal == "", metal.Error);

        foreach (var (bad, want) in new[]
                 {
                     (",\"body\":{\"navmesh\":[5.5,2]}", "navmesh[0]"),                  // g_MaxNavMeshRadius = 5.0
                     (",\"body\":{\"physx\":[0.5]}", "physx"),
                     (",\"body\":{\"jump\":[12,1.4,[26,50]]}", "jump[2]"),
                     (",\"body\":{\"dodge\":[1,2,3.5]}", "dodge[2]"),
                     (",\"body\":{\"scale\":2}", "scale"),
                     (",\"client\":{\"die_type\":3}", "die_type"),
                     (",\"client\":{\"delay_die\":-1}", "delay_die"),
                     (",\"client\":{\"model_metal\":\"Steel\"}", "model_metal"),
                     (",\"client\":{\"disappear_effect_pos\":\"a/b\"}", "disappear_effect_pos"),
                     (",\"client\":{\"ragdoll\":true}", "ragdoll"),
                     (",\"client\":{\"sounds\":{}}", "sounds"),
                 })
        {
            var r = Scan(newRoot, bad);      // 扫描阶段的单个 mod 出错：只剔出它（Skipped，ParseError），不置整套的 Error
            var sk = r.Skipped.Count == 1 ? r.Skipped[0] : null;
            Check($"值域不对只剔出这个 mod 并说明字段（{want}）", r.Ok && r.Mods.Count == 0 && sk != null && sk.Status == ModStatus.ParseError &&
                  sk.Error.Contains("mod 'm'") && sk.Error.Contains(want), sk?.Error ?? r.Error);
        }

        Scratch(newRoot);
        return failures;
    }

    // ---- 从零的模型（motion 为 null）：不借任何原版怪物的模型 ----

    const string ScratchBody = "\"body\":{\"physx\":[1.2,3.4],\"navmesh\":[1.0,3.0],\"jump\":[14.0,1.5,[30,40,5]],\"thump\":[0.3,2.5],\"dodge\":[12,34,56],\"fixed_top_height\":0.9}";
    const string ScratchClient = "\"client\":{\"die_type\":1,\"delay_die\":10,\"delay_destroy\":500,\"model_metal\":\"Flesh\"}";
    const string ScratchRoles = "{\"body\":\"my_monster\",\"dead\":\"my_monster_dead\",\"slay\":\"my_monster_slay\"}";

    // SDK 对从零的 model.json 规范化后写进 client.json 的样子（sdk/tests/test_monster_model.py 的同一组数）
    static string ScratchModel(string roles = ScratchRoles, string body = ScratchBody, string client = ScratchClient, string motion = "null", string extra = "") =>
        "{\"motion\":" + motion + ",\"icon\":null,\"materials\":{},\"meshes\":{},\"bundle\":{\"file\":\"assets/m/g.bundle\",\"roles\":" + roles + "}," + body + "," + client + extra + "}";

    static ScanResult ScanModel(Func<string> newRoot, string model)
    {
        var root = newRoot();
        var d = Path.Combine(root, "m");
        Directory.CreateDirectory(Path.Combine(d, "assets", "m"));
        File.WriteAllText(Path.Combine(d, "assets", "m", "g.bundle"), "UnityFS");
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"m\",\"version\":\"1\"}");
        File.WriteAllText(Path.Combine(d, "client.json"),
            "{\"monsters\":[{\"sid\":40011,\"skeleton\":21013,\"name\":{},\"shape\":50011,\"model\":" + model + "}]}");
        return ModScanner.Scan(root);
    }

    static void Scratch(Func<string> newRoot)
    {
        var ok = ScanModel(newRoot, ScratchModel());
        var m = ok.Ok && ok.Mods.Count == 1 ? ok.Mods[0].Monsters[0].Model : null;
        Check("从零的模型：motion 为 null 读成 Scratch，角色表来自 bundle.roles，模板用的 prefabs 为空", m != null && m.Scratch && m.Motion == 0 &&
              m.Roles.Count == 3 && m.Roles["body"] == "my_monster" && m.Roles["dead"] == "my_monster_dead" && m.Prefabs.Count == 0 && m.Bundle == "assets/m/g.bundle",
              ok.Error ?? (ok.Skipped.Count > 0 ? ok.Skipped[0].Error : ""));
        var noKey = ScanModel(newRoot, ScratchModel().Replace("\"motion\":null,", ""));
        Check("从零的模型：没有 motion 键与 null 同样处理", noKey.Ok && noKey.Mods.Count == 1 && noKey.Mods[0].Monsters[0].Model.Scratch,
              noKey.Skipped.Count > 0 ? noKey.Skipped[0].Error : noKey.Error);

        // 路径：mod 自己模型号的 Res/Characters/Monsters/Common/<模型号>/<模型号><后缀>；没给的角色那一字段写空串
        var paths = MonsterModelSpec.ScratchPaths(50011, new Dictionary<string, string> { ["body"] = "a", ["dead"] = "b", ["slay"] = "c" });
        Check("modeldata 行的预制体路径按角色（mod 自己的模型号），没给的写空串、八个路径字段都有值",
              paths["ModelFile"] == "Res/Characters/Monsters/Common/50011/50011" && paths["DeadModelFile"] == "Res/Characters/Monsters/Common/50011/50011_Ragdoll" &&
              paths["RagdollModelFile"] == "Res/Characters/Monsters/Common/50011/50011_Slay_Ragdoll" && paths["GalleryModelFile"] == "" &&
              paths["UnbalanceRagdollModelFile"] == "" && paths["TeamModelFile"] == "" && paths["HandModelFile"] == "" && paths["HandSkinModelFile"] == "" &&
              paths.Count == ModelPaths.PathFields.Length, string.Join(";", paths));
        Check("请求路径 -> 角色（大小写、.prefab、Assets/ 前缀、_Ragdoll 与 _Slay_Ragdoll 分得开）",
              MonsterModelSpec.RoleOf("Res/Characters/Monsters/Common/50011/50011", 50011) == "body" &&
              MonsterModelSpec.RoleOf("res/characters/monsters/common/50011/50011_ragdoll", 50011) == "dead" &&
              MonsterModelSpec.RoleOf("Assets/Res/Characters/Monsters/Common/50011/50011_Slay_Ragdoll.prefab", 50011) == "slay" &&
              MonsterModelSpec.RoleOf("Res\\Characters\\Monsters\\Common\\50011\\50011_Unbalance_Ragdoll", 50011) == "unbalance" &&
              MonsterModelSpec.RoleOf("Res/Characters/Monsters/Common/50011/50011_model", 50011) == "gallery");
        Check("别的模型号、原版路径、未知后缀都不是这个模型的资源",
              MonsterModelSpec.RoleOf("Res/Characters/Monsters/Common/50012/50012", 50011) == null &&
              MonsterModelSpec.RoleOf("Res/Characters/Monsters/Common/2101/2101", 50011) == null &&
              MonsterModelSpec.RoleOf("Res/Characters/Monsters/Common/50011/50011_Dead", 50011) == null &&
              MonsterModelSpec.RoleOf("Res/Characters/Monsters/Common/50011/500110", 50011) == null && MonsterModelSpec.RoleOf(null, 50011) == null);
        Check("从零英雄的路径规范化与怪物同一个函数（ModelPaths.NormalizeRequest）",
              HeroModelSpec.RoleOf("Assets/Res/Characters/Hero/10540/10540_Teammate.prefab", 10540) == "teammate" &&
              ModelPaths.NormalizeRequest("Assets\\Res/X/Y.prefab") == "Res/X/Y" && ModelPaths.NormalizeRequest("") == null);
        var plan = m != null ? MonsterModelSpec.Plan(m.Body, m.Row) : null;
        Check("从零的行：body / client 经同一个 Plan 写半径 / 高 / 头顶高度 / 跳跃时间 / 死亡方式与延时 / 命中材质（不碰布娃娃与消散挂点）",
              plan != null && plan.Radius == 1.2f && plan.Height == 3.4f && plan.FixedTop == 0.9f && plan.JumpFrames is [30, 40, 5] && plan.DieType == 1 &&
              plan.DelayDie == 10 && plan.DelayDestroy == 500 && plan.ModelMetal == "Flesh" && !plan.ClearRagdoll && plan.DisappearEffectPos == null);
        Check("声明之外的字段：音效 / 特效置空，读者没确认的取原版怪物多数值",
              MonsterModelSpec.ScratchSound == "" && MonsterModelSpec.ScratchEffectId == 0 && MonsterModelSpec.ScratchAdsorbRange == 1 &&
              MonsterModelSpec.ScratchRagdollTime == 2 && MonsterModelSpec.ScratchShowable == 1);

        var noMetal = ScanModel(newRoot, ScratchModel(client: "\"client\":{\"die_type\":0,\"delay_die\":0,\"delay_destroy\":600}", roles: "{\"body\":\"x\"}"));
        Check("死亡方式 0 只要 body；model_metal 可不写（行里是空串）", noMetal.Ok && noMetal.Mods.Count == 1 && noMetal.Mods[0].Monsters[0].Model.Row.ModelMetal == null,
              noMetal.Skipped.Count > 0 ? noMetal.Skipped[0].Error : noMetal.Error);

        foreach (var (model, want) in new[]
                 {
                     (ScratchModel(body: ScratchBody.Replace(",\"thump\":[0.3,2.5]", "")), "thump"),
                     (ScratchModel(client: ScratchClient.Replace("\"delay_die\":10,", "")), "delay_die"),
                     (ScratchModel(client: ScratchClient.Replace("}", ",\"ragdoll\":false}")), "ragdoll"),
                     (ScratchModel(client: ScratchClient.Replace("}", ",\"disappear_effect_pos\":\"Spine\"}")), "disappear_effect_pos"),
                     (ScratchModel(roles: "{\"body\":\"x\"}"), "dead"),                                         // 死亡方式 1 要 dead
                     (ScratchModel(client: ScratchClient.Replace("\"die_type\":1", "\"die_type\":2"), roles: "{\"body\":\"x\"}"), "dead"),
                     (ScratchModel(roles: "{\"dead\":\"x\"}"), "body"),
                     (ScratchModel(roles: "{\"body\":\"x\",\"dead\":\"y\",\"2101\":\"z\"}"), "2101"),         // 键是角色名，不是模板预制体名
                     (ScratchModel().Replace("\"materials\":{}", "\"materials\":{\"a\":{\"_MainTex\":{\"file\":\"t.png\"}}}"), "materials"),
                     (ScratchModel(motion: "2101"), "bundle.roles"),                                           // 写了 motion 不能用 roles
                     (ScratchModel(motion: "0"), "motion"),
                 })
        {
            var r = ScanModel(newRoot, model);
            var sk = r.Skipped.Count == 1 ? r.Skipped[0] : null;
            Check($"从零的模型不合规只剔出这个 mod 并说明（{want}）", r.Ok && r.Mods.Count == 0 && sk != null && sk.Status == ModStatus.ParseError && sk.Error.Contains(want),
                  sk?.Error ?? r.Error);
        }
    }
}
