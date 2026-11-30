// 从零的英雄（client.json heroes 项没有 base）的纯数据部分：模型目录描述与资源路径约定。不引用 Unity / 游戏类型，loader.tests 直接编译。
// 依据见 modkit/docs/hero_from_scratch.md。
using System;
using System.Collections.Generic;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>client.json heroes[].model：SDK 从模型目录（model.json kind: hero）整理出来的资源描述。路径都相对 mod 根。</summary>
public sealed class HeroModelSpec
{
    public sealed class Bundle
    {
        public string File;                                                  // 相对 mod 根
        public bool Optional;
        public Dictionary<string, string> Prefabs = new(StringComparer.Ordinal);   // 角色（hand / teammate / body / show / show_home / selecthome）-> 包里的预制体名
        public string Shader;                                                 // 这个包里材质换成的游戏 shader（缺省 DefaultShader）
        public Dictionary<string, string> Materials = new(StringComparer.Ordinal); // 按材质名单独指定 shader（覆盖 Shader）
        public float? OutlineWidth;                                           // 这个包里材质的描边宽度（世界米；0 = 不画描边），不写按角色缺省
    }

    /// <summary>
    ///     原版第一人称手臂材质的描边宽度：101_fpp / 110_fpp 的 _OutlineWidth 都是 0.004（第三人称身体 0.015 = shader 缺省，展示 0.02），
    ///     第一人称隐身结束时游戏也写回 0.004（MaterialCtrl.BreakInvisible，docs/character_shader_interface.md 3.2 补充）。
    ///     M1/Character 的 OutLine pass 按世界空间法线外扩 _OutlineWidth 米（与模型 / 骨骼缩放无关），离相机 0.1–1 米的手臂用第三人称的 0.015 会粗近 4 倍。
    /// </summary>
    public const float FirstPersonOutlineWidth = 0.004f;

    /// <summary>某个角色的预制体里材质该用的描边宽度：包条目的 outline_width > 技能手（hand）取原版第一人称的 0.004 > null（不动材质上的值）。</summary>
    public static float? OutlineWidthFor(Bundle b, string role)
    {
        if (b?.OutlineWidth != null) return b.OutlineWidth;
        return role == "hand" ? FirstPersonOutlineWidth : null;
    }

    /// <summary>英雄模型材质缺省换成的游戏 shader（第一人称手臂与第三人称身体都用它）。</summary>
    public const string DefaultShader = "Lightweight Render Pipeline/M1/Character";

    /// <summary>mod 自带 shader 的名字前缀（GFMod/&lt;mod id&gt;/...，SDK 构建期校验）。</summary>
    public const string ModShaderPrefix = "GFMod/";

    /// <summary>
    ///     shader 从哪里来（client.json model.shaders，SDK 按 sdk/gfmod_sdk/data/game_shaders.json 与 model.json 的注册生成）：
    ///     游戏的 = 游戏资源包名 + 包里的资源路径（加载器按它直接取）；mod 自带的 = mod 里的包文件（材质引用它，原样使用不换）。
    /// </summary>
    public sealed class ShaderSource
    {
        public string Name;
        public string GameBundle;                                            // 例 data468
        public string GameAsset;                                             // 例 assets/arts/testasset/m1character/m1character.shader
        public string ModFile;                                               // 相对 mod 根
        public bool IsMod => ModFile != null;
    }

    public Dictionary<string, ShaderSource> Shaders = new(StringComparer.Ordinal);

    /// <summary>名字对应的来源；client.json 没写这个名字（旧构建）时：带 GFMod/ 前缀的当 mod 的（不换），否则当游戏的（位置未知，走兜底）。</summary>
    public ShaderSource SourceOf(string name)
    {
        if (name != null && Shaders.TryGetValue(name, out var s)) return s;
        return new ShaderSource { Name = name, ModFile = name != null && name.StartsWith(ModShaderPrefix, StringComparison.Ordinal) ? "" : null };
    }

    /// <summary>注册的 mod shader 名（MaterialCtrl 白名单补丁按它放行）。</summary>
    public IEnumerable<string> ModShaderNames()
    {
        foreach (var kv in Shaders)
            if (kv.Value.IsMod) yield return kv.Key;
    }

