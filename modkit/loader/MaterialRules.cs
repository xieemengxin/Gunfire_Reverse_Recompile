// mod 模型材质换成游戏 shader 时的规则与声明（纯数据 / 纯逻辑，不引用 Unity / 游戏类型，loader.tests 直接编译）。
//
// 规则只有一份：modkit/sdk/gfmod_sdk/data/material_rules.json（加载器与 loader.tests 都把它编成 EmbeddedResource "material_rules.json"；
// SDK 与离线核对直接读文件；Unity 构建入口 GFModMaterials.cs 的同义表 / 贴图槽关键字由测试核对同值）。
// 声明来自模型目录（英雄 model.json 的包条目；武器 / 怪物 model.json 的 bundle），SDK 校验后写进 client.json：
//   "outline_width": 0.004 | {"hand": 0.004, "teammate": 0.015}
//   "material_props": {"*": {"_EnableShield": 0}, "<材质名>": {"_Glossiness": 0.3, "_Color": [1,1,1,1], "keywords": {"_EMISSION": true}, "render": "cutout"}}
//   "effect_textures": "game" | "keep"
//   "normalize": {"shield_off": true}
// 执行在 ModMaterials（Unity 一侧）。依据见 modkit/docs/character_shader_interface.md。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace GFMod.Loader;

public sealed class MaterialRules
{
    public sealed class GameShaderInfo
    {
        public string Bundle, Asset;
        public HashSet<string> Keywords = new(StringComparer.Ordinal);
        public Dictionary<string, string> Properties = new(StringComparer.Ordinal);   // 属性名 -> Float / Range / Color / Vector / Texture（游戏 shader 表照抄）
        public List<HashSet<string>> Variants = new();                                // 编进前向 pass 的材质关键字组合
    }

    public sealed class Move
    {
        public string From, To;
        public bool Texture;
    }

    /// <summary>一种渲染模式要写的属性（_Surface / _SrcBlend / …）、渲染队列（-1 = 用 shader 的）与要开的关键字。</summary>
    public sealed class ModeSettings
    {
        public Dictionary<string, float> Floats = new(StringComparer.Ordinal);
        public int Queue = -1;
        public string Keyword;
    }

    public Dictionary<string, GameShaderInfo> Shaders = new(StringComparer.Ordinal);
    public List<Move> Moves = new();
    public Dictionary<string, string> SlotKeywords = new(StringComparer.Ordinal);
    public Dictionary<string, string> EffectTextures = new(StringComparer.Ordinal);   // 属性 -> 游戏资源路径
    public HashSet<string> CutoutKeywords = new(StringComparer.Ordinal), TransparentKeywords = new(StringComparer.Ordinal);
    public int CutoutQueueMin = 2450, CutoutQueueMax = 2999, TransparentQueue = 3000;
    public List<string> CutoutNames = new();
    public Dictionary<string, ModeSettings> Modes = new(StringComparer.Ordinal);       // transparent / transparent_cutout / alphatest / opaque
    public float HandOutline = 0.004f;
    public string DefaultEffectTextures = "game";
    public bool DefaultShieldOff = true;
    // 编进去的关键字组合（variant_rules）
    public HashSet<string> VariantKeywords = new(StringComparer.Ordinal), VariantNeverAdd = new(StringComparer.Ordinal), VariantKeep = new(StringComparer.Ordinal);
    public Dictionary<string, string[]> VariantNeedsTexture = new(StringComparer.Ordinal);
    public Dictionary<string, MaterialProps> VariantOnAdd = new(StringComparer.Ordinal);
    // 着色法线通道（shading_normal）：shader -> tangent / color
    public Dictionary<string, string> ShadingChannels = new(StringComparer.Ordinal);
    public float ShadingKeepCos = 0.5f;
    public string DefaultShadingNormals = "auto";
    public bool DefaultPbr = true;
    public string DefaultLighting = "vanilla";
    public string DefaultLightProbes = "off";
    public HashSet<string> ProbeSkipOwners = new(StringComparer.Ordinal);
    public Dictionary<string, float> LightingVanillaFloats = new(StringComparer.Ordinal);
    public List<string> LightingVanillaKeywords = new();
    public HashSet<string> LightingVanillaOwners = new(StringComparer.Ordinal);
    // 角色 shader 的打包贴图（packed_map）
    public HashSet<string> PackedShaders = new(StringComparer.Ordinal);
    public string PackedSlot = "_OcclusionMap", PackedMirror = "_MetallicGlossMap", EmissionKeyword = "_EMISSION";
    public List<string> PackedKeywords = new();
    public string GlossScale = "_GlossMapScale", OcclusionStrength = "_OcclusionStrength";
    // 材质预设
    public Dictionary<string, Dictionary<string, float>> Profiles = new(StringComparer.Ordinal);
    public List<(string Profile, string[] Names)> ProfileNames = new();

    static MaterialRules @default;

    /// <summary>编进程序集的那一份（EmbeddedResource material_rules.json）。</summary>
    public static MaterialRules Default
    {
        get
        {
            if (@default != null) return @default;
            using var s = typeof(MaterialRules).Assembly.GetManifestResourceStream("material_rules.json")
                          ?? throw new InvalidOperationException("material_rules.json 没有编进程序集");
            using var r = new StreamReader(s);
            return @default = Parse(r.ReadToEnd());
        }
    }

