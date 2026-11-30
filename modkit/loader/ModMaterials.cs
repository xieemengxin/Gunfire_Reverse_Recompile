// mod 模型材质的统一处理：英雄（HeroAssets）、自带资源包的武器 / 怪物（Looks）、mod 地图（MapAssets）、开火特效（ModFire）都走这里。
// 规则只有一份（MaterialRules / sdk/gfmod_sdk/data/material_rules.json），声明来自模型目录（MaterialDecl）。依据：modkit/docs/character_shader_interface.md。
//
// 每个材质（同一个材质只处理一次，之后幂等地重做）：
//   1. 目标 shader：作业给（英雄：包条目 materials > shader > M1/Character；武器 / 怪物：声明的 > 坏掉的换成模板的主 shader；地图：M1/Scene；特效：同名）。
//      游戏 shader 按表（client.json 的 shaders 表，没有就用规则里的默认表）在游戏已载入的 shader 包里 LoadAsset，再退到 Shader.Find、原版 101 技能手的材质。
//      注册的 mod shader 原样保留，只核对。取不到的计 missing：调用方把副本标成待修，下次取用时重试（MaterialFixState）。
//   2. 同义属性搬运：源 shader 还在（作者把它打进了包里）时，换之前读 _BaseMap / _BaseColor 等，换完写到 _MainTex / _Color；搬进来的贴图槽开对应关键字。
//   3. 贴图槽关键字：接了贴图的槽开游戏材质面板同样的关键字（_EmissionMap -> _EMISSION …），只对规则里的游戏角色 / 场景 shader、只开它编进去了的。
//   4. 渲染模式：源材质是裁剪 / 半透明（关键字、_Surface / _AlphaClip、渲染队列）时按目标 shader 的对应模式写好混合 / 深度 / 队列；
//      角色 shader 没有 alpha test 变体，裁剪退成写深度的半透明并警告。
//   5. 效果贴图：_FresnelAniTex 等空着时补游戏原版材质用的那张（effect_textures: game），护盾边缘光才有纹理。
//   6. normalize.shield_off（缺省开）：_EnableShield 写 0——原版材质全是 0，游戏在护盾时才打开；非 0 会让整个模型常亮成剪影。
//   7. material_props：作者在 json 里写的覆盖（最后做，以它为准）。
// 按角色的取值（描边）：同一个包里别的角色取值不同时，这个角色的副本换成克隆的材质再改，共享材质不动（MaterialDecl.NeedsClone）。
// 日志：GFDIAG mat owner=<类型>:<号> role=<角色> … 每个副本一行汇总；细节（shader-load / shader-missing / shader-props / material-no-maintex …）走作业的诊断出口。
using System;
using System.Linq;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;
using UnityEngine.Rendering;

namespace GFMod.Loader;

/// <summary>一次材质处理的作业：谁的、哪个角色、声明、每个材质的目标 shader 与 shader 的来源。</summary>
sealed class MaterialJob
{
    public string Owner;                                                    // hero:540 / weapon:1903 / monster:50011 / map:9001 / fire:<包>
    public string Role;                                                     // 英雄角色、武器 / 怪物的模板预制体名、地图的预制体
    public ICollection<string> Roles = Array.Empty<string>();              // 同一个包里的全部角色（判断要不要克隆）
    public MaterialDecl Decl = MaterialDecl.Empty;
    /// <summary>材质（去掉后缀的名字、当前 shader）-> 目标 shader 名；null 表示保留现有的（它可用）。</summary>
    public Func<string, Shader, string> Target;
    public Func<string, bool> IsModShader = _ => false;                    // 注册的 mod shader：保留并核对
    public Func<string, HeroModelSpec.ShaderSource> SourceOf;               // shader 名 -> 来源（英雄的 shaders 表）；null 用规则里的默认表
    public Shader Fallback;                                                 // 按名字取不到时用的（武器 / 怪物：模板的主 shader）
    public Action<string, string, int> Diag = ModMaterials.Diag;
}

/// <summary>一次处理的结果（日志汇总、待修判定）。</summary>
sealed class MaterialResult
{
    public int Fixed, Missing, Kept, Moved, Keywords, Render, Effects, ShieldOff, Props, Outline, Clones, NoMainTex, ProbesOff;
    public readonly Dictionary<string, int> Targets = new(StringComparer.Ordinal);
    public readonly Dictionary<string, int> Profiles = new(StringComparer.Ordinal);
    public readonly List<string> Notes = new();
    public readonly List<string> Normalized = new();     // 规范化改了的值：材质.属性:旧->新
    public readonly List<string> Converted = new();      // 通道转换：材质:源->目标
    public readonly List<string> Shading = new();        // 着色法线：网格:通道(旧余弦->1)
    public float? OutlineWidth;
    public bool Cloned;

