// 形态准星（@mode(crosshair={"style": "ring", "skill": SID, "segments": "charges", ...})）：进入形态时隐藏原版武器准星、显示 mod 准星，退出时还原。
//
// 原版准星（IDA：HeroEquipWeapon.SwitchSight / HideSightUI / ShowSightUI / SetSightParentActive、UI.CUIManager.SetSightCanvasActive / SetAllCanvasEnabled）：
//   按手持武器的外形实例化 Res/UI/War/Prefabs/Sight/Panel_Sight<皮肤准星号>，挂在 HeroEquipWeapon.m_SightParent（= CUIManager.SightCanvas 的 transform）下，
//   存进 m_weaponSightDict[客户端位置]；别的位置的面板 SetActive(false)。原版的显隐有四层：
//     1) SightCanvas 这个 Canvas 的 enabled（SetSightCanvasActive / SetAllCanvasEnabled：隐藏 UI、过场等）；
//     2) SightCanvas 物体的激活（ShowSightUI 会 SetActive(true)）；
//     3) 当前面板上 Animator 的 bool "Hide"（HideSightUI / ShowSightUI；调用者：UISceneRule.HideWarUI / ShowWarUI（全屏界面）、
//        FakeDeadCamera / RelifeCamera（死亡 / 复活镜头，经 SetSightParentActive）、CGCS.Exit（过场结束）、信号轮盘、部分技能（Skill_SetSightActive）；
//        Sight_logic.CrossHairEvent 的 HideCrossHair / ShowCrossHair 只由扫描模式 ScanManager.SetScanState 发）；
//     4) 面板自己的 CanvasGroup alpha（Sight_logic.SetDontFireAlpha：不能开火时的半透明）。
// 隐藏：在 SightCanvas 物体上挂一个我们自己的 CanvasGroup、alpha = 0（与上面四层都正交：原版照常改它自己的状态，我们只是在外面乘一个 0）；
//   隐藏按持有者登记（PresentOwners.Sight：形态准星 "mode-crosshair:<形态>"、C# 插件经 ctx.Crosshair.HideVanilla(owner)），有任何持有者就隐藏，
//   最后一个撤销时把 alpha 设回 1（组件留着，下次复用），原版的显隐状态原样保留（死亡镜头、过场、开着的界面期间退出也一致）。SightCanvas 上原本就有 CanvasGroup 时改它的 alpha、还原时写回原值。
// mod 准星的显隐跟随原版"此刻该不该显示准星"：上面 1)–3) 任一为隐藏就不显示（读 Canvas.enabled、activeInHierarchy、Animator.GetBool("Hide")），
//   另外死亡、开着界面（PCWarPanelManager.HadPanelShow）、鼠标没锁定、俯视镜头时不显示。
// 数据：技能栏同一个来源——CoolDownManager 的冷却节点实时读数（SkillInput.Clock：GetCD / GetCacheRemainTime / GetSumTime；不用只在收包时赋值的 GetTotalRemainTime）、每格冷却 row.Cooldown（觉醒修正），
//   格数上限 SkillInput.MaxCharges（客户端技能属性同步的 MaxCover，觉醒 / 秘卷改过的值；没有时用技能行）。
// 画法：UGUI Image（Filled / Radial360）+ 运行时生成的圆环 / 圆点贴图；每段三层：描边、底槽、亮段。日志关键字 GFDIAG crosshair。
// pips 样式（中心点 + 正下方横杠上的一排充能段）的画法在 ModCrosshairPips.cs；充能读数（ReadCharge / TrackCharge）与中心点 / 命中 / 抖动（TickCenter）两种样式共用。
// 按技能状态切换（crosshair={"default": 圆环, "while": {"<SID>:aim" | "<SID>:charge": ...}}）：进形态时把每个状态的图层都建好（不激活），
//   每帧看 SkillInput.Holding()（正在按住的技能与蓄力比例）选一个（CrosshairModel.Select），只切换激活与常驻圆环的 alpha（CanvasGroup），不重建、不闪；
//   value：中心上方一个数（游戏字体 Art_font SDF，取不到用正文字体）+ 下方左右对称的箭头按数在仪表量范围里的位置由内向外点亮；
//   progress：圆环按蓄力比例填充，蓄满时闪一下（向外扩散的光圈）并换成 full_color、缓慢脉动。数来自技能的仪表量（ClientGauges，本机预测，不走网络）。
// 松手后保持（while 项的 until = land / end）：选哪一项由状态机 CrosshairPicker 决定——松开释放时（SkillInput，InitSkill 之前）数定格为松开那一刻的预测
//   （与 skill gauge-predict at=release 同一份），图层不切换、到顶的颜色 / 脉动照旧；之后由本次施放的节点结束（落地）/ 技能结束 / 打断 / 死亡离开，都是本机事件。
// 版面（CrosshairLayout，纯计算、loader.tests 按多种分辨率核对）：所有图层锚在中心、尺寸显式给出，不读画布 rect；根节点上一个"闸门" CanvasGroup：
//   画布还没被 CanvasScaler 定好尺寸（新建的 Canvas 首帧 rect 是 0）、分辨率刚变、或这一帧算出了非有限数时整个准星不画（alpha 0），
//   定好后核对一遍（日志 crosshair layout：屏幕 / 画布 / 缩放 / 每层的屏幕尺寸、激活、不透明度），非当前状态的图层强制不激活，
//   任一图层的屏幕尺寸超过屏幕高度的 25% 就隐藏那一层（crosshair layer-oversize）。进形态、分辨率变化、分段重建时各核对一次。
using System;
using System.Collections.Generic;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static partial class ModCrosshair
{
    sealed class Seg
    {
        public Image Outline, Track, Fill;
    }

    /// <summary>一个按技能状态换上的准星（建好后只切换激活）。</summary>
    sealed class StateView
    {
        public CrosshairState St;
        public CrosshairSpec Look;
        public RectTransform Root;
        public SkillRow Skill;
        public GaugeSpec Gauge;
        public TextMeshProUGUI Text, Shadow;
        public Image Glow;
        public readonly List<Image[]> Chevrons = new();      // 每个箭头：[发光 ×2, 描边 ×2, 本体 ×2]；左右交替（0 左内、1 右内、2 左次内……）
        public Image Outline, Track, Fill, Shock;
        public readonly CrosshairCue Cue = new();
        public Color Lit, Full, Empty, Edge;
        public double LastValue = double.NaN, LastInput = double.NaN, LastT;
    }

    static Canvas canvas;
    static RectTransform root, ring, basis;              // basis：常驻圆环（含中心点 / 命中角标）的容器，换上状态时调它的 alpha
    static CanvasGroup gate;                             // 根节点的闸门：版面没核对过 / 这一帧算出异常时整个准星 alpha 0
    static int layoutW = -1, layoutH = -1, builtFrame = -1, waitFrames;   // 版面核对过的屏幕尺寸；最近一次建 / 重建图层的帧（销毁的旧图层这一帧还在，下一帧再核对）
    static string layoutWhy;                             // 待核对的原因（enter-<形态> / segments / resize）
    static string anomaly;                               // 这一帧算出的非有限数（整个准星不画）
    static readonly HashSet<string> oversized = new(StringComparer.Ordinal);    // 因超尺寸隐藏的图层（路径）
    static CanvasGroup baseGroup;
    static readonly List<StateView> views = new();
    static StateView current;
    static readonly CrosshairPicker picker = new();      // 此刻换上哪一项（含松手后保持）；current 总是它的 Current 对应的图层
    static float keptAt = float.NaN;                     // 转为松手后保持的时刻（离开时日志 kept= 保持了多久）
    static Sprite barSprite, barGlowSprite, blobSprite;
    static RectTransform toast;                          // 切枪提示：准星下方的武器图标 + 名字，淡入、停留、淡出
    static CanvasGroup toastGroup;
    static Image toastIcon;
    static TextMeshProUGUI toastName;
    static float toastAt = float.NaN;
    static Image dotOutline, dot;
    static readonly List<Image> ticks = new();
    static readonly List<Seg> segs = new();
    static CrosshairSpec spec, builtFor;     // builtFor：画好的圆环 / 圆点贴图属于哪个声明（再次进入同一个形态直接复用，不重新生成贴图）
    static ModeRow specMode;
    static SkillRow skill;
    static int builtN = -1, lastLeft = -1, lastMax = -1, lastSynced = -2;
    static bool shown;
    static string hiddenWhy;
    static readonly CrosshairFx fx = new();
    static Sprite ringSprite, outlineSprite, discSprite, discOutlineSprite, rechargeSprite;
    static Image rechargeArc;                 // 恢复进度：外圈内侧一条更细、更暗的弧，画在下一个将被点亮的那一段的位置
    static float half;                       // 圆环图的半边长（1080p 像素）
    static Color colLit, colTrack, colOutline, colHit, colWarn;

    /// <summary>形态状态变了（ModeState.Set 末尾调）：立刻切换，不等下一帧。</summary>
    public static void Refresh(string why)
    {
        try { Apply(Wanted(), why); }
        catch (Exception e) { SkillDiag.Error("crosshair refresh", e); }
    }

    static ModeRow Wanted()
    {
        if (HeroWar.Active == null || HeroCtrlMgr.HeroObj == null) return null;
        var row = ModeState.Row(ModeState.Current);
        return row?.Crosshair != null ? row : null;
    }

    static void Apply(ModeRow want, string why)
    {
        if (want == specMode && (want == null || spec == want.Crosshair)) return;
        if (specMode != null) Off(why);
        if (want != null) On(want, why);
    }

    static void On(ModeRow row, string why)
    {
        spec = row.Crosshair;
        specMode = row;
        skill = ModSkills.Find(spec.Skill);
        fx.Reset();
        fx.Recover = spec.Recover;
        lastLeft = lastMax = builtN = -1;
        lastSynced = -2;
        shown = false;
        hiddenWhy = null;
        current = null;
        picker.Reset();
        layoutWhy = "enter-" + row.Id;
        if (builtFor != spec || canvas == null || root == null) Build();
        else ReadColors();
        if (builtFor == spec)
        {
            PresentOwners.Sight.Hide(SightOwner(row));          // 没建成（异常已记）就不藏原版准星：宁可两个都没换，也不能一个都没有
            VanillaSight.Apply("enter-" + row.Id);
        }
        else SkillDiag.Log("crosshair-build-failed-" + row.Id, $"crosshair build failed mode={row.Id}: vanilla crosshair kept", 10);
        SkillDiag.Log($"crosshair-built-{row.Id}", $"crosshair built mode={row.Id} why={why} style={spec.Style} skill={spec.Skill}{(skill == null ? "(missing)" : "")} segments={(spec.Segments > 0 ? spec.Segments.ToString() : "charges")} " +
                                                   (spec.IsPips
                                                       ? PipsDescribe(spec)
                                                       : $"size={spec.Size} thickness={spec.Thickness} gap={spec.Gap} dot={spec.Dot} outline={spec.Outline} spread={spec.Spread} recover={spec.Recover} hit={spec.Hit} empty={spec.Empty} " +
                                                         $"color={spec.Color} hit_color={spec.HitColor}"), 40);
    }

    /// <summary>形态准星隐藏原版准星时登记的持有者（与插件的持有者并列，最后一个撤销时才还原）。</summary>
    static string SightOwner(ModeRow row) => "mode-crosshair:" + row.Id;

    static void Off(string why)
    {
        var id = specMode?.Id;
        if (specMode != null) PresentOwners.Sight.Show(SightOwner(specMode));
        VanillaSight.Apply("exit-" + why);
        if (current != null) SwitchState(null, "off", picker.Kept);
        picker.Reset();
        if (canvas != null) canvas.gameObject.SetActive(false);
        spec = null;
        specMode = null;
        skill = null;
        shown = false;
        SkillDiag.Log($"crosshair-off-{id}-{why}", $"crosshair off mode={id} why={why}", 40);
    }

    // ---- 构建 ----

    static void Build()
    {
        try
        {
            if (canvas == null)
            {
                canvas = UiKit.NewOverlayCanvas("gfmod_crosshair", 2);
                root = UiKit.NewRect(canvas.transform, "root", new Vector2(10, 10), Vector2.zero);
                layoutW = layoutH = -1;
            }

            if (gate == null)
            {
                gate = root.gameObject.AddComponent<CanvasGroup>();
                gate.alpha = 0f;                                  // 版面核对过才打开（首帧画布 0×0 时不画）
                gate.blocksRaycasts = false;
            }

            UiKit.Clear(root);
            builtFrame = Time.frameCount;
            oversized.Clear();
            segs.Clear();
            ticks.Clear();
            views.Clear();
            current = null;
            builtN = -1;
            basis = UiKit.NewRect(root, "base", new Vector2(10, 10), Vector2.zero);
            baseGroup = basis.gameObject.AddComponent<CanvasGroup>();
            baseGroup.alpha = 1f;
            var o = (float)CrosshairLayout.CenterOutline(spec);      // 中心点与命中角标的描边（ring：outline；pips：dot.outline）
            rechargeArc = null;
            ring = null;
            if (spec.IsPips) BuildPipsBase();                          // 横杠与各段在第一帧按分段数建（BuildPipsSegments）
            else
            {
                var r = (float)spec.Size;
                var t = (float)spec.Thickness;
                half = (float)CrosshairLayout.RingHalf(spec);
                ringSprite = RingSprite(r - t / 2, r + t / 2, half);
                outlineSprite = o > 0 ? RingSprite(r - t / 2 - o, r + t / 2 + o, half) : null;
                var band = CrosshairLayout.RechargeBand(spec);         // 进度弧：外段宽度的一半不到，紧贴在外段内侧
                rechargeSprite = band != null ? RingSprite((float)band.Value.Inner, (float)band.Value.Outer, half) : null;
                ring = UiKit.NewRect(basis, "ring", new Vector2(half * 2, half * 2), Vector2.zero);
            }

            ReadColors();

            // 命中角标：四个斜 45° 的短线（原版命中准星的样子），平时透明
            for (var k = 0; k < 4; k++)
            {
                var (hx, hy, hr) = CrosshairLayout.Hit(spec, k);
                var pos = new Vector2((float)hx, (float)hy);
                var back = UiKit.NewImage(basis, "hit_back" + k, null, new Color(0, 0, 0, 0),
                                          new Vector2((float)(CrosshairLayout.HitShortBack + o * 2), (float)(CrosshairLayout.HitLongBack + o * 2)), pos, (float)hr);
                var fore = UiKit.NewImage(basis, "hit" + k, null, new Color(1, 1, 1, 0), new Vector2((float)CrosshairLayout.HitShort, (float)CrosshairLayout.HitLong), pos, (float)hr);
                ticks.Add(back);
                ticks.Add(fore);
            }

            if (CrosshairLayout.DotDiameter(spec) > 0)
            {
                var d = (float)CrosshairLayout.DotDiameter(spec);
                var h = (float)CrosshairLayout.DotHalf(spec);
                discSprite = RingSprite(-1, d / 2, h);
                discOutlineSprite = o > 0 ? RingSprite(-1, d / 2 + o, h) : null;
                if (discOutlineSprite != null) dotOutline = UiKit.NewImage(basis, "dot_outline", discOutlineSprite, colOutline, new Vector2(h * 2, h * 2), Vector2.zero);
                dot = UiKit.NewImage(basis, "dot", discSprite, colLit, new Vector2(h * 2, h * 2), Vector2.zero);
            }
            else dot = dotOutline = null;

            foreach (var st in spec.While)
            {
                try { views.Add(BuildState(st)); }
                catch (Exception e) { SkillDiag.Error("crosshair build-state " + st.Key, e); }
            }

            BuildToast();

            builtFor = spec;
            canvas.gameObject.SetActive(false);
        }
        catch (Exception e)
        {
            SkillDiag.Error("crosshair build", e);
        }
    }

    /// <summary>圆环（inner &lt; 0 时是实心圆）的白色贴图：边缘 1 个贴图像素的抗锯齿，按 1080p 像素的 3 倍采样（4K 下仍有 1.5 倍）。</summary>
    static Sprite RingSprite(float inner, float outer, float halfSize)
    {
        var size = 32;
        while (size < halfSize * 2 * 3 && size < 512) size *= 2;
        var scale = size / (halfSize * 2);
        var px = new Il2CppStructArray<Color32>(size * size);
        var c = (size - 1) / 2f;
        for (var y = 0; y < size; y++)
        for (var x = 0; x < size; x++)
        {
            var dx = x - c;
            var dy = y - c;
            var d = (float)Math.Sqrt(dx * dx + dy * dy) / scale;     // 1080p 像素
            var a = Clamp01((outer - d) * scale + 0.5f);
            if (inner >= 0) a = Math.Min(a, Clamp01((d - inner) * scale + 0.5f));
            px[y * size + x] = new Color32(255, 255, 255, (byte)Math.Round(a * 255));
        }

        var tex = new Texture2D(size, size, TextureFormat.RGBA32, false);
        tex.wrapMode = TextureWrapMode.Clamp;
        tex.filterMode = FilterMode.Bilinear;
        tex.SetPixels32(px);
        tex.Apply();
        return Sprite.Create(tex, new Rect(0, 0, size, size), new Vector2(0.5f, 0.5f), 100f, 0, SpriteMeshType.FullRect);
    }

    /// <summary>圆角矩形（w × h，圆角 r）的白色贴图，feather：边缘向外柔化的宽度（发光用；0 = 1 像素抗锯齿）。1080p 像素，3 倍采样。</summary>
    static Sprite SoftRect(float w, float h, float r, float feather)
    {
        var pad = feather + 2;
        var fw = w + pad * 2;
        var fh = h + pad * 2;
        var sx = 16;
        while (sx < fw * 3 && sx < 256) sx *= 2;
        var scale = sx / fw;
        var sy = Math.Max(4, (int)Math.Ceiling(fh * scale));
        var px = new Il2CppStructArray<Color32>(sx * sy);
        for (var y = 0; y < sy; y++)
        for (var x = 0; x < sx; x++)
        {
            var dx = Math.Abs((x + 0.5f) / scale - fw / 2) - (w / 2 - r);
            var dy = Math.Abs((y + 0.5f) / scale - fh / 2) - (h / 2 - r);
            var ox = Math.Max(dx, 0f);
            var oy = Math.Max(dy, 0f);
            var d = (float)Math.Sqrt(ox * ox + oy * oy) + Math.Min(Math.Max(dx, dy), 0f) - r;     // 到圆角矩形边的有符号距离
            var a = feather > 0 ? Clamp01(1 - (d + 0.5f) / feather) : Clamp01(0.5f - d * scale);
            if (feather > 0) a *= a;                                                             // 发光：边缘衰减得更柔
            px[y * sx + x] = new Color32(255, 255, 255, (byte)Math.Round(a * 255));
        }

        var tex = new Texture2D(sx, sy, TextureFormat.RGBA32, false);
        tex.wrapMode = TextureWrapMode.Clamp;
        tex.filterMode = FilterMode.Bilinear;
        tex.SetPixels32(px);
        tex.Apply();
        return Sprite.Create(tex, new Rect(0, 0, sx, sy), new Vector2(0.5f, 0.5f), 100f, 0, SpriteMeshType.FullRect);
    }

    static float Clamp01(float v) => float.IsNaN(v) || v < 0 ? 0 : v > 1 ? 1 : v;      // NaN 当 0：算出异常的数不能变成 NaN 颜色

    /// <summary>颜色插值（自己算，不调 Color.Lerp）。</summary>
    static Color Lerp(Color a, Color b, float t)
    {
        t = Clamp01(t);
        return new Color(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t);
    }

    static Color ParseOr(string s, Color fallback) => CrosshairModel.TryColor(s, out var c) ? new Color(c.R, c.G, c.B, c.A) : fallback;

    /// <summary>颜色：auto 取玩家在设置里选的原版准星 / 命中颜色（SightPanelManager），读不到用浅黄白 / 红。pips 的配色按 CrosshairModel.ResolvePips 解析（缺省是亮青蓝，auto 才看原版）。</summary>
    static void ReadColors()
    {
        var pale = new Color(1f, 0.96f, 0.84f, 1f);
        var red = new Color(1f, 0.25f, 0.2f, 1f);
        if (spec.IsPips)
        {
            ReadPipColors(Vanilla(() => SightPanelManager.GetDefaultColor(), pale), Vanilla(() => SightPanelManager.GetHitColor(), red));
            return;
        }

        colLit = spec.Color == "auto" ? Vanilla(() => SightPanelManager.GetDefaultColor(), pale) : ParseOr(spec.Color, pale);
        colHit = spec.HitColor == "auto" ? Vanilla(() => SightPanelManager.GetHitColor(), red) : ParseOr(spec.HitColor, red);
        colTrack = ParseOr(spec.EmptyColor, new Color(1, 1, 1, 0.22f));
        colOutline = ParseOr(spec.OutlineColor, new Color(0, 0, 0, 0.63f));
        colWarn = ParseOr(spec.WarnColor, red);
    }

    static Color Vanilla(Func<Color> get, Color fallback)
    {
        try
        {
            var c = get();
            return c.a < 0.05f ? fallback : new Color(c.r, c.g, c.b, 1f);
        }
        catch { return fallback; }
    }

    static void BuildSegments(int n)
    {
        foreach (var s in segs)
        {
            if (s.Outline != null) UnityEngine.Object.Destroy(s.Outline.gameObject);
            UnityEngine.Object.Destroy(s.Track.gameObject);
            UnityEngine.Object.Destroy(s.Fill.gameObject);
        }

        segs.Clear();
        var size = new Vector2(half * 2, half * 2);
        for (var i = 0; i < n; i++)
        {
            var (start, span) = CrosshairModel.Arc(i, n, spec.Gap);
            var seg = new Seg
            {
                Outline = outlineSprite != null ? Filled(UiKit.NewImage(ring, "outline" + i, outlineSprite, colOutline, size, Vector2.zero, -(float)start), span) : null,
                Track = Filled(UiKit.NewImage(ring, "track" + i, ringSprite, colTrack, size, Vector2.zero, -(float)start), span),
                Fill = Filled(UiKit.NewImage(ring, "fill" + i, ringSprite, colLit, size, Vector2.zero, -(float)start), 0)
            };
            segs.Add(seg);
        }

        // 描边整圈都在底下：先建的在下层，所以描边 -> 底槽 -> 亮段的顺序按层重排
        foreach (var s in segs) s.Outline?.transform.SetAsFirstSibling();
        if (rechargeArc != null) UnityEngine.Object.Destroy(rechargeArc.gameObject);
        rechargeArc = rechargeSprite != null ? Filled(UiKit.NewImage(ring, "recharge", rechargeSprite, colLit, size, Vector2.zero, 0f), 0) : null;
        builtN = n;
        builtFrame = Time.frameCount;
        layoutWhy ??= "segments";         // 新的分段图层下一帧核对（尺寸核对过的照常显示，不闪）
    }

    static Image Filled(Image img, double spanDeg)
    {
        img.type = Image.Type.Filled;
        img.fillMethod = Image.FillMethod.Radial360;
        img.fillOrigin = 2;           // Radial360：0 下 1 右 2 上 3 左
        img.fillClockwise = true;
        img.fillAmount = (float)(spanDeg / 360.0);
        return img;
    }

    // ---- 切枪提示 ----

    static void BuildToast()
    {
        toast = null;
        try
        {
            var y = (float)CrosshairLayout.ToastY(spec);      // 在倍率箭头的下方
            toast = UiKit.NewRect(root, "weapon_toast", new Vector2((float)CrosshairLayout.ToastW, (float)CrosshairLayout.ToastH), new Vector2(0, y));
            toastGroup = toast.gameObject.AddComponent<CanvasGroup>();
            toastGroup.alpha = 0f;
            toastIcon = UiKit.NewImage(toast, "icon", null, Color.white, new Vector2((float)CrosshairLayout.ToastIconW, (float)CrosshairLayout.ToastIconH), new Vector2(0, 8));
            toastIcon.preserveAspect = true;
            toastName = UiKit.NewTmp(toast, "name", "", 18, new Color(1f, 0.96f, 0.86f, 1f), new Vector2((float)CrosshairLayout.ToastNameW, (float)CrosshairLayout.ToastNameH), new Vector2(0, -22));
            toastAt = float.NaN;
        }
        catch (Exception e)
        {
            toast = null;
            SkillDiag.Error("crosshair build-toast", e);
        }
    }

    /// <summary>形态内切了枪：准星下方短暂显示切到的武器（原版图标与名字：ItemData / IconData，同背包卡片的取法）。</summary>
    public static void ShowWeapon(int sid, int itemId)
    {
        try
        {
            if (spec == null || toast == null) return;
            var item = Item.ItemManager.GetItemByID(itemId);
            var path = BagData.WeaponIconPath(item, sid);
            var name = BagData.WeaponName(sid);
            toastIcon.enabled = !string.IsNullOrEmpty(path);
            if (toastIcon.enabled) UIFunction.ItemUIFunction.SetImageSpriteByPath(toastIcon, path);
            toastName.text = name ?? "";
            toastAt = Time.time;
            SkillDiag.Log($"crosshair-weapon-{sid}", $"crosshair weapon-toast sid={sid} item={itemId} name={name} icon={(string.IsNullOrEmpty(path) ? "-" : path)}", 40);
        }
        catch (Exception e)
        {
            SkillDiag.Error("crosshair weapon-toast", e);
        }
    }

    static void TickToast(float now)
    {
        if (toast == null || toastGroup == null) return;
        var a = (float)CrosshairModel.ToastAlpha(now - toastAt);
        if (Math.Abs(toastGroup.alpha - a) > 0.001f) toastGroup.alpha = a;
    }

    // ---- 按技能状态换上的准星 ----

    const float ArmLen = (float)CrosshairLayout.ArmLen, ArmThick = (float)CrosshairLayout.ArmThick;      // 箭头的短杠长 / 粗（其余几何在 CrosshairLayout）

    static Color ColorOf(string s, Color auto) => s == "auto" ? auto : ParseOr(s, auto);

    static TMP_FontAsset digitFont;

    /// <summary>数字用游戏的美术字体（Art_font SDF：标题 / 按钮用的那套），取不到用正文字体。</summary>
    static TMP_FontAsset DigitFont()
    {
        if (digitFont != null) return digitFont;
        digitFont = Workshop.FindFont("Art_font SDF");
        var used = digitFont != null ? "Art_font SDF" : "fallback";
        digitFont ??= UiKit.FindTmpFont();
        SkillDiag.Log("crosshair-font", $"crosshair digits font={used} ({(digitFont != null ? digitFont.name : "none")})", 3);
        return digitFont;
    }

    static TextMeshProUGUI DigitText(Transform parent, string name, float size, Color color, Vector2 pos)
    {
        var (tw, th) = CrosshairLayout.TextSize(size);
        var t = UiKit.NewTmp(parent, name, "", size, color, new Vector2((float)tw, (float)th), pos);
        var f = DigitFont();
        if (f != null) t.font = f;
        return t;
    }

    static StateView BuildState(CrosshairState st)
    {
        var look = st.Look;
        var v = new StateView { St = st, Look = look, Skill = ModSkills.Find(st.Sid) };
        if (look.Value != null && v.Skill != null) v.Skill.Gauges.TryGetValue(look.Value, out v.Gauge);
        v.Root = UiKit.NewRect(root, CrosshairLayout.StateRootName(st.Key), new Vector2(10, 10), Vector2.zero);
        v.Root.gameObject.SetActive(false);                // 建好时不激活：进入对应状态才激活（SwitchState），版面核对时再强制一遍
        ReadStateColors(v);
        var o = (float)look.Outline;
        if (look.Style == "value")
        {
            barSprite ??= SoftRect(ArmLen, ArmThick, ArmThick / 2, 0);
            barGlowSprite ??= SoftRect(ArmLen + 8, ArmThick + 8, (ArmThick + 8) / 2, 4);
            blobSprite ??= SoftRect(84, 34, 17, 16);
            var fs = (float)look.FontSize;
            var textY = (float)CrosshairLayout.ValueTextY(spec, look);   // 常驻圆环的外沿之上是数、之下是箭头，互不压住
            var tickY = CrosshairLayout.TickY(spec);
            var (gw, gh) = CrosshairLayout.GlowSize(fs);
            v.Glow = UiKit.NewImage(v.Root, "glow", blobSprite, Transparent(v.Lit), new Vector2((float)gw, (float)gh), new Vector2(0, textY));
            v.Shadow = DigitText(v.Root, "shadow", fs, new Color(0, 0, 0, 0.6f), new Vector2(1.5f, textY - 1.5f));
            v.Text = DigitText(v.Root, "value", fs, v.Lit, new Vector2(0, textY));
            for (var i = 0; i < look.Ticks; i++)
            for (var side = -1; side <= 1; side += 2)
            {
                // 箭头 "<"（左边）/ ">"（右边）：两条短杠在尖端相接，尖端朝外
                var imgs = new Image[6];
                for (var arm = 0; arm < 2; arm++)
                {
                    var (ax, ay, ar) = CrosshairLayout.Arm(i, side, arm, tickY);
                    var cx = (float)ax;
                    var cy = (float)ay;
                    var rot = (float)ar;
                    imgs[arm] = UiKit.NewImage(v.Root, $"tick{i}_{side}_glow{arm}", barGlowSprite, new Color(0, 0, 0, 0), new Vector2(ArmLen + 8, ArmThick + 8), new Vector2(cx, cy), rot);
                    imgs[2 + arm] = o > 0 ? UiKit.NewImage(v.Root, $"tick{i}_{side}_edge{arm}", barSprite, v.Edge, new Vector2(ArmLen + o * 2, ArmThick + o * 2), new Vector2(cx, cy), rot) : null;
                    imgs[4 + arm] = UiKit.NewImage(v.Root, $"tick{i}_{side}_arm{arm}", barSprite, v.Empty, new Vector2(ArmLen, ArmThick), new Vector2(cx, cy), rot);
                }

                v.Chevrons.Add(imgs);
            }
        }
        else
        {
            var r = (float)look.Size;
            var t = (float)look.Thickness;
            var h = (float)CrosshairLayout.ProgressHalf(look);
            var size = new Vector2(h * 2, h * 2);
            if (o > 0) v.Outline = UiKit.NewImage(v.Root, "outline", RingSprite(r - t / 2 - o, r + t / 2 + o, h), v.Edge, size, Vector2.zero);
            var rs = RingSprite(r - t / 2, r + t / 2, h);
            v.Track = UiKit.NewImage(v.Root, "track", rs, v.Empty, size, Vector2.zero);
            v.Fill = Filled(UiKit.NewImage(v.Root, "fill", rs, v.Lit, size, Vector2.zero), 0);
            v.Shock = UiKit.NewImage(v.Root, "shock", RingSprite(r - t / 2 - 1, r + t / 2 + 1, h), Transparent(v.Full), size, Vector2.zero);
            if (look.Value != null)
            {
                var fs = (float)look.FontSize;
                var y = (float)CrosshairLayout.ProgressTextY(look);
                v.Shadow = DigitText(v.Root, "shadow", fs, new Color(0, 0, 0, 0.6f), new Vector2(1.5f, y - 1.5f));
                v.Text = DigitText(v.Root, "value", fs, v.Lit, new Vector2(0, y));
            }
        }

        SkillDiag.Log($"crosshair-state-built-{st.Key}", $"crosshair state built key={st.Key} style={look.Style} value={look.Value ?? "-"}{(look.Value != null && v.Gauge == null ? "(missing)" : "")} " +
                                                          $"ticks={look.Ticks} base={look.Base} color={look.Color} full={look.FullColor}", 20);
        return v;
    }

    static Color Transparent(Color c) => new(c.r, c.g, c.b, 0f);

    static void ReadStateColors(StateView v)
    {
        var pale = new Color(1f, 0.96f, 0.84f, 1f);
        var auto = Vanilla(() => SightPanelManager.GetDefaultColor(), pale);
        v.Lit = ColorOf(v.Look.Color, auto);
        v.Full = ParseOr(v.Look.FullColor, new Color(1f, 0.95f, 0.78f, 1f));
        v.Empty = ParseOr(v.Look.EmptyColor, new Color(1, 1, 1, 0.22f));
        v.Edge = ParseOr(v.Look.OutlineColor, new Color(0, 0, 0, 0.63f));
    }

    /// <summary>选中的状态变了：只切换激活（都已建好），常驻圆环的 alpha 在每帧里按 base 设。wasKept：离开的那一项是松手后保持中（日志带保持了多久）。</summary>
    static void SwitchState(StateView next, string why, bool wasKept = false)
    {
        var prev = current;
        if (prev != null)
        {
            prev.Root.gameObject.SetActive(false);
            SkillDiag.Log($"crosshair-state-leave-{prev.St.Key}-{why}", $"crosshair state leave key={prev.St.Key} why={why} last={(double.IsNaN(prev.LastValue) ? "-" : prev.LastValue.ToString("0.000"))}" +
                                                                        $" input={(double.IsNaN(prev.LastInput) ? "-" : prev.LastInput.ToString("0.00"))} t={prev.LastT:0.00}" +
                                                                        (wasKept && !float.IsNaN(keptAt) ? $" kept={Time.time - keptAt:0.00}s" : ""), 200);
        }

        keptAt = float.NaN;

        current = next;
        if (next != null)
        {
            next.Cue.Reset();
            next.LastValue = next.LastInput = double.NaN;
            ReadStateColors(next);
            next.Root.gameObject.SetActive(true);
            SkillDiag.Log($"crosshair-state-enter-{next.St.Key}", $"crosshair state enter key={next.St.Key} style={next.Look.Style} base={next.Look.Base} mode={specMode?.Id}", 200);
        }

        if (baseGroup != null) baseGroup.alpha = (float)CrosshairModel.BaseAlpha(next?.Look);
    }

    static StateView ViewOf(CrosshairState st)
    {
        if (st == null) return null;
        foreach (var v in views)
            if (v.St == st) return v;
        return null;
    }

    /// <summary>执行状态机给出的一次切换：换图层（Keep 时不换，只是数定格）并记日志。</summary>
    static void Take(CrosshairChange ch)
    {
        if (ch == null) return;
        if (!ch.Keep) SwitchState(ViewOf(ch.Entered), ch.Why, ch.WasKept);
        if (!picker.Kept || ch.Why != "release") return;
        keptAt = Time.time;          // 转为松手后保持：数定格在松开那一刻（与 skill gauge-predict at=release 同一份）
        var st = picker.Current;
        var v = ViewOf(st);
        if (v != null)
        {
            v.LastValue = picker.KeptValue;
            v.LastInput = picker.KeptInput;
            v.LastT = picker.KeptT;
        }

        SkillDiag.Log($"crosshair-state-keep-{st.Key}", $"crosshair state keep key={st.Key} until={st.Look.Until} value={(double.IsNaN(picker.KeptValue) ? "-" : picker.KeptValue.ToString("0.000"))}" +
                                                       $" input={(double.IsNaN(picker.KeptInput) ? "-" : picker.KeptInput.ToString("0.00"))} t={picker.KeptT:0.00}", 200);
    }

    static bool Dead()
    {
        try
        {
            var prop = HeroCtrlMgr.HeroObj?.playerProp;
            return prop != null && prop.Dead != 0;
        }
        catch { return false; }
    }

    static void TickState(double now)
    {
        var hold = SkillInput.Holding();
        var phase = hold != null ? CrosshairModel.PhaseOf(hold.Value.Row) : null;
        Take(picker.Frame(spec, hold?.Row.Sid, phase, Dead()));
        var view = current;
        if (view == null) return;
        double value = double.NaN, input = double.NaN, t;
        if (picker.Kept)
        {
            // 松手后保持：松开那一刻的数，不再随高度 / 时间变化
            value = picker.KeptValue;
            input = picker.KeptInput;
            t = picker.KeptT;
        }
        else
        {
            var ratio = hold?.Ratio ?? 0;
            if (view.Gauge != null) value = ClientGauges.Value(view.Gauge, ratio, out input);
            t = CrosshairModel.Position(view.Look, view.Gauge, ratio, value);
        }

        if (!CrosshairLayout.Finite(t))
        {
            anomaly ??= $"state-t(key={view.St.Key})";
            t = 0;
        }

        view.LastValue = value;
        view.LastInput = input;
        view.LastT = t;
        var (full, flash, pulse, rose) = view.Cue.Sample(t, now);
        if (rose)
            SkillDiag.Log($"crosshair-state-full-{view.St.Key}", $"crosshair state full key={view.St.Key} style={view.Look.Style} t={t:0.00}" +
                                                               (double.IsNaN(value) ? "" : $" value={value:0.000} input={input:0.00}"), 100);
        var f = (float)flash;
        var p = (float)pulse;
        var top = Lerp(view.Full, Color.white, p * 0.3f);
        if (view.Text != null)
        {
            var txt = double.IsNaN(value) ? "" : CrosshairModel.Format(view.Look.Format, value * view.Look.Scale);
            if (view.Text.text != txt)
            {
                view.Text.text = txt;
                view.Shadow.text = txt;
            }

            view.Text.color = full ? Lerp(top, Color.white, f * 0.7f) : view.Lit;
            var s = 1f + 0.22f * f;
            view.Text.rectTransform.localScale = new Vector3(s, s, 1f);
            view.Shadow.rectTransform.localScale = view.Text.rectTransform.localScale;
        }

        if (view.Look.Style == "value")
        {
            if (view.Glow != null)
            {
                var g = full ? top : view.Lit;
                g.a = (float)(0.16 + 0.22 * t + (full ? 0.18 * p + 0.35 * f : 0));
                view.Glow.color = g;
            }

            var fills = CrosshairModel.TickFills(view.Look.Ticks, t);
            for (var k = 0; k < view.Chevrons.Count; k++)
            {
                var fill = (float)fills[k / 2];
                var imgs = view.Chevrons[k];
                var lit = full ? top : view.Lit;
                var body = Lerp(view.Empty, lit, fill);
                var glow = lit;
                glow.a = fill * (full ? 0.55f + 0.3f * p + 0.15f * f : 0.4f);
                for (var arm = 0; arm < 2; arm++)
                {
                    imgs[arm].color = glow;
                    if (imgs[2 + arm] != null) imgs[2 + arm].color = new Color(view.Edge.r, view.Edge.g, view.Edge.b, view.Edge.a * (0.5f + 0.5f * fill));
                    imgs[4 + arm].color = body;
                }
            }
        }
        else
        {
            view.Fill.fillAmount = (float)SkillMath.Clamp01(t);
            view.Fill.color = full ? top : view.Lit;
            var sc = 1f + 0.06f * p * (full ? 1 : 0);
            view.Fill.rectTransform.localScale = new Vector3(sc, sc, 1f);
            view.Track.rectTransform.localScale = view.Fill.rectTransform.localScale;
            if (view.Outline != null) view.Outline.rectTransform.localScale = view.Fill.rectTransform.localScale;
            var shock = Lerp(view.Full, Color.white, 0.5f);
            shock.a = f * 0.9f;
            view.Shock.color = shock;
            var ss = 1f + 0.55f * (1f - f);
            view.Shock.rectTransform.localScale = new Vector3(ss, ss, 1f);
        }
    }

    // ---- 每帧 ----

    static int tickErrors, stateErrors;

    /// <summary>每帧（SkillTicker.LateUpdate，技能栏之后）：跟随形态开关、保持原版隐藏、显隐、充能与反馈。异常只记前几次，不影响后面的 HUD 处理。</summary>
    public static void Tick()
    {
        try { TickInner(); }
        catch (Exception e)
        {
            if (tickErrors++ < 3) SkillDiag.Error("crosshair tick", e);
        }
    }

    static void TickInner()
    {
        Apply(Wanted(), "tick");
        if (spec == null || canvas == null || builtFor != spec) return;
        var why = HiddenBecause();
        var show = why == null;
        if (show != shown || (!show && why != hiddenWhy))
        {
            SkillDiag.Log($"crosshair-visible-{show}-{why}", $"crosshair visible={show}{(show ? "" : " reason=" + why)} mode={specMode?.Id}", 30);
            if (show) ReadColors();               // 回到可见时重读颜色（设置界面里可能改了准星颜色）
            shown = show;
            hiddenWhy = why;
        }

        if (canvas.gameObject.activeSelf != show) canvas.gameObject.SetActive(show);
        anomaly = null;
        try
        {
            TickState(Time.time);
            TickToast(Time.time);
        }
        catch (Exception e)
        {
            if (stateErrors++ < 3) SkillDiag.Error("crosshair state", e);
        }

        try { TickRing(show); }
        finally { Gate(show); }
    }

    /// <summary>这一帧的充能读数（与技能栏同一套数据）：格数上限（同步值优先）、可用格数、下一格的进度、每格冷却、冷却节点读数、画几段。</summary>
    readonly struct ChargeRead
    {
        public readonly int Max, Synced, Left, N;
        public readonly double Progress, Per;
        public readonly ChargeClock Clock;

        public ChargeRead(int max, int synced, int left, double progress, double per, ChargeClock clock, int n)
        {
            Max = max;
            Synced = synced;
            Left = left;
            Progress = progress;
            Per = per;
            Clock = clock;
            N = n;
        }
    }

    static ChargeRead ReadCharge()
    {
        // 充能：与技能栏同一套数据（格数上限 = SkillInput.MaxCharges 的同一个算法，这里拆开是为了日志里带上同步值）
        var synced = SkillInput.SyncedMaxCover(skill.Sid);
        var max = synced > 0 ? synced : skill.Charges;
        ChargeClock clock;
        double per;
        if (max > 1)
        {
            clock = SkillInput.Clock(skill);
            per = skill.Cooldown;
        }
        else
        {
            clock = new ChargeClock(SkillInput.Remaining(skill));
            per = SkillInput.Total(skill);
        }

        var (left, progress) = CrosshairModel.ChargeState(clock, per, max);
        return new ChargeRead(max, synced, left, progress, per, clock, CrosshairModel.SegmentCount(spec, max));
    }

    /// <summary>充能变化：同步值与技能行不一致的提示、可用格数变化的日志；交给反馈状态机（用掉 -> 收缩脉冲、充满 -> 闪光）。返回这一帧用掉 / 充满的段。</summary>
    static (List<int> Lost, List<int> Gained) TrackCharge(ChargeRead c, double now)
    {
        if (c.Synced != lastSynced)
        {
            if (c.Synced > 0 && c.Synced != skill.Charges)
                SkillDiag.Log($"crosshair-max-differs-{c.Synced}-{skill.Charges}", $"crosshair max-charges synced={c.Synced} row={skill.Charges} sid={skill.Sid} (uses synced)", 10);
            lastSynced = c.Synced;
        }

        var ch = fx.Charges(c.Left, c.Max, c.N, now);
        if (c.Left != lastLeft || c.Max != lastMax)
        {
            SkillDiag.Log($"crosshair-charge-{c.Left}-{c.Max}", $"crosshair charge sid={skill.Sid} left={c.Left}/{c.Max} next={c.Progress:0.00} per={c.Per:0.00}s rem={c.Clock.Remaining:0.00} " +
                                                               $"cache={c.Clock.CacheRemaining:0.00}/{c.Clock.CacheSum:0.00} was={(lastLeft < 0 ? "-" : lastLeft + "/" + lastMax)}", 200);
            lastLeft = c.Left;
            lastMax = c.Max;
        }

        return ch;
    }

    /// <summary>常驻的那一项（与技能栏同一套数据）：ring 画充能分段圆环、恢复弧、扩散；pips 画横杠上的一排段（ModCrosshairPips.cs）。中心点 / 命中 / 抖动两种共用。</summary>
    static void TickRing(bool show)
    {
        if (skill == null) return;
        var c = ReadCharge();
        var now = Time.time;
        if (spec.IsPips)
        {
            TickPips(show, c, now);
            return;
        }

        var n = c.N;
        if (n != builtN)
        {
            BuildSegments(n);
            SkillDiag.Log($"crosshair-segments-{n}-{c.Max}", $"crosshair segments n={n} max={c.Max} synced={c.Synced} row={skill.Charges} sid={skill.Sid}", 30);
        }

        TrackCharge(c, now);
        if (!show) return;
        var (left, max, progress) = (c.Left, c.Max, c.Progress);
        var f = fx.Sample(now, spec.Empty);
        var fills = CrosshairModel.Fills(n, max, left, progress);
        var warn = (float)f.Warn;
        for (var i = 0; i < segs.Count; i++)
        {
            var s = segs[i];
            var (_, span) = CrosshairModel.Arc(i, n, spec.Gap);
            s.Fill.fillAmount = (float)(span / 360.0 * fills[i]);
            var pop = (float)fx.Pop(i, now);
            var lit = Lerp(colLit, new Color(1f, 1f, 1f, 1f), pop * 0.7f);
            lit.a = Clamp01(colLit.a + pop * 0.3f);
            s.Fill.color = Lerp(lit, colWarn, warn * 0.8f);
            s.Track.color = Lerp(colTrack, new Color(colWarn.r, colWarn.g, colWarn.b, Math.Max(colTrack.a, 0.55f)), warn);
            if (s.Outline != null) s.Outline.color = colOutline;
        }

        if (rechargeArc != null)
        {
            var (ri, rfill) = CrosshairModel.Recharge(n, max, left, progress);
            if (ri < 0 || rfill <= 0)
                rechargeArc.fillAmount = 0f;
            else
            {
                var (rstart, rspan) = CrosshairModel.Arc(ri, n, spec.Gap);
                rechargeArc.rectTransform.localEulerAngles = new Vector3(0f, 0f, -(float)rstart);
                rechargeArc.fillAmount = (float)(rspan / 360.0 * rfill);
                var rc = Lerp(colLit, colTrack, 0.35f);       // 比亮段暗
                rc.a = Clamp01(colLit.a * 0.75f);
                rechargeArc.color = Lerp(rc, colWarn, warn * 0.8f);
            }
        }

        var scale = 1f + (float)(spec.Spread * f.Spread / Math.Max(1.0, spec.Size));
        if (!CrosshairLayout.Finite(scale))
        {
            anomaly ??= $"ring-fx(scale={scale})";
            scale = 1f;
        }

        ring.localScale = new Vector3(scale, scale, 1f);
        TickCenter(f, left == 0);
    }

    /// <summary>中心（ring / pips 共用）：空仓抖动（整个准星左右晃）、中心点（打空时变暗、命中时变色放大、警示时偏红）、四个命中角标。</summary>
    static void TickCenter(CrosshairFrame f, bool empty)
    {
        var warn = (float)f.Warn;
        var shakeX = (float)f.ShakeX;
        if (!CrosshairLayout.Finite(shakeX) || !CrosshairLayout.Finite(f.Hit) || !CrosshairLayout.Finite(warn))
        {
            anomaly ??= $"center-fx(shake={shakeX},hit={f.Hit},warn={warn})";
            shakeX = 0f;
            warn = 0f;
            f.Hit = 0;
        }

        root.anchoredPosition = new Vector2(shakeX, 0f);
        var hit = spec.Hit ? (float)f.Hit : 0f;
        if (dot != null)
        {
            var dc = Lerp(empty ? Lerp(colLit, colTrack, 0.35f) : colLit, colHit, hit);
            dot.color = Lerp(dc, colWarn, warn * 0.8f);
            var ds = 1f + hit * 0.8f;
            dot.rectTransform.localScale = new Vector3(ds, ds, 1f);
            if (dotOutline != null) dotOutline.rectTransform.localScale = dot.rectTransform.localScale;
        }

        for (var k = 0; k < ticks.Count; k++)
        {
            var c = k % 2 == 0 ? colOutline : colHit;
            c.a *= hit;
            ticks[k].color = c;
        }
    }

    // ---- 版面：画布就绪、核对、超尺寸兜底 ----

    /// <summary>
    ///     每帧末尾：该显示、版面核对过（画布已定好尺寸）且这一帧没算出非有限数时打开闸门（根节点 alpha 1），否则整个准星这一帧不画。
    ///     算出异常时记 crosshair layout-error（哪一项、什么值）。
    /// </summary>
    static void Gate(bool show)
    {
        if (gate == null) return;
        var ok = show && LayoutReady();
        if (anomaly != null)
        {
            SkillDiag.Log("crosshair-layout-error-" + anomaly.Split('(')[0], $"crosshair layout-error what={anomaly} mode={specMode?.Id} (whole crosshair hidden this frame)", 10);
            ok = false;
        }

        var a = ok ? 1f : 0f;
        if (gate.alpha != a) gate.alpha = a;
    }

    /// <summary>
    ///     版面可以画了吗：核对过当前分辨率、没有待核对的就是；否则等画布被 CanvasScaler 定好尺寸再核对（首帧 0×0 时不画；分辨率刚变时画布还是旧尺寸，与按分辨率算的不一致最多等 3 帧；
    ///     rect 一直是 0 的等 60 帧后按分辨率算的缩放核对、照常显示——版面不依赖画布 rect，原版准星已经藏了，不能一个准星都没有）。
    ///     刚建 / 重建了图层的那一帧不核对（Destroy 的旧图层这一帧还在），核对过这个分辨率的照常显示。
    /// </summary>
    static bool LayoutReady()
    {
        int w = Screen.width, h = Screen.height;
        var sized = w == layoutW && h == layoutH;
        if (layoutWhy == null && sized) return true;
        if (Time.frameCount <= builtFrame) return sized;
        var crt = canvas.GetComponent<RectTransform>();
        var r = crt.rect;
        var sf = canvas.scaleFactor;
        var (ew, eh) = UiScale.CanvasSize(w, h, UiScale.HudMatch);
        var ready = CrosshairLayout.Ready(r.width, r.height, sf);
        var settled = Math.Abs(r.width - ew) <= 2 && Math.Abs(r.height - eh) <= 2;
        if ((!ready && waitFrames < 60) || (ready && !settled && waitFrames < 3))
        {
            waitFrames++;
            SkillDiag.Log($"crosshair-layout-wait-{w}x{h}", $"crosshair layout-wait screen={w}x{h} canvas={r.width:0}x{r.height:0} expected={ew:0}x{eh:0} scale={sf:0.###} " +
                                                            "(canvas not sized by CanvasScaler yet, draw next frame)", 5);
            return ready && sized;       // 画布没定好：不画；这个分辨率核对过、只是有待核对的（分段重建）：照常显示
        }

        if (!ready)
        {
            // 等了 60 帧画布还没定好：版面本来就不依赖画布 rect（锚在中心、尺寸显式），按分辨率算的缩放核对后照常显示——原版准星已经藏了，不能一个准星都没有
            SkillDiag.Log($"crosshair-layout-wait-timeout-{w}x{h}", $"crosshair layout-wait timeout screen={w}x{h} canvas={r.width:0}x{r.height:0} scale={sf:0.###} (using expected scale)", 3);
            sf = UiScale.Factor(w, h, UiScale.HudMatch);
        }

        var why = layoutWhy ?? (layoutW > 0 ? "resize" : "first");
        Verify(why, r.width, r.height, sf, ew, eh);
        layoutW = w;
        layoutH = h;
        layoutWhy = null;
        waitFrames = 0;
        return true;
    }

    /// <summary>
    ///     核对一遍版面：非当前状态的图层强制不激活；遍历每个图层，屏幕尺寸（rect × 画布缩放，不含动画缩放）超过屏幕高度的 25% 的隐藏（crosshair layer-oversize），
    ///     之前因此隐藏、现在放得下的恢复；记一行 crosshair layout（屏幕 / 画布 / 缩放 / 每层尺寸、激活、实际不透明度）。
    /// </summary>
    static void Verify(string why, float cw, float ch, float sf, float ew, float eh)
    {
        var fixedStates = new List<string>();
        foreach (var v in views)
        {
            var want = CrosshairLayout.StateActive(v.St.Key, current?.St.Key);
            if (v.Root.gameObject.activeSelf == want) continue;
            v.Root.gameObject.SetActive(want);
            fixedStates.Add(v.St.Key);
        }

        var infos = new List<CrosshairLayerInfo>();
        var hidden = new List<string>();
        var budget = 400;
        Walk(root, "", 1f, true, sf, infos, hidden, 0, ref budget);
        SkillDiag.Log($"crosshair-layout-{why}-{Screen.width}x{Screen.height}-{hidden.Count}",
                      $"crosshair layout why={why} mode={specMode?.Id} screen={Screen.width}x{Screen.height} canvas={cw:0}x{ch:0} expected={ew:0}x{eh:0} scale={sf:0.###} " +
                      $"state={current?.St.Key ?? "base"} oversize={hidden.Count}{(fixedStates.Count > 0 ? " fixed-inactive=[" + string.Join(",", fixedStates) + "]" : "")} " +
                      $"layers={CrosshairLayout.Summarize(infos)}", 20);
    }

    static void Walk(Transform t, string path, float alpha, bool active, float sf, List<CrosshairLayerInfo> infos, List<string> hidden, int depth, ref int budget)
    {
        for (var i = 0; i < t.childCount && budget > 0; i++, budget--)
        {
            var c = t.GetChild(i);
            var p = path.Length == 0 ? c.name : path + "/" + c.name;
            var a = alpha;
            var g = c.GetComponent<CanvasGroup>();
            if (g != null) a *= g.alpha;
            var gr = c.GetComponent<Graphic>();
            if (gr != null)
            {
                var rect = gr.rectTransform.rect;
                double w = rect.width * sf, h = rect.height * sf;
                var kind = c.GetComponent<TextMeshProUGUI>() != null ? "text" : "image";
                var extent = CrosshairLayout.Extent(kind, w, h);
                if (UiOversize.Exceeds(extent, Screen.height))
                {
                    if (c.gameObject.activeSelf) c.gameObject.SetActive(false);
                    oversized.Add(p);
                    SkillDiag.Log("crosshair-layer-oversize-" + p, $"crosshair layer-oversize path={p} size={w:0}x{h:0}px extent={extent:0}px limit={UiOversize.Limit(Screen.height):0}px " +
                                                                        $"screen={Screen.width}x{Screen.height} scale={sf:0.###} mode={specMode?.Id} (layer hidden)", 10);
                    hidden.Add(p);
                }
                else if (oversized.Remove(p) && !c.gameObject.activeSelf)
                {
                    c.gameObject.SetActive(true);
                    SkillDiag.Log("crosshair-layer-fits-" + p, $"crosshair layer-oversize cleared path={p} size={w:0}x{h:0}px (layer shown again)", 10);
                }

                infos.Add(new CrosshairLayerInfo(p, w, h, active && c.gameObject.activeSelf, a * gr.color.a));
            }

            if (depth < 4) Walk(c, p, a, active && c.gameObject.activeSelf, sf, infos, hidden, depth + 1, ref budget);
        }
    }

    /// <summary>mod 准星此刻不该显示的原因（null = 显示）。</summary>
    static string HiddenBecause()
    {
        var obj = HeroCtrlMgr.HeroObj;
        if (obj == null) return "no-hero";
        var prop = obj.playerProp;
        if (prop != null && prop.Dead != 0) return "dead";
        if (PCWarPanelManager.HadPanelShow()) return "panel";
        if (Cursor.lockState != CursorLockMode.Locked) return "cursor";
        if (CameraRig.Active) return "topdown";
        return VanillaSight.HiddenByVanilla();
    }

    // ---- 事件（SkillInput / SkillRun 调） ----

    static bool Bound(int sid) => spec != null && spec.Skill == sid;

    public static void OnFire(int sid)
    {
        if (!Bound(sid)) return;
        fx.Fire(Time.time);
        SkillDiag.Log("crosshair-fire-" + sid, $"crosshair fire sid={sid} spread={spec.Spread}", 10);
    }

    public static void OnEmpty(int sid)
    {
        if (!Bound(sid)) return;
        fx.Empty(Time.time);
        SkillDiag.Log("crosshair-empty-" + sid, $"crosshair empty sid={sid} feedback={spec.Empty}", 10);
    }

    public static void OnHit(int sid, string src)
    {
        if (!Bound(sid) || !spec.Hit) return;
        fx.Hit(Time.time);
        SkillDiag.Log($"crosshair-hit-{sid}-{src}", $"crosshair hit sid={sid} src={src}", 10);
    }

    // 松手后保持（until = land / end）的事件：都是本机的按键与技能回调（不走网络），交给状态机 CrosshairPicker 决定

    /// <summary>松开释放（SkillInput 的 Fire 决定，InitSkill 之前）。values：松开那一刻预测的仪表量（skill gauge-predict at=release 同一份）。</summary>
    public static void OnRelease(SkillRow row, double ratio, IReadOnlyDictionary<string, (double Value, double Input)> values) =>
        Event("release", () => picker.Release(spec, row, ratio, values));

    /// <summary>InitSkill 里建起了本机的一次施放（ModSkills.OnAction，节点开始之前）：保持归属到它。</summary>
    public static void OnCast(object run, int sid)
    {
        if (spec == null) return;
        try { picker.Cast(run, sid); }
        catch (Exception e) { SkillDiag.Error("crosshair cast", e); }
    }

    /// <summary>松开后的 InitSkill 返回了（ok = 放出去了）。</summary>
    public static void OnFired(int sid, bool ok) => Event("fired", () => picker.Fired(sid, ok));

    /// <summary>本机施放的一个节点结束（SkillRun.OnNodeEnd）：until=land 的落地。</summary>
    public static void OnNodeEnd(object run, int key) => Event("node-end", () => picker.NodeEnd(run, key));

    /// <summary>本机施放结束（SkillRun.Finish：end / halt / interrupted / timeout / out-war）。</summary>
    public static void OnCastEnd(object run, string why) => Event("cast-end", () => picker.Finish(run, why));

    static void Event(string what, Func<CrosshairChange> step)
    {
        if (spec == null) return;
        try { Take(step()); }
        catch (Exception e) { SkillDiag.Error("crosshair " + what, e); }
    }
}

