// 只在施放者自己的客户端的表现：曳光（tracer 步骤）、Timer 节点的倒计时条（progress）、俯视镜头（view="topdown"）。都不影响逻辑层与命中。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

/// <summary>曳光：一道从手的位置（屏幕右下）飞向终点的短光线，头部在 time 内到达终点，尾部随后跟上并淡出。纯表现，命中是瞬时的。</summary>
static class Tracer
{
    sealed class Shot
    {
        public LineRenderer Line;
        public Vector3 From, To;
        public float T0, Dur;
        public Color Col;
    }

    static readonly List<Shot> live = new();
    static readonly Stack<LineRenderer> pool = new();
    static Material mat;

    /// <summary>手的位置：主相机视口右下（0.72, 0.28）前方 0.6 米。</summary>
    public static Vector3 Muzzle()
    {
        var cam = CameraManager.MainCameraCom ?? Camera.main;
        if (cam == null) return CharacterMotionManager.HeroTran != null ? CharacterMotionManager.HeroTran.position + Vector3.up * 1.4f : Vector3.zero;
        return cam.ViewportToWorldPoint(new Vector3(0.72f, 0.28f, 0.6f));
    }

    public static void Fire(Vector3 from, Vector3 to, float time, float width, Color col)
    {
        try
        {
            LineRenderer line;
            if (pool.Count > 0) line = pool.Pop();
            else
            {
                var go = new GameObject("gfmod_tracer");
                UnityEngine.Object.DontDestroyOnLoad(go);
                line = go.AddComponent<LineRenderer>();
                line.useWorldSpace = true;
                line.positionCount = 2;
                if (mat == null)
                {
                    var sh = Shader.Find("Sprites/Default") ?? Shader.Find("UI/Default");
                    if (sh != null) mat = new Material(sh);
                }

                if (mat != null) line.material = mat;
            }

            line.widthMultiplier = width;
            line.gameObject.SetActive(true);
            live.Add(new Shot { Line = line, From = from, To = to, T0 = Time.time, Dur = Math.Max(0.02f, time), Col = col });
            SkillDiag.Log("skill-tracer", $"skill tracer from={from} to={to} time={time:0.00}", 10);
        }
        catch (Exception e)
        {
            SkillDiag.Error("tracer", e);
        }
    }

    public static void Tick()
    {
        var now = Time.time;
        for (var k = live.Count - 1; k >= 0; k--)
        {
            var s = live[k];
            var u = (now - s.T0) / s.Dur;                       // 0..1 头部飞行，1..2 尾部跟上
            if (u >= 2f)
            {
                s.Line.gameObject.SetActive(false);
                pool.Push(s.Line);
                live.RemoveAt(k);
                continue;
            }

            var head = Vector3.Lerp(s.From, s.To, Mathf.Clamp01(u));
            var tail = Vector3.Lerp(s.From, s.To, Mathf.Clamp01(u - 0.6f));
            s.Line.SetPosition(0, tail);
            s.Line.SetPosition(1, head);
            var a = u < 1f ? 1f : 2f - u;
            var c = new Color(s.Col.r, s.Col.g, s.Col.b, a);
            s.Line.startColor = new Color(c.r, c.g, c.b, a * 0.2f);
            s.Line.endColor = c;
        }
    }
}

/// <summary>Timer 节点的倒计时条（progress=True）：屏幕中下方一条，随时间缩短。</summary>
static class TimerBar
{
    const float Width = 360f, Height = 12f;
    static SkillRun owner;
    static float t0, dur;
    static Canvas canvas;
    static RectTransform fill;
    static Text label;

    public static void Show(SkillRun run, float seconds)
    {
        try
        {
            owner = run;
            t0 = Time.time;
            dur = Math.Max(0.05f, seconds);
            if (canvas == null)
            {
                canvas = UiKit.NewOverlayCanvas("gfmod_timerbar", 6);
                var root = UiKit.NewRect(canvas.transform, "bar", new Vector2(Width, Height), Vector2.zero);
                root.anchorMin = root.anchorMax = new Vector2(0.5f, 0f);
                root.pivot = new Vector2(0.5f, 0f);
                root.anchoredPosition = new Vector2(0, 230);
                UiKit.NewImage(root, "back", null, new Color(0f, 0f, 0f, 0.6f), new Vector2(Width, Height), Vector2.zero);
                fill = UiKit.NewImage(root, "fill", null, new Color(0.35f, 0.75f, 1f, 0.95f), new Vector2(Width, Height), Vector2.zero).rectTransform;
                fill.pivot = new Vector2(0f, 0.5f);
                fill.anchoredPosition = new Vector2(-Width / 2, 0);
                label = UiKit.NewText(root, "label", "", 16, Color.white, new Vector2(Width, 20), new Vector2(0, 18), TextAnchor.LowerCenter);
            }

            canvas.gameObject.SetActive(true);
            SkillDiag.Log("skill-timerbar-" + run.Row.Sid, $"skill timerbar show sid={run.Row.Sid} time={seconds:0.00}", 10);
        }
        catch (Exception e)
        {
            SkillDiag.Error("timerbar", e);
        }
    }

