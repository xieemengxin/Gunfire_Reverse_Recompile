// 英雄模型构建入口（GFModHeroHandBuild / GFModHeroBodyBuild）共用的材质规则。
//
// 两类 shader（见 modkit/docs/hero_from_scratch.md 第 7 节、modkit/docs/character_shader_interface.md）：
//   - 游戏 shader：材质用 Assets/Shaders/Placeholders/ 里的同名替身（属性表照抄游戏的，gfassets.shaderinfo placeholder 生成），
//     替身打进单独的包并丢弃，游戏加载时按 model.json 的声明换回真 shader；
//   - mod 自带 shader（注册类，名字必须是 GFMod/<mod id>/...）：源文件随构建描述一起放进作者目录（shader_sources），
//     不在替身目录里，Unity 把它当材质的依赖打进同一个包，游戏里原样使用。
// 贴图：按槽决定导入方式（数据贴图线性、法线贴图 NormalMap 类型）；接了贴图的槽按游戏 LWRP 材质面板的规则打开关键字
// （_EmissionMap -> _EMISSION 等，只在 shader 声明了这个槽时）；接了 _EmissionMap 而没给 _EmissionColor 时取白色。
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEngine;

public static class GFModMaterials
{
    public const string PlaceholderDir = "Assets/Shaders/Placeholders";
    public const string ModShaderPrefix = "GFMod/";

    /// <summary>贴图槽 -> 接上贴图后要打开的关键字（游戏 M1/Character 与 LWRP Lit 的材质面板同样的规则）。</summary>
    public static readonly Dictionary<string, string> SlotKeywords = new Dictionary<string, string>
    {
        { "_EmissionMap", "_EMISSION" }, { "_MetallicGlossMap", "_METALLICSPECGLOSSMAP" }, { "_SpecGlossMap", "_METALLICSPECGLOSSMAP" },
        { "_OcclusionMap", "_OCCLUSIONMAP" }, { "_BumpMap", "_NORMALMAP" },
    };

    /// <summary>
    ///     别的 shader 的同义属性 -> 游戏角色 shader 的属性（URP / HDRP Lit、常见导出名）。构建描述里写了替身 shader 没有的槽时按它改名，
    ///     不再整条跳过（跳过的结果是 _MainTex 为空、游戏里模型是白的）。加载器 CharacterMaterials.PropertyMoves 与
    ///     SDK 核对 gfassets.herocheck.PROPERTY_MOVES 同值（测试核对）。
    /// </summary>
    public static readonly Dictionary<string, string> SlotAliases = new Dictionary<string, string>
    {
        { "_BaseMap", "_MainTex" }, { "_BaseColorMap", "_MainTex" }, { "_MainTexture", "_MainTex" },
        { "_Albedo", "_MainTex" }, { "_AlbedoMap", "_MainTex" }, { "_Diffuse", "_MainTex" },
        { "_DiffuseMap", "_MainTex" }, { "_BaseTexture", "_MainTex" },
        { "_EmissiveColorMap", "_EmissionMap" }, { "_EmissionTex", "_EmissionMap" },
        { "_NormalMap", "_BumpMap" },
        { "_BaseColor", "_Color" }, { "_EmissiveColor", "_EmissionColor" },
    };

    /// <summary>槽名：shader 有就原样；没有而同义表里的目标有，就换成目标并记一行日志。</summary>
    public static string Slot(Material mat, string slot, Action<string> log)
    {
        string to;
        if (mat.HasProperty(slot) || !SlotAliases.TryGetValue(slot, out to) || !mat.HasProperty(to)) return slot;
        log("material " + mat.name + ": slot " + slot + " -> " + to + " (shader " + mat.shader.name + " has no " + slot + ")");
        return to;
    }

