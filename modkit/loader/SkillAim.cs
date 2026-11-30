// 落点指示器（通用）：只在施放者自己的客户端。两种来源共用一套：
//   * 技能的 aim（@skill(aim=...)）：按住键时预览（技能还没放、没有技能对象），松开时定下落点交给技能；
//   * Timer 节点的 mark（悬停选点）：节点期间显示，节点结束时定下落点。
// 落点：镜头中心射线打地面（掩码同游戏的落地检测 0xC1000001：层 0 / 24 / 30 / 31），离自己水平超过最远距离时拉回，指向天空时取准星水平方向最远处；
// 再从上方向下打一条射线贴地。画法：优先用原版落点预制体 Res/Effects/Prefabs/common/landing_point（投掷物落点用的，按半径缩放）做地面效果，
// 再用 LineRenderer 画精确的范围边界（圆 / 扇形）与从自己指向落点的线（aim={"line": False} / Timer 的 mark_line = False 不画这条线，只画落点区域）。
// 取不到预制体时只用 LineRenderer。日志关键字 GFDIAG skill aim。
// 落点交给 SkillRun.MarkPoint，JumpAttack(toward="mark") 朝它冲刺。
using System;
using System.Collections.Generic;
using SkillBolt;
using UnityEngine;

namespace GFMod.Loader;

static class AimIndicator
{
    const string PrefabPath = "Res/Effects/Prefabs/common/landing_point";
    const int GroundMask = Spec.Client.SceneMask;
    const int CircleSegments = 48, ArcSegments = 24;

    // 当前显示的是谁的：预览（技能的 aim，每次按住一份，显示栈顶；PresentOwners.cs AimPreviews）或落点圈（Timer mark）
    static readonly AimPreviews previews = new();
    public static SkillRun MarkOwner;
    static float radius, range, angle, inner;
    static bool sector, arc, cone, showLine = true;
    static float near;
    static GameObject fillGo;
    static Mesh fillMesh;
    public static Vector3 Point;
    public static Vector3 Facing = Vector3.forward;

    static Transform prefab;
    static bool prefabTried;
    static GameObject lineGo;
    static LineRenderer edge, arrow;

    public static bool Previewing => previews.Count > 0;

    static void ConfigureFor(SkillRow row)
    {
        cone = row.Aim.Shape == "cone";
        near = (float)row.Aim.Near;
        showLine = row.Aim.Line;
        Configure((float)row.Aim.Radius, (float)row.Aim.MaxRange, (float)row.Aim.Angle, row.Aim.Shape == "sector", row.Aim.Shape == "arc", (float)row.Aim.Inner);
    }

    /// <summary>开始一次按住的预览（owner = 这次按住）：显示它（压在之前的预览上面）。</summary>
    public static void BeginPreview(object owner, SkillRow row)
    {
        previews.Begin(owner, row, Time.time);
        ConfigureFor(row);
        SkillDiag.Log("skill-aim-begin-" + row.Sid, $"skill aim preview sid={row.Sid} owner={owner} shape={row.Aim.Shape} radius={row.Aim.Radius:0.0} range={row.Aim.MaxRange:0.0} line={showLine} prefab={(prefab != null)} previews={previews.Count}", 10);
    }

    /// <summary>
    ///     结束 owner 的预览；fire 时按它自己的设定（射程、轻点）返回落点（按住不到 tap_time 秒 = 轻点：准星水平方向 max_range × tap）。
    ///     还有别的按住的预览时换回它（栈顶），没有就隐藏（落点圈在用时除外）。
    /// </summary>
    public static Vector3? EndPreview(object owner, bool fire, string why)
    {
        var p = owner != null ? previews.End(owner) : null;
        if (p == null) return null;
        var row = p.Row;
        Vector3? result = null;
        if (fire)
        {
            ConfigureFor(row);
            var held = Time.time - (float)p.Start;
            var tap = held < row.Aim.TapTime;
            if (Place(tap, (float)row.Aim.Tap)) result = Point;
            SkillDiag.Log($"skill-aim-fire-{row.Sid}-{tap}", $"skill aim fire sid={row.Sid} owner={owner} held={held:0.00} tap={tap} point={Point} dist={Flat(Point - Self()).magnitude:0.0}", 20);
        }
        else SkillDiag.Log($"skill-aim-cancel-{row.Sid}-{why}", $"skill aim cancel sid={row.Sid} owner={owner} why={why}", 10);

        var top = previews.Top;
        if (top != null) ConfigureFor(top.Row);
        else if (MarkOwner == null) SetVisible(false);
        return result;
    }

