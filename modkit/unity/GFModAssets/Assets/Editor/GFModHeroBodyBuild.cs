using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;

// 英雄第三人称身体与展示模型的资源包（5 个预制体：<name>_teammate / _body / _show / _show_home / _selecthome）。
// 用法：-executeMethod GFModHeroBodyBuild.Run -gfmodBodySpec <规格目录> -gfmodOut <输出目录> -gfmodName <包文件名>
// 规格目录（由 modkit/examples/example_brawler/tools/build_body.sh 生成，格式见 tools/bodyspec.py）：
//   body.json            骨架（每骨局部 TRS，局部旋转 = 模板英雄绑定姿势）、网格元信息、材质
//   mesh.bin             顶点 / 权重 / 索引（模型空间 = Animator 节点局部）
//   layout.json          5 种预制体的根 / Animator 节点变换、层、tag（gfassets.herobody template）
//   clips/manifest.json  转换好的 clip（gfassets.herobody clips），clips/*.anim；按角色分组（各角色的站位修正已叠进 All_Root 曲线）
//   *.png                贴图
// 生成物在 Assets/GFModHeroBodyGen/（每次重建）。结构依据 modkit/dev/build/research_shell/body/NOTES.md §2 与 110 原版预制体。
public static class GFModHeroBodyBuild
{
    const string Gen = "Assets/GFModHeroBodyGen";
    const string Src = Gen + "/Source";
    const string PlaceholderBundle = "gf_placeholder_shaders";
    const string PlaceholderDir = "Assets/Shaders/Placeholders";
    const string CharacterShader = "Lightweight Render Pipeline/M1/Character";
    const string TeammateTag = "Third person";     // 游戏 TagManager 第 22 个自定义 tag（序号 20022）

    [Serializable] class BoneSpec { public string name; public int parent; public float[] pos; public float[] rot; public float[] scale; }
    [Serializable] class MeshSpec { public string name; public string file; public int vertexCount; public int[] indexCounts; public string[] bones; public string rootBone; }
    [Serializable] class SlotSpec { public string slot; public string file; }
    [Serializable] class ColorSpec { public string name; public float[] value; }
    [Serializable] class FloatSpec { public string name; public float value; }
    // texture = _MainTex（旧字段）；textures 是其余贴图槽（_EmissionMap 等，规则见 GFModMaterials）；shader 缺省游戏角色 shader 的替身
    [Serializable] class MatSpec { public string name; public string texture; public string shader; public SlotSpec[] textures; public ColorSpec[] colors; public FloatSpec[] floats; public string[] keywords; }
    [Serializable] class BodySpec { public int format; public string name; public string variant; public float pelvis_height; public float height; public string centerBone; public int heroSid; public BoneSpec[] bones; public MeshSpec mesh; public MatSpec[] materials; public string[] shader_sources; }
    [Serializable] class LayoutEntry { public string role; public string template; public int layer; public string tag; public float[] pos; public float[] rot; public bool hasAnimatorChild; public float[] childPos; public float[] childRot; }
    [Serializable] class LayoutSpec { public LayoutEntry[] layout; }
    [Serializable] class ClipEntry { public string role; public string key; public string name; public string file; public float length; public bool loop; }
    [Serializable] class ClipManifest { public string template; public float k; public ClipEntry[] clips; }

    static string Arg(string name)
    {
        var a = Environment.GetCommandLineArgs();
        for (int i = 0; i < a.Length - 1; i++) if (a[i] == name) return a[i + 1];
        return null;
    }

    public static void Run()
    {
        try
        {
            string spec = Arg("-gfmodBodySpec"), outDir = Arg("-gfmodOut"), name = Arg("-gfmodName");
            if (string.IsNullOrEmpty(spec) || string.IsNullOrEmpty(outDir) || string.IsNullOrEmpty(name))
                throw new Exception("missing -gfmodBodySpec / -gfmodOut / -gfmodName");
            Build(spec, outDir, name);
            Debug.Log("GFModHeroBodyBuild OK");
        }
        catch (Exception e)
        {
            Debug.LogError("GFModHeroBodyBuild FAILED: " + e);
            EditorApplication.Exit(1);
        }
    }

    static T ReadJson<T>(string path)
    {
        if (!File.Exists(path)) throw new Exception("missing " + path);
        return JsonUtility.FromJson<T>(File.ReadAllText(path, Encoding.UTF8));
    }