    /// <summary>
    ///     游戏角色 shader（替身同名）：前向 pass 只采样打包贴图 _OcclusionMap（R 金属、G 遮蔽、B 自发光遮罩、A 光滑），_MetallicGlossMap / _EmissionMap 不采样
    ///     （modkit/docs/character_shader_interface.md；规则 sdk/gfmod_sdk/data/material_rules.json 的 packed_map，测试核对同值）。
    ///     这些 shader 上：接了 _OcclusionMap 就同时接到 _MetallicGlossMap（同原版）并开 _METALLICSPECGLOSSMAP + _OCCLUSIONMAP；不按槽开 _EMISSION。
    /// </summary>
    public static readonly HashSet<string> PackedShaders = new HashSet<string>
    {
        "Lightweight Render Pipeline/M1/Character", "Lightweight Render Pipeline/M1/TempCharacter",
    };
    public static readonly string[] PackedKeywords = { "_METALLICSPECGLOSSMAP", "_OCCLUSIONMAP" };
    static readonly HashSet<string> PackedSlots = new HashSet<string> { "_OcclusionMap", "_MetallicGlossMap", "_SpecGlossMap", "_EmissionMap" };

    /// <summary>
    ///     渲染器设置同原版：原版英雄 / 武器 / 怪物的渲染器 m_LightProbeUsage 几乎全是 0（Off），Unity 新建的缺省是 BlendProbes——
    ///     大厅、选人、组队场景里烘焙的光照探针很亮，开着就整体发白（规则 material_rules.json 的 renderer_vanilla，加载器运行时同样关掉）。
    /// </summary>
    public static void VanillaRenderers(GameObject root, Action<string> log)
    {
        var n = 0;
        foreach (var r in root.GetComponentsInChildren<Renderer>(true))
        {
            r.lightProbeUsage = UnityEngine.Rendering.LightProbeUsage.Off;
            n++;
        }
        if (log != null) log("renderers " + root.name + ": light probes off x" + n + " (same as vanilla)");
    }

    /// <summary>
    ///     M1/Character 的光照法线取切线 xyz（不是 NORMAL；data468 顶点程序反汇编，原版网格的切线是平滑过的法线）。
    ///     脚本建的网格把同一位置顶点法线的平均写进切线（w = 1）；加载器对不像法线的切线做同样的事（material_rules.json 的 shading_normal）。
    /// </summary>
    public static Vector4[] ShadingTangents(Vector3[] pos, Vector3[] nrm)
    {
        var acc = new Dictionary<long, Vector3>();
        var keys = new long[pos.Length];
        for (var i = 0; i < pos.Length; i++)
        {
            long k = ((long)Math.Round(pos[i].x * 1e5) * 73856093L) ^ ((long)Math.Round(pos[i].y * 1e5) * 19349663L) ^ ((long)Math.Round(pos[i].z * 1e5) * 83492791L);
            keys[i] = k;
            Vector3 v;
            acc.TryGetValue(k, out v);
            acc[k] = v + (i < nrm.Length ? nrm[i].normalized : Vector3.zero);
        }
        var t = new Vector4[pos.Length];
        for (var i = 0; i < pos.Length; i++)
        {
            var v = acc[keys[i]];
            if (v.sqrMagnitude < 1e-12f) v = i < nrm.Length ? nrm[i] : Vector3.up;
            v.Normalize();
            t[i] = new Vector4(v.x, v.y, v.z, 1f);
        }
        return t;
    }

    /// <summary>色板贴图（身体的简易人偶 / 改绑出来的两色色板）：两边都不超过这个像素数时按点采样、不压缩、不要 mip 导入；其余按普通贴图。</summary>
    public const int PaletteMaxSize = 64;

    /// <summary>PNG 的宽高（读 IHDR），读不出返回 (0, 0)。</summary>
    public static int[] PngSize(string path)
    {
        try
        {
            var b = System.IO.File.ReadAllBytes(path);
            if (b.Length < 24 || b[1] != 'P' || b[2] != 'N' || b[3] != 'G') return new[] { 0, 0 };
            return new[] { (b[16] << 24) | (b[17] << 16) | (b[18] << 8) | b[19], (b[20] << 24) | (b[21] << 16) | (b[22] << 8) | b[23] };
        }
        catch (Exception) { return new[] { 0, 0 }; }
    }

