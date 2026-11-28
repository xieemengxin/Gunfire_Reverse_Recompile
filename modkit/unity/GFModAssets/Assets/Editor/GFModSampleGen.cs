using UnityEditor;
using UnityEngine;
using System.IO;

// Generates Assets/Samples/TestCube. Run: -executeMethod GFModSampleGen.Generate
public static class GFModSampleGen
{
    const string Dir = "Assets/Samples/TestCube";

    public static void Generate()
    {
        Directory.CreateDirectory(Dir);

        // texture 64x64: solid + diagonal
        var t = new Texture2D(64, 64, TextureFormat.RGBA32, false);
        for (int y = 0; y < 64; y++)
            for (int x = 0; x < 64; x++)
                t.SetPixel(x, y, Mathf.Abs(x - y) < 4 ? new Color32(255, 220, 40, 255) : new Color32(40, 90, 200, 255));
        t.Apply();
        File.WriteAllBytes(Dir + "/TestCube_Tex.png", t.EncodeToPNG());
        AssetDatabase.ImportAsset(Dir + "/TestCube_Tex.png");
        var tex = AssetDatabase.LoadAssetAtPath<Texture2D>(Dir + "/TestCube_Tex.png");

        // material with placeholder shader
        var shader = Shader.Find("Lightweight Render Pipeline/M1/Character");
        if (shader == null) throw new System.Exception("placeholder shader not found");
        var mat = new Material(shader);
        mat.SetTexture("_MainTex", tex);
        mat.SetTexture("_BaseMap", tex);
        AssetDatabase.CreateAsset(mat, Dir + "/TestCube_Mat.mat");

        // own cube mesh (24 verts)
        var mesh = BuildCube();
        mesh.name = "TestCubeMesh";
        AssetDatabase.CreateAsset(mesh, Dir + "/TestCubeMesh.asset");

        // prefab
        var go = new GameObject("TestCube");
        go.AddComponent<MeshFilter>().sharedMesh = mesh;
        go.AddComponent<MeshRenderer>().sharedMaterial = mat;
        PrefabUtility.SaveAsPrefabAsset(go, Dir + "/TestCube.prefab");
        Object.DestroyImmediate(go);

        // animation: spin around Y (non-legacy)
        var clip = new AnimationClip { name = "Spin", frameRate = 30 };
        clip.SetCurve("", typeof(Transform), "localEulerAnglesRaw.y", AnimationCurve.Linear(0, 0, 2, 360));
        var s = AnimationUtility.GetAnimationClipSettings(clip);
        s.loopTime = true;
        AnimationUtility.SetAnimationClipSettings(clip, s);
        AssetDatabase.CreateAsset(clip, Dir + "/Spin.anim");

        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
        Debug.Log("GFModSampleGen done");
    }

    static Mesh BuildCube()
    {
        Vector3[] n = { Vector3.forward, Vector3.back, Vector3.up, Vector3.down, Vector3.right, Vector3.left };
        var v = new Vector3[24]; var nm = new Vector3[24]; var uv = new Vector2[24]; var tr = new int[36];
        for (int f = 0; f < 6; f++)
        {
            Vector3 a = n[f];
            Vector3 u = Mathf.Abs(a.y) > 0.5f ? Vector3.right : Vector3.Cross(Vector3.up, a).normalized;
            Vector3 w = Vector3.Cross(a, u);
            int b = f * 4;
            v[b] = (a - u - w) * 0.5f; v[b + 1] = (a + u - w) * 0.5f; v[b + 2] = (a + u + w) * 0.5f; v[b + 3] = (a - u + w) * 0.5f;
            uv[b] = new Vector2(0, 0); uv[b + 1] = new Vector2(1, 0); uv[b + 2] = new Vector2(1, 1); uv[b + 3] = new Vector2(0, 1);
            for (int i = 0; i < 4; i++) nm[b + i] = a;
            bool flip = Vector3.Dot(Vector3.Cross(v[b + 1] - v[b], v[b + 2] - v[b]), a) < 0;
            int[] idx = flip ? new[] { 0, 2, 1, 0, 3, 2 } : new[] { 0, 1, 2, 0, 2, 3 };
            for (int i = 0; i < 6; i++) tr[f * 6 + i] = b + idx[i];
        }
        var m = new Mesh { vertices = v, normals = nm, uv = uv, triangles = tr };
        m.RecalculateBounds();
        return m;
    }
}
