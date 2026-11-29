// 从零英雄的"纯 mod 路径"资源：modeldata 行里 Res/Characters/Hero/<模型号>/<模型号>[_后缀] 的请求，直接交出 mod 资源包里的预制体，
// 不经任何原版模板（Looks 那一套是"换掉原版预制体的贴图 / 网格"，这里没有可换的原版）。
//
// 资源入口的拦截与 mod 地图的预制体在同一处：ModResources（所有会走到 LoseResource 的入口）。
//
// 生命周期：资源包与预制体整局常驻（DontUnloadUnusedAsset，挂在 DontDestroyOnLoad 的未激活节点下），不进 DYResourceManager 的池，
// ClearResourcePool / WarOverClearResourcePool 不会动到它们；ObjectPoolManager 按预制体实例号建池，同一个预制体对象 = 同一个池，复用正常。
// 材质：包里材质引用的替身 shader 打进单独的包并丢弃，运行时引用是断的，读不出名字；所以不从材质读，而是按模型目录声明换成游戏的 shader
// （HeroModelSpec.ShaderFor：materials 按材质名 > 包的 shader > Lightweight Render Pipeline/M1/Character），找不到的记诊断（GFDIAG hero-scratch shader-missing）。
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
        var (fixedCount, missing) = FixShaders(copy, h.Model.BundleOf(src.File));
        prefabs[key] = copy;
        HeroScratch.Diag("res-hit-" + role, $"hero={h.Sid} role={role} path={requested} <- {src.File}:{src.Prefab} shaders_fixed={fixedCount} shaders_missing={missing}");
        return copy;
    }

    static readonly Dictionary<string, Shader> gameShaders = new(StringComparer.Ordinal);
    static readonly List<(Material Mat, string Want)> pending = new();
    static float nextRetry;

    /// <summary>
    ///     按名字取游戏的 shader。Shader.Find 只找得到"始终包含"或已经注册过的 shader；游戏的角色 shader 在资源包里，
    ///     大厅刚建好时 Shader.Find 可能还是 null（实机：主界面展示模型 shader-missing），所以再在已加载的 Shader 对象里按名字找。都没有就返回 null，稍后重试。
    /// </summary>
    static Shader GameShader(string name)
    {
        if (gameShaders.TryGetValue(name, out var cached) && cached != null) return cached;
        var s = Shader.Find(name);
        if (s == null || !s.isSupported)
        {
            s = null;
            var all = Resources.FindObjectsOfTypeAll<Shader>();
            if (all != null)
                for (var i = 0; i < all.Length; i++)
                {
                    var c = all[i];
                    if (c != null && c.name == name && c.isSupported) { s = c; break; }
                }
        }

        if (s != null) gameShaders[name] = s;
        return s;
    }

    static (int, int) FixShaders(GameObject go, HeroModelSpec.Bundle bundle)
    {
        int fixedCount = 0, missing = 0;
        foreach (var r in go.GetComponentsInChildren<Renderer>(true))
        foreach (var m in r.sharedMaterials)
        {
            if (m == null) continue;
            var want = HeroModelSpec.ShaderFor(bundle, m.name);
            if (Apply(m, want)) fixedCount++;
            else
            {
                missing++;
                pending.Add((m, want));
                HeroScratch.Diag("shader-pending", $"material={m.name} shader={want}: not loaded yet, will retry", 10);
            }
        }

        return (fixedCount, missing);
    }

    /// <summary>把材质换成游戏的 shader；找不到返回 false。属性（贴图 / 颜色）按名字留在材质里，换 shader 后重新绑定。</summary>
    static bool Apply(Material m, string want)
    {
        var real = GameShader(want);
        if (real == null) return false;
        var cur = m.shader;
        if (cur == null || real.Pointer != cur.Pointer) m.shader = real;
        return true;
    }

    /// <summary>每秒重试一次还没换上 shader 的材质（预制体与它的实例共用同一个材质对象，换一次全部生效）。</summary>
    public static void Tick()
    {
        if (pending.Count == 0 || Time.unscaledTime < nextRetry) return;
        nextRetry = Time.unscaledTime + 1f;
        for (var i = pending.Count - 1; i >= 0; i--)
        {
            var (m, want) = pending[i];
            if (m == null) { pending.RemoveAt(i); continue; }
            if (!Apply(m, want)) continue;
            pending.RemoveAt(i);
            HeroScratch.Diag("shader-late-" + want, $"material={m.name} shader={want}: applied after retry", 10);
        }

        if (pending.Count > 0 && Time.unscaledTime > 120f && !warnedMissing)
        {
            warnedMissing = true;
            HeroScratch.Diag("shader-missing", $"{pending.Count} material(s) still without a game shader (e.g. {pending[0].Want}); check model.json shader / materials", 1);
        }
    }

    static bool warnedMissing;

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

public class HeroShaderTicker : MonoBehaviour
{
    public HeroShaderTicker(IntPtr ptr) : base(ptr) { }

    void Update() => HeroAssets.Tick();
}
