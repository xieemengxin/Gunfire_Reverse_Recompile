using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

// 从 Unity 场景导出 gfmod 地图描述：场景里的碰撞体 -> map.json + meshes/*.obj
//   BoxCollider            -> boxes（中心 / 尺寸 / 旋转取世界值）
//   MeshCollider           -> meshes（网格写成 OBJ，位姿 / 缩放取世界值）；凸包 MeshCollider 同样按三角网格导出
//   SphereCollider / CapsuleCollider -> meshes（用 Unity 内置球 / 胶囊网格按世界缩放近似，导出成 OBJ）
//   层 24 -> AIRWALL（空气墙，不画），其它层 -> BLOCK；触发器（isTrigger）忽略
//   区域：沿父节点往上找名为 Area<N> 的节点（取 N），找不到为 1
//   名字含 floor / cover 的碰撞体分别标 kind=floor / cover（只影响生成的占位外观的颜色），其余 wall
// 菜单：GFMod/Export Map From Open Scene；批处理：
//   Unity.exe -batchmode -nographics -quit -projectPath <GFModAssets> -executeMethod GFModMapExport.Run
//       -gfmodScene <Assets 内的 .unity 路径，缺省用当前打开的场景> -gfmodOut <输出目录> [-gfmodLike <原版地图号>] [-gfmodName <显示名>] -logFile <日志>
// OBJ 约定与 modkit/maps/gfmaps/meshio.py 一致（X 取反、绕序反向），写出的文件交给 GFModMapGen / gfmaps 读回得到同样的几何。
public static class GFModMapExport
{
    const int LayerAirWall = 24;

    static string Arg(string name)
    {
        var a = Environment.GetCommandLineArgs();
        for (int i = 0; i < a.Length - 1; i++) if (a[i] == name) return a[i + 1];
        return null;
    }

    [MenuItem("GFMod/Export Map From Open Scene")]
    public static void ExportMenu()
    {
        string dir = EditorUtility.SaveFolderPanel("导出地图描述到目录", "", "");
        if (string.IsNullOrEmpty(dir)) return;
        Export(dir, "1230111", "MyMap");
        EditorUtility.RevealInFinder(dir);
    }

    public static void Run()
    {
        try
        {
            string scene = Arg("-gfmodScene"), outDir = Arg("-gfmodOut");
            if (string.IsNullOrEmpty(outDir)) throw new Exception("missing -gfmodOut");
            if (!string.IsNullOrEmpty(scene)) EditorSceneManager.OpenScene(scene, OpenSceneMode.Single);
            Export(outDir, Arg("-gfmodLike") ?? "1230111", Arg("-gfmodName") ?? "MyMap");
            Debug.Log("GFModMapExport OK");
        }
        catch (Exception e)
        {
            Debug.LogError("GFModMapExport FAILED: " + e);
            EditorApplication.Exit(1);
        }
    }

    // 自测：用代码搭一个带各类碰撞体的场景再导出（批处理：-executeMethod GFModMapExport.SelfTest -gfmodOut <目录>）。
    // 期望：Area1 下 1 个地面盒子（位置带父节点偏移 + 缩放）、1 个斜坡网格（来自 -gfmodObj 指定的 OBJ，旋转 90°、缩放 2）、1 个球、1 个胶囊（Y 方向）、
    // 1 个空气墙盒子（层 24）、1 个触发器（忽略）。
    public static void SelfTest()
    {
        try
        {
            string outDir = Arg("-gfmodOut"), obj = Arg("-gfmodObj");
            if (string.IsNullOrEmpty(outDir) || string.IsNullOrEmpty(obj)) throw new Exception("missing -gfmodOut / -gfmodObj");
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var area = new GameObject("Area1");
            area.transform.position = new Vector3(10, 0, 0);
            var floor = new GameObject("floor_main"); floor.transform.SetParent(area.transform, false);
            floor.transform.localPosition = new Vector3(0, -0.5f, 0); floor.transform.localScale = new Vector3(2, 1, 2);
            var bc = floor.AddComponent<BoxCollider>(); bc.size = new Vector3(10, 1, 10);
            var ramp = new GameObject("ramp"); ramp.transform.SetParent(area.transform, false);
            ramp.transform.localPosition = new Vector3(1, 0, 2); ramp.transform.localRotation = Quaternion.Euler(0, 90, 0); ramp.transform.localScale = Vector3.one * 2f;
            var mesh = GFModMapGen.LoadObj(obj); mesh.name = "ramp_mesh";
            ramp.AddComponent<MeshCollider>().sharedMesh = mesh;
            var sph = new GameObject("ball"); sph.transform.SetParent(area.transform, false); sph.transform.localPosition = new Vector3(0, 1, 5);
            sph.AddComponent<SphereCollider>().radius = 1.5f;
            var cap = new GameObject("pillar"); cap.transform.SetParent(area.transform, false); cap.transform.localPosition = new Vector3(3, 2, 5);
            var cc = cap.AddComponent<CapsuleCollider>(); cc.radius = 0.5f; cc.height = 4f; cc.direction = 1;
            var air = new GameObject("airwall"); air.layer = 24; air.transform.position = new Vector3(0, 3, 0);
            air.AddComponent<BoxCollider>().size = new Vector3(1, 6, 20);
            var trig = new GameObject("trigger"); trig.AddComponent<BoxCollider>().isTrigger = true;
            Export(outDir, "1230111", "SelfTest");
            Debug.Log("GFModMapExport SelfTest OK");
        }
        catch (Exception e)
        {
            Debug.LogError("GFModMapExport SelfTest FAILED: " + e);
            EditorApplication.Exit(1);
        }
    }

