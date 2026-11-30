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
        foreach (var slot in slots)
            if (SlotKeywords.TryGetValue(slot, out var kw) && !outList.Contains(kw) && (info == null || info.Keywords.Contains(kw)))
                outList.Add(kw);
        return outList;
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

    public bool Empty => Floats.Count == 0 && Vectors.Count == 0 && Keywords.Count == 0 && Render == null;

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
        if (b.TryGetProperty("normalize", out var nz) && nz.ValueKind == JsonValueKind.Object &&
            nz.TryGetProperty("shield_off", out var so) && (so.ValueKind == JsonValueKind.True || so.ValueKind == JsonValueKind.False))
            d.ShieldOff = so.ValueKind == JsonValueKind.True;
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