    /// <summary>换绑 / 重置：全部预览结束（不取落点）。</summary>
    public static void EndAllPreviews(string why)
    {
        if (previews.Count == 0) return;
        previews.Clear();
        if (MarkOwner == null) SetVisible(false);
        SkillDiag.Log($"skill-aim-clear-{why}", $"skill aim clear-previews why={why}", 10);
    }

    public static void BeginMark(SkillRun run, float r, float maxRange, bool line = true)
    {
        MarkOwner = run;
        cone = false;
        showLine = line;
        Configure(r, maxRange, 360f, false, false, 0f);
        SkillDiag.Log("skill-aim-mark-" + run.Row.Sid, $"skill aim mark sid={run.Row.Sid} radius={r:0.0} range={maxRange:0.0} line={showLine} prefab={(prefab != null)} at={Point}", 10);
    }

    public static Vector3? EndMark(SkillRun run, string why)
    {
        if (MarkOwner != run) return null;
        MarkOwner = null;
        SetVisible(false);
        SkillDiag.Log($"skill-aim-mark-end-{run.Row.Sid}-{why}", $"skill aim mark-end sid={run.Row.Sid} why={why} point={Point}", 10);
        return Point;
    }

    public static void Tick()
    {
        if (MarkOwner != null && MarkOwner.Finished) EndMark(MarkOwner, "finished");
        if (previews.Count == 0 && MarkOwner == null) return;
        try { Place(false, 0f); }
        catch (Exception e)
        {
            SkillDiag.Error("aim tick", e);
            previews.Clear();
            MarkOwner = null;
            SetVisible(false);
        }
    }

    // ---- 计算 ----
    static Vector3 Self()
    {
        var t = CharacterMotionManager.HeroTran;
        return t != null ? t.position : Vector3.zero;
    }

    static Vector3 Flat(Vector3 v) => new(v.x, 0, v.z);

    static bool Place(bool tap, float tapRatio)
    {
        var self = Self();
        var cam = CameraManager.MainCameraCom ?? Camera.main;
        Vector3 fwd;
        (double, double)? hit = null;
        var hitY = self.y;
        if (cam != null)
        {
            var ray = cam.ViewportPointToRay(new Vector3(0.5f, 0.5f, 0f));
            fwd = ray.direction;
            if (Physics.Raycast(ray, out var h, range * 3f + 20f, GroundMask))
            {
                hit = (h.point.x, h.point.z);
                hitY = h.point.y;
            }
        }
        else fwd = CharacterMotionManager.HeroTran != null ? CharacterMotionManager.HeroTran.forward : Vector3.forward;

        var (x, z) = SkillMath.AimPoint(self.x, self.z, hit, fwd.x, fwd.z, range, tap, tapRatio);
        var top = new Vector3((float)x, Math.Max(self.y, hitY) + 3f, (float)z);
        Point = Physics.Raycast(top, Vector3.down, out var g, 60f, GroundMask) ? g.point : new Vector3((float)x, self.y, (float)z);
        var face = Flat(Point - self);
        Facing = face.sqrMagnitude > 0.25f ? face.normalized : (Flat(fwd).sqrMagnitude > 1e-6f ? Flat(fwd).normalized : Vector3.forward);
        Draw(self);
        return true;
    }

    // ---- 画 ----
    static void Configure(float r, float maxRange, float ang, bool isSector, bool isArc, float innerR)
    {
        radius = r;
        range = maxRange;
        angle = ang;
        sector = isSector;
        arc = isArc;
        inner = Math.Max(0, Math.Min(innerR, r - 0.1f));
        EnsureObjects();
        SetVisible(true);
        try { Place(false, 0f); }
        catch (Exception e) { SkillDiag.Error("aim place", e); }
    }