    static string Num(float f) { return f.ToString("0.#######", CultureInfo.InvariantCulture); }
    static string V3s(Vector3 v) { return "[" + Num(v.x) + ", " + Num(v.y) + ", " + Num(v.z) + "]"; }

    static int AreaOf(Transform t)
    {
        for (var p = t; p != null; p = p.parent)
        {
            if (p.name.StartsWith("Area") && p.name.Length > 4)
            {
                int n;
                if (int.TryParse(p.name.Substring(4), out n) && n > 0) return n;
            }
        }
        return 1;
    }

    static string KindOf(string name)
    {
        var l = name.ToLowerInvariant();
        return l.Contains("floor") ? "floor" : l.Contains("cover") ? "cover" : "wall";
    }

    static string Esc(string s) { return s.Replace("\\", "\\\\").Replace("\"", "\\\""); }

    static string SafeName(string s)
    {
        var sb = new StringBuilder();
        foreach (char c in s) sb.Append(char.IsLetterOrDigit(c) || c == '_' || c == '-' ? c : '_');
        return sb.ToString();
    }

    public static void WriteObj(string path, Mesh mesh)
    {
        var sb = new StringBuilder();
        sb.Append("o ").Append(SafeName(mesh.name)).Append('\n');
        foreach (var v in mesh.vertices)
            sb.Append("v ").Append(Num(-v.x)).Append(' ').Append(Num(v.y)).Append(' ').Append(Num(v.z)).Append('\n');
        for (int s = 0; s < mesh.subMeshCount; s++)
        {
            var t = mesh.GetTriangles(s);
            for (int i = 0; i + 2 < t.Length; i += 3)
                sb.Append("f ").Append(t[i] + 1).Append(' ').Append(t[i + 2] + 1).Append(' ').Append(t[i + 1] + 1).Append('\n');
        }
        File.WriteAllText(path, sb.ToString(), new UTF8Encoding(false));
    }

    class Item
    {
        public string Json;
    }