    static Vector3 V3(float[] a) { return a == null || a.Length < 3 ? Vector3.zero : new Vector3(a[0], a[1], a[2]); }
    static Quaternion Q(float[] a) { return a == null || a.Length < 4 ? Quaternion.identity : new Quaternion(a[0], a[1], a[2], a[3]); }

    // ------------------------------------------------------------------ 入口
    public static void Build(string specDir, string outDir, string bundleFile)
    {
        var body = ReadJson<BodySpec>(Path.Combine(specDir, "body.json"));
        var layout = ReadJson<LayoutSpec>(Path.Combine(specDir, "layout.json"));
        var clipMan = ReadJson<ClipManifest>(Path.Combine(specDir, "clips", "manifest.json"));
        if (body.format != 1) throw new Exception("body.json format " + body.format + " (want 1)");
        if (Array.IndexOf(UnityEditorInternal.InternalEditorUtility.tags, TeammateTag) < 0)
            throw new Exception("tag '" + TeammateTag + "' missing: ProjectSettings/TagManager.asset must carry the game's tag list");
        string prefix = body.name.ToLowerInvariant();

        AssetDatabase.DeleteAsset(Gen);
        AssetDatabase.CreateFolder("Assets", "GFModHeroBodyGen");
        AssetDatabase.CreateFolder(Gen, "Source");
        AssetDatabase.CreateFolder(Src, "clips");

        var clips = ImportClips(specDir, clipMan);
        var mats = MakeMaterials(specDir, body);
        var mesh = MakeMesh(specDir, body);

        var prefabPaths = new List<string>();
        var addrs = new List<string>();
        foreach (var role in new[] { "teammate", "body", "show", "show_home", "selecthome" })
        {
            LayoutEntry le = null;
            foreach (var e in layout.layout) if (e.role == role) le = e;
            if (le == null) throw new Exception("layout.json has no role " + role);
            string addr = prefix + "_" + role;
            var go = MakePrefab(role, addr, le, body, mesh, mats, clips);
            GFModMaterials.VanillaRenderers(go, x => Debug.Log("GFModHeroBodyBuild " + x));
            string path = Gen + "/" + addr + ".prefab";
            PrefabUtility.SaveAsPrefabAsset(go, path);
            UnityEngine.Object.DestroyImmediate(go);
            prefabPaths.Add(path);
            addrs.Add(addr);
        }
        AssetDatabase.SaveAssets();
        var contract = Path.Combine(specDir, "skeleton_contract.json");
        if (File.Exists(contract))
        {
            var dst = CopyIn(specDir, "skeleton_contract.json");
            AssetDatabase.ImportAsset(dst, ImportAssetOptions.ForceSynchronousImport);
            prefabPaths.Add(dst); addrs.Add("gfmod_skeleton_contract");
        }
        BuildBundle(prefabPaths, addrs, outDir, bundleFile);
        WriteReport(Path.Combine(outDir, bundleFile + ".json"), bundleFile, body, addrs, clips);
    }

    // ------------------------------------------------------------------ clip / 材质 / 网格
    // 角色 -> (逻辑键 -> clip)
    static Dictionary<string, Dictionary<string, AnimationClip>> ImportClips(string specDir, ClipManifest man)
    {
        var d = new Dictionary<string, Dictionary<string, AnimationClip>>();
        int n = 0;
        foreach (var c in man.clips)
        {
            string dst = Src + "/clips/" + c.file;
            File.Copy(Path.Combine(specDir, "clips", c.file), dst, true);
            AssetDatabase.ImportAsset(dst, ImportAssetOptions.ForceSynchronousImport);
            var clip = AssetDatabase.LoadAssetAtPath<AnimationClip>(dst);
            if (clip == null) throw new Exception("clip import failed: " + dst);
            if (string.IsNullOrEmpty(c.role)) throw new Exception("clips/manifest.json entry without role: " + c.file);
            if (!d.ContainsKey(c.role)) d[c.role] = new Dictionary<string, AnimationClip>();
            d[c.role][c.key] = clip;
            n++;
        }
        Debug.Log("GFModHeroBodyBuild clips: " + n);
        return d;
    }

    static readonly List<string> KeptShaders = new List<string>();

    static string CopyIn(string specDir, string file)
    {
        string dst = Src + "/" + Path.GetFileName(file);
        File.Copy(Path.Combine(specDir, file), dst, true);
        return dst;
    }