    public static bool IsPalette(string path)
    {
        var s = PngSize(path);
        return s[0] > 0 && s[0] <= PaletteMaxSize && s[1] <= PaletteMaxSize;
    }

    /// <summary>存数据而不是颜色的贴图槽：线性导入（sRGB 关）。</summary>
    public static readonly HashSet<string> LinearSlots = new HashSet<string>
    {
        "_MetallicGlossMap", "_SpecGlossMap", "_OcclusionMap", "_DissolveNoise", "_AnimationMask", "_FresnelDissolveNoise",
    };

    public static bool IsPlaceholder(Shader s)
    {
        var p = AssetDatabase.GetAssetPath(s);
        return !string.IsNullOrEmpty(p) && p.Replace('\\', '/').StartsWith(PlaceholderDir + "/");
    }

    /// <summary>
    ///     按名字取材质要用的 shader：游戏 shader 必须有替身；mod shader 必须在 sourceDir 下（随描述带来的源文件）、名字带 GFMod/ 前缀。
    ///     kept 收集要原样打进包的 mod shader 名。
    /// </summary>
    public static Shader Resolve(string name, string sourceDir, ICollection<string> kept, Action<string> log)
    {
        var shader = Shader.Find(name);
        if (shader == null)
            throw new Exception("shader not found: " + name + "（游戏 shader 的替身在 " + PlaceholderDir + "；mod 自带 shader 要把源文件写进构建描述的 shader_sources）");
        if (IsPlaceholder(shader))
        {
            if (name.StartsWith(ModShaderPrefix)) throw new Exception("mod shader " + name + " 不能放在替身目录 " + PlaceholderDir);
            log("shader " + name + ": game (placeholder, discarded; the loader assigns the game's shader)");
            return shader;
        }
        var path = AssetDatabase.GetAssetPath(shader).Replace('\\', '/');
        if (!name.StartsWith(ModShaderPrefix)) throw new Exception("shader " + name + " 不是游戏 shader 的替身，mod 自带 shader 的名字必须以 " + ModShaderPrefix + " 开头（" + path + "）");
        if (string.IsNullOrEmpty(sourceDir) || !path.StartsWith(sourceDir.TrimEnd('/') + "/"))
            throw new Exception("mod shader " + name + " 不是这次构建带来的源文件（在 " + path + "，应在 " + sourceDir + "）");
        if (!kept.Contains(name)) kept.Add(name);
        log("shader " + name + ": mod (kept in the bundle) <- " + path);
        return shader;
    }

    public static void ImportTexture(string assetPath, string slot, int maxSize, bool pointClamp)
    {
        AssetDatabase.ImportAsset(assetPath, ImportAssetOptions.ForceSynchronousImport);
        var ti = (TextureImporter)AssetImporter.GetAtPath(assetPath);
        if (ti == null) throw new Exception("texture not found: " + assetPath);
        ti.textureType = slot == "_BumpMap" ? TextureImporterType.NormalMap : TextureImporterType.Default;
        ti.sRGBTexture = slot != "_BumpMap" && !LinearSlots.Contains(slot);
        ti.alphaSource = TextureImporterAlphaSource.FromInput;
        ti.alphaIsTransparency = false;
        ti.maxTextureSize = maxSize;
        if (pointClamp)
        {
            ti.mipmapEnabled = false; ti.filterMode = FilterMode.Point; ti.wrapMode = TextureWrapMode.Clamp;
            ti.textureCompression = TextureImporterCompression.Uncompressed;
        }
        else
        {
            // 与原版角色贴图一致：DXT1 / DXT5（法线 DXT5nm）、生成 mip、Repeat、双线性
            ti.mipmapEnabled = true; ti.wrapMode = TextureWrapMode.Repeat; ti.filterMode = FilterMode.Bilinear;
            ti.textureCompression = TextureImporterCompression.Compressed;
        }
        ti.SaveAndReimport();
    }

