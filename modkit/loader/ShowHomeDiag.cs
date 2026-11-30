// 从零英雄在大厅 / 主界面 / 选人界面的展示模型的材质诊断（只读，不改游戏行为）。
//
// 实机：主界面模型整体发白（像一层剪影）。IDA 核对过游戏对这些模型不做任何"剪影 / 未拥有 / 加载中"的材质处理：
//   主界面 PC3DModeTransManager.ShowCurHeroModel（0x180cc6650）只实例化 HandModelFile + "_Show_Home" 并 SetActive；
//   组队大厅 UIModelCtrl.CreateTeamHero3DModel（0x1811c56f0）实例化 ModelFile（_Body）、整树设第 9 层；
//   PCTeamerInfo_Logic.ShowPreTeamerInfo（0x180c30d30）对"预备队友"MaterialCtrl.AddAlphaReason(0.5)，ShowTeamerInfo（0x180c310c0）RemoveAlphaReason，
//   最终 SetAlpha（0x1807de200）只改 _Color 的 alpha；MaterialCtrl 的边缘光 / 护盾 / 菲涅尔 / 状态效果的调用方全是战斗里的（OCMat / Weapon / Bolt 行为）。
// 所以白色来自材质自己的取值（M1/Character 前向 pass：底色 _MainTex × _Color，_EnableShield ≠ 0 时整体叠加 _EdgeColor，开 _EMISSION 时加自发光），
// 这里把模型显示出来那一刻实例材质上的这些值写进日志（GFDIAG hero-scratch show-home / team-body），对照 gfmod build 的离线提示；
// 另外（只读、只输出数字）：mat-diff 全部 shader 属性 / 关键字 / 渲染队列 / pass 开关与原版 101 同角色身体材质逐项对比（只列不同的，lit=yes 是前向 pass 光照读的），
// mat-sample 网格 UV 范围 / 不同值个数与底色贴图在用到的 UV 处的平均色（贴图不可读时 Blit 到 RenderTexture 再 ReadPixels），mat-env 渲染器与场景的光照环境（能读到的部分）。
using System;
using System.Collections.Generic;
using System.Globalization;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class ShowHomeDiag
{
    static readonly HashSet<string> done = new(StringComparer.Ordinal);

    static string F(float v) => v.ToString("0.###", CultureInfo.InvariantCulture);

    static string C(Color c) => $"{F(c.r)}/{F(c.g)}/{F(c.b)}/{F(c.a)}";

    /// <summary>一个材质里会让模型发白的取值：shader、底色贴图（名字 / 尺寸 / 格式）、_Color、_EnableShield 与 _EdgeColor、自发光、关键字、透明、渲染队列。</summary>
    public static string Describe(Material m)
    {
        if (m == null) return "null";
        var parts = new List<string> { $"material={m.name}", $"shader={(m.shader != null ? m.shader.name : "null")}" };
        try
        {
            if (m.HasProperty("_MainTex"))
            {
                var t = m.GetTexture("_MainTex");
                var t2 = t?.TryCast<Texture2D>();
                parts.Add(t == null ? "main=none" : $"main={t.name}:{t.width}x{t.height}{(t2 != null ? ":" + t2.format : "")}");
            }
            if (m.HasProperty("_Color")) parts.Add("color=" + C(m.GetColor("_Color")));
            if (m.HasProperty("_EnableShield")) parts.Add("shield=" + F(m.GetFloat("_EnableShield")));
            if (m.HasProperty("_EdgeColor")) parts.Add("edge=" + C(m.GetColor("_EdgeColor")));
            if (m.HasProperty("_EmissionColor")) parts.Add("emission=" + C(m.GetColor("_EmissionColor")));
            if (m.HasProperty("_EmissionMap")) parts.Add("emission_map=" + (m.GetTexture("_EmissionMap")?.name ?? "none"));
            if (m.HasProperty("_Surface")) parts.Add("surface=" + F(m.GetFloat("_Surface")));
            parts.Add("kw=" + string.Join(",", (string[])m.shaderKeywords ?? Array.Empty<string>()));
            parts.Add("rq=" + m.renderQueue);
        }
        catch (Exception e) { parts.Add("error=" + e.Message); }
        return string.Join(" ", parts);
    }

    /// <summary>某个展示模型（实例）上全部渲染器的材质；同一英雄同一场景只记一次。另记 mat-diff / mat-sample / mat-env（只读、只输出数字）。</summary>
    public static void Dump(string key, int sid, GameObject go, string role)
    {
        if (go == null || !done.Add(key + "/" + sid + "/" + go.GetInstanceID())) return;
        if (sid >= Spec.Ranges.HeroMin && sid <= Spec.Ranges.HeroMax && (SwapVanillaMaterial || VanillaKeywords)) Safe(() => Experiment(go, role), "mat-exp");   // 只对 mod 英雄做
        var rs = go.GetComponentsInChildren<Renderer>(true);
        HeroScratch.Diag(key, $"hero={sid} model={go.name} active={go.activeInHierarchy} layer={go.layer} renderers={rs.Length}", 8);
        foreach (var r in rs)
        foreach (var m in r.sharedMaterials)
            HeroScratch.Diag(key, $"hero={sid} renderer={r.name} enabled={r.enabled} {Describe(m)}", 24);
        foreach (var r in rs)
        {
            var mats = r.sharedMaterials;
            for (var i = 0; i < mats.Length; i++)
            {
                if (mats[i] == null) continue;
                Safe(() => MatDiff(role, r, mats[i]), "mat-diff");
                Safe(() => MatSample(role, r, mats[i]), "mat-sample");
            }

            Safe(() => MatEnv(role, r), "mat-env");
        }

        Safe(() => MatComp(role, go), "mat-comp");
    }

    // ---------------------------------------------------------------- 对照实验（加载器配置 [Diag]，缺省都关）

    public static bool SwapVanillaMaterial, VanillaKeywords;
    static Texture2D neutralPacked;

    /// <summary>金属 0、遮蔽 1、自发光遮罩 0、光滑 0.5 的打包贴图（线性，4x4）。</summary>
    static Texture2D NeutralPacked()
    {
        if (neutralPacked != null) return neutralPacked;
        var t = new Texture2D(4, 4, TextureFormat.RGBA32, false, true) { name = "gfmod_neutral_packed", hideFlags = HideFlags.DontUnloadUnusedAsset };
        var px = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Color>(16);
        for (var i = 0; i < 16; i++) px[i] = new Color(0f, 1f, 0f, 0.5f);
        t.SetPixels(px);
        t.Apply();
        return neutralPacked = t;
    }

    static void Experiment(GameObject go, string role)
    {
        foreach (var r in go.GetComponentsInChildren<Renderer>(true))
        {
            var mats = r.sharedMaterials;
            for (var i = 0; i < mats.Length; i++)
            {
                var m = mats[i];
                if (m == null || m.shader == null) continue;
                var van = Vanilla(role, m.shader.name);
                if (van == null) { Out($"mat-exp role={role} renderer={r.name} material={m.name}: no vanilla material with shader {m.shader.name}"); continue; }
                if (SwapVanillaMaterial)
                {
                    mats[i] = van;
                    Out($"mat-exp role={role} renderer={r.name} swap_vanilla_material {m.name} -> {van.name}");
                    continue;
                }

                var c = UnityEngine.Object.Instantiate<Material>(m);
                c.name = MaterialRules.BaseName(m.name) + " (GFMod exp)";
                c.shaderKeywords = van.shaderKeywords;
                foreach (var slot in new[] { "_OcclusionMap", "_MetallicGlossMap" })
                    if (c.HasProperty(slot)) c.SetTexture(slot, NeutralPacked());
                foreach (var f in new[] { "_GlossMapScale", "_OcclusionStrength", "_MainLightIntensity", "_ReflectionRatio", "_ReceiveShadows" })
                    if (c.HasProperty(f) && van.HasProperty(f)) c.SetFloat(f, van.GetFloat(f));
                mats[i] = c;
                Out($"mat-exp role={role} renderer={r.name} vanilla_keywords material={c.name} kw={string.Join(",", (string[])c.shaderKeywords ?? Array.Empty<string>())} packed=metal0/occ1/smooth0.5");
            }

            r.sharedMaterials = mats;
        }
    }

    // ---------------------------------------------------------------- mat-comp：组件树、层、标签、渲染器设置、MaterialPropertyBlock

    /// <summary>MaterialPropertyBlock 没有枚举接口：按这些名字逐个读（光照属性 + 游戏可能按物体写的全局光照 / 描边量），非零的才列。</summary>
    static readonly string[] BlockProps =
    {
        "_Color", "_EmissionColor", "_EdgeColor", "_EnableShield", "_OverlayColor", "_MainLightIntensity", "_ReflectionRatio", "_Glossiness", "_Metallic",
        "_OutlineColor", "_OutlineWidth", "_MainLightColor", "_MainLightPosition", "_GlobalMainLightRatioOnCharacter", "_FresnelAniRatio", "_DissolveAmount", "_Alpha",
    };

    static string Comps(GameObject g)
    {
        var parts = new List<string>();
        foreach (var c in g.GetComponents<Component>())
            parts.Add(c == null ? "null" : c.GetIl2CppType().Name);
        return string.Join("+", parts);
    }

    static string Block(Renderer r)
    {
        var b = new MaterialPropertyBlock();
        r.GetPropertyBlock(b);
        var parts = new List<string>();
        foreach (var p in BlockProps)
        {
            var id = Shader.PropertyToID(p);
            var v = b.GetVector(id);
            if (v != Vector4.zero) parts.Add($"{p}={V(v)}");
            else if (b.GetFloat(id) != 0f) parts.Add($"{p}={F(b.GetFloat(id))}");
        }

        if (b.GetTexture(Shader.PropertyToID("_MainTex")) is { } t) parts.Add("_MainTex=" + t.name);
        return parts.Count == 0 ? "empty" : string.Join(",", parts);
    }

    static void CompTree(string role, string who, Transform t, string path, int depth, ref int n)
    {
        if (n++ > 80) return;
        var g = t.gameObject;
        var line = $"mat-comp role={role} who={who} node={(path.Length == 0 ? "<root>" : path)} active={g.activeSelf} layer={g.layer} tag={g.tag} comps={Comps(g)}";
        var r = g.GetComponent<Renderer>();
        if (r != null)
            line += $" sorting={r.sortingOrder} enabled={r.enabled} block={Block(r)}";
        var l = g.GetComponent<Light>();
        if (l != null) line += $" light={l.type}:{F(l.intensity)}:{C(l.color)}:range={F(l.range)}";
        Out(line);
        for (var i = 0; i < t.childCount; i++)
        {
            var ch = t.GetChild(i);
            CompTree(role, who, ch, path.Length == 0 ? ch.name : path + "/" + ch.name, depth + 1, ref n);
        }
    }

    /// <summary>我们的实例与原版 101 同角色预制体（只读资源，不实例化）的组件树逐节点列出；场景里正在显示的原版英雄渲染器另列（含 MaterialPropertyBlock）。</summary>
    static void MatComp(string role, GameObject go)
    {
        var n = 0;
        CompTree(role, "ours", go.transform, "", 0, ref n);
        var van = GameCoder.Engine.DYResourceManager.Load(VanillaPath(role), Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        n = 0;
        if (van != null) CompTree(role, "vanilla_prefab:" + VanillaPath(role), van.transform, "", 0, ref n);
        var k = 0;
        foreach (var r in UnityEngine.Object.FindObjectsOfType<Renderer>())
        {
            if (r == null || !r.name.StartsWith("hero_body_", StringComparison.Ordinal) || !r.gameObject.activeInHierarchy) continue;
            if (k++ >= 6) break;
            var root = r.transform.root;
            Out($"mat-comp role={role} who=vanilla_in_scene root={root.name} renderer={r.name} layer={r.gameObject.layer} tag={r.gameObject.tag} " +
                $"sorting={r.sortingOrder} block={Block(r)} root_comps={Comps(root.gameObject)}");
        }
    }

    static void Safe(Action a, string what)
    {
        try { a(); }
        catch (Exception e) { Plugin.L.LogMessage($"GFDIAG {what} error={e.GetType().Name}: {e.Message}"); }
    }

    static void Out(string line) => Plugin.L.LogMessage("GFDIAG " + line);

    // ---------------------------------------------------------------- mat-diff：全部 shader 属性与原版英雄身体材质逐项对比

    static string V(Vector4 v) => $"{F(v.x)}/{F(v.y)}/{F(v.z)}/{F(v.w)}";

    /// <summary>贴图：名字:宽x高:格式:wrap:mips=N:st=缩放x/缩放y/偏移x/偏移y（none 表示没接）。filterMode 的 getter 在游戏里被裁剪了（StrippedCheck），读不了。</summary>
    static string Tex(Material m, string prop)
    {
        var t = m.GetTexture(prop);
        if (t == null) return "none";
        var t2 = t.TryCast<Texture2D>();
        var st = $"{F(m.GetTextureScale(prop).x)}/{F(m.GetTextureScale(prop).y)}/{F(m.GetTextureOffset(prop).x)}/{F(m.GetTextureOffset(prop).y)}";
        return $"{t.name}:{t.width}x{t.height}:{(t2 != null ? t2.format.ToString() : "?")}:{t.wrapMode}:mips={(t2 != null ? t2.mipmapCount : 0)}:st={st}";
    }

    /// <summary>材质快照：shader 属性表（规则文件里的游戏 shader 属性，按类型读）全部取值、关键字、渲染队列。
    ///     pass 开关读不了：Material.GetShaderPassEnabled 在游戏里被裁剪了（StrippedCheck）；游戏只在半透明时用 SetShaderPassEnabled 关 SHADOWCASTER / OutLine / HideOutLine。</summary>
    public static Dictionary<string, string> Snapshot(Material m)
    {
        var d = new Dictionary<string, string>(StringComparer.Ordinal);
        var shader = m.shader != null ? m.shader.name : "";
        if (MaterialRules.Default.Shaders.TryGetValue(shader, out var info))
            foreach (var kv in info.Properties)
            {
                if (!m.HasProperty(kv.Key)) { d[kv.Key] = "(no property)"; continue; }
                d[kv.Key] = kv.Value switch
                {
                    "Float" or "Range" => F(m.GetFloat(kv.Key)),
                    "Color" => C(m.GetColor(kv.Key)),
                    "Vector" => V(m.GetVector(kv.Key)),
                    "Texture" => Tex(m, kv.Key),
                    _ => "?"
                };
            }
        else
            foreach (var name in m.GetTexturePropertyNames())
                d[name] = Tex(m, name);

        var kws = new List<string>((string[])m.shaderKeywords ?? Array.Empty<string>());
        kws.Sort(StringComparer.Ordinal);
        d["keywords"] = string.Join(",", kws);
        d["renderQueue"] = m.renderQueue.ToString(CultureInfo.InvariantCulture);
        return d;
    }

    /// <summary>角色 -> 原版 101 同角色的预制体（只读取材质，不实例化、不显示）。</summary>
    static string VanillaPath(string role) => role switch
    {
        "show_home" => "Res/Characters/Hero/101/101_Show_Home",
        "selecthome" => "Res/Characters/Hero/101/101_Selecthome",
        "teammate" => "Res/Characters/Hero/101/101_Teammate",
        "show" => "Res/Characters/Hero/101/101_Show",
        _ => "Res/Characters/Hero/101/101_Body"
    };

    static readonly Dictionary<string, Material> vanilla = new(StringComparer.Ordinal);

    /// <summary>原版身体材质：同 shader、渲染器名 hero_body_* 优先（101 的 101_Body），否则第一个同 shader 的。</summary>
    static Material Vanilla(string role, string shader)
    {
        var path = VanillaPath(role);
        if (vanilla.TryGetValue(path + "|" + shader, out var cached) && cached != null) return cached;
        var go = GameCoder.Engine.DYResourceManager.Load(path, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        if (go == null) return null;
        Material first = null, body = null;
        foreach (var r in go.GetComponentsInChildren<Renderer>(true))
        foreach (var m in r.sharedMaterials)
        {
            if (m == null || m.shader == null || m.shader.name != shader) continue;
            first ??= m;
            if (body == null && r.name.StartsWith("hero_body_", StringComparison.Ordinal) && m.renderQueue < 3000) body = m;
        }

        return vanilla[path + "|" + shader] = body ?? first;
    }

    static void MatDiff(string role, Renderer r, Material m)
    {
        var shader = m.shader != null ? m.shader.name : "";
        var van = Vanilla(role, shader);
        if (van == null)
        {
            Out($"mat-diff role={role} material={m.name} shader={shader} vanilla=(none: {VanillaPath(role)} has no material with this shader)");
            return;
        }

        var ours = Snapshot(m);
        var theirs = Snapshot(van);
        // 前向 pass 光照读的属性的完整取值（相同的也列）：无关键字变体读 _Metallic / _Glossiness；_METALLICSPECGLOSSMAP + _OCCLUSIONMAP 变体改从打包贴图读
        var lit = new List<string>();
        foreach (var k in MaterialDiag.LitProperties)
            if (ours.ContainsKey(k) || theirs.ContainsKey(k))
            {
                ours.TryGetValue(k, out var a);
                theirs.TryGetValue(k, out var b);
                lit.Add($"{k}={a ?? "-"}|{b ?? "-"}");
            }

        lit.Sort(StringComparer.Ordinal);
        Out($"mat-lit role={role} material={m.name} vanilla={van.name} (ours|vanilla) {string.Join(" ", lit)}");
        var diff = MaterialDiag.Diff(ours, theirs);
        Out($"mat-diff role={role} renderer={r.name} material={m.name} vanilla={van.name} ({VanillaPath(role)}) shader={shader} props={ours.Count} different={diff.Count}");
        var n = 0;
        foreach (var (k, a, b) in diff)
        {
            if (n++ >= 120) { Out($"mat-diff role={role} … {diff.Count - 120} more"); break; }
            Out($"mat-diff role={role} prop={k} lit={(MaterialDiag.LitProperties.Contains(k) ? "yes" : "no")} ours={a} vanilla={b}");
        }
    }

    // ---------------------------------------------------------------- mat-sample：网格 UV 与底色贴图在用到的 UV 处的颜色

    static void MatSample(string role, Renderer r, Material m)
    {
        var smr = r.TryCast<SkinnedMeshRenderer>();
        var mesh = smr != null ? smr.sharedMesh : r.GetComponent<MeshFilter>()?.sharedMesh;
        if (mesh == null) { Out($"mat-sample role={role} renderer={r.name} mesh=none"); return; }
        var b = mesh.bounds;
        if (!mesh.isReadable)
        {
            Out($"mat-sample role={role} renderer={r.name} mesh={mesh.name} readable=no vertices={mesh.vertexCount} bounds=({F(b.center.x)},{F(b.center.y)},{F(b.center.z)})±({F(b.extents.x)},{F(b.extents.y)},{F(b.extents.z)})");
            return;
        }

        // 法线与绕序（着色器把插值后的法线 normalize：长度 0 -> NaN；绕序反了 Cull Back 剔掉外表面）
        var verts = mesh.vertices;
        var norms = mesh.normals;
        var triIdx = mesh.triangles;
        var pl = new List<(float, float, float)>(verts.Length);
        for (var i = 0; i < verts.Length; i++) pl.Add((verts[i].x, verts[i].y, verts[i].z));
        var nl = new List<(float, float, float)>(norms.Length);
        for (var i = 0; i < norms.Length; i++) nl.Add((norms[i].x, norms[i].y, norms[i].z));
        var tl = new List<int>(triIdx.Length);
        for (var i = 0; i < triIdx.Length; i++) tl.Add(triIdx[i]);
        var ms = MeshDiag.Stats(pl, nl, tl);
        // 着色法线通道：M1/Character 从切线取、TempCharacter 从顶点色取（与法线的平均余弦；原版 ≈ 0.8，Unity 切线 ≈ 0，none = 网格没有这个通道）
        var tg = mesh.tangents;
        var tgl = new List<(float, float, float)>(tg.Length);
        for (var i = 0; i < tg.Length; i++) tgl.Add((tg[i].x, tg[i].y, tg[i].z));
        var co = mesh.colors;
        var col = new List<(float, float, float)>(co.Length);
        for (var i = 0; i < co.Length; i++) col.Add(ShadingNormals.FromColor(co[i].r, co[i].g, co[i].b));
        var tcos = ShadingNormals.MeanCos(tgl, nl);
        var ccos = ShadingNormals.MeanCos(col, nl);
        Out($"mat-mesh role={role} renderer={r.name} mesh={mesh.name} vertices={verts.Length} triangles={triIdx.Length / 3} normals={ms.Normals} zero_normals={F(ms.ZeroFrac)} " +
            $"normal_len=[{F(ms.MinLen)}..{F(ms.MaxLen)}] outward={F(ms.OutwardFrac)} winding_ok={F(ms.WindingFrac)} tangents={tg.Length} " +
            $"tangent_cos={(tcos == null ? "none" : F(tcos.Value))} color_cos={(ccos == null ? "none" : F(ccos.Value))} readable={mesh.isReadable} " +
            $"colors={mesh.colors.Length} uv2={mesh.uv2.Length} bindposes={mesh.bindposes.Length} blendshapes={mesh.blendShapeCount}");

        var raw = mesh.uv;
        var uvs = new List<(float, float)>(raw.Length);
        for (var i = 0; i < raw.Length; i++) uvs.Add((raw[i].x, raw[i].y));
        var st = MaterialDiag.UvStats(uvs);
        var head = $"mat-sample role={role} renderer={r.name} mesh={mesh.name} vertices={mesh.vertexCount} uv_count={raw.Length} " +
                   $"uv=[{F(st.MinU)},{F(st.MinV)}..{F(st.MaxU)},{F(st.MaxV)}] distinct={st.Distinct} outside01={F(st.Outside)} submeshes={mesh.subMeshCount}";
        var tex = m.HasProperty("_MainTex") ? m.GetTexture("_MainTex") : null;
        if (tex == null || raw.Length == 0) { Out(head + " main=none"); return; }
        var read = ReadBack(tex, 256);
        if (read == null) { Out(head + $" main={tex.name} readback=failed"); return; }
        var clamp = tex.wrapMode == TextureWrapMode.Clamp;
        var sc = m.GetTextureScale("_MainTex");
        var of = m.GetTextureOffset("_MainTex");
        var step = Math.Max(1, raw.Length / 512);
        double sr = 0, sg = 0, sb = 0;
        int count = 0, white = 0;
        for (var i = 0; i < raw.Length; i += step)
        {
            var u = MaterialDiag.Wrap(raw[i].x * sc.x + of.x, clamp);
            var v = MaterialDiag.Wrap(raw[i].y * sc.y + of.y, clamp);
            var c = read.GetPixelBilinear(u, v);
            sr += c.r; sg += c.g; sb += c.b; count++;
            if (0.2126f * c.r + 0.7152f * c.g + 0.0722f * c.b > 0.9f) white++;
        }

        double ar = 0, ag = 0, ab = 0;
        var grid = 0;
        for (var y = 0; y < read.height; y += 8)
        for (var x = 0; x < read.width; x += 8)
        {
            var c = read.GetPixel(x, y);
            ar += c.r; ag += c.g; ab += c.b; grid++;
        }

        UnityEngine.Object.Destroy(read);
        Out(head + $" main={tex.name}:{tex.wrapMode} samples={count} avg={F((float)(sr / count))}/{F((float)(sg / count))}/{F((float)(sb / count))} " +
            $"white_frac={F(white / (float)count)} texture_avg={F((float)(ar / grid))}/{F((float)(ag / grid))}/{F((float)(ab / grid))}");
    }

    /// <summary>贴图不可读也能取像素：Blit 到临时 RenderTexture（sRGB 读写，读回的是显示用的编码值）再 ReadPixels。</summary>
    static Texture2D ReadBack(Texture tex, int size)
    {
        var rt = RenderTexture.GetTemporary(size, size, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
        var prev = RenderTexture.active;
        try
        {
            Graphics.Blit(tex, rt);
            RenderTexture.active = rt;
            var read = new Texture2D(size, size, TextureFormat.RGBA32, false, false);
            read.ReadPixels(new Rect(0, 0, size, size), 0, 0);
            read.Apply();
            return read;
        }
        finally
        {
            RenderTexture.active = prev;
            RenderTexture.ReleaseTemporary(rt);
        }
    }

    // ---------------------------------------------------------------- mat-env：渲染器与场景的光照环境

    /// <summary>
    ///     能读到的光照环境：渲染器的层、场景里启用的灯（类型 / 强度 / 颜色）、渲染这一层的相机。
    ///     读不了的（游戏里被裁剪，StrippedCheck）：Renderer 的 lightProbeUsage / reflectionProbeUsage / receiveShadows / shadowCastingMode / probeAnchor、
    ///     RenderSettings 的环境光、Light.cullingMask、Camera.allCameras、Shader.GetGlobalFloat——这几项只能按原版同场景模型对比。
    /// </summary>
    static void MatEnv(string role, Renderer r)
    {
        var layer = r.gameObject.layer;
        Out($"mat-env role={role} renderer={r.name} layer={layer} enabled={r.enabled} visible={r.isVisible} " +
            $"bounds=({F(r.bounds.center.x)},{F(r.bounds.center.y)},{F(r.bounds.center.z)})±({F(r.bounds.extents.x)},{F(r.bounds.extents.y)},{F(r.bounds.extents.z)})");
        var n = 0;
        foreach (var l in UnityEngine.Object.FindObjectsOfType<Light>())
        {
            if (l == null || !l.isActiveAndEnabled || n++ >= 12) continue;
            Out($"mat-env role={role} light={l.name} type={l.type} intensity={F(l.intensity)} color={C(l.color)} layer={l.gameObject.layer}");
        }

        foreach (var cam in UnityEngine.Object.FindObjectsOfType<Camera>())
            if (cam != null && cam.isActiveAndEnabled && (cam.cullingMask & (1 << layer)) != 0)
                Out($"mat-env role={role} camera={cam.name} renders_layer=yes depth={F(cam.depth)}");

        // 同场景里在显示的原版角色渲染器（选人酒馆、组队位上有原版英雄时）：同样的字段 + 与我们的材质对比
        var k = 0;
        foreach (var o in UnityEngine.Object.FindObjectsOfType<SkinnedMeshRenderer>())
        {
            if (o == null || !o.isVisible || o.Pointer == r.Pointer || !o.name.StartsWith("hero_body_", StringComparison.Ordinal) || k++ >= 2) continue;
            var vm = o.sharedMaterial;
            Out($"mat-env role={role} vanilla_in_scene={o.name} layer={o.gameObject.layer} material={(vm != null ? vm.name : "none")}");
            var mine = r.sharedMaterial;
            if (vm == null || mine == null) continue;
            foreach (var (key, a, b) in MaterialDiag.Diff(Snapshot(mine), Snapshot(vm)))
                if (MaterialDiag.LitProperties.Contains(key))
                    Out($"mat-diff role={role} scene_vanilla={o.name} prop={key} ours={a} vanilla={b}");
        }
    }
}

[HarmonyPatch(typeof(PC3DModeTransManager), nameof(PC3DModeTransManager.ShowCurHeroModel))]
static class ShowHomeDiagPatch
{
    static void Postfix(PC3DModeTransManager __instance, int sid)
    {
        if (!Plugin.Active || HeroScratch.Find(sid) == null) return;
        try
        {
            // 第一次显示时模型是循环之后才建的，CurrentActiveHeroModel 还是旧的（可能为 null）：按 sid 从 heroMainModeDict 取（按键取，不遍历 il2cpp 字典）
            GameObject go = null;
            var dict = __instance.heroMainModeDict;
            if (dict != null && dict.ContainsKey(sid)) go = dict[sid];
            ShowHomeDiag.Dump("show-home", sid, go ?? __instance.CurrentActiveHeroModel, "show_home");
        }
        catch (Exception e) { HeroScratch.Diag("show-home-error", e.Message, 3); }
    }
}

[HarmonyPatch(typeof(UIModelCtrl), nameof(UIModelCtrl.CreateTeamHero3DModel))]
static class TeamBodyDiagPatch
{
    static void Postfix(DataHelper.herodataclass heroData, Transform __result)
    {
        if (!Plugin.Active || heroData == null || __result == null || HeroScratch.Find(heroData.ID) == null) return;
        try { ShowHomeDiag.Dump("team-body", heroData.ID, __result.gameObject, "body"); }
        catch (Exception e) { HeroScratch.Diag("team-body-error", e.Message, 3); }
    }
}