    public string Summary()
    {
        var t = new List<string>();
        foreach (var kv in Targets) t.Add($"{Short(kv.Key)}x{kv.Value}");
        return $"shaders=[{string.Join(",", t)}] fixed={Fixed} kept={Kept} missing={Missing} moved={Moved} keywords={Keywords} render={Render} " +
               $"effects={Effects} shield_off={ShieldOff} props={Props} outline={(OutlineWidth == null ? "-" : OutlineWidth.Value.ToString("0.####", CultureInfo.InvariantCulture))}" +
               $"x{Outline} cloned={(Cloned ? "yes" : "no")}x{Clones} no_maintex={NoMainTex} light_probes_off={ProbesOff} profile=[{Join(Profiles)}] " +
               $"normalized=[{string.Join(",", Normalized)}] converted=[{string.Join(",", Converted)}] shading_normals=[{string.Join(",", Shading)}]";
    }

    static string Join(Dictionary<string, int> d)
    {
        var parts = new List<string>();
        foreach (var kv in d) parts.Add($"{kv.Key}x{kv.Value}");
        return string.Join(",", parts);
    }

    static string Short(string s)
    {
        var i = s.LastIndexOf('/');
        return i >= 0 ? s.Substring(i + 1) : s;
    }
}

static class ModMaterials
{
    static MaterialRules Rules => MaterialRules.Default;
    static readonly Dictionary<string, int> diagCount = new(StringComparer.Ordinal);

    /// <summary>缺省的诊断出口：GFDIAG mat &lt;键&gt; …（同一个键最多 max 行）。</summary>
    public static void Diag(string key, string text, int max = 6) => Line(key, $"GFDIAG mat {key} {text}", max);

    static void Line(string key, string line, int max)
    {
        diagCount.TryGetValue(key, out var n);
        if (n >= max) return;
        diagCount[key] = n + 1;
        Plugin.L.LogMessage(line);
    }

    // ---------------------------------------------------------------- 主流程

    static readonly Dictionary<(IntPtr, string), Material> clones = new();

    /// <summary>处理一个预制体副本上全部渲染器的材质（共享材质改一次，按角色的取值需要时用克隆）。返回结果并记一行 GFDIAG mat 汇总。</summary>
    public static MaterialResult Fix(GameObject go, MaterialJob job)
    {
        var res = new MaterialResult();
        if (go == null) return res;
        var renderers = go.GetComponentsInChildren<Renderer>(true);
        var seen = new HashSet<IntPtr>();
        foreach (var r in renderers)
        foreach (var m in r.sharedMaterials)
        {
            if (m == null || !seen.Add(m.Pointer)) continue;
            try { FixShared(m, job, res); }
            catch (Exception e) { job.Diag("mat-error", $"{job.Owner} role={job.Role} material={m.name}: {e.Message}", 5); }
        }

        // 渲染器同原版：关光照探针（原版英雄 / 武器 / 怪物的渲染器几乎全是 Off；Unity 缺省 BlendProbes，大厅烘焙的探针很亮 -> 整体发白）。
        // getter 被裁剪（读不到当前值），setter 在游戏里，每次都写
        if (job.Decl.LightProbesOff(Rules, job.Owner))
            foreach (var r in renderers)
            {
                try { r.lightProbeUsage = LightProbeUsage.Off; res.ProbesOff++; }
                catch (Exception e) { job.Diag("mat-error", $"{job.Owner} role={job.Role} renderer={r.name} light probes: {e.Message}", 3); break; }
            }

        // 着色法线：M1/Character 从切线、TempCharacter 从顶点色取（shading_normal），网格里没有就写一份平滑法线（网格副本）
        if (ShadingNormalsEnabled && job.Decl.ShadingNormalsAuto(Rules))
            foreach (var r in renderers)
            {
                try { FixShadingNormals(r, job, res); }
                catch (Exception e) { job.Diag("mat-error", $"{job.Owner} role={job.Role} renderer={r.name} shading normals: {e.Message}", 5); }
            }

        // 按角色的取值：描边
        var width = job.Decl.OutlineFor(job.Role, Rules);
        res.OutlineWidth = width;
        if (width != null)
        {
            var clone = job.Decl.NeedsClone(job.Role, job.Roles, Rules);
            res.Cloned = clone;
            foreach (var r in renderers)
            {
                var mats = r.sharedMaterials;
                var changed = false;
                for (var i = 0; i < mats.Length; i++)
                {
                    var m = mats[i];
                    if (m == null || !m.HasProperty("_OutlineWidth")) continue;
                    if (clone)
                    {
                        if (m.name.Contains(" (GFMod ")) { m.SetFloat("_OutlineWidth", width.Value); continue; }   // 重试时已经是克隆
                        var key = (m.Pointer, job.Owner + "/" + job.Role);
                        if (!clones.TryGetValue(key, out var c) || c == null)
                        {
                            c = UnityEngine.Object.Instantiate<Material>(m);
                            c.name = MaterialRules.BaseName(m.name) + " (GFMod " + job.Role + ")";
                            c.hideFlags = HideFlags.DontUnloadUnusedAsset;
                            clones[key] = c;
                            res.Clones++;
                        }

                        c.SetFloat("_OutlineWidth", width.Value);
                        mats[i] = c;
                        changed = true;
                    }
                    else m.SetFloat("_OutlineWidth", width.Value);

                    res.Outline++;
                }

                if (changed) r.sharedMaterials = mats;
            }
        }

        Line("summary/" + job.Owner + "/" + job.Role, $"GFDIAG mat owner={job.Owner} role={job.Role} {res.Summary()}", 4);
        foreach (var n in res.Notes) job.Diag("mat-note", $"{job.Owner} role={job.Role} {n}", 12);
        return res;
    }

