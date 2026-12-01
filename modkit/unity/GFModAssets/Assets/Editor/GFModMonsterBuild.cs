// 单时间轴 Generic FBX → 自有 controller、命中部位与游戏组件 → 一个本体资源地址。
// 构建输入由 gfassets.monsterbuild 生成，不在这里另维护一张游戏参数或层号表。
using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;

public static class GFModMonsterBuild
{
    const string Gen = "Assets/GFMonsterGen", Src = Gen + "/Source/";
    [Serializable] class Clip { public string name, role; public int first, last; }
    [Serializable] class Param { public string name; public int type; }
    [Serializable] class Hit { public string bone, tag; public float[] center; public float radius, height; }
    [Serializable] class Tex { public string slot, file; }
    [Serializable] class Num { public string name; public float value; }
    [Serializable] class Tint { public string name; public float[] value; }
    [Serializable] class Mat {
        public string name, shader, texture;
        public Tex[] textures; public Num[] floats; public Tint[] colors; public string[] keywords;
    }
    [Serializable] class Spec {
        public string fbx, prefab, bundle, head, centerBone, hitLayer, moveLayer, aimLayer, resetState, hpNode;
        public float centerHeight, hpHeight; public float[] physx, navmesh;
        public Clip[] clips; public Param[] @params; public Hit[] hits; public Mat[] materials;
    }

    static RuntimeAnimatorController Controller(Spec s, string path)
    {
        var imp = (ModelImporter)AssetImporter.GetAtPath(path);
        imp.animationType = ModelImporterAnimationType.Generic;
        imp.optimizeGameObjects = false;
        imp.importAnimation = true;
        imp.isReadable = true; // 加载器按角色 shader 写光照用切线
        imp.SaveAndReimport();
        var take = imp.defaultClipAnimations.Single();
        if (s.clips.Any(c => c.first < take.firstFrame || c.last > take.lastFrame + 0.01f))
            throw new Exception("动作超出 FBX 时间轴 " + take.firstFrame + ".." + take.lastFrame);
        imp.clipAnimations = s.clips.Select(c => new ModelImporterClipAnimation {
            takeName = take.takeName, name = c.name, firstFrame = c.first, lastFrame = c.last,
            loopTime = c.role == "idle" || c.role == "move",
            lockRootRotation = true, lockRootHeightY = true, lockRootPositionXZ = true
        }).ToArray();
        imp.SaveAndReimport();
        var motions = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().ToDictionary(c => c.name);
        var ctrl = AnimatorController.CreateAnimatorControllerAtPath(Src + "monster.controller");
        foreach (var p in s.@params)
            ctrl.AddParameter(new AnimatorControllerParameter {name=p.name, type=(AnimatorControllerParameterType)p.type, defaultBool=p.name=="IsAlive"});
        var sm = ctrl.layers[0].stateMachine;
        var states = s.clips.ToDictionary(c => c.name, c => {
            var st = sm.AddState(c.name);
            st.motion = motions[c.name];
            if (st.motion.averageDuration <= 0 || !AnimationUtility.GetCurveBindings(motions[c.name]).Any())
                throw new Exception("动作没有时长或曲线：" + c.name);
            Debug.Log("GFModMonsterBuild 动作 " + c.name + " 秒=" + motions[c.name].length);
            return st;
        });
        Func<string, AnimatorState> role = r => states[s.clips.Single(c => c.role == r).name];
        var idle = role("idle"); var move = role("move"); var hit = role("hit"); var die = role("die");
        sm.defaultState = idle;
        Transition(sm.AddState(s.resetState).AddTransition(idle));
        Transition(idle.AddTransition(move)).AddCondition(AnimatorConditionMode.If, 0, "IsMove");
        Transition(move.AddTransition(idle)).AddCondition(AnimatorConditionMode.IfNot, 0, "IsMove");
        foreach (var p in s.@params.Where(p => (AnimatorControllerParameterType)p.type == AnimatorControllerParameterType.Trigger && p.name != "Die"))
            foreach (var st in new[] { idle, move })
                Transition(st.AddTransition(hit)).AddCondition(AnimatorConditionMode.If, 0, p.name);
        foreach (var c in s.clips.Where(c => c.role == "hit" || c.role == "skill"))
        {
            var tr = Transition(states[c.name].AddTransition(idle));
            tr.hasExitTime = true; tr.exitTime = 1;
        }
        Transition(sm.AddAnyStateTransition(die)).AddCondition(AnimatorConditionMode.If, 0, "Die");
        Transition(sm.AddAnyStateTransition(die)).AddCondition(AnimatorConditionMode.IfNot, 0, "IsAlive");
        return ctrl;
    }

    static AnimatorStateTransition Transition(AnimatorStateTransition tr)
    {
        tr.canTransitionToSelf = false; tr.hasExitTime = false; tr.hasFixedDuration = true; tr.duration = 0.045f;
        return tr;
    }

