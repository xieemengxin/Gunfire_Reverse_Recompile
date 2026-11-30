// 每副武器骨架一份工作区；所有数组挂手时创建，LateUpdate 不分配、不调用引擎。
using V = GFMod.Loader.HandRigMath.V;
using Q = GFMod.Loader.HandRigMath.Q;

namespace GFMod.Loader;

sealed class HandRigPose
{
    public struct Pose { public V Position; public Q Rotation; public Pose(V p, Q q) { Position = p; Rotation = q; } }
    readonly HandRigSpec spec;
    readonly Q[] swings;
    public readonly V[] WorldPosition, LocalPosition;
    public readonly Q[] WorldRotation, LocalRotation;
    public readonly bool[] WriteRotation, WritePosition;
    public readonly HandRigMath.IK[] Reach;

    public HandRigPose(HandRigSpec spec)
    {
        this.spec = spec;
        var n = spec.Nodes.Length;
        swings = new Q[n];
        WorldPosition = new V[n]; LocalPosition = new V[n]; WorldRotation = new Q[n]; LocalRotation = new Q[n];
        WriteRotation = new bool[n]; WritePosition = new bool[n]; Reach = new HandRigMath.IK[2];
        foreach (var d in spec.Drivers) { WriteRotation[d.Bone] = true; WritePosition[d.Bone] = d.Translate; }
        foreach (var arm in spec.Arms) foreach (var bone in arm.Bones) WritePosition[bone] = true;
        foreach (var t in spec.Twists) WritePosition[t.Bone] = true;
    }
    public void Evaluate(Pose[] templates)
    {
        foreach (var d in spec.Drivers)
        {
            WorldRotation[d.Bone] = templates[d.Template].Rotation * d.Offset;
            if (d.Translate) WorldPosition[d.Bone] = templates[d.Template].Position;
        }
        for (var i = 0; i < spec.Arms.Length; i++)
        {
            var a = spec.Arms[i]; var upper = a.Bones[0]; var lower = a.Bones[1]; var hand = a.Bones[2];
            var tu = templates[a.Templates[0]]; var tl = templates[a.Templates[1]]; var th = templates[a.Templates[2]];
            var target = th.Position + th.Rotation.Rotate(a.Position);
            var normal = tl.Rotation.Rotate(spec.Hinge);
            var rest = WorldRotation[upper].Rotate(a.Axes[0]);
            var ik = HandRigMath.TwoBone(tu.Position, target, a.Lengths[0], a.Lengths[1], normal, rest, spec.Stretch);
            Reach[i] = ik;
            WorldPosition[upper] = tu.Position; WorldPosition[lower] = ik.Elbow; WorldPosition[hand] = ik.Wrist;
            var q = WorldRotation[upper];
            swings[upper] = HandRigMath.Between(q.Rotate(a.Axes[0]), ik.Elbow - tu.Position, normal);
            WorldRotation[upper] = swings[upper] * q;
            q = WorldRotation[lower];
            swings[lower] = HandRigMath.Between(q.Rotate(a.Axes[1]), ik.Wrist - ik.Elbow, normal);
            WorldRotation[lower] = swings[lower] * q;
            var handDelta = th.Rotation * a.Rotation * th.Rotation.Inverse();
            WorldRotation[hand] = handDelta * WorldRotation[hand];
            foreach (var finger in a.Fingers) WorldRotation[finger] = handDelta * WorldRotation[finger];
            swings[hand] = handDelta;
        }
        foreach (var t in spec.Twists)
        {
            WorldPosition[t.Bone] = WorldPosition[t.Anchor] + WorldRotation[t.Anchor].Rotate(t.Offset);
            WorldRotation[t.Bone] = swings[t.Anchor] * WorldRotation[t.Bone];
        }
        for (var i = 0; i < spec.Nodes.Length; i++)
        {
            var n = spec.Nodes[i]; var p = n.Parent;
            var pp = p < 0 ? new V() : WorldPosition[p]; var pq = p < 0 ? Q.Identity : WorldRotation[p];
            if (!WritePosition[i]) WorldPosition[i] = pp + pq.Rotate(n.Position);
            if (!WriteRotation[i]) WorldRotation[i] = pq * n.Rotation;
            WorldRotation[i] = WorldRotation[i].Unit();
            LocalPosition[i] = pq.Inverse().Rotate(WorldPosition[i] - pp);
            LocalRotation[i] = (pq.Inverse() * WorldRotation[i]).Unit();
        }
    }
}