    /// <summary>预制体所在的包之外、装着 mod shader 的包（要先于预制体加载，材质对 shader 的引用才接得上）。</summary>
    public List<string> ShaderBundlesFor(string prefabFile)
    {
        var list = new List<string>();
        foreach (var kv in Shaders)
            if (kv.Value.IsMod && kv.Value.ModFile != "" && !string.Equals(kv.Value.ModFile, prefabFile, StringComparison.OrdinalIgnoreCase)
                && !list.Contains(kv.Value.ModFile))
                list.Add(kv.Value.ModFile);
        list.Sort(StringComparer.Ordinal);
        return list;
    }

    /// <summary>
    ///     某个材质该换成哪个游戏 shader：materials 里按材质名指定的 > 包的 shader > DefaultShader。
    ///     不从材质本身读：包里材质引用的是作者工程里的替身 shader，替身打进单独的包并丢弃，运行时这个引用是断的
    ///     （material.shader 为空或是 Hidden/InternalErrorShader），读不出原来的名字。材质名去掉实例化后缀 " (Instance)"。
    /// </summary>
    public static string ShaderFor(Bundle b, string materialName)
    {
        var name = materialName ?? "";
        const string inst = " (Instance)";
        while (name.EndsWith(inst, StringComparison.Ordinal)) name = name.Substring(0, name.Length - inst.Length);
        if (b != null && b.Materials.TryGetValue(name, out var s) && !string.IsNullOrEmpty(s)) return s;
        return b != null && !string.IsNullOrEmpty(b.Shader) ? b.Shader : DefaultShader;
    }

    /// <summary>按包文件名找包的描述（Resolve 给出的是文件名）。</summary>
    public Bundle BundleOf(string file)
    {
        Bundle hit = null;
        foreach (var b in Bundles)
            if (string.Equals(b.File, file, StringComparison.OrdinalIgnoreCase)) hit = b;
        return hit;
    }

    public List<Bundle> Bundles = new();                                     // 后面的包覆盖前面的同名角色（可选的 Y Bot 包放最后）
    public List<string> HandStates = new();                                  // 技能手 Animator 的状态名（hand_anim 只认这些）
    public string HandDefault;                                               // 进局 / 复位时的状态（Hidden）
    public string HandFormIdle;                                              // 形态内的待机状态
    public Dictionary<string, string> Icons = new(StringComparer.Ordinal);   // head / head_big / head_shop / head_locked / addition / benediction -> PNG
    public List<string> TalentIcons = new();                                 // 觉醒图标 3 张
    public string Dir;                                                       // mod 目录（绝对路径，扫描时填）

    public static readonly string[] Roles = { "hand", "teammate", "body", "show", "show_home", "selecthome" };

    /// <summary>各角色在游戏里的资源路径后缀（modeldata 行的路径 = Res/Characters/Hero/&lt;模型号&gt;/&lt;模型号&gt; + 后缀）。</summary>
    public static string Suffix(string role) => role switch
    {
        "hand" => "",
        "teammate" => "_Teammate",
        "body" => "_Body",
        "show" => "_Show",
        "show_home" => "_Show_Home",
        "selecthome" => "_Selecthome",
        _ => null
    };

    public static string Root(int shape) => $"Res/Characters/Hero/{shape}/{shape}";

    public static string PathOf(int shape, string role) => Root(shape) + Suffix(role);

    /// <summary>游戏请求的资源路径是不是某个模型号的英雄资源；是则给出角色（hand / teammate / ...），否则 null。大小写不敏感（游戏有时会改大小写）。</summary>
    public static string RoleOf(string path, int shape)
    {
        if (string.IsNullOrEmpty(path)) return null;
        var p = path.Replace('\\', '/');
        var dot = p.LastIndexOf('.');
        if (dot > p.LastIndexOf('/')) p = p.Substring(0, dot);                // 带扩展名的写法（.prefab）
        if (p.StartsWith("Assets/", StringComparison.OrdinalIgnoreCase)) p = p.Substring(7);
        var root = Root(shape);
        if (!p.StartsWith(root, StringComparison.OrdinalIgnoreCase)) return null;
        var rest = p.Substring(root.Length);
        foreach (var role in Roles)
            if (string.Equals(rest, Suffix(role), StringComparison.OrdinalIgnoreCase)) return role;
        return null;
    }