    static void EnsureObjects()
    {
        if (!prefabTried)
        {
            prefabTried = true;
            try
            {
                prefab = ObjectPoolManager.Instance?.CreatePersistGameObject(PrefabPath);
                if (prefab != null) UnityEngine.Object.DontDestroyOnLoad(prefab.gameObject);
                SkillDiag.Log("skill-aim-prefab", $"skill aim prefab {PrefabPath} loaded={(prefab != null ? "yes" : "no")}", 3);
            }
            catch (Exception e)
            {
                prefab = null;
                SkillDiag.Log("skill-aim-prefab", $"skill aim prefab {PrefabPath} failed: {e.Message} (line ring only)", 3);
            }
        }

        if (fillGo == null)
        {
            // 扇形 / 环扇的半透明填充（原版落点预制体只有圆形；风格取同样的蓝色）
            fillGo = new GameObject("gfmod_aim_fill");
            UnityEngine.Object.DontDestroyOnLoad(fillGo);
            fillMesh = new Mesh();
            fillGo.AddComponent<MeshFilter>().mesh = fillMesh;
            var mr = fillGo.AddComponent<MeshRenderer>();
            var sh = Shader.Find("Sprites/Default") ?? Shader.Find("UI/Default");
            if (sh != null) mr.material = new Material(sh) { color = new Color(0.25f, 0.6f, 1f, 0.35f) };
            fillGo.SetActive(false);
        }

        if (lineGo != null) return;
        lineGo = new GameObject("gfmod_aim_indicator");
        UnityEngine.Object.DontDestroyOnLoad(lineGo);
        edge = NewLine(lineGo, "edge", new Color(1f, 0.55f, 0.1f, 0.95f), 0.1f);
        var arrowGo = new GameObject("arrow");
        arrowGo.transform.SetParent(lineGo.transform, false);
        arrow = NewLine(arrowGo, "arrow", new Color(1f, 0.85f, 0.3f, 0.7f), 0.06f);
    }

    static LineRenderer NewLine(GameObject go, string what, Color c, float width)
    {
        var line = go.AddComponent<LineRenderer>();
        line.useWorldSpace = true;
        line.widthMultiplier = width;
        string used = null;
        foreach (var name in new[] { "Sprites/Default", "UI/Default", "Unlit/Color" })
        {
            var sh = Shader.Find(name);
            if (sh == null) continue;
            line.material = new Material(sh);
            used = name;
            break;
        }

        line.startColor = c;
        line.endColor = c;
        SkillDiag.Log("skill-aim-line-" + what, $"skill aim line {what} shader={used ?? "(none: default material)"}", 3);
        return line;
    }

    /// <summary>填充网格：外环与内环之间的三角带（内半径 0 时退化成扇形）。</summary>
    static void FillRing(List<(double X, double Z)> outerPts, List<(double X, double Z)> innerPts, float y)
    {
        if (fillMesh == null) return;
        var n = outerPts.Count;
        var verts = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Vector3>(n * 2);
        for (var k = 0; k < n; k++)
        {
            verts[k] = Point + new Vector3((float)outerPts[k].X, y - 0.01f, (float)outerPts[k].Z);
            verts[n + k] = Point + new Vector3((float)innerPts[k].X, y - 0.01f, (float)innerPts[k].Z);
        }

        var tris = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<int>((n - 1) * 6);
        for (var k = 0; k < n - 1; k++)
        {
            tris[k * 6] = k;
            tris[k * 6 + 1] = k + 1;
            tris[k * 6 + 2] = n + k;
            tris[k * 6 + 3] = k + 1;
            tris[k * 6 + 4] = n + k + 1;
            tris[k * 6 + 5] = n + k;
        }

        fillMesh.Clear();
        fillMesh.vertices = verts;
        fillMesh.triangles = tris;
        fillMesh.RecalculateBounds();
    }

    static void SetVisible(bool on)
    {
        try
        {
            if (lineGo != null) lineGo.SetActive(on);
            if (arrow != null) arrow.gameObject.SetActive(on && showLine);      // 指向线单独开关（只画落点区域时整条隐藏）
            var filled = sector || arc || cone;             // 圆形用原版预制体；扇形 / 环扇 / cone 用自己的网格（形状与命中区域一致）
            if (prefab != null) prefab.gameObject.SetActive(on && !filled);
            if (fillGo != null) fillGo.SetActive(on && filled);
        }
        catch { }
    }

