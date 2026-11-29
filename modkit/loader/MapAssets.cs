// mod 自带地图的客户端资源：场景包路径、预制体。
//  - DYResourceManager.GetAssetBundlePath("data<地图号>") 返回 mod 目录里的场景包（游戏用 LoadFromFileAsync(路径, 0, 50) 加载，所以场景包带 50 字节前缀，打包时加好）。
//  - DYResourceManager.Load / IsAssetExists 等：路径是 mod 地图的预制体时，从 mod 的资源包里取（资源包用 AssetBundle.LoadFromFile，不带前缀）。
//    预制体材质用的是工程里的替身 shader（不进包），加载后统一换成游戏自己的场景 shader。
//  - layerculldistancedata 按场景名查行：mod 地图没有行，取 like 地图的。
using System;
using System.Collections.Generic;
using System.IO;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;

namespace GFMod.Loader;

static class MapAssets
{
    static readonly Dictionary<int, AssetBundle> Bundles = new();
    static readonly Dictionary<string, GameObject> Prefabs = new();
    static readonly string[] ShaderNames =
    {
        "Lightweight Render Pipeline/M1/Scene", "Lightweight Render Pipeline/Simple Lit", "Lightweight Render Pipeline/Unlit", "Standard", "Sprites/Default"
    };

    static IEnumerable<ModInfo> Mods => Plugin.Active ? Plugin.Scan.Mods : Array.Empty<ModInfo>();

    public static bool Any
    {
        get
        {
            foreach (var mod in Mods)
                if (mod.Maps.Count > 0)
                    return true;
            return false;
        }
    }

    public static string SceneBundlePath(string name)
    {
        var hit = MapPaths.ByBundleName(Mods, name);
        return hit == null ? null : MapPaths.ScenePath(hit.Value.Mod, hit.Value.Map);
    }

    public static GameObject Prefab(string path)
    {
        var hit = MapPaths.ByPrefab(Mods, path);
        if (hit == null) return null;
        var (mod, map, asset) = hit.Value;
        if (Prefabs.TryGetValue(asset, out var cached) && cached != null) return cached;
        try
        {
            if (!Bundles.TryGetValue(map.Id, out var bundle) || bundle == null)
            {
                var file = MapPaths.AssetsPath(mod, map);
                bundle = AssetBundle.LoadFromFile(file);
                if (bundle == null)
                {
                    Plugin.L.LogError($"地图 {map.Id}：资源包 {file} 加载失败（必须用 Unity 2018.4 打包，目标平台 Windows）");
                    return null;
                }

                Bundles[map.Id] = bundle;
            }

            var go = bundle.LoadAsset(asset, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
            if (go == null)
            {
                Plugin.L.LogError($"地图 {map.Id}：资源包里没有预制体 {asset}");
                return null;
            }

            go.hideFlags = HideFlags.DontUnloadUnusedAsset;
            FixShaders(map.Id, go);
            Prefabs[asset] = go;
            Plugin.L.LogMessage($"地图 {map.Id}：载入预制体 {asset}");
            return go;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"地图 {map.Id}：载入预制体 {asset} 失败: {e}");
            return null;
        }
    }

    /// <summary>材质的 shader 是工程里的替身（不在包里，引用丢失）：换成游戏自己的场景 shader，颜色等属性按名字保留。</summary>
    static void FixShaders(int mapId, GameObject go)
    {
        Shader real = null;
        string used = null;
        foreach (var name in ShaderNames)
        {
            var s = Shader.Find(name);
            if (s != null && s.isSupported)
            {
                real = s;
                used = name;
                break;
            }
        }

        var fixedCount = 0;
        foreach (var r in go.GetComponentsInChildren<Renderer>(true))
        foreach (var m in r.sharedMaterials)
        {
            if (m == null) continue;
            if (real == null)
            {
                Plugin.L.LogWarning($"地图 {mapId}：找不到可用的 shader，材质 {m.name} 会显示成粉红");
                continue;
            }

            m.shader = real;
            fixedCount++;
        }

        if (fixedCount > 0) Plugin.L.LogMessage($"地图 {mapId}：{fixedCount} 个材质换成 shader {used}");
    }

    /// <summary>layerculldistancedata 里没有 mod 地图的行：用 like 地图的。</summary>
    public static string CullSceneFor(string sceneName)
    {
        if (!int.TryParse(sceneName, out var id)) return null;
        var hit = MapPaths.ById(Mods, id);
        return hit == null || hit.Value.Map.Like == 0 ? null : hit.Value.Map.Like.ToString();
    }
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager))]
static class MapResourcePatches
{
    [HarmonyPostfix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.GetAssetBundlePath))]
    static void BundlePath(string __0, ref string __result)
    {
        var path = MapAssets.SceneBundlePath(__0);
        if (path == null) return;
        __result = path;
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.Load))]
    static bool Load(string __0, ref UnityEngine.Object __result)
    {
        if (!MapAssets.Any) return true;
        var go = MapAssets.Prefab(__0);
        if (go == null) return true;
        __result = go;
        return false;
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.IsAssetExists))]
    static bool Exists(string __0, ref bool __result)
    {
        if (!MapAssets.Any || MapPaths.ByPrefab(Plugin.Scan.Mods, __0) == null) return true;
        __result = true;
        return false;
    }
}

[HarmonyPatch(typeof(DataHelper.LayerCullDistanceData), nameof(DataHelper.LayerCullDistanceData.GetSceneData))]
static class LayerCullPatch
{
    static void Postfix(DataHelper.LayerCullDistanceData __instance, string __0,
                        ref Il2CppSystem.Collections.Generic.List<DataHelper.LayerInfoClass> __result)
    {
        if (__result != null && __result.Count > 0) return;
        var like = MapAssets.CullSceneFor(__0);
        if (like == null) return;
        try
        {
            __result = __instance.GetSceneData(like);
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"layerculldistancedata：取 {like} 的行失败: {e.Message}");
        }
    }
}