    static Material[] MakeMaterials(string specDir, BodySpec body)
    {
        KeptShaders.Clear();
        foreach (var f in body.shader_sources ?? new string[0])
        {
            var sp = CopyIn(specDir, f);
            AssetDatabase.ImportAsset(sp, ImportAssetOptions.ForceSynchronousImport);
            if (AssetDatabase.LoadAssetAtPath<Shader>(sp) == null) throw new Exception("shader source not imported: " + sp);
            Debug.Log("GFModHeroBodyBuild shader source " + sp);
        }
        var list = new List<Material>();
        Action<string> log = x => Debug.Log("GFModHeroBodyBuild " + x);
        foreach (var m in body.materials)
        {
            var shader = GFModMaterials.Resolve(string.IsNullOrEmpty(m.shader) ? CharacterShader : m.shader, Src, KeptShaders, log);
            // 色块贴图（不超过 GFModMaterials.PaletteMaxSize 像素）：点采样、不压缩、不要 mipmap（块与块之间不能混色）；
            // 作者自己的贴图按普通贴图导入（压缩、mip、Repeat、双线性，同原版）——以前一律按色板导入，2048 的身体贴图成了 RGB24 / Clamp / 无 mip
            var texs = new Dictionary<string, string>();
            var all = new List<SlotSpec>();
            if (!string.IsNullOrEmpty(m.texture)) all.Add(new SlotSpec { slot = "_MainTex", file = m.texture });
            all.AddRange(m.textures ?? new SlotSpec[0]);
            foreach (var t in all)
            {
                var dst = CopyIn(specDir, t.file);
                GFModMaterials.ImportTexture(dst, t.slot, 2048, GFModMaterials.IsPalette(dst));
                texs[t.slot] = dst;
            }
            var cols = new Dictionary<string, Color> { { "_Color", Color.white } };
            foreach (var c in m.colors ?? new ColorSpec[0]) cols[c.name] = new Color(c.value[0], c.value[1], c.value[2], c.value[3]);
            var fls = new Dictionary<string, float>();
            foreach (var f in m.floats ?? new FloatSpec[0]) fls[f.name] = f.value;
            // 替身 shader 的属性表照抄游戏 shader（gfassets.shaderinfo placeholder），材质上设的值随材质保存
            var mat = GFModMaterials.Make(m.name, shader, texs, cols, fls, m.keywords, log);
            AssetDatabase.CreateAsset(mat, Src + "/" + m.name + ".mat");
            list.Add(mat);
        }
        return list.ToArray();
    }

    static Mesh MakeMesh(string specDir, BodySpec body)
    {
        var ms = body.mesh;
        int n = ms.vertexCount;
        var bytes = File.ReadAllBytes(Path.Combine(specDir, ms.file));
        int off = 0;
        Func<float> F = () => { float v = BitConverter.ToSingle(bytes, off); off += 4; return v; };
        Func<int> I = () => { int v = BitConverter.ToInt32(bytes, off); off += 4; return v; };
        var pos = new Vector3[n]; var nrm = new Vector3[n]; var uv = new Vector2[n]; var bw = new BoneWeight[n];
        for (int i = 0; i < n; i++) pos[i] = new Vector3(F(), F(), F());
        for (int i = 0; i < n; i++) nrm[i] = new Vector3(F(), F(), F());
        for (int i = 0; i < n; i++) uv[i] = new Vector2(F(), F());
        var bi = new int[n * 4];
        for (int i = 0; i < n * 4; i++) bi[i] = I();
        for (int i = 0; i < n; i++)
        {
            var w = new BoneWeight
            {
                boneIndex0 = bi[i * 4], boneIndex1 = bi[i * 4 + 1], boneIndex2 = bi[i * 4 + 2], boneIndex3 = bi[i * 4 + 3],
                weight0 = F(), weight1 = F(), weight2 = F(), weight3 = F()
            };
            bw[i] = w;
        }
        var mesh = new Mesh { name = ms.name };
        if (n > 65000) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
        mesh.vertices = pos;
        mesh.normals = nrm;
        mesh.tangents = GFModMaterials.ShadingTangents(pos, nrm);     // M1/Character 从切线取光照法线
        mesh.uv = uv;
        mesh.boneWeights = bw;
        mesh.subMeshCount = ms.indexCounts.Length;
        for (int s = 0; s < ms.indexCounts.Length; s++)
        {
            var tri = new int[ms.indexCounts[s]];
            for (int i = 0; i < tri.Length; i++) tri[i] = I();
            mesh.SetTriangles(tri, s);
        }
        if (off != bytes.Length) throw new Exception("mesh.bin size mismatch: read " + off + " of " + bytes.Length);
        // bindpose：在规范层级（Animator 节点在原点）里按骨骼的世界矩阵求逆；SMR 节点与 All_Root 同在 Animator 节点下、局部单位阵
        var tmp = new GameObject("bindpose_tmp");
        var map = BuildSkeleton(tmp.transform, body);
        var bp = new Matrix4x4[ms.bones.Length];
        for (int i = 0; i < ms.bones.Length; i++)
        {
            Transform t;
            if (!map.TryGetValue(ms.bones[i], out t)) throw new Exception("mesh bone not in skeleton: " + ms.bones[i]);
            bp[i] = t.worldToLocalMatrix * tmp.transform.localToWorldMatrix;
        }
        UnityEngine.Object.DestroyImmediate(tmp);
        mesh.bindposes = bp;
        mesh.RecalculateBounds();
        AssetDatabase.CreateAsset(mesh, Src + "/" + ms.name + ".asset");
        Debug.Log("GFModHeroBodyBuild mesh: " + n + " vertices, " + ms.bones.Length + " bones");
        return mesh;
    }

