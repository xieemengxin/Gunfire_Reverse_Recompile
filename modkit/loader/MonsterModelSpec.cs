// 怪物 model.json 的 body / client（client.json 的 monsters[].model.body / .client）：扫描时解析并校验值域（入口），再算出要写到自己模型号
// modeldata 行上的字段（ClientTables.InjectModelData 套用，只改 SID + 10000 那一行，原版行不动）。纯托管逻辑，loader.tests 覆盖。
// 键与值域只在 sdk/gfmod_sdk/monstermodel.py 一份（经 Spec.MonsterModel 引用），依据见那里的模块说明：
// body 是逻辑层 g_ModelDefine 的体型，其中 Physx 的半径 / 高、FixedTopHeight、Jump 的三个时间在原版 191 行怪物 modeldata 里与
// ModelRadius / ModelHight、FixedTopHight、JumpInfo[0] 逐行相等，所以客户端这几项取同一份 body；client 只写 modeldata 自己那一行。
// 从零的模型（motion 为 null）：入口核对（Check）、按角色的资源路径（ScratchPath / RoleOf）、生成的 modeldata 行里声明之外的字段（ScratchPaths 与常量）。
// 资源交出在 MonsterAssets，行的生成在 MonsterScratch（游戏类型的胶水）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>model.json 的 body（没写的项为 null，照抄 motion）。</summary>
public sealed class MonsterBody
{
    public double[] Physx;             // [半径, 高]
    public double[] NavMesh;           // [半径, 高]（逻辑层用；客户端不读）
    public double[] Jump;              // [速度, 高度]（逻辑层用）
    public int[] JumpFrames;           // [起跳缓冲, 落地缓冲, 上升]（0.01 秒）：逻辑层 Jump[2] 与客户端 JumpInfo[0]
    public double[] Thump;             // [秒, 最远距离]（逻辑层用）
    public int[] Dodge;                // [前, 中, 后]（逻辑层用）
    public double? FixedTopHeight;     // 逻辑层 FixedTopHeight 与客户端 FixedTopHight
}

/// <summary>model.json 的 client（自己的 modeldata 行；没写的项为 null，照抄 motion）。</summary>
public sealed class MonsterRowSpec
{
    public int? DieType, DelayDie, DelayDestroy;
    public string ModelMetal, DisappearEffectPos;
    public bool ClearRagdoll;          // ragdoll: false -> RagdollModelFile / UnbalanceRagdollModelFile 写空串
}

/// <summary>要写到自己 modeldata 行上的字段（null / false 表示不动）。</summary>
public sealed class MonsterRowPlan
{
    public float? Radius, Height, FixedTop;
    public int[] JumpFrames;
    public int? DieType, DelayDie, DelayDestroy;
    public string ModelMetal, DisappearEffectPos;
    public bool ClearRagdoll;

    public bool Empty => Radius == null && FixedTop == null && JumpFrames == null && DieType == null && DelayDie == null && DelayDestroy == null &&
                         ModelMetal == null && DisappearEffectPos == null && !ClearRagdoll;

    public bool TouchesDie => DieType != null || DelayDie != null || DelayDestroy != null;

    public override string ToString() =>
        $"radius={F(Radius)} height={F(Height)} top={F(FixedTop)} jump={(JumpFrames != null ? "[" + string.Join(",", JumpFrames) + "]" : "-")} " +
        $"die={(DieType?.ToString() ?? "-")}/{(DelayDie?.ToString() ?? "-")}/{(DelayDestroy?.ToString() ?? "-")} metal={(ModelMetal != null ? "'" + ModelMetal + "'" : "-")} " +
        $"disappear_pos={DisappearEffectPos ?? "-"} ragdoll={(ClearRagdoll ? "cleared" : "-")}";

    static string F(float? v) => v?.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture) ?? "-";
}