    static void FixShared(Material m, MaterialJob job, MaterialResult res)
    {
        var baseName = MaterialRules.BaseName(m.name);
        var cur = m.shader;
        var want = job.Target?.Invoke(baseName, cur);
        string target;
        if (want == null)
        {
            if (cur == null || !cur.isSupported) { res.Missing++; job.Diag("shader-missing", $"{job.Owner} material={m.name}: shader unusable and no target", 10); return; }
            target = cur.name;                                                // 现有 shader 可用：只做属性处理
        }
        else if (job.IsModShader(want))
        {
            if (cur != null && cur.name == want && cur.isSupported) res.Kept++;
            else
            {
                res.Missing++;
                job.Diag("mod-shader-broken", $"{job.Owner} material={m.name} shader={want}: material has {(cur == null ? "no shader" : cur.name + (cur.isSupported ? "" : " (unsupported)"))}", 10);
            }

            ApplyProps(m, job, res, want);                                    // mod shader 也吃覆盖（作者知道它有哪些属性）
            return;
        }
        else
        {
            var real = GameShader(want, job) ?? job.Fallback;
            if (real == null)
            {
                res.Missing++;
                job.Diag("shader-missing", $"{job.Owner} material={m.name} shader={want}: not found in the game (shader table, Shader.Find and game assets)", 10);
                return;
            }

            target = real.name;
            if (cur == null || real.Pointer != cur.Pointer)
            {
                var srcKeywords = (string[])m.shaderKeywords ?? Array.Empty<string>();
                var srcQueue = m.renderQueue;
                var moves = ReadMoves(m, cur, job);
                m.shader = real;
                WriteMoves(m, moves, job, res);
                ApplyRender(m, job, res, srcKeywords, srcQueue, target);
            }

            res.Fixed++;
        }

        res.Targets.TryGetValue(target, out var cnt);
        res.Targets[target] = cnt + 1;
        SlotKeywords(m, target, res);
        Packed(m, target, job, res);
        Lighting(m, job, res);
        EffectTextures(m, job, res);
        if (job.Decl.ShieldOffFor(Rules) && m.HasProperty("_EnableShield") && m.GetFloat("_EnableShield") != 0f)
        {
            m.SetFloat("_EnableShield", 0f);
            res.ShieldOff++;
        }

        ApplyProps(m, job, res, target);
        Variant(m, target, job, res);
        if (m.HasProperty("_MainTex") && m.GetTexture("_MainTex") == null)
        {
            res.NoMainTex++;
            job.Diag("material-no-maintex", $"role={job.Role} material={m.name} shader={target}: _MainTex is empty, the material renders as plain _Color " +
                                            "(white by default); put the base color texture on _MainTex (see replace_model.md)", 10);
        }
    }

    // ---------------------------------------------------------------- 同义属性搬运

    sealed class PendingMove
    {
        public string From, To;
        public bool Texture, HasTo, ToEmpty;
        public Texture Tex;
        public Vector2 Scale, Offset;
        public Color Col;
    }

    static List<PendingMove> ReadMoves(Material m, Shader cur, MaterialJob job)
    {
        var list = new List<PendingMove>();
        if (cur == null || !cur.isSupported) return list;                     // 源 shader 断开（替身已丢弃）：读不到
        try
        {
            foreach (var mv in Rules.Moves)
            {
                if (!m.HasProperty(mv.From)) continue;
                var hasTo = m.HasProperty(mv.To);
                if (mv.Texture)
                {
                    var t = m.GetTexture(mv.From);
                    if (t == null) continue;
                    list.Add(new PendingMove { From = mv.From, To = mv.To, Texture = true, Tex = t, Scale = m.GetTextureScale(mv.From), Offset = m.GetTextureOffset(mv.From),
                                               HasTo = hasTo, ToEmpty = hasTo && m.GetTexture(mv.To) == null });
                }
                else list.Add(new PendingMove { From = mv.From, To = mv.To, Col = m.GetColor(mv.From), HasTo = hasTo });
            }
        }
        catch (Exception e) { job.Diag("shader-props-error", $"material={m.name}: {e.Message}", 5); }

        return list;
    }