/// <summary>原版武器准星的隐藏 / 还原（见文件头）：按 PresentOwners.Sight 的持有者，有任何持有者就隐藏，没有了就还原。</summary>
static class VanillaSight
{
    /// <summary>每帧（SkillTicker.LateUpdate）：有持有者就保持隐藏（SightCanvas 换了对象时重新挂），没有了还原。</summary>
    public static void Tick() => Apply("keep");

    /// <summary>按持有者现在的状态隐藏或还原（形态准星进出时当场调，不等下一帧）。</summary>
    public static void Apply(string why)
    {
        var m = PresentOwners.Sight;
        if (m.Hidden) Hide(why == "keep" ? "keep" : $"{why} owners={m}");
        else if (target != null || group != null) Restore(why);
    }

    static GameObject target;
    static CanvasGroup group, own;           // own：我们挂过的那个（还原时只把 alpha 设回 1、不删，免得同一帧删了又取到）
    static bool added;
    static float savedAlpha = 1f;
    static string lastFail;

    static Transform Root()
    {
        try
        {
            var t = HeroEquipWeapon.m_SightParent;
            if (t != null) return t;
        }
        catch { }

        try
        {
            var c = UI.CUIManagerInstance.Instance?.SightCanvas;
            return c != null ? c.transform : null;
        }
        catch { return null; }
    }

