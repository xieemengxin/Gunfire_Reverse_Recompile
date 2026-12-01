// 从零的怪物模型（client.json monsters[].model.motion 为 null）的资源：modeldata 行里 Res/Characters/Monsters/Common/<模型号>/<模型号>[后缀] 的请求，
// 直接交出 mod 资源包里按角色（body / gallery / dead / slay / unbalance，bundle.roles）登记的预制体，不载入任何原版模板（Looks 那一套是写了 motion 的
// "取原版模板 -> 换"，这里没有原版可换）。路径与角色的约定在 MonsterModelSpec（ScratchPath / RoleOf），规格在 sdk/gfmod_sdk/monstermodel.py。
//
// 资源入口与从零英雄 / mod 地图同一处拦截（ModResources：Load / LoadAsync / CreateGameObject / CreateObjectAsync / CreateObjectAsyncRight /
// LoadAsyncObjectList / IsAssetExists）。怪物的创建入口都落在这几个上（旧版 IDA 库的调用序列，modkit/dev/client_calls.py）：
//   本体：NewPlayerObject.CreateModel -> ObjectPoolManager.CreateGameObjectByPrefab -> GetObjectFromCacheByPath（CheckAsyncPool 只查异步池，mod 路径不在） -> Load；
//   死亡 / 斩杀 / 失衡：OCRagdollNormal.AddRagdoll、OCRagdollBreak.CreateBrokenRagdoll、OCRagdollBase.CreateNoColRagdoll -> ObjectPoolManager.CreateGameObjectByPrefab_PR
//     -> GetObjectFromCacheByPath -> Load；
//   预载：ModelData.PreCreateModelAndEffect（只预载含 "Monsters/Common" 的路径）-> PreloadByPath -> ObjectPoolManager.InitPool -> Load；
//   异步：ObjectPoolManager.CreateObjectAsync / SkillHitCreateObjectAsync -> CreateObjectAsyncRight（ModResources 先把预制体放进 gameObjectPool[路径]）；
//   CanAsyncLoad 只被 CreateObjectAsync(Right) 调用，那两个入口已先处理。
//
// 生命周期同 HeroAssets：资源包与预制体整局常驻（DontUnloadUnusedAsset，挂在 DontDestroyOnLoad 的未激活节点下），不进 DYResourceManager 的池；
// ObjectPoolManager 按预制体对象建池，同一个副本 = 同一个池，同一局多只、死亡回收再刷都复用它；对象池按路径缓存，mod 路径与原版路径是不同的键。
// 材质（ModMaterials）：bundle.shader / materials 声明的目标 shader，没声明的材质可用就保留、坏了的换成角色 shader M1/Character（没有原版模板可取主 shader；
// 原版怪物 2101 的主 shader 也是它）；材质声明（outline_width / material_props / …）按角色生效。有 shader 没取到的副本标成待修，下次取用时重试。
// 诊断：GFDIAG monster-scratch res-roles / res-hit-<角色> / res-<入口>-<角色> / res-missing-<角色> / bundle-failed / res-error。
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace GFMod.Loader;

static class MonsterAssets
{
    static readonly Dictionary<string, AssetBundle> bundles = new(StringComparer.OrdinalIgnoreCase);
    static readonly HashSet<string> failedBundles = new(StringComparer.OrdinalIgnoreCase);
    static readonly Dictionary<string, GameObject> prefabs = new(StringComparer.Ordinal);   // "<模型号>/<角色>" -> 预制体副本
    static readonly Dictionary<string, MaterialFixState> fixStates = new(StringComparer.Ordinal);
    static readonly HashSet<int> described = new();
    static GameObject holder;

    /// <summary>请求路径是不是某个从零怪物模型的资源；是则返回 (mod, 怪物, 角色)。</summary>
    public static (ModInfo Mod, MonsterRow Monster, string Role) Match(string path)
    {
        if (string.IsNullOrEmpty(path) || path.IndexOf("/Monsters/", StringComparison.OrdinalIgnoreCase) < 0) return (null, null, null);
        foreach (var (mod, m) in MonsterScratch.All())
        {
            var role = MonsterModelSpec.RoleOf(path, m.Shape);
            if (role != null) return (mod, m, role);
        }

        return (null, null, null);
    }

