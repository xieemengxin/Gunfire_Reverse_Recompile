// 英雄第一人称技能手的构建入口（Unity 2018.4.36f1 批处理）：
//   Unity.exe -batchmode -nographics -quit -projectPath <GFModAssets> -executeMethod GFModHeroHandBuild.Run
//             -gfmodHandJson <Assets/... 下的构建描述 .json> -gfmodOut <输出目录> -logFile <日志>
// 构建描述（例：modkit/examples/example_brawler/tools/arms_blender.py 生成的 pugilist_arms_build.json）与它引用的
// FBX、骨架描述 skeleton.json（gfmod export hand 的产物）、贴图放在同一个目录（Assets/ 下）。产物：
//   <输出目录>/<bundle>.bundle（预制体地址 = prefab 名）、<bundle>_build_log.txt、<bundle>_manifest.json。
// 做法（细节与踩过的坑见 modkit/dev/build/research_shell/arm_test/NOTES.md 与 examples/example_brawler/tools/README_arms.md）：
//   1. 骨架按 skeleton.json 重建（与原版 Biped 局部轴完全一致，武器 Home/Bip001 也是这套轴），含 SimLineStart/SimLineMid 等挂点；
//   2. FBX 只当"作者数据"：静止参考系取 FBX 里的 0Rest take（不用 Unity 对无权重骨算的 bindpose），
//      每根骨的常量偏移 ofs = FBX 静止世界^-1 · Biped 静止世界；
//   3. 网格：顶点换到新渲染器节点空间，骨骼权重按名字映射到 bones_like 指定的原版骨骼顺序，bindpose 由重建的骨架重算；
//   4. clip：逐帧采样 FBX 的 take，Biped 世界 = FBX 世界 · ofs，求相对父骨的局部 TRS，68 根骨 pos/rot/scale 全打（线性切线），
//      另给各渲染器打 m_Enabled 常量曲线；路径相对预制体根（Bip001/...）；
//   5. AnimatorController：描述里的状态，默认状态 + 一次性状态 exit time 转到 next（无参数、无 AnyState），循环状态 loopTime=1；
//   6. 预制体：根上 Animator（Generic Avatar、AlwaysAnimate、不应用根运动、不 Optimize）+ SkillHandController + MaterialCtrl，
//      全部节点第 8 层，手臂渲染器不投影、带切线；替身 shader 打进单独的包并丢弃（同 GFModBuild）；
//   7. 材质：materials[]（name / shader / textures / colors / floats / keywords / texture_size），renderers[].material 指定用哪个
//      （缺省第一个）；shader 是游戏的（用替身）或 mod 自带的（shader_sources 里的源文件，名字 GFMod/<mod id>/...，原样留在包里），
//      规则在 GFModMaterials。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;

public static class GFModHeroHandBuild
{
    const string PlaceholderBundle = "gf_placeholder_shaders";
    const string PlaceholderDir = "Assets/Shaders/Placeholders";
    static readonly StringBuilder Log = new StringBuilder();
    static readonly string[] Props = { "m_LocalPosition.x", "m_LocalPosition.y", "m_LocalPosition.z", "m_LocalRotation.x", "m_LocalRotation.y",
                                       "m_LocalRotation.z", "m_LocalRotation.w", "m_LocalScale.x", "m_LocalScale.y", "m_LocalScale.z" };

    static void L(string s) { Log.AppendLine(s); Debug.Log("GFModHeroHandBuild " + s); }

    static string Arg(string name)
    {
        var a = Environment.GetCommandLineArgs();
        for (var i = 0; i < a.Length - 1; i++) if (a[i] == name) return a[i + 1];
        return null;
    }

    public static void Run()
    {
        var json = Arg("-gfmodHandJson");
        var outDir = Arg("-gfmodOut");
        var logName = "hand_build_log.txt";
        try
        {
            if (string.IsNullOrEmpty(json) || string.IsNullOrEmpty(outDir)) throw new Exception("missing -gfmodHandJson / -gfmodOut");
            Directory.CreateDirectory(outDir);
            var bundle = Build(json.Replace('\\', '/'), outDir);
            logName = bundle + "_build_log.txt";
            L("GFModHeroHandBuild OK");
            File.WriteAllText(Path.Combine(outDir, logName), Log.ToString());
            EditorApplication.Exit(0);
        }
        catch (Exception e)
        {
            L("GFModHeroHandBuild FAILED " + e);
            try { File.WriteAllText(Path.Combine(outDir ?? ".", logName), Log.ToString()); } catch { }
            EditorApplication.Exit(1);
        }
    }