    /// <summary>挂上 / 保持 alpha 0（每帧经 Apply 调：SightCanvas 换了对象就先还原旧的再挂新的；已挂好时只核对 alpha）。</summary>
    static void Hide(string why)
    {
        try
        {
            var r = Root();
            if (r == null)
            {
                Fail("no-sight-canvas", why);
                return;
            }

            var go = r.gameObject;
            if (target != null && go == target && group != null)
            {
                if (group.alpha != 0f) group.alpha = 0f;
                return;
            }

            if (target != null || group != null) Restore("retarget");
            group = go.GetComponent<CanvasGroup>();
            added = group == null || (own != null && group == own);
            if (group == null) group = own = go.AddComponent<CanvasGroup>();
            else if (!added) savedAlpha = group.alpha;
            group.alpha = 0f;
            target = go;
            lastFail = null;
            var ignoring = CountIgnoreParent(r);
            SkillDiag.Log($"crosshair-vanilla-hide-{why}", $"crosshair vanilla-hide {(ignoring == 0 ? "ok" : "partial")} target={go.name} group={(added ? "added" : $"existing(alpha={savedAlpha:0.00})")} " +
                                                         $"ignoreParentGroups={ignoring} canvasEnabled={CanvasOn(r)} active={go.activeInHierarchy} why={why}", 20);
        }
        catch (Exception e)
        {
            Fail("exception:" + e.GetType().Name, why);
            SkillDiag.Error("crosshair vanilla-hide", e);
        }
    }