    static Dictionary<string, Transform> BuildSkeleton(Transform parent, BodySpec body)
    {
        var ts = new Transform[body.bones.Length];
        var map = new Dictionary<string, Transform>();
        for (int i = 0; i < body.bones.Length; i++)
        {
            var b = body.bones[i];
            var t = new GameObject(b.name).transform;
            t.SetParent(b.parent < 0 ? parent : ts[b.parent], false);
            t.localPosition = V3(b.pos);
            t.localRotation = Q(b.rot);
            t.localScale = b.scale != null && b.scale.Length == 3 ? V3(b.scale) : Vector3.one;
            ts[i] = t;
            if (map.ContainsKey(b.name)) throw new Exception("duplicate bone name " + b.name);
            map[b.name] = t;
        }
        return map;
    }

    // ------------------------------------------------------------------ 预制体
    static GameObject MakePrefab(string role, string addr, LayoutEntry le, BodySpec body, Mesh mesh, Material[] mats,
                                 Dictionary<string, Dictionary<string, AnimationClip>> clipsByRole)
    {
        var root = new GameObject(addr);
        root.transform.localPosition = V3(le.pos);
        root.transform.localRotation = Q(le.rot);
        Transform animNode = root.transform;
        if (le.hasAnimatorChild)
        {
            // 结算 / 主界面：Animator 在根下第 0 个子节点（WarEndPanel.ShowModelOnWarEnd 取 GetChild(0) 的 Animator 设 Win/Lose）
            animNode = new GameObject(addr).transform;
            animNode.SetParent(root.transform, false);
            animNode.localPosition = V3(le.childPos);
            animNode.localRotation = Q(le.childRot);
        }
        if (role == "teammate")
        {
            // OC3rdPlayer / OC3rdMove 按名找这些节点；数值同原版队友预制体（NOTES §2.1）
            Child(root.transform, "LookWarPivot", new Vector3(0, 1.79f, 0));
            Child(root.transform, "LookRoot", new Vector3(0, 2.5f, -5.75f));
            Child(root.transform, "TeamIcon", new Vector3(0, body.height > 0 ? body.height + 0.15f : 2f, 0));
        }
        var map = BuildSkeleton(animNode, body);
        var smrGo = new GameObject(body.mesh.name);      // 身体 SMR 排在 All_Root 后面
        smrGo.transform.SetParent(animNode, false);
        var smr = smrGo.AddComponent<SkinnedMeshRenderer>();
        var bones = new Transform[body.mesh.bones.Length];
        for (int i = 0; i < bones.Length; i++) bones[i] = map[body.mesh.bones[i]];
        smr.sharedMesh = mesh;
        smr.sharedMaterials = mats;
        smr.bones = bones;
        smr.rootBone = map[body.mesh.rootBone];
        smr.updateWhenOffscreen = false;
        smr.receiveShadows = false;
        smr.localBounds = new Bounds(Vector3.zero, new Vector3(2.6f, 2.6f, 2.6f));
        if (body.height > 0)
        {
            // 自带 renderer 的包围盒可以在构建期写；不要依赖游戏里已被裁剪的 setter。
            var space = smr.rootBone.worldToLocalMatrix * animNode.localToWorldMatrix;
            var vertices = mesh.vertices;
            var bounds = new Bounds(space.MultiplyPoint3x4(vertices[0]), Vector3.zero);
            foreach (var v in vertices) bounds.Encapsulate(space.MultiplyPoint3x4(v));
            bounds.Expand(body.height);
            smr.localBounds = bounds;
        }

        var anim = animNode.gameObject.AddComponent<Animator>();
        Dictionary<string, AnimationClip> clips;
        if (!clipsByRole.TryGetValue(role, out clips)) throw new Exception("no clips for role " + role);
        anim.runtimeAnimatorController = MakeController(role, addr, clips);
        anim.applyRootMotion = false;
        anim.cullingMode = AnimatorCullingMode.CullUpdateTransforms;
        anim.updateMode = AnimatorUpdateMode.Normal;
        var avatar = AvatarBuilder.BuildGenericAvatar(animNode.gameObject, "");
        avatar.name = addr + "_avatar";
        AssetDatabase.CreateAsset(avatar, Src + "/" + addr + "_avatar.asset");
        anim.avatar = avatar;

        if (role == "teammate")
        {
            var ac = root.AddComponent<AnimCtrl>();
            ac.WeightOffset = 0.05f;
            ac.Center = map[string.IsNullOrEmpty(body.centerBone) ? "Bip001 Spine1" : body.centerBone];
            ac.GroundQuadrupedList = new List<GameObject>();
            AddMaterialCtrl(root, smrGo);
            var rb = root.AddComponent<Rigidbody>();
            rb.mass = 75f;
            rb.drag = 10f;
            rb.angularDrag = 0.05f;
            rb.useGravity = true;
            rb.isKinematic = true;
            rb.constraints = (RigidbodyConstraints)122;   // 冻结 X/Z 位置与全部旋转（原版值）
            var cc = root.AddComponent<CapsuleCollider>();
            cc.radius = 0.5f; cc.height = 1.6f; cc.center = new Vector3(0, 0.83f, 0); cc.direction = 1;
            if (body.height > 0) { cc.radius = Mathf.Min(0.5f, body.height * 0.25f); cc.height = body.height; cc.center = new Vector3(0, body.height * 0.5f, 0); }
        }
        else if (role == "body")
        {
            AddMaterialCtrl(root, smrGo);
            var cc = root.AddComponent<CapsuleCollider>();
            cc.radius = 0.5f; cc.height = 2f; cc.center = new Vector3(0, 1f, 0); cc.direction = 1;
            if (body.height > 0) { cc.radius = Mathf.Min(0.5f, body.height * 0.25f); cc.height = body.height; cc.center = new Vector3(0, body.height * 0.5f, 0); }
            // 赛季待机动作：SetActionParam(英雄号) 选中 actionSID 相同的一项，按 trigger/action/type 驱动 Animator。
            // 我们的 controller 默认状态就是待机，这些参数只声明、不连转换。
            var rs = root.AddComponent<AniHeroRandomStateCtrl>();
            rs.aniParams = new List<AniHeroRandomStateCtrl.AniHeroRandomParams>
            {
                new AniHeroRandomStateCtrl.AniHeroRandomParams
                {
                    actionSID = body.heroSid, ctrActionTriggerName = "trigger", ctrActionName = "action", actionVal = body.heroSid,
                    ctrName = "type", randomMinNum = 1, randomMaxNum = 1, minTime = 9f, maxTime = 11f, resetTime = 0.1f
                }
            };
        }

        SetLayer(root.transform, le.layer);
        if (!string.IsNullOrEmpty(le.tag) && le.tag != "Untagged") root.tag = le.tag;
        if (role == "teammate" && root.tag != TeammateTag) throw new Exception("teammate root tag not set");
        return root;
    }