    static void WriteMoves(Material m, List<PendingMove> moves, MaterialJob job, MaterialResult res)
    {
        if (moves.Count == 0) return;
        var done = new HashSet<string>(StringComparer.Ordinal);
        var moved = new List<string>();
        try
        {
            foreach (var mv in moves)
            {
                if (!m.HasProperty(mv.To) || !MaterialRules.ShouldMove(true, mv.HasTo, mv.ToEmpty, done.Contains(mv.To))) continue;
                if (mv.Texture)
                {
                    m.SetTexture(mv.To, mv.Tex);
                    m.SetTextureScale(mv.To, mv.Scale);
                    m.SetTextureOffset(mv.To, mv.Offset);
                }
                else m.SetColor(mv.To, mv.Col);

                done.Add(mv.To);
                moved.Add(mv.From + "->" + mv.To);
            }
        }
        catch (Exception e) { job.Diag("shader-props-error", $"material={m.name}: {e.Message}", 5); }

        res.Moved += moved.Count;
        if (moved.Count > 0) job.Diag("shader-props", $"role={job.Role} material={m.name} moved={string.Join(",", moved)}", 10);
    }

    /// <summary>接了贴图的槽开关键字（搬进来的也算）。</summary>
    static void SlotKeywords(Material m, string target, MaterialResult res)
    {
        if (!Rules.Shaders.ContainsKey(target)) return;                         // 只管游戏的角色 / 场景 shader（规则里有它编了哪些关键字）
        var slots = new List<string>();
        foreach (var slot in Rules.SlotKeywords.Keys)
            if (m.HasProperty(slot) && m.GetTexture(slot) != null) slots.Add(slot);
        foreach (var kw in Rules.KeywordsForSlots(slots, target))
        {
            if (m.IsKeywordEnabled(kw)) continue;
            m.EnableKeyword(kw);
            res.Keywords++;
        }
    }

    // ---------------------------------------------------------------- 着色法线（网格通道）

    /// <summary>加载器配置 [Diag] ModShadingNormals（缺省 true）；false 只用于对照实验：不写着色法线。</summary>
    public static bool ShadingNormalsEnabled = true;

    static readonly Dictionary<IntPtr, Mesh> shadingMeshes = new();
    const string ShadingSuffix = " (GFMod shading)";

    static List<(float, float, float)> L3(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Vector3> a)
    {
        var l = new List<(float, float, float)>(a?.Length ?? 0);
        if (a != null) for (var i = 0; i < a.Length; i++) l.Add((a[i].x, a[i].y, a[i].z));
        return l;
    }

    /// <summary>
    ///     渲染器的材质要的着色法线通道（M1/Character -> 切线，TempCharacter -> 顶点色）不像法线（没有，或平均余弦低于 keep_if_mean_cos_above）时：
    ///     复制网格、写入平滑法线、换到渲染器上（同一个网格只复制一次）。网格不可读（导入时没开 Read/Write）只记提示。
    /// </summary>
    static void FixShadingNormals(Renderer r, MaterialJob job, MaterialResult res)
    {
        var need = new HashSet<string>(StringComparer.Ordinal);
        foreach (var m in r.sharedMaterials)
            if (m != null && m.shader != null && Rules.ShadingChannels.TryGetValue(m.shader.name, out var ch)) need.Add(ch);
        if (need.Count == 0) return;
        var smr = r.TryCast<SkinnedMeshRenderer>();
        var mf = smr == null ? r.GetComponent<MeshFilter>() : null;
        var mesh = smr != null ? smr.sharedMesh : mf?.sharedMesh;
        if (mesh == null || mesh.name.EndsWith(ShadingSuffix, StringComparison.Ordinal)) return;
        if (shadingMeshes.TryGetValue(mesh.Pointer, out var done) && done != null)
        {
            if (smr != null) smr.sharedMesh = done; else mf.sharedMesh = done;
            res.Shading.Add($"{mesh.name}:cached");
            return;
        }

        if (!mesh.isReadable)
        {
            res.Notes.Add($"renderer={r.name} mesh={mesh.name}: 网格不可读（导入时没开 Read/Write），写不了着色法线（{string.Join("/", need)}）；" +
                          "游戏角色 shader 从这个通道取光照法线，模型会是一层平的亮色——重新打包时开 Read/Write，或用平台的 Unity 入口");
            return;
        }

        var normals = L3(mesh.normals);
        if (normals.Count == 0) { res.Notes.Add($"renderer={r.name} mesh={mesh.name}: 网格没有法线，写不了着色法线"); return; }
        var write = new List<(string Channel, float? Cos)>();
        foreach (var ch in need)
        {
            float? cos;
            if (ch == "tangent")
            {
                var t = mesh.tangents;
                var l = new List<(float, float, float)>(t?.Length ?? 0);
                if (t != null) for (var i = 0; i < t.Length; i++) l.Add((t[i].x, t[i].y, t[i].z));
                cos = ShadingNormals.MeanCos(l, normals);
            }
            else
            {
                var c = mesh.colors;
                var l = new List<(float, float, float)>(c?.Length ?? 0);
                if (c != null) for (var i = 0; i < c.Length; i++) l.Add(ShadingNormals.FromColor(c[i].r, c[i].g, c[i].b));
                cos = ShadingNormals.MeanCos(l, normals);
            }

            if (ShadingNormals.NeedsWrite(cos, Rules.ShadingKeepCos)) write.Add((ch, cos));
        }

        if (write.Count == 0) return;
        var smooth = ShadingNormals.Smooth(L3(mesh.vertices), normals);
        var copy = UnityEngine.Object.Instantiate<Mesh>(mesh);
        copy.name = mesh.name + ShadingSuffix;
        copy.hideFlags = HideFlags.DontUnloadUnusedAsset;
        foreach (var (ch, cos) in write)
        {
            if (ch == "tangent")
            {
                var t = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Vector4>(smooth.Length);
                for (var i = 0; i < smooth.Length; i++) t[i] = new Vector4(smooth[i].X, smooth[i].Y, smooth[i].Z, 1f);
                copy.tangents = t;
            }
            else
            {
                var c = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Color>(smooth.Length);
                for (var i = 0; i < smooth.Length; i++) c[i] = new Color(smooth[i].X * 0.5f + 0.5f, smooth[i].Y * 0.5f + 0.5f, smooth[i].Z * 0.5f + 0.5f, 1f);
                copy.colors = c;
            }

            res.Shading.Add($"{mesh.name}:{ch}({(cos == null ? "none" : F(cos.Value))}->smooth)");
        }

        shadingMeshes[mesh.Pointer] = copy;
        if (smr != null) smr.sharedMesh = copy; else mf.sharedMesh = copy;
    }