    public static void Export(string outDir, string like, string displayName)
    {
        Physics.SyncTransforms();
        Directory.CreateDirectory(outDir);
        string meshDir = Path.Combine(outDir, "meshes");
        Directory.CreateDirectory(meshDir);
        var boxes = new List<string>();
        var meshes = new List<string>();
        var areas = new SortedDictionary<int, bool>();
        var written = new Dictionary<Mesh, string>();
        Bounds all = new Bounds();
        bool haveBounds = false;
        int skipped = 0;
        foreach (var col in UnityEngine.Object.FindObjectsOfType<Collider>())
        {
            if (col.isTrigger || !col.gameObject.activeInHierarchy || !col.enabled) { skipped++; continue; }
            var tr = col.transform;
            int area = AreaOf(tr);
            string mode = col.gameObject.layer == LayerAirWall ? "AIRWALL" : "BLOCK";
            string name = col.gameObject.name;
            string kind = KindOf(name);
            areas[area] = true;
            if (!haveBounds) { all = col.bounds; haveBounds = true; } else all.Encapsulate(col.bounds);
            var ls = tr.lossyScale;
            if (col is BoxCollider)
            {
                var b = (BoxCollider)col;
                var size = Vector3.Scale(b.size, new Vector3(Mathf.Abs(ls.x), Mathf.Abs(ls.y), Mathf.Abs(ls.z)));
                boxes.Add("    {\"name\": \"" + Esc(name) + "\", \"area\": " + area + ", \"kind\": \"" + kind + "\", \"mode\": \"" + mode +
                          "\", \"center\": " + V3s(tr.TransformPoint(b.center)) + ", \"size\": " + V3s(size) +
                          ", \"rotation\": " + V3s(tr.eulerAngles) + "}");
                continue;
            }
            Mesh mesh = null; Vector3 pos = tr.position, scale = new Vector3(Mathf.Abs(ls.x), Mathf.Abs(ls.y), Mathf.Abs(ls.z));
            string objName = null;
            if (col is MeshCollider)
            {
                mesh = ((MeshCollider)col).sharedMesh;
                if (mesh == null) { Debug.LogWarning("MeshCollider without mesh skipped: " + name); skipped++; continue; }
            }
            else if (col is SphereCollider)
            {
                var sc = (SphereCollider)col;
                mesh = Resources.GetBuiltinResource<Mesh>("Sphere.fbx");
                float d = 2f * sc.radius * Mathf.Max(scale.x, scale.y, scale.z);
                pos = tr.TransformPoint(sc.center); scale = Vector3.one * (d / mesh.bounds.size.x); objName = "builtin_sphere";      // 内置网格的尺寸按实际包围盒归一
            }
            else if (col is CapsuleCollider)
            {
                var cc = (CapsuleCollider)col;
                mesh = Resources.GetBuiltinResource<Mesh>("Capsule.fbx");     // 沿 Y；尺寸按包围盒归一
                float rs = Mathf.Max(scale.x, scale.z) * 2f * cc.radius;
                float h = Mathf.Max(cc.height * scale.y, rs);
                var axisRot = tr.rotation * (cc.direction == 0 ? Quaternion.Euler(0, 0, 90) : cc.direction == 2 ? Quaternion.Euler(90, 0, 0) : Quaternion.identity);
                pos = tr.TransformPoint(cc.center); scale = new Vector3(rs / mesh.bounds.size.x, h / mesh.bounds.size.y, rs / mesh.bounds.size.x); objName = "builtin_capsule";
                meshes.Add(MeshEntry(name, area, kind, mode, ObjFor(meshDir, written, mesh, objName), pos, axisRot.eulerAngles, scale));
                continue;
            }
            else { Debug.LogWarning("Unsupported collider skipped: " + col.GetType().Name + " on " + name); skipped++; continue; }
            meshes.Add(MeshEntry(name, area, kind, mode, ObjFor(meshDir, written, mesh, objName), pos, tr.eulerAngles, scale));
        }
        areas[99] = true;
        var sb = new StringBuilder();
        sb.Append("{\n  \"format\": 1,\n  \"name\": \"").Append(Esc(displayName)).Append("\",\n  \"like\": ").Append(like).Append(",\n  \"areas\": [");
        bool first = true;
        foreach (var a in areas.Keys) { sb.Append(first ? "" : ", ").Append(a); first = false; }
        sb.Append("],\n  \"nav\": {\"mode\": \"bake\"");
        if (haveBounds)
        {
            var mn = all.min - Vector3.one; var mx = all.max + Vector3.one;
            sb.Append(", \"areas\": {\"99\": [").Append(Num(mn.x)).Append(", ").Append(Num(mn.y)).Append(", ").Append(Num(mn.z)).Append(", ")
              .Append(Num(mx.x)).Append(", ").Append(Num(mx.y)).Append(", ").Append(Num(mx.z)).Append("]}");
        }
        sb.Append("},\n  \"boxes\": [\n").Append(string.Join(",\n", boxes.ToArray())).Append("\n  ],\n  \"meshes\": [\n")
          .Append(string.Join(",\n", meshes.ToArray())).Append("\n  ],\n  \"scene\": {}\n}\n");
        File.WriteAllText(Path.Combine(outDir, "map.json"), sb.ToString(), new UTF8Encoding(false));
        Debug.Log("GFModMapExport wrote " + boxes.Count + " boxes, " + meshes.Count + " meshes (skipped " + skipped + " colliders) to " + outDir);
    }

    static string ObjFor(string meshDir, Dictionary<Mesh, string> written, Mesh mesh, string baseName)
    {
        string rel;
        if (written.TryGetValue(mesh, out rel)) return rel;
        string name = SafeName(baseName ?? (mesh.name.Length > 0 ? mesh.name : "mesh")) + (baseName != null ? "" : "_" + written.Count);
        rel = "meshes/" + name + ".obj";
        string full = Path.Combine(meshDir, name + ".obj");
        var copy = mesh;
        WriteObj(full, copy);
        written[mesh] = rel;
        return rel;
    }

    static string MeshEntry(string name, int area, string kind, string mode, string file, Vector3 pos, Vector3 rot, Vector3 scale)
    {
        return "    {\"name\": \"" + Esc(name) + "\", \"file\": \"" + file + "\", \"area\": " + area + ", \"kind\": \"" + kind + "\", \"mode\": \"" + mode +
               "\", \"position\": " + V3s(pos) + ", \"rotation\": " + V3s(rot) + ", \"scale\": " + V3s(scale) + "}";
    }
}