    /// <summary>建材质：贴图（槽 -> 资源路径，已导入）、颜色、数值、额外关键字。只接 shader 声明过的槽，没声明的记一行日志跳过。</summary>
    public static Material Make(string name, Shader shader, IDictionary<string, string> textures, IDictionary<string, Color> colors,
                                IDictionary<string, float> floats, IEnumerable<string> keywords, Action<string> log)
    {
        var mat = new Material(shader) { name = name };
        var on = new List<string>();
        var emissionMap = false;
        var emissionColor = false;
        var packed = PackedShaders.Contains(shader.name);
        foreach (var kv in textures ?? new Dictionary<string, string>())
        {
            var slot = Slot(mat, kv.Key, log);
            if (!mat.HasProperty(slot)) { log("WARN material " + name + ": shader " + shader.name + " has no texture slot " + kv.Key + ", skipped"); continue; }
            var tex = AssetDatabase.LoadAssetAtPath<Texture>(kv.Value);
            if (tex == null) throw new Exception("texture not loaded: " + kv.Value);
            mat.SetTexture(slot, tex);
            if (slot == "_EmissionMap") emissionMap = true;
            if (packed && slot == "_OcclusionMap")
            {
                if (mat.HasProperty("_MetallicGlossMap")) mat.SetTexture("_MetallicGlossMap", tex);     // 同原版：同一张打包贴图两个槽都接
                foreach (var pk in PackedKeywords) if (!on.Contains(pk)) on.Add(pk);
            }
            if (packed && PackedSlots.Contains(slot))
            {
                // pbr.convert 会把同一张打包贴图同时写入主槽和镜像槽；这种情况不是未转换。
                string primary;
                bool mirror = slot == "_MetallicGlossMap" && textures.TryGetValue("_OcclusionMap", out primary) && primary == kv.Value;
                if (!mirror && (slot == "_EmissionMap" || slot == "_MetallicGlossMap" || slot == "_SpecGlossMap"))
                    log("WARN material " + name + ": " + shader.name + " does not sample " + slot + " (only the packed _OcclusionMap: R metal, G occlusion, B emission mask, A smoothness); " +
                        "convert with python3 -m gfassets.pbr convert <desc>");
                continue;
            }
            string kw;
            if (SlotKeywords.TryGetValue(slot, out kw) && !on.Contains(kw)) on.Add(kw);
        }
        foreach (var kv in colors ?? new Dictionary<string, Color>())
        {
            var prop = Slot(mat, kv.Key, log);
            if (mat.HasProperty(prop)) { mat.SetColor(prop, kv.Value); if (prop == "_EmissionColor") emissionColor = true; }
            else log("material " + name + ": no color property " + kv.Key + ", skipped");
        }
        if (emissionMap && !packed && mat.HasProperty("_EmissionColor") && !emissionColor)
            mat.SetColor("_EmissionColor", Color.white);
        foreach (var kv in floats ?? new Dictionary<string, float>())
            if (mat.HasProperty(kv.Key)) mat.SetFloat(kv.Key, kv.Value);
            else log("material " + name + ": no float property " + kv.Key + ", skipped");
        foreach (var k in keywords ?? Enumerable.Empty<string>()) if (!on.Contains(k)) on.Add(k);
        foreach (var k in on) mat.EnableKeyword(k);
        log("material " + name + " shader=" + shader.name + " textures=" + string.Join(",", (textures ?? new Dictionary<string, string>()).Keys.ToArray())
            + " keywords=" + string.Join(",", mat.shaderKeywords));
        if (mat.HasProperty("_MainTex") && mat.GetTexture("_MainTex") == null)
            log("WARN material " + name + ": _MainTex is empty, the game's character shader will draw it as plain _Color (white by default)");
        return mat;
    }

    /// <summary>替身包：只收替身目录里的 shader（mod 自带的不进，留在 mod 包里）。</summary>
    public static string[] PlaceholderShaders()
    {
        return AssetDatabase.FindAssets("t:Shader", new[] { PlaceholderDir }).Select(AssetDatabase.GUIDToAssetPath).ToArray();
    }
}