    public static MaterialRules Parse(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;
        var rules = new MaterialRules();
        foreach (var kv in root.GetProperty("shaders").EnumerateObject())
        {
            var info = new GameShaderInfo { Bundle = kv.Value.GetProperty("bundle").GetString(), Asset = kv.Value.GetProperty("asset").GetString() };
            foreach (var k in kv.Value.GetProperty("keywords").EnumerateArray()) info.Keywords.Add(k.GetString());
            if (kv.Value.TryGetProperty("variants", out var vars))
                foreach (var v in vars.EnumerateArray())
                    info.Variants.Add(new HashSet<string>(v.EnumerateArray().Select(x => x.GetString()), StringComparer.Ordinal));
            if (kv.Value.TryGetProperty("properties", out var props))
                foreach (var p in props.EnumerateObject()) info.Properties[p.Name] = p.Value.GetString();
            rules.Shaders[kv.Name] = info;
        }

        foreach (var m in root.GetProperty("property_moves").EnumerateArray())
            rules.Moves.Add(new Move { From = m.GetProperty("from").GetString(), To = m.GetProperty("to").GetString(), Texture = m.GetProperty("texture").GetBoolean() });
        foreach (var kv in root.GetProperty("slot_keywords").EnumerateObject()) rules.SlotKeywords[kv.Name] = kv.Value.GetString();
        foreach (var kv in root.GetProperty("effect_textures").EnumerateObject()) rules.EffectTextures[kv.Name] = kv.Value.GetString();
        var rm = root.GetProperty("render_modes");
        foreach (var k in rm.GetProperty("cutout_keywords").EnumerateArray()) rules.CutoutKeywords.Add(k.GetString());
        foreach (var k in rm.GetProperty("transparent_keywords").EnumerateArray()) rules.TransparentKeywords.Add(k.GetString());
        var cq = rm.GetProperty("cutout_queue");
        rules.CutoutQueueMin = cq[0].GetInt32();
        rules.CutoutQueueMax = cq[1].GetInt32();
        rules.TransparentQueue = rm.GetProperty("transparent_queue").GetInt32();
        foreach (var k in rm.GetProperty("cutout_names").EnumerateArray()) rules.CutoutNames.Add(k.GetString());
        foreach (var mode in new[] { "transparent", "transparent_cutout", "alphatest", "opaque" })
        {
            var ms = new ModeSettings();
            foreach (var kv in rm.GetProperty(mode).EnumerateObject())
                if (kv.Name == "queue") ms.Queue = kv.Value.GetInt32();
                else if (kv.Name == "keyword") ms.Keyword = kv.Value.GetString();
                else ms.Floats[kv.Name] = (float)kv.Value.GetDouble();
            rules.Modes[mode] = ms;
        }

        var d = root.GetProperty("defaults");
        rules.HandOutline = (float)d.GetProperty("hand_outline_width").GetDouble();
        rules.DefaultEffectTextures = d.GetProperty("effect_textures").GetString();
        rules.DefaultShieldOff = d.GetProperty("shield_off").GetBoolean();
        var vr = root.GetProperty("variant_rules");
        foreach (var k in vr.GetProperty("keywords").EnumerateArray()) rules.VariantKeywords.Add(k.GetString());
        foreach (var k in vr.GetProperty("never_add").EnumerateArray()) rules.VariantNeverAdd.Add(k.GetString());
        foreach (var k in vr.GetProperty("keep").EnumerateArray()) rules.VariantKeep.Add(k.GetString());
        foreach (var kv in vr.GetProperty("needs_texture").EnumerateObject())
            rules.VariantNeedsTexture[kv.Name] = kv.Value.EnumerateArray().Select(x => x.GetString()).ToArray();
        foreach (var kv in vr.GetProperty("on_add").EnumerateObject())
            rules.VariantOnAdd[kv.Name] = MaterialProps.Read(kv.Value);
        var sn = root.GetProperty("shading_normal");
        foreach (var kv in sn.GetProperty("channels").EnumerateObject()) rules.ShadingChannels[kv.Name] = kv.Value.GetString();
        rules.ShadingKeepCos = (float)sn.GetProperty("keep_if_mean_cos_above").GetDouble();
        rules.DefaultShadingNormals = d.GetProperty("shading_normals").GetString();
        rules.DefaultPbr = d.GetProperty("pbr_defaults").GetBoolean();
        rules.DefaultLighting = d.GetProperty("lighting").GetString();
        rules.DefaultLightProbes = d.GetProperty("light_probes").GetString();
        foreach (var k in root.GetProperty("renderer_vanilla").GetProperty("skip_owners").EnumerateArray()) rules.ProbeSkipOwners.Add(k.GetString());
        var lv = root.GetProperty("lighting_vanilla");
        foreach (var kv in lv.GetProperty("floats").EnumerateObject()) rules.LightingVanillaFloats[kv.Name] = (float)kv.Value.GetDouble();
        foreach (var k in lv.GetProperty("keywords_on").EnumerateArray()) rules.LightingVanillaKeywords.Add(k.GetString());
        foreach (var k in lv.GetProperty("owners").EnumerateArray()) rules.LightingVanillaOwners.Add(k.GetString());
        var pm = root.GetProperty("packed_map");
        foreach (var k in pm.GetProperty("shaders").EnumerateArray()) rules.PackedShaders.Add(k.GetString());
        rules.PackedSlot = pm.GetProperty("slot").GetString();
        rules.PackedMirror = pm.GetProperty("mirror_slot").GetString();
        foreach (var k in pm.GetProperty("keywords").EnumerateArray()) rules.PackedKeywords.Add(k.GetString());
        rules.EmissionKeyword = pm.GetProperty("emission_keyword").GetString();
        rules.GlossScale = pm.GetProperty("gloss_scale").GetString();
        rules.OcclusionStrength = pm.GetProperty("occlusion_strength").GetString();
        var pr = root.GetProperty("profiles");
        foreach (var kv in pr.EnumerateObject())
        {
            if (kv.Name == "basis" || kv.Name == "names_order") continue;
            if (kv.Name == "names")
            {
                foreach (var n in kv.Value.EnumerateObject())
                    rules.ProfileNames.Add((n.Name, n.Value.EnumerateArray().Select(x => x.GetString()).ToArray()));
                continue;
            }

            var vals = new Dictionary<string, float>(StringComparer.Ordinal);
            foreach (var v in kv.Value.EnumerateObject()) vals[v.Name] = (float)v.Value.GetDouble();
            rules.Profiles[kv.Name] = vals;
        }

        return rules;
    }

