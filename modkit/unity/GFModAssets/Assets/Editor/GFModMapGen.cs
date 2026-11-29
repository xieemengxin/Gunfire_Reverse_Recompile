using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

// 由 map.json（gfmod 的地图描述，格式见 modkit/docs/map_format.md）生成地图的客户端部分并打包：
//   场景 <地图号>.unity   MapRoot/Area<N>、MapRoot/AirWall、EffectRoot 各挂 ScenePrefabComponent（字段取值与原版 1230111 一致）
//   预制体 Res/ArtMapRootPrefab/<id>/Area<N>（地面、墙、掩体的网格 + BoxCollider）、Res/MapRootPrefab/<id>/AirWall/AirWall（AIRWALL 盒子的碰撞体）、
//          Res/SceneEffects/<id>/EffectRoot（空）
//   两个包：scene（只含场景）、assets（预制体及其依赖）。游戏的资源包加载按"场景包只含场景、预制体包另放"，所以必须分开打。
// 用法：-executeMethod GFModMapGen.Run -gfmodMapJson <map.json 绝对路径> -gfmodMapId <地图号> -gfmodOut <输出目录>
// 输出：<out>/scene.bundle、<out>/assets.bundle、<out>/map_client.json（场景名、预制体路径、各预制体的碰撞体数）
public static class GFModMapGen
{
    const string PlaceholderBundle = "gf_placeholder_shaders";
    const string PlaceholderDir = "Assets/Shaders/Placeholders";
    const string GenRoot = "Assets/GFMapGen";
    const int LayerDefault = 0;     // 地面、墙、掩体：与原版 Area 预制体里的 Cube 一致
    const int LayerAirWall = 24;    // AirWall：原版空气墙预制体及场景里 AirWall 节点都是 24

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
            string json = Arg("-gfmodMapJson"), id = Arg("-gfmodMapId"), outDir = Arg("-gfmodOut");
            if (string.IsNullOrEmpty(json) || string.IsNullOrEmpty(id) || string.IsNullOrEmpty(outDir))
                throw new Exception("missing -gfmodMapJson / -gfmodMapId / -gfmodOut");
            Build(json, id, outDir);
            Debug.Log("GFModMapGen OK");
        }
        catch (Exception e)
        {
            Debug.LogError("GFModMapGen FAILED: " + e);
            EditorApplication.Exit(1);
        }
    }

    // ------------------------------------------------------------------ 描述
    class BoxDesc
    {
        public string Name; public int Area; public string Mode; public string Kind;
        public Vector3 Center, Size, Rotation;
        public bool Render = true;      // map.json 的 render:false = 只碰撞不画（视觉由 visuals 提供）
    }

    class VisualDesc
    {
        public string Name; public int Area; public string File; public bool Shadows = true;
    }

    class MaterialDesc
    {
        public string Texture; public Color Color = Color.white; public bool HasColor;
    }

    class MeshDesc
    {
        public string Name; public int Area; public string Mode; public string Kind; public string File;
        public Vector3 Position, Rotation, Scale;
        public bool Render = true;
    }

    static float F(object o)
    {
        if (o is double) return (float)(double)o;
        throw new Exception("number expected, got " + o);
    }

    static Vector3 V3(object o, Vector3 def)
    {
        var l = o as List<object>;
        if (l == null) return def;
        if (l.Count != 3) throw new Exception("3-vector expected");
        return new Vector3(F(l[0]), F(l[1]), F(l[2]));
    }

    static Color Col(object o, Color def)
    {
        var l = o as List<object>;
        if (l == null) return def;
        return new Color(F(l[0]), F(l[1]), F(l[2]), l.Count > 3 ? F(l[3]) : 1f);
    }

    static object Get(Dictionary<string, object> d, string key)
    {
        object v;
        return d != null && d.TryGetValue(key, out v) ? v : null;
    }

    static List<BoxDesc> ReadBoxes(Dictionary<string, object> root, bool required)
    {
        var list = new List<BoxDesc>();
        var boxes = Get(root, "boxes") as List<object>;
        if (boxes == null) { if (required) throw new Exception("map.json has no boxes"); return list; }
        int i = 0;
        foreach (var b in boxes)
        {
            var d = (Dictionary<string, object>)b;
            var box = new BoxDesc();
            box.Name = Get(d, "name") as string ?? ("box" + i);
            box.Area = Get(d, "area") != null ? (int)(double)Get(d, "area") : 1;
            box.Mode = Get(d, "mode") as string ?? "BLOCK";
            box.Kind = Get(d, "kind") as string ?? "wall";
            box.Center = V3(Get(d, "center"), Vector3.zero);
            box.Size = V3(Get(d, "size"), Vector3.one);
            box.Rotation = V3(Get(d, "rotation"), Vector3.zero);
            if (Get(d, "render") is bool) box.Render = (bool)Get(d, "render");
            list.Add(box);
            i++;
        }
        return list;
    }

    static List<MeshDesc> ReadMeshes(Dictionary<string, object> root)
    {
        var list = new List<MeshDesc>();
        var meshes = Get(root, "meshes") as List<object>;
        if (meshes == null) return list;
        int i = 0;
        foreach (var o in meshes)
        {
            var d = (Dictionary<string, object>)o;
            var m = new MeshDesc();
            m.Name = Get(d, "name") as string ?? ("mesh" + i);
            m.File = Get(d, "file") as string;
            if (string.IsNullOrEmpty(m.File)) throw new Exception("meshes[" + i + "].file missing");
            m.Area = Get(d, "area") != null ? (int)(double)Get(d, "area") : 1;
            m.Mode = Get(d, "mode") as string ?? "BLOCK";
            m.Kind = Get(d, "kind") as string ?? "wall";
            m.Position = V3(Get(d, "position"), Vector3.zero);
            m.Rotation = V3(Get(d, "rotation"), Vector3.zero);
            var sc = Get(d, "scale");
            m.Scale = sc is double ? Vector3.one * (float)(double)sc : V3(sc, Vector3.one);
            if (Get(d, "render") is bool) m.Render = (bool)Get(d, "render");
            list.Add(m);
            i++;
        }
        return list;
    }

    static List<VisualDesc> ReadVisuals(Dictionary<string, object> root)
    {
        var list = new List<VisualDesc>();
        var vs = Get(root, "visuals") as List<object>;
        if (vs == null) return list;
        int i = 0;
        foreach (var o in vs)
        {
            var d = (Dictionary<string, object>)o;
            var v = new VisualDesc();
            v.Name = Get(d, "name") as string ?? ("visual" + i);
            v.File = Get(d, "file") as string;
            if (string.IsNullOrEmpty(v.File)) throw new Exception("visuals[" + i + "].file missing");
            v.Area = Get(d, "area") != null ? (int)(double)Get(d, "area") : 1;
            if (Get(d, "shadows") is bool) v.Shadows = (bool)Get(d, "shadows");
            list.Add(v);
            i++;
        }
        return list;
    }

    static Dictionary<string, MaterialDesc> ReadMaterials(Dictionary<string, object> root)
    {
        var res = new Dictionary<string, MaterialDesc>();
        var ms = Get(root, "materials") as Dictionary<string, object>;
        if (ms == null) return res;
        foreach (var kv in ms)
        {
            var d = (Dictionary<string, object>)kv.Value;
            var m = new MaterialDesc();
            m.Texture = Get(d, "texture") as string;
            if (Get(d, "color") is List<object>) { m.Color = Col(Get(d, "color"), Color.white); m.HasColor = true; }
            res[kv.Key] = m;
        }
        return res;
    }

    // .gfvm（见 modkit/maps/gfmaps/visual.py）：Unity 局部坐标的顶点 / 法线 / UV + 按材质名分的子网格。返回网格与每个子网格的材质名。
    public static Mesh LoadGfvm(string path, out List<string> subNames)
    {
        subNames = new List<string>();
        using (var br = new BinaryReader(File.OpenRead(path)))
        {
            if (new string(br.ReadChars(4)) != "GFVM") throw new Exception("not a GFVM file: " + path);
            uint ver = br.ReadUInt32();
            if (ver != 1) throw new Exception("unsupported GFVM version " + ver);
            int n = (int)br.ReadUInt32(), subs = (int)br.ReadUInt32();
            var pos = new Vector3[n]; var nrm = new Vector3[n]; var uv = new Vector2[n];
            for (int i = 0; i < n; i++) pos[i] = new Vector3(br.ReadSingle(), br.ReadSingle(), br.ReadSingle());
            for (int i = 0; i < n; i++) nrm[i] = new Vector3(br.ReadSingle(), br.ReadSingle(), br.ReadSingle());
            for (int i = 0; i < n; i++) uv[i] = new Vector2(br.ReadSingle(), br.ReadSingle());
            var mesh = new Mesh();
            if (n > 65000) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
            mesh.vertices = pos; mesh.normals = nrm; mesh.uv = uv;
            mesh.subMeshCount = subs;
            for (int s = 0; s < subs; s++)
            {
                int ln = br.ReadUInt16();
                subNames.Add(Encoding.UTF8.GetString(br.ReadBytes(ln)));
                int k = (int)br.ReadUInt32();
                var idx = new int[k];
                for (int i = 0; i < k; i++) idx[i] = (int)br.ReadUInt32();
                mesh.SetTriangles(idx, s);
            }
            mesh.RecalculateBounds();
            return mesh;
        }
    }

    // OBJ 约定（与 modkit/maps/gfmaps/meshio.py 一致）：文件里的 (x, y, z) 是 Unity 局部坐标 (-x, y, z)，三角形绕序反向。
    public static Mesh LoadObj(string path)
    {
        var verts = new List<Vector3>();
        var tris = new List<int>();
        foreach (var raw in File.ReadAllLines(path))
        {
            var p = raw.Split(new[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
            if (p.Length == 0) continue;
            if (p[0] == "v" && p.Length >= 4)
                verts.Add(new Vector3(-float.Parse(p[1], CultureInfo.InvariantCulture), float.Parse(p[2], CultureInfo.InvariantCulture), float.Parse(p[3], CultureInfo.InvariantCulture)));
            else if (p[0] == "f")
            {
                var idx = new List<int>();
                for (int k = 1; k < p.Length; k++)
                {
                    int i = int.Parse(p[k].Split('/')[0], CultureInfo.InvariantCulture);
                    idx.Add(i > 0 ? i - 1 : verts.Count + i);
                }
                for (int k = 1; k + 1 < idx.Count; k++) { tris.Add(idx[0]); tris.Add(idx[k + 1]); tris.Add(idx[k]); }
            }
        }
        if (verts.Count == 0 || tris.Count == 0) throw new Exception("no geometry in " + path);
        var mesh = new Mesh();
        if (verts.Count > 65000) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
        mesh.SetVertices(verts);
        mesh.SetTriangles(tris, 0);
        mesh.RecalculateNormals();
        mesh.RecalculateBounds();
        return mesh;
    }

    // ------------------------------------------------------------------ 构建
    static void Build(string jsonPath, string id, string outDir)
    {
        var root = (Dictionary<string, object>)MiniJson.Parse(File.ReadAllText(jsonPath, Encoding.UTF8));
        var boxes = ReadBoxes(root, false);
        var meshDescs = ReadMeshes(root);
        var visDescs = ReadVisuals(root);
        var matDescs = ReadMaterials(root);
        string mapDir = Path.GetDirectoryName(Path.GetFullPath(jsonPath));
        var areaList = new List<int>();
        var areasRaw = Get(root, "areas") as List<object>;
        if (areasRaw != null) foreach (var a in areasRaw) areaList.Add((int)(double)a);
        if (areaList.Count == 0) areaList.Add(1);
        var scene = Get(root, "scene") as Dictionary<string, object>;
        var colors = Get(scene, "colors") as Dictionary<string, object>;

        string gen = GenRoot + "/" + id;
        if (AssetDatabase.IsValidFolder(gen)) AssetDatabase.DeleteAsset(gen);
        if (!AssetDatabase.IsValidFolder(GenRoot)) AssetDatabase.CreateFolder("Assets", "GFMapGen");
        AssetDatabase.CreateFolder(GenRoot, id);
        AssetDatabase.CreateFolder(gen, "prefabs");
        AssetDatabase.CreateFolder(gen, "scene");
        AssetDatabase.CreateFolder(gen, "shared");

        // 共用的网格与材质（进 assets 包）
        var mesh = BuildCube();
        mesh.name = "gfmap_box";
        AssetDatabase.CreateAsset(mesh, gen + "/shared/gfmap_box.asset");
        var meshAssets = new Dictionary<string, Mesh>();
        foreach (var m in meshDescs)
        {
            if (meshAssets.ContainsKey(m.File)) continue;
            var mm = LoadObj(Path.Combine(mapDir, m.File));
            mm.name = "gfmap_mesh_" + meshAssets.Count;
            AssetDatabase.CreateAsset(mm, gen + "/shared/" + mm.name + ".asset");
            meshAssets[m.File] = mm;
        }
        var shader = Shader.Find("Lightweight Render Pipeline/M1/Scene");
        if (shader == null) throw new Exception("placeholder shader 'Lightweight Render Pipeline/M1/Scene' not found");
        var mats = new Dictionary<string, Material>();
        var defaults = new Dictionary<string, Color>
        {
            { "floor", new Color(0.36f, 0.42f, 0.34f, 1f) },
            { "wall", new Color(0.30f, 0.33f, 0.40f, 1f) },
            { "cover", new Color(0.80f, 0.48f, 0.22f, 1f) },
        };
        foreach (var kv in defaults)
        {
            var m = new Material(shader);
            var c = Col(Get(colors, kv.Key), kv.Value);
            m.SetColor("_BaseColor", c);
            m.SetColor("_Color", c);
            m.name = "gfmap_" + kv.Key;
            AssetDatabase.CreateAsset(m, gen + "/shared/gfmap_" + kv.Key + ".mat");
            mats[kv.Key] = m;
        }

        // 视觉：贴图 -> 材质（替身 shader，加载器换成游戏的同名 shader；贴图同时写进 _MainTex 与 _BaseMap）
        var texAssets = new Dictionary<string, Texture2D>();
        var visMats = new Dictionary<string, Material>();
        AssetDatabase.CreateFolder(gen, "tex");
        foreach (var kv in matDescs)
        {
            var md = kv.Value;
            var mat = new Material(shader);
            Texture2D tex = null;
            if (!string.IsNullOrEmpty(md.Texture))
            {
                if (!texAssets.TryGetValue(md.Texture, out tex))
                {
                    string src = Path.Combine(mapDir, md.Texture);
                    if (!File.Exists(src)) throw new Exception("texture not found: " + src);
                    string dst = gen + "/tex/" + kv.Key + Path.GetExtension(src).ToLowerInvariant();
                    File.Copy(src, Path.Combine(Path.GetDirectoryName(Application.dataPath), dst), true);
                    AssetDatabase.ImportAsset(dst, ImportAssetOptions.ForceSynchronousImport);
                    var ti = (TextureImporter)AssetImporter.GetAtPath(dst);
                    ti.textureType = TextureImporterType.Default;
                    ti.sRGBTexture = true;
                    ti.mipmapEnabled = true;
                    ti.maxTextureSize = 1024;
                    ti.textureCompression = TextureImporterCompression.Compressed;
                    ti.isReadable = false;
                    ti.SaveAndReimport();
                    tex = AssetDatabase.LoadAssetAtPath<Texture2D>(dst);
                    texAssets[md.Texture] = tex;
                }
                mat.SetTexture("_MainTex", tex);
                mat.SetTexture("_BaseMap", tex);
            }
            var c = md.HasColor ? md.Color : Color.white;
            mat.SetColor("_BaseColor", c);
            mat.SetColor("_Color", c);
            mat.name = "gfmap_vis_" + kv.Key;
            AssetDatabase.CreateAsset(mat, gen + "/shared/gfmap_vis_" + kv.Key + ".mat");
            visMats[kv.Key] = mat;
        }
        var visMeshes = new List<Mesh>();
        var visSubNames = new List<List<string>>();
        for (int vi = 0; vi < visDescs.Count; vi++)
        {
            List<string> names;
            var vm = LoadGfvm(Path.Combine(mapDir, visDescs[vi].File), out names);
            vm.name = "gfmap_vis_" + visDescs[vi].Name;
            AssetDatabase.CreateAsset(vm, gen + "/shared/" + vm.name + ".asset");
            visMeshes.Add(vm);
            visSubNames.Add(names);
        }

        // 预制体。资源地址（小写）与游戏里的 PrefabPath 一致：res/artmaprootprefab/<id>/area<N> 等
        var assetPaths = new List<string>();
        var addrs = new List<string>();
        var counts = new Dictionary<string, int>();
        var prefabRes = new List<string>();

        foreach (int area in areaList)
        {
            var go = new GameObject("Area" + area);
            go.layer = LayerDefault;
            int n = 0;
            foreach (var b in boxes)
            {
                if (b.Area != area || b.Mode != "BLOCK") continue;
                AddBox(go.transform, b, mesh, mats.ContainsKey(b.Kind) ? mats[b.Kind] : mats["wall"], b.Render, LayerDefault);
                n++;
            }
            foreach (var m in meshDescs)
            {
                if (m.Area != area || m.Mode != "BLOCK") continue;
 AddMesh(go.transform, m, meshAssets[m.File], mats.ContainsKey(m.Kind) ? mats[m.Kind] : mats["wall"], m.Render, LayerDefault);
                n++;
            }
            for (int vi = 0; vi < visDescs.Count; vi++)
            {
                if (visDescs[vi].Area != area) continue;
                var vgo = new GameObject(visDescs[vi].Name);
                vgo.layer = LayerDefault;
                vgo.isStatic = true;
                vgo.transform.SetParent(go.transform, false);
                vgo.AddComponent<MeshFilter>().sharedMesh = visMeshes[vi];
                var vr = vgo.AddComponent<MeshRenderer>();
                var arr = new Material[visSubNames[vi].Count];
                for (int k = 0; k < arr.Length; k++)
                {
                    Material mm;
                    if (!visMats.TryGetValue(visSubNames[vi][k], out mm)) throw new Exception("visual " + visDescs[vi].Name + " uses undefined material '" + visSubNames[vi][k] + "'");
                    arr[k] = mm;
                }
                vr.sharedMaterials = arr;
                vr.lightProbeUsage = UnityEngine.Rendering.LightProbeUsage.Off;
                vr.reflectionProbeUsage = UnityEngine.Rendering.ReflectionProbeUsage.BlendProbes;
                vr.shadowCastingMode = visDescs[vi].Shadows ? UnityEngine.Rendering.ShadowCastingMode.On : UnityEngine.Rendering.ShadowCastingMode.Off;
                vr.receiveShadows = true;
                vr.motionVectorGenerationMode = MotionVectorGenerationMode.Object;
            }
            string res = "Res/ArtMapRootPrefab/" + id + "/Area" + area;
            SavePrefab(go, gen, res, assetPaths, addrs);
            counts["Area" + area] = n;
            prefabRes.Add(res);
        }
        {
            var go = new GameObject("AirWall");
            go.layer = LayerAirWall;
            int n = 0;
            foreach (var b in boxes)
            {
                if (b.Mode != "AIRWALL") continue;
                AddBox(go.transform, b, mesh, null, false, LayerAirWall);
                n++;
            }
            foreach (var m in meshDescs)
            {
                if (m.Mode != "AIRWALL") continue;
                AddMesh(go.transform, m, meshAssets[m.File], null, false, LayerAirWall);
                n++;
            }
            string res = "Res/MapRootPrefab/" + id + "/AirWall/AirWall";
            SavePrefab(go, gen, res, assetPaths, addrs);
            counts["AirWall"] = n;
            prefabRes.Add(res);
        }
        {
            var go = new GameObject("EffectRoot");
            string res = "Res/SceneEffects/" + id + "/EffectRoot";
            SavePrefab(go, gen, res, assetPaths, addrs);
            counts["EffectRoot"] = 0;
            prefabRes.Add(res);
        }

        // 场景
        string scenePath = gen + "/scene/" + id + ".unity";
        BuildScene(scenePath, id, areaList, scene);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        // 打包：场景包只放场景；预制体及其依赖放资源包；替身 shader 单独成包、打完丢弃（mod 包里只留对 shader 名字的引用）
        var shaderPaths = new List<string>();
        foreach (var guid in AssetDatabase.FindAssets("t:Shader", new[] { PlaceholderDir }))
            shaderPaths.Add(AssetDatabase.GUIDToAssetPath(guid));
        // 包名必须每张地图不同：Unity 用包名派生包内文件名（CAB-…），两个同名的包不能同时加载——
        // 两张 mod 地图连着进时，后一张的资源包会被拒绝（"another AssetBundle with the same files is already loaded"）。
        // 构建时用带地图号的名字，产出后再改回固定的文件名（包内文件名已定，改外部文件名不影响）。
        string sceneBundle = "gfmap_" + id + "_scene.bundle", assetsBundle = "gfmap_" + id + "_assets.bundle";
        var builds = new List<AssetBundleBuild>
        {
            new AssetBundleBuild { assetBundleName = sceneBundle, assetNames = new[] { scenePath } },
            new AssetBundleBuild { assetBundleName = assetsBundle, assetNames = assetPaths.ToArray(), addressableNames = addrs.ToArray() },
        };
        if (shaderPaths.Count > 0)
            builds.Add(new AssetBundleBuild { assetBundleName = PlaceholderBundle, assetNames = shaderPaths.ToArray() });

        Directory.CreateDirectory(outDir);
        string tmp = Path.Combine(outDir, "_gfmod_tmp");
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        Directory.CreateDirectory(tmp);
        var manifest = BuildPipeline.BuildAssetBundles(tmp, builds.ToArray(), BuildAssetBundleOptions.ChunkBasedCompression, BuildTarget.StandaloneWindows64);
        if (manifest == null) throw new Exception("BuildAssetBundles returned null");
        foreach (var pair in new[] { new[] { sceneBundle, "scene.bundle" }, new[] { assetsBundle, "assets.bundle" } })
        {
            string built = Path.Combine(tmp, pair[0]), dest = Path.Combine(outDir, pair[1]);
            if (!File.Exists(built)) throw new Exception("bundle not produced: " + built);
            if (File.Exists(dest)) File.Delete(dest);
            File.Move(built, dest);
        }
        Directory.Delete(tmp, true);

        var sb = new StringBuilder();
        sb.Append("{\n  \"id\": ").Append(id).Append(",\n  \"scene\": \"").Append(id).Append("\",\n  \"unityVersion\": \"").Append(Application.unityVersion).Append("\",\n  \"prefabs\": [");
        for (int i = 0; i < prefabRes.Count; i++) sb.Append(i > 0 ? ", " : "").Append('"').Append(prefabRes[i]).Append('"');
        sb.Append("],\n  \"colliders\": {");
        bool first = true;
        foreach (var kv in counts) { sb.Append(first ? "" : ", ").Append('"').Append(kv.Key).Append("\": ").Append(kv.Value); first = false; }
        int vt = 0, vv = 0, vs2 = 0;
        for (int vi = 0; vi < visMeshes.Count; vi++) { vt += visMeshes[vi].triangles.Length / 3; vv += visMeshes[vi].vertexCount; vs2 += visMeshes[vi].subMeshCount; }
        sb.Append("},\n  \"visuals\": {\"renderers\": ").Append(visMeshes.Count).Append(", \"triangles\": ").Append(vt).Append(", \"vertices\": ").Append(vv)
          .Append(", \"submeshes\": ").Append(vs2).Append(", \"materials\": ").Append(visMats.Count).Append(", \"textures\": ").Append(texAssets.Count).Append("}\n}\n");
        File.WriteAllText(Path.Combine(outDir, "map_client.json"), sb.ToString(), new UTF8Encoding(false));
        Debug.Log("GFModMapGen wrote bundles to " + outDir);
    }

    static void SavePrefab(GameObject go, string gen, string res, List<string> assetPaths, List<string> addrs)
    {
        string addr = res.ToLowerInvariant();
        string path = gen + "/prefabs/" + addr + ".prefab";
        string dir = Path.GetDirectoryName(path);
        Directory.CreateDirectory(dir);
        PrefabUtility.SaveAsPrefabAsset(go, path);
        UnityEngine.Object.DestroyImmediate(go);
        assetPaths.Add(path);
        addrs.Add(addr);
    }

    static void AddBox(Transform parent, BoxDesc b, Mesh mesh, Material mat, bool visible, int layer)
    {
        var go = new GameObject(b.Name);
        go.layer = layer;
        go.transform.SetParent(parent, false);
        go.transform.localPosition = b.Center;
        go.transform.localRotation = Quaternion.Euler(b.Rotation);
        go.transform.localScale = b.Size;
        if (visible)
        {
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var mr = go.AddComponent<MeshRenderer>();
            mr.sharedMaterial = mat;
            // 与原版美术预制体里的 MeshRenderer 一致（1330 个里 1253 个光照探针 Off、其余 Blend；投影 / 接收阴影 / 反射探针 Blend 为默认）
            mr.lightProbeUsage = UnityEngine.Rendering.LightProbeUsage.Off;
            mr.reflectionProbeUsage = UnityEngine.Rendering.ReflectionProbeUsage.BlendProbes;
            mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.On;
            mr.receiveShadows = true;
            mr.motionVectorGenerationMode = MotionVectorGenerationMode.Object;
        }
        var col = go.AddComponent<BoxCollider>();
        col.size = Vector3.one;
        col.center = Vector3.zero;
    }

    static void AddMesh(Transform parent, MeshDesc m, Mesh mesh, Material mat, bool visible, int layer)
    {
        var go = new GameObject(m.Name);
        go.layer = layer;
        go.transform.SetParent(parent, false);
        go.transform.localPosition = m.Position;
        go.transform.localRotation = Quaternion.Euler(m.Rotation);
        go.transform.localScale = m.Scale;
        if (visible)
        {
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var mr = go.AddComponent<MeshRenderer>();
            mr.sharedMaterial = mat;
            mr.lightProbeUsage = UnityEngine.Rendering.LightProbeUsage.Off;
            mr.reflectionProbeUsage = UnityEngine.Rendering.ReflectionProbeUsage.BlendProbes;
            mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.On;
            mr.receiveShadows = true;
            mr.motionVectorGenerationMode = MotionVectorGenerationMode.Object;
        }
        go.AddComponent<MeshCollider>().sharedMesh = mesh;
    }

    static void BuildScene(string scenePath, string id, List<int> areas, Dictionary<string, object> cfg)
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

        // 节点布局与原版 1230111 一致：MapRoot/{Area1, Area99, AirWall}、EffectRoot、RealtimeLights
        var mapRoot = new GameObject("MapRoot");
        foreach (int area in areas)
            AddPrefabNode(mapRoot.transform, "Area" + area, "Res/ArtMapRootPrefab/" + id + "/Area" + area, area, LayerDefault);
        AddPrefabNode(mapRoot.transform, "AirWall", "Res/MapRootPrefab/" + id + "/AirWall/AirWall", -1, LayerAirWall);
        AddPrefabNode(null, "EffectRoot", "Res/SceneEffects/" + id + "/EffectRoot", -1, LayerDefault);

        // 光：不烘焙也看得清。方向光的朝向、颜色取自原版小场景；环境光用三色（Trilight），数值取自原版
        var lightGo = new GameObject("RealtimeLights");
        lightGo.transform.rotation = new Quaternion(0.28226161f, 0.49391329f, -0.47299850f, 0.67279300f);
        var light = lightGo.AddComponent<Light>();
        light.type = LightType.Directional;
        light.color = Col(Get(cfg, "light_color"), new Color(0.98039216f, 0.74612445f, 0.71764708f, 1f));
        light.intensity = Get(cfg, "light_intensity") != null ? F(Get(cfg, "light_intensity")) : 1f;
        light.shadows = LightShadows.Hard;                       // 阴影设置照原版 1230111 的 RealtimeLights
        light.shadowStrength = 0.5f;
        light.shadowResolution = UnityEngine.Rendering.LightShadowResolution.High;
        light.shadowBias = 0.13f;
        light.shadowNormalBias = 0f;
        light.shadowNearPlane = 0.1f;
        light.lightmapBakeType = LightmapBakeType.Realtime;

        RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Trilight;
        RenderSettings.ambientSkyColor = Col(Get(cfg, "ambient_sky"), new Color(0.77254903f, 0.92549020f, 0.98039216f, 1f));
        RenderSettings.ambientEquatorColor = Col(Get(cfg, "ambient_equator"), new Color(0.67450982f, 0.61568630f, 0.75294119f, 1f));
        RenderSettings.ambientGroundColor = Col(Get(cfg, "ambient_ground"), new Color(0.12156863f, 0.03921569f, 0.14117648f, 1f));
        RenderSettings.ambientIntensity = Get(cfg, "ambient_intensity") != null ? F(Get(cfg, "ambient_intensity")) : 4.26f;
        RenderSettings.fog = true;
        RenderSettings.fogMode = FogMode.Linear;
        RenderSettings.fogColor = Col(Get(cfg, "fog_color"), new Color(0.50196081f, 0.38823533f, 0.41960788f, 1f));
        RenderSettings.fogStartDistance = Get(cfg, "fog_start") != null ? F(Get(cfg, "fog_start")) : 20f;
        RenderSettings.fogEndDistance = Get(cfg, "fog_end") != null ? F(Get(cfg, "fog_end")) : 150f;
        RenderSettings.skybox = null;
        // 原版：默认反射 = Custom（不挂 cubemap）、分辨率 256；没有天空盒时 Skybox 模式要现算一张
        RenderSettings.defaultReflectionMode = UnityEngine.Rendering.DefaultReflectionMode.Custom;
        RenderSettings.defaultReflectionResolution = 256;
        RenderSettings.haloStrength = 0.13f;
        RenderSettings.flareFadeSpeed = 1.93f;
        RenderSettings.subtractiveShadowColor = new Color(0.41981131f, 0.47843137f, 0.62745100f, 1f);
        ConfigureGI();

        if (!EditorSceneManager.SaveScene(scene, scenePath)) throw new Exception("SaveScene failed: " + scenePath);
    }

    // 关掉 GI 的运行时部分：没有烘焙光照贴图，也不需要实时 GI（Enlighten）。
    // 原版 1230111：EnvironmentLightingMode=1、UseShadowmask=false；1210303（带光照贴图）：实时 GI 关、烘焙开。
    // 我们没有烘焙数据，两者都关；LightmapSettings 里没有 Lightmaps、LightProbes，也不带 OcclusionCullingData。
    static void ConfigureGI()
    {
        Lightmapping.realtimeGI = false;
        Lightmapping.bakedGI = false;
        try
        {
            var m = typeof(LightmapEditorSettings).GetMethod("GetLightmapSettings", BindingFlags.Static | BindingFlags.NonPublic);
            var obj = m != null ? m.Invoke(null, null) as UnityEngine.Object : null;
            if (obj == null) { Debug.LogWarning("GetLightmapSettings not available; only public GI switches applied"); return; }
            var so = new SerializedObject(obj);
            so.FindProperty("m_GISettings.m_EnableRealtimeLightmaps").boolValue = false;
            so.FindProperty("m_GISettings.m_EnableBakedLightmaps").boolValue = false;
            so.FindProperty("m_GISettings.m_EnvironmentLightingMode").intValue = 1;
            var shadowmask = so.FindProperty("m_UseShadowmask");
            if (shadowmask != null) shadowmask.boolValue = false;
            so.ApplyModifiedProperties();
        }
        catch (Exception e)
        {
            Debug.LogWarning("ConfigureGI: " + e.Message);
        }
    }

    static void AddPrefabNode(Transform parent, string name, string prefabPath, int areaId, int layer)
    {
        var go = new GameObject(name);
        go.layer = layer;
        if (parent != null) go.transform.SetParent(parent, false);
        var c = go.AddComponent<ScenePrefabComponent>();
        c.PrefabPath = prefabPath;
        c.AreaID = areaId;
    }

    // 24 顶点、单位立方体（每面独立法线 / UV）
    static Mesh BuildCube()
    {
        Vector3[] n = { Vector3.forward, Vector3.back, Vector3.up, Vector3.down, Vector3.right, Vector3.left };
        var v = new Vector3[24]; var nm = new Vector3[24]; var uv = new Vector2[24]; var tr = new int[36];
        for (int f = 0; f < 6; f++)
        {
            Vector3 a = n[f];
            Vector3 u = Mathf.Abs(a.y) > 0.5f ? Vector3.right : Vector3.up;
            Vector3 w = Vector3.Cross(a, u);
            Vector3 c = a * 0.5f;
            v[f * 4 + 0] = c - u * 0.5f - w * 0.5f; v[f * 4 + 1] = c + u * 0.5f - w * 0.5f;
            v[f * 4 + 2] = c + u * 0.5f + w * 0.5f; v[f * 4 + 3] = c - u * 0.5f + w * 0.5f;
            for (int k = 0; k < 4; k++) nm[f * 4 + k] = a;
            uv[f * 4 + 0] = new Vector2(0, 0); uv[f * 4 + 1] = new Vector2(1, 0); uv[f * 4 + 2] = new Vector2(1, 1); uv[f * 4 + 3] = new Vector2(0, 1);
            // 绕序按法线方向：三角形 (0,1,2) 的法线要与 a 同向
            Vector3 cr = Vector3.Cross(v[f * 4 + 1] - v[f * 4 + 0], v[f * 4 + 2] - v[f * 4 + 0]);
            bool flip = Vector3.Dot(cr, a) < 0;
            int[] idx = flip ? new[] { 0, 2, 1, 0, 3, 2 } : new[] { 0, 1, 2, 0, 2, 3 };
            for (int k = 0; k < 6; k++) tr[f * 6 + k] = f * 4 + idx[k];
        }
        var m = new Mesh { vertices = v, normals = nm, uv = uv, triangles = tr };
        m.RecalculateBounds();
        return m;
    }
}

