// 外观：换贴图、网格、动画与图标。
// 武器：自带模型的武器使用自己的外形号（= 武器 SID）。游戏按外形号拼出模型路径去加载；这里把路径换回动作模板
//（model.json 的 motion）的，拿到模板的模型后做一份副本：子节点按新外形号改名、贴图换掉，再交还给游戏。
// 游戏按 "<外形号>_Right" / "<外形号>_Left" / "<外形号>_OtherShow" 这些名字找子节点，所以改名是必须的。
// 怪物：自带模型的怪物有自己的模型号（SID + 10000）。它的 modeldata 行里各路径字段的目录编号换成了自己的模型号（见 ModelPaths），
// 游戏按这些路径加载；这里同样把路径换回模板的，做副本、换贴图 / 网格 / 动画。怪物的子节点不改名（没有证据表明游戏按模型号找怪物的子节点）。
// 两者走同一套"取模板预制体 -> 副本 -> 换"的机制，区别只在"自己的路径片段 -> 模板的路径片段"的对照（Look.Aliases）。
// 从零的怪物模型（client.json 的 motion 为 null）不经这里：没有模板，预制体由 MonsterAssets 按角色直接从资源包交出。
// 游戏的资源包与模板的预制体都不动。
// 资源包预制体（model.json bundle.prefabs）：材质走 ModMaterials（声明的目标 shader，坏掉的换成模板的主 shader，材质声明按模板预制体名生效；
// 缺 shader 的副本下次取用时重试）。Load 交出副本；CreateGameObject / CreateObjectAsync 直接实例化副本、CreateObjectAsyncRight 把副本放进
// gameObjectPool[原路径]、LoadAsync 同步交出副本——这些入口原先会按改写后的路径实例化原版模板（静默用回原版模型）。
using System;
using System.Collections.Generic;
using System.IO;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;

namespace GFMod.Loader;

sealed class Look
{
    public int Sid;                  // 自己的外形号（武器）/ 模型号（怪物）
    public int BaseShape;            // 动作模板的外形号 / 模型号
    public int BaseIcon;
    public bool Monster;
    /// <summary>路径里自己的片段 -> 模板的片段。武器："/Weapons/1903/1903" -> "/Weapons/1002/1002"；怪物："/50011/50011" -> "/2101/2101"。</summary>
    public readonly List<(string Mine, string Theirs)> Aliases = new();
    public string ModDir;
    public ModelSpec Model;
    public string Icon => Model.Icon;
    public readonly Dictionary<string, Texture2D> Loaded = new();
    public readonly Dictionary<string, GfMesh> Meshes = new();
    public AssetBundle Bundle;
    public bool BundleTried;
    public readonly Dictionary<int, RuntimeAnimatorController> Controllers = new();   // 模板 controller 的实例 ID -> 换好动画的
    public Sprite Sprite;
    public bool Described;
}

static class Looks
{
    public const string IconMarker = "gfmodicon_";
    static readonly Dictionary<int, Look> BySid = new();
    static readonly Dictionary<string, UnityEngine.Object> Templates = new();
    static readonly List<(GameObject go, Look look, string key, int tries)> Pending = new();
    static GameObject holder;

    public static IEnumerable<Look> All => BySid.Values;

    /// <summary>shape 是某把 mod 武器自己的外形号时，返回它的动作模板的外形号；否则 0。</summary>
    public static int BaseShapeOf(int shape) => BySid.TryGetValue(shape, out var look) ? look.BaseShape : 0;

    static bool ensured;

    /// <summary>图标表可能比武器表先被读取；外观是在补武器行时登记的，所以这里主动取一次武器表。</summary>
    public static void EnsureRegistered()
    {
        if (ensured) return;
        ensured = true;
        TableData.weapondata.GetData();
    }

    /// <summary>在武器行被补入客户端表时调用：记下 base 的外形号/图标号，并把这一行改成用自己的。幂等。</summary>
    public static void Register(ModInfo mod, WeaponRow w, DataHelper.itemdataclass row)
    {
        if (w.Model == null) return;
        if (!BySid.TryGetValue(w.Sid, out var look))
            BySid[w.Sid] = look = new Look { Sid = w.Sid, ModDir = mod.Dir, Model = w.Model };

        // 有自己模型的武器用自己的外形号；模型取自动作模板，再换上与模板不同的部分
        look.BaseShape = w.Model.Motion;
        look.Aliases.Clear();
        look.Aliases.Add(("/Weapons/" + w.Sid + "/" + w.Sid, "/Weapons/" + w.Model.Motion + "/" + w.Model.Motion));
        row.Shape = w.Sid;

        if (w.Model.Icon != null)
        {
            look.BaseIcon = row.IconID;
            row.IconID = w.Sid;
        }
    }