    // ------------------------------------------------------------------ JSON 小工具
    static Dictionary<string, object> D(object o) { return (Dictionary<string, object>)o; }
    static List<object> Lst(object o) { return o == null ? new List<object>() : (List<object>)o; }
    static string S(Dictionary<string, object> d, string k, string def = null) { object v; return d.TryGetValue(k, out v) && v != null ? (string)v : def; }
    static float F(Dictionary<string, object> d, string k, float def = 0) { object v; return d.TryGetValue(k, out v) && v != null ? Convert.ToSingle(v, CultureInfo.InvariantCulture) : def; }
    static bool B(Dictionary<string, object> d, string k, bool def = false) { object v; return d.TryGetValue(k, out v) && v != null ? (bool)v : def; }
    static float[] Fa(object o) { return Lst(o).Select(x => Convert.ToSingle(x, CultureInfo.InvariantCulture)).ToArray(); }

    class Node { public string Path, Parent, Name; public Vector3 P; public Quaternion Q; public Vector3 S; public int Layer; public bool Bone; }

    // ------------------------------------------------------------------ 主流程
    static string Build(string jsonPath, string outDir)
    {
        if (!jsonPath.StartsWith("Assets/")) throw new Exception("-gfmodHandJson 必须是 Assets/ 下的路径: " + jsonPath);
        AssetDatabase.Refresh();
        var srcDir = Path.GetDirectoryName(jsonPath).Replace('\\', '/');
        var desc = D(MiniJson.Parse(File.ReadAllText(jsonPath, Encoding.UTF8)));
        var prefabName = S(desc, "prefab");
        var bundleName = S(desc, "bundle");
        var fps = F(desc, "fps", 30f);
        var layer = (int)F(desc, "layer", 8);
        var parent = Path.GetDirectoryName(srcDir).Replace('\\', '/');
        var gen = parent + "/Gen";
        if (AssetDatabase.IsValidFolder(gen)) AssetDatabase.DeleteAsset(gen);
        AssetDatabase.CreateFolder(parent, "Gen");
        gen += "/";
        L("desc " + jsonPath + " prefab=" + prefabName + " bundle=" + bundleName + " fps=" + fps);

        // ---------------- 骨架描述
        var skel = D(MiniJson.Parse(File.ReadAllText(srcDir + "/" + S(desc, "skeleton", "skeleton.json"), Encoding.UTF8)));
        var skelRenderers = D(skel["renderers"]);
        var rendererNodes = new HashSet<string>(skelRenderers.Values.Select(v => S(D(v), "node")));
        var nodes = new List<Node>();
        foreach (var o in Lst(skel["nodes"]))
        {
            var n = D(o);
            var p = Fa(n["position"]); var q = Fa(n["rotation"]); var s = Fa(n["scale"]);
            nodes.Add(new Node { Path = S(n, "path"), Parent = S(n, "parent", ""), Name = S(n, "name"), P = new Vector3(p[0], p[1], p[2]),
                                 Q = new Quaternion(q[0], q[1], q[2], q[3]).normalized, S = new Vector3(s[0], s[1], s[2]),
                                 Layer = (int)F(n, "layer", layer), Bone = B(n, "bone") });
        }
        var boneNodes = nodes.Where(n => n.Bone).ToList();
        L("skeleton model=" + S(skel, "model") + " nodes=" + nodes.Count + " bones=" + boneNodes.Count);

        // ---------------- FBX
        var fbx = srcDir + "/" + S(desc, "fbx");
        var mi = (ModelImporter)AssetImporter.GetAtPath(fbx);
        if (mi == null) throw new Exception("FBX not found: " + fbx);
        mi.animationType = ModelImporterAnimationType.Generic;
        mi.optimizeGameObjects = false;
        mi.importAnimation = true;
        mi.importMaterials = false;
        mi.globalScale = 1f;
        mi.useFileScale = true;
        mi.importBlendShapes = false;
        mi.animationCompression = ModelImporterAnimationCompression.Off;
        mi.resampleCurves = true;
        mi.SaveAndReimport();
        var defs = mi.defaultClipAnimations;
        foreach (var d in defs) d.loopTime = false;
        mi.clipAnimations = defs;
        mi.SaveAndReimport();
        L("fbx takes=" + string.Join(",", defs.Select(d => d.name + "[" + d.firstFrame + "-" + d.lastFrame + "]").ToArray()));
        var model = AssetDatabase.LoadAssetAtPath<GameObject>(fbx);
        var fbxClips = AssetDatabase.LoadAllAssetsAtPath(fbx).OfType<AnimationClip>().Where(c => !c.name.StartsWith("__preview__")).ToList();
        var inst = (GameObject)UnityEngine.Object.Instantiate(model);
        inst.transform.position = Vector3.zero; inst.transform.rotation = Quaternion.identity; inst.transform.localScale = Vector3.one;
        var impByName = new Dictionary<string, Transform>();
        foreach (var t in inst.GetComponentsInChildren<Transform>(true)) impByName[t.name] = t;
        var restLocal = inst.GetComponentsInChildren<Transform>(true).ToDictionary(t => t, t => new object[] { t.localPosition, t.localRotation, t.localScale });
        Action resetImp = () => { foreach (var kv in restLocal) { kv.Key.localPosition = (Vector3)kv.Value[0]; kv.Key.localRotation = (Quaternion)kv.Value[1]; kv.Key.localScale = (Vector3)kv.Value[2]; } };

        // ---------------- 重建骨架（含挂点；原版手臂渲染器节点不要）
        var root = new GameObject(prefabName);
        var canon = new Dictionary<string, Transform>();
        foreach (var n in nodes)
        {
            if (rendererNodes.Contains(n.Path) || rendererNodes.Any(r => n.Path.StartsWith(r + "/"))) continue;
            var go = new GameObject(n.Name);
            go.transform.SetParent(n.Parent == "" ? root.transform : canon[n.Parent], false);
            go.transform.localPosition = n.P; go.transform.localRotation = n.Q; go.transform.localScale = n.S;
            canon[n.Path] = go.transform;
        }

        // ---------------- FBX 骨骼的静止参考系：0Rest take
        var restClip = fbxClips.FirstOrDefault(c => c.name == "0Rest" || c.name.EndsWith("|0Rest"));
        if (restClip == null) throw new Exception("FBX 里没有静止 take 0Rest（用 blender_skeleton.export_fbx 导出会自动加）");
        resetImp();
        ApplyCurves(inst.transform, restClip, AnimationUtility.GetCurveBindings(restClip), 0f);
        var ofs = new Dictionary<string, Matrix4x4>();
        float maxPosErr = 0; string worst = "";
        foreach (var n in boneNodes)
        {
            Transform it;
            if (!impByName.TryGetValue(n.Name, out it)) throw new Exception("FBX 里缺骨 " + n.Name);
            var mImp = inst.transform.worldToLocalMatrix * it.localToWorldMatrix;
            var mCan = root.transform.worldToLocalMatrix * canon[n.Path].localToWorldMatrix;
            var err = ((Vector3)mImp.GetColumn(3) - (Vector3)mCan.GetColumn(3)).magnitude;
            if (err > maxPosErr) { maxPosErr = err; worst = n.Name; }
            ofs[n.Path] = mImp.inverse * mCan;
        }
        L("rest joint position max error FBX vs skeleton = " + maxPosErr.ToString("F5") + " m (" + worst + ")");
        if (maxPosErr > 2e-3f) throw new Exception("FBX 的静止关节位置与 skeleton.json 不一致（" + worst + " 差 " + maxPosErr + " m）");
        resetImp();

        // ---------------- 材质与贴图（materials[]；旧描述的单个 material 照旧可用）。shader 两类见 GFModMaterials
        var kept = new List<string>();
        foreach (var f in Lst(desc.ContainsKey("shader_sources") ? desc["shader_sources"] : null))
        {
            var sp = srcDir + "/" + (string)f;
            AssetDatabase.ImportAsset(sp, ImportAssetOptions.ForceSynchronousImport);
            if (AssetDatabase.LoadAssetAtPath<Shader>(sp) == null) throw new Exception("shader source not imported: " + sp);
            L("shader source " + sp);
        }
        var matDescs = desc.ContainsKey("materials") ? Lst(desc["materials"]).Select(D).ToList() : new List<Dictionary<string, object>> { D(desc["material"]) };
        var mats = new Dictionary<string, Material>();
        Material firstMat = null;
        foreach (var md in matDescs)
        {
            var shader = GFModMaterials.Resolve(S(md, "shader"), srcDir, kept, L);
            var texSize = (int)F(md, "texture_size", 1024);
            var texs = new Dictionary<string, string>();
            object tv;
            if (md.TryGetValue("textures", out tv))
                foreach (var kv in D(tv))
                {
                    var tp = srcDir + "/" + (string)kv.Value;
                    GFModMaterials.ImportTexture(tp, kv.Key, texSize, false);
                    texs[kv.Key] = tp;
                }
            var cols = new Dictionary<string, Color>();
            if (md.TryGetValue("colors", out tv))
                foreach (var kv in D(tv)) { var c = Fa(kv.Value); cols[kv.Key] = new Color(c[0], c[1], c[2], c[3]); }
            var fls = new Dictionary<string, float>();
            if (md.TryGetValue("floats", out tv))
                foreach (var kv in D(tv)) fls[kv.Key] = Convert.ToSingle(kv.Value, CultureInfo.InvariantCulture);
            var kws = md.TryGetValue("keywords", out tv) ? Lst(tv).Select(x => (string)x).ToList() : new List<string>();
            var mat = GFModMaterials.Make(S(md, "name"), shader, texs, cols, fls, kws, L);
            AssetDatabase.CreateAsset(mat, gen + mat.name + ".mat");
            mats[mat.name] = mat;
            if (firstMat == null) firstMat = mat;
        }

        // ---------------- 网格重新绑定
        var smrs = new List<SkinnedMeshRenderer>();
        var srcSmr = inst.GetComponentsInChildren<SkinnedMeshRenderer>(true).ToDictionary(s => s.name, s => s);
        foreach (var ro in Lst(desc["renderers"]))
        {
            var r = D(ro);
            var name = S(r, "name");
            var like = D(skelRenderers[S(r, "bones_like")]);
            SkinnedMeshRenderer src;
            if (!srcSmr.TryGetValue(S(r, "mesh", name), out src)) throw new Exception("FBX 里没有网格 " + S(r, "mesh", name));
            var likeNode = nodes.First(n => n.Path == S(like, "node"));
            var go = new GameObject(name);
            go.transform.SetParent(root.transform, false);
            go.transform.localPosition = likeNode.P; go.transform.localRotation = likeNode.Q; go.transform.localScale = likeNode.S;
            var bonePaths = Lst(like["bones"]).Select(x => (string)x).ToArray();
            var bones = bonePaths.Select(p => canon[p]).ToArray();
            var index = new Dictionary<string, int>();
            for (var i = 0; i < bones.Length; i++) index[bones[i].name] = i;
            var mesh = src.sharedMesh;
            var m = go.transform.worldToLocalMatrix * root.transform.localToWorldMatrix * inst.transform.worldToLocalMatrix * src.transform.localToWorldMatrix;
            var vs = mesh.vertices; var ns = mesh.normals;
            var outV = new Vector3[vs.Length]; var outN = new Vector3[vs.Length];
            for (var i = 0; i < vs.Length; i++) { outV[i] = m.MultiplyPoint3x4(vs[i]); outN[i] = m.MultiplyVector(ns[i]).normalized; }
            var bw = mesh.boneWeights;
            var nbw = new BoneWeight[bw.Length];
            for (var i = 0; i < bw.Length; i++)
            {
                var w = bw[i];
                nbw[i] = new BoneWeight
                {
                    boneIndex0 = Remap(src, w.boneIndex0, w.weight0, index), weight0 = w.weight0,
                    boneIndex1 = Remap(src, w.boneIndex1, w.weight1, index), weight1 = w.weight1,
                    boneIndex2 = Remap(src, w.boneIndex2, w.weight2, index), weight2 = w.weight2,
                    boneIndex3 = Remap(src, w.boneIndex3, w.weight3, index), weight3 = w.weight3
                };
            }
            var nm = new Mesh { name = name };
            if (outV.Length > 65000) nm.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
            nm.vertices = outV; nm.normals = outN; nm.uv = mesh.uv; nm.boneWeights = nbw;
            object materialNames;
            var multiple = r.TryGetValue("materials", out materialNames);
            nm.subMeshCount = multiple ? mesh.subMeshCount : 1;
            if (multiple)
                for (var k = 0; k < mesh.subMeshCount; k++) nm.SetTriangles(mesh.GetTriangles(k), k);
            else
                nm.SetTriangles(Enumerable.Range(0, mesh.subMeshCount).SelectMany(k => mesh.GetTriangles(k)).ToArray(), 0);
            nm.bindposes = bones.Select(b => b.worldToLocalMatrix * go.transform.localToWorldMatrix).ToArray();
            nm.RecalculateBounds();
            nm.tangents = GFModMaterials.ShadingTangents(outV, outN);
            AssetDatabase.CreateAsset(nm, gen + name + ".asset");
            var smr = go.AddComponent<SkinnedMeshRenderer>();
            Material rmat;
            var mname = S(r, "material");
            if (mname == null) rmat = firstMat;
            else if (!mats.TryGetValue(mname, out rmat)) throw new Exception("renderer " + name + " 引用的材质 " + mname + " 不在 materials 里");
            var rendererMaterials = new[] { rmat };
            if (multiple)
            {
                var names = Lst(materialNames).Select(x => (string)x).ToArray();
                if (names.Length != nm.subMeshCount) throw new Exception("renderer " + name + " materials count != submesh count");
                rendererMaterials = names.Select(x => mats[x]).ToArray();
            }
            smr.sharedMesh = nm; smr.bones = bones; smr.rootBone = canon[S(like, "root_bone")]; smr.sharedMaterials = rendererMaterials;
            smr.localBounds = new Bounds(Vector3.zero, Vector3.one * 3f);
            smr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            smr.updateWhenOffscreen = false;
            smr.enabled = B(r, "enabled", true);
            smrs.Add(smr);
            L("mesh " + name + " verts=" + outV.Length + " tris=" + nm.triangles.Length / 3 + " bones=" + bones.Length + " root=" + smr.rootBone.name + " enabled=" + smr.enabled + " material=" + rmat.name);
        }

        // ---------------- clip
        var ctrlDesc = D(desc["controller"]);
        var states = Lst(ctrlDesc["states"]).Select(D).ToList();
        var made = new Dictionary<string, AnimationClip>();
        var manifest = new StringBuilder("{\n \"prefab\": \"" + prefabName + "\",\n \"clips\": [\n");
        foreach (var st in states)
        {
            var name = S(st, "name");
            var take = S(st, "take", name);
            var clip = fbxClips.FirstOrDefault(c => c.name == take || c.name.EndsWith("|" + take));
            if (clip == null) throw new Exception("FBX 里没有 take " + take);
            var length = F(st, "length", clip.length);
            if (Mathf.Abs(length - clip.length) > 0.5f / fps) L("WARN take " + take + " length " + clip.length + " != " + length);
            var nc = BakeClip(inst, clip, boneNodes, ofs, fps, length, prefabName + "_" + name);
            var loop = B(st, "loop");
            object rv;
            if (st.TryGetValue("renderers", out rv) && rv != null)
                foreach (var kv in D(rv))
                {
                    var v = Convert.ToSingle(kv.Value, CultureInfo.InvariantCulture);
                    var c = new AnimationCurve(new Keyframe(0, v), new Keyframe(nc.length, v));
                    for (var i = 0; i < c.length; i++) { AnimationUtility.SetKeyLeftTangentMode(c, i, AnimationUtility.TangentMode.Constant); AnimationUtility.SetKeyRightTangentMode(c, i, AnimationUtility.TangentMode.Constant); }
                    AnimationUtility.SetEditorCurve(nc, EditorCurveBinding.FloatCurve(kv.Key, typeof(SkinnedMeshRenderer), "m_Enabled"), c);
                }
            var cs = AnimationUtility.GetAnimationClipSettings(nc); cs.loopTime = loop; AnimationUtility.SetAnimationClipSettings(nc, cs);
            AssetDatabase.CreateAsset(nc, gen + nc.name + ".anim");
            made[name] = nc;
            L("clip " + nc.name + " from " + clip.name + " length=" + nc.length.ToString("F4") + " loop=" + loop + " bindings=" + AnimationUtility.GetCurveBindings(nc).Length);
            manifest.Append("  {\"state\": \"" + name + "\", \"clip\": \"" + nc.name + "\", \"length\": " + nc.length.ToString("R", CultureInfo.InvariantCulture) + ", \"loop\": " + (loop ? "true" : "false") + "},\n");
        }

        // Unity 2018.4 新建 clip 的编辑器 loopTime 已更新，但同进程打包仍会用旧的非循环运行时缓存。
        // 对照实验：ForceImport 无效；保存、卸载再读后，实际包的 isLooping 才与声明一致。
        // 此时 controller 尚未引用 clip，由构建器统一释放这批临时对象，不卸载已有依赖。
        AssetDatabase.SaveAssets();
        foreach (var name in made.Keys.ToArray())
        {
            var path = AssetDatabase.GetAssetPath(made[name]);
            Resources.UnloadAsset(made[name]);
            made[name] = AssetDatabase.LoadAssetAtPath<AnimationClip>(path);
        }

        // ---------------- AnimatorController
        var ctrl = AnimatorController.CreateAnimatorControllerAtPath(gen + prefabName + ".controller");
        object parameters;
        if (ctrlDesc.TryGetValue("parameters", out parameters))
            foreach (var raw in Lst(parameters))
            {
                var p = D(raw); var parameter = new AnimatorControllerParameter { name = S(p, "name"), type = (AnimatorControllerParameterType)(int)F(p, "type") };
                if (parameter.type == AnimatorControllerParameterType.Float) parameter.defaultFloat = F(p, "default");
                else if (parameter.type == AnimatorControllerParameterType.Int) parameter.defaultInt = (int)F(p, "default");
                else parameter.defaultBool = B(p, "default");
                ctrl.AddParameter(parameter);
            }
        var sm = ctrl.layers[0].stateMachine;
        var stateObjs = new Dictionary<string, AnimatorState>();
        var col = 0;
        foreach (var st in states)
        {
            var name = S(st, "name");
            var s = sm.AddState(name, new Vector3(250 + 220 * (col % 4), 60 * (col / 4), 0));
            col++;
            s.motion = made[name]; s.writeDefaultValues = true; s.speed = F(st, "speed", 1f);
            stateObjs[name] = s;
            var trigger = S(st, "trigger");
            if (trigger != null)
            {
                if (!ctrl.parameters.Any(p => p.name == trigger)) ctrl.AddParameter(trigger, AnimatorControllerParameterType.Trigger);
                var tr = sm.AddAnyStateTransition(s);
                tr.AddCondition(AnimatorConditionMode.If, 0f, trigger);
                tr.hasExitTime = false; tr.hasFixedDuration = true; tr.duration = F(ctrlDesc, "transition", 0.06f);
                tr.canTransitionToSelf = true;
            }
        }
        sm.defaultState = stateObjs[S(ctrlDesc, "default", S(states[0], "name"))];
        var dur = F(ctrlDesc, "transition", 0.06f);
        foreach (var st in states)
        {
            var next = S(st, "next");
            if (string.IsNullOrEmpty(next)) continue;
            if (!stateObjs.ContainsKey(next)) throw new Exception("state " + S(st, "name") + " next=" + next + " 不存在");
            var tr = stateObjs[S(st, "name")].AddTransition(stateObjs[next]);
            tr.hasExitTime = true; tr.exitTime = 1f; tr.hasFixedDuration = true; tr.duration = dur;
        }
        object transitions;
        if (ctrlDesc.TryGetValue("transitions", out transitions))
            foreach (var raw in Lst(transitions))
            {
                var t = D(raw); var from = S(t, "from");
                var tr = from == null ? sm.AddAnyStateTransition(stateObjs[S(t, "to")]) : stateObjs[from].AddTransition(stateObjs[S(t, "to")]);
                tr.hasExitTime = B(t, "has_exit"); tr.exitTime = F(t, "exit_time");
                tr.hasFixedDuration = B(t, "fixed"); tr.duration = F(t, "duration"); tr.offset = F(t, "offset");
                tr.canTransitionToSelf = B(t, "self"); tr.interruptionSource = (TransitionInterruptionSource)(int)F(t, "interruption"); tr.orderedInterruption = B(t, "ordered");
                foreach (var rawCondition in Lst(t["conditions"]))
                {
                    var c = D(rawCondition);
                    tr.AddCondition((AnimatorConditionMode)(int)F(c, "mode"), F(c, "threshold"), S(c, "parameter"));
                }
            }
        L("controller states=" + states.Count + " default=" + sm.defaultState.name);

        // ---------------- 根上的组件
        foreach (var t in root.GetComponentsInChildren<Transform>(true)) t.gameObject.layer = layer;
        var anim = root.AddComponent<Animator>();
        anim.runtimeAnimatorController = ctrl;
        anim.applyRootMotion = false;
        anim.cullingMode = AnimatorCullingMode.AlwaysAnimate;
        anim.updateMode = AnimatorUpdateMode.Normal;
        var avatar = AvatarBuilder.BuildGenericAvatar(root, "");
        avatar.name = prefabName + "_Avatar";
        AssetDatabase.CreateAsset(avatar, gen + avatar.name + ".asset");
        anim.avatar = avatar;
        var shc = root.AddComponent<SkillHandController>();
        var sh = D(desc["skill_hand"]);
        Func<string, Transform> node = k => { var p = S(sh, k); Transform t; return p != null && canon.TryGetValue(p, out t) ? t : null; };
        shc.SimLineStart = node("SimLineStart"); shc.SimLineMid = node("SimLineMid");
        shc.ThrowLineStart = node("ThrowLineStart"); shc.ThrowLineMid = node("ThrowLineMid"); shc.Sheild_1314 = node("Sheild_1314");
        var mc = root.AddComponent<MaterialCtrl>();
        var mcd = D(desc["material_ctrl"]);
        mc.renderList = smrs.Select(s => s.gameObject).ToList();
        mc.matList = new List<Material>();
        mc.fresnelAnimCurve = new AnimationCurve(); mc.outlineAnimCurve = new AnimationCurve();
        mc.OutLineInfluence = F(mcd, "OutLineInfluence", 20f);
        mc.DefaultAlpha = F(mcd, "DefaultAlpha", 1f);
        mc.NoElementEffects = new List<MaterialCtrl.SHADER_STATE>();

        var prefabPath = gen + prefabName + ".prefab";
        GFModMaterials.VanillaRenderers(root, x => Debug.Log("GFModHeroHandBuild " + x));
        PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
        var prefabPaths = new List<string> { prefabPath };
        var addresses = new List<string> { prefabName };
        object rigDescription;
        if (desc.TryGetValue("hand_rig", out rigDescription))
        {
            var rd = D(rigDescription);
            var rigName = S(rd, "prefab");
            var rigRoot = new GameObject(rigName);
            rigRoot.layer = layer;
            var transforms = new List<Transform>();
            foreach (var raw in Lst(D(rd["profile"])["nodes"]))
            {
                var n = D(raw); var source = canon[S(n, "path")];
                var parentIndex = (int)F(n, "parent");
                var t = new GameObject(source.name).transform;
                t.SetParent(parentIndex < 0 ? rigRoot.transform : transforms[parentIndex], false);
                t.localPosition = source.localPosition; t.localRotation = source.localRotation; t.localScale = source.localScale;
                t.gameObject.layer = layer;
                transforms.Add(t);
            }
            // 独立的静止 rig 没有 Animator / renderer / Biped 同名挂点，不能复制技能手当前帧。
            var rigPath = gen + rigName + ".prefab";
            PrefabUtility.SaveAsPrefabAsset(rigRoot, rigPath);
            UnityEngine.Object.DestroyImmediate(rigRoot);
            prefabPaths.Add(rigPath); addresses.Add(rigName);
            L("hand rig " + rigName + " nodes=" + transforms.Count);
        }
        UnityEngine.Object.DestroyImmediate(root);
        UnityEngine.Object.DestroyImmediate(inst);
        AssetDatabase.SaveAssets();

        // ---------------- 打包
        var tmp = Path.Combine(Path.GetTempPath(), "gfmod_hand_" + bundleName);
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        Directory.CreateDirectory(tmp);
        var shaders = GFModMaterials.PlaceholderShaders();       // 只有替身进丢弃的包；mod 自带 shader（kept）随材质留在本包
        var builds = new List<AssetBundleBuild> { new AssetBundleBuild { assetBundleName = bundleName, assetNames = prefabPaths.ToArray(), addressableNames = addresses.ToArray() } };
        if (shaders.Length > 0) builds.Add(new AssetBundleBuild { assetBundleName = PlaceholderBundle, assetNames = shaders });
        var manifestObj = BuildPipeline.BuildAssetBundles(tmp, builds.ToArray(), BuildAssetBundleOptions.ChunkBasedCompression, BuildTarget.StandaloneWindows64);
        if (manifestObj == null) throw new Exception("BuildAssetBundles returned null");
        var dst = Path.Combine(outDir, bundleName + ".bundle");
        File.Copy(Path.Combine(tmp, bundleName), dst, true);
        L("bundle " + dst + " size=" + new FileInfo(dst).Length);
        var ms = manifest.ToString().TrimEnd('\n', ',') + "\n ],\n \"shaders_kept\": [" + string.Join(", ", kept.Select(k => "\"" + k + "\"").ToArray())
                 + "],\n \"unity\": \"" + Application.unityVersion + "\",\n \"bundle\": \"" + bundleName + ".bundle\"\n}\n";
        L("shaders kept in bundle: " + (kept.Count == 0 ? "(none)" : string.Join(", ", kept.ToArray())));
        File.WriteAllText(Path.Combine(outDir, bundleName + "_manifest.json"), ms);
        return bundleName;
    }

