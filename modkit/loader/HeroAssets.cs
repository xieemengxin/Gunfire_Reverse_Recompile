// 从零英雄的"纯 mod 路径"资源：modeldata 行里 Res/Characters/Hero/<模型号>/<模型号>[_后缀] 的请求，直接交出 mod 资源包里的预制体，
// 不经任何原版模板（Looks 那一套是"换掉原版预制体的贴图 / 网格"，这里没有可换的原版）。
//
// 资源入口的拦截与 mod 地图的预制体在同一处：ModResources（所有会走到 LoseResource 的入口）。
//
// 生命周期：资源包与预制体整局常驻（DontUnloadUnusedAsset，挂在 DontDestroyOnLoad 的未激活节点下），不进 DYResourceManager 的池，
// ClearResourcePool / WarOverClearResourcePool 不会动到它们；ObjectPoolManager 按预制体实例号建池，同一个预制体对象 = 同一个池，复用正常。
// 材质（ModMaterials，规则与两类 shader 见 modkit/docs/hero_from_scratch.md 第 7 节）：每个材质的目标 shader 按模型目录声明
//   （HeroModelSpec.ShaderFor：materials 按材质名 > 包的 shader > Lightweight Render Pipeline/M1/Character），游戏的按 client.json 的 shaders 表取，
//   注册的 mod shader 原样保留并核对；包条目的材质声明（outline_width / material_props / effect_textures / normalize）按角色生效，
//   按角色取值不同时该角色的副本用克隆的材质。有 shader 没取到的副本标成待修，下次取用时重试。
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace GFMod.Loader;

static class HeroAssets
{
    static readonly Dictionary<string, AssetBundle> bundles = new(StringComparer.OrdinalIgnoreCase);
    static readonly HashSet<string> failedBundles = new(StringComparer.OrdinalIgnoreCase);
    static readonly Dictionary<string, GameObject> prefabs = new(StringComparer.Ordinal);   // "<sid>/<role>" -> 预制体
    static readonly Dictionary<string, GameObject> rigPrefabs = new(StringComparer.Ordinal);
    static readonly Dictionary<int, Dictionary<string, HeroModelSpec.Bundle>> resolved = new();
    static GameObject holder;

    /// <summary>请求路径是不是某个从零英雄的资源；是则返回 (英雄, 角色)。</summary>
    public static (HeroRow Hero, string Role) Match(string path)
    {
        if (string.IsNullOrEmpty(path) || path.IndexOf("/Hero/", StringComparison.OrdinalIgnoreCase) < 0) return (null, null);
        foreach (var (_, h) in HeroScratch.All())
        {
            if (h.Model == null) continue;
            var role = HeroModelSpec.RoleOf(path, h.Shape);
            if (role != null) return (h, role);
        }

        return (null, null);
    }

    static Dictionary<string, HeroModelSpec.Bundle> Roles(HeroRow h)
    {
        if (resolved.TryGetValue(h.Sid, out var map)) return map;
        map = h.Model.Sources(f => File.Exists(Path.Combine(h.Model.Dir, f)));
        resolved[h.Sid] = map;
        var parts = new List<string>();
        foreach (var kv in map) parts.Add($"{kv.Key}={kv.Value.File}:{kv.Value.Prefabs[kv.Key]}");
        HeroScratch.Diag("res-roles", $"hero={h.Sid} {string.Join(" ", parts)}");
        return map;
    }

    static AssetBundle Bundle(HeroRow h, string file)
    {
        var full = Path.Combine(h.Model.Dir, file);
        if (bundles.TryGetValue(full, out var b) && b != null) return b;
        if (failedBundles.Contains(full)) return null;
        b = AssetBundle.LoadFromFile(full);
        if (b == null)
        {
            failedBundles.Add(full);
            Plugin.L.LogError($"GFDIAG hero-scratch bundle-failed hero={h.Sid} file={file}（必须用 Unity 2018.4 打包，目标平台 Windows）");
            return null;
        }

        bundles[full] = b;
        return b;
    }

    internal static HeroModelSpec.Bundle HandSource(HeroRow h) => Roles(h)["hand"];

