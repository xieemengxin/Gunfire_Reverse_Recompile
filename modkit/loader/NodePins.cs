// 模型声明里的节点调整（把枪口等定位节点挪到新位置）。
// 这些节点通常被动画逐帧写值，所以不能只在预制体上改一次：在目标节点下挂一个带组件的空子节点，
// 每帧动画算完之后（LateUpdate）把值写回父节点。组件随预制体副本一起被游戏克隆；克隆不带托管字段，
// 所以数值编码在这个子节点的名字里："gfmod_pin|p:x,y,z|r:x,y,z,w|s:x,y,z"（缺省的项不写）。
// 不把它挂在预制体根下：游戏按位置和名字处理根的直接子节点（主手、副手、附加展示件），多一个会被误用或被隐藏。
using System;
using System.Globalization;
using UnityEngine;

namespace GFMod.Loader;

public class NodePins : MonoBehaviour
{
    public NodePins(IntPtr ptr) : base(ptr) { }

    public const string Prefix = "gfmod_pin";
    bool parsed, hasP, hasR, hasS;
    Vector3 p, s;
    Quaternion r;

    public static string Encode(NodePose pose)
    {
        static string J(float[] a) => string.Join(",", Array.ConvertAll(a, x => x.ToString("R", CultureInfo.InvariantCulture)));
        var name = Prefix;
        if (pose.Position != null) name += "|p:" + J(pose.Position);
        if (pose.Rotation != null) name += "|r:" + J(pose.Rotation);
        if (pose.Scale != null) name += "|s:" + J(pose.Scale);
        return name;
    }

    void Parse()
    {
        parsed = true;
        foreach (var part in gameObject.name.Split('|'))
        {
            if (part.Length < 3 || part[1] != ':') continue;
            var v = Array.ConvertAll(part.Substring(2).Split(','), x => float.Parse(x, CultureInfo.InvariantCulture));
            if (part[0] == 'p' && v.Length == 3) { p = new Vector3(v[0], v[1], v[2]); hasP = true; }
            if (part[0] == 'r' && v.Length == 4) { r = new Quaternion(v[0], v[1], v[2], v[3]); hasR = true; }
            if (part[0] == 's' && v.Length == 3) { s = new Vector3(v[0], v[1], v[2]); hasS = true; }
        }
    }

    void LateUpdate()
    {
        if (!parsed) Parse();
        var target = transform.parent;
        if (target == null) return;
        if (hasP) target.localPosition = p;
        if (hasR) target.localRotation = r;
        if (hasS) target.localScale = s;
    }
}
