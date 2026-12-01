// mod 自己提供的资源路径在游戏资源入口上的统一拦截：从零英雄的模型（HeroAssets：Res/Characters/Hero/<模型号>/<模型号>[_后缀]）、
// 从零怪物的模型（MonsterAssets：Res/Characters/Monsters/Common/<模型号>/<模型号>[_后缀]，怪物的创建入口逐个核对见 MonsterAssets.cs 文件头）与
// mod 地图声明的预制体（MapAssets：Res/ArtMapRootPrefab/<地图号>/AreaN、Res/MapRootPrefab/<地图号>/AirWall/AirWall、Res/SceneEffects/<地图号>/EffectRoot）。
// 这些路径不在游戏的任何资源包里，交给原版就是 DetectAssetBundle 为空 -> DYResourceManager.LoseResource(path)（累计到 maxloseResourceCount = 1
// 就出大厅的"检测到资源缺失"提示）。会走到 LoseResource 的入口（IDA：LoseResource 0x181388f40 的全部调用者）：
//   Load / LoadAsync / CreateObjectAsync / CreateObjectAsyncRight / LoadAsyncObjectList（这五个按路径找包）、
//   BindObject / OnResListLoadCompleted / SaveAssetBundle（找到包之后的回调，纯 mod 路径到不了）、LoadSubSprite(InAtlas) / LoadFontAsset（图标 / 字体：Looks / ModIcons 管）、
//   EngineLogicLink.L2CLog（逻辑层报 "Logicdata" / "Mapdata"，不是路径）。
// 处理：
//   - Load / LoadAsync / CreateGameObject / CreateObjectAsync / IsAssetExists：命中就直接交出 mod 的预制体（或实例），不进原版。
//   - CreateObjectAsyncRight（ObjectPoolManager.CreateObjectAsync / SkillHitCreateObjectAsync 经它）与 LoadAsyncObjectList：两者都先查
//     DYResourceManager.gameObjectPool[路径]，有就直接用（前者交出它，后者当作已载入、从列表里去掉）。命中时先把 mod 的预制体放进这个池，
//     原版自己走"池里有"的那一支（前者的返回值是含字符串的结构体，不在补丁里构造）。池只是字典：ClearResourcePool / WarOverClearResourcePool
//     只清字典、不销毁对象，清掉后下次再放；预制体本身由 HeroAssets / MapAssets 常驻。
//   - LoadAsyncObjectList 是实机缺失记录的来源：WarSceneManager.PrefabAllRes 进局预载入（标签 warscene_preload）把
//     ScenePrefabComponent.PrefabPathDict（各区域的 AreaN / EffectRoot …）和 HeroCtrlMgr.GetAsyncLoadHeroList（队友模型 _Teammate …）一起交给它。
//     原版地图缺某条路径时：LoseResource + 报错日志、从列表里去掉、其余照常载入（judgeLoadCompleted 照常），之后 ScenePrefabComponent 用 Load 取到 null 跳过——
//     不影响进图，只多一条缺失。mod 声明了却拿不到的路径（包里没有、包加载失败）在这里同样去掉（与 Load 交 null 一致，诊断已由 HeroAssets / MapAssets 记）。
//     列表里 mod 武器外观的路径（Looks 的别名）按 Load 同一条规则改写成模板路径，预载入的是模板。
// 诊断：GFDIAG hero-scratch res-<入口>-<角色>（HeroAssets）、GFDIAG monster-scratch res-<入口>-<角色>（MonsterAssets）、
// GFDIAG res-preload tag=… seeded=… dropped=… rewritten=…、GFDIAG res-pool path=…。
using System;
using System.Collections.Generic;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class ModResources
{
    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);

    static void Diag(string key, string text, int max = 6)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage("GFDIAG " + text);
    }

    /// <summary>路径是不是 mod 自己提供的（matched）；是则返回预制体（拿不到为 null）。异常吞掉记日志（不能让资源入口抛）。</summary>
    public static GameObject Serve(string path, string api, out bool matched)
    {
        matched = false;
        if (!Plugin.Active || string.IsNullOrEmpty(path)) return null;
        var p = HeroAssets.For(path, api, out matched);
        if (matched) return p;
        p = MonsterAssets.For(path, api, out matched);
        if (matched) return p;
        try
        {
            if (!MapAssets.Declares(path)) return null;
            matched = true;
            return MapAssets.Prefab(path);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG res-error {api} path={path}: {e}");
            return null;
        }
    }

    /// <summary>IsAssetExists：英雄 / 怪物看预制体拿不拿得到；地图声明了就算存在（不为此加载资源包）。</summary>
    public static bool Exists(string path, out bool matched)
    {
        var p = HeroAssets.For(path, "IsAssetExists", out matched);
        if (matched) return p != null;
        p = MonsterAssets.For(path, "IsAssetExists", out matched);
        if (matched) return p != null;
        try
        {
            matched = Plugin.Active && !string.IsNullOrEmpty(path) && MapAssets.Declares(path);
        }
        catch (Exception e)
        {
            matched = false;
            Plugin.L.LogError($"GFDIAG res-error IsAssetExists path={path}: {e}");
        }

        return matched;
    }

    /// <summary>把 mod 的预制体放进 DYResourceManager.gameObjectPool[路径]（原版"池里有"的那一支就会用它）。</summary>
    public static bool Seed(string path, GameObject prefab, string api)
    {
        try
        {
            var pool = GameCoder.Engine.DYResourceManager.gameObjectPool;
            if (pool == null || prefab == null) return false;
            if (pool.ContainsKey(path)) return true;
            pool[path] = prefab;
            Diag("pool-" + api, $"res-pool path={path} api={api} -> mod prefab {prefab.name}", 8);
            return true;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG res-error seed {api} path={path}: {e.Message}");
            return false;
        }
    }

    /// <summary>LoadAsyncObjectList 的列表：mod 的路径放进池（拿不到的去掉），mod 武器外观的路径改写成模板路径。</summary>
    public static void Preload(Il2CppSystem.Collections.Generic.List<string> list, string tag)
    {
        if (!Plugin.Active || list == null) return;
        int seeded = 0, dropped = 0, rewritten = 0;
        var names = new List<string>();
        try
        {
            for (var i = list.Count - 1; i >= 0; i--)
            {
                var path = list[i];
                if (string.IsNullOrEmpty(path)) continue;
                var p = Serve(path, "LoadAsyncObjectList", out var matched);
                if (matched)
                {
                    if (p != null && Seed(path, p, "LoadAsyncObjectList")) seeded++;
                    else
                    {
                        list.RemoveAt(i);
                        dropped++;
                    }

                    if (names.Count < 8) names.Add(path + (p != null ? "" : " (missing)"));
                    continue;
                }

                var r = path;
                if (Looks.Rewrite(ref r) != null && r != path)
                {
                    list[i] = r;
                    rewritten++;
                    if (names.Count < 8) names.Add(path + " -> " + r);
                }
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG res-error LoadAsyncObjectList tag={tag}: {e}");
        }

        if (seeded + dropped + rewritten > 0)
            Diag("preload-" + tag, $"res-preload tag={tag} seeded={seeded} dropped={dropped} rewritten={rewritten} paths=[{string.Join(" ; ", names)}]", 6);
    }
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager))]
static class ModResourcePatches
{
    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.Load))]
    static bool Load(string __0, ref UnityEngine.Object __result)
    {
        var p = ModResources.Serve(__0, "Load", out var matched);
        if (!matched) return true;
        __result = p;                 // 没有就交 null（与原版"资源不存在"同结果），不让原版去包里找一个不存在的路径
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadAsync))]
    static bool LoadAsync(string __0, Il2CppSystem.Action<UnityEngine.Object> __2)
    {
        var p = ModResources.Serve(__0, "LoadAsync", out var matched);
        if (!matched) return true;
        try { __2?.Invoke(p); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG res-error LoadAsync callback path={__0}: {e}"); }
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateGameObject))]
    static bool CreateGameObject(string __0, bool __1, ref GameObject __result)
    {
        var p = ModResources.Serve(__0, "CreateGameObject", out var matched);
        if (!matched) return true;
        __result = p != null ? HeroAssets.Spawn(p, __1) : null;
        return false;
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsync))]
    static bool CreateObjectAsync(string __0, bool __2, ref Transform __result)
    {
        var p = ModResources.Serve(__0, "CreateObjectAsync", out var matched);
        if (!matched) return true;
        __result = p != null ? HeroAssets.Spawn(p, __2).transform : null;
        return false;
    }

    /// <summary>先查 gameObjectPool：命中就把 mod 的预制体放进池，原版走"池里有"交出它。拿不到的（mod 声明了却没有）照原版报缺失。</summary>
    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsyncRight))]
    static void CreateObjectAsyncRight(string __0)
    {
        var p = ModResources.Serve(__0, "CreateObjectAsyncRight", out var matched);
        if (matched && p != null) ModResources.Seed(__0, p, "CreateObjectAsyncRight");
    }

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadAsyncObjectList))]
    static void LoadAsyncObjectList(Il2CppSystem.Collections.Generic.List<string> __0, string __2) => ModResources.Preload(__0, __2);

    [HarmonyPrefix, HarmonyPriority(Priority.First), HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.IsAssetExists))]
    static bool IsAssetExists(string __0, ref bool __result)
    {
        var exists = ModResources.Exists(__0, out var matched);
        if (!matched) return true;
        __result = exists;
        return false;
    }
}
