// 第一人称骨架的纯数学，与 gfassets.retarget 使用同一份向量验收，不依赖 Unity / il2cpp。
// 中间值用 double：完全伸直附近用 float 求余弦会放大误差；跨引擎边界时才转 float。
using System;

namespace GFMod.Loader;

static class HandRigMath
{
    public readonly struct V
    {
        public readonly double X, Y, Z;
        public V(double x, double y, double z) { X = x; Y = y; Z = z; }
        public static V operator +(V a, V b) => new(a.X + b.X, a.Y + b.Y, a.Z + b.Z);
        public static V operator -(V a, V b) => new(a.X - b.X, a.Y - b.Y, a.Z - b.Z);
        public static V operator *(V a, double k) => new(a.X * k, a.Y * k, a.Z * k);
        public double Length => Math.Sqrt(Dot(this, this));
        public bool Finite => double.IsFinite(X) && double.IsFinite(Y) && double.IsFinite(Z);
        public V Unit()
        {
            var n = Length;
            if (n <= 1e-12) throw new ArgumentException("方向向量长度为 0");
            return this * (1 / n);
        }
    }

    public readonly struct Q
    {
        public readonly double X, Y, Z, W;
        public Q(double x, double y, double z, double w) { X = x; Y = y; Z = z; W = w; }
        public static Q Identity => new(0, 0, 0, 1);
        public Q Unit()
        {
            var n = Math.Sqrt(X * X + Y * Y + Z * Z + W * W);
            if (n <= 1e-12) throw new ArgumentException("四元数长度为 0");
            return new(X / n, Y / n, Z / n, W / n);
        }
        public Q Inverse() { var q = Unit(); return new(-q.X, -q.Y, -q.Z, q.W); }
        public static Q operator *(Q a, Q b) => new(
            a.W * b.X + a.X * b.W + a.Y * b.Z - a.Z * b.Y,
            a.W * b.Y - a.X * b.Z + a.Y * b.W + a.Z * b.X,
            a.W * b.Z + a.X * b.Y - a.Y * b.X + a.Z * b.W,
            a.W * b.W - a.X * b.X - a.Y * b.Y - a.Z * b.Z);
        public V Rotate(V v)
        {
            var q = Unit(); var xyz = new V(q.X, q.Y, q.Z);
            var t = Cross(xyz, v) * 2;
            return v + t * q.W + Cross(xyz, t);
        }
        public static Q Axis(V axis, double radians)
        {
            var v = axis.Unit() * Math.Sin(radians / 2);
            return new(v.X, v.Y, v.Z, Math.Cos(radians / 2));
        }
    }

    public static double Dot(V a, V b) => a.X * b.X + a.Y * b.Y + a.Z * b.Z;
    public static V Cross(V a, V b) => new(a.Y * b.Z - a.Z * b.Y, a.Z * b.X - a.X * b.Z, a.X * b.Y - a.Y * b.X);
    static double Clamp(double n, double a, double b) => Math.Min(Math.Max(n, a), b);

    public static Q Between(V a, V b, V antiparallelAxis)
    {
        a = a.Unit(); b = b.Unit(); var c = Clamp(Dot(a, b), -1, 1);
        if (c < -1 + 1e-10)
        {
            var axis = (antiparallelAxis - a * Dot(antiparallelAxis, a)).Unit();
            return new(axis.X, axis.Y, axis.Z, 0);
        }
        var v = Cross(a, b);
        return new Q(v.X, v.Y, v.Z, 1 + c).Unit();
    }

    public static Q RestOffset(Q template, Q author, V authorAxis, V authorNormal, V templateDirection, V templateNormal)
    {
        var swing = Between(author.Rotate(authorAxis), templateDirection, templateNormal);
        var direction = templateDirection.Unit();
        var an = swing.Rotate(author.Rotate(authorNormal));
        an = (an - direction * Dot(an, direction)).Unit();
        var tn = (templateNormal - direction * Dot(templateNormal, direction)).Unit();
        var angle = Math.Atan2(Dot(direction, Cross(an, tn)), Clamp(Dot(an, tn), -1, 1));
        return (template.Inverse() * Q.Axis(direction, angle) * swing * author).Unit();
    }

    public readonly struct IK
    {
        public readonly V Elbow, Wrist;
        public readonly double Upper, Lower, Extension, Error;
        public IK(V elbow, V wrist, double upper, double lower, double extension, double error)
        { Elbow = elbow; Wrist = wrist; Upper = upper; Lower = lower; Extension = extension; Error = error; }
    }

    public static IK TwoBone(V shoulder, V target, double upper, double lower, V normal, V restDirection, double stretch)
    {
        if (!shoulder.Finite || !target.Finite || !normal.Finite || !restDirection.Finite ||
            !double.IsFinite(upper) || !double.IsFinite(lower) || !double.IsFinite(stretch) || upper <= 0 || lower <= 0 || stretch < 0)
            throw new ArgumentException("IK 输入必须有限、段长必须大于 0、stretch 必须不小于 0");
        var delta = target - shoulder; var distance = delta.Length;
        var direction = (distance > 1e-10 ? delta : restDirection).Unit();
        var bend = Cross(normal, direction).Unit();
        // 拉伸必须先改变前臂的有效长度再求余弦；只把距离上限放宽会得到 cos > 1。
        var b = lower + Math.Min(Math.Max(distance - upper - lower, 0), (upper + lower) * stretch);
        var d = Clamp(distance, Math.Abs(upper - b), upper + b);
        V elbow, wrist;
        if (d <= 1e-10) { elbow = shoulder + bend * upper; wrist = shoulder; }
        else
        {
            var c = Clamp((upper * upper + d * d - b * b) / (2 * upper * d), -1, 1);
            // 与 Python 同用海伦乘积，避免完全伸直时 1-c*c 的消减误差放大成肘抖动。
            var h = Math.Sqrt(Math.Max(0, (upper + b - d) * (upper + b + d) * (d + upper - b) * (d - upper + b))) / (2 * d);
            elbow = shoulder + direction * (upper * c) + bend * h;
            wrist = shoulder + direction * d;
        }
        return new(elbow, wrist, upper, b, b - lower, (target - wrist).Length);
    }
}