public static class MonsterModelSpec
{
    /// <summary>model 项里的 body；没有为 null。值域不对抛 InvalidDataException（带字段路径，扫描时剔出这个 mod）。</summary>
    public static MonsterBody ReadBody(JsonElement model, string path)
    {
        if (!model.TryGetProperty("body", out var b) || b.ValueKind == JsonValueKind.Null) return null;
        path += ".body";
        CheckKeys(b, Spec.MonsterModel.BodyKeys, path);
        var body = new MonsterBody();
        if (b.TryGetProperty("physx", out var px)) body.Physx = Pair(px, $"{path}.physx", "physx_radius", "physx_height");
        if (b.TryGetProperty("navmesh", out var nv)) body.NavMesh = Pair(nv, $"{path}.navmesh", "navmesh_radius", "navmesh_height");
        if (b.TryGetProperty("jump", out var j))
        {
            var jp = $"{path}.jump";
            if (j.ValueKind != JsonValueKind.Array || j.GetArrayLength() != 3) throw Bad(jp, "必须是 [速度, 高度, [起跳缓冲, 落地缓冲, 上升]]");
            body.Jump = new[] { Num(j[0], $"{jp}[0]", "jump_speed"), Num(j[1], $"{jp}[1]", "jump_height") };
            body.JumpFrames = Frames(j[2], $"{jp}[2]");
        }

        if (b.TryGetProperty("thump", out var th)) body.Thump = Pair(th, $"{path}.thump", "thump_time", "thump_distance");
        if (b.TryGetProperty("dodge", out var dg)) body.Dodge = Frames(dg, $"{path}.dodge");
        if (b.TryGetProperty("fixed_top_height", out var ft)) body.FixedTopHeight = Num(ft, $"{path}.fixed_top_height", "fixed_top_height");
        return body;
    }

    /// <summary>model 项里的 client；没有为 null。</summary>
    public static MonsterRowSpec ReadRow(JsonElement model, string path)
    {
        if (!model.TryGetProperty("client", out var c) || c.ValueKind == JsonValueKind.Null) return null;
        path += ".client";
        CheckKeys(c, Spec.MonsterModel.ClientKeys, path);
        var row = new MonsterRowSpec();
        if (c.TryGetProperty("die_type", out var dt))
        {
            row.DieType = Int(dt, $"{path}.die_type");
            if (!Spec.MonsterModel.DieTypes.Contains(row.DieType.Value)) throw Bad($"{path}.die_type", $"必须是 {string.Join(" / ", Spec.MonsterModel.DieTypes)}，实际为 {row.DieType}");
        }

        if (c.TryGetProperty("delay_die", out var dd)) row.DelayDie = IntIn(dd, $"{path}.delay_die", "die_delay");
        if (c.TryGetProperty("delay_destroy", out var dy)) row.DelayDestroy = IntIn(dy, $"{path}.delay_destroy", "die_delay");
        if (c.TryGetProperty("model_metal", out var mt))
        {
            var s = mt.ValueKind == JsonValueKind.String ? mt.GetString() : null;
            if (s == null || !Spec.MonsterModel.Metals.Contains(s)) throw Bad($"{path}.model_metal", $"必须是 {string.Join(" / ", Spec.MonsterModel.Metals.Select(x => "'" + x + "'"))} 之一");
            row.ModelMetal = s;
        }

        if (c.TryGetProperty("disappear_effect_pos", out var dp))
        {
            var s = dp.ValueKind == JsonValueKind.String ? dp.GetString() : null;
            if (string.IsNullOrEmpty(s) || s.Contains('/') || s.Length > Spec.MonsterModel.NodeNameMax)
                throw Bad($"{path}.disappear_effect_pos", $"必须是节点名（非空、不含 /、最多 {Spec.MonsterModel.NodeNameMax} 个字符）");
            row.DisappearEffectPos = s;
        }

        if (c.TryGetProperty("ragdoll", out var rg))
        {
            if (rg.ValueKind != JsonValueKind.False) throw Bad($"{path}.ragdoll", "只能是 false（把斩杀 / 失衡布娃娃置空）");
            row.ClearRagdoll = true;
        }

        return row;
    }