    static void Child(Transform parent, string name, Vector3 pos)
    {
        var t = new GameObject(name).transform;
        t.SetParent(parent, false);
        t.localPosition = pos;
    }

    static void AddMaterialCtrl(GameObject root, GameObject smrGo)
    {
        var mc = root.AddComponent<MaterialCtrl>();
        mc.renderList = new List<GameObject> { smrGo };
        mc.matList = new List<Material>();
        mc.fresnelAnimCurve = new AnimationCurve();
        mc.outlineAnimCurve = new AnimationCurve();
        mc.OutLineInfluence = 20f;
        mc.dissolveAmount = 0f;
        mc.NoElementEffects = new List<MaterialCtrl.SHADER_STATE>();
        mc.DefaultAlpha = 1f;
    }

    static void SetLayer(Transform t, int layer)
    {
        t.gameObject.layer = layer;
        foreach (Transform c in t) SetLayer(c, layer);
    }

    // ------------------------------------------------------------------ AnimatorController
    static AnimationClip Clip(Dictionary<string, AnimationClip> clips, params string[] keys)
    {
        // 依次取第一个存在的键；都没有就退回站立（"能站立、不报错"是底线）
        foreach (var k in keys) { AnimationClip c; if (clips.TryGetValue(k, out c)) return c; }
        foreach (var k in new[] { "pistol_stand", "ar_stand", "idle", "show_win" }) { AnimationClip c; if (clips.TryGetValue(k, out c)) return c; }
        throw new Exception("no stand clip at all");
    }

