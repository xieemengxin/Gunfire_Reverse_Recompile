using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;

// 生成 Assets/Samples/Proto3（可重复运行，幂等）。
// 运行：-executeMethod GFModProto3Gen.Generate
// 内容：铁骑(1002)第一人称开火动画覆盖用的两个 clip（在原版开火动画上改），以及一个带游戏脚本组件的预制体 proto3_marker。
public static class GFModProto3Gen
{
    const string Dir = "Assets/Samples/Proto3";

    // 开火动画不是从零造的：读入导出的原版 clip（Source/ 下的 .anim，不参与打包），复制全部曲线，
    // 只改枪根骨骼的旋转。路径相对 Avatar 根（Home），不含 Home 自身。
    // 原版 clip 由 gfassets.py export weapon 1002 导出到 reference/animations/。
    const string BonePath = "1102_Bone007";
    const int ExtraSamples = 32;      // 旋转曲线在原关键帧之外再均匀采样的点数

    public static void Generate()
    {
        Directory.CreateDirectory(Dir);
        MakeFireClip("proto3_fire", "(1002_Fire)--1002_Fire");
        MakeFireClip("proto3_fire_l", "(1002_L_Fire)--1002_L_Fire");
        MakeMarker();
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
        Debug.Log("GFModProto3Gen done");
    }

    static void MakeFireClip(string name, string sourceName)
    {
        string srcPath = Dir + "/Source/" + sourceName + ".anim";
        var src = AssetDatabase.LoadAssetAtPath<AnimationClip>(srcPath);
        if (src == null) throw new System.Exception("source clip not found: " + srcPath);
        string path = Dir + "/" + name + ".anim";
        AssetDatabase.DeleteAsset(path);

        var clip = new AnimationClip { name = name, frameRate = src.frameRate, legacy = false, wrapMode = src.wrapMode };
        AnimationUtility.SetAnimationClipSettings(clip, AnimationUtility.GetAnimationClipSettings(src));
        AnimationUtility.SetAnimationEvents(clip, AnimationUtility.GetAnimationEvents(src));

        // 1. 全部曲线原样复制
        var rot = new AnimationCurve[4];
        int copied = 0;
        foreach (var b in AnimationUtility.GetCurveBindings(src))
        {
            var curve = AnimationUtility.GetEditorCurve(src, b);
            if (b.path == BonePath && b.type == typeof(Transform) && b.propertyName.StartsWith("m_LocalRotation."))
                rot["xyzw".IndexOf(b.propertyName[b.propertyName.Length - 1])] = curve;
            AnimationUtility.SetEditorCurve(clip, b, curve);
            copied++;
        }
        foreach (var b in AnimationUtility.GetObjectReferenceCurveBindings(src))
            AnimationUtility.SetObjectReferenceCurve(clip, b, AnimationUtility.GetObjectReferenceCurve(src, b));
        for (int i = 0; i < 4; i++)
            if (rot[i] == null) throw new System.Exception(BonePath + " rotation curve missing in " + sourceName);

        // 2. 只改 1102_Bone007 的旋转：在原曲线上叠加绕局部 X 轴一整圈。
        //    q(t) = q_orig(t) * (cos(θ/2), sin(θ/2), 0, 0)，θ 从 0 到 360 度。叠加的四元数连续（终点为 -1），
        //    所以乘积保持连续，插值走的是整圈；终点与原姿态等价（四元数差一个符号）。
        float len = src.length;
        var times = new List<float>();
        foreach (var c in rot) foreach (var k in c.keys) AddTime(times, k.time);
        for (int i = 0; i <= ExtraSamples; i++) AddTime(times, len * i / ExtraSamples);
        times.Sort();
        int n = times.Count;
        var vals = new float[4][];
        for (int c = 0; c < 4; c++) vals[c] = new float[n];
        for (int i = 0; i < n; i++)
        {
            float t = times[i];
            var q = new Quaternion(rot[0].Evaluate(t), rot[1].Evaluate(t), rot[2].Evaluate(t), rot[3].Evaluate(t));
            float m = Mathf.Sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
            q = new Quaternion(q.x / m, q.y / m, q.z / m, q.w / m);
            float th = Mathf.Clamp01(t / len) * 2f * Mathf.PI;     // 0 .. 2π
            float ch = Mathf.Cos(th * 0.5f), sh = Mathf.Sin(th * 0.5f);
            // q * (sh, 0, 0, ch)（x 轴分量 sh，w 分量 ch），按四元数乘法展开
            var r = new Quaternion(
                q.w * sh + q.x * ch,
                q.y * ch + q.z * sh,
                q.z * ch - q.y * sh,
                q.w * ch - q.x * sh);
            vals[0][i] = r.x; vals[1][i] = r.y; vals[2][i] = r.z; vals[3][i] = r.w;
        }
        for (int c = 0; c < 4; c++)
        {
            var keys = new Keyframe[n];
            for (int i = 0; i < n; i++)
            {
                int a = Mathf.Max(i - 1, 0), b = Mathf.Min(i + 1, n - 1);
                float slope = (vals[c][b] - vals[c][a]) / (times[b] - times[a]);
                keys[i] = new Keyframe(times[i], vals[c][i], slope, slope);
            }
            AnimationUtility.SetEditorCurve(clip,
                EditorCurveBinding.FloatCurve(BonePath, typeof(Transform), "m_LocalRotation." + "xyzw"[c]),
                new AnimationCurve(keys));
        }
        AssetDatabase.CreateAsset(clip, path);
        Debug.Log("proto3 clip " + name + ": copied " + copied + " curves from " + sourceName + ", rotation keys " + n);
    }

    static void AddTime(List<float> list, float t)
    {
        foreach (var x in list) if (Mathf.Abs(x - t) < 1e-5f) return;
        list.Add(t);
    }

    static void MakeMarker()
    {
        string matPath = Dir + "/proto3_marker_mat.mat", meshPath = Dir + "/proto3_marker_mesh.asset", prefabPath = Dir + "/proto3_marker.prefab";
        AssetDatabase.DeleteAsset(matPath); AssetDatabase.DeleteAsset(meshPath); AssetDatabase.DeleteAsset(prefabPath);

        var shader = Shader.Find("Lightweight Render Pipeline/M1/Character");
        if (shader == null) throw new System.Exception("placeholder shader not found");
        var mat = new Material(shader) { name = "proto3_marker_mat", color = new Color(1f, 0.4f, 0.1f, 1f) };
        AssetDatabase.CreateAsset(mat, matPath);

        var tmp = GameObject.CreatePrimitive(PrimitiveType.Cube);
        var mesh = Object.Instantiate(tmp.GetComponent<MeshFilter>().sharedMesh);
        Object.DestroyImmediate(tmp);
        mesh.name = "proto3_marker_mesh";
        AssetDatabase.CreateAsset(mesh, meshPath);

        var go = new GameObject("proto3_marker");
        go.transform.localScale = Vector3.one * 0.2f;
        go.AddComponent<MeshFilter>().sharedMesh = mesh;
        go.AddComponent<MeshRenderer>().sharedMaterial = mat;
        go.AddComponent<KeepRotationCtrl>().v3Rotation = new Vector3(0, 45, 0);
        var child = new GameObject("marker_light");
        child.transform.SetParent(go.transform, false);
        child.AddComponent<Light>();
        child.AddComponent<LightCtrl>();
        PrefabUtility.SaveAsPrefabAsset(go, prefabPath);
        Object.DestroyImmediate(go);
    }
}