    static AnimationClip BakeClip(GameObject inst, AnimationClip clip, List<Node> boneNodes, Dictionary<string, Matrix4x4> ofs, float fps, float length, string name)
    {
        var binds = AnimationUtility.GetCurveBindings(clip);
        var frames = Mathf.RoundToInt(length * fps) + 1;
        var curves = boneNodes.ToDictionary(n => n.Path, n => Enumerable.Range(0, 10).Select(_ => new AnimationCurve()).ToArray());
        var impByName = new Dictionary<string, Transform>();
        foreach (var t in inst.GetComponentsInChildren<Transform>(true)) impByName[t.name] = t;
        var prevQ = new Dictionary<string, Quaternion>();
        for (var fi = 0; fi < frames; fi++)
        {
            var t = Mathf.Min(fi / fps, clip.length);
            ApplyCurves(inst.transform, clip, binds, t);
            var world = new Dictionary<string, Matrix4x4>();
            foreach (var n in boneNodes)
            {
                var w = inst.transform.worldToLocalMatrix * impByName[n.Name].localToWorldMatrix * ofs[n.Path];
                world[n.Path] = w;
                var loc = (n.Parent == "" ? Matrix4x4.identity : world[n.Parent]).inverse * w;
                Vector3 p, s; Quaternion q;
                Decompose(loc, out p, out q, out s);
                Quaternion pq;
                if (prevQ.TryGetValue(n.Path, out pq) && Quaternion.Dot(pq, q) < 0) q = new Quaternion(-q.x, -q.y, -q.z, -q.w);
                prevQ[n.Path] = q;
                var vals = new[] { p.x, p.y, p.z, q.x, q.y, q.z, q.w, s.x, s.y, s.z };
                var c = curves[n.Path];
                for (var k = 0; k < 10; k++) c[k].AddKey(new Keyframe(fi / fps, vals[k]));
            }
        }
        var nc = new AnimationClip { name = name, frameRate = fps, legacy = false };
        foreach (var kv in curves)
            for (var k = 0; k < 10; k++)
            {
                var c = kv.Value[k];
                for (var i = 0; i < c.length; i++) { AnimationUtility.SetKeyLeftTangentMode(c, i, AnimationUtility.TangentMode.Linear); AnimationUtility.SetKeyRightTangentMode(c, i, AnimationUtility.TangentMode.Linear); }
                AnimationUtility.SetEditorCurve(nc, EditorCurveBinding.FloatCurve(kv.Key, typeof(Transform), Props[k]), c);
            }
        nc.EnsureQuaternionContinuity();
        return nc;
    }

