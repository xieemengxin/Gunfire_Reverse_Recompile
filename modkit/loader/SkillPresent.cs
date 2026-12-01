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
        UiKit.SetText(label, $"{Math.Max(0, dur - (Time.time - t0)):0.0}", "timerbar");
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

    static Camera.CameraCallback preCullCb, postRenderCb;      // 留住转换出来的 il2cpp 委托

    static void Hook()
    {
        if (hooked) return;
        hooked = true;
        try
        {
            // Il2CppSystem.Delegate.Combine 返回的包装对象是 Il2CppSystem.Delegate 类型，C# 强转成 CameraCallback 会抛 InvalidCastException
            // （实机第一轮）；要按 il2cpp 对象的真实类型重新包装：.Cast<T>()
            preCullCb = (Camera.CameraCallback)(Action<Camera>)PreCull;
            postRenderCb = (Camera.CameraCallback)(Action<Camera>)PostRender;
            Camera.onPreCull = Il2CppSystem.Delegate.Combine(Camera.onPreCull, preCullCb).Cast<Camera.CameraCallback>();
            Camera.onPostRender = Il2CppSystem.Delegate.Combine(Camera.onPostRender, postRenderCb).Cast<Camera.CameraCallback>();
            SkillDiag.Log("skill-view-hooked", "skill view hook installed (Camera.onPreCull / onPostRender)", 1);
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

/// <summary>
///     突进结束后的动量保留（WinkPos / JumpAttack 的 carry_ground / carry_air）：平台自己算的一段惯性滑行，不借游戏的受力位移。
///     （CharacterMotionManager.SetMoveByForce 是喷泉 / 跳板的入口：切到 AnimStates.Geyser、改重力比例与最大下落速度，
///     HeroMoveMotor.SetJumpByForce 还会起行为 139，CAction139.Action 给本机英雄播喷泉上冲音——实机空挥冲拳收尾听得到。）
///     滑行速度 = 方向 × v × (1 - t/T)，T = v / GlideDecel（线性减速，曲线见 SkillMath.ThrustState）；每帧的位移在角色控制器的位移入口
///     SuperCharacterController.Move 上加进这一帧的位移（MomentumMovePatch），和移动组件自己算的输入 / 重力位移在同一次模拟里走，
///     所以按着方向键不会被吃掉、撞墙照常沿墙滑、重力照常；不写移动组件的状态，逻辑层只校验位置。
///     起步：朝上冲时竖直分量用 SetVelocity 给上升初速；空中平冲把竖直速度清零（从平飞开始往下掉）。
///     每帧沿滑行方向前探剩余距离：前面有障碍（含空气墙层）时换成"在可走距离内减速到 0"的曲线，平滑收住，不硬撞（逻辑层碰到走不到的位置会拉回）。
/// </summary>
static class Momentum
{
    static bool on;
    static int sid;
    static Vector3 startPos, dir;
    static float t0;
    static float curveSpeed, curveDist, curveStart;     // 当前这条减速曲线（刹车时换一条）：初速、滑行距离、起点时刻
    static IntPtr body;                                  // 本机英雄的角色控制器：只给它加位移
    static bool braked;

    static float Now => Time.time;

    public static void Start(SkillRun run, Vector3 velocity, bool air)
    {
        try
        {
            var motor = CharacterMotionManager.HMMJS;
            var tr = CharacterMotionManager.HeroTran;
            if (motor == null || tr == null) return;
            var flat = new Vector3(velocity.x, 0, velocity.z);
            var vh = flat.magnitude;
            dir = vh > 1e-3f ? flat / vh : Vector3.zero;
            var dist = (float)SkillMath.ThrustDistance(vh);
            if (velocity.y > 0.5f) motor.SetVelocity(new Vector3(0, velocity.y, 0));
            else if (!motor.IsGrounded())
            {
                var movement = motor.movement;
                var v = movement.velocity;
                v.y = 0;
                movement.velocity = v;
            }

            on = vh > 0.5f;
            sid = run.Row.Sid;
            startPos = tr.position;
            t0 = Now;
            curveSpeed = vh;
            curveDist = dist;
            curveStart = t0;
            body = motor.controller.Pointer;
            braked = false;
            SkillDiag.Log($"skill-momentum-{sid}", $"skill momentum start sid={sid} air={air} vh={vh:0.0} vy={velocity.y:0.0} glide-dist={dist:0.0}", 20);
        }
        catch (Exception e)
        {
            on = false;
            SkillDiag.Error("momentum start", e);
        }
    }

    /// <summary>新的受控位移开始时收掉还在的滑行（滑行是叠加的，不收会和突进叠在一起）。</summary>
    public static void Cancel(string why)
    {
        if (on) Finish($"cancel:{why}");
    }

    static void Finish(string why)
    {
        var tr = CharacterMotionManager.HeroTran;
        var flew = tr != null ? new Vector3(tr.position.x - startPos.x, 0, tr.position.z - startPos.z).magnitude : 0;
        SkillDiag.Log($"skill-momentum-end-{sid}", $"skill momentum end sid={sid} why={why} flew={flew:0.0} at={(tr != null ? tr.position.ToString() : "-")} time={Now - t0:0.00} braked={braked}", 20);
        on = false;
    }

    /// <summary>角色控制器这一帧的位移（SuperCharacterController.Move 的入参）加上滑行的这一帧。</summary>
    public static void Apply(SuperCharacterController controller, ref Vector3 move)
    {
        if (!on || controller.Pointer != body) return;
        try
        {
            var (u, _) = SkillMath.ThrustState(curveSpeed, curveDist, Now - curveStart);
            move += dir * (u * Time.deltaTime);
        }
        catch (Exception e)
        {
            on = false;
            SkillDiag.Error("momentum move", e);
        }
    }

    public static void Tick()
    {
        if (!on) return;
        try
        {
            var tr = CharacterMotionManager.HeroTran;
            if (tr == null) { on = false; return; }
            var (u, rest) = SkillMath.ThrustState(curveSpeed, curveDist, Now - curveStart);
            if (u <= 0) { Finish("done"); return; }
            if (u <= 0.05f) return;

            // 还在滑：前面挡住就换成在可走距离内减速到 0 的曲线
            var safe = PathSafety.Clamp(tr.position, dir, rest + 0.3f, out var by);
            if (safe < rest - 0.05f)
            {
                var stop = Math.Max(0.05f, safe);
                curveStart = Now;
                curveSpeed = u;
                curveDist = stop;
                if (!braked) SkillDiag.Log($"skill-momentum-brake-{sid}", $"skill momentum brake sid={sid} by={by} rest={rest:0.0} stop-in={stop:0.0} speed={u:0.0}", 10);
                braked = true;
            }
        }
        catch (Exception e)
        {
            on = false;
            SkillDiag.Error("momentum tick", e);
        }
    }
}

/// <summary>滑行的位移加在角色控制器的位移入口上（见 Momentum）。没有滑行时只是一次判断。</summary>
[HarmonyLib.HarmonyPatch(typeof(SuperCharacterController), nameof(SuperCharacterController.Move), new[] { typeof(Vector3) })]
static class MomentumMovePatch
{
    static void Prefix(SuperCharacterController __instance, ref Vector3 __0) => Momentum.Apply(__instance, ref __0);
}

/// <summary>
///     受控位移的路径安全：出发前沿路径用身体大小的球扫一遍，只看空气墙（不看普通场景——墙、掩体、石头角色控制器自己会挡 / 滑过去，
///     逻辑层同样挡，提前收短反而让冲刺在障碍旁边变得极短，实机出过；也不看敌人——冲拳就是要撞上去），把距离夹到空气墙前。
///     依据：逻辑层移动校验（cl_movectrl/clientctrl.py）对每段位移 Scene_Walk 到客户端位置，被空气墙挡住后下一包起点偏差超容差就 startfail，Stop 并把玩家拉回逻辑位置。
///     Scene_IsSafePos 是另一回事：逻辑层场景盒（区域包围盒的并集），@skill 的受控位移期间运行时 _bounds 放过、结束时不在盒内才拉回，客户端不用管。逻辑层的场景里空气墙是 PhysX 层 PXLAYER_AIRWALL（3），客户端对应的层按名字找。
/// </summary>
static class PathSafety
{
    const float Radius = 0.4f, Margin = 0.5f;
    static int mask;
    static string maskNames = "";

    static IntPtr maskRoot = IntPtr.Zero;
    static bool maskReady;

    /// <summary>
    ///     空气墙所在的层。空气墙层按实物找：地图根（WarSceneManager.MapRoot，游戏 LoadAirWall 从它下面的 "AirWall" 子节点加载空气墙）下所有碰撞体的层；
    ///     再补上名字里有 airwall 的层。换地图（地图根换了）时重算。
    /// </summary>
    public static int Mask
    {
        get
        {
            GameObject root = null;
            try { root = WarSceneManager.MapRoot; }
            catch { }
            var key = root != null ? root.Pointer : IntPtr.Zero;
            if (maskReady && key == maskRoot) return mask;
            maskReady = true;
            maskRoot = key;
            var m = 0;
            var names = new List<string>();
            var air = new List<int>();
            var count = 0;
            try
            {
                var aw = root != null ? root.transform.Find("AirWall") : null;
                if (aw != null)
                {
                    var cols = aw.GetComponentsInChildren<Collider>(true);
                    count = cols.Length;
                    for (var k = 0; k < cols.Length; k++)
                    {
                        var l = cols[k].gameObject.layer;
                        if (!air.Contains(l)) air.Add(l);
                    }
                }
            }
            catch (Exception e)
            {
                SkillDiag.Error("path-safety airwall", e);
            }

            foreach (var l in air)
            {
                m |= 1 << l;
                names.Add($"{l}:{LayerMask.LayerToName(l)}(airwall)");
            }

            for (var l = 0; l < 32; l++)
            {
                var nm = LayerMask.LayerToName(l);
                if (string.IsNullOrEmpty(nm)) continue;
                var low = nm.ToLowerInvariant().Replace(" ", "").Replace("_", "");
                if (low.Contains("airwall"))                   // 只认空气墙；护盾 / 墨墙之类逻辑层不挡人（PXMASK_MOVEBLK 里没有），不算
                {
                    m |= 1 << l;
                    names.Add($"{l}:{nm}");
                }
            }

            mask = m;
            maskNames = string.Join(",", names);
            SkillDiag.Log($"skill-safety-mask-{(long)key}", $"skill path-safety mask=0x{(uint)m:X8} airwall-colliders={count} layers=[{maskNames}]", 4);
            return mask;
        }
    }

    /// <summary>从 origin（脚下，内部抬到胸口高度）沿 dir 走 dist 米，可走多远；挡住时 by 是挡住它的碰撞体（层）。</summary>
    /// <summary>
    ///     从 origin（脚下）沿 dir 走 dist 米，可走多远：用身体大小的胶囊（脚下 0.8 到 1.6 米，最低点离地 0.4 米，台阶不算）扫，头顶净空也就一起查了。
    ///     可站立的面（法线朝上：地面、坡、落点）不算挡——角色控制器会走上去 / 落在上面；出发时已经贴着的碰撞体（distance 0）也不算。
    ///     挡住时 by 是最近那个挡住它的碰撞体与层。
    /// </summary>
    public static float Clamp(Vector3 origin, Vector3 dir, float dist, out string by)
    {
        by = null;
        if (dist <= 0 || dir.sqrMagnitude < 1e-6f || Mask == 0) return dist;
        var d = dir.normalized;
        var p1 = origin + Vector3.up * (0.4f + Radius);
        var p2 = origin + Vector3.up * 1.6f;
        // 游戏里 Physics.CapsuleCastAll 被裁掉了（实机：Method unstripping failed，异常让节点没启用，技能全部没位移没伤害）。
        // 改用游戏里确实保留的 SphereCastAll，在胶囊的下端和上端各扫一次，取最近的阻挡。
        // 路径保护只是保护：自己出任何异常都按"不收短"处理，绝不能让技能放不出来。
        double? best = null;
        Collider bestCol = null;
        try
        {
            for (var pass = 0; pass < 2; pass++)
            {
                var hits = Physics.SphereCastAll(pass == 0 ? p1 : p2, Radius, d, dist, Mask, QueryTriggerInteraction.Ignore);
                for (var k = 0; k < hits.Length; k++)
                {
                    var h = hits[k];
                    if (h.distance <= 0 || SkillMath.IsFloor(h.normal.y)) continue;
                    if (best == null || h.distance < best) { best = h.distance; bestCol = h.collider; }
                }
            }
        }
        catch (Exception e)
        {
            SkillDiag.Log("skill-safety-error", $"skill path-safety error (ignored, distance kept): {e.GetType().Name}: {e.Message}", 2);
            return dist;
        }

        if (best == null) return dist;
        by = bestCol != null ? $"{bestCol.name}(layer {bestCol.gameObject.layer}:{LayerMask.LayerToName(bestCol.gameObject.layer)})" : "collider";
        return (float)SkillMath.SafeDistance(dist, best, Margin);
    }
}

/// <summary>
///     音效步骤的保底与诊断。游戏的音效预制体是 AkGameObj + AkEvent，AkEvent 的触发表里有 "Start" 时由 Start() 把自己排进
///     SoundEffectManager 的待触发表、在 LateUpdate 里 Post（ExecTrigger）。两种情况会不响：
///     ① DYResourceManager.CreateObjectAsync 第一次加载某个资源走异步，先返回一个空的占位物体（没有 AkEvent），资源到了才补上；
///     ② 从对象池克隆出来的物体 Start() 早已跑过，不会再触发。
///     这里在之后几帧看 AkEvent：游戏已经 Post 过（playingId != 0）就不管；还没有就自己 ExecTrigger() 一次（与游戏同一个入口）。
///     日志记下每个音效最后怎样了：game（游戏自己放了）/ posted（我们补放，playingId=…；0 = Wwise 没接受：事件不在已加载的音效包里）/ no-akevent / gone。
/// </summary>
static class SoundWatch
{
    sealed class Item
    {
        public int Sid;
        public string Path;
        public Transform Obj;
        public float T0;
        public int Frames;
    }

    static readonly List<Item> items = new();

    public static void Add(int sid, string path, Transform obj)
    {
        if (obj == null)
        {
            SkillDiag.Log($"skill-sound-result-{sid}-{path}-null", $"skill sound result sid={sid} path={path} result=no-object", 10);
            return;
        }

        if (items.Count > 24) items.RemoveAt(0);
        items.Add(new Item { Sid = sid, Path = path, Obj = obj, T0 = Time.time });
    }

    public static void Tick()
    {
        for (var k = items.Count - 1; k >= 0; k--)
        {
            var it = items[k];
            string result = null;
            try
            {
                it.Frames++;
                if (it.Obj == null) result = "gone";
                else
                {
                    var ev = it.Obj.GetComponent<AkEvent>();
                    if (ev == null)
                    {
                        if (Time.time - it.T0 > 1.5f) result = "no-akevent(placeholder never filled)";
                    }
                    else if (ev.playingId != 0) result = $"game playingId={ev.playingId}";
                    else if (it.Frames >= 3)
                    {
                        ev.ExecTrigger();
                        result = $"posted playingId={ev.playingId}{(ev.playingId == 0 ? " (wwise refused: event not in a loaded bank?)" : "")}";
                    }
                }
            }
            catch (Exception e)
            {
                result = "error " + e.Message;
            }

            if (result == null) continue;
            items.RemoveAt(k);
            SkillDiag.Log($"skill-sound-result-{it.Sid}-{it.Path}-{result.Split(' ')[0]}", $"skill sound result sid={it.Sid} path={it.Path} result={result} after={it.Frames}f", 10);
        }
    }
}

/// <summary>
///     按住蓄力 / 瞄准期间的减速（@skill(hold_move_scale=) / aim={"move_scale": …}）。用游戏自己的移速入口 HMMJS.SetSpeed（游戏的"专注"减速
///     ConcentrationStatu 同样是 SetSpeed(倍数 × 基础速度)、结束 SetSpeed(基础速度)）。每次按住一份倍数（PresentOwners.Slow），全部相乘、
///     乘在游戏此刻的速度上（GetHeroSpeed）：游戏自己写了速度（属性变化、专注开始 / 结束）时按新的游戏速度再乘上份额，没写就不写——不每帧覆盖游戏的减速；
///     撤销只除掉自己的份额，最后一份撤掉时回到游戏此刻的速度（不写回过期的值）。逻辑层普通 MOVE 不校验速度（见路径安全一节）。
///     任何退出路径都撤：松开释放、取消、被顶替、换绑（换形态 / 换英雄 / 新的一局），以及按住已经不在（死亡、打断等）时 Tick 收掉。
/// </summary>
static class HoldSlow
{
    static SpeedShares M => PresentOwners.Slow;

    static double Current(out HeroMoveState.HeroMoveMotor motor)
    {
        motor = CharacterMotionManager.HMMJS;
        try { return motor != null ? motor.GetHeroSpeed() : -1; }
        catch { return -1; }
    }

    static void Write(HeroMoveState.HeroMoveMotor motor, double? speed)
    {
        if (speed is not double v || motor == null) return;
        try { motor.SetSpeed((float)v); }
        catch (Exception e) { SkillDiag.Error("hold slow set-speed", e); }
    }

    public static void On(HoldToken owner, SkillRow row)
    {
        var s = SkillMath.HoldMoveScale(row);
        if (s >= 0.999) return;
        var cur = Current(out var motor);
        if (cur <= 0 || motor == null) return;
        var w = M.Add(owner, s, cur);
        Write(motor, w);
        SkillDiag.Log($"skill-slow-on-{row.Sid}", $"skill slow on sid={row.Sid} owner={owner} scale={s:0.00} game={M.GameSpeed:0.00} speed={w ?? cur:0.00} shares={M.Count}", 20);
    }

    public static void Off(object owner, string why)
    {
        if (owner == null || !M.Contains(owner)) return;
        var cur = Current(out var motor);
        var game = M.GameSpeed;
        var w = M.Remove(owner, cur);
        Write(motor, w);
        SkillDiag.Log($"skill-slow-off-{owner}-{why}", $"skill slow off owner={owner} why={why} game={(w is null ? cur : game):0.00} speed={w ?? cur:0.00}{(w is null ? " (game already wrote its own speed)" : "")} shares={M.Count}", 20);
    }

    public static void Clear(string why)
    {
        foreach (var o in M.Owners) Off(o, why);
    }

    /// <summary>每帧：按住已经不在的份额撤掉；游戏写了自己的速度就按它重乘（没写不动）。</summary>
    public static void Tick(Func<object, bool> alive)
    {
        if (M.Count == 0) return;
        foreach (var o in M.Owners)
            if (!alive(o)) Off(o, "not-holding");
        if (M.Count == 0) return;
        var cur = Current(out var motor);
        var w = M.Observe(cur);
        if (w == null) return;
        Write(motor, w);
        SkillDiag.Log("skill-slow-follow", $"skill slow follow game={M.GameSpeed:0.00} speed={w:0.00} shares={M.Count} (game wrote its own speed: kept, ours multiplied on top)", 20);
    }
}
