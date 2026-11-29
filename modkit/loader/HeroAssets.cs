// 从零英雄的"纯 mod 路径"资源：modeldata 行里 Res/Characters/Hero/<模型号>/<模型号>[_后缀] 的请求，直接交出 mod 资源包里的预制体，
// 不经任何原版模板（Looks 那一套是"换掉原版预制体的贴图 / 网格"，这里没有可换的原版）。
//
// 覆盖的入口（GameCoder.Engine.DYResourceManager）：Load（同步，ObjectPoolManager.CreatePersistGameObject / CreateGameObjectByPrefab* 都经它取预制体）、
// LoadAsync（回调立即给预制体）、CreateGameObject、CreateObjectAsync（同步实例化后直接返回）、IsAssetExists（返回 true）。
// CreateObjectAsyncRight 返回值类型（含字符串的结构体）不便构造，命中时只记诊断（目前没查到英雄资源走它）。
//
// 生命周期：资源包与预制体整局常驻（DontUnloadUnusedAsset，挂在 DontDestroyOnLoad 的未激活节点下），不进 DYResourceManager 的池，
// ClearResourcePool / WarOverClearResourcePool 不会动到它们；ObjectPoolManager 按预制体实例号建池，同一个预制体对象 = 同一个池，复用正常。
// 材质：包里是作者工程的同名替身 shader，按名字换成游戏的（Shader.Find）；找不到的记诊断（GFDIAG hero-scratch shader-missing）。
using System;
using System.Collections.Generic;
using System.IO;
using HarmonyLib;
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
        var (fixedCount, missing) = FixShaders(copy);
        prefabs[key] = copy;
        HeroScratch.Diag("res-hit-" + role, $"hero={h.Sid} role={role} path={requested} <- {src.File}:{src.Prefab} shaders_fixed={fixedCount} shaders_missing={missing}");
        return copy;
    }

    static (int, int) FixShaders(GameObject go)
    {
        int fixedCount = 0, missing = 0;
        foreach (var r in go.GetComponentsInChildren<Renderer>(true))
        foreach (var m in r.sharedMaterials)
        {
            if (m == null || m.shader == null) continue;
            var name = m.shader.name;
            var real = Shader.Find(name);
            if (real == null || !real.isSupported)
            {
                missing++;
                HeroScratch.Diag("shader-missing", $"material={m.name} shader={name}: not found in the game (Shader.Find)", 10);
                continue;
            }

            if (real.Pointer != m.shader.Pointer)
            {
                m.shader = real;
                fixedCount++;
            }
        }

        return (fixedCount, missing);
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

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager))]
static class HeroAssetPatches
{
    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.Load))]
    static bool Load(string __0, ref UnityEngine.Object __result)
    {
        var p = HeroAssets.For(__0, "Load", out var matched);
        if (!matched) return true;
        __result = p;                 // 没有就交 null（与原版"资源不存在"同结果），不让原版去包里找一个不存在的路径
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadAsync))]
    static bool LoadAsync(string __0, Il2CppSystem.Action<UnityEngine.Object> __2)
    {
        var p = HeroAssets.For(__0, "LoadAsync", out var matched);
        if (!matched) return true;
        try { __2?.Invoke(p); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG hero-scratch res-error LoadAsync callback path={__0}: {e}"); }
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateGameObject))]
    static bool CreateGameObject(string __0, bool __1, ref GameObject __result)
    {
        var p = HeroAssets.For(__0, "CreateGameObject", out var matched);
        if (!matched) return true;
        __result = p != null ? HeroAssets.Spawn(p, __1) : null;
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsync))]
    static bool CreateObjectAsync(string __0, bool __2, ref Transform __result)
    {
        var p = HeroAssets.For(__0, "CreateObjectAsync", out var matched);
        if (!matched) return true;
        __result = p != null ? HeroAssets.Spawn(p, __2).transform : null;
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsyncRight))]
    static void CreateObjectAsyncRight(string __0)
    {
        if (HeroAssets.Match(__0).Hero != null)
            HeroScratch.Diag("res-async-right", $"CreateObjectAsyncRight path={__0}: not served by the mod (report this path)");
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.IsAssetExists))]
    static bool IsAssetExists(string __0, ref bool __result)
    {
        var p = HeroAssets.For(__0, "IsAssetExists", out var matched);
        if (!matched) return true;
        __result = p != null;
        return false;
    }
}