    static AnimatorController MakeController(string role, string addr, Dictionary<string, AnimationClip> clips)
    {
        string path = Src + "/" + addr + ".controller";
        var ac = AnimatorController.CreateAnimatorControllerAtPath(path);
        if (role == "teammate") Teammate(ac, clips);
        else if (role == "show") Show(ac, clips);
        else
        {
            var sm = ac.layers[0].stateMachine;
            if (role == "body")
            {
                // 原版 _Body controller 的参数（AniHeroRandomStateCtrl 会设它们）
                ac.AddParameter("type", AnimatorControllerParameterType.Int);
                ac.AddParameter("action", AnimatorControllerParameterType.Int);
                ac.AddParameter("trigger", AnimatorControllerParameterType.Trigger);
            }
            var st = sm.AddState(role == "body" ? "Stand" : "Show");
            st.motion = Clip(clips, "idle");
            st.writeDefaultValues = true;
            sm.defaultState = st;
        }
        EditorUtility.SetDirty(ac);
        return ac;
    }

    // 原版队友 controller（101_teammate，NOTES §1.1）的 31 个参数，名字 / 类型 / 默认值照抄
    static void TeammateParams(AnimatorController ac)
    {
        var T = AnimatorControllerParameterType.Trigger; var B = AnimatorControllerParameterType.Bool;
        var Fl = AnimatorControllerParameterType.Float; var In = AnimatorControllerParameterType.Int;
        object[][] p =
        {
            new object[] { "IsMove", B, 0f }, new object[] { "Fire", T, 0f }, new object[] { "MoveDir", Fl, 0f },
            new object[] { "Speed", Fl, 1f }, new object[] { "WeaponType", In, 1201f }, new object[] { "Reload", T, 0f },
            new object[] { "IsDW", B, 0f }, new object[] { "Down", T, 0f }, new object[] { "ReliveHelp", T, 0f },
            new object[] { "Die", T, 0f }, new object[] { "Help", T, 0f }, new object[] { "ReliveDiamond", T, 0f },
            new object[] { "Throw", T, 0f }, new object[] { "MoveDirX", Fl, 0f }, new object[] { "MoveDirY", Fl, 0f },
            new object[] { "Rescuing", B, 0f }, new object[] { "SKill", T, 0f }, new object[] { "IsAlive", B, 1f },
            new object[] { "Fire1", T, 0f }, new object[] { "Fire2", T, 0f }, new object[] { "Fire3", T, 0f },
            new object[] { "ForceShot", T, 0f }, new object[] { "ForceSaving", B, 0f }, new object[] { "Hurricane", T, 0f },
            new object[] { "Saving", T, 0f }, new object[] { "IsPulling", B, 0f }, new object[] { "Fire01", T, 0f },
            new object[] { "Fire02", T, 0f }, new object[] { "Fire03", T, 0f }, new object[] { "Jump", B, 0f },
            new object[] { "ShotCnt", In, 0f },
        };
        foreach (var e in p)
        {
            var t = (AnimatorControllerParameterType)e[1];
            float v = (float)e[2];
            ac.AddParameter(new AnimatorControllerParameter
            {
                name = (string)e[0], type = t, defaultBool = v != 0f, defaultInt = (int)v, defaultFloat = v
            });
        }
    }

    static AnimatorState MoveTree(AnimatorController ac, int layer, string name, string param, string paramY,
                                  AnimationClip[] children, Vector2[] positions)
    {
        BlendTree tree;
        var st = ac.CreateBlendTreeInController(name, out tree, layer);
        tree.blendType = BlendTreeType.SimpleDirectional2D;
        tree.blendParameter = param;
        tree.blendParameterY = paramY;
        tree.useAutomaticThresholds = false;
        for (int i = 0; i < children.Length; i++) tree.AddChild(children[i], positions[i]);
        st.writeDefaultValues = false;
        return st;
    }

    static AnimatorStateTransition AnyTo(AnimatorStateMachine sm, AnimatorState to, AnimatorConditionMode mode, float th, string param, float dur)
    {
        var t = sm.AddAnyStateTransition(to);
        t.AddCondition(mode, th, param);
        t.hasExitTime = false;
        t.duration = dur;
        t.canTransitionToSelf = false;
        return t;
    }