    public static HeroModelSpec Read(JsonElement m, string modDir)
    {
        var spec = new HeroModelSpec { Dir = modDir };
        if (m.TryGetProperty("bundles", out var bs) && bs.ValueKind == JsonValueKind.Array)
            foreach (var b in bs.EnumerateArray())
            {
                var bundle = new Bundle
                {
                    File = b.GetProperty("file").GetString(),
                    Optional = b.TryGetProperty("optional", out var o) && o.ValueKind == JsonValueKind.True
                };
                if (b.TryGetProperty("prefabs", out var pf) && pf.ValueKind == JsonValueKind.Object)
                    foreach (var kv in pf.EnumerateObject()) bundle.Prefabs[kv.Name] = kv.Value.GetString();
                if (b.TryGetProperty("shader", out var sh) && sh.ValueKind == JsonValueKind.String) bundle.Shader = sh.GetString();
                if (b.TryGetProperty("outline_width", out var ow) && ow.ValueKind == JsonValueKind.Number) bundle.OutlineWidth = (float)ow.GetDouble();
                if (b.TryGetProperty("materials", out var ms) && ms.ValueKind == JsonValueKind.Object)
                    foreach (var kv in ms.EnumerateObject())
                        if (kv.Value.ValueKind == JsonValueKind.String) bundle.Materials[kv.Name] = kv.Value.GetString();
                spec.Bundles.Add(bundle);
            }

        if (m.TryGetProperty("shaders", out var shs) && shs.ValueKind == JsonValueKind.Object)
            foreach (var kv in shs.EnumerateObject())
            {
                var src = new ShaderSource { Name = kv.Name };
                if (kv.Value.TryGetProperty("game", out var g) && g.ValueKind == JsonValueKind.Object)
                {
                    src.GameBundle = g.TryGetProperty("bundle", out var gb) ? gb.GetString() : null;
                    src.GameAsset = g.TryGetProperty("asset", out var ga) ? ga.GetString() : null;
                }
                else if (kv.Value.TryGetProperty("mod", out var mf) && mf.ValueKind == JsonValueKind.String) src.ModFile = mf.GetString();
                spec.Shaders[kv.Name] = src;
            }

        if (m.TryGetProperty("hand", out var hand) && hand.ValueKind == JsonValueKind.Object)
        {
            if (hand.TryGetProperty("states", out var st) && st.ValueKind == JsonValueKind.Array)
                foreach (var s in st.EnumerateArray()) spec.HandStates.Add(s.GetString());
            spec.HandDefault = hand.TryGetProperty("default", out var d) && d.ValueKind == JsonValueKind.String ? d.GetString() : null;
            spec.HandFormIdle = hand.TryGetProperty("form_idle", out var f) && f.ValueKind == JsonValueKind.String ? f.GetString() : null;
        }

        if (m.TryGetProperty("icons", out var icons) && icons.ValueKind == JsonValueKind.Object)
            foreach (var kv in icons.EnumerateObject())
            {
                if (kv.Name == "talent" && kv.Value.ValueKind == JsonValueKind.Array)
                    foreach (var t in kv.Value.EnumerateArray()) spec.TalentIcons.Add(t.GetString());
                else if (kv.Value.ValueKind == JsonValueKind.String) spec.Icons[kv.Name] = kv.Value.GetString();
            }

        return spec;
    }

    /// <summary>每个角色最终由哪个包的哪个预制体提供（后面的包覆盖前面的；可选包不存在时跳过）。exists 判断包文件在不在。</summary>
    public Dictionary<string, (string File, string Prefab)> Resolve(Func<string, bool> exists)
    {
        var map = new Dictionary<string, (string, string)>(StringComparer.Ordinal);
        foreach (var b in Bundles)
        {
            if (b.Optional && !exists(b.File)) continue;
            foreach (var kv in b.Prefabs) map[kv.Key] = (b.File, kv.Value);
        }

        return map;
    }

    /// <summary>模型目录的问题（空表示没问题）：必须有 hand 与 teammate 两个角色、技能手状态里有 default。</summary>
    public string Check()
    {
        var all = Resolve(_ => true);
        foreach (var role in new[] { "hand", "teammate" })
            if (!all.ContainsKey(role)) return $"模型没有提供 {role} 预制体";
        foreach (var role in all.Keys)
            if (Suffix(role) == null) return $"不认识的预制体角色 '{role}'";
        if (HandDefault != null && !HandStates.Contains(HandDefault)) return $"技能手的缺省状态 '{HandDefault}' 不在 states 里";
        if (HandFormIdle != null && !HandStates.Contains(HandFormIdle)) return $"技能手的形态待机状态 '{HandFormIdle}' 不在 states 里";
        return null;
    }
}