    /// <summary>
    ///     在 modeldata 行被补入客户端表时调用（怪物）：登记这个模型，并把行里各预制体路径字段换成带自己模型号的路径。
    ///     row 是已克隆的行（motion 模型号那一行的拷贝）。幂等。
    /// </summary>
    public static void RegisterMonster(ModInfo mod, MonsterRow m, DataHelper.modeldataclass row)
    {
        if (m.Model == null || m.Shape <= 0) return;
        if (!BySid.TryGetValue(m.Shape, out var look))
            BySid[m.Shape] = look = new Look { Sid = m.Shape, ModDir = mod.Dir, Model = m.Model, Monster = true };
        look.BaseShape = m.Model.Motion;
        var paths = new Dictionary<string, string>
        {
            ["ModelFile"] = row.ModelFile, ["TeamModelFile"] = row.TeamModelFile, ["GalleryModelFile"] = row.GalleryModelFile,
            ["HandModelFile"] = row.HandModelFile, ["HandSkinModelFile"] = row.HandSkinModelFile, ["DeadModelFile"] = row.DeadModelFile,
            ["RagdollModelFile"] = row.RagdollModelFile, ["UnbalanceRagdollModelFile"] = row.UnbalanceRagdollModelFile
        };
        var (fields, pair, problems) = ModelPaths.Plan(paths, m.Shape);
        foreach (var problem in problems) Plugin.L.LogWarning($"怪物 {m.Sid} 的模型 {m.Shape}（动作模板 {m.Model.Motion}）：{problem}");
        if (pair == null) return;
        look.Aliases.Clear();
        look.Aliases.Add(pair.Value);
        foreach (var (field, path) in fields)
            switch (field)
            {
                case "ModelFile": row.ModelFile = path; break;
                case "TeamModelFile": row.TeamModelFile = path; break;
                case "GalleryModelFile": row.GalleryModelFile = path; break;
                case "HandModelFile": row.HandModelFile = path; break;
                case "HandSkinModelFile": row.HandSkinModelFile = path; break;
                case "DeadModelFile": row.DeadModelFile = path; break;
                case "RagdollModelFile": row.RagdollModelFile = path; break;
                case "UnbalanceRagdollModelFile": row.UnbalanceRagdollModelFile = path; break;
            }
    }

    /// <summary>路径里自己的片段换成模板的（武器 /Weapons/&lt;自己&gt;/&lt;自己&gt;…；怪物 /&lt;模型号&gt;/&lt;模型号&gt;…）。</summary>
    public static Look Rewrite(ref string path)
    {
        if (path == null || BySid.Count == 0) return null;
        foreach (var look in BySid.Values)
        foreach (var (mine, theirs) in look.Aliases)
        {
            var at = path.IndexOf(mine, StringComparison.Ordinal);
            if (at < 0) continue;
            path = path.Substring(0, at) + theirs + path.Substring(at + mine.Length);
            return look;
        }

        return null;
    }

    /// <summary>base 的预制体 -> 换好贴图的副本（每个路径只做一次）。副本挂在一个未激活的节点下，自身保持激活，
    /// 这样游戏再从它实例化出来的对象是正常激活的。</summary>
    public static UnityEngine.Object Template(Look look, string requested, UnityEngine.Object prefab)
    {
        if (Templates.TryGetValue(requested, out var cached) && cached != null)
        {
            if (FixStates.TryGetValue(requested, out var st) && st.ShouldRetry(Time.realtimeSinceStartup) && TemplateShaders.TryGetValue(requested, out var ts))
                FixMaterials(look, cached.Cast<GameObject>(), PrefabKey(look, requested), requested, ts);
            return cached;
        }

        var source = prefab.TryCast<GameObject>();
        if (source == null) return prefab;
        var prefabKey = PrefabKey(look, requested);
        Shader templateShader = null;
        var fromBundle = false;
        if (look.Model.Prefabs.TryGetValue(prefabKey, out var own))
        {
            // 这个预制体整个由 mod 的资源包提供；材质换成游戏的 shader（ModMaterials：声明的，坏掉的换成模板的主 shader）
            var mine = LoadFromBundle<GameObject>(look, own);
            if (mine != null)
            {
                templateShader = ModMaterials.TemplateShader(source);
                source = mine;
                fromBundle = true;
            }
        }

        if (holder == null)
        {
            holder = new GameObject("GFModTemplates");
            UnityEngine.Object.DontDestroyOnLoad(holder);
            holder.SetActive(false);
        }

        var copy = UnityEngine.Object.Instantiate(source, holder.transform, false).Cast<GameObject>();
        // 资源的名字就是路径的最后一段。游戏会拿模型的名字和"按当前武器外形号算出来的名字"比对
        //（切枪时据此决定显示哪个、隐藏哪个），所以副本必须叫请求的那个名字，而不是 base 的。
        copy.name = requested.Substring(requested.LastIndexOf('/') + 1);
        Rename(look, copy);
        ApplyMeshes(look, copy, prefabKey);
        ApplyAnimations(look, copy);
        AttachNodePins(look, copy, prefabKey);
        Apply(look, copy);
        Templates[requested] = copy;
        if (fromBundle)
        {
            TemplateShaders[requested] = templateShader;
            FixMaterials(look, copy, prefabKey, requested, templateShader);
        }

        return copy;
    }

