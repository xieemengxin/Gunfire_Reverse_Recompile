// .gfmesh（格式见 modkit/docs/gfmesh_format.md）：打包工具从 glb 转出来的网格，数据已是 Unity 坐标系。
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;

namespace GFMod.Loader;

sealed class GfMesh
{
    public Mesh Mesh;
    public bool Skinned;
    public string[] BoneNames = Array.Empty<string>();

    const uint Normals = 1, Tangents = 2, Uv0 = 4, Uv1 = 8, Colors = 16, Skin = 32;

    public static GfMesh Load(string path, string name)
    {
        using var r = new BinaryReader(File.OpenRead(path));
        var magic = Encoding.ASCII.GetString(r.ReadBytes(8));
        if (magic != "GFMESH1\0") throw new InvalidDataException("不是 gfmesh 文件");
        var n = (int)r.ReadUInt32();
        var flags = r.ReadUInt32();
        var submeshes = (int)r.ReadUInt32();
        var boneCount = (int)r.ReadUInt32();

        var mesh = new Mesh { name = name };
        if (n > 65535) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;

        var positions = new Vector3[n];
        for (var i = 0; i < n; i++) positions[i] = new Vector3(r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
        mesh.vertices = positions;

        if ((flags & Normals) != 0)
        {
            var a = new Vector3[n];
            for (var i = 0; i < n; i++) a[i] = new Vector3(r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
            mesh.normals = a;
        }

        if ((flags & Tangents) != 0)
        {
            var a = new Vector4[n];
            for (var i = 0; i < n; i++) a[i] = new Vector4(r.ReadSingle(), r.ReadSingle(), r.ReadSingle(), r.ReadSingle());
            mesh.tangents = a;
        }

        if ((flags & Uv0) != 0) mesh.uv = ReadUv(r, n);
        if ((flags & Uv1) != 0) mesh.uv2 = ReadUv(r, n);

        if ((flags & Colors) != 0)
        {
            var a = new Color32[n];
            for (var i = 0; i < n; i++) a[i] = new Color32(r.ReadByte(), r.ReadByte(), r.ReadByte(), r.ReadByte());
            mesh.colors32 = a;
        }

        var result = new GfMesh { Mesh = mesh, Skinned = (flags & Skin) != 0 };
        if (result.Skinned)
        {
            var weights = new BoneWeight[n];
            for (var i = 0; i < n; i++)
            {
                int b0 = r.ReadUInt16(), b1 = r.ReadUInt16(), b2 = r.ReadUInt16(), b3 = r.ReadUInt16();
                weights[i] = new BoneWeight
                {
                    boneIndex0 = b0, boneIndex1 = b1, boneIndex2 = b2, boneIndex3 = b3,
                    weight0 = r.ReadSingle(), weight1 = r.ReadSingle(), weight2 = r.ReadSingle(), weight3 = r.ReadSingle()
                };
            }

            mesh.boneWeights = weights;
        }

        result.BoneNames = new string[boneCount];
        var poses = new Matrix4x4[boneCount];
        for (var b = 0; b < boneCount; b++)
        {
            result.BoneNames[b] = Encoding.UTF8.GetString(r.ReadBytes(r.ReadUInt16()));
            var m = new Matrix4x4();
            for (var row = 0; row < 4; row++)
            for (var col = 0; col < 4; col++)
                m[row, col] = r.ReadSingle();
            poses[b] = m;
        }

        if (boneCount > 0) mesh.bindposes = poses;

        mesh.subMeshCount = submeshes;
        for (var s = 0; s < submeshes; s++)
        {
            var count = (int)r.ReadUInt32();
            var indices = new int[count];
            for (var i = 0; i < count; i++) indices[i] = (int)r.ReadUInt32();
            mesh.SetTriangles((Il2CppStructArray<int>)indices, s);
        }

        mesh.RecalculateBounds();
        mesh.hideFlags = HideFlags.DontUnloadUnusedAsset;
        return result;
    }

    static Vector2[] ReadUv(BinaryReader r, int n)
    {
        var a = new Vector2[n];
        for (var i = 0; i < n; i++) a[i] = new Vector2(r.ReadSingle(), r.ReadSingle());
        return a;
    }
}
