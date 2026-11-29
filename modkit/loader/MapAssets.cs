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
    static string[] ids;

    /// <summary>所有 mod 地图号的字符串（一次算好）；没有 mod 地图时是空数组。</summary>
    public static string[] Ids
    {
        get
        {
            if (ids != null) return ids;
            var list = new List<string>();
            foreach (var mod in Mods)
            foreach (var map in mod.Maps)
                list.Add(map.Id.ToString());
            return ids = list.ToArray();
        }
    }

    public static bool Any => Ids.Length > 0;

    public static string SceneBundlePath(string name)
    {
        if (!MapPaths.MayBeSceneBundle(name) || !Any) return null;
        var hit = MapPaths.ByBundleName(Mods, name);
        return hit == null ? null : MapPaths.ScenePath(hit.Value.Mod, hit.Value.Map);
    }

    public static GameObject Prefab(string path)
    {
        if (!MapPaths.MayBeMapPath(Ids, path)) return null;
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
        MapDiag.Arm(__0);
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.Load))]
    static bool Load(string __0, ref UnityEngine.Object __result)
    {
        var go = MapAssets.Prefab(__0);
        if (go == null) return true;
        __result = go;
        return false;
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.IsAssetExists))]
    static bool Exists(string __0, ref bool __result)
    {
        if (!MapPaths.MayBeMapPath(MapAssets.Ids, __0) || MapPaths.ByPrefab(Plugin.Scan.Mods, __0) == null) return true;
        __result = true;
        return false;
    }
}

[HarmonyPatch(typeof(DataHelper.LayerCullDistanceData), nameof(DataHelper.LayerCullDistanceData.GetSceneData))]
static class LayerCullPatch
{
    static readonly Dictionary<string, Il2CppSystem.Collections.Generic.List<DataHelper.LayerInfoClass>> Cache = new();

    static void Postfix(DataHelper.LayerCullDistanceData __instance, string __0,
                        ref Il2CppSystem.Collections.Generic.List<DataHelper.LayerInfoClass> __result)
    {
        if (__result != null && __result.Count > 0) return;
        if (!MapAssets.Any || __0 == null || __0.Length != 7 || __0[0] != '8') return;      // 廉价排除：只处理 mod 地图的场景名
        if (Cache.TryGetValue(__0, out var cached))
        {
            if (cached != null) __result = cached;
            return;
        }

        var like = MapAssets.CullSceneFor(__0);
        if (like == null) return;
        try
        {
            var row = __instance.GetSceneData(like);
            Cache[__0] = row != null && row.Count > 0 ? row : null;
            if (Cache[__0] != null) __result = row;
            Plugin.L.LogMessage($"layerculldistancedata：场景 {__0} 没有行，取 {like} 的行：{(row == null ? "也没有（和原版缺行时一样，不做按层剔除）" : row.Count + " 层")}");
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"layerculldistancedata：取 {like} 的行失败: {e.Message}");
        }
    }
}

/// <summary>进入 mod 地图场景后的一次性诊断：渲染器 / 灯 / 阴影与质量设置、约 3 秒的平均帧时间。设了 BepInEx/gfmod/diag_scene 文件时对任何场景都记（用来和原版地图对照）。</summary>
static class MapDiag
{
    static string armedScene;
    static string lastScene;
    static int frames, check;
    static float acc;
    static bool any;

    public static void Arm(string bundleName)
    {
        if (bundleName != null && bundleName.Length == 11) armedScene = bundleName.Substring(4);
    }

    public static void Tick()
    {
        if (!MapAssets.Any && !File.Exists(Path.Combine(Plugin.StateDir, "diag_scene"))) return;
        if (++check % 30 != 0 && armedScene == null) return;
        try
        {
            var name = UnityEngine.SceneManagement.SceneManager.GetActiveScene().name;
            if (name != lastScene)
            {
                lastScene = name;
                frames = 0;
                acc = 0;
                any = name == armedScene || File.Exists(Path.Combine(Plugin.StateDir, "diag_scene"));
                return;
            }

            if (!any) return;
            frames++;
            acc += Time.unscaledDeltaTime;
            if (frames < 180) return;
            any = false;
            armedScene = null;
            Report(name, acc / frames);
        }
        catch (Exception e)
        {
            any = false;
            Plugin.L.LogWarning($"场景诊断失败: {e.Message}");
        }
    }

    static void Report(string scene, float avg)
    {
        var renderers = UnityEngine.Object.FindObjectsOfType<Renderer>();
        var lights = UnityEngine.Object.FindObjectsOfType<Light>();
        int shadowCasters = 0, probeOn = 0, lightmapped = 0;
        foreach (var r in renderers)
        {
            if (r.shadowCastingMode != UnityEngine.Rendering.ShadowCastingMode.Off) shadowCasters++;
            if (r.lightProbeUsage != UnityEngine.Rendering.LightProbeUsage.Off) probeOn++;
            if (r.lightmapIndex >= 0 && r.lightmapIndex < 65534) lightmapped++;
        }

        Plugin.L.LogMessage($"[场景诊断] {scene}：平均帧时间 {avg * 1000f:F1} ms（{1f / Math.Max(avg, 1e-6f):F0} fps，{180} 帧）；渲染器 {renderers.Length}（投影 {shadowCasters}、光照探针 {probeOn}、用光照贴图 {lightmapped}），灯 {lights.Length}");
        foreach (var l in lights)
            Plugin.L.LogMessage($"[场景诊断]   灯 {l.name}：type={l.type} 阴影={l.shadows} 分辨率={l.shadowResolution} 强度={l.intensity:F2} 范围={l.range:F1} cullingMask={l.cullingMask}");
        Plugin.L.LogMessage($"[场景诊断] LightmapSettings：lightmaps={LightmapSettings.lightmaps?.Length ?? 0} lightProbes={(LightmapSettings.lightProbes == null ? "无" : "有")}；" +
                            $"RenderSettings：ambientMode={RenderSettings.ambientMode} fog={RenderSettings.fog}/{RenderSettings.fogMode} 默认反射={RenderSettings.defaultReflectionMode}/{RenderSettings.defaultReflectionResolution} 天空盒={(RenderSettings.skybox == null ? "无" : RenderSettings.skybox.name)}");
        Plugin.L.LogMessage($"[场景诊断] Quality：阴影={QualitySettings.shadows} 距离={QualitySettings.shadowDistance:F0} 级联={QualitySettings.shadowCascades} 分辨率={QualitySettings.shadowResolution} 实时反射探针={QualitySettings.realtimeReflectionProbes} vSync={QualitySettings.vSyncCount} 目标帧率={Application.targetFrameRate}");
    }
}