    /// <summary>body + client -> 自己 modeldata 行要改的字段（两者都为 null 时为空计划）。</summary>
    public static MonsterRowPlan Plan(MonsterBody body, MonsterRowSpec row)
    {
        var p = new MonsterRowPlan();
        if (body != null)
        {
            if (body.Physx != null) (p.Radius, p.Height) = ((float)body.Physx[0], (float)body.Physx[1]);
            if (body.FixedTopHeight is double ft) p.FixedTop = (float)ft;
            p.JumpFrames = body.JumpFrames;
        }

        if (row != null)
        {
            p.DieType = row.DieType;
            p.DelayDie = row.DelayDie;
            p.DelayDestroy = row.DelayDestroy;
            p.ModelMetal = row.ModelMetal;
            p.DisappearEffectPos = row.DisappearEffectPos;
            p.ClearRagdoll = row.ClearRagdoll;
        }

        return p;
    }

    // ---- 从零的模型（client.json model.motion 为 null）：不借任何原版怪物的模型 ----

    /// <summary>
    ///     扫描时（入口）核对 model 项：从零的模型 body 六项、client 的死亡方式 / 延时必填，ragdoll / disappear_effect_pos 不适用，bundle.roles 至少 body、
    ///     死亡方式 1 / 2 要 dead，模板用的 materials / meshes / nodes / bundle.prefabs / animations 必须为空；写了 motion 的不能有 bundle.roles。
    ///     规则与 SDK monstermodel.check_scratch 同一份（Spec.MonsterModel）。不合规抛 InvalidDataException（扫描时剔出这个 mod）。
    /// </summary>
    public static void Check(ModelSpec model, string path)
    {
        if (!model.Scratch)
        {
            if (model.Roles.Count > 0) throw Bad($"{path}.bundle.roles", "只用于从零的模型（motion 为 null）；写了 motion 时用 bundle.prefabs");
            return;
        }

        var where = $"{path}（从零的模型，motion 为 null）";
        if (model.Materials.Count + model.Meshes.Count + model.Nodes.Count + model.Prefabs.Count + model.Animations.Count > 0)
            throw Bad(where, "materials / meshes / nodes / bundle.prefabs / bundle.animations 只用于写了 motion 的模板模型，必须为空");
        if (string.IsNullOrEmpty(model.Bundle)) throw Bad(where, "没有资源包（bundle.file）");
        foreach (var role in model.Roles.Keys)
            if (!Spec.MonsterModel.Roles.ContainsKey(role))
                throw Bad($"{path}.bundle.roles", $"有不认识的角色 '{role}'（可用：{string.Join(" / ", Spec.MonsterModel.Roles.Keys)}）");
        var body = model.Body ?? new MonsterBody();
        var missBody = Spec.MonsterModel.ScratchBodyRequired.Where(k => !HasBody(body, k)).ToList();
        if (missBody.Count > 0) throw Bad($"{path}.body", $"缺 {string.Join(" / ", missBody)}（逻辑层体型整项由 body 生成）");
        var row = model.Row ?? new MonsterRowSpec();
        var missRow = Spec.MonsterModel.ScratchClientRequired.Where(k => !HasClient(row, k)).ToList();
        if (missRow.Count > 0) throw Bad($"{path}.client", $"缺 {string.Join(" / ", missRow)}（死亡方式与死亡 / 销毁延时没有原版行可照抄）");
        var extra = Spec.MonsterModel.ScratchClientForbidden.Where(k => HasClient(row, k)).ToList();
        if (extra.Count > 0) throw Bad($"{path}.client", $"{string.Join(" / ", extra)} 不适用于从零的模型");
        var needRoles = Spec.MonsterModel.ScratchRequiredRoles.Where(r => !model.Roles.ContainsKey(r)).ToList();
        if (Spec.MonsterModel.DeadDieTypes.Contains(row.DieType.Value) && !model.Roles.ContainsKey("dead")) needRoles.Add("dead");
        if (needRoles.Count > 0) throw Bad($"{path}.bundle.roles", $"缺角色 {string.Join(" / ", needRoles)}（body 是本体；死亡方式 1 / 2 要实例化 dead）");
    }