    static readonly Dictionary<string, MaterialFixState> FixStates = new(StringComparer.Ordinal);
    static readonly Dictionary<string, Shader> TemplateShaders = new(StringComparer.Ordinal);

    /// <summary>
    ///     资源包预制体的材质（ModMaterials）：作者声明的目标 shader > 坏掉的换成模板的主 shader（不再按名字 Shader.Find——替身丢弃后名字读不到，
    ///     找到的是错误 shader，显示成粉红）；材质声明（outline_width / material_props / effect_textures / normalize）按模板预制体名生效。
    ///     有 shader 没取到就标成待修，下次取用时重试。
    /// </summary>
    static void FixMaterials(Look look, GameObject copy, string prefabKey, string requested, Shader templateShader)
    {
        var bm = look.Model.BundleMaterials ?? BundleMaterials.Empty;
        var job = new MaterialJob
        {
            Owner = (look.Monster ? "monster:" : "weapon:") + look.Sid, Role = prefabKey, Roles = look.Model.Prefabs.Keys, Decl = bm.Decl,
            Target = (name, cur) => bm.TargetFor(name) ?? (ModMaterials.Usable(cur) ? null : templateShader?.name),
            SourceOf = bm.SourceOf, Fallback = templateShader
        };
        var res = ModMaterials.Fix(copy, job);
        if (!FixStates.TryGetValue(requested, out var st)) FixStates[requested] = st = new MaterialFixState();
        st.Record(res.Missing, Time.realtimeSinceStartup);
        if (res.Missing > 0)
            Plugin.L.LogWarning($"模型 {look.Sid}：{prefabKey} 有 {res.Missing} 个材质的 shader 没取到（模板 shader {(templateShader != null ? templateShader.name : "无")}），下次取用时重试");
    }

    /// <summary>这个请求的预制体整个由 mod 资源包提供：游戏经 Create* / 异步入口直接实例化时，要交出我们的副本（否则会实例化原版模板）。</summary>
    public static bool OwnsPrefab(Look look, string requested) => look != null && look.Model.Prefabs.ContainsKey(PrefabKey(look, requested));