/// <summary>
///     游戏 MaterialCtrl 按 shader 名收材质的规则（IDA：MaterialCtrl.Awake 0x1807d8c30，按 shader.name 精确相等判断，见
///     modkit/docs/character_shader_interface.md 第 3 节）与我们给注册的 mod shader 补的那一条：mod shader 按角色 shader 对待。
///     纯数据，loader.tests 直接测；补丁在 ModShaderWhitelist.cs。
/// </summary>
public static class CharacterMaterials
{
    public const string Character = "Lightweight Render Pipeline/M1/Character";
    public const string TempCharacter = "Lightweight Render Pipeline/M1/TempCharacter";
    public const string Scene = "Lightweight Render Pipeline/M1/Scene";
    public const string Contour = "Lightweight Render Pipeline/M1/CharacterOverlayContour";
    public const string FresnelShield = "Shader Graphs/M1FresnelShield";

    /// <summary>Awake 把材质放进哪个列表：Character（matList + outLines + shieldColor）、Scene（matList，isSceneMat）、Contour（contourMatList）、Show（showMatList）。</summary>
    public enum Kind { None, Character, Scene, Contour, Show }

    /// <summary>原版的判断（mod 名单为空时与游戏完全一致）；注册的 mod shader 名 -> Character。</summary>
    public static Kind Classify(string shaderName, ICollection<string> modShaders)
    {
        if (shaderName == Character || shaderName == TempCharacter) return Kind.Character;
        if (shaderName == Scene) return Kind.Scene;
        if (shaderName == Contour) return Kind.Contour;
        if (shaderName == FresnelShield) return Kind.Show;
        return shaderName != null && modShaders != null && modShaders.Contains(shaderName) ? Kind.Character : Kind.None;
    }

    /// <summary>只靠补丁才进 matList 的（原版不认、注册过的 mod shader）。</summary>
    public static bool AddedByPatch(string shaderName, ICollection<string> modShaders) =>
        Classify(shaderName, null) == Kind.None && Classify(shaderName, modShaders) == Kind.Character;

    /// <summary>
    ///     换成游戏角色 shader 时要搬的属性：别的 shader 的同义属性 -> M1/Character 的属性（贴图连同缩放 / 偏移）。
    ///     来源：Unity URP / HDRP Lit（_BaseMap / _BaseColor / _BaseColorMap / _EmissiveColor / _EmissiveColorMap / _NormalMap），
    ///     常见导出器与自写 shader（_MainTexture / _Albedo / _AlbedoMap / _Diffuse / _DiffuseMap / _BaseTexture / _EmissionTex）。
    ///     Standard 与 LWRP 4.x Lit 本来就是 _MainTex / _Color / _EmissionMap / _EmissionColor，不用搬。
    ///     同一张表在 SDK 构建核对（gfassets.herocheck.PROPERTY_MOVES）与 Unity 构建入口（GFModMaterials.SlotAliases）各有一份，测试核对同值。
    /// </summary>
    public static readonly (string From, string To, bool Texture)[] PropertyMoves =
    {
        ("_BaseMap", "_MainTex", true), ("_BaseColorMap", "_MainTex", true), ("_MainTexture", "_MainTex", true),
        ("_Albedo", "_MainTex", true), ("_AlbedoMap", "_MainTex", true), ("_Diffuse", "_MainTex", true),
        ("_DiffuseMap", "_MainTex", true), ("_BaseTexture", "_MainTex", true),
        ("_EmissiveColorMap", "_EmissionMap", true), ("_EmissionTex", "_EmissionMap", true),
        ("_NormalMap", "_BumpMap", true),
        ("_BaseColor", "_Color", false), ("_EmissiveColor", "_EmissionColor", false),
    };

    /// <summary>
    ///     某条搬运该不该做：源 shader 有源属性、且（源 shader 没有目标属性，或目标贴图是空的）；目标已经由前面的同义属性填过的不再覆盖。
    ///     hasFrom / hasTo：源 shader 上有没有这两个属性；toEmpty：目标是贴图且当前为空；done：目标已被前面的条目填过。
    /// </summary>
    public static bool ShouldMove(bool hasFrom, bool hasTo, bool toEmpty, bool done) => hasFrom && !done && (!hasTo || toEmpty);

    /// <summary>Awake 对角色材质的渲染队列：_ENABLE_DISSOLVE 开着且队列 &lt; 3000 -> 2005；否则队列 &lt;= 2000 -> -1（用 shader 的）；其余不动。</summary>
    public static int RenderQueueFor(int current, bool dissolveOn)
    {
        if (dissolveOn && current < 3000) return 2005;
        return current <= 2000 ? -1 : current;
    }
}

