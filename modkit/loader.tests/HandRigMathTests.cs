using System;
using System.IO;
using System.Text.Json;
using GFMod.Loader;
using V = GFMod.Loader.HandRigMath.V;
using Q = GFMod.Loader.HandRigMath.Q;

static class HandRigMathTests
{
    static V Vec(JsonElement r) => new(r[0].GetDouble(), r[1].GetDouble(), r[2].GetDouble());
    static Q Quat(JsonElement r) => new(r[0].GetDouble(), r[1].GetDouble(), r[2].GetDouble(), r[3].GetDouble());
    static bool Near(V a, V b) => (a - b).Length < 1e-7;
    public static int Run()
    {
        var failures = 0;
        void Check(string name, bool ok)
        {
            Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 手骨数学：{name}");
            if (!ok) failures++;
        }
        var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(modkit, "assets/tests/data/retarget_vectors.json")));
        foreach (var row in doc.RootElement.GetProperty("ik").EnumerateArray())
        {
            var s = Vec(row.GetProperty("shoulder")); var target = Vec(row.GetProperty("target"));
            var upper = row.GetProperty("upper").GetDouble(); var lower = row.GetProperty("lower").GetDouble();
            var normal = Vec(row.GetProperty("normal")); var rest = Vec(row.GetProperty("rest_direction"));
            var stretch = row.GetProperty("stretch").GetDouble();
            var result = HandRigMath.TwoBone(s, target, upper, lower, normal, rest, stretch);
            Check(row.GetProperty("name").GetString(), Near(result.Elbow, Vec(row.GetProperty("elbow"))) &&
                Near(result.Wrist, Vec(row.GetProperty("wrist"))) && Math.Abs(result.Error - row.GetProperty("error").GetDouble()) < 1e-7 &&
                Math.Abs(result.Extension - row.GetProperty("extension").GetDouble()) < 1e-7 &&
                Math.Abs((result.Elbow - s).Length - upper) < 1e-7 && Math.Abs((result.Wrist - result.Elbow).Length - result.Lower) < 1e-7);
            var rotation = Q.Axis(new V(1, 2, 3), 1.3); var translation = new V(2, -3, 4);
            var rotated = HandRigMath.TwoBone(rotation.Rotate(s) + translation, rotation.Rotate(target) + translation,
                upper, lower, rotation.Rotate(normal), rotation.Rotate(rest), stretch);
            Check(row.GetProperty("name").GetString() + " 刚体变换等变", Near(rotated.Elbow, rotation.Rotate(result.Elbow) + translation) &&
                Near(rotated.Wrist, rotation.Rotate(result.Wrist) + translation));
        }
        foreach (var row in doc.RootElement.GetProperty("offset").EnumerateArray())
        {
            var template = Quat(row.GetProperty("template_rotation")); var author = Quat(row.GetProperty("author_rotation"));
            var a = Vec(row.GetProperty("author_axis")); var n = Vec(row.GetProperty("author_normal"));
            var td = Vec(row.GetProperty("template_direction")); var tn = Vec(row.GetProperty("template_normal"));
            var o = HandRigMath.RestOffset(template, author, a, n, td, tn);
            var expected = Quat(row.GetProperty("offset"));
            Check(row.GetProperty("name").GetString(), Near(o.Rotate(new V(1, 0, 0)), expected.Rotate(new V(1, 0, 0))) &&
                Near(o.Rotate(new V(0, 1, 0)), expected.Rotate(new V(0, 1, 0))) && Near((template * o).Rotate(a), td));
        }
        var rejected = false;
        try { HandRigMath.TwoBone(new V(), new V(1, 0, 0), 1, 1, new V(1, 0, 0), new V(1, 0, 0), 0); }
        catch (ArgumentException) { rejected = true; }
        Check("退化铰链平面报错、不猜世界轴", rejected);
        Check("反向摆动使用明确静止轴", Near(HandRigMath.Between(new V(1, 0, 0), new V(-1, 0, 0), new V(0, 0, 1)).Rotate(new V(1, 0, 0)), new V(-1, 0, 0)));
        return failures;
    }
}