    // ---------------------------------------------------------------- 角色 shader 的打包贴图、金属度 / 光滑度缺省、光照档位

    static string F(float v) => v.ToString("0.###", CultureInfo.InvariantCulture);

    static void SetNormalized(Material m, string prop, float value, MaterialJob job, MaterialResult res)
    {
        if (!m.HasProperty(prop) || job.Decl.Declares(m.name, prop)) return;
        var old = m.GetFloat(prop);
        if (Math.Abs(old - value) < 1e-4f) return;
        m.SetFloat(prop, value);
        res.Normalized.Add($"{MaterialRules.BaseName(m.name)}.{prop}:{F(old)}->{F(value)}");
    }

    /// <summary>
    ///     角色 shader（M1/Character、TempCharacter）只采样打包贴图 _OcclusionMap（R 金属、G 遮蔽、B 自发光遮罩、A 光滑）：
    ///     只有 _MetallicGlossMap（Standard / URP 习惯）就接到 _OcclusionMap、遮蔽强度写 0；有打包贴图开 _METALLICSPECGLOSSMAP + _OCCLUSIONMAP；
    ///     开着 _EMISSION 却没有打包贴图（B 遮罩取白贴图 = 整个模型按底色自发光）就关掉；没有打包贴图时金属度 / 光滑度按材质预设（pbr_defaults）。
    /// </summary>
    static void Packed(Material m, string target, MaterialJob job, MaterialResult res)
    {
        if (!Rules.IsPacked(target)) return;
        var slot = Rules.PackedSlot;
        var mirror = Rules.PackedMirror;
        var hasPacked = m.HasProperty(slot) && m.GetTexture(slot) != null;
        var hasMg = m.HasProperty(mirror) && m.GetTexture(mirror) != null;
        var emission = m.IsKeywordEnabled(Rules.EmissionKeyword);
        var plan = MaterialRules.PlanPacked(hasPacked, hasMg, emission);
        var name = MaterialRules.BaseName(m.name);
        if (plan.MirrorToPacked)
        {
            m.SetTexture(slot, m.GetTexture(mirror));
            m.SetTextureScale(slot, m.GetTextureScale(mirror));
            m.SetTextureOffset(slot, m.GetTextureOffset(mirror));
            res.Converted.Add($"{name}:{mirror}->{slot}");
        }

        if (plan.ZeroOcclusion) SetNormalized(m, Rules.OcclusionStrength, 0f, job, res);
        if (plan.KeywordsOn)
            foreach (var kw in Rules.PackedKeywords)
                if (!m.IsKeywordEnabled(kw)) { m.EnableKeyword(kw); res.Keywords++; }
        if (plan.EmissionOff && !job.Decl.Declares(m.name, Rules.EmissionKeyword))
        {
            m.DisableKeyword(Rules.EmissionKeyword);
            res.Normalized.Add($"{name}.{Rules.EmissionKeyword}:on->off");
            res.Notes.Add($"material={m.name}: 角色 shader 的自发光取打包贴图 _OcclusionMap 的 B 通道作遮罩（_EmissionMap 不被采样），没有打包贴图时开 _EMISSION 会让整个模型按底色自发光，已关掉；" +
                          "要局部发光把遮罩做进打包贴图的 B 通道（gfassets.pbr 构建期转换会做）");
        }

        if (plan.UseFloats && job.Decl.PbrDefaultsFor(Rules))
        {
            var (profile, values) = Rules.ProfileFor(m.name, job.Decl.PropsFor(m.name)?.Profile);
            res.Profiles.TryGetValue(profile, out var n);
            res.Profiles[profile] = n + 1;
            foreach (var kv in values) SetNormalized(m, kv.Key, kv.Value, job, res);
        }
    }