    static AssetBundle Bundle(ModInfo mod, MonsterRow m)
    {
        var full = Path.Combine(mod.Dir, m.Model.Bundle);
        if (bundles.TryGetValue(full, out var b) && b != null) return b;
        if (failedBundles.Contains(full)) return null;
        b = AssetBundle.LoadFromFile(full);
        if (b == null)
        {
            failedBundles.Add(full);
            Plugin.L.LogError($"GFDIAG monster-scratch bundle-failed monster={m.Sid} model={m.Shape} file={m.Model.Bundle}（必须用 Unity 2018.4 打包，目标平台 Windows）");
            return null;
        }

        bundles[full] = b;
        return b;
    }

    /// <summary>某个角色的预制体副本（缓存）；角色没登记、包里没有就 null（并记诊断）。</summary>
    public static GameObject Prefab(ModInfo mod, MonsterRow m, string role, string requested)
    {
        var key = m.Shape + "/" + role;
        if (prefabs.TryGetValue(key, out var cached) && cached != null)
        {
            if (fixStates.TryGetValue(key, out var st) && st.ShouldRetry(Time.realtimeSinceStartup)) FixMaterials(m, role, cached, key, requested);
            return cached;
        }

        if (described.Add(m.Shape))
        {
            var parts = new List<string>();
            foreach (var kv in m.Model.Roles) parts.Add($"{kv.Key}={kv.Value}");
            MonsterScratch.Diag("res-roles", $"monster={m.Sid} model={m.Shape} bundle={m.Model.Bundle} {string.Join(" ", parts)}");
        }

        if (!m.Model.Roles.TryGetValue(role, out var name))
        {
            MonsterScratch.Diag("res-missing-" + role, $"monster={m.Sid} model={m.Shape} role={role} path={requested}: the model has no prefab for this role");
            return null;
        }

        var asset = Bundle(mod, m)?.LoadAsset(name, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        if (asset == null)
        {
            MonsterScratch.Diag("res-missing-" + role, $"monster={m.Sid} model={m.Shape} role={role}: bundle {m.Model.Bundle} has no GameObject '{name}'");
            return null;
        }

        asset.hideFlags = HideFlags.DontUnloadUnusedAsset;
        if (holder == null)
        {
            holder = new GameObject("GFModMonsterPrefabs");
            UnityEngine.Object.DontDestroyOnLoad(holder);
            holder.SetActive(false);
        }

        // 副本挂在未激活节点下、自身保持激活：游戏从它实例化出来的对象是激活的。名字 = 请求路径的最后一段（游戏用 Path.GetFileName 给实例命名，同原版资源）
        var copy = UnityEngine.Object.Instantiate(asset, holder.transform, false).Cast<GameObject>();
        copy.name = requested.Substring(requested.Replace('\\', '/').LastIndexOf('/') + 1);
        prefabs[key] = copy;
        FixMaterials(m, role, copy, key, requested);
        return copy;
    }

    static void FixMaterials(MonsterRow m, string role, GameObject copy, string key, string requested)
    {
        var bm = m.Model.BundleMaterials ?? BundleMaterials.Empty;
        var job = new MaterialJob
        {
            Owner = "monster:" + m.Shape, Role = role, Roles = m.Model.Roles.Keys, Decl = bm.Decl,
            Target = (name, cur) => bm.TargetFor(name) ?? (ModMaterials.Usable(cur) ? null : HeroModelSpec.DefaultShader),
            SourceOf = bm.SourceOf
        };
        var res = ModMaterials.Fix(copy, job);
        if (!fixStates.TryGetValue(key, out var st)) fixStates[key] = st = new MaterialFixState();
        st.Record(res.Missing, Time.realtimeSinceStartup);
        MonsterScratch.Diag("res-hit-" + role, $"monster={m.Sid} model={m.Shape} role={role} path={requested} <- {m.Model.Bundle}:{m.Model.Roles[role]} " +
                                                $"shaders_fixed={res.Fixed} shaders_missing={res.Missing}{(st.Pending ? " pending=retry" : "")} attempt={st.Attempts}");
    }

    /// <summary>ModResources 共用：路径命中就给预制体（拿不到为 null），否则 matched = false。异常吞掉记日志（资源入口不能抛）。</summary>
    public static GameObject For(string path, string api, out bool matched)
    {
        matched = false;
        try
        {
            var (mod, m, role) = Match(path);
            if (m == null) return null;
            matched = true;
            var p = Prefab(mod, m, role, path);
            MonsterScratch.Diag("res-" + api + "-" + role, $"{api} path={path} -> {(p != null ? "mod prefab" : "MISSING")}", 4);
            return p;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG monster-scratch res-error {api} path={path}: {e}");
            return null;
        }
    }
}