    // ---------------------------------------------------------------- 同义属性搬运

    /// <summary>
    ///     某条搬运该不该做：源 shader 有源属性、且（源 shader 没有目标属性，或目标贴图是空的）；目标已经由前面的同义属性填过的不再覆盖。
    /// </summary>
    public static bool ShouldMove(bool hasFrom, bool hasTo, bool toEmpty, bool done) => hasFrom && !done && (!hasTo || toEmpty);

    /// <summary>
    ///     接了贴图的槽要开的关键字（游戏材质面板同一规则）：slots 是有贴图的槽，只开目标 shader 编进去了的关键字
    ///     （不认识的目标 shader 不过滤）。
    /// </summary>
    public List<string> KeywordsForSlots(IEnumerable<string> slots, string targetShader)
    {
        Shaders.TryGetValue(targetShader ?? "", out var info);
        var outList = new List<string>();
        var packed = IsPacked(targetShader);
        foreach (var slot in slots)
        {
            // 角色 shader：金属光泽 / 遮蔽 / 自发光的关键字由打包贴图规则决定（PlanPacked），_EmissionMap 不被采样，不能按槽开 _EMISSION
            if (packed && (slot == PackedSlot || slot == PackedMirror || slot == "_SpecGlossMap" || slot == "_EmissionMap")) continue;
            if (SlotKeywords.TryGetValue(slot, out var kw) && !outList.Contains(kw) && (info == null || info.Keywords.Contains(kw)))
                outList.Add(kw);
        }
        return outList;
    }

    // ---------------------------------------------------------------- 角色 shader 的打包贴图

    public bool IsPacked(string targetShader) => targetShader != null && PackedShaders.Contains(targetShader);

    /// <summary>打包贴图的处理计划（角色 shader）。</summary>
    public sealed class PackedPlan
    {
        public bool MirrorToPacked;        // 只有 _MetallicGlossMap（Standard / URP 的 R 金属、A 光滑）：接到 _OcclusionMap 上
        public bool ZeroOcclusion;         // 那张图的 G 不是遮蔽：_OcclusionStrength 写 0
        public bool KeywordsOn;            // 开 _METALLICSPECGLOSSMAP + _OCCLUSIONMAP（编进去的变体里两者总是一起）
        public bool EmissionOff;           // 开着 _EMISSION 却没有作者的打包贴图：B 遮罩取白贴图（整个模型自发光）或 _MetallicGlossMap 的 B（不是遮罩），关掉
        public bool UseFloats;             // 没有打包贴图：金属度 / 光滑度走浮点（_Metallic / _Glossiness）
    }

    /// <summary>
    ///     角色 shader 的打包贴图：前向 pass 只采样 _OcclusionMap（R 金属、G 遮蔽、B 自发光遮罩、A 光滑），_MetallicGlossMap / _EmissionMap 不采样。
    ///     hasPacked：_OcclusionMap 有贴图；hasMetalGloss：_MetallicGlossMap 有贴图；emissionOn：材质开着 _EMISSION。
    /// </summary>
    public static PackedPlan PlanPacked(bool hasPacked, bool hasMetalGloss, bool emissionOn)
    {
        var p = new PackedPlan();
        // 自发光遮罩只认作者给的打包贴图：没有打包贴图（B 取白贴图）或借来的 _MetallicGlossMap（B 不是遮罩）时开着的 _EMISSION 都关掉
        p.EmissionOff = emissionOn && !hasPacked;
        if (!hasPacked && hasMetalGloss) { p.MirrorToPacked = true; p.ZeroOcclusion = true; hasPacked = true; }
        p.KeywordsOn = hasPacked;
        p.UseFloats = !hasPacked;
        return p;
    }

    /// <summary>材质预设：写了的（skin / cloth / metal / glossy / default）> auto 按材质名猜 > default。返回 (预设名, 金属度 / 光滑度)。</summary>
    public (string Name, Dictionary<string, float> Values) ProfileFor(string materialName, string declared)
    {
        if (declared != null && declared != "auto" && Profiles.TryGetValue(declared, out var v)) return (declared, v);
        var n = BaseName(materialName).ToLowerInvariant();
        foreach (var (profile, names) in ProfileNames)
            if (names.Any(x => n.Contains(x)) && Profiles.TryGetValue(profile, out var pv)) return (profile, pv);
        return ("default", Profiles["default"]);
    }

    // ---------------------------------------------------------------- 编进去的关键字组合