    internal static GameObject RigPrefab(HeroRow h, HeroModelSpec.Bundle source)
    {
        var key = h.Sid + "/" + source.File + "/" + source.RigPrefab;
        if (rigPrefabs.TryGetValue(key, out var cached) && cached != null) return cached;
        var bundle = Bundle(h, source.File);
        var asset = bundle?.LoadAsset(source.RigPrefab, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        if (asset == null) throw new InvalidOperationException("手臂包没有静止 rig: " + source.File + ":" + source.RigPrefab);
        asset.hideFlags = HideFlags.DontUnloadUnusedAsset;
        rigPrefabs[key] = asset;
        return asset;
    }

    /// <summary>英雄某个角色的预制体（缓存）；没有就 null（并记诊断）。</summary>
    public static GameObject Prefab(HeroRow h, string role, string requested)
    {
        var key = h.Sid + "/" + role;
        if (prefabs.TryGetValue(key, out var cached) && cached != null)
        {
            if (fixStates.TryGetValue(key, out var st) && st.ShouldRetry(Time.realtimeSinceStartup)) FixMaterials(h, role, cached, key, requested);
            return cached;
        }

        if (!Roles(h).TryGetValue(role, out var src))
        {
            HeroScratch.Diag("res-missing-" + role, $"hero={h.Sid} role={role} path={requested}: the hero model has no prefab for this role");
            return null;
        }

        foreach (var dep in h.Model.ShaderBundlesFor(src.File)) Bundle(h, dep);   // mod shader 在别的包里：先载它，材质的引用才接得上
        var bundle = Bundle(h, src.File);
        var asset = bundle?.LoadAsset(src.Prefabs[role], Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        if (asset == null)
        {
            HeroScratch.Diag("res-missing-" + role, $"hero={h.Sid} role={role}: bundle {src.File} has no GameObject '{src.Prefabs[role]}'");
            return null;
        }

        asset.hideFlags = HideFlags.DontUnloadUnusedAsset;
        if (holder == null)
        {
            holder = new GameObject("GFModHeroPrefabs");
            UnityEngine.Object.DontDestroyOnLoad(holder);
            holder.SetActive(false);
        }

        // 副本挂在未激活节点下、自身保持激活：游戏从它实例化出来的对象是激活的。名字 = 请求路径的最后一段（与原版资源同规则）
        var copy = UnityEngine.Object.Instantiate(asset, holder.transform, false).Cast<GameObject>();
        copy.name = requested.Substring(requested.Replace('\\', '/').LastIndexOf('/') + 1);
        prefabs[key] = copy;
        FixMaterials(h, role, copy, key, requested);
        return copy;
    }

    static readonly Dictionary<string, MaterialFixState> fixStates = new(StringComparer.Ordinal);

    /// <summary>副本的材质（ModMaterials）；有 shader 没取到就标成待修，下次取用时重试。res-hit-&lt;角色&gt; 的判据行照旧。</summary>
    static void FixMaterials(HeroRow h, string role, GameObject copy, string key, string requested)
    {
        var src = Roles(h)[role];
        var bdesc = src;
        var job = new MaterialJob
        {
            Owner = "hero:" + h.Sid, Role = role, Roles = bdesc.Prefabs.Keys,
            Decl = bdesc.Decl,
            Target = (name, _) => HeroModelSpec.ShaderFor(bdesc, name),
            IsModShader = n => h.Model.SourceOf(n).IsMod,
            SourceOf = n => h.Model.SourceOf(n),
            Diag = HeroScratch.Diag
        };
        var res = ModMaterials.Fix(copy, job);
        if (!fixStates.TryGetValue(key, out var st)) fixStates[key] = st = new MaterialFixState();
        st.Record(res.Missing, Time.realtimeSinceStartup);
        HeroScratch.Diag("res-hit-" + role, $"hero={h.Sid} role={role} path={requested} <- {src.File}:{src.Prefabs[role]} shaders_fixed={res.Fixed} " +
                                            $"shaders_missing={res.Missing} mod_shaders={res.Kept}{(st.Pending ? " pending=retry" : "")} attempt={st.Attempts}");
        if (role != "hand")                                   // 展示 / 第三人称模型的材质取值（整体发白时对照，见 ShowHomeDiag）
            foreach (var r in copy.GetComponentsInChildren<Renderer>(true))
            foreach (var m in r.sharedMaterials)
                HeroScratch.Diag("mat-" + role, $"hero={h.Sid} role={role} renderer={r.name} {ShowHomeDiag.Describe(m)}", 12);
    }

    public static GameObject Spawn(GameObject prefab, bool active)
    {
        var go = UnityEngine.Object.Instantiate(prefab, (Transform)null, false).Cast<GameObject>();
        go.name = prefab.name;
        if (!active) go.SetActive(false);
        return go;
    }

    /// <summary>补丁共用：路径命中就给预制体，否则 null。异常一律吞掉记日志（不能让资源入口抛）。</summary>
    public static GameObject For(string path, string api, out bool matched)
    {
        matched = false;
        try
        {
            var (h, role) = Match(path);
            if (h == null) return null;
            matched = true;
            var p = Prefab(h, role, path);
            HeroScratch.Diag("res-" + api + "-" + role, $"{api} path={path} -> {(p != null ? "mod prefab" : "MISSING")}", 4);
            return p;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG hero-scratch res-error {api} path={path}: {e}");
            return null;
        }
    }
}