    /// <summary>请求路径对应的副本（经 DYResourceManager.Load：前缀改路径、后缀交出副本）。</summary>
    public static GameObject OwnCopy(string requested) =>
        GameCoder.Engine.DYResourceManager.Load(requested, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();

    /// <summary>根节点下名字以 "&lt;模板外形号&gt;_" 开头的子节点，改成以新外形号开头。幂等。</summary>
    public static void Rename(Look look, GameObject go)
    {
        if (look.Monster) return;
        var from = look.BaseShape + "_";
        var root = go.transform;
        for (var i = 0; i < root.childCount; i++)
        {
            var child = root.GetChild(i);
            var name = child.name;
            if (name.StartsWith(from, StringComparison.Ordinal))
                child.name = look.Sid + "_" + name.Substring(from.Length);
        }
    }

    /// <summary>请求路径换回模板的之后的最后一段：".../1903/1903_Show" -> "1002_Show"；".../50011/50011_Ragdoll" -> "2101_Ragdoll"。</summary>
    static string PrefabKey(Look look, string requested)
    {
        foreach (var (mine, theirs) in look.Aliases)
            if (requested.IndexOf(mine, StringComparison.Ordinal) >= 0)
                requested = ModelPaths.Unmark(requested, mine, theirs);
        return requested.Substring(requested.LastIndexOf('/') + 1);
    }

    static bool pinsRegistered;

    /// <summary>给声明里要调整的节点各挂一个定位子节点（见 NodePins）。键的第一段是模板预制体名，其余是相对预制体根的路径。幂等。</summary>
    static void AttachNodePins(Look look, GameObject go, string prefabKey)
    {
        var head = prefabKey + "/";
        foreach (var (key, pose) in look.Model.Nodes)
        {
            if (!key.StartsWith(head, StringComparison.Ordinal)) continue;
            // 根下第一层若以 "<模板外形号>_" 开头，已经被改名成新外形号
            var path = key.Substring(head.Length);
            var from = look.BaseShape + "_";
            if (!look.Monster && path.StartsWith(from, StringComparison.Ordinal)) path = look.Sid + "_" + path.Substring(from.Length);
            var target = go.transform.Find(path);
            if (target == null)
            {
                Plugin.L.LogWarning($"模型 {look.Sid}：{prefabKey} 里找不到节点 {key}");
                continue;
            }

            var exists = false;
            for (var i = 0; i < target.childCount; i++)
                if (target.GetChild(i).name.StartsWith(NodePins.Prefix, StringComparison.Ordinal))
                    exists = true;
            if (exists) continue;
            if (!pinsRegistered)
            {
                Il2CppInterop.Runtime.Injection.ClassInjector.RegisterTypeInIl2Cpp<NodePins>();
                pinsRegistered = true;
            }

            var pin = new GameObject(NodePins.Encode(pose));
            pin.transform.SetParent(target, false);
            pin.AddComponent<NodePins>();
            if (pose.Position != null) target.localPosition = new Vector3(pose.Position[0], pose.Position[1], pose.Position[2]);
            if (pose.Rotation != null) target.localRotation = new Quaternion(pose.Rotation[0], pose.Rotation[1], pose.Rotation[2], pose.Rotation[3]);
            if (pose.Scale != null) target.localScale = new Vector3(pose.Scale[0], pose.Scale[1], pose.Scale[2]);
        }
    }

    static T LoadFromBundle<T>(Look look, string name) where T : UnityEngine.Object
    {
        if (!look.BundleTried)
        {
            look.BundleTried = true;
            if (look.Model.Bundle != null)
            {
                look.Bundle = AssetBundle.LoadFromFile(Path.Combine(look.ModDir, look.Model.Bundle));
                if (look.Bundle == null) Plugin.L.LogError($"模型 {look.Sid}：资源包 {look.Model.Bundle} 加载失败（必须用 Unity 2018.4 打包，目标平台 Windows）");
            }
        }

        if (look.Bundle == null) return null;
        var asset = look.Bundle.LoadAsset(name, Il2CppInterop.Runtime.Il2CppType.Of<T>());
        var typed = asset?.TryCast<T>();
        if (typed == null) Plugin.L.LogError($"模型 {look.Sid}：资源包里没有名为 {name} 的 {typeof(T).Name}");
        else typed.hideFlags = HideFlags.DontUnloadUnusedAsset;
        return typed;
    }

    /// <summary>
    ///     用资源包里的片段覆盖模板的动画。键是模板里实际播放的片段名（可能本身就是覆盖在基础 controller 上的片段）。
    ///     每个 controller 只重建一次。
    /// </summary>
    public static void ApplyAnimations(Look look, GameObject go)
    {
        if (look.Model.Animations.Count == 0) return;
        foreach (var animator in go.GetComponentsInChildren<Animator>(true))
        {
            var current = animator.runtimeAnimatorController;
            if (current == null) continue;
            var id = current.GetInstanceID();
            var done = false;
            foreach (var made in look.Controllers.Values)
                if (made != null && made.GetInstanceID() == id)
                    done = true;
            if (done) continue;
            if (!look.Controllers.TryGetValue(id, out var replaced))
                look.Controllers[id] = replaced = BuildController(look, current);
            if (replaced != null) animator.runtimeAnimatorController = replaced;
        }
    }

    static RuntimeAnimatorController BuildController(Look look, RuntimeAnimatorController current)
    {
        try
        {
            // 引擎里 AnimatorOverrideController 的构造函数被裁剪了，只能克隆一个现成的再改。
            var existing = current.TryCast<AnimatorOverrideController>();
            var root = existing != null ? existing.runtimeAnimatorController : current;
            if (root == null) return null;
            AnimatorOverrideController made;
            if (existing != null)
            {
                made = UnityEngine.Object.Instantiate(existing);       // 已有的覆盖关系随克隆保留
            }
            else
            {
                var any = Resources.FindObjectsOfTypeAll<AnimatorOverrideController>();
                if (any == null || any.Length == 0)
                {
                    Plugin.L.LogError($"模型 {look.Sid}：找不到可供克隆的动画覆盖控制器，无法覆盖 {current.name} 的动画");
                    return null;
                }

                made = UnityEngine.Object.Instantiate(any[0]);
                made.runtimeAnimatorController = root;                 // 换基础 controller 会清掉原来的覆盖关系
            }

            made.name = current.name;
            var hits = 0;
            foreach (var original in root.animationClips)
            {
                if (original == null) continue;
                var effective = existing != null ? existing[original] : original;
                if (effective == null) effective = original;
                if (!look.Model.Animations.TryGetValue(effective.name, out var mineName) &&
                    !look.Model.Animations.TryGetValue(original.name, out mineName)) continue;
                var mine = LoadFromBundle<AnimationClip>(look, mineName);
                if (mine == null) continue;
                made[original] = mine;
                hits++;
            }

            if (hits == 0)
            {
                UnityEngine.Object.Destroy(made);      // 这个 controller 里没有要换的片段，保持原样
                return null;
            }

            made.hideFlags = HideFlags.DontUnloadUnusedAsset;
            Plugin.L.LogInfo($"模型 {look.Sid}：动画控制器 {current.name} 已覆盖 {hits} 个片段");
            return made;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"模型 {look.Sid}：覆盖动画控制器 {current.name} 失败: {e.Message}");
            return null;
        }
    }