    /// <summary>
    ///     材质关键字补齐到目标 shader 编进前向 pass 的组合（variant_rules）。enabled：材质现在开着的关键字；hasTexture(槽)：这个槽接了贴图；
    ///     declared：作者在 material_props 里写了开 / 关的关键字（不改它们）。优先只加（加得最少、按表的顺序），加不了再去掉（去得最少，保留 declared 开着的与 keep）。
    ///     返回 null：没有这个 shader 的组合表，或已经是编进去的组合；否则 (要开的, 要关的)，两者都空表示找不到可用的组合（只记提示）。
    /// </summary>
    public (List<string> Add, List<string> Remove)? SnapVariant(string shader, ICollection<string> enabled, Func<string, bool> hasTexture,
                                                                IDictionary<string, bool> declared)
    {
        if (shader == null || !Shaders.TryGetValue(shader, out var info) || info.Variants.Count == 0) return null;
        var cur = new HashSet<string>(enabled.Where(VariantKeywords.Contains), StringComparer.Ordinal);
        if (info.Variants.Any(v => v.SetEquals(cur))) return null;
        bool CanAdd(string k) =>
            !VariantNeverAdd.Contains(k) && !(declared != null && declared.TryGetValue(k, out var on) && !on) &&
            (!VariantNeedsTexture.TryGetValue(k, out var slots) || slots.Any(hasTexture));
        List<string> best = null;
        foreach (var v in info.Variants)
        {
            if (!cur.IsSubsetOf(v)) continue;
            var add = v.Where(k => !cur.Contains(k)).OrderBy(k => k, StringComparer.Ordinal).ToList();
            if (add.All(CanAdd) && (best == null || add.Count < best.Count)) best = add;
        }

        if (best != null) return (best, new List<string>());
        List<string> drop = null;
        foreach (var v in info.Variants)
        {
            if (!v.IsSubsetOf(cur)) continue;
            var rem = cur.Where(k => !v.Contains(k)).OrderBy(k => k, StringComparer.Ordinal).ToList();
            if (rem.Any(k => VariantKeep.Contains(k) || (declared != null && declared.TryGetValue(k, out var on) && on))) continue;
            if (drop == null || rem.Count < drop.Count) drop = rem;
        }

        return drop != null ? (new List<string>(), drop) : (new List<string>(), new List<string>());
    }

    // ---------------------------------------------------------------- 渲染模式

    public enum Mode { Unknown, Opaque, Cutout, Transparent }

    /// <summary>
    ///     源材质的渲染模式：关键字（Standard 的 _ALPHATEST_ON / _ALPHABLEND_ON / _ALPHAPREMULTIPLY_ON，URP 的 _SURFACE_TYPE_TRANSPARENT）>
    ///     换上游戏 shader 后读得到的 _Surface / _AlphaClip（替身与 URP Lit 同名）> 渲染队列（AlphaTest 2450–2999、Transparent ≥ 3000）。
    ///     都没有给 Unknown（按不透明处理，不改）。
    /// </summary>
    public Mode Detect(IEnumerable<string> keywords, int renderQueue, float? surface, float? alphaClip)
    {
        var kws = new HashSet<string>(keywords ?? Array.Empty<string>(), StringComparer.Ordinal);
        if (kws.Overlaps(TransparentKeywords)) return Mode.Transparent;
        if (kws.Overlaps(CutoutKeywords)) return Mode.Cutout;
        if (surface is > 0.5f) return Mode.Transparent;
        if (alphaClip is > 0.5f) return Mode.Cutout;
        if (renderQueue >= TransparentQueue) return Mode.Transparent;
        if (renderQueue >= CutoutQueueMin && renderQueue <= CutoutQueueMax) return Mode.Cutout;
        return renderQueue > 0 ? Mode.Opaque : Mode.Unknown;
    }

    /// <summary>材质名像裁剪类（头发、睫毛…）而又没检测出裁剪模式：只用来提示作者在 material_props 里写 "render": "cutout"，不自动改。</summary>
    public bool LooksCutout(string materialName)
    {
        var n = (materialName ?? "").ToLowerInvariant();
        return CutoutNames.Any(x => n.Contains(x));
    }

    /// <summary>
    ///     把一种模式落到目标 shader 上：裁剪在有 _ALPHATEST_ON 变体的 shader（M1/Scene）上用 alpha test；角色 shader 没有这个变体，
    ///     裁剪退成半透明（写深度，transparent_cutout），并给出警告。返回 (用哪组设置, 警告或 null)；不透明 / 未知返回 (null, null)。
    /// </summary>
    public (string Settings, string Warning) Plan(Mode mode, string targetShader)
    {
        Shaders.TryGetValue(targetShader ?? "", out var info);
        switch (mode)
        {
            case Mode.Transparent: return ("transparent", null);
            case Mode.Cutout:
                if (info != null && info.Keywords.Contains(Modes["alphatest"].Keyword)) return ("alphatest", null);
                return ("transparent_cutout", $"{targetShader} 没有 alpha test 变体，裁剪按半透明画（写深度）：发片交叠处可能有排序瑕疵；要硬裁剪请注册 mod 自带 shader");
            case Mode.Opaque: return ("opaque", null);
            default: return (null, null);
        }
    }

    public static Mode ParseRender(string s) => s switch
    {
        "opaque" => Mode.Opaque,
        "cutout" => Mode.Cutout,
        "transparent" => Mode.Transparent,
        _ => Mode.Unknown
    };

    /// <summary>材质名去掉实例化后缀（" (Instance)"、加载器克隆的 " (GFMod <角色>)"）。</summary>
    public static string BaseName(string materialName)
    {
        var name = materialName ?? "";
        const string inst = " (Instance)";
        while (name.EndsWith(inst, StringComparison.Ordinal)) name = name.Substring(0, name.Length - inst.Length);
        var at = name.IndexOf(" (GFMod ", StringComparison.Ordinal);
        return at >= 0 ? name.Substring(0, at) : name;
    }
}

/// <summary>material_props 里一个材质（或 "*"）的覆盖：数值、颜色 / 向量、关键字开关、渲染模式。</summary>
public sealed class MaterialProps
{
    public Dictionary<string, float> Floats = new(StringComparer.Ordinal);
    public Dictionary<string, float[]> Vectors = new(StringComparer.Ordinal);
    public Dictionary<string, bool> Keywords = new(StringComparer.Ordinal);
    public string Render;                                         // opaque / cutout / transparent；null 表示不改
    public string Profile;                                        // auto / default / skin / cloth / metal / glossy；null = auto

    public bool Empty => Floats.Count == 0 && Vectors.Count == 0 && Keywords.Count == 0 && Render == null && Profile == null;

