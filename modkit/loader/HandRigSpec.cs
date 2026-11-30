// 编译后的第一人称驱动表。扫描入口一次校验，内部解算不层层判空、不读游戏表。
using System;
using System.Collections.Generic;
using System.Text.Json;
using V = GFMod.Loader.HandRigMath.V;
using Q = GFMod.Loader.HandRigMath.Q;

namespace GFMod.Loader;

sealed class HandRigSpec
{
    public sealed class Node { public string Path; public int Parent; public V Position; public Q Rotation; }
    public sealed class Driver { public int Bone, Template; public Q Offset; public bool Translate; }
    public sealed class Arm { public string Side; public int[] Bones, Templates, Fingers; public double[] Lengths; public V[] Axes; public V Position; public Q Rotation; }
    public sealed class Twist { public int Bone, Anchor; public V Offset; }
    public Twist[] Twists;
    public string[] Templates;
    public Node[] Nodes;
    public Driver[] Drivers;
    public Arm[] Arms;
    public V Hinge;
    public double Stretch;

    internal static JsonException Error(string path, string text) => new("hand_rig.profile." + path + ": " + text);
    static double Number(JsonElement e, string path)
    {
        if (e.ValueKind != JsonValueKind.Number || !e.TryGetDouble(out var n) || !double.IsFinite(n)) throw Error(path, "必须是有限数");
        return n;
    }
    static double[] Vector(JsonElement e, int count, string path)
    {
        if (e.ValueKind != JsonValueKind.Array || e.GetArrayLength() != count) throw Error(path, "数组长度必须为 " + count);
        var values = new double[count];
        for (var i = 0; i < count; i++) values[i] = Number(e[i], path);
        return values;
    }
    internal static V Vec(JsonElement e, string path) { var v = Vector(e, 3, path); return new(v[0], v[1], v[2]); }
    internal static Q Quat(JsonElement e, string path)
    {
        var v = Vector(e, 4, path); var norm = 0d;
        foreach (var x in v) norm += x * x;
        if (norm <= 1e-12) throw Error(path, "四元数不可为零");
        return new Q(v[0], v[1], v[2], v[3]).Unit();
    }
    static int Index(JsonElement e, int max, string path, int min = 0)
    {
        if (!e.TryGetInt32(out var i) || i < min || i >= max) throw Error(path, "索引越界");
        return i;
    }
    static int[] Indices(JsonElement e, int max, string path)
    {
        if (e.ValueKind != JsonValueKind.Array || e.GetArrayLength() != 3) throw Error(path, "必须是三个索引");
        return new[] { Index(e[0], max, path), Index(e[1], max, path), Index(e[2], max, path) };
    }
    bool Ancestor(int parent, int child)
    {
        for (var p = Nodes[child].Parent; p >= 0; p = Nodes[p].Parent) if (p == parent) return true;
        return false;
    }
    public static HandRigSpec Read(JsonElement e)
    {
        if (e.GetProperty("format").GetInt32() != 1) throw Error("format", "必须为 1");
        var result = new HandRigSpec();
        result.Stretch = Number(e.GetProperty("stretch"), "stretch");
        if (result.Stretch < 0) throw Error("stretch", "必须不小于零");
        result.Hinge = Vec(e.GetProperty("hinge"), "hinge");
        if (result.Hinge.Length <= 1e-12) throw Error("hinge", "轴不可为零");
        result.Hinge = result.Hinge.Unit();
        var ts = e.GetProperty("templates"); var names = new HashSet<string>(StringComparer.Ordinal);
        result.Templates = new string[ts.GetArrayLength()];
        for (var i = 0; i < result.Templates.Length; i++)
        {
            var s = ts[i].GetString();
            if (string.IsNullOrEmpty(s) || s.Contains('/') || !names.Add(s)) throw Error("templates", "模板骨名为空、不合法或重复");
            result.Templates[i] = s;
        }
        var ns = e.GetProperty("nodes"); names.Clear();
        result.Nodes = new Node[ns.GetArrayLength()];
        if (result.Nodes.Length == 0) throw Error("nodes", "不可为空");
        for (var i = 0; i < result.Nodes.Length; i++)
        {
            var n = ns[i]; var p = n.GetProperty("path").GetString();
            var parent = Index(n.GetProperty("parent"), i, "nodes.parent", -1);
            if (string.IsNullOrEmpty(p) || p.Contains('\\') || !names.Add(p)) throw Error("nodes.path", "路径为空、不合法或重复");
            foreach (var part in p.Split('/')) if (part == "" || part == "." || part == "..") throw Error("nodes.path", "路径含空段或相对段");
            var slash = p.LastIndexOf('/'); var expected = slash < 0 ? "" : p.Substring(0, slash);
            if ((parent < 0 ? "" : result.Nodes[parent].Path) != expected || p.EndsWith('/') || p.Contains("//")) throw Error("nodes.parent", "父级路径不一致");
            result.Nodes[i] = new Node { Path = p, Parent = parent, Position = Vec(n.GetProperty("position"), "nodes.position"), Rotation = Quat(n.GetProperty("rotation"), "nodes.rotation") };
        }
        var ds = e.GetProperty("drivers"); var byBone = new Dictionary<int, Driver>();
        result.Drivers = new Driver[ds.GetArrayLength()];
        for (var i = 0; i < result.Drivers.Length; i++)
        {
            var d = ds[i]; var bone = Index(d.GetProperty("bone"), result.Nodes.Length, "drivers.bone");
            if (byBone.ContainsKey(bone)) throw Error("drivers.bone", "驱动骨重复");
            var driver = new Driver { Bone = bone, Template = Index(d.GetProperty("template"), result.Templates.Length, "drivers.template"), Offset = Quat(d.GetProperty("offset"), "drivers.offset"), Translate = d.GetProperty("translate").GetBoolean() };
            result.Drivers[i] = driver; byBone.Add(bone, driver);
        }
        var arms = e.GetProperty("arms"); names.Clear(); var usedBones = new HashSet<int>(); var fingers = new HashSet<int>();
        if (arms.GetArrayLength() != 2) throw Error("arms", "必须提供左右臂");
        result.Arms = new Arm[2];
        for (var i = 0; i < 2; i++)
        {
            var a = arms[i]; var side = a.GetProperty("side").GetString();
            if ((side != "L" && side != "R") || !names.Add(side)) throw Error("arms.side", "必须是不重复的 L / R");
            var bones = Indices(a.GetProperty("bones"), result.Nodes.Length, "arms.bones");
            var templates = Indices(a.GetProperty("templates"), result.Templates.Length, "arms.templates");
            if (!result.Ancestor(bones[0], bones[1]) || !result.Ancestor(bones[1], bones[2])) throw Error("arms.bones", "上臂 / 前臂 / 手腕必须是祖先链");
            for (var j = 0; j < 3; j++)
                if (!usedBones.Add(bones[j]) || !byBone.TryGetValue(bones[j], out var d) || d.Template != templates[j]) throw Error("arms.bones", "臂骨重复、没有驱动或模板索引不一致");
            var lengths = Vector(a.GetProperty("lengths"), 2, "arms.lengths");
            if (lengths[0] <= 0 || lengths[1] <= 0) throw Error("arms.lengths", "段长必须大于零");
            var axes = a.GetProperty("axes");
            if (axes.GetArrayLength() != 2) throw Error("arms.axes", "必须有两根骨向");
            var axis0 = Vec(axes[0], "arms.axes" ); var axis1 = Vec(axes[1], "arms.axes");
            if (axis0.Length <= 1e-12 || axis1.Length <= 1e-12) throw Error("arms.axes", "骨向不可为零");
            var fingerArray = a.GetProperty("fingers"); var handFingers = new int[fingerArray.GetArrayLength()];
            for (var j = 0; j < handFingers.Length; j++)
            {
                var f = Index(fingerArray[j], result.Nodes.Length, "arms.fingers");
                if (!fingers.Add(f) || !byBone.ContainsKey(f) || !result.Ancestor(bones[2], f)) throw Error("arms.fingers", "必须是手骨下不重复的已驱动指骨");
                handFingers[j] = f;
            }
            result.Arms[i] = new Arm { Fingers = handFingers, Side = side, Bones = bones, Templates = templates, Lengths = lengths, Axes = new[] { axis0.Unit(), axis1.Unit() },
                Position = Vec(a.GetProperty("position"), "arms.position"), Rotation = Quat(a.GetProperty("rotation"), "arms.rotation") };
        }
        if (fingers.Overlaps(usedBones)) throw Error("arms.fingers", "不能引用主臂关节");
        var twists = e.GetProperty("twists"); var twistBones = new HashSet<int>();
        result.Twists = new Twist[twists.GetArrayLength()];
        for (var i = 0; i < result.Twists.Length; i++)
        {
            var t = twists[i]; var bone = Index(t.GetProperty("bone"), result.Nodes.Length, "twists.bone");
            var anchor = Index(t.GetProperty("anchor"), result.Nodes.Length, "twists.anchor");
            if (!byBone.ContainsKey(bone) || usedBones.Contains(bone) || fingers.Contains(bone) || !twistBones.Add(bone) || !usedBones.Contains(anchor))
                throw Error("twists", "必须由臂关节锚定、引用独立且已映射的扭转骨");
            result.Twists[i] = new Twist { Bone = bone, Anchor = anchor, Offset = Vec(t.GetProperty("offset"), "twists.offset") };
        }
        return result;
    }
}
