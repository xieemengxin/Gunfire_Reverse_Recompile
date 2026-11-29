// 从零英雄的"纯 mod 路径"资源：modeldata 行里 Res/Characters/Hero/<模型号>/<模型号>[_后缀] 的请求，直接交出 mod 资源包里的预制体，
// 不经任何原版模板（Looks 那一套是"换掉原版预制体的贴图 / 网格"，这里没有可换的原版）。
//
// 资源入口的拦截与 mod 地图的预制体在同一处：ModResources（所有会走到 LoseResource 的入口）。
//
// 生命周期：资源包与预制体整局常驻（DontUnloadUnusedAsset，挂在 DontDestroyOnLoad 的未激活节点下），不进 DYResourceManager 的池，
// ClearResourcePool / WarOverClearResourcePool 不会动到它们；ObjectPoolManager 按预制体实例号建池，同一个预制体对象 = 同一个池，复用正常。
// 材质两类（modkit/docs/hero_from_scratch.md 第 7 节）：
//   游戏 shader：包里材质引用的替身 shader 打进单独的包并丢弃，运行时引用是断的，读不出名字；所以不从材质读，按模型目录声明
//     （HeroModelSpec.ShaderFor：materials 按材质名 > 包的 shader > Lightweight Render Pipeline/M1/Character）换成游戏的 shader，
//     游戏的 shader 按 client.json 的 shaders 表（包名 + 包里的资源路径）从游戏已载入的 shader 包里取；找不到的记 GFDIAG hero-scratch shader-missing。
//   mod 自带 shader（注册类）：随材质打在 mod 包里，原样保留（不在别的包就不用先载），只核对材质上确实是它（mod-shader-broken）。
//     MaterialCtrl 按 shader 名收材质的白名单由 ModShaderWhitelist 补上注册的名字。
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
    static readonly Dictionary<int, Dictionary<string, (string File, string Prefab)>> resolved = new();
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

    static Dictionary<string, (string File, string Prefab)> Roles(HeroRow h)
    {
        if (resolved.TryGetValue(h.Sid, out var map)) return map;
        map = h.Model.Resolve(f => File.Exists(Path.Combine(h.Model.Dir, f)));
        resolved[h.Sid] = map;
        var parts = new List<string>();
        foreach (var kv in map) parts.Add($"{kv.Key}={kv.Value.File}:{kv.Value.Prefab}");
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

    /// <summary>英雄某个角色的预制体（缓存）；没有就 null（并记诊断）。</summary>
    public static GameObject Prefab(HeroRow h, string role, string requested)
    {
        var key = h.Sid + "/" + role;
        if (prefabs.TryGetValue(key, out var cached) && cached != null) return cached;
        if (!Roles(h).TryGetValue(role, out var src))
        {
            HeroScratch.Diag("res-missing-" + role, $"hero={h.Sid} role={role} path={requested}: the hero model has no prefab for this role");
            return null;
        }

        foreach (var dep in h.Model.ShaderBundlesFor(src.File)) Bundle(h, dep);   // mod shader 在别的包里：先载它，材质的引用才接得上
        var bundle = Bundle(h, src.File);
        var asset = bundle?.LoadAsset(src.Prefab, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        if (asset == null)
        {
            HeroScratch.Diag("res-missing-" + role, $"hero={h.Sid} role={role}: bundle {src.File} has no GameObject '{src.Prefab}'");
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
        var (fixedCount, missing, kept) = FixShaders(copy, h.Model, h.Model.BundleOf(src.File));
        prefabs[key] = copy;
        HeroScratch.Diag("res-hit-" + role, $"hero={h.Sid} role={role} path={requested} <- {src.File}:{src.Prefab} shaders_fixed={fixedCount} shaders_missing={missing} mod_shaders={kept}");
        return copy;
    }

    static readonly Dictionary<string, Shader> gameShaders = new(StringComparer.Ordinal);
    static readonly HashSet<string> loadedRefs = new(StringComparer.OrdinalIgnoreCase);

    /// <summary>
    ///     兜底用的原版资源：101 的技能手（材质就是 Lightweight Render Pipeline/M1/Character）。只在按表取不到（client.json 没有 shaders 表的旧构建、
    ///     或游戏的 shader 包换了名字又找不到）时才用：经游戏自己的资源管理器载入它，从它的材质上拿 shader。
    /// </summary>
    static readonly string[] ShaderSources = { "Res/Characters/Hero/101/101" };

    /// <summary>
    ///     按名字取游戏的 shader：缓存 → 游戏 shader 表（client.json model.shaders 的 game 项：包名 + 包里的资源路径，
    ///     在游戏已载入的包里按路径 LoadAsset，见 GameBundle）→ Shader.Find → 兜底（原版 101 技能手的材质）。都没有返回 null（不重试，调用方记 shader-missing）。
    ///     Shader.Find 不可靠：shader 只在引用它的材质被载入时才进内存（游戏没有 shader 预热，preloadshader 没人用），大厅刚建好时找不到。
    /// </summary>
    static Shader GameShader(HeroModelSpec spec, string name)
    {
        if (gameShaders.TryGetValue(name, out var cached) && cached != null) return cached;
        var src = spec.SourceOf(name);
        var s = src.GameBundle != null ? FromGameBundle(src.GameBundle, src.GameAsset, name) : null;
        var via = "table";
        if (s == null) { s = Shader.Find(name); via = "find"; }
        if (s == null || !s.isSupported) { s = FromReferenceAsset(name); via = "fallback-101"; }
        if (s == null) return null;
        HeroScratch.Diag("shader-load", $"shader={name} via={via}", 10);
        return gameShaders[name] = s;
    }

    static readonly Dictionary<string, AssetBundle> gameBundles = new(StringComparer.OrdinalIgnoreCase);

    /// <summary>
    ///     游戏已载入的资源包（按包名）。游戏启动时异步载入 manifest 里的全部包（DYAssetBundleLoader.LoadAssetBundles，IDA 0x1813847a0），
    ///     shader 包 data468 也在其中；但它不进 DYResourceManager.resAssetBundles（那张表按包里第一个 "res/" 条目的目录登记，
    ///     data468 的条目都是 assets/... 与 shader/preloadshader，SaveAssetBundle 0x181389a60），所以经 DYResourceManager.Load 取不到。
    ///     这里在已载入的 AssetBundle 对象里按名字找（Resources.FindObjectsOfTypeAll），不重复 LoadFromFile（Unity 会拒绝同一个包载两次）。
    /// </summary>
    static AssetBundle GameBundle(string bundleName, string asset)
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
            HeroScratch.Diag("shader-bundle-renamed", $"bundle {bundleName} not loaded under that name; {asset} found in {byAsset.name}", 3);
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

    static Shader FromGameBundle(string bundleName, string asset, string name)
    {
        try
        {
            var ab = GameBundle(bundleName, asset);
            if (ab == null)
            {
                HeroScratch.Diag("shader-bundle-not-loaded", $"shader={name} bundle={bundleName}: no loaded AssetBundle by that name or containing {asset}", 3);
                return null;
            }

            var sh = ab.LoadAsset(asset, Il2CppInterop.Runtime.Il2CppType.Of<Shader>())?.TryCast<Shader>();
            if (sh == null) HeroScratch.Diag("shader-asset-missing", $"shader={name} bundle={bundleName} asset={asset}: LoadAsset returned nothing", 3);
            else if (sh.name != name) HeroScratch.Diag("shader-asset-mismatch", $"bundle={bundleName} asset={asset}: expected {name}, got {sh.name}", 3);
            if (sh == null || sh.name != name || !sh.isSupported) return null;
            sh.hideFlags |= HideFlags.DontUnloadUnusedAsset;     // 切场景的 Resources.UnloadUnusedAssets 不卸它（我们的预制体副本也一直引用着）
            return sh;
        }
        catch (Exception e)
        {
            HeroScratch.Diag("shader-bundle-error", $"shader={name} bundle={bundleName}: {e.Message}", 3);
            return null;
        }
    }

    static Shader FromReferenceAsset(string name)
    {
        foreach (var path in ShaderSources)
        {
            if (!loadedRefs.Add(path)) continue;                 // 每个原版资源只载一次
            GameObject src = null;
            try { src = GameCoder.Engine.DYResourceManager.Load(path, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>(); }
            catch (Exception e) { HeroScratch.Diag("shader-source-error", $"path={path}: {e.Message}", 3); }
            if (src == null) { HeroScratch.Diag("shader-source-missing", $"path={path}: the game returned nothing", 3); continue; }
            var n = 0;
            foreach (var r in src.GetComponentsInChildren<Renderer>(true))
            foreach (var m in r.sharedMaterials)
            {
                var sh = m == null ? null : m.shader;
                if (sh == null || !sh.isSupported || gameShaders.ContainsKey(sh.name)) continue;
                gameShaders[sh.name] = sh;
                n++;
            }

            HeroScratch.Diag("shader-source", $"path={path}: {n} shader(s) taken from the game asset", 3);
        }

        return gameShaders.TryGetValue(name, out var s) ? s : null;
    }

    /// <summary>
    ///     材质的 shader：目标是游戏的就换成游戏的；目标是注册的 mod shader 就原样保留（它随材质打在 mod 包里，引用是通的），
    ///     只核对材质上确实是它（名字一致、显卡支持），否则记 mod-shader-broken。返回 (换成 / 确认的个数, 缺的个数, 保留的 mod shader 个数)。
    /// </summary>
    static (int, int, int) FixShaders(GameObject go, HeroModelSpec spec, HeroModelSpec.Bundle bundle)
    {
        int fixedCount = 0, missing = 0, kept = 0;
        foreach (var r in go.GetComponentsInChildren<Renderer>(true))
        foreach (var m in r.sharedMaterials)
        {
            if (m == null) continue;
            var want = HeroModelSpec.ShaderFor(bundle, m.name);
            var cur = m.shader;
            if (spec.SourceOf(want).IsMod)
            {
                if (cur != null && cur.name == want && cur.isSupported) { kept++; continue; }
                missing++;
                HeroScratch.Diag("mod-shader-broken", $"material={m.name} shader={want}: material has {(cur == null ? "no shader" : cur.name + (cur.isSupported ? "" : " (unsupported)"))}", 10);
                continue;
            }

            var real = GameShader(spec, want);
            if (real == null)
            {
                missing++;
                HeroScratch.Diag("shader-missing", $"material={m.name} shader={want}: not found in the game (shader table, Shader.Find and game assets)", 10);
                continue;
            }

            if (cur == null || real.Pointer != cur.Pointer) m.shader = real;   // 属性（贴图 / 颜色）按名字留在材质里，换 shader 后重新绑定
            fixedCount++;
        }

        return (fixedCount, missing, kept);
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