    static AnimatorStateTransition To(AnimatorState from, AnimatorState to, float dur, float exitTime = -1f)
    {
        var t = from.AddTransition(to);
        t.duration = dur;
        t.hasExitTime = exitTime >= 0f;
        if (exitTime >= 0f) t.exitTime = exitTime;
        return t;
    }

    static void Teammate(AnimatorController ac, Dictionary<string, AnimationClip> clips)
    {
        TeammateParams(ac);
        var layers = ac.layers;
        layers[0].name = "GunPose";
        ac.layers = layers;
        var sm = ac.layers[0].stateMachine;
        // 第 0 层 GunPose：持枪移动，2D 混合树（MoveDirX/MoveDirY），子节点位置照 110_teammate
        var dir = new[] { new Vector2(0, 1), new Vector2(1, 0), new Vector2(0, -1), new Vector2(-1, 0), Vector2.zero };
        Func<string, AnimationClip[]> set = w => new[]
        {
            Clip(clips, w + "_run_f"), Clip(clips, w + "_run_r"), Clip(clips, w + "_run_b"), Clip(clips, w + "_run_l"),
            Clip(clips, w + "_stand")
        };
        var pistol = MoveTree(ac, 0, "Pistol", "MoveDirX", "MoveDirY", set("pistol"), dir);
        var ar = MoveTree(ac, 0, "AR", "MoveDirX", "MoveDirY", set("ar"), dir);
        var sword = MoveTree(ac, 0, "SwordMove", "MoveDirX", "MoveDirY", set("melee"), dir);
        sm.defaultState = pistol;
        AnyTo(sm, pistol, AnimatorConditionMode.Equals, 1201, "WeaponType", 0.25f);
        AnyTo(sm, ar, AnimatorConditionMode.Equals, 1001, "WeaponType", 0.25f);
        AnyTo(sm, sword, AnimatorConditionMode.Greater, 1600, "WeaponType", 0.29f);
        foreach (var w in new[] { 1505, 1510, 1516, 1213 })     // 弓、矛：没有转换它们的 clip，用双手持枪的 AR
            AnyTo(sm, ar, AnimatorConditionMode.Equals, w, "WeaponType", 0.19f);

        // 倒地 / 濒死 / 救援（照 110_teammate 第 12 层 All Override_Die）
        ac.AddLayer("All Override_Die");
        layers = ac.layers;
        layers[1].defaultWeight = 1f;
        layers[1].blendingMode = AnimatorLayerBlendingMode.Override;
        ac.layers = layers;
        var dm = ac.layers[1].stateMachine;
        var nul = dm.AddState("null"); nul.writeDefaultValues = true;
        dm.defaultState = nul;
        Func<string, string, bool, AnimatorState> S = (n, key, wd) =>
        {
            var s = dm.AddState(n); s.motion = Clip(clips, key); s.writeDefaultValues = wd; return s;
        };
        var dying = S("dying", "dying", false);
        var relive = S("ReliveHelp", "rise", false);
        var down = S("down", "down", false);
        var hs = S("101_AR_helpstart", "help_start", true);
        var hl = S("101_AR_helploop", "help_loop", true);
        var he = S("101_AR_helpend", "help_end", true);
        var crawl = MoveTree(ac, 1, "crawl", "MoveDirX", "MoveDirY",
            new[] { Clip(clips, "crawl_f", "dying"), Clip(clips, "crawl_b", "dying"), Clip(clips, "crawl_r", "dying"), Clip(clips, "crawl_l", "dying") },
            new[] { new Vector2(0, 1), new Vector2(0, -1), new Vector2(1, 0), new Vector2(-1, 0) });
        To(nul, hs, 0.0833f).AddCondition(AnimatorConditionMode.If, 0, "Rescuing");
        To(nul, down, 0.25f).AddCondition(AnimatorConditionMode.IfNot, 0, "IsAlive");
        To(dying, relive, 0.25f).AddCondition(AnimatorConditionMode.If, 0, "IsAlive");
        To(dying, crawl, 0.25f).AddCondition(AnimatorConditionMode.If, 0, "IsMove");
        To(relive, nul, 0.25f, 0.75f);
        To(down, dying, 0.25f, 0.7581f);
        To(hs, hl, 0.0142f, 0.9788f);
        To(hs, he, 0.25f).AddCondition(AnimatorConditionMode.IfNot, 0, "Rescuing");
        To(hl, he, 0.1815f).AddCondition(AnimatorConditionMode.IfNot, 0, "Rescuing");
        To(he, nul, 0.0588f, 0.8565f);
        To(crawl, dying, 0.25f).AddCondition(AnimatorConditionMode.IfNot, 0, "IsMove");
        To(crawl, relive, 0.25f).AddCondition(AnimatorConditionMode.If, 0, "IsAlive");
    }