    static GfMesh LoadMesh(Look look, string file, string name)
    {
        if (look.Meshes.TryGetValue(file, out var cached)) return cached;
        GfMesh mesh = null;
        try
        {
            mesh = GfMesh.Load(Path.Combine(look.ModDir, file), name);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"模型 {look.Sid}：读取网格 {file} 失败: {e.Message}");
        }

        look.Meshes[file] = mesh;
        return mesh;
    }

    /// <summary>
    ///     按网格名替换。键 "名字@预制体名" 只对那个预制体生效；键 "名字" 对其余预制体里同名、且蒙皮与否一致的网格生效
    ///     （同一把武器里常有同名的蒙皮网格和静态展示网格）。
    /// </summary>
    public static void ApplyMeshes(Look look, GameObject go, string prefabKey)
    {
        if (look.Model.Meshes.Count == 0) return;
        foreach (var renderer in go.GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            var current = renderer.sharedMesh;
            if (current == null) continue;
            var mesh = Pick(look, current.name, prefabKey, true);
            if (mesh == null) continue;

            var byName = new Dictionary<string, Transform>();
            foreach (var bone in renderer.bones)
                if (bone != null)
                    byName[bone.name] = bone;
            var scope = renderer.transform.parent != null ? renderer.transform.parent : renderer.transform;
            var bones = new Transform[mesh.BoneNames.Length];
            var missing = new List<string>();
            for (var i = 0; i < bones.Length; i++)
            {
                if (!byName.TryGetValue(mesh.BoneNames[i], out bones[i])) bones[i] = FindDeep(scope, mesh.BoneNames[i]);
                if (bones[i] == null) missing.Add(mesh.BoneNames[i]);
            }

            if (missing.Count > 0)
            {
                Plugin.L.LogError($"模型 {look.Sid}：网格 {current.name}（{prefabKey}）需要的骨骼在模板里找不到: {string.Join(", ", missing)}；保持原网格");
                continue;
            }

            renderer.sharedMesh = mesh.Mesh;
            renderer.bones = bones;
            renderer.localBounds = mesh.Mesh.bounds;
            Plugin.L.LogInfo($"模型 {look.Sid}：{prefabKey} 的蒙皮网格 {current.name} 已替换（顶点 {mesh.Mesh.vertexCount}，骨骼 {bones.Length}）");
        }

        foreach (var filter in go.GetComponentsInChildren<MeshFilter>(true))
        {
            var current = filter.sharedMesh;
            if (current == null) continue;
            var mesh = Pick(look, current.name, prefabKey, false);
            if (mesh == null) continue;
            filter.sharedMesh = mesh.Mesh;
            Plugin.L.LogInfo($"模型 {look.Sid}：{prefabKey} 的网格 {current.name} 已替换（顶点 {mesh.Mesh.vertexCount}）");
        }
    }

    static GfMesh Pick(Look look, string meshName, string prefabKey, bool skinned)
    {
        if (look.Model.Meshes.TryGetValue(meshName + "@" + prefabKey, out var exact)) return LoadMesh(look, exact, meshName);
        if (!look.Model.Meshes.TryGetValue(meshName, out var file)) return null;
        var mesh = LoadMesh(look, file, meshName);
        return mesh != null && mesh.Skinned == skinned ? mesh : null;
    }

    static Transform FindDeep(Transform root, string name)
    {
        if (root.name == name) return root;
        for (var i = 0; i < root.childCount; i++)
        {
            var found = FindDeep(root.GetChild(i), name);
            if (found != null) return found;
        }

        return null;
    }

    /// <summary>把对象上所有材质里被声明替换的贴图换掉。返回对象上有没有渲染器（没有说明模型还没加载出来）。</summary>
    public static bool Apply(Look look, GameObject go)
    {
        var renderers = go.GetComponentsInChildren<Renderer>(true);
        if (renderers == null || renderers.Length == 0) return false;
        var seen = look.Described ? null : new List<string>();
        var replaced = 0;
        var matched = new HashSet<string>();

        foreach (var renderer in renderers)
        foreach (var material in renderer.materials)
        {
            if (material == null) continue;
            var materialName = material.name.Replace(" (Instance)", "");
            look.Model.Materials.TryGetValue(materialName, out var slots);
            if (slots != null) matched.Add(materialName);
            foreach (var prop in material.GetTexturePropertyNames())
            {
                var current = material.GetTexture(prop);
                if (current == null) continue;
                seen?.Add($"{materialName}.{prop}={current.name}");
                if (slots == null || !slots.TryGetValue(prop, out var replacement)) continue;
                var texture = LoadTexture(look, replacement.File, replacement.Srgb);
                if (texture == null) continue;
                material.SetTexture(prop, texture);
                replaced++;
            }
        }

        if (seen != null)
        {
            look.Described = true;
            Plugin.L.LogInfo($"模型 {look.Sid}（动作模板 {look.BaseShape}）：替换贴图 {replaced} 处；模板的材质与贴图：{string.Join("；", new HashSet<string>(seen))}");
            foreach (var name in look.Model.Materials.Keys)
                if (!matched.Contains(name))
                    Plugin.L.LogWarning($"模型 {look.Sid}：这个预制体里没有名为 {name} 的材质（同一个模型的其它预制体可能有）");
        }

        return true;
    }


    static Texture2D LoadTexture(Look look, string file, bool srgb = true)
    {
        if (look.Loaded.TryGetValue(file, out var cached)) return cached;
        Texture2D texture = null;
        try
        {
            var bytes = File.ReadAllBytes(Path.Combine(look.ModDir, file));
            texture = new Texture2D(2, 2, TextureFormat.RGBA32, true, !srgb);
            if (!ImageConversion.LoadImage(texture, (Il2CppStructArray<byte>)bytes))
            {
                Plugin.L.LogError($"外观 {look.Sid}：无法解码 {file}");
                texture = null;
            }
            else
            {
                texture.name = Path.GetFileNameWithoutExtension(file);
                texture.hideFlags = HideFlags.DontUnloadUnusedAsset;
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"外观 {look.Sid}：读取 {file} 失败: {e.Message}");
        }

        look.Loaded[file] = texture;
        return texture;
    }

    /// <summary>图标路径里带标记的就是 mod 的图标。</summary>
    public static Sprite IconFor(string text)
    {
        if (text == null) return null;
        var at = text.IndexOf(IconMarker, StringComparison.Ordinal);
        if (at < 0) return null;
        var digits = at + IconMarker.Length;
        var end = digits;
        while (end < text.Length && char.IsDigit(text[end])) end++;
        if (end == digits || !BySid.TryGetValue(int.Parse(text.Substring(digits, end - digits)), out var look) || look.Icon == null)
            return null;

        if (look.Sprite == null)
        {
            var texture = LoadTexture(look, look.Icon);
            if (texture == null) return null;
            look.Sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(0.5f, 0.5f), 100f, 0);
            look.Sprite.name = IconMarker + look.Sid;
            look.Sprite.hideFlags = HideFlags.DontUnloadUnusedAsset;
        }

        return look.Sprite;
    }

    /// <summary>游戏直接按路径创建出来的实例（没经过预制体副本）：改名、换网格、换贴图；模型还没加载出来就稍后再试。</summary>
    public static void ApplyLater(Look look, GameObject go, string requested)
    {
        if (go == null) return;
        if (Finish(look, go, PrefabKey(look, requested))) return;
        Pending.Add((go, look, PrefabKey(look, requested), 0));
    }

    static bool Finish(Look look, GameObject go, string prefabKey)
    {
        Rename(look, go);
        var renderers = go.GetComponentsInChildren<Renderer>(true);
        if (renderers == null || renderers.Length == 0) return false;
        ApplyMeshes(look, go, prefabKey);
        ApplyAnimations(look, go);
        AttachNodePins(look, go, prefabKey);
        return Apply(look, go);
    }

    /// <summary>每帧：异步加载的模型出来之后补做换贴图。</summary>
    public static void Tick()
    {
        for (var i = Pending.Count - 1; i >= 0; i--)
        {
            var (go, look, key, tries) = Pending[i];
            try
            {
                if (go == null || Finish(look, go, key) || tries > 600) Pending.RemoveAt(i);
                else Pending[i] = (go, look, key, tries + 1);
            }
            catch (Exception e)
            {
                Pending.RemoveAt(i);
                Plugin.L.LogWarning($"外观 {look.Sid}：补做换贴图失败: {e.Message}");
            }
        }
    }
}