    public static void Hide(SkillRun run)
    {
        if (owner != run) return;
        owner = null;
        if (canvas != null) canvas.gameObject.SetActive(false);
    }

    public static void Tick()
    {
        if (owner == null || canvas == null) return;
        if (owner.Finished)
        {
            Hide(owner);
            return;
        }

        var r = (float)SkillMath.Remaining01(t0, dur, Time.time);
        fill.sizeDelta = new Vector2(Width * r, Height);
        label.text = $"{Math.Max(0, dur - (Time.time - t0)):0.0}";
    }
}

/// <summary>
///     俯视镜头（Timer view="topdown"）：只改"画面从哪里看"——在主相机渲染前（Camera.onPreCull）把它挪到落点正上方偏后、看向落点，
///     渲染后（onPostRender）还原，游戏自己的第一人称镜头与准星射线不受影响（落点仍按第一人称的准星算，俯视画面始终以落点为中心）。
///     view_key 在俯视与第一人称之间切换。
/// </summary>
static class CameraRig
{
    static SkillRun owner;
    static float height;
    public static bool On;
    static bool hooked;
    static Vector3 savedPos;
    static Quaternion savedRot;
    static bool saved;

    public static bool Active => owner != null && On && !owner.Finished;

    public static void Begin(SkillRun run, float h)
    {
        owner = run;
        height = h;
        On = true;
        Hook();
        SkillDiag.Log("skill-view-" + run.Row.Sid, $"skill view topdown sid={run.Row.Sid} height={h:0.0}", 10);
    }

    public static void Toggle()
    {
        if (owner == null) return;
        On = !On;
        SkillDiag.Log("skill-view-toggle-" + On, $"skill view toggle topdown={On}", 10);
    }

    public static void End(SkillRun run, string why)
    {
        if (owner != run) return;
        owner = null;
        On = false;
        SkillDiag.Log("skill-view-end-" + why, $"skill view end why={why}", 10);
    }

    static void Hook()
    {
        if (hooked) return;
        hooked = true;
        try
        {
            Camera.onPreCull = (Camera.CameraCallback)Il2CppSystem.Delegate.Combine(Camera.onPreCull, (Camera.CameraCallback)(Action<Camera>)PreCull);
            Camera.onPostRender = (Camera.CameraCallback)Il2CppSystem.Delegate.Combine(Camera.onPostRender, (Camera.CameraCallback)(Action<Camera>)PostRender);
        }
        catch (Exception e)
        {
            SkillDiag.Error("view hook", e);
        }
    }

    static void PreCull(Camera cam)
    {
        try
        {
            if (!Active || cam == null || cam != CameraManager.MainCameraCom) return;
            var tr = cam.transform;
            savedPos = tr.position;
            savedRot = tr.rotation;
            saved = true;
            var target = AimIndicator.Point;
            var f = new Vector3(tr.forward.x, 0, tr.forward.z);
            f = f.sqrMagnitude > 1e-6f ? f.normalized : Vector3.forward;
            var (x, y, z) = SkillMath.TopdownCamera(target.x, target.y, target.z, f.x, f.z, height, height * 0.45);
            var pos = new Vector3((float)x, (float)y, (float)z);
            tr.position = pos;
            tr.rotation = Quaternion.LookRotation(target - pos, f);
        }
        catch (Exception e)
        {
            SkillDiag.Error("view precull", e);
        }
    }

    static void PostRender(Camera cam)
    {
        try
        {
            if (!saved || cam == null || cam != CameraManager.MainCameraCom) return;
            saved = false;
            cam.transform.position = savedPos;
            cam.transform.rotation = savedRot;
        }
        catch (Exception e)
        {
            SkillDiag.Error("view postrender", e);
        }
    }
}