    static int Remap(SkinnedMeshRenderer src, int i, float w, Dictionary<string, int> index)
    {
        if (w <= 0) return 0;
        int j;
        if (!index.TryGetValue(src.bones[i].name, out j)) throw new Exception(src.name + ": 顶点蒙在目标骨骼列表之外的骨上: " + src.bones[i].name);
        return j;
    }

    static void ApplyCurves(Transform root, AnimationClip clip, EditorCurveBinding[] binds, float t)
    {
        var rot = new Dictionary<Transform, Vector4>();
        foreach (var b in binds)
        {
            if (b.type != typeof(Transform)) continue;
            var tr = b.path == "" ? root : root.Find(b.path);
            if (tr == null) continue;
            var v = AnimationUtility.GetEditorCurve(clip, b).Evaluate(t);
            var pn = b.propertyName;
            if (pn.StartsWith("m_LocalPosition.")) { var p = tr.localPosition; p[pn[pn.Length - 1] - 'x'] = v; tr.localPosition = p; }
            else if (pn.StartsWith("m_LocalScale.")) { var s = tr.localScale; s[pn[pn.Length - 1] - 'x'] = v; tr.localScale = s; }
            else if (pn.StartsWith("m_LocalRotation."))
            {
                Vector4 q; if (!rot.TryGetValue(tr, out q)) q = new Vector4(tr.localRotation.x, tr.localRotation.y, tr.localRotation.z, tr.localRotation.w);
                var c = pn[pn.Length - 1]; var idx = c == 'w' ? 3 : c - 'x'; q[idx] = v; rot[tr] = q;
            }
            else if (pn.StartsWith("localEulerAnglesRaw.") || pn.StartsWith("localEulerAngles."))
            {
                var e = tr.localEulerAngles; e[pn[pn.Length - 1] - 'x'] = v; tr.localEulerAngles = e;
            }
        }
        foreach (var kv in rot) kv.Key.localRotation = new Quaternion(kv.Value.x, kv.Value.y, kv.Value.z, kv.Value.w).normalized;
    }

    static void Decompose(Matrix4x4 m, out Vector3 p, out Quaternion q, out Vector3 s)
    {
        p = m.GetColumn(3);
        Vector3 c0 = m.GetColumn(0), c1 = m.GetColumn(1), c2 = m.GetColumn(2);
        s = new Vector3(c0.magnitude, c1.magnitude, c2.magnitude);
        if (Vector3.Dot(Vector3.Cross(c0, c1), c2) < 0)
        {   // 镜像（原版 *Nub 骨骼 scale -1）：取 -M 的旋转，缩放取负
            c0 = -c0; c1 = -c1; c2 = -c2; s = -s;
        }
        q = Quaternion.LookRotation(c2 / Mathf.Abs(s.z), c1 / Mathf.Abs(s.y));
    }
}