    /// <summary>normalize.lighting = vanilla（英雄缺省）：光照档位取原版 101_Body 的（_MainLightIntensity 0.83、_ReflectionRatio 1.3、不接收阴影）。</summary>
    static void Lighting(Material m, MaterialJob job, MaterialResult res)
    {
        if (!job.Decl.VanillaLighting(Rules, job.Owner)) return;
        foreach (var kv in Rules.LightingVanillaFloats) SetNormalized(m, kv.Key, kv.Value, job, res);
        foreach (var kw in Rules.LightingVanillaKeywords)
            if (!job.Decl.Declares(m.name, kw) && !m.IsKeywordEnabled(kw))
            {
                m.EnableKeyword(kw);
                res.Normalized.Add($"{MaterialRules.BaseName(m.name)}.{kw}:off->on");
            }
    }

    /// <summary>关键字补齐到目标 shader 编进去的组合（规则 variant_rules；例如 TempCharacter 的打包贴图要连 _EMISSION 一起开，补开的 _EMISSION 把 _EmissionColor 写黑）。</summary>
    static void Variant(Material m, string target, MaterialJob job, MaterialResult res)
    {
        var declared = job.Decl.PropsFor(m.name)?.Keywords;
        var enabled = new List<string>();
        foreach (var k in Rules.VariantKeywords)
            if (m.IsKeywordEnabled(k)) enabled.Add(k);
        var snap = Rules.SnapVariant(target, enabled, slot => m.HasProperty(slot) && m.GetTexture(slot) != null, declared);
        if (snap == null) return;
        var (add, remove) = snap.Value;
        var name = MaterialRules.BaseName(m.name);
        if (add.Count == 0 && remove.Count == 0)
        {
            res.Notes.Add($"material={m.name}: 关键字 [{string.Join(",", enabled)}] 不是 {target} 编进去的组合，也补不齐（作者声明的关键字不改），Unity 会退到别的变体");
            return;
        }

        foreach (var k in add)
        {
            m.EnableKeyword(k);
            res.Normalized.Add($"{name}.{k}:off->on(variant)");
            if (!Rules.VariantOnAdd.TryGetValue(k, out var side)) continue;
            foreach (var kv in side.Floats) SetNormalized(m, kv.Key, kv.Value, job, res);
            foreach (var kv in side.Vectors)
                if (m.HasProperty(kv.Key) && !job.Decl.Declares(m.name, kv.Key))
                {
                    m.SetVector(kv.Key, new Vector4(At(kv.Value, 0), At(kv.Value, 1), At(kv.Value, 2), At(kv.Value, 3, 1f)));
                    res.Normalized.Add($"{name}.{kv.Key}:->[{string.Join("/", kv.Value.Select(F))}]");
                }
        }

        foreach (var k in remove)
        {
            m.DisableKeyword(k);
            res.Normalized.Add($"{name}.{k}:on->off(variant)");
        }
    }

    // ---------------------------------------------------------------- 渲染模式

    static void ApplyRender(Material m, MaterialJob job, MaterialResult res, string[] srcKeywords, int srcQueue, string target)
    {
        var props = job.Decl.PropsFor(m.name);
        var mode = props?.Render != null
            ? MaterialRules.ParseRender(props.Render)
            : Rules.Detect(srcKeywords, srcQueue, m.HasProperty("_Surface") ? m.GetFloat("_Surface") : (float?)null,
                           m.HasProperty("_AlphaClip") ? m.GetFloat("_AlphaClip") : (float?)null);
        if (mode == MaterialRules.Mode.Unknown || (mode == MaterialRules.Mode.Opaque && props?.Render == null))
        {
            if (Rules.LooksCutout(m.name))
                res.Notes.Add($"material={m.name}: 名字像裁剪类（头发 / 睫毛 …）但源材质不是裁剪模式，按不透明画；需要的话在 material_props 里写 \"render\": \"cutout\"");
            return;
        }

        SetMode(m, mode, target, res);
    }

    static void SetMode(Material m, MaterialRules.Mode mode, string target, MaterialResult res)
    {
        var (name, warning) = Rules.Plan(mode, target);
        if (name == null) return;
        var s = Rules.Modes[name];
        foreach (var kv in s.Floats)
            if (m.HasProperty(kv.Key)) m.SetFloat(kv.Key, kv.Value);
        if (s.Keyword != null) m.EnableKeyword(s.Keyword);
        else
            foreach (var kw in Rules.CutoutKeywords) m.DisableKeyword(kw);
        m.renderQueue = s.Queue;
        res.Render++;
        if (warning != null) res.Notes.Add($"material={m.name}: {warning}");
    }

    // ---------------------------------------------------------------- 效果贴图

    static readonly Dictionary<string, Texture> effectTextures = new(StringComparer.Ordinal);

    static void EffectTextures(Material m, MaterialJob job, MaterialResult res)
    {
        if (!job.Decl.UseGameEffectTextures(Rules)) return;
        foreach (var kv in Rules.EffectTextures)
        {
            if (!m.HasProperty(kv.Key) || m.GetTexture(kv.Key) != null) continue;
            var t = EffectTexture(kv.Value, job);
            if (t == null) continue;
            m.SetTexture(kv.Key, t);
            res.Effects++;
        }
    }

