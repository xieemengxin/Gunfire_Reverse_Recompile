using System.IO;
using UnityEditor;
using UnityEngine;

// 生成 Assets/Samples/Proto3（可重复运行，幂等）。
// 运行：-executeMethod GFModProto3Gen.Generate
// 内容：铁骑(1002)第一人称开火动画覆盖用的两个 clip，以及一个带游戏脚本组件的预制体 proto3_marker。
public static class GFModProto3Gen
{
    const string Dir = "Assets/Samples/Proto3";

    // 铁骑 1002：蒙皮网格 weapon_1002 的 root_bone = 1002_Right/Home/1102_Bone007（左手同名）。
    // 曲线路径相对 Animator 所在节点（1002_Right / 1002_Left），所以是 Home/1102_Bone007。
    const string BonePath = "Home/1102_Bone007";
    // 静止姿态（取自 reference/prefabs/1002.json）
    static readonly Quaternion RestRot = new Quaternion(0.7071068286895752f, -4.216081705976649e-09f, -0.7071067094802856f, -4.216081705976649e-09f);
    // 注意：这里要用游戏里待机动画把骨骼摆到的位置（用加载器的切枪跟踪在游戏里读出来的），
    // 不是预制体文件里记录的位置——两者不同，用错了开火时枪会被挪出视野。副手的值是按主手镜像推的，未实测。
    static readonly Vector3 RestPosR = new Vector3(0.2524f, -0.2159f, 0.5015f);
    static readonly Vector3 RestPosL = new Vector3(-0.2524f, -0.2159f, 0.5015f);

    const float Length = 0.27f;
    const int Steps = 12;             // 每 30 度一个关键帧
    const float RecoilDistance = 0.3f; // 沿 Home 空间 -Z（枪口朝 +Z）后坐

    public static void Generate()
    {
        Directory.CreateDirectory(Dir);
        MakeFireClip("proto3_fire", RestPosR);
        MakeFireClip("proto3_fire_l", RestPosL);
        MakeMarker();
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
        Debug.Log("GFModProto3Gen done");
    }

    static void MakeFireClip(string name, Vector3 restPos)
    {
        string path = Dir + "/" + name + ".anim";
        AssetDatabase.DeleteAsset(path);
        var clip = new AnimationClip { name = name, frameRate = 60, legacy = false };

        var rx = new Keyframe[Steps + 1]; var ry = new Keyframe[Steps + 1];
        var rz = new Keyframe[Steps + 1]; var rw = new Keyframe[Steps + 1];
        for (int i = 0; i <= Steps; i++)
        {
            float t = Length * i / Steps;
            // 绕骨骼局部 X 轴（枪管方向）转一整圈。
            // 360 度时四元数为 -RestRot，旋转等价于静止姿态；保持四元数连续才能让插值走完整圈。
            var q = RestRot * Quaternion.AngleAxis(360f * i / Steps, Vector3.right);
            if (i == Steps) q = new Quaternion(-RestRot.x, -RestRot.y, -RestRot.z, -RestRot.w);
            rx[i] = new Keyframe(t, q.x); ry[i] = new Keyframe(t, q.y);
            rz[i] = new Keyframe(t, q.z); rw[i] = new Keyframe(t, q.w);
        }
        Set(clip, "m_LocalRotation.x", rx); Set(clip, "m_LocalRotation.y", ry);
        Set(clip, "m_LocalRotation.z", rz); Set(clip, "m_LocalRotation.w", rw);

        // 后坐：0 -> 0.3 -> 0，沿 Home 空间 -Z
        float back = restPos.z - RecoilDistance;
        Set(clip, "m_LocalPosition.x", new[] { new Keyframe(0, restPos.x), new Keyframe(Length, restPos.x) });
        Set(clip, "m_LocalPosition.y", new[] { new Keyframe(0, restPos.y), new Keyframe(Length, restPos.y) });
        Set(clip, "m_LocalPosition.z", new[] {
            new Keyframe(0, restPos.z), new Keyframe(Length * 0.3f, back), new Keyframe(Length, restPos.z) });

        var s = AnimationUtility.GetAnimationClipSettings(clip);
        s.loopTime = false;
        AnimationUtility.SetAnimationClipSettings(clip, s);
        AssetDatabase.CreateAsset(clip, path);
    }

    static void Set(AnimationClip clip, string prop, Keyframe[] keys)
    {
        var c = new AnimationCurve(keys);
        for (int i = 0; i < keys.Length; i++)
        {
            AnimationUtility.SetKeyLeftTangentMode(c, i, AnimationUtility.TangentMode.Linear);
            AnimationUtility.SetKeyRightTangentMode(c, i, AnimationUtility.TangentMode.Linear);
        }
        AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(BonePath, typeof(Transform), prop), c);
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