    static bool HasBody(MonsterBody b, string key) => key switch
    {
        "physx" => b.Physx != null,
        "navmesh" => b.NavMesh != null,
        "jump" => b.Jump != null,
        "thump" => b.Thump != null,
        "dodge" => b.Dodge != null,
        "fixed_top_height" => b.FixedTopHeight != null,
        _ => throw new ArgumentException($"Spec.MonsterModel 里有加载器不认识的 body 键 '{key}'")
    };

    static bool HasClient(MonsterRowSpec r, string key) => key switch
    {
        "die_type" => r.DieType != null,
        "delay_die" => r.DelayDie != null,
        "delay_destroy" => r.DelayDestroy != null,
        "model_metal" => r.ModelMetal != null,
        "disappear_effect_pos" => r.DisappearEffectPos != null,
        "ragdoll" => r.ClearRagdoll,
        _ => throw new ArgumentException($"Spec.MonsterModel 里有加载器不认识的 client 键 '{key}'")
    };

    /// <summary>从零模型某个角色的资源路径：Res/Characters/Monsters/Common/&lt;模型号&gt;/&lt;模型号&gt;&lt;后缀&gt;（mod 自己的模型号，不在游戏的任何资源包里）。</summary>
    public static string ScratchPath(int shape, string role) => $"{Spec.MonsterModel.ScratchRoot}/{shape}/{shape}{Spec.MonsterModel.Roles[role]}";

    /// <summary>游戏请求的路径是不是这个模型号的从零模型的资源；是则给出角色，否则 null。规范化同英雄（ModelPaths.NormalizeRequest：大小写、.prefab、Assets/）。</summary>
    public static string RoleOf(string path, int shape)
    {
        var p = ModelPaths.NormalizeRequest(path);
        if (p == null) return null;
        var root = $"{Spec.MonsterModel.ScratchRoot}/{shape}/{shape}";
        if (!p.StartsWith(root, StringComparison.OrdinalIgnoreCase)) return null;
        var rest = p.Substring(root.Length);
        foreach (var kv in Spec.MonsterModel.Roles)
            if (string.Equals(rest, kv.Value, StringComparison.OrdinalIgnoreCase)) return kv.Key;
        return null;
    }