    /// <summary>游戏原版材质用的效果贴图（Res/Effects/Res/materials_change/…，游戏自己也按路径载入它们）。取不到不缓存，下次再试。</summary>
    static Texture EffectTexture(string path, MaterialJob job)
    {
        if (effectTextures.TryGetValue(path, out var t) && t != null) return t;
        try
        {
            t = GameCoder.Engine.DYResourceManager.Load(path, Il2CppInterop.Runtime.Il2CppType.Of<Texture2D>())?.TryCast<Texture>();
        }
        catch (Exception e) { job.Diag("effect-texture-error", $"path={path}: {e.Message}", 3); }

        if (t == null)
        {
            job.Diag("effect-texture-missing", $"path={path}: the game returned nothing (will retry)", 3);
            return null;
        }

        t.hideFlags |= HideFlags.DontUnloadUnusedAsset;
        return effectTextures[path] = t;
    }

    // ---------------------------------------------------------------- 覆盖

    static void ApplyProps(Material m, MaterialJob job, MaterialResult res, string target)
    {
        var p = job.Decl.PropsFor(m.name);
        if (p == null || p.Empty) return;
        foreach (var kv in p.Floats)
            if (m.HasProperty(kv.Key)) m.SetFloat(kv.Key, kv.Value);
            else res.Notes.Add($"material={m.name}: {target} 没有属性 {kv.Key}，覆盖跳过");
        foreach (var kv in p.Vectors)
            if (m.HasProperty(kv.Key)) m.SetVector(kv.Key, new Vector4(At(kv.Value, 0), At(kv.Value, 1), At(kv.Value, 2), At(kv.Value, 3, 1f)));
            else res.Notes.Add($"material={m.name}: {target} 没有属性 {kv.Key}，覆盖跳过");
        foreach (var kv in p.Keywords)
            if (kv.Value) m.EnableKeyword(kv.Key);
            else m.DisableKeyword(kv.Key);
        if (p.Render != null) SetMode(m, MaterialRules.ParseRender(p.Render), target, res);
        res.Props++;
    }

    static float At(float[] a, int i, float dflt = 0f) => a != null && i < a.Length ? a[i] : dflt;

    // ---------------------------------------------------------------- 游戏 shader

    static readonly Dictionary<string, Shader> gameShaders = new(StringComparer.Ordinal);
    static readonly HashSet<string> loadedRefs = new(StringComparer.OrdinalIgnoreCase);

    /// <summary>
    ///     兜底用的原版资源：101 的技能手（材质就是 Lightweight Render Pipeline/M1/Character）。只在按表取不到（游戏的 shader 包换了名字又找不到）时才用：
    ///     经游戏自己的资源管理器载入它，从它的材质上拿 shader。
    /// </summary>
    static readonly string[] ShaderSources = { "Res/Characters/Hero/101/101" };

    /// <summary>
    ///     按名字取游戏的 shader：缓存 → 游戏 shader 表（作业给的表，或规则里的默认表：包名 + 包里的资源路径，在游戏已载入的包里按路径 LoadAsset）
    ///     → Shader.Find → 兜底（原版 101 技能手的材质）。都没有返回 null（调用方计 missing，副本待修、下次取用时重试）。
    ///     Shader.Find 不可靠：shader 只在引用它的材质被载入时才进内存（游戏没有 shader 预热），大厅刚建好时找不到。
    /// </summary>
    public static Shader GameShader(string name, MaterialJob job)
    {
        if (string.IsNullOrEmpty(name)) return null;
        if (gameShaders.TryGetValue(name, out var cached) && cached != null) return cached;
        string bundle = null, asset = null;
        var src = job.SourceOf?.Invoke(name);
        if (src?.GameBundle != null) { bundle = src.GameBundle; asset = src.GameAsset; }
        else if (Rules.Shaders.TryGetValue(name, out var info)) { bundle = info.Bundle; asset = info.Asset; }
        var s = bundle != null ? FromGameBundle(bundle, asset, name, job) : null;
        var via = "table";
        if (s == null && !name.StartsWith("Hidden/", StringComparison.Ordinal)) { s = Shader.Find(name); via = "find"; }
        if (s == null || !s.isSupported) { s = FromReferenceAsset(name, job); via = "fallback-101"; }
        if (s == null) return null;
        job.Diag("shader-load", $"shader={name} via={via}", 10);
        return gameShaders[name] = s;
    }

    static readonly Dictionary<string, AssetBundle> gameBundles = new(StringComparer.OrdinalIgnoreCase);