    /// <summary>b 覆盖 a（同名的以 b 为准）。</summary>
    public static MaterialProps Merge(MaterialProps a, MaterialProps b)
    {
        var m = new MaterialProps();
        foreach (var src in new[] { a, b })
        {
            if (src == null) continue;
            foreach (var kv in src.Floats) m.Floats[kv.Key] = kv.Value;
            foreach (var kv in src.Vectors) m.Vectors[kv.Key] = kv.Value;
            foreach (var kv in src.Keywords) m.Keywords[kv.Key] = kv.Value;
            if (src.Render != null) m.Render = src.Render;
            if (src.Profile != null) m.Profile = src.Profile;
        }

        return m;
    }

    public static MaterialProps Read(JsonElement e)
    {
        var p = new MaterialProps();
        foreach (var kv in e.EnumerateObject())
            if (kv.Name == "keywords" && kv.Value.ValueKind == JsonValueKind.Object)
                foreach (var k in kv.Value.EnumerateObject()) p.Keywords[k.Name] = k.Value.ValueKind == JsonValueKind.True;
            else if (kv.Name == "render" && kv.Value.ValueKind == JsonValueKind.String) p.Render = kv.Value.GetString();
            else if (kv.Name == "profile" && kv.Value.ValueKind == JsonValueKind.String) p.Profile = kv.Value.GetString();
            else if (kv.Value.ValueKind == JsonValueKind.Number) p.Floats[kv.Name] = (float)kv.Value.GetDouble();
            else if (kv.Value.ValueKind == JsonValueKind.Array) p.Vectors[kv.Name] = kv.Value.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray();
        return p;
    }

