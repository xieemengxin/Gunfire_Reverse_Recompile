// ChangeHandSkin 是原版唯一的挂手写入口（IDA 0x1817c6710）；复用目标 renderer，不改它的 rootBone / bounds。
// 作者骨架与模板根同级，不在武器 Animator 的绑定路径里。全部骨名 / 驱动数据来自构建配置，不写英雄或武器特例。
using System;
using System.Collections.Generic;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;
using V = GFMod.Loader.HandRigMath.V;
using Q = GFMod.Loader.HandRigMath.Q;
using Object = UnityEngine.Object;

namespace GFMod.Loader;

static class HandRigRuntime
{
    sealed class Skin
    {
        public SkinnedMeshRenderer Target;
        public Mesh Mesh;
        public Il2CppReferenceArray<Transform> Bones;
        public Il2CppReferenceArray<Material> Materials;
        public void Restore()
        {
            if (Target == null) return;
            Target.sharedMesh = Mesh; Target.bones = Bones; Target.sharedMaterials = Materials;
        }
    }
    sealed class Binding
    {
        public IntPtr Key;
        public Transform TemplateRoot, Parent;
        public GameObject Clone, Activity;
        public Transform[] Templates, Authors;
        public HandRigPose.Pose[] Inputs;
        public HandRigSpec Spec;
        public HandRigPose Solver;
        public string Where;
        public bool Reported, ReachReported;
        public readonly List<Skin> Skins = new();
        public void Dispose()
        {
            foreach (var skin in Skins) skin.Restore();
            if (Clone != null) Object.Destroy(Clone);
        }
    }
    static readonly Dictionary<IntPtr, Binding> byRoot = new();
    static readonly List<Binding> bindings = new();
    static V Vec(Vector3 v) => new(v.x, v.y, v.z);
    static Q Quat(Quaternion q) => new(q.x, q.y, q.z, q.w);
    static Vector3 Vec(V v) => new((float)v.X, (float)v.Y, (float)v.Z);
    static Quaternion Quat(Q q) => new((float)q.X, (float)q.Y, (float)q.Z, (float)q.W);

    static Binding Create(HeroRow hero, HeroModelSpec.Bundle source, Transform root, Il2CppArrayBase<Transform> bones, string where)
    {
        var spec = source.HandRig;
        var names = new Dictionary<string, Transform>(StringComparer.Ordinal);
        foreach (var bone in bones) if (!names.ContainsKey(bone.name)) names.Add(bone.name, bone);
        var drivers = new Transform[spec.Templates.Length];
        for (var i = 0; i < drivers.Length; i++)
            if (!names.TryGetValue(spec.Templates[i], out drivers[i])) throw new InvalidOperationException("模板缺驱动骨: " + spec.Templates[i]);
        var clone = Object.Instantiate(HeroAssets.RigPrefab(hero, source), root.parent, false).Cast<GameObject>();
        var accepted = false;
        try
        {
            clone.name = "gfmod:hand-rig";
            var authors = new Transform[spec.Nodes.Length];
            for (var i = 0; i < authors.Length; i++)
            {
                authors[i] = clone.transform.Find(spec.Nodes[i].Path);
                if (authors[i] == null) throw new InvalidOperationException("静止 rig 缺作者骨: " + spec.Nodes[i].Path);
            }
            var result = new Binding { Key = root.Pointer, TemplateRoot = root, Parent = root.parent, Clone = clone, Activity = root.gameObject, Authors = authors,
                Templates = drivers, Inputs = new HandRigPose.Pose[drivers.Length], Spec = spec, Solver = new HandRigPose(spec), Where = where };
            accepted = true;
            return result;
        }
        finally { if (!accepted) Object.Destroy(clone); }
    }

    public static bool Bind(Transform weapon, Il2CppArrayBase<Transform> rbones, SkinnedMeshRenderer sourceSkin, string path)
    {
        var hero = HeroWar.Active;
        if (hero?.Model == null) return false;
        var source = HeroAssets.HandSource(hero);
        if (source.HandRig == null) return false;
        var targetNode = weapon.Find(path);
        if (targetNode == null) throw new InvalidOperationException("挂手目标不存在: " + weapon.name + "/" + path);
        var target = targetNode.GetComponent<SkinnedMeshRenderer>();
        if (target == null) throw new InvalidOperationException("挂手目标没有 SkinnedMeshRenderer: " + path);
        Transform root = null;
        foreach (var bone in rbones) if (bone.name == "Bip001") { root = bone; break; }
        if (root == null) throw new InvalidOperationException("挂手模板缺 Bip001: " + weapon.name);
        var where = weapon == HeroHandSkinCtrl.SeasonHand ? "season" : weapon == HeroHandSkinCtrl.InstallationHand ? "installation" : "weapon";
        if (!byRoot.TryGetValue(root.Pointer, out var binding))
        {
            binding = Create(hero, source, root, rbones, where);
            byRoot.Add(binding.Key, binding); bindings.Add(binding);
        }
        foreach (var skin in binding.Skins) if (skin.Target != null && skin.Target.Pointer == target.Pointer) return true;
        var bySource = new Dictionary<IntPtr, Transform>();
        for (var i = 0; i < source.HandRig.Nodes.Length; i++)
        {
            var original = HeroHandSkinCtrl.HeroHandTrans.Find(source.HandRig.Nodes[i].Path);
            if (original == null) throw new InvalidOperationException("技能手缺作者骨: " + source.HandRig.Nodes[i].Path);
            bySource.Add(original.Pointer, binding.Authors[i]);
        }
        var originalBones = sourceSkin.bones;
        var replacement = new Il2CppReferenceArray<Transform>(originalBones.Length);
        for (var i = 0; i < originalBones.Length; i++)
            if (!bySource.TryGetValue(originalBones[i].Pointer, out var bone)) throw new InvalidOperationException("手网格引用了驱动表外的骨: " + originalBones[i].name);
            else replacement[i] = bone;
        var saved = new Skin { Target = target, Bones = target.bones, Mesh = target.sharedMesh, Materials = target.sharedMaterials };
        binding.Skins.Add(saved);
        target.bones = replacement;
        // 与原版共用技能手的实例材质，MaterialCtrl / 覆盖材质 / 双持显隐仍管原节点。
        target.sharedMaterials = sourceSkin.materials; target.sharedMesh = sourceSkin.sharedMesh;
        Evaluate(binding);
        Plugin.L.LogMessage($"GFDIAG hand-rig bind where={where} hero={hero.Sid} object={weapon.name} path={path} bones={binding.Authors.Length} mapped={source.HandRig.Drivers.Length} skinBones={replacement.Length} missing=0");
        return true;
    }