    static Material MaterialAsset(Mat m)
    {
        var textures = (m.textures ?? new Tex[0]).ToDictionary(t => t.slot, t => Src+t.file);
        textures.Add("_MainTex", Src+m.texture);
        foreach (var t in textures.GroupBy(k => k.Value).Select(g => g.First()))
            GFModMaterials.ImportTexture(t.Value, t.Key, 2048, GFModMaterials.IsPalette(t.Value));
        var colors = (m.colors ?? new Tint[0]).ToDictionary(c=>c.name,c=>new Color(c.value[0],c.value[1],c.value[2],c.value[3]));
        var floats = (m.floats ?? new Num[0]).ToDictionary(f=>f.name,f=>f.value);
        var shader = GFModMaterials.Resolve(m.shader, Src, new List<string>(), Debug.Log);
        var mat = GFModMaterials.Make(m.name, shader, textures, colors, floats, m.keywords, Debug.Log);
        AssetDatabase.CreateAsset(mat, Src + m.name + ".mat");
        return mat;
    }

    // center 是根空间（米）的静止姿态坐标，不是 FBX 的骨骼局部轴。
    static GameObject Point(Transform parent, string name, Vector3 center)
    {
        var go = new GameObject(name);
        go.transform.position = center;
        go.transform.SetParent(parent, true);
        return go;
    }

    static GameObject Capsule(Transform parent, string name, Vector3 center, float r, float h, string layer, string tag)
    {
        var go = Point(parent, name, center); go.layer = LayerMask.NameToLayer(layer); go.tag = tag;
        var cap = go.AddComponent<CapsuleCollider>(); cap.radius = r; cap.height = h; cap.isTrigger = true;
        return go;
    }

    public static void Run()
    {
        var args = Environment.GetCommandLineArgs();
        var s = JsonUtility.FromJson<Spec>(File.ReadAllText(Src+"spec.json"));
        var path = Src+s.fbx;
        var ctrl = Controller(s, path);
        var root = UnityEngine.Object.Instantiate(AssetDatabase.LoadAssetAtPath<GameObject>(path));
        root.name = s.prefab; root.layer = LayerMask.NameToLayer(s.hitLayer);
        var anim = root.GetComponent<Animator>();
        anim.runtimeAnimatorController = ctrl; anim.applyRootMotion = false;
        var bones = root.GetComponentsInChildren<Transform>();
        Func<string,Transform> bone = n => bones.Single(t => t.name == n);
        var ac = root.AddComponent<AnimCtrl>(); ac.m_AniCtr = anim;
        ac.Center = Point(bone(s.centerBone), "CenterPoint", Vector3.up*s.centerHeight).transform;
        ac.GroundQuadrupedList = new List<GameObject>();
        var shake = root.AddComponent<HitedShakeCtrl>(); shake.Head = bone(s.head);
        shake.RotateTime = 0.12f; shake.angle = 6; shake.CDTime = 0.18f;
        shake.BodyAffectHeadRotateTime = 0.1f; shake.BodyAffectAngle = 3; shake.BodyCDTime = 0.15f;
        Point(root.transform, s.hpNode, Vector3.up*s.hpHeight);
        var aim = Capsule(root.transform, "aimat", Vector3.up*s.physx[1]/2, s.physx[0], s.physx[1], s.aimLayer, "AccAim");
        Point(aim.transform, "aim", Vector3.up*s.centerHeight); Point(aim.transform, "absorb", bone(s.head).position);
        Capsule(root.transform, "move", Vector3.up*s.navmesh[1]/2, s.navmesh[0], s.navmesh[1], s.moveLayer, "Untagged");
        foreach (var h in s.hits)
        {
            var b = bone(h.bone);
            Debug.Log("GFModMonsterBuild 部位 " + h.bone + " 骨位置=" + b.position.ToString("F3"));
            Capsule(b, h.tag, new Vector3(h.center[0], h.center[1], h.center[2]), h.radius, h.height, s.hitLayer, h.tag);
        }
        var mats = s.materials.ToDictionary(m=>m.name,MaterialAsset);
        var mc = root.AddComponent<MaterialCtrl>();
        var renderers = root.GetComponentsInChildren<Renderer>();
        mc.renderList = renderers.Select(r=>r.gameObject).ToList();
        mc.matList = new List<Material>(); mc.NoElementEffects = new List<MaterialCtrl.SHADER_STATE>();
        mc.fresnelAnimCurve = new AnimationCurve(); mc.outlineAnimCurve = new AnimationCurve();
        mc.OutLineInfluence = 20; mc.DefaultAlpha = 1;
        foreach (var r in renderers)
        {
            Debug.Log("GFModMonsterBuild 网格 " + r.name + " rest=" + r.bounds);
            r.sharedMaterials = r.sharedMaterials.Select(m=>mats[m.name]).ToArray();
        }
        GFModMaterials.VanillaRenderers(root, Debug.Log);
        PrefabUtility.SaveAsPrefabAsset(root, Gen+"/"+s.prefab+".prefab");
        UnityEngine.Object.DestroyImmediate(root);
        AssetDatabase.SaveAssets();
        GFModBuild.Build("GFMonsterGen", args[Array.IndexOf(args,"-gfmodOut")+1], s.bundle);
        Debug.Log("GFModMonsterBuild OK");
    }
}