    public override string ToString()
    {
        var parts = new List<string>();
        parts.AddRange(Floats.OrderBy(k => k.Key, StringComparer.Ordinal).Select(kv => $"{kv.Key}={kv.Value:0.###}"));
        parts.AddRange(Vectors.OrderBy(k => k.Key, StringComparer.Ordinal).Select(kv => $"{kv.Key}=({string.Join(",", kv.Value.Select(x => x.ToString("0.###")))})"));
        parts.AddRange(Keywords.OrderBy(k => k.Key, StringComparer.Ordinal).Select(kv => (kv.Value ? "+" : "-") + kv.Key));
        if (Render != null) parts.Add("render=" + Render);
        if (Profile != null) parts.Add("profile=" + Profile);
        return string.Join(",", parts);
    }
}

/// <summary>一个资源包（英雄的包条目 / 武器、怪物的 bundle）的材质声明。缺省（什么都不写）= 现状：技能手描边 0.004、贴图槽搬运、补效果贴图、关掉常开护盾。</summary>
public sealed class MaterialDecl
{
    public float? OutlineAll;                                                     // outline_width 写成一个数
    public Dictionary<string, float> OutlineByRole = new(StringComparer.Ordinal); // outline_width 写成 {角色: 数}
    public Dictionary<string, MaterialProps> Props = new(StringComparer.Ordinal); // "*" 或材质名 -> 覆盖
    public string EffectTextures;                                                  // game / keep；null = 规则缺省
    public bool? ShieldOff;                                                        // normalize.shield_off；null = 规则缺省
    public bool? Pbr;                                                              // normalize.pbr_defaults；null = 规则缺省（true）
    public string Lighting;                                                        // normalize.lighting：vanilla / keep；null = 规则缺省（英雄 vanilla，其余 keep）
    public string LightProbes;                                                     // normalize.light_probes：off / keep；null = 规则缺省（off，同原版）
    public string ShadingNormals;                                                  // normalize.shading_normals：auto / keep；null = 规则缺省（auto）

    public static readonly MaterialDecl Empty = new();

    public static MaterialDecl Read(JsonElement b)
    {
        var d = new MaterialDecl();
        if (b.ValueKind != JsonValueKind.Object) return d;
        if (b.TryGetProperty("outline_width", out var ow))
        {
            if (ow.ValueKind == JsonValueKind.Number) d.OutlineAll = (float)ow.GetDouble();
            else if (ow.ValueKind == JsonValueKind.Object)
                foreach (var kv in ow.EnumerateObject())
                    if (kv.Value.ValueKind == JsonValueKind.Number) d.OutlineByRole[kv.Name] = (float)kv.Value.GetDouble();
        }

        if (b.TryGetProperty("material_props", out var mp) && mp.ValueKind == JsonValueKind.Object)
            foreach (var kv in mp.EnumerateObject())
                if (kv.Value.ValueKind == JsonValueKind.Object) d.Props[kv.Name] = MaterialProps.Read(kv.Value);
        if (b.TryGetProperty("effect_textures", out var et) && et.ValueKind == JsonValueKind.String) d.EffectTextures = et.GetString();
        if (b.TryGetProperty("normalize", out var nz) && nz.ValueKind == JsonValueKind.Object)
        {
            if (nz.TryGetProperty("shield_off", out var so) && (so.ValueKind == JsonValueKind.True || so.ValueKind == JsonValueKind.False))
                d.ShieldOff = so.ValueKind == JsonValueKind.True;
            if (nz.TryGetProperty("pbr_defaults", out var pb) && (pb.ValueKind == JsonValueKind.True || pb.ValueKind == JsonValueKind.False))
                d.Pbr = pb.ValueKind == JsonValueKind.True;
            if (nz.TryGetProperty("lighting", out var lt) && lt.ValueKind == JsonValueKind.String) d.Lighting = lt.GetString();
            if (nz.TryGetProperty("light_probes", out var lp) && lp.ValueKind == JsonValueKind.String) d.LightProbes = lp.GetString();
            if (nz.TryGetProperty("shading_normals", out var sn) && sn.ValueKind == JsonValueKind.String) d.ShadingNormals = sn.GetString();
        }

        return d;
    }

    /// <summary>某个角色（英雄：hand / teammate / …；武器 / 怪物：模板预制体名）的描边：按角色写的 > 一个数 > 技能手取原版第一人称值 > null（不动材质上的值）。</summary>
    public float? OutlineFor(string role, MaterialRules rules)
    {
        if (role != null && OutlineByRole.TryGetValue(role, out var v)) return v;
        if (OutlineAll != null) return OutlineAll;
        return role == "hand" ? rules.HandOutline : null;
    }

    /// <summary>
    ///     这个角色要不要用克隆的材质：同一个包里还有别的角色、且它们的按角色取值（描边）与这个角色不同。克隆后只改克隆，共享材质保持原样，
    ///     这样技能手的 0.004 不会写进同一个包里队友 / 展示模型的材质（远端客户端不加载技能手，两端才看到一样的东西）。
    /// </summary>
    public bool NeedsClone(string role, IEnumerable<string> rolesInBundle, MaterialRules rules)
    {
        var mine = OutlineFor(role, rules);
        foreach (var other in rolesInBundle ?? Array.Empty<string>())
            if (other != role && OutlineFor(other, rules) != mine) return true;
        return false;
    }

    /// <summary>某个材质的覆盖："*" 先、同名的后（同一个键以材质名的为准）。没有返回 null。</summary>
    public MaterialProps PropsFor(string materialName)
    {
        Props.TryGetValue("*", out var all);
        Props.TryGetValue(MaterialRules.BaseName(materialName), out var own);
        if (all == null && own == null) return null;
        return MaterialProps.Merge(all, own);
    }

    public bool UseGameEffectTextures(MaterialRules rules) => (EffectTextures ?? rules.DefaultEffectTextures) != "keep";

    public bool ShieldOffFor(MaterialRules rules) => ShieldOff ?? rules.DefaultShieldOff;

    public bool PbrDefaultsFor(MaterialRules rules) => Pbr ?? rules.DefaultPbr;

    /// <summary>光照档位取原版：写了 vanilla 的任何资源；没写时按规则缺省，只对 lighting_vanilla.owners（英雄）生效——依据是英雄身体材质的普查。</summary>
    public bool VanillaLighting(MaterialRules rules, string owner)
    {
        if (Lighting != null) return Lighting == "vanilla";
        var kind = owner == null ? "" : owner.Split(':')[0];
        return rules.DefaultLighting == "vanilla" && rules.LightingVanillaOwners.Contains(kind);
    }

    /// <summary>着色法线写进 shader 读的通道（M1/Character 的切线、TempCharacter 的顶点色）：缺省 auto，keep 不动。</summary>
    public bool ShadingNormalsAuto(MaterialRules rules) => (ShadingNormals ?? rules.DefaultShadingNormals) == "auto";

    /// <summary>渲染器关光照探针（同原版）：owner 是 hero:540 这样的；地图（场景物件）不动。</summary>
    public bool LightProbesOff(MaterialRules rules, string owner)
    {
        var kind = owner == null ? "" : owner.Split(':')[0];
        return !rules.ProbeSkipOwners.Contains(kind) && (LightProbes ?? rules.DefaultLightProbes) == "off";
    }

    /// <summary>作者在 material_props 里给这个材质写了这个属性（"*" 或同名）：缺省规范化不碰它。</summary>
    public bool Declares(string materialName, string prop)
    {
        var p = PropsFor(materialName);
        return p != null && (p.Floats.ContainsKey(prop) || p.Vectors.ContainsKey(prop) || p.Keywords.ContainsKey(prop));
    }
}

/// <summary>
///     一个预制体副本的材质处理状态：有 shader 没取到（missing）时标成待修，之后每次取用这个副本时重试（两次之间至少隔 RetryGap 秒），
///     全部取到就转成完成。纯逻辑，loader.tests 测。
/// </summary>
public sealed class MaterialFixState
{
    public const double RetryGap = 1.0;
    public bool Pending { get; private set; }
    public int Attempts { get; private set; }
    public double LastTry { get; private set; } = double.NegativeInfinity;

    public void Record(int missing, double now)
    {
        Attempts++;
        LastTry = now;
        Pending = missing > 0;
    }

    public bool ShouldRetry(double now) => Pending && now - LastTry >= RetryGap;
}

/// <summary>
///     武器 / 怪物 model.json 的 bundle 里的材质部分（client.json model.bundle）：目标 shader（包的 shader / 按材质名的 materials）、
///     它们在游戏里的位置（shaders 表）与材质声明。没写目标 shader 的材质：shader 坏了才换，换成模板的主 shader。
/// </summary>
public sealed class BundleMaterials
{
    public string Shader;
    public Dictionary<string, string> Materials = new(StringComparer.Ordinal);
    public Dictionary<string, HeroModelSpec.ShaderSource> Shaders = new(StringComparer.Ordinal);
    public MaterialDecl Decl = MaterialDecl.Empty;

    public static readonly BundleMaterials Empty = new();

    public static BundleMaterials Read(JsonElement b)
    {
        var m = new BundleMaterials();
        if (b.ValueKind != JsonValueKind.Object) return m;
        if (b.TryGetProperty("shader", out var sh) && sh.ValueKind == JsonValueKind.String) m.Shader = sh.GetString();
        if (b.TryGetProperty("materials", out var ms) && ms.ValueKind == JsonValueKind.Object)
            foreach (var kv in ms.EnumerateObject())
                if (kv.Value.ValueKind == JsonValueKind.String) m.Materials[kv.Name] = kv.Value.GetString();
        if (b.TryGetProperty("shaders", out var tbl) && tbl.ValueKind == JsonValueKind.Object)
            foreach (var kv in tbl.EnumerateObject())
                if (kv.Value.TryGetProperty("game", out var g) && g.ValueKind == JsonValueKind.Object)
                    m.Shaders[kv.Name] = new HeroModelSpec.ShaderSource
                    {
                        Name = kv.Name,
                        GameBundle = g.TryGetProperty("bundle", out var gb) ? gb.GetString() : null,
                        GameAsset = g.TryGetProperty("asset", out var ga) ? ga.GetString() : null
                    };
        m.Decl = MaterialDecl.Read(b);
        return m;
    }

    /// <summary>某个材质的目标 shader：materials 按材质名 > 包的 shader > null（保留可用的、坏了的换成模板的主 shader）。</summary>
    public string TargetFor(string materialName)
    {
        var name = MaterialRules.BaseName(materialName);
        if (Materials.TryGetValue(name, out var s) && !string.IsNullOrEmpty(s)) return s;
        return string.IsNullOrEmpty(Shader) ? null : Shader;
    }

    public HeroModelSpec.ShaderSource SourceOf(string name) => name != null && Shaders.TryGetValue(name, out var s) ? s : null;
}

/// <summary>运行时材质诊断（mat-diff / mat-sample）的纯逻辑部分。</summary>
public static class MaterialDiag
{
    /// <summary>
    ///     M1/Character 前向 pass 片元程序读的材质属性（data468 D3D11 反汇编的参数表，docs/character_shader_interface.md 第 2 节「前向 pass 的颜色」）：
    ///     无关键字变体读 _MainTex / _Color / _Glossiness / _Metallic / _ReflectionRatio / _MainLightIntensity 与护盾边缘光四项 + _FresnelAniTex；
    ///     _METALLICSPECGLOSSMAP 变体改读 _GlossMapScale，_OCCLUSIONMAP 变体加读 _OcclusionMap / _OcclusionStrength，_EMISSION 变体加读自发光。
    ///     其余属性只在别的 pass（描边、透视、溶解）或游戏特效里用。
    /// </summary>
    public static readonly HashSet<string> LitProperties = new(StringComparer.Ordinal)
    {
        "_MainTex", "_Color", "_Glossiness", "_Metallic", "_ReflectionRatio", "_MainLightIntensity", "_GlossMapScale", "_OcclusionMap", "_OcclusionStrength",
        "_EmissionMap", "_EmissionColor", "_EnableShield", "_EdgeColor", "_EdgeRatio", "_FresnelAniRatio", "_FresnelAniTex", "_MetallicGlossMap", "_SpecGlossMap", "_SpecColor",
        "keywords"
    };

    /// <summary>两份快照（键 -> 已格式化的取值）里取值不同的键（任一边没有也算），按键排序。</summary>
    public static List<(string Key, string Ours, string Vanilla)> Diff(IDictionary<string, string> ours, IDictionary<string, string> vanilla)
    {
        var keys = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var k in ours.Keys) keys.Add(k);
        foreach (var k in vanilla.Keys) keys.Add(k);
        var outList = new List<(string, string, string)>();
        foreach (var k in keys)
        {
            ours.TryGetValue(k, out var a);
            vanilla.TryGetValue(k, out var b);
            if (a != b) outList.Add((k, a ?? "(none)", b ?? "(none)"));
        }

        return outList;
    }

    /// <summary>UV 的范围、不同值的个数（按 1e-4 取整）、落在 [0,1] 以外的比例。</summary>
    public static (float MinU, float MinV, float MaxU, float MaxV, int Distinct, float Outside) UvStats(IReadOnlyList<(float U, float V)> uvs)
    {
        if (uvs == null || uvs.Count == 0) return (0, 0, 0, 0, 0, 0);
        float minU = float.MaxValue, minV = float.MaxValue, maxU = float.MinValue, maxV = float.MinValue;
        var distinct = new HashSet<(long, long)>();
        var outside = 0;
        foreach (var (u, v) in uvs)
        {
            minU = Math.Min(minU, u); minV = Math.Min(minV, v); maxU = Math.Max(maxU, u); maxV = Math.Max(maxV, v);
            distinct.Add(((long)Math.Round(u * 10000), (long)Math.Round(v * 10000)));
            if (u < 0 || u > 1 || v < 0 || v > 1) outside++;
        }

        return (minU, minV, maxU, maxV, distinct.Count, outside / (float)uvs.Count);
    }

    /// <summary>贴图寻址：clamp 夹到 [0,1]，repeat 取小数部分（与 GPU 一致，负数也对）。</summary>
    public static float Wrap(float x, bool clamp) => clamp ? Math.Clamp(x, 0f, 1f) : x - (float)Math.Floor(x);
}

/// <summary>网格的法线与绕序统计（mat-sample 用；纯逻辑）。</summary>
public static class MeshDiag
{
    /// <summary>
    ///     法线：个数、长度为 0 的比例（着色器 normalize(0) = NaN）、长度范围、朝外的比例（相对包围盒中心）；
    ///     绕序：三角形面法线 cross(b-a, c-a) 与三个顶点法线之和同向的比例（Unity 的正面；比例接近 0 = 绕序整个反了，Cull Back 剔掉的是外表面）。
    /// </summary>
    public static (int Normals, float ZeroFrac, float MinLen, float MaxLen, float OutwardFrac, float WindingFrac) Stats(
        IReadOnlyList<(float X, float Y, float Z)> pos, IReadOnlyList<(float X, float Y, float Z)> nrm, IReadOnlyList<int> tris)
    {
        if (nrm == null || nrm.Count == 0) return (0, 1, 0, 0, 0, 0);
        float cx = 0, cy = 0, cz = 0;
        foreach (var p in pos) { cx += p.X; cy += p.Y; cz += p.Z; }
        if (pos.Count > 0) { cx /= pos.Count; cy /= pos.Count; cz /= pos.Count; }
        int zero = 0, outward = 0;
        float minL = float.MaxValue, maxL = 0;
        for (var i = 0; i < nrm.Count; i++)
        {
            var n = nrm[i];
            var l = (float)Math.Sqrt(n.X * n.X + n.Y * n.Y + n.Z * n.Z);
            minL = Math.Min(minL, l); maxL = Math.Max(maxL, l);
            if (l < 1e-6f) zero++;
            if (i < pos.Count && (pos[i].X - cx) * n.X + (pos[i].Y - cy) * n.Y + (pos[i].Z - cz) * n.Z > 0) outward++;
        }

        int agree = 0, total = 0;
        for (var t = 0; t + 2 < (tris?.Count ?? 0); t += 3)
        {
            int a = tris[t], b = tris[t + 1], c = tris[t + 2];
            if (a >= pos.Count || b >= pos.Count || c >= pos.Count || a >= nrm.Count || b >= nrm.Count || c >= nrm.Count) continue;
            float ux = pos[b].X - pos[a].X, uy = pos[b].Y - pos[a].Y, uz = pos[b].Z - pos[a].Z;
            float vx = pos[c].X - pos[a].X, vy = pos[c].Y - pos[a].Y, vz = pos[c].Z - pos[a].Z;
            float fx = uy * vz - uz * vy, fy = uz * vx - ux * vz, fz = ux * vy - uy * vx;
            float sx = nrm[a].X + nrm[b].X + nrm[c].X, sy = nrm[a].Y + nrm[b].Y + nrm[c].Y, sz = nrm[a].Z + nrm[b].Z + nrm[c].Z;
            var d = fx * sx + fy * sy + fz * sz;
            if (d == 0) continue;
            total++;
            if (d > 0) agree++;
        }

        return (nrm.Count, zero / (float)nrm.Count, minL, maxL, outward / (float)nrm.Count, total == 0 ? 0 : agree / (float)total);
    }
}

/// <summary>
///     游戏角色 shader 的着色法线（规则 shading_normal）：M1/Character 从切线 xyz 取、TempCharacter 从顶点色 rgb × 2 − 1 取，不是 NORMAL。
///     原版网格在这些通道里存的是（平滑过的）法线；Unity 的切线与法线垂直、没导入时是缺省值——光照整体错成一层平的亮色。纯逻辑，测试直接调。
/// </summary>
public static class ShadingNormals
{
    /// <summary>通道向量与法线夹角余弦的平均（向量长度为 0 的按 0 计）；通道为空返回 null。</summary>
    public static float? MeanCos(IReadOnlyList<(float X, float Y, float Z)> channel, IReadOnlyList<(float X, float Y, float Z)> normals)
    {
        if (channel == null || channel.Count == 0 || normals == null || normals.Count == 0) return null;
        var n = Math.Min(channel.Count, normals.Count);
        double sum = 0;
        for (var i = 0; i < n; i++)
        {
            var a = channel[i];
            var b = normals[i];
            var la = Math.Sqrt(a.X * a.X + a.Y * a.Y + a.Z * a.Z);
            var lb = Math.Sqrt(b.X * b.X + b.Y * b.Y + b.Z * b.Z);
            if (la < 1e-6 || lb < 1e-6) continue;
            sum += (a.X * b.X + a.Y * b.Y + a.Z * b.Z) / (la * lb);
        }

        return (float)(sum / n);
    }