    static void Show(AnimatorController ac, Dictionary<string, AnimationClip> clips)
    {
        // 结算：Win / Lose 触发（照 110_warend：normal -> win(loop) / fail -> fail_stand(loop)）
        ac.AddParameter("Win", AnimatorControllerParameterType.Trigger);
        ac.AddParameter("Lose", AnimatorControllerParameterType.Trigger);
        var sm = ac.layers[0].stateMachine;
        Func<string, AnimationClip, AnimatorState> S = (n, c) => { var s = sm.AddState(n); s.motion = c; s.writeDefaultValues = true; return s; };
        var idle = S("Idle", Clip(clips, "show_win"));
        var win = S("Win", Clip(clips, "show_win"));
        var lose = S("Lose", Clip(clips, "show_lose"));
        var loseLoop = S("LoseLoop", Clip(clips, "show_lose_loop", "show_lose"));
        sm.defaultState = idle;
        To(idle, win, 0f).AddCondition(AnimatorConditionMode.If, 0, "Win");
        To(idle, lose, 0f).AddCondition(AnimatorConditionMode.If, 0, "Lose");
        To(lose, loseLoop, 0.25f, 0.9589f);
    }

    // ------------------------------------------------------------------ 打包
    static void BuildBundle(List<string> prefabs, List<string> addrs, string outDir, string bundleFile)
    {
        Directory.CreateDirectory(outDir);
        string bname = Path.GetFileNameWithoutExtension(bundleFile).ToLowerInvariant();
        var shaderPaths = new List<string>(GFModMaterials.PlaceholderShaders());   // mod 自带 shader 不进丢弃的包
        Debug.Log("GFModHeroBodyBuild shaders kept in bundle: " + (KeptShaders.Count == 0 ? "(none)" : string.Join(", ", KeptShaders.ToArray())));
        var builds = new List<AssetBundleBuild>
        {
            new AssetBundleBuild { assetBundleName = bname, assetNames = prefabs.ToArray(), addressableNames = addrs.ToArray() }
        };
        // 替身 shader 进单独的包并丢弃：mod 包里只留对 shader 名字的引用，游戏加载时换回真 shader
        if (shaderPaths.Count > 0)
            builds.Add(new AssetBundleBuild { assetBundleName = PlaceholderBundle, assetNames = shaderPaths.ToArray() });
        string tmp = Path.Combine(outDir, "_gfmod_body_tmp");
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        Directory.CreateDirectory(tmp);
        var manifest = BuildPipeline.BuildAssetBundles(tmp, builds.ToArray(), BuildAssetBundleOptions.ChunkBasedCompression,
            BuildTarget.StandaloneWindows64);
        if (manifest == null) throw new Exception("BuildAssetBundles returned null");
        string built = Path.Combine(tmp, bname);
        if (!File.Exists(built)) throw new Exception("bundle not produced: " + built);
        string dest = Path.Combine(outDir, bundleFile);
        if (File.Exists(dest)) File.Delete(dest);
        File.Move(built, dest);
        Directory.Delete(tmp, true);
        Debug.Log("GFModHeroBodyBuild wrote " + dest + " (" + new FileInfo(dest).Length + " bytes)");
    }

    static void WriteReport(string file, string bundleFile, BodySpec body, List<string> addrs, Dictionary<string, Dictionary<string, AnimationClip>> clips)
    {
        var sb = new StringBuilder();
        sb.Append("{\n  \"bundle\": \"").Append(bundleFile).Append("\",\n  \"unityVersion\": \"").Append(Application.unityVersion)
          .Append("\",\n  \"variant\": \"").Append(body.variant).Append("\",\n  \"prefabs\": [");
        for (int i = 0; i < addrs.Count; i++) sb.Append(i > 0 ? ", " : "").Append("\"").Append(addrs[i]).Append("\"");
        sb.Append("],\n  \"clips\": [");
        int j = 0;
        foreach (var r in clips) foreach (var kv in r.Value) sb.Append(j++ > 0 ? ", " : "").Append("\"").Append(kv.Value.name).Append("\"");
        sb.Append("],\n  \"vertices\": ").Append(body.mesh.vertexCount).Append("\n}\n");
        File.WriteAllText(file, sb.ToString(), new UTF8Encoding(false));
    }
}