    static void Evaluate(Binding b)
    {
        var parentRotation = Quaternion.Inverse(b.Parent.rotation);
        for (var i = 0; i < b.Templates.Length; i++)
        {
            var t = b.Templates[i];
            b.Inputs[i] = new HandRigPose.Pose(Vec(b.Parent.InverseTransformPoint(t.position)), Quat(parentRotation * t.rotation));
        }
        b.Solver.Evaluate(b.Inputs);
        for (var i = 0; i < b.Authors.Length; i++)
        {
            if (b.Solver.WritePosition[i]) b.Authors[i].localPosition = Vec(b.Solver.LocalPosition[i]);
            if (b.Solver.WriteRotation[i]) b.Authors[i].localRotation = Quat(b.Solver.LocalRotation[i]);
        }
        var maxError = Math.Max(b.Solver.Reach[0].Error, b.Solver.Reach[1].Error);
        if (!b.Reported)
        {
            b.Reported = true;
            Plugin.L.LogMessage($"GFDIAG hand-rig pose where={b.Where} object={b.TemplateRoot.name} wristError={maxError:0.######}");
        }
        if (maxError > .001 && !b.ReachReported)
        {
            b.ReachReported = true;
            Plugin.L.LogMessage($"GFDIAG hand-rig reach-short where={b.Where} wristError={maxError:0.######} stretch={b.Spec.Stretch:0.####}");
        }
    }

    public static void Tick()
    {
        for (var i = bindings.Count - 1; i >= 0; i--)
        {
            var b = bindings[i];
            if (b.TemplateRoot == null || b.Clone == null)
            {
                b.Dispose(); byRoot.Remove(b.Key); bindings.RemoveAt(i); continue;
            }
            if (b.Activity.activeInHierarchy) Evaluate(b);
        }
    }
    public static void Clear(string why)
    {
        var count = bindings.Count;
        foreach (var b in bindings) b.Dispose();
        bindings.Clear(); byRoot.Clear();
        if (count > 0) Plugin.L.LogMessage($"GFDIAG hand-rig clear why={why} rigs={count}");
    }
    public static void PersistentHands()
    {
        // 原版只在 SeasonHand / InstallationHand 不存在时才挂手。Init 已生成本局新技能手后，确定性重挂持久实例。
        if (HeroWar.Active?.Model == null || HeroAssets.HandSource(HeroWar.Active).HandRig == null) return;
        foreach (var hand in new[] { HeroHandSkinCtrl.SeasonHand, HeroHandSkinCtrl.InstallationHand })
        {
            if (hand == null) continue;
            var bones = hand.GetComponentsInChildren<Transform>(true);
            Bind(hand, bones, HeroHandSkinCtrl.herohandleftsmr, "hero_fpp_101_A_L");
            Bind(hand, bones, HeroHandSkinCtrl.herohandrightsmr, "hero_fpp_101_A_R");
        }
    }
}

[HarmonyPatch(typeof(HeroHandSkinCtrl), "ChangeHandSkin", new[] { typeof(int), typeof(Transform), typeof(Il2CppReferenceArray<Transform>), typeof(SkinnedMeshRenderer), typeof(string) })]
static class HandRigSkinPatch
{
    static bool Prefix(Transform weapontrans, Il2CppReferenceArray<Transform> rbones, SkinnedMeshRenderer _handskin, string _Handpath)
    {
        try { return !HandRigRuntime.Bind(weapontrans, rbones, _handskin, _Handpath); }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG hand-rig bind-error object={weapontrans.name} path={_Handpath}: {e}");
            HandRigRuntime.Clear("bind-error");
            return false;
        }
    }
}

[HarmonyPatch(typeof(HeroHandSkinCtrl), "Init", new Type[] { })]
static class HandRigInitPatch
{
    static void Postfix()
    {
        try { HandRigRuntime.PersistentHands(); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG hand-rig persistent-error: {e}"); HandRigRuntime.Clear("persistent-error"); }
    }
}