public class LookUpdater : MonoBehaviour
{
    public LookUpdater(IntPtr ptr) : base(ptr) { }

    void Update()
    {
        Looks.Tick();
        IdSurvey.TickResourceIndex();
        BundleProbe.Tick();
        SwitchTrace.Tick();
        MapDiag.Tick();
    }
}

sealed class LookState
{
    public Look Look;
    public string Requested;
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager))]
static class LookResourcePatches
{
    static LookState Enter(ref string path)
    {
        var requested = path;
        var look = Looks.Rewrite(ref path);
        return look == null ? null : new LookState { Look = look, Requested = requested };
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.Load))]
    static void LoadPrefix(ref string __0, out LookState __state) => __state = Enter(ref __0);

    [HarmonyPostfix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.Load))]
    static void LoadPostfix(ref UnityEngine.Object __result, LookState __state)
    {
        if (__state == null || __result == null) return;
        try
        {
            __result = Looks.Template(__state.Look, __state.Requested, __result);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"外观 {__state.Look.Sid}：处理 {__state.Requested} 失败: {e}");
        }
    }

    /// <summary>整个预制体由 mod 资源包提供的：直接交出我们副本的实例（原版会按改写后的路径实例化模板）；其余改路径、实例出来后补做。</summary>
    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateGameObject))]
    static bool CreatePrefix(ref string __0, bool __1, ref GameObject __result, out LookState __state)
    {
        __state = null;
        var requested = __0;
        if (TryOwn(requested, "CreateGameObject", out var copy))
        {
            __result = copy != null ? HeroAssets.Spawn(copy, __1) : null;
            return false;
        }

        __state = Enter(ref __0);
        return true;
    }

    static bool TryOwn(string requested, string api, out GameObject copy)
    {
        copy = null;
        var probe = requested;
        var look = Looks.Rewrite(ref probe);
        if (look == null || !Looks.OwnsPrefab(look, requested)) return false;
        try { copy = Looks.OwnCopy(requested); }
        catch (Exception e) { Plugin.L.LogError($"外观 {look.Sid}：{api} {requested} 取副本失败: {e.Message}"); }
        if (copy == null) Plugin.L.LogWarning($"外观 {look.Sid}：{api} {requested} 取不到资源包预制体的副本");
        return copy != null;
    }

    [HarmonyPostfix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateGameObject))]
    static void CreatePostfix(GameObject __result, LookState __state)
    {
        if (__state != null) Looks.ApplyLater(__state.Look, __result, __state.Requested);
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsync))]
    static bool AsyncPrefix(ref string __0, bool __2, ref Transform __result, out LookState __state)
    {
        __state = null;
        if (TryOwn(__0, "CreateObjectAsync", out var copy))
        {
            __result = HeroAssets.Spawn(copy, __2).transform;
            return false;
        }

        __state = Enter(ref __0);
        return true;
    }

    [HarmonyPostfix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsync))]
    static void AsyncPostfix(Transform __result, LookState __state)
    {
        if (__state != null && __result != null) Looks.ApplyLater(__state.Look, __result.gameObject, __state.Requested);
    }

    /// <summary>整个预制体由 mod 资源包提供的：不改路径，把副本放进 gameObjectPool[原路径]，原版走"池里有"交出它（同 ModResources）。</summary>
    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsyncRight))]
    static void AsyncRightPrefix(ref string __0, out LookState __state)
    {
        __state = null;
        if (TryOwn(__0, "CreateObjectAsyncRight", out var copy) && ModResources.Seed(__0, copy, "CreateObjectAsyncRight")) return;
        __state = Enter(ref __0);
    }

    [HarmonyPostfix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CreateObjectAsyncRight))]
    static void AsyncRightPostfix(GameCoder.Engine.DYResourceManager.CreateObjectResult __result, LookState __state)
    {
        if (__state != null) Looks.ApplyLater(__state.Look, __result.go, __state.Requested);
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.IsAssetExists))]
    static void ExistsPrefix(ref string __0) => Looks.Rewrite(ref __0);

    /// <summary>异步取预制体：同步交出处理好的副本（与 Load 同一个），原版的异步载入交出的是没换过的模板。</summary>
    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadAsync))]
    static bool LoadAsyncPrefix(ref string __0, Il2CppSystem.Action<UnityEngine.Object> __2)
    {
        var probe = __0;
        var look = Looks.Rewrite(ref probe);
        if (look == null) return true;
        UnityEngine.Object copy = null;
        try { copy = Looks.OwnCopy(__0); }
        catch (Exception e) { Plugin.L.LogError($"外观 {look.Sid}：LoadAsync {__0} 取副本失败: {e.Message}"); }
        if (copy == null)
        {
            __0 = probe;                       // 取不到副本：照旧改成模板路径交给原版
            return true;
        }

        try { __2?.Invoke(copy); }
        catch (Exception e) { Plugin.L.LogError($"外观 {look.Sid}：LoadAsync 回调 {__0}: {e}"); }
        return false;
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.CanAsyncLoad))]
    static void CanAsyncPrefix(ref string __0) => Looks.Rewrite(ref __0);

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadSubSpriteInAtlas))]
    static bool AtlasPrefix(string __0, ref Sprite __result)
    {
        var sprite = Looks.IconFor(__0) ?? ModIcons.For(__0);
        if (sprite == null) return true;
        __result = sprite;
        return false;
    }

    [HarmonyPrefix, HarmonyPatch(nameof(GameCoder.Engine.DYResourceManager.LoadSubSprite))]
    static bool SubSpritePrefix(string __0, string __1, ref Sprite __result)
    {
        var sprite = Looks.IconFor(__1) ?? Looks.IconFor(__0) ?? ModIcons.For(__1) ?? ModIcons.For(__0);
        if (sprite == null) return true;
        __result = sprite;
        return false;
    }
}

