using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;

// Usage: -executeMethod GFModBuild.BuildFromCommandLine -gfmodSrc <dir under Assets> -gfmodOut <abs dir> -gfmodName <bundle name>
public static class GFModBuild
{
    // Placeholder shaders are built into this separate bundle (written to a temp dir and discarded)
    // so the mod bundle references them externally instead of embedding copies.
    const string PlaceholderBundle = "gf_placeholder_shaders";
    const string PlaceholderDir = "Assets/Shaders/Placeholders";

    static string Arg(string name)
    {
        var a = Environment.GetCommandLineArgs();
        for (int i = 0; i < a.Length - 1; i++) if (a[i] == name) return a[i + 1];
        return null;
    }

    public static void BuildFromCommandLine()
    {
        try
        {
            string src = Arg("-gfmodSrc"), outDir = Arg("-gfmodOut"), name = Arg("-gfmodName");
            if (string.IsNullOrEmpty(src) || string.IsNullOrEmpty(outDir) || string.IsNullOrEmpty(name))
                throw new Exception("missing -gfmodSrc / -gfmodOut / -gfmodName");
            Build(src.Trim('/'), outDir, name);
            Debug.Log("GFModBuild OK");
        }
        catch (Exception e)
        {
            Debug.LogError("GFModBuild FAILED: " + e);
            EditorApplication.Exit(1);
        }
    }

    public static void Build(string src, string outDir, string name)
    {
        string srcPath = "Assets/" + src;
        if (!AssetDatabase.IsValidFolder(srcPath)) throw new Exception("source folder not found: " + srcPath);
        AssetDatabase.Refresh();

        var paths = new List<string>();
        foreach (var guid in AssetDatabase.FindAssets("", new[] { srcPath }))
        {
            var p = AssetDatabase.GUIDToAssetPath(guid);
            if (AssetDatabase.IsValidFolder(p) || p.EndsWith(".cs")) continue;
            if (p.Substring(srcPath.Length + 1).StartsWith("Source/")) continue;   // Source/ 是生成素材的输入，不进包
            paths.Add(p);
        }
        paths.Sort(StringComparer.Ordinal);
        if (paths.Count == 0) throw new Exception("no assets under " + srcPath);

        var addrs = new List<string>();
        var seen = new Dictionary<string, string>();
        foreach (var p in paths)
        {
            string rel = p.Substring(srcPath.Length + 1);
            string addr = rel.Substring(0, rel.Length - Path.GetExtension(rel).Length);
            if (seen.ContainsKey(addr)) throw new Exception("duplicate address '" + addr + "': " + seen[addr] + " and " + p);
            seen[addr] = p;
            addrs.Add(addr);
        }

        var shaderPaths = new List<string>();
        foreach (var guid in AssetDatabase.FindAssets("t:Shader", new[] { PlaceholderDir }))
            shaderPaths.Add(AssetDatabase.GUIDToAssetPath(guid));

        var builds = new List<AssetBundleBuild>
        {
            new AssetBundleBuild { assetBundleName = name, assetNames = paths.ToArray(), addressableNames = addrs.ToArray() }
        };
        if (shaderPaths.Count > 0)
            builds.Add(new AssetBundleBuild { assetBundleName = PlaceholderBundle, assetNames = shaderPaths.ToArray() });

        string tmp = Path.Combine(outDir, "_gfmod_tmp");
        if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
        Directory.CreateDirectory(tmp);
        var manifest = BuildPipeline.BuildAssetBundles(tmp, builds.ToArray(),
            BuildAssetBundleOptions.ChunkBasedCompression, BuildTarget.StandaloneWindows64);
        if (manifest == null) throw new Exception("BuildAssetBundles returned null");

        string built = Path.Combine(tmp, name);
        if (!File.Exists(built)) throw new Exception("bundle not produced: " + built);
        string dest = Path.Combine(outDir, name);
        if (File.Exists(dest)) File.Delete(dest);
        File.Move(built, dest);
        // placeholder bundle and Unity's manifests are intentionally discarded
        Directory.Delete(tmp, true);

        WriteJson(Path.Combine(outDir, name + ".json"), name, paths, addrs);
        Debug.Log("GFModBuild wrote " + dest);
    }

    static string Esc(string s)
    {
        var sb = new StringBuilder();
        foreach (var c in s)
        {
            if (c == '"' || c == '\\') sb.Append('\\').Append(c);
            else if (c < 0x20) sb.AppendFormat("\\u{0:x4}", (int)c);
            else sb.Append(c);
        }
        return sb.ToString();
    }

    static void WriteJson(string file, string name, List<string> paths, List<string> addrs)
    {
        var sb = new StringBuilder();
        sb.Append("{\n  \"bundle\": \"").Append(Esc(name)).Append("\",\n");
        sb.Append("  \"unityVersion\": \"").Append(Application.unityVersion).Append("\",\n");
        sb.Append("  \"target\": \"StandaloneWindows64\",\n  \"assets\": [\n");
        for (int i = 0; i < paths.Count; i++)
        {
            var type = AssetDatabase.GetMainAssetTypeAtPath(paths[i]);
            sb.Append("    {\"address\": \"").Append(Esc(addrs[i])).Append("\", \"type\": \"")
              .Append(paths[i].EndsWith(".prefab") ? "Prefab" : (type != null ? type.Name : "Unknown")).Append("\", \"source\": \"").Append(Esc(paths[i])).Append("\"");
            if (type == typeof(GameObject))
            {
                var go = AssetDatabase.LoadAssetAtPath<GameObject>(paths[i]);
                var mats = new List<string>(); var shaders = new List<string>();
                foreach (var r in go.GetComponentsInChildren<Renderer>(true))
                    foreach (var m in r.sharedMaterials)
                    {
                        if (m == null) continue;
                        if (!mats.Contains(m.name)) mats.Add(m.name);
                        if (m.shader != null && !shaders.Contains(m.shader.name)) shaders.Add(m.shader.name);
                    }
                sb.Append(", \"materials\": ").Append(Arr(mats)).Append(", \"shaders\": ").Append(Arr(shaders));
                var scripts = new List<string>();
                foreach (var mb in go.GetComponentsInChildren<MonoBehaviour>(true))
                    if (mb != null && !scripts.Contains(mb.GetType().Name)) scripts.Add(mb.GetType().Name);
                if (scripts.Count > 0) sb.Append(", \"scripts\": ").Append(Arr(scripts));
            }
            else if (type == typeof(Material))
            {
                var m = AssetDatabase.LoadAssetAtPath<Material>(paths[i]);
                if (m != null && m.shader != null) sb.Append(", \"shader\": \"").Append(Esc(m.shader.name)).Append("\"");
            }
            sb.Append("}").Append(i + 1 < paths.Count ? ",\n" : "\n");
        }
        sb.Append("  ]\n}\n");
        File.WriteAllText(file, sb.ToString(), new UTF8Encoding(false));
    }

    static string Arr(List<string> l)
    {
        var sb = new StringBuilder("[");
        for (int i = 0; i < l.Count; i++) sb.Append(i > 0 ? ", " : "").Append('"').Append(Esc(l[i])).Append('"');
        return sb.Append("]").ToString();
    }
}
