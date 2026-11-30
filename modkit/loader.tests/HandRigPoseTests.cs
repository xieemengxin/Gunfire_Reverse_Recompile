using System;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using GFMod.Loader;
using V = GFMod.Loader.HandRigMath.V;
using Q = GFMod.Loader.HandRigMath.Q;

static class HandRigPoseTests
{
    static bool Near(V a, V b) => (a - b).Length < 1e-7;
    public static int VerifyFile(string path)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(path));
        var root = doc.RootElement;
        var spec = HandRigSpec.Read(root.GetProperty("profile")); var solver = new HandRigPose(spec);
        var inputs = new HandRigPose.Pose[spec.Templates.Length];
        var maxPosition = 0d; var maxRotation = 0d; var count = 0;
        foreach (var row in root.GetProperty("cases").EnumerateArray())
        {
            var templates = row.GetProperty("templates");
            if (templates.GetArrayLength() != inputs.Length) throw new InvalidDataException("模板输入数不一致");
            for (var i = 0; i < inputs.Length; i++) inputs[i] = new(HandRigSpec.Vec(templates[i].GetProperty("position"),"input"), HandRigSpec.Quat(templates[i].GetProperty("rotation"),"input"));
            solver.Evaluate(inputs);
            var expected = row.GetProperty("world");
            if (expected.GetArrayLength() != spec.Nodes.Length) throw new InvalidDataException("作者输出数不一致");
            for (var i = 0; i < spec.Nodes.Length; i++)
            {
                var p = HandRigSpec.Vec(expected[i].GetProperty("position"),"expected");
                var q = HandRigSpec.Quat(expected[i].GetProperty("rotation"),"expected");
                maxPosition = Math.Max(maxPosition, (p - solver.WorldPosition[i]).Length);
                maxRotation = Math.Max(maxRotation, Math.Max((q.Rotate(new V(1,0,0))-solver.WorldRotation[i].Rotate(new V(1,0,0))).Length,
                    (q.Rotate(new V(0,1,0))-solver.WorldRotation[i].Rotate(new V(0,1,0))).Length));
            }
            count++;
        }
        var ok = count > 0 && maxPosition < 1e-7 && maxRotation < 1e-7;
        Console.WriteLine($"{(ok ? "PASSED" : "FAILED")} hand-rig package parity cases={count} nodes={spec.Nodes.Length} maxPosition={maxPosition:G9} maxAxis={maxRotation:G9}");
        return ok ? 0 : 1;
    }

    public static int Run()
    {
        var failures = 0;
        void Check(string name, bool ok) { Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 手骨姿态：{name}"); if (!ok) failures++; }
        var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        var source = File.ReadAllText(Path.Combine(modkit, "assets/tests/data/hand_pose_vectors.json"));
        using var doc = JsonDocument.Parse(source); var root = doc.RootElement;
        var spec = HandRigSpec.Read(root.GetProperty("profile")); var solver = new HandRigPose(spec);
        var ts = root.GetProperty("templates"); var templates = new HandRigPose.Pose[ts.GetArrayLength()];
        for (var i = 0; i < templates.Length; i++) templates[i] = new(HandRigSpec.Vec(ts[i].GetProperty("position"), "test"), HandRigSpec.Quat(ts[i].GetProperty("rotation"), "test"));
        solver.Evaluate(templates);
        var expected = root.GetProperty("world_positions");
        for (var i = 0; i < spec.Nodes.Length; i++) Check("共享双臂几何节点 " + i, Near(solver.WorldPosition[i], HandRigSpec.Vec(expected[i], "test")));
        Check("额外骨保持静止局部姿态、没有每帧写入", !solver.WritePosition[7] && !solver.WriteRotation[7] && Near(solver.LocalPosition[7], new V(.1, .2, 0)));
        Check("旁支扭转骨继承IK摆动", Near(solver.WorldRotation[9].Rotate(new V(1,0,0)),new V(12d/13,-5d/13,0)));
        Check("双臂手腕可达", solver.Reach[0].Error < 1e-7 && solver.Reach[1].Error < 1e-7);
        var rotation = Q.Axis(new V(1, 2, 3), 73 * Math.PI / 180); var offset = new V(2, -3, 4);
        for (var i = 0; i < templates.Length; i++) templates[i] = new(rotation.Rotate(templates[i].Position) + offset, rotation * templates[i].Rotation);
        solver.Evaluate(templates);
        for (var i = 0; i < spec.Nodes.Length; i++) Check("刚体等变节点 " + i, Near(solver.WorldPosition[i], rotation.Rotate(HandRigSpec.Vec(expected[i], "test")) + offset));
        var before = GC.GetAllocatedBytesForCurrentThread();
        for (var i = 0; i < 1000; i++) solver.Evaluate(templates);
        Check("热路径1000帧不分配托管堆", GC.GetAllocatedBytesForCurrentThread() == before);
        foreach (var bad in root.GetProperty("invalid").EnumerateArray())
        {
            var data = JsonNode.Parse(root.GetProperty("profile").GetRawText()); var path = bad.GetProperty("path"); var node = data;
            for (var i = 0; i < path.GetArrayLength() - 1; i++) node = path[i].ValueKind == JsonValueKind.Number ? node[path[i].GetInt32()] : node[path[i].GetString()];
            var last = path[path.GetArrayLength() - 1]; var value = JsonNode.Parse(bad.GetProperty("value").GetRawText());
            if (last.ValueKind == JsonValueKind.Number) node[last.GetInt32()] = value; else node[last.GetString()] = value;
            var rejected = false;
            using var test = JsonDocument.Parse(data.ToJsonString());
            try { HandRigSpec.Read(test.RootElement); } catch (JsonException) { rejected = true; }
            Check("入口拒绝 " + bad.GetProperty("name").GetString(), rejected);
        }
        return failures;
    }
}