/// <summary>准星界面按外形号取（Panel_Sight_&lt;准星号&gt;，准星号由外形号查出）。新外形号沿用动作模板的准星。</summary>
[HarmonyPatch(typeof(PCWeaponInfoManager), nameof(PCWeaponInfoManager.GetWeaponSkinSightID))]
static class LookSightPatch
{
    static void Prefix(ref int shape)
    {
        var baseShape = Looks.BaseShapeOf(shape);
        if (baseShape != 0) shape = baseShape;
    }
}

[HarmonyPatch(typeof(TableData.icondata))]
static class IconTablePatch
{
    /// <summary>图标表：给换了图标的武器补一行，路径的最后一段换成带标记的名字，加载时据此交出 mod 的图标。</summary>
    static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> table)
    {
        if (!Plugin.Active || table == null) return;
        ModIcons.Inject(table);          // @skill 与从零英雄的图标行
        try
        {
            Looks.EnsureRegistered();
            foreach (var look in Looks.All)
            {
                if (look.Icon == null || look.BaseIcon == 0 || table.ContainsKey(look.Sid) || !table.ContainsKey(look.BaseIcon)) continue;
                var row = table[look.BaseIcon].MemberwiseClone().Cast<DataHelper.icondataclass>();
                row.IconPath = Mark(row.IconPath, look.Sid);
                row.BigIconPath = Mark(row.BigIconPath, look.Sid);
                row.ShopIconPath = Mark(row.ShopIconPath, look.Sid);
                row.LockedIconPath = Mark(row.LockedIconPath, look.Sid);
                table[look.Sid] = row;
                Plugin.L.LogMessage($"客户端图标表：补入 {look.Sid}（IconPath={row.IconPath}）");
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写图标表失败: {e}");
        }
    }

    static string Mark(string path, int sid)
    {
        if (string.IsNullOrEmpty(path)) return path;
        var slash = path.LastIndexOf('/');
        return path.Substring(0, slash + 1) + Looks.IconMarker + sid;
    }

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.icondata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> __result) => Inject(__result);

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.icondata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> __result) => Inject(__result);

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.icondata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> __result) => Inject(__result);
}
