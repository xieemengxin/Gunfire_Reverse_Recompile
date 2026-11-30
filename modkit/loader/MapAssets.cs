// mod 自带地图的客户端资源：场景包路径、预制体。
//  - DYResourceManager.GetAssetBundlePath("data<地图号>") 返回 mod 目录里的场景包（游戏用 LoadFromFileAsync(路径, 0, 50) 加载，所以场景包带 50 字节前缀，打包时加好）。
//  - 路径是 mod 地图声明的预制体时，从 mod 的资源包里取（资源包用 AssetBundle.LoadFromFile，不带前缀）；各加载入口的拦截在 ModResources。
//    预制体材质用的是工程里的替身 shader（不进包），加载后统一换成游戏自己的场景 shader（ModMaterials：按游戏 shader 表取 M1/Scene，
//    裁剪材质用它的 alpha test 变体；取不到的标成待修，下次取用时重试）。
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

    /// <summary>路径是某个 mod 地图声明的预制体（client.json maps[].prefabs）。</summary>
    public static bool Declares(string path) => Any && MapPaths.MayBeMapPath(Ids, path) && MapPaths.ByPrefab(Mods, path) != null;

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
        if (Prefabs.TryGetValue(asset, out var cached) && cached != null)
        {
            if (FixStates.TryGetValue(asset, out var st) && st.ShouldRetry(Time.realtimeSinceStartup)) FixShaders(map.Id, asset, cached);
            return cached;
        }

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
            Prefabs[asset] = go;
            FixShaders(map.Id, asset, go);
            Plugin.L.LogMessage($"地图 {map.Id}：载入预制体 {asset}");
            return go;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"地图 {map.Id}：载入预制体 {asset} 失败: {e}");
            return null;
        }
    }

    const string SceneShader = "Lightweight Render Pipeline/M1/Scene";
    static readonly Dictionary<string, MaterialFixState> FixStates = new(StringComparer.Ordinal);

    /// <summary>
    ///     材质的 shader 是工程里的替身（不在包里，引用丢失）：全部换成游戏的场景 shader（ModMaterials 按游戏 shader 表取，颜色 / 贴图等属性按名字保留，
    ///     接了贴图的槽开关键字，裁剪材质用 alpha test）。按表取不到时退到 Shader.Find 的老顺序。有材质没换上就标成待修，下次取用时重试。
    /// </summary>
    static void FixShaders(int mapId, string asset, GameObject go)
    {
        Shader fallback = null;
        foreach (var name in ShaderNames)
        {
            var s = Shader.Find(name);
            if (s != null && s.isSupported)
            {
                fallback = s;
                break;
            }
        }

        var job = new MaterialJob { Owner = "map:" + mapId, Role = asset, Roles = new[] { asset }, Target = (_, _) => SceneShader, Fallback = fallback };
        var res = ModMaterials.Fix(go, job);
        if (!FixStates.TryGetValue(asset, out var st)) FixStates[asset] = st = new MaterialFixState();
        st.Record(res.Missing, Time.realtimeSinceStartup);
        if (res.Missing > 0) Plugin.L.LogWarning($"地图 {mapId}：{asset} 有 {res.Missing} 个材质找不到可用的 shader（会显示成粉红），下次取用时重试");
        else if (res.Fixed > 0) Plugin.L.LogMessage($"地图 {mapId}：{asset} 的 {res.Fixed} 个材质换成游戏的场景 shader");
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
        // 只读游戏里保留着的属性：Renderer.shadowCastingMode / lightProbeUsage、Light.shadowResolution / cullingMask、整个 LightmapSettings、
        // RenderSettings.ambientMode / fogMode / defaultReflection*、QualitySettings.shadows / shadowCascades / shadowResolution / realtimeReflectionProbes / vSyncCount
        // 在游戏里都被裁掉了（实机：LightmapSettings 让整段诊断失败）
        var lightmapped = 0;
        foreach (var r in renderers)
            if (r.lightmapIndex >= 0 && r.lightmapIndex < 65534) lightmapped++;

        Plugin.L.LogMessage($"[场景诊断] {scene}：平均帧时间 {avg * 1000f:F1} ms（{1f / Math.Max(avg, 1e-6f):F0} fps，{180} 帧）；渲染器 {renderers.Length}（用光照贴图 {lightmapped}），灯 {lights.Length}");
        foreach (var l in lights)
            Plugin.L.LogMessage($"[场景诊断]   灯 {l.name}：type={l.type} 阴影={l.shadows} 强度={l.intensity:F2} 范围={l.range:F1}");
        Plugin.L.LogMessage($"[场景诊断] RenderSettings：fog={RenderSettings.fog} 天空盒={(RenderSettings.skybox == null ? "无" : RenderSettings.skybox.name)}；Quality：阴影距离={QualitySettings.shadowDistance:F0} 目标帧率={Application.targetFrameRate}");
    }
}