    static void Draw(Vector3 self)
    {
        var y = 0.06f;
        if (cone)
        {
            var facingC = Math.Atan2(Facing.x, Facing.z);
            var pts = SkillMath.ConeOutline(radius, angle, near, facingC, ArcSegments);
            edge.positionCount = pts.Count + 1;              // 首尾相接自己补一点（LineRenderer.loop 在游戏里被裁掉了）
            for (var k = 0; k <= pts.Count; k++) edge.SetPosition(k, Point + new Vector3((float)pts[k % pts.Count].X, y, (float)pts[k % pts.Count].Z));
            var closed = new List<(double X, double Z)>(pts) { pts[0] };
            var zeros = new List<(double X, double Z)>();
            for (var k = 0; k < closed.Count; k++) zeros.Add((0, 0));
            FillRing(closed, zeros, y);
        }
        else if (arc)
        {
            var facingA = Math.Atan2(Facing.x, Facing.z);
            var (outerPts, innerPts) = SkillMath.ArcRing(inner, radius, angle, facingA, ArcSegments);
            edge.positionCount = outerPts.Count + innerPts.Count + 1;
            for (var k = 0; k < outerPts.Count; k++) edge.SetPosition(k, Point + new Vector3((float)outerPts[k].X, y, (float)outerPts[k].Z));
            for (var k = 0; k < innerPts.Count; k++)
            {
                var q = innerPts[innerPts.Count - 1 - k];
                edge.SetPosition(outerPts.Count + k, Point + new Vector3((float)q.X, y, (float)q.Z));
            }

            edge.SetPosition(outerPts.Count + innerPts.Count, Point + new Vector3((float)outerPts[0].X, y, (float)outerPts[0].Z));

            FillRing(outerPts, innerPts, y);
        }
        else if (sector && angle < 359f)
        {
            var facing = Math.Atan2(Facing.x, Facing.z);
            var pts = SkillMath.SectorOutline(radius, angle, facing, ArcSegments);
            edge.positionCount = pts.Count;
            for (var k = 0; k < pts.Count; k++) edge.SetPosition(k, Point + new Vector3((float)pts[k].X, y, (float)pts[k].Z));
            var (o2, i2) = SkillMath.ArcRing(0, radius, angle, facing, ArcSegments);
            FillRing(o2, i2, y);
        }
        else
        {
            edge.positionCount = CircleSegments + 1;
            for (var k = 0; k <= CircleSegments; k++)
            {
                var a = k * Mathf.PI * 2f / CircleSegments;
                edge.SetPosition(k, Point + new Vector3(Mathf.Sin(a) * radius, y, Mathf.Cos(a) * radius));
            }
        }

        if (showLine)
        {
            arrow.positionCount = 2;
            arrow.SetPosition(0, new Vector3(self.x, Point.y + y, self.z));
            arrow.SetPosition(1, Point + new Vector3(0, y, 0));
        }

        if (prefab != null)
        {
            prefab.position = Point + new Vector3(0, 0.02f, 0);
            prefab.localScale = new Vector3(radius * 2f, 1f, radius * 2f);      // 预制体约半径 0.5（推测）：缩放 = 2 × 半径；精确边界看 LineRenderer
        }
    }
}

/// <summary>
///     仪表量（@skill(gauges=)）的客户端取值：本机现量输入、按 GaugeMath 的同一条曲线换算（准星显示用，不走网络；逻辑层结算时按同一条曲线算权威值）。
///     离地高度：英雄脚下（CharacterMotionManager.HeroTran，SuperCharacterController 的根在脚底）往上 ProbeUp 处竖直向下打射线，
///     掩码同游戏的落地检测 0xC1000001（客户端 SkillBolt.CArgBase.GetGroundPos 0x181318de0 同一个掩码），最远 ProbeMax 米。
/// </summary>
static class ClientGauges
{
    const int GroundMask = Spec.Client.SceneMask;

    public static double Height()
    {
        var t = CharacterMotionManager.HeroTran;
        if (t == null) return 0;
        var from = t.position + Vector3.up * (float)GaugeMath.ProbeUp;
        double? dist = Physics.Raycast(from, Vector3.down, out var hit, (float)GaugeMath.ProbeMax, GroundMask) ? hit.distance : null;
        return GaugeMath.HeightFromProbe(dist);
    }

    /// <summary>输入的当前值：height = 离地高度，charge = 这个技能正在按住的蓄力比例（没在按住为 0）。</summary>
    public static double Input(GaugeSpec g, double charge) => g.From == "charge" ? charge : Height();

    public static double Value(GaugeSpec g, double charge, out double input)
    {
        input = Input(g, charge);
        return GaugeMath.Curve(g.Curve, input);
    }
}

/// <summary>节点的确认键：悬停 / 选点时按它让 Timer 提前结束（这一下不交给原版、也不触发这个键上绑的技能）。</summary>
static class SkillConfirm
{
    public static SkillRun Run;
    public static int Node;
    public static string Key;

    public static void Arm(SkillRun run, int node, string key)
    {
        Run = run;
        Node = node;
        Key = key;
        SkillDiag.Log($"skill-confirm-arm-{run.Row.Sid}-{node}", $"skill confirm armed sid={run.Row.Sid} node={node} key={key}", 10);
    }

    public static SkillRun ViewRun;
    public static string ViewKey;

    public static void ArmView(SkillRun run, string key)
    {
        ViewRun = run;
        ViewKey = key;
        SkillDiag.Log($"skill-view-arm-{run.Row.Sid}", $"skill view-key armed sid={run.Row.Sid} key={key}", 10);
    }

    public static void Disarm(SkillRun run)
    {
        if (ViewRun == run)
        {
            ViewRun = null;
            ViewKey = null;
        }

        if (Run != run) return;
        Run = null;
        Key = null;
    }
}