    /// <summary>顶点色 -> 向量（rgb × 2 − 1，TempCharacter 的解码）。</summary>
    public static (float X, float Y, float Z) FromColor(float r, float g, float b) => (r * 2 - 1, g * 2 - 1, b * 2 - 1);

    /// <summary>平滑法线：同一位置（按 1e-5 量化）的顶点法线取平均再归一化；平均为 0 的退回自己的法线。</summary>
    public static (float X, float Y, float Z)[] Smooth(IReadOnlyList<(float X, float Y, float Z)> pos, IReadOnlyList<(float X, float Y, float Z)> normals)
    {
        var n = Math.Min(pos.Count, normals.Count);
        var acc = new Dictionary<(long, long, long), (double X, double Y, double Z)>();
        var keys = new (long, long, long)[n];
        for (var i = 0; i < n; i++)
        {
            var k = ((long)Math.Round(pos[i].X * 1e5), (long)Math.Round(pos[i].Y * 1e5), (long)Math.Round(pos[i].Z * 1e5));
            keys[i] = k;
            acc.TryGetValue(k, out var s);
            var v = normals[i];
            var l = Math.Sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z);
            if (l > 1e-9) s = (s.X + v.X / l, s.Y + v.Y / l, s.Z + v.Z / l);
            acc[k] = s;
        }

        var outv = new (float X, float Y, float Z)[n];
        for (var i = 0; i < n; i++)
        {
            var s = acc[keys[i]];
            var l = Math.Sqrt(s.X * s.X + s.Y * s.Y + s.Z * s.Z);
            if (l > 1e-6) outv[i] = ((float)(s.X / l), (float)(s.Y / l), (float)(s.Z / l));
            else
            {
                var v = normals[i];
                var lv = Math.Sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z);
                outv[i] = lv > 1e-9 ? ((float)(v.X / lv), (float)(v.Y / lv), (float)(v.Z / lv)) : (0f, 1f, 0f);
            }
        }

        return outv;
    }

    /// <summary>这个通道要不要重写：没有（null）或平均余弦低于阈值（Unity 切线 ≈ 0、没导入的缺省值）。</summary>
    public static bool NeedsWrite(float? meanCos, float keepAbove) => meanCos == null || meanCos.Value < keepAbove;
}