    /// <summary>
    ///     游戏已载入的资源包（按包名）。游戏启动时异步载入 manifest 里的全部包（DYAssetBundleLoader.LoadAssetBundles，IDA 0x1813847a0），
    ///     shader 包 data468 也在其中；但它不进 DYResourceManager.resAssetBundles（那张表按包里第一个 "res/" 条目的目录登记，
    ///     data468 的条目都是 assets/... 与 shader/preloadshader，SaveAssetBundle 0x181389a60），所以经 DYResourceManager.Load 取不到。
    ///     这里在已载入的 AssetBundle 对象里按名字找（Resources.FindObjectsOfTypeAll），不重复 LoadFromFile（Unity 会拒绝同一个包载两次）。
    /// </summary>
    static AssetBundle GameBundle(string bundleName, string asset, MaterialJob job)
    {
        if (gameBundles.TryGetValue(bundleName, out var cached) && cached != null) return cached;
        var all = Resources.FindObjectsOfTypeAll(Il2CppInterop.Runtime.Il2CppType.Of<AssetBundle>());
        AssetBundle byAsset = null;
        for (var i = 0; i < all.Length; i++)
        {
            var ab = all[i]?.TryCast<AssetBundle>();
            if (ab == null) continue;
            if (string.Equals(ab.name, bundleName, StringComparison.OrdinalIgnoreCase)) return gameBundles[bundleName] = ab;
            if (byAsset == null && asset != null && Contains(ab.GetAllAssetNames(), asset)) byAsset = ab;
        }

        if (byAsset != null)
        {
            job.Diag("shader-bundle-renamed", $"bundle {bundleName} not loaded under that name; {asset} found in {byAsset.name}", 3);
            gameBundles[bundleName] = byAsset;
        }

        return byAsset;
    }

    static bool Contains(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStringArray names, string asset)
    {
        if (names == null) return false;
        for (var i = 0; i < names.Length; i++)
            if (string.Equals(names[i], asset, StringComparison.OrdinalIgnoreCase)) return true;
        return false;
    }

    static Shader FromGameBundle(string bundleName, string asset, string name, MaterialJob job)
    {
        try
        {
            var ab = GameBundle(bundleName, asset, job);
            if (ab == null)
            {
                job.Diag("shader-bundle-not-loaded", $"shader={name} bundle={bundleName}: no loaded AssetBundle by that name or containing {asset}", 3);
                return null;
            }

            var sh = ab.LoadAsset(asset, Il2CppInterop.Runtime.Il2CppType.Of<Shader>())?.TryCast<Shader>();
            if (sh == null) job.Diag("shader-asset-missing", $"shader={name} bundle={bundleName} asset={asset}: LoadAsset returned nothing", 3);
            else if (sh.name != name) job.Diag("shader-asset-mismatch", $"bundle={bundleName} asset={asset}: expected {name}, got {sh.name}", 3);
            if (sh == null || sh.name != name || !sh.isSupported) return null;
            sh.hideFlags |= HideFlags.DontUnloadUnusedAsset;     // 切场景的 Resources.UnloadUnusedAssets 不卸它（预制体副本一直引用着）
            return sh;
        }
        catch (Exception e)
        {
            job.Diag("shader-bundle-error", $"shader={name} bundle={bundleName}: {e.Message}", 3);
            return null;
        }
    }

    static Shader FromReferenceAsset(string name, MaterialJob job)
    {
        foreach (var path in ShaderSources)
        {
            if (!loadedRefs.Add(path)) continue;                 // 每个原版资源只载一次
            GameObject src = null;
            try { src = GameCoder.Engine.DYResourceManager.Load(path, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>(); }
            catch (Exception e) { job.Diag("shader-source-error", $"path={path}: {e.Message}", 3); }
            if (src == null)
            {
                loadedRefs.Remove(path);                         // 资源管理器还没就绪：下次再试
                job.Diag("shader-source-missing", $"path={path}: the game returned nothing", 3);
                continue;
            }

            var n = 0;
            foreach (var r in src.GetComponentsInChildren<Renderer>(true))
            foreach (var m in r.sharedMaterials)
            {
                var sh = m == null ? null : m.shader;
                if (sh == null || !sh.isSupported || gameShaders.ContainsKey(sh.name)) continue;
                gameShaders[sh.name] = sh;
                n++;
            }

            job.Diag("shader-source", $"path={path}: {n} shader(s) taken from the game asset", 3);
        }

        return gameShaders.TryGetValue(name, out var s) ? s : null;
    }

    /// <summary>模板预制体上的主 shader：优先角色类（M1/Character、M1/TempCharacter），否则第一个可用的。武器 / 怪物的资源包预制体材质坏了时用它。</summary>
    public static Shader TemplateShader(GameObject template)
    {
        Shader first = null;
        if (template == null) return null;
        foreach (var r in template.GetComponentsInChildren<Renderer>(true))
        foreach (var m in r.sharedMaterials)
        {
            var sh = m == null ? null : m.shader;
            if (sh == null || !sh.isSupported) continue;
            if (CharacterMaterials.Classify(sh.name, null) == CharacterMaterials.Kind.Character) return sh;
            first ??= sh;
        }

        return first;
    }

    /// <summary>材质的 shader 能不能直接用（不是空、显卡支持、不是错误 shader）。</summary>
    public static bool Usable(Shader s) => s != null && s.isSupported && !s.name.StartsWith("Hidden/", StringComparison.Ordinal);
}