    static void Fail(string reason, string why)
    {
        if (reason == lastFail) return;
        lastFail = reason;
        SkillDiag.Log($"crosshair-vanilla-hide-failed-{reason}", $"crosshair vanilla-hide failed reason={reason} why={why}", 10);
    }

    static void Restore(string why)
    {
        if (target == null && group == null) return;
        var name = "?";
        try
        {
            if (target != null) name = target.name;
            if (group != null) group.alpha = added ? 1f : savedAlpha;
            SkillDiag.Log($"crosshair-vanilla-restore-{why}", $"crosshair vanilla-restore ok target={name} group={(added ? "own alpha=1" : $"existing alpha={savedAlpha:0.00}")} why={why}", 20);
        }
        catch (Exception e)
        {
            SkillDiag.Error("crosshair vanilla-restore", e);
        }

        target = null;
        group = null;
        added = false;
        savedAlpha = 1f;
    }

    static string CanvasOn(Transform r)
    {
        var c = r.GetComponent<Canvas>();
        return c == null ? "none" : c.enabled ? "true" : "false";
    }

    /// <summary>子树里 ignoreParentGroups 的 CanvasGroup（它们不吃我们的 alpha 0）；手动遍历，最多 4 层 / 400 个节点。</summary>
    static int CountIgnoreParent(Transform r)
    {
        var n = 0;
        var seen = 0;
        var stack = new Stack<(Transform T, int Depth)>();
        stack.Push((r, 0));
        while (stack.Count > 0 && seen < 400)
        {
            var (t, depth) = stack.Pop();
            seen++;
            if (depth > 0)
            {
                var g = t.GetComponent<CanvasGroup>();
                if (g != null && g.ignoreParentGroups) n++;
            }

            if (depth >= 4) continue;
            for (var i = 0; i < t.childCount; i++) stack.Push((t.GetChild(i), depth + 1));
        }

        return n;
    }

    /// <summary>原版此刻是否在隐藏准星（null = 不隐藏）：SightCanvas 关了 / 物体没激活 / 当前面板的 Animator "Hide" 为真。</summary>
    public static string HiddenByVanilla()
    {
        try
        {
            var r = Root();
            if (r == null) return null;
            var c = r.GetComponent<Canvas>();
            if (c != null && !c.enabled) return "vanilla-canvas-off";
            if (!r.gameObject.activeInHierarchy) return "vanilla-canvas-inactive";
            var dict = HeroEquipWeapon.m_weaponSightDict;
            var pos = HeroEquipWeapon.CurPos;
            if (dict == null || !dict.ContainsKey(pos)) return null;
            var panel = dict[pos];
            if (panel == null) return null;
            var an = panel.GetComponent<Animator>();
            if (an != null && an.isActiveAndEnabled && an.GetBool("Hide")) return "vanilla-hide";
            return null;
        }
        catch (Exception e)
        {
            SkillDiag.Log("crosshair-vanilla-state-error", $"crosshair vanilla-state error {e.GetType().Name}: {e.Message}", 3);
            return null;
        }
    }
}