// 够用的 JSON 解析：对象 -> Dictionary<string, object>，数组 -> List<object>，数字 -> double，其余 string / bool / null
public static class MiniJson
{
    public static object Parse(string s)
    {
        int i = 0;
        var v = Value(s, ref i);
        Ws(s, ref i);
        if (i != s.Length) throw new Exception("trailing characters in JSON at " + i);
        return v;
    }

    static void Ws(string s, ref int i) { while (i < s.Length && char.IsWhiteSpace(s[i])) i++; }

    static object Value(string s, ref int i)
    {
        Ws(s, ref i);
        if (i >= s.Length) throw new Exception("unexpected end of JSON");
        char c = s[i];
        if (c == '{')
        {
            var d = new Dictionary<string, object>();
            i++; Ws(s, ref i);
            if (s[i] == '}') { i++; return d; }
            while (true)
            {
                Ws(s, ref i);
                string k = Str(s, ref i);
                Ws(s, ref i);
                if (s[i++] != ':') throw new Exception("':' expected at " + i);
                d[k] = Value(s, ref i);
                Ws(s, ref i);
                char e = s[i++];
                if (e == '}') return d;
                if (e != ',') throw new Exception("',' or '}' expected at " + i);
            }
        }
        if (c == '[')
        {
            var l = new List<object>();
            i++; Ws(s, ref i);
            if (s[i] == ']') { i++; return l; }
            while (true)
            {
                l.Add(Value(s, ref i));
                Ws(s, ref i);
                char e = s[i++];
                if (e == ']') return l;
                if (e != ',') throw new Exception("',' or ']' expected at " + i);
            }
        }
        if (c == '"') return Str(s, ref i);
        if (string.CompareOrdinal(s, i, "true", 0, 4) == 0) { i += 4; return true; }
        if (string.CompareOrdinal(s, i, "false", 0, 5) == 0) { i += 5; return false; }
        if (string.CompareOrdinal(s, i, "null", 0, 4) == 0) { i += 4; return null; }
        int st = i;
        while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
        if (st == i) throw new Exception("unexpected character '" + c + "' at " + i);
        return double.Parse(s.Substring(st, i - st), CultureInfo.InvariantCulture);
    }

    static string Str(string s, ref int i)
    {
        if (s[i] != '"') throw new Exception("string expected at " + i);
        i++;
        var sb = new StringBuilder();
        while (true)
        {
            char c = s[i++];
            if (c == '"') return sb.ToString();
            if (c != '\\') { sb.Append(c); continue; }
            char e = s[i++];
            switch (e)
            {
                case 'n': sb.Append('\n'); break;
                case 't': sb.Append('\t'); break;
                case 'r': sb.Append('\r'); break;
                case 'b': sb.Append('\b'); break;
                case 'f': sb.Append('\f'); break;
                case 'u': sb.Append((char)Convert.ToInt32(s.Substring(i, 4), 16)); i += 4; break;
                default: sb.Append(e); break;
            }
        }
    }
}