    /// <summary>
    ///     从零模型的 modeldata 行（不克隆任何原版行）里声明之外的字段：预制体路径按角色（没给的写空串），其余取下面的常量。
    ///     半径 / 高 / 头顶高度 / 跳跃时间 / 死亡方式 / 命中材质随后由 Plan（body / client）写上，与写了 motion 的那条路同一段代码。
    /// </summary>
    public static Dictionary<string, string> ScratchPaths(int shape, IReadOnlyDictionary<string, string> roles)
    {
        var paths = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var field in ModelPaths.PathFields) paths[field] = "";        // TeamModelFile / HandModelFile / HandSkinModelFile：原版怪物 189 / 191 / 191 行为空
        foreach (var kv in Spec.MonsterModel.RoleFields)
            if (roles.ContainsKey(kv.Key)) paths[kv.Value] = ScratchPath(shape, kv.Key);
        return paths;
    }

    // 本体音效、出生 / 行走 / 消散特效：一律置空（依据都是原版怪物里有同样配置的行，与读到它们的客户端代码）
    //   DisappearSound / MovementSound = ""：原版 191 行怪物里 32 / 38 行为空（OCMonsterSound.DeadView 0x1818188f0 为空跳过）；
    //   SoundEffectInfo[0] 的 ModelJumpUp / ModelJumpDown = ""：178 行为空；Hero* 四项原版是 null 或 ""，这里写 ""；键 0 必须有（按 0 号取）。
    //   BornEffectID / WalkEffectID / DisappearEffectID = 0：75 / 176 / 15 行为 0；AddDisappearEffect 0x181903e04 遇 0 直接返回（DisappearEffectTime 不读，写 0）；
    //   ModelData.PreCreateModelAndEffect 0x1809f8390 把特效号换成路径后 PreloadByPath，空路径跳过（0x1809f8810 IsNullOrEmpty）。
    public const int ScratchEffectId = 0;
    public const string ScratchSound = "";
    // 声明之外、确认不了读者的字段取原版怪物的多数值（实机待核）：
    //   AdsorbRange 1：BoltBehavior.CBehaviorArg.Bev_GetAdsorbRange 0x1824894b0 -> CartoonAction141800.Active 0x18301fab0 把状态 33335 的 bubble 特效缩放乘上它
    //     （1 = 原尺寸，0 = 看不见），SkillBolt.CArgBase.GetAdsorbRange 0x181313050 同值；原版 156 / 191 行为 1。其它读者没逐个排查。
    //   RagdollTime 2：旧版 IDA 库里没找到读者（OCRagdoll*、InitRagdollCom、BeKillView 都不读它）；原版 176 / 191 行为 2，三种死亡方式都有。
    //   Showable 1：没找到读者；原版 189 / 191 行为 1。IconID / BornBehaviorID 0：原版怪物全是 0。
    public const int ScratchAdsorbRange = 1, ScratchRagdollTime = 2, ScratchShowable = 1, ScratchIconId = 0, ScratchBornBehaviorId = 0;

    static void CheckKeys(JsonElement o, string[] known, string path)
    {
        if (o.ValueKind != JsonValueKind.Object) throw Bad(path, $"必须是对象（键：{string.Join(" / ", known)}）");
        foreach (var p in o.EnumerateObject())
            if (Array.IndexOf(known, p.Name) < 0)
                throw Bad(path, $"有不认识的键 '{p.Name}'（可用：{string.Join(" / ", known)}）");
    }

    static double Num(JsonElement v, string path, string limit)
    {
        var (lo, hi) = Spec.MonsterModel.Limits[limit];
        if (v.ValueKind != JsonValueKind.Number) throw Bad(path, $"必须是数（{lo}–{hi}）");
        var d = v.GetDouble();
        if (double.IsNaN(d) || d < lo || d > hi) throw Bad(path, $"必须在 {lo}–{hi} 之间，实际为 {d}");
        return d;
    }

    static int Int(JsonElement v, string path)
    {
        if (v.ValueKind != JsonValueKind.Number || !v.TryGetInt32(out var i)) throw Bad(path, "必须是整数");
        return i;
    }

    static int IntIn(JsonElement v, string path, string limit)
    {
        var i = Int(v, path);
        var (lo, hi) = Spec.MonsterModel.Limits[limit];
        if (i < lo || i > hi) throw Bad(path, $"必须在 {lo}–{hi} 之间，实际为 {i}");
        return i;
    }

    static double[] Pair(JsonElement v, string path, string first, string second)
    {
        if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() != 2) throw Bad(path, "必须是两个数");
        return new[] { Num(v[0], $"{path}[0]", first), Num(v[1], $"{path}[1]", second) };
    }

    static int[] Frames(JsonElement v, string path)
    {
        if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() != 3) throw Bad(path, "必须是三个整数（0.01 秒）");
        return new[] { IntIn(v[0], $"{path}[0]", "frames"), IntIn(v[1], $"{path}[1]", "frames"), IntIn(v[2], $"{path}[2]", "frames") };
    }

    static InvalidDataException Bad(string path, string what) => new($"client.json {path} {what}");
}
