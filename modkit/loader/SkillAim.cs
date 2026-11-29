// 落点圈（Timer mark>0）与节点确认键（Timer confirm）：只在施放者自己的客户端。
// 落点圈：LineRenderer 画的地面圆，每帧跟着准星落点（GetSceneCenterPosition，离自己太远时水平拉回 mark_range 以内，再 GetGroundPos 贴地），
// 节点结束时定下（SkillRun.MarkPoint），JumpAttack toward="mark" 朝它冲刺。日志关键字 GFDIAG skill mark。
using System;
using SkillBolt;
using UnityEngine;

namespace GFMod.Loader;

static class MarkRing
{
    const int Segments = 48;
    public static SkillRun Owner;
    public static Vector3 Point;
    static TimerCartoon cartoon;
    static float radius, range;
    static GameObject go;
    static LineRenderer line;

    public static void Show(SkillRun run, TimerCartoon t, float r, float maxRange)
    {
        try
        {
            Owner = run;
            cartoon = t;
            radius = r;
            range = maxRange;
            if (go == null)
            {
                go = new GameObject("gfmod_mark_ring");
                UnityEngine.Object.DontDestroyOnLoad(go);
                line = go.AddComponent<LineRenderer>();
                line.useWorldSpace = true;
                line.loop = true;
                line.positionCount = Segments;
                line.widthMultiplier = 0.12f;
                string used = null;
                foreach (var name in new[] { "Sprites/Default", "UI/Default", "Unlit/Color" })
                {
                    var sh = Shader.Find(name);
                    if (sh == null) continue;
                    line.material = new Material(sh);
                    used = name;
                    break;
                }

                var c = new Color(1f, 0.55f, 0.1f, 0.9f);
                line.startColor = c;
                line.endColor = c;
                SkillDiag.Log("skill-mark-shader", $"skill mark ring created shader={used ?? "(none: default material)"}", 3);
            }

            go.SetActive(true);
            Place();
            SkillDiag.Log("skill-mark-show-" + run.Row.Sid, $"skill mark show sid={run.Row.Sid} radius={r:0.0} range={maxRange:0.0} at={Point}", 10);
        }
        catch (Exception e)
        {
            SkillDiag.Error("mark show", e);
        }
    }

    static void Place()
    {
        var skill = Owner.Skill;
        var self = CArgBase.CrtArgSelfPos(skill);
        var aim = CArgBase.GetSceneCenterPosition(skill, cartoon, false);
        var (x, z) = SkillMath.ClampHorizontal(self.x, self.z, aim.x, aim.z, range);
        Point = CArgBase.GetGroundPos(skill, new Vector3((float)x, Math.Max(aim.y, self.y) + 0.5f, (float)z));
        for (var k = 0; k < Segments; k++)
        {
            var a = k * Mathf.PI * 2f / Segments;
            line.SetPosition(k, Point + new Vector3(Mathf.Cos(a) * radius, 0.05f, Mathf.Sin(a) * radius));
        }
    }

    public static void Tick()
    {
        if (Owner == null) return;
        if (Owner.Finished)
        {
            Hide("finished");
            return;
        }

        try { Place(); }
        catch (Exception e)
        {
            SkillDiag.Error("mark tick", e);
            Hide("error");
        }
    }

    public static void Hide(string why)
    {
        if (Owner != null) SkillDiag.Log("skill-mark-hide-" + why, $"skill mark hide why={why} at={Point}", 10);
        Owner = null;
        cartoon = null;
        try { if (go != null) go.SetActive(false); }
        catch { }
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

    public static void Disarm(SkillRun run)
    {
        if (Run != run) return;
        Run = null;
        Key = null;
    }
}
